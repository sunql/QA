"""ONT-04 · V1.4「对象实例、指标与知识融合」真实 PG 全链路验收。

绑定验收矩阵（C01–C12）：
- C01 跨组织同号分离（D1 vs D5）＋ 绑定缺组织键时拒绝歧义
- C02 D1–D7 分页 / 汇总（A 组织逾期 2 行 60 件；异常行单列）
- C03 PDF / Excel 引用按来源版本定位（换版不跳新版）
- C04 旧引用先定位原版，撤权后拒绝原件与缓存
- C05 隐藏金额列后实例明细 / 汇总不再可见（列级策略 + 缓存版本隔离）
- C06 撤销制度后原文 / 缩略图 / 摘录 / 定位均不可读
- C07 知识检索不可用仍保留可核实事实（实例查询不受影响）
- C08 数据撤权但制度仍可读：制度不成为实例值旁路
- C09 供应商甲（A）1 行 30 件；授权 A+B 全部 3 行 140 件
- C10 对象有权但会话属他人 ⇒ 拒绝会话证据；对象授权仍按本身判断
- C11 无绑定 / 空列表 / 绑定不可用状态可区分（迟到响应由前端契约测试覆盖）
- C12 关闭新入口后旧工作台与采购只读入口正常，零业务副作用

⚠️ 真实 PostgreSQL（专用测试库 + 真实只读事务）+ 完整 API 链路；
业务源用同实例独立 schema ``thbi`` 作为 THBI 替身（真实 asyncpg + 真实执行守卫）。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import (
    BusinessObject,
    DataPermissionAssetGrant,
    DocumentCatalog,
    SessionMessage,
)
from app.infrastructure import business_db_pool as pool
from app.infrastructure import database as dbModule
from app.services import object_instance_service
from app.services import object_knowledge_service
from app.services.data_permission_service import getDataPermissionService
from app.services.document_evidence_service import (
    persistDocumentEvidence,
    resolveLocatorForBlocks,
)
from app.services.policy_version_service import bumpPolicyVersion
from app.services.procurement_query_utils import OPEN_QTY_SANITY_MAX
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.tests._p103_v13_a03_support import (
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    seedDocumentWithVersions,
)
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    KPI_CODE,
    OBJECT_CODE,
    ORDER_ALLOWED_COLUMNS,
    ORDER_CLASS,
    RECEIPT_ALLOWED_COLUMNS,
    Ont04World,
    cleanupBusinessSchema,
    grantColumnRestrictedUser,
    seedCandidate,
    seedOnt04World,
    seedPolicyDocument,
    seedRelation,
)

pytestmark = pytest.mark.asyncio

_BASE = "/api/v1/object-knowledge/workbench"
_FIXED_TODAY = date(2026, 12, 14)


@pytest.fixture(autouse=True)
async def _ont04Isolation(dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch):
    """固定时钟 + 清缓存 + 真实 PG 池重置；每用例销毁 thbi 替身 schema。"""
    monkeypatch.setattr(object_instance_service, "_today", lambda: _FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: _FIXED_TODAY)
    object_instance_service.clearObjectInstanceCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    await pool.reset_pool()
    yield
    object_instance_service.clearObjectInstanceCache()
    _PENDING_RESULT_CACHE.clear()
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


async def _get(
    client: AsyncClient, path: str, headers: dict[str, str], **params: Any
) -> Any:
    return await client.get(path, headers=headers, params=params or None)


def _rowKeys(body: dict[str, Any]) -> list[str]:
    return [row["rowKey"] for row in body.get("rows", [])]


def _byPoLine(body: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (str(row["orgCode"]), f"{row['poNo']}-{row['poLine']}"): row
        for row in body.get("rows", [])
    }


# ---------------------------------------------------------------------------
# C01：跨组织同号（D1 / D5）与缺组织键拒绝歧义
# ---------------------------------------------------------------------------


async def test_c01_cross_org_same_po_number_is_separated(
    ontClient: AsyncClient, world: Ont04World
) -> None:
    respA = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    assert respA.status_code == 200, respA.text
    bodyA = respA.json()
    assert {row["orgCode"] for row in bodyA["rows"]} == {"A"}
    keysA = _byPoLine(bodyA)
    assert keysA[("A", "PO01-10")]["openQty"] == 30.0
    assert keysA[("A", "PO01-10")]["receivedQty"] == 70.0  # 40 + 30
    assert ("B", "PO01-10") not in keysA

    respB = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="B"
    )
    assert respB.status_code == 200, respB.text
    bodyB = respB.json()
    assert _rowKeys(bodyB) == ["B:PO01:10"]
    assert bodyB["rows"][0]["openQty"] == 80.0

    # 有授权限制的 A 用户请求 B 组织 => 结果为空（不得越权看到 D5）
    respAig = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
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
    resp = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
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
    page1 = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        limit=2,
        offset=0,
    )
    page2 = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        limit=2,
        offset=2,
    )
    assert page1.status_code == 200 and page2.status_code == 200
    body1, body2 = page1.json(), page2.json()
    assert body1["total"] == 4 and body2["total"] == 4  # 合计独立于当前页
    keys = _rowKeys(body1) + _rowKeys(body2)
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
    overdue = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        world.adminHeaders,
        orgCodes="A",
        overdueOnly="true",
    )
    bodyOd = overdue.json()
    assert bodyOd["total"] == 2
    assert {key for key, row in _byPoLine(bodyOd).items() if row["isOverdue"]} == {
        ("A", "PO01-10"),
        ("A", "PO04-10"),
    }
    d6 = _byPoLine(bodyOd)[("A", "PO04-10")]
    assert d6["receivedQty"] == 50.0  # 60 - 10（冲销）
    assert d6["openQty"] == 30.0

    # D2（12-14 当天）未逾期 / D4 缺日期单列 / D7 关闭排除
    allA = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    rows = _byPoLine(allA.json())
    assert rows[("A", "PO01-20")]["isOverdue"] is False
    assert rows[("A", "PO03-10")]["dateMissing"] is True
    assert rows[("A", "PO03-10")]["isOverdue"] is False
    assert ("A", "PO05-10") not in rows

    supplierJia = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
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
    onlyJia = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
        supplierKeys="JIA",
        overdueOnly="true",
    )
    assert onlyJia.status_code == 200, onlyJia.text
    bodyJia = onlyJia.json()
    assert bodyJia["total"] == 1
    assert float(bodyJia["summary"]["overdueQty"]) == 30.0
    assert _rowKeys(bodyJia) == ["A:PO01:10"]

    expanded = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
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
    wb = await _get(ontClient, f"/api/v1/object-workbench/{OBJECT_CODE}", world.revokedHeaders)
    assert wb.status_code == 200, wb.text
    assert wb.json()["capabilities"]["canQueryInstances"] is False

    resp = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.revokedHeaders, orgCodes="A"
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
    userA = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.userAHeaders
    )
    assert userA.status_code == 200, userA.text
    assert float(userA.json()["summary"]["overdueQty"]) == 60.0

    admin = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders
    )
    assert admin.status_code == 200, admin.text
    assert float(admin.json()["summary"]["overdueQty"]) == 140.0
    # 用户 A 再请求仍只看到 A（缩权/换用户不串缓存）
    again = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.userAHeaders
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

    before = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.userAHeaders, orgCodes="A"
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

    denied = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.userAHeaders, orgCodes="A"
    )
    assert denied.status_code == 403, denied.text
    assert "60" not in denied.text

    knowledge = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/knowledge", world.userAHeaders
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
    allowed = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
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

    denied = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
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
    resp = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/metrics/{KPI_CODE}",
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

    jia = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/metrics/{KPI_CODE}",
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


async def test_t05_knowledge_separates_formal_candidates_and_basis_states(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    # 正式且可核验（ACTIVE + 已发布版本）
    await seedPolicyDocument(dbSession, documentId="DOC-VERIFIED")
    await seedRelation(
        dbSession,
        documentId="DOC-VERIFIED",
        entityType="ONTOLOGY_CLASS",
        entityKey=ORDER_CLASS,
        relationType="CONTRACT",
    )
    # 过期
    await seedPolicyDocument(dbSession, documentId="DOC-EXPIRED", status="EXPIRED")
    await seedRelation(
        dbSession,
        documentId="DOC-EXPIRED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="SOP",
    )
    # 尚未生效
    await seedPolicyDocument(
        dbSession,
        documentId="DOC-FUTURE",
        effectiveDate=date(2099, 1, 1),
    )
    await seedRelation(
        dbSession,
        documentId="DOC-FUTURE",
        entityType="ONTOLOGY_METRIC",
        entityKey=KPI_CODE,
        relationType="OTHER",
    )
    # 缺依据（无已发布版本）
    await seedPolicyDocument(
        dbSession, documentId="DOC-NOVERSION", withPublishedVersion=False
    )
    await seedRelation(
        dbSession,
        documentId="DOC-NOVERSION",
        entityType="ONTOLOGY_PROPERTY",
        entityKey=f"{ORDER_CLASS}.PO_QTY",
        relationType="SPEC",
    )
    # 冲突：同一对象同一关系类型指向两份生效制度
    for docId in ("DOC-CONFLICT-1", "DOC-CONFLICT-2"):
        await seedPolicyDocument(dbSession, documentId=docId)
        await seedRelation(
            dbSession,
            documentId=docId,
            entityType=OBJECT_CODE,
            entityKey="*",
            relationType="QUALITY_AGREEMENT",
        )
    # 未决候选：不参与正式判断，并可跳转审核页
    cand = await seedCandidate(
        dbSession,
        documentId="DOC-VERIFIED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="AUDIT_REPORT",
        status="PENDING",
        confidence=0.81,
    )
    # 同三元组有未决候选 ⇒ 生效行被排除（候选挡住正式生效）
    await seedPolicyDocument(dbSession, documentId="DOC-BLOCKED")
    await seedRelation(
        dbSession,
        documentId="DOC-BLOCKED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="REPORT_8D",
    )
    await seedCandidate(
        dbSession,
        documentId="DOC-BLOCKED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="REPORT_8D",
        status="PENDING",
    )

    resp = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "READY"
    assert body["basisState"] == "CONFLICT"
    assert body["conflicts"]
    formal = body["formal"]
    byDoc = {item["documentKey"]: item for item in formal}
    assert byDoc["DOC-VERIFIED"]["basisStatus"] == "VERIFIED"
    assert byDoc["DOC-VERIFIED"]["versionLabel"] == "v1.0"
    assert byDoc["DOC-VERIFIED"]["policyVersion"].startswith("DOC-VERIFIED:")
    assert byDoc["DOC-EXPIRED"]["basisStatus"] == "EXPIRED"
    assert byDoc["DOC-FUTURE"]["basisStatus"] == "NOT_YET_EFFECTIVE"
    assert byDoc["DOC-NOVERSION"]["basisStatus"] == "MISSING_BASIS"
    assert byDoc["DOC-CONFLICT-1"]["basisStatus"] == "CONFLICT"
    assert byDoc["DOC-CONFLICT-2"]["basisStatus"] == "CONFLICT"

    # 候选不进正式列表；生效行被未决候选挡下（DOC-BLOCKED）
    assert "DOC-BLOCKED" not in byDoc
    candidates = body["candidates"]
    assert any(item["candidateId"] == cand.id for item in candidates)
    blockedCandidate = next(
        item for item in candidates if item["documentKey"] == "DOC-BLOCKED"
    )
    assert blockedCandidate["blocksFormal"] is True
    assert blockedCandidate["reviewHref"].startswith(
        "/admin/document-relations-review?candidateId="
    )
    facts = body["verifiableFacts"]
    assert any(fact["label"] == "对象编码" and fact["value"] == OBJECT_CODE for fact in facts)
    assert any(fact["kind"] == "METRIC_DEFINITION" for fact in facts)


# ---------------------------------------------------------------------------
# C07：知识检索不可用 → 保留可核实事实，业务查询仍可用
# ---------------------------------------------------------------------------


async def test_c07_knowledge_unavailable_keeps_verifiable_facts(
    ontClient: AsyncClient,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("relation service unavailable")

    monkeypatch.setattr(object_knowledge_service, "deriveRelationAccessScope", _boom)
    resp = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "UNAVAILABLE"
    assert body["degraded"] is True
    assert body["basisState"] == "UNAVAILABLE"
    assert body["formal"] == [] and body["candidates"] == []
    assert body["warnings"]
    assert any(fact["value"] == OBJECT_CODE for fact in body["verifiableFacts"])
    assert any(fact["kind"] == "METRIC_DEFINITION" for fact in body["verifiableFacts"])

    # 业务查询仍成功（保留可核实数字）
    instances = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    assert instances.status_code == 200, instances.text
    assert float(instances.json()["summary"]["overdueQty"]) == 60.0


# ---------------------------------------------------------------------------
# C03：证据按来源版本定位（PDF / Excel，换版不跳新版）
# ---------------------------------------------------------------------------


async def _pdfEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=locator,
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="p" * 64,
    )


async def _excelEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=[seeded.v2BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        segmentId=seeded.v2BlockId,
        originalPointer=seeded.v2Pointer,
        locator=locator,
        parseRunId=seeded.v2RunId,
        content="送货表明细。",
        contentHash="e" * 64,
    )


async def test_c03_evidence_locator_pdf_excel_and_republish(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    seeded = await seedDocumentWithVersions(dbSession)
    pdf = await _pdfEvidence(dbSession, seeded)
    excel = await _excelEvidence(dbSession, seeded)

    respPdf = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}",
        world.adminHeaders,
    )
    assert respPdf.status_code == 200, respPdf.text
    bodyPdf = respPdf.json()
    assert bodyPdf["status"] == "resolved"
    assert bodyPdf["versionId"] == seeded.v1Id
    assert bodyPdf["locator"]["kind"] == "pdf"
    assert bodyPdf["locator"]["page"] == 3
    assert bodyPdf["locator"]["bbox"] == [0.1, 0.2, 0.5, 0.4]
    assert bodyPdf["locator"]["coordSystem"] == "normalized-0-1-top-left"
    assert f"versionId={seeded.v1Id}" in bodyPdf["sourcePath"]
    # 不暴露直接存储地址 / 原件指针
    assert "s3://" not in respPdf.text and "originalPointer" not in respPdf.text

    respExcel = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{excel.id}",
        world.adminHeaders,
    )
    assert respExcel.status_code == 200, respExcel.text
    bodyExcel = respExcel.json()
    assert bodyExcel["versionId"] == seeded.v2Id
    assert bodyExcel["locator"]["sheet"] == DELIVERY_SHEET
    assert bodyExcel["locator"]["cellRange"] == DELIVERY_SHEET_RANGE
    graphics = bodyExcel["locator"]["graphics"]
    assert len(graphics) == 1 and graphics[0]["kind"] == "excelImage"
    assert graphics[0]["mediaSha256"] and graphics[0]["anchor"]["objectId"] == "7"

    # 换版（发布指针切回 v1）：Excel 旧引用仍指 v2，不跳当前版
    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    catalog.published_version_id = seeded.v1Id
    await dbSession.commit()
    respExcel2 = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{excel.id}",
        world.adminHeaders,
    )
    assert respExcel2.json()["versionId"] == seeded.v2Id
    assert respExcel2.json()["locator"]["sheet"] == DELIVERY_SHEET


# ---------------------------------------------------------------------------
# C04 / C06：撤权 / 撤销制度后不可读（含缓存与原件直链）
# ---------------------------------------------------------------------------


async def test_c04_old_reference_located_then_revoked_denies_everything(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    seeded = await seedDocumentWithVersions(dbSession)
    pdf = await _pdfEvidence(dbSession, seeded)

    before = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}",
        world.userAHeaders,
    )
    assert before.status_code == 200, before.text
    assert before.json()["status"] == "resolved"
    assert before.json()["versionId"] == seeded.v1Id

    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    catalog.ai_context_enabled = False
    catalog.security_level = "L3"
    await dbSession.commit()

    after = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}",
        world.userAHeaders,
    )
    assert after.status_code == 403, after.text
    for forbidden in ("s3://", seeded.v1Pointer, "bbox", "sourcePath", "contentHash"):
        assert forbidden not in after.text
    source = await ontClient.get(
        f"/api/v1/documents/{seeded.documentId}/source",
        params={"versionId": seeded.v1Id},
        headers=world.userAHeaders,
    )
    assert source.status_code == 403, source.text


async def test_c06_revoked_policy_blocks_source_preview_and_locator(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    seeded = await seedDocumentWithVersions(dbSession)
    pdf = await _pdfEvidence(dbSession, seeded)
    ok = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}", world.adminHeaders
    )
    assert ok.status_code == 200 and ok.json()["locator"]["page"] == 3

    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    catalog.security_level = "L3"
    catalog.ai_context_enabled = False
    await dbSession.commit()

    # admin 在 ai_context 撤销后同样不可读证据（撤回制度即撤回 AI 依据）
    denied = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}", world.adminHeaders
    )
    assert denied.status_code == 403, denied.text
    assert "合同付款条件" not in denied.text
    assert "bbox" not in denied.text

    nonAdmin = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/evidence/{pdf.id}", world.userAHeaders
    )
    assert nonAdmin.status_code == 403, nonAdmin.text
    source = await ontClient.get(
        f"/api/v1/documents/{seeded.documentId}/source",
        params={"versionId": seeded.v1Id},
        headers=world.userAHeaders,
    )
    assert source.status_code == 403, source.text
    preview = await ontClient.get(
        f"/api/v1/documents/{seeded.documentId}/preview",
        params={"versionId": seeded.v1Id},
        headers=world.userAHeaders,
    )
    assert preview.status_code == 403, preview.text


# ---------------------------------------------------------------------------
# C10：对象有权但会话属他人 → 拒绝会话证据；对象授权仍按本身判断
# ---------------------------------------------------------------------------


async def test_c10_other_users_session_evidence_rejected_object_still_works(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    seeded = await seedDocumentWithVersions(dbSession)
    otherUsername = "ont04-user-ab"
    dbSession.add(
        SessionMessage(
            session_id="s-ont04-other",
            role="user",
            content="他人会话的问题",
            user_id=otherUsername,
        )
    )
    await dbSession.commit()
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    sessionEvidence = await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=locator,
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="s" * 64,
        sessionId="s-ont04-other",
    )

    denied = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{sessionEvidence.id}",
        world.userAHeaders,
    )
    assert denied.status_code == 403, denied.text
    assert "s3://" not in denied.text

    instances = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert instances.status_code == 200, instances.text
    assert float(instances.json()["summary"]["overdueQty"]) == 60.0

    owner = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/evidence/{sessionEvidence.id}",
        world.userABHeaders,
    )
    assert owner.status_code == 200, owner.text


# ---------------------------------------------------------------------------
# C11：无绑定 / 空列表 / 绑定不可用 状态可区分
# ---------------------------------------------------------------------------


async def test_c11_states_no_binding_and_empty(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedOnt04World(dbSession)
    dbSession.add(
        BusinessObject(
            code="ONT04UNBOUND",
            name="未绑定对象",
            header_class_id=None,
            primary_domain_id="PROCUREMENT",
            created_by="ont04",
        )
    )
    await dbSession.commit()

    unbound = await _get(
        ontClient, f"{_BASE}/ONT04UNBOUND/instances", world.adminHeaders
    )
    assert unbound.status_code == 200
    assert unbound.json()["state"] == "NO_BINDING"
    assert unbound.json()["rows"] == []
    assert unbound.json()["total"] is None

    empty = await _get(
        ontClient, f"{_BASE}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="C"
    )
    assert empty.status_code == 200
    assert empty.json()["state"] == "EMPTY"
    assert empty.json()["rows"] == []
    assert empty.json()["total"] == 0


async def test_c11_unavailable_state_missing_status_binding(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    missingStatus = await seedOnt04World(dbSession, withStatusBinding=False)
    unavailable = await _get(
        ontClient,
        f"{_BASE}/{OBJECT_CODE}/instances",
        missingStatus.adminHeaders,
        orgCodes="A",
    )
    assert unavailable.status_code == 200
    body = unavailable.json()
    assert body["state"] == "UNAVAILABLE"
    assert body["reason"] == "BINDING_MISSING_STATUS"
    assert body["rows"] == [] and body["total"] is None


# ---------------------------------------------------------------------------
# C12：关闭新入口 → 旧工作台 / 采购只读入口正常；零外部副作用
# ---------------------------------------------------------------------------


async def test_c12_switch_off_old_entries_work_and_no_side_effects(
    ontClient: AsyncClient,
    dbSession: AsyncSession,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 演示链（只读）：实例 / 指标 / 知识
    for path in (
        f"{_BASE}/{OBJECT_CODE}/instances?orgCodes=A",
        f"{_BASE}/{OBJECT_CODE}/metrics/{KPI_CODE}?orgCodes=A",
        f"{_BASE}/{OBJECT_CODE}/knowledge",
    ):
        resp = await ontClient.get(path, headers=world.adminHeaders)
        assert resp.status_code == 200, (path, resp.text)

    chaseBefore = (
        await dbSession.execute(text("SELECT COUNT(*) FROM procurement_chase_draft"))
    ).scalar_one()

    # 关闭新入口（重新构 app；false 为默认值）
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "false")
    getSettings.cache_clear()
    appOff = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=appOff), base_url="http://test"
    ) as offClient:
        hidden = await offClient.get(
            f"{_BASE}/{OBJECT_CODE}/instances", headers=world.adminHeaders
        )
        assert hidden.status_code == 404, hidden.text
        wb = await offClient.get(
            f"/api/v1/object-workbench/{OBJECT_CODE}", headers=world.adminHeaders
        )
        assert wb.status_code == 200, wb.text
        summary = await offClient.get(
            "/api/v1/procurement/pending-delivery/summary",
            headers=world.adminHeaders,
        )
        assert summary.status_code == 200, summary.text

    chaseAfter = (
        await dbSession.execute(text("SELECT COUNT(*) FROM procurement_chase_draft"))
    ).scalar_one()
    assert chaseBefore == 0 and chaseAfter == 0  # 演示不生成业务任务
    dbSession.expire_all()
