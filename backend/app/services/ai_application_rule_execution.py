"""R16 · 应用运行时规则执行（消费锁定清单的 ``rules.items``）。

边界与复用
----------
- **精确锁定版本**：只按清单里的 ``{code, version}`` 载入 ``business_rule_set``，
  **不用**最新同名版或「按有效期解析出的生效版」替换锁定版；
- **同一把尺**：状态 / 有效期判定复用 ``ai_application_rule_guard.ruleReferenceProblem``
  （UTC 当日、左闭右开），与设计器预检 / 发布校验一致；
- **不新增 DSL / 并行引擎**：事实装配复用 ``business_rule.procurement_rules``，
  求值复用 ``business_rule.rule_evaluator``（封闭标量比较），结论词汇复用既有常量；
- **只参与确定性裁决**：规则结论只参与行筛选与汇总；模型仅做答案叙述，不替代裁决；
- **fail closed**：规则缺失 / 退役 / 过期 / 尚未生效 / 定义非法 / 组合未批准 /
  事实映射未批准，一律 409，不输出假正常数。

当前已批准的事实映射：``procurement`` 域 + ``OVERDUE_OPEN_LINES`` 查询类型。
其他域或查询类型返回 ``RULE_FACT_MAPPING_UNAVAILABLE``（交契约决策待办）。
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.business_rule_models import BusinessRuleSet
from app.domain.exceptions import ConflictError
from app.services.ai_application_query import _loadDatasetRows, _num
from app.services.ai_application_resolution import ResolvedApplication
from app.services.ai_application_result_adapter import RULE_EVALUATION_KEY
from app.services.ai_application_rule_guard import ruleReferenceProblem
from app.services.business_rule.procurement_rules import (
    OUTCOME_OVERDUE,
    PROCUREMENT_DOMAIN,
    buildProcurementFacts,
)
from app.services.business_rule.rule_catalog_service import digestOf
from app.services.business_rule.rule_evaluator import evaluateAll
from app.services.business_rule.rule_model import RuleTable, parseTable
from app.services.procurement_caliber import (
    netReceivedQty,
    openQtyOf,
    orderQtyOf,
)

#: 既有资源不可用拒绝契约（与 ``ai_application_resolution._assertResourcesAvailable`` 同形）。
ERROR_RESOURCES_UNAVAILABLE = "VERSION_RESOURCES_UNAVAILABLE"
MSG_RESOURCES_UNAVAILABLE = "应用版本引用的资源当前不可用"

#: 规则求值失败的稳定原因码（不输出假正常数）。
ERROR_RULE_EVALUATION_FAILED = "RULE_EVALUATION_FAILED"
ERROR_RULE_FACT_MAPPING_UNAVAILABLE = "RULE_FACT_MAPPING_UNAVAILABLE"

#: 已批准的事实映射（唯一一处；新增映射须先经契约评审）。
SUPPORTED_RULE_DOMAIN = PROCUREMENT_DOMAIN
SUPPORTED_QUERY_KIND = "OVERDUE_OPEN_LINES"


# ---------------------------------------------------------------------------
# 清单引用解析
# ---------------------------------------------------------------------------


def ruleRefsOf(manifest: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """从清单取出锁定的规则引用（严格形状；非法即 fail closed）。"""
    if not isinstance(manifest, Mapping):
        return []
    section = manifest.get("rules")
    if section is None:
        return []
    if not isinstance(section, Mapping):
        raise _ruleFailure("清单 rules 分区形状不合法", ERROR_RULE_EVALUATION_FAILED)
    items = section.get("items")
    if items is None:
        return []
    if not isinstance(items, list):
        raise _ruleFailure("清单 rules.items 必须为数组", ERROR_RULE_EVALUATION_FAILED)
    refs: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            raise _ruleFailure(
                "规则引用必须为对象",
                ERROR_RULE_EVALUATION_FAILED,
                field=f"rules.items[{index}]",
            )
        code = item.get("code")
        version = item.get("version")
        if (
            not isinstance(code, str)
            or not code
            or isinstance(version, bool)
            or not isinstance(version, int)
            or version < 1
        ):
            raise _ruleFailure(
                "规则引用缺少合法 code/version",
                ERROR_RULE_EVALUATION_FAILED,
                field=f"rules.items[{index}]",
            )
        refs.append({"code": code, "version": int(version)})
    return refs


def _ruleFailure(message: str, code: str, **details: Any) -> ConflictError:
    payload: dict[str, Any] = {"code": code}
    payload.update(details)
    return ConflictError(message, details=payload)


def _resourceUnavailable(reason: str, *, index: int) -> ConflictError:
    """复用既有 409 资源不可用信封（字段级 reason 与发布校验同形）。"""
    return ConflictError(
        MSG_RESOURCES_UNAVAILABLE,
        details={
            "code": ERROR_RESOURCES_UNAVAILABLE,
            "errors": [
                {"field": f"rules.items[{index}].code", "reason": reason},
            ],
        },
    )


# ---------------------------------------------------------------------------
# 锁定版本载入
# ---------------------------------------------------------------------------


async def _loadLockedTable(
    session: AsyncSession,
    ref: Mapping[str, Any],
    *,
    index: int,
    at: date | None = None,
) -> tuple[BusinessRuleSet, RuleTable]:
    """按 ``(code, version)`` 精确载入并复验可用性（只读）。"""
    row = (
        await session.execute(
            select(BusinessRuleSet).where(
                BusinessRuleSet.code == ref["code"],
                BusinessRuleSet.version == int(ref["version"]),
            )
        )
    ).scalars().first()
    if row is None:
        raise _resourceUnavailable("RULE_NOT_FOUND", index=index)
    problem = ruleReferenceProblem(row, at=at)
    if problem is not None:
        raise _resourceUnavailable(problem.reason, index=index)
    if digestOf(row.definition) != row.digest:
        raise _ruleFailure(
            "规则定义摘要与已发布版本不一致，拒绝求值",
            ERROR_RULE_EVALUATION_FAILED,
            ruleCode=str(ref["code"]),
            ruleVersion=int(ref["version"]),
            reason="RULE_DIGEST_MISMATCH",
        )
    table, report = parseTable(
        row.definition,
        version=int(row.version),
        effectiveFrom=row.effective_from,
        effectiveTo=row.effective_to,
    )
    if table is None or report.hasBlocking:
        raise _ruleFailure(
            "规则定义无法求值，拒绝输出假正常数",
            ERROR_RULE_EVALUATION_FAILED,
            ruleCode=str(ref["code"]),
            ruleVersion=int(ref["version"]),
            issues=[issue.code for issue in report.blockingIssues],
        )
    return row, table


# ---------------------------------------------------------------------------
# 事实装配 / 求值 / 结果映射
# ---------------------------------------------------------------------------


def _plainValue(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _plainValue(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_plainValue(item) for item in value]
    return value


def factsDigestOf(facts: Sequence[Any]) -> str:
    """规则输入事实的稳定摘要（输入摘要，供运行追溯）。"""
    payload = [
        {"factId": fact.factId, "fields": _plainValue(dict(fact.fields))}
        for fact in facts
    ]
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _supplierFilteredRows(
    rows: Sequence[Any], filters: Mapping[str, Any]
) -> list[Any]:
    supplierKeys = {str(item) for item in (filters.get("supplierKeys") or []) if str(item)}
    if not supplierKeys:
        return list(rows)
    return [
        row
        for row in rows
        if str((row.payload or {}).get("supplierCode") or "") in supplierKeys
    ]


def _factSourceRows(rows: Sequence[Any]) -> list[dict[str, Any]]:
    sourceRows: list[dict[str, Any]] = []
    for row in rows:
        payload = dict(row.payload or {})
        sourceRows.append(
            {
                "rowKey": row.row_key,
                "orgCode": row.org_code,
                "poNo": payload.get("poNo"),
                "poLine": payload.get("poLine"),
                "payload": payload,
            }
        )
    return sourceRows


def _rowFromFact(
    fact: Any,
    evaluation: Any,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """单条逾期行记录（与 ``_evaluateOverdue`` 行形状一致 + 规则命中信息）。"""
    expectedRaw = payload.get("expectedDate")
    expectedDate: date | None = None
    if isinstance(expectedRaw, str) and expectedRaw:
        try:
            expectedDate = date.fromisoformat(expectedRaw)
        except ValueError:
            expectedDate = None
    asOf = fact.fields.get("asOfDate")
    overdueDays = (
        (asOf - expectedDate).days
        if isinstance(asOf, date) and expectedDate is not None
        else None
    )
    return {
        "orgCode": str(payload.get("orgCode") or fact.fields.get("orgCode") or ""),
        "rowKey": fact.factId,
        "sample": payload.get("sample"),
        "poNo": payload.get("poNo"),
        "poLine": payload.get("poLine"),
        "supplierCode": payload.get("supplierCode"),
        "unit": payload.get("unit"),
        "orderStatus": payload.get("orderStatus"),
        "expectedDate": expectedDate.isoformat() if expectedDate is not None else None,
        "orderQty": _num(orderQtyOf(payload)),
        "receivedQty": _num(netReceivedQty(payload)),
        "openQty": _num(openQtyOf(payload)),
        "overdueDays": overdueDays,
        "ruleConclusion": evaluation.conclusion,
        "ruleHitRowId": evaluation.hit.rowId if evaluation.hit is not None else None,
        "ruleExplanation": evaluation.explanation,
    }


def summarizeOverdueRows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """按单位汇总规则筛选后的逾期行（口径与既有引擎一致）。"""
    totals: dict[str, dict[str, Any]] = {}
    for row in rows:
        unit = str(row.get("unit") or "")
        qty = Decimal(str(row.get("openQty") or 0))
        bucket = totals.setdefault(unit, {"unit": unit, "lines": 0, "qty": Decimal(0)})
        bucket["lines"] += 1
        bucket["qty"] += qty
    byUnit = [
        {"unit": item["unit"], "lines": item["lines"], "qty": _num(item["qty"])}
        for item in sorted(totals.values(), key=lambda entry: entry["unit"])
    ]
    singleUnit = byUnit[0] if len(byUnit) == 1 else None
    return {
        "overdueLines": len(rows),
        "overdueQty": singleUnit["qty"] if singleUnit is not None else None,
        "overdueByUnit": byUnit,
    }


def _conclusionTrace(fact: Any, evaluation: Any) -> dict[str, Any]:
    return {
        "rowKey": fact.factId,
        "conclusion": evaluation.conclusion,
        "matchedRowId": evaluation.hit.rowId if evaluation.hit is not None else None,
        "severity": evaluation.hit.severity if evaluation.hit is not None else None,
        "explanation": evaluation.explanation,
    }


def _parseAsOf(result: Mapping[str, Any]) -> date:
    raw = result.get("asOfDate")
    if not isinstance(raw, str) or not raw:
        raise _ruleFailure("规则求值缺少业务基准日", ERROR_RULE_EVALUATION_FAILED)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise _ruleFailure(
            "规则求值的业务基准日格式不合法",
            ERROR_RULE_EVALUATION_FAILED,
            asOfDate=raw,
        ) from exc


def _ensureMappingApproved(
    table: RuleTable, kind: str, ref: Mapping[str, Any]
) -> None:
    if table.domain != SUPPORTED_RULE_DOMAIN:
        raise _ruleFailure(
            f"决策表领域 {table.domain} 的事实映射尚未批准",
            ERROR_RULE_FACT_MAPPING_UNAVAILABLE,
            ruleCode=str(ref["code"]),
            ruleVersion=int(ref["version"]),
            domain=table.domain,
        )
    if kind != SUPPORTED_QUERY_KIND:
        raise _ruleFailure(
            f"查询类型 {kind or '未知'} 的规则执行尚未批准",
            ERROR_RULE_FACT_MAPPING_UNAVAILABLE,
            ruleCode=str(ref["code"]),
            ruleVersion=int(ref["version"]),
            kind=kind,
        )


def _applyOverdueRule(
    result: Mapping[str, Any],
    *,
    table: RuleTable,
    row: BusinessRuleSet,
    facts: Sequence[Any],
    evaluations: Sequence[Any],
    payloadByKey: Mapping[tuple[str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    """用确定性规则结论筛选逾期行并重算汇总（不修改入参）。"""
    overdueRows: list[dict[str, Any]] = []
    overdueRowKeys: list[str] = []
    conclusions: list[dict[str, Any]] = []
    for fact, evaluation in zip(facts, evaluations, strict=True):
        conclusions.append(_conclusionTrace(fact, evaluation))
        if evaluation.conclusion != OUTCOME_OVERDUE:
            continue
        overdueRowKeys.append(fact.factId)
        overdueRows.append(
            _rowFromFact(
                fact,
                evaluation,
                payloadByKey.get(
                    (str(fact.fields.get("orgCode") or ""), fact.factId), {}
                ),
            )
        )
    nextResult = copy.deepcopy(dict(result))
    nextResult["rows"] = overdueRows
    nextResult.update(summarizeOverdueRows(overdueRows))
    nextResult["ruleCode"] = table.code
    nextResult["ruleVersion"] = int(table.version)
    nextResult[RULE_EVALUATION_KEY] = {
        "ruleCode": table.code,
        "ruleVersion": int(table.version),
        "ruleDigest": row.digest,
        "factsDigest": factsDigestOf(facts),
        "asOfDate": str(result.get("asOfDate")),
        "factCount": len(facts),
        "overdueRowKeys": sorted(overdueRowKeys),
        "conclusions": conclusions,
    }
    return nextResult


# ---------------------------------------------------------------------------
# 编排点入口
# ---------------------------------------------------------------------------


async def _buildOverdueFacts(
    session: AsyncSession,
    resolved: ResolvedApplication,
    result: Mapping[str, Any],
    *,
    asOf: date,
    filters: Mapping[str, Any],
) -> tuple[tuple[Any, ...], dict[tuple[str, str], dict[str, Any]]]:
    """按授权事实装配决策表输入（来源 = 与权威口径同一份数据集行）。"""
    allowedOrganizations = {str(org) for org in resolved.authorizedOrganizations}
    rawOrganizations = result.get("organizationCodes")
    sourceOrganizations = (
        rawOrganizations
        if rawOrganizations is not None
        else resolved.authorizedOrganizations
    )
    organizations = [
        str(org) for org in sourceOrganizations if str(org) in allowedOrganizations
    ]
    queryConfig = resolved.manifest.get("query")
    config = dict(queryConfig) if isinstance(queryConfig, Mapping) else {}
    dataset = str(result.get("dataset") or config.get("dataset") or "")
    datasetRows = _supplierFilteredRows(
        await _loadDatasetRows(session, dataset, organizations), filters
    )
    facts = buildProcurementFacts(
        _factSourceRows(datasetRows),
        asOfDate=asOf,
        caliber=result,
        closedStatuses=config.get("closedStatuses"),
    )
    return tuple(facts), _payloadIndex(datasetRows)


async def applyApplicationRules(
    session: AsyncSession,
    resolved: ResolvedApplication,
    result: dict[str, Any],
    *,
    filters: Mapping[str, Any] | None = None,
    at: date | None = None,
) -> dict[str, Any]:
    """在既有编排点消费清单 ``rules.items``（无规则 ⇒ 原样返回，不改行为）。

    - 从锁定清单取 ``{code, version}`` → 精确载入 → 有效期/状态复验；
    - 只对已批准的事实映射（procurement + OVERDUE_OPEN_LINES）执行；
    - 调用 B2 现有求值器一次（``evaluateAll``），让结论参与行筛选与汇总；
    - 失败一律 409（不输出假正常数，也不伪造命中）。
    """
    refs = ruleRefsOf(resolved.manifest)
    if not refs:
        return result
    if len(refs) > 1:
        raise _ruleFailure(
            "清单引用多个决策表：组合裁决语义尚未批准",
            ERROR_RULE_EVALUATION_FAILED,
            ruleRefs=list(refs),
        )
    ref = refs[0]
    row, table = await _loadLockedTable(session, ref, index=0, at=at)
    kind = str(result.get("kind") or "")
    _ensureMappingApproved(table, kind, ref)
    rawFilters = filters if filters is not None else result.get("filters")
    if not isinstance(rawFilters, Mapping):
        raise _ruleFailure(
            "规则求值缺少筛选上下文，拒绝输出假正常数",
            ERROR_RULE_EVALUATION_FAILED,
            ruleCode=str(ref["code"]),
            ruleVersion=int(ref["version"]),
        )
    asOf = _parseAsOf(result)
    facts, payloadByKey = await _buildOverdueFacts(
        session, resolved, result, asOf=asOf, filters=rawFilters
    )
    evaluations = evaluateAll(table, [fact.fields for fact in facts])
    return _applyOverdueRule(
        result,
        table=table,
        row=row,
        facts=facts,
        evaluations=evaluations,
        payloadByKey=payloadByKey,
    )


def _payloadIndex(rows: Sequence[Any]) -> dict[tuple[str, str], dict[str, Any]]:
    payloads: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        payloads[(str(row.org_code), str(row.row_key))] = dict(row.payload or {})
    return payloads


__all__ = [
    "ERROR_RESOURCES_UNAVAILABLE",
    "ERROR_RULE_EVALUATION_FAILED",
    "ERROR_RULE_FACT_MAPPING_UNAVAILABLE",
    "RULE_EVALUATION_KEY",
    "SUPPORTED_QUERY_KIND",
    "SUPPORTED_RULE_DOMAIN",
    "applyApplicationRules",
    "factsDigestOf",
    "ruleRefsOf",
    "summarizeOverdueRows",
]
