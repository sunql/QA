"""开放 API 只读 REST 适配层（P1-10 · T04 独立部分 + 委托授权接线）。

路由（挂载于 ``/api/v1/open``）：
- ``POST /api/v1/open/apps/{appId}/query``
- ``GET  /api/v1/open/apps/{appId}/runs/{runId}/evidence``

委托授权（2026-12-21 接线）：
- 主体解析接到 **P1-08 应用清单与授权**
  （``app.services.open_api_delegation.AiApplicationDelegationResolver``）：
  客户端凭据 → 最终用户身份（DB 权威）→ 受托应用（路径 ``appId``）→ 当前发布
  版本 → 受托范围；四要素取交集；**不**接受调用方自报用户/角色/版本/SQL/工具地址；
- 委托未启用 / 应用停用 / 无可用版本 ⇒ **403 或 503** 拒绝（fail-closed），
  ``UnconfiguredDelegationResolver`` 保留为「未配置」兜底；
- 决策审计写既有 ``audit_outbox``（``actor`` = 最终用户，payload 分列客户端）。

真实阻塞（如实标出，未伪造联调）：
- **T04 真实领域端口绑定**仍阻塞（P1-06 执行上下文 / A01-A03 入口）⇒ 默认
  ``UnboundOpenApiDomainPort`` 返回 503（授权先于端口执行）；
- 真实双应用三端联验（T07）仍阻塞（需 P1-09 正式批准样本 + 真实双应用环境）。
"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from slowapi.errors import RateLimitExceeded
from slowapi.wrappers import LimitGroup
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.error_messages import MSG_AUTH_REQUIRED
from app.domain.exceptions import DomainError, PermissionDeniedError
from app.domain.open_api_schemas import (
    OPEN_DEFAULT_EVIDENCE_LIMIT,
    OPEN_MAX_EVIDENCE_LIMIT,
    OpenEvidenceResponse,
    OpenQueryRequest,
    OpenQueryResponse,
)
from app.infrastructure.rate_limit import limiter, rateLimitValue
from app.services.open_api_adapter import (
    SCOPE_OPEN_EVIDENCE,
    SCOPE_OPEN_QUERY,
    OpenApiDelegationResolver,
    OpenApiDomainPort,
    OpenApiPrincipal,
    OpenApiReadOnlyAdapter,
    UnboundOpenApiDomainPort,
    UnconfiguredDelegationResolver,
    newRequestId,
)
from app.services.open_api_delegation import (
    AiApplicationDelegationResolver,
    auditDelegationDecision,
)
from app.services.open_api_domain_port import buildOpenApiDomainPort
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    classifyException,
    failureToErrorResponse,
)

_OPEN_QUERY_RATE_SCOPE = "open-api:query"
_OPEN_EVIDENCE_RATE_SCOPE = "open-api:evidence"


# ---------------------------------------------------------------------------
# 可替换依赖（测试注入隔离替身；生产默认 fail-closed）
# ---------------------------------------------------------------------------


def getOpenApiDelegationResolver() -> OpenApiDelegationResolver:
    """默认委托解析器：P1-08 应用清单驱动的真实解析（未启用 ⇒ fail-closed 拒绝）。

    ``UnconfiguredDelegationResolver`` 保留为「委托未接线」时的兜底拒绝实现，
    供未装配 P1-08 的部署显式回退。
    """
    return AiApplicationDelegationResolver()


def getOpenApiDomainPort() -> OpenApiDomainPort:
    """开放面只读执行端口。

    **INT-05（Δ）核实结论**：此前本函数**恒**返回 ``UnboundOpenApiDomainPort``
    ⇒ 生产装配下开放面即使授权通过也只能拿到 503 ``DOMAIN_PORT_UNBOUND``
    （成功路径从未被真正接线；只有测试用 ``dependency_overrides`` 覆盖过）。

    现在改为按开关装配：``ENABLE_OPEN_API_DOMAIN_PORT`` **且**
    ``ENABLE_AI_APPLICATIONS`` 同时成立 ⇒ 绑定真实只读业务执行端口
    （复用 INT-04 / P1-08 统一业务服务）；否则**保持默认拒绝**（503）。
    """
    return buildOpenApiDomainPort()


def getOpenApiReadOnlyAdapter(
    port: OpenApiDomainPort = Depends(getOpenApiDomainPort),
) -> OpenApiReadOnlyAdapter:
    return OpenApiReadOnlyAdapter(port)


# ---------------------------------------------------------------------------
# 请求标识 / 错误信封 / 限流
# ---------------------------------------------------------------------------


def _ensureRequestId(request: Request) -> str:
    requestId = getattr(request.state, "openApiRequestId", None)
    if not requestId:
        requestId = newRequestId()
        request.state.openApiRequestId = requestId
    return str(requestId)


def _openApiRateKey(request: Request) -> str:
    principal = getattr(request.state, "openApiPrincipal", None)
    clientId = getattr(principal, "client_id", "") or "anonymous"
    userId = getattr(principal, "user_id", "") or "anonymous"
    return f"client:{clientId}:user:{userId}"


def _enforceOpenApiRateLimit(request: Request, scope: str, keyFunc: Callable[[Request], str]) -> None:
    """按客户端 + 最终用户分桶执行现有限流（超限 → 429 统一处理器）。"""
    if not limiter.enabled:
        return
    limits = list(
        LimitGroup(
            rateLimitValue(),
            keyFunc,
            scope,
            False,
            None,
            None,
            None,
            1,
            True,
        )
    )
    limiter._Limiter__evaluate_limits(request, scope, limits)  # noqa: SLF001


class OpenApiRoute(APIRoute):
    """把开放 API 的所有失败统一成七类错误信封（无堆栈/密钥）。"""

    def get_route_handler(self):
        originalHandler = super().get_route_handler()

        async def openApiHandler(request: Request):
            try:
                return await originalHandler(request)
            except OpenApiException as exc:
                return _failureResponse(request, exc.failure)
            except RequestValidationError as exc:
                return _validationFailureResponse(request, exc)
            except RateLimitExceeded:
                raise
            except HTTPException:
                # 认证协议错误（401 AUTH_EXPIRED/AUTH_INVALID 等）保持既有形状
                raise
            except DomainError as exc:
                return _failureResponse(request, classifyException(exc))
            except Exception as exc:  # noqa: BLE001 —— 统一脱敏分类
                return _failureResponse(request, classifyException(exc))

        return openApiHandler


def _failureResponse(request: Request, failure: OpenApiFailure) -> JSONResponse:
    body = failureToErrorResponse(failure, requestId=_ensureRequestId(request))
    return JSONResponse(status_code=failure.httpStatus, content=body)


def _validationFailureResponse(request: Request, exc: RequestValidationError) -> JSONResponse:
    failure = OpenApiFailure(
        ErrorCategory.INVALID_ARGUMENT, "INVALID_ARGUMENT", 422, "请求参数不合法"
    )
    body = failureToErrorResponse(failure, requestId=_ensureRequestId(request))
    try:
        fields = sorted(
            {
                ".".join(str(part) for part in error.get("loc", ()))
                for error in exc.errors()
            }
        )
        body["details"]["fields"] = fields
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(status_code=422, content=body)


router = APIRouter(prefix="/api/v1/open", tags=["open-api"], route_class=OpenApiRoute)


# ---------------------------------------------------------------------------
# 主体解析（逐请求）
# ---------------------------------------------------------------------------


async def _resolvePrincipal(
    *,
    request: Request,
    appId: str,
    requiredScope: str,
    currentUser: CurrentUser,
    session: AsyncSession,
    resolver: OpenApiDelegationResolver,
) -> OpenApiPrincipal:
    # 只认真实 Bearer 身份（jti 由 authenticateBearer 写入）；stub 头/匿名不是
    # 委托主体，绝不回退服务账号或管理员。
    requestId = _ensureRequestId(request)
    if not currentUser.isRealIdentity:
        # 非真实身份（匿名 / stub 头）⇒ **没有**可信最终用户 ⇒ 审计主体记 unknown，
        # 绝不把 stub 默认用户名当成最终用户（否则审计会指向一个不存在的人）。
        await auditDelegationDecision(
            decision="DENY",
            reasonCode="IDENTITY_UNTRUSTED",
            clientId=appId,
            userId=None,
            appKey=appId,
            requiredScope=requiredScope,
            requestId=requestId,
        )
        raise PermissionDeniedError(MSG_AUTH_REQUIRED)
    try:
        principal = await resolver.resolve(
            session,
            user=currentUser,
            appId=appId,
            requiredScope=requiredScope,
        )
    except OpenApiException as exc:
        await auditDelegationDecision(
            decision="DENY",
            reasonCode=exc.failure.reasonCode or exc.failure.code,
            clientId=appId,
            userId=currentUser.userId,
            appKey=appId,
            requiredScope=requiredScope,
            requestId=requestId,
        )
        raise
    request.state.openApiPrincipal = principal
    await auditDelegationDecision(
        decision="ALLOW",
        reasonCode="DELEGATED",
        clientId=principal.client_id,
        userId=principal.user_id,
        appKey=principal.app_id,
        appVersion=principal.app_version,
        manifestDigest=principal.manifest_digest,
        effectiveRoles=principal.effective_roles,
        organizations=tuple(sorted(principal.allowed_organizations or ())),
        requiredScope=requiredScope,
        requestId=requestId,
    )
    return principal


async def getOpenApiQueryPrincipal(
    request: Request,
    appId: str = Path(..., min_length=1, max_length=64),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    resolver: OpenApiDelegationResolver = Depends(getOpenApiDelegationResolver),
) -> OpenApiPrincipal:
    return await _resolvePrincipal(
        request=request,
        appId=appId,
        requiredScope=SCOPE_OPEN_QUERY,
        currentUser=currentUser,
        session=session,
        resolver=resolver,
    )


async def getOpenApiEvidencePrincipal(
    request: Request,
    appId: str = Path(..., min_length=1, max_length=64),
    currentUser: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    resolver: OpenApiDelegationResolver = Depends(getOpenApiDelegationResolver),
) -> OpenApiPrincipal:
    return await _resolvePrincipal(
        request=request,
        appId=appId,
        requiredScope=SCOPE_OPEN_EVIDENCE,
        currentUser=currentUser,
        session=session,
        resolver=resolver,
    )


# ---------------------------------------------------------------------------
# 端点
# ---------------------------------------------------------------------------


@router.post(
    "/apps/{appId}/query",
    response_model=OpenQueryResponse,
    summary="开放 API 只读问答（委托主体 + 受限筛选）",
)
async def openAppQuery(
    request: Request,
    dto: OpenQueryRequest = Body(...),
    appId: str = Path(..., min_length=1, max_length=64),
    principal: OpenApiPrincipal = Depends(getOpenApiQueryPrincipal),
    adapter: OpenApiReadOnlyAdapter = Depends(getOpenApiReadOnlyAdapter),
) -> OpenQueryResponse:
    _enforceOpenApiRateLimit(request, _OPEN_QUERY_RATE_SCOPE, _openApiRateKey)
    return await adapter.query(
        principal=principal,
        appId=appId,
        dto=dto,
        requestId=_ensureRequestId(request),
    )


@router.get(
    "/apps/{appId}/runs/{runId}/evidence",
    response_model=OpenEvidenceResponse,
    summary="开放 API 只读证据查询（每次重新鉴权，仅查获准运行）",
)
async def openAppEvidence(
    request: Request,
    appId: str = Path(..., min_length=1, max_length=64),
    runId: str = Path(..., min_length=1, max_length=128),
    executionId: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=OPEN_DEFAULT_EVIDENCE_LIMIT, ge=1, le=OPEN_MAX_EVIDENCE_LIMIT),
    offset: int = Query(default=0, ge=0),
    principal: OpenApiPrincipal = Depends(getOpenApiEvidencePrincipal),
    adapter: OpenApiReadOnlyAdapter = Depends(getOpenApiReadOnlyAdapter),
) -> OpenEvidenceResponse:
    _enforceOpenApiRateLimit(request, _OPEN_EVIDENCE_RATE_SCOPE, _openApiRateKey)
    return await adapter.evidence(
        principal=principal,
        appId=appId,
        runId=runId,
        executionId=executionId,
        limit=limit,
        offset=offset,
        requestId=_ensureRequestId(request),
    )


__all__ = [
    "OpenApiRoute",
    "UnboundOpenApiDomainPort",
    "UnconfiguredDelegationResolver",
    "getOpenApiDelegationResolver",
    "getOpenApiDomainPort",
    "getOpenApiReadOnlyAdapter",
    "router",
]
