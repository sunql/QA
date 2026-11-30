"""现役基线臂（incumbent）：legacy pytesseract 路径（终审 F5）。

**为什么需要这一臂**：spec 的「都不用」规则写的是「两引擎均低于**现有基线**」。
原先实现拿 ``thresholds["hitAt3"] = 0.933`` 当那个「现有基线」—— 但 0.933 是
**A5 原文字层语料**的基线（0.9821 × 0.95 边际阈值），而对决跑的是**栅格语料**
（更难，按构造）。跨语料比大小不成立 ⇒ 原裁决口径无效。

本臂把**现状路径**（``PARSE_ENGINE_URL`` 空 ⇒ ``parse_document`` ⇒ 整档
pytesseract OCR）在**同一份栅格语料**上跑一遍，于是「两引擎 vs 现役基线」变成
**同语料、同 golden、同入库链路**的可比比较。

**与两个候选臂的差异只有一处**：解析器。其余（语料、golden、B3/B2 打标、
入库、检索评测、归档形状）完全一致 ⇒ 差异只能归因于解析器。

``legacy_pytesseract`` 的逐页证据是**事后合成的**：现状路径按整档返回块、
不产逐页 sourceMethod（它没有 sidecar 的逐页预算层）。本模块按「该页有文字
⇒ ``tesseract_fallback``；无文字 ⇒ ``failed``」补出逐页行，让 CER / 页数 /
失败页 与两个候选臂同一口径可聚合。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from types import SimpleNamespace

from scripts.eval.duel_types import DuelError, ParsedDoc

logger = logging.getLogger(__name__)

#: 现状路径的逐页来源标签 —— 与路由四态同词表（text_layer / engine_ocr /
#: failed / tesseract_fallback）。现状路径对栅格文档走的就是 pytesseract。
SOURCE_METHOD_TESSERACT = "tesseract_fallback"


def legacySettings(dpi: int) -> SimpleNamespace:
    """构造**路由开关关闭**时的 settings（与候选臂同形，只差 URL 为空）。

    空 URL ⇒ ``parsePdfRouted`` 委托现状 ``parse_document``，正是生产上
    ``PARSE_ENGINE_URL`` 为空时走的路径（不是「模拟」出来的另一条路径）。
    """

    return SimpleNamespace(
        parseEngineUrl="",
        parseEngineName="legacy_pytesseract",
        parseMaxPages=400,
        parsePageTimeoutS=30.0,
        parseDocTimeoutS=1200.0,
        parseDpi=dpi,
    )


def pageCount(pdfBytes: bytes) -> int:
    import io

    import pypdf

    return len(pypdf.PdfReader(io.BytesIO(pdfBytes)).pages)


def synthesizePerPage(blocks: list, pageCount: int) -> list[dict]:
    """从现状路径的块**合成**逐页证据行。

    现状路径（``parse_document``）按整档返回块，不产逐页 sourceMethod。
    这里按页聚合：有文字 ⇒ ``tesseract_fallback``；无文字 ⇒ ``failed``
    （该页确实没 OCR 出内容，是真实质量信号，不静默抹平）。

    ``ms`` 恒为 0：现状路径是整档 OCR，没有逐页计时可给（逐页耗时用
    ``wallMsPerPage`` 这个墙钟口径，见 ``duel_report.aggregateQuality``）。
    """

    charsByPage: dict[int, int] = {}
    for block in blocks:
        blockPage = getattr(block, "page_number", None)
        if blockPage is None:
            continue
        charsByPage[int(blockPage)] = charsByPage.get(int(blockPage), 0) + len(
            str(getattr(block, "text", "") or "")
        )
    return [
        {
            "page": pageNo,
            "sourceMethod": (
                SOURCE_METHOD_TESSERACT if charsByPage.get(pageNo, 0) > 0 else "failed"
            ),
            "chars": charsByPage.get(pageNo, 0),
            "ms": 0,
        }
        for pageNo in range(1, pageCount + 1)
    ]


async def parseLegacyDocument(
    *, pdfPath: Path, filename: str, dpi: int
) -> ParsedDoc:
    """用**现状路径**解析一篇文档（无 sidecar ⇒ 整档 pytesseract）。

    Raises:
        DuelError: 现状路径解析不出任何文本（最常见：宿主缺 tesseract/chi_sim）
    """

    from app.services.document_parser import DocumentParserError, parsePdfRouted

    content = pdfPath.read_bytes()
    started = time.monotonic()
    try:
        routed = await parsePdfRouted(
            content,
            "application/pdf",
            filename,
            settings=legacySettings(dpi),
        )
    except DocumentParserError as exc:
        raise DuelError(
            f"现状路径解析 {filename} 失败：{exc}。"
            "栅格文档无文字层 ⇒ 现状路径只能靠 pytesseract；"
            "宿主缺 tesseract/chi_sim（或 pdftoppm）时会走到这里"
        ) from exc
    wallMs = int((time.monotonic() - started) * 1000)
    blocks = list(routed.blocks)
    if not blocks:
        raise DuelError(
            f"现状路径解析 {filename} 未产出任何块（栅格文档需 tesseract/chi_sim）"
        )
    return ParsedDoc(
        blocks=blocks,
        perPage=synthesizePerPage(blocks, pageCount(content)),
        wallMs=wallMs,
    )
