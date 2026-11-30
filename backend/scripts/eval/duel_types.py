"""引擎对决的共享类型（批 2b-i Task 5 收尾）。

拆出独立模块的原因与 ``corpus_types`` 同源：``run_engine_duel``（编排）、
``duel_metrics``（纯判定）、``duel_report``（装配/归档）三方都要用同一批
类型，独立成模块可避免互相 import 形成环。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


class DuelError(RuntimeError):
    """对决前置条件或运行时错误（CLI 退出 3）。"""


@dataclass(frozen=True)
class DuelContext:
    """一次对决运行的共享上下文（引擎列表之外的依赖）。"""

    factory: object
    golden: dict
    goldenPath: Path
    corpusDir: Path
    sidecarUrl: str
    dpi: int
    resultsDir: Path
    paddleTimingComparable: bool
    sidecarContainer: str
    allowProd: bool
