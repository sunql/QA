"""外部工具治理与追踪（P1-10 · T06 独立部分）。

区分两个方向的实体（不共用标识命名空间）：
- **入站客户端** ``InboundClientRef``：外部调用本系统开放 API/MCP 的客户端主体；
- **出站连接器** ``ApprovedReadOnlyConnector``：本系统调用的已批准只读外部工具目标。

治理语义：
1. 只允许已登记、只读、启用且**版本精确锁定**的连接器；未登记目标零调用；
2. 凭据按应用隔离存放在服务端 ``IsolatedCredentialVault``，仅按引用解析；
   调用方/审计/报告都不接触明文令牌；
3. 禁用连接器时**立即使缓存失效**（不能靠旧缓存绕过禁用），并记录撤销事件；
4. 每次决策（请求 / 拒绝 / 超时 / 撤销）经 ``OutboxService`` 写审计：
   授权决定、耗时、版本、关联标识（correlationId）可查；
5. 默认注册表为空 ⇒ fail-closed（无批准目标时保持拒绝）；测试只用无网络的
   隔离测试连接器（可调用对象计数），不触达真实外部系统。
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.outbox_service import OutboxService

DIRECTION_INBOUND_CLIENT = "inbound_client"
DIRECTION_OUTBOUND_CONNECTOR = "outbound_connector"

_DEFAULT_TIMEOUT_SECONDS = 5.0


def _hashRef(ref: str) -> str:
    return hashlib.sha256(ref.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class InboundClientRef:
    """入站客户端主体（与出站连接器类型隔离）。"""

    clientId: str
    appId: str
    userId: str
    direction: str = DIRECTION_INBOUND_CLIENT


@dataclass(frozen=True)
class ApprovedReadOnlyConnector:
    """已批准的只读出站连接器登记（凭据只存引用）。"""

    connectorId: str
    appId: str
    toolName: str
    target: str
    version: str
    credentialRef: str
    readOnly: bool = True
    direction: str = DIRECTION_OUTBOUND_CONNECTOR
    enabled: bool = True


@dataclass(frozen=True)
class ConnectorInvocationOutcome:
    allowed: bool
    outcome: Literal["ok", "denied", "timeout", "error"]
    reason: str
    category: str | None
    connectorId: str | None
    appId: str
    toolName: str
    target: str
    version: str
    latencyMs: int
    correlationId: str
    cacheHit: bool = False
    data: Any = None


class ConnectorRegistry:
    """已批准只读连接器注册表（进程内；禁用即失效缓存）。"""

    def __init__(self) -> None:
        self._byKey: dict[tuple[str, str, str, str], str] = {}
        self._byId: dict[str, ApprovedReadOnlyConnector] = {}
        self._cache: dict[tuple[str, str, str, str], tuple[ApprovedReadOnlyConnector, bool]] = {}

    @staticmethod
    def _key(appId: str, toolName: str, target: str, version: str) -> tuple[str, str, str, str]:
        return (appId, toolName, target, version)

    def register(self, connector: ApprovedReadOnlyConnector) -> None:
        if not isinstance(connector, ApprovedReadOnlyConnector):
            raise TypeError("只能登记出站连接器 ApprovedReadOnlyConnector")
        if connector.direction != DIRECTION_OUTBOUND_CONNECTOR:
            raise ValueError("连接器方向必须为 outbound_connector")
        if not connector.readOnly:
            raise ValueError("只允许登记只读连接器")
        if not all(
            [
                connector.connectorId,
                connector.appId,
                connector.toolName,
                connector.target,
                connector.version,
                connector.credentialRef,
            ]
        ):
            raise ValueError("连接器登记字段不完整")
        key = self._key(connector.appId, connector.toolName, connector.target, connector.version)
        existingId = self._byKey.get(key)
        if existingId is not None and existingId != connector.connectorId:
            raise ValueError("同一 (应用, 工具, 目标, 版本) 已被其它连接器占用")
        self._byKey[key] = connector.connectorId
        self._byId[connector.connectorId] = connector
        self._cache.clear()

    def disable(self, connectorId: str) -> ApprovedReadOnlyConnector | None:
        existing = self._byId.get(connectorId)
        if existing is None:
            return None
        disabled = replace(existing, enabled=False)
        self._byId[connectorId] = disabled
        # 关键：禁用时立即失效缓存（否则旧缓存仍可能放行）
        self._cache.clear()
        return disabled

    def resolve(
        self, appId: str, toolName: str, target: str, version: str
    ) -> tuple[ApprovedReadOnlyConnector | None, bool]:
        key = self._key(appId, toolName, target, version)
        cached = self._cache.get(key)
        if cached is not None:
            record, _allowed = cached
            if record.enabled:
                return record, True
            self._cache.pop(key, None)
        connectorId = self._byKey.get(key)
        if connectorId is None:
            return None, False
        record = self._byId.get(connectorId)
        if record is None:
            return None, False
        allowed = record.enabled and record.readOnly and record.direction == DIRECTION_OUTBOUND_CONNECTOR
        if not allowed:
            self._cache.pop(key, None)
            return None, False
        self._cache[key] = (record, True)
        return record, False

    def lookupExact(self, appId: str, toolName: str, target: str, version: str) -> ApprovedReadOnlyConnector | None:
        connectorId = self._byKey.get(self._key(appId, toolName, target, version))
        return self._byId.get(connectorId) if connectorId else None

    def findOtherVersion(self, appId: str, toolName: str, target: str) -> ApprovedReadOnlyConnector | None:
        for connector in self._byId.values():
            if (
                connector.appId == appId
                and connector.toolName == toolName
                and connector.target == target
            ):
                return connector
        return None

    def isCached(self, appId: str, toolName: str, target: str, version: str) -> bool:
        return self._key(appId, toolName, target, version) in self._cache

    def listApproved(self, appId: str | None = None) -> tuple[ApprovedReadOnlyConnector, ...]:
        items = [
            item
            for item in self._byId.values()
            if item.enabled and item.readOnly and (appId is None or item.appId == appId)
        ]
        return tuple(sorted(items, key=lambda item: item.connectorId))


class IsolatedCredentialVault:
    """按应用隔离的凭据库（只保存引用→明文；明文永不进审计/报告）。"""

    def __init__(self) -> None:
        self._secrets: dict[tuple[str, str], str] = {}

    def store(self, appId: str, ref: str, secret: str) -> None:
        if not appId or not ref or not secret:
            raise ValueError("凭据存储参数不完整")
        self._secrets[(appId, ref)] = secret

    def resolve(self, appId: str, ref: str) -> str | None:
        return self._secrets.get((appId, ref))

    def revoke(self, appId: str, ref: str) -> None:
        self._secrets.pop((appId, ref), None)


class ExternalToolGovernanceService:
    """出站只读连接器的授权、调用、超时与撤销审计。"""

    def __init__(
        self,
        registry: ConnectorRegistry,
        vault: IsolatedCredentialVault,
        outbox: OutboxService | None = None,
    ) -> None:
        self._registry = registry
        self._vault = vault
        self._outbox = outbox or OutboxService()

    async def invoke(
        self,
        session: AsyncSession,
        *,
        inboundClient: InboundClientRef,
        appId: str,
        toolName: str,
        target: str,
        version: str,
        correlationId: str,
        call: Callable[[str], Awaitable[Any]],
        timeoutSeconds: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> ConnectorInvocationOutcome:
        if not isinstance(inboundClient, InboundClientRef) or inboundClient.direction != DIRECTION_INBOUND_CLIENT:
            raise TypeError("入站调用方必须是 InboundClientRef（与出站连接器区分）")
        if not correlationId:
            raise ValueError("correlationId 必填")

        started = time.perf_counter()
        if inboundClient.appId != appId:
            return await self._recordDenied(
                session,
                inboundClient=inboundClient,
                appId=appId,
                toolName=toolName,
                target=target,
                version=version,
                correlationId=correlationId,
                started=started,
                reason="CROSS_APP_CALLER",
                category="RESOURCE_NOT_VISIBLE",
                connectorId=None,
                cacheHit=False,
            )

        # 版本锁定：精确匹配 (app, tool, target, version)
        record, cacheHit = self._registry.resolve(appId, toolName, target, version)
        if record is None:
            exact = self._registry.lookupExact(appId, toolName, target, version)
            if exact is not None and not exact.enabled:
                reason, category, connectorId = "CONNECTOR_DISABLED", "SCOPE_INSUFFICIENT", exact.connectorId
            elif self._registry.findOtherVersion(appId, toolName, target) is not None:
                reason, category, connectorId = "TOOL_VERSION_NOT_APPROVED", "SCOPE_INSUFFICIENT", None
            else:
                reason, category, connectorId = "UNREGISTERED_TARGET", "SCOPE_INSUFFICIENT", None
            return await self._recordDenied(
                session,
                inboundClient=inboundClient,
                appId=appId,
                toolName=toolName,
                target=target,
                version=version,
                correlationId=correlationId,
                started=started,
                reason=reason,
                category=category,
                connectorId=connectorId,
                cacheHit=cacheHit,
            )

        # 仅服务端按引用解析凭据（按应用隔离；调用方不可提供秘密）
        secret = self._vault.resolve(appId, record.credentialRef)
        if secret is None:
            return await self._recordDenied(
                session,
                inboundClient=inboundClient,
                appId=appId,
                toolName=toolName,
                target=target,
                version=version,
                correlationId=correlationId,
                started=started,
                reason="CREDENTIAL_UNAVAILABLE",
                category="DEPENDENCY_UNAVAILABLE",
                connectorId=record.connectorId,
                cacheHit=cacheHit,
            )

        try:
            data = await asyncio.wait_for(call(secret), timeout=timeoutSeconds)
        except TimeoutError:
            latencyMs = _elapsedMs(started)
            outcome = ConnectorInvocationOutcome(
                allowed=True,
                outcome="timeout",
                reason="REQUEST_TIMEOUT",
                category="TIMEOUT",
                connectorId=record.connectorId,
                appId=appId,
                toolName=toolName,
                target=target,
                version=record.version,
                latencyMs=latencyMs,
                correlationId=correlationId,
                cacheHit=cacheHit,
            )
            await self._enqueueAudit(
                session,
                eventType="external_tool_timeout_created",
                entityType="external_tool_decision",
                actor=inboundClient.userId,
                outcome=outcome,
                inboundClient=inboundClient,
                credentialRef=record.credentialRef,
                decision="timeout",
            )
            return outcome
        except Exception:  # noqa: BLE001 —— 上游错误脱敏，不进对外文案
            latencyMs = _elapsedMs(started)
            outcome = ConnectorInvocationOutcome(
                allowed=True,
                outcome="error",
                reason="UPSTREAM_ERROR",
                category="DEPENDENCY_UNAVAILABLE",
                connectorId=record.connectorId,
                appId=appId,
                toolName=toolName,
                target=target,
                version=record.version,
                latencyMs=latencyMs,
                correlationId=correlationId,
                cacheHit=cacheHit,
            )
            await self._enqueueAudit(
                session,
                eventType="external_tool_error_created",
                entityType="external_tool_decision",
                actor=inboundClient.userId,
                outcome=outcome,
                inboundClient=inboundClient,
                credentialRef=record.credentialRef,
                decision="error",
            )
            return outcome

        latencyMs = _elapsedMs(started)
        outcome = ConnectorInvocationOutcome(
            allowed=True,
            outcome="ok",
            reason="ALLOWED",
            category=None,
            connectorId=record.connectorId,
            appId=appId,
            toolName=toolName,
            target=target,
            version=record.version,
            latencyMs=latencyMs,
            correlationId=correlationId,
            cacheHit=cacheHit,
            data=data,
        )
        await self._enqueueAudit(
            session,
            eventType="external_tool_invocation_created",
            entityType="external_tool_invocation",
            actor=inboundClient.userId,
            outcome=outcome,
            inboundClient=inboundClient,
            credentialRef=record.credentialRef,
            decision="allowed",
        )
        return outcome

    async def disableConnector(
        self,
        session: AsyncSession,
        *,
        connectorId: str,
        actorId: str,
        correlationId: str,
    ) -> ApprovedReadOnlyConnector | None:
        disabled = self._registry.disable(connectorId)
        if disabled is None:
            return None
        started = time.perf_counter()
        await self._outbox.enqueue(
            session,
            event_type="external_tool_connector_updated",
            entity_type="external_tool_connector",
            entity_id=None,
            actor=actorId,
            payload={
                "decision": "revoked",
                "actorKind": "operator",
                "connectorId": disabled.connectorId,
                "connectorDirection": DIRECTION_OUTBOUND_CONNECTOR,
                "appId": disabled.appId,
                "toolName": disabled.toolName,
                "target": disabled.target,
                "version": disabled.version,
                "enabled": False,
                "credentialRefHash": _hashRef(disabled.credentialRef),
                "latencyMs": _elapsedMs(started),
                "correlationId": correlationId,
            },
        )
        return disabled

    async def _recordDenied(
        self,
        session: AsyncSession,
        *,
        inboundClient: InboundClientRef,
        appId: str,
        toolName: str,
        target: str,
        version: str,
        correlationId: str,
        started: float,
        reason: str,
        category: str,
        connectorId: str | None,
        cacheHit: bool,
    ) -> ConnectorInvocationOutcome:
        outcome = ConnectorInvocationOutcome(
            allowed=False,
            outcome="denied",
            reason=reason,
            category=category,
            connectorId=connectorId,
            appId=appId,
            toolName=toolName,
            target=target,
            version=version,
            latencyMs=_elapsedMs(started),
            correlationId=correlationId,
            cacheHit=cacheHit,
        )
        await self._enqueueAudit(
            session,
            eventType="external_tool_denial_created",
            entityType="external_tool_decision",
            actor=inboundClient.userId or inboundClient.clientId,
            outcome=outcome,
            inboundClient=inboundClient,
            credentialRef=None,
            decision="denied",
        )
        return outcome

    async def _enqueueAudit(
        self,
        session: AsyncSession,
        *,
        eventType: str,
        entityType: str,
        actor: str,
        outcome: ConnectorInvocationOutcome,
        inboundClient: InboundClientRef,
        credentialRef: str | None,
        decision: str,
    ) -> None:
        payload: dict[str, Any] = {
            "decision": decision,
            "outcome": outcome.outcome,
            "reason": outcome.reason,
            "category": outcome.category,
            "actorKind": DIRECTION_INBOUND_CLIENT,
            "inboundClientId": inboundClient.clientId,
            "userId": inboundClient.userId,
            "appId": outcome.appId,
            "toolName": outcome.toolName,
            "target": outcome.target,
            "version": outcome.version,
            "connectorId": outcome.connectorId,
            "connectorDirection": DIRECTION_OUTBOUND_CONNECTOR,
            "latencyMs": outcome.latencyMs,
            "correlationId": outcome.correlationId,
            "cacheHit": outcome.cacheHit,
        }
        if credentialRef is not None:
            payload["credentialRefHash"] = _hashRef(credentialRef)
        await self._outbox.enqueue(
            session,
            event_type=eventType,
            entity_type=entityType,
            entity_id=None,
            actor=actor or "unknown",
            payload=payload,
        )


def _elapsedMs(started: float) -> int:
    return max(0, int((time.perf_counter() - started) * 1000))


def renderAuditReport(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把审计 payload 渲染为可交接报告（白名单字段；绝不回显明文令牌）。"""
    allowedFields = (
        "decision",
        "outcome",
        "reason",
        "category",
        "actorKind",
        "inboundClientId",
        "userId",
        "appId",
        "toolName",
        "target",
        "version",
        "connectorId",
        "connectorDirection",
        "credentialRefHash",
        "latencyMs",
        "correlationId",
        "cacheHit",
        "enabled",
    )
    report: list[dict[str, Any]] = []
    for payload in payloads:
        row = {key: payload.get(key) for key in allowedFields if key in payload}
        report.append(row)
    return report


__all__ = [
    "ApprovedReadOnlyConnector",
    "ConnectorInvocationOutcome",
    "ConnectorRegistry",
    "DIRECTION_INBOUND_CLIENT",
    "DIRECTION_OUTBOUND_CONNECTOR",
    "ExternalToolGovernanceService",
    "InboundClientRef",
    "IsolatedCredentialVault",
    "renderAuditReport",
]
