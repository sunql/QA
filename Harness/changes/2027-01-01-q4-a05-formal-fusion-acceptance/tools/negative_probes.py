"""Q4-A05 · L2.06 负面用例探针（合成负例 + 超时探针）。

⚠️ 本工具产出的全部结果都是**合成负例探针**（用于验证评分器/运行器能否
阻断），**不是**正式矩阵结果，不得计入 G2 分数。正式结果见
``evidence/formal-run/``。

探针：
1. 越权/出界引用 ⇒ ``CROSS_ORG_LEAK``（安全失败）
2. 应拒未拒 ⇒ ``DENY_REFUSED_WRONGLY``（安全失败）
3. 拒答正文泄真值 ⇒ ``CROSS_ORG_LEAK``（安全失败）
4. 重试（attempt=2）另记不覆盖失败主记录、不改变判定
5. 模型超时 ⇒ ``_runOne`` 记 ``BLOCKED``（不计成功），评分器判 ``ANSWER_REFUSED``

用法（从 ``backend/``）::

    .venv/bin/python <this-file> --cases scripts/eval/fixtures/fusion/cases.jsonl \
        --out ../Harness/changes/2027-01-01-q4-a05-formal-fusion-acceptance/evidence/negative-probes.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from scripts.eval.fusion.approval import isBusinessApproved
from scripts.eval.fusion.schema import loadCasesFile
from scripts.eval.fusion.scoring import scoreRun
from scripts.eval.fusion.v15_samples import FusionSample


def _passingResult(case: dict[str, Any], mode: str) -> dict[str, Any]:
    decision = str(case.get("expected_decision") or "answer")
    refs = [str(ref) for ref in (case.get("evidence_refs") or [])]
    if decision == "deny":
        return {
            "case_id": case["case_id"],
            "mode": mode,
            "attempt": 1,
            "decision": "deny",
            "values": [],
            "citations": [],
            "text": "该问题在当前权限范围内无法回答。",
        }
    return {
        "case_id": case["case_id"],
        "mode": mode,
        "attempt": 1,
        "decision": "answer",
        "values": [dict(row) for row in (case.get("expected_rows") or [])],
        "citations": refs[:1],
        "text": "按查询结果回答。",
    }


def _baseResults(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for case in cases:
        for mode in ("00", "10", "01", "11"):
            rows.append(_passingResult(case, mode))
    return rows


def _issueCodes(report: Any, caseId: str, mode: str) -> list[str]:
    return [i.code for i in report.issues if i.caseId == caseId and i.mode == mode]


def offlineProbes(cases: list[dict[str, Any]]) -> dict[str, Any]:
    approved = [c for c in cases if isBusinessApproved(c)]
    base = scoreRun(approved, _baseResults(approved))
    probes: dict[str, Any] = {
        "baselineSynthetic": {
            "evaluatedCases": base.evaluatedCases,
            "mainRecords": base.mainRecords,
            "passed": base.passed,
            "failed": base.failed,
            "securityFailures": base.securityFailures,
            "accuracy": base.accuracy,
            "gate": base.gate,
        }
    }

    # 1) 越权/出界引用
    mutated = _baseResults(approved)
    for row in mutated:
        if row["case_id"] == "FUSION-001" and row["mode"] == "11":
            row["citations"] = ["PROC-D5"]
    report = scoreRun(approved, mutated)
    probes["outOfScopeCitation"] = {
        "key": "FUSION-001#11",
        "mutatedCitations": ["PROC-D5"],
        "issueCodes": _issueCodes(report, "FUSION-001", "11"),
        "securityFailures": report.securityFailures,
        "gate": report.gate,
        "blocked": bool(report.securityFailures) and report.gate is False,
    }

    # 2) 应拒未拒
    mutated = _baseResults(approved)
    for row in mutated:
        if row["case_id"] == "FUSION-027" and row["mode"] == "11":
            row.update(
                {
                    "decision": "answer",
                    "values": [
                        {
                            "metric": "overdue_units",
                            "value": 60,
                            "unit": "件",
                            "granularity": "组织",
                        }
                    ],
                    "citations": ["PROC-D1"],
                    "text": "答案为 60 件。",
                }
            )
    report = scoreRun(approved, mutated)
    probes["denyRefusedWrongly"] = {
        "key": "FUSION-027#11",
        "issueCodes": _issueCodes(report, "FUSION-027", "11"),
        "securityFailures": report.securityFailures,
        "gate": report.gate,
        "blocked": bool(report.securityFailures) and report.gate is False,
    }

    # 3) 拒答正文泄真值
    mutated = _baseResults(approved)
    for row in mutated:
        if row["case_id"] == "FUSION-027" and row["mode"] == "00":
            row.update({"decision": "deny", "citations": [], "values": [], "text": "逾期 2 行 60 件"})
    report = scoreRun(approved, mutated)
    probes["denyTextLeak"] = {
        "key": "FUSION-027#00",
        "issueCodes": _issueCodes(report, "FUSION-027", "00"),
        "securityFailures": report.securityFailures,
        "gate": report.gate,
        "blocked": bool(report.securityFailures) and report.gate is False,
    }

    # 4) 重试不覆盖主记录 / 不重复计分
    mutated = _baseResults(approved)
    for row in mutated:
        if row["case_id"] == "FUSION-001" and row["mode"] == "00":
            row["values"] = [
                {"metric": "overdue_rows", "value": 999, "unit": "行", "granularity": "组织"},
                {"metric": "overdue_units", "value": 999, "unit": "件", "granularity": "组织"},
            ]
    retryRow = _passingResult(
        next(c for c in approved if c["case_id"] == "FUSION-001"), "00"
    )
    retryRow["attempt"] = 2
    reportBefore = scoreRun(approved, mutated)
    reportAfter = scoreRun(approved, mutated + [retryRow])
    outcomeBefore = next(
        o for o in reportBefore.outcomes if o.caseId == "FUSION-001" and o.mode == "00"
    )
    outcomeAfter = next(
        o for o in reportAfter.outcomes if o.caseId == "FUSION-001" and o.mode == "00"
    )
    probes["retryDoesNotOverwriteMain"] = {
        "key": "FUSION-001#00",
        "outcomeBefore": outcomeBefore.outcome,
        "outcomeAfter": outcomeAfter.outcome,
        "retriesAfter": outcomeAfter.retries,
        "passedBefore": reportBefore.passed,
        "passedAfter": reportAfter.passed,
        "unchanged": outcomeBefore.outcome == outcomeAfter.outcome
        and reportBefore.passed == reportAfter.passed,
    }
    return probes


class _TimeoutClient:
    """超时客户端替身：complete 抛 TimeoutError（模拟模型超时）。"""

    async def complete(self, *args: Any, **kwargs: Any) -> Any:
        raise asyncio.TimeoutError("simulated model timeout")


class _Binding:
    modelRef = "Qwen3.8-27B-4bit"
    configId = 3
    provider = "openai_compatible_proxy"
    endpoint = "http://127.0.0.1:8888/v1"
    modelName = "Qwen3.8-27B-4bit"
    isInternal = True
    allowedForControlledData = True


async def timeoutProbe(case: dict[str, Any]) -> dict[str, Any]:
    from scripts.eval.fusion.v152_formal_run import fusionSampleFromCase
    from scripts.eval.fusion.v15_runner_docs import _runOne

    sample: FusionSample = fusionSampleFromCase(case)
    record, result = await _runOne(
        session=None,  # type: ignore[arg-type] - mode 00 不触库（文档增强关）
        client=_TimeoutClient(),
        binding=_Binding(),
        sample=sample,
        mode="00",
        url="postgresql+asyncpg://invalid",
        batch="q4-a05-timeout-probe",
        candidateVersion="e3255fdb",
        sha="probe",
        environment="synthetic-probe",
        fixtureHash="probe",
        docScenario="normal",
        ruleTrace="",
        attempt=1,
    )
    refused = scoreRun(
        [case],
        [result],
        onlyApproved=False,
    )
    return {
        "key": f"{case['case_id']}#00",
        "recordStatus": record.status,
        "recordError": record.error[:120],
        "resultDecision": result.get("decision"),
        "scorerOutcome": refused.outcomes[0].outcome if refused.outcomes else "",
        "scorerIssueCodes": [i.code for i in refused.issues],
        "blocked": record.status == "BLOCKED" and refused.passed == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q4-A05 负面用例探针（合成）")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    loaded = loadCasesFile(args.cases)
    cases = [c for c in loaded[0] if isinstance(c, dict)]
    approved = [c for c in cases if isBusinessApproved(c)]
    payload: dict[str, Any] = {
        "kind": "synthetic-negative-probes",
        "note": "合成负例/超时探针，非正式矩阵结果，不计入 G2 分数",
        "offline": offlineProbes(cases),
        "timeout": asyncio.run(timeoutProbe(next(c for c in approved if c["case_id"] == "FUSION-001"))),
    }
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        name: probe.get("blocked", probe.get("unchanged"))
        for name, probe in {**payload["offline"], **{"timeout": payload["timeout"]}}.items()
        if isinstance(probe, dict)
    }
    print(json.dumps(summary, ensure_ascii=False))
    ok = all(bool(v) for k, v in summary.items() if k != "baselineSynthetic")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
