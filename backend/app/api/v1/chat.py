"""对话接口路由。

POST /api/v1/chat：主对话接口（意图识别 → NL2SQL → 图表 → 回答）。
router 自身 prefix=""，由 main.py 挂载到 /api/v1 下得到 /api/v1/chat。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import APIRouter, Depends, Path, Query, Request
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.services.chat_idempotency import (
    IDEMPOTENCY_KEY_HEADER,
    normalizeIdempotencyKey,
)
from app.services.execution_context import (
    ENTRY_CHAT_STREAM,
    isExecutionCancelled,
    newExecutionContext,
    readPermissionVersionSafe,
    watchDisconnectForCancellation,
)
from app.services.execution_recorder import peekExecution
from app.services.stream_events import EVENT_DONE, StreamEvent
from app.domain.exceptions import ConflictError, DomainError, NotFoundError
from app.domain.multi_step_models import RUN_STATUS_FAILED, RUN_STATUS_RUNNING
from app.domain.schemas import (
    CamelModel,
    ChatRequest,
    ChatResponse,
    HypothesisRead,
    QuerySuggestRequest,
    QuerySuggestResponse,
)
from app.api.v1.session_guard import assertSessionOwnership
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services import multi_step_persistence, multi_step_resume
from app.services.chat_service import ChatService
from app.services.embedding_service import EmbeddingService
from app.services.hypothesis_service import listSessionHypotheses

logger = logging.getLogger(__name__)

def currentExecutionId() -> str | None:
    """本轮执行号（字符串）；本轮无数据执行 ⇒ None。

    ⚠️ ``peekExecution()`` 返回的是 ``ExecutionSnapshot`` ⇒ 这里取
    ``.executionId``（P1-01：对外暴露的是**号**，不是快照对象）。
    """
    snapshot = peekExecution()
    # ⚠️ ``ExecutionSnapshot.executionId`` 存的是 **UUID 对象** ⇒ 这里显式转字符串
    # （pydantic 的 assignment 不走 validator ⇒ 赋 UUID 会触发序列化告警）
    return str(snapshot.executionId) if snapshot is not None else None


router = APIRouter(dependencies=[Depends(getCurrentUser)])
_service = ChatService()
_embeddingService = EmbeddingService()


@router.get("/sessions/{sessionId}/hypotheses", response_model=list[HypothesisRead])
async def listHypotheses(
    sessionId: str = Path(..., min_length=1, max_length=64),
    limit: int = Query(10, ge=1, le=50),
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> list[HypothesisRead]:
    """某会话最新分析假设（M7 Hypothesis Hook；created_time 倒序 limit N）。

    流式路径假设不进 SSE 帧，前端在答案流结束后调本端点取「可能原因」。
    """
    await assertSessionOwnership(session, sessionId, _user)
    # P0-08 C05：分析假设同样派生自数据，撤权后不可再取。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=sessionId, userId=_user.dbUserId
    )
    rows = await listSessionHypotheses(session, sessionId, limit)
    return [HypothesisRead.model_validate(r) for r in rows]


@router.post("", response_model=ChatResponse)
@limiter.limit(rateLimitValue)
async def chat(
    request: Request,
    dto: ChatRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> ChatResponse:
    """处理一条自然语言问题，返回回答 + SQL + 图表 option + 数据。

    #207 安全修复：真实调用方（_user）透传为 Agent 运行 actor（归属审计）。
    归属守卫：追问锚点（last_plan/last_sql/last_data）按 session_id 存在
    ``session_query_state`` 里，**不校验归属就会被继承** —— 于是「拿到一个别人的
    sessionId」等于「用别人的上下文提问」。全新会话没有消息行，守卫 fail-open 放行。
    """
    await assertSessionOwnership(session, dto.sessionId, _user, claim=True)
    # P0-08 C05：续问前复核会话已绑定的数据源权限（撤权后不得靠所有权继续）。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=dto.sessionId, userId=_user.dbUserId
    )
    idempotencyKey = normalizeIdempotencyKey(
        request.headers.get(IDEMPOTENCY_KEY_HEADER)
    )
    response = await _service.processMessage(
        dto, session, user=_user, idempotencyKey=idempotencyKey
    )
    # P1-01：执行号进同步响应（**唯一落点** ⇒ L1/L2/L4/错误各路径口径一致）。
    # 已在 service 内填过则不覆盖（多步用 run id，单步用自建 UUID）。
    if response.execution_id is None:
        response.execution_id = currentExecutionId()
    return response


@router.post("/stream")
@limiter.limit(rateLimitValue)
async def chatStream(
    request: Request,
    dto: ChatRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> StreamingResponse:
    """SSE 流式对话：meta → sql → chart → token×N → done（失败发 error 事件）。

    DB 会话依赖在响应体完整发送后才会释放（依赖项 teardown），
    因此整个生成器可安全使用 session 提交 Token 审计与对话消息。
    #207 安全修复：真实调用方（_user）透传为 Agent 运行 actor（归属审计）。

    H4 断连兜底：`background=` 是唯一能可靠捕获「客户端中途断开」的钩子 —— 它在
    Starlette 的收敛任务组之外 await，断连时确定会跑到；而断连时生成器多半停在
    `yield` 上（不在任务栈上，`except CancelledError`/`finally` 都不触发）。钩子只
    负责调 service，事务与语义都在 service 层。
    """
    # 归属守卫必须在这里（流开始之前）：进了 eventSource 就没有 HTTP 状态码可回了。
    # 与 POST /chat 同一条理由：不加守卫就能继承别人会话的追问锚点。
    await assertSessionOwnership(session, dto.sessionId, _user, claim=True)
    # P0-08 C05：流式续问同样在**首个数据帧之前**复核数据权限；
    # 失权/权威不可用在这里返回 HTTP 状态码（进了 eventSource 就只能发 error 帧）。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=dto.sessionId, userId=_user.dbUserId
    )

    idempotencyKey = normalizeIdempotencyKey(
        request.headers.get(IDEMPOTENCY_KEY_HEADER)
    )
    streamContext = newExecutionContext(
        entry=ENTRY_CHAT_STREAM,
        subject=_user.userId,
        sessionId=dto.sessionId,
        permissionVersion=await readPermissionVersionSafe(session),
        datasourceId=dto.datasourceId,
        logicalRequestKey=idempotencyKey,
    )
    watcher = asyncio.create_task(
        watchDisconnectForCancellation(request, streamContext.cancelSignal)
    )

    async def eventSource() -> AsyncIterator[str]:
        try:
            async for event in _service.processMessageStream(
                dto,
                session,
                user=_user,
                idempotencyKey=idempotencyKey,
                executionContext=streamContext,
            ):
                # 客户端断流 ⇒ 取消信号已由 watcher 置位：停止追加事件，不发 done。
                if isExecutionCancelled():
                    break
                if event.event == EVENT_DONE and isExecutionCancelled():
                    break
                # P1-01：done 事件带上执行号（与同步响应同一把号）⇒ 流式与同步
                # 可对上同一次执行。**只在 done 事件补**（done 在数据执行之后产出
                # ⇒ 此时执行号已存在；meta/sql 阶段还没执行 ⇒ 没有号可给）。
                if event.event == EVENT_DONE:
                    executionId = currentExecutionId()
                    if executionId is not None:
                        event = StreamEvent(
                            event.event, {**event.data, "executionId": executionId}
                        )
                yield event.toSse()
        except asyncio.CancelledError:
            streamContext.cancelSignal.cancel()
            raise
        finally:
            watcher.cancel()
            with suppress(asyncio.CancelledError):
                await watcher

    async def persistIfInterrupted() -> None:
        """响应收尾钩子：本轮已产出的部分答案若尚未落库，补写并标记 interrupted。

        正常跑完的请求在这里是空操作（落库时已解除标记）。钩子在响应完成后运行，
        吞掉异常只记日志：此时已无法改变给客户端的响应，抛出去只会污染日志。
        """
        try:
            # F1：透传调用者身份，断连兜底落库的查询状态才带得上 (user, datasource) scope
            await _service.persistInterruptedStream(dto, session, user=_user)
        except Exception as exc:
            logger.exception("流式断连兜底落库失败: %s", exc)

    return StreamingResponse(
        eventSource(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        background=BackgroundTask(persistIfInterrupted),
    )


async def _filterSuggestionsByOwnership(
    suggestions: list, user: CurrentUser, session: AsyncSession
) -> list:
    """只保留当前用户拥有的会话命中的相似问法（P0-08 搜索面隔离）。

    历史查询向量集合（Milvus）不存 user_id ⇒ 检索命中可能来自他人会话。
    命中项在服务端带 ``session_id``（不序列化），据此回查
    ``session_message.user_id`` 做归属过滤；无归属（历史 NULL）行同样排除，
    不把未知所有者自动认领给当前用户。
    """
    from sqlalchemy import select

    from app.domain.models import SessionMessage

    if "admin" in (user.roles or []):
        return suggestions
    sessionIds = {s.session_id for s in suggestions if s.session_id}
    if not sessionIds:
        return []
    owned = set(
        (
            await session.execute(
                select(SessionMessage.session_id).where(
                    SessionMessage.session_id.in_(sessionIds),
                    SessionMessage.user_id == user.userId,
                )
            )
        )
        .scalars()
        .all()
    )
    return [s for s in suggestions if s.session_id in owned]


@router.post("/suggest", response_model=QuerySuggestResponse)
async def suggestQueries(
    dto: QuerySuggestRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> QuerySuggestResponse:
    """基于历史查询向量检索相似问法（供前端输入联想/推荐）。

    推荐功能属锦上添花：检索失败时记录日志并返回空建议，避免前端报错。
    P0-08：命中按会话归属过滤（只返回本人会话里的历史问法，admin 除外）。
    """
    try:
        suggestions = await _embeddingService.searchSimilarQueries(
            dto.question, topK=5, datasourceId=dto.datasourceId
        )
    except DomainError as exc:
        logger.warning("相似问法检索失败，返回空建议: %s", exc.message)
        suggestions = []
    suggestions = await _filterSuggestionsByOwnership(suggestions, _user, session)
    return QuerySuggestResponse(suggestions=suggestions)


class ResumeRequest(CamelModel):
    from_step_index: int | None = None
    model_override: int | None = None
    compress_again: bool = False


async def _sealAbandonedResume(runId: uuid.UUID) -> None:
    """续跑兜底封口：流跑完后 run 仍是 running ⇒ 没人关它，显式标失败。

    为什么需要：路由只给出 `run.question`，**重新路由的结果不一定还是多步**
    （首步这次成功了 ⇒ 单步优先策略不拆步），多步链路根本没进入，`adoptRunForResume`
    也就没被执行；也可能流中途断掉。两种情况下这条 run 都会永远停在 `running`。
    放在路由层是因为它是唯一能覆盖「一切提前退出形态」的位置。

    **必须新开会话**（照抄同特性姊妹路径
    `ChatStreamService.persistInterruptedStream` 的形态）：本函数由背景钩子在响应
    发出之后执行，而断连/取消之后**请求会话不是可靠的写入通道** —— 取消落在最近一个
    await 上会把它标成 needs-rollback；即便 `rollback()` 复原，底层 asyncpg 连接也已
    关闭而 SQLAlchemy 并未察觉（那里 docstring 记了实测：`pg_closed=True` 同时
    `invalidated=False`），下一条语句即以 `InterfaceError: connection is closed` 整条
    失败。复用请求会话的后果不是「少写一次」，而是**失败即残留 `running`**：该 run
    既不可续（`prepareResume` 只放行 failed/partially_failed）也不可清 —— 恰是本函数
    要消灭的僵尸形态。
    """
    from app.infrastructure.database import getSessionFactory

    async with getSessionFactory()() as session:
        refreshed = await multi_step_persistence.loadRun(session, runId)
        if refreshed is None or refreshed.status != RUN_STATUS_RUNNING:
            return
        await multi_step_persistence.updateRun(
            session, refreshed, status=RUN_STATUS_FAILED, finished=True,
            errorSummary="续跑未走多步链路（被重新路由为单步或流中断），run 已显式封口",
        )
        await session.commit()


@router.post("/multi-step/{runId}/resume")
# 限流与 /chat、/stream 同款：续跑一次要跑全链路 LLM（真金白银）+ 长连接，
# 漏了这道装饰器，单账号就能不受限地把它打满（与仓内「限流覆盖所有端点」冲突）。
# 唯一限流来源是 app/infrastructure/rate_limit.py；注意 SlowAPIMiddleware 的
# default_limits 在本仓实测**不生效**（未装饰路由不会被挡），故装饰器是唯一覆盖。
@limiter.limit(rateLimitValue)
async def resumeMultiStep(
    request: Request,
    runId: uuid.UUID,
    dto: ResumeRequest,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> StreamingResponse:
    run = await multi_step_persistence.loadRun(session, runId)
    if run is None:
        raise NotFoundError(f"multi-step run {runId} 不存在")
    await assertSessionOwnership(session, str(run.session_id), _user, claim=True)
    # P0-08 C05：续跑历史多步任务前复核会话数据权限（撤权后不得继续）。
    from app.services.session_access_revalidation import revalidateSessionReadAccess

    await revalidateSessionReadAccess(
        session, sessionId=str(run.session_id), userId=_user.dbUserId
    )

    if run.datasource_id is None:
        # ChatRequest.datasourceId 是必填 int；缺了它只能 500，不如显式 409。
        raise ConflictError("该 multi-step run 没有数据源快照，无法续跑")

    idempotencyKey = request.headers.get("Idempotency-Key")
    try:
        await multi_step_resume.prepareResume(
            session, runId=runId, fromStepIndex=dto.from_step_index,
            idempotencyKey=idempotencyKey,
        )
    except multi_step_resume.ResumeNotAllowed as exc:
        # 上面已查过一次 run；这里兜的是查完与被删之间的竞态。不兜就是一个
        # 未捕获的领域异常 ⇒ 500，而正确答案是 404。
        raise NotFoundError(str(exc)) from exc
    except multi_step_resume.ResumeConflict as exc:
        raise ConflictError(str(exc)) from exc

    # 起始步**不**通过 DTO 传递：prepareResume 已把它写进 run.current_step_idx，
    # Task 6 的 adoptRunForResume 从那里读。唯一事实来源 = DB。
    chatDto = ChatRequest(
        question=run.question,
        sessionId=str(run.session_id),
        datasourceId=run.datasource_id,
        modelId=dto.model_override or run.model_id,
        resumeRunId=run.id,   # 字段类型是 uuid.UUID | None，直接给 UUID（Task 6 判决后）
    )

    async def sealAbandoned() -> None:
        """兜底封口的唯一入口。best-effort：响应已（部分）发出，抛出去改变不了客户端
        可见的任何东西，只会污染日志（与同文件 `/stream` 的 persistIfInterrupted 同口径）。
        `_sealAbandonedResume` 幂等（非 running 直接返回），兜底路径多跑一次也只是空转。

        这里是 best-effort 而**不是**静默吞错：失败即残留 `running`（不可续、不可清），
        所以异常必须以 `logger.exception` 留痕，线上才能看出「有一条 run 需要人工清」，
        而不是只看到一条永不终结的记录。"""
        try:
            await _sealAbandonedResume(runId)
        except Exception as exc:
            logger.exception("续跑兜底封口失败（run 将残留 running，需人工清理）: %s", exc)

    async def eventSource() -> AsyncIterator[str]:
        try:
            async for event in _service.processMessageStream(chatDto, session, user=_user):
                if event.event == EVENT_DONE:
                    executionId = currentExecutionId()
                    if executionId is not None:
                        event = StreamEvent(
                            event.event, {**event.data, "executionId": executionId}
                        )
                yield event.toSse()
        except Exception:
            # 这条只兜「上游真抛异常」：此时异常穿出 Starlette 的收敛任务组，
            # 下面的 background 钩子**不会**被执行，run 就没人封口了。
            # （GeneratorExit / CancelledError 都是 BaseException，不走这里 —— 断连时
            # 生成器停在 yield 上、取消不进生成器帧，本分支与 finally 一律不触发。）
            await sealAbandoned()
            raise

    return StreamingResponse(
        eventSource(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        # 断连必须靠 background：它在收敛任务组**之外**被 await（starlette
        # responses.py），断连时确定跑到。H4 实测：断连有两种时序，主情形
        # （生成器停在 yield 上）里 `except CancelledError` 与 `finally` 都不触发
        # —— 所以兜底不能写在生成器的 finally 里。
        # 封口**不依赖**请求 session 的存活：`_sealAbandonedResume` 自己开新会话
        # 并显式 commit（F5 d88b45e）。断连时序下请求会话不是可靠写入通道（取消
        # 落在最近一个 await 上会把连接标成不可用），故不能复用 —— 理由与姊妹路径
        # `persistInterruptedStream` 的同一处理一致。
        background=BackgroundTask(sealAbandoned),
    )
