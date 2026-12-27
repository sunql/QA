"""V1.5.2 INT-03 **实际名册**（``approved-roster.csv`` 的产出）。

## 这个模块解决什么

V1.5 INT-03 的归档里「批准数 = 0」。本模块不是把那个数字抄一遍，而是
**按当前主线重算**并给出**逐题可执行**的处置：

| 旧归档只说 | 本模块给出 |
|---|---|
| 「业务批准 = 0」 | 40 题**逐题**的：签核状态 / 缺件码 / 争议责任人 / 关闭条件 |
| 「8 道条款题不可答」 | **可答性分档**：实测可答 / 锚点不可核 / 真值占位 / 外部真值 |
| 「无实测」 | 本轮**实测**到的题：四模式判定 / 数值命中 / 引用形态 |

## 硬纪律

- **不代签**：``review_status`` / ``reviewer_ref`` 只读；本模块**不写回**任何字段；
- **不裁定口径争议**：争议只登记责任人与关闭条件；
- **分母为 0 ⇒ unknown，不写 0**：批准数、实测题数都按真实分母算；
- **可答性 ≠ 已批准**：技术侧可答**不构成**业务批准。

## 可答性口径（``answerability``）

| 值 | 含义 | 判据 |
|---|---|---|
| ``measured_answerable`` | 本轮**实测**跑通且数值命中题库期望 | 四模式主记录里有命中记录 |
| ``measured_value_conflict`` | 实测**数值与题库期望口径冲突** | 实测值 ≠ 题库期望值（口径不自洽） |
| ``anchor_not_verifiable`` | 证据锚点在登记产物里**不可核** | 来源登记册 ``anchorVerifiable=False`` |
| ``truth_placeholder`` | 期望值是**占位** | 真值状态登记册 ``placeholder`` |
| ``truth_external`` | 期望值是仓外**业务真值** | 值只在仓外存在（不在任何登记产物里） |
| ``not_measured`` | 本轮未跑（未进运行样本集） | 四模式主记录里没有该题 |
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.approval import evaluateCaseGaps
from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.disputes import disputesForCase
from scripts.eval.fusion.roster_check import bindingRows
from scripts.eval.fusion.schema import normalizeQuestion
from scripts.eval.fusion.sources import sourceForRef
from scripts.eval.fusion.truth_status import truthStatusOf

__all__ = [
    "ROSTER_COLUMNS",
    "AnswerabilityVerdict",
    "approvedRosterRows",
    "approvedRosterSummary",
    "classifyAnswerability",
    "rosterDedupKey",
]

#: ``approved-roster.csv`` 的列（顺序固定 ⇒ 产出可复现）。
ROSTER_COLUMNS: tuple[str, ...] = (
    "case_id",
    "domain",
    "question",
    "role",
    "org",
    "review_status",
    "approver",
    "approval_state",
    "binding_status",
    "unbound_dimensions",
    "gap_codes",
    "dispute_codes",
    "dispute_owner",
    "dedup_key",
    "duplicate_of",
    "answerability",
    "answerability_basis",
    "measured_modes",
    "measured_value",
    "value_match",
    "citation_state",
    "g2_blockers",
    "owner",
    "required_to_close",
)


@dataclass(frozen=True)
class AnswerabilityVerdict:
    """一题的可答性裁决（不可变）。"""

    answerability: str
    basis: str
    measuredModes: tuple[str, ...] = ()
    measuredValue: str = ""
    valueMatch: str = ""
    citationState: str = ""

    def toDict(self) -> dict[str, Any]:
        return {
            "answerability": self.answerability,
            "answerability_basis": self.basis,
            "measured_modes": ";".join(self.measuredModes),
            "measured_value": self.measuredValue,
            "value_match": self.valueMatch,
            "citation_state": self.citationState,
        }


def _measuredRecords(
    runs: list[dict[str, Any]] | None,
) -> dict[str, list[dict[str, Any]]]:
    """按题号归集本轮主记录。"""
    byCase: dict[str, list[dict[str, Any]]] = {}
    for record in runs or []:
        if not isinstance(record, dict):
            continue
        caseId = str(record.get("sample_id") or record.get("case_id") or "")
        if caseId:
            byCase.setdefault(caseId, []).append(record)
    return byCase


def _citationState(records: list[dict[str, Any]]) -> str:
    """引用形态（**页级 / 文档级 / 无**）。

    ⚠️ 生产检索的证据引用是**文档级**（``ref=catalog.document_id``）
    ⇒ 题库若要求**页级**锚点（``DOC#p1``），评分器会判
    ``CITATION_ANCHOR_MISMATCH`` ⇒ 本列如实登记该形态差异。
    """
    refs: list[str] = []
    for record in records:
        for ref in record.get("citations") or []:
            text = str(ref)
            if text not in refs:
                refs.append(text)
    if not refs:
        return "none"
    if any("#" in ref for ref in refs):
        return "page_level"
    return "document_level"


def classifyAnswerability(
    case: dict[str, Any],
    records: list[dict[str, Any]] | None = None,
) -> AnswerabilityVerdict:
    """一题的可答性裁决（**只读**；不代签、不裁定争议）。"""
    caseId = str(case.get("case_id") or "")
    records = records or []
    measuredModes = tuple(
        sorted({str(record.get("mode") or "") for record in records})
    )
    truthStatus = truthStatusOf(caseId)
    refs = [str(ref) for ref in (case.get("evidence_refs") or [])]

    if records:
        observed = _observedValues(records)
        expected = _expectedValues(case)
        matched, measured = _compareValues(expected, observed)
        citationState = _citationState(records)
        if matched:
            return AnswerabilityVerdict(
                answerability="measured_answerable",
                basis=(
                    f"本轮四模式实测：数值命中题库期望（{measured}）；"
                    f"引用形态 {citationState}"
                ),
                measuredModes=measuredModes,
                measuredValue=measured,
                valueMatch="yes",
                citationState=citationState,
            )
        return AnswerabilityVerdict(
            answerability="measured_value_conflict",
            basis=(
                f"本轮四模式实测：数值与题库期望口径冲突（实测 {measured}）；"
                f"引用形态 {citationState} ⇒ 属题库口径缺陷，非模型缺陷"
            ),
            measuredModes=measuredModes,
            measuredValue=measured,
            valueMatch="no",
            citationState=citationState,
        )

    anchorBad = [
        ref for ref in refs if (sourceForRef(ref) or None) is not None
        and not sourceForRef(ref).anchorVerifiable
    ]
    if anchorBad:
        return AnswerabilityVerdict(
            answerability="anchor_not_verifiable",
            basis=(
                f"证据引用 {','.join(anchorBad)} 的锚点在登记产物里不可核"
                "（来源登记册 anchorVerifiable=False）"
            ),
        )
    if truthStatus == "placeholder":
        return AnswerabilityVerdict(
            answerability="truth_placeholder",
            basis="期望值为**占位**（审批册 §6.5：占位值不得签署）",
        )
    if truthStatus in {"reconfirm", "pending"}:
        label = "复用既有金标，需确认仍然有效" if truthStatus == "reconfirm" else "口径表述待业务确认"
        return AnswerabilityVerdict(
            answerability="not_measured",
            basis=f"真值状态：{label}（未进本轮运行样本集 ⇒ 未实测）",
        )
    return AnswerabilityVerdict(
        answerability="not_measured",
        basis="本轮未进运行样本集（业务未批准 / 口径争议未裁定）⇒ 未实测",
    )


def _expectedValues(case: dict[str, Any]) -> dict[str, Any]:
    return {
        str(row.get("metric")): row.get("value")
        for row in (case.get("expected_rows") or [])
        if isinstance(row, dict)
    }


def _observedValues(records: list[dict[str, Any]]) -> dict[str, Any]:
    observed: dict[str, Any] = {}
    for record in records:
        for value in record.get("values") or []:
            if not isinstance(value, dict):
                continue
            metric = str(value.get("metric"))
            if metric and metric not in observed:
                observed[metric] = value.get("value")
    return observed


def _compareValues(
    expected: dict[str, Any], observed: dict[str, Any]
) -> tuple[bool, str]:
    """数值逐项对照（**容差 0.5**，与运行器同口径）。"""
    if not expected:
        return False, "（无期望值）"
    parts: list[str] = []
    matched = True
    for metric, want in expected.items():
        got = observed.get(metric)
        if got is None:
            matched = False
            parts.append(f"{metric} 缺")
            continue
        try:
            same = abs(float(got) - float(want)) <= 0.5
        except (TypeError, ValueError):
            same = str(got) == str(want)
        if not same:
            matched = False
        parts.append(f"{metric} 期望 {want} 实得 {got}")
    return matched, "；".join(parts)


def _digest(*parts: str) -> str:
    """去重键的稳定摘要（sha256 前 16 位）。"""
    import hashlib

    payload = "␟".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def rosterDedupKey(case: dict[str, Any]) -> str:
    """名册**去重键**（V1.5.2 INT-03 L2：正式名册按五要素去重）。

    五要素（缺项即为空串 ⇒ **不因缺项而合并**）：

    | 要素 | 取值 |
    |---|---|
    | **业务真值** | ``expected_decision`` + 期望行（指标/数值/单位/粒度）+ 真值状态 |
    | **审批人** | ``reviewer_ref`` |
    | **时间** | ``review_valid_until``（签核有效期） |
    | **题目版本** | 归一化题面 + ``snapshot``（数据快照版本） |
    | **原件定位** | 证据引用集合（原件/锚点） |

    ⚠️ **题号不进键** ⇒ 同题号改写题面会得到**不同**键（不误合并），
    而换名复制的同一题会得到**相同**键（被识别为重复）。
    """
    rows = []
    for row in case.get("expected_rows") or []:
        if not isinstance(row, dict):
            continue
        rows.append(
            "|".join(
                str(row.get(field) or "")
                for field in ("metric", "value", "unit", "granularity")
            )
        )
    truthKey = _digest(
        str(case.get("expected_decision") or ""),
        ";".join(sorted(rows)),
        str(truthStatusOf(str(case.get("case_id") or "")) or ""),
    )
    approver = str(case.get("reviewer_ref") or "").strip()
    timeKey = str(case.get("review_valid_until") or "").strip()
    questionKey = _digest(
        normalizeQuestion(str(case.get("question") or "")),
        str(case.get("snapshot") or ""),
    )
    locatorKey = _digest(
        *sorted(str(ref) for ref in (case.get("evidence_refs") or []))
    )
    return _digest(truthKey, approver, timeKey, questionKey, locatorKey)


def _approvalState(case: dict[str, Any]) -> str:
    """签核状态（**只读**）：``approved`` / ``candidate`` / ``rejected`` / ``missing``。"""
    status = str(case.get("review_status") or "")
    if status == "approved" and str(case.get("reviewer_ref") or "").strip():
        return "approved"
    if status == "approved":
        return "approved_without_reviewer"
    if status == "candidate":
        return "candidate"
    if status == "rejected":
        return "rejected"
    return "missing"


def _g2Blockers(case: dict[str, Any], verdict: AnswerabilityVerdict) -> str:
    """该题**阻断 G2** 的原因码（缺件码 ∪ 可答性阻塞）。"""
    codes: list[str] = []
    for gap in evaluateCaseGaps(case):
        if gap.gapCode not in codes:
            codes.append(gap.gapCode)
    if verdict.answerability in {
        "anchor_not_verifiable",
        "truth_placeholder",
        "measured_value_conflict",
    }:
        codes.append(f"ANSWERABILITY_{verdict.answerability.upper()}")
    return ";".join(codes)


def approvedRosterRows(
    cases: list[dict[str, Any]],
    *,
    today: str = "",
    sampleFingerprint: str | None = None,
    runs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """逐题**实际名册**行（按题库原序）。"""
    bindings = {
        row.caseId: row
        for row in bindingRows(
            cases, today=today, sampleFingerprint=sampleFingerprint
        )
    }
    measured = _measuredRecords(runs)
    rows: list[dict[str, Any]] = []
    firstByKey: dict[str, str] = {}
    for case in cases:
        if not isinstance(case, dict):
            continue
        caseId = str(case.get("case_id") or "")
        dedupKey = rosterDedupKey(case)
        duplicateOf = firstByKey.get(dedupKey, "")
        if not duplicateOf:
            firstByKey[dedupKey] = caseId
        identity = parseIdentity(str(case.get("identity_ref") or ""))
        binding = bindings.get(caseId)
        verdict = classifyAnswerability(case, measured.get(caseId, []))
        hits = disputesForCase(caseId)
        disputeCodes = ";".join(dispute.code for dispute, _relation in hits)
        disputeOwner = ";".join(
            dict.fromkeys(dispute.owner for dispute, _relation in hits)
        )
        gaps = evaluateCaseGaps(
            case, today=today, sampleFingerprint=sampleFingerprint
        )
        gapCodes = ";".join(sorted({gap.gapCode for gap in gaps}))
        rows.append(
            {
                "case_id": caseId,
                "domain": str(case.get("domain") or ""),
                "question": str(case.get("question") or ""),
                "role": identity.role,
                "org": identity.org,
                "review_status": str(case.get("review_status") or ""),
                "approver": str(case.get("reviewer_ref") or ""),
                "approval_state": _approvalState(case),
                "binding_status": binding.bindingStatus if binding else "unknown",
                "unbound_dimensions": (
                    ";".join(binding.unboundDimensions) if binding else ""
                ),
                "gap_codes": gapCodes,
                "dispute_codes": disputeCodes,
                "dispute_owner": disputeOwner,
                "dedup_key": dedupKey,
                "duplicate_of": duplicateOf,
                **verdict.toDict(),
                "g2_blockers": _g2Blockers(case, verdict),
                "owner": str(case.get("owner") or ""),
                "required_to_close": (
                    binding.requiredToClose if binding else ""
                ),
            }
        )
    return rows


def approvedRosterSummary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """名册汇总（**分母为 0 ⇒ unknown，不写 0**）。"""
    byApproval: dict[str, int] = {}
    byAnswerability: dict[str, int] = {}
    byBinding: dict[str, int] = {}
    for row in rows:
        byApproval[row["approval_state"]] = (
            byApproval.get(row["approval_state"], 0) + 1
        )
        byAnswerability[row["answerability"]] = (
            byAnswerability.get(row["answerability"], 0) + 1
        )
        byBinding[row["binding_status"]] = (
            byBinding.get(row["binding_status"], 0) + 1
        )
    approved = byApproval.get("approved", 0)
    duplicates = [row for row in rows if row.get("duplicate_of")]
    return {
        "total": len(rows),
        "uniqueAfterDedup": len(rows) - len(duplicates),
        "duplicateRows": [
            {"case_id": row["case_id"], "duplicate_of": row["duplicate_of"]}
            for row in duplicates
        ],
        "approved": approved,
        "candidate": byApproval.get("candidate", 0),
        "other": len(rows) - approved - byApproval.get("candidate", 0),
        "byApprovalState": byApproval,
        "byAnswerability": byAnswerability,
        "byBindingStatus": byBinding,
        "officialReady": approved,
        "g2Status": (
            "可签（批准题齐备）" if approved else "**不可签**（业务批准为空 ⇒ 正式集合阻塞）"
        ),
        "note": (
            "本表只登记**已存在**的事实；不代签、不裁定口径争议。"
            "approved=0 ⇒ G2 的「40 道批准题 × 4 模式」**分母为空** ⇒ 不写通过率。"
        ),
    }
