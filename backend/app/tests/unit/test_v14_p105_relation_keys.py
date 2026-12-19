"""P1-05 · 关联键规则单测（T02 · 纯函数，不触库）。

覆盖验收矩阵：
- **C01** 供应商更名不改稳定键；
- **C02** 同号异组织 / 同号异源 ⇒ 裸键不可分辨（**不按名称自动合并**）。

⚠️ 这些是**纯函数**用例（不读库、不连图）⇒ 放 ``unit/`` ⇒
CI 的 unit 分片是「路径 sha256 哈希」⇒ 增删文件**不**移动其它文件的归属
⇒ **不需要重算 CI 基线**。
"""

from __future__ import annotations

from app.services.knowledge.relation_keys import (
    KEY_FORM_AMBIGUOUS,
    KEY_FORM_PLAIN,
    KEY_FORM_WITH_ORG,
    classifyEntityKey,
    isBusinessEntityType,
    isKnowledgeEntityType,
    isKnownEntityType,
    isRenameStable,
    relationTriple,
    splitOrgSegment,
)

# ---------------------------------------------------------------------------
# C01：供应商更名不改稳定键
# ---------------------------------------------------------------------------


def test_c01_supplier_rename_keeps_stable_key() -> None:
    """业务对象码域：展示名变化**不改**稳定键（键 = enterprise_code）。"""
    assert isRenameStable("SUPPLIER", "SUP000001", "甲供应商") is True
    assert isRenameStable("SUPPLIER", "SUP000001", "乙供应商（更名后）") is True


def test_c01_knowledge_object_rename_moves_key() -> None:
    """知识对象域：键**就是**本体主键语义的名字 ⇒ 改名即改键（已知缺口）。"""
    assert isRenameStable("ONTOLOGY_CLASS", "DIM_SUPPLIER", "供应商维度") is False
    assert isRenameStable("ONTOLOGY_METRIC", "到货及时率", "准时到货率") is False


def test_c01_key_containing_display_name_is_not_stable() -> None:
    """键里直接含展示名 ⇒ 不稳定（防止把展示名当键用）。"""
    assert isRenameStable("SOMETHING_ELSE", "甲供应商", "甲供应商") is False


# ---------------------------------------------------------------------------
# C02：同号异组织 / 同号异源 ⇒ 不可分辨
# ---------------------------------------------------------------------------


def test_c02_same_code_multiple_owners_is_ambiguous() -> None:
    """同一语义键有 ≥ 2 个归属 ⇒ 判为歧义（裸键不可分辨）。"""
    form = classifyEntityKey(
        "SUP000001", ownersByKey={"SUP000001": ("ERP", "SRM")}
    )
    assert form.form == KEY_FORM_AMBIGUOUS
    assert form.semanticKey == "SUP000001"
    assert "不可分辨" in form.note


def test_c02_single_owner_is_plain() -> None:
    """单一归属 ⇒ 裸键可用。"""
    form = classifyEntityKey("SUP000001", ownersByKey={"SUP000001": ("ERP",)})
    assert form.form == KEY_FORM_PLAIN


def test_c02_key_with_org_segment_is_disambiguated() -> None:
    """带归属段的键 ⇒ 可跨组织区分（未来写入面支持时的形态）。"""
    form = classifyEntityKey(
        "ORG_A:SUP000001", ownersByKey={"SUP000001": ("ERP", "SRM")}
    )
    assert form.form == KEY_FORM_WITH_ORG
    assert form.orgCode == "ORG_A"
    assert form.semanticKey == "SUP000001"


def test_c02_split_only_first_colon() -> None:
    """只拆第一个冒号 ⇒ 语义键里含冒号时后半段不被误拆。"""
    org, semantic = splitOrgSegment("ORG_A:TYPE:KEY")
    assert org == "ORG_A"
    assert semantic == "TYPE:KEY"


def test_c02_no_org_segment_returns_none() -> None:
    org, semantic = splitOrgSegment("SUP000001")
    assert org is None
    assert semantic == "SUP000001"


# ---------------------------------------------------------------------------
# 实体类型域
# ---------------------------------------------------------------------------


def test_entity_type_domains() -> None:
    """业务对象码域与知识对象域互斥，且都在受支持取值域内。"""
    assert isBusinessEntityType("SUPPLIER") is True
    assert isBusinessEntityType("ONTOLOGY_CLASS") is False
    assert isKnowledgeEntityType("ONTOLOGY_PROPERTY") is True
    assert isKnownEntityType("SUPPLIER") is True
    assert isKnownEntityType("ONTOLOGY_METRIC") is True
    assert isKnownEntityType("WHATEVER") is False


def test_relation_triple_is_the_dedupe_key() -> None:
    """四元组（去重与查重的唯一口径）—— 不含展示名。"""
    assert relationTriple(" DOC-1 ", "SUPPLIER", "SUP1", "CONTRACT") == (
        "DOC-1",
        "SUPPLIER",
        "SUP1",
        "CONTRACT",
    )
