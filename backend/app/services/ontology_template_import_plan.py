"""ONT-09 导入确认 → INT-02 草稿项计划（纯映射，无 IO）。

把「预检已确认的差异」翻译成统一草稿服务（INT-02）的草稿项：

- ``CLASS``：新增 / 修改（身份键 ``className``；修改走生效行 ``targetId``）；
- ``PROPERTY``：新增 / 修改（身份键 ``className`` + ``propertyName``）；
- ``SEMANTIC_RELATION``：新增 / 修改（身份三元组；修改仅 ``description``）；
- ``JOIN``：**INT-02 草稿类型不含 JOIN** ⇒ 进 ``unsupported``（不静默丢弃）；
- 模板责任字段（``responsibleDepartment`` / ``responsibleUser``）不在 INT-02
  类载荷白名单内 ⇒ 需要写入时进 ``unsupported``。

⚠️ **不写生效表、不调用草稿服务**：本模块只产出纯数据；是否可提交由服务层
（预检 / 权限 / 摘要 / 幂等）决定。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.schemas.ontology_template import (
    OntologyTemplate,
    TemplateChangeItem,
    TemplateClass,
    TemplatePreviewResult,
    TemplateProperty,
    TemplateRelation,
)
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_UPDATE,
)
from app.services.ontology_template_validation import ParsedTemplate

#: 不支持的变更问题码（统一返回给调用方）。
CODE_JOIN_NOT_DRAFTABLE = "ONT09_JOIN_NOT_DRAFTABLE"
CODE_FIELD_NOT_DRAFTABLE = "ONT09_FIELD_NOT_DRAFTABLE"
CODE_MAPPING_FAILED = "ONT09_MAPPING_FAILED"

_CLASS_FIELD_MAP: dict[str, str] = {
    "alias": "classAlias",
    "description": "description",
    "sourceTable": "sourceTable",
    "objectType": "objectType",
    "parentCode": "parentClassName",
}
_CLASS_UNSUPPORTED_FIELDS: frozenset[str] = frozenset(
    {"responsibleDepartment", "responsibleUser"}
)
_PROPERTY_FIELD_MAP: dict[str, str] = {
    "alias": "propertyAlias",
    "description": "description",
    "dataType": "dataType",
    "isPrimaryKey": "isPrimaryKey",
    "isForeignKey": "isForeignKey",
    "refClassCode": "refClassName",
    "sourceColumn": "sourceColumn",
    "unit": "unit",
    "businessAliases": "businessAliases",
    "constraints.notNull": "isNotNull",
    "constraints.min": "minValue",
    "constraints.max": "maxValue",
    "constraints.pattern": "regexPattern",
    "constraints.allowedValues": "allowedValues",
}


@dataclass(frozen=True, slots=True)
class DraftPlanItem:
    """一条待写入的草稿项（纯数据；与 ``DraftItemInput`` 同形）。"""

    kind: str
    operation: str
    targetId: int | None
    payload: dict[str, Any]
    entityCode: str


@dataclass(frozen=True, slots=True)
class UnsupportedChange:
    """无法用 INT-02 草稿表达的已确认差异（不得静默丢弃）。"""

    code: str
    entityType: str
    entityCode: str
    message: str
    fixHint: str | None = None


@dataclass(frozen=True, slots=True)
class DraftPlan:
    """一次导入的草稿计划。"""

    items: tuple[DraftPlanItem, ...]
    unsupported: tuple[UnsupportedChange, ...]


def _nonNone(mapping: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in mapping.items() if value is not None}


def _classCreatePayload(cls: TemplateClass) -> tuple[dict[str, Any], list[str]]:
    unsupported: list[str] = []
    payload: dict[str, Any] = {"className": cls.code}
    payload.update(
        _nonNone(
            {
                "classAlias": cls.alias,
                "description": cls.description,
                "sourceTable": cls.source_table,
                "objectType": cls.object_type,
                "parentClassName": cls.parent_code,
            }
        )
    )
    if cls.responsible_department is not None:
        unsupported.append("responsibleDepartment")
    if cls.responsible_user is not None:
        unsupported.append("responsibleUser")
    return payload, unsupported


def _classUpdatePayload(
    fields: list[Any], code: str, unsupported: list[UnsupportedChange]
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for diff in fields:
        name = diff.field
        if name in _CLASS_UNSUPPORTED_FIELDS:
            unsupported.append(
                UnsupportedChange(
                    code=CODE_FIELD_NOT_DRAFTABLE,
                    entityType="class",
                    entityCode=code,
                    message=(
                        f"类 {code} 的责任字段 {name} 不在 INT-02 草稿载荷白名单内"
                    ),
                    fixHint="责任字段请在本体页维护（草稿契约暂不含 responsible*）",
                )
            )
            continue
        target = _CLASS_FIELD_MAP.get(name)
        if target is not None and diff.after is not None:
            payload[target] = diff.after
    return payload


def _propertyCreatePayload(prop: TemplateProperty) -> dict[str, Any]:
    constraints = prop.constraints
    payload: dict[str, Any] = {
        "className": prop.class_code,
        "propertyName": prop.code,
    }
    payload.update(
        _nonNone(
            {
                "propertyAlias": prop.alias,
                "description": prop.description,
                "dataType": prop.data_type,
                "isPrimaryKey": prop.is_primary_key,
                "isForeignKey": prop.is_foreign_key,
                "refClassName": prop.ref_class_code,
                "sourceColumn": prop.source_column,
                "unit": prop.unit,
                "businessAliases": (
                    list(prop.business_aliases)
                    if prop.business_aliases is not None
                    else None
                ),
            }
        )
    )
    if constraints is not None:
        payload.update(
            _nonNone(
                {
                    "isNotNull": constraints.not_null,
                    "minValue": constraints.min,
                    "maxValue": constraints.max,
                    "regexPattern": constraints.pattern,
                    "allowedValues": (
                        list(constraints.allowed_values)
                        if constraints.allowed_values is not None
                        else None
                    ),
                }
            )
        )
    return payload


def _propertyUpdatePayload(fields: list[Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for diff in fields:
        target = _PROPERTY_FIELD_MAP.get(diff.field)
        if target is not None and diff.after is not None:
            payload[target] = diff.after
    return payload


def _relationCreatePayload(rel: TemplateRelation) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "sourceClassName": rel.source_class_code,
        "targetClassName": rel.target_class_code,
        "relationType": rel.relation_type,
    }
    if rel.description is not None:
        payload["description"] = rel.description
    return payload


def _relationUpdatePayload(fields: list[Any]) -> dict[str, Any]:
    for diff in fields:
        if diff.field == "description" and diff.after is not None:
            return {"description": diff.after}
    return {}


def _joinUnsupported(change: TemplateChangeItem) -> UnsupportedChange:
    return UnsupportedChange(
        code=CODE_JOIN_NOT_DRAFTABLE,
        entityType="join",
        entityCode=change.code,
        message=f"JOIN {change.code} 的策略为 {change.status}，但 INT-02 草稿类型不含 JOIN",
        fixHint="JOIN 请先在关联页或既有 /ontology/joins 入口维护；待 C1 扩展草稿类型后再导入",
    )


def _mappingFailed(entityType: str, code: str) -> UnsupportedChange:
    return UnsupportedChange(
        code=CODE_MAPPING_FAILED,
        entityType=entityType,
        entityCode=code,
        message=f"找不到 {entityType} {code} 的模板定义",
    )


def _planClass(
    change: TemplateChangeItem,
    cls: TemplateClass,
    snapshot: Any,
    unsupported: list[UnsupportedChange],
) -> DraftPlanItem | None:
    existing = snapshot.classesByName.get(change.code)
    if change.status == "added":
        payload, badFields = _classCreatePayload(cls)
        for bad in badFields:
            unsupported.append(
                UnsupportedChange(
                    code=CODE_FIELD_NOT_DRAFTABLE,
                    entityType="class",
                    entityCode=change.code,
                    message=(
                        f"类 {change.code} 的责任字段 {bad} 不在 INT-02 草稿载荷白名单内"
                    ),
                    fixHint="责任字段请在本体页维护（草稿契约暂不含 responsible*）",
                )
            )
        return DraftPlanItem(
            kind=KIND_CLASS,
            operation=OPERATION_CREATE,
            targetId=None,
            payload=payload,
            entityCode=change.code,
        )
    if change.status == "modified" and existing is not None:
        payload = _classUpdatePayload(change.fields, change.code, unsupported)
        if payload:
            return DraftPlanItem(
                kind=KIND_CLASS,
                operation=OPERATION_UPDATE,
                targetId=existing.id,
                payload=payload,
                entityCode=change.code,
            )
    return None


def _planProperty(
    change: TemplateChangeItem, prop: TemplateProperty, snapshot: Any
) -> DraftPlanItem | None:
    existing = snapshot.propertiesByKey.get((prop.class_code, prop.code))
    if change.status == "added":
        return DraftPlanItem(
            kind=KIND_PROPERTY,
            operation=OPERATION_CREATE,
            targetId=None,
            payload=_propertyCreatePayload(prop),
            entityCode=change.code,
        )
    if change.status == "modified" and existing is not None:
        payload = _propertyUpdatePayload(change.fields)
        if payload:
            return DraftPlanItem(
                kind=KIND_PROPERTY,
                operation=OPERATION_UPDATE,
                targetId=existing.id,
                payload=payload,
                entityCode=change.code,
            )
    return None


def _planRelation(
    change: TemplateChangeItem, rel: TemplateRelation, snapshot: Any
) -> DraftPlanItem | None:
    existing = snapshot.relationsByTriple.get(
        (rel.source_class_code, rel.target_class_code, rel.relation_type)
    )
    if change.status == "added":
        return DraftPlanItem(
            kind=KIND_SEMANTIC_RELATION,
            operation=OPERATION_CREATE,
            targetId=None,
            payload=_relationCreatePayload(rel),
            entityCode=change.code,
        )
    if change.status == "modified" and existing is not None:
        payload = _relationUpdatePayload(change.fields)
        if payload:
            return DraftPlanItem(
                kind=KIND_SEMANTIC_RELATION,
                operation=OPERATION_UPDATE,
                targetId=existing.id,
                payload=payload,
                entityCode=change.code,
            )
    return None


def _appendIfNotNone(
    items: list[DraftPlanItem], item: DraftPlanItem | None
) -> None:
    if item is not None:
        items.append(item)


def buildDraftPlan(
    parsed: ParsedTemplate,
    preview: TemplatePreviewResult,
    snapshot: Any,
) -> DraftPlan:
    """把预览差异翻译为草稿项 + 不支持项（纯函数）。"""
    template: OntologyTemplate | None = parsed.template
    if template is None or preview.has_errors:
        return DraftPlan(items=(), unsupported=())
    classesByCode = {cls.code: cls for cls in template.classes}
    propsByCode = {f"{p.class_code}.{p.code}": p for p in template.properties}
    items: list[DraftPlanItem] = []
    unsupported: list[UnsupportedChange] = []
    relationIndex = 0
    for change in preview.changes:
        if change.status == "unchanged":
            relationIndex += int(change.entity_type == "relation")
            continue
        if change.entity_type == "join":
            unsupported.append(_joinUnsupported(change))
        elif change.entity_type == "class":
            cls = classesByCode.get(change.code)
            if cls is None:
                unsupported.append(_mappingFailed("class", change.code))
                continue
            _appendIfNotNone(
                items, _planClass(change, cls, snapshot, unsupported)
            )
        elif change.entity_type == "property":
            prop = propsByCode.get(change.code)
            if prop is None:
                unsupported.append(_mappingFailed("property", change.code))
                continue
            _appendIfNotNone(items, _planProperty(change, prop, snapshot))
        elif change.entity_type == "relation":
            rel = (
                template.relations[relationIndex]
                if relationIndex < len(template.relations)
                else None
            )
            relationIndex += 1
            if rel is None:
                unsupported.append(_mappingFailed("relation", change.code))
                continue
            _appendIfNotNone(items, _planRelation(change, rel, snapshot))
    return DraftPlan(items=tuple(items), unsupported=tuple(unsupported))

__all__ = [
    "CODE_FIELD_NOT_DRAFTABLE",
    "CODE_JOIN_NOT_DRAFTABLE",
    "CODE_MAPPING_FAILED",
    "DraftPlan",
    "DraftPlanItem",
    "UnsupportedChange",
    "buildDraftPlan",
]
