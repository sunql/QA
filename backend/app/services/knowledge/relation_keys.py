"""P1-05 · 关联键的稳定性与兼容规则（T02）。

为什么单独成模块
----------------
``document_entity_relation`` 的键是 ``(document_id, entity_type, entity_key,
relation_type)``。这个键要同时满足三件事：

1. **更名不改键**（C01）：供应商改名只改 ``entity_mapping.name``，
   键里的 ``enterprise_code`` 不变 ⇒ 关系仍指向同一对象；
2. **同号异组织不互查**（C02）：两个组织里可能有**同名**的编码 ⇒ 裸键
   不足以区分 ⇒ 必须能识别出「这个键带不带组织段」；
3. **重复导入不复制有效关系**（C03）：同一三元组重复导入 ⇒ 唯一约束
   挡住重复行 ⇒ 键的**三元组**（不含 relation_type 之外的版本）必须稳定。

本模块只放**纯函数 + 纯判定**（不吃库）⇒ 可直接单测；读库部分在
``relation_inventory``。

⚠️ 已知口径缺口（不在本包擅自改 schema）
--------------------------------------
实测口径（`entity_mapping` ORM + 迁移 0021/0026/0034/0086）：

- 唯一约束只有 ``(entity_type, enterprise_key, source_system)``；
  ``enterprise_code`` 上是**非唯一**索引
  （``ix_entity_mapping_enterprise_code``）⇒ 同一 (entity_type,
  enterprise_code) 可有多行（``source_system`` 不同 ⇒ 「同号异源」）。
- ``enterprise_key`` = ``sha256(enterprise_code)`` 派生（``app/domain/
  enterprise_key.py``）⇒ **不含组织维度**（也不含数据源维度）。
- ``document_entity_relation.entity_key`` 只存**裸语义键**（业务对象码 /
  本体类名 / 指标名 / ``类名.属性名`` 四种形态，**都不带组织段**）⇒
  **同号异源 / 同号异组织在关系层不可分辨**（上游登记项 R-A01-01 同源，
  责任线 D02/D03：``document_catalog`` / ``document_entity_relation``
  需补 ``datasource_id``）。
- ⇒ 本模块提供 ``classifyEntityKey`` 给出**带归属段 / 裸键 / 歧义**三态，
  供盘点与影响分析显式标注「不可分辨」，**不按名称自动合并**。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 实体类型分隔符（键里的「组织段」用 ``:`` 隔开，如 ``ORG_A:SUP000001``）。
ORG_SEGMENT_SEPARATOR = ":"

#: 键形态判定结果。
KEY_FORM_PLAIN = "PLAIN"  # 裸语义键（当前写入面唯一支持的形态）
KEY_FORM_WITH_ORG = "WITH_ORG"  # 带组织段（``组织:键``）
KEY_FORM_AMBIGUOUS = "AMBIGUOUS"  # 库里有同号多组织 ⇒ 裸键不可分辨

#: 业务对象码（``entity_mapping.entity_type`` 的取值域）。
BUSINESS_ENTITY_TYPES: frozenset[str] = frozenset(
    {"SUPPLIER", "MATERIAL", "PO", "GR", "IQC", "NCR"}
)

#: 知识对象类型（本体类 / 指标 / 属性）—— 不在业务对象注册表里，需单独放行。
KNOWLEDGE_ENTITY_TYPES: frozenset[str] = frozenset(
    {"ONTOLOGY_CLASS", "ONTOLOGY_METRIC", "ONTOLOGY_PROPERTY"}
)


@dataclass(frozen=True, slots=True)
class KeyForm:
    """一个关联键的形态判定（不可变）。"""

    #: 形态：``PLAIN`` / ``WITH_ORG`` / ``AMBIGUOUS``。
    form: str
    #: 归属段（仅 ``WITH_ORG`` 有值；当前写入面不产生 ⇒ 恒 ``None``）。
    orgCode: str | None
    #: 去掉归属段后的语义键（比对用 ⇒ 归属段不参与「同一对象」判定）。
    semanticKey: str
    #: 判定依据（中文短语，进盘点 CSV 的说明列）。
    note: str


def splitOrgSegment(entityKey: str) -> tuple[str | None, str]:
    """拆「归属段:语义键」。

    Args:
        entityKey: 原始键。

    Returns:
        ``(orgCode, semanticKey)``；无归属段时 ``orgCode`` 为 ``None``。
        ⚠️ 只拆**第一个**冒号 ⇒ 语义键里含冒号时不会误拆后半段。
    """
    text = (entityKey or "").strip()
    if ORG_SEGMENT_SEPARATOR not in text:
        return None, text
    head, _, tail = text.partition(ORG_SEGMENT_SEPARATOR)
    head = head.strip()
    tail = tail.strip()
    if not head or not tail:
        return None, text
    return head, tail


def classifyEntityKey(
    entityKey: str,
    *,
    ownersByKey: dict[str, tuple[str, ...]] | None = None,
) -> KeyForm:
    """判定关联键的形态（纯函数）。

    Args:
        entityKey: 原始键。
        ownersByKey: ``语义键 → 归属集合``（读库侧给的**去重**结果）。
            ⚠️ 当前 schema 里能区分同号实体的只有 ``entity_mapping.
            source_system``（ERP/SRM/QMS/MDM/PLM）⇒ 读库侧传的是**源系统
            集合**；``organization`` / ``datasource`` 维度在关系键里**根本
            不存在**（R-A01-01 缺口）。
            **只有归属 ≥ 2**时该键才判为 ``AMBIGUOUS``（不可分辨）。

    Returns:
        `KeyForm`。
    """
    orgCode, semanticKey = splitOrgSegment(entityKey)
    if orgCode is not None:
        return KeyForm(
            form=KEY_FORM_WITH_ORG,
            orgCode=orgCode,
            semanticKey=semanticKey,
            note="键自带归属段 ⇒ 可跨组织区分",
        )
    owners = (ownersByKey or {}).get(semanticKey, ())
    distinct = tuple(sorted({o for o in owners if o}))
    if len(distinct) >= 2:
        return KeyForm(
            form=KEY_FORM_AMBIGUOUS,
            orgCode=None,
            semanticKey=semanticKey,
            note=(
                "同号歧义：归属有 "
                f"{len(distinct)} 个（{', '.join(distinct)}）⇒ 裸键不可分辨"
            ),
        )
    return KeyForm(
        form=KEY_FORM_PLAIN,
        orgCode=None,
        semanticKey=semanticKey,
        note="裸语义键（当前写入面唯一支持的形态）",
    )


def isBusinessEntityType(entityType: str) -> bool:
    """该实体类型是否走业务对象码域（``entity_mapping``）。"""
    return entityType in BUSINESS_ENTITY_TYPES


def isKnowledgeEntityType(entityType: str) -> bool:
    """该实体类型是否走知识对象域（本体类 / 指标 / 属性）。"""
    return entityType in KNOWLEDGE_ENTITY_TYPES


def isKnownEntityType(entityType: str) -> bool:
    """该实体类型是否在受支持的取值域内（业务 ∪ 知识）。"""
    return isBusinessEntityType(entityType) or isKnowledgeEntityType(entityType)


def relationTriple(
    documentId: str, entityType: str, entityKey: str, relationType: str
) -> tuple[str, str, str, str]:
    """关系的四元组（**去重与查重的唯一口径**）。

    ⚠️ 四元组里**不含**组织段 ⇒ 组织段只影响「可分辨性」判定，
    不影响「是不是同一个三元组」的判定（否则同一对象换组织写法会
    绕开唯一约束 ⇒ 复制出两条有效关系）。
    """
    return (
        (documentId or "").strip(),
        (entityType or "").strip(),
        (entityKey or "").strip(),
        (relationType or "").strip(),
    )


def isRenameStable(entityType: str, entityKey: str, displayName: str | None) -> bool:
    """更名后键是否仍然稳定（不变量判定，纯函数）。

    口径：**键里不含展示名**才算稳定。

    - 业务对象码域：键 = ``enterprise_code``（展示名在 ``entity_mapping.name``）
      ⇒ 展示名变化不影响键 ⇒ 稳定；
    - 知识对象域：键 = 类名 / 指标名 / 属性名（**本体表里就是主键语义的名字**）
      ⇒ 本体对象「改名」会改键 ⇒ **不稳定**（这是真实缺口，需登记）。
    - 若键里直接含展示名 ⇒ 不稳定。

    Args:
        entityType: 实体类型。
        entityKey: 关联键。
        displayName: 展示名（可空 ⇒ 不做名包含判定）。

    Returns:
        ``True`` ⇒ 更名不改键；``False`` ⇒ 键会随更名漂移。
    """
    key = (entityKey or "").strip()
    if not key:
        return False
    if isBusinessEntityType(entityType):
        # 业务对象域：展示名与编码分离 ⇒ 更名不改键。
        return True
    if isKnowledgeEntityType(entityType):
        # 知识对象域：键**就是**本体主键语义的名字 ⇒ 改名即改键。
        return False
    name = (displayName or "").strip()
    if name and name in key:
        return False
    return True


__all__ = [
    "BUSINESS_ENTITY_TYPES",
    "KEY_FORM_AMBIGUOUS",
    "KEY_FORM_PLAIN",
    "KEY_FORM_WITH_ORG",
    "KNOWLEDGE_ENTITY_TYPES",
    "ORG_SEGMENT_SEPARATOR",
    "KeyForm",
    "classifyEntityKey",
    "isBusinessEntityType",
    "isKnownEntityType",
    "isKnowledgeEntityType",
    "isRenameStable",
    "relationTriple",
    "splitOrgSegment",
]
