"""R4 · 草稿发布后的**治理对象投影**与**可逆关系恢复**（无迁移）。

为什么需要它
------------
INT-02 初版把 ``CLASS``/``PROPERTY`` 只写进 ``semantic_release.manifest_json``、
把 ``SEMANTIC_RELATION`` 写到 ``ontology_relation`` ⇒ 两条缺口：
1. 同批新建类不能作为语义关系端点（关系表 FK 需要类行存在）；
2. 关系不在 manifest 里，回滚副本无法撤销/恢复关系变化。

本模块做两件事（**不新增表 / 不新增投影目标**）：
- **发布投影**：按依赖顺序把同批 ``CLASS`` 写进 ``ontology_class``（先类后关系），
  再落 `SEMANTIC_RELATION`；把 class/relation 的**可逆差异**记入
  ``audit_log``（``entity_type = RELEASE_GOVERNANCE_DIFF``，绑定 releaseId）。
- **回滚恢复**：读取新于目标版本的可逆差异并**倒序求逆**（先校验当前生效版本与
  当前权威关系/类状态，冲突即拒绝，禁止覆盖他批后续变更或外部直写），在同一事务
  内恢复 ``ontology_class`` / ``ontology_relation``，并为恢复副本记录投影与差异。

⚠️ 关系恢复只处理语义关系与类；``PROPERTY`` 仍只进 semantic manifest（沿用 INT-02
原约定，见 ``test_三入口同一草稿组经同一审批发布`` 的治理工作副本断言）。
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import AuditLog, OntologyClass, OntologyRelation
from app.services.audit_service import AuditService
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    ResolvedDraftItem,
)
from app.services.knowledge.draft_semantic_relation import (
    findLiveClass,
    findRelationByTriple,
    relationTypeText,
)

#: 可逆治理差异审计实体（entity_id = semantic_release.id）。
GOVERNANCE_DIFF_ENTITY = "RELEASE_GOVERNANCE_DIFF"

#: 恢复冲突码。
CODE_ROLLBACK_CONFLICT = "RELATION_RECOVERY_CONFLICT"
CODE_ROLLBACK_NEWER = "ROLLBACK_BLOCKED_BY_NEWER_RELEASE"

RelationKey = tuple[str, str, str]
_CLASS_STATE_FIELDS = (
    "className",
    "classAlias",
    "description",
    "sourceTable",
    "objectType",
    "objectOwner",
    "parentClassName",
)


def relationKeyOf(
    sourceClassName: str | None,
    targetClassName: str | None,
    relationType: str | None,
) -> str:
    return f"{sourceClassName or '?'}|{targetClassName or '?'}|{relationType or '?'}"


def _keyTuple(item: dict[str, Any]) -> RelationKey:
    return (
        str(item.get("sourceClassName") or ""),
        str(item.get("targetClassName") or ""),
        str(item.get("relationType") or ""),
    )


async def snapshotClassStates(
    session: AsyncSession, names: Iterable[str]
) -> dict[str, dict[str, Any]]:
    """按类名快照**活类**状态（用于差异/校验）。"""
    wanted = sorted({str(n) for n in names if n})
    if not wanted:
        return {}
    rows = (
        await session.execute(
            select(OntologyClass)
            .where(
                OntologyClass.class_name.in_(wanted),
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.id.desc())
        )
    ).scalars().all()
    classNames = {
        c.id: c.class_name
        for c in (
            await session.execute(select(OntologyClass))
        ).scalars().all()
    }
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.class_name in result:
            continue
        result[row.class_name] = {
            "className": row.class_name,
            "classAlias": row.class_alias,
            "description": row.description,
            "sourceTable": row.source_table,
            "objectType": row.object_type,
            "objectOwner": row.object_owner,
            "parentClassName": (
                classNames.get(row.parent_class_id) if row.parent_class_id else None
            ),
        }
    return result


async def snapshotLiveRelations(session: AsyncSession) -> dict[RelationKey, dict[str, Any]]:
    """快照全部语义关系（按三元组名键）。"""
    classNames = {
        c.id: c.class_name
        for c in (await session.execute(select(OntologyClass))).scalars().all()
    }
    rows = (await session.execute(select(OntologyRelation))).scalars().all()
    result: dict[RelationKey, dict[str, Any]] = {}
    for row in rows:
        source = classNames.get(row.source_class_id)
        target = classNames.get(row.target_class_id)
        if source is None or target is None:
            continue
        key = (source, target, relationTypeText(row.relation_type))
        result[key] = {
            "sourceClassName": source,
            "targetClassName": target,
            "relationType": key[2],
            "description": row.description,
        }
    return result


def diffRelationStates(
    before: dict[RelationKey, dict[str, Any]],
    after: dict[RelationKey, dict[str, Any]],
) -> list[dict[str, Any]]:
    """关系状态差异（CREATE / UPDATE / DELETE，带 before / after 快照）。"""
    items: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        b, a = before.get(key), after.get(key)
        if b is not None and a is not None and b.get("description") == a.get("description"):
            continue
        if b is None and a is not None:
            operation = OPERATION_CREATE
        elif b is not None and a is None:
            operation = OPERATION_DELETE
        else:
            operation = OPERATION_UPDATE
        state = a or b or {}
        items.append(
            {
                "kind": KIND_SEMANTIC_RELATION,
                "operation": operation,
                "sourceClassName": key[0],
                "targetClassName": key[1],
                "relationType": key[2],
                "description": state.get("description"),
                "before": b,
                "after": a,
            }
        )
    return items


def diffClassStates(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """类状态差异（按类名；CREATE / UPDATE / DELETE）。"""
    items: list[dict[str, Any]] = []
    for name in sorted(set(before) | set(after)):
        b, a = before.get(name), after.get(name)
        if b == a:
            continue
        if b is None and a is not None:
            operation = OPERATION_CREATE
        elif b is not None and a is None:
            operation = OPERATION_DELETE
        else:
            operation = OPERATION_UPDATE
        items.append(
            {
                "kind": KIND_CLASS,
                "operation": operation,
                "className": name,
                "before": b,
                "after": a,
            }
        )
    return items


def relationDiffAsResolvedItems(diff: list[dict[str, Any]]) -> list[ResolvedDraftItem]:
    """把可逆关系差异转成 ResolvedDraftItem（仅用于摘要/对象键对账）。"""
    result: list[ResolvedDraftItem] = []
    for item in diff:
        source = str(item.get("sourceClassName") or "")
        target = str(item.get("targetClassName") or "")
        relType = str(item.get("relationType") or "")
        description = item.get("description")
        payload: dict[str, Any] = {
            "sourceClassName": source,
            "targetClassName": target,
            "relationType": relType,
        }
        if description is not None:
            payload["description"] = description
        result.append(
            ResolvedDraftItem(
                kind=KIND_SEMANTIC_RELATION,
                operation=str(item.get("operation") or ""),
                payload=payload,
                targetId=None,
                relationId=None,
                sourceClassName=source,
                targetClassName=target,
                relationType=relType,
            )
        )
    return result


async def _parentClassByName(
    session: AsyncSession, name: str | None
) -> int | None:
    if not name:
        return None
    parent = await findLiveClass(session, name)
    if parent is None:
        raise ValidationError(
            f"父类 {name!r} 不存在或已删除",
            details={"code": "MISSING_REFERENCE"},
        )
    return parent.id


async def _applyClassPayload(
    session: AsyncSession, cls: OntologyClass, payload: dict[str, Any]
) -> None:
    mapping = {
        "classAlias": "class_alias",
        "description": "description",
        "sourceTable": "source_table",
        "objectType": "object_type",
        "objectOwner": "object_owner",
    }
    for payloadKey, attr in mapping.items():
        if payloadKey in payload:
            setattr(cls, attr, payload[payloadKey])
    if "parentClassName" in payload:
        cls.parent_class_id = await _parentClassByName(
            session, payload.get("parentClassName")
        )


def _orderClassCreates(items: list[ResolvedDraftItem]) -> list[ResolvedDraftItem]:
    """CREATE 类按父先子后排序（批内依赖；缺失/环拒绝）。"""
    ordered: list[ResolvedDraftItem] = []
    pending = list(items)
    while pending:
        progressed = False
        deferred: list[ResolvedDraftItem] = []
        for item in pending:
            parentName = item.payload.get("parentClassName")
            batchNames = {i.className for i in pending}
            if parentName and parentName in batchNames and parentName != item.className:
                deferred.append(item)
                continue
            ordered.append(item)
            progressed = True
        if not progressed:
            raise ValidationError(
                "同批新建类存在循环继承或父类未定义",
                details={"code": "CYCLIC_INHERITANCE"},
            )
        pending = deferred
    return ordered


async def materializeClasses(
    session: AsyncSession,
    items: list[ResolvedDraftItem],
    *,
    actor: str | None = None,
) -> None:
    """把 CLASS 草稿项按依赖顺序落 ``ontology_class``（幂等 upsert/更新/软删）。"""
    creates = [i for i in items if i.operation == OPERATION_CREATE]
    others = [i for i in items if i.operation != OPERATION_CREATE]
    for item in _orderClassCreates(creates) + others:
        className = item.className or str(item.payload.get("className") or "").strip()
        if not className:
            raise ValidationError(
                "类草稿缺少 className", details={"code": "MISSING_REFERENCE"}
            )
        if item.operation == OPERATION_DELETE:
            cls = await session.get(OntologyClass, item.targetId) if item.targetId else None
            if cls is None:
                cls = await findLiveClass(session, className)
            if cls is not None and cls.valid_to is None:
                cls.valid_to = datetime.now(UTC)
                await session.flush()
            continue
        cls = await findLiveClass(session, className)
        if cls is None:
            cls = OntologyClass(
                class_name=className,
                created_by=actor,
                version=1,
                valid_from=datetime.now(UTC),
                valid_to=None,
            )
            session.add(cls)
        await _applyClassPayload(session, cls, item.payload)
        await session.flush()


async def _findAnyClassByName(
    session: AsyncSession, name: str
) -> OntologyClass | None:
    """按名找类（活类优先；回滚删除关系时类可能已软删，仍要能找到墓碑类行）。"""
    rows = (
        await session.execute(
            select(OntologyClass)
            .where(OntologyClass.class_name == name)
            .order_by(OntologyClass.id.desc())
        )
    ).scalars().all()
    live = next((row for row in rows if row.valid_to is None), None)
    return live or (rows[0] if rows else None)


async def applyRelationDiff(
    session: AsyncSession,
    diff: list[dict[str, Any]],
    *,
    actor: str | None = None,
) -> None:
    """按三元组幂等应用关系差异（CREATE/UPDATE = upsert；DELETE = no-op if absent）。"""
    for item in diff:
        source, target, relType = _keyTuple(item)
        operation = item.get("operation")
        if operation == OPERATION_DELETE:
            sourceClass = await _findAnyClassByName(session, source)
            targetClass = await _findAnyClassByName(session, target)
            if sourceClass is None or targetClass is None:
                continue
            existing = await findRelationByTriple(
                session,
                sourceClassId=sourceClass.id,
                targetClassId=targetClass.id,
                relationType=relType,
            )
            if existing is not None:
                await session.delete(existing)
                await session.flush()
            continue
        sourceClass = await findLiveClass(session, source)
        targetClass = await findLiveClass(session, target)
        if sourceClass is None or targetClass is None:
            raise ValidationError(
                f"语义关系端点类不存在或已删除：{source} → {target}",
                details={"code": "UNKNOWN_CLASS"},
            )
        existing = await findRelationByTriple(
            session,
            sourceClassId=sourceClass.id,
            targetClassId=targetClass.id,
            relationType=relType,
        )
        after = item.get("after")
        description = (
            after.get("description")
            if isinstance(after, dict) and "description" in after
            else item.get("description")
        )
        if existing is None:
            session.add(
                OntologyRelation(
                    source_class_id=sourceClass.id,
                    target_class_id=targetClass.id,
                    relation_type=relType,
                    description=description,
                    created_by=actor,
                )
            )
            await session.flush()
        elif existing.description != description:
            existing.description = description
            await session.flush()


async def recordGovernanceDiff(
    session: AsyncSession,
    *,
    releaseId: int,
    beforeClasses: dict[str, dict[str, Any]],
    afterClasses: dict[str, dict[str, Any]],
    beforeRelations: dict[RelationKey, dict[str, Any]],
    afterRelations: dict[RelationKey, dict[str, Any]],
    actor: str | None,
) -> dict[str, Any] | None:
    """记录一次发布/恢复的**可逆治理差异**（无差异不写）。"""
    classDiff = diffClassStates(beforeClasses, afterClasses)
    relationDiff = diffRelationStates(beforeRelations, afterRelations)
    if not classDiff and not relationDiff:
        return None
    payload = {
        "releaseId": releaseId,
        "classDiff": classDiff,
        "relationDiff": relationDiff,
        "relationsAfter": list(
            sorted(afterRelations.values(), key=lambda r: _keyTuple(r))
        ),
    }
    await AuditService().record(
        session,
        entity_type=GOVERNANCE_DIFF_ENTITY,
        entity_id=releaseId,
        action="CREATE",
        actor=actor or "system",
        after=payload,
    )
    await session.flush()
    return payload


async def loadGovernanceDiff(
    session: AsyncSession, releaseId: int
) -> dict[str, Any] | None:
    row = (
        await session.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == GOVERNANCE_DIFF_ENTITY,
                AuditLog.entity_id == releaseId,
                AuditLog.action == "CREATE",
            )
            .order_by(AuditLog.id.desc())
            .limit(1)
        )
    ).scalars().first()
    if row is None or not isinstance(row.after_json, dict):
        return None
    return dict(row.after_json)


async def loadGovernanceDiffsAfter(
    session: AsyncSession, releaseId: int
) -> list[tuple[int, dict[str, Any]]]:
    """取 releaseId 之后（按 release id 倒序）的全部可逆治理差异。"""
    rows = (
        await session.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == GOVERNANCE_DIFF_ENTITY,
                AuditLog.entity_id > releaseId,
                AuditLog.action == "CREATE",
            )
            .order_by(AuditLog.entity_id.desc(), AuditLog.id.desc())
        )
    ).scalars().all()
    seen: dict[int, dict[str, Any]] = {}
    for row in rows:
        if row.entity_id is None or not isinstance(row.after_json, dict):
            continue
        if row.entity_id not in seen:
            seen[row.entity_id] = dict(row.after_json)
    return sorted(seen.items(), key=lambda pair: pair[0], reverse=True)


async def loadPublishedGovernanceItems(
    session: AsyncSession, releaseId: int
) -> list[ResolvedDraftItem]:
    """回放兜底：按 release 回查已发布的 CLASS / SEMANTIC_RELATION 草稿项。"""
    rows = (
        await session.execute(
            select(KnowledgeDraftChange)
            .where(
                KnowledgeDraftChange.release_id == releaseId,
                KnowledgeDraftChange.status == "PUBLISHED",
                KnowledgeDraftChange.target_kind.in_(
                    (KIND_CLASS, KIND_SEMANTIC_RELATION)
                ),
            )
            .order_by(KnowledgeDraftChange.item_order)
        )
    ).scalars().all()
    result: list[ResolvedDraftItem] = []
    for row in rows:
        payload = dict(row.payload or {})
        if row.target_kind == KIND_CLASS:
            className = payload.get("className")
            if not className and row.target_id:
                cls = await session.get(OntologyClass, row.target_id)
                className = cls.class_name if cls is not None else None
            result.append(
                ResolvedDraftItem(
                    kind=KIND_CLASS,
                    operation=row.operation,
                    payload=payload,
                    targetId=row.target_id,
                    className=str(className) if className else None,
                )
            )
            continue
        source = payload.get("sourceClassName")
        target = payload.get("targetClassName")
        relType = payload.get("relationType")
        if (not source or not target or not relType) and row.target_id:
            relation = await session.get(OntologyRelation, row.target_id)
            if relation is not None:
                src = await session.get(OntologyClass, relation.source_class_id)
                tgt = await session.get(OntologyClass, relation.target_class_id)
                source = source or (src.class_name if src is not None else None)
                target = target or (tgt.class_name if tgt is not None else None)
                relType = relType or relationTypeText(relation.relation_type)
        result.append(
            ResolvedDraftItem(
                kind=KIND_SEMANTIC_RELATION,
                operation=row.operation,
                payload=payload,
                targetId=row.target_id,
                relationId=row.target_id if row.operation != OPERATION_CREATE else None,
                sourceClassName=str(source) if source else None,
                targetClassName=str(target) if target else None,
                relationType=str(relType) if relType else None,
            )
        )
    return result




__all__ = [
    "CODE_ROLLBACK_CONFLICT",
    "CODE_ROLLBACK_NEWER",
    "GOVERNANCE_DIFF_ENTITY",
    "RelationKey",
    "applyRelationDiff",
    "diffClassStates",
    "diffRelationStates",
    "loadGovernanceDiff",
    "loadGovernanceDiffsAfter",
    "loadPublishedGovernanceItems",
    "materializeClasses",
    "recordGovernanceDiff",
    "relationDiffAsResolvedItems",
    "relationKeyOf",
    "snapshotClassStates",
    "snapshotLiveRelations",
]
