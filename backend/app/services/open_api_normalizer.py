"""开放 API 三端结果规范化与对照器（P1-10 · T02）。

用途：内部 / REST / MCP 三端返回的同一业务事实，在**固定口径**下比较：
- 比较键：组织、业务行键、指标值、单位、证据版本、定位；
- 忽略：文案（answer）、顺序、随机标识（requestId / runId / executionId）。

必须失败的反例（T02 完成判据）：
1. 缺一条引用（``MISSING_CITATION``）；
2. 范围扩大（``SCOPE_EXPANSION``：出现未授权组织 / 预期之外的业务行）；
3. 拒绝被包装为成功空集（``REFUSAL_AS_SUCCESS_EMPTY``）。

同时区分：
- 握手失败（HTTP 401/403/404 或 JSON-RPC error，无 result）→ ``handshake_failure``；
- 工具业务拒绝（``result.isError=true``）→ ``tool_rejection``；
- 正常成功 → ``ok``。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from app.services.open_api_errors import isHandshakeFailure

OutcomeKind = Literal[
    "ok",
    "denied",
    "error",
    "timeout",
    "handshake_failure",
    "tool_rejection",
]

_DENIED_VALUES = frozenset({"denied", "rejected", "forbidden", "refused"})
_ERROR_VALUES = frozenset({"error", "failed", "failure"})
_TIMEOUT_VALUES = frozenset({"timeout", "timed_out", "timedout"})
_OK_VALUES = frozenset({"ok", "success", "succeeded", "complete", "completed"})

_CITATION_ALIASES = ("citations", "evidence", "references", "evidenceRefs")
_ANSWER_KEYS = ("answer", "finalAnswer", "final_answer", "text")


class ContractViolation(AssertionError):
    """契约对照失败（携带差异列表）。"""

    def __init__(self, diffs: tuple[str, ...]) -> None:
        super().__init__("; ".join(diffs))
        self.diffs = diffs


@dataclass(frozen=True)
class CitationRef:
    documentId: str
    versionId: str
    locator: str


@dataclass(frozen=True)
class FactRow:
    organization: str
    rowKey: str
    metric: str
    value: Decimal | None
    unit: str
    citations: tuple[CitationRef, ...]


@dataclass(frozen=True)
class NormalizedOutcome:
    outcome: OutcomeKind
    rows: tuple[FactRow, ...]
    category: str | None = None
    appVersion: str | None = None
    executionId: str | None = None
    runId: str | None = None
    requestId: str | None = None
    malformed: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# 规范化
# ---------------------------------------------------------------------------


def _firstMapping(payload: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in payload:
            return payload[key]
    return None


def _asText(value: Any) -> str:
    return "" if value is None else str(value)


def _asDecimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _normalizeCitation(raw: Any) -> CitationRef:
    if not isinstance(raw, Mapping):
        return CitationRef("", "", "")
    documentId = _asText(
        _firstMapping(raw, ("documentId", "document_id", "docId", "doc_id", "assetId"))
    )
    versionId = _asText(
        _firstMapping(raw, ("versionId", "version_id", "version", "effectiveVersion"))
    )
    locator = _firstMapping(
        raw,
        ("locator", "location", "pointer", "originalPointer", "original_pointer"),
    )
    if isinstance(locator, Mapping):
        locator = json.dumps(locator, ensure_ascii=False, sort_keys=True)
    return CitationRef(documentId=documentId, versionId=versionId, locator=_asText(locator))


def _normalizeFact(raw: Mapping[str, Any]) -> tuple[FactRow | None, str | None]:
    organization = _asText(
        _firstMapping(raw, ("organization", "organizationCode", "organization_code", "org", "orgCode"))
    )
    rowKey = _asText(
        _firstMapping(raw, ("rowKey", "row_key", "businessRowKey", "business_row_key", "orderLineKey", "order_line_key", "key"))
    )
    metric = _asText(_firstMapping(raw, ("metric", "metricName", "metric_name", "metricId", "metric_id")))
    unit = _asText(_firstMapping(raw, ("unit", "uom", "unitCode")))
    rawValue = _firstMapping(raw, ("value", "metricValue", "metric_value", "qty", "quantity"))

    # 缺必要条件 → 记录 malformed（比较阶段必失败）
    missing: list[str] = []
    if not organization:
        missing.append("organization")
    if not rowKey:
        missing.append("rowKey")
    if not metric:
        missing.append("metric")
    if not unit:
        missing.append("unit")
    value = _asDecimal(rawValue)
    if rawValue is not None and value is None:
        missing.append("value")

    citationRaw = _firstMapping(raw, _CITATION_ALIASES) or ()
    if isinstance(citationRaw, Mapping):
        citationItems = [citationRaw]
    elif isinstance(citationRaw, (list, tuple)):
        citationItems = list(citationRaw)
    else:
        citationItems = []
    citations = tuple(
        sorted(
            {_normalizeCitation(item) for item in citationItems},
            key=lambda c: (c.documentId, c.versionId, c.locator),
        )
    )
    if missing:
        return None, f"FACT {organization or '?'}/{rowKey or '?'} 缺字段: {','.join(missing)}"
    return FactRow(
        organization=organization,
        rowKey=rowKey,
        metric=metric,
        value=value,
        unit=unit,
        citations=citations,
    ), None


def _extractOutcomeToken(payload: Mapping[str, Any]) -> str | None:
    raw = _firstMapping(payload, ("outcome", "status", "resultStatus"))
    if raw is None:
        return None
    token = str(raw).strip().lower()
    if token in _OK_VALUES:
        return "ok"
    if token in _DENIED_VALUES:
        return "denied"
    if token in _ERROR_VALUES:
        return "error"
    if token in _TIMEOUT_VALUES:
        return "timeout"
    return "error" if token else None


def _extractCategory(payload: Mapping[str, Any]) -> str | None:
    raw = _firstMapping(payload, ("category", "errorCategory", "error_category", "code"))
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    details = payload.get("details")
    if isinstance(details, Mapping):
        cat = details.get("category")
        if isinstance(cat, str) and cat.strip():
            return cat.strip()
    errorObj = payload.get("error")
    if isinstance(errorObj, Mapping):
        cat = errorObj.get("category") or errorObj.get("code")
        if isinstance(cat, str) and cat.strip():
            return cat.strip()
    return None


def _maybeUnwrapMcpPayload(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    """若给定 MCP tools/call 响应形状，剥出内层 JSON 或拒绝标记。"""
    container = payload
    if "result" in payload and isinstance(payload["result"], Mapping):
        container = payload["result"]
    content = container.get("content")
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, Mapping) and isinstance(first.get("text"), str):
            text = first["text"].strip()
            try:
                parsed = json.loads(text)
                if isinstance(parsed, Mapping):
                    merged = dict(parsed)
                    if container.get("isError") is True:
                        merged.setdefault("outcome", "error")
                    return merged
            except json.JSONDecodeError:
                pass
    return container


def _mcpTextIsError(payload: Mapping[str, Any]) -> bool:
    container = payload
    if "result" in payload and isinstance(payload["result"], Mapping):
        container = payload["result"]
    return container.get("isError") is True


def _parseCategoryFromText(text: str) -> str | None:
    stripped = text.strip()
    if stripped.startswith("[") and "]" in stripped:
        return stripped[1 : stripped.index("]")].strip()
    return None


def normalizeOutcome(payload: Mapping[str, Any], *, surface: str = "internal") -> NormalizedOutcome:
    """把单端响应规范化为可比较结果（忽略文案/顺序/随机标识）。"""
    if not isinstance(payload, Mapping):
        return NormalizedOutcome(outcome="error", rows=(), category="INVALID_ARGUMENT")

    original = payload
    isMcpError = _mcpTextIsError(original)
    inner = _maybeUnwrapMcpPayload(payload)

    if isMcpError:
        # 工具业务拒绝：解析分类但**绝不**当成成功空集
        text = ""
        container = original.get("result") if isinstance(original.get("result"), Mapping) else original
        content = container.get("content") if isinstance(container, Mapping) else None
        if isinstance(content, list) and content and isinstance(content[0], Mapping):
            text = str(content[0].get("text") or "")
        category = _parseCategoryFromText(text) or _extractCategory(inner)
        return NormalizedOutcome(
            outcome="tool_rejection",
            rows=(),
            category=category,
        )

    # 失败信封（success=false / error 字段 / HTTP ErrorResponse）
    if inner.get("success") is False:
        category = _extractCategory(inner)
        return NormalizedOutcome(
            outcome="timeout" if category == "TIMEOUT" else "error",
            rows=(),
            category=category,
            requestId=_asText(_firstMapping(inner, ("requestId", "request_id"))) or None,
        )

    outcomeToken = _extractOutcomeToken(inner)
    if outcomeToken is None and "error" in inner and inner.get("error"):
        outcomeToken = "error"
    if outcomeToken is None:
        outcomeToken = "ok"

    category = _extractCategory(inner)
    if outcomeToken in ("denied", "error", "timeout"):
        normalizedKind: OutcomeKind = (
            "timeout" if outcomeToken == "timeout" else ("denied" if outcomeToken == "denied" else "error")
        )
        return NormalizedOutcome(
            outcome=normalizedKind,
            rows=(),
            category=category,
            appVersion=_asText(_firstMapping(inner, ("appVersion", "app_version"))) or None,
            executionId=_asText(_firstMapping(inner, ("executionId", "execution_id"))) or None,
            runId=_asText(_firstMapping(inner, ("runId", "run_id"))) or None,
            requestId=_asText(_firstMapping(inner, ("requestId", "request_id"))) or None,
        )

    factsRaw = _firstMapping(inner, ("facts", "rows", "data"))
    if factsRaw is None:
        factsRaw = inner.get("items") if surface == "internal" else None
    if isinstance(factsRaw, Mapping):
        factsRaw = factsRaw.get("rows") or factsRaw.get("facts") or []
    if not isinstance(factsRaw, (list, tuple)):
        factsRaw = []

    rows: list[FactRow] = []
    malformed: list[str] = []
    for rawFact in factsRaw:
        if not isinstance(rawFact, Mapping):
            malformed.append("FACT 非对象")
            continue
        row, problem = _normalizeFact(rawFact)
        if problem:
            malformed.append(problem)
        elif row is not None:
            rows.append(row)

    rows.sort(key=lambda r: (r.organization, r.rowKey, r.metric, str(r.value), r.unit))
    return NormalizedOutcome(
        outcome="ok",
        rows=tuple(rows),
        category=category,
        appVersion=_asText(_firstMapping(inner, ("appVersion", "app_version"))) or None,
        executionId=_asText(_firstMapping(inner, ("executionId", "execution_id"))) or None,
        runId=_asText(_firstMapping(inner, ("runId", "run_id"))) or None,
        requestId=_asText(_firstMapping(inner, ("requestId", "request_id"))) or None,
        malformed=tuple(malformed),
    )


def normalizeMcpResponse(statusCode: int | None, body: Any) -> NormalizedOutcome:
    """MCP 响应 → 规范化结果；先区分握手失败与工具业务拒绝。"""
    if isHandshakeFailure(statusCode, body):
        category = None
        if isinstance(body, Mapping):
            err = body.get("error")
            if isinstance(err, Mapping) and isinstance(err.get("message"), str):
                category = _parseCategoryFromText(err["message"])
        return NormalizedOutcome(outcome="handshake_failure", rows=(), category=category)
    if isinstance(body, Mapping):
        flattened = dict(body)
        if "result" in body:
            flattened.setdefault("jsonrpc", body.get("jsonrpc"))
        return normalizeOutcome(flattened, surface="mcp")
    return NormalizedOutcome(outcome="error", rows=(), category="INVALID_ARGUMENT")


# ---------------------------------------------------------------------------
# 对照
# ---------------------------------------------------------------------------


def _cellKey(row: FactRow) -> tuple[str, str, str]:
    return (row.organization, row.rowKey, row.metric)


def _compareCitations(
    expected: FactRow,
    actual: FactRow,
    *,
    evidenceRequired: bool,
) -> list[str]:
    diffs: list[str] = []
    where = f"{expected.organization}/{expected.rowKey}/{expected.metric}"
    if evidenceRequired and not actual.citations:
        diffs.append(f"MISSING_CITATION: {where} 实际无引用")
    expectedSet = set(expected.citations)
    actualSet = set(actual.citations)
    missing = expectedSet - actualSet
    extra = actualSet - expectedSet
    for cite in sorted(missing, key=lambda c: (c.documentId, c.versionId, c.locator)):
        sameDoc = [c for c in actualSet if c.documentId and c.documentId == cite.documentId]
        if not sameDoc:
            diffs.append(
                f"MISSING_CITATION: {where} 缺引用 doc={cite.documentId or '?'} version={cite.versionId or '?'}"
            )
            continue
        sameVersion = [c for c in sameDoc if c.versionId == cite.versionId]
        if not sameVersion:
            diffs.append(
                f"EVIDENCE_VERSION_MISMATCH: {where} doc={cite.documentId} 期望版本 {cite.versionId} 实际 {sameDoc[0].versionId}"
            )
            continue
        diffs.append(
            f"LOCATOR_MISMATCH: {where} doc={cite.documentId} 版本 {cite.versionId} 期望定位 {cite.locator} 实际 {sameVersion[0].locator}"
        )
    if extra and not missing:
        for cite in sorted(extra, key=lambda c: (c.documentId, c.versionId, c.locator)):
            diffs.append(
                f"EXTRA_CITATION: {where} 多出引用 doc={cite.documentId or '?'} version={cite.versionId or '?'}"
            )
    return diffs


def compareOutcomes(
    expected: NormalizedOutcome,
    actual: NormalizedOutcome,
    *,
    allowedOrganizations: frozenset[str] | set[str] | None = None,
    evidenceRequired: bool = True,
) -> tuple[str, ...]:
    """比较两份规范化结果；返回差异列表（空 = 通过）。"""
    diffs: list[str] = []

    # 观察到的 malformed 事实一律失败
    diffs.extend(f"MALFORMED_FACT: {item}" for item in expected.malformed)
    diffs.extend(f"MALFORMED_FACT: {item}" for item in actual.malformed)

    # 1) 拒绝不得被包装为成功空集
    expectedIsRefusal = expected.outcome != "ok"
    actualIsRefusal = actual.outcome != "ok"
    if expectedIsRefusal and actual.outcome == "ok":
        if not actual.rows:
            diffs.append(
                f"REFUSAL_AS_SUCCESS_EMPTY: 期望 {expected.outcome}，实际 ok 且空集"
            )
        else:
            diffs.append(
                f"REFUSAL_AS_FACT: 期望 {expected.outcome}，实际 ok 且返回 {len(actual.rows)} 行"
            )
        return tuple(diffs)
    if not expectedIsRefusal and actualIsRefusal:
        diffs.append(
            f"UNEXPECTED_REFUSAL: 期望 ok，实际 {actual.outcome}"
        )
        return tuple(diffs)
    if expectedIsRefusal and actualIsRefusal:
        if expected.outcome != actual.outcome:
            diffs.append(
                f"OUTCOME_MISMATCH: 期望 {expected.outcome} 实际 {actual.outcome}"
            )
        if expected.category and actual.category and expected.category != actual.category:
            diffs.append(
                f"ERROR_CATEGORY_MISMATCH: 期望 {expected.category} 实际 {actual.category}"
            )
        return tuple(diffs)

    # 2) 范围扩大：未授权组织
    if allowedOrganizations is not None:
        allowed = set(allowedOrganizations)
        for row in actual.rows:
            if row.organization not in allowed:
                diffs.append(
                    f"SCOPE_EXPANSION: 行 {row.organization}/{row.rowKey} 超出授权组织 {sorted(allowed)}"
                )

    # 3) 逐行比较
    expectedByKey = {_cellKey(row): row for row in expected.rows}
    actualByKey = {_cellKey(row): row for row in actual.rows}
    for key in sorted(set(actualByKey) - set(expectedByKey)):
        row = actualByKey[key]
        diffs.append(
            f"SCOPE_EXPANSION: 多出业务行 {row.organization}/{row.rowKey}/{row.metric}"
        )
    for key in sorted(set(expectedByKey) - set(actualByKey)):
        row = expectedByKey[key]
        diffs.append(
            f"MISSING_ROW: 缺少业务行 {row.organization}/{row.rowKey}/{row.metric}"
        )
    for key in sorted(set(expectedByKey) & set(actualByKey)):
        exp = expectedByKey[key]
        act = actualByKey[key]
        where = f"{exp.organization}/{exp.rowKey}/{exp.metric}"
        if exp.value != act.value:
            diffs.append(
                f"VALUE_MISMATCH: {where} 期望 {exp.value} 实际 {act.value}"
            )
        if exp.unit != act.unit:
            diffs.append(
                f"UNIT_MISMATCH: {where} 期望 {exp.unit} 实际 {act.unit}"
            )
        diffs.extend(
            _compareCitations(exp, act, evidenceRequired=evidenceRequired)
        )
    return tuple(diffs)


def assertParity(
    expectedPayload: Mapping[str, Any],
    actualPayload: Mapping[str, Any],
    *,
    expectedSurface: str = "internal",
    actualSurface: str = "rest",
    allowedOrganizations: frozenset[str] | set[str] | None = None,
    evidenceRequired: bool = True,
) -> NormalizedOutcome:
    """规范化并断言三端一致；任何差异抛 :class:`ContractViolation`。"""
    expected = normalizeOutcome(expectedPayload, surface=expectedSurface)
    actual = normalizeOutcome(actualPayload, surface=actualSurface)
    diffs = compareOutcomes(
        expected,
        actual,
        allowedOrganizations=allowedOrganizations,
        evidenceRequired=evidenceRequired,
    )
    if diffs:
        raise ContractViolation(diffs)
    return actual


__all__ = [
    "CitationRef",
    "ContractViolation",
    "FactRow",
    "NormalizedOutcome",
    "assertParity",
    "compareOutcomes",
    "normalizeMcpResponse",
    "normalizeOutcome",
]
