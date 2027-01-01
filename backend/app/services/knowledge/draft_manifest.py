"""**草稿候选 → 语义快照** 的纯变换（V1.5 INT-02 · 草稿隔离）。

为什么是纯函数
--------------
「草稿改了什么 ⇒ 生效快照应该长成什么样」是**纯计算**：给定一份基线快照
（``semantic_release.manifest_json``）与一组**已解析**的候选变更，输出新的
快照字典。⇒ 无 IO ⇒ 可直接单测（``Harness/rules/测试规范.md`` 的「无 IO 纯逻辑」
例外），且**不建第二份**口径（发布闸门 / 差异 / 影响面评估仍走既有模块）。

口径（与编译器 ``semantic_compiler._compileClass`` / ``_compileProperty``
**逐字对齐**）
------------------------------------------------------------
- 属性字段名 = manifest 的 camelCase 键（``propertyAlias`` / ``dataType`` …）
  ⇒ 草稿载荷直接就是快照片段，**不需要**字段名映射表；
- 类字段名同理（``classAlias`` / ``sourceTable`` / ``objectType`` …）；
- 载荷里的**未知键**一律拒绝（fail-fast）：拼错的键若被静默忽略，
  评审看到的快照就会与提交者想改的东西不一致。

不可变
------
:func:`applyDraftItemsToManifest` **不修改**入参 ⇒ 返回**新**字典
（深拷贝受影响的部分）⇒ 符合仓库「始终创建新对象」的硬约束。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from app.domain.enums import ObjectType

#: 变更对象类型。
KIND_PROPERTY = "PROPERTY"
KIND_CLASS = "CLASS"
#: 文档-实体的知识关联（``document_entity_relation``）。
#:
#: ⚠️ **不等于语义连线**：语义连线是本体「类 × 类」语义关系
#: （``ontology_relation``）⇒ 见 :data:`KIND_SEMANTIC_RELATION`。
KIND_DOCUMENT_RELATION = "DOCUMENT_RELATION"
#: 本体「类 × 类」语义关系（``ontology_relation``）的增删改。
KIND_SEMANTIC_RELATION = "SEMANTIC_RELATION"

#: 变更类型。
OPERATION_CREATE = "CREATE"
OPERATION_UPDATE = "UPDATE"
OPERATION_DELETE = "DELETE"

#: 属性载荷允许的键（= manifest 属性字段去掉标识键 ``propertyName``）。
ALLOWED_PROPERTY_FIELDS = frozenset(
    {
        "propertyAlias",
        "businessAliases",
        "description",
        "dataType",
        "isPrimaryKey",
        "isForeignKey",
        "refClassName",
        "sourceColumn",
        "unit",
        "allowedValues",
        "isNotNull",
        "minValue",
        "maxValue",
        "regexPattern",
    }
)

#: 类载荷允许的键（= manifest 类字段去掉标识键 ``className``）。
ALLOWED_CLASS_FIELDS = frozenset(
    {
        "classAlias",
        "description",
        "sourceTable",
        "objectType",
        "objectOwner",
        "parentClassName",
    }
)

#: 类 ``objectType`` 的合法枚举（**与 manifest 契约同源**：``ObjectType`` 枚举，
#: 即 ``semantic_manifest_schema`` 的 ``Master/Transaction/Reference/Event`` + null）。
#:
#: ⚠️ D05（2027-01-01 实测）：模型域取值（ENTITY/DIM/BIZ_HEADER…）原先被
#: 载荷白名单放行 ⇒ 候选接受/草稿预检/审批全通过，到**发布**才 422。预检与
#: 发布必须同一份判据（fail-fast 在预检/草稿建立阶段）。
ALLOWED_OBJECT_TYPES = frozenset(item.value for item in ObjectType)

#: 文档关联载荷允许的键。
#:
#: ⚠️ **身份四元组**（``documentId`` / ``entityType`` / ``entityKey`` /
#: ``relationType``）用于 **CREATE** 场景：新建关联时目标行还不存在 ⇒ 没有
#: 行 id 可比 ⇒ 草稿项按**身份**记录，直写守卫才能按身份匹配上。
ALLOWED_RELATION_FIELDS = frozenset(
    {
        "documentId",
        "entityType",
        "entityKey",
        "relationType",
        "validFrom",
        "validTo",
    }
)

#: 语义关系载荷允许的键（= 可在 **UPDATE** 改的字段）。
#:
#: ⚠️ **端点与关系类型是身份**（``sourceClassName`` / ``targetClassName`` /
#: ``relationType``）⇒ 只在 **CREATE** 时允许（见 :data:`CREATE_IDENTITY_KEYS`）；
#: UPDATE 改端点 = 删除 + 新建，不得顺手改身份。
ALLOWED_SEMANTIC_RELATION_FIELDS = frozenset({"description"})


class DraftPayloadError(ValueError):
    """载荷非法（未知键 / 键与目标类型不匹配）。"""


@dataclass(frozen=True, slots=True)
class ResolvedDraftItem:
    """一条**已解析**的草稿项（纯数据，不可变）。

    Attributes:
        kind: 变更对象类型。
        operation: 变更类型。
        payload: 候选内容（camelCase，与 manifest 字段同名）。
        targetId: 生效行 id（``CREATE`` 时可空）。
        className: 所属类名（``PROPERTY`` / ``CLASS`` 用）。
        propertyName: 属性名（``PROPERTY`` 用）。
        relationId: 关联行 id（``DOCUMENT_RELATION`` / ``SEMANTIC_RELATION`` 用）。
        sourceClassName: 语义关系起点类名（``SEMANTIC_RELATION`` 用）。
        targetClassName: 语义关系终点类名（``SEMANTIC_RELATION`` 用）。
        relationType: 语义关系类型（``SEMANTIC_RELATION`` 用）。
    """

    kind: str
    operation: str
    payload: dict[str, Any]
    targetId: int | None = None
    className: str | None = None
    propertyName: str | None = None
    relationId: int | None = None
    sourceClassName: str | None = None
    targetClassName: str | None = None
    relationType: str | None = None


#: **身份键**（CREATE 时必需；UPDATE 时**禁止** ⇒ 改不了已生效对象的身份）。
#:
#: ⚠️ 背景（V1.5 ONT-08）：``CREATE`` 一个新类 / 新属性时，**载荷里必须带身份**
#: （类名 / 属性名）——否则草稿里建出来的是**无名对象**。
#: 但 ``UPDATE`` 绝不能带身份键（否则等于「顺手改身份」⇒ 越权）。
CREATE_IDENTITY_KEYS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        KIND_CLASS: frozenset({"className"}),
        KIND_PROPERTY: frozenset({"className", "propertyName"}),
        KIND_DOCUMENT_RELATION: frozenset(),
        KIND_SEMANTIC_RELATION: frozenset(
            {"sourceClassName", "targetClassName", "relationType"}
        ),
    }
)


def validatePayload(
    kind: str, payload: dict[str, Any], *, operation: str | None = None
) -> None:
    """校验载荷的键白名单（fail-fast，抛 :class:`DraftPayloadError`）。

    Args:
        kind: 变更对象类型。
        payload: 候选内容。
        operation: 变更类型（``CREATE`` 时额外允许**身份键**；``None`` ⇒ 按
            最严格口径校验 ⇒ 既有调用方行为**不变**）。
    """
    allowed = {
        KIND_PROPERTY: ALLOWED_PROPERTY_FIELDS,
        KIND_CLASS: ALLOWED_CLASS_FIELDS,
        KIND_DOCUMENT_RELATION: ALLOWED_RELATION_FIELDS,
        KIND_SEMANTIC_RELATION: ALLOWED_SEMANTIC_RELATION_FIELDS,
    }.get(kind)
    if allowed is None:
        raise DraftPayloadError(f"未知的变更对象类型：{kind}")
    if operation == OPERATION_CREATE:
        allowed = allowed | CREATE_IDENTITY_KEYS.get(kind, frozenset())
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise DraftPayloadError(
            f"{kind} 载荷含未知字段：{'、'.join(unknown)}"
            f"（允许：{'、'.join(sorted(allowed))}）"
        )
    if kind == KIND_CLASS and "objectType" in payload:
        objectType = payload.get("objectType")
        if objectType is not None and str(objectType) not in ALLOWED_OBJECT_TYPES:
            raise DraftPayloadError(
                f"CLASS 载荷 objectType 非法：{objectType!r}"
                f"（允许：{'、'.join(sorted(ALLOWED_OBJECT_TYPES))} 或 null）"
            )


def applyDraftItemsToManifest(
    manifest: dict[str, Any],
    items: list[ResolvedDraftItem],
) -> dict[str, Any]:
    """把草稿候选应用到基线快照上，返回**新**快照（不改入参）。

    - ``PROPERTY`` / ``CLASS``：改**快照**里的对应条目；
    - ``DOCUMENT_RELATION``：**不进快照**（关联不在语义快照分区里）⇒
      由「文档关联投影」落到生效关联表（见
      ``app/services/knowledge/release_projection_service.py``）。

    Args:
        manifest: 基线快照（``semantic_release.manifest_json``）。
        items: 已解析的草稿项。

    Returns:
        新的快照字典（结构与入参一致）。

    Raises:
        DraftPayloadError: 载荷含未知键，或目标在快照里找不到。
    """
    result: dict[str, Any] = {
        key: (list(value) if isinstance(value, list) else value)
        for key, value in manifest.items()
    }
    # ⚠️ **深拷贝到属性条目**：只拷贝类字典不够 —— 属性字典本身被改就会
    # 连带改到入参（不可变要求 ⇒ 返回值必须是**新**对象）。
    classes: list[dict[str, Any]] = [
        {
            **cls,
            "properties": [
                {**prop} for prop in (cls.get("properties") or [])
            ],
        }
        for cls in (result.get("classes") or [])
    ]
    for item in items:
        validatePayload(item.kind, item.payload, operation=item.operation)
        if item.kind in (KIND_DOCUMENT_RELATION, KIND_SEMANTIC_RELATION):
            # 关联 / 语义关系都不在语义快照分区里 ⇒ 走发布后的投影落库。
            continue
        if item.kind == KIND_CLASS:
            _applyClassItem(classes, item)
        elif item.kind == KIND_PROPERTY:
            _applyPropertyItem(classes, item)
    result["classes"] = classes
    return result


def _applyClassItem(classes: list[dict[str, Any]], item: ResolvedDraftItem) -> None:
    """把一条类级候选应用到快照的类列表（就地改**新拷贝**的列表）。"""
    if item.operation == OPERATION_CREATE:
        entry = {
            "className": item.className,
            "classAlias": None,
            "description": None,
            "sourceTable": None,
            "objectType": None,
            "objectOwner": None,
            "parentClassName": None,
            "properties": [],
        }
        classes.append(entry)
    target = _findClass(classes, item.className)
    if target is None:
        raise DraftPayloadError(f"快照里找不到类：{item.className}")
    if item.operation == OPERATION_DELETE:
        classes.remove(target)
        return
    for key, value in item.payload.items():
        # ⚠️ **身份键只作定位用**（``className`` 已是条目的身份 ⇒ 不覆盖）。
        if key in CREATE_IDENTITY_KEYS.get(KIND_CLASS, frozenset()):
            continue
        target[key] = value


def _applyPropertyItem(classes: list[dict[str, Any]], item: ResolvedDraftItem) -> None:
    """把一条属性级候选应用到快照的类属性列表。"""
    owner = _findClass(classes, item.className)
    if owner is None:
        raise DraftPayloadError(f"快照里找不到类：{item.className}")
    properties: list[dict[str, Any]] = list(owner.get("properties") or [])
    if item.operation == OPERATION_CREATE:
        entry = {key: None for key in ALLOWED_PROPERTY_FIELDS}
        entry["propertyName"] = item.propertyName
        entry["dataType"] = "STRING"
        entry["isPrimaryKey"] = False
        entry["isForeignKey"] = False
        entry["businessAliases"] = []
        entry["allowedValues"] = []
        properties.append(entry)
    index = _findPropertyIndex(properties, item.propertyName)
    if index < 0:
        raise DraftPayloadError(
            f"快照的类 {item.className} 里找不到属性：{item.propertyName}"
        )
    if item.operation == OPERATION_DELETE:
        properties.pop(index)
        owner["properties"] = properties
        return
    for key, value in item.payload.items():
        # ⚠️ **身份键不进属性条目**（``className`` 不是属性字段）⇒ CREATE 时
        # 载荷带的身份键不会污染属性条目（既有 UPDATE 载荷本就无身份键 ⇒ 不变）。
        if key not in ALLOWED_PROPERTY_FIELDS:
            continue
        properties[index][key] = value
    owner["properties"] = properties


def _findClass(classes: list[dict[str, Any]], className: str | None) -> dict[str, Any] | None:
    if not className:
        return None
    for cls in classes:
        if cls.get("className") == className:
            return cls
    return None


def _findPropertyIndex(properties: list[dict[str, Any]], name: str | None) -> int:
    if not name:
        return -1
    for index, prop in enumerate(properties):
        if prop.get("propertyName") == name:
            return index
    return -1


__all__ = [
    "ALLOWED_CLASS_FIELDS",
    "ALLOWED_OBJECT_TYPES",
    "CREATE_IDENTITY_KEYS",
    "ALLOWED_PROPERTY_FIELDS",
    "ALLOWED_RELATION_FIELDS",
    "ALLOWED_SEMANTIC_RELATION_FIELDS",
    "DraftPayloadError",
    "KIND_CLASS",
    "KIND_DOCUMENT_RELATION",
    "KIND_PROPERTY",
    "KIND_SEMANTIC_RELATION",
    "OPERATION_CREATE",
    "OPERATION_DELETE",
    "OPERATION_UPDATE",
    "ResolvedDraftItem",
    "applyDraftItemsToManifest",
    "validatePayload",
]
