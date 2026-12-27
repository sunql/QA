"""会话历史服务（聊天语义维度）。

与 chat_service 解耦，专责 session_message 聚合、加载、级联删除。
本服务暴露的方法供 api/v1/session.py 中的 3 个新端点调用：
- listChatSessions    → GET /api/v1/sessions/chat-history
- loadFullMessages    → GET /api/v1/sessions/{sessionId}/messages
- deleteSessionHistory → DELETE /api/v1/sessions/{sessionId}

SQL 聚合策略：
- 列表：一次聚合 + 一次批量取「最后 user/assistant」内容，避免 N+1。
- 消息流：单 SELECT id ASC + LIMIT，与现有 _loadRecentRounds（id DESC）方向相反。
- 删除：三表独立 DELETE，单事务；返回删除总行数供 controller 判 404。
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import SessionMessage, SessionQueryState, SessionTokenUsage
from app.domain.schemas import (
    ChatMessageRead,
    ChatSessionListItem,
    SessionMessagesResponse,
)
from app.services.history_visibility import (
    ISOLATED_HISTORY_CONTENT,
    HistoryVisibility,
    MessageVisibilityInput,
    VisibilityCaches,
)
from app.services.pdf_export_service import (
    ChatExportPayload,
    ChatExportTurn,
    ExportStepChart,
)
from app.services.report_sections import buildReportSections, chartSteps

logger = logging.getLogger(__name__)


# Last question/answer preview 截断长度（前端列表展示用，避免首屏 DOM 溢出）
_QUESTION_PREVIEW_LIMIT = 30
_ANSWER_PREVIEW_LIMIT = 100

# PDF 导出安全上限：单 session turns 与单条 content 字节数封顶，防止恶意构造
# 大 markdown / 长 session 导致 PDF 渲染 OOM 或 CPU 燃尽。limit 由 controller 透传。
_MAX_TURNS_PER_EXPORT = 500
_MAX_CONTENT_BYTES = 50_000


class SessionHistoryService:
    """聊天会话历史读 + 写（删除）服务。"""

    async def listChatSessions(
        self,
        session: AsyncSession,
        *,
        limit: int = 50,
        offset: int = 0,
        channel: str = "chat",
        viewerUserId: str | None = None,
        viewerIsAdmin: bool = False,
        user: CurrentUser | None = None,
    ) -> list[ChatSessionListItem]:
        """列出有消息的会话，按最后活跃时间倒序。

        只包含 session_message 表中至少一行的 sessionId（无消息的纯 Token 用量
        会话不展示 —— 用量看板已覆盖，见 SessionListItem）。

        channel 取值 ``chat`` / ``doc_qa`` / ``wiki_qa``，用于按渠道隔离历史面板；
        默认 ``chat`` 保持既有聊天行为不变。controller 边界用 ``Query(pattern=...)``
        拦截非法值。

        **归属（P0-08）**：非 admin 时在 WHERE 中按 ``viewerUserId`` 过滤 ——
        过滤发生在 GROUP BY / LIMIT / OFFSET **之前**，分页与计数都基于
        本人集合；历史无主（``user_id IS NULL``）行不进入列表。

        limit/offset 在 controller 边界做 1-200/0+ clamp，service 层信任入参。
        """
        # 主聚合：每 session 一行（首/末时间、消息数）
        agg = (
            select(
                SessionMessage.session_id.label("session_id"),
                func.min(SessionMessage.created_time).label("first_time"),
                func.max(SessionMessage.created_time).label("last_time"),
                func.count().label("message_count"),
            )
            .where(SessionMessage.channel == channel)
        )
        if not viewerIsAdmin:
            if viewerUserId is None:
                # 无身份 ⇒ 空集（不用可被真实用户名撞上的哨兵）。
                agg = agg.where(false())
            else:
                agg = agg.where(SessionMessage.user_id == viewerUserId)
        agg = (
            agg.group_by(SessionMessage.session_id)
            .order_by(func.max(SessionMessage.created_time).desc())
            .limit(limit)
            .offset(offset)
        )
        agg_rows = (await session.execute(agg)).all()
        if not agg_rows:
            return []

        session_ids = [r.session_id for r in agg_rows]
        last_user_map = await self._buildLastMessageContentMap(
            session,
            session_ids,
            role="user",
            viewerUserId=viewerUserId,
            viewerIsAdmin=viewerIsAdmin,
        )
        last_asst_map = await self._buildLastMessageContentMap(
            session,
            session_ids,
            role="assistant",
            viewerUserId=viewerUserId,
            viewerIsAdmin=viewerIsAdmin,
        )
        # P0-09 T02：列表预览也是内容出口 —— 失权回答的预览与 /messages 同口径
        # 替换为中性占位（否则「页面看不到、列表摘要看得到」）。
        hiddenSessions = (
            await self._hiddenLastAnswerSessions(session, session_ids, user=user)
            if user is not None
            else set()
        )

        out: list[ChatSessionListItem] = []
        for r in agg_rows:
            last_q = last_user_map.get(r.session_id)
            last_a = last_asst_map.get(r.session_id)
            # SessionMessage.content 在模型上为非空，但保留 None 防御（迁移历史脏数据）
            out.append(
                ChatSessionListItem(
                    session_id=r.session_id,
                    first_time=r.first_time,
                    last_time=r.last_time,
                    message_count=int(r.message_count or 0),
                    last_question=(
                        last_q[:_QUESTION_PREVIEW_LIMIT] if last_q else None
                    ),
                    last_answer_preview=(
                        ISOLATED_HISTORY_CONTENT
                        if r.session_id in hiddenSessions
                        else (last_a[:_ANSWER_PREVIEW_LIMIT] if last_a else None)
                    ),
                )
            )
        return out

    async def _hiddenLastAnswerSessions(
        self,
        session: AsyncSession,
        sessionIds: list[str],
        *,
        user: CurrentUser,
    ) -> set[str]:
        """这批会话里「最后一条 assistant 消息当前不可见」的 session 集合。"""
        if not sessionIds:
            return set()
        maxIdStmt = (
            select(
                SessionMessage.session_id.label("sid"),
                func.max(SessionMessage.id).label("max_id"),
            )
            .where(
                and_(
                    SessionMessage.role == "assistant",
                    SessionMessage.session_id.in_(sessionIds),
                )
            )
        )
        # P0-08 T03：非 admin 只看本人最后一条 assistant —— 混合归属会话里
        # 另一归属者的行不参与可见性判定（与预览按 owner 过滤同口径）。
        if "admin" not in (user.roles or []):
            maxIdStmt = maxIdStmt.where(SessionMessage.user_id == user.userId)
        max_id_sub = maxIdStmt.group_by(SessionMessage.session_id).subquery()
        rows = (
            await session.execute(
                select(
                    SessionMessage.id,
                    SessionMessage.session_id,
                    SessionMessage.role,
                    SessionMessage.sql_generated,
                    SessionMessage.citations,
                # P1-03.T01：执行时权限指纹（J03 消费判据；user 行恒 NULL）。
                SessionMessage.policy_fingerprint,
                    SessionMessage.chart_option,
                    SessionMessage.table_option,
                    SessionMessage.steps_snapshot,
                ).join(
                    max_id_sub,
                    and_(
                        SessionMessage.session_id == max_id_sub.c.sid,
                        SessionMessage.id == max_id_sub.c.max_id,
                    ),
                )
            )
        ).all()

        hidden: set[str] = set()
        # P1-03.T02：一次复核几十个会话 ⇒ 目录 / 授权 / 指纹快照按数据源共享，
        # 避免每会话一份缓存把权威读放大成 N 次（安全审查 M-3）。
        sharedCaches = VisibilityCaches()
        for row in rows:
            visibility = await HistoryVisibility.build(
                session,
                sessionId=row.session_id,
                user=user,
                sharedCaches=sharedCaches,
            )
            if visibility is None:
                continue
            if not await visibility.isVisible(
                MessageVisibilityInput(
                    role=row.role,
                    sql=row.sql_generated,
                    citations=row.citations,
                    chart_option=row.chart_option,
                    table_option=row.table_option,
                    steps_snapshot=row.steps_snapshot,
                    # P1-03.T02：带上执行时指纹 ⇒ 导出/会话列表与 /messages
                    # 走**同一条**收窄判定（此前指纹被取到却丢弃 ⇒ 旧聚合值
                    # 在导出里照出，等于把当前规则当成当时的指纹）。
                    policy_fingerprint=row.policy_fingerprint,
                )
            ):
                hidden.add(row.session_id)
        return hidden

    async def _buildLastMessageContentMap(
        self,
        session: AsyncSession,
        sessionIds: list[str],
        *,
        role: str,
        viewerUserId: str | None = None,
        viewerIsAdmin: bool = False,
    ) -> dict[str, str]:
        """批量取每个 session 最后一条指定 role 消息的 content。

        用 MAX(id) 决胜（id 主键唯一单调，比 MAX(created_time) 更稳——
        后者同时间戳并列会返回多行或丢行）。未命中 role 的 session 不在返回字典里。

        **归属（P0-08 T03）**：非 admin 只取**调用者本人**的消息 —— 混合归属
        会话里另一归属者的消息不得经列表预览泄露（正文读端点已整体拒绝）。
        """
        if not viewerIsAdmin and viewerUserId is None:
            return {}
        maxIdStmt = (
            select(
                SessionMessage.session_id.label("sid"),
                func.max(SessionMessage.id).label("max_id"),
            )
            .where(
                and_(
                    SessionMessage.role == role,
                    SessionMessage.session_id.in_(sessionIds),
                )
            )
        )
        if not viewerIsAdmin:
            maxIdStmt = maxIdStmt.where(SessionMessage.user_id == viewerUserId)
        max_id_sub = (
            maxIdStmt.group_by(SessionMessage.session_id).subquery()
        )
        content_q = select(
            SessionMessage.session_id,
            SessionMessage.content,
        ).join(
            max_id_sub,
            and_(
                SessionMessage.session_id == max_id_sub.c.sid,
                SessionMessage.id == max_id_sub.c.max_id,
            ),
        )
        return {
            r.session_id: r.content
            for r in (await session.execute(content_q)).all()
            if r.content is not None
        }

    async def loadFullMessages(
        self,
        session: AsyncSession,
        sessionId: str,
        *,
        limit: int = 200,
        beforeId: int | None = None,
        tail: bool = False,
    ) -> SessionMessagesResponse:
        """加载某 session 的完整消息流（按时间正序，user → assistant 交错）。

        与现有 _loadRecentRounds（chat_service.py:2024）方向相反：历史面板需要
        从最早开始展示，LIMIT N + before_id cursor 即可追加语义稳定的分页。

        ``tail=True`` 取**最新**的 N 条（仍是正序返回）。存在的理由：导出 PDF 只
        保留**最后 500 轮**（见 ``_buildFullSessionPayload`` 的 ``turn_dict[-500:]``），
        所以要给导出配图的前端必须拿到同一个窗口。默认的「最早 N 条」在长会话里
        与那个窗口**完全不相交** —— 前端会一张图都配不上，导出里全是灰占位框，
        而且不报任何错。``beforeId`` 更具体，二者同时给时以 ``beforeId`` 为准。

        limit 边界由 controller clamp（1-1000），service 层信任入参。
        """
        stmt = (
            select(
                SessionMessage.id,
                SessionMessage.role,
                SessionMessage.content,
                SessionMessage.question,
                SessionMessage.sql_generated,
                SessionMessage.created_time,
                SessionMessage.interrupted,
                # 0105（图表进最终报告）：历史回放要能看到图。此前图只活在实时
                # 响应里，切走再切回整段图消失。
                SessionMessage.chart_type,
                SessionMessage.chart_option,
                # 0107（可视化输出策略）：图之外的明细表 + 判断依据随行带出。
                SessionMessage.table_option,
                SessionMessage.visual_rationale,
                # 2026-10-31（历史回放计划卡）：查询计划 + 回放快照随行带出，
                # 前端据此还原 查询计划卡 与 分析计划卡（刷新/重开会话不再丢）。
                SessionMessage.query_plan,
                SessionMessage.steps_snapshot,
                # L4 执行轨迹（2026-10-31）：刷新/重开会话后还原「执行轨迹卡」。
                SessionMessage.agent_trace,
                # 2026-12-04（历史引用锁定版本 + 位置）：引用 chunks JSON 随行带出，
                # 历史回放才能还原引用卡片（此前只活在实时 SSE 帧里）。
                # 该列**仅问答渠道（doc_qa / wiki_qa）的 assistant 行有值**（0047 起写），
                # chat 行恒 NULL ⇒ 前端按「有 citations 才渲染引用卡片」处理。
                SessionMessage.citations,
                # P1-03.T01：执行时权限指纹（J03 消费判据；user 行恒 NULL）。
                SessionMessage.policy_fingerprint,
                # CHAT-02 V1.5.2：分析目标解析所需（执行号 + 权限快照 + 路由层 +
                # 语义发布号）—— 零迁移，复用既有列。
                SessionMessage.policy_version,
                SessionMessage.policy_assets,
                SessionMessage.execution_id,
                SessionMessage.routing_layer,
                SessionMessage.semantic_release_id,
            )
            .where(SessionMessage.session_id == sessionId)
            .limit(limit)
        )
        if beforeId is not None:
            stmt = stmt.where(SessionMessage.id < beforeId).order_by(
                SessionMessage.id.asc()
            )
        elif tail:
            # 先倒序取最新 N 条，再翻回正序 —— 响应契约恒为「按时间正序」，
            # 调用方不需要知道这里绕了一下。
            stmt = stmt.order_by(SessionMessage.id.desc())
        else:
            stmt = stmt.order_by(SessionMessage.id.asc())
        rows = (await session.execute(stmt)).all()
        if beforeId is None and tail:
            rows = list(reversed(rows))

        from app.services.chat_analysis_target import targetsForSessionMessages

        targets = await targetsForSessionMessages(session, list(rows))
        msgs = [
            ChatMessageRead(
                id=r.id,
                role=r.role,
                content=r.content,
                question=r.question if r.role == "user" else None,
                sql=r.sql_generated if r.role == "assistant" else None,
                created_time=r.created_time,
                # H4：断连兜底写入的半截回答，前端据此渲染「（已中断）」
                interrupted=bool(r.interrupted),
                # 0105：无图的行（user 行 / 改动前的存量行）两列均为 NULL → None
                chart_type=r.chart_type,
                chart_option=r.chart_option,
                # 0107：无表/无依据的行（user 行 / 改动前的存量行）两列均为 NULL → None
                table_option=r.table_option,
                visual_rationale=r.visual_rationale,
                # 2026-10-31：无计划的行（user 行 / 改动前的存量行）两列均为 NULL → None
                query_plan=r.query_plan,
                steps_snapshot=r.steps_snapshot,
                # L4 执行轨迹（2026-10-31）：无轨迹的行（user 行 / 非 L4 路径）为 NULL
                agent_trace=r.agent_trace,
                # 2026-12-04（历史引用锁定版本 + 位置）：引用随行带出，回放还原引用卡片。
                # 只对**assistant 行**取（与 sql 同口径）：该列按契约仅 doc_qa 的
                # assistant 行有值，chat 行 / user 行恒 NULL ⇒ 序列化后是 null。
                citations=r.citations if r.role == "assistant" else None,
                policy_fingerprint=(
                    r.policy_fingerprint if r.role == "assistant" else None
                ),
                # CHAT-02 V1.5.2：历史恢复的分析目标（服务端据执行号 + 证据重建；
                # 缺目标给显式 unavailableReason，不猜默认对象）。
                analysis_target=targets.get(r.id),
                # 2026-10-31：与实时路径调同一个纯函数，回放与屏幕同源。
                # 只对**多步**消息算：单步消息也落 1 元素快照（回放计划卡用），
                # 若也算，回放会同时画顶层图与报告块图 —— 同一张图出现两次。
                report_sections=(
                    buildReportSections(r.content or "", r.steps_snapshot)
                    if r.role == "assistant"
                    and isinstance(r.steps_snapshot, list)
                    and len(r.steps_snapshot) > 1
                    else None
                ) or None,
            )
            for r in rows
        ]
        return SessionMessagesResponse(session_id=sessionId, messages=msgs)

    async def deleteSessionHistory(
        self,
        session: AsyncSession,
        sessionId: str,
    ) -> int:
        """硬删除某 session 的所有相关数据，返回总删除行数。

        级联范围：session_message + session_token_usage + session_query_state。
        单事务三表 DELETE，任一失败抛异常回滚；正常完成返回 sum(实际删除行数)。

        controller 端按 0 判 404：意味着 session 在三表中均无数据（不存在）。

        实现细节：用 RETURNING 取实际删除的 id 数，避免依赖 cursor.rowcount
        （asyncpg 在某些版本上 DELETE rowcount 返回 -1，会让 service 误判 404）。
        """
        msg_result = await session.execute(
            delete(SessionMessage)
            .where(SessionMessage.session_id == sessionId)
            .returning(SessionMessage.id)
        )
        msg_ids = msg_result.scalars().all()

        usage_result = await session.execute(
            delete(SessionTokenUsage)
            .where(SessionTokenUsage.session_id == sessionId)
            .returning(SessionTokenUsage.id)
        )
        usage_ids = usage_result.scalars().all()

        qs_result = await session.execute(
            delete(SessionQueryState)
            .where(SessionQueryState.session_id == sessionId)
            .returning(SessionQueryState.id)
        )
        qs_ids = qs_result.scalars().all()

        await session.commit()

        msg_count = len(msg_ids)
        usage_count = len(usage_ids)
        qs_count = len(qs_ids)
        total = msg_count + usage_count + qs_count
        if total:
            logger.info(
                "删除会话历史: session=%s message=%d usage=%d query_state=%d",
                sessionId,
                msg_count,
                usage_count,
                qs_count,
            )
        return total

    async def buildExportPayload(
        self,
        session: AsyncSession,
        sessionId: str,
        *,
        messageId: int | None = None,
        user: CurrentUser | None = None,
    ) -> ChatExportPayload | None:
        """构建 PDF 导出的不可变 payload。

        行为约定：
        - ``messageId`` 为 None：导出该 session 的全部 user/assistant 消息，按 id ASC。
        - ``messageId`` 非 None：导出该 session 中 id == messageId 的 assistant
          消息 + 其紧邻的上一条 user 消息（按 created_time 升序）；若 messageId
          不属于该 session 抛 ValueError（controller 转 404）。
        - 返回 None 表示该 session 没有任何消息（无 markdown 可渲染）。

        元信息（model_name/tokens/cost）来自 ``session_token_usage`` 表：
        按 ``session_id + request_time <= assistant_message.created_time`` 取
        最近的 1 条；usage 与 message 无 FK 时序对齐启发式，精度受历史污染影响，
        PDF 注明「best-effort」由读者自行解读（不阻塞导出）。

        图表（0105）：``SessionMessage.chart_type`` / ``chart_option`` 随行带出，
        填充 ``ChatExportTurn`` 的同名字段。注意此处**只带结构不带图片**：真
        ECharts 类图需要前端在导出前离屏渲成 PNG 回传，由 controller 层把这批
        PNG 按 messageId 合进 payload（见 ``attachChartImages``）。
        """
        if messageId is not None:
            return await self._buildSingleTurnPayload(
                session, sessionId, messageId, user=user
            )
        return await self._buildFullSessionPayload(session, sessionId, user=user)

    async def _buildFullSessionPayload(
        self,
        session: AsyncSession,
        sessionId: str,
        *,
        user: CurrentUser | None = None,
    ) -> ChatExportPayload | None:
        """加载整 session 消息并按 user/assistant 交错配对。

        安全护栏：turns 数量 + 单条 content 字节数受 ``_MAX_TURNS_PER_EXPORT`` /
        ``_MAX_CONTENT_BYTES`` 限制，避免超大 session 触发 PDF 渲染 OOM（审查 HIGH-3）。
        超限内容截断并以 … 标记，便于阅读端识别。
        """
        stmt = (
            select(
                SessionMessage.id,
                SessionMessage.role,
                SessionMessage.content,
                SessionMessage.created_time,
                SessionMessage.sql_generated,
                SessionMessage.chart_type,      # 0105：图进导出
                SessionMessage.chart_option,
                # 2026-10-31（分节插图）：最终回答的分节块由 content + 快照现算
                SessionMessage.steps_snapshot,
                # P0-09 T02：引用型回答也要过可见性复核（文档失权 ⇒ 隔离）。
                SessionMessage.citations,
                # P1-03.T01：执行时权限指纹（J03 消费判据；user 行恒 NULL）。
                SessionMessage.policy_fingerprint,
                # 可见性求值需要（单步图表 / 明细表无法归因时按数据源绑定判断）。
                SessionMessage.table_option,
            )
            .where(SessionMessage.session_id == sessionId)
            .order_by(SessionMessage.id.asc())
        )
        rows = (await session.execute(stmt)).all()
        if not rows:
            return None

        hiddenIds = await self._hiddenAssistantIds(
            session, sessionId, user=user, rows=rows
        )
        turn_dict = self._pairMessagesToTurns(rows)
        # 仅取最近 N 轮，超出截断（按 created_time DESC 取，再 reverse 回 ASC）
        if len(turn_dict) > _MAX_TURNS_PER_EXPORT:
            turn_dict = turn_dict[-_MAX_TURNS_PER_EXPORT:]
        usage_map = await self._fetchUsageMetaByMessage(session, sessionId, [r.id for r in rows])

        turns = [
            self._turnFromRows(
                userRow,
                asst,
                usage_map.get(asst.id, {}),
                hidden=asst.id in hiddenIds,
            )
            for userRow, asst in turn_dict
        ]
        title = self._deriveTitle(turns)
        return ChatExportPayload(
            session_id=sessionId,
            title=title,
            generated_at=datetime.now(),
            turns=turns,
        )

    async def _buildSingleTurnPayload(
        self,
        session: AsyncSession,
        sessionId: str,
        messageId: int,
        *,
        user: CurrentUser | None = None,
    ) -> ChatExportPayload | None:
        """单条 assistant + 紧邻上一条 user。

        P0-09 T02：目标 assistant 若当前不可见（部分撤权 / 文档失权）⇒
        ``ValueError``（controller 转 404）——**不**交付一份只有占位正文的 PDF。
        """
        target_stmt = select(
            SessionMessage.id,
            SessionMessage.role,
            SessionMessage.content,
            SessionMessage.created_time,
            SessionMessage.sql_generated,
            SessionMessage.chart_type,      # 0105：图进导出
            SessionMessage.chart_option,
            SessionMessage.steps_snapshot,  # 2026-10-31：分节插图
            SessionMessage.citations,       # P0-09 T02：引用型回答可见性
            SessionMessage.table_option,    # P0-09 T02：可见性求值需要
            # P1-03.T02：执行时权限指纹（单条导出也要走同一条收窄判定）。
            SessionMessage.policy_fingerprint,
        ).where(
            and_(
                SessionMessage.session_id == sessionId,
                SessionMessage.id == messageId,
            )
        )
        target = (await session.execute(target_stmt)).first()
        if target is None:
            # messageId 不属于该 session，controller 转 404
            raise ValueError(f"message_id {messageId} 不属于 session {sessionId}")
        if target.role == "assistant":
            hiddenIds = await self._hiddenAssistantIds(
                session, sessionId, user=user, rows=[target]
            )
            if target.id in hiddenIds:
                # 内容已不可用 ⇒ 不交付（controller 转 404，detail 不回显内容）。
                raise ValueError(f"message_id {messageId} 当前不可导出")
        # 单条导出按"该 assistant + 上一条 user"展示；若 messageId 是 user 行，则只取自己
        if target.role == "user":
            asst_row = None
            user_row = target
        else:
            asst_row = target
            prev_stmt = (
                select(
                    SessionMessage.id,
                    SessionMessage.role,
                    SessionMessage.content,
                    SessionMessage.created_time,
                    SessionMessage.sql_generated,
                )
                .where(
                    and_(
                        SessionMessage.session_id == sessionId,
                        SessionMessage.role == "user",
                        SessionMessage.id < messageId,
                    )
                )
                .order_by(SessionMessage.id.desc())
                .limit(1)
            )
            user_row = (await session.execute(prev_stmt)).first()

        if asst_row is None:
            # 仅有 user 行，PDF 只展示该条问答的前半部分
            turns = [
                ChatExportTurn(
                    user_content=self._truncate(user_row.content) if user_row else "",
                    user_time=user_row.created_time if user_row else None,
                    assistant_content="（该 user 消息后无 assistant 回答）",
                    assistant_time=None,
                )
            ]
        else:
            usage_map = await self._fetchUsageMetaByMessage(session, sessionId, [asst_row.id])
            meta = usage_map.get(asst_row.id, {})
            turns = [self._turnFromRows(user_row, asst_row, meta)]
        title = self._deriveTitle(turns)
        return ChatExportPayload(
            session_id=sessionId,
            title=title,
            generated_at=datetime.now(),
            turns=turns,
        )

    def _turnFromRows(
        self,
        userRow: Any,
        asst: Any,
        usage: dict[str, Any],
        *,
        hidden: bool = False,
    ) -> ChatExportTurn:
        """一组 (user, assistant) 行 → 不可变轮次（含分节块与步骤图）。

        分节块用**截断后**的 content 现算：PDF 里印的就是这段文字，分节位置必须与
        实际排版一致（content 超 ``_MAX_CONTENT_BYTES`` 时两者才可能不同）。

        ``hidden=True``（P0-09 T02）：该回答当前不可见 ⇒ 正文替换为中性占位，
        SQL / 图表 / 分节图 / 数据表 / 用量全部清空 —— 导出的 PDF 与页面看到的
        可见集合一致（``/messages`` 同一占位文案）。
        """
        if hidden:
            return ChatExportTurn(
                user_content=self._truncate(userRow.content) if userRow is not None else "",
                user_time=userRow.created_time if userRow is not None else None,
                assistant_content=ISOLATED_HISTORY_CONTENT,
                assistant_time=asst.created_time,
                message_id=asst.id,
                sql=None,
                model_name=None,
                tokens_used=None,
                cost=None,
                chart_type=None,
                chart_option=None,
                report_sections=None,
                step_charts=(),
                table_option=None,
                hidden=True,
            )
        assistantContent = self._truncate(asst.content)
        reportSections = self._sectionsFor(assistantContent, asst.steps_snapshot)
        return ChatExportTurn(
            user_content=self._truncate(userRow.content) if userRow is not None else "",
            user_time=userRow.created_time if userRow is not None else None,
            assistant_content=assistantContent,
            assistant_time=asst.created_time,
            message_id=asst.id,          # 0105：位图按 id 对轮次
            sql=asst.sql_generated,
            model_name=usage.get("model_name"),
            tokens_used=usage.get("tokens_used"),
            cost=usage.get("cost"),
            # 0105：该轮回答的顶层图表负载（无图为 None）。PDF 里 table/kpi 由后端
            # 原生画，其余 kind 需要前端回传的 PNG（见 pdf_export_service）。
            chart_type=asst.chart_type,
            chart_option=asst.chart_option,
            # 2026-10-31（分节插图）：多步回答按分节块排版，图按步骤归属。
            report_sections=reportSections,
            step_charts=self._stepChartsFor(asst.steps_snapshot) if reportSections else (),
            # 顶层「数据表」（单步消息 UI 折叠面板同源）：取 1 元素快照的 tableOption
            table_option=self._topTableOption(asst.steps_snapshot),
            # V1.4 A03.03：该轮的文档引用（V1.3 缺口 G1：导出件整体丢弃引用）。
            # ⚠️ **被撤权隔离的轮次走 hidden 分支**（上面已 return）⇒ 这里只会
            # 拿到「当前可见」的引用，不会把失权引用印进 PDF。
            citations=self._exportableCitations(asst),
        )

    @staticmethod
    def _exportableCitations(asst: Any) -> list[dict] | None:
        """该轮的引用（可导出的那一部分）。

        ⚠️ 只保留**有资产键**的引用（没有 ``document_id`` 的引用无法回查原件
        ⇒ 印进 PDF 只会给出打不开的号）⇒ 形状与 ``export_citation_lines``
        的口径一致。
        """
        raw = getattr(asst, "citations", None)
        if not isinstance(raw, list):
            return None
        kept = [
            item
            for item in raw
            if isinstance(item, dict)
            and isinstance(item.get("document_id"), str)
            and item.get("document_id", "").strip()
        ]
        return kept or None

    async def _hiddenAssistantIds(
        self,
        session: AsyncSession,
        sessionId: str,
        *,
        user: CurrentUser | None,
        rows: list[Any],
    ) -> set[int]:
        """这批行里当前不可见的 assistant id（P0-09 T02 共用求值器）。

        ``user`` 缺省（内部调用 / 旧调用点）⇒ 不做逐条过滤（与 P0-08 C05 的
        「无身份不判」同口径）。
        """
        if user is None:
            return set()
        visibility = await HistoryVisibility.build(
            session, sessionId=sessionId, user=user
        )
        if visibility is None:
            return set()
        hidden: set[int] = set()
        for row in rows:
            if row.role != "assistant":
                continue
            if not await visibility.isVisible(
                MessageVisibilityInput(
                    role=row.role,
                    sql=row.sql_generated,
                    citations=row.citations,
                    chart_option=row.chart_option,
                    table_option=row.table_option,
                    steps_snapshot=row.steps_snapshot,
                    # P1-03.T02：同上——导出路径不得丢弃执行时指纹。
                    policy_fingerprint=row.policy_fingerprint,
                )
            ):
                hidden.add(row.id)
        return hidden

    @staticmethod
    def _topTableOption(steps: object) -> dict | None:
        """单步消息的顶层「数据表」负载（steps_snapshot[0].tableOption）。

        多步消息不走这里（分节路径由 ``_stepChartsFor`` 逐步携带）；
        TABLE/KPI 不附表（表已在 chartOption）⇒ None。
        """
        if not isinstance(steps, list) or len(steps) != 1 or not isinstance(steps[0], dict):
            return None
        tableOption = steps[0].get("tableOption")
        return tableOption if isinstance(tableOption, dict) else None

    @staticmethod
    def _sectionsFor(content: str, steps: object) -> list[dict] | None:
        """多步消息的分节块；单步/无快照/无可图步骤 → None（走旧渲染）。

        条件与回放 ``loadFullMessages`` 对齐：只对**多步**算。单步消息也落 1 元素
        快照，若也算分节，PDF 会同时画顶层图与分节图 —— 同一张图出现两次。
        """
        if not isinstance(steps, list) or len(steps) <= 1:
            return None
        return buildReportSections(content or "", steps) or None

    @staticmethod
    def _stepChartsFor(steps: object) -> tuple[ExportStepChart, ...]:
        """快照里有图的步骤 → 分节插图所需的图结构（判据复用 ``chartSteps``）。"""
        return tuple(
            ExportStepChart(
                step_index=item["stepIndex"],
                chart_type=item["chartType"],
                chart_option=item["chartOption"],
                table_option=item.get("tableOption"),
            )
            for item in chartSteps(steps if isinstance(steps, list) else None)
        )

    @staticmethod
    def _pairMessagesToTurns(
        rows: list[Any],
    ) -> list[tuple[Any, Any]]:
        """把按时间正序的 user/assistant 消息配对成 (user, assistant) 元组。

        规则：扫描每个 assistant 消息，把它与「最近一条出现在它之前的 user 消息」配对。
        若某 assistant 之前无 user（如会话首条就是 assistant），用空 user 配对。
        末尾未配对的 user 消息丢弃（按 chat 语义仅展示完整问答轮次）。
        """
        pairs: list[tuple[Any, Any]] = []
        last_user: Any = None
        for r in rows:
            if r.role == "user":
                last_user = r
            elif r.role == "assistant":
                empty_user_sentinel = type("EmptyUser", (), {"content": "", "created_time": None, "id": None})()
                pairs.append((last_user if last_user is not None else empty_user_sentinel, r))
                last_user = None  # 配对后清空，避免下一轮复用同一 user
        return pairs

    @staticmethod
    async def _fetchUsageMetaByMessage(
        session: AsyncSession,
        sessionId: str,
        assistantMessageIds: list[int],
    ) -> dict[int, dict[str, Any]]:
        """按 assistant message id 取最近一条 session_token_usage 元信息。

        时序匹配启发式：取 ``session_id`` 一致 + ``request_time <= message.created_time``
        的最近 1 条。message.id 与 usage 无 FK，按 id 区间模糊匹配：把每个 assistant
        message 的 created_time 与 usage 行配对，取时间最近且不晚于 message 的那条。
        """
        if not assistantMessageIds:
            return {}
        # 先取目标 messages 的 created_time
        msg_time_stmt = select(SessionMessage.id, SessionMessage.created_time).where(
            SessionMessage.id.in_(assistantMessageIds)
        )
        msg_times = {row.id: row.created_time for row in (await session.execute(msg_time_stmt)).all()}

        # 拉该 session 全部 usage 行（量级小，session 内通常 < 200 行）
        usage_stmt = (
            select(
                SessionTokenUsage.request_time,
                SessionTokenUsage.model_name,
                SessionTokenUsage.total_tokens,
                SessionTokenUsage.cost,
            )
            .where(SessionTokenUsage.session_id == sessionId)
            .order_by(SessionTokenUsage.request_time.desc())
        )
        usages = (await session.execute(usage_stmt)).all()
        out: dict[int, dict[str, Any]] = {}
        for msg_id, msg_time in msg_times.items():
            best = None
            for u in usages:
                if u.request_time <= msg_time:
                    best = u
                    break  # usages 已按 DESC，取第一个即最近
            if best is not None:
                out[msg_id] = {
                    "model_name": best.model_name,
                    "tokens_used": int(best.total_tokens or 0),
                    "cost": Decimal(str(best.cost or 0)),
                }
        return out

    @staticmethod
    def _deriveTitle(turns: list[ChatExportTurn]) -> str:
        """取首个 user 问题（前 40 字）作为文档标题，回退到 session_id。"""
        for turn in turns:
            text = (turn.user_content or "").strip().splitlines()[0] if turn.user_content else ""
            if text:
                return text[:40] + ("…" if len(text) > 40 else "")
        return "智能问答会话导出"

    @staticmethod
    def _truncate(content: str | None) -> str:
        """截断单条 content 至 ``_MAX_CONTENT_BYTES`` 字节，超限附 … 标记。

        按字符数（str len）粗算 ≈ 字节数（中文 UTF-8 多字节会高估），保证最坏
        情况不超 _MAX_CONTENT_BYTES * 3 字节，对 PDF 渲染足够安全。
        """
        if not content:
            return ""
        if len(content) <= _MAX_CONTENT_BYTES:
            return content
        return content[:_MAX_CONTENT_BYTES] + "…"