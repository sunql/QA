"""文档分块器：把 TextBlock 列表切成 Chunk，并携带定位符。

P0 溯源地基：``Chunk.metadata`` 原本已存在但从未被填充，是现成的扩展点。
本实现把 TextBlock 的页码/章节/段号写进 metadata，供下游写入 Milvus 并
最终支撑证据链的出处展示。

批 3a 版本化切分：``splitIntoVersionedChunks`` 在 v1 切分边界逻辑（共享
``_accumulateSegments``）之上产出稳定 ``chunk_id``（绑 version_id + run_no，
换解析版本不再串号）并携带 ``block_ids``（chunk 正文来源的 DB 块 id 列表，
保序）——补上切分产物与落库 document_block 之间的证据链断链。
"""

from __future__ import annotations

import hashlib
import inspect
from dataclasses import dataclass

from app.services.document_parser import TextBlock

#: 切分形状标记：与切分实现源码一起进指纹，形状变化 ⇒ 指纹变化。
_PARSER_CONFIG_MARKER = "text-blocks-v1"


def parseConfigHash() -> str:
    """解析/切分配置指纹：``split_by_paragraphs`` 源码 + 形状标记的 SHA-256。

    用 ``inspect.getsource`` 而不是常量拼接：切分实现或其默认参数（500/50）
    改动时指纹随之变化 ⇒ 沉在 DB 的 run 行能据此判断「这批产物是哪套切分
    配置出的」。批 2a 恒为 ``text-blocks`` 形状。
    """
    source = inspect.getsource(split_by_paragraphs) + _PARSER_CONFIG_MARKER
    return hashlib.sha256(source.encode()).hexdigest()[:64]


class Chunk:
    """单个文本块。

    ``metadata`` 承载定位符（``page_number`` / ``section_name`` /
    ``paragraph_no``），``to_dict()`` 会把它摊平到顶层。
    """

    def __init__(
        self,
        chunk_id: str,
        text: str,
        sequence: int,
        metadata: dict | None = None,
    ) -> None:
        self.chunk_id = chunk_id
        self.text = text
        self.sequence = sequence
        self.metadata = metadata or {}

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "text": self.text,
            "sequence": self.sequence,
            **self.metadata,
        }


@dataclass(frozen=True)
class _Segment:
    """共享切分边界循环的一次 flush 产物。

    ``items`` 是来源对象（TextBlock 或 SplitSource），``texts`` 与之逐位
    对齐：累积路径就是各块的原文；超长拆分路径每片单发一个 segment，
    ``items`` 恒为父块、``texts`` 恒为该子片 —— 父块归属因此不丢。
    """

    items: tuple[object, ...]
    texts: tuple[str, ...]


def _accumulateSegments(
    blocks: list,
    chunk_size: int = 500,
    overlap: int = 50,
) -> list[_Segment]:
    """段落聚合 + 超长拆分的**唯一**边界实现（v1 与版本化路径共用）。

    边界规则（与批 2a 起语义一致）：

    - 页眉/页脚样板块（``is_boilerplate``）不进切分；
    - chunk **不跨页**：累积中遇到页码不同的块先 flush；``page_number``
      为 None 的格式（DOCX/MD）不做页边界切分；
    - 单块超过 ``chunk_size``：按固定长度切（带 ``overlap``），每片独立
      成段并保留父块归属。

    Args:
        blocks: 带 ``text/page_number/section_name/paragraph_no`` 的条目
        chunk_size: 每段的最大字符数
        overlap: 相邻段之间的重叠字符数

    Returns:
        _Segment 列表（产出顺序即 chunk 顺序）
    """
    segments: list[_Segment] = []
    accumulated: list[object] = []
    accumulatedTexts: list[str] = []
    accumulatedLen = 0

    def flush() -> None:
        nonlocal accumulated, accumulatedTexts, accumulatedLen
        if accumulated:
            segments.append(_Segment(
                items=tuple(accumulated), texts=tuple(accumulatedTexts)
            ))
            accumulated = []
            accumulatedTexts = []
            accumulatedLen = 0

    for block in blocks:
        # B3：页眉/页脚样板块落库保留（审计/对照可见），但**不进向量检索**。
        if getattr(block, "is_boilerplate", False):
            continue
        blockLen = len(block.text)
        # 页边界：累积中遇到页码不同的块，先 flush 再另起，保证 chunk 不跨页。
        # page_number 为 None 的格式（DOCX/MD）不做页边界切分。
        if (
            accumulated
            and block.page_number is not None
            and accumulated[0].page_number is not None
            and block.page_number != accumulated[0].page_number
        ):
            flush()
        # 单块超过 chunk_size：先 flush 累积，再按固定长度切（带 overlap）
        if blockLen > chunk_size:
            flush()
            for start in range(0, blockLen, chunk_size - overlap):
                sub = block.text[start : start + chunk_size]
                segments.append(_Segment(items=(block,), texts=(sub,)))
        elif accumulatedLen + blockLen + (1 if accumulated else 0) <= chunk_size:
            if accumulated:
                accumulatedLen += 1  # newline
            accumulated.append(block)
            accumulatedTexts.append(block.text)
            accumulatedLen += blockLen
        else:
            # 剩余空间不够放本块，flush 后另起
            flush()
            accumulated = [block]
            accumulatedTexts = [block.text]
            accumulatedLen = blockLen

    flush()
    return segments


