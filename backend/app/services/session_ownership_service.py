"""会话归属事实解析 + 原子认领（P0-08）。

归属事实源按以下优先级合并：

1. ``session_ownership`` 登记表（新会话原子认领 / 批次回填 / 公共示例）；
2. ``session_message.user_id`` 并集（0047 起由服务端写入口打标）。

两者**取并集**而不是简单覆盖：登记表说属 A、历史行里却出现 B 的标记，
说明该会话已被跨用户注入过内容 → 视为归属冲突，读/写一律拒绝（admin 除外）。
这是 P0-08「不把历史未知所有者自动指定为当前访问者」的落点。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    AnalysisHypothesis,
    Nl2sqlWikiTrace,
    SessionMessage,
    SessionOwnership,
    SessionQueryState,
    SessionTokenUsage,
)
from app.infrastructure.database import getSessionFactory

SOURCE_CLAIM = "claim"
SOURCE_BACKFILL = "backfill"
SOURCE_PUBLIC = "public"
#: 用户从可读会话（公共示例 / 本人会话）复制出的个人副本（P0-09 T03）。
SOURCE_FORK = "fork"


@dataclass(frozen=True)
class SessionOwnershipFacts:
    """某会话的归属事实快照。"""

    owners: frozenset[str]
    registry_owner: str | None
    is_public: bool
    has_records: bool

    @property
    def isConflicting(self) -> bool:
        return len(self.owners) > 1

    @property
    def isUnowned(self) -> bool:
        return self.has_records and not self.owners


async def loadSessionOwnershipFacts(
    session: AsyncSession, sessionId: str
) -> SessionOwnershipFacts:
    """读取登记表 + 消息行的归属并集（只读）。"""
    registry = (
        await session.execute(
            select(SessionOwnership).where(
                SessionOwnership.session_id == sessionId
            )
        )
    ).scalar_one_or_none()
    msgOwnerRows = (
        await session.execute(
            select(SessionMessage.user_id).where(
                SessionMessage.session_id == sessionId,
                SessionMessage.user_id.is_not(None),
            )
        )
    ).scalars()
    msgOwners = {owner for owner in msgOwnerRows if owner}

    # 「有记录」不只算消息正文：费用台账与追问锚点同样是按 sessionId 暴露的
    # 内容。仅存在 usage / query_state 的会话无法解析所有者 ⇒ 视为历史无主，
    # 隔离而不是 fail-open（否则拿到 sessionId 就能读别人的成本/上下文）。
    hasRecords = await hasAnySessionRecord(session, sessionId)

    owners = set(msgOwners)
    if registry is not None and registry.user_id:
        owners.add(registry.user_id)
    return SessionOwnershipFacts(
        owners=frozenset(owners),
        registry_owner=registry.user_id if registry is not None else None,
        is_public=bool(registry is not None and registry.is_public),
        has_records=hasRecords,
    )


async def hasAnySessionRecord(session: AsyncSession, sessionId: str) -> bool:
    """该 sessionId 在 消息 / 费用 / 查询状态 / 假设 / Wiki 轨迹任一表中是否有行。

    「有记录」不只算消息正文：费用台账、追问锚点、分析假设、NL2SQL→Wiki 轨迹
    都是**按 sessionId 暴露的内容**（各自有读端点的口径），仅存在这些行的会话
    无法解析所有者 ⇒ 视为历史无主（隔离 + 管理员访问审计），而不是 fail-open。
    """
    for model in (
        SessionMessage,
        SessionTokenUsage,
        SessionQueryState,
        AnalysisHypothesis,
        Nl2sqlWikiTrace,
    ):
        count = (
            await session.execute(
                select(func.count())
                .select_from(model)
                .where(model.session_id == sessionId)
            )
        ).scalar_one()
        if int(count or 0) > 0:
            return True
    return False


async def claimSessionOwnership(
    sessionId: str,
    userId: str,
    *,
    source: str = SOURCE_CLAIM,
    isPublic: bool = False,
) -> str:
    """为一个**尚无归属**的新会话原子认领，返回最终归属者。

    用独立短会话 + ``INSERT .. ON CONFLICT (session_id) DO NOTHING``：
    - 并发两个用户同时首次访问同一 sessionId 时，只有一个 INSERT 命中，
      另一个回读登记表得到对方归属 ⇒ 调用方拒绝，**只产生一个归属**；
    - 独立会话便于立即 commit，不污染请求事务；冲突时不会顺带提交请求数据。
    """
    factory = getSessionFactory()
    async with factory() as ownSession:
        inserted = await claimSessionOwnershipInSession(
            ownSession,
            sessionId,
            userId,
            source=source,
            isPublic=isPublic,
        )
        await ownSession.commit()
        return inserted


async def claimSessionOwnershipInSession(
    session: AsyncSession,
    sessionId: str,
    userId: str,
    *,
    source: str = SOURCE_CLAIM,
    isPublic: bool = False,
) -> str:
    """在**调用方事务内**登记归属（调用方负责 commit）——P0-09 T03 原子性。

    复制（fork）这类「写入内容 + 登记归属」必须**同一事务**：此前 fork 先 commit
    消息行、再用独立短会话登记归属 ⇒ 登记失败时**消息已落库**（孤立副本残留）。
    本函数让调用方把两条写放进一个事务 ⇒ 失败即整体回滚。

    并发语义与 :func:`claimSessionOwnership` 一致（``ON CONFLICT DO NOTHING`` +
    回读既有归属）；差别仅在于**不自行 commit**。
    """
    stmt = (
        pg_insert(SessionOwnership)
        .values(
            session_id=sessionId,
            user_id=userId,
            source=source,
            is_public=isPublic,
            change_version=1,
        )
        .on_conflict_do_nothing(index_elements=["session_id"])
        .returning(SessionOwnership.session_id)
    )
    inserted = (await session.execute(stmt)).scalar_one_or_none()
    if inserted is not None:
        return userId
    row = (
        await session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == sessionId)
        )
    ).scalar_one_or_none()
    if row is None:
        # 极端竞态：INSERT 未命中但随后读不到行（理论不可达；让调用方
        # 走一次完整重读，而不是在这里猜测归属）。
        raise RuntimeError(f"会话归属登记失败: {sessionId}")
    return row.user_id
