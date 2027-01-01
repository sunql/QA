"""Q4-A04 · 500 题扩容公共件：常量 / 行构造 / 真值推导（D-10，2027-01-01 授权）。

## 依据

用户 2027-01-01 裁定（D-10，`Harness/changes/2026-12-31-q4-authz-decisions/
decision-authorization-batch.md`）：

- **补 200 题**：生产 100 / 采购 36 / 历史引用 27 / 越权拒答 25 / 规则冲突 12；
- **融合题补 60（40 → 100）**：其中 200 题里的 60 道融合题（含证据来源与可复算真值），
  其余 140 道为候选题干（pending，无真值、不代签）。

## 口径（与 D-10 原文一致，写死在常量里便于复核）

| 项 | 口径 |
|---|---|
| 总题数 | 旧 300（40 结构化 + 260 题干）+ 新 200 = **500** |
| 融合题 | 旧 40（28 已批 + 12 驳回）+ 新 60 = **100** |
| 驳回 12 题 | **另账**：保留在旧名册（只读），不从 60 道新融合题里扣 |
| 新融合题 | `review_status = candidate`（**不代签**）；真值由既有夹具推导（不手写） |
| 新候选题干 | `review_status = pending`，无期望真值/证据（缺依据） |
| 历史名册 | **只读**：`roster.jsonl` 不改；新版写入 `roster-500.jsonl` |

## 真值来源（全部可复算）

| 分层 | 夹具 / 产物 |
|---|---|
| 采购 | `scripts.eval.fusion.procurement_fixture`（D1～D7，`aggregateOverdue`） |
| 生产 | `app.services.answer_sample_service`（生产双行样本：计划 100/50、完成 80/30） |
| 历史引用 | `scripts/eval/golden.json`（A5 检索金标文档事实，数值从 `locatorAnchors` 解析） |
| 规则冲突 | 采购夹具 + `contract_fixture`（冲突副本条款）+ `unit_convention` 量纲换算 |
| 越权拒答 | 无真值（`deny` 负例按契约不带 `expected_rows` / `evidence_refs`） |

用法（从 ``backend/``）::

    .venv/bin/python -m scripts.eval.build_fusion_expansion
    .venv/bin/python -m scripts.eval.build_fusion_expansion --check
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from scripts.eval.fusion.procurement_fixture import (
    AS_OF,
    PROCUREMENT_ROWS,
    aggregateOverdue,
    overdueRowsFor,
)
from scripts.eval.fusion.schema import CASE_CONTRACT_VERSION

__all__ = [
    "EXPANSION_BATCH",
    "EXPANSION_SIGNER",
    "EXPANSION_SIGNED_AT",
    "EXPANSION_AUTHORIZATION_REF",
    "EXPANSION_TOTAL_BY_STRATUM",
    "EXPANSION_FUSION_BY_STRATUM",
    "STRATUM_BY_DOMAIN",
    "ROSTER_500_TARGET",
    "FUSION_500_TARGET",
]

#: 本次扩容的版本号 / 批次标识（新版文件按此版本冻结）。
EXPANSION_BATCH = "expansion-2027-01-01"
#: 业务授权签认（孙启琳，2027-01-01，D-10）。
EXPANSION_SIGNER = "sunql 孙启琳"
EXPANSION_SIGNED_AT = "2027-01-01"
EXPANSION_AUTHORIZATION_REF = (
    "Harness/changes/2026-12-31-q4-authz-decisions/decision-authorization-batch.md#D-10"
)

#: D-10 配额：新增 200 题的五分层（合计 200）。
EXPANSION_TOTAL_BY_STRATUM: dict[str, int] = {
    "生产": 100,
    "采购": 36,
    "历史引用": 27,
    "越权拒答": 25,
    "规则冲突": 12,
}
#: D-10 配额：新增 60 道融合题的五分层分配（沿用 A04 扩容建议，合计 60）。
EXPANSION_FUSION_BY_STRATUM: dict[str, int] = {
    "采购": 20,
    "生产": 20,
    "历史引用": 6,
    "越权拒答": 4,
    "规则冲突": 10,
}
#: domain → 五分层（与 A04 准备件同映射；新增 生产数据 / 历史引用 两个域）。
STRATUM_BY_DOMAIN: dict[str, str] = {
    "采购数据": "采购",
    "采购条款": "采购",
    "生产数据": "生产",
    "历史引用": "历史引用",
    "追问继承": "历史引用",
    "权限撤权": "越权拒答",
    "数据冲突": "规则冲突",
    "数据异常": "规则冲突",
}

ROSTER_500_TARGET = 500
FUSION_500_TARGET = 100

_SNAPSHOT_PROC = "snapshot=PROC-2026-12-14"
_SNAPSHOT_PROD = "snapshot=PROD-2026-12-14"
_SNAPSHOT_CORPUS = "snapshot=CORPUS-2026-12-14"
_AS_OF_TEXT = AS_OF.isoformat()

_OWNER_BY_STRATUM: dict[str, str] = {
    "采购": "procurement-domain-owner",
    "生产": "production-domain-owner",
    "历史引用": "knowledge-domain-owner",
    "越权拒答": "security-domain-owner",
    "规则冲突": "procurement-domain-owner",
}

_GOLDEN_FILE = Path(__file__).resolve().parents[1] / "golden.json"
_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(.*)")
_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)%")
_UNIT_SUFFIXES = ("内", "以上", "以内")

_FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "fusion"


# ---------------------------------------------------------------------------
# 公共行构造
# ---------------------------------------------------------------------------


def _row(
    metric: str,
    value: Any,
    unit: str,
    granularity: str,
    *,
    tolerance: int = 0,
) -> dict[str, Any]:
    return {
        "metric": metric,
        "value": value,
        "unit": unit,
        "granularity": granularity,
        "tolerance": tolerance,
    }


def _expCase(
    caseId: str,
    domain: str,
    question: str,
    *,
    identity: str,
    snapshot: str,
    expectedRows: list[dict[str, Any]] | None = None,
    evidenceRefs: list[str] | None = None,
    decision: str = "answer",
    notes: str = "",
    owner: str | None = None,
) -> dict[str, Any]:
    """构造一条扩容融合题（`review_status=candidate`，不代签）。"""
    stratum = STRATUM_BY_DOMAIN[domain]
    return {
        "contract": CASE_CONTRACT_VERSION,
        "case_id": caseId,
        "domain": domain,
        "question": question,
        "as_of": _AS_OF_TEXT,
        "identity_ref": identity,
        "snapshot": snapshot,
        "expected_rows": expectedRows or [],
        "evidence_refs": evidenceRefs or [],
        "expected_decision": decision,
        "review_status": "candidate",
        "reviewer_ref": None,
        "owner": owner or _OWNER_BY_STRATUM[stratum],
        "notes": notes or f"D-10 扩容 2027-01-01（{EXPANSION_BATCH}）；真值由既有夹具推导；待业务签核",
    }


# ---------------------------------------------------------------------------
# 真值推导：生产样本（answer_sample_service）
# ---------------------------------------------------------------------------


def _productionFacts() -> dict[str, Any]:
    """生产双行样本的派生事实（全部来自 `answer_sample_service`，不手写）。"""
    from app.services.answer_sample_service import (
        _PRODUCTION_EXCLUDED,
        _PRODUCTION_LINES,
        SAMPLE_ANCHOR_DATE,
        SAMPLE_PRODUCTION_PERIOD,
        SAMPLE_UNIT,
        sampleProductionCard,
    )

    lines = [dict(line) for line in _PRODUCTION_LINES]
    excluded = [dict(line) for line in _PRODUCTION_EXCLUDED]
    planned = sum(int(line["plannedQty"]) for line in lines)
    completed = sum(int(line["completedQty"]) for line in lines)
    byLine = {str(line["lineKey"]): line for line in lines}

    def _rate(plan: int, done: int) -> float:
        return round(done / plan * 100, 2) if plan else 0.0

    card = sampleProductionCard()
    cardMetrics = {item["key"]: item["value"] for item in card["metrics"]}
    if int(cardMetrics["plannedQty"]) != planned or int(cardMetrics["completedQty"]) != completed:
        raise RuntimeError("生产样本合计与卡片指标不一致（夹具漂移）")
    if float(cardMetrics["completionRate"]) != _rate(planned, completed):
        raise RuntimeError("生产样本达成率与卡片指标不一致（夹具漂移）")

    zeroCard = sampleProductionCard(scenario="zero")
    zeroMetrics = {item["key"]: item["value"] for item in zeroCard["metrics"]}

    excludedPlanned = sum(int(line["plannedQty"]) for line in excluded)
    excludedCompleted = sum(int(line["completedQty"]) for line in excluded)
    allPlanned = planned + excludedPlanned
    allCompleted = completed + excludedCompleted
    lineRates = [
        _rate(int(line["plannedQty"]), int(line["completedQty"])) for line in lines
    ]
    return {
        "lines": lines,
        "byLine": byLine,
        "lineKeys": [str(line["lineKey"]) for line in lines],
        "planned": planned,
        "completed": completed,
        "rate": _rate(planned, completed),
        "gap": planned - completed,
        "perLine": {
            lineKey: {
                "planned": int(line["plannedQty"]),
                "completed": int(line["completedQty"]),
                "rate": _rate(int(line["plannedQty"]), int(line["completedQty"])),
                "gap": int(line["plannedQty"]) - int(line["completedQty"]),
            }
            for lineKey, line in byLine.items()
        },
        "avgLineRate": round(sum(lineRates) / len(lineRates), 2),
        "rateDiffPp": round(_rate(planned, completed) - round(sum(lineRates) / len(lineRates), 2), 2),
        "excludedCount": len(excluded),
        "excluded": excluded,
        "excludedPlanned": excludedPlanned,
        "excludedCompleted": excludedCompleted,
        "allPlanned": allPlanned,
        "allCompleted": allCompleted,
        "allRate": _rate(allPlanned, allCompleted),
        "zeroState": str(zeroCard["state"]),
        "zeroReason": str(zeroCard["reason"]),
        "zeroRate": zeroMetrics["completionRate"],
        "anchorDate": str(SAMPLE_ANCHOR_DATE),
        "period": str(SAMPLE_PRODUCTION_PERIOD),
        "unit": str(SAMPLE_UNIT),
        "siteCode": str(card["filters"]["siteCode"]),
        "protocolVersion": str(card["protocolVersion"]),
        "pageMax": 200,
    }


# ---------------------------------------------------------------------------
# 真值推导：采购夹具（D1～D7）
# ---------------------------------------------------------------------------


def _procurementFacts() -> dict[str, Any]:
    orgA = aggregateOverdue(orgCode="A")
    orgB = aggregateOverdue(orgCode="B")
    allOrgs = aggregateOverdue()
    rows = {row.sampleId: row for row in PROCUREMENT_ROWS}
    aRows = [row for row in PROCUREMENT_ROWS if row.orgCode == "A"]
    overdueDays = {
        row.sampleId: (AS_OF - row.promisedAt).days
        for row in overdueRowsFor()
        if row.promisedAt is not None
    }
    aOverdueRows = [row for row in aRows if row.isOverdue]
    return {
        "orgA": orgA,
        "orgB": orgB,
        "all": allOrgs,
        "rows": rows,
        "aOrdered": sum(row.orderedQty for row in aRows),
        "aNetReceived": sum(row.netReceived for row in aRows),
        "aNetOpen": sum(row.netOpen for row in aRows),
        "aReversed": sum(row.reversedQty for row in aRows),
        "overdueDays": overdueDays,
        "globalOverdueDays": sum(overdueDays.values()),
        "aOverdueDays": sum(overdueDays[row.sampleId] for row in aOverdueRows),
        "earliestOverdueDays": max(overdueDays.values()),
        "avgPerRowA": round(float(orgA["openUnits"]) / int(orgA["rowCount"]), 2),
        "avgPerRowGlobal": round(
            float(allOrgs["openUnits"]) / int(allOrgs["rowCount"]), 2
        ),
    }


# ---------------------------------------------------------------------------
# 真值推导：历史引用（golden.json 文档事实）
# ---------------------------------------------------------------------------


def _parseAnchorNumber(anchor: str) -> tuple[float, str]:
    """从 golden.json 的 locatorAnchors 文本里解析数值与单位（不手写数字）。"""
    match = _NUM_RE.search(anchor or "")
    if not match:
        raise ValueError(f"锚点不含可解析数值：{anchor!r}")
    rawValue = match.group(1)
    value: float = float(rawValue) if "." in rawValue else int(rawValue)
    unit = match.group(2).strip()
    for suffix in _UNIT_SUFFIXES:
        if unit.endswith(suffix) and unit != suffix:
            unit = unit[: -len(suffix)].strip()
    return value, unit


def _goldenDocFact(goldenCaseId: str) -> dict[str, Any]:
    """按 golden.json 的用例号取文档事实（文档号/页/数值/单位/定位串）。"""
    payload = json.loads(_GOLDEN_FILE.read_text(encoding="utf-8"))
    cases = payload.get("cases") or []
    case = next(
        (item for item in cases if str(item.get("id")) == goldenCaseId),
        None,
    )
    if case is None:
        raise ValueError(f"golden.json 无用例 {goldenCaseId}")
    doc = str((case.get("expectedDocuments") or [""])[0])
    pages = case.get("expectedPages") or [1]
    anchorText = str((case.get("locatorAnchors") or [""])[0])
    value, unit = _parseAnchorNumber(anchorText)
    return {
        "goldenCaseId": goldenCaseId,
        "documentId": doc,
        "page": int(pages[0]),
        "ref": f"{doc}#p{int(pages[0])}",
        "anchorText": anchorText,
        "value": value,
        "unit": unit,
        "question": str(case.get("question") or ""),
    }


def _firstPercent(clauseText: str) -> float:
    """从条款原文里取第一个百分比（转比例口径）。"""
    match = _PCT_RE.search(clauseText or "")
    if not match:
        raise ValueError(f"条款文本不含百分比：{clauseText!r}")
    return round(float(match.group(1)) / 100.0, 6)


