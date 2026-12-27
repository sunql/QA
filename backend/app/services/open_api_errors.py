"""开放 API / MCP 统一错误分类（P1-10 · T02）。

七类统一归类（任务书 §2）：
- 身份无效 ``AUTH_INVALID``
- 范围不足 ``SCOPE_INSUFFICIENT``
- 资源不可见 ``RESOURCE_NOT_VISIBLE``
- 参数错误 ``INVALID_ARGUMENT``
- 限流 ``RATE_LIMITED``
- 超时 ``TIMEOUT``
- 依赖不可用 ``DEPENDENCY_UNAVAILABLE``

约束：
- 保留原 HTTP 状态码（``statusForError`` / ``HTTPException.status_code``）；
- MCP 协议错误与工具业务拒绝分开：HTTP 握手失败（401/403 等）由传输层拒绝；
  工具业务拒绝由 ``ToolError`` 变成 ``result.isError=true``（见 :func:`toMcpToolError`）；
- 对外文案**不得**包含内部堆栈、异常类名链或明文密钥（经 ``redactSecrets``）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.domain.exceptions import (
    AuthFailedError,
    ConfigError,
    ConflictError,
    DataSourceError,
    DomainError,
    KnowledgeScopeError,
    LlmClientError,
    LLMUnavailableError,
    MilvusError,
    Nl2SqlError,
    NotFoundError,
    OntologyError,
    PermissionDeniedError,
    SqlSafetyError,
    TableAclUnavailable,
    ValidationError,
    statusForError,
)
from app.domain.schemas import ErrorResponse
from app.infrastructure.security.redaction import redactSecrets


class ErrorCategory(StrEnum):
    AUTH_INVALID = "AUTH_INVALID"
    SCOPE_INSUFFICIENT = "SCOPE_INSUFFICIENT"
    RESOURCE_NOT_VISIBLE = "RESOURCE_NOT_VISIBLE"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    DEPENDENCY_UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"


@dataclass(frozen=True)
class OpenApiFailure:
    """对外安全错误信封（不含原始异常文本 / 堆栈）。

    ``reasonCode`` 是**加性**内部字段（默认 None ⇒ 既有构造点逐字不变）：
    对外 ``details.code`` 仍取 ``code``（协议不变），而内部审计可用更细的
    原因码区分同一对外码下的不同成因（如「委托未启用」vs「客户端未授权」）。
    """

    category: ErrorCategory
    code: str
    httpStatus: int
    message: str
    retryable: bool = False
    reasonCode: str | None = None


class OpenApiException(Exception):
    """开放 API 适配器/端点内部使用的统一失败异常。"""

    def __init__(self, failure: OpenApiFailure) -> None:
        super().__init__(failure.message)
        self.failure = failure


def safePublicMessage(message: str | None, *, fallback: str) -> str:
    """密钥脱敏 + 去控制字符；空串回落固定文案。"""
    if not message:
        return fallback
    redacted = redactSecrets(str(message))
    cleaned = " ".join(redacted.split()).strip()
    if not cleaned:
        return fallback
    return cleaned


def classifyStatus(statusCode: int) -> ErrorCategory:
    """HTTP 状态码 → 七类之一（用于 HTTPException/外部异常瘦腰）。"""
    if statusCode == 401:
        return ErrorCategory.AUTH_INVALID
    if statusCode == 403:
        return ErrorCategory.SCOPE_INSUFFICIENT
    if statusCode == 404:
        return ErrorCategory.RESOURCE_NOT_VISIBLE
    if statusCode == 409:
        return ErrorCategory.INVALID_ARGUMENT
    if statusCode in (400, 405, 413, 415, 422):
        return ErrorCategory.INVALID_ARGUMENT
    if statusCode == 429:
        return ErrorCategory.RATE_LIMITED
    if statusCode in (408, 504):
        return ErrorCategory.TIMEOUT
    return ErrorCategory.DEPENDENCY_UNAVAILABLE


def _defaultMessageFor(category: ErrorCategory) -> str:
    return {
        ErrorCategory.AUTH_INVALID: "身份无效或已过期",
        ErrorCategory.SCOPE_INSUFFICIENT: "授权范围不足",
        ErrorCategory.RESOURCE_NOT_VISIBLE: "资源不存在或无权访问",
        ErrorCategory.INVALID_ARGUMENT: "请求参数不合法",
        ErrorCategory.RATE_LIMITED: "请求过于频繁，请稍后重试",
        ErrorCategory.TIMEOUT: "请求处理超时",
        ErrorCategory.DEPENDENCY_UNAVAILABLE: "依赖服务暂时不可用",
    }[category]


def classifyException(exc: BaseException) -> OpenApiFailure:
    """任意异常 → 七类统一失败信封（对外安全）。

    保留原 HTTP 状态（DomainError 走 ``statusForError``；HTTPException 读
    ``status_code``）；文案脱敏并屏蔽堆栈/内部细节。
    """
    # 已经是统一失败
    if isinstance(exc, OpenApiException):
        return exc.failure

    # 超时
    if isinstance(exc, (TimeoutError,)):
        return OpenApiFailure(
            category=ErrorCategory.TIMEOUT,
            code="REQUEST_TIMEOUT",
            httpStatus=504,
            message=_defaultMessageFor(ErrorCategory.TIMEOUT),
            retryable=True,
        )

    # FastAPI HTTPException / 既有认证异常（AuthenticationFailed/PermissionDenied 等）
    statusCode = getattr(exc, "status_code", None)
    if isinstance(statusCode, int):
        category = classifyStatus(statusCode)
        if category == ErrorCategory.SCOPE_INSUFFICIENT and isinstance(exc, PermissionDeniedError):
            category = ErrorCategory.SCOPE_INSUFFICIENT
        detailMsg = None
        detail = getattr(exc, "detail", None)
        if isinstance(detail, dict):
            detailMsg = detail.get("message")
        elif isinstance(detail, str):
            detailMsg = detail
        return OpenApiFailure(
            category=category,
            code=category.value,
            httpStatus=statusCode,
            message=safePublicMessage(
                detailMsg or getattr(exc, "message", None),
                fallback=_defaultMessageFor(category),
            ),
            retryable=statusCode in (408, 429, 503, 504),
        )

    # 领域异常（保留 statusForError 状态码）
    if isinstance(exc, AuthFailedError):
        return OpenApiFailure(
            ErrorCategory.AUTH_INVALID,
            "AUTH_INVALID",
            401,
            safePublicMessage(getattr(exc, "message", None), fallback=_defaultMessageFor(ErrorCategory.AUTH_INVALID)),
        )
    if isinstance(exc, (PermissionDeniedError, KnowledgeScopeError)):
        return OpenApiFailure(
            ErrorCategory.SCOPE_INSUFFICIENT,
            "SCOPE_INSUFFICIENT",
            403,
            safePublicMessage(getattr(exc, "message", None), fallback=_defaultMessageFor(ErrorCategory.SCOPE_INSUFFICIENT)),
        )
    if isinstance(exc, NotFoundError):
        return OpenApiFailure(
            ErrorCategory.RESOURCE_NOT_VISIBLE,
            "RESOURCE_NOT_VISIBLE",
            404,
            _defaultMessageFor(ErrorCategory.RESOURCE_NOT_VISIBLE),
        )
    if isinstance(exc, ConflictError):
        return OpenApiFailure(
            ErrorCategory.INVALID_ARGUMENT,
            "CONFLICT",
            409,
            safePublicMessage(getattr(exc, "message", None), fallback=_defaultMessageFor(ErrorCategory.INVALID_ARGUMENT)),
        )
    if isinstance(exc, ValidationError):
        return OpenApiFailure(
            ErrorCategory.INVALID_ARGUMENT,
            "INVALID_ARGUMENT",
            422,
            safePublicMessage(getattr(exc, "message", None), fallback=_defaultMessageFor(ErrorCategory.INVALID_ARGUMENT)),
        )
    if isinstance(exc, (TableAclUnavailable, LlmClientError, LLMUnavailableError, DataSourceError, MilvusError, Nl2SqlError, ConfigError, SqlSafetyError, OntologyError)):
        status = statusForError(exc) if isinstance(exc, DomainError) else 503
        return OpenApiFailure(
            ErrorCategory.DEPENDENCY_UNAVAILABLE,
            "DEPENDENCY_UNAVAILABLE",
            status if status >= 500 else 503,
            _defaultMessageFor(ErrorCategory.DEPENDENCY_UNAVAILABLE),
            retryable=True,
        )
    if isinstance(exc, DomainError):
        status = statusForError(exc)
        category = classifyStatus(status)
        return OpenApiFailure(
            category=category,
            code=category.value,
            httpStatus=status,
            message=safePublicMessage(
                getattr(exc, "message", None), fallback=_defaultMessageFor(category)
            ),
            retryable=status >= 500 or status == 429,
        )

    # 未知异常：不泄露堆栈 / 异常文案
    return OpenApiFailure(
        ErrorCategory.DEPENDENCY_UNAVAILABLE,
        "INTERNAL_ERROR",
        500,
        _defaultMessageFor(ErrorCategory.DEPENDENCY_UNAVAILABLE),
        retryable=True,
    )


def failureToErrorResponse(failure: OpenApiFailure, *, requestId: str | None = None) -> dict[str, Any]:
    """统一失败信封 → 既有 ``ErrorResponse`` 形状（details 带分类码）。"""
    details: dict[str, Any] = {"category": failure.category.value, "code": failure.code}
    if requestId:
        details["requestId"] = requestId
    return ErrorResponse(
        error=failure.message,
        detail=None,
        details=details,
    ).model_dump(by_alias=True)


def toMcpToolError(exc: BaseException):
    """异常 → FastMCP ``ToolError``（工具业务拒绝：``result.isError=true``）。

    与握手失败（HTTP 401/403 / JSON-RPC error）保持协议层区别。

    V1.5.2 D2（三端拒绝语义一致）：``code`` 与 ``category`` 不同时把
    reason code 带入文案（``[CATEGORY] CODE: message``）⇒ MCP 端可与 REST
    ``details.code`` 逐码对照（如 ``APPLICATION_NOT_AUTHORIZED`` /
    ``APP_DISABLED`` / ``DOMAIN_PORT_UNBOUND`` /
    ``VERSION_RESOURCES_UNAVAILABLE`` 彼此可区分）；``code == category``
    时保持既有 ``[CATEGORY] message`` 形状逐字不变（normalizer 仍按
    方括号内 ``category`` 解析）。
    """
    from fastmcp.exceptions import ToolError

    failure = classifyException(exc)
    if failure.code and failure.code != failure.category.value:
        return ToolError(
            f"[{failure.category.value}] {failure.code}: {failure.message}"
        )
    return ToolError(f"[{failure.category.value}] {failure.message}")


def isHandshakeFailure(statusCode: int | None, body: Any = None) -> bool:
    """是否为传输/握手层失败（而非工具业务拒绝）。

    - HTTP 层 401/403/404（握手被拒）→ True；
    - JSON-RPC 顶层 ``error`` 且无 ``result``（协议错误）→ True；
    - ``{"result": {"isError": true}}`` → False（工具业务拒绝）。
    """
    if statusCode is not None and statusCode in (401, 403, 404):
        return True
    if isinstance(body, dict):
        if "result" in body:
            result = body.get("result")
            if isinstance(result, dict) and result.get("isError") is True:
                return False
            return False
        if "error" in body:
            return True
    return statusCode is not None and statusCode >= 400


__all__ = [
    "ErrorCategory",
    "OpenApiException",
    "OpenApiFailure",
    "classifyException",
    "classifyStatus",
    "failureToErrorResponse",
    "isHandshakeFailure",
    "safePublicMessage",
    "toMcpToolError",
]
