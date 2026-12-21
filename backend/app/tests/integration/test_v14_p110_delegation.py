"""P1-10 委托授权接线集成测试（真实 PostgreSQL + 完整 API 链路 + 真实数据库对象）。

覆盖 P1-10 验收矩阵中此前被「P1-08 未交付」阻塞的**委托相关**项：

- **C02** 有效客户端缺最终用户 / 委托过期 / 委托未启用 ⇒ 拒绝，**零领域执行**；
- **C03** A 用户请求 B / 伪造角色 ⇒ 拒绝（未授权用户零端口调用；自报身份字段 422）；
- **C04** 采购身份访问生产应用 / 交换 runId ⇒ 拒绝且**不泄露存在性**；
- **C08** 撤销授权后按旧句柄查证据 ⇒ 拒绝；
- **C09** 撤销客户端凭据后 **REST 与 MCP 两端均拒**，审计可查；
- **C12** 停客户端甲（受托应用停用）⇒ 甲拒、乙正常；回退受托版本 ⇒ 旧版本不再被解析。

真实对象（真实表 / 真实约束 / 真实行）：
``ai_application`` · ``ai_application_version`` · ``ai_application_grant`` ·
``users`` · ``user_roles`` · ``user_organizations`` · ``user_sessions`` · ``audit_outbox``。

隔离边界：领域端口用**记录型替身**（只记录调用并返回固定事实，零真实业务写入）；
无 sqlite 内存库；Milvus / Neo4j / LLM 均不参与。
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import open_api as openApiModule
from app.config import getSettings
from app.domain.ai_application_models import AiApplicationGrant, AiApplicationVersion
from app.domain.models import AuditOutbox
from app.services.open_api_adapter import OpenApiPrincipal
from app.tests.integration._v14_p110_delegation_support import (
    RecordingOpenApiPort,
    bearerTokenFor,
    seedDelegationWorld,
)
from app.tests.integration._v14_p110_support import (
    initializeSession,
    makeExpiredToken,
    mcpHttpClient,
    revokeAllSessions,
    rpc,
)

pytestmark = pytest.mark.asyncio

PROC_APP = "procurement-readonly"
PROD_APP = "production-plan-attainment"
DELEGATION_EVENT = "open_api_delegation_created"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture()
def delegationEnabled(monkeypatch: pytest.MonkeyPatch):
    """打开 P1-08 开关（委托授权的**启用**闸门；默认关 ⇒ fail-closed）。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


@pytest.fixture()
async def world(dbSession: AsyncSession, delegationEnabled):
    return await seedDelegationWorld(dbSession)


def _appOf(client: AsyncClient):
    return client._transport.app


