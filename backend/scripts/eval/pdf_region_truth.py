"""P0-03 区域路由**真值模型**（V1.3 C01 · T01）。

**为什么要有独立真值模型（V1.3 补齐点）**
批 2 的 ``truth.json``（version=1）只存**逐页文本**一个字符串。它无法回答：

- 该页的**表格单元格**恢复对不对（行列边界、跨行跨列、续表）？
- 该页的**图片批注**在哪个坐标、文本是什么？
- 页内**阅读顺序**（哪块先、哪块后）？

⇒ V1.3 把真值升级为 **v2 结构**：每页 = 文本 + 表格（表头/数据行/跨格）+ 图片
区域（文本 + 归一化坐标框）。

**兼容**：读取端同时支持 v1（纯字符串页真值）与 v2（结构化页真值）⇒ 批 2 的
历史样本集仍可评估。

⚠️ **真值来源分级（诚实声明）**
- ``corpus_kind='synthetic'``：真值是**构造出来的**（构造即真值）⇒ 可用于
  回归与口径自证，**不代表业务准确率**；
- ``corpus_kind='business'``：真值须**人工标注 + 授权脱敏** ⇒ 才能作为业务
  准确率证据。两者在 manifest 里显式分列，报告里分开汇总。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

#: truth.json 的版本号（v1 = 逐页纯文本；v2 = 结构化页真值）。
TRUTH_VERSION = 2


@dataclass(frozen=True)
class TableTruth:
    """单页单张表的真值。

    - ``tableId``：页内表标识（``T1``、``T2``…）⇒ 跨页续表用**同一** id 标记，
      独立表用不同 id（便于「相邻异表不得误拼」的逐表核对）。
    - ``header``：表头列名（v1 的绘制版可能为空 ⇒ 空列表表示无表头）。
    - ``rows``：数据行（**不含**表头行；跨页续表时第二页的重复表头不入此列）。
    - ``spans``：跨行跨列真值：``{"row","col","rowSpan","colSpan"}``（行下标从
      **表体**（不含表头）起算；表头自身的跨列记 ``row=-1``）。
    """

    tableId: str
    header: tuple[str, ...] = ()
    rows: tuple[tuple[str, ...], ...] = ()
    spans: tuple[dict, ...] = ()

    def asDict(self) -> dict:
        return {
            "tableId": self.tableId,
            "header": list(self.header),
            "rows": [list(row) for row in self.rows],
            "spans": [dict(span) for span in self.spans],
        }


@dataclass(frozen=True)
class RegionTruth:
    """单页一个**图片区域**（扫描批注/图章）的真值。

    - ``kind``：``annotation``（扫描批注）/ ``scan``（整页扫描图）。
    - ``text``：区域内的文字（批注为 ASCII，避免依赖中文字体嵌入）。
    - ``bbox``：区域在原页的**归一化**框 ``[x0, y0, x1, y1]``（左上原点，
      与 ``pdf_region_router.RegionBox`` 同口径）。
    """

    kind: str
    text: str
    bbox: tuple[float, float, float, float]

    def asDict(self) -> dict:
        return {
            "kind": self.kind,
            "text": self.text,
            "bbox": [round(value, 6) for value in self.bbox],
        }


@dataclass(frozen=True)
class PageTruth:
    """单页真值（v2）。"""

    pageNo: int
    text: str = ""
    tables: tuple[TableTruth, ...] = ()
    regions: tuple[RegionTruth, ...] = ()
    note: str = ""

    def asDict(self) -> dict:
        return {
            "pageNo": self.pageNo,
            "text": self.text,
            "tables": [table.asDict() for table in self.tables],
            "regions": [region.asDict() for region in self.regions],
            "note": self.note,
        }

    def flatText(self) -> str:
        """页内全部真值文字（阅读顺序：正文 → 表格 → 图片区域）。

        作为 CER 的**分子/分母**来源：正文、表格单元格、图片批注都算
        「这一页应该被读出来的内容」⇒ 漏掉批注或漏掉表格都会掉准确率。
        """

        parts: list[str] = [self.text.strip()] if self.text.strip() else []
        for table in self.tables:
            parts.extend(list(table.header))
            for row in table.rows:
                parts.extend(list(row))
        for region in self.regions:
            if region.text.strip():
                parts.append(region.text.strip())
        return " ".join(part for part in parts if part)


@dataclass
class TruthBundle:
    """一份样本集的真值集合。"""

    version: int = TRUTH_VERSION
    seed: int = 42
    corpusKind: str = "synthetic"
    samples: list[dict] = field(default_factory=list)
    pageTruth: dict[str, list[PageTruth]] = field(default_factory=dict)

    def asDict(self) -> dict:
        return {
            "version": self.version,
            "seed": self.seed,
            "corpusKind": self.corpusKind,
            "samples": list(self.samples),
            "pageTruth": {
                sampleId: [page.asDict() for page in pages]
                for sampleId, pages in sorted(self.pageTruth.items())
            },
        }

    def writeTo(self, path: Path) -> Path:
        """写 truth.json（UTF-8、缩进 2、键排序 ⇒ 字节可 diff）。"""

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.asDict(), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        return target


def pageTruthText(pages: list[object]) -> list[str]:
    """把页真值统一成「逐页纯文本」列表（v1 兼容层）。"""

    texts: list[str] = []
    for page in pages:
        if isinstance(page, str):
            texts.append(page)
        elif isinstance(page, dict):
            texts.append(str(page.get("text") or ""))
        elif isinstance(page, PageTruth):
            texts.append(page.text)
        else:
            texts.append("")
    return texts


def loadTruthPages(truthPath: Path) -> dict[str, list[PageTruth]]:
    """读 truth.json ⇒ ``样本号 → [PageTruth]``（v1 / v2 都能读）。"""

    payload = json.loads(Path(truthPath).read_text(encoding="utf-8"))
    raw = payload.get("pageTruth") or {}
    result: dict[str, list[PageTruth]] = {}
    for sampleId, pages in raw.items():
        parsed: list[PageTruth] = []
        for page in pages:
            if isinstance(page, str):
                parsed.append(PageTruth(pageNo=len(parsed) + 1, text=page))
                continue
            parsed.append(_pageTruthFromDict(page, len(parsed) + 1))
        result[sampleId] = parsed
    return result


def _pageTruthFromDict(payload: dict, pageNo: int) -> PageTruth:
    tables = tuple(
        TableTruth(
            tableId=str(table.get("tableId") or "T1"),
            header=tuple(str(cell) for cell in (table.get("header") or [])),
            rows=tuple(
                tuple(str(cell) for cell in row) for row in (table.get("rows") or [])
            ),
            spans=tuple(dict(span) for span in (table.get("spans") or [])),
        )
        for table in (payload.get("tables") or [])
    )
    regions = tuple(
        RegionTruth(
            kind=str(region.get("kind") or "annotation"),
            text=str(region.get("text") or ""),
            bbox=tuple(float(value) for value in (region.get("bbox") or [0, 0, 0, 0])),
        )
        for region in (payload.get("regions") or [])
    )
    return PageTruth(
        pageNo=int(payload.get("pageNo") or pageNo),
        text=str(payload.get("text") or ""),
        tables=tables,
        regions=regions,
        note=str(payload.get("note") or ""),
    )
