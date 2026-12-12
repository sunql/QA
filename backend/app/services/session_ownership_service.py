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
    SessionMessage,
    SessionOwnership,
    SessionQueryState,
    SessionTokenUsage,
)
from app.infrastructure.database import getSessionFactory

SOURCE_CLAIM = "claim"
SOURCE_BACKFILL = "backfill"
SOURCE_PUBLIC = "public"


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
    """该 sessionId 在 消息 / 费用 / 查询状态任一表中是否有行。"""
    for model in (SessionMessage, SessionTokenUsage, SessionQueryState):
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
        inserted = (await ownSession.execute(stmt)).scalar_one_or_none()
        await ownSession.commit()
        if inserted is not None:
            return userId
        row = (
            await ownSession.execute(
                select(SessionOwnership).where(
                    SessionOwnership.session_id == sessionId
                )
            )
        ).scalar_one_or_none()
        if row is None:
            # 极端竞态：INSERT 未命中但随后读不到行（理论不可达；让调用方
            # 走一次完整重读，而不是在这里猜测归属）。
            raise RuntimeError(f"会话归属登记失败: {sessionId}")
        return row.user_id


async def registerExistingMessageOwners(
    session: AsyncSession, sessionId: str, userId: str
) -> None:
    """把已有 ``session_message.user_id`` 明确归属的会话登记进登记表。

    仅当登记表无行、且消息行归属**唯一**时调用；用于新会话首次写入后补登记，
    让后续回填/回退有稳定的版本锚点。幂等：ON CONFLICT DO NOTHING。
    """
    factory = getSessionFactory()
    async with factory() as ownSession:
        stmt = (
            pg_insert(SessionOwnership)
            .values(
                session_id=sessionId,
                user_id=userId,
                source=SOURCE_CLAIM,
                is_public=False,
                change_version=1,
            )
            .on_conflict_do_nothing(index_elements=["session_id"])
        )
        await ownSession.execute(stmt)
        await ownSession.commit()