def split_by_paragraphs(
    blocks: list[TextBlock],
    chunk_size: int = 500,
    overlap: int = 50,
) -> list[Chunk]:
    """按段落切分文本块，块过长则再按固定长度切。

    **chunk 不跨页**：累积块时遇到页码不同的块，先 flush 再另起，保证任一
    chunk 的 ``page_number`` 对其全部正文都成立（P3 的 evidence 直接吃这个值，
    跨页 chunk 被标成起点页等于证据链指错页）。同一页内跨块的 chunk 其定位符
    仍取**第一个块**（段号取起点段，属可接受近似）。``page_number`` 为 ``None``
    的格式（DOCX/MD）不做页边界切分，维持原累积逻辑。

    Args:
        blocks: 带定位信息的文本块（来自 parse_document）
        chunk_size: 每个 chunk 的最大字符数
        overlap: 相邻 chunk 之间的重叠字符数

    Returns:
        Chunk 列表（sequence 从 0 开始）
    """
    segments = _accumulateSegments(blocks, chunk_size=chunk_size, overlap=overlap)
    return [
        _make_chunk(list(seg.items), seq, texts=seg.texts)
        for seq, seg in enumerate(segments)
    ]


def _make_chunk(blocks: list, seq: int, texts: tuple[str, ...] | None = None) -> Chunk:
    """唯一的 Chunk 构造点：所有路径都必须经过它，定位符才不会漏。"""
    body = texts if texts is not None else tuple(b.text for b in blocks)
    text = "\n".join(body)
    first = blocks[0]
    return Chunk(
        chunk_id=f"chunk-{seq}",
        text=text,
        sequence=seq,
        metadata={
            "page_number": first.page_number,
            "section_name": first.section_name,
            "paragraph_no": first.paragraph_no,
        },
    )


@dataclass(frozen=True)
class SplitSource:
    """版本化切分的输入：DB ``document_block`` 行的切分视图。

    由 worker 从落库块映射而来（带稳定 ``block_id``）；不含 ``is_boilerplate``
    —— 样板块在 worker 侧过滤后才映射（切分循环对缺省属性按非样板处理）。
    """

    block_id: str
    text: str
    page_number: int | None
    section_name: str | None
    paragraph_no: int | None


@dataclass(frozen=True)
class VersionedChunk:
    """版本化切分产物：稳定 ``chunk_id`` + 证据链 ``block_ids``。

    ``block_ids`` 为 ``tuple``（不可变收紧；``to_dict()`` 转回 list 供下游
    JSON 序列化）。
    """

    chunk_id: str
    text: str
    sequence: int
    block_ids: tuple[str, ...]
    page_number: int | None
    section_name: str | None
    paragraph_no: int | None

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "text": self.text,
            "sequence": self.sequence,
            "block_ids": list(self.block_ids),
            "page_number": self.page_number,
            "section_name": self.section_name,
            "paragraph_no": self.paragraph_no,
        }


def splitIntoVersionedChunks(
    sources: list[SplitSource],
    *,
    versionId: int,
    runNo: int,
    chunkSize: int = 500,
    overlap: int = 50,
) -> list[VersionedChunk]:
    """版本化切分：chunk_id 绑 ``{version_id, run_no}``，序号从 1 起。

    切分边界逻辑复用 v1 的 ``_accumulateSegments``（段落聚合/超长拆分/
    页边界语义完全一致）；区别仅在产物形态：

    - ``chunk_id`` = ``v{versionId}r{runNo}s{seq:04d}`` —— 同一版本同一
      run 内唯一，换解析版本后序号不复用，历史引用不串号；
    - ``block_ids`` 携带该 chunk 正文来源的 DB 块 id（保序），跨块聚合
      多块、单块超长拆多片时各片共享父块 id。``block_id=""`` 表示来源
      无 DB 块：**照常聚合透传**，不拒绝、不替换——证据链由上层在接线时
      补齐。⚠️ 该哨兵形态**仅存量兼容，不再新产**：批 3b Task 8 起同步
      上传 / 手动向量化也落 ``document_block`` 真身 ⇒ ``block_ids`` 非空。
      ⚠️ 全空聚合（``["", ""]`` → ``","``）的归一回 ``""`` 由上层编排做
      （``document_index_service._normalizedBlockIds``）——本层保持纯透传；
      3b 判内联哨兵以 ``parse_run_id == 0`` 优先，勿只依赖 ``block_ids``；
    - ``sequence`` 从 1 起（v1 从 0 起，历史口径不动）。
    """
    segments = _accumulateSegments(sources, chunk_size=chunkSize, overlap=overlap)
    chunks: list[VersionedChunk] = []
    for seq, seg in enumerate(segments, start=1):
        first = seg.items[0]
        chunks.append(VersionedChunk(
            chunk_id=f"v{versionId}r{runNo}s{seq:04d}",
            text="\n".join(seg.texts),
            sequence=seq,
            block_ids=tuple(item.block_id for item in seg.items),
            page_number=first.page_number,
            section_name=first.section_name,
            paragraph_no=first.paragraph_no,
        ))
    return chunks
