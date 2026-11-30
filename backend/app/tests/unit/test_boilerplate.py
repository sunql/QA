"""B3 页眉/页脚打标（批 2b-i Task 4）：纯启发式边界。

规则（设计稿 §B3）：跨页重复率 **>60%** 且位于页首/尾 **10%** 区域的短文本行
（**<80 字符**）⇒ ``is_boilerplate=True``。**不删除**，切分时排除。

启发式只依赖块的页码 / 页内顺序 / 引擎 bbox；这里钉住：
- 跨页重复率边界（恰好 60% ⇒ False，73 字/80 字 ⇒ 长度边界）；
- 「页首/尾区域」的页内顺序近似（每页首块 = 页首、末块 = 页尾，单块页不判）；
- 引擎块有 bbox 时按归一化 y 坐标判区域；
- 页中间的重复文本**不得**误标；
- 不同页脚「第 N 页」这类**数字变体**视为同一模板。
"""

from __future__ import annotations

from app.services.document_boilerplate import markBoilerplate
from app.services.document_parser import TextBlock

_PAGE_MARGIN_HEADER = "XX公司机密 第{n}页"


def _block(
    text: str,
    *,
    page: int | None,
    para: int = 1,
    bbox: tuple[float, ...] | None = None,
) -> TextBlock:
    return TextBlock(
        text=text,
        page_number=page,
        section_name=None,
        paragraph_no=para,
        bbox=bbox,
    )


def _pagePair(header: str, body: str, *, page: int) -> list[TextBlock]:
    """每页两块：页首 header + 页尾 body（页内顺序代表页首/尾区域）。"""
    return [_block(header, page=page, para=1), _block(body, page=page, para=2)]


def _marked(blocks: list[TextBlock]) -> list[bool]:
    return [b.is_boilerplate for b in blocks]


class TestRepetitionBoundary:
    def test_repeated_header_across_all_pages_is_boilerplate(self) -> None:
        blocks: list[TextBlock] = []
        for page in range(1, 6):
            blocks.extend(
                _pagePair(_PAGE_MARGIN_HEADER.format(n=page), f"正文{page}", page=page)
            )

        marked = markBoilerplate(blocks)

        assert _marked(marked) == [True, False, True, False, True, False, True, False, True, False]

    def test_exactly_60_percent_is_not_boilerplate(self) -> None:
        """规则是「>60%」—— 6/10 恰好 60%，不得打标。"""
        blocks: list[TextBlock] = []
        for page in range(1, 11):
            header = "XX公司机密" if page <= 6 else f"第{page}页独有开头"
            blocks.extend(_pagePair(header, f"正文{page}", page=page))

        marked = markBoilerplate(blocks)

        # 6/10 = 60% ⇒ 不标；前 6 页的页首块全为 False
        assert [b.is_boilerplate for b in marked if b.page_number <= 6][::2] == [
            False
        ] * 6

    def test_above_60_percent_is_boilerplate(self) -> None:
        """7/10 = 70% > 60% ⇒ 打标。"""
        blocks: list[TextBlock] = []
        for page in range(1, 11):
            header = "XX公司机密" if page <= 7 else f"第{page}页独有开头"
            blocks.extend(_pagePair(header, f"正文{page}", page=page))

        marked = markBoilerplate(blocks)

        topBlocks = [b for b in marked if b.paragraph_no == 1]
        assert [b.is_boilerplate for b in topBlocks[:7]] == [True] * 7
        assert [b.is_boilerplate for b in topBlocks[7:]] == [False] * 3

    def test_50_percent_repetition_is_not_boilerplate(self) -> None:
        blocks: list[TextBlock] = []
        for page in range(1, 9):
            header = "XX公司机密" if page <= 4 else f"第{page}页独有开头"
            blocks.extend(_pagePair(header, f"正文{page}", page=page))

        marked = markBoilerplate(blocks)
        assert all(b.is_boilerplate is False for b in marked)


class TestMarginRegion:
    def test_repeated_text_in_page_middle_is_not_boilerplate(self) -> None:
        """页中间重复文本不属页首/尾 10% 区域 ⇒ 不得误标。"""
        blocks: list[TextBlock] = []
        for page in range(1, 5):
            blocks.extend(
                [
                    _block(f"页首{page}", page=page, para=1),
                    _block("重复的中间文本", page=page, para=2),
                    _block(f"页尾{page}", page=page, para=3),
                ]
            )

        marked = markBoilerplate(blocks)

        assert [b.is_boilerplate for b in marked if b.text == "重复的中间文本"] == [
            False
        ] * 4

    def test_single_block_page_is_not_a_margin(self) -> None:
        """单块页无法区分页首/页尾，整页唯一文本不得被打成样板。"""
        blocks = [_block("唯一内容", page=page) for page in range(1, 5)]
        marked = markBoilerplate(blocks)
        assert all(b.is_boilerplate is False for b in marked)

    def test_engine_blocks_use_bbox_y_region(self) -> None:
        """引擎块带 bbox 时按归一化 y 判页首/尾，不依赖页内顺序。"""
        blocks: list[TextBlock] = []
        for page in range(1, 5):
            blocks.append(
                _block(
                    "扫描件页眉",
                    page=page,
                    bbox=(0.1, 0.02, 0.9, 0.08),  # 页首 10% 区域内
                )
            )
            blocks.append(
                _block(
                    "扫描件正文",
                    page=page,
                    bbox=(0.1, 0.4, 0.9, 0.6),  # 页中
                )
            )

        marked = markBoilerplate(blocks)

        assert [b.is_boilerplate for b in marked[::2]] == [True] * 4
        assert [b.is_boilerplate for b in marked[1::2]] == [False] * 4


class TestTextShapeBoundary:
    def test_text_at_80_chars_is_not_boilerplate(self) -> None:
        """规则是「<80 字符」—— 恰好 80 字符不得打标。"""
        blocks: list[TextBlock] = []
        for page in range(1, 5):
            blocks.extend(_pagePair("A" * 80, f"正文{page}", page=page))

        marked = markBoilerplate(blocks)
        assert all(b.is_boilerplate is False for b in marked)

    def test_text_at_79_chars_is_boilerplate(self) -> None:
        blocks: list[TextBlock] = []
        for page in range(1, 5):
            blocks.extend(_pagePair("A" * 79, f"正文{page}", page=page))

        marked = markBoilerplate(blocks)
        assert [b.is_boilerplate for b in marked[::2]] == [True] * 4

    def test_page_number_variants_count_as_same_template(self) -> None:
        """「第 1 页」「第 2 页」数字变体应视为同一页眉模板。"""
        blocks: list[TextBlock] = []
        for page in range(1, 6):
            blocks.extend(
                _pagePair(
                    _PAGE_MARGIN_HEADER.format(n=page), f"正文{page}", page=page
                )
            )

        marked = markBoilerplate(blocks)

        assert [b.is_boilerplate for b in marked[::2]] == [True] * 5


class TestPreservesContent:
    def test_returns_new_blocks_without_deleting_any(self) -> None:
        blocks: list[TextBlock] = []
        for page in range(1, 5):
            blocks.extend(_pagePair("XX公司机密", f"正文{page}", page=page))

        marked = markBoilerplate(blocks)

        assert len(marked) == len(blocks), "打标不删除任何块"
        assert all(new.text == old.text for new, old in zip(marked, blocks, strict=True))
