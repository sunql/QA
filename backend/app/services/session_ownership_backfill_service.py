"""会话归属回填 / 回退（P0-08 T04 / T08）。

设计要点：

- **预演只读**：``dryRun`` 不写任何表，只按会话去重分类并返回互斥计数。
- **只回填唯一且可信的创建审计**：``personal`` = 消息行归属唯一（服务端入口
  打标）或登记表已有唯一归属。``unknown``（有记录但无归属）、``conflict``
  （多个归属者）**保留隔离**，不自动认领。
- **组织归属需成员授权**：``organization`` 分类只登记、默认不自动落库
  （``authorizeOrganization`` 为显式开关；即使开启也需人工指定归属者，
  本包只留台账）。
- **批次 + 条件更新**：apply/rollback 每次都写批次台账；写入用
  ``change_version`` 条件更新，期间人工修订过的行标 ``conflict`` 不覆盖。
- **回退不恢复无主放行**：回退只撤销本批写入，守卫始终保持 P0-08 严格语义。

输出与证据只含脱敏 sessionId（sha256 前 12 位）与计数，不含用户名/正文。
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, distinct, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    SessionMessage,
    SessionOwnership,
    SessionOwnershipBackfillBatch,
    SessionOwnershipBackfillItem,
    SessionQueryState,
    SessionTokenUsage,
)
from app.models.rbac import User, UserOrganization
from app.services.session_ownership_service import (
    SOURCE_BACKFILL,
    hasAnySessionRecord,
)

CLASS_PERSONAL = "personal"
CLASS_ORGANIZATION = "organization"
CLASS_PUBLIC = "public"
CLASS_UNKNOWN = "unknown"
CLASS_CONFLICT = "conflict"

STATUS_APPLIED = "applied"
STATUS_SKIPPED = "skipped"
STATUS_REVERTED = "reverted"
STATUS_CONFLICT = "conflict"

MODE_DRY_RUN = "dry_run"
MODE_APPLY = "apply"
MODE_ROLLBACK = "rollback"

_CLASSES = (
    CLASS_PERSONAL,
    CLASS_ORGANIZATION,
    CLASS_PUBLIC,
    CLASS_UNKNOWN,
    CLASS_CONFLICT,
)


def maskSessionId(sessionId: str) -> str:
    """脱敏 sessionId（证据/日志只用这个，不落原文）。"""
    return hashlib.sha256(sessionId.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class SessionClass:
    """单个会话的分类结果（不写库）。"""

    sessionId: str
    classification: str
    assignedUserId: str | None
    auditReference: str | None
    organizationId: int | None = None
    previousUserId: str | None = None
    changeVersionBefore: int | None = None


@dataclass
class DryRunReport:
    counts: dict[str, int] = field(
        default_factory=lambda: {name: 0 for name in _CLASSES}
    )
    items: list[SessionClass] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def toEvidence(self) -> dict[str, Any]:
        """脱敏证据：只含计数与脱敏 id。"""
        return {
            "counts": dict(self.counts),
            "total": self.total,
            "sessions": [
                {
                    "sessionId": maskSessionId(item.sessionId),
                    "classification": item.classification,
                }
                for item in self.items
            ],
        }


async def _ownersOf(
    session: AsyncSession, sessionId: str
) -> tuple[set[str], int]:
    owners = set(
        (
            await session.execute(
                select(distinct(SessionMessage.user_id)).where(
                    SessionMessage.session_id == sessionId,
                    SessionMessage.user_id.is_not(None),
                )
            )
        ).scalars()
    )
    recordCount = int(
        (
            await session.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
        or 0
    )
    return {owner for owner in owners if owner}, recordCount


async def _commonOrganization(
    session: AsyncSession, owners: set[str]
) -> int | None:
    """owners 全部是同一组织成员时返回组织 id；否则 None。"""
    if not owners:
        return None
    rows = (
        await session.execute(
            select(User.username, UserOrganization.organization_id)
            .join(UserOrganization, UserOrganization.user_id == User.id)
            .where(User.username.in_(list(owners)))
        )
    ).all()
    orgsByOwner: dict[str, set[int]] = {}
    for username, orgId in rows:
        orgsByOwner.setdefault(username, set()).add(int(orgId))
    if set(orgsByOwner) != owners:
        return None
    common = set.intersection(*(orgsByOwner[name] for name in owners))
    return sorted(common)[0] if len(common) == 1 else None


async def _classifySession(
    session: AsyncSession, sessionId: str
) -> SessionClass | None:
    registry = (
        await session.execute(
            select(SessionOwnership).where(
                SessionOwnership.session_id == sessionId
            )
        )
    ).scalar_one_or_none()
    if registry is not None and registry.is_public:
        return SessionClass(
            sessionId=sessionId,
            classification=CLASS_PUBLIC,
            assignedUserId=None,
            auditReference="session_ownership.is_public",
            previousUserId=registry.user_id,
            changeVersionBefore=registry.change_version,
        )

    msgOwners, recordCount = await _ownersOf(session, sessionId)
    owners = set(msgOwners)
    if registry is not None and registry.user_id:
        owners.add(registry.user_id)

    if len(owners) > 1:
        organizationId = await _commonOrganization(session, owners)
        return SessionClass(
            sessionId=sessionId,
            classification=(
                CLASS_ORGANIZATION if organizationId is not None else CLASS_CONFLICT
            ),
            assignedUserId=None,
            auditReference=(
                f"organization:{organizationId}"
                if organizationId is not None
                else "session_message.user_id (multiple)"
            ),
            organizationId=organizationId,
            previousUserId=registry.user_id if registry is not None else None,
            changeVersionBefore=(
                registry.change_version if registry is not None else None
            ),
        )

    if len(owners) == 1:
        owner = next(iter(owners))
        return SessionClass(
            sessionId=sessionId,
            classification=CLASS_PERSONAL,
            assignedUserId=owner,
            auditReference=(
                "session_ownership.user_id"
                if registry is not None
                else "session_message.user_id"
            ),
            previousUserId=registry.user_id if registry is not None else None,
            changeVersionBefore=(
                registry.change_version if registry is not None else None
            ),
        )

    if recordCount > 0 or await hasAnySessionRecord(session, sessionId):
        return SessionClass(
            sessionId=sessionId,
            classification=CLASS_UNKNOWN,
            assignedUserId=None,
            auditReference="无唯一创建审计（记录存在但归属为空）",
            changeVersionBefore=(
                registry.change_version if registry is not None else None
            ),
        )
    return None


async def _allSessionIds(session: AsyncSession) -> list[str]:
    """所有需要分类的会话：消息行出现过的 ∪ 登记表已有的。"""
    ids: set[str] = set()
    for model in (
        SessionMessage,
        SessionTokenUsage,
        SessionQueryState,
        SessionOwnership,
    ):
        ids |= set(
            (await session.execute(select(distinct(model.session_id)))).scalars()
        )
    return sorted(ids)


async def dryRun(session: AsyncSession) -> DryRunReport:
    """只读预演：按会话去重分类，**不写任何表**。"""
    report = DryRunReport()
    for sessionId in await _allSessionIds(session):
        classified = await _classifySession(session, sessionId)
        if classified is None:
            continue
        report.counts[classified.classification] += 1
        report.items.append(classified)
    return report


async def _createBatch(
    session: AsyncSession,
    *,
    mode: str,
    operator: str | None,
    counts: dict[str, int],
    note: str | None = None,
) -> str:
    batchId = str(uuid.uuid4())
    session.add(
        SessionOwnershipBackfillBatch(
            batch_id=batchId,
            mode=mode,
            operator=operator,
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            counts=counts,
            note=note,
        )
    )
    return batchId


async def apply(
    session: AsyncSession,
    *,
    operator: str | None = None,
    authorizeOrganization: bool = False,
) -> dict[str, Any]:
    """按分类回填归属。仅 personal 自动落库；其余分类留隔离。"""
    report = await dryRun(session)
    batchId = await _createBatch(
        session,
        mode=MODE_APPLY,
        operator=operator,
        counts=report.counts,
        note="organization 需成员授权" if not authorizeOrganization else None,
    )
    applied = skipped = conflicts = 0

    for item in report.items:
        status = STATUS_SKIPPED
        assigned: str | None = None
        versionAfter: int | None = None

        if item.classification == CLASS_PERSONAL and item.assignedUserId:
            status, assigned, versionAfter, conflicts = await _applyPersonal(
                session, item, conflicts
            )
        if status == STATUS_APPLIED:
            applied += 1
        elif status != STATUS_CONFLICT:
            # conflict 已由 _applyPersonal 累加；其余未落库的都算 skipped。
            skipped += 1

        session.add(
            SessionOwnershipBackfillItem(
                batch_id=batchId,
                session_id=item.sessionId,
                classification=item.classification,
                previous_user_id=item.previousUserId,
                assigned_user_id=assigned or item.assignedUserId,
                audit_reference=item.auditReference,
                change_version_before=item.changeVersionBefore,
                change_version_after=versionAfter,
                status=status,
                applied_at=datetime.now(UTC) if status == STATUS_APPLIED else None,
            )
        )

    await session.commit()
    return {
        "batchId": batchId,
        "counts": report.counts,
        "applied": applied,
        "skipped": skipped,
        "conflict": conflicts,
    }


async def _applyPersonal(
    session: AsyncSession,
    item: SessionClass,
    conflicts: int,
) -> tuple[str, str | None, int | None, int]:
    """个人归属落库；返回 (status, assigned, versionAfter, conflicts)。"""
    assigned = item.assignedUserId
    if item.changeVersionBefore is None:
        stmt = (
            pg_insert(SessionOwnership)
            .values(
                session_id=item.sessionId,
                user_id=assigned,
                source=SOURCE_BACKFILL,
                is_public=False,
                change_version=1,
            )
            .on_conflict_do_nothing(index_elements=["session_id"])
            .returning(SessionOwnership.change_version)
        )
        inserted = (await session.execute(stmt)).scalar_one_or_none()
        if inserted is not None:
            return STATUS_APPLIED, assigned, int(inserted), conflicts
        # 并发写入抢先：若抢先者与本批目标不同 ⇒ 冲突，留复核。
        current = (
            await session.execute(
                select(SessionOwnership).where(
                    SessionOwnership.session_id == item.sessionId
                )
            )
        ).scalar_one_or_none()
        if current is None or current.user_id != assigned:
            return STATUS_CONFLICT, assigned, None, conflicts + 1
        return STATUS_SKIPPED, assigned, current.change_version, conflicts

    if item.previousUserId == assigned:
        # 已是目标归属：不产生变更版本，记 skipped。
        return STATUS_SKIPPED, assigned, item.changeVersionBefore, conflicts

    # 条件更新：版本未再变化才覆盖；否则期间有人工修订 ⇒ conflict。
    result = await session.execute(
        update(SessionOwnership)
        .where(
            SessionOwnership.session_id == item.sessionId,
            SessionOwnership.change_version == item.changeVersionBefore,
        )
        .values(
            user_id=assigned,
            source=SOURCE_BACKFILL,
            change_version=item.changeVersionBefore + 1,
            updated_time=datetime.now(UTC),
        )
        .returning(SessionOwnership.change_version)
    )
    versionAfter = result.scalar_one_or_none()
    if versionAfter is None:
        return STATUS_CONFLICT, assigned, None, conflicts + 1
    return STATUS_APPLIED, assigned, int(versionAfter), conflicts


async def rollback(
    session: AsyncSession,
    *,
    batchId: str,
    operator: str | None = None,
) -> dict[str, Any]:
    """按批次回退本批写入；期间被修订的行进入复核（不覆盖）。"""
    original = (
        await session.execute(
            select(SessionOwnershipBackfillBatch).where(
                SessionOwnershipBackfillBatch.batch_id == batchId
            )
        )
    ).scalar_one_or_none()
    if original is None or original.mode != MODE_APPLY:
        raise ValueError(f"批次 {batchId} 不是可回退的 apply 批次")

    items = (
        await session.execute(
            select(SessionOwnershipBackfillItem).where(
                SessionOwnershipBackfillItem.batch_id == batchId,
                SessionOwnershipBackfillItem.status == STATUS_APPLIED,
            )
        )
    ).scalars().all()

    rollbackBatchId = await _createBatch(
        session,
        mode=MODE_ROLLBACK,
        operator=operator,
        counts={"sourceBatch": int(original.id), "items": len(items)},
    )
    reverted = conflicts = skipped = 0
    for item in items:
        registry = (
            await session.execute(
                select(SessionOwnership).where(
                    SessionOwnership.session_id == item.session_id
                )
            )
        ).scalar_one_or_none()
        status = STATUS_SKIPPED
        if registry is not None:
            if (
                item.change_version_after is None
                or registry.change_version != item.change_version_after
                or registry.user_id != item.assigned_user_id
            ):
                status = STATUS_CONFLICT
            elif item.previous_user_id is None:
                await session.execute(
                    delete(SessionOwnership).where(
                        SessionOwnership.session_id == item.session_id,
                        SessionOwnership.change_version == item.change_version_after,
                    )
                )
                status = STATUS_REVERTED
            else:
                revertedId = (
                    await session.execute(
                        update(SessionOwnership)
                        .where(
                            SessionOwnership.session_id == item.session_id,
                            SessionOwnership.change_version
                            == item.change_version_after,
                        )
                        .values(
                            user_id=item.previous_user_id,
                            change_version=item.change_version_after + 1,
                            updated_time=datetime.now(UTC),
                        )
                        .returning(SessionOwnership.session_id)
                    )
                ).scalar_one_or_none()
                status = STATUS_REVERTED if revertedId else STATUS_CONFLICT

        reverted += status == STATUS_REVERTED
        conflicts += status == STATUS_CONFLICT
        skipped += status == STATUS_SKIPPED
        session.add(
            SessionOwnershipBackfillItem(
                batch_id=rollbackBatchId,
                session_id=item.session_id,
                classification=item.classification,
                previous_user_id=item.assigned_user_id,
                assigned_user_id=item.previous_user_id,
                audit_reference=f"rollback:{batchId}",
                change_version_before=item.change_version_after,
                change_version_after=None,
                status=status,
                applied_at=datetime.now(UTC) if status == STATUS_REVERTED else None,
            )
        )

    await session.commit()
    return {
        "batchId": rollbackBatchId,
        "sourceBatchId": batchId,
        "reverted": reverted,
        "conflict": conflicts,
        "skipped": skipped,
    }
