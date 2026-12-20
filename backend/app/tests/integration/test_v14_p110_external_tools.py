"""P1-10 · T06 集成测试：外部只读连接器治理与审计追踪（真实 PostgreSQL）。

覆盖（可独立部分）：
- 未登记目标 / 错版本 / 跨应用调用 / 跨应用凭据 → 零调用拒绝；
- 禁用连接器使缓存失效，旧缓存无法绕过禁用；撤销事件可查；
- 请求、拒绝、超时、错误与撤销均落 ``audit_outbox``（真实 PG），含授权决定、
  耗时、版本、关联标识；报告与审计无明文令牌；
- 隔离测试连接器（计数桩，无网络、无真实外部副作用）。
"""

from __future__ import annotations

import asyncio
import json

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import AuditOutbox
from app.services.external_tool_governance import (
    DIRECTION_INBOUND_CLIENT,
    DIRECTION_OUTBOUND_CONNECTOR,
    ApprovedReadOnlyConnector,
    ConnectorRegistry,
    ExternalToolGovernanceService,
    InboundClientRef,
    IsolatedCredentialVault,
    renderAuditReport,
)

pytestmark = pytest.mark.asyncio

_SECRET = "sk-p110-connector-secret-token"
_APP_A = "app-procurement"
_APP_B = "app-production-plan"


def _inbound(appId: str = _APP_A, clientId: str = "client-a") -> InboundClientRef:
    return InboundClientRef(clientId=clientId, appId=appId, userId="alice")


def _connector(**overrides) -> ApprovedReadOnlyConnector:
    base = dict(
        connectorId="conn-srm-1",
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        credentialRef="secret:app-a-srm",
        readOnly=True,
    )
    base.update(overrides)
    return ApprovedReadOnlyConnector(**base)


async def _outboxRows(session: AsyncSession) -> list[AuditOutbox]:
    rows = (
        await session.execute(select(AuditOutbox).order_by(AuditOutbox.id))
    ).scalars().all()
    return list(rows)


async def test_t06_invokeSuccess_andUnregisteredTarget_zeroCalls_andAudit(
    dbSession: AsyncSession,
) -> None:
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector())
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    service = ExternalToolGovernanceService(registry, vault)
    seenSecrets: list[str] = []
    calls: list[str] = []

    async def okCall(secret: str):
        calls.append("hit")
        seenSecrets.append(secret)
        return {"rows": 2}

    outcome = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-ok-1",
        call=okCall,
    )
    assert outcome.allowed is True
    assert outcome.outcome == "ok"
    assert outcome.data == {"rows": 2}
    assert outcome.connectorId == "conn-srm-1"
    assert outcome.version == "1"
    assert outcome.correlationId == "corr-ok-1"
    assert outcome.latencyMs >= 0
    assert seenSecrets == [_SECRET]  # 仅服务端按引用解析后传给连接器
    assert calls == ["hit"]

    # 未登记目标：拒绝且零调用
    denied = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="purchase_order_write",
        target="erp-api",
        version="1",
        correlationId="corr-deny-1",
        call=okCall,
    )
    assert denied.allowed is False
    assert denied.outcome == "denied"
    assert denied.reason == "UNREGISTERED_TARGET"
    assert denied.category == "SCOPE_INSUFFICIENT"
    assert calls == ["hit"]  # 未增加

    await dbSession.commit()
    rows = await _outboxRows(dbSession)
    eventTypes = [row.event_type for row in rows]
    assert eventTypes == [
        "external_tool_invocation_created",
        "external_tool_denial_created",
    ]
    payloads = [row.payload for row in rows]
    okPayload = payloads[0]
    assert okPayload["decision"] == "allowed"
    assert okPayload["outcome"] == "ok"
    assert okPayload["version"] == "1"
    assert okPayload["correlationId"] == "corr-ok-1"
    assert okPayload["latencyMs"] >= 0
    assert okPayload["actorKind"] == "inbound_client"
    assert okPayload["inboundClientId"] == "client-a"
    assert okPayload["connectorDirection"] == DIRECTION_OUTBOUND_CONNECTOR
    assert "credentialRefHash" in okPayload
    denyPayload = payloads[1]
    assert denyPayload["decision"] == "denied"
    assert denyPayload["reason"] == "UNREGISTERED_TARGET"
    assert denyPayload["correlationId"] == "corr-deny-1"

    # 审计与报告无明文令牌
    serialized = json.dumps(payloads, ensure_ascii=False)
    assert _SECRET not in serialized
    report = renderAuditReport(payloads)
    reportDump = json.dumps(report, ensure_ascii=False)
    assert _SECRET not in reportDump
    assert "secret:app-a-srm" not in reportDump


