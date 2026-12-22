"""P1-08 · 通用只读应用查询引擎。

引擎只按清单里的 ``query.kind`` 分派（**不按应用编码写特殊分支**）：

- ``OVERDUE_OPEN_LINES``：按组织/供应商/固定日期计算逾期未交订单行
  （净收货含冲销、关闭行排除、无日期单列异常、不同单位不直接加总）；
- ``RATIO_AGGREGATE``：按期间/基地/单位聚合分子分母（合计完成 ÷ 合计计划），
  零总计划返回 ``NO_DATA``（value=null，不写 0/不伪装 0%）。

数据来自真实表 ``ai_application_dataset_row``（按 ``dataset_key`` + 授权组织读取）。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import (
    AiApplicationDatasetRow,
    AiKnowledgeSnapshot,
)
from app.domain.exceptions import ConflictError, PermissionDeniedError, ValidationError
from app.services.ai_application_dataset_refresh import getLatestRefreshRecord
from app.services.ai_application_resolution import ResolvedApplication

DEFAULT_CLOSED_STATUSES = ("CLOSED", "CLOSE", "CANCELLED", "CANCELED", "已关闭")


def _num(value: Decimal | int | float | None) -> int | float | None:
    if value is None:
        return None
    dec = Decimal(str(value))
    if dec == dec.to_integral_value():
        return int(dec)
    return float(dec)


def _parseDate(raw: Any, field: str) -> date:
    if not isinstance(raw, str) or not raw:
        raise ValidationError(f"缺少日期参数 {field}", details={"field": field})
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"日期参数 {field} 必须为 YYYY-MM-DD", details={"field": field}) from exc


async def _loadDatasetRows(
    session: AsyncSession,
    datasetKey: str,
    organizations: list[str],
) -> list[AiApplicationDatasetRow]:
    rows = (
        await session.execute(
            select(AiApplicationDatasetRow)
            .where(
                AiApplicationDatasetRow.dataset_key == datasetKey,
                AiApplicationDatasetRow.org_code.in_(organizations),
            )
            .order_by(AiApplicationDatasetRow.org_code, AiApplicationDatasetRow.row_key)
        )
    ).scalars().all()
    return list(rows)


async def loadSnapshotCitations(
    session: AsyncSession, snapshotIds: tuple[str, ...] | list[str]
) -> list[AiKnowledgeSnapshot]:
    if not snapshotIds:
        return []
    rows = (
        await session.execute(
            select(AiKnowledgeSnapshot)
            .where(AiKnowledgeSnapshot.snapshot_id.in_(list(snapshotIds)))
            .order_by(AiKnowledgeSnapshot.snapshot_id, AiKnowledgeSnapshot.item_key)
        )
    ).scalars().all()
    return list(rows)


def citationRefs(rows: list[AiKnowledgeSnapshot]) -> list[dict[str, Any]]:
    return [
        {
            "citationId": row.item_key,
            "snapshotId": row.snapshot_id,
            "documentId": row.document_id,
            "versionId": row.version_id,
            "locator": row.locator,
        }
        for row in rows
    ]


def _resolveOrganizations(
    resolved: ResolvedApplication, filters: dict[str, Any]
) -> list[str]:
    authorized = set(resolved.authorizedOrganizations)
    requested = [str(v) for v in (filters.get("organizationCodes") or [])]
    if requested:
        if any(org not in authorized for org in requested):
            raise PermissionDeniedError(
                "请求的组织超出授权范围",
                details={"code": "ORGANIZATION_OUT_OF_SCOPE"},
            )
        return sorted(set(requested))
    return sorted(authorized)


async def evaluateApplicationQuery(
    session: AsyncSession,
    resolved: ResolvedApplication,
    filters: dict[str, Any],
    parameters: dict[str, Any],
) -> dict[str, Any]:
    """按清单配置执行只读查询（返回 JSON-safe dict；不含任何写动作）。"""
    config = resolved.manifest.get("query")
    if not isinstance(config, dict):
        raise ValidationError("清单缺少 query 配置", details={"field": "query"})
    kind = config.get("kind")
    dataset = config.get("dataset")
    organizations = _resolveOrganizations(resolved, filters)
    provenance = await getLatestRefreshRecord(session, str(dataset))
    if config.get("requireRefresh") is True and provenance is None:
        raise ConflictError(
            "数据集尚未完成源刷新，拒绝以静态行充当真实接入",
            details={"code": "DATASET_NOT_REFRESHED", "dataset": dataset},
        )
    rows = await _loadDatasetRows(session, str(dataset), organizations)
    snapshots = await loadSnapshotCitations(session, resolved.citationSnapshotIds)
    citations = citationRefs(snapshots)

    if kind == "OVERDUE_OPEN_LINES":
        result = _evaluateOverdue(resolved, config, rows, filters, parameters, organizations)
    elif kind == "RATIO_AGGREGATE":
        result = _evaluateRatio(resolved, config, rows, filters, parameters, organizations)
    else:
        raise ValidationError(f"不支持的查询类型：{kind}", details={"field": "query.kind"})
    result["citations"] = citations
    result["dataset"] = dataset
    result["datasetProvenance"] = provenance
    if kind == "RATIO_AGGREGATE":
        metricCode = config.get("metricCode")
        metricItem = next(
            (
                item
                for item in (resolved.manifest.get("metrics", {}).get("items") or [])
                if isinstance(item, dict) and item.get("metricCode") == metricCode
            ),
            None,
        )
        result["metricCode"] = metricCode
        result["metricVersion"] = metricItem.get("version") if metricItem else None
    result["appKey"] = resolved.app.app_key
    result["versionNo"] = resolved.version.version_no
    result["manifestDigest"] = resolved.manifestDigest
    return result


def _evaluateOverdue(
    resolved: ResolvedApplication,
    config: dict[str, Any],
    rows: list[AiApplicationDatasetRow],
    filters: dict[str, Any],
    parameters: dict[str, Any],
    organizations: list[str],
) -> dict[str, Any]:
    asOfRaw = parameters.get("asOfDate") or config.get("defaultAsOfDate")
    asOf = _parseDate(asOfRaw, "asOfDate")
    supplierKeys = {str(v) for v in (filters.get("supplierKeys") or []) if str(v)}
    closedStatuses = {
        str(status).strip().upper()
        for status in (config.get("closedStatuses") or DEFAULT_CLOSED_STATUSES)
    }
    overdueRows: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    settled: list[dict[str, Any]] = []
    totalsByUnit: dict[str, dict[str, Any]] = {}

    for row in rows:
        payload = dict(row.payload or {})
        supplier = payload.get("supplierCode")
        if supplierKeys and supplier not in supplierKeys:
            continue
        orderStatus = str(payload.get("orderStatus") or "").strip().upper()
        base = {
            "orgCode": row.org_code,
            "rowKey": row.row_key,
            "sample": payload.get("sample"),
            "poNo": payload.get("poNo"),
            "poLine": payload.get("poLine"),
            "supplierCode": supplier,
            "unit": payload.get("unit"),
            "orderStatus": payload.get("orderStatus"),
        }
        if orderStatus in closedStatuses:
            excluded.append({**base, "reason": "CLOSED"})
            continue
        orderQty = Decimal(str(payload.get("orderQty", 0) or 0))
        if isinstance(payload.get("receipts"), list):
            netReceived = sum(
                (Decimal(str(item.get("qty", 0) or 0)) for item in payload["receipts"]),
                Decimal(0),
            )
        else:
            netReceived = Decimal(str(payload.get("netReceived", 0) or 0))
        openQty = max(Decimal(0), orderQty - netReceived)
        expectedRaw = payload.get("expectedDate")
        if not expectedRaw:
            anomalies.append({**base, "openQty": _num(openQty), "reason": "MISSING_DATE"})
            continue
        expectedDate = _parseDate(str(expectedRaw), "expectedDate")
        if openQty <= 0:
            settled.append({**base, "openQty": 0})
            continue
        if expectedDate >= asOf:
            continue
        overdueDays = (asOf - expectedDate).days
        unit = str(payload.get("unit") or "")
        record = {
            **base,
            "expectedDate": expectedDate.isoformat(),
            "orderQty": _num(orderQty),
            "receivedQty": _num(netReceived),
            "openQty": _num(openQty),
            "overdueDays": overdueDays,
        }
        overdueRows.append(record)
        bucket = totalsByUnit.setdefault(unit, {"unit": unit, "lines": 0, "qty": Decimal(0)})
        bucket["lines"] += 1
        bucket["qty"] += openQty

    byUnit = [
        {"unit": item["unit"], "lines": item["lines"], "qty": _num(item["qty"])}
        for item in sorted(totalsByUnit.values(), key=lambda entry: entry["unit"])
    ]
    singleUnit = byUnit[0] if len(byUnit) == 1 else None
    return {
        "kind": "OVERDUE_OPEN_LINES",
        "status": "OK",
        "asOfDate": asOf.isoformat(),
        "organizationCodes": organizations,
        "filters": {
            "supplierKeys": sorted(supplierKeys),
            "organizationCodes": sorted(str(v) for v in (filters.get("organizationCodes") or [])),
        },
        "rows": overdueRows,
        "overdueLines": len(overdueRows),
        "overdueQty": singleUnit["qty"] if singleUnit else None,
        "overdueByUnit": byUnit,
        "anomaliesNoDate": anomalies,
        "excludedClosed": excluded,
        "settled": settled,
    }


def _metricValue(payload: dict[str, Any], metricKey: str) -> Decimal:
    metrics = payload.get("metrics")
    if isinstance(metrics, dict) and metricKey in metrics:
        return Decimal(str(metrics[metricKey] or 0))
    return Decimal("0")


def _evaluateRatio(
    resolved: ResolvedApplication,
    config: dict[str, Any],
    rows: list[AiApplicationDatasetRow],
    filters: dict[str, Any],
    parameters: dict[str, Any],
    organizations: list[str],
) -> dict[str, Any]:
    period = filters.get("period") or parameters.get("period")
    site = filters.get("siteCode") or parameters.get("siteCode") or parameters.get("site")
    unit = filters.get("unit") or parameters.get("unit")
    required = config.get("requiredParameters") or ["period", "siteCode", "unit"]
    values = {"period": period, "siteCode": site, "unit": unit}
    for field in required:
        if not values.get(field):
            raise ValidationError(f"缺少维度参数 {field}", details={"field": field})

    periodField = str(config.get("periodField") or "period")
    siteField = str(config.get("siteField") or "siteCode")
    unitField = str(config.get("unitField") or "unit")
    numeratorMetric = str(config.get("numeratorMetric") or "")
    denominatorMetric = str(config.get("denominatorMetric") or "")
    numerator = Decimal(0)
    denominator = Decimal(0)
    evidenceRows: list[str] = []
    for row in rows:
        payload = dict(row.payload or {})
        if (
            str(payload.get(periodField)) != str(period)
            or str(payload.get(siteField)) != str(site)
            or str(payload.get(unitField)) != str(unit)
        ):
            continue
        numerator += _metricValue(payload, numeratorMetric)
        denominator += _metricValue(payload, denominatorMetric)
        evidenceRows.append(row.row_key)

    base = {
        "kind": "RATIO_AGGREGATE",
        "period": str(period),
        "siteCode": str(site),
        "unit": str(unit),
        "numeratorMetric": numeratorMetric,
        "denominatorMetric": denominatorMetric,
        "numerator": _num(numerator),
        "denominator": _num(denominator),
        "organizationCodes": organizations,
        "evidenceRows": evidenceRows,
    }
    if denominator <= 0:
        return {
            **base,
            "status": "NO_DATA",
            "value": None,
            "displayText": "无数据",
            "reason": "ZERO_TOTAL_PLAN",
        }
    percent = bool(config.get("percent", True))
    scale = int(config.get("scale", 2))
    quantum = Decimal(1).scaleb(-scale)
    rawValue = (numerator / denominator) * (Decimal(100) if percent else Decimal(1))
    value = rawValue.quantize(quantum, rounding=ROUND_HALF_UP)
    return {
        **base,
        "status": "OK",
        "value": float(value),
        "displayText": f"{float(value):.{scale}f}{'%' if percent else ''}",
        "formula": (
            f"SUM({numeratorMetric}) / SUM({denominatorMetric})"
            + (" * 100" if percent else "")
        ),
        "scale": scale,
    }


def buildEvidenceLocator(result: dict[str, Any], runId: str) -> dict[str, Any]:
    """运行证据定位：结果摘要 + 引用定位 + 数据集定位。"""
    import hashlib
    import json

    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return {
        "runId": runId,
        "dataset": result.get("dataset"),
        "citationIds": [item.get("citationId") for item in result.get("citations", [])],
        "resultDigest": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "generatedAt": datetime.now(UTC).isoformat(),
    }
