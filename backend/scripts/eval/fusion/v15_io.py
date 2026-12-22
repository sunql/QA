"""V1.5 INT-03 的**产物落盘**原语（命令层与运行器共用）。

⚠️ CSV 一律用 ``lineterminator="\\n"``：默认 CRLF 会被 ``git diff --check``
记成行尾空白（仓库既有约定）。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

__all__ = ["writeCsv", "writeJson"]


def writeCsv(path: str | Path, rows: list[dict[str, Any]], headers: list[str]) -> None:
    """写 CSV（固定表头 + ``\\n`` 行尾）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def writeJson(path: str | Path, payload: Any) -> None:
    """写 JSON（缩进 2，末尾换行）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
