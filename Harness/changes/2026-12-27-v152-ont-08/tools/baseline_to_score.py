#!/usr/bin/env python3
"""V1.5.2 C4 · 把 ``baseline_run.py`` 原始输出转成 ``candidate-score.csv``。

用法：
    python3 baseline_to_score.py --raw /tmp/v152_c4_baseline_run.out --csv candidate-score.csv

⚠️ 只转换**真实跑出来的** JSON（脚本不写死任何数字）；找不到 JSON 即退出码 1。
⚠️ 首轮基线不是正式准确率；未人工处置 ⇒ ``adoptionRate`` 为空（API 返回 null）。
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

FIELDNAMES = [
    "truthVersion",
    "scopeNote",
    "candidateType",
    "recommended",
    "correct",
    "missed",
    "falsePositive",
    "decided",
    "adopted",
    "adoptionRate",
    "elapsedMs",
    "modelVersion",
    "promptVersion",
    "scopeKey",
    "runId",
    "note",
]

NOTE = "首轮真实模型基线（非正式准确率）；人工真值 proc-truth-v1；未人工处置 ⇒ 采纳率未知(null)"


def extractPayload(text: str) -> dict[str, Any]:
    """从（可能带 SQL 日志的）stdout 里取出最后一个 JSON 文档。"""
    marker = '\n{\n  "run"'
    index = text.rfind(marker)
    if index < 0:
        index = text.find('{\n  "run"')
        if index < 0:
            raise ValueError("输出里找不到 baseline JSON（{ \"run\": ... }）")
    else:
        index += 1
    return json.loads(text[index:])


def buildRows(
    payload: dict[str, Any],
    *,
    modelVersion: str | None = None,
    promptVersion: str | None = None,
) -> list[dict[str, Any]]:
    run = payload["run"]
    metrics = payload["metrics"]
    base = {
        "truthVersion": metrics.get("truthVersion", ""),
        "scopeNote": metrics.get("scopeNote", ""),
        "elapsedMs": metrics.get("elapsedMs", run.get("elapsedMs", 0)),
        "modelVersion": modelVersion or run.get("modelVersion", ""),
        "promptVersion": promptVersion or run.get("promptVersion", ""),
        "scopeKey": run.get("scopeKey", ""),
        "runId": run.get("runId", ""),
    }
    rows: list[dict[str, Any]] = []
    for item in metrics.get("byType", []):
        rows.append(
            {
                **base,
                "candidateType": item.get("candidateType", ""),
                "recommended": item.get("recommended", 0),
                "correct": item.get("correct", 0),
                "missed": item.get("missed", 0),
                "falsePositive": item.get("falsePositive", 0),
                "decided": "",
                "adopted": "",
                "adoptionRate": "",
                "note": NOTE,
            }
        )
    rows.append(
        {
            **base,
            "candidateType": "TOTAL",
            "recommended": metrics.get("totalRecommended", 0),
            "correct": metrics.get("totalCorrect", 0),
            "missed": metrics.get("totalMissed", 0),
            "falsePositive": metrics.get("totalFalsePositive", 0),
            "decided": metrics.get("decided", 0),
            "adopted": metrics.get("adopted", 0),
            "adoptionRate": (
                "" if metrics.get("adoptionRate") is None else metrics["adoptionRate"]
            ),
            "note": NOTE,
        }
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", required=True)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--model-version", default=None)
    parser.add_argument("--prompt-version", default=None)
    args = parser.parse_args()
    try:
        payload = extractPayload(Path(args.raw).read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"失败：{exc}")
        return 1
    rows = buildRows(
        payload,
        modelVersion=args.model_version,
        promptVersion=args.prompt_version,
    )
    with Path(args.csv).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"已写出 {len(rows)} 行 ⇒ {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
