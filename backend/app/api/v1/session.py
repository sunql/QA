"""会话历史接口路由。

包含两类：
- Token 用量看板（既有）：
    GET /api/v1/sessions                          会话列表（聚合统计）
    GET /api/v1/sessions/usage/global             全局用量摘要
    GET /api/v1/sessions/usage/daily              按天趋势
    GET /api/v1/sessions/usage/by-model           按模型汇总
    GET /api/v1/sessions/{sessionId}/usage        单会话用量摘要
    GET /api/v1/sessions/{sessionId}/usage/list   单会话用量流水
-    聊天语义历史：
    GET    /api/v1/sessions/chat-history          会话列表（按消息聚合，UI 历史面板用）
    GET    /api/v1/sessions/{sessionId}/messages  单会话消息流加载
    DELETE /api/v1/sessions/{sessionId}           硬删除（message + token_usage + query_state）
    POST   /api/v1/sessions/{sessionId}/export.pdf  导出 PDF（0105 起为 POST，带图表位图）

路由顺序约束：
- 字面量段（/chat-history, /usage/global 等）必须在 /{sessionId} 之前，避免被路径参数吞掉。
- /{sessionId}/messages 与 /{sessionId}/usage 同属「单会话读」类，并列在末尾即可。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.session_guard import assertSessionOwnership
from app.dependencies import CurrentUser, getCurrentUser
from app.domain.error_messages import (
    MSG_EXPORT_MESSAGE_NOT_FOUND,
    MSG_EXPORT_SESSION_EMPTY,
    MSG_HISTORY_DELETE_NOT_FOUND,
    MSG_HISTORY_EXPORT_CONTENT_DISPOSITION,
    MSG_HISTORY_LISTING_LIMIT,
    MSG_HISTORY_LISTING_OFFSET,
    MSG_HISTORY_MESSAGES_BEFORE_ID,
    MSG_HISTORY_MESSAGES_LIMIT,
    MSG_HISTORY_MESSAGES_TAIL,
)
from app.domain.exceptions import NotFoundError
from app.domain.schemas import (
    ChatExportRequest,
    ChatSessionListItem,
    DailyUsageTrend,
    GlobalUsageSummary,
    ModelUsageAggregate,
    SessionForkResponse,
    SessionListItem,
    SessionMessagesResponse,
    SessionTokenUsageRead,
    TokenUsageSummary,
)
from app.infrastructure.database import getDb
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services.chart_image_validation import attachChartImages, resolveChartImages
from app.services.export_filename import nextExportFilename
from app.services.messages_zh import MSG_SESSION_FORK_SOURCE_EMPTY
from app.services.pdf_export_service import ChatExportPdfBuilder
from app.services.session_fork_service import forkSessionCopy
from app.services.session_history_service import SessionHistoryService
from app.services.token_usage_service import TokenUsageService

router = APIRouter(dependencies=[Depends(getCurrentUser)])


@router.get("", response_model=list[SessionListItem])
async def listSessions(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[SessionListItem]:
    """列出有 Token 流水的会话（聚合统计 + 最近活动），用于用量看板。

    归属（P0-08）：普通用户只看到**本人拥有**的会话；管理员沿用跨用户视角。
    过滤发生在聚合查询内（分页/计数之前），不先取全量再裁剪。
    """
    svc = TokenUsageService()
    return await svc.listSessions(
        session,
        viewerUserId=_user.userId,
        viewerIsAdmin="admin" in (_user.roles or []),
    )


# 全局用量聚合路由：声明在 /{sessionId}/... 之前，避免被路径参数捕获
@router.get("/usage/global", response_model=GlobalUsageSummary)
async def getGlobalUsageSummary(
    session: AsyncSession = Depends(getDb),
) -> GlobalUsageSummary:
    """跨全部会话的全局用量摘要（用量看板顶部卡片）。"""
    svc = TokenUsageService()
    return await svc.getGlobalSummary(session)


@router.get("/usage/daily", response_model=list[DailyUsageTrend])
async def getDailyUsageTrends(
    session: AsyncSession = Depends(getDb),
) -> list[DailyUsageTrend]:
    """近 30 天按天聚合的全局用量趋势（升序）。"""
    svc = TokenUsageService()
    return await svc.getDailyTrends(session)


@router.get("/usage/by-model", response_model=list[ModelUsageAggregate])
async def getModelUsage(
    session: AsyncSession = Depends(getDb),
) -> list[ModelUsageAggregate]:
    """按模型汇总的全局用量。"""
    svc = TokenUsageService()
    return await svc.getModelUsage(session)


# 聊天语义会话列表（字面量段，必须在 /{sessionId}/* 之前）
@router.get(
    "/chat-history",
    response_model=list[ChatSessionListItem],
)
async def listChatHistory(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    channel: str = Query(
        default="chat",
        pattern="^(chat|doc_qa|wiki_qa)$",
        description=(
            "渠道隔离过滤：chat（默认，聊天语义）/ doc_qa（文档问答）/"
            "wiki_qa（Wiki Chat，feat-wiki-chat）。"
            "其他取值由 FastAPI 校验拒绝 422。"
        ),
    ),
    limit: int = Query(default=50, ge=1, le=200, description=MSG_HISTORY_LISTING_LIMIT),
    offset: int = Query(default=0, ge=0, description=MSG_HISTORY_LISTING_OFFSET),
) -> list[ChatSessionListItem]:
    """列出有消息的聊天会话（按最后活跃时间倒序），用于智能问答界面右侧历史面板。

    与 GET /api/v1/sessions（用量视角）解耦：前者按 session_message 聚合，
    后者按 session_token_usage 聚合。

    归属（P0-08）：普通用户在**分页与计数之前**按 ``user_id`` 过滤，只列本人
    会话；历史无主（NULL 归属）行不再进入列表。管理员沿用跨用户视角。
    """
    svc = SessionHistoryService()
    return await svc.listChatSessions(
        session,
        limit=limit,
        offset=offset,
        channel=channel,
        viewerUserId=_user.userId,
        viewerIsAdmin="admin" in (_user.roles or []),
        user=_user,
    )


@router.get("/{sessionId}/usage", response_model=TokenUsageSummary)
async def getSessionUsage(
    sessionId: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> TokenUsageSummary:
    """单会话用量摘要（成本台账）。

    归属：**已打标**且不属于当前用户的会话 → 403。与 messages / delete / export 同口径 ——
    拿到一个 sessionId 就能读到别人每会话的 token / 成本 / 模型明细，属同一条洞的对称端点。
    """
    await assertSessionOwnership(session, sessionId, _user)
    # P0-08 C05：撤权后不得靠会话所有权继续读取失权会话的费用台账。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    svc = TokenUsageService()
    return await svc.summarize(session, sessionId)


@router.get("/{sessionId}/usage/list", response_model=list[SessionTokenUsageRead])
async def getSessionUsageList(
    sessionId: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[SessionTokenUsageRead]:
    """单会话用量流水（明细行）。归属口径同 `GET /{sessionId}/usage`。"""
    await assertSessionOwnership(session, sessionId, _user)
    # P0-08 C05：费用明细同属「失权后不可再取」。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    svc = TokenUsageService()
    usages = await svc.getUsageBySession(session, sessionId)
    return [SessionTokenUsageRead.model_validate(u) for u in usages]


@router.get(
    "/{sessionId}/messages",
    response_model=SessionMessagesResponse,
)
async def getSessionMessages(
    sessionId: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    limit: int = Query(default=200, ge=1, le=1000, description=MSG_HISTORY_MESSAGES_LIMIT),
    before_id: int | None = Query(default=None, alias="before_id", description=MSG_HISTORY_MESSAGES_BEFORE_ID),
    tail: bool = Query(default=False, description=MSG_HISTORY_MESSAGES_TAIL),
) -> SessionMessagesResponse:
    """加载某 session 的完整消息流（按时间正序，user → assistant 交错）。

    不存在的 sessionId 返 200 + 空 messages（前端便于无副作用切换）。
    ``tail=true`` 取最新的 limit 条（仍按时间正序返回）—— 导出 PDF 只保留最后
    500 轮，给导出配图的前端必须拿到同一个窗口，否则长会话一张图都配不上。

    归属：**已打标**且不属于当前用户的会话 → 403，三个渠道（chat / doc_qa / wiki_qa）
    一并生效（此前无校验，任何人拿到 sessionId 就能读）。存量未打标行仍 fail-open，
    覆盖面见 ``session_guard``。
    """
    await assertSessionOwnership(session, sessionId, _user)
    # P0-08 C05：历史回放要按**当前**数据权限二次授权（不是靠会话所有权）。
    # 权威复核在加载正文之前：失权 ⇒ 403；权威库不可用 ⇒ 503。
    from app.services.session_access_revalidation import (
        isolateUnverifiableHistory,
        revalidateSessionReadAccess,
    )

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    svc = SessionHistoryService()
    response = await svc.loadFullMessages(
        session, sessionId, limit=limit, beforeId=before_id, tail=tail
    )
    # 无法确定影响范围（历史 SQL 无法归因 / 引用的文档失权）⇒ 隔离相关回答。
    return await isolateUnverifiableHistory(
        session, sessionId=sessionId, user=_user, response=response
    )


@router.post("/{sessionId}/fork", response_model=SessionForkResponse)
@limiter.limit(rateLimitValue)
async def forkSession(
    request: Request,
    sessionId: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> SessionForkResponse:
    """把**当前用户可读**的会话复制成自己的个人副本（P0-09 T03）。

    典型用法：公共示例是只读的，想接着问就先 fork —— 副本归属当前用户，
    后续续问与删除都落在副本上，公共原件零改动。

    入口授权（顺序即边界）：
    1. 归属守卫（读口径）—— 他人私有会话 ⇒ 403；公共示例 / 本人会话放行；
    2. **复制口径比读更严**：仅公共副本或本人会话可复制。管理员能读他人 / 无主
       会话用于排障，但复制会生成一份自己名下的会话（看起来像本人原生内容，
       丢失来源可信度）⇒ 管理员非拥有者一律 403；
    3. 数据权限复核（C05）—— 源会话当前已失权 ⇒ 403 / 权威库不可用 ⇒ 503，
       不把失权内容复制进一个「新」会话（新 id 不能成为绕过依据）；
    4. 源会话无消息 ⇒ 404（不留空壳副本）。

    注意：本接口**不改**源会话；复制边界见 ``session_fork_service``。
    """
    # copy=True：复制口径（仅公共副本 / 本人独占）由共享守卫统一判定，
    # 不在路由层另写一套（避免与守卫的读口径漂移）。完全没有任何记录的会话
    # 交给 service 按「无可复制内容」报 404（与消息读端点同口径）。
    await assertSessionOwnership(session, sessionId, _user, copy=True)
    # 复制等同于把内容交付给用户 ⇒ 先按**当前**数据源权限复核（C05 的
    # revalidate 口径）。注意：这里**不**做逐条消息的「无法归因 ⇒ 隔离」
    # （isolateUnverifiableHistory）—— 那一步由读端点在**读副本时**执行
    # （副本不带 session_query_state，读时更易进入隔离分支）；复制本身不删除
    # 任何原文，消息级一致性问题属 T02「历史内容一致性」范围。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    result = await forkSessionCopy(
        session,
        sourceSessionId=sessionId,
        ownerUserId=_user.userId,
        # P0-09 T02：复制前逐条按**当前**可见性过滤（与 /messages、PDF 同一集合）。
        user=_user,
    )
    if not result["sessionId"]:
        raise NotFoundError(message=MSG_SESSION_FORK_SOURCE_EMPTY)
    return SessionForkResponse.model_validate(result)


@router.delete("/{sessionId}", status_code=204)
async def deleteSessionHistory(
    sessionId: str,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """硬删除某 session 的所有数据（message + token_usage + query_state 三表）。

    sessionId 不存在或三表均无数据 → 404。删除为单事务，任一失败回滚。

    归属：**已打标**且不属于当前用户的会话 → 403（三个渠道一并生效）。此前无校验，
    而删的是**三张表**（含成本台账 session_token_usage）—— 拿到 sessionId 就能销毁
    别人的会话与账目。公共示例副本只读 ⇒ 删除一律拒绝（P0-09 T03）。
    """
    await assertSessionOwnership(session, sessionId, _user, write=True)
    svc = SessionHistoryService()
    total = await svc.deleteSessionHistory(session, sessionId)
    if total == 0:
        raise NotFoundError(
            message=MSG_HISTORY_DELETE_NOT_FOUND,
            detail=f"sessionId={sessionId}",
        )
    return Response(status_code=204)


@router.post(
    "/{sessionId}/export.pdf",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}},
        404: {"description": MSG_EXPORT_SESSION_EMPTY + " / " + MSG_EXPORT_MESSAGE_NOT_FOUND},
    },
)
@limiter.limit(rateLimitValue)
async def exportSessionPdf(
    request: Request,
    sessionId: str,
    body: ChatExportRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> Response:
    """导出某 session 的问答记录为 PDF。

    **契约变更（0105）**：此前是 ``GET ...?message_id=N``。图没法塞进 GET，而保留
    两个入口会变成两条会漂移的路径（一条带图一条不带），故整体改为 POST。前端是
    自己的 SPA，兼容面可控。

    Body:
        messageId: 非空时只导出该 assistant 消息 + 上一条 user 消息（按 id 升序）。
                   必须属于该 session；否则 404。
        charts:    前端用**同一份**已经渲染过的 chartOption 离屏导出的 PNG 列表
                   ``[{messageId, stepIndex?, imagePng}]``。服务端不重画 ECharts
                   （那会是第二套渲染器，与前端必然长得不一样）。为空 ⇒ 图回落
                   占位框，**不影响导出本身成败**。

                   ``stepIndex`` 缺省 = 该轮的顶层图；带值时按
                   ``(messageId, stepIndex)`` 归属到多步报告的对应分节，PDF 会把它
                   排在那一节的标题下。指向不存在步骤的图被忽略（不影响其余）。
                   ``imagePng`` 必须是 ``data:image/png;base64,`` 前缀的 PNG；
                   解码失败、超出条数/字节/像素上界 ⇒ 422（见 `export_limits`）。

    响应：application/pdf（attachment 触发下载）；文件名含 sessionId 或 messageId。
    会话无任何消息 → 404（与 DELETE 行为对齐）。

    归属：**已打标**且不属于当前用户的会话 → 403（三个渠道一并生效）。守卫放在 404
    判定**之前**：这样别人的会话一律停在 403，不会因为「有没有消息」而在 403/404 之间
    变化（detail 也照旧不回显 id）。
    """
    await assertSessionOwnership(session, sessionId, _user)
    # P0-07 T05：导出是**不可撤回的敏感交付** ⇒ 生成前从权威源复核会话涉及的
    # 数据源权限（撤权后不得再导出）。权威库不可用 ⇒ 503 受控拒绝。
    from app.services.sensitive_access_gate import revalidateSessionDataAccess

    await revalidateSessionDataAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    svc = SessionHistoryService()
    try:
        payload = await svc.buildExportPayload(
            session, sessionId, messageId=body.message_id, user=_user
        )
    except ValueError:
        # 安全审查 HIGH-3：404 detail 不回显 sessionId/messageId，避免枚举攻击
        raise NotFoundError(message=MSG_EXPORT_MESSAGE_NOT_FOUND) from None
    if payload is None:
        # 安全审查 HIGH-3：404 detail 不回显 sessionId，避免枚举攻击
        raise NotFoundError(message=MSG_EXPORT_SESSION_EMPTY)

    # 图表位图先校验解码再挂上去；不合法 → 422（边界处显式失败，见 service）。
    # 放在 buildExportPayload 之后：会话本身不存在/无消息该报 404，不该被图片问题掩盖。
    if body.charts:
        # 键是 (messageId, stepIndex)：多步报告的图按步骤归属，stepIndex=None 是顶层图
        imagesByKey = await resolveChartImages(session, sessionId, body.charts)
        payload = attachChartImages(payload, imagesByKey)

    builder = ChatExportPdfBuilder()
    pdf_bytes = builder.build(payload)

    # P0-09 T02（J05/X02）：**交付前**再核一次本次交付实际依赖的资产 ——
    # 生成 PDF 的窗口内可能发生撤权；生成前那次复核的结论已过期。
    # 复核不通过 ⇒ 抛 403/503，**不返回任何字节**（旧 PDF 不得交付）。
    from app.services.export_delivery_recheck import recheckExportDelivery

    await recheckExportDelivery(
        session,
        sessionId=sessionId,
        userId=_user.dbUserId,
        sqls=[turn.sql for turn in payload.turns if turn.sql],
    )

    # 文件名 = 年月日-4 位流水（每天从 0001 起，0203 计数表原子取号）——
    # 不再用会话 ID（用户需求 2026-12-10：可读 + 不泄漏内部标识）。
    filename = await nextExportFilename(session)
    # 取号是本端点唯一的写；caller 负责 commit（仓库惯例），否则 RETURNING 的
    # 行随事务回滚，流水会重复。
    await session.commit()
    disposition = MSG_HISTORY_EXPORT_CONTENT_DISPOSITION.format(filename=filename)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": disposition},
    )