"""V1.5 B 线 · RULE-01 · 决策表**求值器**（纯函数，无 IO）。

安全边界
--------
求值器只做**标量比较**：字段值来自事实集合，运算符来自封闭白名单。
**没有任何**表达式求值、函数调用、IO、网络或外部动作 ⇒ 规则**只能输出判定与原因**，
不可能催交 / 发消息 / 写回 ERP。

判定顺序
--------
1. 决策行按 ``(priority, rowId)`` 升序排列（**数字小者优先**）；
2. 首个**全部条件成立**的行为命中行（``whenAll`` 全中且 ``whenAny`` 至少命中一条，
   ``whenAny`` 为空视为不限制）；
3. 无命中行 ⇒ 取 ``defaultConclusion``（``hit=None``）。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.services.business_rule.rule_model import (
    CatalogField,
    RuleCondition,
    RuleRow,
    RuleTable,
    catalogField,
    coerceValue,
)


@dataclass(frozen=True)
class ConditionTrace:
    """单条条件的求值痕迹（命中解释的一部分）。"""

    field: str
    operator: str
    expected: Any
    actual: Any
    source: str
    satisfied: bool

    def toDict(self) -> dict[str, Any]:
        return {
            "actual": _plain(self.actual),
            "expected": _plain(self.expected),
            "field": self.field,
            "operator": self.operator,
            "satisfied": self.satisfied,
            "source": self.source,
        }


@dataclass(frozen=True)
class RuleHit:
    """命中行。"""

    rowId: str
    priority: int
    conclusion: str
    severity: str
    explanation: str
    traces: tuple[ConditionTrace, ...]

    def toDict(self) -> dict[str, Any]:
        return {
            "conclusion": self.conclusion,
            "explanation": self.explanation,
            "priority": self.priority,
            "rowId": self.rowId,
            "severity": self.severity,
            "traces": [trace.toDict() for trace in self.traces],
        }


@dataclass(frozen=True)
class RuleEvaluation:
    """一次判定的结果（命中规则 + 输入来源 + 阈值 + 解释）。"""

    conclusion: str
    ruleCode: str
    ruleVersion: int
    hit: RuleHit | None
    explanation: str
    matchedRowIds: tuple[str, ...] = ()

    @property
    def matched(self) -> bool:
        return self.hit is not None

    def toDict(self) -> dict[str, Any]:
        return {
            "conclusion": self.conclusion,
            "explanation": self.explanation,
            "hit": self.hit.toDict() if self.hit else None,
            "matchedRowIds": list(self.matchedRowIds),
            "ruleCode": self.ruleCode,
            "ruleVersion": self.ruleVersion,
        }


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple, set)):
        return [_plain(item) for item in value]
    return value


def _compare(actual: Any, condition: RuleCondition) -> bool:
    operator = condition.operator
    if operator in ("eq_field", "ne_field"):
        return False
    if operator == "eq":
        return actual == condition.value
    if operator == "ne":
        return actual != condition.value
    if operator == "lt":
        return actual < condition.value
    if operator == "le":
        return actual <= condition.value
    if operator == "gt":
        return actual > condition.value
    if operator == "ge":
        return actual >= condition.value
    if operator == "between":
        return condition.value <= actual <= condition.valueTo
    if operator == "in":
        return actual in set(condition.value or ())
    if operator == "not_in":
        return actual not in set(condition.value or ())
    return False


def evaluateCondition(
    condition: RuleCondition,
    facts: Mapping[str, Any],
    spec: CatalogField | None,
    *,
    domain: str,
) -> ConditionTrace:
    """求值单条条件（空值语义在此生效）。"""
    raw = facts.get(condition.field)
    source = spec.source if spec else "unknown"
    if raw is None:
        if condition.operator == "is_null":
            satisfied = True
        elif condition.operator == "is_not_null":
            satisfied = False
        else:
            satisfied = condition.nullPolicy == "match"
        return ConditionTrace(
            field=condition.field,
            operator=condition.operator,
            expected=condition.value,
            actual=None,
            source=source,
            satisfied=satisfied,
        )
    actual = raw
    if spec is not None:
        try:
            actual = coerceValue(raw, spec.type)
        except ValueError:
            actual = raw
    if condition.operator in ("eq_field", "ne_field"):
        other = facts.get(str(condition.value))
        otherSpec = catalogField(domain, str(condition.value))
        if other is None:
            satisfied = condition.nullPolicy == "match"
        else:
            try:
                otherValue = (
                    coerceValue(other, otherSpec.type) if otherSpec else other
                )
            except ValueError:
                otherValue = other
            equal = actual == otherValue
            satisfied = equal if condition.operator == "eq_field" else not equal
        return ConditionTrace(
            field=condition.field,
            operator=condition.operator,
            expected=condition.value,
            actual=actual,
            source=source,
            satisfied=satisfied,
        )
    satisfied = _compare(actual, condition)
    return ConditionTrace(
        field=condition.field,
        operator=condition.operator,
        expected=condition.value,
        actual=actual,
        source=source,
        satisfied=satisfied,
    )


def evaluateRow(
    row: RuleRow,
    facts: Mapping[str, Any],
    *,
    domain: str,
) -> tuple[bool, tuple[ConditionTrace, ...]]:
    """求值一行（``whenAll`` 全中 + ``whenAny`` 至少一条；``whenAny`` 空则不限制）。"""
    traces: list[ConditionTrace] = []
    for condition in row.whenAll:
        spec = catalogField(domain, condition.field)
        traces.append(evaluateCondition(condition, facts, spec, domain=domain))
    if not all(trace.satisfied for trace in traces):
        return False, tuple(traces)
    if row.whenAny:
        anyTraces: list[ConditionTrace] = []
        for condition in row.whenAny:
            spec = catalogField(domain, condition.field)
            anyTraces.append(evaluateCondition(condition, facts, spec, domain=domain))
        if not any(trace.satisfied for trace in anyTraces):
            return False, tuple([*traces, *anyTraces])
        traces.extend(anyTraces)
    return True, tuple(traces)


def evaluate(
    table: RuleTable,
    facts: Mapping[str, Any],
) -> RuleEvaluation:
    """对一份事实求值（返回命中规则、输入来源、阈值与解释）。"""
    ordered = sorted(table.rows, key=lambda row: (row.priority, row.rowId))
    matchedRowIds: list[str] = []
    for row in ordered:
        ok, traces = evaluateRow(row, facts, domain=table.domain)
        if not ok:
            continue
        matchedRowIds.append(row.rowId)
        hit = RuleHit(
            rowId=row.rowId,
            priority=row.priority,
            conclusion=row.conclusion,
            severity=row.severity,
            explanation=row.explanation or f"命中决策行 {row.rowId}",
            traces=traces,
        )
        return RuleEvaluation(
            conclusion=row.conclusion,
            ruleCode=table.code,
            ruleVersion=table.version,
            hit=hit,
            explanation=hit.explanation,
            matchedRowIds=tuple(matchedRowIds),
        )
    return RuleEvaluation(
        conclusion=table.defaultConclusion,
        ruleCode=table.code,
        ruleVersion=table.version,
        hit=None,
        explanation=f"无决策行命中（默认结论 {table.defaultConclusion}）",
        matchedRowIds=(),
    )


def evaluateAll(
    table: RuleTable,
    factList: Iterable[Mapping[str, Any]],
) -> list[RuleEvaluation]:
    """批量求值。"""
    return [evaluate(table, facts) for facts in factList]


# ---------------------------------------------------------------------------
# 版本差异
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TableDiff:
    """两个规则集版本的差异。"""

    addedRows: tuple[str, ...]
    removedRows: tuple[str, ...]
    changedRows: tuple[str, ...]
    unchangedRows: tuple[str, ...]
    defaultConclusionChanged: bool

    def toDict(self) -> dict[str, Any]:
        return {
            "addedRows": list(self.addedRows),
            "changedRows": list(self.changedRows),
            "defaultConclusionChanged": self.defaultConclusionChanged,
            "removedRows": list(self.removedRows),
            "unchangedRows": list(self.unchangedRows),
        }


def diffTables(left: RuleTable, right: RuleTable) -> TableDiff:
    """比较两个版本的决策表（结构差异）。"""
    leftRows = {row.rowId: row for row in left.rows}
    rightRows = {row.rowId: row for row in right.rows}
    added = tuple(sorted(set(rightRows) - set(leftRows)))
    removed = tuple(sorted(set(leftRows) - set(rightRows)))
    changed = tuple(
        sorted(
            rowId
            for rowId in set(leftRows) & set(rightRows)
            if leftRows[rowId] != rightRows[rowId]
        )
    )
    unchanged = tuple(
        sorted(
            rowId
            for rowId in set(leftRows) & set(rightRows)
            if leftRows[rowId] == rightRows[rowId]
        )
    )
    return TableDiff(
        addedRows=added,
        removedRows=removed,
        changedRows=changed,
        unchangedRows=unchanged,
        defaultConclusionChanged=left.defaultConclusion != right.defaultConclusion,
    )