async def _query(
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


async def _evidence(
    client: AsyncClient,
    *,
    appId: str = PROC_APP,
    token: str | None = None,
    runId: str = "run-1",
):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return await client.get(
        f"/api/v1/open/apps/{appId}/runs/{runId}/evidence",
        headers=headers,
    )


async def _auditRows(dbSession: AsyncSession) -> list[AuditOutbox]:
    rows = (
        await dbSession.execute(
            select(AuditOutbox)
            .where(AuditOutbox.event_type == DELEGATION_EVENT)
            .order_by(AuditOutbox.id)
        )
    ).scalars().all()
    return list(rows)


async def _seedBearerUser(session: AsyncSession, username: str) -> tuple[Any, str]:
    """建一个**真实** DB 用户 + Bearer 凭据（用于「与授权无关」的负例）。"""
    from app.models.rbac import Role, User, UserRole

    user = User(username=username, display_name=username, enabled=True)
    session.add(user)
    await session.flush()
    role = (
        await session.execute(select(Role).where(Role.code == "analyst"))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code="analyst", name="analyst")
        session.add(role)
        await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    token = await bearerTokenFor(session, user)
    return user, token


# ---------------------------------------------------------------------------
# C02：缺最终用户 / 委托过期 / 委托未启用 ⇒ 拒绝，零领域执行
# ---------------------------------------------------------------------------


async def test_c02_missingFinalUserOrDelegationExpired_rejected_noDomainExecution(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        # 缺最终用户：无凭据 ⇒ 既有认证协议拒绝（非真实身份不是委托主体）
        anonymous = await _query(client)
        assert anonymous.status_code == 403, anonymous.text

        # 伪造身份：只有 stub 头（X-User-Id / X-User-Roles）⇒ 仍不是真实身份
        stubOnly = await client.post(
            f"/api/v1/open/apps/{PROC_APP}/query",
            json={"question": "哪些订单逾期？"},
            headers={"X-User-Id": "p108-proc", "X-User-Roles": "P108_PROC_VIEWER"},
        )
        assert stubOnly.status_code == 403, stubOnly.text

        # 委托过期：过期凭据 ⇒ 401（既有认证协议；不进委托解析）
        user = world["users"]["p108-proc"]
        expiredToken = makeExpiredToken(userId=user.id, username=user.username)
        expired = await client.post(
            f"/api/v1/open/apps/{PROC_APP}/query",
            json={"question": "哪些订单逾期？"},
            headers={"Authorization": f"Bearer {expiredToken}"},
        )
        assert expired.status_code == 401, expired.text
        assert expired.json()["detail"]["code"] == "AUTH_EXPIRED"

        assert port.queryCalls == []
        assert port.evidenceCalls == []
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


async def test_c02_delegationNotEnabled_failsClosed_neverFallsBackToServiceAccount(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """委托未启用（AI 应用开关关）⇒ 一律 403，**不**回落管理员 / 服务账号。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    getSettings.cache_clear()
    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        user, token = await _seedBearerUser(dbSession, "p110_deleg_off")
        resp = await _query(client, token=token)
        assert resp.status_code == 403, resp.text
        body = resp.json()
        # 对外码与接线前**逐字一致**（开关关 ⇒ 行为等价旧路径）
        assert body["details"]["code"] == "CLIENT_NOT_AUTHORIZED"
        assert port.queryCalls == []
        # 内部审计用更细的原因码区分「未启用」与「未授权」
        rows = await _auditRows(dbSession)
        denyRows = [row for row in rows if row.payload.get("decision") == "DENY"]
        assert denyRows, [row.payload for row in rows]
        assert denyRows[-1].payload["reasonCode"] == "DELEGATION_NOT_ENABLED"
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


# ---------------------------------------------------------------------------
# C03：授权交集（当前身份 ∩ 应用授权 ∩ 受托范围）
# ---------------------------------------------------------------------------


async def test_c03_delegationAuthorizesByDbIdentity_only(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    users = world["users"]
    procToken = await bearerTokenFor(dbSession, users["p108-proc"])
    prodToken = await bearerTokenFor(dbSession, users["p108-prod"])
    noneToken = await bearerTokenFor(dbSession, users["p108-none"])

    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        # 授权用户 ⇒ 放行；主体由服务端解析（客户端 = 受托应用，用户 = 最终用户）
        ok = await _query(
            client,
            token=procToken,
            body={"question": "哪些订单逾期？", "filters": {"organizationCodes": ["A"]}},
        )
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["appVersion"] == "1"
        assert body["facts"][0]["rowKey"] == "PO01-10"
        principal: OpenApiPrincipal = port.queryCalls[0]["principal"]
        assert principal.client_id == PROC_APP
        assert principal.user_id == "p108-proc"
        assert principal.app_id == PROC_APP
        assert principal.allowed_organizations == frozenset({"A"})

        # 未授权身份 ⇒ 403（角色策略 / 授权行不匹配），**零**领域执行
        denied = await _query(client, token=prodToken)
        assert denied.status_code == 403, denied.text
        assert denied.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
        assert len(port.queryCalls) == 1

        noneUser = await _query(client, token=noneToken)
        assert noneUser.status_code == 403, noneUser.text
        assert len(port.queryCalls) == 1

        # 请求侧筛选只能**收窄**：越过受托范围 ⇒ 403
        widened = await _query(
            client,
            token=procToken,
            body={"question": "哪些订单逾期？", "filters": {"organizationCodes": ["B"]}},
        )
        assert widened.status_code == 403, widened.text
        assert widened.json()["details"]["category"] == "SCOPE_INSUFFICIENT"
        assert len(port.queryCalls) == 1

        # 调用方不得自报用户 / 角色 / 版本 / SQL ⇒ 422
        for badBody in (
            {"question": "q", "userId": "p108-prod"},
            {"question": "q", "roles": ["P108_PROC_VIEWER"]},
            {"question": "q", "appVersion": "9"},
            {"question": "q", "sql": "SELECT * FROM secret_table"},
        ):
            bad = await _query(client, token=procToken, body=badBody)
            assert bad.status_code == 422, (badBody, bad.text)
        assert len(port.queryCalls) == 1
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


async def test_c03_authorizedButDomainPortUnbound_503_notFakeSuccess(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """授权通过但领域端口未绑定 ⇒ 503（**不伪造事实**）。"""
    procToken = await bearerTokenFor(dbSession, world["users"]["p108-proc"])
    resp = await _query(client, token=procToken)
    assert resp.status_code == 503, resp.text
    assert resp.json()["details"]["code"] == "DOMAIN_PORT_UNBOUND"


# ---------------------------------------------------------------------------
# C04：跨应用（采购身份访问生产应用 / 交换 runId）
# ---------------------------------------------------------------------------


async def test_c04_crossAppAccessAndRunIdSwap_rejected_withoutLeak(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    users = world["users"]
    procToken = await bearerTokenFor(dbSession, users["p108-proc"])
    prodToken = await bearerTokenFor(dbSession, users["p108-prod"])

    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        # 采购身份访问生产应用 ⇒ 403（不泄露应用存在性）
        cross = await _query(client, appId=PROD_APP, token=procToken)
        assert cross.status_code == 403, cross.text
        assert cross.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
        assert port.queryCalls == []

        # 生产身份访问生产应用 ⇒ 放行（应用级授权与组织范围各自收窄）
        prodOk = await _query(client, appId=PROD_APP, token=prodToken)
        assert prodOk.status_code == 200, prodOk.text
        assert prodOk.json()["appVersion"] == "1"

        # 交换 runId（端口返回别的应用的运行）⇒ 统一 404，不泄露存在性
        port.evidenceRunIdOverride = "run-of-production-app"
        swapped = await _evidence(client, token=procToken, runId="run-1")
        assert swapped.status_code == 404, swapped.text
        assert swapped.json()["details"]["category"] == "RESOURCE_NOT_VISIBLE"
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


# ---------------------------------------------------------------------------
# C08：撤销授权后按旧句柄查证据 ⇒ 拒绝
# ---------------------------------------------------------------------------


async def test_c08_grantRevoked_sameRunIdEvidence_denied(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    procToken = await bearerTokenFor(dbSession, world["users"]["p108-proc"])
    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        first = await _evidence(client, token=procToken, runId="run-1")
        assert first.status_code == 200, first.text
        assert len(port.evidenceCalls) == 1

        # 撤销该用户对受托应用的授权行 ⇒ 同一旧句柄再次查询被拒（每次重解析主体）
        await dbSession.execute(
            delete(AiApplicationGrant).where(
                AiApplicationGrant.subject_key == "P108_PROC_VIEWER"
            )
        )
        await dbSession.commit()

        second = await _evidence(client, token=procToken, runId="run-1")
        assert second.status_code == 403, second.text
        assert second.json()["details"]["code"] == "APPLICATION_NOT_AUTHORIZED"
        assert len(port.evidenceCalls) == 1
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


# ---------------------------------------------------------------------------
# C09：撤销客户端凭据 ⇒ REST 与 MCP 两端均拒；审计可查
# ---------------------------------------------------------------------------


async def test_c09_clientCredentialRevoked_bothEndsRejected_auditQueryable(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    procToken = await bearerTokenFor(dbSession, world["users"]["p108-proc"])
    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        ok = await _query(client, token=procToken)
        assert ok.status_code == 200, ok.text

        async with mcpHttpClient() as mcpHttp:
            initResponse, sessionId = await initializeSession(
                mcpHttp, authHeader=f"Bearer {procToken}"
            )
            assert initResponse.status_code == 200, initResponse.text[:300]
            assert sessionId
            await rpc(
                mcpHttp,
                "notifications/initialized",
                authHeader=f"Bearer {procToken}",
                sessionId=sessionId,
            )

            # 撤销客户端凭据（会话吊销）⇒ 两端下一次调用均被拒
            await revokeAllSessions(dbSession, userId=world["users"]["p108-proc"].id)

            restAfter = await _query(client, token=procToken)
            assert restAfter.status_code == 401, restAfter.text

            mcpAfter = await rpc(
                mcpHttp,
                "tools/call",
                rpcId=9,
                params={"name": "wiki_status", "arguments": {}},
                authHeader=f"Bearer {procToken}",
                sessionId=sessionId,
            )
            assert mcpAfter.status_code == 401, mcpAfter.text[:300]

        # 审计可查：撤销前有且仅有一条 ALLOW 决策；撤销后不再产生 ALLOW
        rows = await _auditRows(dbSession)
        allowRows = [row for row in rows if row.payload.get("decision") == "ALLOW"]
        assert len(allowRows) == 1, [row.payload for row in rows]
        payload = allowRows[0].payload
        assert allowRows[0].actor == "p108-proc"
        assert payload["clientId"] == PROC_APP
        assert payload["userId"] == "p108-proc"
        assert payload["appKey"] == PROC_APP
        assert payload["appVersion"] == "1"
        assert payload["manifestDigest"]
        assert procToken not in json.dumps(payload, ensure_ascii=False)
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)


# ---------------------------------------------------------------------------
# C12：停客户端甲（受托应用停用）⇒ 甲拒、乙正常；回退受托版本
# ---------------------------------------------------------------------------


async def test_c12_disableClientA_clientBUnaffected_andVersionRollback(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    users = world["users"]
    procToken = await bearerTokenFor(dbSession, users["p108-proc"])
    prodToken = await bearerTokenFor(dbSession, users["p108-prod"])
    port = RecordingOpenApiPort()
    app = _appOf(client)
    app.dependency_overrides[openApiModule.getOpenApiDomainPort] = lambda: port
    try:
        # 发布第 2 版（清单与工具版本不变）⇒ 委托解析命中当前发布版本
        procApp = world["procApp"]
        version1 = (
            await dbSession.execute(
                select(AiApplicationVersion).where(
                    AiApplicationVersion.application_id == procApp.id,
                    AiApplicationVersion.version_no == 1,
                )
            )
        ).scalar_one()
        version2 = AiApplicationVersion(
            application_id=procApp.id,
            version_no=2,
            status="PUBLISHED",
            manifest=version1.manifest,
            manifest_digest=version1.manifest_digest,
            validation_status="VALID",
            validated_digest=version1.manifest_digest,
            published_by="p108-admin",
            revision=1,
        )
        dbSession.add(version2)
        await dbSession.flush()
        procApp.active_version_id = version2.id
        await dbSession.commit()

        atV2 = await _query(client, token=procToken)
        assert atV2.status_code == 200, atV2.text
        assert atV2.json()["appVersion"] == "2"

        # 回退受托版本到第 1 版 ⇒ 旧版本不再被解析（当前发布版本为准）
        procApp.active_version_id = version1.id
        version2.status = "RETIRED"
        await dbSession.commit()

        atV1 = await _query(client, token=procToken)
        assert atV1.status_code == 200, atV1.text
        assert atV1.json()["appVersion"] == "1"

        # 停客户端甲（受托应用停用）⇒ 甲拒绝
        procApp.status = "DISABLED"
        await dbSession.commit()
        disabled = await _query(client, token=procToken)
        assert disabled.status_code == 403, disabled.text
        assert disabled.json()["details"]["code"] == "APP_DISABLED"

        # 乙（另一受托应用）不受影响
        prodOk = await _query(client, appId=PROD_APP, token=prodToken)
        assert prodOk.status_code == 200, prodOk.text

        # 旧凭据不恢复：停用后原凭据仍然被拒（不是临时失效）
        again = await _query(client, token=procToken)
        assert again.status_code == 403, again.text
    finally:
        app.dependency_overrides.pop(openApiModule.getOpenApiDomainPort, None)
