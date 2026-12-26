"""V1.5.2 · D2 INT-05 三端联验：拒绝样例 / 同快照三端对照 / C02（真实 PG + 完整 API 链路）。

覆盖：
- T02 / C01 / C07：未配置（端口/委托）、越权、无委托、已停用身份的**发现**与
  **执行**拒绝；未绑定 503 与业务依赖不可用 503 的区分；不把未知当成功；
  客户端自报 ``validityAt`` / 组织不生效（B1 契约消费测试）。
- T03 / C03：两应用（采购 / 生产）× 三端（内部 / REST / MCP）在**同快照**
  （A1 源表 ``src-1`` / ``plan-1``）逐端对照授权交集、运行号、行键、单位、
  证据版本与降级原因；拒绝语义（含 reason code）一致。
- C02：应用 A 访问生产运行号 / 冒用组织 ⇒ 拒绝且不泄露存在性、无管理员兜底。

真实对象：``ai_application*`` · ``users`` / ``user_roles`` / ``user_organizations``
/ ``user_sessions`` · ``audit_outbox`` · ``ai_application_run`` · 隔离源表
``v15_int04_src.*``（与 A1 同快照）；**不 mock 业务服务**、**无 sqlite**。
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationGrant
from app.domain.models import LlmConfig
from app.services.ai_application_runtime import clearApplicationResultCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import ROLE_PROD
from app.tests.integration._v152_int_05_support import (
    DELEGATION_EVENT,
    PROC_APP,
    PROC_QUESTION,
    PROD_APP,
    PROD_INTERNAL_FILTERS,
    PROD_OPEN_FILTERS,
    PROD_QUESTION,
    ROLE_PROC,
    assertMcpCode,
    auditRows,
    categoryOf,
    citationTuples,
    errorCodeOf,
    evidenceItemTuples,
    factTuples,
    internalEvidence,
    internalQuery,
    internalRun,
    loginToken,
    mcpAppEvidence,
    mcpAppQuery,
    mcpListTools,
    portSwitch,
    restOpenEvidence,
    restOpenQuery,
    rowKeysDigest,
    runCount,
    seedAdminBearer,
    seedSourceWorld,
    seedStaticWorld,
    useFakeLlm,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    """真实 PG + 完整 API 链路；在构建 app 前打开 AI 应用面（路由挂载依赖它）。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
    getSettings.cache_clear()
    clearApplicationResultCache()
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    getSettings.cache_clear()


# ---------------------------------------------------------------------------
# T02 / C01：未配置、越权、无委托、已停用身份的发现与执行拒绝
# ---------------------------------------------------------------------------


async def _reject_unconfigured(client: AsyncClient, dbSession: AsyncSession) -> None:
    procToken = await loginToken(dbSession, "p108-proc")
    rest = await restOpenQuery(client, appId=PROC_APP, token=procToken, question=PROC_QUESTION)
    assert rest.status_code == 503, rest.text
    assert errorCodeOf(rest) == "DOMAIN_PORT_UNBOUND"
    assert categoryOf(rest) == "DEPENDENCY_UNAVAILABLE"
    assert rest.json()["success"] is False  # 默认拒绝，不是联调成功

    initStatus, toolNames = await mcpListTools(procToken)
    assert initStatus == 200
    assert "app_query" not in toolNames and "app_evidence" not in toolNames
    assert "wiki_update_dimension" not in toolNames
    denied = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
    assert denied["isError"] is True
    assert "该工具未对外部客户端开放" in denied["text"]
    assert "MCP_TOOL_NOT_ALLOWED" in denied["text"]
    assert await runCount(dbSession) == 0


