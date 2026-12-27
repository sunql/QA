"""P1-10 · T01/T02 契约单元测试（无 IO 的纯逻辑）。

覆盖：
- T01 映射表：MCP 工具归属完整、外部白名单只含只读项、两个 Wiki 写工具不开放；
- T02 错误分类：七类统一归类、保留 HTTP 状态、脱敏不泄露堆栈/密钥；
- T02 对照器：忽略文案/顺序/随机标识；缺引用 / 范围扩大 / 拒绝包装成成功空集必须失败；
- 握手失败 vs 工具业务拒绝协议层区分。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.exceptions import (
    AuthFailedError,
    DataSourceError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
    classifyException,
    failureToErrorResponse,
    isHandshakeFailure,
    toMcpToolError,
)
from app.services.open_api_normalizer import (
    ContractViolation,
    assertParity,
    compareOutcomes,
    normalizeMcpResponse,
    normalizeOutcome,
)
from app.services.open_api_registry import (
    EXTERNAL_MCP_ALLOWED_TOOLS,
    MCP_TOOL_SPECS,
    OPEN_REST_OPERATIONS,
    SIDE_EFFECT_READ,
    WIKI_WRITE_TOOLS,
    isExternalMcpToolAllowed,
    mcpSpecByTool,
    openOperationByPathAndMethods,
    openOperationByRoute,
)


def _fact(
    *,
    org: str = "A",
    rowKey: str = "PO01-10",
    metric: str = "overdue_open_qty",
    value: object = 30,
    unit: str = "件",
    citations: list[dict[str, str]] | None = None,
) -> dict:
    if citations is None:
        citations = [
            {
                "documentId": "DOC-1",
                "versionId": "v1",
                "locator": "page:1#table:row:1",
            }
        ]
    return {
        "organization": org,
        "rowKey": rowKey,
        "metric": metric,
        "value": value,
        "unit": unit,
        "citations": citations,
    }


# ---------------------------------------------------------------------------
# T01 映射表
# ---------------------------------------------------------------------------


def test_mcpSpecs_coverAllTenTools() -> None:
    expected = {
        "wiki_status",
        "wiki_search",
        "wiki_read",
        "wiki_graph_insights",
        "wiki_graph_communities",
        "wiki_preview_classify",
        "wiki_preview_relations",
        "wiki_preview_community_topic",
        "wiki_update_dimension",
        "wiki_update_community_topic",
    }
    specs = mcpSpecByTool()
    assert set(specs) == expected
    assert len(MCP_TOOL_SPECS) == 10
    for spec in MCP_TOOL_SPECS:
        assert spec.version
        assert spec.inputSummary
        assert spec.outputSummary
        assert spec.scopes
        assert spec.internalService
        assert spec.sideEffect


def test_externalAllowlist_isReadOnlyOnly_andExcludesWikiWriteTools() -> None:
    assert {
        "wiki_update_dimension",
        "wiki_update_community_topic",
    } == WIKI_WRITE_TOOLS
    assert EXTERNAL_MCP_ALLOWED_TOOLS.isdisjoint(WIKI_WRITE_TOOLS)
    for toolName in EXTERNAL_MCP_ALLOWED_TOOLS:
        spec = mcpSpecByTool()[toolName]
        assert spec.sideEffect == SIDE_EFFECT_READ
    # 默认不开放：写工具、预览工具、未知工具一律拒绝
    assert not isExternalMcpToolAllowed("wiki_update_dimension")
    assert not isExternalMcpToolAllowed("wiki_update_community_topic")
    assert not isExternalMcpToolAllowed("wiki_preview_classify")
    assert not isExternalMcpToolAllowed("unknown_tool")


def test_openRestOperations_areTwoReadOnlyOps_andRouteMatching() -> None:
    assert {op.operationId for op in OPEN_REST_OPERATIONS} == {
        "app_query",
        "app_evidence",
    }
    for spec in OPEN_REST_OPERATIONS:
        assert spec.sideEffect == SIDE_EFFECT_READ
    assert openOperationByRoute("POST", "/api/v1/open/apps/appA/query").operationId == "app_query"
    assert (
        openOperationByRoute(
            "GET", "/api/v1/open/apps/appA/runs/run-1/evidence"
        ).operationId
        == "app_evidence"
    )
    assert openOperationByRoute("DELETE", "/api/v1/open/apps/appA/query") is None
    assert len(openOperationByPathAndMethods("/api/v1/open/apps/appA/query")) == 1


# ---------------------------------------------------------------------------
# T02 错误分类
# ---------------------------------------------------------------------------


def test_errorClassification_coversSevenCategories_andPreservesStatus() -> None:
    assert classifyException(AuthFailedError("token expired")).category == ErrorCategory.AUTH_INVALID
    assert classifyException(AuthFailedError("token expired")).httpStatus == 401

    denied = classifyException(PermissionDeniedError("forbidden"))
    assert denied.category == ErrorCategory.SCOPE_INSUFFICIENT
    assert denied.httpStatus == 403

    missing = classifyException(NotFoundError("secret resource id=7"))
    assert missing.category == ErrorCategory.RESOURCE_NOT_VISIBLE
    assert missing.httpStatus == 404
    assert "id=7" not in missing.message

    invalid = classifyException(ValidationError("question too long"))
    assert invalid.category == ErrorCategory.INVALID_ARGUMENT
    assert invalid.httpStatus == 422

    timeout = classifyException(TimeoutError("upstream timed out"))
    assert timeout.category == ErrorCategory.TIMEOUT
    assert timeout.httpStatus == 504

    dependency = classifyException(DataSourceError("connect refused"))
    assert dependency.category == ErrorCategory.DEPENDENCY_UNAVAILABLE
    assert dependency.httpStatus == 503


def test_errorClassification_neverLeaksSecretOrStack() -> None:
    failure = classifyException(
        RuntimeError("Traceback (most recent call last): key sk-supersecret123 at /app/x.py")
    )
    assert failure.category == ErrorCategory.DEPENDENCY_UNAVAILABLE
    assert "sk-supersecret123" not in failure.message
    assert "Traceback" not in failure.message
    assert "/app/x.py" not in failure.message

    envelope = failureToErrorResponse(failure, requestId="req-1")
    assert envelope["success"] is False
    assert envelope["details"]["category"] == ErrorCategory.DEPENDENCY_UNAVAILABLE.value
    assert envelope["details"]["requestId"] == "req-1"


def test_errorClassification_rateLimitedAndConflictPreserveStatus() -> None:
    from fastapi import HTTPException

    rate = classifyException(HTTPException(status_code=429, detail="too many requests"))
    assert rate.category == ErrorCategory.RATE_LIMITED
    assert rate.httpStatus == 429

    conflict = classifyException(
        __import__("app.domain.exceptions", fromlist=["ConflictError"]).ConflictError("dup")
    )
    assert conflict.category == ErrorCategory.INVALID_ARGUMENT
    assert conflict.httpStatus == 409


def test_mcpToolErrorDistinguishesBusinessRejection_fromHandshakeFailure() -> None:
    err = toMcpToolError(NotFoundError("missing"))
    assert "RESOURCE_NOT_VISIBLE" in str(err)

    assert isHandshakeFailure(401, None) is True
    assert isHandshakeFailure(403, {"success": False}) is True
    assert isHandshakeFailure(200, {"jsonrpc": "2.0", "error": {"code": -1}}) is True
    assert (
        isHandshakeFailure(
            200, {"jsonrpc": "2.0", "result": {"isError": True, "content": []}}
        )
        is False
    )

    handshake = normalizeMcpResponse(401, {"detail": {"code": "AUTH_INVALID"}})
    assert handshake.outcome == "handshake_failure"
    rejection = normalizeMcpResponse(
        200,
        {
            "jsonrpc": "2.0",
            "result": {
                "isError": True,
                "content": [
                    {"type": "text", "text": "[SCOPE_INSUFFICIENT] 授权范围不足"}
                ],
            },
        },
    )
    assert rejection.outcome == "tool_rejection"
    assert rejection.category == "SCOPE_INSUFFICIENT"


def test_mcpToolErrorCarriesReasonCode_whenDifferentFromCategory() -> None:
    """V1.5.2 D2：MCP 业务拒绝须携带与 REST ``details.code`` 一致的 reason code。

    否则同一 category 下的不同拒绝（``APPLICATION_NOT_AUTHORIZED`` vs 通用
    ``SCOPE_INSUFFICIENT``；``DOMAIN_PORT_UNBOUND`` vs
    ``VERSION_RESOURCES_UNAVAILABLE``）在 MCP 端无法逐码对照，
    「未绑定 503 与业务依赖不可用」也无法区分。
    """
    delegated = toMcpToolError(
        OpenApiException(
            OpenApiFailure(
                ErrorCategory.SCOPE_INSUFFICIENT,
                "APPLICATION_NOT_AUTHORIZED",
                403,
                "应用不存在或无权访问",
            )
        )
    )
    assert str(delegated) == (
        "[SCOPE_INSUFFICIENT] APPLICATION_NOT_AUTHORIZED: 应用不存在或无权访问"
    )
    normalized = normalizeMcpResponse(
        200,
        {
            "jsonrpc": "2.0",
            "result": {
                "isError": True,
                "content": [{"type": "text", "text": str(delegated)}],
            },
        },
    )
    assert normalized.outcome == "tool_rejection"
    assert normalized.category == "SCOPE_INSUFFICIENT"

    unbound = toMcpToolError(
        OpenApiException(
            OpenApiFailure(
                ErrorCategory.DEPENDENCY_UNAVAILABLE,
                "DOMAIN_PORT_UNBOUND",
                503,
                "领域执行端口未就绪",
            )
        )
    )
    unavailable = toMcpToolError(
        OpenApiException(
            OpenApiFailure(
                ErrorCategory.DEPENDENCY_UNAVAILABLE,
                "VERSION_RESOURCES_UNAVAILABLE",
                503,
                "应用版本引用的资源当前不可用",
            )
        )
    )
    assert "DOMAIN_PORT_UNBOUND" in str(unbound)
    assert "VERSION_RESOURCES_UNAVAILABLE" in str(unavailable)
    assert str(unbound) != str(unavailable)

    # code 与 category 相同 ⇒ 既有形状逐字不变
    same = toMcpToolError(
        OpenApiException(
            OpenApiFailure(
                ErrorCategory.RESOURCE_NOT_VISIBLE,
                "RESOURCE_NOT_VISIBLE",
                404,
                "资源不存在或无权访问",
            )
        )
    )
    assert str(same) == "[RESOURCE_NOT_VISIBLE] 资源不存在或无权访问"


# ---------------------------------------------------------------------------
# T02 对照器（必须失败的反例）
# ---------------------------------------------------------------------------


def test_normalizer_ignoresWordingOrderAndRandomIds() -> None:
    expected = {
        "outcome": "ok",
        "answer": "A 组织逾期 1 行共 30 件",
        "requestId": "req-internal-1",
        "executionId": "exec-1",
        "facts": [_fact()],
    }
    actual = {
        "outcome": "ok",
        "answer": "统计口径：逾期未交为 30 件（另一套措辞）",
        "requestId": "req-rest-999",
        "executionId": "exec-2",
        "runId": "run-xyz",
        "facts": [
            {
                "org": "A",
                "businessRowKey": "PO01-10",
                "metricName": "overdue_open_qty",
                "metricValue": "30.0",
                "unit": "件",
                "evidence": [
                    {
                        "docId": "DOC-1",
                        "version": "v1",
                        "locator": "page:1#table:row:1",
                    }
                ],
            }
        ],
    }
    assertParity(expected, actual, actualSurface="rest")


def test_comparator_failsWhenOneCitationMissing() -> None:
    expected = {
        "outcome": "ok",
        "facts": [
            _fact(
                citations=[
                    {"documentId": "DOC-1", "versionId": "v1", "locator": "p1"},
                    {"documentId": "DOC-2", "versionId": "v2", "locator": "p2"},
                ]
            )
        ],
    }
    actual = {
        "outcome": "ok",
        "facts": [
            _fact(
                citations=[
                    {"documentId": "DOC-1", "versionId": "v1", "locator": "p1"},
                ]
            )
        ],
    }
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, actual)
    assert any(diff.startswith("MISSING_CITATION") for diff in excInfo.value.diffs)


def test_comparator_failsWhenEvidenceVersionOrLocatorDiffers() -> None:
    expected = {"outcome": "ok", "facts": [_fact()]}
    versionDiff = {
        "outcome": "ok",
        "facts": [
            _fact(
                citations=[
                    {"documentId": "DOC-1", "versionId": "v2", "locator": "page:1#table:row:1"}
                ]
            )
        ],
    }
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, versionDiff)
    assert any(diff.startswith("EVIDENCE_VERSION_MISMATCH") for diff in excInfo.value.diffs)

    locatorDiff = {
        "outcome": "ok",
        "facts": [
            _fact(
                citations=[
                    {"documentId": "DOC-1", "versionId": "v1", "locator": "page:9#table:row:1"}
                ]
            )
        ],
    }
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, locatorDiff)
    assert any(diff.startswith("LOCATOR_MISMATCH") for diff in excInfo.value.diffs)


def test_comparator_failsWhenScopeExpanded() -> None:
    expected = {"outcome": "ok", "facts": [_fact(org="A")]}
    expandedOrg = {
        "outcome": "ok",
        "facts": [
            _fact(org="A"),
            _fact(org="B", rowKey="PO01-10", value=80),
        ],
    }
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, expandedOrg, allowedOrganizations={"A"})
    assert any(diff.startswith("SCOPE_EXPANSION") for diff in excInfo.value.diffs)

    extraRow = {
        "outcome": "ok",
        "facts": [
            _fact(org="A", rowKey="PO01-10"),
            _fact(org="A", rowKey="PO02-10", value=40),
        ],
    }
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, extraRow, allowedOrganizations={"A"})
    assert any(diff.startswith("SCOPE_EXPANSION") for diff in excInfo.value.diffs)


def test_comparator_failsWhenRefusalWrappedAsSuccessEmptySet() -> None:
    expectedRefusal = {"outcome": "denied", "category": "SCOPE_INSUFFICIENT"}
    wrappedSuccess = {"outcome": "ok", "facts": [], "answer": "没有数据"}
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expectedRefusal, wrappedSuccess)
    assert any(diff.startswith("REFUSAL_AS_SUCCESS_EMPTY") for diff in excInfo.value.diffs)

    # 错误信封被包装成成功空集同样失败
    fromAppError = normalizeOutcome(
        {"success": False, "error": "授权范围不足", "details": {"category": "SCOPE_INSUFFICIENT"}},
        surface="rest",
    )
    assert fromAppError.outcome == "error"
    diffs = compareOutcomes(
        normalizeOutcome({"outcome": "denied"}),
        normalizeOutcome({"outcome": "ok", "facts": []}),
    )
    assert any(d.startswith("REFUSAL_AS_SUCCESS_EMPTY") for d in diffs)


def test_comparator_failsOnValueAndUnitMismatch() -> None:
    expected = {"outcome": "ok", "facts": [_fact(value=30, unit="件")]}
    wrongValue = {"outcome": "ok", "facts": [_fact(value=60, unit="件")]}
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, wrongValue)
    assert any(diff.startswith("VALUE_MISMATCH") for diff in excInfo.value.diffs)

    wrongUnit = {"outcome": "ok", "facts": [_fact(value=30, unit="箱")]}
    with pytest.raises(ContractViolation) as excInfo:
        assertParity(expected, wrongUnit)
    assert any(diff.startswith("UNIT_MISMATCH") for diff in excInfo.value.diffs)


def test_openApiFailureThroughExceptionPreservesFailure() -> None:
    failure = OpenApiFailure(
        ErrorCategory.TIMEOUT, "REQUEST_TIMEOUT", 504, "请求处理超时", retryable=True
    )
    assert classifyException(OpenApiException(failure)) is failure
    assert normalizeOutcome({"outcome": "ok", "facts": [_fact()]}, surface="internal").rows[0].value == Decimal("30")
