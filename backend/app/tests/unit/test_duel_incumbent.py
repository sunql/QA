"""现役基线臂（incumbent）单测（终审 F5）。

覆盖三件事：

1. **臂构造**：``_buildArms`` 把候选臂（docling/paddle）与现役臂
   （``legacy_pytesseract``）分开；现役臂 ``timingComparable=False``；
   只跑现役臂时**不**要求 sidecar 在场。
2. **逐页证据合成**：现状路径不产逐页 sourceMethod，本模块按页聚合补出
   ``tesseract_fallback`` / ``failed``。
3. **裁决口径**：带现役臂时，「都不用」按**同语料现役基线**判定；
   不带现役臂时退回 A5 门槛口径（并标明是弱口径）。
"""

from __future__ import annotations

import pytest

from scripts.eval.duel_incumbent import (
    SOURCE_METHOD_TESSERACT,
    legacySettings,
    synthesizePerPage,
)
from scripts.eval.duel_metrics import decideDuel
from scripts.eval.duel_types import INCUMBENT_ENGINE_LABEL
from scripts.eval.run_engine_duel import CANDIDATE_ENGINES, _buildArms

# ---------------------------------------------------------------------------
# 臂构造
# ---------------------------------------------------------------------------


def test_build_arms_separates_candidates_from_incumbent() -> None:
    arms = _buildArms(
        engines=(*CANDIDATE_ENGINES, INCUMBENT_ENGINE_LABEL),
        sidecarUrl="http://parse-engine:8100",
        dpi=150,
        paddleTimingComparable=False,
    )
    labels = [arm.label for arm in arms]
    assert labels == ["docling", "paddle", INCUMBENT_ENGINE_LABEL]
    # 现役臂只作基线，不参与平局裁决 ⇒ 耗时不可比
    incumbent = arms[-1]
    assert incumbent.timingComparable is False
    # Paddle 在 amd64 仿真宿主上耗时不可比（默认关）
    assert arms[1].timingComparable is False
    assert arms[0].timingComparable is True


def test_build_arms_incumbent_only_does_not_need_sidecar() -> None:
    """只跑现役臂时，臂列表里没有候选臂 ⇒ 不等 sidecar。"""

    arms = _buildArms(
        engines=(INCUMBENT_ENGINE_LABEL,),
        sidecarUrl="http://parse-engine:8100",
        dpi=150,
        paddleTimingComparable=False,
    )
    assert [arm.label for arm in arms] == [INCUMBENT_ENGINE_LABEL]
    assert all(arm.label not in CANDIDATE_ENGINES for arm in arms)


def test_legacy_settings_turn_off_engine_routing() -> None:
    """现役臂的 settings 必须把 URL 置空 ⇒ 路由委托现状 parse_document。"""

    settings = legacySettings(150)
    assert settings.parseEngineUrl == ""
    assert settings.parseDpi == 150


# ---------------------------------------------------------------------------
# 逐页证据合成
# ---------------------------------------------------------------------------


class _FakeBlock:
    def __init__(self, text: str, page_number: int | None) -> None:
        self.text = text
        self.page_number = page_number


def test_synthesize_per_page_marks_text_pages_as_tesseract() -> None:
    blocks = [
        _FakeBlock("第一页文字", 1),
        _FakeBlock("第一页更多", 1),
        _FakeBlock("第三页文字", 3),
    ]
    perPage = synthesizePerPage(blocks, 3)

    assert [entry["page"] for entry in perPage] == [1, 2, 3]
    assert perPage[0]["sourceMethod"] == SOURCE_METHOD_TESSERACT
    assert perPage[0]["chars"] == len("第一页文字") + len("第一页更多")
    # 第 2 页没 OCR 出内容 ⇒ 真实质量信号，标 failed（不静默抹平）
    assert perPage[1]["sourceMethod"] == "failed"
    assert perPage[1]["chars"] == 0
    assert perPage[2]["sourceMethod"] == SOURCE_METHOD_TESSERACT


def test_synthesize_per_page_ignores_blocks_without_page() -> None:
    perPage = synthesizePerPage([_FakeBlock("无页码", None)], 1)
    assert perPage[0]["sourceMethod"] == "failed"
    assert perPage[0]["chars"] == 0


# ---------------------------------------------------------------------------
# 裁决口径（同语料现役基线 vs A5 门槛）
# ---------------------------------------------------------------------------


def _arm(hitAt3: float, cer: float = 0.03) -> dict:
    return {
        "metrics": {"hitAt3": hitAt3},
        "cer": cer,
        "msPerPage": 100.0,
        "timingComparable": True,
    }


def test_decide_uses_incumbent_as_same_corpus_baseline() -> None:
    """带现役臂时：「都不用」按同语料现役基线判定。

    旧口径拿 A5 门槛 0.933（A5 **原文字层**语料的边际阈值）当「现有基线」，
    与栅格语料不可比；现役臂让两者同语料。
    """

    result = decideDuel(
        {
            "docling": _arm(0.95),
            "paddle": _arm(0.95),
            INCUMBENT_ENGINE_LABEL: _arm(0.96),
        },
        {"hitAt3": 0.933},
    )
    # 两引擎都低于同语料现役基线 0.96 ⇒ 都不用
    assert result["baselineBasis"] == "incumbent_same_corpus"
    assert result["bothBelowBaseline"] is True
    assert result["recommendation"]["parseEngineName"] is None
    assert "都不用" in result["recommendation"]["reason"]
    assert INCUMBENT_ENGINE_LABEL in result["recommendation"]["reason"]


