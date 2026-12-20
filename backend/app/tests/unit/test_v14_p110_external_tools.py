"""P1-10 · T06 外部工具治理纯逻辑单元测试（注册表/缓存/凭据隔离/报告脱敏）。"""

from __future__ import annotations

import json

import pytest

from app.services.external_tool_governance import (
    DIRECTION_INBOUND_CLIENT,
    DIRECTION_OUTBOUND_CONNECTOR,
    ApprovedReadOnlyConnector,
    ConnectorRegistry,
    InboundClientRef,
    IsolatedCredentialVault,
    renderAuditReport,
)


def _connector(**overrides) -> ApprovedReadOnlyConnector:
    base = dict(
        connectorId="conn-1",
        appId="app-a",
        toolName="supplier_lookup",
        target="srm-api",
        version="1",
        credentialRef="secret:app-a-srm",
        readOnly=True,
    )
    base.update(overrides)
    return ApprovedReadOnlyConnector(**base)


def test_registry_onlyAcceptsReadOnlyOutboundConnectors() -> None:
    registry = ConnectorRegistry()
    with pytest.raises(TypeError):
        registry.register(InboundClientRef(clientId="c1", appId="app-a", userId="u1"))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        registry.register(_connector(readOnly=False))
    with pytest.raises(ValueError):
        registry.register(_connector(direction=DIRECTION_INBOUND_CLIENT))
    registry.register(_connector())
    record, cacheHit = registry.resolve("app-a", "supplier_lookup", "srm-api", "1")
    assert record is not None and record.connectorId == "conn-1"
    assert cacheHit is False
    record2, cacheHit2 = registry.resolve("app-a", "supplier_lookup", "srm-api", "1")
    assert record2 is not None and cacheHit2 is True


def test_registry_versionLocked_andCrossAppIsolated() -> None:
    registry = ConnectorRegistry()
    registry.register(_connector(version="1"))
    assert registry.resolve("app-a", "supplier_lookup", "srm-api", "2")[0] is None
    assert (
        registry.findOtherVersion("app-a", "supplier_lookup", "srm-api").version == "1"
    )
    # 另一个应用看不到 app-a 的登记
    assert registry.resolve("app-b", "supplier_lookup", "srm-api", "1")[0] is None
    with pytest.raises(ValueError):
        registry.register(_connector(connectorId="conn-dup"))


def test_registry_disable_invalidatesCache_andOldVersionNotRestored() -> None:
    registry = ConnectorRegistry()
    registry.register(_connector())
    assert registry.resolve("app-a", "supplier_lookup", "srm-api", "1")[0] is not None
    assert registry.isCached("app-a", "supplier_lookup", "srm-api", "1") is True

    disabled = registry.disable("conn-1")
    assert disabled is not None and disabled.enabled is False
    assert registry.isCached("app-a", "supplier_lookup", "srm-api", "1") is False
    assert registry.resolve("app-a", "supplier_lookup", "srm-api", "1")[0] is None
    assert registry.listApproved("app-a") == ()


def test_vault_credentialsIsolatedPerApplication_andRevoked() -> None:
    vault = IsolatedCredentialVault()
    vault.store("app-a", "secret:app-a-srm", "token-aaaa")
    assert vault.resolve("app-a", "secret:app-a-srm") == "token-aaaa"
    assert vault.resolve("app-b", "secret:app-a-srm") is None
    vault.revoke("app-a", "secret:app-a-srm")
    assert vault.resolve("app-a", "secret:app-a-srm") is None


def test_renderAuditReport_dropsUnknownFieldsAndNeverContainsPlaintext() -> None:
    payloads = [
        {
            "decision": "allowed",
            "outcome": "ok",
            "appId": "app-a",
            "toolName": "supplier_lookup",
            "target": "srm-api",
            "version": "1",
            "latencyMs": 12,
            "correlationId": "corr-1",
            "credentialRefHash": "abc123",
            "authorization": "Bearer sk-supersecret-token",
            "rawSecret": "sk-supersecret-token",
        }
    ]
    report = renderAuditReport(payloads)
    dump = json.dumps(report, ensure_ascii=False)
    assert "sk-supersecret-token" not in dump
    assert "rawSecret" not in dump
    assert report[0]["correlationId"] == "corr-1"
    assert report[0]["version"] == "1"


def test_inboundAndOutboundDirectionsAreDistinct() -> None:
    inbound = InboundClientRef(clientId="c1", appId="app-a", userId="u1")
    outbound = _connector()
    assert inbound.direction == DIRECTION_INBOUND_CLIENT
    assert outbound.direction == DIRECTION_OUTBOUND_CONNECTOR
    assert inbound.direction != outbound.direction
    assert not isinstance(inbound, ApprovedReadOnlyConnector)
