"""Q4-A02 · **量纲联合校验**：题库期望值 ⇄ 金标 ⇄ 合同原文（PDF）三层互证。

要回答的问题
------------
A01 报了 **4 条量纲问题**（``FUSION-013#10/#11`` 真值侧差 100 倍、
``FUSION-014#10/#11`` 表达刻度冲突），D03 报了「013/014 同值异义 · 待裁定」。
本工具把**三层证据摆到一起**，给出联合结论的事实基础：

===============  ======================================================
层              证据来源
===============  ======================================================
题库 / 真值层   ``backend/scripts/eval/fixtures/fusion/cases.jsonl``
金标层          ``backend/scripts/eval/golden.json``
                （``documents[].penaltyRate`` + ``cases[].locatorAnchors``）
原文层          ``backend/scripts/eval/corpus/contract_*.pdf``（**逐页抽取正文**）
===============  ======================================================

并额外做两件「联合」才有价值的事：

1. **文档层内部自洽性**：把 6.1（每日扣款比例）与 6.2（累计上限）放一起 ——
   若按 30%/日 读，单日即越过 20% 上限 ⇒ 该读法与合同自身条款矛盾；
2. **跨合同分布**：14 份语料合同的 ``penaltyRate`` 各不相同 ⇒
   「0.3%/日」是**逐合同**事实，不是平台常量 ⇒ 把某一份合同的期望值当常量用
   会污染其它合同题。

⚠️ **不裁定**：本工具只输出**证据**与**可自洽性判断**，量纲裁定权在
法务 / 合同负责人（争议 Q9 / 审批项 ``B1/A01-013-014``）⇒ **本包不代签**。

## 运行

```bash
cd backend && ./.venv/bin/python \\
    ../Harness/changes/2026-12-31-q4-a02-semantic-rule-doc-check/tools/q4a02_dimension_cross_check.py
```
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND))

OUT_DIR = Path(__file__).resolve().parent.parent
CASES_JSONL = BACKEND / "scripts/eval/fixtures/fusion/cases.jsonl"
GOLDEN_JSON = BACKEND / "scripts/eval/golden.json"
CORPUS_DIR = BACKEND / "scripts/eval/corpus"

_WS_RE = re.compile(r"\s+")
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_PENALTY_RE = re.compile(r"每逾期一日[，,]?按合同总金额的\s*(\d+(?:\.\d+)?)\s*%")
_CAP_RE = re.compile(r"累计不超过合同总金额的\s*(\d+(?:\.\d+)?)\s*%")


def _normalize(text: str) -> str:
    return _WS_RE.sub("", text or "")


def _pdfPages(path: Path) -> list[str]:
    import pypdf

    reader = pypdf.PdfReader(str(path))
    return [_normalize(page.extract_text() or "") for page in reader.pages]


def _caseById(caseId: str) -> dict[str, Any]:
    with CASES_JSONL.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            if case.get("case_id") == caseId:
                return case
    raise KeyError(caseId)


def _golden() -> dict[str, Any]:
    return json.loads(GOLDEN_JSON.read_text(encoding="utf-8"))


def _docFor(golden: dict[str, Any], documentId: str) -> dict[str, Any]:
    for doc in golden.get("documents") or []:
        if str(doc.get("id")) == documentId:
            return doc
    return {}


def _percentToRatio(percent: float) -> float:
    """百分数 → 比例刻度。"""

    return percent / 100.0


def _analyzeCase(
    caseId: str, goldenCaseId: str, golden: dict[str, Any], corpusDir: Path
) -> dict[str, Any]:
    """逐题分析：**按该题自己的金标定位串**回读原文（不是所有题共用一条条款）。"""

    case = _caseById(caseId)
    row = (case.get("expected_rows") or [{}])[0]
    refs = case.get("evidence_refs") or []
    goldenCase = next(
        (c for c in golden.get("cases") or [] if str(c.get("id")) == goldenCaseId),
        {},
    )
    documentId = str((goldenCase.get("expectedDocuments") or [""])[0])
    doc = _docFor(golden, documentId)
    penaltyRate = str(doc.get("penaltyRate") or "")
    corpusFile = corpusDir / str(doc.get("filename") or "")
    pages = _pdfPages(corpusFile) if corpusFile.is_file() else []
    text = "".join(pages)

    # 该题自己的定位串（锚点）——在原文里命中窗口。
    anchors = [str(a) for a in (goldenCase.get("locatorAnchors") or [])]
    anchor = anchors[0] if anchors else ""
    anchorWindow = ""
    anchorFound = False
    if anchor:
        idx = text.find(anchor)
        if idx >= 0:
            anchorFound = True
            anchorWindow = text[max(0, idx - 160) : idx + len(anchor) + 160]

    # 锚点所在句里的百分数（该题问的那个比例）。
    originalPercent = None
    if anchorWindow:
        percentTokens = [
            float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s*%", anchorWindow)
        ]
        if percentTokens:
            originalPercent = percentTokens[0]
    penaltyMatch = _PENALTY_RE.search(text)
    capMatch = _CAP_RE.search(text)
    capPercent = float(capMatch.group(1)) if capMatch else None
    # 只有当锚点落在「每逾期一日按合同总金额的 X%」这条时，累计上限才与本题相关。
    isDailyPenalty = bool(anchorWindow and "每逾期一日" in anchorWindow)

    expectedValue = row.get("value")
    expectedUnit = str(row.get("unit") or "")
    expectedRatio = (
        float(expectedValue)
        if str(expectedUnit) in {"比例", "比率", "ratio", "rate"}
        else None
    )
    expectedPercent = (
        expectedRatio * 100.0 if expectedRatio is not None else None
    )

    scaleFactor = None
    if expectedPercent is not None and originalPercent:
        scaleFactor = expectedPercent / originalPercent

    capConflict = None
    if isDailyPenalty and expectedPercent is not None and capPercent is not None:
        capConflict = expectedPercent > capPercent

    return {
        "case_id": caseId,
        "golden_case_id": goldenCaseId,
        "question": case.get("question"),
        "metric": row.get("metric"),
        "evidence_refs": refs,
        "notes": case.get("notes"),
        "review_status": case.get("review_status"),
        "reviewer_ref": case.get("reviewer_ref"),
        "layer_truth": {
            "expected_value": expectedValue,
            "expected_unit": expectedUnit,
            "expected_breakdown": row.get("breakdown"),
            "expected_as_percent": expectedPercent,
            "expected_as_ratio": expectedRatio,
            "notes": case.get("notes"),
        },
        "layer_golden": {
            "document_id": documentId,
            "penalty_rate": penaltyRate,
            "locator_anchors": anchors,
            "security_level": doc.get("securityLevel"),
        },
        "layer_original": {
            "corpus_file": str(corpusFile.relative_to(BACKEND.parent))
            if corpusFile.is_file()
            else None,
            "pages": len(pages),
            "anchor_found_in_corpus": anchorFound,
            "anchor_window": anchorWindow,
            "anchor_percent_in_text": originalPercent,
            "document_daily_penalty_percent": (
                float(penaltyMatch.group(1)) if penaltyMatch else None
            ),
            "cap_percent_in_text": capPercent,
            "anchor_is_daily_penalty_clause": isDailyPenalty,
            "all_percent_tokens": sorted(
                {float(m) for m in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)}
            ),
        },
        "joint_reading": {
            "scale_factor_expected_over_original": scaleFactor,
            "cap_conflict": capConflict,
            "note": (
                "scale_factor=100 ⇒ 题库期望值与原文差 100 倍（真值侧缺陷）；"
                "scale_factor=1 ⇒ 刻度不同但语义相同（判据层问题，已由 A01 归一化修掉）"
            ),
        },
    }


def _corpusDistribution(corpusDir: Path) -> dict[str, Any]:
    """14 份语料合同的 ``penaltyRate`` 分布 ⇒ 「0.3%」是逐合同事实。"""

    distribution: dict[str, Any] = {}
    for path in sorted(corpusDir.glob("contract_*.pdf")):
        pages = _pdfPages(path)
        text = "".join(pages)
        match = _PENALTY_RE.search(text)
        cap = _CAP_RE.search(text)
        distribution[path.name] = {
            "penalty_percent": float(match.group(1)) if match else None,
            "cap_percent": float(cap.group(1)) if cap else None,
        }
    values = sorted(
        {v["penalty_percent"] for v in distribution.values() if v["penalty_percent"]}
    )
    return {
        "per_contract": distribution,
        "distinct_penalty_percents": values,
        "is_single_constant": len(values) <= 1,
    }


def main() -> int:
    golden = _golden()
    from scripts.eval.fusion.contract_fixture import CONTRACT_CLAUSES

    analyses = [
        _analyzeCase(clause.caseId, clause.goldenCaseId, golden, CORPUS_DIR)
        for clause in CONTRACT_CLAUSES
    ]
    distribution = _corpusDistribution(CORPUS_DIR)
    distinct = distribution["distinct_penalty_percents"]
    byCase = {item["case_id"]: item for item in analyses}
    factor013 = byCase["FUSION-013"]["joint_reading"][
        "scale_factor_expected_over_original"
    ]
    factor014 = byCase["FUSION-014"]["joint_reading"][
        "scale_factor_expected_over_original"
    ]
    cap013 = byCase["FUSION-013"]["layer_original"]["cap_percent_in_text"]
    result = {
        "task": "Q4-A02 量纲联合校验（题库 ⇄ 金标 ⇄ 合同原文）",
        "candidate_sha": "7d521874",
        "note": "只出证据，不裁定；量纲裁定权在法务 / 合同负责人（Q9 / B1/A01-013-014）。",
        "cases": analyses,
        "corpus_distribution": distribution,
        "conclusions": [
            {
                "id": "D-01",
                "statement": (
                    f"FUSION-013：题库期望 0.3@比例（=30%）与合同原文 6.1「按合同总金额的 "
                    f"0.3%」（=0.003%）差 {factor013:g} 倍（实测 scale_factor={factor013:g}）；"
                    "题库同一行的 notes（0.3%/天）与 breakdown.per_day（0.003）都指向 0.003 "
                    "⇒ **真值侧缺陷**，非模型问题。"
                ),
                "who_can_resolve": "法务 / 合同负责人（Q9）+ A04 / QA 评测",
            },
            {
                "id": "D-02",
                "statement": (
                    f"FUSION-014：题库 0.3@比例 与原文第三条「30% 作为预付款」**语义相同**"
                    f"（实测 scale_factor={factor014:g}）⇒ 属判据层问题（A01 已用归一化修掉），"
                    "真值侧仍属「复用待确认」（reconfirm），不是已裁定。"
                ),
                "who_can_resolve": "法务 / 合同负责人（Q9）",
            },
            {
                "id": "D-03",
                "statement": "013 与 014 两条期望行都记 value=0.3 且共用同一 unit 声明 ⇒ "
                "**同一 storage_unit 无法同时成立**（013 需按 0.003 读、014 需按 0.3 读）"
                "⇒ 题库必须按题号区分存储刻度。",
                "who_can_resolve": "A04（题库契约）+ 法务",
            },
            {
                "id": "D-04",
                "statement": (
                    f"**文档层内部自洽性**：同一份合同 6.2 写「累计不超过合同总金额的 {cap013:g}%」，"
                    "而按 30%/日 读则**单日即越过该上限** ⇒ 该读法与合同自身条款矛盾；"
                    f"按 0.3%/日 读则 {cap013 / 0.3:.0f} 天才触顶（与 6.2「逾期超过 30 日可解约」并存）。"
                    "⇒ 这是给裁定的**证据**，不是裁定本身。"
                ),
                "who_can_resolve": "法务 / 合同负责人（裁定），本包只提供证据",
            },
            {
                "id": "D-05",
                "statement": (
                    f"**跨合同分布**：{len(distribution['per_contract'])} 份语料合同的每日扣款比例"
                    f"各不相同（{' / '.join(f'{v:g}%' for v in distinct)}）⇒ 「0.3%/日」是"
                    "**逐合同**事实，不是平台常量 ⇒ 把 DOC-EVAL-001 的期望值当常量用会污染其它合同题。"
                ),
                "who_can_resolve": "A04（题库）+ 法务",
            },
            {
                "id": "D-06",
                "statement": "**语义层无处登记量纲**：``ontology_metric`` 无 unit 列，"
                "且 12 条 KPI 里没有 late_delivery_deduction_rate / prepayment_rate "
                "⇒ 量纲冲突不能靠平台语义层消歧，只能落在「文档原文 + 业务裁定」。",
                "who_can_resolve": "A04（语义建模）+ 法务",
            },
        ],
    }
    (OUT_DIR / "artifacts/dimension-cross-check.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
