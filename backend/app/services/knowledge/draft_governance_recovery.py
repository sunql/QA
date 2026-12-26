"""R4 · 回滚时的**治理可逆恢复**（计划/校验/应用）。

从 ``draft_governance_projection`` 拆出：回滚先校验当前版本（直接前驱）与当前
权威关系/类状态，再倒序求逆并在回滚事务内应用（先恢复/更新类 → 关系 → 软删类），
任何冲突 409 零写入；不覆盖他批后续变更 / 外部直写。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError
from app.domain.models import OntologyClass
from app.services.knowledge.draft_governance_projection import (
    _CLASS_STATE_FIELDS,
    CODE_ROLLBACK_CONFLICT,
    CODE_ROLLBACK_NEWER,
    RelationKey,
    _applyClassPayload,
    _keyTuple,
    applyRelationDiff,
    diffClassStates,
    diffRelationStates,
    loadGovernanceDiffsAfter,
    recordGovernanceDiff,
    relationKeyOf,
    snapshotClassStates,
    snapshotLiveRelations,
)
from app.services.knowledge.draft_manifest import (
    OPERATION_CREATE,
    OPERATION_DELETE,
    OPERATION_UPDATE,
)
from app.services.knowledge.draft_semantic_relation import findLiveClass


@dataclass(frozen=True, slots=True)
class RestorationPlan:
    """回滚时的治理恢复计划（当前状态 → 目标历史状态）。"""

    relationDiff: tuple[dict[str, Any], ...] = ()
    classDiff: tuple[dict[str, Any], ...] = ()
    touchedClasses: frozenset[str] = frozenset()
    beforeClasses: tuple[tuple[str, dict[str, Any]], ...] = ()
    beforeRelations: tuple[tuple[RelationKey, dict[str, Any]], ...] = ()

    @property
    def hasChanges(self) -> bool:
        return bool(self.relationDiff or self.classDiff)


def _relationMatches(current: dict[str, Any] | None, expected: dict[str, Any] | None) -> bool:
    if current is None or expected is None:
        return current is expected
    return (
        current.get("description") == expected.get("description")
        and _keyTuple(current) == _keyTuple(expected)
    )


def _classMatches(current: dict[str, Any] | None, expected: dict[str, Any] | None) -> bool:
    if current is None or expected is None:
        return current is expected
    return all(current.get(field) == expected.get(field) for field in _CLASS_STATE_FIELDS)


async def planRollbackRestoration(
    session: AsyncSession,
    *,
    sourceReleaseId: int,
    currentActiveId: int | None,
    currentActiveBaseReleaseId: int | None,
) -> RestorationPlan:
    """计算回滚到 source 的治理恢复计划（先校验，不写库）。"""
    diffs = await loadGovernanceDiffsAfter(session, sourceReleaseId)
    if not diffs:
        return RestorationPlan()
    if (
        currentActiveId is not None
        and currentActiveId != sourceReleaseId
        and currentActiveBaseReleaseId != sourceReleaseId
    ):
        raise ConflictError(
            "当前生效版本存在其他批次的后续变更（不是目标版本的直接后继），"
            "禁止覆盖",
            details={
                "code": CODE_ROLLBACK_NEWER,
                "sourceReleaseId": sourceReleaseId,
                "currentActiveReleaseId": currentActiveId,
                "currentBaseReleaseId": currentActiveBaseReleaseId,
            },
        )
    currentRelations = await snapshotLiveRelations(session)
    latestPayload = diffs[0][1]
    recordedAfter = latestPayload.get("relationsAfter")
    if isinstance(recordedAfter, list):
        recordedMap = {
            _keyTuple(item): dict(item)
            for item in recordedAfter
            if isinstance(item, dict)
        }
        if recordedMap != currentRelations:
            raise ConflictError(
                "当前权威关系与最后版本的记录不一致（可能被其他写入修改），禁止覆盖",
                details={"code": CODE_ROLLBACK_CONFLICT},
            )
    touchedClasses = {
        str(item.get("className"))
        for _, payload in diffs
        for item in payload.get("classDiff", [])
        if isinstance(item, dict) and item.get("className")
    }
    currentClasses = await snapshotClassStates(session, touchedClasses)
    targetRelations = dict(currentRelations)
    targetClasses = dict(currentClasses)
    for _releaseId, payload in diffs:
        for item in reversed(payload.get("relationDiff", [])):
            if not isinstance(item, dict):
                continue
            key = _keyTuple(item)
            operation = item.get("operation")
            current = targetRelations.get(key)
            if operation == OPERATION_CREATE:
                if current is None or not _relationMatches(current, item.get("after")):
                    raise ConflictError(
                        "关系恢复校验失败：当前关系状态与版本记录不一致",
                        details={
                            "code": CODE_ROLLBACK_CONFLICT,
                            "relationKey": relationKeyOf(*key),
                        },
                    )
                targetRelations.pop(key)
            elif operation == OPERATION_DELETE:
                if current is not None:
                    raise ConflictError(
                        "关系恢复校验失败：待恢复删除的关系仍存在且与记录不一致",
                        details={
                            "code": CODE_ROLLBACK_CONFLICT,
                            "relationKey": relationKeyOf(*key),
                        },
                    )
                before = item.get("before")
                if not isinstance(before, dict):
                    raise ConflictError(
                        "关系恢复校验失败：缺少删除前快照",
                        details={"code": CODE_ROLLBACK_CONFLICT},
                    )
                targetRelations[key] = dict(before)
            elif operation == OPERATION_UPDATE:
                if current is None or not _relationMatches(current, item.get("after")):
                    raise ConflictError(
                        "关系恢复校验失败：待恢复修改的关系与记录不一致",
                        details={
                            "code": CODE_ROLLBACK_CONFLICT,
                            "relationKey": relationKeyOf(*key),
                        },
                    )
                before = item.get("before")
                if not isinstance(before, dict):
                    raise ConflictError(
                        "关系恢复校验失败：缺少修改前快照",
                        details={"code": CODE_ROLLBACK_CONFLICT},
                    )
                targetRelations[key] = dict(before)
        for item in reversed(payload.get("classDiff", [])):
            if not isinstance(item, dict):
                continue
            name = str(item.get("className") or "")
            operation = item.get("operation")
            current = targetClasses.get(name)
            if operation == OPERATION_CREATE:
                if current is None or not _classMatches(current, item.get("after")):
                    raise ConflictError(
                        "类恢复校验失败：当前类状态与版本记录不一致",
                        details={"code": CODE_ROLLBACK_CONFLICT, "className": name},
                    )
                targetClasses.pop(name)
            elif operation == OPERATION_DELETE:
                if current is not None:
                    raise ConflictError(
                        "类恢复校验失败：待恢复的类仍存在",
                        details={"code": CODE_ROLLBACK_CONFLICT, "className": name},
                    )
                before = item.get("before")
                if isinstance(before, dict):
                    targetClasses[name] = dict(before)
            elif operation == OPERATION_UPDATE:
                if current is None or not _classMatches(current, item.get("after")):
                    raise ConflictError(
                        "类恢复校验失败：当前类状态与版本记录不一致",
                        details={"code": CODE_ROLLBACK_CONFLICT, "className": name},
                    )
                before = item.get("before")
                if isinstance(before, dict):
                    targetClasses[name] = dict(before)
    return RestorationPlan(
        relationDiff=tuple(diffRelationStates(currentRelations, targetRelations)),
        classDiff=tuple(diffClassStates(currentClasses, targetClasses)),
        touchedClasses=frozenset(touchedClasses),
        beforeClasses=tuple(sorted(currentClasses.items())),
        beforeRelations=tuple(sorted(currentRelations.items())),
    )


async def _applyClassRestoreItem(
    session: AsyncSession, item: dict[str, Any], actor: str | None
) -> None:
    name = str(item.get("className") or "")
    after = item.get("after")
    state = after if isinstance(after, dict) else {}
    cls = await findLiveClass(session, name)
    if cls is None:
        tombstone = (
            await session.execute(
                select(OntologyClass)
                .where(OntologyClass.class_name == name)
                .order_by(OntologyClass.id.desc())
                .limit(1)
            )
        ).scalars().first()
        if tombstone is not None:
            cls = tombstone
            cls.valid_to = None
        else:
            cls = OntologyClass(
                class_name=name,
                created_by=actor,
                version=1,
                valid_from=datetime.now(UTC),
                valid_to=None,
            )
            session.add(cls)
    await _applyClassPayload(
        session,
        cls,
        {
            "classAlias": state.get("classAlias"),
            "description": state.get("description"),
            "sourceTable": state.get("sourceTable"),
            "objectType": state.get("objectType"),
            "objectOwner": state.get("objectOwner"),
            "parentClassName": state.get("parentClassName"),
        },
    )
    await session.flush()


async def _softDeleteClass(session: AsyncSession, name: str) -> None:
    cls = await findLiveClass(session, name)
    if cls is not None and cls.valid_to is None:
        cls.valid_to = datetime.now(UTC)
        await session.flush()


def _restoreFirst(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """类恢复先建/更新、后软删（父先子后由 payload 依赖顺序尽量满足）。"""
    restores = [i for i in items if i.get("operation") != OPERATION_DELETE]
    deletes = [i for i in items if i.get("operation") == OPERATION_DELETE]
    ordered: list[dict[str, Any]] = []
    pending = list(restores)
    while pending:
        names = {str(i.get("className")) for i in pending}
        picked = [
            i
            for i in pending
            if not (
                isinstance(i.get("after"), dict)
                and i["after"].get("parentClassName") in names
                and i["after"].get("parentClassName") != i.get("className")
            )
        ]
        if not picked:
            picked = [pending[0]]
        for item in picked:
            pending.remove(item)
            ordered.append(item)
    return ordered + deletes


async def applyRollbackRestoration(
    session: AsyncSession,
    plan: RestorationPlan,
    *,
    releaseId: int,
    actor: str | None,
) -> dict[str, Any] | None:
    """在回滚事务内应用恢复计划（先恢复/更新类 → 关系 → 软删类），记录可逆差异。"""
    if not plan.hasChanges:
        return None
    beforeClasses = dict(plan.beforeClasses)
    beforeRelations = dict(plan.beforeRelations)
    orderedClasses = _restoreFirst(list(plan.classDiff))
    restoreClasses = [i for i in orderedClasses if i.get("operation") != OPERATION_DELETE]
    deleteClasses = [i for i in orderedClasses if i.get("operation") == OPERATION_DELETE]
    for item in restoreClasses:
        await _applyClassRestoreItem(session, item, actor)
    await applyRelationDiff(session, list(plan.relationDiff), actor=actor)
    for item in deleteClasses:
        await _softDeleteClass(session, str(item.get("className") or ""))
    afterClasses = await snapshotClassStates(session, plan.touchedClasses)
    afterRelations = await snapshotLiveRelations(session)
    return await recordGovernanceDiff(
        session,
        releaseId=releaseId,
        beforeClasses=beforeClasses,
        afterClasses=afterClasses,
        beforeRelations=beforeRelations,
        afterRelations=afterRelations,
        actor=actor,
    )


__all__ = [
    "CODE_ROLLBACK_CONFLICT",
    "CODE_ROLLBACK_NEWER",
    "RestorationPlan",
    "applyRollbackRestoration",
    "planRollbackRestoration",
]
