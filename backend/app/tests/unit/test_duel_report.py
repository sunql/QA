"""对决报告/归档层单测（批 2b-i 收尾）。

覆盖 ``scripts/eval/duel_report.py`` 的纯装配与落盘行为：

- ``docQualityPayload``：归档行的键名与 CER 口径（金标为空 ⇒ CER 为 None）；
- ``aggregateQuality``：**诊断样本不进分母**、表格分 = (cellRecall + headerHitRate)/2；
- ``buildArchivePayload`` / ``writeDuelArchive``：归档载荷形状与落盘文件名；
- ``printTable``：五维判定表 + 裁决/路由结论行。
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.eval.duel_report import (
    DocQuality,
    aggregateQuality,
    buildArchivePayload,
    docQualityPayload,
    printTable,
    writeDuelArchive,
)


def _quality(
    *,
    documentId: str = "DOC-EVAL-RAS-001",
    diagnostic: bool = False,
    goldChars: int = 100,
    editDistance: int = 10,
    ocrPages: int = 2,
    failedPages: int = 0,
) -> DocQuality:
    return DocQuality(
        documentId=documentId,
        filename="raster_001.pdf",
        sourceDocumentId="DOC-EVAL-001",
        pageCount=2,
        ocrPages=ocrPages,
        failedPages=failedPages,
        goldChars=goldChars,
        editDistance=editDistance,
        perPageMs=2000,
        wallMs=2500,
        table={
            "goldCells": 8,
            "matchedCells": 6,
            "cellRecall": 0.75,
            "goldHeaderCells": 4,
            "headerHits": 2,
            "headerHitRate": 0.5,
            "score": 0.625,
        },
        diagnostic=diagnostic,
        variant=None,
    )


# ---------------------------------------------------------------------------
# 归档行
# ---------------------------------------------------------------------------


def test_doc_quality_payload_keeps_archive_keys() -> None:
    payload = docQualityPayload(_quality())
    assert payload["documentId"] == "DOC-EVAL-RAS-001"
    assert payload["pages"] == 2
    assert payload["cer"] == 0.1
    assert payload["failedPages"] == 0
    assert payload["diagnostic"] is False


def test_doc_quality_payload_cer_is_none_without_gold_chars() -> None:
    payload = docQualityPayload(_quality(goldChars=0, editDistance=0))
    assert payload["cer"] is None


# ---------------------------------------------------------------------------
# 跨篇聚合
# ---------------------------------------------------------------------------


def test_aggregate_quality_excludes_diagnostics_from_denominator() -> None:
    """诊断样本（噪声/200DPI 探针）不污染清洁语料的分母。"""

    aggregate = aggregateQuality(
        (
            _quality(goldChars=100, editDistance=10),
            _quality(documentId="DOC-EVAL-RAS-DIAG", diagnostic=True, goldChars=900, editDistance=900),
        )
    )
    assert aggregate["goldChars"] == 100
    assert aggregate["editDistance"] == 10
    assert aggregate["cer"] == 0.1


def test_aggregate_quality_table_score_is_mean_of_two_rates() -> None:
    aggregate = aggregateQuality((_quality(),))
    # 单元格召回 6/8、表头命中 2/4 ⇒ score = (0.75 + 0.5) / 2
    assert aggregate["table"]["cellRecall"] == 0.75
    assert aggregate["table"]["headerHitRate"] == 0.5
    assert aggregate["table"]["score"] == 0.625


def test_aggregate_quality_ms_per_page_uses_ocr_pages() -> None:
    aggregate = aggregateQuality((_quality(ocrPages=2),))
    assert aggregate["msPerPage"] == 1000.0
    assert aggregate["failedPages"] == 0


# ---------------------------------------------------------------------------
# 归档载荷与落盘
# ---------------------------------------------------------------------------


def test_build_archive_payload_has_expected_shape() -> None:
    payload = buildArchivePayload(
        durationMs=1234,
        sidecarUrl="http://127.0.0.1:8100",
        rasterDpi=150,
        thresholds={"hitAt3": 0.933},
        engineResults={"docling": {}},
        verdict={"winner": "tie"},
        a5Restored={"seeded": 40},
        a5RestoreError=None,
    )
    assert payload["durationMs"] == 1234
    assert payload["rasterDpi"] == 150
    assert payload["thresholds"] == {"hitAt3": 0.933}
    assert payload["verdict"] == {"winner": "tie"}
    assert payload["a5Restored"] == {"seeded": 40}
    assert payload["a5RestoreError"] is None
    assert payload["runAt"]


def test_write_duel_archive_writes_json_file(tmp_path: Path) -> None:
    target = writeDuelArchive(resultsDir=tmp_path, payload={"verdict": {"winner": "tie"}})
    assert target.exists()
    assert target.name.startswith("duel-")
    assert target.suffix == ".json"
    assert json.loads(target.read_text(encoding="utf-8"))["verdict"] == {"winner": "tie"}


# ---------------------------------------------------------------------------
# 终端表格
# ---------------------------------------------------------------------------


def _printablePayload() -> dict:
    return {
        "engineResults": {
            "docling": {
                "metrics": {
                    "hitAt3": 0.9,
                    "hitAt5": 0.95,
                    "mrr": 0.88,
                    "pageHitRate": None,
                    "negativeRejectRate": 1.0,
                },
                "cer": 0.05,
                "table": {"score": 0.625, "cellRecall": 0.75, "headerHitRate": 0.5},
                "msPerPage": 1200.0,
                "failedPages": 0,
                "timingComparable": True,
                "memory": "1GiB",
            }
        },
        "verdict": {
            "winner": "docling",
            "decidedBy": "hitAt3",
            "reason": "hit@3 领先",
            "recommendation": {"parseEngineName": "docling", "reason": "对决胜者 docling"},
        },
        "a5Restored": {"seeded": 40},
        "a5RestoreError": None,
    }


def test_print_table_renders_dimensions_and_verdict(capsys) -> None:
    printTable(_printablePayload())
    out = capsys.readouterr().out
    assert "hit@3" in out
    assert "docling" in out
    assert "verdict: winner=docling" in out
    assert "PARSE_ENGINE_NAME='docling'" in out
    assert "A5 corpus restored" in out


def test_print_table_marks_missing_value_as_dash(capsys) -> None:
    printTable(_printablePayload())
    out = capsys.readouterr().out
    assert "—" in out
