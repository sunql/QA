"""ONT-04 · 知识 / 证据定位 / 撤权与开关关闭真实 PG 全链路（C03/C04/C06/C07/C10/C11/C12/T05）。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import BusinessObject, DocumentCatalog, SessionMessage
from app.infrastructure import business_db_pool as pool
from app.infrastructure import database as dbModule
from app.services import object_instance_service, object_knowledge_service
from app.services.data_permission_service import getDataPermissionService
from app.services.document_evidence_service import (
    persistDocumentEvidence,
    resolveLocatorForBlocks,
)
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.tests._p103_v13_a03_support import (
    DELIVERY_SHEET,
    DELIVERY_SHEET_RANGE,
    seedDocumentWithVersions,
)
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    BASE_PATH,
    FIXED_NOW,
    FIXED_TODAY,
    KPI_CODE,
    OBJECT_CODE,
    ORDER_CLASS,
    Ont04World,
    cleanupBusinessSchema,
    excelEvidence,
    getPath,
    pdfEvidence,
    seedCandidate,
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
    # 关联有效期窗口按**时刻**裁决（0225）⇒ 也要固定时钟。
    monkeypatch.setattr(object_knowledge_service, "_now", lambda: FIXED_NOW)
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

    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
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
# T05-V：关联**自身**的有效期窗口（0225 · ONT-04 关系有效期缺口）
# ---------------------------------------------------------------------------


async def test_t05_relation_validity_window_drives_basis_status(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    """依据状态**优先**用关联自身的有效期，**回落**既有文档级推导。

    五种情形（真实 PG + 完整 API 链路）：

    1. **无期限**（存量行：两列皆空）⇒ 回落文档级推导 ⇒ ``VERIFIED``；
    2. **已过期**（``valid_to < now``）⇒ ``EXPIRED``（**文档本身 ACTIVE 且有
       发布版本** ⇒ 证明是**关联窗口**在裁决，而非文档状态）；
    3. **尚未生效**（``valid_from > now``）⇒ ``NOT_YET_EFFECTIVE``；
    4. **有效期内**（窗口覆盖 now）⇒ ``VERIFIED``；
    5. **候选不参与正式判断** ⇒ 同三元组有 PENDING 候选 ⇒ 生效行不进正式依据。
    """
    # 1) 无期限（存量行语义）：文档健康 ⇒ VERIFIED
    await seedPolicyDocument(dbSession, documentId="DOC-VALID")
    await seedRelation(
        dbSession,
        documentId="DOC-VALID",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="CONTRACT",
    )
    # 2) 已过期：文档 ACTIVE + 已发布版本（若只看文档口径会是 VERIFIED）
    await seedPolicyDocument(dbSession, documentId="DOC-REL-EXPIRED")
    await seedRelation(
        dbSession,
        documentId="DOC-REL-EXPIRED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="SOP",
        validFrom=FIXED_NOW - timedelta(days=10),
        validTo=FIXED_NOW - timedelta(seconds=1),
    )
    # 3) 尚未生效：文档 ACTIVE + 已发布版本
    await seedPolicyDocument(dbSession, documentId="DOC-REL-FUTURE")
    await seedRelation(
        dbSession,
        documentId="DOC-REL-FUTURE",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="OTHER",
        validFrom=FIXED_NOW + timedelta(seconds=1),
    )
    # 4) 有效期内：窗口覆盖判定时刻
    await seedPolicyDocument(dbSession, documentId="DOC-REL-WINDOW")
    await seedRelation(
        dbSession,
        documentId="DOC-REL-WINDOW",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="SPEC",
        validFrom=FIXED_NOW - timedelta(days=1),
        validTo=FIXED_NOW + timedelta(days=1),
    )
    # 5) 候选不参与正式判断：PENDING 候选挡住同三元组的生效行
    await seedPolicyDocument(dbSession, documentId="DOC-CANDIDATE")
    await seedRelation(
        dbSession,
        documentId="DOC-CANDIDATE",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="REPORT_8D",
    )
    await seedCandidate(
        dbSession,
        documentId="DOC-CANDIDATE",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="REPORT_8D",
        status="PENDING",
    )

    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    byDoc = {item["documentKey"]: item for item in body["formal"]}

    # 1) 存量行（无期限）⇒ 行为与 0225 之前一致
    assert byDoc["DOC-VALID"]["basisStatus"] == "VERIFIED"
    # 2) 关联窗口过期 ⇒ EXPIRED（**不是**文档状态判出来的）
    assert byDoc["DOC-REL-EXPIRED"]["basisStatus"] == "EXPIRED"
    assert "有效期" in (byDoc["DOC-REL-EXPIRED"]["basisReason"] or "")
    # 3) 关联窗口未到 ⇒ NOT_YET_EFFECTIVE
    assert byDoc["DOC-REL-FUTURE"]["basisStatus"] == "NOT_YET_EFFECTIVE"
    assert "有效期" in (byDoc["DOC-REL-FUTURE"]["basisReason"] or "")
    # 4) 窗口覆盖判定时刻 ⇒ VERIFIED
    assert byDoc["DOC-REL-WINDOW"]["basisStatus"] == "VERIFIED"
    # 5) 候选挡住正式依据（候选只在候选区）
    assert "DOC-CANDIDATE" not in byDoc
    assert any(item["documentKey"] == "DOC-CANDIDATE" for item in body["candidates"])

    # 关联级过期 **不** 与文档级过期混同：两者都标 EXPIRED，但原因不同
    await seedPolicyDocument(dbSession, documentId="DOC-DOC-EXPIRED", status="EXPIRED")
    await seedRelation(
        dbSession,
        documentId="DOC-DOC-EXPIRED",
        entityType=OBJECT_CODE,
        entityKey="*",
        relationType="AUDIT_REPORT",
    )
    resp2 = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
    )
    byDoc2 = {item["documentKey"]: item for item in resp2.json()["formal"]}
    assert byDoc2["DOC-DOC-EXPIRED"]["basisStatus"] == "EXPIRED"
    assert "文档状态" in (byDoc2["DOC-DOC-EXPIRED"]["basisReason"] or "")
    assert byDoc2["DOC-REL-EXPIRED"]["basisReason"] != byDoc2["DOC-DOC-EXPIRED"]["basisReason"]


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
    resp = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/knowledge", world.adminHeaders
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
    instances = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="A"
    )
    assert instances.status_code == 200, instances.text
    assert float(instances.json()["summary"]["overdueQty"]) == 60.0


# ---------------------------------------------------------------------------
# C03：证据按来源版本定位（PDF / Excel，换版不跳新版）
# ---------------------------------------------------------------------------


async def test_c03_evidence_locator_pdf_excel_and_republish(
    ontClient: AsyncClient, dbSession: AsyncSession, world: Ont04World
) -> None:
    seeded = await seedDocumentWithVersions(dbSession)
    pdf = await pdfEvidence(dbSession, seeded)
    excel = await excelEvidence(dbSession, seeded)

    respPdf = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}",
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

    respExcel = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{excel.id}",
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
    respExcel2 = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{excel.id}",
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
    pdf = await pdfEvidence(dbSession, seeded)

    before = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}",
        world.userAHeaders,
    )
    assert before.status_code == 200, before.text
    assert before.json()["status"] == "resolved"
    assert before.json()["versionId"] == seeded.v1Id

    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    catalog.ai_context_enabled = False
    catalog.security_level = "L3"
    await dbSession.commit()

    after = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}",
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
    pdf = await pdfEvidence(dbSession, seeded)
    ok = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}", world.adminHeaders
    )
    assert ok.status_code == 200 and ok.json()["locator"]["page"] == 3

    catalog = await dbSession.get(DocumentCatalog, seeded.catalogId)
    catalog.security_level = "L3"
    catalog.ai_context_enabled = False
    await dbSession.commit()

    # admin 在 ai_context 撤销后同样不可读证据（撤回制度即撤回 AI 依据）
    denied = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}", world.adminHeaders
    )
    assert denied.status_code == 403, denied.text
    assert "合同付款条件" not in denied.text
    assert "bbox" not in denied.text

    nonAdmin = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/evidence/{pdf.id}", world.userAHeaders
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

    denied = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{sessionEvidence.id}",
        world.userAHeaders,
    )
    assert denied.status_code == 403, denied.text
    assert "s3://" not in denied.text

    instances = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
        world.userAHeaders,
        orgCodes="A",
    )
    assert instances.status_code == 200, instances.text
    assert float(instances.json()["summary"]["overdueQty"]) == 60.0

    owner = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/evidence/{sessionEvidence.id}",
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

    unbound = await getPath(
        ontClient, f"{BASE_PATH}/ONT04UNBOUND/instances", world.adminHeaders
    )
    assert unbound.status_code == 200
    assert unbound.json()["state"] == "NO_BINDING"
    assert unbound.json()["rows"] == []
    assert unbound.json()["total"] is None

    empty = await getPath(
        ontClient, f"{BASE_PATH}/{OBJECT_CODE}/instances", world.adminHeaders, orgCodes="C"
    )
    assert empty.status_code == 200
    assert empty.json()["state"] == "EMPTY"
    assert empty.json()["rows"] == []
    assert empty.json()["total"] == 0


async def test_c11_unavailable_state_missing_status_binding(
    ontClient: AsyncClient, dbSession: AsyncSession
) -> None:
    missingStatus = await seedOnt04World(dbSession, withStatusBinding=False)
    unavailable = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/instances",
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
        f"{BASE_PATH}/{OBJECT_CODE}/instances?orgCodes=A",
        f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}?orgCodes=A",
        f"{BASE_PATH}/{OBJECT_CODE}/knowledge",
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
            f"{BASE_PATH}/{OBJECT_CODE}/instances", headers=world.adminHeaders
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


# ---------------------------------------------------------------------------
# V1.5.2 INT-01：同一关系四组边界证据（对象知识 / 检索 / entityKeys / related_entities）
# ---------------------------------------------------------------------------


async def test_relation_validity_four_boundary_knowledge_and_retrieval(
    ontClient: AsyncClient,
    dbSession: AsyncSession,
    world: Ont04World,
) -> None:
    """起点 / 终点前一刻 / 终点 / 终点后 四组证据（左闭右开）。

    同一关系的业务时点经：
    1. 对象知识面板（HTTP ``validityAt``）⇒ ``basisStatus`` 随位点切换并回显时点；
    2. 检索（``searchProcurementDocuments(validityAt=...)``）⇒ 同时过滤
       ``entityKeys`` 命中与证据的 ``related_entities`` 回填；
    3. 未传 ``validityAt``（``None``）⇒ 保持旧行为（不启用有效期过滤）。
    """
    from app.services.knowledge.document_search import searchProcurementDocuments

    start = FIXED_NOW - timedelta(hours=1)
    end = FIXED_NOW + timedelta(hours=1)
    docId = "DOC-INT01-BOUNDARY"
    entityKey = "INT01-BOUNDARY"
    await seedPolicyDocument(dbSession, documentId=docId)
    await seedRelation(
        dbSession,
        documentId=docId,
        entityType=OBJECT_CODE,
        entityKey=entityKey,
        relationType="CONTRACT",
        validFrom=start,
        validTo=end,
    )
    samples = [
        (start - timedelta(seconds=1), "NOT_YET_EFFECTIVE", False),  # 起点前
        (start, "VERIFIED", True),  # 起点（左闭）
        (end - timedelta(seconds=1), "VERIFIED", True),  # 终点前一刻
        (end, "EXPIRED", False),  # 终点（右开）
        (end + timedelta(seconds=1), "EXPIRED", False),  # 终点后
    ]

    async def fakeSearch(query, *, user, session, top_k):
        return [
            {
                "document_id": docId,
                "chunk_text": "边界有效期条款",
                "chunk_sequence": 0,
                "distance": 0.1,
            }
        ]

    actor = SimpleNamespace(userId="admin", roles=("admin",), departments=(), dbUserId=1)
    entityKeys = [f"{OBJECT_CODE}:{entityKey}"]

    for moment, expectedStatus, shouldSee in samples:
        # 1) 对象知识面板：请求业务时点走 HTTP 查询参数
        resp = await getPath(
            ontClient,
            f"{BASE_PATH}/{OBJECT_CODE}/knowledge",
            world.adminHeaders,
            validityAt=moment.isoformat(),
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        echoed = datetime.fromisoformat(body["validityAt"].replace("Z", "+00:00"))
        assert echoed == moment, "面板必须回显实际读取的业务时点"
        rels = [
            item
            for item in body["formal"]
            if item["documentKey"] == docId and item["relationType"] == "CONTRACT"
        ]
        assert len(rels) == 1, f"关系应可诊断（含 basisStatus）：{moment} {body}"
        assert rels[0]["basisStatus"] == expectedStatus, (moment, rels[0])

        # 2) 检索：entityKeys 命中（过滤后）与 related_entities（回填）
        byEntity = await searchProcurementDocuments(
            dbSession,
            actor,
            query="边界",
            entityKeys=entityKeys,
            validityAt=moment,
            topK=3,
            searchFn=fakeSearch,
        )
        assert (len(byEntity) == 1) == shouldSee, (moment, byEntity)
        byRelated = await searchProcurementDocuments(
            dbSession,
            actor,
            query="边界",
            validityAt=moment,
            topK=3,
            searchFn=fakeSearch,
        )
        assert len(byRelated) == 1, "文档本身仍在（只按关联有效期裁决）"
        related = {(item.type, item.code) for item in byRelated[0].related_entities}
        if shouldSee:
            assert (OBJECT_CODE, entityKey) in related
        else:
            assert (OBJECT_CODE, entityKey) not in related

    # 3) 旧行为兼容：不传 validityAt（None）⇒ 不启用关联有效期过滤
    legacy = await searchProcurementDocuments(
        dbSession,
        actor,
        query="边界",
        entityKeys=entityKeys,
        topK=3,
        searchFn=fakeSearch,
    )
    assert len(legacy) == 1, "validityAt=None ⇒ 旧行为逐字不变"

    # 4) 拒绝样例：非法时点在 HTTP 边界被拒（不静默忽略）
    bad = await getPath(
        ontClient,
        f"{BASE_PATH}/{OBJECT_CODE}/knowledge",
        world.adminHeaders,
        validityAt="not-a-timestamp",
    )
    assert bad.status_code == 422, bad.text
