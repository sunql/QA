"""开放 API 只读适配器（P1-10 · T04 独立部分）。

两个应用（采购只读 / 生产计划达成率）共用**同一个** :class:`OpenApiReadOnlyAdapter`：
- 服务端绑定客户端与用户（``OpenApiPrincipal``，绝不接受请求体自报身份/角色/SQL/工具地址/版本）；
- 委托授权解析已接到 **P1-08 应用清单与授权**（``app.services.open_api_delegation``
  的 ``AiApplicationDelegationResolver``）；**未配置 / 未启用** 时仍由
  ``UnconfiguredDelegationResolver`` 一律 **fail-closed** 拒绝（403
  SCOPE_INSUFFICIENT），不回落管理员/服务账号；
- 适配器自身仍完整校验主体（缺最终用户 / 过期 / 撤销 / 跨应用 / 缺 scope），
  即使上游解析器将来接通也二次把关；
- 限制问题长度/筛选字段/分页/超时；拒绝或错误发生在调用领域端口之前（零业务执行）；
- 统一错误分类（:func:`classifyException`），对外响应不含堆栈/密钥；
- 证据查询每次重新解析主体并校验运行归属（跨应用 runId 交换 → 统一 404 不泄露存在性）。
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.open_api_schemas import (
    OPEN_DEFAULT_EVIDENCE_LIMIT,
    OPEN_DEFAULT_TIMEOUT_MS,
    OPEN_MAX_EVIDENCE_LIMIT,
    OpenCitation,
    OpenEvidenceItem,
    OpenEvidenceResponse,
    OpenFact,
    OpenQueryFilters,
    OpenQueryRequest,
    OpenQueryResponse,
)
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    classifyException,
)

SCOPE_OPEN_QUERY = "open:query"
SCOPE_OPEN_EVIDENCE = "open:evidence"


# ---------------------------------------------------------------------------
# 主体 / 委托
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OpenApiPrincipal:
    """服务端解析出的开放 API 主体（客户端 + 最终用户 + 受托应用 + 期限）。

    ``client_id`` = **客户端**（受托应用 ``ai_application.app_key``）；
    ``user_id`` = **最终用户**（DB 用户名）。两者分列 ⇒ 审计可区分用户与客户端。

    以下字段为**加性**扩展（默认空值 ⇒ 既有构造点逐字不变），用于审计与
    版本钉住：``manifest_digest``（受托版本清单摘要）、``effective_roles``
    （有效角色交集）、``hit_type``（``STABLE`` / ``GRAY`` 命中类型）。

    ``db_user_id``（INT-05 加性扩展，DB 权威主键）：开放面只读执行端口要复用
    内部业务服务（``AiApplicationRuntimeService``），而后者按 ``dbUserId``
    **重新**从 DB 解析身份（角色/组织）⇒ 执行期的权限交集仍然是 DB 权威，
    不是入口处的一次性结论。
    """

    client_id: str
    user_id: str
    app_id: str
    app_version: str
    expires_at: datetime
    scopes: frozenset[str] = field(default_factory=frozenset)
    allowed_organizations: frozenset[str] | None = None
    revoked: bool = False
    manifest_digest: str | None = None
    effective_roles: tuple[str, ...] = ()
    hit_type: str | None = None
    db_user_id: int | None = None


class OpenApiDelegationResolver(Protocol):
    async def resolve(
        self,
        session: AsyncSession,
        *,
        user: CurrentUser,
        appId: str,
        requiredScope: str,
    ) -> OpenApiPrincipal: ...


class UnconfiguredDelegationResolver:
    """未配置委托时的兜底解析器：一律拒绝（fail-closed）。

    P1-08 应用清单已合入 main 后，真实解析器见
    ``app.services.open_api_delegation.AiApplicationDelegationResolver``；
    本类保留为「委托未接线 / 未启用」时的**默认拒绝**实现。
    """

    async def resolve(
        self,
        session: AsyncSession,
        *,
        user: CurrentUser,
        appId: str,
        requiredScope: str,
    ) -> OpenApiPrincipal:
        raise OpenApiException(
            OpenApiFailure(
                category=ErrorCategory.SCOPE_INSUFFICIENT,
                code="CLIENT_NOT_AUTHORIZED",
                httpStatus=403,
                message="客户端未获授权或委托未生效",
            )
        )


# ---------------------------------------------------------------------------
# 领域端口（由后续 P1-06/P1-08 绑定真实实现；测试用隔离替身）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OpenDomainQueryResult:
    answer: str
    facts: tuple[OpenFact, ...] = ()
    execution_id: str | None = None
    run_id: str | None = None


@dataclass(frozen=True)
class OpenDomainEvidenceResult:
    run_id: str
    execution_id: str | None
    items: tuple[OpenEvidenceItem, ...] = ()
    total: int = 0


class OpenApiDomainPort(Protocol):
    async def executeQuery(
        self,
        principal: OpenApiPrincipal,
        *,
        question: str,
        filters: OpenQueryFilters | None,
        sessionHandle: str | None,
        timeoutSeconds: float,
        requestId: str,
    ) -> OpenDomainQueryResult: ...

    async def loadEvidence(
        self,
        principal: OpenApiPrincipal,
        *,
        runId: str,
        executionId: str | None,
        limit: int,
        offset: int,
        requestId: str,
    ) -> OpenDomainEvidenceResult: ...


class UnboundOpenApiDomainPort:
    """未绑定真实领域服务的默认端口：保持拒绝（不伪造事实）。"""

    async def executeQuery(
        self,
        principal: OpenApiPrincipal,
        *,
        question: str,
        filters: OpenQueryFilters | None,
        sessionHandle: str | None,
        timeoutSeconds: float,
        requestId: str,
    ) -> OpenDomainQueryResult:
        raise OpenApiException(
            OpenApiFailure(
                category=ErrorCategory.DEPENDENCY_UNAVAILABLE,
                code="DOMAIN_PORT_UNBOUND",
                httpStatus=503,
                message="领域执行端口未就绪",
                retryable=True,
            )
        )

    async def loadEvidence(
        self,
        principal: OpenApiPrincipal,
        *,
        runId: str,
        executionId: str | None,
        limit: int,
        offset: int,
        requestId: str,
    ) -> OpenDomainEvidenceResult:
        raise OpenApiException(
            OpenApiFailure(
                category=ErrorCategory.DEPENDENCY_UNAVAILABLE,
                code="DOMAIN_PORT_UNBOUND",
                httpStatus=503,
                message="领域执行端口未就绪",
                retryable=True,
            )
        )


# ---------------------------------------------------------------------------
# 主体校验（每次调用执行）
# ---------------------------------------------------------------------------


def _expireUtc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def validatePrincipal(
    principal: OpenApiPrincipal,
    *,
    appId: str,
    requiredScope: str,
    now: datetime | None = None,
) -> None:
    """客户端/最终用户/受托应用/期限/撤销/作用域校验（失败抛 OpenApiException）。"""
    if not principal.client_id or not principal.user_id:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.AUTH_INVALID,
                "FINAL_USER_REQUIRED",
                401,
                "缺少最终用户或客户端身份无效",
            )
        )
    if principal.revoked:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.AUTH_INVALID,
                "DELEGATION_REVOKED",
                401,
                "委托已撤销",
            )
        )
    currentTime = now or datetime.now(UTC)
    if _expireUtc(principal.expires_at) <= currentTime:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.AUTH_INVALID,
                "DELEGATION_EXPIRED",
                401,
                "委托已过期",
            )
        )
    if not principal.app_id or principal.app_id != appId:
        # 不泄露目标应用是否存在
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.RESOURCE_NOT_VISIBLE,
                "RESOURCE_NOT_VISIBLE",
                404,
                "资源不存在或无权访问",
            )
        )
    if not principal.app_version:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.DEPENDENCY_UNAVAILABLE,
                "APP_VERSION_MISSING",
                503,
                "应用版本不可用",
                retryable=False,
            )
        )
    if requiredScope not in principal.scopes:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.SCOPE_INSUFFICIENT,
                "SCOPE_INSUFFICIENT",
                403,
                "授权范围不足",
            )
        )


def _checkFilterScope(
    principal: OpenApiPrincipal, filters: OpenQueryFilters | None
) -> None:
    if filters is None or principal.allowed_organizations is None:
        return
    requested = set(filters.organization_codes)
    extra = requested - set(principal.allowed_organizations)
    if extra:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.SCOPE_INSUFFICIENT,
                "SCOPE_INSUFFICIENT",
                403,
                "授权范围不足",
            )
        )


# ---------------------------------------------------------------------------
# 适配器
# ---------------------------------------------------------------------------


class OpenApiReadOnlyAdapter:
    """REST/MCP 共用的只读适配器（两个应用共用同一份）。"""

    def __init__(self, port: OpenApiDomainPort) -> None:
        self._port = port

    async def query(
        self,
        *,
        principal: OpenApiPrincipal,
        appId: str,
        dto: OpenQueryRequest,
        requestId: str,
    ) -> OpenQueryResponse:
        validatePrincipal(
            principal,
            appId=appId,
            requiredScope=SCOPE_OPEN_QUERY,
        )
        _checkFilterScope(principal, dto.filters)
        timeoutSeconds = dto.timeout_ms / 1000.0
        try:
            result = await asyncio.wait_for(
                self._port.executeQuery(
                    principal,
                    question=dto.question,
                    filters=dto.filters,
                    sessionHandle=dto.session_handle,
                    timeoutSeconds=timeoutSeconds,
                    requestId=requestId,
                ),
                timeout=timeoutSeconds,
            )
        except OpenApiException:
            raise
        except TimeoutError as exc:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.TIMEOUT,
                    "REQUEST_TIMEOUT",
                    504,
                    "请求处理超时",
                    retryable=True,
                )
            ) from exc
        except Exception as exc:  # noqa: BLE001 —— 统一分类 + 脱敏
            raise OpenApiException(classifyException(exc)) from exc

        citations: dict[tuple[str | None, str, str], OpenCitation] = {}
        for fact in result.facts:
            for citation in fact.citations:
                key = (citation.document_id, citation.version_id, citation.locator)
                citations.setdefault(key, citation)
        return OpenQueryResponse(
            outcome="ok",
            answer=result.answer,
            facts=list(result.facts),
            citations=sorted(
                citations.values(),
                key=lambda c: (c.document_id or "", c.version_id, c.locator),
            ),
            app_version=principal.app_version,
            execution_id=result.execution_id,
            run_id=result.run_id,
            request_id=requestId,
        )

    async def evidence(
        self,
        *,
        principal: OpenApiPrincipal,
        appId: str,
        runId: str,
        executionId: str | None,
        limit: int = OPEN_DEFAULT_EVIDENCE_LIMIT,
        offset: int = 0,
        requestId: str,
        timeoutSeconds: float = OPEN_DEFAULT_TIMEOUT_MS / 1000.0,
    ) -> OpenEvidenceResponse:
        # 每次请求重新校验（等价于重新鉴权）：携带新过期时间/撤销状态的主体即被拒
        validatePrincipal(
            principal,
            appId=appId,
            requiredScope=SCOPE_OPEN_EVIDENCE,
        )
        if limit < 1 or limit > OPEN_MAX_EVIDENCE_LIMIT or offset < 0:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.INVALID_ARGUMENT,
                    "INVALID_ARGUMENT",
                    422,
                    "分页参数不合法",
                )
            )
        try:
            result = await asyncio.wait_for(
                self._port.loadEvidence(
                    principal,
                    runId=runId,
                    executionId=executionId,
                    limit=limit,
                    offset=offset,
                    requestId=requestId,
                ),
                timeout=timeoutSeconds,
            )
        except OpenApiException:
            raise
        except TimeoutError as exc:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.TIMEOUT,
                    "REQUEST_TIMEOUT",
                    504,
                    "请求处理超时",
                    retryable=True,
                )
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise OpenApiException(classifyException(exc)) from exc

        # 跨应用 / 交换 runId：统一不可见（不泄露存在性）
        if result.run_id != runId:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.RESOURCE_NOT_VISIBLE,
                    "RESOURCE_NOT_VISIBLE",
                    404,
                    "资源不存在或无权访问",
                )
            )
        if executionId and result.execution_id and result.execution_id != executionId:
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.RESOURCE_NOT_VISIBLE,
                    "RESOURCE_NOT_VISIBLE",
                    404,
                    "资源不存在或无权访问",
                )
            )
        return OpenEvidenceResponse(
            run_id=result.run_id,
            execution_id=result.execution_id,
            app_version=principal.app_version,
            items=list(result.items),
            total=max(0, int(result.total)),
            limit=limit,
            offset=offset,
            request_id=requestId,
        )


def newRequestId() -> str:
    return uuid.uuid4().hex


def openApiDomainPortFlagEnabled() -> bool:
    """**本开关自身**是否打开（只读 ``ENABLE_OPEN_API_DOMAIN_PORT``）。

    与 :func:`openApiDomainPortEnabled` 的关系（**别混用**）：

    - 本函数 = **这一个开关**的态 ⇒ 供「开关两态表」守卫取证据
      （``app/tests/unit/test_feature_flags_two_state.py`` 的 ``_SERVICE_GATES``
      要求「开关开 ⇒ 闸门读到 True」）；
    - :func:`openApiDomainPortEnabled` = **装配条件**（本开关 **且**
      ``ENABLE_AI_APPLICATIONS``）⇒ 运行时判端口是否可用。

    ⚠️ 两者都是**每次读当前设置**（``getSettings`` 带 lru_cache ⇒ 调用方
    改 env 后需 ``cache_clear()``）。
    """
    from app.config import getSettings

    return bool(getSettings().enableOpenApiDomainPort)


def openApiDomainPortEnabled() -> bool:
    """开放面只读执行端口是否启用（**两个开关都必须开**）。

    - ``ENABLE_OPEN_API_DOMAIN_PORT``（INT-05 新增，**默认关**）：控制是否把
      开放面接到真实只读业务执行端口；
    - ``ENABLE_AI_APPLICATIONS``（P1-08 既有，**默认关**）：没有已发布应用时
      开放面本就无对象可执行。

    任一为假 ⇒ 端口**未装配** ⇒ 回落默认拒绝（503 ``DOMAIN_PORT_UNBOUND``）。

    ⚠️ 放在本模块（而非领域端口模块）是为了让**只读守卫**等轻量模块能复用
    同一份判定，避免出现第二份「开关口径」。
    """
    from app.config import getSettings

    settings = getSettings()
    return bool(settings.enableOpenApiDomainPort and settings.enableAiApplications)


__all__ = [
    "OpenApiDelegationResolver",
    "OpenApiDomainPort",
    "OpenApiPrincipal",
    "OpenApiReadOnlyAdapter",
    "OpenDomainEvidenceResult",
    "OpenDomainQueryResult",
    "SCOPE_OPEN_EVIDENCE",
    "SCOPE_OPEN_QUERY",
    "UnboundOpenApiDomainPort",
    "UnconfiguredDelegationResolver",
    "newRequestId",
    "openApiDomainPortEnabled",
    "openApiDomainPortFlagEnabled",
    "validatePrincipal",
]
