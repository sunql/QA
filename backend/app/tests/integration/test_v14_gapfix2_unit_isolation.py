"""V1.4 缺口修复线 2 · ``UNIT_GROUPING``（单位隔离）集成测试。

真实 PostgreSQL（专用测试库）+ 完整 API 链路 + 真实数据库对象：
- 源库：真实 PG 独立 schema ``thbi`` 装载 D1–D7（只读替身，先过真实
  ``assertTablesAllowed``）；
- 元数据库：真实本体类 / 属性 / 确认生效绑定 / 行级授权；
- 入口：``/api/v1/procurement/pending-delivery/summary|lines``（HTTP）。

三情形（ONT-06 登记缺口 ``UNIT_GROUPING`` 的关闭判据）：

1. **单位缺失** ⇒ fail-closed：422 + 原因码 ``BINDING_MISSING_UNIT``（不猜、不静默加总）；
2. **单位相同**（全部「件」）⇒ 汇总照常给总量，并标出单位；
3. **单位不同**（混「件」/「吨」）⇒ **不给跨单位总量**，按单位分组汇报。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests.integration._v14_ont06_support import (
    IDENTITY_HEADERS,
    Ont06World,
    cleanupOnt06World,
    installFixedToday,
    installLocalAdapter,
    seedOnt06World,
)
from app.tests.integration.test_ontology_binding_resolver_api import (
    _seedClassWithProperties,
    _seedThbiDataSource,
)

pytestmark = pytest.mark.asyncio

SUMMARY_PATH = "/api/v1/procurement/pending-delivery/summary"
LINES_PATH = "/api/v1/procurement/pending-delivery/lines"

#: 物理源库（真实 PG schema）里的订单行表。
_ORDER_TABLE = "thbi.dwd_purchase_order_dtl"


@pytest.fixture(autouse=True)
def _clearCaches():
    """权限缓存 / 待到货同日缓存都是进程级单例 ⇒ 用例间清理。"""
    from app.services.data_permission_service import getDataPermissionService
    from app.services.pending_delivery_query import _PENDING_RESULT_CACHE

    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    yield
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()


@pytest.fixture()
async def world(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    seeded = await seedOnt06World(dbSession)
    installFixedToday(monkeypatch)
    installLocalAdapter(monkeypatch, seeded)
    try:
        yield seeded
    finally:
        await cleanupOnt06World(dbSession)


def _headers(identity: str) -> dict[str, str]:
    return dict(IDENTITY_HEADERS[identity])


def _qty(value: object) -> float:
    """数量取 float（汇总值在响应里是字符串/数字两种形状 ⇒ 统一按数值比）。"""
    return float(value or 0)


async def _summary(client: AsyncClient, identity: str = "A") -> dict:
    response = await client.get(SUMMARY_PATH, headers=_headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["summary"]


async def _lines(client: AsyncClient, identity: str = "A") -> list[dict]:
    response = await client.get(
        f"{LINES_PATH}?limit=50", headers=_headers(identity)
    )
    assert response.status_code == 200, response.text
    return response.json()["rows"]


async def _dropUnitBinding(dbSession: AsyncSession) -> None:
    """把订单行类的**单位属性绑定**删掉（模拟「绑定判不出单位」）。"""
    await dbSession.execute(
        text(
            "DELETE FROM procurement_property_binding WHERE property_id IN ("
            "  SELECT op.id FROM ontology_property op"
            "  JOIN ontology_class oc ON op.class_id = oc.id"
            "  WHERE op.property_name = 'UNIT'"
            "    AND oc.class_name = 'DWD_PURCHASE_ORDER_DTL')"
        )
    )
    await dbSession.commit()


async def _setUnit(dbSession: AsyncSession, poNo: str, unit: str) -> None:
    """改某条订单行的单位（物理源库；用于构造混单位场景）。"""
    await dbSession.execute(
        text(f"UPDATE {_ORDER_TABLE} SET unit = :unit WHERE po_no = :poNo"),
        {"unit": unit, "poNo": poNo},
    )
    await dbSession.commit()


async def test_missing_unit_binding_fails_closed_with_reason(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    """单位属性没绑 ⇒ 明确拒绝（422 + 原因码），不返回任何数量。"""
    await _dropUnitBinding(dbSession)

    response = await client.get(SUMMARY_PATH, headers=_headers("A"))

    assert response.status_code == 422, response.text
    body = response.json()
    assert body["details"]["reason"] == "BINDING_MISSING_UNIT"
    assert "openQty" not in response.text


async def test_same_unit_keeps_the_total(
    client: AsyncClient, world: Ont06World
) -> None:
    """单位一致（全部「件」）⇒ 汇总照常给总量，并标出单位。"""
    summary = await _summary(client, "A")
    rows = await _lines(client, "A")

    assert summary["unit"] == "件"
    assert summary["mixedUnits"] is False
    assert len(summary["byUnit"]) == 1
    assert summary["byUnit"][0]["unit"] == "件"
    # 总量与明细逐行之和一致（同一口径，不跨单位）。
    assert _qty(summary["openQty"]) == pytest.approx(
        sum(_qty(row["openQty"]) for row in rows)
    )
    assert _qty(summary["openQty"]) == _qty(summary["byUnit"][0]["openQty"])
    assert all(row["unit"] == "件" for row in rows)


async def test_different_units_are_not_summed_together(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    """单位不一致 ⇒ 不给跨单位总量，按单位分组汇报（不丢数据）。"""
    await _setUnit(dbSession, "PO04", "吨")

    summary = await _summary(client, "A")
    rows = await _lines(client, "A")

    assert summary["mixedUnits"] is True
    assert summary["openQty"] is None
    assert summary["unit"] is None
    units = sorted(bucket["unit"] for bucket in summary["byUnit"])
    assert units == ["件", "吨"]
    # 分单位合计 == 明细逐行之和（只是不合并成一个数）。
    assert sum(_qty(bucket["openQty"]) for bucket in summary["byUnit"]) == (
        pytest.approx(sum(_qty(row["openQty"]) for row in rows))
    )
    # 明细行各自带单位。
    assert {row["unit"] for row in rows} == {"件", "吨"}


async def test_by_supplier_is_split_by_unit(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    """按供应商分组同样按单位分开（同一供应商的两种单位不合并）。"""
    await _setUnit(dbSession, "PO04", "吨")

    response = await client.get(SUMMARY_PATH, headers=_headers("A"))
    assert response.status_code == 200, response.text
    bySupplier = response.json()["bySupplier"]

    assert bySupplier, "按供应商分组不应为空"
    assert all("unit" in item for item in bySupplier)
    units = {item["unit"] for item in bySupplier}
    assert units <= {"件", "吨"}


# ---------------------------------------------------------------------------
# 种子 fail-fast：本体缺单位属性 ⇒ 补录当场报错（不产出「能算但口径错」的行）
# ---------------------------------------------------------------------------

_ORDER_PROPERTIES = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "ITEM_CODE": "ITEM_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    # #269 的采购口径能力（组织 / 关闭状态）：缺了种子会先因**组织键**失败 ⇒
    # 本用例要断言的是**单位属性**缺失这一条 ⇒ 先把组织 / 状态补齐。
    "ORG_CODE": "ORG_CODE",
    "ORDER_STATUS": "ORDER_STATUS",
}
_RECEIPT_PROPERTIES = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ITEM_DESC": "ITEM_DESC",
    "RCV_DATE": "RCV_DATE",
    "ORG_CODE": "ORG_CODE",
}
_FACILITY_PROPERTIES = {"FCY_0": "FCY_0", "FCYNAM_0": "FCYNAM_0"}


async def test_seed_fails_fast_when_unit_property_missing(
    dbSession: AsyncSession,
) -> None:
    """本体没有单位属性 ⇒ 种子**当场失败**（不产出「补录成功但工具一调 422」）。"""
    from app.infrastructure.database import getSessionFactory
    from scripts.seed_procurement_bindings import seed_procurement_bindings

    await _seedThbiDataSource(dbSession)
    await _seedClassWithProperties(
        dbSession,
        className="DWD_PURCHASE_ORDER_DTL",
        propertyColumns=_ORDER_PROPERTIES,
        stalePrefix="",
    )
    await _seedClassWithProperties(
        dbSession,
        className="DWD_GOODS_RECEIPT_DTL",
        propertyColumns=_RECEIPT_PROPERTIES,
        stalePrefix="",
    )
    await _seedClassWithProperties(
        dbSession,
        className="DIM_FACILITY",
        propertyColumns=_FACILITY_PROPERTIES,
        stalePrefix="",
    )
    await dbSession.commit()

    with pytest.raises(RuntimeError) as exc:
        await seed_procurement_bindings(getSessionFactory())

    assert "单位属性" in str(exc.value)
    assert "BINDING_MISSING_UNIT" in str(exc.value)


async def test_gap_registry_marks_unit_grouping_closed() -> None:
    """缺口台账留痕：``UNIT_GROUPING`` 已关闭（**保留原始登记原文**）。

    两条修复线合流后所有缺口都关闭 ⇒ ``BINDING_GAPS`` 为空，
    ``UNIT_GROUPING`` 移入 ``RESOLVED_GAPS``（附关闭信息）。
    """
    from app.tests.integration._v14_ont06_support import BINDING_GAPS, RESOLVED_GAPS

    assert {gap["gap"] for gap in BINDING_GAPS} == set()
    resolved = {gap["gap"]: gap for gap in RESOLVED_GAPS}
    assert "UNIT_GROUPING" in resolved
    assert resolved["UNIT_GROUPING"]["closedBy"] == "2026-12-20-v14-gapfix2"
    # 原始登记描述**保留**（不改写历史，只追加关闭信息）。
    assert "当前绑定无单位属性" in resolved["UNIT_GROUPING"]["detail"]
