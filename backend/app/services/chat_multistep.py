"""多步执行 / 追问级联（ChatService 的 MultiStepMixin）。

拆步判定 → 显式分步解析 → 追问改写/多步重跑（B）→ 兜底重试（C）→ 逐步执行
（生成 → 执行 + 回灌重试）→ 聚合/降级收尾。流式与非流式共用 `_executeDataStep`
与 `_finalizeMultiStepDegrade`，保证两条路径同源不漂移。
"""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from contextlib import nullcontext

from app.dependencies import CurrentUser
from app.domain.enums import ChartType, IntentType
from app.domain.models import SessionQueryState
from app.domain.multi_step_plan import (
    MAX_PLAN_DATA_STEPS,
    GlobalFilters,
    MultiStepPlan,
    StepExecutionContext,
    StepPlan,
    StepResult,
)
from app.domain.query_plan import QueryPlan
from app.domain.schemas import ChatRequest, ChatResponse
from app.infrastructure.llm.base_client import LlmMessage
from app.services import multi_step_persistence as persistence
from app.services.chart_thresholds import loadFullDataThreshold
from app.services.chat_constants import (
    ROUTING_LAYER_L2,
    USAGE_PURPOSE_ANSWER,
    USAGE_PURPOSE_FOLLOW_UP_REWRITE,
    USAGE_PURPOSE_MULTISTEP_GLOBAL_FILTER,
    USAGE_PURPOSE_NL2SQL,
    USAGE_PURPOSE_STEP_PLAN,
)
from app.services.chat_context import InheritedState
from app.services.chat_helpers import (
    _MSG_STEP_UNANSWERABLE,
    _STEP_EXEC_FAILED_PREFIX,
    _STEP_GEN_FAILED_PREFIX,
    _failedStepResult,
    _hasDataStepResult,
    _mergeExecutedRelease,
    _multiStepResponse,
    _PipelineContext,
    _step_result_to_read,
    _stepFailedError,
    _StepRun,
    multiStepSummaryPersistFields,
)
from app.services.binding_modes import stepIdScopeEnabled
from app.services.execution_context import stepExecutionScope
from app.services.field_hint_text import appendFieldHints, hintsFromSteps
from app.services.messages_zh import (
    MSG_MULTI_STEP_DEGRADE_FAILED,
    MSG_MULTI_STEP_DEGRADE_PARTIAL,
    MSG_PLAN_TOO_MANY_STEPS,
)
from app.services.multi_step_persist_hooks import (
    _maxInputTokens,
    readPolicyVersionForSteps,
    runStatusFor,
    stepDependencyId,
)
from app.services.multi_step_retry import ERROR_KIND_PERMANENT
from app.services.nl2sql_service import _readFloatConfig
from app.services.policy_decision_recorder import (
    peekStepDecision,
    stepDependencyScope,
)
from app.services.recall_datasource_filter import (
    applyDatasourceRecallFilter,
    applyTableAclRecallFilter,
    isRecallDatasourceScoped,
)
from app.services.step_query_planner import StepPlanResult, StepQueryPlanner
from app.services.think_block import applyThinkPolicy
from app.services.visual_rationale import summaryTextOnlyRationale

logger = logging.getLogger(__name__)

# feat-follow-up-cascade C 兜底：触发追问重试的短句上限。省略式追问（"4月份呢？"）
# 是短句特征；长句不可回答更可能是真正的新问题（N6 权衡），重试只会空耗 token。
_FOLLOW_UP_RETRY_MAX_LEN = 20


