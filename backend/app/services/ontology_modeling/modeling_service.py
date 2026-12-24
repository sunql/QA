"""ONT-08 · 建模运行编排：落库幂等 / 事件流水 / 计量 / 失败重试。

四条不变式
----------
1. **重复运行不制造同版重复候选**：``(scope_key, candidate_type, target_key)``
   唯一 ⇒ 同版重跑走**更新**既有行（``revision_count`` 递增），**不新增行**。
2. **保留拒绝历史**：已被**人工决定**（接受 / 修改 / 合并 / 驳回）的候选，
   重复提取时**内容冻结**（决策所依据的内容不被改写）⇒ 只记一条
   ``REEXTRACTED`` 事件，**不复活**、**不覆盖**。
3. **计量不丢**：即使模型回复整体不可解析（整批失败），**已消耗的 token /
   成本**也必须落 ``modeling_run`` ⇒ 「漏计调用」是硬红线。
4. **失败可重试**：模型超时 / 报错 ⇒ 运行状态 ``FAILED`` + ``error_detail``，
   **重跑**同一 scope ⇒ 同版幂等 ⇒ 不产生重复候选。

⚠️ **本模块不写生效表**：候选只进 ``modeling_*`` 三张表。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import NoAvailableModelError
from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_INVALID,
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_TYPE_OBJECT,
    DECIDED_STATUSES,
    EVENT_INVALID,
    EVENT_PROPOSED,
    EVENT_REEXTRACTED,
    ModelingCandidate,
    ModelingCandidateEvent,
    ModelingRun,
    RUN_STATUS_FAILED,
    RUN_STATUS_RUNNING,
    RUN_STATUS_SUCCEEDED,
)
from app.infrastructure.llm.factory import createClient
from app.services.ontology_modeling.modeling_prompt import (
    PROMPT_VERSION,
    CandidateDraft,
    CandidateFormatError,
    InvalidCandidate,
    ParsedCandidateBatch,
    buildModelingMessages,
    parseCandidateResponse,
)
from app.services.ontology_modeling.modeling_scope import ModelingScope

logger = logging.getLogger(__name__)

#: 一千（token 成本换算）。
_THOUSAND = Decimal("1000")


@dataclass(frozen=True, slots=True)
class ModelingRunResult:
    """一次建模运行的结论（不可变）。"""

    run_id: int
    scope_key: str
    status: str
    candidate_count: int
    invalid_count: int
    prompt_tokens: int
    completion_tokens: int
    cost: Decimal
    elapsed_ms: int
    error_detail: str | None


class OntologyModelingService:
    """建模候选的落库编排。

    Args:
        llmFactory: 模型客户端工厂（默认走既有网关 ``createClient``）；
            测试可注入替身 ⇒ **不依赖真实模型**。
    """

    def __init__(self, *, llmFactory: Any = None) -> None:
        self._llmFactory = llmFactory or createClient

    async def extractCandidates(
        self,
        session: AsyncSession,
        *,
        scope: ModelingScope,
        actor: str,
        modelId: int | None = None,
        llmClient: Any = None,
    ) -> ModelingRunResult:
        """跑一次提取：调模型 ⇒ 解析校验 ⇒ 落库（含计量与失败留痕）。

        ⚠️ **失败也可重试**：模型异常 / 回复不可解析 ⇒ 落 ``FAILED`` 运行
        （**计量照记** ⇒ 不漏计调用）⇒ 重跑同一范围 ⇒ 同版幂等。
        """
        started = time.monotonic()
        config = await self._resolveConfig(session, modelId)
        client = llmClient or self._createClient(config)
        messages = buildModelingMessages(scope.asFacts())
        try:
            response = await client.complete(
                messages,
                model=config.model_name,
                temperature=getattr(config, "temperature", None),
            )
        except Exception as exc:  # noqa: BLE001 - 外部服务异常统一翻译
            logger.error(
                "建模抽取调用模型失败（source=%s）：%s", scope.source_id, exc, exc_info=True
            )
            return await self.recordFailure(
                session,
                scope=scope,
                actor=actor,
                errorDetail=f"建模抽取调用模型失败：{config.model_name}",
                promptTokens=0,
                completionTokens=0,
                cost=Decimal("0"),
                modelVersion=config.model_name,
                elapsedMs=_elapsedMs(started),
            )
        promptTokens = int(getattr(response, "promptTokens", 0) or 0)
        completionTokens = int(getattr(response, "completionTokens", 0) or 0)
        cost = _costOf(config, promptTokens, completionTokens)
        try:
            batch = parseCandidateResponse(response.content)
        except CandidateFormatError as exc:
            # ⚠️ **计量不丢**：回复不可解析 ⇒ 钱已经花了 ⇒ 照样记。
            return await self.recordFailure(
                session,
                scope=scope,
                actor=actor,
                errorDetail=f"建模候选回复不可解析：{exc}",
                promptTokens=promptTokens,
                completionTokens=completionTokens,
                cost=cost,
                modelVersion=config.model_name,
                elapsedMs=_elapsedMs(started),
            )
        return await self.recordRun(
            session,
            scope=scope,
            batch=batch,
            actor=actor,
            promptTokens=promptTokens,
            completionTokens=completionTokens,
            cost=cost,
            modelVersion=config.model_name,
            elapsedMs=_elapsedMs(started),
        )

    async def _resolveConfig(self, session: AsyncSession, modelId: int | None) -> Any:
        """取模型配置（钉住 ``modelId`` ⇒ 只用它，不覆盖用户选择）。"""
        from app.domain.models import LlmConfig

        stmt = select(LlmConfig).where(LlmConfig.is_active.is_(True))
        if modelId is not None:
            stmt = stmt.where(LlmConfig.id == modelId)
        stmt = stmt.order_by(LlmConfig.id).limit(1)
        config = (await session.execute(stmt)).scalars().first()
        if config is None:
            raise NoAvailableModelError("没有可用的模型配置，无法生成建模候选")
        return config

    def _createClient(self, config: Any) -> Any:
        """建模型客户端（缺 key ⇒ 明确报错，不静默降级）。"""
        try:
            client = self._llmFactory(config)
        except Exception as exc:  # noqa: BLE001 - 密文 / 配置异常统一翻译
            logger.error("建模候选模型客户端创建失败：%s", exc)
            raise NoAvailableModelError(f"模型配置 {config.model_name} 未就绪") from exc
        if client is None:
            raise NoAvailableModelError(f"模型配置 {config.model_name} 未就绪")
        return client

    async def recordRun(
        self,
        session: AsyncSession,
        *,
        scope: ModelingScope,
        batch: ParsedCandidateBatch,
        actor: str,
        promptTokens: int,
        completionTokens: int,
        cost: Decimal,
        modelVersion: str | None,
        elapsedMs: int,
    ) -> ModelingRunResult:
        """落一次运行的候选 + 事件 + 计量。

        ⚠️ **幂等**：同 ``scope_key`` 重跑 ⇒ 既有候选**更新**而非新增；
        已被人工决定的候选**内容冻结**。
        """
        run = ModelingRun(
            scope_key=scope.scope_key,
            status=RUN_STATUS_SUCCEEDED,
            source_ids=[scope.source_id],
            table_names=[table.table_name for table in scope.tables],
            document_ids=[document.document_id for document in scope.documents],
            model_version=modelVersion,
            prompt_version=PROMPT_VERSION,
            prompt_tokens=promptTokens,
            completion_tokens=completionTokens,
            cost=cost,
            elapsed_ms=elapsedMs,
            created_by=actor,
        )
        session.add(run)
        await session.commit()
        await session.refresh(run)

        stored = 0
        for draft in batch.candidates:
            stored += await self._upsertCandidate(
                session, run=run, scope=scope, draft=draft, actor=actor
            )
        for invalid in batch.invalid:
            await self._storeInvalid(
                session, run=run, scope=scope, invalid=invalid, actor=actor
            )
        await session.commit()
        return ModelingRunResult(
            run_id=run.id,
            scope_key=scope.scope_key,
            status=RUN_STATUS_SUCCEEDED,
            candidate_count=stored,
            invalid_count=len(batch.invalid),
            prompt_tokens=promptTokens,
            completion_tokens=completionTokens,
            cost=cost,
            elapsed_ms=elapsedMs,
            error_detail=None,
        )

    async def recordFailure(
        self,
        session: AsyncSession,
        *,
        scope: ModelingScope,
        actor: str,
        errorDetail: str,
        promptTokens: int,
        completionTokens: int,
        cost: Decimal,
        modelVersion: str | None,
        elapsedMs: int,
    ) -> ModelingRunResult:
        """落一次**失败**的运行（**计量照记** ⇒ 不漏计调用）。"""
        run = ModelingRun(
            scope_key=scope.scope_key,
            status=RUN_STATUS_FAILED,
            source_ids=[scope.source_id],
            table_names=[table.table_name for table in scope.tables],
            document_ids=[document.document_id for document in scope.documents],
            model_version=modelVersion,
            prompt_version=PROMPT_VERSION,
            prompt_tokens=promptTokens,
            completion_tokens=completionTokens,
            cost=cost,
            elapsed_ms=elapsedMs,
            error_detail=errorDetail[:2000],
            created_by=actor,
        )
        session.add(run)
        await session.commit()
        await session.refresh(run)
        return ModelingRunResult(
            run_id=run.id,
            scope_key=scope.scope_key,
            status=RUN_STATUS_FAILED,
            candidate_count=0,
            invalid_count=0,
            prompt_tokens=promptTokens,
            completion_tokens=completionTokens,
            cost=cost,
            elapsed_ms=elapsedMs,
            error_detail=errorDetail[:2000],
        )

    async def listCandidates(
        self,
        session: AsyncSession,
        *,
        scopeKey: str | None = None,
        candidateType: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
        actor: Any = None,
    ) -> list[ModelingCandidate]:
        """列候选（按 scope / 类型 / 状态过滤）。

        ⚠️ **二次授权**：给了 ``actor`` ⇒ 按**当前**授权再过滤一遍
        （撤权后的依据**不可见**，见 ``modeling_redaction``）。
        """
        stmt = select(ModelingCandidate).order_by(
            ModelingCandidate.id.desc()
        )
        if scopeKey is not None:
            stmt = stmt.where(ModelingCandidate.scope_key == scopeKey)
        if candidateType is not None:
            stmt = stmt.where(ModelingCandidate.candidate_type == candidateType)
        if status is not None:
            stmt = stmt.where(ModelingCandidate.status == status)
        stmt = stmt.limit(limit).offset(offset)
        rows = list((await session.execute(stmt)).scalars().all())
        if actor is None:
            return rows
        from app.services.ontology_modeling.modeling_redaction import (
            filterVisibleCandidates,
        )

        return await filterVisibleCandidates(session, candidates=rows, actor=actor)

    async def getCandidate(
        self,
        session: AsyncSession,
        candidateId: int,
        *,
        actor: Any = None,
    ) -> ModelingCandidate | None:
        """取一条候选（不存在 ⇒ ``None``；给了 ``actor`` ⇒ 二次授权后再判）。"""
        candidate = await session.get(ModelingCandidate, candidateId)
        if candidate is None:
            return None
        if actor is None:
            return candidate
        from app.services.ontology_modeling.modeling_redaction import (
            filterVisibleCandidates,
        )

        visible = await filterVisibleCandidates(
            session, candidates=[candidate], actor=actor
        )
        return visible[0] if visible else None

    async def listEvents(
        self, session: AsyncSession, *, candidateId: int
    ) -> list[ModelingCandidateEvent]:
        """列一条候选的**处置流水**（驳回历史可查）。"""
        stmt = (
            select(ModelingCandidateEvent)
            .where(ModelingCandidateEvent.candidate_id == candidateId)
            .order_by(ModelingCandidateEvent.id)
        )
        return list((await session.execute(stmt)).scalars().all())

    # ------------------------------------------------------------ 内部

    async def _upsertCandidate(
        self,
        session: AsyncSession,
        *,
        run: ModelingRun,
        scope: ModelingScope,
        draft: CandidateDraft,
        actor: str,
    ) -> int:
        """落一条候选（同版幂等 + 决定冻结）。"""
        existing = await self._findByKey(
            session,
            scopeKey=scope.scope_key,
            candidateType=draft.candidate_type,
            targetKey=draft.target_key,
        )
        if existing is None:
            candidate = ModelingCandidate(
                run_id=run.id,
                scope_key=scope.scope_key,
                candidate_type=draft.candidate_type,
                target_key=draft.target_key,
                payload=dict(draft.payload),
                reason=draft.reason,
                source_refs=[dict(ref) for ref in draft.source_refs],
                conflicts=[dict(item) for item in draft.conflicts],
                similar_objects=[dict(item) for item in draft.similar_objects],
                confidence=draft.confidence,
                status=CANDIDATE_STATUS_PROPOSED,
                revision_count=1,
            )
            session.add(candidate)
            try:
                await session.flush()
            except IntegrityError:
                # 并发同版重跑撞唯一约束 ⇒ 回读既有行走更新路径。
                await session.rollback()
                existing = await self._findByKey(
                    session,
                    scopeKey=scope.scope_key,
                    candidateType=draft.candidate_type,
                    targetKey=draft.target_key,
                )
                if existing is None:
                    raise
                return await self._refreshCandidate(
                    session, candidate=existing, run=run, draft=draft, actor=actor
                )
            session.add(
                ModelingCandidateEvent(
                    candidate_id=candidate.id,
                    action=EVENT_PROPOSED,
                    actor=actor,
                    note="候选提出",
                    snapshot=_snapshot(draft),
                )
            )
            return 1
        return await self._refreshCandidate(
            session, candidate=existing, run=run, draft=draft, actor=actor
        )

    async def _refreshCandidate(
        self,
        session: AsyncSession,
        *,
        candidate: ModelingCandidate,
        run: ModelingRun,
        draft: CandidateDraft,
        actor: str,
    ) -> int:
        """同版重跑 ⇒ 刷新（或**冻结**）既有候选。"""
        candidate.run_id = run.id
        candidate.revision_count = int(candidate.revision_count or 0) + 1
        if candidate.status in DECIDED_STATUSES:
            # **已有人工决定** ⇒ 内容冻结（决策所依据的内容不被改写）。
            session.add(
                ModelingCandidateEvent(
                    candidate_id=candidate.id,
                    action=EVENT_REEXTRACTED,
                    actor=actor,
                    note="重复提取（已有人工决定 ⇒ 内容冻结）",
                    snapshot=_snapshot(draft),
                )
            )
            return 0
        candidate.payload = dict(draft.payload)
        candidate.reason = draft.reason
        candidate.source_refs = [dict(ref) for ref in draft.source_refs]
        candidate.conflicts = [dict(item) for item in draft.conflicts]
        candidate.similar_objects = [dict(item) for item in draft.similar_objects]
        candidate.confidence = draft.confidence
        candidate.status = CANDIDATE_STATUS_PROPOSED
        candidate.invalid_reason = None
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_REEXTRACTED,
                actor=actor,
                note="重复提取（内容刷新）",
                snapshot=_snapshot(draft),
            )
        )
        return 1

    async def _storeInvalid(
        self,
        session: AsyncSession,
        *,
        run: ModelingRun,
        scope: ModelingScope,
        invalid: InvalidCandidate,
        actor: str,
    ) -> None:
        """落一条**无效**候选（保留原因 ⇒ 评审能看到「被否在哪」）。"""
        existing = await self._findByKey(
            session,
            scopeKey=scope.scope_key,
            candidateType=invalid.candidate_type,
            targetKey=invalid.target_key,
        )
        if existing is not None:
            # 同版已有该键 ⇒ **不覆盖**人工决定（冻结）。
            session.add(
                ModelingCandidateEvent(
                    candidate_id=existing.id,
                    action=EVENT_REEXTRACTED,
                    actor=actor,
                    note=f"重复提取：仍无效（{invalid.invalid_reason}）",
                    snapshot={"invalidReason": invalid.invalid_reason},
                )
            )
            return
        candidate = ModelingCandidate(
            run_id=run.id,
            scope_key=scope.scope_key,
            candidate_type=invalid.candidate_type or CANDIDATE_TYPE_OBJECT,
            target_key=invalid.target_key or f"invalid:{run.id}",
            payload=dict(invalid.payload),
            reason="",
            source_refs=[],
            conflicts=[],
            similar_objects=[],
            confidence=None,
            status=CANDIDATE_STATUS_INVALID,
            invalid_reason=invalid.invalid_reason[:2000],
            revision_count=1,
        )
        session.add(candidate)
        await session.flush()
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_INVALID,
                actor=actor,
                note=invalid.invalid_reason[:2000],
                snapshot={"invalidReason": invalid.invalid_reason},
            )
        )

    async def _findByKey(
        self,
        session: AsyncSession,
        *,
        scopeKey: str,
        candidateType: str,
        targetKey: str,
    ) -> ModelingCandidate | None:
        stmt = select(ModelingCandidate).where(
            ModelingCandidate.scope_key == scopeKey,
            ModelingCandidate.candidate_type == candidateType,
            ModelingCandidate.target_key == targetKey,
        )
        return (await session.execute(stmt)).scalars().first()


def _costOf(config: Any, promptTokens: int, completionTokens: int) -> Decimal:
    """token ⇒ 成本（口径与发现候选一致）。"""
    inputPrice = Decimal(str(config.cost_per_1k_input or 0))
    outputPrice = Decimal(str(config.cost_per_1k_output or 0))
    return (
        Decimal(int(promptTokens or 0)) / _THOUSAND * inputPrice
        + Decimal(int(completionTokens or 0)) / _THOUSAND * outputPrice
    )


def _elapsedMs(started: float) -> int:
    """已耗毫秒。"""
    return int((time.monotonic() - started) * 1000)


def _snapshot(draft: CandidateDraft) -> dict[str, Any]:
    """事件快照（前后对照用；**只带标识与字段**，不带原文）。"""
    return {
        "candidateType": draft.candidate_type,
        "targetKey": draft.target_key,
        "payload": dict(draft.payload),
        "reason": draft.reason,
        "sourceRefs": [dict(ref) for ref in draft.source_refs],
    }


__all__ = [
    "ModelingRunResult",
    "OntologyModelingService",
    "buildModelingMessages",
    "parseCandidateResponse",
    "CandidateFormatError",
]