async def test_t06_versionLock_crossAppCaller_andCrossAppCredential_zeroCalls(
    dbSession: AsyncSession,
) -> None:
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector(version="1"))
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    service = ExternalToolGovernanceService(registry, vault)
    calls: list[str] = []

    async def call(secret: str):
        calls.append(secret)
        return {"ok": True}

    # 版本不匹配（工具版本锁定）
    wrongVersion = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="2",
        correlationId="corr-ver",
        call=call,
    )
    assert wrongVersion.allowed is False
    assert wrongVersion.reason == "TOOL_VERSION_NOT_APPROVED"

    # 跨应用调用方（appB 调 appA 的目标）
    crossCaller = await service.invoke(
        dbSession,
        inboundClient=_inbound(appId=_APP_B, clientId="client-b"),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-cross-caller",
        call=call,
    )
    assert crossCaller.allowed is False
    assert crossCaller.reason == "CROSS_APP_CALLER"
    assert crossCaller.category == "RESOURCE_NOT_VISIBLE"

    # 跨应用凭据：appB 登记引用 appA 的凭据引用，按应用隔离解析不到
    registry.register(
        _connector(
            connectorId="conn-appb",
            appId=_APP_B,
            credentialRef="secret:app-a-srm",
        )
    )
    crossCred = await service.invoke(
        dbSession,
        inboundClient=_inbound(appId=_APP_B, clientId="client-b"),
        appId=_APP_B,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-cross-cred",
        call=call,
    )
    assert crossCred.allowed is False
    assert crossCred.reason == "CREDENTIAL_UNAVAILABLE"
    assert crossCred.category == "DEPENDENCY_UNAVAILABLE"
    assert calls == []

    await dbSession.commit()
    rows = await _outboxRows(dbSession)
    assert len(rows) == 3
    assert all(row.event_type == "external_tool_denial_created" for row in rows)
    assert _SECRET not in json.dumps([r.payload for r in rows], ensure_ascii=False)


async def test_t06_disableInvalidatesCache_revocationAuditable_oldCacheCannotBypass(
    dbSession: AsyncSession,
) -> None:
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector())
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    service = ExternalToolGovernanceService(registry, vault)
    calls: list[str] = []

    async def call(secret: str):
        calls.append(secret)
        return {"ok": True}

    first = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-before-disable",
        call=call,
    )
    assert first.allowed is True
    assert first.cacheHit is False
    assert registry.isCached(_APP_A, "supplier_lookup", "srm-api", "1") is True

    disabled = await service.disableConnector(
        dbSession,
        connectorId="conn-srm-1",
        actorId="admin",
        correlationId="corr-disable",
    )
    assert disabled is not None and disabled.enabled is False
    assert registry.isCached(_APP_A, "supplier_lookup", "srm-api", "1") is False

    afterDisable = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-after-disable",
        call=call,
    )
    assert afterDisable.allowed is False
    assert afterDisable.reason == "CONNECTOR_DISABLED"
    assert len(calls) == 1  # 禁用后零新增调用（缓存不能绕过禁用）

    await dbSession.commit()
    rows = await _outboxRows(dbSession)
    assert [row.event_type for row in rows] == [
        "external_tool_invocation_created",
        "external_tool_connector_updated",
        "external_tool_denial_created",
    ]
    revokePayload = rows[1].payload
    assert revokePayload["decision"] == "revoked"
    assert revokePayload["enabled"] is False
    assert revokePayload["correlationId"] == "corr-disable"
    assert revokePayload["connectorId"] == "conn-srm-1"
    assert _SECRET not in json.dumps(rows[1].payload, ensure_ascii=False)


