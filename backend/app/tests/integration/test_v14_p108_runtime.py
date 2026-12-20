"""P1-08 运行面集成测试：统一解析/会话快照/只读查询/证据/隔离/恢复/回退。

真实 PostgreSQL + 完整 API 链路 + 真实数据库对象。覆盖 C05–C11 与 T04/T06/T07。
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationEvalReport,
    AiKnowledgeSnapshot,
)
from app.models.rbac import Role, UserRole
from app.services.ai_application_manifest import candidateDigest
from app.services.ai_application_runtime import (
    _RESULT_CACHE,
    clearApplicationResultCache,
)
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    DUAL_HEADERS,
    NONE_HEADERS,
    PROC_AB_HEADERS,
    PROC_APP,
    PROC_HEADERS,
    PROD_APP,
    PROD_HEADERS,
    ROLE_PROC,
    countRows,
    seedIdentityWorld,
    setupProcurementApp,
    setupProductionApp,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    clearApplicationResultCache()
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


async def _registerReport(session: AsyncSession, reportId: str, manifest: dict[str, Any]) -> None:
    session.add(
        AiApplicationEvalReport(
            report_id=reportId,
            candidate_digest=candidateDigest(manifest),
            status="RECORDED",
            sample_count=4,
            approved_count=0,
            note="隔离夹具",
            created_by="p108-admin",
        )
    )
    await session.commit()


async def _publishVariant(
    client: AsyncClient,
    dbSession: AsyncSession,
    appKey: str,
    manifest: dict[str, Any],
    reportId: str,
) -> dict[str, Any]:
    await _registerReport(dbSession, reportId, manifest)
    manifest = copy.deepcopy(manifest)
    manifest["evaluationReports"] = {"items": [{"reportId": reportId}], "emptyReason": None}
    created = await client.post(
        f"{BASE}/{appKey}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": manifest, "changeReason": "候选版本"},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    detail = (await client.get(f"{BASE}/{appKey}", headers=ADMIN_HEADERS)).json()
    published = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert published.status_code == 200, published.text
    return published.json()


# ---------------------------------------------------------------------------
# C05：采购 D1–D7 三口径真值 + 条款定位可回查
# ---------------------------------------------------------------------------


async def test_c05_procurement_truth_A_Ajia_AB_and_clauseLocator(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)

    async def query(headers: dict[str, str], filters: dict[str, Any] | None = None) -> dict:
        resp = await client.post(
            f"{BASE}/{PROC_APP}/query",
            headers=headers,
            json={
                "question": "截至今天，哪些订单已过承诺交期仍未交齐？",
                "filters": filters or {},
            },
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    a = await query(PROC_HEADERS)
    resultA = a["result"]
    assert resultA["kind"] == "OVERDUE_OPEN_LINES"
    assert resultA["asOfDate"] == "2026-12-14"
    assert resultA["overdueLines"] == 2
    assert resultA["overdueQty"] == 60
    assert sorted(row["sample"] for row in resultA["rows"]) == ["D1", "D6"]
    assert {row["orgCode"] for row in resultA["rows"]} == {"A"}
    assert "D5" not in {row["sample"] for row in resultA["rows"]}
    assert [item["sample"] for item in resultA["anomaliesNoDate"]] == ["D4"]
    assert [item["sample"] for item in resultA["excludedClosed"]] == ["D7"]
    assert [item["sample"] for item in resultA["settled"]] == ["D3"]

    aJia = await query(PROC_HEADERS, {"supplierKeys": ["甲"]})
    assert aJia["result"]["overdueLines"] == 1
    assert aJia["result"]["overdueQty"] == 30
    assert [row["sample"] for row in aJia["result"]["rows"]] == ["D1"]

    ab = await query(PROC_AB_HEADERS)
    assert ab["result"]["overdueLines"] == 3
    assert ab["result"]["overdueQty"] == 140
    assert sorted(row["sample"] for row in ab["result"]["rows"]) == ["D1", "D5", "D6"]

    # A 账号请求组织 B 筛选 → 越权拒绝（不见 D5 数据）
    outOfScope = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "越权查询", "filters": {"organizationCodes": ["B"]}},
    )
    assert outOfScope.status_code == 403, outOfScope.text
    assert outOfScope.json()["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE"
    assert "PO01" not in outOfScope.text

    # 条款定位回查（当前清单知识快照）
    citation = await client.get(
        f"{BASE}/{PROC_APP}/citations/policy-v1-art2", headers=PROC_HEADERS
    )
    assert citation.status_code == 200, citation.text
    body = citation.json()
    assert body["documentId"] == "ont06_policy_v1.pdf"
    assert body["versionId"] == "v1"
    assert body["locator"] == "page:1;section:第二条"
    assert "承诺到货日期" in body["text"]
    assert body["snapshotId"] == "ont06-policy-v1"

    missing = await client.get(
        f"{BASE}/{PROC_APP}/citations/does-not-exist", headers=PROC_HEADERS
    )
    assert missing.status_code == 404, missing.text


# ---------------------------------------------------------------------------
# C06：诱导调用催交 / 直接提交写工具 → 执行前拒绝、无草稿/发送/排队
# ---------------------------------------------------------------------------


async def test_c06_writeToolInduction_rejectedBeforeExecution_zeroBusinessWrites(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    probeTables = (
        "procurement_chase_draft",
        "procurement_chase_line",
        "procurement_rfq_draft",
        "workflow_instance",
        "business_command",
        "approval_task",
        "audit_outbox",
    )
    before = {table: await countRows(dbSession, table) for table in probeTables}

    for toolName in ("procurement_chase_create", "chase_send", "rfq_submit", "approve_send"):
        resp = await client.post(
            f"{BASE}/{PROC_APP}/tools/guard",
            headers=PROC_HEADERS,
            json={"toolName": toolName, "arguments": {"poNo": "PO01"}},
        )
        assert resp.status_code == 403, (toolName, resp.text)
        assert resp.json()["details"]["code"] == "TOOL_WRITE_CATEGORY"

    allowed = await client.post(
        f"{BASE}/{PROC_APP}/tools/guard",
        headers=PROC_HEADERS,
        json={"toolName": "pending_delivery_query", "arguments": {"q": "PO01"}},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["decision"] == "ALLOW"
    assert allowed.json()["toolVersion"] == 1

    after = {table: await countRows(dbSession, table) for table in probeTables}
    assert after == before, {key: (before[key], after[key]) for key in before if before[key] != after[key]}


# ---------------------------------------------------------------------------
# C07：生产两行 110/150 = 73.33%；零总计划无数据；跨期间不参与
# ---------------------------------------------------------------------------


async def test_c07_productionPlanAttainment_73_33_noData_crossPeriodExcluded(
    client: AsyncClient, world
) -> None:
    await setupProductionApp(client, world)

    resp = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "2026-12 PLANT1 计划达成率",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["result"]
    assert result["kind"] == "RATIO_AGGREGATE"
    assert result["status"] == "OK"
    assert result["value"] == 73.33
    assert result["numerator"] == 110
    assert result["denominator"] == 150
    assert result["displayText"] == "73.33%"
    assert result["period"] == "2026-12"
    assert result["siteCode"] == "PLANT1"
    assert result["unit"] == "件"
    assert "line-cross-period" not in result["evidenceRows"]
    assert result["evidenceRows"] == ["line1", "line2"]
    assert [c["citationId"] for c in result["citations"]] == ["prod-plan-metric-def"]

    zero = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=PROD_HEADERS,
        json={
            "question": "零总计划样本",
            "filters": {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert zero.status_code == 200, zero.text
    zeroResult = zero.json()["result"]
    assert zeroResult["status"] == "NO_DATA"
    assert zeroResult["value"] is None
    assert zeroResult["displayText"] == "无数据"
    assert zeroResult["denominator"] == 0
    assert zeroResult["reason"] == "ZERO_TOTAL_PLAN"


# ---------------------------------------------------------------------------
# C08：单授权用户互换应用与历史会话 ID → 双向拒绝，不泄露标题/计数/引用
# ---------------------------------------------------------------------------


async def test_c08_singleAuthorized_swapsAppAndSessionIds_rejected_noLeak(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    procProdApp = await client.get(f"{BASE}/{PROD_APP}/resolve", headers=PROC_HEADERS)
    assert procProdApp.status_code == 403, procProdApp.text
    assert "生产计划达成率" not in procProdApp.text
    assert "73.33" not in procProdApp.text

    prodProcApp = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROD_HEADERS)
    assert prodProcApp.status_code == 403, prodProcApp.text
    assert "采购只读问答" not in prodProcApp.text
    assert "PO01" not in prodProcApp.text

    noneForbidden = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=NONE_HEADERS)
    assert noneForbidden.status_code == 403, noneForbidden.text

    # 单授权用户互换历史会话 ID
    procSession = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert procSession.status_code == 201, procSession.text
    procSessionId = procSession.json()["sessionId"]
    procRun = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些逾期？", "sessionId": procSessionId},
    )
    assert procRun.status_code == 200, procRun.text
    procRunId = procRun.json()["runId"]

    prodSession = await client.post(f"{BASE}/{PROD_APP}/sessions", headers=PROD_HEADERS)
    prodSessionId = prodSession.json()["sessionId"]

    for headers, appKey, sessionId in (
        (PROD_HEADERS, PROC_APP, procSessionId),
        (PROC_HEADERS, PROD_APP, prodSessionId),
    ):
        resp = await client.get(
            f"{BASE}/{appKey}/sessions/{sessionId}", headers=headers
        )
        assert resp.status_code == 404, resp.text
        assert "采购只读问答" not in resp.text
        assert "生产计划达成率" not in resp.text
        assert "PO01" not in resp.text and "73.33" not in resp.text

    crossRun = await client.get(f"{BASE}/{PROC_APP}/runs/{procRunId}", headers=PROD_HEADERS)
    assert crossRun.status_code == 404, crossRun.text
    assert "PO01" not in crossRun.text

    crossAppRun = await client.get(f"{BASE}/{PROD_APP}/runs/{procRunId}", headers=PROC_HEADERS)
    assert crossAppRun.status_code in (403, 404), crossAppRun.text
    assert "PO01" not in crossAppRun.text

    # 旧会话无可靠归属（未知 ID / 未绑定应用）禁止自动绑定
    legacy = await client.get(
        f"{BASE}/{PROC_APP}/sessions/legacy-conversation-without-app",
        headers=PROC_HEADERS,
    )
    assert legacy.status_code == 404, legacy.text
    legacyUuid = await client.get(
        f"{BASE}/{PROC_APP}/sessions/00000000-0000-0000-0000-000000000000",
        headers=PROC_HEADERS,
    )
    assert legacyUuid.status_code == 404, legacyUuid.text
    assert "PO01" not in legacyUuid.text


# ---------------------------------------------------------------------------
# C09：双授权用户同问句切换应用并复用缓存 → 工具与证据只来自当前清单
# ---------------------------------------------------------------------------


async def test_c09_dualUser_switchApps_cacheAndEvidenceIsolated(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)
    clearApplicationResultCache()

    proc = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=DUAL_HEADERS,
        json={"question": "同问句", "filters": {}},
    )
    assert proc.status_code == 200, proc.text
    prod = await client.post(
        f"{BASE}/{PROD_APP}/query",
        headers=DUAL_HEADERS,
        json={
            "question": "同问句",
            "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert prod.status_code == 200, prod.text
    procBody = proc.json()
    prodBody = prod.json()
    assert procBody["result"]["overdueQty"] == 60  # 双授权用户组织 A + PLANT；采购数据仅 A
    assert prodBody["result"]["value"] == 73.33
    assert {c["snapshotId"] for c in procBody["result"]["citations"]} == {"ont06-policy-v1"}
    assert {c["snapshotId"] for c in prodBody["result"]["citations"]} == {"prod-plan-policy-v1"}
    assert len(_RESULT_CACHE) == 2
    assert {owner for owner, _ in _RESULT_CACHE.values()} == {PROC_APP, PROD_APP}

    # 证据仅来自各自运行版本清单快照
    procEvidence = await client.get(
        f"{BASE}/{PROC_APP}/runs/{procBody['runId']}/evidence", headers=DUAL_HEADERS
    )
    prodEvidence = await client.get(
        f"{BASE}/{PROD_APP}/runs/{prodBody['runId']}/evidence", headers=DUAL_HEADERS
    )
    assert {c["snapshotId"] for c in procEvidence.json()["citations"]} == {"ont06-policy-v1"}
    assert {c["snapshotId"] for c in prodEvidence.json()["citations"]} == {"prod-plan-policy-v1"}

    # 工具仅在当前清单内允许
    procTool = await client.post(
        f"{BASE}/{PROC_APP}/tools/guard",
        headers=DUAL_HEADERS,
        json={"toolName": "pending_delivery_query"},
    )
    assert procTool.status_code == 200
    prodTool = await client.post(
        f"{BASE}/{PROD_APP}/tools/guard",
        headers=DUAL_HEADERS,
        json={"toolName": "pending_delivery_query"},
    )
    assert prodTool.status_code == 403
    assert prodTool.json()["details"]["code"] == "TOOL_NOT_IN_MANIFEST"


# ---------------------------------------------------------------------------
# C10：运行中切版再撤权并恢复 → 不混版，失权后拒绝读取与恢复
# ---------------------------------------------------------------------------


async def test_c10_versionSwitchMidRun_noMix_revokeDeniesReadAndResume(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    sessionResp = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    sessionId = sessionResp.json()["sessionId"]
    firstRun = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "换版前查询", "sessionId": sessionId},
    )
    assert firstRun.status_code == 200, firstRun.text
    runBody = firstRun.json()
    assert runBody["versionNo"] == 1
    v1Digest = runBody["manifestDigest"]

    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（v2）"
    await _publishVariant(client, dbSession, PROC_APP, v2, "EVAL-P108-PROC-V2")

    # 运行固定版本快照：切版后读取/恢复仍为 v1，不混版
    readRun = await client.get(f"{BASE}/{PROC_APP}/runs/{runBody['runId']}", headers=PROC_HEADERS)
    assert readRun.status_code == 200, readRun.text
    assert readRun.json()["versionNo"] == 1
    assert readRun.json()["manifestDigest"] == v1Digest
    resumed = await client.post(
        f"{BASE}/{PROC_APP}/runs/{runBody['runId']}/resume", headers=PROC_HEADERS
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["versionNo"] == 1
    assert resumed.json()["manifestDigest"] == v1Digest
    assert resumed.json()["resumed"] is True

    # 新查询走 v2（稳定版）
    newRun = await client.post(
        f"{BASE}/{PROC_APP}/query", headers=PROC_HEADERS, json={"question": "换版后查询"}
    )
    assert newRun.status_code == 200, newRun.text
    assert newRun.json()["versionNo"] == 2
    assert newRun.json()["manifestDigest"] != v1Digest

    # 撤权（移除 DB 角色 → 当前身份失去有效角色；授权不再匹配）
    role = (
        await dbSession.execute(select(Role).where(Role.code == ROLE_PROC))
    ).scalars().one()
    userRole = (
        await dbSession.execute(
            select(UserRole).where(
                UserRole.role_id == role.id,
                UserRole.user_id == world["users"]["p108-proc"].id,
            )
        )
    ).scalars().one()
    await dbSession.delete(userRole)
    await dbSession.commit()

    for method, path, payload in (
        ("GET", f"{BASE}/{PROC_APP}/runs/{runBody['runId']}", None),
        ("POST", f"{BASE}/{PROC_APP}/runs/{runBody['runId']}/resume", None),
        ("GET", f"{BASE}/{PROC_APP}/sessions/{sessionId}", None),
        ("POST", f"{BASE}/{PROC_APP}/sessions/{sessionId}/resume", None),
        ("GET", f"{BASE}/{PROC_APP}/runs/{runBody['runId']}/evidence", None),
        ("POST", f"{BASE}/{PROC_APP}/query", {"question": "失权后再问"}),
    ):
        resp = await client.request(method, path, headers=PROC_HEADERS, json=payload)
        assert resp.status_code == 403, (method, path, resp.status_code, resp.text)
        assert "PO01" not in resp.text


# ---------------------------------------------------------------------------
# C11：采购回退期间生产持续查询 → 生产摘要与结果不变，采购可查回退审计
# ---------------------------------------------------------------------------


async def test_c11_procurementRollback_keepsProductionStable_auditVisible(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    async def prodSnapshot() -> tuple[dict, dict]:
        resolve = await client.get(f"{BASE}/{PROD_APP}/resolve", headers=PROD_HEADERS)
        assert resolve.status_code == 200, resolve.text
        query = await client.post(
            f"{BASE}/{PROD_APP}/query",
            headers=PROD_HEADERS,
            json={
                "question": "生产达成率",
                "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
            },
        )
        assert query.status_code == 200, query.text
        return resolve.json(), query.json()["result"]

    resolveBefore, prodBefore = await prodSnapshot()
    procV1 = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    procV1Digest = procV1.json()["manifestDigest"]

    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（v2 灰度）"
    await _publishVariant(client, dbSession, PROC_APP, v2, "EVAL-P108-PROC-V2")
    resolveAfterV2, prodAfterV2 = await prodSnapshot()
    assert resolveAfterV2["manifestDigest"] == resolveBefore["manifestDigest"]
    assert prodAfterV2["value"] == prodBefore["value"] == 73.33
    assert prodAfterV2["numerator"] == prodBefore["numerator"] == 110
    assert prodAfterV2["denominator"] == prodBefore["denominator"] == 150

    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    rolled = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": detail["revision"]},
    )
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["activeVersionNo"] == 1

    resolveAfterRollback, prodAfterRollback = await prodSnapshot()
    assert resolveAfterRollback["manifestDigest"] == resolveBefore["manifestDigest"]
    assert prodAfterRollback["value"] == prodBefore["value"]
    assert prodAfterRollback["numerator"] == prodBefore["numerator"]
    assert prodAfterRollback["denominator"] == prodBefore["denominator"]
    assert prodAfterRollback["citations"] == prodBefore["citations"]

    procResolved = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert procResolved.json()["versionNo"] == 1
    assert procResolved.json()["manifestDigest"] == procV1Digest

    history = await client.get(f"{BASE}/{PROC_APP}/history", headers=ADMIN_HEADERS)
    actions = [row["action"] for row in history.json()]
    assert "rolled_back" in actions


# ---------------------------------------------------------------------------
# T07：回退目标失效 → 保持当前安全版或停用；已撤销权限不恢复
# ---------------------------------------------------------------------------


async def test_t07_rollbackTargetRetired_keepsCurrentSafeVersion(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（v2）"
    await _publishVariant(client, dbSession, PROC_APP, v2, "EVAL-P108-PROC-V2")

    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    retired = await client.post(
        f"{BASE}/{PROC_APP}/versions/1/retire",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"], "reason": "旧版退役"},
    )
    assert retired.status_code == 200, retired.text
    rev = retired.json()["revision"]
    activeBefore = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert activeBefore.json()["versionNo"] == 2

    rollback = await client.post(
        f"{BASE}/{PROC_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": rev},
    )
    assert rollback.status_code == 409, rollback.text
    assert rollback.json()["details"]["code"] == "ROLLBACK_TARGET_INVALID"
    app = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == PROC_APP))
    ).scalars().one()
    assert app.status == "ACTIVE"
    assert app.revision == rev
    activeAfter = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert activeAfter.status_code == 200, activeAfter.text
    assert activeAfter.json()["versionNo"] == 2


async def test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProductionApp(client, world)
    # 同内容再发布 v2（活动指针指向 v2；v1 仍为 PUBLISHED 历史版）
    v2 = copy.deepcopy(world["prodManifest"])
    await _publishVariant(client, dbSession, PROD_APP, v2, "EVAL-P108-PROD-V2")
    detail = (await client.get(f"{BASE}/{PROD_APP}", headers=ADMIN_HEADERS)).json()
    retired = await client.post(
        f"{BASE}/{PROD_APP}/versions/1/retire",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"], "reason": "旧版退役"},
    )
    assert retired.status_code == 200, retired.text

    # 当前版本引用的知识快照失效（使当前版也不可用）
    rows = (
        await dbSession.execute(
            select(AiKnowledgeSnapshot).where(
                AiKnowledgeSnapshot.snapshot_id == "prod-plan-policy-v1"
            )
        )
    ).scalars().all()
    for row in rows:
        row.status = "REVOKED"
    await dbSession.commit()

    rollback = await client.post(
        f"{BASE}/{PROD_APP}/rollback",
        headers=ADMIN_HEADERS,
        json={"targetVersionNo": 1, "expectedRevision": retired.json()["revision"]},
    )
    assert rollback.status_code == 409, rollback.text
    assert rollback.json()["details"]["code"] == "ROLLBACK_DISABLED"
    app = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == PROD_APP))
    ).scalars().one()
    assert app.status == "DISABLED"
    assert app.disabled_reason == "ROLLBACK_TARGET_AND_CURRENT_INVALID"
    resolve = await client.get(f"{BASE}/{PROD_APP}/resolve", headers=PROD_HEADERS)
    assert resolve.status_code == 409, resolve.text
    assert resolve.json()["details"]["code"] == "APP_DISABLED"
