"""Q4-A01 复核工具 · 1：**重跑评分器**（不重跑模型）。

## 为什么有这个工具

Q4-A01 的诊断运行（``artifacts/run-diagnostic8/``）是**修复前**的读数。
量纲归一化修复（``backend/scripts/eval/fusion/unit_convention.py`` +
``scoring.py`` / ``v15_runner_judge.py`` / ``v152_mode_results.py``）之后，
**同一批已落盘的运行结果**用新评分器重算 ⇒ 用来证明：

- 判定翻转只发生在**量纲**键上（``FUSION-014#10/#11``：30 % ≡ 0.3 比例）；
- ``FUSION-013#10/#11`` **仍判失败**（0.3% vs 0.3 比例，量纲差 100 倍）
  ⇒ 该键的真值问题**不是**评分器能修的（等裁定）。

## 用法

```bash
cd backend
.venv/bin/python ../Harness/changes/2026-12-31-q4-a01-fusion-measure/tools/rescore_diagnostic8.py
```

⚠️ **只读**：本工具**不写** ``artifacts/run-diagnostic8/``（那是原始证据），
只写 ``artifacts/rescore-after-fix/``（新增证据）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[4] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from scripts.eval.fusion.scoring import scoreRun  # noqa: E402
from scripts.eval.fusion.v152_mode_results import (  # noqa: E402
    MODE_RESULT_COLUMNS,
    modeResultRows,
    modeResultsSummary,
)

_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACTS = _ROOT / "artifacts"
_OUT = _ARTIFACTS / "rescore-after-fix"


def _loadJsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="重跑评分器（不重跑模型）")
    parser.add_argument(
        "--cases",
        default=str(_ARTIFACTS / "diagnostic8-cases.jsonl"),
        help="用例集 jsonl（**A/B 两边必须用同一份**）",
    )
    parser.add_argument(
        "--runs",
        default=str(_ARTIFACTS / "run-diagnostic8" / "runs.jsonl"),
        help="主记录 jsonl",
    )
    parser.add_argument(
        "--results",
        default=str(_ARTIFACTS / "run-diagnostic8" / "results.jsonl"),
        help="评分器输入 jsonl",
    )
    parser.add_argument(
        "--out",
        default=str(_OUT),
        help="输出目录（**不得指向 artifacts/run-diagnostic8/**）",
    )
    args = parser.parse_args()

    cases = _loadJsonl(Path(args.cases))
    results = _loadJsonl(Path(args.results))
    runs = _loadJsonl(Path(args.runs))
    outDir = Path(args.out)
    report = scoreRun(cases, results, onlyApproved=False)

    outDir.mkdir(parents=True, exist_ok=True)
    payload = report.toDict() if hasattr(report, "toDict") else report.__dict__
    (outDir / "score.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    # ── 四模式结果行（**假绿修复后的口径**）────────────────────────────
    outcomes = {
        (str(item.get("case_id")), str(item.get("mode"))): {
            "verdict": str(item.get("outcome") or ""),
            "detail": str(item.get("detail") or ""),
            "issues": [
                issue
                for issue in (payload.get("issues") or [])
                if isinstance(issue, dict)
                and str(issue.get("case_id")) == str(item.get("case_id"))
                and str(issue.get("mode")) == str(item.get("mode"))
            ],
        }
        for item in (payload.get("outcomes") or [])
    }
    rows = modeResultRows(runs, cases, scoreOutcomes=outcomes)
    summary = modeResultsSummary(rows)
    (outDir / "mode-results.summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (outDir / "mode-results.csv").write_text(
        ",".join(MODE_RESULT_COLUMNS)
        + "\n"
        + "\n".join(
            ",".join(
                str(row.toDict().get(column, "")).replace(",", "；")
                for column in MODE_RESULT_COLUMNS
            )
            for row in rows
        )
        + "\n",
        encoding="utf-8",
    )
    print("mode-results byStatus:", summary["byStatus"])
    print("mode-results byRootCause:", summary["byRootCause"])

    print(f"cases={report.evaluatedCases} records={report.mainRecords}")
    print(f"passed={report.passed} failed={report.failed} accuracy={report.accuracy}")
    for issue in report.issues:
        print(f"  [{issue.code}] {issue.caseId}#{issue.mode}: {issue.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
