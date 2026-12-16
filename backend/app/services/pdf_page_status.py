"""PDF 页状态与重试（P0-03.T06 / C01 · V1.3 C01.04）。

**现状缺口**
批 2 的逐页路由只给三种 ``sourceMethod``（``text_layer`` / ``engine_ocr`` /
``tesseract_fallback`` / ``failed``），其中 ``failed`` 把**空白页**、**损坏页**、
**超时页**混在一起 ⇒ 上层无法区分「这页本来就没内容」与「这页没解析出来」。
本模块给出**四态**页状态并提供重试/发布判据。

**四态**

| 状态 | 含义 | 判据 |
|---|---|---|
| ``complete`` | 该页内容完整 | 有文字/图片内容，且该页的**区域 OCR 全部成功** |
| ``partial`` | 该页拿到一部分 | 有内容，但**有区域 OCR 失败**（缺字区域没补上） |
| ``blank`` | 该页本来就空 | 量测显示**无原生文字且无图片**（真正的空白页） |
| ``failed`` | 该页没解析出来 | 有内容线索（图片/原生文字）但**既无文字也无图片对象** |

**重试（任务书 C01.04「单页失败按版本和区域重试」）**
重试粒度是 **(页号, 区域框)**：只对失败区域再送一次引擎，**已成功的块不重复**
（重试结果按 T04 联合判据去重后再并入）。
「版本」维度由调用方（B01 / Worker）持有 —— 本模块只处理**页 + 区域**这一层，
版本键在归档里登记为接线点。

**发布判据**
``isPublishable`` ⇒ **存在 ``failed`` 页 ⇒ 不可发布**（未通过候选不得发布）。
``partial`` 页可发布但必须**显式登记**（缺字区域没补上 ⇒ 证据链有已知缺口）。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 页状态四态。
PAGE_STATUS_COMPLETE = "complete"
PAGE_STATUS_PARTIAL = "partial"
PAGE_STATUS_BLANK = "blank"
PAGE_STATUS_FAILED = "failed"

#: 全部页状态（顺序固定 ⇒ 报告里可稳定排序）。
PAGE_STATUSES = (
    PAGE_STATUS_COMPLETE,
    PAGE_STATUS_PARTIAL,
    PAGE_STATUS_BLANK,
    PAGE_STATUS_FAILED,
)

#: 路由层的来源方法（与 ``document_parse_source_methods`` 同名字面量）。
_SOURCE_TEXT_LAYER = "text_layer"
_SOURCE_ENGINE_OCR = "engine_ocr"
_SOURCE_TESSERACT = "tesseract_fallback"
_SOURCE_FAILED = "failed"


@dataclass(frozen=True)
class PageStatusEntry:
    """单页的状态。"""

    pageNo: int
    status: str
    chars: int = 0
    sourceMethod: str = ""
    reason: str = ""

    def asDict(self) -> dict:
        return {
            "page": self.pageNo,
            "status": self.status,
            "chars": self.chars,
            "sourceMethod": self.sourceMethod,
            "reason": self.reason,
        }


def classifyPages(
    *,
    perPage: list[dict],
    blankPages: set[int] | None = None,
    failedRegionPages: set[int] | None = None,
    expectedPageCount: int | None = None,
) -> list[PageStatusEntry]:
    """逐页状态。

    Args:
        perPage: 路由产出的逐页来源证据（``page`` / ``sourceMethod`` / ``chars``）。
        blankPages: 量测确认的**空白页**页号集合（无原生文字且无图片）。
        failedRegionPages: **有区域 OCR 失败**的页号集合 ⇒ 这些页是 ``partial``。
        expectedPageCount: 物理总页数；给了就把**缺证据的页**补成 ``failed``
            （否则「静默丢页」会被漏掉 —— 任务书禁止静默跳过）。
    """

    blankPages = blankPages or set()
    failedRegionPages = failedRegionPages or set()
    entries: list[PageStatusEntry] = []
    seen: set[int] = set()
    for entry in perPage:
        pageNo = int(entry.get("page") or 0)
        if pageNo <= 0:
            continue
        seen.add(pageNo)
        sourceMethod = str(entry.get("sourceMethod") or "")
        chars = int(entry.get("chars") or 0)
        entries.append(
            PageStatusEntry(
                pageNo=pageNo,
                status=_statusFor(
                    pageNo=pageNo,
                    sourceMethod=sourceMethod,
                    chars=chars,
                    blankPages=blankPages,
                    failedRegionPages=failedRegionPages,
                ),
                chars=chars,
                sourceMethod=sourceMethod,
            )
        )
    if expectedPageCount:
        for pageNo in range(1, expectedPageCount + 1):
            if pageNo in seen:
                continue
            entries.append(
                PageStatusEntry(
                    pageNo=pageNo,
                    status=PAGE_STATUS_FAILED,
                    reason="page evidence missing",
                )
            )
    entries.sort(key=lambda item: item.pageNo)
    return entries


def _statusFor(
    *,
    pageNo: int,
    sourceMethod: str,
    chars: int,
    blankPages: set[int],
    failedRegionPages: set[int],
) -> str:
    """单页状态判据。"""

    if sourceMethod == _SOURCE_FAILED or (chars <= 0 and sourceMethod == ""):
        # 既没有文字也没有来源证据 ⇒ 失败（**除非**量测确认是空白页）。
        if pageNo in blankPages:
            return PAGE_STATUS_BLANK
        return PAGE_STATUS_FAILED
    # ⚠️ 「空白页」= 量测显示无原生文字且无图片 ⇒ 只有**没有拿到任何内容**
    # 时才算 blank；若引擎 OCR 给这页返了文字（chars > 0）⇒ 它不是空白页，
    # 按内容判 complete/partial（V1.3 C01 修：blank 曾覆盖有 OCR 结果的页）。
    if pageNo in blankPages and chars <= 0:
        return PAGE_STATUS_BLANK
    if pageNo in failedRegionPages:
        return PAGE_STATUS_PARTIAL
    return PAGE_STATUS_COMPLETE


def selectRetryPages(statuses: list[PageStatusEntry]) -> list[int]:
    """需要重试的页号（``failed`` / ``partial`` ⇒ 按页+区域重试）。"""

    return [
        entry.pageNo
        for entry in statuses
        if entry.status in (PAGE_STATUS_FAILED, PAGE_STATUS_PARTIAL)
    ]


def isPublishable(statuses: list[PageStatusEntry]) -> bool:
    """发布判据：**存在失败页 ⇒ 不可发布**（未通过候选不得发布）。

    ``partial`` 页不阻断发布，但必须被登记（缺字区域没补上）。
    """

    return not any(entry.status == PAGE_STATUS_FAILED for entry in statuses)


def summarize(statuses: list[PageStatusEntry]) -> dict[str, int]:
    """各状态页数汇总（报告口径）。"""

    summary = {status: 0 for status in PAGE_STATUSES}
    for entry in statuses:
        summary[entry.status] = summary.get(entry.status, 0) + 1
    return summary