def test_decide_with_incumbent_not_below_baseline_keeps_winner() -> None:
    """两引擎都高于现役基线 ⇒ 照旧按平局规则选胜者。"""

    result = decideDuel(
        {
            "docling": _arm(0.95, cer=0.05),
            "paddle": _arm(0.95, cer=0.02),
            INCUMBENT_ENGINE_LABEL: _arm(0.90),
        },
        {"hitAt3": 0.933},
    )
    assert result["bothBelowBaseline"] is False
    assert result["recommendation"]["parseEngineName"] == "paddle"
    assert result["baselineBasis"] == "incumbent_same_corpus"


def test_decide_without_incumbent_falls_back_to_a5_floor() -> None:
    """不带现役臂 ⇒ 退回 A5 门槛口径，并标明是弱口径（跨语料）。"""

    result = decideDuel(
        {"docling": _arm(0.80), "paddle": _arm(0.82)},
        {"hitAt3": 0.933},
    )
    assert result["baselineBasis"] == "a5_floor"
    assert result["bothBelowBaseline"] is True
    assert result["recommendation"]["parseEngineName"] is None
    assert "都不用" in result["recommendation"]["reason"]
    assert result["incumbentEngine"] is None


def test_decide_incumbent_is_not_treated_as_a_candidate() -> None:
    """现役臂不参与平局裁决（它不是候选，只是基线）。"""

    result = decideDuel(
        {
            "docling": _arm(0.95),
            "paddle": _arm(0.95),
            INCUMBENT_ENGINE_LABEL: _arm(0.40),
        },
        {"hitAt3": 0.933},
    )
    # 胜者只能落在候选臂里
    assert result["winner"] in ("docling", "paddle", "tie")
    assert result["recommendation"]["parseEngineName"] in ("docling", "paddle", None)
    assert result["incumbentHitAt3"] == 0.40


def test_decide_single_candidate_with_incumbent() -> None:
    """单候选 + 现役臂 ⇒ 与现役基线比，低于它就不路由。"""

    below = decideDuel(
        {"docling": _arm(0.50), INCUMBENT_ENGINE_LABEL: _arm(0.90)},
        {"hitAt3": 0.933},
    )
    assert below["recommendation"]["parseEngineName"] is None

    above = decideDuel(
        {"docling": _arm(0.95), INCUMBENT_ENGINE_LABEL: _arm(0.90)},
        {"hitAt3": 0.933},
    )
    assert above["recommendation"]["parseEngineName"] == "docling"


def test_decide_rejects_three_candidates() -> None:
    """三个**候选**（不含现役臂）⇒ 明确报错（裁决只支持 1 或 2 个候选）。"""

    with pytest.raises(Exception, match="候选引擎结果"):
        decideDuel(
            {"docling": _arm(0.9), "paddle": _arm(0.9), "mineru": _arm(0.9)},
            {"hitAt3": 0.933},
        )


# ---------------------------------------------------------------------------
# 现役臂走的是**生产同一条路**（不是另造的模拟路径）
# ---------------------------------------------------------------------------


def test_incumbent_parse_routes_through_production_path(monkeypatch, tmp_path) -> None:
    """现役臂必须走**生产**入口 ``parsePdfRouted``，且 URL 为空（路由关闭）。

    断言两件事：
    1. 调用的是生产入口 ``app.services.document_parser.parsePdfRouted``（不是
       另造一条模拟路径）；
    2. 传给它的 settings 里 ``parseEngineUrl`` 为空 ⇒ 路由**关闭**，
       即生产上 ``PARSE_ENGINE_URL`` 为空时的同一条路。
    """

    import asyncio

    from app.services import document_parser
    from scripts.eval.duel_incumbent import parseLegacyDocument

    captured: dict[str, object] = {}

    class _FakeBlock:
        def __init__(self, text: str, page_number: int | None) -> None:
            self.text = text
            self.page_number = page_number

    class _FakeRouted:
        blocks = [_FakeBlock("现状路径 OCR 出的文字", 1)]
        perPage = []
        engineUsed = None
        fallbackUsed = False

    async def fakeParsePdfRouted(content, mime_type, filename, *, settings=None):
        captured["settings"] = settings
        captured["mimeType"] = mime_type
        captured["filename"] = filename
        return _FakeRouted()

    monkeypatch.setattr(document_parser, "parsePdfRouted", fakeParsePdfRouted)

    # 真实单页 PDF（parseLegacyDocument 会用 pypdf 取页数）
    import io

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    writer.write(buffer)
    pdfPath = tmp_path / "raster_x.pdf"
    pdfPath.write_bytes(buffer.getvalue())

    parsed = asyncio.run(
        parseLegacyDocument(pdfPath=pdfPath, filename="raster_x.pdf", dpi=150)
    )

    # 1. 走的是生产入口
    assert "settings" in captured
    assert captured["mimeType"] == "application/pdf"
    # 2. URL 为空 ⇒ 路由关闭（生产上 PARSE_ENGINE_URL 为空的同一条路）
    assert captured["settings"].parseEngineUrl == ""
    # 逐页证据按页合成
    assert parsed.perPage == [
        {"page": 1, "sourceMethod": SOURCE_METHOD_TESSERACT, "chars": 13, "ms": 0}
    ]


def test_incumbent_settings_disable_engine_routing() -> None:
    """现役臂的 settings：URL 空 ⇒ 路由关闭（= 生产 PARSE_ENGINE_URL 空）。"""

    from scripts.eval.duel_incumbent import legacySettings

    settings = legacySettings(150)
    assert settings.parseEngineUrl == ""
    # 其余预算键与候选臂同形（避免两臂在别处产生差异）
    assert settings.parseMaxPages == 400
    assert settings.parseDpi == 150
