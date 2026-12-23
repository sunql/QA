"""INT-05 · 开放 REST/MCP 真实授权与调用（真实 PostgreSQL + 完整 API 链路）。

覆盖任务书 INT-05 的验收矩阵（本包责任范围内）：

===========  ==========================================================
编号          场景
===========  ==========================================================
C01          未配委托或领域端口 ⇒ 默认拒绝（503），不算联调成功
C02          应用A访问生产运行号 / 冒用组织 ⇒ 拒绝且不泄露存在性
C03          两应用 × 内部/REST/MCP 三端 ⇒ 行键/指标/数值/引用版本一致
C04          点名 Wiki 写工具 / 存量 MCP 会话中撤销客户端 ⇒ 不可见不可调
C05          未批准目标 / 跨应用凭据 / 已禁用连接器 ⇒ 零外部调用、无秘密
C09          无权 / 已授权未绑定 / 已授权已绑定 三身份 ⇒ 403 / 503 / 与内部一致
===========  ==========================================================

真实对象：``ai_application`` · ``ai_application_version`` ·
``ai_application_grant`` · ``ai_application_dataset_row`` ·
``ai_knowledge_snapshot`` · ``users`` · ``user_roles`` ·
``user_organizations`` · ``user_sessions`` · ``audit_outbox``。

隔离边界：
- 业务数据用 P1-08 的 D1–D7 采购夹具 + 生产两行夹具（真实表、真实约束）；
- **不 mock 业务服务**：三端对照跑的是**同一条**真实只读链路
  （``AiApplicationRuntimeService``）⇒ 对照不是替身对照；
- LLM 不可用（无 API key）⇒ 结构化 ``LLM_UNAVAILABLE``，**答案留空但事实照给**
  （不编造数字）；断言只锁**行键 / 指标 / 数值 / 单位 / 引用版本**；
- 无 sqlite 内存库；Milvus / Neo4j 不参与。
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.ai_application_models import AiApplicationGrant
from app.domain.ai_application_schemas import (
    AiApplicationQueryFilters,
    AiApplicationQueryRequest,
)
from app.services.ai_application_runtime import (
    AiApplicationRuntimeService,
    clearApplicationResultCache,
)
from app.services.external_tool_governance import (
    DIRECTION_INBOUND_CLIENT,
    DIRECTION_OUTBOUND_CONNECTOR,
    ApprovedReadOnlyConnector,
    ConnectorRegistry,
    ExternalToolGovernanceService,
    InboundClientRef,
    IsolatedCredentialVault,
)
from app.services.open_api_adapter import SCOPE_OPEN_QUERY
from app.services.open_api_delegation import AiApplicationDelegationResolver
from app.services.open_api_domain_port import (
    AGGREGATE_ROW_KEY_PREFIX,
    OVERDUE_METRIC_CODE,
)
from app.tests.integration._v14_p108_support import (
    PROC_APP,
    PROD_APP,
    ROLE_PROC,
)
from app.tests.integration._v14_p110_delegation_support import (
    bearerTokenFor,
    seedDelegationWorld,
)
from app.tests.integration._v14_p110_support import (
    initializeSession,
    mcpHttpClient,
    parseRpc,
    rpc,
)

pytestmark = pytest.mark.asyncio

PROC_SECRET = "sk-int05-connector-secret"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _ensureJwtSecret(monkeypatch: pytest.MonkeyPatch):
    """真实 Bearer 凭据需要 JWT 密钥（与既有 P1-10 集成测试同口径）。"""
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
def delegationEnabled(monkeypatch: pytest.MonkeyPatch):
    """打开 P1-08 开关（委托授权的启用闸门；默认关 ⇒ fail-closed）。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