async def test_t06_timeoutAndUpstreamError_audited_noFakeFacts(
    dbSession: AsyncSession,
) -> None:
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector(connectorId="conn-slow", toolName="slow_tool", version="1"))
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    service = ExternalToolGovernanceService(registry, vault)
    callCount = {"n": 0}

    async def slowCall(secret: str):
        callCount["n"] += 1
        await asyncio.sleep(0.5)
        return {"rows": 1}

    timeoutOutcome = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="slow_tool",
        target="srm-api",
        version="1",
        correlationId="corr-timeout",
        call=slowCall,
        timeoutSeconds=0.05,
    )
    assert timeoutOutcome.allowed is True
    assert timeoutOutcome.outcome == "timeout"
    assert timeoutOutcome.category == "TIMEOUT"
    assert timeoutOutcome.data is None
    assert callCount["n"] == 1

    async def failingCall(secret: str):
        callCount["n"] += 1
        raise RuntimeError(f"upstream exploded with {_SECRET}")

    errorOutcome = await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="slow_tool",
        target="srm-api",
        version="1",
        correlationId="corr-error",
        call=failingCall,
    )
    assert errorOutcome.allowed is True
    assert errorOutcome.outcome == "error"
    assert errorOutcome.category == "DEPENDENCY_UNAVAILABLE"
    assert errorOutcome.data is None
    assert callCount["n"] == 2

    await dbSession.commit()
    rows = await _outboxRows(dbSession)
    assert [row.event_type for row in rows] == [
        "external_tool_timeout_created",
        "external_tool_error_created",
    ]
    assert rows[0].payload["category"] == "TIMEOUT"
    assert rows[0].payload["correlationId"] == "corr-timeout"
    assert rows[0].payload["latencyMs"] >= 0
    assert rows[1].payload["category"] == "DEPENDENCY_UNAVAILABLE"
    assert _SECRET not in json.dumps([r.payload for r in rows], ensure_ascii=False)


async def test_t06_directionTypeSeparation_failsFast(
    dbSession: AsyncSession,
) -> None:
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    service = ExternalToolGovernanceService(registry, vault)

    with pytest.raises(TypeError):
        registry.register(_inbound())  # type: ignore[arg-type]

    # 把出站连接器当入站客户端传给 invoke → 显式类型错误
    async def call(secret: str):
        return {}

    with pytest.raises(TypeError):
        await service.invoke(
            dbSession,
            inboundClient=_connector(),  # type: ignore[arg-type]
            appId=_APP_A,
            toolName="supplier_lookup",
            target="srm-api",
            version="1",
            correlationId="corr-type",
            call=call,
        )