class MultiStepMixin:
    """多步执行 / 追问级联（由 ChatService 组合）。"""

    async def _detectMultiStep(
        self, session: AsyncSession, dto: ChatRequest, pc: _PipelineContext,
    ) -> StepPlanResult | None:
        """判定当前问题是否需要多步拆解；返回 StepPlanResult 或 None（走原流水线）。

        仅对 NEW_QUERY / QUERY 意图触发；REFINE/FOLLOW_UP 走原单轮流水线
        （避免对上一轮 SQL 的微调被强制拆步）。

        拆步 LLM 调用无论结果如何都计量（purpose=USAGE_PURPOSE_STEP_PLAN）；调用抛异常时
        返回 None 且不计量（调用未成功，无可计量 token）。
        """
        try:
            result = await self._stepPlanner.plan(
                dto.question, pc.client, pc.selected.model_name,
            )
        except Exception:
            logger.warning("拆步判定失败，回退单步: %s", dto.question, exc_info=True)
            return None
        # 拆步 LLM 调用已发生，如实计量（即使拆出单步/解析失败）
        await self._recordUsage(
            session, dto.sessionId, pc.selected,
            result.prompt_tokens, result.completion_tokens, purpose=USAGE_PURPOSE_STEP_PLAN,
        )
        if result.plan is None or result.plan.is_single_step:
            return None
        return result

    async def _resolveExplicitMultiStep(
        self, session: AsyncSession, dto: ChatRequest, pc: _PipelineContext,
    ) -> tuple[ChatRequest, MultiStepPlan | None, _PipelineContext, int, Decimal]:
        """解析显式分步信号：先规则快路径（第X步标号），失败回退 LLM 拆步。

        返回 (dto, multi_plan, pc, step_tokens, step_cost)：
          - dto 维持用户原始选择的 modelId（不覆盖，遵循「禁止后端改派模型」决策）；
          - pc 为步骤计划阶段的 _PipelineContext（保留原 selected）；
          - plan 为 None 表示未拆出多步，调用方按原流水线走单步；
          - 规则命中时 token=0（零 LLM 调用）。

        规则路径仍记一条 token=0 的 step_plan 审计行（与 LLM 拆步同 purpose），
        保证"按 purpose 聚合"的下游分析能一致统计所有多步拆解事件，包括零成本
        的规则命中（成本/审计一致性 2026-08-16 修复）。
        """
        rule_result = await self._stepPlanner.plan_explicit(dto.question)
        if rule_result.plan is not None:
            await self._recordUsage(
                session, dto.sessionId, pc.selected, 0, 0, purpose=USAGE_PURPOSE_STEP_PLAN,
            )
            return dto, rule_result.plan, pc, 0, Decimal("0")

        detected = await self._detectMultiStep(session, dto, pc)
        if detected is None or detected.plan is None:
            return dto, None, pc, 0, Decimal("0")
        step_tokens = detected.prompt_tokens + detected.completion_tokens
        step_cost = self._costFor(
            pc.selected, detected.prompt_tokens, detected.completion_tokens,
        )
        return dto, detected.plan, pc, step_tokens, step_cost

    # =========================================================================
    # feat-follow-up-cascade：追问级联（B 多步重跑 / C 兜底重试）
    # =========================================================================

    @staticmethod
    def _isFollowUpRetryCandidate(
        question: str, intent: IntentType, state: SessionQueryState | None,
    ) -> bool:
        """C 兜底谓词：NEW_QUERY/QUERY 计划不可回答 + 有历史 + 短句 → 升级追问重试。

        约束逐项是独立闸门：非新查询意图（REFINE/FOLLOW_UP 已有自己的状态注入路径，
        再重试只是重复）/ 上一轮无成功 SQL（追问没有可锚定的查询）/ 长句（守 N6：
        长句更可能是真正的新问题）均不重试。
        """
        if intent not in (IntentType.NEW_QUERY, IntentType.QUERY):
            return False
        if state is None or not (state.last_question or "").strip() or not state.last_sql:
            return False
        normalized = question.strip()
        if len(normalized) > _FOLLOW_UP_RETRY_MAX_LEN:
            return False
        return not StepQueryPlanner.is_explicit_multi_step(normalized)

    async def _rewriteFollowUpQuestion(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        state: SessionQueryState,
    ) -> tuple[str, int, int] | None:
        """B 改写：把省略式追问合并进上一轮完整问题。

        返回 (改写后问题, promptTokens, completionTokens)。LLM 调用失败 / 回复
        不可解析 / 改写无效（空串，或只是回显追问本身）时返回 None，由调用方
        退回单轮 FOLLOW_UP 状态注入。已发生的 token 无论成败都计量（purpose=
        "follow_up_rewrite"），与用户输入经 StepQueryPlanner._sanitize 转义。

        与上一轮逐字相同的改写是**有效**结果（追问合并后并未改变原问题，例如用
        户在上一轮失败后原样重发同一追问）——此时应把上一轮多步问题重跑一遍，
        而非判为无效退回。旧守卫把这一情形一并丢弃，导致重发追问必然退化成
        4 字短句单轮查询 → LLM 判无有效查询计划 → "无法回答"。
        """
        prior = (state.last_question or "").strip()
        prompt = (
            "你是问题改写器。用户上一轮完整问题：\n"
            f"{StepQueryPlanner._sanitize(prior)}\n\n"
            "用户现在的追问：\n"
            f"{StepQueryPlanner._sanitize(dto.question.strip())}\n\n"
            "把追问里的改动（如时间/条件替换）合并进上一轮完整问题，保持原有步骤"
            "结构，只应用追问的改动。输出 JSON：{\"question\": \"改写后的完整问题\"}；"
            "若追问无法合并进上一轮问题，输出 {\"question\": \"\"}。"
        )
        try:
            resp = await pc.client.complete(
                messages=[
                    LlmMessage(role="system", content="你是问题改写器，只输出 JSON。"),
                    LlmMessage(role="user", content=prompt),
                ],
                model=pc.selected.model_name,
            )
        except Exception:
            logger.warning("追问改写 LLM 调用失败，退回单轮注入: %s", dto.question, exc_info=True)
            return None
        await self._recordUsage(
            session, dto.sessionId, pc.selected,
            resp.promptTokens, resp.completionTokens, purpose=USAGE_PURPOSE_FOLLOW_UP_REWRITE,
        )
        data = StepQueryPlanner._extract_json(resp.content or "")
        if not data:
            return None
        rewritten = data.get("question")
        if not isinstance(rewritten, str):
            return None
        rewritten = rewritten.strip()
        # 只丢弃「空串」与「回显追问本身」（合并未发生）两种无效改写；
        # 与 prior 相同视为有效——含义是"照上一轮的问题重跑一遍"。
        if not rewritten or rewritten == dto.question.strip():
            return None
        return rewritten, resp.promptTokens, resp.completionTokens

    async def _prepareFollowUpMultiStep(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        state: SessionQueryState,
    ) -> tuple[ChatRequest, MultiStepPlan, int, Decimal, GlobalFilters | None] | None:
        """B 共享前置：上一轮是多步问题时，改写追问、拆出多步计划、抽取全局约束。

        返回 (改写后 dto, 多步计划, 累计 tokens（改写+拆步）, 累计 cost,
        改写后问题的全局约束)。非多步上一轮 / 改写失败 / 拆不出多步 → None，
        调用方退回单轮 FOLLOW_UP。

        非流式（_handleGenericQuery）与流式（_streamQuery）两入口共用本方法，
        保证级联口径一致。

        **全局约束在此抽取（而非各调用方自取）**：多步执行需要的是「改写后问题」
        的口径约束，与多步计划同源，故与计划一起产出。此前由每个入口各写一次
        `_resolveGlobalFilters(dto2)` —— 结果 C 兜底入口（非流式/流式）漏写，
        同一段多步代码因入口不同丢掉全局 WHERE（P0 对称缺口）。收敛到 SSOT 后，
        新增入口不可能再漏。
        """
        prior = (state.last_question or "").strip()
        if not self._stepPlanner.is_explicit_multi_step(prior):
            return None
        rewritten = await self._rewriteFollowUpQuestion(session, dto, pc, state)
        if rewritten is None:
            return None
        question, rwPt, rwCt = rewritten
        dto2 = dto.model_copy(update={"question": question})
        dto3, multiPlan, pc, stepTokens, stepCost = await self._resolveExplicitMultiStep(
            session, dto2, pc,
        )
        if multiPlan is None:
            return None
        # 重写后问题可能改变口径约束：按 dto3 重抽（而非沿用 dto2/dto 的）
        # dto3 可能已被题目模式 hook 覆盖 modelId；pc.selected 也已被替换为 deepseek
        globalFilters = await self._resolveGlobalFilters(session, dto3, pc)
        totalTokens = stepTokens + rwPt + rwCt
        totalCost = stepCost + self._costFor(pc.selected, rwPt, rwCt)
        return dto3, multiPlan, totalTokens, totalCost, globalFilters

    async def _resolveGlobalFilters(
        self, session: AsyncSession, dto: ChatRequest, pc: _PipelineContext,
    ) -> GlobalFilters | None:
        """B 层（feat-multistep-global-filter）：预抽取多步问题的全局范围类约束。

        调用一次 LLM（purpose=USAGE_PURPOSE_MULTISTEP_GLOBAL_FILTER），失败降级返回 None——
        仅靠 A 的措辞兜底，不阻断多步执行。被抽取的约束将注入每一步 prompt
        的 [global_constraints] 块，强指令 LLM 沿用。

        **计量**（H1）：抽取本身是一次 LLM 调用，token 由 ``extract_global_filters``
        如实交回（此前该方法丢弃 tokens、这里写 0/0 假审计行，且注释谎称「token 已计到
        plan/split 路径」）。只要真的花掉了 token 就落台账——即便解析失败导致 gf 为
        None，钱也已经花了。
        """
        try:
            gf, promptTokens, completionTokens = await self._stepPlanner.extract_global_filters(
                dto.question, pc.classes, pc.client, pc.selected.model_name,
            )
        except Exception:
            logger.warning(
                "全局过滤抽取异常，降级仅靠措辞: %s", dto.question, exc_info=True,
            )
            return None
        if promptTokens or completionTokens:
            await self._recordUsage(
                session, dto.sessionId, pc.selected, promptTokens, completionTokens,
                purpose=USAGE_PURPOSE_MULTISTEP_GLOBAL_FILTER,
            )
        return gf

    async def _executeDataStep(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        ctx: StepExecutionContext,
        step_plan: StepPlan,
        state: SessionQueryState | None,
        *,
        pinned_release_id: int | None = None,
        direct_only: bool = False,
        user: CurrentUser | None = None,
    ) -> _StepRun:
        """执行单个数据步骤（两阶段生成 → 执行 + 回灌重试），失败隔离为步骤错误行。

        C3 修复：流式（`_streamMultiStep`）与非流式（`_executeMultiStep`）共用本
        helper，两条路径自此同源（此前的教训是「只改一条路径」必然漂移）。

        此前步骤内的硬失败（生成抛错 / 执行 + 回灌重试均失败）直接穿透到 API 层：
        已完成步骤的数据与已花的 token 全部作废，对外 500 / internal 错误事件。
        现在收敛为 `StepResult(error=..., sql=None)` —— sql=None 是失败标记，
        同时保证「无数据」不会被下游 prompt 渲染成「结果为 0 行」。

        pinned_release_id / direct_only（P2 D16）：**本轮已定的那一版发布**
        （多步的一轮里各数据步必须同一口径）。`direct_only=True` 表示本轮
        确定直读 ⇒ 这一步也直读（不许从运行记录捞回上一轮的旧钉住）。
        """
        # 失败尝试的用量（spec §6.2）：`tokens` / `cost` 要到生成阶段之后才
        # 累加，一旦异常从本方法**逃逸**（召回 / 落账 / 图表等意外失败），调用点
        # 的 `getattr(exc, "tokens_used", 0)` 就兜底成 0 —— 钱已经花了，记 0 就是
        # 漏计。故先把容器置零，任何逃逸路径都在 `except` 里带上当时已累计的用量。
        tokens = 0
        cost: Decimal = Decimal("0")
        model_name: str | None = None
        try:
            injection_text = ctx.inject_to_prompt(step_plan.index)
            # 每步独立召回：完整多步问法与子问题语义不同，共享召回（pc.classes）
            # 可能缺当前步骤需要的类（如步骤问"物料"但召回只命中供应商相关表）。
            # 合并策略：步骤召回 ∪ 共享召回（保跨步骤 JOIN 连通），步骤召回在前。
            pc = await self._recallForStep(session, pc, step_plan, user=user)
            # ★ NEW: sub-question 改写 hook（feat-qwen-multistep-uplift）
            # 仅 Qwen 系列 + 命中对比/对照/地点模式时改写；其他模型 / 无匹配 → 原样透传。
            try:
                model_name_for_rewrite = (pc.selected.model_name or "") if pc.selected else ""
                rewrite_result = self._subquestionRewriter.rewrite(
                    sub_question=step_plan.sub_question,
                    prev_results=ctx.completed_steps,
                    model_name=model_name_for_rewrite,
                )
                if rewrite_result.rewritten is not None:
                    logger.info(
                        "sub-question 改写命中 template=%s", rewrite_result.template_id,
                    )
                    step_plan = replace(step_plan, sub_question=rewrite_result.rewritten)
            except Exception:  # noqa: BLE001
                logger.warning("sub-question 改写 hook 异常，原 step_plan 保留", exc_info=True)
            try:
                outcome = await self._planAndGenerateSql(
                    session, dto, pc, IntentType.NEW_QUERY, state,
                    sub_question=step_plan.sub_question, injection_text=injection_text,
                    global_filters=ctx.global_filters,
                    # P2 D16：本轮已定的那一版发布（各数据步同一口径）。
                    pinned_release_id=pinned_release_id,
                    direct_only=direct_only,
                    # 文档依据（G2）需要用户身份；多步各数据步同样透传。
                    user=user,
                )
            except Exception as exc:
                logger.warning(
                    "多步步骤查询生成失败，隔离该步骤: step=%s", step_plan.index, exc_info=True,
                )
                return _StepRun(result=_failedStepResult(
                    step_plan, _stepFailedError(exc, _STEP_GEN_FAILED_PREFIX),
                ))

            # 生成阶段的 token 无论后续是否执行成功都已花掉，照旧计入总量（核心约束 #3）
            tokens = (
                outcome.promptTokens + outcome.completionTokens
                + outcome.wasted[0] + outcome.wasted[1]
            )
            cost = self._costForSql(outcome, pc.selected)
            model_name = (outcome.sqlConfig or pc.selected).model_name

            if outcome.sql is None or outcome.plan is None or outcome.plan.isUnanswerable:
                # 软失败（LLM 判定无法回答）：非硬异常，一直就是步骤级隔离
                # P2 D16：**这两个字段不能丢**。本步的钉住可能已经失效了
                # （钉住的那一版被删 ⇒ 降级直读 ⇒ pinInvalidated=True）⇒
                # 丢了 ⇒ 运行记录保留那个已经用不了的钉住 ⇒ 下一轮继续钉它 ⇒
                # 每轮都降级、每轮一条 WARNING ⇒ **死钉永不自愈**。
                return _StepRun(
                    result=_failedStepResult(step_plan, _MSG_STEP_UNANSWERABLE),
                    tokens=tokens, cost=cost, modelName=model_name,
                    semanticReleaseId=getattr(outcome, "semanticReleaseId", None),
                    pinInvalidated=getattr(outcome, "pinInvalidated", False),
                )

            try:
                data, final_sql, retry_tokens, retry_result = await self._runQueryWithRetry(
                    session, dto, pc, outcome,
                    # C4：重试必须沿用本步骤的子问题与前序注入（否则退回原始复合问题，
                    # 丢子问题范围与「前序步骤结果」约束，与本步首次生成口径不一致）
                    question=step_plan.sub_question, prior_state=injection_text,
                    # 主问题作 scopeQuestion（多步显式传入，单步调用方不传）：供计划阶段的
                    # 「主问题 ∪ 子问题」并集判定沿用
                    scope_question=dto.question,
                    # 批 4 Task 4.1：重试沿用本步首次生成的文档依据（口径一致）。
                    documentContext=outcome.documentContext,
                )
                # P2 D16：重试生成的那条 SQL 就是本步**实际执行**的 SQL ⇒ 口径载体
                # 是它（重试可能换版）⇒ 本步产物与运行记录都要按它记。
                outcome = _mergeExecutedRelease(outcome, retry_result)
            except Exception as exc:
                logger.warning(
                    "多步步骤执行失败（含回灌重试），隔离该步骤: step=%s",
                    step_plan.index, exc_info=True,
                )
                # 回灌重试的**生成** token 也随异常交回：重试生成成功、重试执行又失败时，
                # 那次生成同样花了钱，必须落账并计入总量（核心约束 #3——失败路径也是计量路径）
                retryUsage = await self._accountRetryGenUsage(session, dto, exc, pc, outcome)
                if retryUsage is not None:
                    tokens += retryUsage.tokens
                    cost += retryUsage.cost
                    model_name = retryUsage.modelName
                return _StepRun(
                    result=_failedStepResult(step_plan, _stepFailedError(exc, _STEP_EXEC_FAILED_PREFIX)),
                    tokens=tokens, cost=cost, modelName=model_name,
                )

            if retry_tokens[0] or retry_tokens[1]:
                retry_cfg = outcome.sqlConfig or pc.selected
                tokens += retry_tokens[0] + retry_tokens[1]
                cost += self._costFor(retry_cfg, retry_tokens[0], retry_tokens[1])
                await self._recordUsage(
                    session, dto.sessionId, retry_cfg,
                    retry_tokens[0], retry_tokens[1], purpose=USAGE_PURPOSE_NL2SQL,
                )
                model_name = retry_cfg.model_name

            # 后台存储查询向量（用子问题，便于 few-shot 精确匹配）
            self._spawnEmbedding(dto, final_sql, question=step_plan.sub_question)
            chartType, chartOption, tableOption, rationale, chartPt, chartCt, chartCached = await self._stepChart(
                session, dto, pc, ctx, step_plan, data, outcome.plan,
            )
            if chartPt or chartCt:
                # 图表阶段（标签分类）的 token 也是这一步花的，计入步骤总量（核心约束 #3）。
                # 分类调用挤掉了旧版「让 LLM 写 option」那一次，故总量口径未变。
                cacheHitMultiplier = await _readFloatConfig(
                    session, "LLM_CACHE_HIT_MULTIPLIER", 0.0,
                )
                tokens += chartPt + chartCt
                cost += self._costFor(
                    pc.selected, chartPt, chartCt,
                    cachedTokens=chartCached, cacheHitMultiplier=cacheHitMultiplier,
                )
            return _StepRun(
                result=StepResult(
                    step_index=step_plan.index,
                    description=step_plan.description,
                    sub_question=step_plan.sub_question,
                    sql=final_sql,
                    data=data,
                    summary=self._summarizeStepData(data),
                    selected_classes=list(outcome.plan.selectedClasses) if outcome.plan else [],
                    chart_type=chartType.value,
                    chart_option=chartOption,
                    table_option=tableOption,
                    visual_rationale=rationale,
                    query_plan=outcome.plan,
                ),
                tokens=tokens, cost=cost, modelName=model_name, plan=outcome.plan,
                chart_label_calls=1 if (chartPt or chartCt) else 0,
                # P2 D16：本步的 schema 文本实际用到的发布 id（None = 直读）。
                semanticReleaseId=getattr(outcome, "semanticReleaseId", None),
                # P2 D16：本步尝试过钉住但没用上 ⇒ 调用方据此清掉运行记录里的钉住。
                pinInvalidated=getattr(outcome, "pinInvalidated", False),
            )
        except Exception as exc:
            # 更早的阶段（还没产生任何用量）失败时 tokens/cost 仍是 0 —— 那确实
            # 没有可计费响应，记 0 是**正确**的，**禁止**为了凑数传假值。
            exc.tokens_used = tokens
            exc.cost_used = float(cost)
            raise

    async def _stepChart(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        ctx: StepExecutionContext,
        step_plan: StepPlan,
        data: list[dict],
        plan: QueryPlan | None,
    ) -> tuple[ChartType, dict, dict | None, dict | None, int, int, int | None]:
        """为单个步骤出图（每条流水线一个 kind + 一份结构化的 option）。

        与单步路径共用同一个 `_chartStep`：决策引擎按**该步自己的** plan/列/数据
        选型，spec 由 plan 的 alias/目标派生，渲染器产出不含颜色的 option。

        两处刻意的差异：

        1. **问句用子问题**，不是用户的原始复合问题。「第二步的占比是多少」这类
           线索只在子问题里；拿原始问句去问分类器，等于让它按别的问题判这一步。
        2. **分类调用有预算**（`ctx.chart_label_used`）：多步每步都可能落进歧义
           分支，N 步就是 N 次额外 LLM 往返。一轮只允许一次，其余步骤按规则原判
           出图 —— 最坏是「不如意但画得出」，不会是空白图。

        出图失败不阻断步骤：`buildChart` 自身设计为不抛，这里再兜一层，
        降级成表格负载（**形态与 chartType 一致** —— 说 table 就给 {columns, rows}，
        免得前端按 chartType 选了渲染器却拿到空 option 画空白）。
        """
        question = step_plan.sub_question or dto.question
        stepDto = dto.model_copy(update={"question": question})
        allowLabel = not ctx.chart_label_used
        try:
            return await self._chartStep(
                session,
                stepDto,
                pc if allowLabel else replace(pc, client=None),
                data,
                None,
                plan,
            )
        except Exception:
            logger.warning(
                "多步步骤出图失败，降级表格: step=%s", step_plan.index, exc_info=True,
            )
            columns = list(data[0].keys()) if data else []
            # 降级成表格：TABLE 不附第二份表（tableOption=None）；图是意外失败降出来的，
            # 没有判断依据可发（rationale=None，前端不渲染理由而非编造一个）。
            return ChartType.TABLE, {"columns": columns, "rows": data}, None, None, 0, 0, 0

    async def _recallForStep(
        self, session: AsyncSession, pc: _PipelineContext, step_plan: StepPlan,
        *,
        user: CurrentUser | None = None,
    ) -> _PipelineContext:
        """步骤级召回：用 sub_question 重新召回类，与共享召回合并。

        完整多步问法召回的 classes 面向整个问题，常缺单步所需的类（如第二步
        问"物料"但共享召回只命中供应商表）。步骤召回 ∪ 共享召回：步骤召回在前
        （相关性更高），共享召回殿后（保跨步骤 JOIN 连通所需的中间类）。
        召回失败时降级沿用共享 pc.classes，不阻断步骤执行。

        步骤召回的候选集先按数据源过滤（2026-11-19），与共享召回同口径；
        再按用户有效授权表集过滤（P4 纵深第二层，不是安全边界）。
        """
        try:
            all_classes = await self._ontology.listClasses(session)
            # 步骤级召回也要跨源过滤（2026-11-19 第三调用点）：共享召回的候选集
            # 已过滤，此处重新全局取类若不过滤，别源登记的物理表会随步骤召回混进
            # schema（生产事故 main_data_supplier → ORA-00942）；关键词锚定让这条
            # 路径按问句字面确定性命中，比向量路径更易复现 ⇒ 必须同口径过滤。
            datasourceId = getattr(pc.ds, "id", None)
            all_classes, ds_disclosure = await applyDatasourceRecallFilter(
                session, all_classes, datasourceId=datasourceId,
            )
            all_classes, _ = await applyTableAclRecallFilter(
                session, all_classes, datasourceId=datasourceId,
                userId=user.dbUserId if user is not None else None,
            )
            step_classes, _ = await self._selectRelevantClasses(
                session, step_plan.sub_question, all_classes,
                isDatasourceScoped=isRecallDatasourceScoped(ds_disclosure),
            )
        except Exception:
            logger.warning(
                "步骤级召回失败，沿用共享召回: step=%s", step_plan.index, exc_info=True,
            )
            return pc
        seen: set = set()
        merged: list = []
        for cls in list(step_classes) + list(pc.classes):
            key = cls.id if getattr(cls, "id", None) is not None else cls.class_name
            if key in seen:
                continue
            seen.add(key)
            merged.append(cls)
        return replace(pc, classes=merged)

    @staticmethod
    def _isOversizedPlan(plan: MultiStepPlan) -> bool:
        """计划的数据步数是否超上限（汇总步不占额度）。

        执行缝的守门谓词。planner 负责**如实上报**步数，这里负责**受不受理**——
        分成两处是因为拒收文案要说得出真实步数：planner 若自行截断，N 恒为上限值。
        """
        return len(plan.data_steps) > MAX_PLAN_DATA_STEPS

    @staticmethod
    def _oversizedStepResult(dto: ChatRequest) -> StepResult:
        """超限拒收的**唯一**单步卡片定义，流式与非流式共用。

        两条路径都必须给出这张卡（而非空 steps）：前端 MultiStepPlanCard 仅在
        steps 非空时挂载，留空会把固定文案渲染成一段没有归属的裸文字；而非流式
        「无法回答」分支（chat_service `_unanswerableResponse`）早已为同一理由
        填卡。抽成一处是因为两侧文案一旦各写一份，就是本项目反复出现的
        「流式/非流式漂移」缺陷类型。
        """
        return StepResult(
            step_index=0,
            description="超出步数上限",
            sub_question=dto.question,
            sql=None,
            data=None,
            summary="该问题需要的步骤数超出上限",
        )

    async def _rejectOversizedPlan(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        multiStepPlan: MultiStepPlan,
        *,
        total_cost: Decimal,
        _t0: float,
        userId: int | None = None,  # P0-3
    ) -> str:
        """超限计划的固定回答：落库 + 存状态，返回文案；不做任何执行。

        与 `_finalizeMultiStepDegrade` 同构（流式/非流式共用同一入口，避免两条路径
        再次漂移），差别只在语义：这里是「按上限拒收」而非「执行失败」，故不写
        warning 级降级日志、也不重试——重试只会拿到同样超限的计划。

        落库与 `_saveQueryState`（plan/sql 均 None）不能省：否则历史里留下悬空的
        user 轮，且下一轮追问会锚到更早的问题（静默答错）。
        """
        steps = len(multiStepPlan.data_steps)
        answer = MSG_PLAN_TOO_MANY_STEPS.format(steps=steps, limit=MAX_PLAN_DATA_STEPS)
        logger.info(
            "拆步超限，按上限拒收（%d 步 > %d 步）: %s",
            steps, MAX_PLAN_DATA_STEPS, dto.question,
        )
        await self._storeSessionMessages(
            session, dto.sessionId, dto.question, answer, None,
            routing_layer=ROUTING_LAYER_L2,
            latency_ms=int((time.monotonic() - _t0) * 1000),
            token_cost_usd=float(total_cost),
        )
        await self._saveQueryState(
            session, dto.sessionId,
            question=dto.question, plan=None, sql=None, resultColumns=[],
            userId=userId,
            datasourceId=dto.datasourceId,
            # P2 D16：计划过大被拒 ⇒ 这一轮**没渲染过 schema** ⇒ 没有口径载体
            # ⇒ None ⇒ 保留既有钉住（别把上一轮钉住的版本弄丢）。
            # 也没尝试过钉住 ⇒ 失效信号显式为 False（不许清）。
            semanticReleaseId=None,
            pinInvalidated=False,
        )
        return answer

    async def _executeMultiStep(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        multiStepPlan: MultiStepPlan,
        state: SessionQueryState | None,
        *,
        initial_tokens: int = 0,
        initial_cost: Decimal = Decimal("0"),
        _t0: float,
        global_filters: GlobalFilters | None = None,
        semanticState: InheritedState | None = None,
        priorSnapshot: dict | None = None,
        userId: int | None = None,  # P0-3
        user: CurrentUser | None = None,
    ) -> ChatResponse:
        """顺序执行每个子步骤，最后调用 StepAggregator 汇总，返回完整多步响应。

        每步复用 _planAndGenerateSql（两阶段 + 重试降级）；
        每步失败记录 error 字段，不阻断后续步骤（线性多步，失败隔离）；
        最后一步聚合调用 StepAggregator 生成最终回答。

        initial_tokens/initial_cost：进入多步前已消耗的 token/成本（拆步判定、或
        单步失败回退时已消耗的单步生成），计入响应 tokensUsed/cost，保证与审计行一致。

        _t0：调用方传入的计时起点（来自 _handleGenericQuery 入口计时）。

        semanticState / priorSnapshot（R1 B5 HIGH-1 修复）：多步 B/C 路径的追问改写
        重跑（首次进入多步时才有 semanticState；priorSnapshot 是上一轮快照）。
        经 _resolveInheritedState 计算后写入 inheritance_snapshot，支持下一轮追问。
        """
        if self._isOversizedPlan(multiStepPlan):
            # 在任何数据步之前返回：拒收不是「执行失败」，更不该先烧掉前几步的
            # SQL 生成再收尾（那正是本改动要消灭的形态——静默截断）。
            answer = await self._rejectOversizedPlan(
                session, dto, multiStepPlan,
                total_cost=initial_cost, _t0=_t0,
                userId=userId,
            )
            return ChatResponse(
                answer=answer,
                intent="multi_step",
                # 一张拒收卡，不是空 steps：与流式路径、与「无法回答」分支同型
                # （理由见 _oversizedStepResult）。
                steps=[_step_result_to_read(self._oversizedStepResult(dto))],
                tokensUsed=initial_tokens,
                cost=float(initial_cost),
                latency_ms=int((time.monotonic() - _t0) * 1000),
                modelName=None,
            )

        ctx = StepExecutionContext(
            datasource_type=pc.ds.type,
            oracle_version=pc.ds.oracle_version,
            schema_prefix=pc.ds.username,
            context=pc.contextPrompt,
            global_filters=global_filters,
        )
        completed: list[StepResult] = []
        total_tokens = initial_tokens
        total_cost = initial_cost
        last_model_name: str | None = None
        # 最后一个成功数据步骤的 plan/sql/data，用于保存查询状态支持下一轮追问
        last_plan: QueryPlan | None = None
        last_sql: str | None = None
        last_data: list[dict] = []
        # P2 D16：最后一个成功数据步骤用到的语义发布 id（None = 直读）。
        # 记进运行记录 ⇒ 下一轮钉住同一版 ⇒ 重放口径一致。
        last_release_id: int | None = None
        # P2 D16：本轮**已定**的口径（各数据步必须同一版发布）。
        # round_release_id = 本轮钉住的那一版（None = 本轮确定直读）；
        # round_direct = True 表示本轮确定直读（不许后续步去捞回旧钉住）。
        # 两者在**第一个成功的数据步**之后才定下来（失败步没产出 SQL，
        # 不构成口径）⇒ 初始都为 None（= 还没定，第一步照旧解析）。
        round_release_id: int | None = None
        round_direct: bool = False
        # P2 D16：本轮是否出现过「钉住失效」（那一版用不了了）。
        # ⇒ 运行记录据此**清掉**那个钉住（否则下一轮继续钉它 = 死钉）。
        pin_invalidated: bool = False

        # 落库只针对**数据步**（汇总步不执行 SQL、没有 sql/data 可落）。
        # 汇总步仍计入 completedCount（见下方 early-return 封口），故 runStatusFor
        # 的分母用 len(multiStepPlan.steps)（含汇总步）而不是 len(subQuestions)。
        # `totalSteps` 也传这同一个数（IMP-7）：`total_steps` / `completed_steps` /
        # 收尾哨兵 `current_step_idx` 三者必须同源，否则正常计划落库成 3/2。
        subQuestions = [s.description or s.sub_question for s in multiStepPlan.data_steps]
        # 续跑分支 + 新建分支的唯一实现（与流式共用同一 mixin 方法，见 (c) 裁决）。
        run, startIndex = await self._beginRunForRequest(
            session, dto,
            subQuestions=subQuestions,
            totalSteps=len(multiStepPlan.steps),
        )
        persisted = await persistence.loadSteps(session, run.id) if run is not None else []
        stepsByIdx = {s.step_index: s for s in persisted}
        # 计数器**绝不能**复用上面那个 completed 列表（list[StepResult]，是
        # _hasDataStepResult / _multiStepResponse 的入参）；这里一律用 int。
        completedCount = 0
        anyFailed = False
        stepDependencies: dict[int, object] = {}

        for index, step_plan in enumerate(multiStepPlan.steps):
            if await self._shouldSkipStep(index, startIndex):
                # 续跑：更早的步已 succeeded。跳过执行但**照样计入完成数**（理由见
                # `_shouldSkipStep` 的文档字符串）。
                completedCount += 1
                continue
            if step_plan.aggregation_only:
                if not _hasDataStepResult(completed):
                    # 所有数据步骤都失败：汇总 LLM 拿到的只有错误行，只会编造结论
                    # ⇒ 跳过汇总，落到循环后的降级收尾（如实告知失败）
                    logger.warning("多步数据步骤全部失败，跳过汇总步骤")
                    continue
                # 汇总步骤：跳过 SQL 执行，调用 StepAggregator
                # Task 2：await 不能写进 lambda，阈值在 lambda 外先算好再捕获。
                full_data_threshold = await loadFullDataThreshold(session)
                agg_resp = await self._callWithFallback(
                    session, dto.sessionId, pc.configs, pc.selected, "answer",
                    lambda cfg: self._stepAggregator.aggregate(
                        dto.question, multiStepPlan, completed,
                        self._llmFactory(cfg), cfg.model_name,
                        history=pc.contextPrompt,
                        full_data_threshold=full_data_threshold,
                    ),
                    forced=pc.forcedModel,
                )
                # Think_Hide（feat-think-hide）：汇总答案按系统参数剥离 <think> 思维链
                agg_content = await applyThinkPolicy(session, agg_resp[0].content)
                # 「治理优化」章节（chat 输出中文化 2026-12-10 升级）：汇总各数据步的 hints/labels 追加
                # 到正文末尾；随后直接落库 ⇒ 落库文本与前端所见一致。
                stepHints, stepLabels = hintsFromSteps(completed)
                agg_content = appendFieldHints(
                    agg_content, stepHints, columnLabels=stepLabels,
                )
                agg_config = agg_resp[1]
                agg_pt = agg_resp[0].promptTokens
                agg_ct = agg_resp[0].completionTokens
                wasted_pt, wasted_ct = agg_resp[2]
                total_tokens += agg_pt + agg_ct + wasted_pt + wasted_ct
                total_cost += self._costFor(agg_config, agg_pt, agg_ct)
                total_cost += self._costFor(pc.selected, wasted_pt, wasted_ct)
                last_model_name = agg_config.model_name
                await self._recordUsage(
                    session, dto.sessionId, agg_config,
                    agg_pt, agg_ct, purpose=USAGE_PURPOSE_ANSWER,
                )
                stepPolicyVersion = await readPolicyVersionForSteps(session)
                await self._storeSessionMessages(
                    session, dto.sessionId, dto.question, agg_content, None,
                    routing_layer=ROUTING_LAYER_L2,
                    latency_ms=int((time.monotonic() - _t0) * 1000),
                    token_cost_usd=float(total_cost),
                    # P1-03.T04：本体发布号（最后成功数据步用到的语义发布 id）。
                    semantic_release_id=last_release_id,
                    # 汇总步是纯文字、无图；每步的图已在各自 steps 里落库
                    # （0107 补 rationale：顶层不附图，SUMMARY_TEXT_ONLY 解释为什么）。
                    # 2026-10-31：快照与非流式/流式共用同一构造，防两路漂移。
                    **multiStepSummaryPersistFields(
                        plan=multiStepPlan,
                        stepsByIdx=stepsByIdx,
                        completed=completed,
                        run=run,
                        stepDependencies=stepDependencies,
                        policyVersion=stepPolicyVersion,
                    ),
                )
                # B5 HIGH-1：计算 inheritance_snapshot（支持下一轮追问链路）。
                # semanticState 可能为 None（如 B/C 路径直接进多步无 A7 输出），
                # _resolveInheritedState 有完整降级，priorSnapshot 在入口已计算。
                snap = self._inheritedStateToSnapshot(self._resolveInheritedState(
                    semanticState=None,  # 多步内部无新的 A7 抽取，用 None
                    priorSnapshot=priorSnapshot,
                    question=dto.question,
                ))
                # 保存查询状态：用最后一个数据步骤的 plan/sql，支持下一轮 REFINE/FOLLOW_UP
                await self._saveQueryState(
                    session, dto.sessionId,
                    question=dto.question, plan=last_plan, sql=last_sql,
                    resultColumns=self._columns(last_data),
                    inheritance_snapshot=snap,
                    userId=userId,
                    datasourceId=dto.datasourceId,
                    # P2 D16：本轮（最后一个数据步）实际用的发布 id ⇒ 下一轮钉住同一版。
                    semanticReleaseId=last_release_id,
                    # P2 D16：本轮出现过钉住失效 ⇒ 清掉那个钉住（死钉自愈）。
                    pinInvalidated=pin_invalidated,
                )
                affinity = await self._buildAffinityStatus(
                    session, dto.sessionId, agg_config.id, agg_config.model_name,
                )
                # v3.1 B6（M7）：多步出数据后的可选假设后处理（best-effort，不阻断）
                hypotheses = await self._maybeGenerateHypotheses(
                    session, dto.sessionId, dto.question, pc, data=last_data,
                )
                # 汇总步是纯文字：顶层不带图，rationale 告诉前端「为什么这里没有图」
                #
                # 本 return 在**循环体内**，走不到循环之后的统一 _closeRun ⇒ 计划含
                # 汇总步时（线上常态）run 会永远停在 running（僵尸），必须在此封口。
                # 汇总步本身也算「跑完了」，不 +1 的话 completedCount 永远 <
                # len(steps)（分母含汇总步）⇒ runStatusFor 把成功的 run 判成 failed。
                completedCount += 1
                # _closeRun 自己就 `if run is None: return`（kill switch 关掉时 run=None），
                # 不需要外面再包一层判断。
                await self._closeRun(
                    session, run,
                    status=runStatusFor(
                        completedCount, len(multiStepPlan.steps), anyFailed
                    ),
                    completedSteps=completedCount,
                    currentStepIdx=len(multiStepPlan.steps),
                )
                await session.commit()
                return _multiStepResponse(
                    answer=agg_content,
                    completed=completed,
                    tokensUsed=total_tokens,
                    cost=total_cost,
                    t0=_t0,
                    visualRationale=summaryTextOnlyRationale().to_dict(),
                    data=last_data or None,
                    modelName=last_model_name,
                    affinityStatus=affinity,
                    classRecall=pc.recall,
                    hypotheses=hypotheses or None,
                    queryPlan=last_plan,
                )

            # 数据查询步骤：共用 helper（生成 → 执行 + 回灌重试），失败隔离为 error 行
            # 压缩判定必须发生在**构造本步 prompt 之前**：超阈值时把更早的已成功步
            # 压成 data_compressed，本步注入的是压缩后的那份（本步自己用原始 data）。
            if run is not None:
                await self._maybeCompressPriorSteps(
                    session, run, persisted, nextStepIdx=index,
                    maxInputTokens=_maxInputTokens(pc),
                    injectionText=ctx.inject_to_prompt(index),
                )
            if run is not None:
                await persistence.markStepRunning(session, stepsByIdx[index])
            # 瞬态重试：brief Step 4 的「二选一」取**选项 B** —— 不在此处包
            # `runWithTransientRetry`，保留对 `_executeDataStep` 的原样调用，只在
            # 异常分支接 `_persistStepFailure`。依据：`_executeDataStep` 内部
            # （`_runQueryWithRetry` / 生成阶段的 `_planAndGenerateSql`）已自带瞬态
            # 重试与回灌重试，外层再包一层会让「本步已花掉的用量」在重试间被重复计账
            # 且无新收益；且该 helper 绝大多数失败是**返回** error 行而非抛出（见下方
            # 软失败分支），包一层也覆盖不到。
            depStepId = stepDependencyId(
                str(run.id) if run is not None else None,
                stepsByIdx.get(index),
                index,
            )
            try:
                with stepDependencyScope(depStepId):
                    # V1.4 A03.01：把**步骤号**放进统一执行上下文 ⇒ 本步落下
                    # 的 SQL / 指标证据带 ``step_id``（此前恒 NULL = 未知）。
                    # ⚠️ 受 ``V14_A03_BINDING_MODE`` 约束（默认 legacy ⇒ 旧行为）。
                    with (
                        stepExecutionScope(depStepId)
                        if stepIdScopeEnabled()
                        else nullcontext()
                    ):
                        stepRun = await self._executeDataStep(
                            session, dto, pc, ctx, step_plan, state,
                            # P2 D16：本轮已定的口径往下传 ⇒ 各数据步同一版发布。
                            pinned_release_id=round_release_id,
                            direct_only=round_direct,
                            user=user,
                        )
            except Exception as exc:  # noqa: BLE001 - 步骤级隔离：单步硬失败不阻断后续步
                logger.warning("多步步骤硬失败，隔离该步骤: step=%d", index, exc_info=True)
                if run is not None:
                    await self._recordHardFailure(session, run, stepsByIdx[index], exc)
                    anyFailed = True
                continue
            stepDep = peekStepDecision(depStepId)
            if stepDep is not None and stepRun.result.sql is not None:
                stepDependencies[index] = stepDep
            total_tokens += stepRun.tokens
            total_cost += stepRun.cost
            if stepRun.modelName:
                last_model_name = stepRun.modelName
            completed.append(stepRun.result)
            if stepRun.result.sql is None:
                # 软失败（LLM 判无法回答 / 执行 + 回灌重试均失败）不是异常：_executeDataStep
                # 已把它收敛为 error 行（sql=None 是失败标记）。终态仍需落 failed
                # （spec §6.3），否则该步永远停在 running —— 既没有终态事件，也让
                # runStatusFor 看不到这次失败。
                #
                # 失败记档走软失败入口：spec §6.1 要求软失败同样落 last_error /
                # last_error_kind / attempt_count（异常本体已丢，只有错误文案）。
                # 用量只记一次（记在软失败入口）—— finishStep 会**累加** tokens/cost，
                # 两处都传就双记。
                if run is not None:
                    await self._recordSoftFailure(
                        session, stepsByIdx[index],
                        message=stepRun.result.error or "", kind=ERROR_KIND_PERMANENT,
                        run=run, tokens=stepRun.tokens, cost=stepRun.cost,
                    )
                    anyFailed = True
            elif run is not None:
                await self._persistStepSuccess(
                    session, stepsByIdx[index],
                    sql=stepRun.result.sql, data=stepRun.result.data,
                    chartOption=stepRun.result.chart_option,
                    modelUsed=stepRun.modelName,
                    tokens=stepRun.tokens, cost=stepRun.cost,
                )
                completedCount += 1
            ctx = ctx.with_step(stepRun.result, chartLabelUsed=stepRun.chart_label_calls > 0)
            # P2 D16：钉住失效**不论这一步成功与否**都要累计 ——
            # 失败步同样可能发现「钉住的那一版已被删」（降级直读）⇒ 必须让
            # 运行记录清掉那个钉住 ⇒ 死钉自愈。只在成功分支累计 ⇒ 死钉永不自愈。
            pin_invalidated = pin_invalidated or stepRun.pinInvalidated
            if stepRun.result.sql is not None:
                # 只有成功步骤才更新追问锚点：失败步骤没有 SQL/数据可作下一轮基准
                last_plan = stepRun.plan
                last_sql = stepRun.result.sql
                last_data = stepRun.result.data
                last_release_id = stepRun.semanticReleaseId
                # P2 D16：本轮口径就此定下（后续数据步都按它走）：
                # 拿到了发布 ⇒ 后续步钉住那一版；没拿到 ⇒ 后续步确定直读
                # （不许中途从运行记录捞回旧钉住 ⇒ 同一轮里两步口径不一致）。
                round_release_id = stepRun.semanticReleaseId
                round_direct = stepRun.semanticReleaseId is None

        # 计划里没有汇总步（异常形态）时的统一收尾。分母用 len(multiStepPlan.steps)
        # （含汇总步）与汇总分支的封口同口径。
        await self._closeRun(
            session, run,
            status=runStatusFor(
                completedCount, len(multiStepPlan.steps), anyFailed
            ),
            completedSteps=completedCount,
            # run 已收尾，指针挪到末尾；resume 用的是 Task 7 prepareResume 另写的值，
            # 不读这里。
            currentStepIdx=len(multiStepPlan.steps),
        )
        await session.commit()

        # 所有步骤都不是 aggregation_only（异常），降级为普通回答
        answer = await self._finalizeMultiStepDegrade(
            session, dto, completed,
            last_plan=last_plan, last_sql=last_sql, last_data=last_data,
            # P2 D16：降级收尾同样记下本轮用到的发布 id。
            last_release_id=last_release_id,
            # P2 D16：本轮出现过钉住失效 ⇒ 清掉那个钉住。
            pin_invalidated=pin_invalidated,
            total_cost=total_cost, _t0=_t0,
            inheritance_snapshot=priorSnapshot,  # B5 HIGH-1：传递用于下一轮追问
            userId=userId,
        )
        # v3.1 B6（M7）：降级收尾同样接假设后处理（last_data 为空时静默跳过）
        hypotheses = await self._maybeGenerateHypotheses(
            session, dto.sessionId, dto.question, pc, data=last_data,
        )
        # 降级收尾同样是纯文字收尾：顶层不带图，rationale 解释「为什么这里没有图」
        return _multiStepResponse(
            answer=answer,
            completed=completed,
            tokensUsed=total_tokens,
            cost=total_cost,
            t0=_t0,
            visualRationale=summaryTextOnlyRationale().to_dict(),
            data=last_data or None,
            modelName=last_model_name,
            hypotheses=hypotheses or None,
            queryPlan=last_plan,
        )

    async def _finalizeMultiStepDegrade(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        completed: list[StepResult],
        *,
        last_plan: QueryPlan | None,
        last_sql: str | None,
        last_data: list[dict],
        total_cost: Decimal,
        _t0: float,
        inheritance_snapshot: dict | None = None,
        userId: int | None = None,  # P0-3
        last_release_id: int | None = None,  # P2 D16
        pin_invalidated: bool = False,  # P2 D16
    ) -> str:
        """无汇总步骤时的降级收尾：落库 + 保存查询状态，返回给用户的文案。

        流式（`_streamMultiStep`）与非流式（`_executeMultiStep`）共用，避免再次
        出现「只改一条路径」的偏差。

        此前两条路径都只返回文案、**不写状态**：assistant 消息缺失（历史里留下
        悬空的 user 轮），`last_question`/`last_sql` 停在上一轮 → 下一轮追问会
        锚到更早的问题（静默答错）或退化成无锚点的单轮查询。文案也如实区分
        「数据步已成功、只差汇总」与「整体失败」，前者不该说成「执行异常」。

        inheritance_snapshot（B5 HIGH-1）：多步 B/C 降级路径的快照，支持下一轮追问。
        """
        succeeded = [r for r in completed if r.sql is not None]
        if succeeded:
            answer = MSG_MULTI_STEP_DEGRADE_PARTIAL.format(
                done=len(succeeded), total=len(completed),
            )
        else:
            answer = MSG_MULTI_STEP_DEGRADE_FAILED
        logger.warning(
            "多步执行异常：无可用的 aggregation 步骤，降级收尾（成功 %d / 共 %d 步）",
            len(succeeded), len(completed),
        )
        await self._storeSessionMessages(
            session, dto.sessionId, dto.question, answer, last_sql,
            routing_layer=ROUTING_LAYER_L2,
            latency_ms=int((time.monotonic() - _t0) * 1000),
            token_cost_usd=float(total_cost),
            chart_type=None,
            chart_option=None,
            # 0107：降级收尾同为纯文字，SUMMARY_TEXT_ONLY 解释「为什么这里没有图」。
            table_option=None,
            visual_rationale=summaryTextOnlyRationale().to_dict(),
            # P1-03.T04：本体发布号（同汇总分支）。
            semantic_release_id=last_release_id,
        )
        await self._saveQueryState(
            session, dto.sessionId,
            question=dto.question, plan=last_plan, sql=last_sql,
            resultColumns=self._columns(last_data),
            inheritance_snapshot=inheritance_snapshot,
            userId=userId,
            datasourceId=dto.datasourceId,
            # P2 D16：本轮实际用的发布 id ⇒ 下一轮钉住同一版。
            semanticReleaseId=last_release_id,
            # P2 D16：本轮出现过钉住失效 ⇒ 清掉那个钉住（死钉自愈）。
            pinInvalidated=pin_invalidated,
        )
        return answer

    def _summarizeStepData(self, data: list[dict]) -> str:
        """生成数据的一句话摘要（数值列的 max/min/sum）。空数据返回'（无数据）'。

        数值列识别同时覆盖 int/float/Decimal（业务库数值列常以 Decimal 返回）。
        """
        if not data:
            return "（无数据）"
        try:
            numeric_keys = [
                k for k, v in data[0].items()
                if isinstance(v, (int, float, Decimal))
            ]
            if not numeric_keys:
                return f"（{len(data)} 行结果）"
            parts = []
            for key in numeric_keys[:3]:
                vals = [
                    row[key] for row in data
                    if isinstance(row.get(key), (int, float, Decimal))
                ]
                if vals:
                    parts.append(f"{key} 范围: {min(vals):.2f}~{max(vals):.2f}")
            return "; ".join(parts) if parts else f"（{len(data)} 行结果）"
        except Exception:
            return f"（{len(data)} 行结果）"
