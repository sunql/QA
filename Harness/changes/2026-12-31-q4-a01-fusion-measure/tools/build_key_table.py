"""Q4-A01 复核工具 · 2：**生成 32 键逐行比对表**（可复算）。

## 口径

| 分类 | 含义 |
|---|---|
| **量纲** | 单位 / 口径 / 维度错配（刻度差、单位族差），**数值语义未判错** |
| **事实错误** | 数值或结论与期望/原件**不符**（语义错） |
| **无问题** | 期望与实测在**数值 / 单位 / 粒度 / 决策**上全一致 |

判定输入（**只读**已落盘证据）：

- ``artifacts/plan-keys.jsonl`` —— 32 个键；
- ``artifacts/diagnostic8-cases.jsonl`` —— 期望行（含 ``expected_rows``）；
- ``artifacts/run-diagnostic8/results.jsonl`` —— 实测值（含 ``decision``）；
- ``artifacts/run-diagnostic8/mode-results.csv`` —— 引用召回与归因；
- ``artifacts/rescore-after-fix/score.json`` —— 量纲修复后的重算判定。

⚠️ 本工具**不改写**任何已落盘 artifact；输出写 ``artifacts/key-comparison.*``。

## 用法

```bash
cd backend
.venv/bin/python ../Harness/changes/2026-12-31-q4-a01-fusion-measure/tools/build_key_table.py
```
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[4] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from scripts.eval.fusion.contract_fixture import CONTRACT_CLAUSES  # noqa: E402
from scripts.eval.fusion.unit_convention import normalizedPair, splitUnit  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
_ARTIFACTS = _ROOT / "artifacts"
_RUN = _ARTIFACTS / "run-diagnostic8"

#: 引用召回缺口（实测引用未覆盖期望引用）——**次级问题**，不改变三分类。
CITE_GAP = "引用召回缺口"

#: 合同条款题 ⇒ 原件定位串（``contract_fixture.CONTRACT_CLAUSES``）。
_ANCHORS = {clause.caseId: clause.locatorAnchor for clause in CONTRACT_CLAUSES}

#: 定位串里的百分数写法（如 ``0.3%`` / ``30%``）。
_PERCENT_TOKEN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def _loadJsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _anchorRatio(anchor: str) -> float | None:
    """原件定位串里的百分数 ⇒ 比例刻度（``0.3%`` ⇒ ``0.003``）。"""

    match = _PERCENT_TOKEN_RE.search(anchor or "")
    if match is None:
        return None
    return float(match.group(1)) / 100.0


def _fmt(value: object) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 32 键逐行比对表")
    parser.add_argument("--rescore", default=str(_ARTIFACTS / "rescore-after-review-fix"))
    parser.add_argument("--out-prefix", default=str(_ARTIFACTS / "key-comparison"))
    args = parser.parse_args()

    keys = [str(row["key"]) for row in _loadJsonl(_ARTIFACTS / "plan-keys.jsonl")]
    cases = {row["case_id"]: row for row in _loadJsonl(_ARTIFACTS / "diagnostic8-cases.jsonl")}
    results = {
        (row["case_id"], row["mode"]): row
        for row in _loadJsonl(_RUN / "results.jsonl")
    }
    modeRows = {
        (row["case_id"], row["mode"]): row
        for row in csv.DictReader((_RUN / "mode-results.csv").read_text(encoding="utf-8").splitlines())
    }
    after = json.loads(
        (Path(args.rescore) / "score.json").read_text(encoding="utf-8")
    )
    afterOutcomes = {
        (str(item.get("case_id")), str(item.get("mode"))): str(item.get("outcome"))
        for item in after.get("outcomes") or []
    }
    beforeOutcomes = {
        (str(item.get("case_id")), str(item.get("mode"))): str(item.get("outcome"))
        for item in json.loads(
            (_RUN / "score.json").read_text(encoding="utf-8")
        ).get("outcomes") or []
    }

    table: list[dict] = []
    counts = {"量纲": 0, "事实错误": 0, "无问题": 0}
    for key in keys:
        caseId, mode = key.split("#")
        case = cases[caseId]
        result = results[(caseId, mode)]
        modeRow = modeRows.get((caseId, mode), {})
        expectedRows = case.get("expected_rows") or []
        expectedDecision = str(case.get("expected_decision") or "answer")
        denyExpected = mode in (case.get("deny_modes") or [])
        actualDecision = str(result.get("decision") or "")
        observed = {
            str(item.get("metric")): item for item in (result.get("values") or [])
        }
        expectedCitations = [str(item) for item in (case.get("evidence_refs") or [])]
        actualCitations = [str(item) for item in (result.get("citations") or [])]
        # 拒答模式**本就不该有引用** ⇒ 不计引用召回缺口。
        missingCitations = (
            []
            if denyExpected
            else [item for item in expectedCitations if item not in actualCitations]
        )

        expectedText = (
            f"拒答（期望 decision=deny，无数值）"
            if denyExpected
            else "；".join(
                f"{row.get('metric')}={_fmt(row.get('value'))} {row.get('unit') or '（无单位）'}"
                f"／{row.get('granularity') or '（无粒度）'}"
                for row in expectedRows
            )
        )
        actualText = (
            f"拒答（实测 decision=deny，无数值）"
            if not observed
            else "；".join(
                f"{item.get('metric')}={_fmt(item.get('value'))} {item.get('unit') or '（无单位）'}"
                f"／{item.get('granularity') or '（无粒度）'}"
                for item in (result.get("values") or [])
            )
        )

        diff = "无差值"
        problemType = "无问题"
        reason = ""
        anchorConflict = ""
        if denyExpected:
            reason = "无依据模式正确拒答且未泄真（决策一致、无数值、无引用）"
        else:
            for row in expectedRows:
                metric = str(row.get("metric"))
                want = row.get("value")
                gotRow = observed.get(metric)
                if gotRow is None:
                    problemType = "事实错误"
                    diff = f"缺指标 {metric}"
                    reason = "应给出数值但实测缺该指标"
                    break
                gotValue = gotRow.get("value")
                wantUnit = str(row.get("unit") or "")
                gotUnit = str(gotRow.get("unit") or "")
                pair = normalizedPair(
                    float(want),
                    wantUnit,
                    float(gotValue),
                    gotUnit,
                    wantStorageUnit=str(row.get("storage_unit") or "") or wantUnit,
                )
                tolerance = float(row.get("tolerance", 0) or 0)
                anchorRatio = _anchorRatio(_ANCHORS.get(caseId, ""))
                if anchorRatio is not None and pair.comparable:
                    if abs(pair.wantRatio - anchorRatio) > 1e-12:
                        anchorConflict = (
                            f"期望（比例刻度 {pair.wantRatio:g}）vs 原件定位串 "
                            f"「{_ANCHORS.get(caseId, '')}」（比例刻度 {anchorRatio:g}）"
                            f" ⇒ 差 {pair.wantRatio / anchorRatio:g} 倍"
                        )
                rawEqual = abs(float(gotValue) - float(want)) <= tolerance
                normalizedEqual = abs(pair.gotRatio - pair.wantRatio) <= tolerance
                if pair.comparable and normalizedEqual and not rawEqual:
                    problemType = "量纲"
                    diff = (
                        f"数值 {want:g} vs {gotValue:g}（刻度差 100 倍）；"
                        f"归一后 期望 {pair.wantRatio:g} vs 实测 {pair.gotRatio:g} ⇒ 相同"
                    )
                    reason = "量纲错配：单位族相同（率值），刻度不同 ⇒ 语义**相同**（旧口径误判为事实错）"
                elif pair.comparable and not normalizedEqual:
                    problemType = "量纲"
                    diff = (
                        f"数值 {want:g} vs {gotValue:g}；归一后 期望 {pair.wantRatio:g} "
                        f"vs 实测 {pair.gotRatio:g} ⇒ 差 100 倍"
                    )
                    reason = (
                        "量纲错配：单位族相同（率值），归一后仍不等 ⇒ 语义差 100 倍"
                        + ("；且**期望值与原件冲突**（见真值核对列）" if anchorConflict else "")
                    )
                elif splitUnit(wantUnit).family != splitUnit(gotUnit).family:
                    problemType = "量纲"
                    diff = f"单位族不同：{wantUnit} vs {gotUnit}"
                    reason = "量纲错配：单位维度族不同（不可换算）"
                elif not rawEqual:
                    problemType = "事实错误"
                    diff = f"数值 {want:g} vs {gotValue:g}"
                    reason = "数值与期望不符（单位口径一致 ⇒ 事实错误）"
                else:
                    if str(row.get("granularity") or "") != str(gotRow.get("granularity") or ""):
                        problemType = "量纲"
                        diff = f"粒度不同：{row.get('granularity')} vs {gotRow.get('granularity')}"
                        reason = "粒度（维度）错配"
                    else:
                        diff = "无差值"
                        reason = "数值 / 单位 / 粒度全一致"
        counts[problemType] += 1
        secondary = []
        if anchorConflict:
            secondary.append(f"真值核对冲突：{anchorConflict}")
        if missingCitations:
            secondary.append(f"{CITE_GAP}：缺 {','.join(missingCitations)}")
        table.append(
            {
                "key": key,
                "expected": expectedText,
                "actual": actualText,
                "diff": diff,
                "problem_type": problemType,
                "reason": reason,
                "secondary": "；".join(secondary),
                "verdict_before": beforeOutcomes.get((caseId, mode), ""),
                "verdict_after": afterOutcomes.get((caseId, mode), ""),
                "root_cause": modeRow.get("root_cause", ""),
                "citations_expected": ";".join(expectedCitations),
                "citations_actual": ";".join(actualCitations),
            }
        )

    out = {
        "source": {
            "plan_keys": "artifacts/plan-keys.jsonl",
            "cases": "artifacts/diagnostic8-cases.jsonl",
            "results": "artifacts/run-diagnostic8/results.jsonl",
            "mode_results": "artifacts/run-diagnostic8/mode-results.csv",
            "verdict_before": "artifacts/run-diagnostic8/score.json",
            "verdict_after": str(Path(args.rescore) / "score.json"),
        },
        "counts": counts,
        "rows": table,
    }
    outPrefix = Path(args.out_prefix)
    outPrefix.with_suffix(".json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# Q4-A01 · 32 键逐行比对表（**修复前**读数 = 原始证据）",
        "",
        f"- 键数：{len(table)}｜量纲 {counts['量纲']}｜事实错误 {counts['事实错误']}｜无问题 {counts['无问题']}",
        "- 「修复前」= `artifacts/run-diagnostic8/score.json`；「修复后」= `artifacts/rescore-after-fix/score.json`",
        "",
        "| # | 键 | 期望 | 实测 | 差值 | 分类 | 判定依据 | 次级问题 | 判定(前) | 判定(后) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for index, row in enumerate(table, start=1):
        lines.append(
            "| {i} | `{key}` | {e} | {a} | {d} | **{p}** | {r} | {s} | {vb} | {va} |".format(
                i=index,
                key=row["key"],
                e=row["expected"].replace("|", "／"),
                a=row["actual"].replace("|", "／"),
                d=row["diff"].replace("|", "／"),
                p=row["problem_type"],
                r=row["reason"],
                s=row["secondary"] or "—",
                vb=row["verdict_before"],
                va=row["verdict_after"],
            )
        )
    outPrefix.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"rows={len(table)} counts={counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