async def test_c12_disableAppA_keepsAppBUnrelated_andCredentialRevokeNotRestored(
    dbSession: AsyncSession,
) -> None:
    """C12（连接器侧独立部分）：停甲后乙无关能力正常；撤销凭据不复活。"""
    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector())
    registry.register(
        _connector(
            connectorId="conn-appb",
            appId=_APP_B,
            toolName="plan_lookup",
            credentialRef="secret:app-b-plan",
        )
    )
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    vault.store(_APP_B, "secret:app-b-plan", "sk-p110-appb-secret")
    service = ExternalToolGovernanceService(registry, vault)

    async def call(secret: str):
        return {"ok": True}

    assert (
        await service.invoke(
            dbSession,
            inboundClient=_inbound(),
            appId=_APP_A,
            toolName="supplier_lookup",
            target="srm-api",
            version="1",
            correlationId="corr-c12-a",
            call=call,
        )
    ).outcome == "ok"
    await service.disableConnector(
        dbSession,
        connectorId="conn-srm-1",
        actorId="admin",
        correlationId="corr-c12-disable",
    )
    # 乙的无关能力不受影响
    outcomeB = await service.invoke(
        dbSession,
        inboundClient=_inbound(appId=_APP_B, clientId="client-b"),
        appId=_APP_B,
        toolName="plan_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-c12-b",
        call=call,
    )
    assert outcomeB.outcome == "ok"

    # 撤销凭据后即使重新调用也不复活（新请求解析不到凭据）
    vault.revoke(_APP_B, "secret:app-b-plan")
    revoked = await service.invoke(
        dbSession,
        inboundClient=_inbound(appId=_APP_B, clientId="client-b"),
        appId=_APP_B,
        toolName="plan_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-c12-revoked",
        call=call,
    )
    assert revoked.outcome == "denied"
    assert revoked.reason == "CREDENTIAL_UNAVAILABLE"
    await dbSession.commit()


async def test_t06_delegationClientAndConnectorClient_stayTypeSeparated(
    dbSession: AsyncSession,
) -> None:
    """委托接线引入的「客户端」与出站连接器治理的「客户端」**类型分离**。

    T06 的治理语义：入站客户端（``inbound_client``）与出站连接器
    （``outbound_connector``）不共用标识命名空间；2026-12-21 委托授权接线又引入
    了「客户端 = 受托应用」这一层 ⇒ 必须钉住三类主体在审计里**互不混淆**
    （否则事后无法回答「这次调用到底是谁发起的」）。
    """
    from app.services.open_api_delegation import auditDelegationDecision

    registry = ConnectorRegistry()
    vault = IsolatedCredentialVault()
    registry.register(_connector())
    vault.store(_APP_A, "secret:app-a-srm", _SECRET)
    service = ExternalToolGovernanceService(registry, vault)

    async def call(secret: str):
        return {"ok": True}

    await service.invoke(
        dbSession,
        inboundClient=_inbound(),
        appId=_APP_A,
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        correlationId="corr-kind-separation",
        call=call,
    )
    await dbSession.commit()

    await auditDelegationDecision(
        decision="ALLOW",
        reasonCode="DELEGATED",
        clientId=_APP_A,
        userId="alice",
        appKey=_APP_A,
        appVersion="1",
        manifestDigest="a" * 64,
        effectiveRoles=("P108_PROC_VIEWER",),
        organizations=("A",),
        requiredScope="open:query",
        requestId="req-kind-separation",
    )

    rows = await _outboxRows(dbSession)
    byEvent = {row.event_type: row.payload for row in rows}
    assert "external_tool_invocation_created" in byEvent, [row.event_type for row in rows]
    assert "open_api_delegation_created" in byEvent, [row.event_type for row in rows]
    # 出站连接器治理：入站客户端方向
    assert byEvent["external_tool_invocation_created"]["actorKind"] == DIRECTION_INBOUND_CLIENT
    assert byEvent["external_tool_invocation_created"]["connectorDirection"] == DIRECTION_OUTBOUND_CONNECTOR
    # 委托授权：最终用户（actor）+ 客户端（受托应用）分列
    assert byEvent["open_api_delegation_created"]["actorKind"] == "final_user"
    assert byEvent["open_api_delegation_created"]["clientKind"] == "ai_application"
    assert byEvent["open_api_delegation_created"]["clientId"] == _APP_A
    assert byEvent["open_api_delegation_created"]["userId"] == "alice"
    # 报告与审计都不得回显明文令牌
    assert _SECRET not in json.dumps(
        [row.payload for row in rows], ensure_ascii=False
    )
