"""D01.02 · 三方言标识规则与视图歧义（V1.4 复验）。

## 本轮要证明什么

V1.3（P0-01 T04）已把「资产键 = 方言标识符」落地，但**证据只到执行层**
（``test_p0_01_v13_dialect_execution.py`` 的 15 行台账）。**标识规则本身**
（未加引号 ⇒ 按方言折叠大小写；加引号 ⇒ 原样保留）没有独立固化 ⇒
方言口径一旦漂移，台账仍可能「全绿」而键已对不上。

本文件把三方言的标识规则**逐条钉死**：

- **Oracle**：未加引号 ⇒ **大写**；``"MixedCase"`` ⇒ 原样。
- **MySQL / PostgreSQL**：未加引号 ⇒ **小写**；``"MixedCase"`` ⇒ 原样。
- **视图歧义**：目录条目 ``object_type=VIEW`` 但**没有基表依赖** ⇒
  引用**无法唯一解析** ⇒ 执行层按 fail-closed 拒绝（不按普通表放行）。

## 为什么是纯函数层

``foldIdentifier`` / ``parseAssetKeyReference`` 是**纯函数**（不 import 任何
``app.*`` 模块）⇒ 本文件不需要数据库 ⇒ 可离线复跑（CI 无业务库也能跑）。
视图歧义的**目录侧**行为需要数据库 ⇒ 放在集成测试（见
``test_v14_d01_role_snapshot.py``）。
"""

from __future__ import annotations

import pytest

from app.services.data_asset_key import (
    OBJECT_TYPE_TABLE,
    OBJECT_TYPE_UNKNOWN,
    OBJECT_TYPE_VIEW,
    canonicalAssetKey,
    foldIdentifier,
    parseAssetKeyReference,
    parseCanonicalAssetKey,
    sameAsset,
)
from app.services.data_table_keys import extractReferencedRefs, extractReferencedTables

#: 本文件全部是**同步纯函数**断言 ⇒ 不挂 ``pytestmark = asyncio``。


# ---------------------------------------------------------------------------
# 未加引号标识符的方言折叠
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dialect", "expected"),
    [
        ("oracle", "PURCHASE_ORDER"),
        ("mysql", "purchase_order"),
        ("postgresql", "purchase_order"),
        ("postgres", "purchase_order"),
    ],
)
def test_unquoted_identifier_folds_per_dialect(dialect: str, expected: str) -> None:
    """未加引号的标识符按方言折叠（Oracle 大写 / PG·MySQL 小写）。"""
    assert foldIdentifier("Purchase_Order", quoted=False, dialect=dialect) == expected


@pytest.mark.parametrize("dialect", ["oracle", "mysql", "postgresql"])
def test_quoted_identifier_keeps_original_case(dialect: str) -> None:
    """加引号的标识符**原样保留**（大小写敏感）。"""
    assert foldIdentifier("Purchase_Order", quoted=True, dialect=dialect) == (
        "Purchase_Order"
    )


def test_oracle_and_postgres_fold_to_different_case() -> None:
    """同一字面量在 Oracle 与 PG 下折叠结果**不同** ⇒ 键不可跨方言复用。"""
    oracle = foldIdentifier("Order_Detail", quoted=False, dialect="oracle")
    postgres = foldIdentifier("Order_Detail", quoted=False, dialect="postgresql")
    assert oracle == "ORDER_DETAIL"
    assert postgres == "order_detail"
    assert oracle != postgres


# ---------------------------------------------------------------------------
# 引用解析（OWNER.TABLE / "OWNER"."TABLE" / TABLE）
# ---------------------------------------------------------------------------


def test_owner_qualified_reference_resolves_owner_and_name() -> None:
    """``OWNER.TABLE`` ⇒ owner + name（按方言折叠）。"""
    ref = parseAssetKeyReference("PURCHASE.PURCHASE_ORDER", dialect="oracle")
    assert ref is not None
    assert ref.owner == "PURCHASE"
    assert ref.name == "PURCHASE_ORDER"


def test_quoted_reference_preserves_case_in_both_segments() -> None:
    """``"Owner"."Table"`` ⇒ 两段都原样保留（PG 下大小写敏感）。"""
    ref = parseAssetKeyReference('"Mixed"."MixedTable"', dialect="postgresql")
    assert ref is not None
    assert ref.owner == "Mixed"
    assert ref.name == "MixedTable"


def test_bare_reference_has_empty_owner() -> None:
    """裸名引用 ⇒ owner 为空串（调用方须自行消歧）。"""
    ref = parseAssetKeyReference("PURCHASE_ORDER", dialect="oracle")
    assert ref is not None
    assert ref.owner == ""
    assert ref.name == "PURCHASE_ORDER"


def test_three_segment_reference_keeps_last_two() -> None:
    """``db.owner.table`` ⇒ 取 ``owner.table``（db 段不参与）。"""
    ref = parseAssetKeyReference("mydb.PURCHASE.PURCHASE_ORDER", dialect="oracle")
    assert ref is not None
    assert ref.owner == "PURCHASE"
    assert ref.name == "PURCHASE_ORDER"


@pytest.mark.parametrize("raw", ["", "   ", "."])
def test_unparseable_reference_returns_none(raw: str) -> None:
    """脏引用 ⇒ ``None``（解析不出 ⇒ 调用方按未解析处理，不猜）。"""
    assert parseAssetKeyReference(raw, dialect="oracle") is None


