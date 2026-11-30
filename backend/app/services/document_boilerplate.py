"""B3 页眉/页脚打标（批 2b-i Task 4）：纯启发式，**不删除**只标记。

规则（设计稿 §B3）：

- 跨页重复率 **> 60%**；
- 位于页首/页尾 **10%** 区域；
- 短文本行 **< 80 字符**。

满足三条 ⇒ ``is_boilerplate=True``。块仍原样落库（UI 对照抽屉灰显），
只在切分时排除（见 ``chunk_splitter.split_by_paragraphs``）。

**区域判定（无版面信息时的近似）**：文字层块没有 bbox，只有页内段号。
本启发式把**每页首块**视为页首区域、**每页末块**视为页尾区域；单块页无法
区分首尾 ⇒ 不判。引擎块若带 ``bbox``（归一化 ``[x0,y0,x1,y1]``，左上原点），
则按 y 坐标直接判：``y0 <= 0.1`` 为页首、``y1 >= 0.9`` 为页尾。

**重复率判定**：按页去重计数（同一页出现两次不抬高分母）。比较用整数
乘法 ``pages * 5 > totalPages * 3``，恰好 60% **不**打标（规则是 ``>``）。

**页码变体归一**：页眉常写「第 N 页 / 共 M 页」——匹配时只把「第 N 页」
这类**页码**片段替换为 ``#``，使 ``第 1 页``/``第 2 页`` 视为同一模板；
正文普通编号（``第 1 条``、``正文 2``）不掩码，避免页尾正文被误标。
"""

from __future__ import annotations

import re
from dataclasses import replace

from app.services.document_parser import TextBlock

#: 短文本行上限（规则「<80 字符」；恰好 80 不打标）。
MAX_BOILERPLATE_CHARS = 80
#: 页首/页尾区域比例（10%）。
MARGIN_REGION_RATIO = 0.1
#: 跨页重复率阈值 3/5 = 60%（严格大于才打标）。
_REPETITION_NUMERATOR = 3
_REPETITION_DENOMINATOR = 5
#: 只掩码「页码」形态的数字，不碰正文里的普通编号（如「第 1 条」「正文 2」）。
#: 否则页尾带编号的正文会被误当跨页模板。
_PAGE_NUMBER_RE = re.compile(
    r"(共\s*\d+\s*[页頁])|(第\s*\d+\s*[页頁])|(page\s*\d+)", re.IGNORECASE
)
_BBOX_LENGTH = 4


def _collapsedText(text: str) -> str:
    """折叠空白后的文本（长度判定用原始折叠文本，不受数字归一影响）。"""

    return " ".join(text.split())


def _matchKey(text: str) -> str:
    """归一化用于重复匹配：折叠空白、忽略大小写、页码变体视为同模板。"""

    return _PAGE_NUMBER_RE.sub("#", _collapsedText(text).casefold())


def _inMarginRegion(block: TextBlock, position: int, pageBlockCount: int) -> bool:
    """块是否位于页首/页尾 10% 区域。

    有 bbox ⇒ 按 y 坐标；否则按页内顺序（首块/末块）。单块页无法区分 ⇒ False。
    """

    bbox = block.bbox
    if bbox is not None and len(bbox) >= _BBOX_LENGTH:
        y0 = float(bbox[1])
        y1 = float(bbox[3])
        return y0 <= MARGIN_REGION_RATIO or y1 >= 1.0 - MARGIN_REGION_RATIO
    return position == 0 or position == pageBlockCount - 1


def _marginCandidateIndexes(blocks: list[TextBlock]) -> set[int]:
    """收集「页首/尾区域 + 短文本」的候选块下标。"""

    indexesByPage: dict[int, list[int]] = {}
    for index, block in enumerate(blocks):
        if block.page_number is None:
            continue
        indexesByPage.setdefault(block.page_number, []).append(index)

    candidates: set[int] = set()
    for indexes in indexesByPage.values():
        if len(indexes) < 2:
            continue
        for position, index in enumerate(indexes):
            block = blocks[index]
            if len(_collapsedText(block.text)) >= MAX_BOILERPLATE_CHARS:
                continue
            if _inMarginRegion(block, position, len(indexes)):
                candidates.add(index)
    return candidates


def markBoilerplate(blocks: list[TextBlock]) -> list[TextBlock]:
    """返回**新列表**：跨页重复率 >60% 的页边短文本块置 ``is_boilerplate=True``。

    输入块不被修改（``TextBlock`` frozen），未命中块原样返回（同一引用）。
    ``page_number=None`` 的格式（DOCX/MD）与单页文档不判定（无法建立跨页重复）。
    """

    pages = {block.page_number for block in blocks if block.page_number is not None}
    totalPages = len(pages)
    if totalPages < 2:
        return list(blocks)

    candidates = _marginCandidateIndexes(blocks)
    if not candidates:
        return list(blocks)

    pagesByTemplate: dict[str, set[int]] = {}
    keysByIndex: dict[int, str] = {}
    for index in candidates:
        block = blocks[index]
        key = _matchKey(block.text)
        keysByIndex[index] = key
        pagesByTemplate.setdefault(key, set()).add(block.page_number)  # type: ignore[arg-type]

    boilerplateTemplates = {
        template
        for template, templatePages in pagesByTemplate.items()
        if len(templatePages) * _REPETITION_DENOMINATOR
        > totalPages * _REPETITION_NUMERATOR
    }

    marked: list[TextBlock] = []
    for index, block in enumerate(blocks):
        if (
            index in candidates
            and keysByIndex[index] in boilerplateTemplates
        ):
            marked.append(replace(block, is_boilerplate=True))
        else:
            marked.append(block)
    return marked
