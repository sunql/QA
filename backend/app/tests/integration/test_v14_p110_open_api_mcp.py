"""P1-10 集成测试：开放 API / MCP 只读治理（真实 PostgreSQL + 完整 API 链路）。

覆盖验收项（可独立部分）：
- C01 无凭据 / 过期凭据访问 REST 与 /mcp/ → 按既有协议拒绝且无领域执行；
- C04（部分）采购/未知应用与跨应用 runId 交换 → 统一拒绝不泄露存在性；
- C05 外部 tools/list 无两个 Wiki 写工具，直接点名调用拒绝且写入数为零；
- T01 映射表对账真实路由 / OpenAPI / 工具注册；
- T02 统一错误信封（422/403/404/504/500 分类，无堆栈/密钥）；
- T04 只读 REST 适配器（两应用共用、参数上限、拒绝零业务执行、证据重鉴权）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import open_api as openApiModule
from app.config import getSettings
from app.domain.models import AuditOutbox
from app.domain.open_api_schemas import (
    OpenCitation,
    OpenEvidenceItem,
    OpenFact,
)
from app.domain.wiki_models import (
    KnowledgeCommunity,
    KnowledgeCommunityMember,
    WikiPage,
)
from app.services.open_api_adapter import (
    SCOPE_OPEN_EVIDENCE,
    SCOPE_OPEN_QUERY,
    OpenApiPrincipal,
    OpenDomainEvidenceResult,
    OpenDomainQueryResult,
)
from app.services.open_api_delegation import AiApplicationDelegationResolver
from app.services.open_api_errors import ErrorCategory, OpenApiException
from app.services.open_api_registry import (
    EXTERNAL_MCP_ALLOWED_TOOLS,
    WIKI_WRITE_TOOLS,
)
from app.tests.integration._v14_p110_support import (
    initializeSession,
    makeExpiredToken,
    mcpHttpClient,
    parseRpc,
    revokeAllSessions,
    rpc,
    seedUserWithSession,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _ensureJwtSecret(monkeypatch: pytest.MonkeyPatch):
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
        getSettings.cache_clear()
    yield
    getSettings.cache_clear()


# ---------------------------------------------------------------------------
# 隔离测试替身（只用于适配器契约；生产默认 resolver/port 均 fail-closed）
# ---------------------------------------------------------------------------


class _FakeResolver:
    def __init__(self, principalFor) -> None:
        self._principalFor = principalFor
        self.calls: list[dict[str, Any]] = []

    async def resolve(self, session, *, user, appId, requiredScope):
        self.calls.append(
            {
                "user": user.userId,
                "appId": appId,
                "requiredScope": requiredScope,
            }
        )
        return self._principalFor(appId, user, requiredScope)


class _RecordingPort:
    def __init__(self, *, delay: float = 0.0, error: BaseException | None = None):
        self.queryCalls: list[dict[str, Any]] = []
        self.evidenceCalls: list[dict[str, Any]] = []
        self._delay = delay
        self._error = error
        self.evidenceRunIdOverride: str | None = None

    async def executeQuery(self, principal, **kwargs):
        self.queryCalls.append({"principal": principal, **kwargs})
        if self._delay:
            import asyncio

            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        fact = OpenFact(
            organization="A",
            row_key="PO01-10",
            metric="overdue_open_qty",
            value=30,
            unit="件",
            citations=[OpenCitation(document_id="DOC-1", version_id="v1", locator="p1")],
        )
        return OpenDomainQueryResult(
            answer="A 组织逾期 1 行共 30 件",
            facts=(fact,),
            execution_id="exec-1",
            run_id="run-1",
        )

    async def loadEvidence(self, principal, **kwargs):
        self.evidenceCalls.append({"principal": principal, **kwargs})
        if self._delay:
            import asyncio

            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return OpenDomainEvidenceResult(
            run_id=self.evidenceRunIdOverride or kwargs["runId"],
            execution_id=kwargs.get("executionId") or "exec-1",
            items=(
                OpenEvidenceItem(
                    evidence_id="ev-1",
                    document_id="DOC-1",
                    version_id="v1",
                    locator="p1",
                    source_type="document",
                ),
            ),
            total=1,
        )


def _principal(
    *,
    userId: str,
    appId: str,
    appVersion: str = "v1.0.0",
    scopes: frozenset[str] = frozenset({SCOPE_OPEN_QUERY, SCOPE_OPEN_EVIDENCE}),
    allowedOrganizations: frozenset[str] | None = frozenset({"A"}),
    revoked: bool = False,
    expiresAt: datetime | None = None,
) -> OpenApiPrincipal:
    return OpenApiPrincipal(
        client_id=f"client-{appId}",
        user_id=userId,
        app_id=appId,
        app_version=appVersion,
        expires_at=expiresAt or (datetime.now(UTC) + timedelta(hours=1)),
        scopes=scopes,
        allowed_organizations=allowedOrganizations,
        revoked=revoked,
    )


def _appOf(client: AsyncClient):
    return client._transport.app


def _assertFailureEnvelope(body: dict, category: ErrorCategory) -> None:
    assert body["success"] is False
    assert body["details"]["category"] == category.value


# ---------------------------------------------------------------------------
# C01 无凭据 / 过期凭据：REST 与 /mcp/ 按既有协议拒绝，无领域执行
# ---------------------------------------------------------------------------


async def test_c01_restAndMcp_rejectMissingAndExpiredCredentials_noDomainExecution(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    port = _RecordingPort()
    _appOf(client).dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        # REST：无凭据（含仅 X-User 头也不能替代真实凭据）
        noCred = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "哪些订单逾期？"},
        )
        assert noCred.status_code == 403, noCred.text
        _assertFailureEnvelope(noCred.json(), ErrorCategory.SCOPE_INSUFFICIENT)

        onlyStubHeaders = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "哪些订单逾期？"},
            headers={"X-User-Id": "admin", "X-User-Roles": "admin"},
        )
        assert onlyStubHeaders.status_code == 403, onlyStubHeaders.text

        # REST：过期凭据 → 401 AUTH_EXPIRED（既有认证协议）
        user, _token = await seedUserWithSession(dbSession, username="p110_expired")
        expiredToken = makeExpiredToken(userId=user.id, username=user.username)
        expired = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "哪些订单逾期？"},
            headers={"Authorization": f"Bearer {expiredToken}"},
        )
        assert expired.status_code == 401, expired.text
        assert expired.json()["detail"]["code"] == "AUTH_EXPIRED"

        noCredEvidence = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence"
        )
        assert noCredEvidence.status_code == 403
        assert port.queryCalls == []
        assert port.evidenceCalls == []
    finally:
        _appOf(client).dependency_overrides.pop(
            openApiModule.getOpenApiDomainPort, None
        )

    # /mcp/：无凭据 → 403；过期凭据 → 401；均不下发 session
    async with mcpHttpClient() as mcpHttp:
        anonResponse, anonSession = await initializeSession(mcpHttp, authHeader="")
        expiredResponse, expiredSession = await initializeSession(
            mcpHttp, authHeader=f"Bearer {expiredToken}"
        )
    assert anonResponse.status_code == 403
    assert anonSession is None
    assert expiredResponse.status_code == 401
    assert expiredResponse.json()["detail"]["code"] == "AUTH_EXPIRED"
    assert expiredSession is None


# ---------------------------------------------------------------------------
# C05 外部 MCP 只读：外部清单无两个写工具，直接点名拒绝且写入数为零
# ---------------------------------------------------------------------------


async def test_c05_externalToolsList_excludesWikiWriteTools_andDirectCallDenied(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_mcp_alice")
    authHeader = f"Bearer {token}"

    page = WikiPage(
        page_id="PAGE-P110-C05",
        title="P110 C05 Page",
        dimension="POLICY",
        status="DRAFT",
        version="v1.0",
        content="write guard test",
    )
    community = KnowledgeCommunity(
        community_key="C-P110-C05",
        name="P110 C05 Community",
        topic="原主题",
        page_count=1,
        cohesion_score=0.5,
        top_pages=["PAGE-P110-C05"],
    )
    dbSession.add(page)
    dbSession.add(community)
    await dbSession.flush()
    dbSession.add(
        KnowledgeCommunityMember(community_id=community.id, page_id=page.page_id)
    )
    await dbSession.commit()

    async with mcpHttpClient() as mcpHttp:
        initResponse, sessionId = await initializeSession(
            mcpHttp, authHeader=authHeader
        )
        assert initResponse.status_code == 200, initResponse.text[:300]
        assert sessionId
        await rpc(
            mcpHttp,
            "notifications/initialized",
            authHeader=authHeader,
            sessionId=sessionId,
        )
        toolsList = await rpc(
            mcpHttp, "tools/list", rpcId=2, authHeader=authHeader, sessionId=sessionId
        )
        assert toolsList.status_code == 200, toolsList.text[:300]
        toolNames = {t["name"] for t in parseRpc(toolsList)["result"]["tools"]}
        assert WIKI_WRITE_TOOLS.isdisjoint(toolNames)
        assert toolNames == EXTERNAL_MCP_ALLOWED_TOOLS

        # 直接点名两个写工具：工具业务拒绝（isError=true），不是协议/握手错误
        for toolName, args in (
            (
                "wiki_update_dimension",
                {"page_id": "PAGE-P110-C05", "dimension": "RULE"},
            ),
            (
                "wiki_update_community_topic",
                {"community_key": "C-P110-C05", "topic": "越权写入"},
            ),
        ):
            call = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=3,
                params={"name": toolName, "arguments": args},
                authHeader=authHeader,
                sessionId=sessionId,
            )
            assert call.status_code == 200, call.text[:300]
            result = parseRpc(call)["result"]
            assert result.get("isError") is True, result
            text = result["content"][0]["text"]
            assert "SCOPE_INSUFFICIENT" in text

    # 写入数为零：真实 PG 行未被改动
    dbSession.expire_all()
    pageRow = (
        await dbSession.execute(select(WikiPage).where(WikiPage.page_id == "PAGE-P110-C05"))
    ).scalar_one()
    communityRow = (
        await dbSession.execute(
            select(KnowledgeCommunity).where(
                KnowledgeCommunity.community_key == "C-P110-C05"
            )
        )
    ).scalar_one()
    assert pageRow.dimension == "POLICY"
    assert communityRow.topic == "原主题"


async def test_c05_externalTool_list_allowsReadOnly_andPerRequestIdentity(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _alice, aliceToken = await seedUserWithSession(dbSession, username="p110_id_alice")
    _bob, bobToken = await seedUserWithSession(dbSession, username="p110_id_bob")
    # 外部请求不得回退 stdio 环境身份
    monkeypatch.setattr("app.services.mcp_server._DEFAULT_USER_ID", "stdio_env_identity")

    async with mcpHttpClient() as mcpHttp:
        initResponse, sessionId = await initializeSession(
            mcpHttp, authHeader=f"Bearer {aliceToken}"
        )
        assert initResponse.status_code == 200 and sessionId
        await rpc(
            mcpHttp,
            "notifications/initialized",
            authHeader=f"Bearer {aliceToken}",
            sessionId=sessionId,
        )
        # 同一会话换人：身份必须按本次请求认证，不得沿用会话创建者 ContextVar
        callBob = await rpc(
            mcpHttp,
            "tools/call",
            rpcId=2,
            params={"name": "wiki_status", "arguments": {}},
            authHeader=f"Bearer {bobToken}",
            sessionId=sessionId,
        )
        assert callBob.status_code == 200, callBob.text[:300]
        result = parseRpc(callBob)["result"]
        assert not result.get("isError"), result
        payload = __import__("json").loads(result["content"][0]["text"])
        assert payload["userId"] == "p110_id_bob"

        # 撤销会话后，同一 MCP 会话的下一请求被拒（401）
        await revokeAllSessions(dbSession, userId=_alice.id)
        callAliceAfterRevoke = await rpc(
            mcpHttp,
            "tools/call",
            rpcId=3,
            params={"name": "wiki_status", "arguments": {}},
            authHeader=f"Bearer {aliceToken}",
            sessionId=sessionId,
        )
    assert callAliceAfterRevoke.status_code == 401, callAliceAfterRevoke.text[:300]


# ---------------------------------------------------------------------------
# T01 映射表对账真实路由 / OpenAPI / 工具注册
# ---------------------------------------------------------------------------


async def test_t01_inventory_matchesRealAppRoutesAndToolRegistry(
    client: AsyncClient,
) -> None:
    from scripts.v14_p110_open_api_inventory import buildInventory

    realApp = _appOf(client)
    from app.services.mcp_server import mcp

    tools = await mcp.list_tools()
    inventory = buildInventory(
        realApp, registeredToolNames=sorted(t.name for t in tools)
    )
    assert inventory["violations"] == [], inventory["violations"]
    # INT-05：Wiki MCP 面 10 个 + 开放面 AI 应用 2 个（app_query / app_evidence）
    assert inventory["meta"]["mcpToolsRegistered"] == 12
    openRows = [
        row
        for row in inventory["rows"]
        if row["path"].startswith("/api/v1/open/")
        and row["exposure"] != "UNREGISTERED"
    ]
    assert {(r["method"], r["path"]) for r in openRows} == {
        ("POST", "/api/v1/open/apps/{appId}/query"),
        ("GET", "/api/v1/open/apps/{appId}/runs/{runId}/evidence"),
    }
    # 既有内部 REST 面全部标为不对外开放
    internal = [
        row
        for row in inventory["rows"]
        if row["protocol"] == "http"
        and not row["path"].startswith("/api/v1/open/")
    ]
    assert internal
    assert all(row["external_allowed"] == "false" for row in internal)


# ---------------------------------------------------------------------------
# T04 REST 只读适配器（默认 fail-closed + 注入隔离替身契约）
# ---------------------------------------------------------------------------


async def test_t04_defaultFailClosed_neverFallsBackToAdminOrServiceAccount(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_default")
    port = _RecordingPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        resp = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "哪些订单逾期？"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403, resp.text
        body = resp.json()
        _assertFailureEnvelope(body, ErrorCategory.SCOPE_INSUFFICIENT)
        assert body["details"]["code"] == "CLIENT_NOT_AUTHORIZED"

        evidence = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert evidence.status_code == 403
        assert port.queryCalls == []
        assert port.evidenceCalls == []

        # 委托决策审计：两次拒绝都留痕，且**可区分用户与客户端**
        auditRows = (
            await dbSession.execute(
                select(AuditOutbox)
                .where(AuditOutbox.event_type == "open_api_delegation_created")
                .order_by(AuditOutbox.id)
            )
        ).scalars().all()
        assert len(auditRows) == 2, [row.payload for row in auditRows]
        assert all(row.payload["decision"] == "DENY" for row in auditRows)
        assert auditRows[-1].payload["clientId"] == "app-procurement"
        assert auditRows[-1].payload["userId"] == "p110_default"
        assert auditRows[-1].actor == "p110_default"
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


async def test_t04_defaultResolver_wiredToAiApplicationRegistry(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """默认委托解析器已接到 **P1-08 应用清单**（不再是未配置占位）。

    接线前：``UnconfiguredDelegationResolver`` 一律 403 ``CLIENT_NOT_AUTHORIZED``；
    接线后：真实解析器，但 **AI 应用开关默认关 ⇒ 对外行为逐字不变**
    （仍 403 ``CLIENT_NOT_AUTHORIZED``，内部审计原因码区分「未启用」）。
    """
    resolver = openApiModule.getOpenApiDelegationResolver()
    assert isinstance(resolver, AiApplicationDelegationResolver)

    from app.dependencies import CurrentUser

    user = CurrentUser(userId="p110_wiring", dbUserId=1, jti="jti-wiring")
    with pytest.raises(OpenApiException) as excinfo:
        await resolver.resolve(
            dbSession,
            user=user,
            appId="app-procurement",
            requiredScope=SCOPE_OPEN_QUERY,
        )
    failure = excinfo.value.failure
    assert failure.code == "CLIENT_NOT_AUTHORIZED"
    assert failure.httpStatus == 403
    assert failure.reasonCode == "DELEGATION_NOT_ENABLED"


async def test_t04_sharedAdapter_twoApps_successContract(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_ok")
    port = _RecordingPort()

    def principalFor(appId, user, requiredScope):
        return _principal(
            userId=user.userId,
            appId=appId,
            appVersion="v2.1.0" if appId == "app-procurement" else "v9.9.9",
            allowedOrganizations=frozenset({"A"})
            if appId == "app-procurement"
            else frozenset({"B"}),
        )

    resolver = _FakeResolver(principalFor)
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    app.dependency_overrides[openApiModule.getOpenApiDelegationResolver] = lambda: resolver
    try:
        respA = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={
                "question": "哪些订单逾期？",
                "filters": {"organizationCodes": ["A"]},
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert respA.status_code == 200, respA.text
        bodyA = respA.json()
        assert bodyA["appVersion"] == "v2.1.0"
        assert bodyA["executionId"] == "exec-1"
        assert bodyA["runId"] == "run-1"
        assert bodyA["requestId"]
        assert bodyA["facts"][0]["rowKey"] == "PO01-10"
        assert bodyA["facts"][0]["citations"][0]["versionId"] == "v1"
        assert port.queryCalls[0]["principal"].user_id == "p110_ok"

        respB = await client.post(
            "/api/v1/open/apps/app-production-plan/query",
            json={
                "question": "计划达成率？",
                "filters": {"organizationCodes": ["B"]},
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert respB.status_code == 200, respB.text
        assert respB.json()["appVersion"] == "v9.9.9"
        assert port.queryCalls[1]["principal"].app_id == "app-production-plan"

        evidence = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert evidence.status_code == 200, evidence.text
        evBody = evidence.json()
        assert evBody["runId"] == "run-1"
        assert evBody["appVersion"] == "v2.1.0"
        assert evBody["items"][0]["versionId"] == "v1"
        assert port.evidenceCalls[0]["runId"] == "run-1"
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)
        app.dependency_overrides.pop(openApiModule.getOpenApiDelegationResolver, None)


async def test_t04_invalidParamsAndScopeExpansion_rejectedBeforeDomainExecution(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_invalid")
    port = _RecordingPort()
    resolver = _FakeResolver(
        lambda appId, user, requiredScope: _principal(
            userId=user.userId, appId=appId, allowedOrganizations=frozenset({"A"})
        )
    )
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    app.dependency_overrides[openApiModule.getOpenApiDelegationResolver] = lambda: resolver
    headers = {"Authorization": f"Bearer {token}"}
    try:
        badBodies = [
            {"question": "x" * 2001},
            {"question": "ok", "userId": "someone-else"},
            {"question": "ok", "roles": ["admin"]},
            {"question": "ok", "sql": "SELECT * FROM secret_table"},
            {"question": "ok", "toolUrl": "http://evil"},
            {"question": "ok", "appVersion": "v9"},
            {"question": "ok", "filters": {"unsupportedKey": ["x"]}},
            {"question": "ok", "filters": {"organizationCodes": ["B"]}},
            {"question": "ok", "timeoutMs": 99},
        ]
        for body in badBodies:
            resp = await client.post(
                "/api/v1/open/apps/app-procurement/query",
                json=body,
                headers=headers,
            )
            if body == {"question": "ok", "filters": {"organizationCodes": ["B"]}}:
                assert resp.status_code == 403, resp.text
                _assertFailureEnvelope(resp.json(), ErrorCategory.SCOPE_INSUFFICIENT)
            else:
                assert resp.status_code == 422, (body, resp.status_code, resp.text)
                _assertFailureEnvelope(resp.json(), ErrorCategory.INVALID_ARGUMENT)
                assert "SELECT * FROM secret_table" not in resp.text
                assert "someone-else" not in resp.text
        badEvidence = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence?limit=101",
            headers=headers,
        )
        assert badEvidence.status_code == 422
        _assertFailureEnvelope(badEvidence.json(), ErrorCategory.INVALID_ARGUMENT)
        assert port.queryCalls == []
        assert port.evidenceCalls == []
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)
        app.dependency_overrides.pop(openApiModule.getOpenApiDelegationResolver, None)


async def test_t04_crossAppRunIdAndRevokedEvidence_rejected(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_cross")
    state = {"revoked": False}
    port = _RecordingPort()

    def principalFor(appId, user, requiredScope):
        return _principal(
            userId=user.userId,
            appId="app-procurement",  # 固定为采购应用主体
            revoked=state["revoked"],
        )

    resolver = _FakeResolver(principalFor)
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    app.dependency_overrides[openApiModule.getOpenApiDelegationResolver] = lambda: resolver
    headers = {"Authorization": f"Bearer {token}"}
    try:
        # 采购主体访问生产应用 → 404 不泄露存在性，且不调用领域端口
        wrongApp = await client.get(
            "/api/v1/open/apps/app-production-plan/runs/run-1/evidence",
            headers=headers,
        )
        assert wrongApp.status_code == 404
        _assertFailureEnvelope(wrongApp.json(), ErrorCategory.RESOURCE_NOT_VISIBLE)
        assert port.evidenceCalls == []

        # 正常证据请求 → 200；随后主体撤销 → 同一 runId 证据查询被拒（重鉴权）
        first = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence",
            headers=headers,
        )
        assert first.status_code == 200, first.text
        assert len(port.evidenceCalls) == 1
        state["revoked"] = True
        second = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence",
            headers=headers,
        )
        assert second.status_code == 401, second.text
        assert len(port.evidenceCalls) == 1

        state["revoked"] = False
        # 跨应用 runId（端口返回别的 run）→ 404
        port.evidenceRunIdOverride = "run-of-production-app"
        swapped = await client.get(
            "/api/v1/open/apps/app-procurement/runs/run-1/evidence",
            headers=headers,
        )
        assert swapped.status_code == 404
        assert swapped.json()["details"]["category"] == ErrorCategory.RESOURCE_NOT_VISIBLE.value
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)
        app.dependency_overrides.pop(openApiModule.getOpenApiDelegationResolver, None)


async def test_t04_timeoutAndDependencyErrorClassification_noLeak(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    _user, token = await seedUserWithSession(dbSession, username="p110_timeout")
    resolver = _FakeResolver(
        lambda appId, user, requiredScope: _principal(
            userId=user.userId, appId=appId
        )
    )
    app = _appOf(client)
    headers = {"Authorization": f"Bearer {token}"}
    app.dependency_overrides[openApiModule.getOpenApiDelegationResolver] = lambda: resolver
    try:
        slowPort = _RecordingPort(delay=1.0)
        app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: slowPort
        timeoutResp = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "q", "timeoutMs": 150},
            headers=headers,
        )
        assert timeoutResp.status_code == 504, timeoutResp.text
        _assertFailureEnvelope(timeoutResp.json(), ErrorCategory.TIMEOUT)
        assert len(slowPort.queryCalls) == 1

        errPort = _RecordingPort(
            error=RuntimeError("Traceback ... sk-p110-secret at /srv/backend/x.py")
        )
        app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: errPort
        errResp = await client.post(
            "/api/v1/open/apps/app-procurement/query",
            json={"question": "q"},
            headers=headers,
        )
        assert errResp.status_code == 500, errResp.text
        _assertFailureEnvelope(errResp.json(), ErrorCategory.DEPENDENCY_UNAVAILABLE)
        assert "sk-p110-secret" not in errResp.text
        assert "Traceback" not in errResp.text
        assert "/srv/backend/x.py" not in errResp.text
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)
        app.dependency_overrides.pop(openApiModule.getOpenApiDelegationResolver, None)
