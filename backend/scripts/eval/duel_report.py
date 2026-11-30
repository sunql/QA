"""对决结果的装配与归档（批 2b-i Task 5）。

与 ``run_engine_duel`` 的模块边界：

- ``run_engine_duel``：**跑**引擎、抓逐篇质量证据、做裁决（``_decide``）；
- 本模块：把证据**装配成**归档 JSON 并渲染终端表格——``DocQuality`` 行模型、
  跨篇聚合指标、归档载荷、落盘与打印。

拆分有两个理由：①「跑引擎」与「出报表」是两种关注点，高内聚低耦合；
② ``run_engine_duel`` 曾超出仓库 800 行硬上限（``Harness/rules/工程结构.md``）。

本模块只依赖标准库，且**不** import ``run_engine_duel``（避免循环依赖）：
``DocQuality`` 定义在这里，由 ``run_engine_duel`` 反向 import。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class DocQuality:
    """单篇文档的引擎质量证据（归档行模型）。"""

    documentId: str
    filename: str
    sourceDocumentId: str
    pageCount: int
    ocrPages: int
    failedPages: int
    goldChars: int
    editDistance: int
    perPageMs: int
    wallMs: int
    table: dict
    diagnostic: bool
    variant: str | None


def docQualityPayload(quality: DocQuality) -> dict:
    """单篇质量证据 → 归档行（键名即归档 JSON 契约，勿随意改名）。"""

    return {
        "documentId": quality.documentId,
        "filename": quality.filename,
        "sourceDocumentId": quality.sourceDocumentId,
        "pages": quality.pageCount,
        "ocrPages": quality.ocrPages,
        "failedPages": quality.failedPages,
        "goldChars": quality.goldChars,
        "editDistance": quality.editDistance,
        "cer": round(quality.editDistance / quality.goldChars, 6) if quality.goldChars else None,
        "perPageMs": quality.perPageMs,
        "wallMs": quality.wallMs,
        "table": quality.table,
        "diagnostic": quality.diagnostic,
        "variant": quality.variant,
    }


def aggregateQuality(qualities: tuple[DocQuality, ...]) -> dict:
    """跨篇聚合（只统计清洁语料，诊断样本不污染分母）。"""

    clean = [quality for quality in qualities if not quality.diagnostic]
    goldChars = sum(quality.goldChars for quality in clean)
    edits = sum(quality.editDistance for quality in clean)
    ocrPages = sum(quality.ocrPages for quality in clean)
    pageMs = sum(quality.perPageMs for quality in clean)
    wallMs = sum(quality.wallMs for quality in clean)
    goldCells = sum(quality.table["goldCells"] for quality in clean)
    matchedCells = sum(quality.table["matchedCells"] for quality in clean)
    goldHeaderCells = sum(quality.table["goldHeaderCells"] for quality in clean)
    headerHits = sum(quality.table["headerHits"] for quality in clean)
    table = {
        "goldCells": goldCells,
        "matchedCells": matchedCells,
        "cellRecall": round(matchedCells / goldCells, 6) if goldCells else None,
        "goldHeaderCells": goldHeaderCells,
        "headerHits": headerHits,
        "headerHitRate": round(headerHits / goldHeaderCells, 6) if goldHeaderCells else None,
    }
    table["score"] = (
        None
        if table["cellRecall"] is None
        else round(
            table["cellRecall"]
            if table["headerHitRate"] is None
            else (table["cellRecall"] + table["headerHitRate"]) / 2.0,
            6,
        )
    )
    return {
        "cer": round(edits / goldChars, 6) if goldChars else None,
        "goldChars": goldChars,
        "editDistance": edits,
        "table": table,
        "msPerPage": round(pageMs / ocrPages, 2) if ocrPages else 0.0,
        "wallMsPerPage": round(wallMs / ocrPages, 2) if ocrPages else 0.0,
        "ocrPages": ocrPages,
        "failedPages": sum(quality.failedPages for quality in clean),
    }


def buildArchivePayload(
    *,
    durationMs: int,
    sidecarUrl: str,
    rasterDpi: int,
    thresholds: dict,
    engineResults: dict[str, dict],
    verdict: dict,
    a5Restored: dict | None,
    a5RestoreError: str | None,
) -> dict:
    """组装归档载荷（``results/duel-<UTC>.json`` 的内容形状）。"""

    return {
        "runAt": datetime.now(UTC).isoformat(),
        "durationMs": durationMs,
        "sidecarUrl": sidecarUrl,
        "rasterDpi": rasterDpi,
        "thresholds": thresholds,
        "engineResults": engineResults,
        "verdict": verdict,
        "a5Restored": a5Restored,
        "a5RestoreError": a5RestoreError,
    }


def writeDuelArchive(*, resultsDir: Path, payload: dict) -> Path:
    """落盘归档载荷，返回归档文件路径。"""

    resultsDir = Path(resultsDir)
    resultsDir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = resultsDir / f"duel-{stamp}.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def printTable(payload: dict) -> None:
    """把归档载荷渲染成终端五维判定表。"""

    byEngine = payload["engineResults"]
    engines = list(byEngine)
    names = " | ".join(f"{engine:>10}" for engine in engines)
    print(f"{'dimension':<22}| {names}")  # noqa: T201
    print("-" * (24 + 13 * len(engines)) + "-")  # noqa: T201

    def row(label: str, getter) -> None:
        values = " | ".join(f"{getter(byEngine[engine]):>10}" for engine in engines)
        print(f"{label:<22}| {values}")  # noqa: T201

    row("hit@3", lambda r: f"{r['metrics']['hitAt3']:.4f}")
    row("hit@5", lambda r: f"{r['metrics']['hitAt5']:.4f}")
    row("MRR", lambda r: f"{r['metrics']['mrr']:.4f}")
    row("pageHitRate", lambda r: _fmt(r["metrics"]["pageHitRate"]))
    row("negativeReject", lambda r: _fmt(r["metrics"]["negativeRejectRate"]))
    row("CER", lambda r: _fmt(r["cer"]))
    row("table score", lambda r: _fmt(r["table"]["score"]))
    row("cell recall", lambda r: _fmt(r["table"]["cellRecall"]))
    row("header hit", lambda r: _fmt(r["table"]["headerHitRate"]))
    row("ms/page", lambda r: f"{r['msPerPage']:.1f}")
    # 墙钟口径：现役基线臂（legacy_pytesseract）走整档 OCR，没有逐页计时，
    # 它的真实单页成本只能看这一行（ms/page 对它是 0）。
    row("wall ms/page", lambda r: _fmt(r.get("wallMsPerPage")))
    row("failedPages", lambda r: str(r.get("failedPages", 0)))
    row("timing comparable", lambda r: str(r["timingComparable"]))
    row("memory", lambda r: str(r["memory"]))
    result = payload["verdict"]
    print(  # noqa: T201
        f"\nverdict: winner={result['winner']} decidedBy={result['decidedBy']}\n"
        f"reason: {result['reason']}\n"
        f"routing: PARSE_ENGINE_NAME={result['recommendation']['parseEngineName']!r} "
        f"({result['recommendation']['reason']})"
    )
    if result.get("baselineBasis"):
        print(f"baseline basis: {result['baselineBasis']}")  # noqa: T201
    if payload.get("a5RestoreError"):
        print(f"A5 restore failed: {payload['a5RestoreError']}")  # noqa: T201
    elif payload.get("a5Restored"):
        print(f"A5 corpus restored: {payload['a5Restored']}")  # noqa: T201


def _fmt(value: object) -> str:
    return "—" if value is None else f"{float(value):.4f}"
