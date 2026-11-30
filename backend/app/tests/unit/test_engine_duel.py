"""对决判定纯函数单测（批 2b-i Task 5）。

覆盖：
- 平局规则三层边界：hit@3 差 >2pp 直接定胜；**恰好 2pp 进 CER**；
  CER 打平进耗时；耗时也打平判平；耗时不可比（Paddle Rosetta）判平。
- CER：相同/替换/插入/删除/空金标；归一化（全角、空白）。
- 表格结构：单元格召回、表头命中、无金标表格 ⇒ None（不是 0 分）。
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from scripts.eval.duel_metrics import (
    CER_TIE_EPS,
    characterErrorRate,
    editDistance,
    normalizeCell,
    normalizeForCer,
    scoreTableStructure,
    verdict,
)

# ---------------------------------------------------------------------------
# CER
# ---------------------------------------------------------------------------


def test_edit_distance_known_values() -> None:
    assert editDistance("abc", "abc") == 0
    assert editDistance("abc", "abd") == 1
    assert editDistance("abc", "ab") == 1
    assert editDistance("abc", "xabc") == 1
    assert editDistance("", "abc") == 3
    assert editDistance("abc", "") == 3


def test_edit_distance_is_symmetric() -> None:
    for left, right in (("kitten", "sitting"), ("冷轧钢板", "冷轧钢"), ("abc", "xyz")):
        assert editDistance(left, right) == editDistance(right, left)


def test_character_error_rate_identical_is_zero() -> None:
    assert characterErrorRate("冷轧钢板 数量 160 吨", "冷轧钢板 数量 160 吨") == 0.0


def test_character_error_rate_ignores_whitespace_and_fullwidth_variants() -> None:
    # 全角「１６０」经 NFKC 归一，排版空白删除 ⇒ CER 0
    assert characterErrorRate("数量（吨） 160", "数量 (吨) １６０") == 0.0


def test_character_error_rate_substitution() -> None:
    # 金标 4 字，替换 1 字 ⇒ 0.25
    assert characterErrorRate("逾期交付", "逾期交什") == 0.25


def test_character_error_rate_empty_gold() -> None:
    assert characterErrorRate("", "") == 0.0
    assert characterErrorRate("", "噪声") == 1.0


def test_normalize_for_cer_collapses_all_whitespace() -> None:
    assert normalizeForCer("A B\tC\nD") == "ABCD"


def test_normalize_cell_handles_none_and_casefold() -> None:
    assert normalizeCell(None) == ""
    assert normalizeCell(" 数量（吨） ") == normalizeCell("数量(吨)")
    assert normalizeCell("QTY") == normalizeCell("qty")


# ---------------------------------------------------------------------------
# 表格结构还原
# ---------------------------------------------------------------------------


def test_table_structure_perfect_match() -> None:
    gold = [
        [
            ["批次", "品名", "数量（吨）", "交付日期"],
            ["1", "冷轧钢板", "80", "2025-04-02"],
            ["2", "冷轧钢板", "40", "2025-05-02"],
        ]
    ]
    engine = [
        {
            "header": ["批次", "品名", "数量 (吨)", "交付日期"],
            "rows": [
                ["1", "冷轧钢板", "80", "2025-04-02"],
                ["2", "冷轧钢板", "40", "2025-05-02"],
            ],
        }
    ]
    result = scoreTableStructure(gold, engine)
    assert result["cellRecall"] == 1.0
    assert result["headerHitRate"] == 1.0
    assert result["score"] == 1.0


def test_table_structure_missing_table_scores_zero() -> None:
    gold = [[["批次", "品名"], ["1", "冷轧钢板"]]]
    result = scoreTableStructure(gold, [])
    assert result["cellRecall"] == 0.0
    assert result["headerHitRate"] == 0.0
    assert result["score"] == 0.0


def test_table_structure_partial_header_and_cells() -> None:
    gold = [[["批次", "品名", "数量（吨）", "交付日期"], ["1", "冷轧钢板", "80", "2025-04-02"]]]
    engine = [{"header": ["批次", "品名"], "rows": [["1", "冷轧钢板"]]}]
    result = scoreTableStructure(gold, engine)
    # 金标 8 格命中 4 格 ⇒ 0.5；表头 4 中 2 ⇒ 0.5；score 0.5
    assert result["cellRecall"] == 0.5
    assert result["headerHitRate"] == 0.5
    assert result["score"] == 0.5


def test_table_structure_without_gold_tables_is_none_not_zero() -> None:
    result = scoreTableStructure([], [{"header": ["a"], "rows": [["b"]]}])
    assert result["cellRecall"] is None
    assert result["headerHitRate"] is None
    assert result["score"] is None
    assert result["engineCells"] == 2


# ---------------------------------------------------------------------------
# 平局规则（边界写死）
# ---------------------------------------------------------------------------


def _m(hitAt3: float, cer: float, msPerPage: float = 100.0, comparable: bool = True) -> dict:
    return {"hitAt3": hitAt3, "cer": cer, "msPerPage": msPerPage, "timingComparable": comparable}


def test_hit_at3_gap_over_2pp_decides_directly() -> None:
    result = verdict(_m(0.90, 0.10), _m(0.87, 0.01), engineA="docling", engineB="paddle")
    assert result["decidedBy"] == "hitAt3"
    assert result["winner"] == "docling"


def test_hit_at3_gap_exactly_2pp_goes_to_cer() -> None:
    # brief 验收边界：0.02 差「刚好打平」进 CER；即便 CER 对 B 有利也按 CER 判
    result = verdict(_m(0.90, 0.10), _m(0.88, 0.05), engineA="docling", engineB="paddle")
    assert result["decidedBy"] == "cer"
    assert result["winner"] == "paddle"


def test_hit_at3_gap_below_2pp_goes_to_cer() -> None:
    result = verdict(_m(0.901, 0.05), _m(0.899, 0.08), engineA="docling", engineB="paddle")
    assert result["decidedBy"] == "cer"
    assert result["winner"] == "docling"


def test_cer_tie_goes_to_timing() -> None:
    result = verdict(_m(0.90, 0.05, msPerPage=90), _m(0.90, 0.05, msPerPage=240), engineA="docling", engineB="paddle")
    assert result["decidedBy"] == "timing"
    assert result["winner"] == "docling"


def test_cer_within_epsilon_is_tie_then_timing() -> None:
    a = _m(0.90, 0.050, msPerPage=90)
    b = _m(0.90, 0.050 + CER_TIE_EPS / 2, msPerPage=240)
    result = verdict(a, b, engineA="docling", engineB="paddle")
    assert result["decidedBy"] == "timing"
    assert result["winner"] == "docling"


def test_all_dimensions_tie_is_draw() -> None:
    result = verdict(_m(0.90, 0.05, 100), _m(0.90, 0.05, 100), engineA="docling", engineB="paddle")
    assert result["winner"] == "tie"
    assert result["decidedBy"] == "all_tie"


def test_non_comparable_timing_never_decides_against_paddle() -> None:
    # Paddle 在 Rosetta 下耗时不可比：hit@3 / CER 打平 ⇒ 判平，不能用耗时定胜负
    result = verdict(
        _m(0.90, 0.05, msPerPage=90, comparable=True),
        _m(0.90, 0.05, msPerPage=30000, comparable=False),
        engineA="docling",
        engineB="paddle",
    )
    assert result["winner"] == "tie"
    assert result["decidedBy"] == "timing_non_comparable"
    assert "不可比" in result["reason"]


def test_missing_cer_is_treated_as_worst() -> None:
    result = verdict(
        {"hitAt3": 0.90, "cer": None, "msPerPage": 100},
        {"hitAt3": 0.90, "cer": 0.05, "msPerPage": 100},
        engineA="docling",
        engineB="paddle",
    )
    assert result["winner"] == "paddle"
    assert result["decidedBy"] == "cer"


@pytest.mark.parametrize("hitA,hitB", [(0.93, 0.90), (0.91, 0.90), (0.90, 0.93)])
def test_verdict_never_returns_unknown_decider(hitA: float, hitB: float) -> None:
    result = verdict(_m(hitA, 0.05), _m(hitB, 0.05), engineA="docling", engineB="paddle")
    assert result["decidedBy"] in {"hitAt3", "cer", "timing", "all_tie", "timing_non_comparable"}
    assert result["winner"] in {"docling", "paddle", "tie"}


def test_decide_single_engine_does_not_require_opponent() -> None:
    """`--engine docling` 单跑模式也能出结论（不强行要求两个引擎）。"""

    from scripts.eval.duel_metrics import decideDuel

    result = decideDuel(
        {
            "docling": {
                "metrics": {"hitAt3": 0.95},
                "cer": 0.03,
                "msPerPage": 1200.0,
                "timingComparable": True,
            }
        },
        {"hitAt3": 0.933},
    )
    assert result["winner"] == "single"
    assert result["recommendation"]["parseEngineName"] == "docling"


def test_decide_both_below_a5_floor_recommends_neither() -> None:
    """两引擎都低于 A5 基线门槛 ⇒ 结论「都不用」（路由开关不指向新引擎）。"""

    from scripts.eval.duel_metrics import decideDuel

    result = decideDuel(
        {
            "docling": {
                "metrics": {"hitAt3": 0.80},
                "cer": 0.03,
                "msPerPage": 1200.0,
                "timingComparable": True,
            },
            "paddle": {
                "metrics": {"hitAt3": 0.82},
                "cer": 0.02,
                "msPerPage": 30000.0,
                "timingComparable": False,
            },
        },
        {"hitAt3": 0.933},
    )
    assert result["bothBelowA5Floor"] is True
    assert result["recommendation"]["parseEngineName"] is None
    assert "都不用" in result["recommendation"]["reason"]


# ---------------------------------------------------------------------------
# F2：重跑守卫（失败页不得计入裁决）
# ---------------------------------------------------------------------------


def test_failed_page_refuses_duel_verdict() -> None:
    from scripts.eval.duel_types import DuelError
    from scripts.eval.run_engine_duel import _assertNoFailedPages

    with pytest.raises(DuelError, match="failed"):
        _assertNoFailedPages(
            [{"page": 1, "sourceMethod": "engine_ocr"}, {"page": 2, "sourceMethod": "failed"}],
            engine="paddle",
            filename="raster_x.pdf",
        )
    # 无 failed 页时正常放行
    _assertNoFailedPages(
        [{"page": 1, "sourceMethod": "engine_ocr"}], engine="paddle", filename="raster_x.pdf"
    )


# ---------------------------------------------------------------------------
# F3：A5 恢复放 finally（引擎失败也恢复）
# ---------------------------------------------------------------------------


def test_a5_restored_even_when_engine_run_raises() -> None:
    from scripts.eval.run_engine_duel import _runEnginesAndRestoreA5

    calls: list[str] = []

    async def runEngines() -> dict:
        calls.append("engine")
        raise RuntimeError("engine boom")

    async def restoreA5() -> dict:
        calls.append("restore")
        return {"seeded": 40}

    with pytest.raises(RuntimeError, match="engine boom"):
        asyncio.run(
            _runEnginesAndRestoreA5(
                restoreA5=True,
                runEngines=runEngines,
                restoreA5Corpus=restoreA5,
            )
        )
    assert calls == ["engine", "restore"]


def test_a5_restore_skipped_when_disabled() -> None:
    from scripts.eval.run_engine_duel import _runEnginesAndRestoreA5

    calls: list[str] = []

    async def runEngines() -> dict:
        return {"docling": {}}

    async def restoreA5() -> dict:  # pragma: no cover —— 不应被调用
        calls.append("restore")
        return {}

    results, restored, error = asyncio.run(
        _runEnginesAndRestoreA5(
            restoreA5=False,
            runEngines=runEngines,
            restoreA5Corpus=restoreA5,
        )
    )
    assert results == {"docling": {}}
    assert restored is None and error is None
    assert calls == []


# ---------------------------------------------------------------------------
# F1：全页失败要给可行动提示（不是「可能为扫描件」这种死胡同）
# ---------------------------------------------------------------------------


def test_all_pages_failed_reports_timeout_budget_hint(tmp_path: Path, monkeypatch) -> None:
    """零块的栅格 PDF ⇒ 路由先抛 DocumentParserError（拿不到 perPage）。

    对决脚本必须把它翻译成**可行动**的错误：点明 sidecar 单页预算不足
    （仿真宿主需 PARSE_PAGE_TIMEOUT_S=180），同时保留「真扫描件」这一可能。
    """

    from app.services import document_parser_routing
    from app.services.document_parser import DocumentParserError
    from scripts.eval.run_engine_duel import DuelError, _parseOne

    async def fakeParsePdfRouted(content, mime_type, filename, *, settings=None):
        raise DocumentParserError(
            "PDF 解析完成但未提取到任何文本，可能为扫描件或图片型 PDF"
        )

    monkeypatch.setattr(document_parser_routing, "parsePdfRouted", fakeParsePdfRouted)

    pdf = tmp_path / "raster_001.pdf"
    pdf.write_bytes(b"%PDF-1.7 fake raster payload")

    with pytest.raises(DuelError) as excinfo:
        asyncio.run(
            _parseOne(
                pdfPath=pdf,
                filename="raster_001.pdf",
                engine="paddle",
                url="http://127.0.0.1:8100",
                dpi=150,
            )
        )

    message = str(excinfo.value)
    assert "所有页面解析失败" in message
    assert "PARSE_PAGE_TIMEOUT_S=180" in message
    assert "扫描件" in message
    assert isinstance(excinfo.value.__cause__, DocumentParserError)

