"""P1-10 · 委托授权接线（P1-10 ← P1-08 应用清单与授权）。

## 为什么现在才有真实实现

P1-10 交付时（P1-08 应用版本未开工）只能放一个 fail-closed 占位
``UnconfiguredDelegationResolver``；接线消费线 W4 也因此**跳过**了
「P1-10 委托授权 ← P1-08」（见
``Harness/changes/2026-12-20-v14-wiring/summary.md`` §1 W4：P1-08 未合入 main）。
P1-08 已合入 main（PR #270，迁移 0222）⇒ **W4 阻塞解除** ⇒ 本模块提供真实解析器。

## 委托链（**全部服务端解析**，调用方不得自报任何一环）

.. code-block:: text

    客户端凭据(Bearer 会话：authenticateBearer 验签 + 会话未吊销 + 账号启用)
      → 最终用户身份(DB：users / user_roles / user_organizations)
      → 受托应用(ai_application.app_key = 路径 appId)
      → 当前发布版本(ai_application_version：PUBLISHED / 灰度命中)
      → 客户端授权(ai_application_grant ∩ 清单 rolePolicy.allowedRoles ∩ 身份角色)
      → 受托范围(ai_application.organization_scope ∩ 身份组织)
      → 应用资源(清单引用的语义发布/对象/指标/知识/工具/模型/评测报告当前可用)

四要素交集口径（任务书 T03：「计算客户端授权、受托范围、当前用户及应用资源交集」）：

============  ==========================================================
要素          权威来源（**不建第二份权威表**）
============  ==========================================================
当前用户      P1-08 ``resolveIdentity``（DB 权威；拒绝前端自报 roles/org/userId）
客户端授权    ``ai_application_grant``（ROLE / USER / ORG → READ）
受托范围      应用 ``organization_scope`` ∩ 身份组织（请求侧筛选只能**收窄**）
应用资源      清单引用资源当前可用性（P1-08 ``validateManifest``）
============  ==========================================================

## 有效期与撤销

- **委托过期** = 客户端凭据到期（JWT ``exp``，服务端验签阶段即判过期 ⇒ 401）；
- **委托撤销** = 会话吊销（401）/ 授权行移除（403）/ 应用停用·退役（403）/ 版本退役（403）。

## fail-closed 分支清单（**一律拒绝，绝不回落**）

============================  ==========  ==========================================
分支                          HTTP        对外 ``details.code``
============================  ==========  ==========================================
委托未启用（AI 应用开关关）    403        ``DELEGATION_NOT_ENABLED``
无 DB 身份 / 账号停用          403        ``IDENTITY_UNTRUSTED``
应用不存在 / 未授权 / 角色不匹配 403        ``APPLICATION_NOT_AUTHORIZED``
组织超出受托范围                403        ``ORGANIZATION_OUT_OF_SCOPE``
应用停用 / 退役                 403        ``APP_DISABLED`` / ``APP_RETIRED``
版本退役                       403        ``VERSION_RETIRED``
尚无可用发布版本               503        ``NO_ACTIVE_VERSION``（可重试）
清单引用资源当前不可用         503        ``VERSION_RESOURCES_UNAVAILABLE``（可重试）
凭据已到期                     401        ``DELEGATION_EXPIRED``
============================  ==========  ==========================================

> **错误码口径说明**：P1-08 交接件把 ``APP_DISABLED`` / ``NO_ACTIVE_VERSION`` 映射为
> 409（那是 P1-08 **自身管理面**的协议）。开放 API 面沿用 P1-10 的七类统一分类，
> 委托类失败一律 **403 / 503**（任务书要求「403 或 503 拒绝」），不引入第 8 类。

## 审计

决策审计写既有 ``audit_outbox``（``OutboxService``，**不新建审计体系**）：
``actor`` = **最终用户**，payload 分列 ``clientId``（**客户端** = 受托应用）与
``userId``（最终用户）⇒ **审计可区分用户与客户端**；payload **不含明文令牌**。
审计走**独立会话** ⇒ 请求最终失败（403/503）时审计行仍落地。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
)
from app.infrastructure.database import getSessionFactory
from app.services.ai_application_resolution import (
    ResolvedApplication,
    resolveApplication,
)
from app.services.open_api_adapter import (
    SCOPE_OPEN_EVIDENCE,
    SCOPE_OPEN_QUERY,
    OpenApiPrincipal,
)
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    safePublicMessage,
)
from app.services.outbox_service import OutboxService

logger = logging.getLogger(__name__)

#: 委托审计事件（``audit_outbox.event_type`` 必须是 ``<entity>_(created|updated|deleted)``）。
DELEGATION_AUDIT_EVENT = "open_api_delegation_created"
DELEGATION_ENTITY_TYPE = "open_api_delegation"

#: 受托应用在只读开放面上可用的作用域（问答 + 证据）。
DELEGATION_SCOPES = frozenset({SCOPE_OPEN_QUERY, SCOPE_OPEN_EVIDENCE})

#: P1-08 领域错误码 → 开放 API 七类分类（HTTP 状态 / 可重试）。
_FAILURE_BY_CODE: dict[str, tuple[ErrorCategory, int, bool]] = {
    "APPLICATION_NOT_AUTHORIZED": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "IDENTITY_UNTRUSTED": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "ORGANIZATION_OUT_OF_SCOPE": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "APP_DISABLED": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "APP_RETIRED": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "VERSION_RETIRED": (ErrorCategory.SCOPE_INSUFFICIENT, 403, False),
    "NO_ACTIVE_VERSION": (ErrorCategory.DEPENDENCY_UNAVAILABLE, 503, True),
    "VERSION_RESOURCES_UNAVAILABLE": (ErrorCategory.DEPENDENCY_UNAVAILABLE, 503, True),
}

_MSG_APP_UNAVAILABLE = "应用不存在或无权访问"
_MSG_IDENTITY_UNTRUSTED = "身份无效或未启用"
_MSG_CLIENT_NOT_AUTHORIZED = "客户端未获授权或委托未生效"
_MSG_DELEGATION_EXPIRED = "委托已过期"
_MSG_RESOURCE_UNAVAILABLE = "应用版本当前不可用"


def delegationEnabled() -> bool:
    """委托授权是否启用（复用 P1-08 的 ``ENABLE_AI_APPLICATIONS`` 开关，默认关）。

    开关关 ⇒ 开放 API 的委托解析**一律拒绝**（fail-closed），
    与接线前的行为逐字一致（403 ``CLIENT_NOT_AUTHORIZED``）。
    """
    return bool(getSettings().enableAiApplications)


def credentialExpiry(user: CurrentUser) -> datetime | None:
    """客户端凭据的到期时间（JWT ``exp``）；**不信任**任何请求自报字段。"""
    exp = user.tokenExp
    if exp is None:
        return None
    return datetime.fromtimestamp(int(exp), tz=UTC)


def failureFromDomainError(exc: DomainError) -> OpenApiFailure:
    """P1-08 领域异常 → 开放 API 统一失败信封（保留 P1-08 的原因码）。"""
    details = getattr(exc, "details", None) or {}
    code = str(details.get("code") or "")
    if isinstance(exc, NotFoundError):
        # 不泄露存在性：找不到 ⇒ 与「无权访问」同一形状
        return OpenApiFailure(
            category=ErrorCategory.RESOURCE_NOT_VISIBLE,
            code=code or "RESOURCE_NOT_VISIBLE",
            httpStatus=404,
            message="资源不存在或无权访问",
        )
    category, status, retryable = _FAILURE_BY_CODE.get(
        code, (ErrorCategory.SCOPE_INSUFFICIENT, 403, False)
    )
    fallback = _MSG_RESOURCE_UNAVAILABLE if category is ErrorCategory.DEPENDENCY_UNAVAILABLE else _MSG_APP_UNAVAILABLE
    return OpenApiFailure(
        category=category,
        code=code or "APPLICATION_NOT_AUTHORIZED",
        httpStatus=status,
        message=safePublicMessage(getattr(exc, "message", None), fallback=fallback),
        retryable=retryable,
    )


def buildPrincipal(
    resolved: ResolvedApplication, *, expiresAt: datetime
) -> OpenApiPrincipal:
    """P1-08 解析结果 → 开放 API 主体（客户端 = 受托应用，用户 = 最终用户）。"""
    return OpenApiPrincipal(
        client_id=resolved.app.app_key,
        user_id=resolved.identity.userId,
        app_id=resolved.app.app_key,
        app_version=str(resolved.version.version_no),
        expires_at=expiresAt,
        scopes=DELEGATION_SCOPES,
        allowed_organizations=frozenset(resolved.authorizedOrganizations),
        revoked=False,
        manifest_digest=resolved.manifestDigest,
        effective_roles=tuple(resolved.effectiveRoles),
        hit_type=resolved.hitType,
    )


class AiApplicationDelegationResolver:
    """P1-08 应用清单驱动的委托解析器（**fail-closed**）。

    失败一律抛 :class:`OpenApiException`（403 / 503），**绝不**回落成服务账号、
    管理员或全域默认配置。
    """

    def __init__(self, *, outbox: OutboxService | None = None) -> None:
        self._outbox = outbox or OutboxService()

    async def resolve(
        self,
        session: AsyncSession,
        *,
        user: CurrentUser,
        appId: str,
        requiredScope: str,
    ) -> OpenApiPrincipal:
        if not delegationEnabled():
            # 对外码与接线前**逐字一致**（开关关 ⇒ 行为等价旧路径）；
            # 内部审计用更细的原因码区分「未启用」与「未授权」。
            logger.warning("委托授权未启用（AI 应用开关关）⇒ 一律拒绝")
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.SCOPE_INSUFFICIENT,
                    "CLIENT_NOT_AUTHORIZED",
                    403,
                    _MSG_CLIENT_NOT_AUTHORIZED,
                    reasonCode="DELEGATION_NOT_ENABLED",
                )
            )
        expiresAt = credentialExpiry(user)
        if expiresAt is None:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.AUTH_INVALID,
                    "DELEGATION_EXPIRED",
                    401,
                    _MSG_DELEGATION_EXPIRED,
                )
            )
        try:
            resolved = await resolveApplication(session, user, appId)
        except (PermissionDeniedError, ConflictError, NotFoundError) as exc:
            raise OpenApiException(failureFromDomainError(exc)) from exc
        principal = buildPrincipal(resolved, expiresAt=expiresAt)
        if requiredScope and requiredScope not in principal.scopes:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.SCOPE_INSUFFICIENT,
                    "SCOPE_INSUFFICIENT",
                    403,
                    "授权范围不足",
                )
            )
        return principal


async def auditDelegationDecision(
    *,
    decision: str,
    reasonCode: str,
    clientId: str,
    userId: str | None,
    appKey: str,
    appVersion: str | None = None,
    manifestDigest: str | None = None,
    effectiveRoles: tuple[str, ...] = (),
    organizations: tuple[str, ...] = (),
    requiredScope: str | None = None,
    requestId: str | None = None,
    outbox: OutboxService | None = None,
) -> None:
    """写一条委托决策审计（``audit_outbox``）。

    - ``actor`` = **最终用户**（可追溯性底线，非空）；
    - payload 分列 **客户端**（``clientId`` = 受托应用）与 **最终用户**（``userId``）；
    - **不含**明文令牌 / 凭据 / 请求体回显；
    - 走**独立会话** ⇒ 请求最终失败时审计行仍落地；审计失败**不回滚业务**。
    """
    payload = {
        "decision": decision,
        "reasonCode": reasonCode,
        "actorKind": "final_user",
        "clientKind": "ai_application",
        "clientId": clientId,
        "userId": userId or "",
        "appKey": appKey,
        "appVersion": appVersion or "",
        "manifestDigest": manifestDigest or "",
        "effectiveRoles": list(effectiveRoles),
        "authorizedOrganizations": list(organizations),
        "requiredScope": requiredScope or "",
        "requestId": requestId or "",
    }
    try:
        async with getSessionFactory()() as auditSession:
            await (outbox or OutboxService()).enqueue(
                auditSession,
                event_type=DELEGATION_AUDIT_EVENT,
                entity_type=DELEGATION_ENTITY_TYPE,
                entity_id=None,
                actor=userId or "unknown",
                payload=payload,
            )
            await auditSession.commit()
    except Exception:  # noqa: BLE001 —— 审计失败不回滚业务（仅记录日志）
        logger.warning(
            "委托决策审计写入失败: client=%s user=%s reason=%s",
            clientId,
            userId,
            reasonCode,
            exc_info=True,
        )


__all__ = [
    "DELEGATION_AUDIT_EVENT",
    "DELEGATION_ENTITY_TYPE",
    "DELEGATION_SCOPES",
    "AiApplicationDelegationResolver",
    "auditDelegationDecision",
    "buildPrincipal",
    "credentialExpiry",
    "delegationEnabled",
    "failureFromDomainError",
]