def domainPortEnabled(monkeypatch: pytest.MonkeyPatch, delegationEnabled):
    """打开 INT-05 开放面只读执行端口开关（**默认关** ⇒ 端口未装配）。"""
    monkeypatch.setenv("ENABLE_OPEN_API_DOMAIN_PORT", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
async def world(dbSession: AsyncSession, delegationEnabled):
    clearApplicationResultCache()
    seeded = await seedDelegationWorld(dbSession)
    yield seeded
    clearApplicationResultCache()


def _appOf(client: AsyncClient):
    return client._transport.app


async def _tokenOf(dbSession: AsyncSession, username: str) -> str:
    from app.models.rbac import User

    user = (
        await dbSession.execute(select(User).where(User.username == username))
    ).scalars().first()
    assert user is not None, username
    return await bearerTokenFor(dbSession, user)


async def _restQuery(
    client: AsyncClient,
    *,
    appId: str = PROC_APP,
    token: str | None = None,
    body: dict[str, Any] | None = None,
):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return await client.post(
        f"/api/v1/open/apps/{appId}/query",
        json=body if body is not None else {"question": "哪些订单逾期？"},
        headers=headers,
    )


async def _restEvidence(
    client: AsyncClient,
    *,
    appId: str = PROC_APP,
    token: str | None = None,
    runId: str,
):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return await client.get(
        f"/api/v1/open/apps/{appId}/runs/{runId}/evidence",
        headers=headers,
    )


def _currentUserFor(username: str, dbUserId: int) -> CurrentUser:
    """内部入口用的身份（**只带 DB 主键**；角色/组织由 DB 权威解析）。"""
    return CurrentUser(userId=username, dbUserId=dbUserId)


async def _internalQuery(
    dbSession: AsyncSession,
    *,
    username: str,
    dbUserId: int,
    appId: str = PROC_APP,
    filters: dict[str, Any] | None = None,
    parameters: dict[str, Any] | None = None,
):
    """内部入口（第三端）：走**同一条**只读业务链路。"""
    clearApplicationResultCache()  # 独立计算 ⇒ 对照不是缓存复用
    dto = AiApplicationQueryRequest(
        question="哪些订单逾期？",
        filters=AiApplicationQueryFilters(**(filters or {})),
        parameters=parameters or {},
    )
    run = await AiApplicationRuntimeService().runQuery(
        dbSession,
        _currentUserFor(username, dbUserId),
        appId,
        dto,
    )
    return run


def _factTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    """开放面事实 → 可比较元组（行键 / 指标 / 数值 / 单位）。"""
    return sorted(
        (
            fact["rowKey"],
            fact["metric"],
            str(fact["value"]),
            fact["unit"],
        )
        for fact in payload.get("facts", [])
    )


def _citationTuples(payload: dict[str, Any]) -> list[tuple[Any, ...]]:
    return sorted(
        (item.get("documentId"), item.get("versionId"), item.get("locator"))
        for item in payload.get("citations", [])
    )


# ---------------------------------------------------------------------------
# C01：未配委托或领域端口 ⇒ 默认拒绝
# ---------------------------------------------------------------------------


async def test_c01_domainPortNotConfigured_defaultDenied_notTreatedAsSuccess(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """委托已生效但**执行端口未配置** ⇒ 503 ``DOMAIN_PORT_UNBOUND``。

    断言要点：这是**默认拒绝**，不是「联调成功」；且**零业务执行**。
    """
    token = await _tokenOf(dbSession, "p108-proc")
    resp = await _restQuery(client, token=token)
    assert resp.status_code == 503, resp.text
    assert resp.json()["details"]["code"] == "DOMAIN_PORT_UNBOUND"
    # 未接入执行端口 ⇒ 没有任何应用运行被创建
    from app.domain.ai_application_models import AiApplicationRun

    runs = (
        await dbSession.execute(select(AiApplicationRun))
    ).scalars().all()
    assert runs == []


async def test_c01_delegationNotEnabled_defaultDenied(
    client: AsyncClient, dbSession: AsyncSession, world, monkeypatch: pytest.MonkeyPatch
) -> None:
    """委托未启用（AI 应用开关关）⇒ 403，且**不**回落管理员 / 服务账号。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    try:
        token = await _tokenOf(dbSession, "p108-proc")
        resp = await _restQuery(client, token=token)
        assert resp.status_code == 403, resp.text
        assert resp.json()["details"]["code"] == "CLIENT_NOT_AUTHORIZED"
    finally:
        getSettings.cache_clear()


# ---------------------------------------------------------------------------
# C09：三种身份（无权 / 已授权未绑定 / 已授权已绑定）
# ---------------------------------------------------------------------------


async def test_c09_threeIdentities_denied503andBoundMatchesInternalTruth(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """无权 ⇒ 403；已授权未绑定 ⇒ 503；已授权已绑定 ⇒ 与内部真值一致。"""
    # ① 无权用户（角色不在清单 rolePolicy 内）⇒ 403
    noneToken = await _tokenOf(dbSession, "p108-none")
    denied = await _restQuery(client, token=noneToken)
    assert denied.status_code == 403, denied.text
    # 已启用委托 ⇒ 失败原因是「应用未授权」（P1-08 原因码），不是「委托未启用」
    assert denied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"

    # ② 已授权但执行端口未配置 ⇒ 503（默认拒绝，不是成功）
    procToken = await _tokenOf(dbSession, "p108-proc")
    unbound = await _restQuery(client, token=procToken)
    assert unbound.status_code == 503, unbound.text
    assert unbound.json()["details"]["code"] == "DOMAIN_PORT_UNBOUND"

    # ③ 已授权且已绑定 ⇒ 与内部入口真值一致
    with _domainPortOn():
        bound = await _restQuery(client, token=procToken)
        assert bound.status_code == 200, bound.text
        payload = bound.json()

    user = world["users"]["p108-proc"]
    run = await _internalQuery(
        dbSession, username="p108-proc", dbUserId=user.id, appId=PROC_APP
    )
    internalRows = sorted(row["rowKey"] for row in run.result.get("rows", []))
    openRows = sorted(fact["rowKey"] for fact in payload["facts"])
    assert openRows == internalRows
    assert openRows == ["A:PO01:10", "A:PO04:10"]
    assert {fact["metric"] for fact in payload["facts"]} == {OVERDUE_METRIC_CODE}
    assert {fact["unit"] for fact in payload["facts"]} == {"件"}
    # D1 逾期 30 件、D6 净收 50 ⇒ 未交 30 件
    assert sorted(str(fact["value"]) for fact in payload["facts"]) == ["30", "30"]
    assert payload["appVersion"] == str(run.version_no)
    assert payload["runId"] and payload["executionId"]
    assert payload["runId"] != run.run_id  # 两次独立执行 ⇒ 运行号不同（不缓存复用）


async def test_c09_afterGrantRevoked_cannotFetchEvidence(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """撤销授权后 ⇒ 下一次请求（含取证）均拒绝。"""
    procToken = await _tokenOf(dbSession, "p108-proc")
    with _domainPortOn():
        ok = await _restQuery(client, token=procToken)
        assert ok.status_code == 200, ok.text
        runId = ok.json()["runId"]

        await dbSession.execute(
            delete(AiApplicationGrant).where(
                AiApplicationGrant.subject_key == ROLE_PROC
            )
        )
        await dbSession.commit()

        afterQuery = await _restQuery(client, token=procToken)
        assert afterQuery.status_code == 403, afterQuery.text

        afterEvidence = await _restEvidence(
            client, token=procToken, runId=runId
        )
        assert afterEvidence.status_code == 403, afterEvidence.text
        assert afterEvidence.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"


# ---------------------------------------------------------------------------
# C02：跨应用 / 冒用组织 ⇒ 拒绝且不泄露存在性
# ---------------------------------------------------------------------------


async def test_c02_crossAppAndOrgSpoofRejected_withoutLeakingExistence(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    procToken = await _tokenOf(dbSession, "p108-proc")
    with _domainPortOn():
        # 采购身份访问生产应用 ⇒ 403（应用不存在与无权同形状）
        crossApp = await _restQuery(client, appId=PROD_APP, token=procToken)
        assert crossApp.status_code == 403, crossApp.text
        assert crossApp.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"

        # 冒用组织 B（超出受托范围）⇒ 403
        spoof = await _restQuery(
            client,
            token=procToken,
            body={
                "question": "哪些订单逾期？",
                "filters": {"organizationCodes": ["B"]},
            },
        )
        assert spoof.status_code == 403, spoof.text
        assert spoof.json()["details"]["code"] == "SCOPE_INSUFFICIENT"

        # 不存在的应用 ⇒ 与无权同形状（不泄露存在性）
        missing = await _restQuery(client, appId="no-such-app", token=procToken)
        assert missing.status_code == 403, missing.text
        assert (
            missing.json()["details"]["code"]
            == crossApp.json()["details"]["code"]
            == "APPLICATION_NOT_AUTHORIZED"
        )


# ---------------------------------------------------------------------------
# C03：两应用 × 三端（内部 / REST / MCP）一致
# ---------------------------------------------------------------------------


async def test_c03_procurement_threeEnds_agree_onRowsMetricsAndCitations(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """采购应用：内部 / REST / MCP 三端 ⇒ 行键、指标、数值、单位、引用版本一致。"""
    procToken = await _tokenOf(dbSession, "p108-proc")
    with _domainPortOn():
        restResp = await _restQuery(client, token=procToken)
        assert restResp.status_code == 200, restResp.text
        restPayload = restResp.json()

        mcpPayload = await _mcpAppQuery(token=procToken, appId=PROC_APP)
        assert mcpPayload is not None, "MCP app_query 未返回业务结果"

    user = world["users"]["p108-proc"]
    run = await _internalQuery(
        dbSession, username="p108-proc", dbUserId=user.id, appId=PROC_APP
    )

    # 行键 / 指标 / 数值 / 单位：三端一致
    assert _factTuples(mcpPayload) == _factTuples(restPayload)
    internalFacts = sorted(
        (row["rowKey"], OVERDUE_METRIC_CODE, str(row["openQty"]), row["unit"])
        for row in run.result.get("rows", [])
    )
    assert _factTuples(restPayload) == internalFacts

    # 引用版本：三端一致（同一批知识快照条目）
    assert _citationTuples(mcpPayload) == _citationTuples(restPayload)
    internalCitations = sorted(
        (item.get("documentId"), item.get("versionId"), item.get("locator"))
        for item in run.result.get("citations", [])
    )
    assert _citationTuples(restPayload) == internalCitations

    # 应用版本一致
    assert restPayload["appVersion"] == str(run.version_no)
    assert mcpPayload["appVersion"] == str(run.version_no)


async def test_c03_production_threeEnds_agree_onRatioAndUnit(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """生产应用：合计完成 ÷ 合计计划 = 110/150 = 73.33%（不是行比例平均）。"""
    prodToken = await _tokenOf(dbSession, "p108-prod")
    body = {
        "question": "计划达成率是多少？",
        "filters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
    }
    with _domainPortOn():
        restResp = await _restQuery(client, appId=PROD_APP, token=prodToken, body=body)
        assert restResp.status_code == 200, restResp.text
        restPayload = restResp.json()

        mcpPayload = await _mcpAppQuery(
            token=prodToken, appId=PROD_APP, filters=body["filters"]
        )
        assert mcpPayload is not None, "MCP app_query 未返回业务结果"

    user = world["users"]["p108-prod"]
    run = await _internalQuery(
        dbSession,
        username="p108-prod",
        dbUserId=user.id,
        appId=PROD_APP,
        filters=body["filters"],
    )
    assert run.result["numerator"] == 110
    assert run.result["denominator"] == 150
    assert run.result["value"] == 73.33
    assert run.result["displayText"] == "73.33%"

    assert _factTuples(mcpPayload) == _factTuples(restPayload)
    fact = restPayload["facts"][0]
    assert fact["metric"] == "PRODUCTION_PLAN_ATTAINMENT"
    assert str(fact["value"]) == "73.33"
    # 比率的单位是百分比（不是聚合单位「件」）
    assert fact["unit"] == "%"
    assert fact["rowKey"].startswith(AGGREGATE_ROW_KEY_PREFIX)
    assert run.result["evidenceRows"] == ["line1", "line2"]
    assert fact["rowKey"] == AGGREGATE_ROW_KEY_PREFIX + "line1,line2"


# ---------------------------------------------------------------------------
# C04：外部发现过滤 + 存量 MCP 会话撤销
# ---------------------------------------------------------------------------


async def test_c04_externalMcpDiscovery_excludesWriteTools_andHidesAppToolsByDefault(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """开关关 ⇒ 开放面工具外部不可见；Wiki 写工具任何时候都不可见。"""
    token = await _tokenOf(dbSession, "p108-proc")
    async with mcpHttpClient() as mcpHttp:
        _, sessionId = await initializeSession(mcpHttp, authHeader=f"Bearer {token}")
        listed = await rpc(
            mcpHttp,
            "tools/list",
            rpcId=2,
            authHeader=f"Bearer {token}",
            sessionId=sessionId,
        )
    payload = parseRpc(listed)
    toolNames = {tool["name"] for tool in payload["result"]["tools"]}
    assert "wiki_update_dimension" not in toolNames
    assert "wiki_update_community_topic" not in toolNames
    # 默认关 ⇒ 开放面 AI 应用工具外部不可见
    assert "app_query" not in toolNames
    assert "app_evidence" not in toolNames


async def test_c04_externalMcp_whenEnabled_appToolsVisibleWriteToolsStillHidden(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """开关开 ⇒ 开放面工具可见；**写工具仍不可见且直接调用失败**。"""
    token = await _tokenOf(dbSession, "p108-proc")
    with _domainPortOn():
        async with mcpHttpClient() as mcpHttp:
            _, sessionId = await initializeSession(
                mcpHttp, authHeader=f"Bearer {token}"
            )
            listed = await rpc(
                mcpHttp,
                "tools/list",
                rpcId=2,
                authHeader=f"Bearer {token}",
                sessionId=sessionId,
            )
            toolNames = {
                tool["name"] for tool in parseRpc(listed)["result"]["tools"]
            }
            assert {"app_query", "app_evidence"} <= toolNames
            assert "wiki_update_dimension" not in toolNames
            assert "wiki_update_community_topic" not in toolNames

            # 点名写工具 ⇒ 业务拒绝（不进 handler、零写入）
            called = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=3,
                params={
                    "name": "wiki_update_dimension",
                    "arguments": {"page_id": "p1", "dimension": "X"},
                },
                authHeader=f"Bearer {token}",
                sessionId=sessionId,
            )
    result = parseRpc(called)["result"]
    assert result.get("isError") is True
    assert "该工具未对外部客户端开放" in result["content"][0]["text"]


async def test_c04_existingMcpSession_afterClientRevoked_nextCallRejected(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """存量 MCP 会话中撤销客户端 ⇒ **下一次调用即拒绝**（会话不缓存授权）。"""
    token = await _tokenOf(dbSession, "p108-proc")
    with _domainPortOn():
        async with mcpHttpClient() as mcpHttp:
            _, sessionId = await initializeSession(
                mcpHttp, authHeader=f"Bearer {token}"
            )
            before = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=3,
                params={
                    "name": "app_query",
                    "arguments": {"app_id": PROC_APP, "question": "哪些订单逾期？"},
                },
                authHeader=f"Bearer {token}",
                sessionId=sessionId,
            )
            assert parseRpc(before)["result"].get("isError") is not True

            await dbSession.execute(
                delete(AiApplicationGrant).where(
                    AiApplicationGrant.subject_key == ROLE_PROC
                )
            )
            await dbSession.commit()

            after = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=4,
                params={
                    "name": "app_query",
                    "arguments": {"app_id": PROC_APP, "question": "哪些订单逾期？"},
                },
                authHeader=f"Bearer {token}",
                sessionId=sessionId,
            )
    result = parseRpc(after)["result"]
    assert result.get("isError") is True
    assert "SCOPE_INSUFFICIENT" in result["content"][0]["text"]


# ---------------------------------------------------------------------------
# C05：出站连接器（未批准目标 / 跨应用凭据 / 已禁用连接器）
# ---------------------------------------------------------------------------


async def test_c05_outboundConnectors_zeroExternalCalls_noSecretInAudit(
    dbSession: AsyncSession,
) -> None:
    """出站只允许**已批准目标**；未批准 / 跨应用 / 已禁用 ⇒ 零外部调用。"""
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(
        ApprovedReadOnlyConnector(
            connectorId="conn-1",
            appId="app-procurement",
            toolName="supplier_lookup",
            target="srm-api",
            version="1",
            credentialRef="secret:app-a-srm",
            readOnly=True,
        )
    )
    vault.store("app-procurement", "secret:app-a-srm", PROC_SECRET)
    service = ExternalToolGovernanceService(registry, vault)
    calls: list[str] = []

    async def countingCall(secret: str):
        calls.append(secret)
        return {"rows": 1}

    inbound = InboundClientRef(
        clientId="client-a", appId="app-procurement", userId="alice"
    )

    # ① 未批准目标 ⇒ 零调用
    unregistered = await service.invoke(
        dbSession,
        inboundClient=inbound,
        appId="app-procurement",
        toolName="supplier_lookup",
        target="erp-api",
        version="1",
        correlationId="corr-unregistered",
        call=countingCall,
    )
    assert unregistered.allowed is False
    assert unregistered.reason == "UNREGISTERED_TARGET"
    assert calls == []

    # ② 跨应用凭据 ⇒ 零调用（另一个应用无凭据 ⇒ CREDENTIAL_UNAVAILABLE）
    crossApp = await service.invoke(
        dbSession,
        inboundClient=inbound,
        appId="app-production",
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-cross-app",
        call=countingCall,
    )
    assert crossApp.allowed is False
    assert crossApp.reason in {"CROSS_APP_CALLER", "UNREGISTERED_TARGET"}
    assert calls == []

    # ③ 已禁用连接器 ⇒ 零调用（禁用即失效缓存）
    await service.disableConnector(
        dbSession, connectorId="conn-1", actorId="admin", correlationId="corr-disable"
    )
    disabled = await service.invoke(
        dbSession,
        inboundClient=inbound,
        appId="app-procurement",
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-disabled",
        call=countingCall,
    )
    assert disabled.allowed is False
    assert disabled.reason == "CONNECTOR_DISABLED"
    assert calls == []

    # 审计无明文秘密
    await dbSession.commit()
    from app.domain.models import AuditOutbox

    rows = (
        await dbSession.execute(
            select(AuditOutbox).where(
                AuditOutbox.event_type.like("external_tool_%")
            )
        )
    ).scalars().all()
    assert rows
    blob = "".join(str(row.payload) for row in rows)
    assert PROC_SECRET not in blob
    assert all(
        row.payload.get("connectorDirection") == DIRECTION_OUTBOUND_CONNECTOR
        for row in rows
        if row.payload.get("connectorDirection") is not None
    )


async def test_c05_inboundAndOutboundTypesAreNotInterchangeable() -> None:
    """入站客户端与出站连接器**类型隔离**（禁止混用）。"""
    assert DIRECTION_INBOUND_CLIENT != DIRECTION_OUTBOUND_CONNECTOR
    registry = ConnectorRegistry()
    with pytest.raises(ValueError):
        registry.register(
            ApprovedReadOnlyConnector(
                connectorId="bad",
                appId="app-procurement",
                toolName="t",
                target="srm",
                version="1",
                credentialRef="ref",
                readOnly=False,
            )
        )


# ---------------------------------------------------------------------------
# 支撑：开关切换 + MCP 调用
# ---------------------------------------------------------------------------


class _domainPortOn:
    """在测试体内临时打开 ``ENABLE_OPEN_API_DOMAIN_PORT``（默认关 ⇒ 未装配）。"""

    def __init__(self) -> None:
        self._previous: str | None = None

    def __enter__(self) -> _domainPortOn:
        self._previous = os.environ.get("ENABLE_OPEN_API_DOMAIN_PORT")
        os.environ["ENABLE_OPEN_API_DOMAIN_PORT"] = "true"
        getSettings.cache_clear()
        return self

    def __exit__(self, *excInfo: Any) -> None:
        if self._previous is None:
            os.environ.pop("ENABLE_OPEN_API_DOMAIN_PORT", None)
        else:
            os.environ["ENABLE_OPEN_API_DOMAIN_PORT"] = self._previous
        getSettings.cache_clear()


async def _mcpAppQuery(
    *,
    token: str,
    appId: str,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """MCP 端 ``app_query``（真实 HTTP JSON-RPC + Bearer）。"""
    import json

    async with mcpHttpClient() as mcpHttp:
        _, sessionId = await initializeSession(mcpHttp, authHeader=f"Bearer {token}")
        called = await rpc(
            mcpHttp,
            "tools/call",
            rpcId=3,
            params={
                "name": "app_query",
                "arguments": {
                    "app_id": appId,
                    "question": "哪些订单逾期？",
                    "filters": filters or {},
                },
            },
            authHeader=f"Bearer {token}",
            sessionId=sessionId,
        )
    result = parseRpc(called)["result"]
    if result.get("isError") is True:
        raise AssertionError(f"MCP app_query 被拒: {result['content'][0]['text']}")
    return json.loads(result["content"][0]["text"])


async def test_int05_delegationResolver_intersectionIsServerSide(
    dbSession: AsyncSession, world
) -> None:
    """交集在**服务端**解析：调用方自报的角色/组织**不生效**。

    传一个自称 ``admin``、自称组织 B 的 ``CurrentUser`` ⇒ 解析器仍以 DB 权威
    身份（采购角色 / 组织 A）计算交集 ⇒ 有效角色与受托组织**不含**自报值。
    """
    procUser = world["users"]["p108-proc"]
    forged = CurrentUser(
        userId=procUser.username,
        dbUserId=procUser.id,
        roles=("admin",),
        departments=("B",),
        tokenExp=int((datetime.now(UTC) + timedelta(hours=1)).timestamp()),
    )
    principal = await AiApplicationDelegationResolver().resolve(
        dbSession,
        user=forged,
        appId=PROC_APP,
        requiredScope=SCOPE_OPEN_QUERY,
    )
    assert principal.effective_roles == (ROLE_PROC,)
    assert principal.allowed_organizations == frozenset({"A"})
    assert principal.user_id == procUser.username
    assert principal.client_id == PROC_APP