def test_unbalanced_quote_is_kept_literally_not_dropped() -> None:
    """引号**不配对** ⇒ 按未加引号处理（名字带残缺引号保留）。

    ⚠️ 刻意**不**返回 ``None``：残缺引号的名字在目录里**匹配不到任何条目**
    ⇒ 解析链按「无法唯一解析」fail-closed 拒绝（而不是静默当成合法名字）。
    """
    ref = parseAssetKeyReference('"', dialect="oracle")
    assert ref is not None
    assert ref.name == '"'
    assert ref.owner == ""


# ---------------------------------------------------------------------------
# 规范键（持久化串）
# ---------------------------------------------------------------------------


def test_canonical_key_omits_datasource_id_and_round_trips() -> None:
    """规范键**不含 datasourceId**（由授权行的 ``datasource_id`` 列承担）。

    ⇒ 同一 (库, owner, 名) 在两个数据源上**键串相同** ⇒ 键本身**不足以**
    区分数据源 ⇒ 隔离必须靠 ``datasource_id`` 列 + 目录上下文。
    这正是 D01 的跨源同名反证的根因。

    ⚠️ ``parseAssetKeyReference`` 不带 database（那是**引用侧**解析）
    ⇒ 规范串的 database 段为空串（``v1:UNKNOWN::PURCHASE:PURCHASE_ORDER``）。
    """
    key = parseAssetKeyReference("PURCHASE.PURCHASE_ORDER", dialect="oracle")
    assert key is not None
    canonical = canonicalAssetKey(key)
    assert canonical == "v1:UNKNOWN::PURCHASE:PURCHASE_ORDER"

    ds1 = key.withDatasource(1)
    ds2 = key.withDatasource(2)
    assert canonicalAssetKey(ds1) == canonicalAssetKey(ds2)
    assert not sameAsset(ds1, ds2), "datasourceId 不在串里，但 sameAsset 必须区分数据源"


def test_canonical_key_uses_documented_segment_order() -> None:
    """规范键段序 = 版本:对象类型:库:owner:名（``parseCanonicalAssetKey`` 可逆）。"""
    from app.services.data_asset_key import AssetKey

    canonical = canonicalAssetKey(
        AssetKey(
            datasourceId=7,
            database="THBI",
            owner="PURCHASE",
            objectType=OBJECT_TYPE_TABLE,
            name="PURCHASE_ORDER",
        )
    )
    assert canonical == "v1:TABLE:THBI:PURCHASE:PURCHASE_ORDER"
    parsed = parseCanonicalAssetKey(canonical)
    assert parsed is not None
    assert parsed.database == "THBI"
    assert parsed.owner == "PURCHASE"
    assert parsed.objectType == OBJECT_TYPE_TABLE
    assert parsed.name == "PURCHASE_ORDER"


@pytest.mark.parametrize(
    "dirty",
    [
        None,
        "",
        "v1:UNKNOWN:THBI:PURCHASE",
        "v1:UNKNOWN:THBI:PURCHASE:PURCHASE_ORDER:EXTRA",
        "v2:UNKNOWN:THBI:PURCHASE:PURCHASE_ORDER",
        "v1:WEIRD:THBI:PURCHASE:PURCHASE_ORDER",
    ],
)
def test_dirty_canonical_key_returns_none(dirty: str | None) -> None:
    """脏规范键 ⇒ ``None``（不猜、不放行）。"""
    assert parseCanonicalAssetKey(dirty) is None


def test_view_object_type_is_preserved_in_key() -> None:
    """``VIEW`` 与 ``TABLE`` 的键**不同** ⇒ 授权侧与引用侧口径一致。"""
    from app.services.data_asset_key import AssetKey

    tableKey = canonicalAssetKey(
        AssetKey(
            datasourceId=1,
            database="THBI",
            owner="PURCHASE",
            objectType=OBJECT_TYPE_TABLE,
            name="ORD",
        )
    )
    viewKey = canonicalAssetKey(
        AssetKey(
            datasourceId=1,
            database="THBI",
            owner="PURCHASE",
            objectType=OBJECT_TYPE_VIEW,
            name="ORD",
        )
    )
    assert tableKey != viewKey
    assert OBJECT_TYPE_UNKNOWN != OBJECT_TYPE_VIEW


# ---------------------------------------------------------------------------
# SQL 引用抽取（owner 感知）
# ---------------------------------------------------------------------------


def test_extracted_refs_keep_owner_qualification() -> None:
    """owner 限定引用被**保留** ⇒ 同名不同 owner 可区分。"""
    refs = extractReferencedRefs(
        "SELECT ID FROM PURCHASE.PURCHASE_ORDER JOIN FINANCE.PURCHASE_ORDER ON 1=1",
        dialect="oracle",
    )
    pairs = {(ref.owner, ref.name) for ref in refs}
    assert ("PURCHASE", "PURCHASE_ORDER") in pairs
    assert ("FINANCE", "PURCHASE_ORDER") in pairs


def test_extracted_tables_are_bare_names() -> None:
    """裸名抽取**丢掉 owner 段**（与旧行为逐字一致 ⇒ 零回归）。"""
    tables = extractReferencedTables(
        "SELECT ID FROM PURCHASE.PURCHASE_ORDER", dialect="oracle"
    )
    assert tables == frozenset({"PURCHASE_ORDER"})


def test_same_name_different_owner_collapses_in_bare_name_view() -> None:
    """同名不同 owner 在**裸名**口径下确实不可区分 ⇒ 这正是资产键存在的理由。"""
    tables = extractReferencedTables(
        "SELECT ID FROM PURCHASE.ORDER_DETAIL, FINANCE.ORDER_DETAIL", dialect="oracle"
    )
    assert tables == frozenset({"ORDER_DETAIL"})
