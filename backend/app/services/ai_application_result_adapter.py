"""INT-04 · 应用运行结果适配层（统一响应契约 + 显式降级/未知标记）。

职责（只做映射，不重新计算业务口径）：
- 把应用运行结果映射为统一响应契约字段：对象码、指标键/版本、业务时点、
  授权范围摘要、原件版本（引用文档/版本/快照）、快照号、行键摘要、语义发布号；
- 显式记录是否降级及原因（不再让下游靠「语义发布号为空」等代理口径推断）；
- 历史运行（本契约落盘前写入的结果）缺值一律记 ``unknown``，不编造成功；
- 应用层当前仍直接读取 ``ai_application_dataset_row``（B1 统一查询的
  ``ai_application`` 入口尚未接线）⇒ 如实标 ``UNIFIED_QUERY_NOT_BOUND``，
  不把「应用直读」冒充统一查询。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.services.ai_application_answer import (
    ANSWER_STATUS_CALL_FAILED,
    ANSWER_STATUS_MODEL_MISSING,
    ANSWER_STATUS_UNAVAILABLE,
)
from app.services.ai_application_resolution import ResolvedApplication

RUN_CONTRACT_KEY = "runContract"
RUN_CONTRACT_VERSION = "int04-run-contract-v1"

QUERY_SOURCE_UNIFIED = "UNIFIED_SEMANTIC_QUERY"
QUERY_SOURCE_APP_DIRECT = "APP_DATASET_DIRECT_READ"

DEGRADATION_UNIFIED_QUERY_NOT_BOUND = "UNIFIED_QUERY_NOT_BOUND"
DEGRADATION_STATIC_DATASET_NO_REFRESH = "STATIC_DATASET_NO_REFRESH"
DEGRADATION_SEMANTIC_RELEASE_UNBOUND = "SEMANTIC_RELEASE_UNBOUND"
DEGRADATION_ANSWER_PREFIX = "ANSWER_"
LEGACY_RUN_CONTRACT_REASON = "LEGACY_RUN_MISSING_CONTRACT"
RULE_EVALUATION_KEY = "ruleEvaluation"

_ANSWER_DEGRADED_STATUSES = frozenset(
    {
        ANSWER_STATUS_UNAVAILABLE,
        ANSWER_STATUS_CALL_FAILED,
        ANSWER_STATUS_MODEL_MISSING,
    }
)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _firstItem(manifest: dict[str, Any], section: str) -> dict[str, Any]:
    raw = manifest.get(section)
    if not isinstance(raw, dict):
        return {}
    items = raw.get("items") or []
    for item in items:
        if isinstance(item, dict):
            return item
    return {}


def objectCodeOf(manifest: dict[str, Any]) -> str | None:
    value = _firstItem(manifest, "objects").get("objectCode")
    return value if isinstance(value, str) and value else None


def metricOf(manifest: dict[str, Any]) -> tuple[str | None, str | None]:
    """指标键与版本：优先清单查询配置，其次清单指标首项。"""
    query = manifest.get("query")
    queryCode = query.get("metricCode") if isinstance(query, dict) else None
    metricItem = _firstItem(manifest, "metrics")
    code = queryCode if isinstance(queryCode, str) and queryCode else metricItem.get("metricCode")
    version = metricItem.get("version") if isinstance(metricItem.get("version"), str) else None
    if not isinstance(code, str) or not code:
        code = None
    return code, version


def businessTimeOf(manifest: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    query = manifest.get("query") if isinstance(manifest.get("query"), dict) else {}
    timezone = query.get("timezone")
    return {
        "asOfDate": result.get("asOfDate"),
        "period": result.get("period"),
        "timezone": timezone if isinstance(timezone, str) and timezone else None,
    }


def rowKeysOf(result: dict[str, Any]) -> list[str]:
    """构成结果的有效行键（去重排序；不含异常/排除/结清与业务数值）。

    - OVERDUE_OPEN_LINES：``rows`` 中的逾期行；
    - RATIO_AGGREGATE：``evidenceRows`` 中参与合计的行。
    """
    keys: set[str] = set()
    entries = result.get("rows")
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("rowKey"), str):
                keys.add(entry["rowKey"])
    evidenceRows = result.get("evidenceRows")
    if isinstance(evidenceRows, list):
        for entry in evidenceRows:
            if isinstance(entry, str) and entry:
                keys.add(entry)
    return sorted(keys)


def rowKeysDigestOf(rowKeys: list[str]) -> str:
    return hashlib.sha256(_canonical(rowKeys).encode("utf-8")).hexdigest()


def sourceVersionsOf(citationRows: list[Any]) -> list[dict[str, Any]]:
    """原件版本摘要（引用条目的文档/版本/快照/定位，不含正文）。"""
    entries = [
        {
            "citationId": row.item_key,
            "documentId": row.document_id,
            "versionId": row.version_id,
            "snapshotId": row.snapshot_id,
            "locator": row.locator,
        }
        for row in citationRows
    ]
    entries.sort(
        key=lambda item: (
            str(item["documentId"]),
            str(item["versionId"]),
            str(item["snapshotId"]),
            str(item["citationId"]),
        )
    )
    return entries


def datasetSnapshotOf(result: dict[str, Any]) -> dict[str, Any] | None:
    provenance = result.get("datasetProvenance")
    if not isinstance(provenance, dict):
        return None
    datasetKey = result.get("dataset") or provenance.get("datasetKey")
    return {
        "datasetKey": datasetKey,
        "runNo": provenance.get("runNo"),
        "sourceTable": provenance.get("sourceTable"),
        "sourceVersion": provenance.get("sourceVersion"),
        "sourceDigest": provenance.get("sourceDigest"),
        "refreshedAt": provenance.get("refreshedAt"),
    }


def degradationReasonsOf(
    *,
    result: dict[str, Any],
    querySource: str,
    semanticReleaseVersion: str | None,
) -> list[str]:
    reasons: list[str] = []
    if querySource != QUERY_SOURCE_UNIFIED:
        reasons.append(DEGRADATION_UNIFIED_QUERY_NOT_BOUND)
    if not isinstance(result.get("datasetProvenance"), dict):
        reasons.append(DEGRADATION_STATIC_DATASET_NO_REFRESH)
    if not semanticReleaseVersion:
        reasons.append(DEGRADATION_SEMANTIC_RELEASE_UNBOUND)
    answer = result.get("answer") if isinstance(result.get("answer"), dict) else {}
    answerStatus = answer.get("answerStatus")
    if isinstance(answerStatus, str) and answerStatus in _ANSWER_DEGRADED_STATUSES:
        reasons.append(f"{DEGRADATION_ANSWER_PREFIX}{answerStatus}")
    return reasons


def _ruleCodeOf(result: dict[str, Any], ruleTrace: dict[str, Any] | None) -> str | None:
    value = ruleTrace.get("ruleCode") if ruleTrace else result.get("ruleCode")
    return value if isinstance(value, str) and value else None


def _ruleVersionOf(result: dict[str, Any], ruleTrace: dict[str, Any] | None) -> int | None:
    value = ruleTrace.get("ruleVersion") if ruleTrace else result.get("ruleVersion")
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def buildRunContract(
    *,
    resolved: ResolvedApplication,
    result: dict[str, Any],
    citationRows: list[Any],
    querySource: str,
) -> dict[str, Any]:
    """构造统一响应契约（确定性字段；不含运行号/时间戳 ⇒ 结果可跨次比较）。"""
    metricKey, metricVersion = metricOf(resolved.manifest)
    rowKeys = rowKeysOf(result)
    rawTrace = result.get(RULE_EVALUATION_KEY)
    ruleTrace = rawTrace if isinstance(rawTrace, dict) else None
    reasons = degradationReasonsOf(
        result=result,
        querySource=querySource,
        semanticReleaseVersion=resolved.semanticReleaseVersion,
    )
    return {
        "contractVersion": RUN_CONTRACT_VERSION,
        "unknown": False,
        "objectCode": objectCodeOf(resolved.manifest),
        "metricKey": metricKey,
        "metricVersion": metricVersion,
        "businessTime": businessTimeOf(resolved.manifest, result),
        "authorizationScope": {
            "organizations": list(resolved.authorizedOrganizations),
            "effectiveRoles": list(resolved.effectiveRoles),
            "organizationScope": resolved.app.organization_scope,
        },
        "sourceVersions": sourceVersionsOf(citationRows),
        "snapshotIds": list(resolved.citationSnapshotIds),
        "datasetSnapshot": datasetSnapshotOf(result),
        "rowKeysDigest": rowKeysDigestOf(rowKeys),
        "rowCount": len(rowKeys),
        "semanticReleaseVersion": resolved.semanticReleaseVersion,
        "ruleCode": _ruleCodeOf(result, ruleTrace),
        "ruleVersion": _ruleVersionOf(result, ruleTrace),
        "ruleDigest": ruleTrace.get("ruleDigest") if ruleTrace else None,
        "ruleFactsDigest": ruleTrace.get("factsDigest") if ruleTrace else None,
        "resultStatus": result.get("status"),
        "degradation": {
            "degraded": bool(reasons),
            "reasons": reasons,
            "known": True,
        },
    }


def legacyRunContract() -> dict[str, Any]:
    """历史运行缺契约字段：显式记未知（不标记为成功/未降级）。"""
    return {
        "contractVersion": RUN_CONTRACT_VERSION,
        "unknown": True,
        "objectCode": None,
        "metricKey": None,
        "metricVersion": None,
        "businessTime": {"asOfDate": None, "period": None, "timezone": None},
        "authorizationScope": None,
        "sourceVersions": [],
        "snapshotIds": [],
        "datasetSnapshot": None,
        "rowKeysDigest": None,
        "rowCount": None,
        "semanticReleaseVersion": None,
        "ruleCode": None,
        "ruleVersion": None,
        "ruleDigest": None,
        "ruleFactsDigest": None,
        "resultStatus": None,
        "degradation": {
            "degraded": None,
            "reasons": [],
            "known": False,
            "reason": LEGACY_RUN_CONTRACT_REASON,
        },
    }


def withRunContract(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """读取路径补齐契约：缺字段的历史运行记未知；不原地修改入参。"""
    if result is None:
        return None
    existing = result.get(RUN_CONTRACT_KEY)
    if isinstance(existing, dict) and isinstance(existing.get("contractVersion"), str):
        return dict(result)
    return {**result, RUN_CONTRACT_KEY: legacyRunContract()}
