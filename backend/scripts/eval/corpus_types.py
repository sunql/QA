"""语料生成器的共享返回类型（build_corpus / raster_corpus 共用）。

拆出独立模块避免 ``build_corpus`` ↔ ``raster_corpus`` 循环导入。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CorpusBuild:
    """一次语料生成的产物清单与 golden 字典。"""

    files: list[Path]
    golden: dict
