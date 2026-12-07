"""逐页路由的**页数信息**回归网（批 5b T2 修复轮）。

守住两件事：

1. ``RoutedParseResult.totalPageCount`` = **物理总页数**（不是被截断后的考虑页数）
   —— coverage 不得用「块内最大页码」冒充物理页数；
2. ``RoutedParseResult.pageLimitTruncated`` 在**超页数上限**时为 True，且在
   路由 / 整档降级两条返回路径上都带着。

全库此前**无一条**断言这两个字段的用例 ⇒ 截断语义随时会被静默改掉。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.services.document_parser_routing import parsePdfRouted
from app.tests._pdf_support import makePdf


def _settings(*, engineUrl: str, maxPages: int) -> SimpleNamespace:
    """路由用的最小 settings（同 ``scripts.eval.duel_incumbent.legacySettings`` 形）。"""
    return SimpleNamespace(
        parseEngineUrl=engineUrl,
        parseMaxPages=maxPages,
        parseEngineName="docling",
        parseDpi=150,
        parsePageTimeoutS=20,
        parseDocTimeoutS=600,
    )


@pytest.mark.asyncio
async def test_page_limit_truncation_reports_physical_page_count() -> None:
    """超页数上限 ⇒ pageLimitTruncated=True，totalPageCount 是**物理**页数。

    5 页 PDF + 上限 2 页 ⇒ 只处理前 2 页，但 ``totalPageCount`` 必须是 5
    （coverage 的分母取物理页数 ⇒ 覆盖率如实反映「只解析了 2/5 页」）。
    """
    content = makePdf([f"第{page}页" for page in range(1, 6)])

    routed = await parsePdfRouted(
        content,
        "application/pdf",
        "five.pdf",
        settings=_settings(engineUrl="http://parse-engine:8100", maxPages=2),
    )

    assert routed.pageLimitTruncated is True
    assert routed.totalPageCount == 5, "物理总页数，不是被截断后的考虑页数"
    assert [entry["page"] for entry in routed.perPage] == [1, 2], "只处理上限内的页"
    assert any("page limit 2 exceeded" in w for w in routed.warnings)


@pytest.mark.asyncio
async def test_no_truncation_reports_full_page_count() -> None:
    """未超上限 ⇒ pageLimitTruncated=False，totalPageCount = 全部页数。"""
    content = makePdf([f"第{page}页" for page in range(1, 4)])

    routed = await parsePdfRouted(
        content,
        "application/pdf",
        "three.pdf",
        settings=_settings(engineUrl="http://parse-engine:8100", maxPages=10),
    )

    assert routed.pageLimitTruncated is False
    assert routed.totalPageCount == 3
    assert [entry["page"] for entry in routed.perPage] == [1, 2, 3]


@pytest.mark.asyncio
async def test_truncation_survives_tesseract_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """整档降级路径同样带页数信息（否则降级文档的 coverage 会谎称未截断）。"""
    from app.services import document_parser, parse_engine_client
    from app.services.document_parser import TextBlock
    from app.services.parse_engine_client import EngineUnavailableError

    # 第 2 页无文字层 ⇒ 需要 sidecar ⇒ 制造不可达以走整档降级分支
    content = makePdf(["第一页", None, "第三页", "第四页", "第五页"])

    async def unreachable(*args: Any, **kwargs: Any) -> Any:
        raise EngineUnavailableError("connection refused")

    async def fakeLegacyParse(
        pdfBytes: bytes, mimeType: str, filename: str
    ) -> list[TextBlock]:
        return [
            TextBlock(text=f"第{pageNo}页", page_number=pageNo, section_name=None, paragraph_no=1)
            for pageNo in (1, 2)
        ]

    monkeypatch.setattr(parse_engine_client, "parsePages", unreachable)
    monkeypatch.setattr(document_parser, "parse_document", fakeLegacyParse)

    routed = await parsePdfRouted(
        content,
        "application/pdf",
        "five.pdf",
        settings=_settings(engineUrl="http://parse-engine:8100", maxPages=2),
    )

    assert routed.fallbackUsed is True
    assert routed.pageLimitTruncated is True
    assert routed.totalPageCount == 5


@pytest.mark.asyncio
async def test_legacy_path_without_engine_url_leaves_page_count_unknown() -> None:
    """URL 空（现状路径）⇒ 无从得知物理页数 ⇒ totalPageCount=None。

    现状路径整档返回块、不产逐页证据 ⇒ **不猜**页数（默认 None，
    ``pageLimitTruncated`` 同理为 False）。
    """
    content = makePdf([f"第{page}页" for page in range(1, 4)])

    routed = await parsePdfRouted(
        content,
        "application/pdf",
        "three.pdf",
        settings=_settings(engineUrl="", maxPages=2),
    )

    assert routed.totalPageCount is None
    assert routed.pageLimitTruncated is False