async def _reject_unauthorized_and_disabled(
    client: AsyncClient,
    dbSession: AsyncSession,
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    procToken = await loginToken(dbSession, "p108-proc")
    noneToken = await loginToken(dbSession, "p108-none")

    # 越权（无授权角色）⇒ 403，重复调用仍拒（不扩权）
    for _ in range(2):
        denied = await restOpenQuery(
            client, appId=PROC_APP, token=noneToken, question=PROC_QUESTION
        )
        assert denied.status_code == 403, denied.text
        assert errorCodeOf(denied) == "APPLICATION_NOT_AUTHORIZED"
    mcpDenied = await mcpAppQuery(noneToken, PROC_APP, PROC_QUESTION)
    assertMcpCode(mcpDenied, "APPLICATION_NOT_AUTHORIZED")

    # 已停用身份 ⇒ 401（认证层拒绝，MCP 握手同样 401）
    procUser = world["users"]["p108-proc"]
    procUser.enabled = False
    await dbSession.commit()
    disabled = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert disabled.status_code == 401, disabled.text
    assert errorCodeOf(disabled) == "AUTH_DISABLED"
    disabledMcp = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
    assert disabledMcp["initStatus"] == 401
    procUser.enabled = True
    await dbSession.commit()

    # 委托未启用（开关关）⇒ 403 CLIENT_NOT_AUTHORIZED
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    try:
        off = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        assert off.status_code == 403, off.text
        assert errorCodeOf(off) == "CLIENT_NOT_AUTHORIZED"
    finally:
        monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
        getSettings.cache_clear()

    # 无委托（授权行被撤销）⇒ 403，审计保留 DENY 原因码
    grants = (
        await dbSession.execute(
            select(AiApplicationGrant).where(AiApplicationGrant.subject_key == ROLE_PROC)
        )
    ).scalars().all()
    for grant in grants:
        await dbSession.delete(grant)
    await dbSession.commit()
    noDelegation = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert noDelegation.status_code == 403, noDelegation.text
    assert errorCodeOf(noDelegation) == "APPLICATION_NOT_AUTHORIZED"
    mcpNoDelegation = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
    assertMcpCode(mcpNoDelegation, "APPLICATION_NOT_AUTHORIZED")
    denyRows = [
        row
        for row in await auditRows(dbSession, DELEGATION_EVENT)
        if row.payload.get("decision") == "DENY"
        and row.payload.get("reasonCode") == "APPLICATION_NOT_AUTHORIZED"
    ]
    assert denyRows
    assert await runCount(dbSession) == 0


async def test_v152_t02_rejectionSamples_discoveryAndExecution(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = await seedStaticWorld(dbSession)
    await _reject_unconfigured(client, dbSession)
    with portSwitch(True):
        initStatus, toolNames = await mcpListTools(
            await loginToken(dbSession, "p108-proc")
        )
        assert initStatus == 200
        assert {"app_query", "app_evidence"} <= toolNames
        assert "wiki_update_dimension" not in toolNames
        assert "wiki_update_community_topic" not in toolNames
        await _reject_unauthorized_and_disabled(client, dbSession, world, monkeypatch)


# ---------------------------------------------------------------------------
# C01 / C07：未绑定 503 vs 业务依赖不可用；未知不冒充成功
# ---------------------------------------------------------------------------


async def test_v152_c01_c07_unbound503_vs_dependencyUnavailable_andValidityAt(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = await seedStaticWorld(dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")

    with portSwitch(False):
        unbound = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
    assert unbound.status_code == 503 and errorCodeOf(unbound) == "DOMAIN_PORT_UNBOUND"

    # 业务依赖不可用（模型停用 ⇒ 清单资源校验失败）⇒ 503 但 code 不同
    model = await dbSession.get(LlmConfig, world["modelId"])
    model.is_active = False
    await dbSession.commit()
    try:
        with portSwitch(True):
            depRest = await restOpenQuery(
                client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
            )
            depMcp = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
    finally:
        model.is_active = True
        await dbSession.commit()
    assert depRest.status_code == 503, depRest.text
    assert errorCodeOf(depRest) == "VERSION_RESOURCES_UNAVAILABLE"
    assert categoryOf(depRest) == "DEPENDENCY_UNAVAILABLE"
    assert errorCodeOf(depRest) != errorCodeOf(unbound)
    assertMcpCode(depMcp, "VERSION_RESOURCES_UNAVAILABLE")
    assert await runCount(dbSession) == 0

    # 模型不可用（LLM 网关无客户端）⇒ 200 但答案留空（不编造），降级原因显式
    import app.services.ai_application_answer as answerModule

    monkeypatch.setattr(answerModule, "createClient", lambda config: None)
    with portSwitch(True):
        noLlm = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        assert noLlm.status_code == 200, noLlm.text
        payload = noLlm.json()
        assert payload["answer"] == ""  # 不编造答案
        assert factTuples(payload) == [
            ("A:PO01:10", "OVERDUE_OPEN_QTY", "30", "件"),
            ("A:PO04:10", "OVERDUE_OPEN_QTY", "30", "件"),
        ]
        runResp = await internalRun(
            client, token=procToken, appKey=PROC_APP, runId=payload["runId"]
        )
        assert runResp.status_code == 200, runResp.text
        reasons = runResp.json()["result"]["runContract"]["degradation"]["reasons"]
        assert "ANSWER_LLM_UNAVAILABLE" in reasons
        assert "UNIFIED_QUERY_NOT_BOUND" in reasons
        # 客户端自报 validityAt（B1 业务时点）⇒ 边界拒绝，不静默生效
        spoofTime = await restOpenQuery(
            client,
            appId=PROC_APP,
            token=procToken,
            question=PROC_QUESTION,
            filters={"validityAt": "2026-12-14T00:00:00Z"},
        )
        assert spoofTime.status_code == 422, spoofTime.text
        assert errorCodeOf(spoofTime) == "INVALID_ARGUMENT"
        mcpSpoof = await mcpAppQuery(
            procToken, PROC_APP, PROC_QUESTION, {"validityAt": "2026-12-14T00:00:00Z"}
        )
        assertMcpCode(mcpSpoof, "INVALID_ARGUMENT")


# ---------------------------------------------------------------------------
# C02：应用 A 访问生产运行号 / 冒用组织 ⇒ 拒绝且不泄露存在性
# ---------------------------------------------------------------------------


async def _assert_crossAppEvidenceRejected(
    client: AsyncClient, dbSession: AsyncSession, procToken: str, prodRunId: str
) -> None:
    wrongApp = await restOpenEvidence(
        client, appId=PROD_APP, token=procToken, runId=prodRunId
    )
    assert wrongApp.status_code == 403, wrongApp.text
    assert errorCodeOf(wrongApp) == "APPLICATION_NOT_AUTHORIZED"

    crossRun = await restOpenEvidence(
        client, appId=PROC_APP, token=procToken, runId=prodRunId
    )
    missingRun = await restOpenEvidence(
        client, appId=PROC_APP, token=procToken, runId="no-such-run-id"
    )
    assert crossRun.status_code == 404 and missingRun.status_code == 404
    crossBody, missingBody = crossRun.json(), missingRun.json()
    assert crossBody["details"]["code"] == missingBody["details"]["code"] == "RESOURCE_NOT_VISIBLE"
    assert crossBody["error"] == missingBody["error"]  # 同形状 ⇒ 不泄露存在性

    mcpCross = await mcpAppEvidence(procToken, PROC_APP, prodRunId)
    mcpMissing = await mcpAppEvidence(procToken, PROC_APP, "no-such-run-id")
    assertMcpCode(mcpCross, "RESOURCE_NOT_VISIBLE")
    assert mcpCross["text"] == mcpMissing["text"]
    mcpWrongApp = await mcpAppEvidence(procToken, PROD_APP, prodRunId)
    assertMcpCode(mcpWrongApp, "APPLICATION_NOT_AUTHORIZED")


async def _assert_orgSpoof_and_noAdminFallback(
    client: AsyncClient, dbSession: AsyncSession, procToken: str, adminToken: str
) -> None:
    spoof = await restOpenQuery(
        client,
        appId=PROC_APP,
        token=procToken,
        question=PROC_QUESTION,
        filters={"organizationCodes": ["B"]},
    )
    assert spoof.status_code == 403, spoof.text
    assert errorCodeOf(spoof) == "SCOPE_INSUFFICIENT"
    mcpSpoof = await mcpAppQuery(
        procToken, PROC_APP, PROC_QUESTION, {"organizationCodes": ["B"]}
    )
    assertMcpCode(mcpSpoof, "SCOPE_INSUFFICIENT")

    # 真实 admin Bearer 也不在清单 rolePolicy 内 ⇒ 不兜底放行
    adminDenied = await restOpenQuery(
        client, appId=PROC_APP, token=adminToken, question=PROC_QUESTION
    )
    assert adminDenied.status_code == 403, adminDenied.text
    assert errorCodeOf(adminDenied) == "APPLICATION_NOT_AUTHORIZED"

    # 自报 admin 头对真实 Bearer 无效（身份按 DB 权威）
    claimed = await client.post(
        f"/api/v1/open/apps/{PROC_APP}/query",
        json={"question": PROC_QUESTION},
        headers={
            "Authorization": f"Bearer {procToken}",
            "X-User-Roles": "admin",
        },
    )
    assert claimed.status_code == 200, claimed.text
    assert [fact["organization"] for fact in claimed.json()["facts"]] == ["A", "A"]

    # 仅 stub 头（无真实凭据）⇒ 拒绝
    stubOnly = await client.post(
        f"/api/v1/open/apps/{PROC_APP}/query",
        json={"question": PROC_QUESTION},
        headers={"X-User-Id": "p108-proc", "X-User-Roles": ROLE_PROC},
    )
    assert stubOnly.status_code == 403, stubOnly.text


async def test_v152_c02_crossAppRunIdAndOrgSpoof_realPort_noLeak(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")
    prodToken = await loginToken(dbSession, "p108-prod")
    adminToken = await seedAdminBearer(dbSession)

    with portSwitch(True):
        prodRun = await restOpenQuery(
            client,
            appId=PROD_APP,
            token=prodToken,
            question=PROD_QUESTION,
            filters=PROD_OPEN_FILTERS,
        )
        assert prodRun.status_code == 200, prodRun.text
        await _assert_crossAppEvidenceRejected(
            client, dbSession, procToken, prodRun.json()["runId"]
        )
        await _assert_orgSpoof_and_noAdminFallback(
            client, dbSession, procToken, adminToken
        )


# ---------------------------------------------------------------------------
# C03：两应用 × 三端（内部 / REST / MCP）同快照对照
# ---------------------------------------------------------------------------


async def _collectThreeEnds(
    client: AsyncClient,
    *,
    token: str,
    appKey: str,
    question: str,
    openFilters: dict[str, Any] | None,
    internalFilters: dict[str, Any],
) -> dict[str, Any]:
    internal = await internalQuery(
        client,
        token=token,
        appKey=appKey,
        question=question,
        filters=internalFilters,
    )
    assert internal.status_code == 200, internal.text
    internalBody = internal.json()
    rest = await restOpenQuery(
        client, appId=appKey, token=token, question=question, filters=openFilters
    )
    assert rest.status_code == 200, rest.text
    restBody = rest.json()
    mcp = await mcpAppQuery(token, appKey, question, openFilters)
    assert mcp["isError"] is not True, mcp["text"]
    mcpBody = mcp["parsed"]
    assert isinstance(mcpBody, dict)

    ends = {"internal": internalBody, "rest": restBody, "mcp": mcpBody}
    runs: dict[str, dict[str, Any]] = {}
    for endName, body in ends.items():
        runId = body["runId"]
        fetched = await internalRun(
            client, token=token, appKey=appKey, runId=runId
        )
        assert fetched.status_code == 200, fetched.text
        runs[endName] = fetched.json()
    return {"ends": ends, "runs": runs}


async def _assert_evidenceAcrossEnds(
    client: AsyncClient,
    *,
    token: str,
    appKey: str,
    collected: dict[str, Any],
) -> None:
    ends = collected["ends"]
    restEv = await restOpenEvidence(
        client, appId=appKey, token=token, runId=ends["rest"]["runId"]
    )
    assert restEv.status_code == 200, restEv.text
    restEvBody = restEv.json()
    mcpEv = await mcpAppEvidence(token, appKey, ends["mcp"]["runId"])
    assert mcpEv["isError"] is not True, mcpEv["text"]
    mcpEvBody = mcpEv["parsed"]
    internalEv = await internalEvidence(
        client, token=token, appKey=appKey, runId=ends["internal"]["runId"]
    )
    assert internalEv.status_code == 200, internalEv.text
    internalEvBody = internalEv.json()

    assert evidenceItemTuples(restEvBody) == evidenceItemTuples(mcpEvBody)
    assert evidenceItemTuples(restEvBody) == evidenceItemTuples(internalEvBody)
    contractSources = collected["runs"]["rest"]["result"]["runContract"]["sourceVersions"]
    assert evidenceItemTuples(restEvBody) == sorted(
        (
            item["citationId"],
            item["documentId"],
            item["versionId"],
            item["locator"],
        )
        for item in contractSources
    )
    assert citationTuples(restEvBody.get("items")) == citationTuples(ends["rest"]["citations"])


async def _assert_contractsMatch(
    collected: dict[str, Any],
    *,
    expectedEffectiveRole: str,
    expectedOrganizations: list[str],
    expectedOrganizationScope: str | None,
    expectedSourceVersion: str,
    expectedSnapshotId: str,
) -> None:
    runs = collected["runs"]
    contracts = {
        end: run["result"]["runContract"] for end, run in runs.items()
    }
    base = contracts["internal"]
    for end in ("rest", "mcp"):
        assert contracts[end] == base, f"{end} 运行契约与内部不一致"
    assert base["contractVersion"] == "int04-run-contract-v1"
    assert base["unknown"] is False
    assert base["authorizationScope"] == {
        "organizations": expectedOrganizations,
        "effectiveRoles": [expectedEffectiveRole],
        "organizationScope": expectedOrganizationScope,
    }
    assert base["snapshotIds"] == [expectedSnapshotId]
    assert base["datasetSnapshot"]["sourceVersion"] == expectedSourceVersion
    assert base["semanticReleaseVersion"] == "2026.12.1"
    assert "UNIFIED_QUERY_NOT_BOUND" in base["degradation"]["reasons"]

    runIds = {collected["ends"][end]["runId"] for end in ("internal", "rest", "mcp")}
    assert len(runIds) == 3, "三端必须各自独立执行（不复用同一运行号）"
    executionIds = {runs[end]["executionId"] for end in ("internal", "rest", "mcp")}
    assert len(executionIds) == 3
    appVersions = {collected["ends"][end]["appVersion"] for end in ("rest", "mcp")}
    assert appVersions == {"1"}


def _assertFactsAgree(collected: dict[str, Any], expectedFacts: list[tuple]) -> None:
    ends = collected["ends"]
    assert factTuples(ends["rest"]) == sorted(expectedFacts)
    assert factTuples(ends["mcp"]) == sorted(expectedFacts)
    internalResult = collected["runs"]["internal"]["result"]
    assert internalResult.get("rows") or internalResult.get("kind") == "RATIO_AGGREGATE"


async def _assert_delegationAuditMatches(
    dbSession: AsyncSession,
    contracts: dict[str, Any],
    *,
    appKey: str,
) -> None:
    rows = await auditRows(dbSession, DELEGATION_EVENT)
    allow = [
        row
        for row in rows
        if row.payload.get("decision") == "ALLOW"
        and row.payload.get("appKey") == appKey
    ]
    assert len(allow) >= 2  # REST 查询 + MCP 查询（取证另计）
    for row in allow:
        assert row.payload["effectiveRoles"] == contracts["authorizationScope"]["effectiveRoles"]
        assert (
            row.payload["authorizedOrganizations"]
            == contracts["authorizationScope"]["organizations"]
        )
        assert row.payload["appVersion"] == "1"
    blob = json.dumps([row.payload for row in rows], ensure_ascii=False)
    assert "Bearer " not in blob and "sk-" not in blob


async def test_v152_c03_procurement_threeEnds_sameSnapshot_contractAndEvidence(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")
    with portSwitch(True):
        collected = await _collectThreeEnds(
            client,
            token=procToken,
            appKey=PROC_APP,
            question=PROC_QUESTION,
            openFilters=None,
            internalFilters={},
        )
        await _assert_evidenceAcrossEnds(
            client, token=procToken, appKey=PROC_APP, collected=collected
        )
    contracts = {e: r["result"]["runContract"] for e, r in collected["runs"].items()}
    await _assert_contractsMatch(
        collected,
        expectedEffectiveRole=ROLE_PROC,
        expectedOrganizations=["A"],
        expectedOrganizationScope=None,
        expectedSourceVersion="src-1",
        expectedSnapshotId="ont06-policy-v1",
    )
    base = contracts["internal"]
    assert base["rowCount"] == 2
    assert base["rowKeysDigest"] == rowKeysDigest(["A:PO01:10", "A:PO04:10"])
    _assertFactsAgree(
        collected,
        [
            ("A:PO01:10", "OVERDUE_OPEN_QTY", "30", "件"),
            ("A:PO04:10", "OVERDUE_OPEN_QTY", "30", "件"),
        ],
    )
    await _assert_delegationAuditMatches(
        dbSession, base, appKey=PROC_APP
    )


async def test_v152_c03_production_threeEnds_sameSnapshot_contractAndEvidence(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    prodToken = await loginToken(dbSession, "p108-prod")
    with portSwitch(True):
        collected = await _collectThreeEnds(
            client,
            token=prodToken,
            appKey=PROD_APP,
            question=PROD_QUESTION,
            openFilters=PROD_OPEN_FILTERS,
            internalFilters=PROD_INTERNAL_FILTERS,
        )
        await _assert_evidenceAcrossEnds(
            client, token=prodToken, appKey=PROD_APP, collected=collected
        )
    await _assert_contractsMatch(
        collected,
        expectedEffectiveRole=ROLE_PROD,
        expectedOrganizations=["PLANT"],
        expectedOrganizationScope="PLANT",
        expectedSourceVersion="plan-1",
        expectedSnapshotId="prod-plan-policy-v1",
    )
    base = collected["runs"]["internal"]["result"]["runContract"]
    assert base["rowCount"] == 2
    assert base["rowKeysDigest"] == rowKeysDigest(["line1", "line2"])
    _assertFactsAgree(
        collected,
        [("aggregate:line1,line2", "PRODUCTION_PLAN_ATTAINMENT", "73.33", "%")],
    )
    internalResult = collected["runs"]["internal"]["result"]
    assert internalResult["numerator"] == 110 and internalResult["denominator"] == 150
    assert internalResult["displayText"] == "73.33%"
    await _assert_delegationAuditMatches(dbSession, base, appKey=PROD_APP)


