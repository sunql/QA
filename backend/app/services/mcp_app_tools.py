"""INT-05 · 开放面 AI 应用 MCP 工具（``app_query`` / ``app_evidence``）。

## 为什么需要

INT-05 的验收要求「两应用三端（内部 / REST / MCP）行键、指标、单位、引用版本
与拒绝语义一致」。REST 面已有 ``app_query`` / ``app_evidence``
（``app/api/v1/open_api.py``），**MCP 面此前没有任何 AI 应用工具** ⇒
「三端」里的 MCP 端是空的 ⇒ 本模块补上。

## 与 REST 面**同源**（拒绝语义一致的关键）

MCP 工具**不复用 REST HTTP**（避免 HTTP 自调循环），而是与 REST 路由共用：

- 同一委托解析器 ``AiApplicationDelegationResolver``（客户端 / 受托范围 /
  用户当前权限 / 应用清单交集，全部服务端解析）；
- 同一适配器 ``OpenApiReadOnlyAdapter``（主体二次校验、筛选收窄、超时、
  统一错误分类、跨应用运行 404）；
- 同一只读业务端口（``buildOpenApiDomainPort()``，未配置 ⇒ 503）。

⇒ 同一身份、同一应用下，MCP 与 REST 的拒绝码与结果字段一致。

## 默认拒绝

- 工具**始终注册**（发现面是事实），但**外部** MCP 发现/调用按开关放行：
  ``ENABLE_OPEN_API_DOMAIN_PORT`` 关 ⇒ 外部不可见不可调（见
  ``app.services.mcp_external_guard``）；
- 工具自身再校验一次：未配置端口 ⇒ 503 ``DOMAIN_PORT_UNBOUND``；
  委托未生效 ⇒ 403。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import ValidationError as PydanticValidationError

from app.api.mcp_auth import getMcpCurrentUser
from app.domain.open_api_schemas import (
    OPEN_DEFAULT_EVIDENCE_LIMIT,
    OPEN_DEFAULT_TIMEOUT_MS,
    OpenQueryFilters,
    OpenQueryRequest,
)
from app.infrastructure.database import getSessionFactory
from app.services.open_api_adapter import (
    SCOPE_OPEN_EVIDENCE,
    SCOPE_OPEN_QUERY,
    OpenApiReadOnlyAdapter,
    newRequestId,
)
from app.services.open_api_delegation import AiApplicationDelegationResolver
from app.services.open_api_domain_port import buildOpenApiDomainPort
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    toMcpToolError,
)

logger = logging.getLogger(__name__)

#: 工具对外文案上限（与 wiki 工具一致，避免把 LLM 上下文塞爆）。
_MAX_RESPONSE_CHARS = 50_000


def _json(data: Any) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    if len(text) > _MAX_RESPONSE_CHARS:
        return text[:_MAX_RESPONSE_CHARS] + "\n\n[truncated]"
    return text


def _identityFailure() -> OpenApiException:
    """身份不可信（非服务端校验过的真实身份）⇒ 拒绝。

    与 REST 面同一口径：``isRealIdentity`` 为假（stdio 进程身份 / 匿名）⇒
    **没有**可信最终用户 ⇒ 绝不回落服务账号或管理员。
    """
    return OpenApiException(
        OpenApiFailure(
            ErrorCategory.AUTH_INVALID,
            "IDENTITY_UNTRUSTED",
            403,
            "身份无效或未启用",
        )
    )


async def _resolvePrincipal(
    *,
    appId: str,
    requiredScope: str,
) -> tuple[Any, str]:
    """解析开放面主体（与 REST 面同一委托链）。"""
    currentUser = getMcpCurrentUser()
    if not currentUser.isRealIdentity:
        raise _identityFailure()
    async with getSessionFactory()() as session:
        principal = await AiApplicationDelegationResolver().resolve(
            session,
            user=currentUser,
            appId=appId,
            requiredScope=requiredScope,
        )
    return principal, newRequestId()


def _adapter() -> OpenApiReadOnlyAdapter:
    return OpenApiReadOnlyAdapter(buildOpenApiDomainPort())


def _invalidArgumentFailure() -> OpenApiException:
    """请求参数不合法（与 REST 面同一 ``INVALID_ARGUMENT`` 分类）。"""
    return OpenApiException(
        OpenApiFailure(
            ErrorCategory.INVALID_ARGUMENT,
            "INVALID_ARGUMENT",
            422,
            "请求参数不合法",
        )
    )


def registerOpenAppTools(mcp: FastMCP) -> None:
    """把开放面 AI 应用工具注册到 MCP server（**只读**）。"""

    @mcp.tool(
        name="app_query",
        description=(
            "开放面只读问答：按应用（app_id）提问，返回答案、事实（行键/指标/单位）"
            "与引用版本。需真实 Bearer 身份与有效委托；未授权一律拒绝。"
        ),
        tags={"readonly"},
    )
    async def app_query(
        app_id: str,
        question: str,
        filters: dict[str, Any] | None = None,
        session_handle: str | None = None,
        timeout_ms: int = OPEN_DEFAULT_TIMEOUT_MS,
    ) -> str:
        try:
            principal, requestId = await _resolvePrincipal(
                appId=app_id, requiredScope=SCOPE_OPEN_QUERY
            )
            try:
                dto = OpenQueryRequest(
                    question=question,
                    filters=OpenQueryFilters(**(filters or {})),
                    session_handle=session_handle,
                    timeout_ms=timeout_ms,
                )
            except PydanticValidationError as exc:
                logger.info("MCP app_query 参数不合法: %s", exc.error_count())
                raise _invalidArgumentFailure() from exc
            response = await _adapter().query(
                principal=principal,
                appId=app_id,
                dto=dto,
                requestId=requestId,
            )
            return _json(response.model_dump(by_alias=True, mode="json"))
        except OpenApiException as exc:
            raise toMcpToolError(exc) from exc
        except ToolError:
            raise
        except RuntimeError as exc:
            # 身份未设置（外部 MCP 请求缺少本次请求的已认证身份）⇒ 拒绝
            raise toMcpToolError(_identityFailure()) from exc
        except Exception as exc:  # noqa: BLE001 —— 统一脱敏分类
            logger.warning("MCP app_query 失败: %s", type(exc).__name__)
            raise toMcpToolError(exc) from exc

    @mcp.tool(
        name="app_evidence",
        description=(
            "开放面只读证据：按应用（app_id）与运行号（run_id）取引用证据，"
            "每次调用重新鉴权；跨应用运行号一律按「不存在」拒绝。"
        ),
        tags={"readonly"},
    )
    async def app_evidence(
        app_id: str,
        run_id: str,
        execution_id: str | None = None,
        limit: int = OPEN_DEFAULT_EVIDENCE_LIMIT,
        offset: int = 0,
    ) -> str:
        try:
            principal, requestId = await _resolvePrincipal(
                appId=app_id, requiredScope=SCOPE_OPEN_EVIDENCE
            )
            response = await _adapter().evidence(
                principal=principal,
                appId=app_id,
                runId=run_id,
                executionId=execution_id,
                limit=limit,
                offset=offset,
                requestId=requestId,
            )
            return _json(response.model_dump(by_alias=True, mode="json"))
        except OpenApiException as exc:
            raise toMcpToolError(exc) from exc
        except ToolError:
            raise
        except RuntimeError as exc:
            raise toMcpToolError(_identityFailure()) from exc
        except Exception as exc:  # noqa: BLE001 —— 统一脱敏分类
            logger.warning("MCP app_evidence 失败: %s", type(exc).__name__)
            raise toMcpToolError(exc) from exc


__all__ = ["registerOpenAppTools"]
