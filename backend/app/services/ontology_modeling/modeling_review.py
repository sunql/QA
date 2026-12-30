"""ONT-08 · 人工处置：接受 / 修改 / 合并 / 驳回 + **只生成草稿**。

红线（贯穿本模块）
------------------
1. **人工接受只生成草稿**：接受 ⇒ 落 **INT-02 草稿**（单一写入口
   ``draftChangeService.openDraft``）⇒ **生效表一个字都不变**、
   **绝不调发布**、**绝不执行生成脚本**。
2. **无来源不自动采纳**：``source_refs`` 为空的候选（``INVALID``）
   **一律拒绝接受** ⇒ 模型说「就是它」也不行（无来源 ⇒ 无从复核）。
3. **只存必要标识**：草稿载荷 / 事件快照只带**坐标**（类名 / 属性名 / 关系三元组），
   **不复制受限原文**。

采纳映射（候选类型 → 草稿项）
------------------------------
======================  ==================================================
候选类型                 草稿项（INT-02）
======================  ==================================================
``OBJECT``              ``CLASS`` / ``CREATE``（新建类）
``PROPERTY``            ``PROPERTY`` / ``CREATE``（新建属性）
``DESCRIPTION``         ``CLASS`` 或 ``PROPERTY`` / ``UPDATE``（补说明）
``METRIC_LINK``         ``DOCUMENT_RELATION`` / ``CREATE``（指标 ↔ 文档）
``TERM``                术语字典**待审候选**（``PENDING_REVIEW`` ⇒ 不进 prompt）
``RELATION``            ``SEMANTIC_RELATION`` / ``CREATE``（V1.5.2 C1 契约）
``RULE``                **不走普通接受**：专用动作「转业务规则草稿」
                          （``POST /api/v1/business-rules/from-candidate/{id}``）
======================  ==================================================

⚠️ ``RELATION`` 依赖 C1 草稿类型（V1.5.2 INT-02 已加 ``SEMANTIC_RELATION``）
⇒ 按 ``draft-contract.json`` 的 ``C4_ONT-08_modeling.RELATION_candidate`` 映射；
端点类必须已在本体**生效**（同批新建的类不能直接当端点 ⇒ 先发布类再建关系）。

⚠️ ``RULE`` **不走普通接受 / 修改**（保持 409 ``ONT08_EDIT_NOT_DRAFTABLE`` 的防绕过
约束，绝不写生效规则集、不自动审批或发布）；B2 转换契约已合入 ⇒ 拒绝提示引导到
专用动作「转业务规则草稿」（复用 ``POST /api/v1/business-rules/from-candidate/{id}``）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_INVALID,
    CANDIDATE_STATUS_MERGED,
    CANDIDATE_STATUS_MODIFIED,
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_STATUS_REJECTED,
    CANDIDATE_STATUS_VOID,
    CANDIDATE_TYPE_DESCRIPTION,
    CANDIDATE_TYPE_METRIC_LINK,
    CANDIDATE_TYPE_OBJECT,
    CANDIDATE_TYPE_PROPERTY,
    CANDIDATE_TYPE_RELATION,
    CANDIDATE_TYPE_RULE,
    CANDIDATE_TYPE_TERM,
    EVENT_ACCEPTED,
    EVENT_MERGED,
    EVENT_MODIFIED,
    EVENT_REJECTED,
    EVENT_VOID,
    ModelingCandidate,
    ModelingCandidateEvent,
)
from app.domain.schemas import TermDictionaryCreate
from app.services.knowledge.draft_change_service import (
    KIND_CLASS,
    KIND_DOCUMENT_RELATION,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_UPDATE,
    DraftItemInput,
    draftChangeService,
)
from app.services.term_dictionary_service import TermDictionaryService

logger = logging.getLogger(__name__)

#: 术语字典服务（提交**待审候选** ⇒ 不进 prompt、不生效）。
_termDictionaryService = TermDictionaryService()

#: **不可落草稿**的候选类型（缺口 ⇒ 登记给主控裁决，同 ONT-07 先例）。
CODE_NOT_DRAFTABLE = "ONT08_EDIT_NOT_DRAFTABLE"

#: 文档关联的实体类型（指标关联）。
ENTITY_TYPE_METRIC = "ONTOLOGY_METRIC"

#: 文档关联的关系类型（指标与文档的关联 ⇒ 通用关联）。
DOC_RELATION_TYPE = "OTHER"

#: 草稿键前缀（一次接受 = 一个草稿组）。
DRAFT_KEY_PREFIX = "ont08"

#: 单次批量作废最多多少条候选（防一次请求失控）。
MAX_VOID_BATCH = 200


@dataclass(frozen=True, slots=True)
class DraftOutcome:
    """草稿产物（**引用 + 附加说明**）。

    ⚠️ ``note`` 用于把「**过程中的取舍**」带进事件流水（如术语映射延后），
    否则用户只看得到「接受成功」，看不到「映射其实没绑上」。
    """

    ref: str
    note: str | None = None


@dataclass(frozen=True, slots=True)
class ReviewOutcome:
    """一次处置的结果（不可变）。"""

    candidate_id: int
    status: str
    draft_ref: str | None
    note: str | None


@dataclass(frozen=True, slots=True)
class VoidOutcome:
    """一次**批量作废**的结果（不可变）。"""

    voided_ids: tuple[int, ...]
    skipped_ids: tuple[int, ...]


class OntologyModelingReviewService:
    """候选的人工处置（接受 / 修改 / 合并 / 驳回）。"""

    async def acceptCandidate(
        self,
        session: AsyncSession,
        *,
        candidateId: int,
        actor: str,
        note: str | None = None,
    ) -> ReviewOutcome:
        """接受一条候选 ⇒ **只生成草稿**（生效版不变）。

        Raises:
            NotFoundError: 候选不存在。
            ConflictError: 候选状态不可接受 / 类型不可落草稿。
            ValidationError: 候选无来源（**无来源不得自动采纳**）。
        """
        candidate = await self._load(session, candidateId)
        self._assertAcceptable(candidate)
        draftKey = f"{DRAFT_KEY_PREFIX}-{candidate.id}"
        outcome = await self._buildDraft(
            session, candidate=candidate, draftKey=draftKey, actor=actor
        )
        draftRef = outcome.ref
        candidate.status = CANDIDATE_STATUS_ACCEPTED
        candidate.draft_ref = draftRef
        candidate.decided_by = actor
        candidate.decided_time = datetime.now(UTC)
        candidate.decision_note = note or outcome.note
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_ACCEPTED,
                actor=actor,
                note=note or outcome.note or "接受（只生成草稿，生效版不变）",
                draft_ref=draftRef,
                snapshot=_snapshot(candidate),
            )
        )
        await session.commit()
        return ReviewOutcome(
            candidate_id=candidate.id,
            status=CANDIDATE_STATUS_ACCEPTED,
            draft_ref=draftRef,
            note=note,
        )

    async def modifyCandidate(
        self,
        session: AsyncSession,
        *,
        candidateId: int,
        actor: str,
        payloadPatch: dict[str, Any],
        note: str | None = None,
    ) -> ReviewOutcome:
        """修改候选载荷后**按修改稿接受**（仍只生成草稿）。"""
        candidate = await self._load(session, candidateId)
        self._assertAcceptable(candidate)
        if not payloadPatch:
            raise ValidationError("修改内容为空")
        merged = {**dict(candidate.payload), **payloadPatch}
        candidate.payload = merged
        candidate.status = CANDIDATE_STATUS_MODIFIED
        candidate.decided_by = actor
        candidate.decided_time = datetime.now(UTC)
        candidate.decision_note = note
        draftKey = f"{DRAFT_KEY_PREFIX}-{candidate.id}"
        outcome = await self._buildDraft(
            session, candidate=candidate, draftKey=draftKey, actor=actor
        )
        draftRef = outcome.ref
        candidate.draft_ref = draftRef
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_MODIFIED,
                actor=actor,
                note=note or outcome.note or "修改后接受（只生成草稿）",
                draft_ref=draftRef,
                snapshot=_snapshot(candidate),
            )
        )
        await session.commit()
        return ReviewOutcome(
            candidate_id=candidate.id,
            status=CANDIDATE_STATUS_MODIFIED,
            draft_ref=draftRef,
            note=note,
        )

    async def mergeCandidate(
        self,
        session: AsyncSession,
        *,
        candidateId: int,
        actor: str,
        mergedIntoKey: str,
        note: str | None = None,
    ) -> ReviewOutcome:
        """把候选**合并**到另一个目标键（重复对象 ⇒ 合并，不新增）。"""
        candidate = await self._load(session, candidateId)
        self._assertAcceptable(candidate)
        target = (mergedIntoKey or "").strip()
        if not target:
            raise ValidationError("合并目标键为空")
        if target == candidate.target_key:
            raise ValidationError("合并目标键与候选自身相同")
        candidate.status = CANDIDATE_STATUS_MERGED
        candidate.merged_into = target
        candidate.decided_by = actor
        candidate.decided_time = datetime.now(UTC)
        candidate.decision_note = note
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_MERGED,
                actor=actor,
                note=note or f"合并到 {target}",
                snapshot={**_snapshot(candidate), "mergedInto": target},
            )
        )
        await session.commit()
        return ReviewOutcome(
            candidate_id=candidate.id,
            status=CANDIDATE_STATUS_MERGED,
            draft_ref=None,
            note=note,
        )

    async def rejectCandidate(
        self,
        session: AsyncSession,
        *,
        candidateId: int,
        actor: str,
        note: str | None = None,
    ) -> ReviewOutcome:
        """驳回一条候选（**保留历史** ⇒ 事件流水可查）。"""
        candidate = await self._load(session, candidateId)
        self._assertAcceptable(candidate)
        candidate.status = CANDIDATE_STATUS_REJECTED
        candidate.decided_by = actor
        candidate.decided_time = datetime.now(UTC)
        candidate.decision_note = note
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_REJECTED,
                actor=actor,
                note=note or "驳回",
                snapshot=_snapshot(candidate),
            )
        )
        await session.commit()
        return ReviewOutcome(
            candidate_id=candidate.id,
            status=CANDIDATE_STATUS_REJECTED,
            draft_ref=None,
            note=note,
        )

    async def voidCandidates(
        self,
        session: AsyncSession,
        *,
        candidateIds: Sequence[int],
        actor: str,
        note: str | None = None,
    ) -> VoidOutcome:
        """**按批作废**未发布候选（保留人工决定 / 审计 / 幂等）。

        - 只作废 ``PROPOSED`` / ``INVALID``（尚无人工决定）；
        - 已决（接受 / 修改 / 合并 / 驳回）与已 ``VOID`` 的候选 ⇒ **跳过**
          （不覆盖人工决定，也不重复写事件）；
        - 不存在的 id 同样跳过（调用方从 ``skippedIds`` 能看到）。
        """
        ids = list(dict.fromkeys(int(item) for item in candidateIds))
        if not ids:
            raise ValidationError("要作废的候选列表为空")
        if len(ids) > MAX_VOID_BATCH:
            raise ValidationError(f"单次最多作废 {MAX_VOID_BATCH} 条候选")
        rows = (
            await session.execute(
                select(ModelingCandidate).where(ModelingCandidate.id.in_(ids))
            )
        ).scalars().all()
        byId = {row.id: row for row in rows}
        voided: list[int] = []
        skipped: list[int] = []
        reason = note or "批量作废未发布候选"
        for candidateId in ids:
            candidate = byId.get(candidateId)
            if candidate is None or candidate.status not in (
                CANDIDATE_STATUS_PROPOSED,
                CANDIDATE_STATUS_INVALID,
            ):
                skipped.append(candidateId)
                continue
            candidate.status = CANDIDATE_STATUS_VOID
            candidate.decided_by = actor
            candidate.decided_time = datetime.now(UTC)
            candidate.decision_note = reason
            session.add(
                ModelingCandidateEvent(
                    candidate_id=candidate.id,
                    action=EVENT_VOID,
                    actor=actor,
                    note=reason,
                    snapshot=_snapshot(candidate),
                )
            )
            voided.append(candidateId)
        await session.commit()
        return VoidOutcome(voided_ids=tuple(voided), skipped_ids=tuple(skipped))

    # ------------------------------------------------------------ 内部

    async def _load(
        self, session: AsyncSession, candidateId: int
    ) -> ModelingCandidate:
        candidate = await session.get(ModelingCandidate, candidateId)
        if candidate is None:
            raise NotFoundError(f"建模候选 {candidateId} 不存在")
        return candidate

    def _assertAcceptable(self, candidate: ModelingCandidate) -> None:
        """可处置性闸门。

        - ``INVALID`` ⇒ **无来源**（或字段越界 / 脚本）⇒ **拒绝接受**。
        - 已被人工决定的候选 ⇒ 拒绝二次处置（避免覆盖决定）。
        """
        if candidate.status == CANDIDATE_STATUS_INVALID:
            raise ConflictError(
                "候选被标为无效（无来源 / 字段越界 / 含脚本）⇒ 不可采纳",
                details={
                    "code": CODE_NOT_DRAFTABLE,
                    "candidateId": candidate.id,
                    "invalidReason": candidate.invalid_reason,
                },
            )
        if candidate.status not in (CANDIDATE_STATUS_PROPOSED,):
            raise ConflictError(
                f"候选状态为 {candidate.status}，不可再次处置",
                details={"code": "ONT08_CANDIDATE_NOT_PENDING"},
            )
        if not candidate.source_refs:
            raise ValidationError(
                "候选无来源 ⇒ 不可采纳（无来源不得自动采纳）",
            )

    async def _buildDraft(
        self,
        session: AsyncSession,
        *,
        candidate: ModelingCandidate,
        draftKey: str,
        actor: str,
    ) -> DraftOutcome:
        """按候选类型生成**草稿**（返回草稿键 + 附加说明）。

        ⚠️ 绝不写生效表、绝不发布。
        """
        candidateType = candidate.candidate_type
        payload = dict(candidate.payload)
        if candidateType == CANDIDATE_TYPE_OBJECT:
            className = str(payload.get("className") or candidate.target_key)
            item = DraftItemInput(
                kind=KIND_CLASS,
                operation=OPERATION_CREATE,
                targetId=None,
                payload={
                    "className": className,
                    **_draftPayload(payload, ("className",)),
                },
            )
        elif candidateType == CANDIDATE_TYPE_PROPERTY:
            className = str(payload.get("className") or "")
            propertyName = str(payload.get("propertyName") or "")
            if not className or not propertyName:
                raise ConflictError(
                    "属性候选缺 className / propertyName ⇒ 无法落草稿",
                    details={"code": CODE_NOT_DRAFTABLE},
                )
            item = DraftItemInput(
                kind=KIND_PROPERTY,
                operation=OPERATION_CREATE,
                targetId=None,
                payload={
                    "className": className,
                    "propertyName": propertyName,
                    **_draftPayload(payload, ("className", "propertyName")),
                },
            )
        elif candidateType == CANDIDATE_TYPE_DESCRIPTION:
            item = await self._descriptionItem(session, candidate=candidate, payload=payload)
        elif candidateType == CANDIDATE_TYPE_METRIC_LINK:
            metricName = str(payload.get("metricName") or "")
            documentId = str(payload.get("documentId") or "")
            if not metricName or not documentId:
                raise ConflictError(
                    "指标关联候选缺 metricName / documentId ⇒ 无法落草稿",
                    details={"code": CODE_NOT_DRAFTABLE},
                )
            item = DraftItemInput(
                kind=KIND_DOCUMENT_RELATION,
                operation=OPERATION_CREATE,
                targetId=None,
                payload={
                    "documentId": documentId,
                    "entityType": ENTITY_TYPE_METRIC,
                    "entityKey": metricName,
                    "relationType": DOC_RELATION_TYPE,
                },
            )
        elif candidateType == CANDIDATE_TYPE_TERM:
            return await self._submitTermCandidate(
                session, candidate=candidate, payload=payload, actor=actor
            )
        elif candidateType == CANDIDATE_TYPE_RELATION:
            item = _relationItem(payload)
        elif candidateType == CANDIDATE_TYPE_RULE:
            # RULE 候选**不走普通接受 / 修改**：保持防绕过约束（不写本体草稿、
            # 不写生效规则集、不自动审批或发布）；提示引导到专用动作
            # 「转业务规则草稿」（B2 转换契约已合入）。
            raise ConflictError(
                "RULE 候选不能走普通接受 ⇒ 请改用「转业务规则草稿」专用动作"
                "（POST /api/v1/business-rules/from-candidate/{candidateId}）；"
                "该动作只生成规则草稿，不写本体、不自动审批或发布",
                details={
                    "code": CODE_NOT_DRAFTABLE,
                    "candidateType": candidateType,
                    "dedicatedAction": (
                        "POST /api/v1/business-rules/from-candidate/{candidateId}"
                    ),
                },
            )
        else:
            raise ConflictError(
                f"未知候选类型：{candidateType}",
                details={"code": CODE_NOT_DRAFTABLE},
            )
        await draftChangeService.openDraft(
            session, draftKey=draftKey, items=[item], actor=actor
        )
        return DraftOutcome(ref=draftKey)

    async def _descriptionItem(
        self,
        session: AsyncSession,
        *,
        candidate: ModelingCandidate,
        payload: dict[str, Any],
    ) -> DraftItemInput:
        """业务说明候选 ⇒ 给**既有**类 / 属性补说明（UPDATE）。"""
        from app.domain.models import OntologyClass, OntologyProperty

        description = str(payload.get("description") or "")
        if not description:
            raise ConflictError(
                "业务说明候选缺 description ⇒ 无法落草稿",
                details={"code": CODE_NOT_DRAFTABLE},
            )
        className = str(payload.get("className") or "")
        propertyName = str(payload.get("propertyName") or "")
        if propertyName:
            row = (
                await session.execute(
                    select(OntologyProperty)
                    .join(OntologyClass, OntologyClass.id == OntologyProperty.class_id)
                    .where(
                        OntologyClass.class_name == className,
                        OntologyProperty.property_name == propertyName,
                    )
                    .limit(1)
                )
            ).scalars().first()
            if row is None:
                raise ConflictError(
                    f"属性 {className}.{propertyName} 不存在 ⇒ 无法落草稿",
                    details={"code": CODE_NOT_DRAFTABLE},
                )
            return DraftItemInput(
                kind=KIND_PROPERTY,
                operation=OPERATION_UPDATE,
                targetId=row.id,
                payload={"description": description},
            )
        row = (
            await session.execute(
                select(OntologyClass)
                .where(OntologyClass.class_name == className)
                .limit(1)
            )
        ).scalars().first()
        if row is None:
            raise ConflictError(
                f"本体类 {className} 不存在 ⇒ 无法落草稿",
                details={"code": CODE_NOT_DRAFTABLE},
            )
        return DraftItemInput(
            kind=KIND_CLASS,
            operation=OPERATION_UPDATE,
            targetId=row.id,
            payload={"description": description},
        )

    async def _submitTermCandidate(
        self,
        session: AsyncSession,
        *,
        candidate: ModelingCandidate,
        payload: dict[str, Any],
        actor: str,
    ) -> str:
        """术语候选 ⇒ 提交**术语字典待审候选**（``PENDING_REVIEW`` ⇒ 不进 prompt）。"""
        term = str(payload.get("term") or "")
        definition = str(payload.get("definition") or "")
        if not term or not definition:
            raise ConflictError(
                "术语候选缺 term / definition ⇒ 无法落草稿",
                details={"code": CODE_NOT_DRAFTABLE},
            )
        mappedClassName = str(payload.get("mappedClassName") or "").strip()
        mappedPropertyName = str(payload.get("mappedPropertyName") or "").strip()
        # ⚠️ **映射目标类可能尚不存在**：建模候选常把术语映射到**本次建模新提出的类**
        # （如 ``CostReduceMonthly``）⇒ 该类只落 INT-02 **草稿**、未发布 ⇒
        # 术语字典服务按「类必须存活」校验 ⇒ 422「术语映射的本体类不存在：X」
        # ⇒ 词条**永远收不进来**（2026-12-26 用户实测）。
        # ⇒ 建模场景下**延后绑定**：词条照常进**待审**队列（PENDING_REVIEW ⇒ 不进
        # prompt、不被消费），映射等类发布后再补；**候选载荷与事件快照保留映射意图**
        # ⇒ 信息不丢，且这件事**写在事件备注里**（用户看得见），不是静默降级。
        deferredNote: str | None = None
        if mappedClassName and not await self._classIsLive(session, mappedClassName):
            deferredNote = (
                f"术语映射未绑定：本体类 {mappedClassName} 尚未生效"
                "（本次建模只落草稿）⇒ 词条已入待审队列，映射待类发布后补"
            )
            mappedClassName = ""
            mappedPropertyName = ""
        row = await _termDictionaryService.submitCandidate(
            session,
            TermDictionaryCreate(
                term=term,
                definition=definition,
                mapped_class_name=mappedClassName or None,
                mapped_property_name=mappedPropertyName or None,
                formula_hint=payload.get("formulaHint") or None,
            ),
            submittedBy=actor,
        )
        return DraftOutcome(ref=f"term:{row.id}", note=deferredNote)

    @staticmethod
    async def _classIsLive(session: AsyncSession, className: str) -> bool:
        """本体类是否**已生效**（``valid_to IS NULL`` 的存活行）。"""
        from app.domain.models import OntologyClass

        row = (
            await session.execute(
                select(OntologyClass.id).where(
                    OntologyClass.class_name == className,
                    OntologyClass.valid_to.is_(None),
                )
            )
        ).first()
        return row is not None


def _relationItem(payload: dict[str, Any]) -> DraftItemInput:
    """关系候选 ⇒ C1 语义关系草稿（``SEMANTIC_RELATION`` / ``CREATE``）。

    字段映射以 ``Harness/changes/2026-12-27-v152-int-02/draft-contract.json``
    的 ``C4_ONT-08_modeling.RELATION_candidate`` 为准：
    ``sourceClass`` → ``sourceClassName``、``targetClass`` → ``targetClassName``；
    C1 只允许身份三元组 + ``description`` ⇒ 只带这四个键（不整包透传）。
    """
    sourceClass = str(payload.get("sourceClass") or "").strip()
    targetClass = str(payload.get("targetClass") or "").strip()
    relationType = str(payload.get("relationType") or "").strip()
    if not sourceClass or not targetClass or not relationType:
        raise ConflictError(
            "关系候选缺 sourceClass / targetClass / relationType ⇒ 无法落草稿",
            details={"code": CODE_NOT_DRAFTABLE},
        )
    draftPayload: dict[str, Any] = {
        "sourceClassName": sourceClass,
        "targetClassName": targetClass,
        "relationType": relationType,
    }
    description = str(payload.get("description") or "").strip()
    if description:
        draftPayload["description"] = description
    return DraftItemInput(
        kind=KIND_SEMANTIC_RELATION,
        operation=OPERATION_CREATE,
        targetId=None,
        payload=draftPayload,
    )


def _draftPayload(
    payload: dict[str, Any], exclude: tuple[str, ...]
) -> dict[str, Any]:
    """草稿载荷 = 候选载荷去掉身份键（身份键走草稿项的固定位）。

    ⚠️ **只带标识与结构**（不含受限原文）⇒ 载荷来自候选的**结构化字段**。
    """
    return {key: value for key, value in payload.items() if key not in exclude}


def _snapshot(candidate: ModelingCandidate) -> dict[str, Any]:
    """事件快照（前后对照用）。"""
    return {
        "candidateType": candidate.candidate_type,
        "targetKey": candidate.target_key,
        "payload": dict(candidate.payload),
        "reason": candidate.reason,
        "sourceRefs": [dict(ref) for ref in candidate.source_refs],
        "status": candidate.status,
    }


__all__ = [
    "CODE_NOT_DRAFTABLE",
    "MAX_VOID_BATCH",
    "OntologyModelingReviewService",
    "ReviewOutcome",
    "VoidOutcome",
]
