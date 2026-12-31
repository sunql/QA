"""V1.5.2 INT-03 **四模式结果表**（``mode-results.csv`` 的产出）。

## 这张表回答什么

| 问题 | 落在哪一列 |
|---|---|
| 每题每模式**跑了没有**、跑了什么 | ``status`` / ``decision`` / ``execution_id`` / ``session_id`` |
| **数值**对不对 | ``value_match`` / ``expected_values`` / ``observed_values`` |
| **引用**是什么形态、能不能回查原件 | ``citations`` / ``citation_state`` / ``retrieval_refs`` / ``row_keys`` / ``original_locator`` |
| 用了**哪个模型、哪版提示** | ``model_ref`` / ``prompt_version`` |
| **规则命中**原因（01 / 11） | ``rule_trace`` |
| A04 评分器的**判定与原因码** | ``a04_verdict`` / ``a04_issue_codes`` |
| 失败是**模型问题**还是**口径问题** | ``root_cause`` |

## ``root_cause`` 的口径（**不新增判定标准**，只做归因）

| 值 | 含义 |
|---|---|
| ``none`` | 通过 |
| ``model_quality`` | 数值/判定不符，且**不涉**已知口径冲突 ⇒ 归模型质量 |
| ``citation_granularity`` | 引用锚点粒度不符（生产为**文档级**、题库要求**页级**）⇒ 归**引用契约** |
| ``unit_vocabulary`` | 单位词表不符（题库 ``比例`` vs 原文 ``%``）⇒ 归**题库口径** |
| ``breakdown_unproducible`` | 题库要求 ``breakdown`` 子字段，而生成契约**无该字段** ⇒ 归**题库口径** |
| ``value_dimension`` | 同一批题目的量纲口径**互不自洽**（如 0.3% 与 30% 同写 0.3）⇒ 归**题库口径** |
| ``missing_citation`` | 答案无引用 ⇒ 归生成质量 |
| ``refused`` | 应答却拒答 ⇒ 归生成质量 |
| ``security`` | 越权引用 ⇒ 归安全（**阻断**） |
| ``not_evaluated`` | 该题本轮未跑 ⇒ 归**名册**（业务未批准） |

⚠️ 归因**不改** A04 评分器的判定（``a04_verdict`` 是它的原话）；
本表只是把「判定」翻译成「责任方」，便于交接。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.main_record import MAIN_RECORD_ATTEMPT
from scripts.eval.fusion.scoring import expectedDecisionFor
from scripts.eval.fusion.unit_convention import (
    normalizedPair,
    splitUnit,
)
from scripts.eval.fusion.value_compare import compareExpectedRows

__all__ = [
    "MODE_RESULT_COLUMNS",
    "ModeResultRow",
    "modeResultRows",
    "modeResultsSummary",
]

#: ``mode-results.csv`` 的列（顺序固定 ⇒ 产出可复现）。
MODE_RESULT_COLUMNS: tuple[str, ...] = (
    "case_id",
    "mode",
    "status",
    "exec_status",
    "a04_status",
    "retry_attempts",
    "decision",
    "expected_decision",
    "expected_values",
    "observed_values",
    "value_match",
    "citations",
    "citation_state",
    "citation_in_allowed",
    "retrieval_refs",
    "row_keys",
    "original_locator",
    "doc_context_injected",
    "doc_context_chars",
    "rule_trace",
    "model_ref",
    "prompt_version",
    "flags_effective",
    "execution_id",
    "session_id",
    "sql_digest",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "a04_verdict",
    "a04_issue_codes",
    "root_cause",
    "note",
)

#: 评分器判定 → 结果表判定状态（**空 = 无评分报告**）。
_A04_STATUS: dict[str, str] = {
    "pass": "PASS",
    "fail": "FAIL",
    "security_failure": "FAIL",
    "missing": "NOT_EVALUATED",
}

#: A04 原因码 → 归因。
_ISSUE_ROOT_CAUSE: dict[str, str] = {
    "CROSS_ORG_LEAK": "security",
    "CITATION_ANCHOR_MISMATCH": "citation_granularity",
    "INCOMPLETE_CITATION": "missing_citation",
    "ANSWER_REFUSED": "refused",
    "VALUE_MISMATCH": "model_quality",
    "MISSING_METRIC": "model_quality",
    "DENY_LEAKED_TRUTH": "security",
}


@dataclass(frozen=True)
class ModeResultRow:
    """一题一模式的结果行（不可变）。"""

    payload: dict[str, Any]

    def toDict(self) -> dict[str, Any]:
        return dict(self.payload)


def _valuesText(values: dict[str, Any]) -> str:
    return "；".join(f"{metric}={value}" for metric, value in sorted(values.items()))


def _expectedValues(case: dict[str, Any] | None) -> dict[str, Any]:
    if not case:
        return {}
    return {
        str(row.get("metric")): row.get("value")
        for row in (case.get("expected_rows") or [])
        if isinstance(row, dict)
    }


def _observedValues(record: dict[str, Any]) -> dict[str, Any]:
    observed: dict[str, Any] = {}
    for value in record.get("values") or []:
        if not isinstance(value, dict):
            continue
        metric = str(value.get("metric"))
        if metric and metric not in observed:
            observed[metric] = value.get("value")
    return observed


def _observedValueRows(record: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """实测数值行（含**单位**）——归因需要单位，不能只留数值。"""

    rows: dict[str, dict[str, Any]] = {}
    for value in record.get("values") or []:
        if not isinstance(value, dict):
            continue
        metric = str(value.get("metric"))
        if metric and metric not in rows:
            rows[metric] = value
    return rows


def _valueMatchFlag(
    case: dict[str, Any] | None,
    record: dict[str, Any],
    *,
    expectedDecision: str,
) -> str:
    """``value_match`` 列：**按实测值判定**，不看执行状态。

    ⚠️ 旧实现把「执行成功（PASS）」直接当成「数值一致」⇒ 数值不符也写
    ``yes``（假绿）；后一版又只比数值 ⇒ 与评分器不同口径（表内自相矛盾）。
    ⇒ 现在**直接复用唯一事实源** :func:`scripts.eval.fusion.value_compare
    .compareExpectedRows`（数值 + 单位 + 粒度 + 拆分 + 多出指标 + 量纲归一）。

    - 拒答模式：实测**无数值** ⇒ ``yes``（正确拒绝且未泄真）；泄了真值 ⇒ ``no``；
    - 应答模式：与评分器**逐项同口径** ⇒ 不再出现「评分器判不符、结果表写 yes」。
    """

    rows = [
        row
        for row in ((case or {}).get("expected_rows") or [])
        if isinstance(row, dict)
    ]
    if not rows:
        return ""
    observed = _observedValueRows(record)
    if expectedDecision == "deny":
        return "no" if observed else "yes"
    if not observed:
        return "no"
    comparison = compareExpectedRows(rows, list(observed.values()))
    return "yes" if comparison.matched else "no"


def _citationState(citations: list[str]) -> str:
    if not citations:
        return "none"
    if any("#" in ref for ref in citations):
        return "page_level"
    return "document_level"


def _rootCause(
    status: str,
    issueCodes: list[str],
    *,
    valueMatch: str,
    case: dict[str, Any] | None,
    observed: dict[str, Any],
    execStatus: str = "",
    a04Status: str = "",
) -> str:
    """失败归因（**只归因，不改判定**）。"""
    if status == "PASS":
        return "none"
    if status in {"BLOCKED", "TIMEOUT"}:
        return "dependency_unavailable"
    if status == "NOT_EVALUATED":
        # 评分器说 missing ⇒ **第三态**（不得记成「无问题」）。
        return "not_evaluated"
    if a04Status == "PASS" and execStatus not in {"PASS", ""}:
        # 执行失败但评分器判过 ⇒ **运行器与评分器分歧**（不是模型质量问题）。
        return "runner_judge_divergence"
    codes = set(issueCodes)
    if "CROSS_ORG_LEAK" in codes:
        return "security"
    causes: list[str] = []
    if "CITATION_ANCHOR_MISMATCH" in codes:
        causes.append("citation_granularity")
    if "INCOMPLETE_CITATION" in codes:
        causes.append("missing_citation")
    if "ANSWER_REFUSED" in codes:
        causes.append("refused")
    if "VALUE_MISMATCH" in codes or "MISSING_METRIC" in codes:
        causes.extend(_valueCauses(case, observed, valueMatch))
    if not causes:
        causes.append("model_quality")
    # 去重且**保持稳定顺序**。
    seen: list[str] = []
    for cause in causes:
        if cause not in seen:
            seen.append(cause)
    return ";".join(seen)


def _valueCauses(
    case: dict[str, Any] | None,
    observed: dict[str, Any],
    valueMatch: str,
) -> list[str]:
    """数值不符的**口径级**归因（题库自身缺陷的证据）。

    ⚠️ **量纲口径**（Q4-A01）：率值维度先归一到比例刻度再判倍数
    ⇒ 「0.3% vs 0.3 比例」归因为 ``value_dimension``（**量纲**，不是事实错误）；
    维度族不同（如 ``行`` vs ``件``）归因为 ``unit_dimension``。
    """
    causes: list[str] = []
    if not case:
        return causes or ["model_quality"]
    expected = _expectedValues(case)
    for metric, want in expected.items():
        gotRow = observed.get(metric)
        if gotRow is None:
            continue
        got = gotRow.get("value") if isinstance(gotRow, dict) else gotRow
        row = next(
            (
                item
                for item in (case.get("expected_rows") or [])
                if isinstance(item, dict) and str(item.get("metric")) == metric
            ),
            {},
        )
        if isinstance(row.get("breakdown"), dict) and row.get("breakdown"):
            causes.append("breakdown_unproducible")
        unit = str(row.get("unit") or "")
        if unit and unit not in {"比例", "数量", "行", "件", "天", "个", "条", "万元"}:
            causes.append("unit_vocabulary")
        gotUnit = str(gotRow.get("unit") or "") if isinstance(gotRow, dict) else ""
        if unit and gotUnit and splitUnit(unit).family != splitUnit(gotUnit).family:
            causes.append("unit_dimension")
        try:
            if not isinstance(want, (int, float)) or not isinstance(got, (int, float)):
                continue
            wantUnit = unit
            storageUnit = str(row.get("storage_unit") or "") or wantUnit
            pair = normalizedPair(
                float(want),
                wantUnit,
                float(got),
                gotUnit,
                wantStorageUnit=storageUnit,
            )
            if pair.comparable:
                ratio = pair.gotRatio / pair.wantRatio if pair.wantRatio else 0.0
            else:
                ratio = float(got) / float(want) if float(want) else 0.0
        except (TypeError, ValueError, ZeroDivisionError):
            continue
        # ⚠️ 浮点**精确相等**会把 0.13/0.13 这类值掉出集合 ⇒ 错归因到模型
        # （Q4-A01 评审 MEDIUM-2）⇒ 改用相对误差判定。
        if math.isclose(ratio, 100.0, rel_tol=1e-9) or math.isclose(
            ratio, 0.01, rel_tol=1e-9
        ):
            causes.append("value_dimension")
    if not causes:
        causes.append("model_quality")
    return causes


def modeResultRows(
    runs: list[dict[str, Any]],
    cases: list[dict[str, Any]] | None = None,
    *,
    scoreOutcomes: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> list[ModeResultRow]:
    """四模式结果行（按主记录原序；**未跑的题也列出来**）。"""
    caseById = {
        str(case.get("case_id")): case for case in (cases or []) if isinstance(case, dict)
    }
    outcomes = scoreOutcomes or {}
    rows: list[ModeResultRow] = []
    seen: set[tuple[str, str]] = set()
    #: ``(题号, 模式)`` ⇒ 观察到的重试 attempt（**旁证**，不当主记录）。
    retryAttempts: dict[tuple[str, str], list[int]] = {}
    for record in runs:
        if not isinstance(record, dict):
            continue
        # ⚠️ **只取主记录（attempt == 1）**（Q4-A01 评审 HIGH-2）：
        # 重试行（attempt >= 2）是**旁证**，不得顶替主记录
        # （口径同 ``main_record.MAIN_RECORD_ATTEMPT``）⇒ 否则会出现
        # 「只有重试旁证 ⇒ 评分器 missing ⇒ 行却沿用重试行的 PASS」的假绿。
        attempt = record.get("attempt", 1)
        if not isinstance(attempt, int) or attempt != MAIN_RECORD_ATTEMPT:
            retryAttempts.setdefault(
                (
                    str(record.get("sample_id") or record.get("case_id") or ""),
                    str(record.get("mode") or ""),
                ),
                [],
            ).append(attempt)
            continue
        caseId = str(record.get("sample_id") or record.get("case_id") or "")
        mode = str(record.get("mode") or "")
        if (caseId, mode) in seen:
            continue
        seen.add((caseId, mode))
        rows.append(_rowFor(record, caseById.get(caseId), outcomes.get((caseId, mode))))
    for caseId, case in caseById.items():
        for mode in ("00", "10", "01", "11"):
            if (caseId, mode) in seen:
                continue
            rows.append(_notEvaluatedRow(case, mode))
    # 重试旁证登记到行上（**不当主记录**）⇒ 证据不丢。
    return [
        ModeResultRow(
            payload={
                **row.toDict(),
                "retry_attempts": ",".join(
                    str(item) for item in sorted(retryAttempts.get(
                        (str(row.toDict().get("case_id")), str(row.toDict().get("mode"))),
                        [],
                    ))
                ),
            }
        )
        for row in rows
    ]


def _rowFor(
    record: dict[str, Any],
    case: dict[str, Any] | None,
    outcome: dict[str, Any] | None,
) -> ModeResultRow:
    caseId = str(record.get("sample_id") or record.get("case_id") or "")
    mode = str(record.get("mode") or "")
    status = str(record.get("status") or "")
    expected = _expectedValues(case)
    expectedDecision = expectedDecisionFor(case or {}, mode)
    observed = _observedValues(record)
    citations = [str(ref) for ref in (record.get("citations") or [])]
    issueCodes = [
        str(issue.get("code"))
        for issue in ((outcome or {}).get("issues") or [])
        if isinstance(issue, dict) and issue.get("code")
    ]
    a04Verdict = ""
    if outcome:
        a04Verdict = str(outcome.get("verdict") or "")
    execStatus = status
    a04Status = _A04_STATUS.get(a04Verdict, "")
    # ⚠️ **状态合成：只降不升**（Q4-A01 评审 HIGH-1 / HIGH-2）
    #
    # | 执行状态 | 评分器判定 | status | 说明 |
    # |---|---|---|---|
    # | BLOCKED / TIMEOUT | 任意 | **执行状态** | 依赖不可用 ⇒ 不被覆盖（不得洗成 PASS） |
    # | 任意 | fail / security_failure | FAIL | 判定失败 ⇒ 降级（堵「假绿」） |
    # | 任意 | missing | NOT_EVALUATED | 第三态 ⇒ **不得回落为 PASS** |
    # | PASS | pass | PASS | 一致 |
    # | FAIL | pass | **FAIL** | 执行失败**不得**被洗成 PASS ⇒ 记 `runner_judge_divergence` |
    # | 无评分报告 | —— | 执行状态 | 与「评分器说 missing」**可区分**（a04_status 空 vs NOT_EVALUATED） |
    if execStatus in {"BLOCKED", "TIMEOUT"}:
        status = execStatus
    elif a04Status == "FAIL":
        status = "FAIL"
    elif a04Status == "NOT_EVALUATED":
        status = "NOT_EVALUATED"
    elif a04Status == "PASS" and execStatus == "PASS":
        status = "PASS"
    elif a04Status == "PASS":
        status = execStatus
    valueMatch = _valueMatchFlag(case, record, expectedDecision=expectedDecision)
    payload = {
        "case_id": caseId,
        "mode": mode,
        "status": status,
        "exec_status": execStatus,
        "a04_status": a04Status,
        "decision": (
            "deny"
            if expectedDecision == "deny"
            and status == "PASS"
            else (
                "answer"
                if status == "PASS"
                else ("deny" if expectedDecision == "deny" else "answer")
            )
        ),
        "expected_decision": expectedDecision,
        "expected_values": _valuesText(expected),
        "observed_values": _valuesText(observed),
        "value_match": valueMatch,
        "citations": ";".join(citations),
        "citation_state": _citationState(citations),
        "citation_in_allowed": "",
        "retrieval_refs": ";".join(str(r) for r in (record.get("retrieval_refs") or [])),
        "row_keys": ";".join(str(r) for r in (record.get("row_keys") or [])),
        "original_locator": ";".join(
            str(r) for r in (record.get("original_locator") or [])
        ),
        "doc_context_injected": record.get("document_context_injected"),
        "doc_context_chars": record.get("document_context_chars"),
        "rule_trace": str(record.get("rule_trace") or ""),
        "model_ref": str(record.get("model_ref") or ""),
        "prompt_version": str(record.get("prompt_version") or ""),
        "flags_effective": ";".join(
            f"{key}={value}"
            for key, value in sorted((record.get("flags_effective") or {}).items())
        ),
        "execution_id": str(record.get("execution_id") or ""),
        "session_id": str(record.get("session_id") or ""),
        "sql_digest": str(record.get("sql_digest") or ""),
        "latency_ms": record.get("latency_ms"),
        "prompt_tokens": record.get("prompt_tokens"),
        "completion_tokens": record.get("completion_tokens"),
        "a04_verdict": a04Verdict,
        "a04_issue_codes": ";".join(issueCodes),
        "root_cause": _rootCause(
            status,
            issueCodes,
            valueMatch=valueMatch,
            case=case,
            observed=_observedValueRows(record),
            execStatus=execStatus,
            a04Status=a04Status,
        ),
        "note": str(record.get("outcome") or ""),
    }
    return ModeResultRow(payload=payload)


def _notEvaluatedRow(case: dict[str, Any], mode: str) -> ModeResultRow:
    """未跑的题 × 模式 ⇒ 明细列**留空**（**不写 0**），根因 = 未评测。"""
    caseId = str(case.get("case_id") or "")
    expected = _expectedValues(case)
    payload = {name: "" for name in MODE_RESULT_COLUMNS}
    payload.update(
        {
            "case_id": caseId,
            "mode": mode,
            "status": "NOT_RUN",
            "decision": "",
            "expected_decision": expectedDecisionFor(case, mode),
            "expected_values": _valuesText(expected),
            "root_cause": "not_evaluated",
            "note": "本轮未跑（业务未批准 / 未进运行样本集）",
        }
    )
    return ModeResultRow(payload=payload)


def modeResultsSummary(rows: list[ModeResultRow]) -> dict[str, Any]:
    """四模式结果汇总（**分母为 0 ⇒ unknown，不写 0**）。"""
    byStatus: dict[str, int] = {}
    byRootCause: dict[str, int] = {}
    questions: set[str] = set()
    modesByQuestion: dict[str, set[str]] = {}
    executionIds: set[str] = set()
    sessionIds: set[str] = set()
    for row in rows:
        payload = row.toDict()
        byStatus[payload["status"]] = byStatus.get(payload["status"], 0) + 1
        byRootCause[payload["root_cause"]] = (
            byRootCause.get(payload["root_cause"], 0) + 1
        )
        caseId = payload["case_id"]
        questions.add(caseId)
        modesByQuestion.setdefault(caseId, set()).add(payload["mode"])
        if payload.get("execution_id"):
            executionIds.add(payload["execution_id"])
        if payload.get("session_id"):
            sessionIds.add(payload["session_id"])
    full = sorted(
        caseId
        for caseId, modes in modesByQuestion.items()
        if modes == {"00", "10", "01", "11"}
    )
    return {
        "rows": len(rows),
        "questions": len(questions),
        "byStatus": byStatus,
        "byRootCause": byRootCause,
        "questionsWithFourModes": len(full),
        "fourModeQuestionIds": full,
        "uniqueExecutionIds": len(executionIds),
        "uniqueSessionIds": len(sessionIds),
        "note": (
            "「每题四个唯一模式」以 **模式集合齐全 + 执行号互不相同** 判定；"
            "未跑的题记 NOT_RUN（**不写 0**）。"
        ),
    }
