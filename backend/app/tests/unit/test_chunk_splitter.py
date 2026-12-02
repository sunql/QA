"""chunk_splitter 单测：切分行为 + 定位符透传（P0 溯源地基）。"""

from __future__ import annotations

from app.services.chunk_splitter import (
    Chunk,
    SplitSource,
    split_by_paragraphs,
    splitIntoVersionedChunks,
)
from app.services.document_parser import TextBlock


def _block(
    text: str,
    *,
    page: int | None = None,
    section: str | None = None,
    para: int = 1,
    is_boilerplate: bool = False,
) -> TextBlock:
    return TextBlock(
        text=text,
        page_number=page,
        section_name=section,
        paragraph_no=para,
        is_boilerplate=is_boilerplate,
    )


class TestSplitBehavior:
    """保持既有切分语义不回归。"""

    def test_empty_blocks_returns_empty_list(self) -> None:
        assert split_by_paragraphs([]) == []

    def test_single_short_block(self) -> None:
        chunks = split_by_paragraphs([_block("这是一个短段落。")])
        assert len(chunks) == 1
        assert chunks[0].text == "这是一个短段落。"
        assert chunks[0].sequence == 0

    def test_multiple_blocks(self) -> None:
        blocks = [_block("第一段。", para=1), _block("第二段。", para=2), _block("第三段。", para=3)]
        chunks = split_by_paragraphs(blocks, chunk_size=5)
        assert len(chunks) == 3
        assert [c.text for c in chunks] == ["第一段。", "第二段。", "第三段。"]

    def test_chunk_size_respected(self) -> None:
        chunks = split_by_paragraphs([_block("A" * 1000)], chunk_size=500)
        assert len(chunks) >= 2
        for c in chunks:
            assert len(c.text) <= 500

    def test_overlap_between_chunks(self) -> None:
        chunks = split_by_paragraphs([_block("第一段内容。" * 100)], chunk_size=200, overlap=50)
        assert len(chunks) >= 2
        assert chunks[0].text[-50:] == chunks[1].text[:50]

    def test_chunk_has_id_and_sequence(self) -> None:
        chunks = split_by_paragraphs([_block("第一段。"), _block("第二段。")], chunk_size=5)
        assert chunks[0].chunk_id == "chunk-0"
        assert chunks[0].sequence == 0
        assert chunks[1].chunk_id == "chunk-1"
        assert chunks[1].sequence == 1


class TestLocators:
    """定位符必须一路带到 Chunk，含超长段落分支。"""

    def test_locator_carried_to_chunk(self) -> None:
        chunks = split_by_paragraphs([_block("正文", page=18, section="质量管理", para=3)])
        assert chunks[0].metadata["page_number"] == 18
        assert chunks[0].metadata["section_name"] == "质量管理"
        assert chunks[0].metadata["paragraph_no"] == 3

    def test_overlong_block_keeps_locator(self) -> None:
        """超长段落走的是另一条构造路径，定位符不能漏。"""
        chunks = split_by_paragraphs([_block("X" * 600, page=7, para=2)], chunk_size=200)
        assert len(chunks) >= 3
        for c in chunks:
            assert c.metadata["page_number"] == 7
            assert c.metadata["paragraph_no"] == 2

    def test_chunk_does_not_span_pages(self) -> None:
        # 跨页必须切开：否则 chunk 正文含第 2 页文字却被标成第 1 页。
        blocks = [_block("甲", page=1, para=1), _block("乙", page=2, para=1)]
        chunks = split_by_paragraphs(blocks, chunk_size=500)
        assert len(chunks) == 2
        assert [c.metadata["page_number"] for c in chunks] == [1, 2]
        assert "乙" not in chunks[0].text

    def test_same_page_blocks_still_merge(self) -> None:
        # 同页内跨块仍合并，取首块定位符（段号近似为起点段）。
        blocks = [_block("甲", page=1, para=1), _block("乙", page=1, para=2)]
        chunks = split_by_paragraphs(blocks, chunk_size=500)
        assert len(chunks) == 1
        assert chunks[0].metadata["page_number"] == 1
        assert chunks[0].metadata["paragraph_no"] == 1

    def test_page_none_blocks_still_merge(self) -> None:
        # DOCX/MD：page_number 为 None，不做页边界切分，维持原累积逻辑。
        blocks = [_block("甲", page=None, para=1), _block("乙", page=None, para=2)]
        chunks = split_by_paragraphs(blocks, chunk_size=500)
        assert len(chunks) == 1

    def test_to_dict_flattens_locators(self) -> None:
        chunks = split_by_paragraphs([_block("内容", page=5, para=9)])
        d = chunks[0].to_dict()
        assert d["chunk_id"] == "chunk-0"
        assert d["page_number"] == 5
        assert d["paragraph_no"] == 9

    def test_locator_none_values_preserved(self) -> None:
        chunks = split_by_paragraphs([_block("纯文本")])
        assert chunks[0].metadata["page_number"] is None
        assert chunks[0].metadata["section_name"] is None


