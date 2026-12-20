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

## 执行号 / 步骤号（A03.01 · 0217）

绑定**发生时**的 ``executionId`` / ``stepId`` 落在 ``claim_evidence`` 两列上 ⇒
「数字结论」与「规则结论」可以按 (执行号, 步骤号) 关联；**多步互不覆盖**
（每步一行绑定，键是 (claim, evidence) ⇒ 追加不覆盖）。

两列**可空**：NULL = **未知**（绑定时不在执行上下文中 / 存量行）⇒ 消费侧
不得把它当「本次执行的绑定」。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ValidationError
from app.domain.wiki_models import ClaimEvidence, Evidence, KnowledgeClaim
from app.services.execution_context import currentExecutionContext

__all__ = [
    "BINDING_ROLES",
    "BINDING_ROLE_DERIVED_FROM",
    "BINDING_ROLE_QUANTIFIES",
    "BINDING_ROLE_SUPPORTS",
    "CLAIM_MAP_CONTRACT",
    "ClaimEvidenceBindingError",
    "bindClaimEvidence",
    "bindExecutionEvidence",
    "buildClaimMap",
    "listEvidencesForClaim",
    "listClaimsForEvidence",
    "resolveBindingContext",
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
_SOURCE_TYPE_DOCUMENT = "DOCUMENT"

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


def resolveBindingContext(
    *,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
) -> tuple[uuid.UUID | None, str | None]:
    """执行号 / 步骤号的**缺省来源**（V1.4 A03.01）。

    显式传入优先；缺省时从**当前执行上下文**取（A02 的
    ``ExecutionContext.executionId`` / ``.stepId``）。

    ⚠️ 没有执行上下文 ⇒ 两者都是 ``None`` = **未知**（不是「没有执行」）。
    读侧必须把 NULL 读作 unknown。

    （V1.3 的 docstring 写着「缺省时从当前执行上下文取」，但实现恒为
    ``None`` ⇒ 文档与实现不一致；V1.4 把实现补齐。）
    """
    if executionId is not None and stepId is not None:
        return executionId, stepId
    context = currentExecutionContext()
    if context is None:
        return executionId, stepId
    if executionId is None:
        executionId = context.executionId
    if stepId is None:
        stepId = context.stepId
    return executionId, stepId


async def _resolveEvidenceForBinding(
    session: AsyncSession, *, evidenceId: int, role: str
) -> Evidence:
    """绑定前的**共享校验**：角色合法 + 证据存在 + 角色与来源类型相容。

    ``bindClaimEvidence`` 与 ``bindExecutionEvidence`` 共用 ⇒ 两类结论
    （wiki 结论 / 问答结论）的**伪造与未知引用拒绝口径逐字一致**。
    """
    if role not in BINDING_ROLES:
        raise ClaimEvidenceBindingError(
            _REASON_UNKNOWN_ROLE,
            f"未知的绑定角色：{role}（允许：{', '.join(BINDING_ROLES)}）",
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
    if allowedSources is not None and evidence.source_type not in allowedSources:
        raise ClaimEvidenceBindingError(
            _REASON_ROLE_SOURCE_INCOMPATIBLE,
            (
                f"角色 {role} 不接受来源类型 {evidence.source_type}"
                f"（允许：{', '.join(sorted(allowedSources))}）"
            ),
        )
    return evidence


async def bindClaimEvidence(
    session: AsyncSession,
    *,
    claimId: int,
    evidenceId: int,
    role: str,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
    autoCommit: bool = True,
) -> BindingResult:
    """把一条证据绑到一个 **wiki 结论** 上（**幂等** + **拒绝伪造/未知引用**）。

    校验顺序（先查存在，再查相容）：

    1. 角色必须是已定义角色之一；
    2. 结论必须存在（未知引用 ⇒ 拒）；
    3. 证据必须存在（未知引用 ⇒ 拒）；
    4. 角色的允许来源类型必须包含该证据的 ``source_type``（不相容 ⇒ 拒）；
    5. ``DERIVED_FROM``：证据的页（``source_id``）必须等于结论的 ``page_id``
       （跨页出处 = 伪造 ⇒ 拒）；且证据必须有 ``content_hash``
       （没有哈希 ⇒ 无法校验出处 ⇒ 拒）。

    ``executionId`` / ``stepId``（A03.01）：绑定**发生时**的执行号与步骤号；
    缺省时从当前执行上下文取（不在执行上下文里 ⇒ 落 NULL = 未知）。

    ``autoCommit``（V1.4 A03.01）：默认 ``True``（与 V1.3 行为逐字一致）；
    置 ``False`` 时只 ``flush`` 不 ``commit`` ⇒ 调用方（页学习链）能把
    「删旧 + 插新 + 写绑定」放进**同一事务**（V1.3 的 docstring 承诺了这一点，
    但实现里 ``commit`` 把事务切断了）。
    """
    claim = (
        await session.execute(
            select(KnowledgeClaim).where(KnowledgeClaim.id == claimId)
        )
    ).scalar_one_or_none()
    if claim is None:
        raise ClaimEvidenceBindingError(
            _REASON_CLAIM_NOT_FOUND, f"结论不存在：id={claimId}"
        )

    evidence = await _resolveEvidenceForBinding(
        session, evidenceId=evidenceId, role=role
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

    executionId, stepId = resolveBindingContext(
        executionId=executionId, stepId=stepId
    )
    binding = ClaimEvidence(
        claim_id=claimId,
        evidence_id=evidenceId,
        role=role,
        execution_id=executionId,
        step_id=stepId,
    )
    session.add(binding)
    if autoCommit:
        await session.commit()
    else:
        await session.flush()
    await session.refresh(binding)
    return BindingResult(binding=binding, created=True)


async def bindExecutionEvidence(
    session: AsyncSession,
    *,
    evidenceId: int,
    role: str,
    sessionId: str | None = None,
    executionId: uuid.UUID | None = None,
    stepId: str | None = None,
    autoCommit: bool = True,
) -> BindingResult:
    """把一条证据绑到「**本次执行/步骤产出的问答结论**」上（V1.4 A03.01）。

    与 :func:`bindClaimEvidence` 的差别只在**结论侧**：

    - wiki 结论 ⇒ ``claim_id`` 指向 ``knowledge_claim.id``；
    - 问答结论 ⇒ **没有 wiki 行可指** ⇒ ``claim_id`` 留 NULL，
      由 ``session_id`` + ``execution_id`` + ``step_id`` 定位
      （结论正文在 ``session_message.content``）。

    **证据侧的校验逐字相同**（角色合法 / 证据存在 / 角色与来源类型相容）
    ⇒ 伪造引用与未知引用照样被拒。

    幂等：同一 ``(session_id, execution_id, step_id, evidence_id)`` 重复绑定 ⇒
    返回既有行（``created=False``）；**同一对换 role ⇒ 角色冲突**（与
    ``bindClaimEvidence`` 同口径）。
    """
    await _resolveEvidenceForBinding(
        session, evidenceId=evidenceId, role=role
    )
    executionId, stepId = resolveBindingContext(
        executionId=executionId, stepId=stepId
    )

    existing = (
        await session.execute(
            select(ClaimEvidence).where(
                ClaimEvidence.claim_id.is_(None),
                ClaimEvidence.evidence_id == evidenceId,
                ClaimEvidence.session_id == sessionId,
                ClaimEvidence.execution_id == executionId,
                ClaimEvidence.step_id == stepId,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.role != role:
            raise ClaimEvidenceBindingError(
                _REASON_ROLE_CONFLICT,
                (
                    f"结论（会话 {sessionId} / 执行 {executionId}）与证据 "
                    f"{evidenceId} 已以角色 {existing.role} 绑定，"
                    f"不能再以 {role} 绑定"
                ),
            )
        return BindingResult(binding=existing, created=False)

    binding = ClaimEvidence(
        claim_id=None,
        session_id=sessionId,
        evidence_id=evidenceId,
        role=role,
        execution_id=executionId,
        step_id=stepId,
    )
    session.add(binding)
    if autoCommit:
        await session.commit()
    else:
        await session.flush()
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


#: 结论 ↔ 证据映射表契约版本（claim-map.jsonl 的形状）。
CLAIM_MAP_CONTRACT = "claim-map-v1"


async def buildClaimMap(
    session: AsyncSession,
    *,
    executionId: uuid.UUID | str,
    stepId: str | None = None,
) -> list[dict[str, Any]]:
    """一次执行的「逐结论证据映射」（A03.01 · claim-map.jsonl 的数据源）。

    每行 = **一个结论 × 一条证据**（角色 + 该证据的信封）。粒度刻意到
    「结论 × 证据」，因为「一条结论多来源」与「同一来源多结论」两种关系
    都要在映射里**逐条可见**（不可折叠成一对多）。

    - ``executionId``：按**绑定时记录的执行号**过滤（``claim_evidence.execution_id``）；
      证据侧的执行号（``evidence.execution_id``）同时在行内回显 ⇒ 两侧不一致
      时**并列呈现**，不静默择一。
    - ``stepId``：再按步骤号收窄（多步 ⇒ 逐步互不覆盖的可核对形态）。
    - 绑定侧 ``execution_id`` 为 NULL（未知）的行**不进本映射** ⇒ 映射的
      分母是「本次执行内可归属的绑定数」，未知量单独统计。
    """
    execUuid = (
        executionId
        if isinstance(executionId, uuid.UUID)
        else uuid.UUID(str(executionId))
    )
    # ⚠️ **外连接**：V1.4 A03.01 起绑定行有两类结论 —— wiki 结论
    # （``claim_id`` 非空）与**问答结论**（``claim_id`` 为 NULL，正文在
    # ``session_message``）。内连接会把问答结论那几行**整行丢掉** ⇒
    # 「数值结论 ↔ SQL 证据」在生产上永远查不到。
    stmt = (
        select(ClaimEvidence, KnowledgeClaim, Evidence)
        .outerjoin(KnowledgeClaim, KnowledgeClaim.id == ClaimEvidence.claim_id)
        .join(Evidence, Evidence.id == ClaimEvidence.evidence_id)
        .where(ClaimEvidence.execution_id == execUuid)
        .order_by(ClaimEvidence.id.asc())
    )
    if stepId is not None:
        stmt = stmt.where(ClaimEvidence.step_id == stepId)
    rows = (await session.execute(stmt)).all()
    return [
        {
            "contract": CLAIM_MAP_CONTRACT,
            "executionId": str(execUuid),
            "stepId": binding.step_id,
            "sessionId": binding.session_id,
            "claimId": claim.id if claim is not None else None,
            "claimText": claim.claim_text if claim is not None else None,
            "claimType": claim.claim_type if claim is not None else None,
            "pageId": claim.page_id if claim is not None else None,
            "claimKind": "wiki" if claim is not None else "answer",
            "role": binding.role,
            "evidenceId": evidence.id,
            "sourceType": evidence.source_type,
            "evidenceExecutionId": (
                str(evidence.execution_id)
                if evidence.execution_id is not None
                else None
            ),
            "assetId": evidence.asset_id,
            "versionId": evidence.version_id,
            "segmentId": evidence.segment_id,
            "originalPointer": evidence.original_pointer,
            "locator": evidence.locator,
            "contentHash": evidence.content_hash,
        }
        for binding, claim, evidence in rows
    ]
