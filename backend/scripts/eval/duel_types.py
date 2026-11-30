"""引擎对决的共享类型与常量（批 2b-i Task 5 收尾 + 终审 F5 增补）。

拆出独立模块的原因与 ``corpus_types`` 同源：``run_engine_duel``（编排）、
``duel_metrics``（纯判定）、``duel_report``（装配/归档）三方都要用同一批
类型，独立成模块可避免互相 import 形成环。

**终审 F5 增补**：``INCUMBENT_ENGINE_LABEL`` 是「现役基线臂」的归档标签 ——
第三臂用**现状 legacy 路径**（``PARSE_ENGINE_URL`` 空 ⇒ 整档 pytesseract）
在同一份栅格语料上跑，与两个候选引擎**同语料**对比。这样 spec 的
「两引擎均低于现有基线 ⇒ 都不用」才在**同一口径**下可判定
（原先拿跨语料的 A5 门槛 0.933 当「现有基线」，比的是不同语料，非法）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

#: 现役基线臂（incumbent）的归档标签 —— 与两个候选引擎同表同形状。
INCUMBENT_ENGINE_LABEL = "legacy_pytesseract"

#: 计入「OCR 页」的逐页 sourceMethod 集合。
#: 候选臂 = ``engine_ocr``（sidecar 逐页）；现状臂 = ``tesseract_fallback``
#: （整档 pytesseract，逐页证据是事后按页聚合合成的）。
OCR_PAGE_SOURCE_METHODS = ("engine_ocr", "tesseract_fallback")


class DuelError(RuntimeError):
    """对决前置条件或运行时错误（CLI 退出 3）。"""


@dataclass(frozen=True)
class ParsedDoc:
    """一次「把一篇文档解析成块 + 逐页证据」的统一产物。

    三个臂（docling / paddle / incumbent）都产出这个形状 ⇒ 入库、质检、
    归档三层不需要知道差异只在解析器。

    - ``blocks``：统一 ``TextBlock`` 列表
    - ``perPage``：逐页来源证据（``page`` 一律是原 PDF 1-based 页号）
    - ``wallMs``：整档墙钟耗时（毫秒）
    """

    blocks: list
    perPage: list[dict]
    wallMs: int


#: 一臂的解析器签名：``(pdfPath, filename) -> ParsedDoc``。
ParseFn = Callable[[Path, str], Awaitable[ParsedDoc]]


@dataclass(frozen=True)
class DuelArm:
    """对决的一个臂（一个「引擎 + 其解析路径」的组合）。

    - ``label``：归档/表头里的引擎标签（候选臂 = docling/paddle；
      现役臂 = ``legacy_pytesseract``）
    - ``parseFn``：解析函数（唯一差异点：解析器）
    - ``timingComparable``：耗时是否可参与平局裁决（Paddle 在 amd64 仿真
      宿主上测得的数字不可比；现状臂不在候选集内，同样不可比）
    """

    label: str
    parseFn: ParseFn
    timingComparable: bool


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
