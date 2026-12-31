"""A04.02 候选预检与**缺件表**（**不代签**）。

## 硬口径（A04.02）

> **仅接收已有业务签核，不自动补签。**

本模块**只读**：``review_status`` 与 ``reviewer_ref`` 是唯一签核来源，
代码**不会**把 ``candidate`` 改成 ``approved``、不会填 ``reviewer_ref``、
不会替业务裁定口径。缺批准 ⇒ 跑候选预检 ⇒ 输出缺件表。

## 缺件分类

- **结构缺陷**（``structuralIssues``）：题号重复 / 换名复制 / 缺必填字段 /
  非法枚举 / 负例带真值 / 读文件坏行 / 证据引用不可追溯 —— **阻塞**（退出码 1）；
- **业务缺件**（``gaps``）：缺业务签核 / 缺审核凭据 / 未绑定模型版本 /
  签核凭据不完整或已过期 / 样本变更使原签核失效 / 口径争议未裁定 /
  真值占位或待确认 / 锚点不可核 / 期望值超出身份可见范围 —— **记录并阻塞正式集合**，
  但**不算结构性失败**。

批准快照（带哈希）见 :mod:`scripts.eval.fusion.manifest`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.disputes import (
    disputesForCase,
    disputesForDomain,
    isDisputeResolved,
)
from scripts.eval.fusion.models import modelRefOf
from scripts.eval.fusion.schema import validateCases
from scripts.eval.fusion.scope import crossOrgScopeDetail
from scripts.eval.fusion.signing import (
    CREDENTIAL_EXPIRED,
    CREDENTIAL_MISSING_VALIDITY,
    SAMPLE_CHANGED,
    SAMPLE_MISSING_FINGERPRINT,
    SAMPLE_UNKNOWN_CURRENT,
    credentialMissingFields,
    credentialStatus,
    sampleBindingStatus,
)
from scripts.eval.fusion.sources import sourceForRef
from scripts.eval.fusion.truth_status import truthStatusOf

__all__ = [
    "GapItem",
    "PrecheckReport",
    "GAP_CODES",
    "CANDIDATE_GAP_CODES",
    "isBusinessApproved",
    "evaluateCaseGaps",
    "precheckCases",
    "gapRowsForCases",
    "gapRowsForRoster",
]

#: 缺件原因码（机器可读）。
GAP_CODES: tuple[str, ...] = (
    "NO_BUSINESS_APPROVAL",
    "NO_REVIEWER_EVIDENCE",
    "MODEL_REF_UNBOUND",
    "REVIEW_VALIDITY_MISSING",
    "REVIEW_CREDENTIAL_EXPIRED",
    "SAMPLE_FINGERPRINT_MISSING",
    "SAMPLE_CHANGED_INVALIDATES_SIGNATURE",
    "SAMPLE_FINGERPRINT_UNKNOWN",
    "DISPUTE_OPEN",
    "DISPUTE_LINKED",
    "DISPUTE_MENTIONED",
    "TRUTH_PLACEHOLDER",
    "TRUTH_RECONFIRM",
    "TRUTH_PENDING",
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
    "MISSING_MODEL_REF",
)

#: 真值状态 → 缺件原因码（登记册见 ``truth_status.py``）。
_TRUTH_STATUS_GAP = {
    "placeholder": (
        "TRUTH_PLACEHOLDER",
        "期望值为**占位**（审批册 §6.5：占位值不得签署）",
        "业务给出真值或驳回该题（占位值不得签署）",
    ),
    "reconfirm": (
        "TRUTH_RECONFIRM",
        "复用既有金标，**需确认仍然有效**（审批册 §5 Q9）",
        "业务确认该真值仍然有效",
    ),
    "pending": (
        "TRUTH_PENDING",
        "口径表述待业务确认（审批册 §3.2）",
        "业务确认口径表述",
    ),
}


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


class _GapFactory:
    """缺件条目工厂（把题目的公共字段摊平，避免重复构造）。"""

    def __init__(self, case: dict[str, Any]) -> None:
        self.case = case
        self.caseId = str(case.get("case_id") or "<missing-id>")
        self.identity = parseIdentity(str(case.get("identity_ref") or ""))
        self.expectedRows = case.get("expected_rows") or []
        self.evidenceRefs = [str(ref) for ref in (case.get("evidence_refs") or [])]
        self.status = str(case.get("review_status") or "")
        self.reviewer = str(case.get("reviewer_ref") or "").strip()
        self.decision = str(case.get("expected_decision") or "")
        self.owner = str(case.get("owner") or "")
        hits = disputesForCase(self.caseId)
        self.direct = [d for d, relation in hits if relation == "direct"]
        self.linked = [d for d, relation in hits if relation == "linked"]
        self.mentioned = [d for d, relation in hits if relation == "mentioned"]
        self.disputeCodes = ";".join(d.code for d in self.direct)
        self.disputeOwner = ";".join(
            dict.fromkeys(d.owner for d in (*self.direct, *self.linked, *self.mentioned))
        )

    def make(self, code: str, detail: str, required: str) -> GapItem:
        return GapItem(
            caseId=self.caseId,
            domain=str(self.case.get("domain") or ""),
            role=self.identity.role,
            org=self.identity.org,
            snapshot=str(self.case.get("snapshot") or ""),
            decision=self.decision,
            rowCount=len(self.expectedRows),
            evidenceRefs=";".join(self.evidenceRefs),
            reviewStatus=self.status,
            reviewerRef=self.reviewer,
            gapCode=code,
            gapDetail=detail,
            disputeCodes=self.disputeCodes,
            disputeOwner=self.disputeOwner,
            owner=self.owner,
            requiredToClose=required,
        )


def _approvalGaps(factory: _GapFactory) -> list[GapItem]:
    """签核类缺件（缺业务签核 / 缺审核凭据）。"""
    gaps: list[GapItem] = []
    if factory.status != "approved":
        gaps.append(
            factory.make(
                "NO_BUSINESS_APPROVAL",
                f"review_status={factory.status or '缺失'}：未经业务签核，不得计为批准",
                "业务签核（审批册第 3 节逐题表「审批」列 + 签核区）",
            )
        )
    if factory.status == "approved" and not factory.reviewer:
        gaps.append(
            factory.make(
                "NO_REVIEWER_EVIDENCE",
                "review_status=approved 但 reviewer_ref 为空：缺审核凭据",
                "填写 reviewer_ref（签核人凭据）",
            )
        )
    return gaps


def _disputeGaps(factory: _GapFactory) -> list[GapItem]:
    """口径争议类缺件（直接影响 / 连带 / 提及）；**已业务裁定的争议不再列缺件**。"""
    mapping = (
        ("DISPUTE_OPEN", factory.direct, "影响本题"),
        ("DISPUTE_LINKED", factory.linked, "连带影响本题"),
        ("DISPUTE_MENTIONED", factory.mentioned, "审批册问题文本提及本题"),
    )
    gaps: list[GapItem] = []
    for code, disputes, relation in mapping:
        for dispute in disputes:
            if isDisputeResolved(dispute.code):
                continue
            required = f"由 {dispute.owner} 裁定 {dispute.code}"
            if relation == "影响本题":
                required += " 并回写审批册"
            elif relation == "连带影响本题":
                required += "（本题期望随之复核）"
            gaps.append(
                factory.make(
                    code,
                    f"口径争议未裁定（{relation}）：{dispute.code} {dispute.title}",
                    required,
                )
            )
    return gaps


def _truthGaps(factory: _GapFactory) -> list[GapItem]:
    """真值类缺件（占位 / 复用待确认 / 口径待确认 / 来源真值待确认）。"""
    gaps: list[GapItem] = []
    status = truthStatusOf(factory.caseId)
    if status is not None:
        code, detail, required = _TRUTH_STATUS_GAP[status]
        gaps.append(factory.make(code, detail, required))
    for ref in factory.evidenceRefs:
        source = sourceForRef(ref)
        if source is None or not source.truthPending:
            continue
        gaps.append(
            factory.make(
                "TRUTH_PENDING",
                f"证据引用 {ref} 的来源真值仍待业务确认：{source.artifact}（{source.note}）",
                f"由业务确认 {source.artifact} 的真值口径",
            )
        )
    return gaps


def _sourceGaps(factory: _GapFactory) -> list[GapItem]:
    """来源类缺件（引用无登记来源 / 锚点不可核 / answer 题缺引用）。"""
    gaps: list[GapItem] = []
    if factory.decision == "answer" and not factory.evidenceRefs:
        gaps.append(
            factory.make(
                "MISSING_EVIDENCE_REF",
                "answer 题缺证据引用：来源不可追溯",
                "补 evidence_refs（指回仓库内可核产物）",
            )
        )
    for ref in factory.evidenceRefs:
        source = sourceForRef(ref)
        if source is None:
            gaps.append(
                factory.make(
                    "SOURCE_UNTRACEABLE",
                    f"证据引用 {ref} 无登记来源",
                    "补来源登记（产物路径 + 锚点）或改写引用",
                )
            )
        elif not source.anchorVerifiable:
            gaps.append(
                factory.make(
                    "ANCHOR_NOT_VERIFIABLE",
                    f"证据引用 {ref} 的锚点在 {source.artifact} 里不可核：{source.note}",
                    "由真值提供锚点（页码/条款号），不得虚构",
                )
            )
    return gaps


def _scopeGaps(factory: _GapFactory) -> list[GapItem]:
    """范围类缺件（期望值超出身份可见范围）。"""
    detail = crossOrgScopeDetail(factory.case)
    if detail is None:
        return []
    return [
        factory.make(
            "CROSS_ORG_SCOPE",
            detail,
            "业务裁定跨组织可见性（Q6），或改写期望值为该身份可见口径",
        )
    ]


def _modelGaps(factory: _GapFactory) -> list[GapItem]:
    """模型维度缺件（A04.01：签核必须绑定模型版本 —— 批次身份的一部分）。"""
    if modelRefOf(factory.case):
        return []
    return [
        factory.make(
            "MODEL_REF_UNBOUND",
            "未绑定模型版本（model_ref 为空）：签核结论无法归属到具体模型",
            "绑定 model_ref（本批次使用的模型版本标识），由发版/运行侧声明",
        )
    ]


def _signingGaps(
    factory: _GapFactory, *, today: str, sampleFingerprint: str | None
) -> list[GapItem]:
    """签核有效性缺件（A04.03：过期凭据 / 样本变更使原签核失效）。"""
    gaps: list[GapItem] = []
    credential = credentialStatus(factory.case, today=today)
    if credential == CREDENTIAL_MISSING_VALIDITY:
        missing = ",".join(credentialMissingFields(factory.case))
        gaps.append(
            factory.make(
                "REVIEW_VALIDITY_MISSING",
                f"已签核但签核凭据不完整（缺 {missing}）：有效期/签核日期/模型绑定/样本指纹齐备才可进正式集",
                f"业务补齐签核凭据字段（{missing}）",
            )
        )
    elif credential == CREDENTIAL_EXPIRED:
        gaps.append(
            factory.make(
                "REVIEW_CREDENTIAL_EXPIRED",
                f"签核有效期已过（review_valid_until={factory.case.get('review_valid_until')}，今天 {today or '未知'}）",
                "业务重新签核（出具新的 reviewer_ref / 签核日期 / 有效期）",
            )
        )
    sample = sampleBindingStatus(factory.case, sampleFingerprint)
    if sample == SAMPLE_MISSING_FINGERPRINT:
        gaps.append(
            factory.make(
                "SAMPLE_FINGERPRINT_MISSING",
                "已签核但未记录样本指纹（signed_fixture_sha256 为空）：无法判断样本是否变更",
                "补记签核时的样本指纹（夹具内容 SHA-256）",
            )
        )
    elif sample == SAMPLE_CHANGED:
        gaps.append(
            factory.make(
                "SAMPLE_CHANGED_INVALIDATES_SIGNATURE",
                f"样本指纹已变（原签核 {factory.case.get('signed_fixture_sha256')} ≠ 当前 {sampleFingerprint}）"
                "⇒ 原签核不再适用",
                "按新样本重新签核（旧签核不得复用）",
            )
        )
    elif sample == SAMPLE_UNKNOWN_CURRENT:
        gaps.append(
            factory.make(
                "SAMPLE_FINGERPRINT_UNKNOWN",
                "取不到当前样本指纹（unknown，不当「一致」）：无法核验签核是否仍适用",
                "恢复样本指纹来源后重跑核验",
            )
        )
    return gaps


def evaluateCaseGaps(
    case: dict[str, Any],
    *,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> list[GapItem]:
    """单题缺件清单（**不代签**）。

    ``today`` / ``sampleFingerprint`` 用于 A04.03 的**凭据有效期**与
    **样本变更**判定；缺省不传 ⇒ 这两类判定返回「不适用」，不产生缺件。
    """
    if not isinstance(case, dict):
        return []
    factory = _GapFactory(case)
    gaps: list[GapItem] = []
    gaps.extend(_approvalGaps(factory))
    gaps.extend(_modelGaps(factory))
    gaps.extend(_disputeGaps(factory))
    gaps.extend(_truthGaps(factory))
    gaps.extend(_sourceGaps(factory))
    gaps.extend(_scopeGaps(factory))
    gaps.extend(_signingGaps(factory, today=today, sampleFingerprint=sampleFingerprint))
    return gaps


def gapRowsForCases(
    cases: list[dict[str, Any]],
    *,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> list[dict[str, Any]]:
    """首批题目的缺件行（每题每缺件一行）。"""
    rows: list[dict[str, Any]] = []
    for case in cases:
        for gap in evaluateCaseGaps(
            case, today=today, sampleFingerprint=sampleFingerprint
        ):
            rows.append(gap.toDict())
    return rows


def gapRowsForRoster(roster: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """名册中**未正式化候选题**的缺件行（每题一行，原因码并列）。"""
    rows: list[dict[str, Any]] = []
    for entry in roster:
        if not isinstance(entry, dict):
            continue
        caseId = str(entry.get("case_id") or "")
        if not caseId.startswith("CAND-"):
            continue
        domain = str(entry.get("domain") or "")
        domainDisputes = disputesForDomain(domain)
        details = (
            "名册候选题：未分配正式题号、未给期望真值、未给证据引用、"
            "未给审核凭据、未绑定模型版本、未经业务签核"
        )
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
                "gap_code": ";".join(CANDIDATE_GAP_CODES),
                "gap_detail": f"{details}；待补字段：{entry.get('missing_input') or '业务真值与审核凭据'}",
                "dispute_codes": ";".join(d.code for d in domainDisputes),
                "dispute_owner": ";".join(dict.fromkeys(d.owner for d in domainDisputes)),
                "owner": str(entry.get("owner") or ""),
                "required_to_close": "业务补真值与签核后分配正式 FUSION-xxx 题号",
            }
        )
    return rows


def precheckCases(
    cases: list[dict[str, Any]],
    *,
    readErrors: list[str] | None = None,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> PrecheckReport:
    """候选预检：结构校验 + 缺件登记。

    ⚠️ **不代签**：``approvedCount`` 只统计 ``review_status=approved`` **且**
    ``reviewer_ref`` 非空的题；``candidate`` 一律不算批准。

    ``readErrors``（坏 JSON 行）计入结构缺陷 ⇒ **不得静默丢行**。
    ``today`` / ``sampleFingerprint`` 供签核凭据与样本变更判定（A04.03）。
    """
    report = PrecheckReport()
    validation = validateCases(cases)
    report.total = validation.total
    report.validCount = validation.validCount
    report.structuralIssues = [issue.toDict() for issue in validation.issues]
    report.byStatus = dict(validation.byStatus)
    for message in readErrors or []:
        report.structuralIssues.append(
            {
                "line": 0,
                "caseId": "<bad-json>",
                "code": "BAD_JSON_LINE",
                "detail": message,
            }
        )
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
        for gap in evaluateCaseGaps(
            case, today=today, sampleFingerprint=sampleFingerprint
        ):
            report.gaps.append(gap)
            report.byGapCode[gap.gapCode] = report.byGapCode.get(gap.gapCode, 0) + 1
    return report