class TestBoilerplateExclusion:
    """B3：页眉/页脚样板块**落库保留**，但切分时排除。"""

    def test_boilerplate_block_is_skipped(self) -> None:
        blocks = [
            _block("XX公司机密", page=1, para=1, is_boilerplate=True),
            _block("正文段落", page=1, para=2),
        ]
        chunks = split_by_paragraphs(blocks, chunk_size=500)

        assert len(chunks) == 1
        assert chunks[0].text == "正文段落"
        assert "XX公司机密" not in chunks[0].text

    def test_only_boilerplate_yields_no_chunks(self) -> None:
        blocks = [
            _block("页眉", page=page, para=1, is_boilerplate=True)
            for page in range(1, 4)
        ]
        assert split_by_paragraphs(blocks, chunk_size=500) == []

    def test_non_boilerplate_blocks_unchanged(self) -> None:
        blocks = [_block("甲", page=1, para=1), _block("乙", page=1, para=2)]
        chunks = split_by_paragraphs(blocks, chunk_size=500)
        assert chunks[0].text == "甲\n乙"


class TestChunkToDict:
    def test_chunk_to_dict_basic(self) -> None:
        chunk = Chunk(chunk_id="chunk-0", text="测试文本", sequence=0)
        d = chunk.to_dict()
        assert d["chunk_id"] == "chunk-0"
        assert d["text"] == "测试文本"
        assert d["sequence"] == 0


def _source(
    block_id: str,
    text: str,
    *,
    page: int | None = None,
    section: str | None = None,
    para: int = 1,
) -> SplitSource:
    return SplitSource(
        block_id=block_id,
        text=text,
        page_number=page,
        section_name=section,
        paragraph_no=para,
    )


class TestVersionedChunks:
    """批 3a：版本化切分——chunk_id 稳定口径 + block_ids 链接。"""

    def test_chunk_id_format_literal(self) -> None:
        """chunk_id 口径逐字：v{versionId}r{runNo}s{seq:04d}，序号从 1 起。"""
        sources = [_source("b1", "第一段。"), _source("b2", "第二段。")]
        chunks = splitIntoVersionedChunks(sources, versionId=7, runNo=2, chunkSize=5)
        assert [c.chunk_id for c in chunks] == ["v7r2s0001", "v7r2s0002"]
        assert [c.sequence for c in chunks] == [1, 2]

    def test_aggregated_blocks_keep_order(self) -> None:
        """同页小段合并成一个 chunk 时，block_ids 聚合多块且保序。"""
        sources = [
            _source("b1", "甲", page=1, para=1),
            _source("b2", "乙", page=1, para=2),
            _source("b3", "丙", page=1, para=3),
        ]
        chunks = splitIntoVersionedChunks(sources, versionId=1, runNo=1)
        assert len(chunks) == 1
        assert chunks[0].block_ids == ("b1", "b2", "b3")
        assert chunks[0].text == "甲\n乙\n丙"
        assert chunks[0].page_number == 1
        assert chunks[0].paragraph_no == 1

    def test_overlong_block_splits_share_block_id(self) -> None:
        """单 block 超长拆多 chunk：各片 block_ids 都指向同一个父块。"""
        sources = [_source("b1", "X" * 600, page=7, para=2)]
        chunks = splitIntoVersionedChunks(sources, versionId=3, runNo=1, chunkSize=200)
        assert len(chunks) >= 3
        assert all(c.block_ids == ("b1",) for c in chunks)
        assert all(c.page_number == 7 and c.paragraph_no == 2 for c in chunks)

    def test_cross_block_chunk_no_leak(self) -> None:
        """跨块 chunk 只含其来源块：后块不会漏进前块。"""
        sources = [
            _source("b1", "第一段。", para=1),
            _source("b2", "第二段。", para=2),
        ]
        chunks = splitIntoVersionedChunks(sources, versionId=1, runNo=1, chunkSize=5)
        assert chunks[0].block_ids == ("b1",)
        assert chunks[1].block_ids == ("b2",)

    def test_page_boundary_inherited_from_v1(self) -> None:
        """切分边界逻辑复用 v1：跨页不合并，block_ids 各归各块。"""
        sources = [
            _source("b1", "甲", page=1),
            _source("b2", "乙", page=2),
        ]
        chunks = splitIntoVersionedChunks(sources, versionId=1, runNo=1)
        assert len(chunks) == 2
        assert [c.block_ids for c in chunks] == [("b1",), ("b2",)]
        assert [c.page_number for c in chunks] == [1, 2]

    def test_empty_sources_returns_empty_list(self) -> None:
        assert splitIntoVersionedChunks([], versionId=1, runNo=1) == []

    def test_to_dict_flattens(self) -> None:
        chunks = splitIntoVersionedChunks([_source("b1", "内容", page=5, para=9)], versionId=2, runNo=1)
        d = chunks[0].to_dict()
        assert d["chunk_id"] == "v2r1s0001"
        assert d["block_ids"] == ["b1"]
        assert d["page_number"] == 5
        assert d["paragraph_no"] == 9

    def test_empty_block_id_sentinel_passthrough(self) -> None:
        """block_id="" 是同步路径哨兵：照常聚合透传，不做拒绝/替换。"""
        sources = [_source("", "甲", para=1), _source("", "乙", para=2)]
        chunks = splitIntoVersionedChunks(sources, versionId=1, runNo=1)
        assert len(chunks) == 1
        assert chunks[0].block_ids == ("", "")
        assert chunks[0].text == "甲\n乙"

    def test_block_ids_tuple_is_immutable(self) -> None:
        """不可变收紧：block_ids 是 tuple，且 to_dict 返回独立 list 拷贝。"""
        chunks = splitIntoVersionedChunks(
            [_source("b1", "甲"), _source("b2", "乙")], versionId=1, runNo=1
        )
        assert isinstance(chunks[0].block_ids, tuple)
        d = chunks[0].to_dict()
        assert d["block_ids"] == ["b1", "b2"]
        d["block_ids"].append("b3")
        assert chunks[0].block_ids == ("b1", "b2")
