"""Q4-A01 复核工具 · 3：**受控 A/B 对照**（同一份 cases，只切代码）。

## 为什么要有这个工具

Q4-A01 评审 MEDIUM-4 指出：原先「修复前 vs 修复后」的两张表**输入不同**
（修复前那份 cases 里 V15 题没有 ``expected_rows``，新代码换成
``diagnostic8-cases.jsonl``）⇒ 28 行变化里只有 4 行是**真代码修复**，
其余 24 行是**输入变了**，被误归因为代码效果。

⇒ 本工具**只比两份结果表**（不重跑模型、不改输入），
并**逐列**列出差异 ⇒ 输入相同、仅代码不同。

## 用法

```bash
cd backend
.venv/bin/python ../Harness/changes/2026-12-31-q4-a01-fusion-measure/tools/ab_diff.py \
  --before /tmp/q4a01-ab-before \
  --after  ../Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/ab/after \
  --out    ../Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/ab/diff.md
```
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def _rows(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row["case_id"], row["mode"]): row
        for row in csv.DictReader(path.read_text(encoding="utf-8").splitlines())
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="两份四模式结果表的受控 A/B 对照")
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    beforeDir = Path(args.before)
    afterDir = Path(args.after)
    before = _rows(beforeDir / "mode-results.csv")
    after = _rows(afterDir / "mode-results.csv")
    commonColumns = [
        column
        for column in (beforeDir / "mode-results.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
        if column in (afterDir / "mode-results.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    ]
    addedColumns = [
        column
        for column in (afterDir / "mode-results.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
        if column not in commonColumns
    ]

    changed: list[dict] = []
    for key in sorted(set(before) | set(after)):
        left = before.get(key)
        right = after.get(key)
        if left is None or right is None:
            changed.append({"key": f"{key[0]}#{key[1]}", "column": "(整行)", "before": "—", "after": "—" if right is None else "有"})
            continue
        for column in commonColumns:
            if left.get(column, "") != right.get(column, ""):
                changed.append(
                    {
                        "key": f"{key[0]}#{key[1]}",
                        "column": column,
                        "before": left.get(column, ""),
                        "after": right.get(column, ""),
                    }
                )

    byColumn: dict[str, int] = {}
    for item in changed:
        byColumn[item["column"]] = byColumn.get(item["column"], 0) + 1

    lines = [
        "# 受控 A/B 对照（**输入相同、仅代码不同**）",
        "",
        f"- before：`{beforeDir}`｜after：`{afterDir}`",
        f"- 行数：before {len(before)} / after {len(after)}；**差异单元格 {len(changed)}**",
        f"- 新增列（after 才有）：{', '.join(addedColumns) or '（无）'}",
        "",
        "## 差异按列",
        "",
        "| 列 | 差异行数 |",
        "|---|---|",
    ]
    for column, count in sorted(byColumn.items(), key=lambda item: -item[1]):
        lines.append(f"| `{column}` | {count} |")
    lines += [
        "",
        "## 差异明细",
        "",
        "| 键 | 列 | before | after |",
        "|---|---|---|---|",
    ]
    for item in changed:
        lines.append(
            "| `{key}` | `{column}` | {b} | {a} |".format(
                key=item["key"],
                column=item["column"],
                b=item["before"].replace("|", "／") or "（空）",
                a=item["after"].replace("|", "／") or "（空）",
            )
        )
    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(
                {
                    "before": str(beforeDir),
                    "after": str(afterDir),
                    "added_columns": addedColumns,
                    "by_column": byColumn,
                    "changed": changed,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(f"changed cells={len(changed)} byColumn={byColumn}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
