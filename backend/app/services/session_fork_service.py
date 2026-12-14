"""个人副本（P0-09 T03）：把**可读**会话复制成当前用户独立拥有的新会话。

任务书 T03 的口径：

> 按读、复制、更新、删除、续问区分授权。**续问生成个人副本**。

原实现把公共示例当成所有操作都放行 —— 任意登录用户可以直接在公共示例上续问
（等于往公共材料里写自己的内容）、甚至可以删掉它。收紧后公共示例只读；想接着
问就先 fork 出个人副本（本模块），后续写入都落在副本上，原件零改动。

复制边界（有意不复制的东西）：

- ``session_token_usage``：费用台账不是用户数据；复制会让同一份回答的成本
  在两个会话里各算一遍。
- ``session_query_state``：追问锚点（last_plan / last_sql / last_data）绑定源
  会话当时的权限上下文 —— 复制等于把旧授权结论带进一个全新会话。
- 执行遥测 ``routing_layer`` / ``latency_ms`` / ``token_cost_usd``：副本没有
  真的调用过模型，照抄会把「0 次调用」标成有调用。

P0-09 T02/V1.2 的两条硬约束（本模块负责）：

1. **复制前逐条过滤可见性**（``copyVisibleOnly``）：源会话里当前**不可见**的
   assistant 行（失权 / 收窄 / 文档失权）**不复制** —— 复制是把内容交付给
   用户的一道口子，与 `/messages`、PDF 导出必须**同一份可见集合**。
   不可见的行按 ``isolateUnverifiableHistory`` 的中性占位写入副本
   （正文占位 + SQL/图/引用/计划/步骤/trace 全清），与页面所见一致。
2. **副本写入与归属登记同一事务**（P0-09 T03 / X01）：此前先 commit 消息行、
   再用独立短会话登记归属 ⇒ 登记失败时**消息已落库**（孤立副本残留）。
   现在两条写放进调用方事务，失败整体回滚。

源会话只做 SELECT，不修改任何行。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import SessionMessage
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.session_ownership_service import (
    SOURCE_FORK,
    claimSessionOwnershipInSession,
)


async def forkSessionCopy(
    session: AsyncSession,
    *,
    sourceSessionId: str,
    ownerUserId: str,
    user: CurrentUser | None = None,
) -> dict[str, object]:
    """把 ``sourceSessionId`` 的消息复制为 ``ownerUserId`` 的新会话。

    返回 ``{"sessionId", "sourceSessionId", "copiedMessages"}``。
    源会话没有消息（或全部消息当前不可见）时 ``copiedMessages == 0`` 且**不**
    创建空副本 —— 调用方据此报 404，避免留下一个既无内容、又占用了用户会话
    列表的空壳。

    ``user`` 缺省（内部调用 / 无身份）⇒ 不做逐条可见性过滤（与
    ``_hiddenAssistantIds`` 的「无身份不判」同口径）。

    **原子性（P0-09 T03）**：消息副本与归属登记在**同一事务**内落库 ⇒ 任一
    失败整体回滚，不留孤立副本。
    """
    sourceRows = (
        (
            await session.execute(
                select(SessionMessage)
                .where(SessionMessage.session_id == sourceSessionId)
                .order_by(SessionMessage.id.asc())
            )
        )
        .scalars()
        .all()
    )
    if not sourceRows:
        return {
            "sessionId": None,
            "sourceSessionId": sourceSessionId,
            "copiedMessages": 0,
        }

    hiddenIds = await _hiddenAssistantIds(
        session, sourceSessionId, user=user, rows=sourceRows
    )
    copyableRows = [
        row for row in sourceRows if not (row.role == "assistant" and row.id in hiddenIds)
    ]
    if not copyableRows:
        # 全部消息当前不可见 ⇒ 受控无结果（不复制任何内容，也不建空副本）。
        return {
            "sessionId": None,
            "sourceSessionId": sourceSessionId,
            "copiedMessages": 0,
        }

    forkSessionId = f"fork-{uuid.uuid4().hex[:24]}"
    now = datetime.now(UTC)
    for row in copyableRows:
        hidden = row.id in hiddenIds
        session.add(
            SessionMessage(
                session_id=forkSessionId,
                role=row.role,
                # 不可见的回答 ⇒ 中性占位（与页面 / PDF 同一份可见集合）。
                content=(
                    ISOLATED_HISTORY_CONTENT
                    if hidden
                    else row.content
                ),
                question=row.question,
                # 不可见的回答不带 SQL / 图 / 表 / 引用 / 计划 / 步骤 / trace。
                sql_generated=None if hidden else row.sql_generated,
                channel=row.channel,
                citations=None if hidden else row.citations,
                user_id=ownerUserId,
                # 副本没有执行过模型 / SQL ⇒ 遥测一律清空（见模块 docstring）。
                routing_layer=None,
                latency_ms=None,
                token_cost_usd=None,
                interrupted=row.interrupted,
                chart_type=None if hidden else row.chart_type,
                chart_option=None if hidden else row.chart_option,
                table_option=None if hidden else row.table_option,
                visual_rationale=None if hidden else row.visual_rationale,
                query_plan=None if hidden else row.query_plan,
                steps_snapshot=None if hidden else row.steps_snapshot,
                agent_trace=None if hidden else row.agent_trace,
                # P1-03.T02：副本继承**执行时**权限快照（原行没重新执行过，
                # 快照说的仍是同一批结果当初是在什么范围下算出来的）。
                # 不继承 ⇒ 副本静默丢掉范围证据（恒为 unknown）。
                # 注：今天这是**语义正确性**而非行为变更 —— 副本不复制
                # session_query_state ⇒ 无数据源归因 ⇒ 副本里的数据回答本就
                # 整条隔离（见 /fork 路由 docstring）；继承快照是为了副本
                # 归因一旦补上时不丢证据。
                policy_fingerprint=row.policy_fingerprint,
                policy_version=row.policy_version,
                policy_assets=row.policy_assets,
                created_time=now,
                updated_time=now,
            )
        )
    # 归属登记与消息写入**同一事务**（P0-09 T03 / X01）：登记失败 ⇒ 整体回滚，
    # 不留「有消息无归属」的孤立副本。
    await claimSessionOwnershipInSession(
        session, forkSessionId, ownerUserId, source=SOURCE_FORK
    )
    await session.commit()
    return {
        "sessionId": forkSessionId,
        "sourceSessionId": sourceSessionId,
        "copiedMessages": len(copyableRows),
    }


async def _hiddenAssistantIds(
    session: AsyncSession,
    sessionId: str,
    *,
    user: CurrentUser | None,
    rows: list[SessionMessage],
) -> set[int]:
    """这批行里当前**不可见**的 assistant id（与读端点同一求值器）。

    复用 ``HistoryVisibility``（``/messages``、PDF 导出、续问上下文共用）⇒
    复制与页面所见**同一份可见集合**；``user`` 缺省 ⇒ 不判（无身份不判）。
    """
    if user is None:
        return set()
    from app.services.history_visibility import (
        HistoryVisibility,
        MessageVisibilityInput,
    )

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
                policy_fingerprint=row.policy_fingerprint,
            )
        ):
            hidden.add(row.id)
    return hidden
