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

源会话只做 SELECT，不修改任何行。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionMessage
from app.services.session_ownership_service import SOURCE_FORK, claimSessionOwnership


async def forkSessionCopy(
    session: AsyncSession,
    *,
    sourceSessionId: str,
    ownerUserId: str,
) -> dict[str, object]:
    """把 ``sourceSessionId`` 的消息复制为 ``ownerUserId`` 的新会话。

    返回 ``{"sessionId", "sourceSessionId", "copiedMessages"}``。
    源会话没有消息时 ``copiedMessages == 0`` 且**不**创建空副本 —— 调用方据
    此报 404，避免留下一个既无内容、又占用了用户会话列表的空壳。

    消息副本写调用方会话并在本函数内 commit；归属登记走独立短会话
    （``claimSessionOwnership``，与其它写入口同一条路径）。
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

    forkSessionId = f"fork-{uuid.uuid4().hex[:24]}"
    now = datetime.now(UTC)
    for row in sourceRows:
        session.add(
            SessionMessage(
                session_id=forkSessionId,
                role=row.role,
                content=row.content,
                question=row.question,
                sql_generated=row.sql_generated,
                channel=row.channel,
                citations=row.citations,
                user_id=ownerUserId,
                # 副本没有执行过模型 / SQL ⇒ 遥测一律清空（见模块 docstring）。
                routing_layer=None,
                latency_ms=None,
                token_cost_usd=None,
                interrupted=row.interrupted,
                chart_type=row.chart_type,
                chart_option=row.chart_option,
                table_option=row.table_option,
                visual_rationale=row.visual_rationale,
                query_plan=row.query_plan,
                steps_snapshot=row.steps_snapshot,
                agent_trace=row.agent_trace,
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
    await session.commit()
    # 先落内容再登记归属：登记失败时消息行的 user_id 仍是 ownerUserId，
    # 归属事实（登记表 ∪ 消息行）照样解析为当前用户。
    await claimSessionOwnership(forkSessionId, ownerUserId, source=SOURCE_FORK)
    return {
        "sessionId": forkSessionId,
        "sourceSessionId": sourceSessionId,
        "copiedMessages": len(sourceRows),
    }
