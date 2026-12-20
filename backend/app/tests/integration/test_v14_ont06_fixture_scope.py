"""ONT-06 · T01（A01 / E01 / E03）固定真值 + 三种身份访问范围。

真实 PostgreSQL（专用测试库）+ 完整 API 链路 + 真实数据库对象：
- 源库：真实 PG 独立 schema ``THBI`` 装载 D1～D7（只读替身；见
  ``_v14_ont06_support`` 替身边界）；
- 元数据库：真实 ``data_source`` / 本体类 + 确认生效绑定 / ``business_object`` /
  ``data_permission_asset_grant`` 行；
- 执行层：``LocalThbiAdapter`` 仍先过真实 ``assertTablesAllowed``（资产口径 +
  行谓词），再执行真实 SQL。

三种身份：
- ``A``：仅组织 A 行（资产行谓词 ``ORG_CODE = 'A'``）；
- ``A+B``：组织 A/B 行（``ORG_CODE IN ('A','B')``）；
- ``none``：无采购授权（目录 0 / 数据入口 403 / 功能不可用）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.tests.integration._v14_ont06_support import (
    EXPECTED_OVERDUE,
    IDENTITY_HEADERS,
    Ont06World,
    cleanupOnt06World,
    installFixedToday,
    installLocalAdapter,
    seedOnt06World,
    writeEvidenceCsv,
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

OBJECTS_PATH = "/api/v1/business-objects"
WORKBENCH_PATH = "/api/v1/object-workbench"
SUMMARY_PATH = "/api/v1/procurement/pending-delivery/summary"
LINES_PATH = "/api/v1/procurement/pending-delivery/lines"
SITES_PATH = "/api/v1/procurement/pending-delivery/sites"
FEATURE_ACCESS_PATH = "/api/v1/data-permissions/feature-access"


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


def _overdueFromRows(rows: list[dict]) -> dict:
    overdue = [
        row for row in rows
        if row.get("overdueDays") is not None and float(row["overdueDays"]) > 0
    ]
    return {
        "lines": len(overdue),
        "qty": sum(float(row["openQty"] or 0) for row in overdue),
        "rows": overdue,
    }


def _rowsBySample(rows: list[dict], truth: dict) -> dict[str, dict]:
    """用 (组织/PO/行) 映射回样本号 —— 身份可见范围内每样本唯一。"""
    bySample: dict[str, dict] = {}
    for line in truth["lines"]:
        for row in rows:
            if str(row["poNo"]) == line["poNo"] and str(row["poLine"]) == line["poLine"]:
                # 同号跨组织（D1/D5）由 openQty 归属区分（A=30, B=80）
                if line["sample"] == "D5" and float(row["openQty"] or 0) < 50:
                    continue
                if line["sample"] == "D1" and float(row["openQty"] or 0) > 50:
                    continue
                bySample.setdefault(line["sample"], row)
    return bySample


# ---------------------------------------------------------------------------
# C01 / E01：三种身份访问目录与直链
# ---------------------------------------------------------------------------


async def test_c01_three_identities_directory_and_direct_links(
    client: AsyncClient, world: Ont06World
) -> None:
    """目录、详情直链、工作台能力位与功能可用性均按授权收窄。"""
    matrix: list[list[object]] = []

    for identity, expectedCodes in (
        ("A", ["GR", "PO"]),
        ("A+B", ["GR", "PO"]),
        ("none", []),
    ):
        headers = _headers(identity)

        listing = await client.get(OBJECTS_PATH, headers=headers)
        assert listing.status_code == 200, listing.text
        codes = [row["code"] for row in listing.json()]
        assert codes == expectedCodes, (identity, codes)

        detailAllowed = await client.get(f"{OBJECTS_PATH}/PO", headers=headers)
        detailBlocked = await client.get(f"{OBJECTS_PATH}/SUPPLIER", headers=headers)
        qualityBlocked = await client.get(f"{OBJECTS_PATH}/NCR", headers=headers)
        feature = await client.get(
            FEATURE_ACCESS_PATH,
            headers=headers,
            params={"datasourceId": world.datasourceId},
        )
        assert feature.status_code == 200, feature.text
        pendingFeature = next(
            item for item in feature.json()["features"]
            if item["code"] == "pending_delivery"
        )

        if expectedCodes:
            assert detailAllowed.status_code == 200, detailAllowed.text
            assert detailAllowed.json()["name"] == "采购订单"
            assert pendingFeature["allowed"] is True, pendingFeature
        else:
            assert detailAllowed.status_code == 403, detailAllowed.text
            # 拒绝文案不含受限对象标题 / 名称
            assert "采购订单" not in detailAllowed.text
            assert pendingFeature["allowed"] is False, pendingFeature
            assert set(pendingFeature["missingTables"]) == {
                "DWD_PURCHASE_ORDER_DTL",
                "DWD_GOODS_RECEIPT_DTL",
            }

        # 未授权表（附 QUALITY 域也不扩权）与跨域对象一律拒绝且不露标题
        assert detailBlocked.status_code == 403, (identity, detailBlocked.text)
        assert "供应商" not in detailBlocked.text
        assert qualityBlocked.status_code == 403, (identity, qualityBlocked.text)
        assert "质量异常" not in qualityBlocked.text

        workbench = await client.get(f"{WORKBENCH_PATH}/PO", headers=headers)
        assert workbench.status_code == 200, workbench.text
        capabilities = workbench.json()["capabilities"]
        assert capabilities["canQueryInstances"] is bool(expectedCodes), (
            identity, capabilities,
        )
        assert capabilities["canEditFields"] is False

        matrix.append(
            [
                identity,
                ",".join(codes),
                detailAllowed.status_code,
                detailBlocked.status_code,
                qualityBlocked.status_code,
                capabilities["canQueryInstances"],
                pendingFeature["allowed"],
            ]
        )

    writeEvidenceCsv(
        "identity-matrix.csv",
        [
            "identity", "directoryCodes", "poDetailStatus", "supplierDetailStatus",
            "ncrDetailStatus", "canQueryInstances", "pendingFeatureAllowed",
        ],
        matrix,
    )


async def test_c01_none_identity_has_no_data_entry(
    client: AsyncClient, world: Ont06World
) -> None:
    """无采购权限：确定性问答/明细入口 403，无数量或明细返回。"""
    headers = _headers("none")

    summary = await client.get(SUMMARY_PATH, headers=headers)
    lines = await client.get(LINES_PATH, headers=headers)
    sites = await client.get(SITES_PATH, headers=headers)

    assert summary.status_code == 403, summary.text
    assert lines.status_code == 403, lines.text
    assert sites.status_code == 403, sites.text
    for response in (summary, lines, sites):
        assert "openQty" not in response.text
        assert "PO01" not in response.text


# ---------------------------------------------------------------------------
# T01 / E03：固定真值对账（A / A+甲 / A+B）与绑定缺口登记
# ---------------------------------------------------------------------------


async def test_t01_fixture_truth_and_identity_reconciliation(
    client: AsyncClient, world: Ont06World
) -> None:
    """A+甲 与真值完全一致；A / A+B 的差异如实登记（不改预期迁就实现）。"""
    truth = world.truth
    assert truth["aggregates"]["A"]["qty"] == EXPECTED_OVERDUE["A"]["qty"] == 60

    results: dict[str, dict] = {}
    for scope, identity, params in (
        ("A", "A", {"limit": 50}),
        ("A+supplier甲", "A", {"limit": 50, "supplierKeys": "甲"}),
        ("A+B", "A+B", {"limit": 50}),
    ):
        response = await client.get(
            LINES_PATH, headers=_headers(identity), params=params
        )
        assert response.status_code == 200, (scope, response.text)
        body = response.json()
        rows = body["rows"]
        overdue = _overdueFromRows(rows)
        results[scope] = {
            "rows": rows,
            "total": body["total"],
            "overdue": overdue,
        }

        if scope == "A+supplier甲":
            # 该范围不含 D7（乙）/D4（乙）⇒ 现实现即与真值一致
            assert overdue["lines"] == 1, overdue
            assert overdue["qty"] == 30, overdue

    # A：D1 仅返回组织 A 的收货（30 件，不混入 B/PO01-10 的 20 件）⇒ 30
    aBySample = _rowsBySample(results["A"]["rows"], truth)
    assert float(aBySample["D1"]["openQty"]) == 30
    assert float(aBySample["D2"]["openQty"]) == 40
    assert float(aBySample["D2"]["overdueDays"]) == 0, "D2 当天到期不逾期"
    assert aBySample["D4"]["overdueDays"] is None, "无日期不逾期"
    assert float(aBySample["D6"]["openQty"]) == 30, "D6 净收货扣减冲销"
    assert "D3" not in aBySample, "D3 已交齐（未交 0）不进明细"
    # A 的 PO01-10 只能出现一行（组织 B 的 D5 不可见）
    po01RowsA = [
        row for row in results["A"]["rows"]
        if row["poNo"] == "PO01" and str(row["poLine"]) == "10"
    ]
    assert len(po01RowsA) == 1, po01RowsA

    # A+B：两组组织的同号行都可见（2 行 PO01-10），但当前绑定无组织分组 ⇒
    # 收货聚合跨组织碰撞（D1/D5 都被算成 10 件）⇒ 与真值 3 行 140 件不符。
    po01RowsAB = [
        row for row in results["A+B"]["rows"]
        if row["poNo"] == "PO01" and str(row["poLine"]) == "10"
    ]
    assert len(po01RowsAB) == 2, po01RowsAB

    actualAgg = {
        scope: {
            "lines": data["overdue"]["lines"],
            "qty": data["overdue"]["qty"],
        }
        for scope, data in results.items()
    }
    # 真值（任务书原文）
    expectedAgg = {
        scope: {"lines": expected["lines"], "qty": expected["qty"]}
        for scope, expected in EXPECTED_OVERDUE.items()
    }

    # 缺口登记：
    # - A：D7 已关闭未过滤 ⇒ 实际 3 行 80 件（真值 2 行 60 件）
    # - A+B：跨组织同号收货碰撞 + D7 ⇒ 实际 4 行 70 件（真值 3 行 140 件）
    assert actualAgg["A"] == {"lines": 3, "qty": 80.0}, actualAgg["A"]
    assert actualAgg["A+B"] == {"lines": 4, "qty": 70.0}, actualAgg["A+B"]
    assert actualAgg["A"] != expectedAgg["A"]
    assert actualAgg["A+B"] != expectedAgg["A+B"]
    assert actualAgg["A+supplier甲"] == expectedAgg["A+supplier甲"]

    summaryA = await client.get(SUMMARY_PATH, headers=_headers("A"))
    assert summaryA.status_code == 200, summaryA.text
    summaryBodyA = summaryA.json()
    # 无日期异常未单列（excludedRows 只计欠交量 ≥1e6）
    assert summaryBodyA["summary"]["excludedRows"] == 0

    writeEvidenceJson(
        "fixture-truth.json",
        {
            "truth": truth,
            "actualAggregates": actualAgg,
            "expectedAggregates": expectedAgg,
            "summaryA": summaryBodyA["summary"],
            "A_rows": results["A"]["rows"],
            "A+supplier甲_rows": results["A+supplier甲"]["rows"],
            "A+B_rows": results["A+B"]["rows"],
        },
    )
    writeEvidenceCsv(
        "reconciliation.csv",
        [
            "scope", "expectedLines", "expectedQty", "actualLines", "actualQty",
            "matchesTruth", "note",
        ],
        [
            [
                "A", expectedAgg["A"]["lines"], expectedAgg["A"]["qty"],
                actualAgg["A"]["lines"], actualAgg["A"]["qty"], "NO",
                "D7 已关闭未排除（+1 行 +20）；D4 日期异常未单列",
            ],
            [
                "A+supplier甲", expectedAgg["A+supplier甲"]["lines"],
                expectedAgg["A+supplier甲"]["qty"],
                int(actualAgg["A+supplier甲"]["lines"]),
                actualAgg["A+supplier甲"]["qty"], "YES", "",
            ],
            [
                "A+B", expectedAgg["A+B"]["lines"], expectedAgg["A+B"]["qty"],
                actualAgg["A+B"]["lines"], actualAgg["A+B"]["qty"], "NO",
                "收货聚合未按组织分组 ⇒ D1/D5 同号碰撞（各 10 而非 30/80）；"
                "D7 已关闭未排除（+1 行 +20）",
            ],
        ],
    )
    writeEvidenceJson(
        "binding-gaps.json",
        {"gaps": truth["bindingGaps"]},
    )
