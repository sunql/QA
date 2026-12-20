"""ONT-04 · 实例 / 指标 / 权限边界真实 PG 全链路（C01/C02/C05/C08/C09/T02/T04）。"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import (
    DataPermissionAssetGrant,
)
from app.infrastructure import business_db_pool as pool
from app.infrastructure import database as dbModule
from app.services import object_instance_service, object_knowledge_service
from app.services.data_permission_service import getDataPermissionService
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.services.policy_version_service import bumpPolicyVersion
from app.services.procurement_query_utils import OPEN_QTY_SANITY_MAX
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    BASE_PATH,
    FIXED_TODAY,
    KPI_CODE,
    OBJECT_CODE,
    ORDER_ALLOWED_COLUMNS,
    ORDER_CLASS,
    RECEIPT_ALLOWED_COLUMNS,
    Ont04World,
    byPoLine,
    cleanupBusinessSchema,
    getPath,
    grantColumnRestrictedUser,
    rowKeys,
    seedOnt04World,
    seedPolicyDocument,
    seedRelation,
)

pytestmark = pytest.mark.asyncio


def pendingCacheClear() -> None:
    _PENDING_RESULT_CACHE.clear()


@pytest.fixture(autouse=True)
async def _ont04Isolation(dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    """固定时钟 + 清缓存 + 真实 PG 池重置；每用例销毁 thbi 替身 schema。"""
    monkeypatch.setattr(object_instance_service, "_today", lambda: FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: FIXED_TODAY)
    object_instance_service.clearObjectInstanceCache()
    pendingCacheClear()
    getDataPermissionService().clearCache()
    await pool.reset_pool()
    yield
    object_instance_service.clearObjectInstanceCache()
    pendingCacheClear()
    getDataPermissionService().clearCache()
    getSettings.cache_clear()
    await cleanupBusinessSchema(dbSession)
    await pool.reset_pool()


@pytest.fixture()
async def ontClient(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    """把 ENABLE_OBJECT_KNOWLEDGE 打开的真实应用客户端（同库同工厂）。"""
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "true")
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def world(ontClient: AsyncClient, dbSession: AsyncSession) -> Ont04World:
    return await seedOnt04World(dbSession)


async def test_c01_cross_org_same_po_number_is_separated(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    respA = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    assert respA.status_code == 200, respA.text
    bodyA = respA.json()
    assert {row["orgCode"] for row in bodyA["rows"]} == {"A"}
    keysA = byPoLine(bodyA)
    assert keysA[("A", "PO01-10")]["openQty"] == 30.0
    assert keysA[("A", "PO01-10")]["receivedQty"] == 70.0  # 40 + 30
    assert ("B", "PO01-10") not in keysA

    respB = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="B"
    )
    assert respB.status_code == 200, respB.text
    bodyB = respB.json()
    assert rowKeys(bodyB) == ["B:PO01:10"]
    assert bodyB["rows"][0]["openQty"] == 80.0

    # 有授权限制的 A 用户请求 B 组织 => 结果为空（不得越权看到 D5）
    respAig = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="B",
    )
    assert respAig.status_code == 200, respAig.text
    assert respAig.json()["state"] == "EMPTY"
    assert respAig.json()["rows"] == []


async def test_c01_missing_org_binding_rejects_ambiguity(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession, withOrgBinding=False)
    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "UNAVAILABLE"
    assert body["reason"] == "BINDING_MISSING_ORG_KEY"
    assert body["rows"] == []
    assert body["total"] is None
    assert body["summary"] is None


# ---------------------------------------------------------------------------
# C02：D1–D7 真值 / 分页 / 异常行单列
# ---------------------------------------------------------------------------


async def test_c02_d1_d7_truth_pagination_and_excluded_rows(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    page1 = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        limit=2,
        offset=0,
    )
    page2 = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        limit=2,
        offset=2,
    )
    assert page1.status_code == 200 and page2.status_code == 200
    body1, body2 = page1.json(), page2.json()
    assert body1["total"] == 4 and body2["total"] == 4  # 合计独立于当前页
    keys = rowKeys(body1) + rowKeys(body2)
    assert len(keys) == len(set(keys)) == 4  # 翻页无重行
    assert body1["resume"]["nextOffset"] == 2
    assert body2["resume"]["nextOffset"] is None

    summary = body1["summary"]
    assert summary["overdueLines"] == 2
    assert float(summary["overdueQty"]) == 60.0
    assert summary["openLines"] == 4
    assert float(summary["openQty"]) == 120.0
    assert summary["normalOpenLines"] == 2
    assert float(summary["normalOpenQty"]) == 60.0
    assert summary["missingDateLines"] == 1
    assert summary["excludedRows"] == 1
    # 两页汇总一致（合计独立于分页）
    assert body2["summary"] == summary

    # 异常行单列（OPEN_QTY ≥ 1e6），不隐去也不并入合计
    assert len(body1["excludedRows"]) == 1
    assert body1["excludedRows"][0]["poNo"] == "PO06"
    assert float(body1["excludedRows"][0]["openQty"]) >= OPEN_QTY_SANITY_MAX
    assert body1["excludedRows"][0]["reason"] == "OPEN_QTY_SANITY_MAX"

    # 逾期下钻只包含 D1 / D6（D2 今天到期不逾期；D4 缺日期不逾期；D7 关闭排除）
    overdue = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        overdueOnly="true",
    )
    bodyOd = overdue.json()
    assert bodyOd["total"] == 2
    assert {key for key, row in byPoLine(bodyOd).items() if row["isOverdue"]} == {
        ("A", "PO01-10"),
        ("A", "PO04-10"),
    }
    d6 = byPoLine(bodyOd)[("A", "PO04-10")]
    assert d6["receivedQty"] == 50.0  # 60 - 10（冲销）
    assert d6["openQty"] == 30.0

    # D2（12-14 当天）未逾期 / D4 缺日期单列 / D7 关闭排除
    allA = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    rows = byPoLine(allA.json())
    assert rows[("A", "PO01-20")]["isOverdue"] is False
    assert rows[("A", "PO03-10")]["dateMissing"] is True
    assert rows[("A", "PO03-10")]["isOverdue"] is False
    assert ("A", "PO05-10") not in rows

    supplierJia = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        supplierKeys="JIA",
    )
    bodyJia = supplierJia.json()
    assert bodyJia["summary"]["overdueLines"] == 1
    assert float(bodyJia["summary"]["overdueQty"]) == 30.0


# ---------------------------------------------------------------------------
# C09：供应商筛选与授权范围扩大
# ---------------------------------------------------------------------------


async def test_c09_supplier_and_scope_expansion(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    onlyJia = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        supplierKeys="JIA",
        overdueOnly="true",
    )
    assert onlyJia.status_code == 200, onlyJia.text
    bodyJia = onlyJia.json()
    assert bodyJia["total"] == 1
    assert float(bodyJia["summary"]["overdueQty"]) == 30.0
    assert rowKeys(bodyJia) == ["A:PO01:10"]

    expanded = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userABHeaders,
        orgCodes="A,B",
        overdueOnly="true",
    )
    assert expanded.status_code == 200, expanded.text
    bodyAll = expanded.json()
    assert bodyAll["total"] == 3
    assert bodyAll["summary"]["overdueLines"] == 3
    assert float(bodyAll["summary"]["overdueQty"]) == 140.0
    assert {row["orgCode"] for row in bodyAll["rows"]} == {"A", "B"}


# ---------------------------------------------------------------------------
# T02 / C08：权限边界、缓存身份隔离、数据撤权
# ---------------------------------------------------------------------------


async def test_t02_no_grant_forbidden_without_totals(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    # 目录/工作台可见（登录即可）不代表可读实例
    wb = await getPath(ontClient, f"/api/v1/object-workbench/{OBJECT_CODE}", world.revokedHeaders)
    assert wb.status_code == 200, wb.text
    assert wb.json()["capabilities"]["canQueryInstances"] is False

    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.revokedHeaders, orgCodes="A"
    )
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert (body.get("details") or {}).get("code") == "OBJECT_INSTANCE_FORBIDDEN"
    textBody = resp.text
    assert '"total"' not in textBody and '"rows"' not in textBody
    assert '"summary"' not in textBody


async def test_t02_identity_isolated_cache_does_not_cross_users(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    """同一 URL（无 org 过滤）不同身份 ⇒ 不得复用更宽范围的缓存（T02）。"""
    userA = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.userAHeaders
    )
    assert userA.status_code == 200, userA.text
    assert float(userA.json()["summary"]["overdueQty"]) == 60.0

    admin = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders
    )
    assert admin.status_code == 200, admin.text
    assert float(admin.json()["summary"]["overdueQty"]) == 140.0
    # 用户 A 再请求仍只看到 A（缩权/换用户不串缓存）
    again = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.userAHeaders
    )
    assert float(again.json()["summary"]["overdueQty"]) == 60.0


async def test_c08_data_revoked_policy_still_readable_without_instance_values(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    await seedPolicyDocument(
        dbSession, documentId="DOC-POLICY-01", name="逾期口径制度"
    )
    await seedRelation(
        dbSession,
        documentId="DOC-POLICY-01",
        entityType="ONTOLOGY_CLASS",
        entityKey=ORDER_CLASS,
        relationType="CONTRACT",
    )

    before = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.userAHeaders, orgCodes="A"
    )
    assert before.status_code == 200
    assert float(before.json()["summary"]["overdueQty"]) == 60.0

    # 数据撤权：删除 A 用户全部资产授权并推进权限版本
    grants = (
        await dbSession.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == world.userAId
            )
        )
    ).scalars().all()
    for row in grants:
        await dbSession.delete(row)
    await dbSession.flush()
    await bumpPolicyVersion(
        dbSession, datasourceIds=[world.datasourceId], reason="ont04-revoke-a"
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    denied = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.userAHeaders, orgCodes="A"
    )
    assert denied.status_code == 403, denied.text
    assert "60" not in denied.text

    knowledge = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.userAHeaders
    )
    assert knowledge.status_code == 200, knowledge.text
    body = knowledge.json()
    assert any(item["documentKey"] == "DOC-POLICY-01" for item in body["formal"])
    # 文档不成为实例值旁路
    assert "overdueQty" not in knowledge.text
    assert "rowKey" not in knowledge.text


# ---------------------------------------------------------------------------
# C05：隐藏金额列 → 列级策略拒绝 + 缓存版本隔离
# ---------------------------------------------------------------------------


async def test_c05_hidden_amount_column_blocks_details_and_cache_is_versioned(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    restricted = await grantColumnRestrictedUser(
        dbSession,
        world,
        username="ont04-col-user",
        allowedOrderColumns=ORDER_ALLOWED_COLUMNS,
        allowedReceiptColumns=RECEIPT_ALLOWED_COLUMNS,
    )
    allowed = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        restricted.headers,
        orgCodes="A",
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()
    assert any(row["amount"] is not None for row in body["rows"])
    assert float(body["summary"]["overdueQty"]) == 60.0

    # 隐藏金额列（从 allowed_columns 移除 ORDER_AMT）并推进权限版本
    grantRow = (
        await dbSession.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == restricted.id,
                DataPermissionAssetGrant.object_name == "dwd_purchase_order_dtl",
            )
        )
    ).scalar_one()
    grantRow.allowed_columns = [
        col for col in ORDER_ALLOWED_COLUMNS if col != "ORDER_AMT"
    ]
    await dbSession.flush()
    await bumpPolicyVersion(
        dbSession, datasourceIds=[world.datasourceId], reason="ont04-hide-amount"
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    denied = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        restricted.headers,
        orgCodes="A",
    )
    assert denied.status_code == 403, denied.text
    # 不得从缓存回放旧明细 / 可反推汇总
    assert '"rows"' not in denied.text
    assert '"summary"' not in denied.text
    assert "ORDER_AMT" in denied.text or "列" in denied.text


# ---------------------------------------------------------------------------
# T04 / C02：指标解释（C4 未交付如实标注 + D1–D7 真值）
# ---------------------------------------------------------------------------


async def test_t04_metric_explanation_truth_and_c4_blocked(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    resp = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.adminHeaders,
        orgCodes="A",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "READY"
    assert body["c4"]["available"] is False
    assert body["c4"]["provider"] == "P1-04"
    assert body["c4"]["reason"] == "C4_NOT_DELIVERED"
    assert "semanticVersion" in body["c4"]["requiredContract"]
    assert body["semanticVersion"] is None  # 不伪造语义版本
    assert body["metric"]["grain"] == "组织 / 供应商 / 订单行"
    assert body["metric"]["unit"] == "件"
    summary = body["summary"]
    assert summary["overdueLines"] == 2
    assert float(summary["overdueQty"]) == 60.0
    assert summary["openLines"] == 4
    assert float(summary["openQty"]) == 120.0
    assert summary["normalOpenLines"] == 2
    assert summary["missingDateLines"] == 1
    assert summary["excludedRows"] == 1
    assert [row["poNo"] for row in body["excludedRows"]] == ["PO06"]
    assert "overdueOnly=true" in body["drilldownPath"]
    assert body["time"]["today"] == "2026-12-14"
    assert any("C4" in warning for warning in body["warnings"])

    jia = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}",
        world.adminHeaders,
        orgCodes="A",
        supplierKeys="JIA",
    )
    assert jia.status_code == 200, jia.text
    assert jia.json()["summary"]["overdueLines"] == 1
    assert float(jia.json()["summary"]["overdueQty"]) == 30.0


# ---------------------------------------------------------------------------
# T05：知识面板（正式 / 候选 / 过期 / 冲突 / 缺依据不混同）
# ---------------------------------------------------------------------------
