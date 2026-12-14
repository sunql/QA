"""结论 ↔ 证据 绑定服务（P1-03.T04 第二批）。

任务书完成判据：*一个结论可多证据，一条证据可供多个结论，**伪造或未知引用不可
绑定***。

本模块是那三条里**唯一需要写代码**的一条（「多对多」由 0211 的关联表承载，
「多证据/多结论」由关联表的行承载）：

| 判据 | 本模块的落点 |
|---|---|
| 一个结论可多证据 | 同一 ``claim_id`` 可绑多条 ``claim_evidence`` |
| 一条证据可供多个结论 | 同一 ``evidence_id`` 可被多个结论绑定 |
| **未知引用不可绑定** | 结论/证据**不存在** ⇒ 拒绝（``CLAIM_NOT_FOUND`` / ``EVIDENCE_NOT_FOUND``） |
| **伪造引用不可绑定** | ① 角色与证据**来源类型**不相容 ⇒ 拒绝；② 跨页出处（WIKI_PAGE 证据的 page ≠ 结论的 page）⇒ 拒绝；③ 出处证据**没有内容哈希** ⇒ 拒绝（无法校验） |

⚠️ **兼容双读**：``Evidence.claim_id`` 保留（旧读者照旧）；本表是权威的多对多
关系。绑定**不**改写 ``claim_id``（那会破坏「一个证据的主结论」语义）。

幂等：同一对 (claim, evidence) 重复绑定 ⇒ **不报错、不重复写**（返回既有行）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError
from app.domain.wiki_models import ClaimEvidence, Evidence, KnowledgeClaim

__all__ = [
    "BINDING_ROLES",
    "BINDING_ROLE_DERIVED_FROM",
    "BINDING_ROLE_QUANTIFIES",
    "BINDING_ROLE_SUPPORTS",
    "ClaimEvidenceBindingError",
    "bindClaimEvidence",
    "listEvidencesForClaim",
    "listClaimsForEvidence",
]

#: 该证据**支持**该结论（最弱的关系，任意来源类型都可以）。
BINDING_ROLE_SUPPORTS = "SUPPORTS"
#: 该证据为该结论给出**数值 / 口径**（只接受数值型来源）。
BINDING_ROLE_QUANTIFIES = "QUANTIFIES"
#: 该证据是该结论的**原文出处**（只接受文档 / wiki 页来源）。
BINDING_ROLE_DERIVED_FROM = "DERIVED_FROM"

BINDING_ROLES = (
    BINDING_ROLE_SUPPORTS,
    BINDING_ROLE_QUANTIFIES,
    BINDING_ROLE_DERIVED_FROM,
)

#: 证据来源类型（与 ``evidence_record_service`` / wiki 学习链一致）。
_SOURCE_TYPE_SQL_QUERY = "SQL_QUERY"
_SOURCE_TYPE_METRIC_RESULT = "METRIC_RESULT"
_SOURCE_TYPE_WIKI_PAGE = "WIKI_PAGE"

#: 角色 → 允许的来源类型（``None`` = 任意）。
_ROLE_ALLOWED_SOURCES: dict[str, frozenset[str] | None] = {
    BINDING_ROLE_SUPPORTS: None,
    BINDING_ROLE_QUANTIFIES: frozenset(
        {_SOURCE_TYPE_SQL_QUERY, _SOURCE_TYPE_METRIC_RESULT}
    ),
    BINDING_ROLE_DERIVED_FROM: frozenset({_SOURCE_TYPE_WIKI_PAGE}),
}

# 拒绝原因码（稳定契约，便于上游按码分流）。
_REASON_CLAIM_NOT_FOUND = "CLAIM_NOT_FOUND"
_REASON_EVIDENCE_NOT_FOUND = "EVIDENCE_NOT_FOUND"
_REASON_UNKNOWN_ROLE = "UNKNOWN_ROLE"
_REASON_ROLE_SOURCE_INCOMPATIBLE = "ROLE_SOURCE_INCOMPATIBLE"
_REASON_CROSS_PAGE_REFERENCE = "CROSS_PAGE_REFERENCE"
_REASON_UNVERIFIABLE_ORIGIN = "UNVERIFIABLE_ORIGIN"
_REASON_ROLE_CONFLICT = "ROLE_CONFLICT"


class ClaimEvidenceBindingError(ValidationError):
    """绑定被拒（未知引用 / 伪造引用 / 角色不相容）。"""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class BindingResult:
    """一次绑定的结果（不可变）。"""

    binding: ClaimEvidence
    #: True = 本次**新建**；False = 已有（幂等）。
    created: bool


async def bindClaimEvidence(
    session: AsyncSession,
    *,
    claimId: int,
    evidenceId: int,
    role: str,
) -> BindingResult:
    """把一条证据绑到一个结论上（**幂等** + **拒绝伪造/未知引用**）。

    校验顺序（先查存在，再查相容）：

    1. 角色必须是已定义角色之一；
    2. 结论必须存在（未知引用 ⇒ 拒）；
    3. 证据必须存在（未知引用 ⇒ 拒）；
    4. 角色的允许来源类型必须包含该证据的 ``source_type``（不相容 ⇒ 拒）；
    5. ``DERIVED_FROM``：证据的页（``source_id``）必须等于结论的 ``page_id``
       （跨页出处 = 伪造 ⇒ 拒）；且证据必须有 ``content_hash``
       （没有哈希 ⇒ 无法校验出处 ⇒ 拒）。
    """
    if role not in BINDING_ROLES:
        raise ClaimEvidenceBindingError(
            _REASON_UNKNOWN_ROLE,
            f"未知的绑定角色：{role}（允许：{', '.join(BINDING_ROLES)}）",
        )

    claim = (
        await session.execute(
            select(KnowledgeClaim).where(KnowledgeClaim.id == claimId)
        )
    ).scalar_one_or_none()
    if claim is None:
        raise ClaimEvidenceBindingError(
            _REASON_CLAIM_NOT_FOUND, f"结论不存在：id={claimId}"
        )

    evidence = (
        await session.execute(
            select(Evidence).where(Evidence.id == evidenceId)
        )
    ).scalar_one_or_none()
    if evidence is None:
        raise ClaimEvidenceBindingError(
            _REASON_EVIDENCE_NOT_FOUND, f"证据不存在：id={evidenceId}"
        )

    allowedSources = _ROLE_ALLOWED_SOURCES[role]
    if (
        allowedSources is not None
        and evidence.source_type not in allowedSources
    ):
        raise ClaimEvidenceBindingError(
            _REASON_ROLE_SOURCE_INCOMPATIBLE,
            (
                f"角色 {role} 不接受来源类型 {evidence.source_type}"
                f"（允许：{', '.join(sorted(allowedSources))}）"
            ),
        )

    if role == BINDING_ROLE_DERIVED_FROM:
        if evidence.source_id != claim.page_id:
            raise ClaimEvidenceBindingError(
                _REASON_CROSS_PAGE_REFERENCE,
                (
                    f"跨页出处不可绑定：证据来自 {evidence.source_id}，"
                    f"结论属于 {claim.page_id}"
                ),
            )
        if not evidence.content_hash:
            raise ClaimEvidenceBindingError(
                _REASON_UNVERIFIABLE_ORIGIN,
                "出处证据缺少 content_hash（无法校验原文）",
            )

    existing = (
        await session.execute(
            select(ClaimEvidence).where(
                ClaimEvidence.claim_id == claimId,
                ClaimEvidence.evidence_id == evidenceId,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        # 同一对已绑：同角色 ⇒ 幂等；**不同角色 ⇒ 冲突**（静默返回旧角色会让
        # 调用方以为改了关系，实际没改 ⇒ 审计失真）。
        if existing.role != role:
            raise ClaimEvidenceBindingError(
                _REASON_ROLE_CONFLICT,
                (
                    f"结论 {claimId} 与证据 {evidenceId} 已以角色 "
                    f"{existing.role} 绑定，不能再以 {role} 绑定"
                ),
            )
        return BindingResult(binding=existing, created=False)

    binding = ClaimEvidence(
        claim_id=claimId,
        evidence_id=evidenceId,
        role=role,
    )
    session.add(binding)
    await session.commit()
    await session.refresh(binding)
    return BindingResult(binding=binding, created=True)


async def listEvidencesForClaim(
    session: AsyncSession, *, claimId: int
) -> list[dict[str, Any]]:
    """某结论的全部证据（多证据）。"""
    rows = (
        (
            await session.execute(
                select(ClaimEvidence, Evidence)
                .join(Evidence, Evidence.id == ClaimEvidence.evidence_id)
                .where(ClaimEvidence.claim_id == claimId)
                .order_by(ClaimEvidence.id.asc())
            )
        )
        .all()
    )
    return [
        {
            "evidenceId": evidence.id,
            "role": binding.role,
            "sourceType": evidence.source_type,
            "sourceId": evidence.source_id,
            "contentHash": evidence.content_hash,
        }
        for binding, evidence in rows
    ]


async def listClaimsForEvidence(
    session: AsyncSession, *, evidenceId: int
) -> list[dict[str, Any]]:
    """某条证据服务的全部结论（一条证据供多个结论）。"""
    rows = (
        (
            await session.execute(
                select(ClaimEvidence, KnowledgeClaim)
                .join(
                    KnowledgeClaim,
                    KnowledgeClaim.id == ClaimEvidence.claim_id,
                )
                .where(ClaimEvidence.evidence_id == evidenceId)
                .order_by(ClaimEvidence.id.asc())
            )
        )
        .all()
    )
    return [
        {
            "claimId": claim.id,
            "role": binding.role,
            "claimText": claim.claim_text,
            "pageId": claim.page_id,
        }
        for binding, claim in rows
    ]
