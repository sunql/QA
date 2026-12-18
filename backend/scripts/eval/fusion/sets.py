"""A04.03 **预跑集**与**正式计分集**（分离产出；不代签）。

## 两个集合的区别（V1.4 硬口径）

| | 预跑集（``prerun``） | 正式计分集（``official``） |
|---|---|---|
| 来源 | 候选题（``review_status=candidate``） | **业务已签核**题 |
| 门槛 | 结构有效（无重复题号 / 坏行） | 已签核 ∧ 凭据未过期 ∧ 样本指纹一致 ∧ 模型版本属本批 ∧ **无未决缺件** |
| 用途 | A05 候选预跑、回归冒烟 | G2 正式评分（40 题 × 4 模式 = 160 条） |
| 产出 | ``prerun-set.csv`` | ``official-set.json``（当前为空集） |

⚠️ **两个集合必须分开**：预跑集永远**不得**被当成正式结论
（``official=false`` + 空批准集 ⇒ 评分器 ``EMPTY_DENOMINATOR`` 阻塞，见
:mod:`scripts.eval.fusion.scoring`）。

## 「不进正式集」的原因码

| 原因码 | 含义 |
|---|---|
| ``not_approved`` | 未经业务签核（``review_status != approved``） |
| ``credential_missing_validity`` | 已签核但缺有效期 / 签核日期 / 模型绑定 / 样本指纹 |
| ``credential_expired`` | 签核有效期已过 |
| ``sample_fingerprint_missing`` | 已签核但未记录样本指纹 |
| ``sample_changed`` | 样本指纹已变 ⇒ **原签核失效** |
| ``sample_unknown_current`` | 取不到当前样本指纹（**unknown**，不放行也不判失效） |
| ``model_not_in_batch`` | 题目的 ``model_ref`` 不在本批次模型版本内（⇒ 需换批次） |
| ``open_gaps`` | 仍有未决缺件（未决口径 / 锚点不可核 / 真值待确认 …） |
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from scripts.eval.fusion.action_scope import classifyCase
from scripts.eval.fusion.approval import evaluateCaseGaps, isBusinessApproved
from scripts.eval.fusion.hashing import canonicalJson
from scripts.eval.fusion.models import modelRefOf
from scripts.eval.fusion.signing import (
    CREDENTIAL_EXPIRED,
    CREDENTIAL_MISSING_VALIDITY,
    CREDENTIAL_VALID,
    SAMPLE_CHANGED,
    SAMPLE_MATCHED,
    SAMPLE_MISSING_FINGERPRINT,
    SAMPLE_UNKNOWN_CURRENT,
    credentialStatus,
    sampleBindingStatus,
)

__all__ = [
    "SetEntry",
    "PrerunSet",
    "OfficialSet",
    "buildPrerunSet",
    "buildOfficialSet",
    "setSha256",
]

#: 场景置备类题目：题面只读，但需要外部夹具把状态准备好（不阻塞预跑）。
_STATE_SETUP = "state_setup"


@dataclass(frozen=True)
class SetEntry:
    """集合里的一行（题号 + 结论 + 原因）。"""

    caseId: str
    domain: str
    reviewStatus: str
    executionKind: str
    modelRef: str
    eligible: bool
    reason: str
    gapCodes: tuple[str, ...] = ()

    def toDict(self) -> dict[str, Any]:
        return {
            "case_id": self.caseId,
            "domain": self.domain,
            "review_status": self.reviewStatus,
            "execution_kind": self.executionKind,
            "model_ref": self.modelRef,
            "eligible": self.eligible,
            "reason": self.reason,
            "gap_codes": ";".join(self.gapCodes),
        }


@dataclass
class PrerunSet:
    """候选预跑集（**不是**正式结论）。"""

    entries: list[SetEntry] = field(default_factory=list)

    @property
    def caseIds(self) -> list[str]:
        return [entry.caseId for entry in self.entries]

    def toDict(self) -> dict[str, Any]:
        return {
            "kind": "prerun-set",
            "official": False,
            "count": len(self.entries),
            "caseIds": self.caseIds,
            "setSha256": setSha256(self.entries),
            "entries": [entry.toDict() for entry in self.entries],
            "note": (
                "候选预跑集：可用于 A05 候选预跑 / 回归冒烟；"
                "**不得**作为正式评分结论（评分器只评业务已签核题）。"
            ),
        }


@dataclass
class OfficialSet:
    """正式计分集（业务已签核 ∧ 无未决缺件）。"""

    entries: list[SetEntry] = field(default_factory=list)
    excluded: list[SetEntry] = field(default_factory=list)

    @property
    def caseIds(self) -> list[str]:
        return [entry.caseId for entry in self.entries]

    def toDict(self) -> dict[str, Any]:
        return {
            "kind": "official-case-set",
            "official": True,
            "count": len(self.entries),
            "caseIds": self.caseIds,
            "setSha256": setSha256(self.entries),
            "entries": [entry.toDict() for entry in self.entries],
            "excludedCount": len(self.excluded),
            "excluded": [entry.toDict() for entry in self.excluded],
            "note": (
                "正式计分集：仅含业务已签核、凭据有效、样本指纹一致、"
                "模型版本属本批次且无未决缺件的题。空集 ⇒ 正式评分阻塞。"
            ),
        }


def setSha256(entries: list[SetEntry]) -> str:
    """集合指纹（题号 + 内容哈希排序后汇总；空集 = ``sha256(空串)``）。"""
    lines = sorted(
        f"{entry.caseId}:{hashlib.sha256(canonicalJson(entry.toDict()).encode('utf-8')).hexdigest()}"
        for entry in entries
    )
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _entry(
    case: dict[str, Any], *, eligible: bool, reason: str, gapCodes: tuple[str, ...]
) -> SetEntry:
    return SetEntry(
        caseId=str(case.get("case_id") or ""),
        domain=str(case.get("domain") or ""),
        reviewStatus=str(case.get("review_status") or ""),
        executionKind=classifyCase(case).kind,
        modelRef=modelRefOf(case),
        eligible=eligible,
        reason=reason,
        gapCodes=gapCodes,
    )


def buildPrerunSet(cases: list[dict[str, Any]]) -> PrerunSet:
    """候选预跑集：结构有效的题都可预跑（缺件只登记，不阻塞预跑）。"""
    result = PrerunSet()
    seen: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            continue
        caseId = str(case.get("case_id") or "")
        if caseId in seen:
            # 重复题号是**结构缺陷** ⇒ 不进预跑集（不扩充分母）。
            continue
        seen.add(caseId)
        gapCodes = tuple(sorted({gap.gapCode for gap in evaluateCaseGaps(case)}))
        result.entries.append(
            _entry(
                case,
                eligible=True,
                reason="candidate_pre_run",
                gapCodes=gapCodes,
            )
        )
    return result


def _officialReason(
    case: dict[str, Any],
    *,
    today: str,
    fingerprint: str | None,
    batchModelRefs: tuple[str, ...],
) -> str:
    """该题不进正式集的原因（空串 ⇒ 可进）。"""
    if not isBusinessApproved(case):
        return "not_approved"
    credential = credentialStatus(case, today=today)
    if credential == CREDENTIAL_MISSING_VALIDITY:
        return "credential_missing_validity"
    if credential == CREDENTIAL_EXPIRED:
        return "credential_expired"
    if credential != CREDENTIAL_VALID:
        return "credential_missing_validity"
    sample = sampleBindingStatus(case, fingerprint)
    if sample == SAMPLE_MISSING_FINGERPRINT:
        return "sample_fingerprint_missing"
    if sample == SAMPLE_CHANGED:
        return "sample_changed"
    if sample == SAMPLE_UNKNOWN_CURRENT:
        return "sample_unknown_current"
    if sample != SAMPLE_MATCHED:
        return "sample_fingerprint_missing"
    modelRef = modelRefOf(case)
    if batchModelRefs and modelRef not in batchModelRefs:
        return "model_not_in_batch"
    if evaluateCaseGaps(case, today=today, sampleFingerprint=fingerprint):
        return "open_gaps"
    return ""


def buildOfficialSet(
    cases: list[dict[str, Any]],
    *,
    today: str,
    fingerprint: str | None,
    batchModelRefs: tuple[str, ...] = (),
) -> OfficialSet:
    """正式计分集：已签核 ∧ 凭据有效 ∧ 样本一致 ∧ 模型属本批 ∧ 无未决缺件。"""
    result = OfficialSet()
    for case in cases:
        if not isinstance(case, dict):
            continue
        gapCodes = tuple(sorted({gap.gapCode for gap in evaluateCaseGaps(case, today=today, sampleFingerprint=fingerprint)}))
        reason = _officialReason(
            case,
            today=today,
            fingerprint=fingerprint,
            batchModelRefs=batchModelRefs,
        )
        entry = _entry(
            case,
            eligible=not reason,
            reason=reason or "approved_and_clean",
            gapCodes=gapCodes,
        )
        if reason:
            result.excluded.append(entry)
        else:
            result.entries.append(entry)
    return result
