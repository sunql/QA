"""文档问答 RAG 服务。

编排：加载上 5 轮历史 → Milvus 检索 → LLM 流式合成 → 落库。
无相关 chunks（top1 score < 0.3）走固定模板，零 LLM 调用。

LLM 调用落 ``session_token_usage`` 台账（核心约束 #3）——与 wiki_qa 同口径。
此前只在 SSE done 事件报数，台账里没有这笔消耗，文档问答成本不进会话成本报表。
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import LlmConfig, SessionMessage
from app.domain.schemas import DocQaRequest
from app.infrastructure.llm.base_client import BaseLlmClient, LlmMessage
from app.security.prompt_sanitizer import (
    UntrustedLabel,
    renderSecurityPreamble,
    wrapUntrusted,
)
from app.services.citation_anchor import buildCitationAnchor
from app.services.claim_evidence_service import BINDING_ROLE_SUPPORTS
from app.services.document_citation_evidence import persistCitationEvidences
from app.services.evidence_binding_pipeline import (
    BINDING_SCOPE_DOC_QA,
    bindConclusionEvidence,
)
from app.services.execution_context import (
    ENTRY_API_DOC_QA,
    currentExecutionContext,
    enterExecutionContext,
    isShadowMode,
    newExecutionContext,
    raiseIfCancelled,
    readPermissionVersionSafe,
    recordEvidenceEntry,
    resetExecutionContext,
)
from app.services.execution_recorder import currentOrNewExecution, peekExecution
from app.services.history_visibility import HistoryVisibility, MessageVisibilityInput
from app.services.rag_qa_prompt import (
    DOC_QA_SYSTEM_PROMPT,
    DOC_QA_USER_TEMPLATE,
    format_chunks_json,
    format_history_block,
)
from app.services.rag_service import RagService
from app.services.stream_events import (
    EVENT_DONE,
    EVENT_ERROR,
    EVENT_QA_CITATIONS,
    EVENT_QA_DONE,
    EVENT_QA_META,
    EVENT_TOKEN,
    StreamEvent,
)
from app.services.think_block import ThinkStreamFilter, isThinkHideEnabled
from app.services.token_usage_service import COST_SOURCE_MEASURED, TokenUsageService

logger = logging.getLogger(__name__)

_HISTORY_ROUNDS = 5
_NO_CHUNKS_TEMPLATE = "未在已上传文档中找到相关依据。"
_SCORE_THRESHOLD = 0.3
_PURPOSE_DOC_QA = "doc_qa_answer"
LlmFactory = Any  # Callable[[LlmConfig], BaseLlmClient]


class RagQaService:
    """doc_qa 全流程编排。"""

    def __init__(
        self,
        *,
        rag_service: RagService | None = None,
        llm_factory: LlmFactory | None = None,
    ) -> None:
        self._rag_svc = rag_service or RagService()
        self._llm_factory = llm_factory

    async def load_history(
        self,
        session: AsyncSession,
        session_id: str,
        *,
        limit: int = _HISTORY_ROUNDS,
        user: CurrentUser | None = None,
    ) -> list[dict[str, str]]:
        """加载上 N 轮 doc_qa 消息，返回 [{role, content}]，不含 citations。

        按 created_time 倒序取最近 N 条；过滤 channel='doc_qa'。
        返回新列表，不修改入参。

        P0-09 T02：``user`` 非空时，引用已失权（文档归档 / 密级 / 关闭
        AI 上下文）的 assistant 回答不进入续问上下文。
        """
        stmt = (
            select(SessionMessage)
            .where(
                SessionMessage.session_id == session_id,
                SessionMessage.channel == "doc_qa",
            )
            .order_by(SessionMessage.created_time.desc())
            .limit(limit * 2)  # 取两倍以凑齐 N 轮 user+assistant
        )
        result = await session.execute(stmt)
        rows = list(result.scalars().all())
        visibility = (
            await HistoryVisibility.build(session, sessionId=session_id, user=user)
            if user is not None
            else None
        )
        # 倒序恢复时间正序；只保留 role + content，丢弃 citations
        out: list[dict[str, str]] = []
        for row in reversed(rows):
            if (
                visibility is not None
                and row.role == "assistant"
                and not await visibility.isVisible(
                    MessageVisibilityInput.fromSessionMessage(row)
                )
            ):
                continue
            out.append({"role": row.role, "content": row.content})
            if len(out) >= limit * 2:
                break
        return out

    async def _persist(
        self,
        session: AsyncSession,
        dto: DocQaRequest,
        answer: str,
        citations: list[dict[str, Any]],
        *,
        actor: CurrentUser,
    ) -> None:
        """落库 user 行 + assistant 行（doc_qa channel）。"""
        if isShadowMode():
            recordEvidenceEntry(
                "persist.suppressed",
                {"target": "doc_qa_message", "sessionId": dto.session_id},
            )
            return
        user_msg = SessionMessage(
            session_id=dto.session_id,
            role="user",
            content=dto.question,
            channel="doc_qa",
            user_id=actor.userId,
        )
        session.add(user_msg)

        execution = peekExecution()
        asst_msg = SessionMessage(
            session_id=dto.session_id,
            role="assistant",
            content=answer,
            question=dto.question,
            citations=citations or None,
            channel="doc_qa",
            user_id=actor.userId,
            execution_id=execution.executionId if execution is not None else None,
        )
        session.add(asst_msg)
        await session.flush()
        await session.commit()
        await self._persistCitationEvidence(
            session,
            citations=citations,
            executionId=execution.executionId if execution is not None else None,
            sessionId=dto.session_id,
        )

    async def _persistCitationEvidence(
        self,
        session: AsyncSession,
        *,
        citations: list[dict[str, Any]],
        executionId: uuid.UUID | None,
        sessionId: str | None,
    ) -> None:
        """文档问答的**引用** ⇒ 文档型证据 + 绑到本次问答的结论上。

        V1.4 A03.01/A03.02：此前引用只活在 ``session_message.citations`` 这个
        JSON 数组里，**没有任何一行 ``evidence`` 记录它** ⇒
        「按证据绑定的版本回查原件」（``GET /evidences/{id}/target``）在生产上
        永远 404。

        ⚠️ **best-effort**：落证据失败只 warning，**不得把问答主链路带崩**
        （回答已经交付；证据是事后可查的旁路能力）。
        """
        if not citations:
            return
        try:
            evidences = await persistCitationEvidences(
                session,
                citations=citations,
                executionId=executionId,
                sessionId=sessionId,
            )
        except Exception:  # noqa: BLE001 - 证据是旁路能力
            logger.warning("文档引用落证据失败（问答不受影响）", exc_info=True)
            return
        for evidence in evidences:
            await bindConclusionEvidence(
                session,
                evidenceId=evidence.id,
                role=BINDING_ROLE_SUPPORTS,
                scope=BINDING_SCOPE_DOC_QA,
                sessionId=sessionId,
                executionId=executionId,
            )

    async def answer_stream(
        self,
        session: AsyncSession,
        dto: DocQaRequest,
        *,
        actor: CurrentUser,
        configs: list[LlmConfig],
    ) -> AsyncIterator[StreamEvent]:
        """API 直调入口包装：建立/复用统一执行上下文（执行号 + 证据收集器）。"""
        created = False
        token = None
        if currentExecutionContext() is None:
            context = newExecutionContext(
                entry=ENTRY_API_DOC_QA,
                subject=actor.userId,
                sessionId=dto.session_id,
                permissionVersion=await readPermissionVersionSafe(session),
            )
            token = enterExecutionContext(context)
            created = True
        try:
            async for event in self._answerStreamInner(
                session, dto, actor=actor, configs=configs
            ):
                yield event
        finally:
            if created and token is not None:
                resetExecutionContext(token)

    async def _answerStreamInner(
        self,
        session: AsyncSession,
        dto: DocQaRequest,
        *,
        actor: CurrentUser,
        configs: list[LlmConfig],
    ) -> AsyncIterator[StreamEvent]:
        """一轮 doc_qa SSE 事件序列（流式生成器）。

        无相关 chunks → meta + citations=[] + token(template) + done，零 LLM 调用；
        有 chunks → meta + citations + token×N + done，期间调 LLM。
        """
        # 1. 加载历史
        history = await self.load_history(session, dto.session_id, user=actor)
        history_block = format_history_block(history)

        # 2. 检索
        chunks = await self._rag_svc.searchDocuments(
            dto.question,
            top_k=dto.top_k,
            security_level=dto.security_level,
            session=session,
            document_type=dto.document_type,
        )

        # 3. 加 id 给 LLM 引用；并挂上历史引用锚点（版本 + 位置，camelCase 加性字段）
        #    —— 原 chunk 字段（snake_case）逐字保留，旧消费方零破坏。
        citations = [
            {"id": idx + 1, **c, **buildCitationAnchor(c)}
            for idx, c in enumerate(chunks)
        ]

        # 4. 事件先行：meta + citations
        # P1-01（V1.3）：**API 直调入口**也带执行号 ⇒ Chat / Agent / API
        # 三入口用**同一个字段名**关联「一次运行」（§1.2.3）。
        # 取号口径：同一执行上下文有 ⇒ 复用；没有 ⇒ 为这次调用建一把
        # （避免重复创建 ⇒ 证据与结论对得上同一把号）。
        _execution = currentOrNewExecution()
        yield StreamEvent(
            EVENT_QA_META,
            {"intent": "doc_qa", "executionId": str(_execution.executionId)},
        )
        recordEvidenceEntry("retrieval.citations", {"intent": "doc_qa", "count": len(citations)})
        yield StreamEvent(EVENT_QA_CITATIONS, {"citations": citations})

        # 5. 短路：top1 score 过低 → 固定模板（零 LLM 调用 ⇒ 不写台账）
        if not chunks or chunks[0].get("score", 0.0) < _SCORE_THRESHOLD:
            yield StreamEvent(EVENT_TOKEN, {"content": _NO_CHUNKS_TEMPLATE})
            yield StreamEvent(EVENT_QA_DONE, {"tokensUsed": 0, "cost": 0.0, "modelName": None})
            # citations 而非 []：低分但确实检索到 chunks 时依据不该被丢掉（与 wiki_qa 对齐）
            await self._persist(session, dto, _NO_CHUNKS_TEMPLATE, citations, actor=actor)
            return

        # 6. 选模型（dto.model_id 优先）
        if dto.model_id is not None:
            selected = next((c for c in configs if c.id == dto.model_id), None)
            # 既不存在（id 不匹配）也已停用（is_active=False）都视为不可用，
            # 复用既有 MSG_MODEL_CONFIG_UNAVAILABLE 消息（声明「不存在或已禁用」）。
            if selected is None or not getattr(selected, "is_active", True):
                from app.services.messages_zh import MSG_MODEL_CONFIG_UNAVAILABLE
                raise ValueError(MSG_MODEL_CONFIG_UNAVAILABLE.format(id=dto.model_id))
        else:
            from app.services.model_router_service import ModelRouterService, RoutingContext
            router = ModelRouterService()
            selected = router.selectModel(
                configs, dto.question,
                RoutingContext(sessionId=dto.session_id),
            )

        # 7. 拼 prompt（注入 factory 优先；缺省走 createClient——
        #    旧实现 factory 缺省 None，prod 直跑必 RuntimeError，feat-wiki-chat 同步修正）
        factory = self._llm_factory
        if factory is None:
            from app.infrastructure.llm.factory import createClient
            factory = createClient
        client = factory(selected)
        if client is None:
            from app.domain.exceptions import LLMUnavailableError
            raise LLMUnavailableError("未配置可用的 LLM，无法进行文档问答")

        safe_chunks = wrapUntrusted(UntrustedLabel.WIKI_CHUNKS, format_chunks_json(chunks))
        safe_history = wrapUntrusted(UntrustedLabel.HISTORY, history_block)
        safe_question = wrapUntrusted(UntrustedLabel.USER_QUESTION, dto.question)
        messages: list[LlmMessage] = [
            LlmMessage(
                role="system",
                content=f"{renderSecurityPreamble()}\n\n{DOC_QA_SYSTEM_PROMPT.format(chunks_json=safe_chunks)}",
            ),
            LlmMessage(
                role="user",
                content=DOC_QA_USER_TEMPLATE.format(
                    history_block=safe_history, question=safe_question,
                ),
            ),
        ]

        # 8. 流式 LLM（Think_Hide 开启时增量过滤 <think> 思维链，下发与落库一致）
        full_answer = ""
        total_pt = 0
        total_ct = 0
        thinkFilter: ThinkStreamFilter | None = (
            ThinkStreamFilter() if await isThinkHideEnabled(session) else None
        )
        async for chunk in client.completeStream(messages, model=selected.model_name):
            raiseIfCancelled()
            if chunk.content:
                content = thinkFilter.feed(chunk.content) if thinkFilter else chunk.content
                if content:
                    full_answer += content
                    yield StreamEvent(EVENT_TOKEN, {"content": content})
            if chunk.isDone:
                total_pt = chunk.promptTokens
                total_ct = chunk.completionTokens
        if thinkFilter is not None:
            tail = thinkFilter.flush()
            if tail:
                full_answer += tail
                yield StreamEvent(EVENT_TOKEN, {"content": tail})

        # 9. 计算 cost
        cost = (
            Decimal(total_pt) * Decimal(str(selected.cost_per_1k_input))
            + Decimal(total_ct) * Decimal(str(selected.cost_per_1k_output))
        ) / Decimal(1000)

        # 10. 计量（核心约束 #3：每次 LLM 调用必须记录 Token 消耗与成本）。
        # 此前只把 tokens/cost 放进 done 事件，台账无这笔账 ⇒ 文档问答成本不进
        # 会话成本报表，模型路由的预算降级判断会低估。
        # 零用量不落行：客户端整条流都没报 usage（退化流）时写 0/0 会把 total_requests
        # 灌水，也让「台账有行」不再等价于「真的调过 LLM」。与 _runL4AgentLoop /
        # _resolveGlobalFilters / _recordDirectUsage 三处同口径。
        if total_pt or total_ct:
            await TokenUsageService().recordUsage(
                session,
                sessionId=dto.session_id,
                modelConfigId=selected.id,
                modelName=selected.model_name,
                promptTokens=total_pt,
                completionTokens=total_ct,
                cost=cost,
                purpose=_PURPOSE_DOC_QA,
                # 成本由已选配置单价 × 客户端上报的 token 算出 ⇒ 实测口径。
                cost_source=COST_SOURCE_MEASURED,
            )

        # 11. 落库（user + assistant）
        await self._persist(session, dto, full_answer, citations, actor=actor)

        # 12. done
        yield StreamEvent(
            EVENT_QA_DONE,
            {
                "tokensUsed": total_pt + total_ct,
                "cost": float(cost),
                "modelName": selected.model_name,
            },
        )
