"""V1.5 B 线 · INT-01（统一语义查询 C4 下游贯通）真实 PG 全链路验收。

覆盖 C01–C09：统一语义查询服务经 ONT-04 汇总 / 下钻两个入口接线（**逐入口开关**，
默认关）后的真值、异常行、混合单位、权限、语义版本、缓存失效与回退。
夹具复用 ONT-04 的 D1–D7 采购真值世界（真实 PG + 真实只读事务 + 完整 API 链路）。
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import DataSource
from app.domain.semantic_manifest_schema import canonicalManifestJson
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import business_db_pool as pool
from app.infrastructure import database as dbModule
from app.services import object_instance_service, object_knowledge_service
from app.services.data_permission_service import getDataPermissionService
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.services.semantic_registry_service import semanticRegistry
from app.services.unified_semantic_query import clearUnifiedQueryCache
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    BASE_PATH,
    FIXED_TODAY,
    KPI_CODE,
    OBJECT_CODE,
    byPoLine,
    cleanupBusinessSchema,
    getPath,
    rowKeys,
    seedOnt04World,
)

pytestmark = pytest.mark.asyncio


def _setEntries(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("UNIFIED_SEMANTIC_QUERY_ENTRIES", value)
    getSettings.cache_clear()


@pytest.fixture(autouse=True)
async def _unifiedIsolation(dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(object_instance_service, "_today", lambda: FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: FIXED_TODAY)
    object_instance_service.clearObjectInstanceCache()
    clearUnifiedQueryCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    semanticRegistry.invalidate()
    await pool.reset_pool()
    yield
    object_instance_service.clearObjectInstanceCache()
    clearUnifiedQueryCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    getSettings.cache_clear()
    await cleanupBusinessSchema(dbSession)
    await pool.reset_pool()


@pytest.fixture()
async def unifiedClient(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "true")
    monkeypatch.setenv(
        "UNIFIED_SEMANTIC_QUERY_ENTRIES",
        "workbench_drilldown,workbench_summary",
    )
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


async def _addRelease(
    session: AsyncSession, *, version: str, status: str
) -> int:
    manifest = {
        "manifestVersion": "v2",
        "businessObjects": [{"code": OBJECT_CODE}],
    }
    canonical = canonicalManifestJson(manifest)
    row = SemanticRelease(
        version=version,
        status=status,
        manifest_json=manifest,
        manifest_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        created_by="v15-int01",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    semanticRegistry.invalidate()
    return int(row.id)


async def _insertReceipt(
    session: AsyncSession, *, poNo: str, line: int, qty: float, org: str
) -> None:
    await session.execute(
        text(
            "INSERT INTO thbi.dwd_goods_receipt_dtl "
            "(po_no, po_line_no, rcv_qty_stu, org_code) VALUES (:po, :line, :qty, :org)"
        ),
        {"po": poNo, "line": line, "qty": qty, "org": org},
    )
    await session.commit()


@pytest.mark.parametrize(
    ("seedKwargs", "expectedReason"),
    [
        ({"withOrgBinding": False}, "BINDING_MISSING_ORG_KEY"),
        ({"withStatusBinding": False}, "BINDING_MISSING_STATUS"),
    ],
)
async def test_c01_missing_binding_keys_unavailable_never_zero(
    unifiedClient: AsyncClient,
    dbSession: AsyncSession,
    seedKwargs: dict,
    expectedReason: str,
) -> None:
    world = await seedOnt04World(dbSession, **seedKwargs)

    instances = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
    )
    assert instances.status_code == 200, instances.text
    body = instances.json()
    assert body["state"] == "UNAVAILABLE"
    assert body["reason"] == expectedReason
    assert body["total"] is None
    assert body["rows"] == []
    assert body["summary"] is None
    assert body["queryHash"]

    metric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.adminHeaders,
        orgCodes="A",
    )
    assert metric.status_code == 200, metric.text
    mbody = metric.json()
    assert mbody["state"] == "UNAVAILABLE"
    assert mbody["reason"] == expectedReason
    assert mbody["summary"] is None
    assert mbody["source"] == "UNIFIED_SEMANTIC_QUERY"


async def test_c02_truth_d1_d7_and_excluded_rows_both_entries(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)

    resp = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "READY"
    assert body["total"] == 4  # D1 / D2 / D4 / D6（D3 结清、D7 关闭、PO06 异常）
    summary = body["summary"]
    assert summary["overdueLines"] == 2
    assert float(summary["overdueQty"]) == 60.0
    assert summary["missingDateLines"] == 1
    assert summary["excludedRows"] == 1
    assert summary["openLines"] == 4
    assert float(summary["openQty"]) == 120.0
    assert summary["unit"] == "件"
    assert body["rows"][0]["unit"] == "件"

    rows = byPoLine(body)
    assert ("A", "PO01-10") in rows
    assert rows[("A", "PO04-10")]["receivedQty"] == 50.0  # 60 - 10 冲销
    assert rows[("A", "PO03-10")]["dateMissing"] is True
    assert ("A", "PO05-10") not in rows  # 已关闭排除
    assert ("B", "PO01-10") not in rows
    assert [row["poNo"] for row in body["excludedRows"]] == ["PO06"]
    assert body["semanticVersion"] is None  # 无 ACTIVE 发布 ⇒ 不编造版本号
    assert body["queryHash"]

    metric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
    )
    assert metric.status_code == 200, metric.text
    mbody = metric.json()
    assert mbody["state"] == "READY"
    assert mbody["source"] == "UNIFIED_SEMANTIC_QUERY"
    assert mbody["summary"] == summary
    assert mbody["excludedRows"] == body["excludedRows"]


async def test_c03_supplier_and_scope_expansion_same_rows_and_unit(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)

    jia = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        supplierKeys="JIA",
        overdueOnly="true",
    )
    assert jia.status_code == 200, jia.text
    jbody = jia.json()
    assert jbody["total"] == 1
    assert rowKeys(jbody) == ["A:PO01:10"]
    assert jbody["rows"][0]["unit"] == "件"
    assert float(jbody["summary"]["overdueQty"]) == 30.0

    jiaMetric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
        supplierKeys="JIA",
    )
    mbody = jiaMetric.json()
    assert mbody["summary"]["overdueLines"] == 1
    assert float(mbody["summary"]["overdueQty"]) == 30.0
    assert mbody["summary"]["unit"] == "件"

    ab = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userABHeaders,
        orgCodes="A,B",
        overdueOnly="true",
    )
    assert ab.status_code == 200, ab.text
    abbody = ab.json()
    assert abbody["total"] == 3
    assert rowKeys(abbody) == ["B:PO01:10", "A:PO01:10", "A:PO04:10"]
    assert {row["unit"] for row in abbody["rows"]} == {"件"}
    assert abbody["summary"]["overdueLines"] == 3
    assert float(abbody["summary"]["overdueQty"]) == 140.0

    abMetric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userABHeaders,
        orgCodes="A,B",
    )
    abm = abMetric.json()
    assert abm["summary"]["overdueLines"] == 3
    assert float(abm["summary"]["overdueQty"]) == 140.0
    assert abm["summary"]["unit"] == "件"


async def test_c04_c09_row_level_digest_survives_equal_total_adjustment(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)

    first = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        overdueOnly="true",
    )
    assert first.json()["total"] == 2
    assert float(first.json()["summary"]["overdueQty"]) == 60.0

    # D1 同日再收 30 ⇒ 只剩 D6 的 30
    await _insertReceipt(dbSession, poNo="PO01", line=10, qty=30, org="A")
    second = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        overdueOnly="true",
    )
    b2 = second.json()
    assert b2["total"] == 1
    assert rowKeys(b2) == ["A:PO04:10"]
    assert float(b2["summary"]["overdueQty"]) == 30.0

    # 跨行等量调整：D1 净收 -30（未交回到 30）、D6 净收 +30（未交归 0）
    # ⇒ 总量仍是 30，但行级结果从 D6 切到 D1；仅凭总量判缓存会返回旧行。
    await _insertReceipt(dbSession, poNo="PO01", line=10, qty=-30, org="A")
    await _insertReceipt(dbSession, poNo="PO04", line=10, qty=30, org="A")
    third = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        overdueOnly="true",
    )
    b3 = third.json()
    assert b3["total"] == 1
    assert rowKeys(b3) == ["A:PO01:10"]
    assert float(b3["summary"]["overdueQty"]) == 30.0


async def test_c05_draft_never_participates_pinned_rejected_active_traceable(
    unifiedClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = await seedOnt04World(dbSession)
    draftId = await _addRelease(dbSession, version="v-draft", status="DRAFT")

    # 未钉住：草稿不参与 ⇒ semanticVersion 必须为 null（不得冒充 v-draft）
    before = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    b0 = before.json()
    assert b0["state"] == "READY"
    assert b0["semanticVersion"] is None
    assert any("c4_release_unavailable" in w for w in b0["warnings"])

    # 钉住草稿：拒绝降级（不可用），不返回全量/零值
    pinned = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        releaseId=draftId,
    )
    bp = pinned.json()
    assert bp["state"] == "UNAVAILABLE"
    assert bp["reason"] == "c4_release_inactive"
    assert bp["total"] is None
    assert bp["rows"] == []

    pinnedMetric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
        semanticVersion="v-draft",
    )
    mp = pinnedMetric.json()
    assert mp["state"] == "UNAVAILABLE"
    assert mp["reason"] == "c4_release_inactive"
    assert mp["summary"] is None

    activeId = await _addRelease(dbSession, version="v-active", status="ACTIVE")
    after = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    ba = after.json()
    assert ba["state"] == "READY"
    assert ba["semanticVersion"] == "v-active"
    assert ba["semanticReleaseId"] == activeId
    assert ba["semanticReleaseId"] != draftId

    afterMetric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
    )
    assert afterMetric.json()["semanticVersion"] == "v-active"

    # 开关清空回退旧路径（该路径不消费语义版本 ⇒ 字段为 null）
    _setEntries(monkeypatch, "")
    legacy = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    bl = legacy.json()
    assert bl["state"] == "READY"
    assert bl["semanticVersion"] is None
    assert bl["queryHash"] is None


async def test_c06_mixed_units_not_summed_and_errors_not_swallowed(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)
    await dbSession.execute(
        text(
            "INSERT INTO thbi.dwd_purchase_order_dtl VALUES "
            "(:po, :line, :qty, :odate, :sup, :site, :exp, :item, :org, :status, :amt, :unit)"
        ),
        {
            "po": "PO07",
            "line": 10,
            "qty": 5,
            "odate": FIXED_TODAY.replace(day=20, month=11),
            "sup": "YI",
            "site": "S1",
            "exp": FIXED_TODAY.replace(day=10, month=12),
            "item": "M2",
            "org": "A",
            "status": "OPEN",
            "amt": 50,
            "unit": "吨",
        },
    )
    await dbSession.commit()

    resp = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    summary = body["summary"]
    assert summary["mixedUnits"] is True
    assert summary["openQty"] is None
    assert summary["overdueQty"] is None
    assert {bucket["unit"] for bucket in summary["byUnit"]} == {"件", "吨"}
    byUnit = {bucket["unit"]: bucket for bucket in summary["byUnit"]}
    assert float(byUnit["件"]["overdueQty"]) == 60.0
    assert float(byUnit["吨"]["overdueQty"]) == 5.0

    metric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
    )
    mbody = metric.json()
    assert mbody["summary"]["mixedUnits"] is True
    assert mbody["summary"]["openQty"] is None
    assert mbody["summary"]["byUnit"] == summary["byUnit"]

    # 过滤器解析不到 ⇒ 422（不静默丢过滤条件变成全量）
    bad = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        materialKeys="不存在的物料XYZ",
    )
    assert bad.status_code == 422, bad.text


async def test_c07_permission_and_unavailable_dependency(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)

    denied = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.revokedHeaders,
        orgCodes="A",
    )
    assert denied.status_code == 403, denied.text
    assert (denied.json().get("details") or {}).get("code") == "OBJECT_INSTANCE_FORBIDDEN"
    assert '"total"' not in denied.text

    deniedMetric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.revokedHeaders,
        orgCodes="A",
    )
    assert deniedMetric.status_code == 403, deniedMetric.text

    # 依赖不可用 ⇒ 明确不可用，不给零值
    ds = (
        await dbSession.execute(
            select(DataSource).where(DataSource.id == world.datasourceId)
        )
    ).scalar_one()
    ds.is_active = False
    await dbSession.commit()
    unavailable = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert unavailable.status_code == 200, unavailable.text
    ub = unavailable.json()
    assert ub["state"] == "UNAVAILABLE"
    assert ub["reason"] in {"BINDING_UNAVAILABLE", "DATASOURCE_UNAVAILABLE"}
    assert ub["total"] is None
    assert ub["rows"] == []


async def test_c08_per_entry_rollback_restores_old_path(
    unifiedClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = await seedOnt04World(dbSession)
    instancesUrl = f"{BASE_PATH}/{OBJECT_CODE}/instances"
    metricUrl = f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}"

    _setEntries(monkeypatch, "")
    oldInst = (await getPath(
        unifiedClient, instancesUrl, world.userAHeaders, orgCodes="A"
    )).json()
    oldMetric = (await getPath(
        unifiedClient, metricUrl, world.userAHeaders, orgCodes="A"
    )).json()
    assert oldInst["queryHash"] is None
    assert oldMetric["source"] == "LEGACY_PENDING_DELIVERY_QUERY"

    _setEntries(monkeypatch, "workbench_drilldown")
    drill = (await getPath(
        unifiedClient, instancesUrl, world.userAHeaders, orgCodes="A"
    )).json()
    stillOldMetric = (await getPath(
        unifiedClient, metricUrl, world.userAHeaders, orgCodes="A"
    )).json()
    assert drill["queryHash"] and drill["rows"] == oldInst["rows"]
    assert drill["summary"] == oldInst["summary"]
    assert stillOldMetric["source"] == "LEGACY_PENDING_DELIVERY_QUERY"

    _setEntries(monkeypatch, "workbench_summary")
    oldInst2 = (await getPath(
        unifiedClient, instancesUrl, world.userAHeaders, orgCodes="A"
    )).json()
    newMetric = (await getPath(
        unifiedClient, metricUrl, world.userAHeaders, orgCodes="A"
    )).json()
    assert oldInst2["queryHash"] is None
    assert newMetric["source"] == "UNIFIED_SEMANTIC_QUERY"
    assert newMetric["summary"] == oldMetric["summary"]

    _setEntries(monkeypatch, "")
    backInst = (await getPath(
        unifiedClient, instancesUrl, world.userAHeaders, orgCodes="A"
    )).json()
    backMetric = (await getPath(
        unifiedClient, metricUrl, world.userAHeaders, orgCodes="A"
    )).json()
    assert backInst["rows"] == oldInst["rows"]
    assert backMetric["source"] == "LEGACY_PENDING_DELIVERY_QUERY"
    assert backMetric["summary"] == oldMetric["summary"]


async def test_validity_at_query_param_derives_business_day_and_isolates_hash(
    unifiedClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """V1.5.2 INT-01：``validityAt`` 进统一查询契约（业务日推导 + 摘要隔离 + 422）。"""
    world = await seedOnt04World(dbSession)
    moment = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)  # 业务时区 = 2026-12-14 12:00

    base = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert base.status_code == 200, base.text
    baseBody = base.json()
    assert baseBody["total"] == 4
    assert float(baseBody["summary"]["overdueQty"]) == 60.0

    pinned = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        validityAt=moment.isoformat(),
    )
    assert pinned.status_code == 200, pinned.text
    pinnedBody = pinned.json()
    assert pinnedBody["state"] == "READY"
    assert pinnedBody["total"] == 4
    assert float(pinnedBody["summary"]["overdueQty"]) == 60.0
    assert pinnedBody["queryHash"] != baseBody["queryHash"], "业务时点进入 queryHash"

    metric = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.userAHeaders,
        orgCodes="A",
        validityAt=moment.isoformat(),
    )
    assert metric.status_code == 200, metric.text
    assert metric.json()["state"] == "READY"

    bad = await getPath(
        unifiedClient,
        f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        validityAt="not-a-timestamp",
    )
    assert bad.status_code == 422, bad.text
