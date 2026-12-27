"""统一草稿预检（V1.5.2 INT-02）：**三个消费方拿到同一份问题码**。

消费方：ONT-07 画布、ONT-09 导入确认、ONT-08 AI 建模采纳。
本模块只读（不写库、不提交），输出结构与 ONT-07/ONT-09 的
``TemplateIssue`` / ``CanvasIssue`` **同形**（``code/message/severity/field/fixHint``）。

协议版本 :data:`PREFLIGHT_PROTOCOL_VERSION` 随 ``draft-contract.json`` 交付。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyClass,
    OntologyProperty,
)
from app.services.knowledge.draft_batch_context import (
    CODE_AMBIGUOUS,
    CODE_CROSS_DOMAIN,
    BatchContext,
    analyzeDraftBatch,
)
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_DOCUMENT_RELATION,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    DraftPayloadError,
    validatePayload,
)
from app.services.knowledge.draft_semantic_relation import (
    SemanticRelationIssue,
    validateSemanticRelationItem,
)
from app.services.knowledge.relation_validity import (
    intervalsOverlap,
    prepareRelationValidityWindow,
)

#: 预检协议版本（与 draft-contract.json 同源）。
PREFLIGHT_PROTOCOL_VERSION = "v152-int02/1.0"

#: 统一问题码（跨三个消费方）。
CODE_UNKNOWN_KIND = "UNKNOWN_KIND"
CODE_INVALID_OPERATION = "INVALID_OPERATION"
CODE_INVALID_PAYLOAD = "INVALID_PAYLOAD"
CODE_UNKNOWN_CLASS = "UNKNOWN_CLASS"
CODE_UNKNOWN_PROPERTY = "UNKNOWN_PROPERTY"
CODE_MISSING_REFERENCE = "MISSING_REFERENCE"
CODE_TARGET_NOT_FOUND = "TARGET_NOT_FOUND"
CODE_DUPLICATE_CODE = "DUPLICATE_CODE"
CODE_SELF_RELATION = "SELF_RELATION"
CODE_CYCLIC_INHERITANCE = "CYCLIC_INHERITANCE"
CODE_RELATION_OVERLAP = "RELATION_VALIDITY_OVERLAP"
CODE_INVALID_VALIDITY = "INVALID_VALIDITY_WINDOW"
CODE_STALE_REVISION = "STALE_REVISION"
CODE_AMBIGUOUS = CODE_AMBIGUOUS
CODE_CROSS_DOMAIN = CODE_CROSS_DOMAIN

_VALID_KINDS = frozenset(
    {KIND_PROPERTY, KIND_CLASS, KIND_DOCUMENT_RELATION, KIND_SEMANTIC_RELATION}
)
_VALID_OPERATIONS = frozenset({OPERATION_CREATE, OPERATION_UPDATE, OPERATION_DELETE})


@dataclass(frozen=True, slots=True)
class PreflightIssue:
    """一条统一预检问题（不可变）。"""

    code: str
    message: str
    severity: str = "error"
    field: str | None = None
    fixHint: str | None = None
    itemOrder: int | None = None
    targetKind: str | None = None
    details: dict[str, Any] | None = None

    def asJson(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
            "field": self.field,
            "fixHint": self.fixHint,
            "itemOrder": self.itemOrder,
            "targetKind": self.targetKind,
            "details": self.details,
        }


@dataclass(frozen=True, slots=True)
class PreflightResult:
    """一次统一预检的结论（不可变）。"""

    ok: bool
    issues: tuple[PreflightIssue, ...]

    def asJson(self) -> dict[str, Any]:
        return {
            "protocolVersion": PREFLIGHT_PROTOCOL_VERSION,
            "ok": self.ok,
            "issues": [issue.asJson() for issue in self.issues],
        }


def _issue(
    code: str,
    message: str,
    *,
    itemOrder: int | None,
    targetKind: str | None,
    field: str | None = None,
    fixHint: str | None = None,
    details: dict[str, Any] | None = None,
) -> PreflightIssue:
    return PreflightIssue(
        code=code,
        message=message,
        field=field,
        fixHint=fixHint,
        itemOrder=itemOrder,
        targetKind=targetKind,
        details=details,
    )


def _fromSemanticIssue(
    issue: SemanticRelationIssue, *, itemOrder: int, targetKind: str
) -> PreflightIssue:
    return PreflightIssue(
        code=issue.code,
        message=issue.message,
        severity=issue.severity,
        field=issue.field,
        fixHint=issue.fixHint,
        itemOrder=itemOrder,
        targetKind=targetKind,
        details=issue.details,
    )


async def preflightItems(
    session: AsyncSession,
    items: list[Any],
    *,
    baseDigests: list[str | None] | None = None,
    excludeDraftKey: str | None = None,
) -> PreflightResult:
    """统一预检（**只读**）。

    Args:
        session: 数据库会话。
        items: 草稿项（具备 ``kind`` / ``operation`` / ``targetId`` / ``payload``）。
        baseDigests: 与 ``items`` 等长的基线摘要（过期修订判定；缺失 = 不判）。
        excludeDraftKey: 被预检的既有草稿键 ⇒ 批内冲突分析排除该批次自身
            （否则对既有草稿重新预检会把自己的未发布类误报成「另一未发布草稿
            占用」；**其他批次**的冲突照旧报）。
    """
    issues: list[PreflightIssue] = []
    batchContext = await analyzeDraftBatch(
        session, items, excludeDraftKey=excludeDraftKey
    )
    for batchIssue in batchContext.issues:
        issues.append(
            _issue(
                batchIssue.code,
                batchIssue.message,
                itemOrder=batchIssue.itemOrder,
                targetKind=batchIssue.targetKind,
                field=batchIssue.field,
                fixHint=batchIssue.fixHint,
                details=batchIssue.details,
            )
        )
    seenSemanticTriples: set[tuple[str, str, str]] = set()
    for index, item in enumerate(items):
        order = index + 1
        kind = str(getattr(item, "kind", ""))
        operation = str(getattr(item, "operation", ""))
        targetId = getattr(item, "targetId", None)
        payload = dict(getattr(item, "payload", {}) or {})
        baseDigest = (
            baseDigests[index] if baseDigests and index < len(baseDigests) else None
        )
        if kind not in _VALID_KINDS:
            issues.append(
                _issue(
                    CODE_UNKNOWN_KIND,
                    f"未知的变更对象类型：{kind}",
                    itemOrder=order,
                    targetKind=kind,
                    field="kind",
                )
            )
            continue
        if operation not in _VALID_OPERATIONS:
            issues.append(
                _issue(
                    CODE_INVALID_OPERATION,
                    f"未知的变更类型：{operation}",
                    itemOrder=order,
                    targetKind=kind,
                    field="operation",
                )
            )
            continue
        try:
            validatePayload(kind, payload, operation=operation)
        except DraftPayloadError as exc:
            issues.append(
                _issue(
                    CODE_INVALID_PAYLOAD,
                    str(exc),
                    itemOrder=order,
                    targetKind=kind,
                    field="payload",
                )
            )
            continue
        if kind == KIND_SEMANTIC_RELATION:
            _, semIssues = await validateSemanticRelationItem(
                session,
                operation=operation,
                targetId=targetId,
                payload=payload,
                seenTriples=seenSemanticTriples,
                batchContext=batchContext,
            )
            issues.extend(
                _fromSemanticIssue(issue, itemOrder=order, targetKind=kind)
                for issue in semIssues
            )
        elif kind == KIND_DOCUMENT_RELATION:
            issues.extend(
                await _documentRelationIssues(
                    session,
                    operation=operation,
                    targetId=targetId,
                    payload=payload,
                    itemOrder=order,
                )
            )
        elif kind == KIND_CLASS:
            issues.extend(
                await _classIssues(
                    session,
                    operation=operation,
                    targetId=targetId,
                    payload=payload,
                    itemOrder=order,
                    batchContext=batchContext,
                )
            )
        else:
            issues.extend(
                await _propertyIssues(
                    session,
                    operation=operation,
                    targetId=targetId,
                    payload=payload,
                    itemOrder=order,
                    batchContext=batchContext,
                )
            )
        if baseDigest:
            issue = await _staleIssue(
                session,
                kind=kind,
                targetId=targetId,
                payload=payload,
                baseDigest=baseDigest,
                itemOrder=order,
            )
            if issue is not None:
                issues.append(issue)
    return PreflightResult(ok=not any(i.severity == "error" for i in issues), issues=tuple(issues))


def _instant(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    raise ValueError(f"无法解析有效期时刻：{value!r}")


async def _documentRelationIssues(
    session: AsyncSession,
    *,
    operation: str,
    targetId: int | None,
    payload: dict[str, Any],
    itemOrder: int,
) -> list[PreflightIssue]:
    issues: list[PreflightIssue] = []
    targetKind = KIND_DOCUMENT_RELATION
    row = (
        await session.get(DocumentEntityRelation, targetId) if targetId else None
    )
    if operation != OPERATION_CREATE and row is None:
        issues.append(
            _issue(
                CODE_TARGET_NOT_FOUND,
                f"文档关联 id={targetId} 不存在",
                itemOrder=itemOrder,
                targetKind=targetKind,
                field="targetId",
            )
        )
        return issues
    if operation == OPERATION_CREATE:
        missing = [
            key
            for key in ("documentId", "entityType", "entityKey", "relationType")
            if not payload.get(key)
        ]
        if missing:
            issues.append(
                _issue(
                    CODE_MISSING_REFERENCE,
                    "新建文档关联必须给出身份字段：" + "、".join(missing),
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field=missing[0],
                )
            )
            return issues
    documentId = payload.get("documentId") or (row.document_id if row else None)
    if documentId:
        catalog = (
            await session.execute(
                select(DocumentCatalog).where(DocumentCatalog.document_id == documentId)
            )
        ).scalars().first()
        if catalog is None:
            issues.append(
                _issue(
                    CODE_MISSING_REFERENCE,
                    f"文档 {documentId!r} 不存在",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="documentId",
                )
            )
    if operation == OPERATION_DELETE:
        return issues
    try:
        window = prepareRelationValidityWindow(
            validFrom=_instant(payload.get("validFrom")),
            validTo=_instant(payload.get("validTo")),
        )
    except ValueError as exc:
        issues.append(
            _issue(
                CODE_INVALID_VALIDITY,
                str(exc),
                itemOrder=itemOrder,
                targetKind=targetKind,
                field="validFrom",
            )
        )
        return issues
    if not window.isValid:
        issues.append(
            _issue(
                CODE_INVALID_VALIDITY,
                window.reason or "关联有效期窗口不合法",
                itemOrder=itemOrder,
                targetKind=targetKind,
                field="validTo",
            )
        )
        return issues
    identity = {
        "document_id": payload.get("documentId")
        or (row.document_id if row else None),
        "entity_type": payload.get("entityType")
        or (row.entity_type if row else None),
        "entity_key": payload.get("entityKey") or (row.entity_key if row else None),
        "relation_type": payload.get("relationType")
        or (str(row.relation_type) if row else None),
    }
    siblings = (
        await session.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == identity["document_id"],
                DocumentEntityRelation.entity_type == identity["entity_type"],
                DocumentEntityRelation.entity_key == identity["entity_key"],
                DocumentEntityRelation.relation_type == identity["relation_type"],
                DocumentEntityRelation.id != (row.id if row else -1),
            )
        )
    ).scalars().all()
    for sibling in siblings:
        if intervalsOverlap(
            leftFrom=window.validFrom,
            leftTo=window.validTo,
            rightFrom=sibling.valid_from,
            rightTo=sibling.valid_to,
        ):
            issues.append(
                _issue(
                    CODE_RELATION_OVERLAP,
                    "文档关联有效期与既有区间重叠",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="validFrom",
                    details={"existingRelationId": sibling.id},
                )
            )
            break
    return issues


async def _classIssues(
    session: AsyncSession,
    *,
    operation: str,
    targetId: int | None,
    payload: dict[str, Any],
    itemOrder: int,
    batchContext: BatchContext | None = None,
) -> list[PreflightIssue]:
    issues: list[PreflightIssue] = []
    targetKind = KIND_CLASS
    if operation == OPERATION_CREATE:
        className = payload.get("className")
        if not className:
            issues.append(
                _issue(
                    CODE_MISSING_REFERENCE,
                    "新建类必须给出 className",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="className",
                )
            )
            return issues
        existing = (
            await session.execute(
                select(OntologyClass.id).where(OntologyClass.class_name == className)
            )
        ).first()
        if existing is not None:
            issues.append(
                _issue(
                    CODE_DUPLICATE_CODE,
                    f"类编码 {className!r} 已存在（含已删除墓碑）",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="className",
                )
            )
    else:
        row = await session.get(OntologyClass, targetId) if targetId else None
        if row is None:
            issues.append(
                _issue(
                    CODE_UNKNOWN_CLASS,
                    f"本体类 id={targetId} 不存在",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="targetId",
                )
            )
            return issues
    parentName = payload.get("parentClassName")
    if parentName:
        if batchContext is not None and parentName in batchContext.ambiguous_classes:
            issues.append(
                _issue(
                    CODE_AMBIGUOUS,
                    f"类 {parentName!r} 存在多条同名活类（歧义引用）",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="parentClassName",
                )
            )
        parent = (
            await session.execute(
                select(OntologyClass).where(
                    OntologyClass.class_name == parentName,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).scalars().first()
        current = (
            await session.get(OntologyClass, targetId) if targetId else None
        )
        currentName = current.class_name if current is not None else payload.get("className")
        if parent is None and not (
            batchContext is not None and batchContext.hasBatchClass(parentName)
        ):
            batchIssue = (
                batchContext.classRefIssue(
                    parentName,
                    field="parentClassName",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                )
                if batchContext is not None
                else None
            )
            issues.append(
                _issue(
                    batchIssue.code if batchIssue is not None else CODE_MISSING_REFERENCE,
                    batchIssue.message if batchIssue is not None
                    else f"父类 {parentName!r} 不存在或已删除",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="parentClassName",
                    fixHint=batchIssue.fixHint if batchIssue is not None else None,
                    details=batchIssue.details if batchIssue is not None else None,
                )
            )
        elif currentName == parentName:
            issues.append(
                _issue(
                    CODE_CYCLIC_INHERITANCE,
                    f"类 {currentName!r} 不能以自身为父类",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="parentClassName",
                )
            )
    return issues


async def _propertyIssues(
    session: AsyncSession,
    *,
    operation: str,
    targetId: int | None,
    payload: dict[str, Any],
    itemOrder: int,
    batchContext: BatchContext | None = None,
) -> list[PreflightIssue]:
    issues: list[PreflightIssue] = []
    targetKind = KIND_PROPERTY
    if operation == OPERATION_CREATE:
        className = payload.get("className")
        propertyName = payload.get("propertyName")
        missing = [
            key
            for key, value in (
                ("className", className),
                ("propertyName", propertyName),
            )
            if not value
        ]
        if missing:
            issues.append(
                _issue(
                    CODE_MISSING_REFERENCE,
                    "新建属性必须给出 className 与 propertyName",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field=missing[0],
                )
            )
            return issues
        if batchContext is not None and className in batchContext.ambiguous_classes:
            issues.append(
                _issue(
                    CODE_AMBIGUOUS,
                    f"类 {className!r} 存在多条同名活类（歧义引用）",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="className",
                )
            )
            return issues
        owner = (
            await session.execute(
                select(OntologyClass).where(
                    OntologyClass.class_name == className,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).scalars().first()
        if owner is None and not (
            batchContext is not None and batchContext.hasBatchClass(className)
        ):
            batchIssue = (
                batchContext.classRefIssue(
                    className,
                    field="className",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                )
                if batchContext is not None
                else None
            )
            issues.append(
                _issue(
                    batchIssue.code if batchIssue is not None else CODE_UNKNOWN_CLASS,
                    batchIssue.message if batchIssue is not None
                    else f"本体类 {className!r} 不存在或已删除",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="className",
                    fixHint=batchIssue.fixHint if batchIssue is not None else None,
                    details=batchIssue.details if batchIssue is not None else None,
                )
            )
            return issues
        dup = None
        if owner is not None:
            dup = (
                await session.execute(
                    select(OntologyProperty.id).where(
                        OntologyProperty.class_id == owner.id,
                        OntologyProperty.property_name == propertyName,
                    )
                )
            ).first()
        if dup is not None:
            issues.append(
                _issue(
                    CODE_DUPLICATE_CODE,
                    f"属性 {className}.{propertyName} 已存在",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="propertyName",
                )
            )
    else:
        row = await session.get(OntologyProperty, targetId) if targetId else None
        if row is None:
            issues.append(
                _issue(
                    CODE_UNKNOWN_PROPERTY,
                    f"本体属性 id={targetId} 不存在",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="targetId",
                )
            )
            return issues
    refName = payload.get("refClassName")
    if refName:
        if batchContext is not None and refName in batchContext.ambiguous_classes:
            issues.append(
                _issue(
                    CODE_AMBIGUOUS,
                    f"类 {refName!r} 存在多条同名活类（歧义引用）",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="refClassName",
                )
            )
        ref = (
            await session.execute(
                select(OntologyClass.id).where(
                    OntologyClass.class_name == refName,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).first()
        if ref is None and not (
            batchContext is not None and batchContext.hasBatchClass(refName)
        ):
            batchIssue = (
                batchContext.classRefIssue(
                    refName,
                    field="refClassName",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                )
                if batchContext is not None
                else None
            )
            issues.append(
                _issue(
                    batchIssue.code if batchIssue is not None else CODE_MISSING_REFERENCE,
                    batchIssue.message if batchIssue is not None
                    else f"引用类 {refName!r} 不存在或已删除",
                    itemOrder=itemOrder,
                    targetKind=targetKind,
                    field="refClassName",
                    fixHint=batchIssue.fixHint if batchIssue is not None else None,
                    details=batchIssue.details if batchIssue is not None else None,
                )
            )
    return issues


async def _staleIssue(
    session: AsyncSession,
    *,
    kind: str,
    targetId: int | None,
    payload: dict[str, Any],
    baseDigest: str,
    itemOrder: int,
) -> PreflightIssue | None:
    from app.services.knowledge.draft_change_service import effectiveDigest

    anchorKind: str | None = None
    anchorId: int | None = None
    if kind in (KIND_CLASS, KIND_PROPERTY, KIND_DOCUMENT_RELATION, KIND_SEMANTIC_RELATION):
        if targetId is not None:
            anchorKind, anchorId = kind, targetId
        elif kind == KIND_CLASS:
            row = (
                await session.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == payload.get("className"),
                        OntologyClass.valid_to.is_(None),
                    )
                )
            ).first()
            if row is not None:
                anchorKind, anchorId = KIND_CLASS, row[0]
        elif kind == KIND_PROPERTY:
            owner = (
                await session.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == payload.get("className"),
                        OntologyClass.valid_to.is_(None),
                    )
                )
            ).first()
            if owner is not None:
                prop = (
                    await session.execute(
                        select(OntologyProperty.id).where(
                            OntologyProperty.class_id == owner[0],
                            OntologyProperty.property_name == payload.get("propertyName"),
                        )
                    )
                ).first()
                if prop is not None:
                    anchorKind, anchorId = KIND_PROPERTY, prop[0]
        elif kind == KIND_SEMANTIC_RELATION:
            row = (
                await session.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == payload.get("sourceClassName"),
                        OntologyClass.valid_to.is_(None),
                    )
                )
            ).first()
            if row is not None:
                anchorKind, anchorId = KIND_CLASS, row[0]
    if anchorKind is None or anchorId is None:
        return None
    current = await effectiveDigest(session, kind=anchorKind, targetId=anchorId)
    if current == baseDigest:
        return None
    return _issue(
        CODE_STALE_REVISION,
        "草稿标注的基线摘要与当前生效行不一致（打开后已被改动）",
        itemOrder=itemOrder,
        targetKind=kind,
        field="baseDigest",
        fixHint="刷新后重新编辑",
    )


__all__ = [
    "CODE_CYCLIC_INHERITANCE",
    "CODE_DUPLICATE_CODE",
    "CODE_INVALID_OPERATION",
    "CODE_INVALID_PAYLOAD",
    "CODE_INVALID_VALIDITY",
    "CODE_MISSING_REFERENCE",
    "CODE_RELATION_OVERLAP",
    "CODE_SELF_RELATION",
    "CODE_STALE_REVISION",
    "CODE_TARGET_NOT_FOUND",
    "CODE_UNKNOWN_CLASS",
    "CODE_UNKNOWN_KIND",
    "CODE_UNKNOWN_PROPERTY",
    "PREFLIGHT_PROTOCOL_VERSION",
    "PreflightIssue",
    "PreflightResult",
    "preflightItems",
]
