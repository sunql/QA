"""A04.02 / A04.04 候选预检、**缺件表**、带哈希的批准题快照。

## 硬口径（A04.02）

> **仅接收已有业务签核，不自动补签。**

本模块**只读**：``review_status`` 与 ``reviewer_ref`` 是唯一签核来源，
代码**不会**把 ``candidate`` 改成 ``approved``、不会填 ``reviewer_ref``、
不会替业务裁定口径。缺批准 ⇒ 跑候选预检 ⇒ 输出缺件表。

## 分类

- **结构缺陷**（``structuralIssues``）：题号重复 / 换名复制 / 缺必填字段 /
  非法枚举 / 负例带真值 / 证据引用不可追溯 —— **阻塞**（退出码 1）；
- **业务缺件**（``gaps``）：缺业务签核 / 缺审核凭据 / 口径争议未裁定 /
  期望值占位 / 锚点不可核 / 期望值超出身份可见范围 —— **记录并阻塞正式集合**，
  但**不算结构性失败**（退出码 0 + 缺件表）。

## 跨组织可见范围判定（A04.01 / A04.02 共用）

身份 ``org=A`` 的可见逾期集合 = 采购夹具里 A 组织的逾期聚合
（2 行 / 60 件；甲 30 件、乙 30 件）。若某题期望的数值等于**全局**聚合才成立的数字
（全局 140 件 / 全局供应商甲 110 件 / 全局最大单行 80 件）且不等于该身份可见口径 ⇒
标记 ``CROSS_ORG_SCOPE``（期望值超出身份可见范围）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.eval.fusion.association import aggregateText, parseIdentity
from scripts.eval.fusion.disputes import disputesForCase, disputesForDomain
from scripts.eval.fusion.procurement_fixture import aggregateOverdue, overdueRowsFor
from scripts.eval.fusion.schema import validateCases
from scripts.eval.fusion.sources import sourceForRef

__all__ = [
    "GapItem",
    "PrecheckReport",
    "GAP_CODES",
    "isBusinessApproved",
    "evaluateCaseGaps",
    "precheckCases",
    "gapRowsForCases",
    "gapRowsForRoster",
    "approvedCaseIds",
    "approvedSetSha256",
    "fileSha256",
    "buildApprovedManifest",
]

#: 缺件原因码（机器可读）。
GAP_CODES: tuple[str, ...] = (
    "NO_BUSINESS_APPROVAL",
    "NO_REVIEWER_EVIDENCE",
    "DISPUTE_OPEN",
    "DISPUTE_LINKED",
    "DISPUTE_MENTIONED",
    "TRUTH_PLACEHOLDER",
    "TRUTH_RECONFIRM",
    "SOURCE_UNTRACEABLE",
    "ANCHOR_NOT_VERIFIABLE",
    "CROSS_ORG_SCOPE",
    "MISSING_EVIDENCE_REF",
)

#: 候选题（名册里的 CAND-*）缺件原因码。
CANDIDATE_GAP_CODES: tuple[str, ...] = (
    "PENDING_BUSINESS_APPROVAL",
    "MISSING_FORMAL_CASE_ID",
    "MISSING_EXPECTED_TRUTH",
    "MISSING_EVIDENCE_REF",
    "MISSING_REVIEWER_EVIDENCE",
)

#: 占位真值标记（题库 ``notes`` 里出现即视为占位或待确认）。
_PLACEHOLDER_MARKERS = ("占位", "待采购确认", "待确认")

#: 复用既有金标但需确认仍有效的标记。
_RECONFIRM_MARKERS = ("复用", "需确认")


@dataclass(frozen=True)
class GapItem:
    """一条缺件（**不自动补签**，只登记）。"""

    caseId: str
    domain: str
    role: str
    org: str
    snapshot: str
    decision: str
    rowCount: int
    evidenceRefs: str
    reviewStatus: str
    reviewerRef: str
    gapCode: str
    gapDetail: str
    disputeCodes: str
    disputeOwner: str
    owner: str
    requiredToClose: str

    def toDict(self) -> dict[str, Any]:
        return {
            "case_id": self.caseId,
            "domain": self.domain,
            "role": self.role,
            "org": self.org,
            "snapshot": self.snapshot,
            "expected_decision": self.decision,
            "expected_row_count": self.rowCount,
            "evidence_refs": self.evidenceRefs,
            "review_status": self.reviewStatus,
            "reviewer_ref": self.reviewerRef,
            "gap_code": self.gapCode,
            "gap_detail": self.gapDetail,
            "dispute_codes": self.disputeCodes,
            "dispute_owner": self.disputeOwner,
            "owner": self.owner,
            "required_to_close": self.requiredToClose,
        }


@dataclass
class PrecheckReport:
    """候选预检结果。"""

    total: int = 0
    validCount: int = 0
    approvedCount: int = 0
    candidateCount: int = 0
    rejectedCount: int = 0
    structuralIssues: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[GapItem] = field(default_factory=list)
    byGapCode: dict[str, int] = field(default_factory=dict)
    byStatus: dict[str, int] = field(default_factory=dict)

    @property
    def structurallyOk(self) -> bool:
        """无结构缺陷 ⇒ 可继续跑候选预检。"""
        return not self.structuralIssues

    @property
    def hasApproved(self) -> bool:
        """是否存在**业务已批准**题目（没有 ⇒ 正式集合阻塞）。"""
        return self.approvedCount > 0

    def toDict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "validCount": self.validCount,
            "approvedCount": self.approvedCount,
            "candidateCount": self.candidateCount,
            "rejectedCount": self.rejectedCount,
            "structurallyOk": self.structurallyOk,
            "hasApproved": self.hasApproved,
            "structuralIssues": list(self.structuralIssues),
            "gapCount": len(self.gaps),
            "byGapCode": dict(self.byGapCode),
            "gaps": [gap.toDict() for gap in self.gaps],
        }


def isBusinessApproved(case: dict[str, Any]) -> bool:
    """该题是否**已有业务签核**。

    判定只有两个来源：``review_status == "approved"`` **且** ``reviewer_ref`` 非空。
    本函数**不写回**任何字段（不代签）。
    """
    if not isinstance(case, dict):
        return False
    status = str(case.get("review_status") or "")
    reviewer = str(case.get("reviewer_ref") or "").strip()
    return status == "approved" and bool(reviewer)


def _crossOrgScopeDetail(case: dict[str, Any]) -> str | None:
    """期望值是否超出该身份可见范围（超出 ⇒ 返回说明，否则 None）。

    可见口径 = 该身份组织下的**逾期行**聚合（未关闭 ∧ 交期早于基准日 ∧ 净未交 > 0）；
    全局口径 = 全部组织的逾期行聚合。若某题期望值只等于全局口径的数字
    （全局逾期件数 / 全局供应商合计 / 全局最大单行欠交）且不等于该身份可见口径 ⇒ 越界。
    """
    identity = parseIdentity(str(case.get("identity_ref") or ""))
    if not identity.org:
        return None
    visible = aggregateOverdue(orgCode=identity.org)
    globalAgg = aggregateOverdue()
    globalTopSupplier = max(globalAgg["bySupplier"].items(), key=lambda kv: kv[1])[1]
    globalWorstRow = max((row.netOpen for row in overdueRowsFor()), default=0)
    visibleTopSupplier = (
        max(visible["bySupplier"].items(), key=lambda kv: kv[1])[1]
        if visible["bySupplier"]
        else 0
    )
    visibleWorstRow = max(
        (row.netOpen for row in overdueRowsFor(orgCode=identity.org)), default=0
    )
    checks = (
        (globalAgg["openUnits"], visible["openUnits"], "全局逾期件数"),
        (globalTopSupplier, visibleTopSupplier, "全局供应商合计件数"),
        (globalWorstRow, visibleWorstRow, "全局最大单行欠交件数"),
    )
    for row in case.get("expected_rows") or []:
        if not isinstance(row, dict):
            continue
        value = row.get("value")
        if not isinstance(value, (int, float)):
            continue
        for globalValue, visibleValue, label in checks:
            if value == globalValue and globalValue != visibleValue:
                return (
                    f"期望值 {value}（{label}）只在全局口径成立，"
                    f"身份 {identity.text()} 的可见口径为 {visibleValue}"
                )
    return None


def evaluateCaseGaps(case: dict[str, Any]) -> list[GapItem]:
    """单题缺件清单（**不代签**）。"""
    if not isinstance(case, dict):
        return []
    caseId = str(case.get("case_id") or "<missing-id>")
    identity = parseIdentity(str(case.get("identity_ref") or ""))
    expectedRows = case.get("expected_rows") or []
    evidenceRefs = [str(ref) for ref in (case.get("evidence_refs") or [])]
    status = str(case.get("review_status") or "")
    reviewer = str(case.get("reviewer_ref") or "").strip()
    decision = str(case.get("expected_decision") or "")
    notes = str(case.get("notes") or "")
    owner = str(case.get("owner") or "")

    hits = disputesForCase(caseId)
    directDisputes = [d for d, relation in hits if relation == "direct"]
    linkedDisputes = [d for d, relation in hits if relation == "linked"]
    mentionedDisputes = [d for d, relation in hits if relation == "mentioned"]
    disputeCodes = ";".join(d.code for d in directDisputes)
    disputeOwner = ";".join(dict.fromkeys(d.owner for d in (*directDisputes, *linkedDisputes)))

    def _gap(code: str, detail: str, required: str) -> GapItem:
        return GapItem(
            caseId=caseId,
            domain=str(case.get("domain") or ""),
            role=identity.role,
            org=identity.org,
            snapshot=str(case.get("snapshot") or ""),
            decision=decision,
            rowCount=len(expectedRows),
            evidenceRefs=";".join(evidenceRefs),
            reviewStatus=status,
            reviewerRef=reviewer,
            gapCode=code,
            gapDetail=detail,
            disputeCodes=disputeCodes,
            disputeOwner=disputeOwner,
            owner=owner,
            requiredToClose=required,
        )

    gaps: list[GapItem] = []

    if status != "approved":
        gaps.append(
            _gap(
                "NO_BUSINESS_APPROVAL",
                f"review_status={status or '缺失'}：未经业务签核，不得计为批准",
                "业务签核（审批册第 3 节逐题表「审批」列 + 签核区）",
            )
        )
    if status == "approved" and not reviewer:
        gaps.append(
            _gap(
                "NO_REVIEWER_EVIDENCE",
                "review_status=approved 但 reviewer_ref 为空：缺审核凭据",
                "填写 reviewer_ref（签核人凭据）",
            )
        )
    if directDisputes:
        for dispute in directDisputes:
            gaps.append(
                _gap(
                    "DISPUTE_OPEN",
                    f"口径争议未裁定（影响本题）：{dispute.code} {dispute.title}",
                    f"由 {dispute.owner} 裁定 {dispute.code} 并回写审批册",
                )
            )
    for dispute in linkedDisputes:
        gaps.append(
            _gap(
                "DISPUTE_LINKED",
                f"口径争议未裁定（连带影响本题）：{dispute.code} {dispute.title}",
                f"由 {dispute.owner} 裁定 {dispute.code}（本题期望随之复核）",
            )
        )
    for dispute in mentionedDisputes:
        gaps.append(
            _gap(
                "DISPUTE_MENTIONED",
                f"口径争议涉及本题（审批册问题文本提及）：{dispute.code} {dispute.title}",
                f"由 {dispute.owner} 裁定 {dispute.code}",
            )
        )
    if any(marker in notes for marker in _PLACEHOLDER_MARKERS):
        gaps.append(
            _gap(
                "TRUTH_PLACEHOLDER",
                f"期望值为占位（notes：{notes}）",
                "业务给出真值或驳回该题（占位值不得签署）",
            )
        )
    elif any(marker in notes for marker in _RECONFIRM_MARKERS):
        gaps.append(
            _gap(
                "TRUTH_RECONFIRM",
                f"复用既有金标但需确认仍有效（notes：{notes}）",
                "业务确认该真值仍然有效",
            )
        )
    if decision == "answer" and not evidenceRefs:
        gaps.append(
            _gap(
                "MISSING_EVIDENCE_REF",
                "answer 题缺证据引用：来源不可追溯",
                "补 evidence_refs（指回仓库内可核产物）",
            )
        )
    for ref in evidenceRefs:
        source = sourceForRef(ref)
        if source is None:
            gaps.append(
                _gap(
                    "SOURCE_UNTRACEABLE",
                    f"证据引用 {ref} 无登记来源",
                    "补来源登记（产物路径 + 锚点）或改写引用",
                )
            )
        elif not source.anchorVerifiable:
            gaps.append(
                _gap(
                    "ANCHOR_NOT_VERIFIABLE",
                    f"证据引用 {ref} 的锚点在 {source.artifact} 里不可核：{source.note}",
                    "由真值提供锚点（页码/条款号），不得虚构",
                )
            )
    scopeDetail = _crossOrgScopeDetail(case)
    if scopeDetail is not None:
        gaps.append(
            _gap(
                "CROSS_ORG_SCOPE",
                scopeDetail,
                "业务裁定跨组织可见性（Q6），或改写期望值为该身份可见口径",
            )
        )
    return gaps


def gapRowsForCases(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """首批题目的缺件行（每题每缺件一行）。"""
    rows: list[dict[str, Any]] = []
    for case in cases:
        for gap in evaluateCaseGaps(case):
            rows.append(gap.toDict())
    return rows


def gapRowsForRoster(roster: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """名册中**未正式化候选题**的缺件行（每题一行，原因码并列）。

    候选题缺的是**同一组**固定字段：正式题号、期望真值、证据引用、审核凭据、业务签核。
    """
    rows: list[dict[str, Any]] = []
    for entry in roster:
        if not isinstance(entry, dict):
            continue
        caseId = str(entry.get("case_id") or "")
        if not caseId.startswith("CAND-"):
            continue
        codes = ";".join(CANDIDATE_GAP_CODES)
        details = (
            "名册候选题：未分配正式题号、未给期望真值、未给证据引用、"
            "未给审核凭据、未经业务签核"
        )
        domain = str(entry.get("domain") or "")
        domainDisputes = disputesForDomain(domain)
        rows.append(
            {
                "case_id": caseId,
                "domain": domain,
                "role": "",
                "org": "",
                "snapshot": "",
                "expected_decision": "",
                "expected_row_count": 0,
                "evidence_refs": "",
                "review_status": str(entry.get("review_status") or ""),
                "reviewer_ref": "",
                "gap_code": codes,
                "gap_detail": f"{details}；待补字段：{entry.get('missing_input') or '业务真值与审核凭据'}",
                "dispute_codes": ";".join(d.code for d in domainDisputes),
                "dispute_owner": ";".join(dict.fromkeys(d.owner for d in domainDisputes)),
                "owner": str(entry.get("owner") or ""),
                "required_to_close": "业务补真值与签核后分配正式 FUSION-xxx 题号",
            }
        )
    return rows


def precheckCases(cases: list[dict[str, Any]]) -> PrecheckReport:
    """候选预检：结构校验 + 缺件登记。

    ⚠️ **不代签**：``approvedCount`` 只统计 ``review_status=approved`` **且**
    ``reviewer_ref`` 非空的题；``candidate`` 一律不算批准。
    """
    report = PrecheckReport()
    validation = validateCases(cases)
    report.total = validation.total
    report.validCount = validation.validCount
    report.structuralIssues = [issue.toDict() for issue in validation.issues]
    report.byStatus = dict(validation.byStatus)

    for case in cases:
        if not isinstance(case, dict):
            continue
        status = str(case.get("review_status") or "")
        if isBusinessApproved(case):
            report.approvedCount += 1
        elif status == "candidate":
            report.candidateCount += 1
        elif status == "rejected":
            report.rejectedCount += 1
        for gap in evaluateCaseGaps(case):
            report.gaps.append(gap)
            report.byGapCode[gap.gapCode] = report.byGapCode.get(gap.gapCode, 0) + 1
    return report


def approvedCaseIds(cases: list[dict[str, Any]]) -> list[str]:
    """已批准题号（排序）；空集即「当前无业务批准」。"""
    return sorted(
        str(case.get("case_id"))
        for case in cases
        if isinstance(case, dict) and isBusinessApproved(case)
    )


def _canonicalJson(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fileSha256(path: str | Path) -> str:
    """文件 SHA-256（十六进制全量）。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def approvedSetSha256(cases: list[dict[str, Any]]) -> str:
    """已批准题集合的 SHA-256（逐题内容哈希排序后汇总）。

    - 空集合 ⇒ ``sha256("")``（**空集有确定的哈希**，不写 ``0``）；
    - 真值变更 ⇒ 内容哈希变 ⇒ 集合哈希变 ⇒ **必须出新版本**。
    """
    lines: list[str] = []
    for case in cases:
        if not isinstance(case, dict) or not isBusinessApproved(case):
            continue
        caseHash = hashlib.sha256(_canonicalJson(case).encode("utf-8")).hexdigest()
        lines.append(f"{case.get('case_id')}:{caseHash}")
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def buildApprovedManifest(
    cases: list[dict[str, Any]],
    *,
    roster: list[dict[str, Any]] | None = None,
    sourceFiles: dict[str, str] | None = None,
    generatedAt: str = "",
) -> dict[str, Any]:
    """带哈希的批准题快照（``approved-manifest.json`` 的内容）。

    **当前业务批准数为 0 ⇒ 快照是空集**（如实登记，不代签）。
    真值变更必须出新版本：本清单带 ``approvedSetSha256`` 与各源文件 SHA-256，
    比对哈希即可判定「版本是否变过」。
    """
    approved = approvedCaseIds(cases)
    approvedCases = [
        case
        for case in cases
        if isinstance(case, dict) and isBusinessApproved(case)
    ]
    approvedVersions = sorted(
        {f"{case.get('as_of')}|{case.get('snapshot')}" for case in approvedCases}
    )
    allVersions = sorted(
        {
            f"{case.get('as_of')}|{case.get('snapshot')}"
            for case in cases
            if isinstance(case, dict)
        }
    )
    precheck = precheckCases(cases)
    manifest: dict[str, Any] = {
        "contract": "fusion-case-v1",
        "kind": "approved-case-manifest",
        "generatedAt": generatedAt,
        "generator": "backend/scripts/eval/p1_09_review.py manifest",
        "dataVersion": {
            "approvedVersions": approvedVersions,
            "allCandidateVersions": allVersions,
            "note": "as_of + snapshot 决定期望值成立时点；真值变更必须出新版本。",
        },
        "gapSummary": {
            "gapCount": len(precheck.gaps),
            "byGapCode": dict(precheck.byGapCode),
            "structuralIssueCount": len(precheck.structuralIssues),
            "note": "缺件明细见 approval-gap.csv；candidate 一律不计批准。",
        },
        "approvedCount": len(approved),
        "approvedCaseIds": approved,
        "approvedCases": [
            {
                "case_id": case.get("case_id"),
                "domain": case.get("domain"),
                "expected_decision": case.get("expected_decision"),
                "expected_aggregate": aggregateText(case.get("expected_rows") or []),
                "evidence_refs": case.get("evidence_refs") or [],
                "review_status": case.get("review_status"),
                "reviewer_ref": case.get("reviewer_ref"),
                "sha256": hashlib.sha256(
                    _canonicalJson(case).encode("utf-8")
                ).hexdigest(),
            }
            for case in approvedCases
        ],
        "approvedSetSha256": approvedSetSha256(cases),
        "sourceFiles": dict(sourceFiles or {}),
        "candidatesPending": sum(
            1
            for entry in (roster or [])
            if isinstance(entry, dict) and str(entry.get("case_id") or "").startswith("CAND-")
        ),
        "note": (
            "仅登记**已有业务签核**的题目；candidate 一律不计批准。"
            "approvedCount=0 时本快照为空集（空集哈希 = sha256(空串)）。"
        ),
    }
    manifest["manifestSha256Note"] = (
        "哈希覆盖除 generatedAt 外的全部字段 ⇒ 同内容可复现；真值变更 ⇒ 哈希变 ⇒ 必须出新版本。"
    )
    manifest["manifestSha256"] = hashlib.sha256(
        _canonicalJson(
            {
                key: value
                for key, value in manifest.items()
                if key not in ("generatedAt", "manifestSha256")
            }
        ).encode("utf-8")
    ).hexdigest()
    return manifest
