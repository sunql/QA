"""语义关系（``ontology_relation``）草稿项的**校验 / 解析 / 落库**（V1.5.2 INT-02）。

为什么单独一个模块
------------------
语义关系（本体「类 × 类」语义连线）与**文档知识关联**
（``DOCUMENT_RELATION`` ⇒ ``document_entity_relation``）是**两种不同的数据类型**：

- 知识关联：文档 ↔ 业务实体/本体对象，带**有效期窗口**（0225/0226）；
- 语义关系：类 ↔ 类，按 ``(sourceClass, targetClass, relationType)`` 三元组唯一，
  **没有有效期列**，也不在 ``semantic_release.manifest_json`` 里。

本模块只负责语义关系草稿项的**校验**、**解析**与**幂等落库**（发布 / 投影重放共用）。
纯校验结果以 :class:`SemanticRelationIssue` 返回 ⇒ 统一预检（``draft_preflight``）
与草稿服务（``draft_change_service``）拿到的是**同一份问题码**（不建第二套口径）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NoReturn

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ClassRelationType
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import OntologyClass, OntologyRelation
from app.services.knowledge.draft_batch_context import BatchContext
from app.services.knowledge.draft_manifest import (
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    DraftPayloadError,
    ResolvedDraftItem,
    validatePayload,
)

#: 语义关系类型白名单（单点事实源 = ``ClassRelationType`` 枚举）。
SEMANTIC_RELATION_TYPES: frozenset[str] = frozenset(
    rel.value for rel in ClassRelationType
)

#: 问题码（与画布 / 模板预检同形 ⇒ 三个消费方一套提示文案）。
ISSUE_UNKNOWN_CLASS = "UNKNOWN_CLASS"
ISSUE_MISSING_REFERENCE = "MISSING_REFERENCE"
ISSUE_SELF_RELATION = "SELF_RELATION"
ISSUE_INVALID_RELATION_TYPE = "INVALID_RELATION_TYPE"
ISSUE_DUPLICATE_CODE = "DUPLICATE_CODE"
ISSUE_TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
ISSUE_INVALID_PAYLOAD = "INVALID_PAYLOAD"
ISSUE_INVALID_OPERATION = "INVALID_OPERATION"

#: 对象键前缀（投影对账 / 撤销定位用）。
OBJECT_KEY_PREFIX = "semantic_relation"


@dataclass(frozen=True, slots=True)
class SemanticRelationIssue:
    """一条语义关系校验问题（不可变）。"""

    code: str
    message: str
    field: str | None = None
    fixHint: str | None = None
    severity: str = "error"
    details: dict[str, Any] | None = None


def relationTypeText(value: Any) -> str:
    """把 ``ClassRelationType`` / 字符串统一成字符串值。"""
    if isinstance(value, ClassRelationType):
        return value.value
    return str(value)


def semanticRelationObjectKey(
    sourceClassName: str | None,
    targetClassName: str | None,
    relationType: str | None,
) -> str:
    """语义关系的稳定对象键（跨环境可复算 ⇒ 投影对账 / 证据用）。"""
    return (
        f"{OBJECT_KEY_PREFIX}:"
        f"{sourceClassName or '?'}->{targetClassName or '?'}:{relationType or '?'}"
    )


async def findLiveClass(
    session: AsyncSession, className: str | None
) -> OntologyClass | None:
    """按类名找**活类**（未软删墓碑）；找不到返回 ``None``。"""
    if not className:
        return None
    return (
        await session.execute(
            select(OntologyClass)
            .where(
                OntologyClass.class_name == className,
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.id.desc())
            .limit(1)
        )
    ).scalars().first()


async def findRelationByTriple(
    session: AsyncSession,
    *,
    sourceClassId: int,
    targetClassId: int,
    relationType: str,
) -> OntologyRelation | None:
    """按三元组查既有语义关系（唯一约束同口径）。"""
    return (
        await session.execute(
            select(OntologyRelation).where(
                OntologyRelation.source_class_id == sourceClassId,
                OntologyRelation.target_class_id == targetClassId,
                OntologyRelation.relation_type == relationType,
            )
        )
    ).scalars().first()


async def validateSemanticRelationItem(
    session: AsyncSession,
    *,
    operation: str,
    targetId: int | None,
    payload: dict[str, Any],
    seenTriples: set[tuple[str, str, str]] | None = None,
    batchContext: BatchContext | None = None,
) -> tuple[ResolvedDraftItem | None, list[SemanticRelationIssue]]:
    """校验并解析一条语义关系草稿项（**只读**）。

    Args:
        session: 数据库会话。
        operation: ``CREATE`` / ``UPDATE`` / ``DELETE``。
        targetId: ``ontology_relation.id``（``CREATE`` 时为空）。
        payload: 候选内容。
        seenTriples: 同批已出现的 ``(sourceClassName, targetClassName, relationType)``
            （批内重复也要拦）；``None`` ⇒ 不检查批内重复。

    Returns:
        ``(resolved, issues)``：无问题 ⇒ ``issues`` 为空且 ``resolved`` 非空。
    """
    issues: list[SemanticRelationIssue] = []
    try:
        validatePayload(KIND_SEMANTIC_RELATION, payload, operation=operation)
    except DraftPayloadError as exc:
        return None, [
            SemanticRelationIssue(
                code=ISSUE_INVALID_PAYLOAD,
                message=str(exc),
                field="payload",
                fixHint="只允许接口契约列出的字段（参见 draft-contract.json）",
            )
        ]
    if operation not in (OPERATION_CREATE, OPERATION_UPDATE, OPERATION_DELETE):
        return None, [
            SemanticRelationIssue(
                code=ISSUE_INVALID_OPERATION,
                message=f"未知的变更类型：{operation}",
                field="operation",
            )
        ]
    if operation == OPERATION_CREATE:
        resolved = await _checkCreate(
            session,
            payload=payload,
            seenTriples=seenTriples,
            issues=issues,
            batchContext=batchContext,
        )
        return (resolved if not issues else None), issues
    resolved = await _checkExisting(
        session,
        operation=operation,
        targetId=targetId,
        payload=payload,
        issues=issues,
    )
    return (resolved if not issues else None), issues


async def _checkCreate(
    session: AsyncSession,
    *,
    payload: dict[str, Any],
    seenTriples: set[tuple[str, str, str]] | None,
    issues: list[SemanticRelationIssue],
    batchContext: BatchContext | None = None,
) -> ResolvedDraftItem | None:
    """``CREATE`` 校验：端点引用 / 自环 / 关系类型 / 三元组重复。

    同批新建类（``batchContext.newClasses``）可作端点；四类拒绝：重复 /
    缺失 / 跨域 / 歧义（见 ``draft_batch_context``）。
    """
    sourceName = _text(payload.get("sourceClassName"))
    targetName = _text(payload.get("targetClassName"))
    relationType = _text(payload.get("relationType"))
    for key, value in (
        ("sourceClassName", sourceName),
        ("targetClassName", targetName),
        ("relationType", relationType),
    ):
        if not value:
            issues.append(
                SemanticRelationIssue(
                    code=ISSUE_MISSING_REFERENCE,
                    message=f"新建语义关系必须给出 {key}",
                    field=key,
                    fixHint="补齐端点类名与关系类型（CLASS × CLASS 语义关系）",
                )
            )
    if issues:
        return None
    assert sourceName and targetName and relationType
    if relationType not in SEMANTIC_RELATION_TYPES:
        issues.append(
            SemanticRelationIssue(
                code=ISSUE_INVALID_RELATION_TYPE,
                message=f"不支持的语义关系类型：{relationType}",
                field="relationType",
                fixHint=f"可用类型：{'、'.join(sorted(SEMANTIC_RELATION_TYPES))}",
            )
        )
    if sourceName == targetName:
        issues.append(
            SemanticRelationIssue(
                code=ISSUE_SELF_RELATION,
                message="源类与目标类不能相同（语义关系必须是两个不同类之间）",
                field="targetClassName",
                fixHint="换一个不同的目标类",
            )
        )
    sourceClass, sourceIssue = await _resolveEndpoint(
        session, sourceName, batchContext, field="sourceClassName", role="起点"
    )
    targetClass, targetIssue = await _resolveEndpoint(
        session, targetName, batchContext, field="targetClassName", role="终点"
    )
    if sourceIssue is not None:
        issues.append(sourceIssue)
    if targetIssue is not None:
        issues.append(targetIssue)
    if (
        sourceName != targetName
        and sourceClass is not None
        and targetClass is not None
        and sourceClass.id == targetClass.id
    ):
        issues.append(
            SemanticRelationIssue(
                code=ISSUE_SELF_RELATION,
                message="源类与目标类不能相同（语义关系必须是两个不同类之间）",
                field="targetClassName",
                fixHint="换一个不同的目标类",
            )
        )
    triple = (sourceName, targetName, relationType)
    inBatch = seenTriples is not None and triple in seenTriples
    if inBatch:
        issues.append(
            SemanticRelationIssue(
                code=ISSUE_DUPLICATE_CODE,
                message=(
                    f"语义关系 {sourceName} → {targetName}（{relationType}）"
                    "已存在（同批重复）"
                ),
                field="relationType",
                fixHint="改关系类型或方向，或删除同批重复项",
            )
        )
    elif seenTriples is not None:
        seenTriples.add(triple)
    if sourceClass is not None and targetClass is not None:
        existing = await findRelationByTriple(
            session,
            sourceClassId=sourceClass.id,
            targetClassId=targetClass.id,
            relationType=relationType,
        )
        if existing is not None:
            issues.append(
                SemanticRelationIssue(
                    code=ISSUE_DUPLICATE_CODE,
                    message=(
                        f"语义关系 {sourceName} → {targetName}（{relationType}）已存在"
                    ),
                    field="relationType",
                    fixHint="改关系类型或方向，或删除既有关系后再建",
                    details={"relationId": existing.id},
                )
            )
    if issues:
        return None
    return ResolvedDraftItem(
        kind=KIND_SEMANTIC_RELATION,
        operation=OPERATION_CREATE,
        payload=dict(payload),
        targetId=None,
        relationId=None,
        sourceClassName=sourceName,
        targetClassName=targetName,
        relationType=relationType,
    )


async def _resolveEndpoint(
    session: AsyncSession,
    name: str,
    batchContext: BatchContext | None,
    *,
    field: str,
    role: str,
) -> tuple[OntologyClass | None, SemanticRelationIssue | None]:
    """解析关系端点：活类 → 同批新建类 → 细分类错误（歧义/跨域/缺失）。"""
    if batchContext is not None and name in batchContext.ambiguous_classes:
        return None, SemanticRelationIssue(
            code="AMBIGUOUS_KEY",
            message=f"类 {name!r} 存在多条同名活类（歧义引用）",
            field=field,
            fixHint="先清理同名活类（保留唯一活版本）后再引用",
        )
    live = await findLiveClass(session, name)
    if live is not None:
        return live, None
    if batchContext is not None and batchContext.hasBatchClass(name):
        return None, None
    batchIssue = (
        batchContext.classRefIssue(
            name, field=field, itemOrder=None, targetKind=KIND_SEMANTIC_RELATION
        )
        if batchContext is not None
        else None
    )
    if batchIssue is not None:
        return None, SemanticRelationIssue(
            code=batchIssue.code,
            message=batchIssue.message,
            field=field,
            fixHint=batchIssue.fixHint,
            details=batchIssue.details,
        )
    return None, SemanticRelationIssue(
        code=ISSUE_UNKNOWN_CLASS,
        message=f"语义关系{role}类 {name!r} 不存在或已删除",
        field=field,
        fixHint="先在本体页创建该类，或把新建类并入同一草稿批次",
    )


async def _checkExisting(
    session: AsyncSession,
    *,
    operation: str,
    targetId: int | None,
    payload: dict[str, Any],
    issues: list[SemanticRelationIssue],
) -> ResolvedDraftItem | None:
    """``UPDATE`` / ``DELETE`` 校验：目标行必须存在，解析端点类名。"""
    relation = await session.get(OntologyRelation, targetId) if targetId else None
    if relation is None:
        issues.append(
            SemanticRelationIssue(
                code=ISSUE_TARGET_NOT_FOUND,
                message=f"语义关系 id={targetId} 不存在",
                field="targetId",
                fixHint="刷新后选择当前存在的语义关系",
            )
        )
        return None
    sourceClassName, targetClassName = await _classNames(
        session, relation.source_class_id, relation.target_class_id
    )
    return ResolvedDraftItem(
        kind=KIND_SEMANTIC_RELATION,
        operation=operation,
        payload=dict(payload),
        targetId=relation.id,
        relationId=relation.id,
        sourceClassName=sourceClassName,
        targetClassName=targetClassName,
        relationType=relationTypeText(relation.relation_type),
    )


async def _classNames(
    session: AsyncSession, sourceClassId: int, targetClassId: int
) -> tuple[str | None, str | None]:
    source = await session.get(OntologyClass, sourceClassId)
    target = await session.get(OntologyClass, targetClassId)
    return (
        source.class_name if source is not None else None,
        target.class_name if target is not None else None,
    )


def raiseForSemanticIssue(issue: SemanticRelationIssue) -> NoReturn:
    """把校验问题转成领域异常（带机器可读 ``details.code``）。"""
    details: dict[str, Any] = {"code": issue.code}
    if issue.details:
        details.update(issue.details)
    if issue.code == ISSUE_TARGET_NOT_FOUND:
        raise NotFoundError(issue.message, details=details)
    if issue.code in (
        ISSUE_DUPLICATE_CODE,
        "AMBIGUOUS_KEY",
        "CROSS_DOMAIN_REFERENCE",
    ):
        raise ConflictError(issue.message, details=details)
    raise ValidationError(issue.message, details=details)


async def applySemanticRelationItem(
    session: AsyncSession,
    item: ResolvedDraftItem,
    *,
    actor: str | None = None,
) -> str:
    """**幂等**落库一条语义关系草稿项（发布 / 投影重放共用）。

    返回该对象项的对象键（对账用）。重复执行得到同一终态（不重复插入 /
    删除不存在的行不报错）⇒ 「重放不重复」。
    """
    if item.operation == OPERATION_CREATE:
        return await _applyCreate(session, item, actor=actor)
    relation = await session.get(
        OntologyRelation, item.relationId or item.targetId
    )
    key = semanticRelationObjectKey(
        item.sourceClassName, item.targetClassName, item.relationType
    )
    if item.operation == OPERATION_DELETE:
        if relation is not None:
            await session.delete(relation)
            await session.flush()
        return key
    if relation is None:
        raise ValidationError(
            f"语义关系 id={item.relationId or item.targetId} 不存在，无法重放 UPDATE",
            details={"code": ISSUE_TARGET_NOT_FOUND},
        )
    if "description" in item.payload:
        description = item.payload.get("description")
        if relation.description != description:
            relation.description = description
            await session.flush()
    return key


async def _applyCreate(
    session: AsyncSession,
    item: ResolvedDraftItem,
    *,
    actor: str | None,
) -> str:
    sourceName = item.sourceClassName or _text(item.payload.get("sourceClassName"))
    targetName = item.targetClassName or _text(item.payload.get("targetClassName"))
    relationType = item.relationType or _text(item.payload.get("relationType"))
    sourceClass = await findLiveClass(session, sourceName)
    targetClass = await findLiveClass(session, targetName)
    if sourceClass is None or targetClass is None:
        raise ValidationError(
            f"语义关系端点类不存在或已删除：{sourceName} → {targetName}",
            details={"code": ISSUE_UNKNOWN_CLASS},
        )
    if sourceClass.id == targetClass.id:
        raise ValidationError(
            "源类与目标类不能相同", details={"code": ISSUE_SELF_RELATION}
        )
    if relationType not in SEMANTIC_RELATION_TYPES:
        raise ValidationError(
            f"不支持的语义关系类型：{relationType}",
            details={"code": ISSUE_INVALID_RELATION_TYPE},
        )
    key = semanticRelationObjectKey(sourceName, targetName, relationType)
    existing = await findRelationByTriple(
        session,
        sourceClassId=sourceClass.id,
        targetClassId=targetClass.id,
        relationType=relationType,
    )
    if existing is None:
        session.add(
            OntologyRelation(
                source_class_id=sourceClass.id,
                target_class_id=targetClass.id,
                relation_type=relationType,
                description=item.payload.get("description"),
                created_by=actor,
            )
        )
        await session.flush()
        return key
    if "description" in item.payload and existing.description != item.payload.get("description"):
        existing.description = item.payload.get("description")
        await session.flush()
    return key


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


__all__ = [
    "ISSUE_DUPLICATE_CODE",
    "ISSUE_INVALID_OPERATION",
    "ISSUE_INVALID_PAYLOAD",
    "ISSUE_INVALID_RELATION_TYPE",
    "ISSUE_MISSING_REFERENCE",
    "ISSUE_SELF_RELATION",
    "ISSUE_TARGET_NOT_FOUND",
    "ISSUE_UNKNOWN_CLASS",
    "OBJECT_KEY_PREFIX",
    "SEMANTIC_RELATION_TYPES",
    "SemanticRelationIssue",
    "applySemanticRelationItem",
    "findLiveClass",
    "findRelationByTriple",
    "raiseForSemanticIssue",
    "relationTypeText",
    "semanticRelationObjectKey",
    "validateSemanticRelationItem",
]
