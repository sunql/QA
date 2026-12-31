"""V1.5 INT-03.T02 名册校验（逐题绑定 + 未绑定项 + 12 项争议处置；**不代签**）。

## 本模块解决什么

任务书 INT-03.T02 要求「重跑题库预检：**逐题绑定时点、角色、批准人、预期行、
证据、模型及配置版本**，清理未绑定项，逐条处置 12 项争议」。

V1.4 A04 的 :mod:`scripts.eval.fusion.approval` 已经能登记**缺件**（原因码 +
争议责任人），但它回答的是「这道题缺什么」，**没有回答**「这道题绑定了什么」——
⇒ 缺件表是负向清单，逐题绑定表是正向清单。两者必须都在，否则「清理未绑定项」
这一步没有可核对的输入。

本模块产出三张表：

| 表 | 内容 |
|---|---|
| **逐题绑定表**（``bindingRows``） | 每题 7 个维度的绑定状态 + 缺件码 + 争议码/责任人 |
| **未绑定项清理表**（``unboundRows``） | 只含未 ``bound`` 的题 + 逐维度处置建议 |
| **争议处置表**（``disputeDispositionRows``） | Q1～Q12 逐条：影响题号、责任人、阻塞题数、关闭条件 |

## 七个绑定维度

| 维度 | 绑定判定 |
|---|---|
| ``as_of`` | 时点存在且为 ``YYYY-MM-DD`` |
| ``role`` | ``identity_ref`` 能解析出非空角色 |
| ``approver`` | **业务已签核**（``review_status=approved`` **且** ``reviewer_ref`` 非空） |
| ``expected_rows`` | ``answer`` 题有期望行；``deny`` 题**必须为空**（契约） |
| ``evidence`` | ``answer`` 题有引用**且每条引用都能在来源登记册查到** |
| ``model`` | ``model_ref`` 非空（绑定到具体模型版本） |
| ``config_version`` | ``snapshot`` 非空 **且** 样本指纹绑定状态为 ``matched``（签的是当前样本） |

## 硬纪律

- **不代签**：本模块只读、只判定；不写 ``review_status``、不填 ``reviewer_ref``、
  不补 ``model_ref``、不裁定任何口径争议。
- **unknown 不写 0**：维度取不到 ⇒ 该维度 ``unbound``（不是「没有这个维度」）。
- **争议只登记**：12 项争议的处置表只给**责任人与关闭条件**，「已裁定」由业务回写。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.association import parseIdentity
from scripts.eval.fusion.disputes import (
    DISPUTES,
    disputeResolutionOf,
    disputesForCase,
)
from scripts.eval.fusion.models import modelRefOf
from scripts.eval.fusion.schema import normalizeQuestion
from scripts.eval.fusion.signing import (
    CREDENTIAL_VALID,
    SAMPLE_MATCHED,
    credentialStatus,
    sampleBindingStatus,
)
from scripts.eval.fusion.sources import sourceForRef

__all__ = [
    "BINDING_DIMENSIONS",
    "BINDING_BOUND",
    "BINDING_PARTIAL",
    "BINDING_UNBOUND",
    "BindingRow",
    "DisputeDisposition",
    "bindingRows",
    "unboundRows",
    "disputeDispositionRows",
    "rosterCheckSummary",
]

#: 逐题绑定的七个维度（顺序固定 ⇒ 产出可复现）。
BINDING_DIMENSIONS: tuple[str, ...] = (
    "as_of",
    "role",
    "approver",
    "expected_rows",
    "evidence",
    "model",
    "config_version",
)

BINDING_BOUND = "bound"
BINDING_PARTIAL = "partial"
BINDING_UNBOUND = "unbound"

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _isBound(text: str) -> bool:
    return bool(str(text or "").strip())


@dataclass(frozen=True)
class BindingRow:
    """一题的绑定状态（不可变）。"""

    caseId: str
    domain: str
    reviewStatus: str
    asOf: str
    role: str
    org: str
    approver: str
    expectedRowCount: int
    evidenceRefs: tuple[str, ...]
    modelRef: str
    snapshot: str
    boundDimensions: tuple[str, ...]
    unboundDimensions: tuple[str, ...]
    bindingStatus: str
    gapCodes: tuple[str, ...]
    disputeCodes: tuple[str, ...]
    disputeOwner: str
    owner: str
    requiredToClose: str

    def toDict(self) -> dict[str, Any]:
        return {
            "case_id": self.caseId,
            "domain": self.domain,
            "review_status": self.reviewStatus,
            "as_of": self.asOf,
            "role": self.role,
            "org": self.org,
            "approver": self.approver,
            "expected_row_count": self.expectedRowCount,
            "evidence_refs": ";".join(self.evidenceRefs),
            "model_ref": self.modelRef,
            "snapshot": self.snapshot,
            "bound_dimensions": ";".join(self.boundDimensions),
            "unbound_dimensions": ";".join(self.unboundDimensions),
            "binding_status": self.bindingStatus,
            "gap_codes": ";".join(self.gapCodes),
            "dispute_codes": ";".join(self.disputeCodes),
            "dispute_owner": self.disputeOwner,
            "owner": self.owner,
            "required_to_close": self.requiredToClose,
        }


@dataclass(frozen=True)
class DisputeDisposition:
    """一条口径争议的处置登记（**只登记，不裁定**）。"""

    code: str
    title: str
    owner: str
    affectedCases: tuple[str, ...]
    blockedCaseCount: int
    status: str
    requiredToClose: str
    note: str = ""
    ruling: str = ""

    def toDict(self) -> dict[str, Any]:
        return {
            "dispute_code": self.code,
            "title": self.title,
            "owner": self.owner,
            "affected_case_count": len(self.affectedCases),
            "affected_cases": ";".join(self.affectedCases),
            "blocked_case_count": self.blockedCaseCount,
            "status": self.status,
            "required_to_close": self.requiredToClose,
            "note": self.note,
            "ruling": self.ruling,
        }


def _dimensionStatus(
    case: dict[str, Any],
    *,
    today: str,
    sampleFingerprint: str | None,
) -> tuple[dict[str, bool], tuple[str, ...]]:
    """逐维度绑定判定（返回 ``{维度: 是否绑定}`` 与证据引用列表）。"""
    identity = parseIdentity(str(case.get("identity_ref") or ""))
    decision = str(case.get("expected_decision") or "")
    expectedRows = case.get("expected_rows") or []
    evidenceRefs = tuple(
        str(ref) for ref in (case.get("evidence_refs") or []) if str(ref).strip()
    )
    asOf = str(case.get("as_of") or "").strip()

    evidenceBound = bool(evidenceRefs) and all(
        sourceForRef(ref) is not None for ref in evidenceRefs
    ) if decision != "deny" else not evidenceRefs

    statuses = {
        "as_of": bool(_ISO_DATE_RE.match(asOf)),
        "role": _isBound(identity.role),
        "approver": isBusinessApproved(case),
        "expected_rows": bool(expectedRows) if decision != "deny" else not expectedRows,
        "evidence": evidenceBound,
        "model": _isBound(modelRefOf(case)),
        "config_version": _isBound(str(case.get("snapshot") or ""))
        and sampleBindingStatus(case, sampleFingerprint) == SAMPLE_MATCHED
        and credentialStatus(case, today=today) == CREDENTIAL_VALID,
    }
    return statuses, evidenceRefs


def _bindingStatus(statuses: dict[str, bool]) -> str:
    """整体绑定状态：全绑 = bound；部分绑 = partial；全不绑 = unbound。"""
    bound = sum(1 for value in statuses.values() if value)
    if bound == len(statuses):
        return BINDING_BOUND
    if bound == 0:
        return BINDING_UNBOUND
    return BINDING_PARTIAL


def _requiredToClose(
    case: dict[str, Any], unbound: tuple[str, ...], gapCodes: tuple[str, ...]
) -> str:
    """未绑定项的处置建议（**按维度给责任动作**，不代为补齐）。"""
    if not unbound:
        return ""
    actions: list[str] = []
    for dimension in unbound:
        if dimension == "as_of":
            actions.append("业务确认数据时点（as_of）")
        elif dimension == "role":
            actions.append("补执行身份（identity_ref 的角色）")
        elif dimension == "approver":
            actions.append("业务签核并出具 reviewer_ref")
        elif dimension == "expected_rows":
            actions.append("补期望结果集（单位/粒度必填）")
        elif dimension == "evidence":
            actions.append("补可追溯的证据引用（登记来源 + 可核锚点）")
        elif dimension == "model":
            actions.append("绑定 model_ref（本批使用的模型版本）")
        elif dimension == "config_version":
            actions.append("按当前样本重新签核（记录 signed_fixture_sha256）")
    if gapCodes:
        actions.append(f"关闭缺件：{';'.join(gapCodes)}")
    return "；".join(actions)


def bindingRows(
    cases: list[dict[str, Any]],
    *,
    today: str = "",
    sampleFingerprint: str | None = None,
) -> list[BindingRow]:
    """逐题绑定表（按题库原序）。"""
    rows: list[BindingRow] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        caseId = str(case.get("case_id") or "<missing-id>")
        statuses, evidenceRefs = _dimensionStatus(
            case, today=today, sampleFingerprint=sampleFingerprint
        )
        bound = tuple(name for name in BINDING_DIMENSIONS if statuses[name])
        unbound = tuple(name for name in BINDING_DIMENSIONS if not statuses[name])
        gaps = evaluateCaseGaps(
            case, today=today, sampleFingerprint=sampleFingerprint
        )
        gapCodes = tuple(sorted({gap.gapCode for gap in gaps}))
        hits = disputesForCase(caseId)
        disputeCodes = tuple(dispute.code for dispute, _relation in hits)
        disputeOwner = ";".join(
            dict.fromkeys(dispute.owner for dispute, _relation in hits)
        )
        rows.append(
            BindingRow(
                caseId=caseId,
                domain=str(case.get("domain") or ""),
                reviewStatus=str(case.get("review_status") or ""),
                asOf=str(case.get("as_of") or ""),
                role=parseIdentity(str(case.get("identity_ref") or "")).role,
                org=parseIdentity(str(case.get("identity_ref") or "")).org,
                approver=str(case.get("reviewer_ref") or ""),
                expectedRowCount=len(case.get("expected_rows") or []),
                evidenceRefs=evidenceRefs,
                modelRef=modelRefOf(case),
                snapshot=str(case.get("snapshot") or ""),
                boundDimensions=bound,
                unboundDimensions=unbound,
                bindingStatus=_bindingStatus(statuses),
                gapCodes=gapCodes,
                disputeCodes=disputeCodes,
                disputeOwner=disputeOwner,
                owner=str(case.get("owner") or ""),
                requiredToClose=_requiredToClose(case, unbound, gapCodes),
            )
        )
    return rows


def unboundRows(rows: list[BindingRow]) -> list[BindingRow]:
    """未绑定项清理表：只保留 ``binding_status != bound`` 的题（原序）。"""
    return [row for row in rows if row.bindingStatus != BINDING_BOUND]


def disputeDispositionRows(
    cases: list[dict[str, Any]] | None = None,
) -> list[DisputeDisposition]:
    """12 项口径争议的逐条处置登记（**不裁定**）。

    ``cases`` 给出当前题库时，会统计每条争议**实际阻塞**的题数（该争议影响面
    与题库题号的交集）；未给题库 ⇒ ``blocked_case_count`` 记 ``-1``（unknown）。
    """
    known: set[str] | None = None
    if cases is not None:
        known = {
            str(case.get("case_id") or "")
            for case in cases
            if isinstance(case, dict)
        }
    rows: list[DisputeDisposition] = []
    for dispute in DISPUTES:
        affected = dispute.affectedCases()
        blocked = (
            -1
            if known is None
            else len([caseId for caseId in affected if caseId in known])
        )
        resolution = disputeResolutionOf(dispute.code)
        if resolution is not None:
            status = "已裁定"
            requiredToClose = f"已裁定：{resolution.decidedBy} {resolution.decidedAt}"
            ruling = resolution.ruling
        else:
            status = "未裁定"
            requiredToClose = f"由 {dispute.owner} 裁定并回写审批册"
            ruling = ""
        rows.append(
            DisputeDisposition(
                code=dispute.code,
                title=dispute.title,
                owner=dispute.owner,
                affectedCases=affected,
                blockedCaseCount=blocked,
                status=status,
                requiredToClose=requiredToClose,
                note=dispute.impact,
                ruling=ruling,
            )
        )
    return rows


def rosterCheckSummary(
    rows: list[BindingRow], disputes: list[DisputeDisposition]
) -> dict[str, Any]:
    """名册校验汇总（**分母为 0 ⇒ unknown，不写 0**）。"""
    byStatus: dict[str, int] = {}
    byDimension: dict[str, int] = {}
    for row in rows:
        byStatus[row.bindingStatus] = byStatus.get(row.bindingStatus, 0) + 1
        for dimension in row.unboundDimensions:
            byDimension[dimension] = byDimension.get(dimension, 0) + 1
    return {
        "total": len(rows),
        "bound": byStatus.get(BINDING_BOUND, 0),
        "partial": byStatus.get(BINDING_PARTIAL, 0),
        "unbound": byStatus.get(BINDING_UNBOUND, 0),
        "byBindingStatus": byStatus,
        "unboundByDimension": byDimension,
        "disputeCount": len(disputes),
        "disputeOpenCount": len(
            [row for row in disputes if row.status == "未裁定"]
        ),
        "officialReady": byStatus.get(BINDING_BOUND, 0),
        "note": (
            "绑定状态只反映**已登记**的事实；不代签、不裁定口径争议。"
            "officialReady=0 ⇒ 正式集合仍阻塞。"
        ),
    }


def normalizeForCompare(case: dict[str, Any]) -> str:
    """题面归一（用于「换名复制」复核；与 :func:`normalizeQuestion` 同源）。"""
    return normalizeQuestion(str(case.get("question") or ""))
