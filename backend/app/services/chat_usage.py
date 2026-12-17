"""查询执行 / 用量 / 成本 / 图表（ChatService 的 UsageMixin）。

SQL 执行（含回灌重试）、图表生成、自然语言回答三条流水线段，加上贯穿全程的
Token 计量与成本落账：`_recordUsage`（有 ModelConfig）/ `_recordDirectUsage`
（Agent/Tool 路径无配置透传）两条写入口，`_costFor`/`_costForSql`/`_summarizeUsage`
计算成本，`_consumedTokens` 从异常回收失败路径用量（M4）。
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ChartType
from app.domain.exceptions import Nl2SqlError
from app.domain.models import LlmConfig
from app.domain.query_plan import QueryPlan
from app.domain.schemas import ChatRequest
from app.infrastructure.llm.base_client import LlmMessage
# 4-1（feat-token-cache）：_readFloatConfig 用于 LLM_CACHE_HIT_MULTIPLIER。
# 放在 services 层（不在 chat_helpers）以保持 helper 不依赖具体 service。
from app.services.execution_context import (
    beginAttempt,
    currentExecutionContext,
    raiseIfCancelled,
)
from app.services.messages_zh import MSG_NL2SQL_SHARE_INVARIANT_FAILED
from app.services.nl2sql_semantic_guard import checkShareInvariants
from app.services.nl2sql_service import _readFloatConfig
from app.services.chat_constants import (
    USAGE_PURPOSE_ANSWER,
    USAGE_PURPOSE_CHART,
    USAGE_PURPOSE_FAILED_PREFIX,
    USAGE_PURPOSE_NL2SQL,
)
from app.services.chat_helpers import (
    _PipelineContext,
    _RETRY_SQL_LOG_LIMIT,
    _RetryGenUsage,
    _SqlOutcome,
    _attachRetryFailure,
    _clipText,
    _summarizeExecutionError,
)
from app.services.chat_stream_output import _ANSWER_SYSTEM_PROMPT
from app.services.token_usage_service import COST_SOURCE_ESTIMATED, COST_SOURCE_MEASURED
from app.services.chart_thresholds import loadFullDataThreshold
from app.services.llm_retry_policy import (
    attachRetryGenTokens as _attachRetryGenTokens,
    consumedTokens,
    retryGenTokens as _retryGenTokens,
)

logger = logging.getLogger(__name__)


class UsageMixin:
    """查询执行 / 用量 / 成本 / 图表（由 ChatService 组合）。"""

    async def _runQuery(
        self,
        pc: _PipelineContext,
        dto: ChatRequest,
        sql: str,
        *,
        user_id: str | None = None,
    ) -> list[dict]:
        adapter = self._adapterProvider(dto.datasourceId, pc.ds)
        return await adapter.execute_read_only(sql)

    async def _runQueryWithRetry(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        outcome: _SqlOutcome,
        *,
        question: str | None = None,
        prior_state: str | None = None,
        scope_question: str | None = None,
        documentContext: str | None = None,
    ) -> tuple[list[dict], str, tuple[int, int], Any | None]:
        """执行 SQL；执行报错时回灌错误重试一轮（1-3）。

        旧实现把生成阶段通过校验的 SQL 直接交给适配器执行，执行报错（表名/列名拼错、
        方言差异等）即整体失败，对外暴露"服务内部错误"。此处捕获执行异常，把错误信息
        回灌给 generateSql 重新生成一次 SQL；重试仍失败则抛原始执行错误（保持原有
        可观测行为不变）。

        返回 (数据, 最终生效 SQL, 重试额外消耗的 prompt/completion token 二元组,
        重试那一次的生成结果 或 None)；
        未触发重试时第三元为 (0, 0)、第四元为 None。不改动入参。

        第四元（P2 D16）：**回灌重试生成的那条 SQL 就是本轮实际执行的 SQL** ⇒
        它才是「口径载体」。重试可能与首次生成**不同版**（钉住的那一版在重试前
        被删 ⇒ 降级直读）⇒ 调用方据它把运行记录改成「实际执行的那一版」，
        并把死钉清掉。没这一元，调用方只能沿用首次生成的版本 ⇒ 运行记录会
        **声称用了某版、而实际执行的 SQL 根本不是那一版的口径**。

        question / prior_state / scope_question（C4）：多步场景下调用方传入子问题、前序
        步骤注入文本与主问题，使重试生成的上下文与本步骤**首次**生成一致。此前恒用
        `dto.question`（原始复合问题）且 priorState=None，重试会丢掉子问题范围与
        「前序步骤结果」约束（如第二步引用的「这三个供应商」），生成的 SQL 重新对齐成
        整个复合问题。单步场景三个参数都不传（保持旧行为）：question=None → 用
        dto.question、priorState=None、scopeQuestion=None。

        documentContext（批 4 Task 4.1）：本轮计划/SQL 阶段共用的文档依据原文。
        与 question/prior_state/scope_question/session/pinnedReleaseId 同属「重试
        必须与首次生成一致」的集合 —— 漏传 ⇒ 重试 prompt 丢掉文档口径。

        重试**生成**成功但重试执行仍失败、以及重试**生成自己**失败，这两种情形下重试
        那次调用的 token 都由异常携带交回调用方（见 `_attachRetryGenTokens`），避免
        「花了钱但失败路径不记账」。
        """
        retry_question = question if question is not None else dto.question
        # P1-03.T04：**执行号由调用方在「本轮要跑查询的那一处」建立**
        # （同步单步 / 流式单步各一处；多步由编排层落 run id）。
        # ★ 这里**不生成**：本函数同时承载**重试** ⇒ 必须在同一轮内复用同一个号
        # （失败尝试与成功尝试同属一次执行 ⇒ 证据与消息指向同一个执行）。
        try:
            data = await self._runQuery(pc, dto, outcome.sql)
        except Exception as firstErr:
            cfg = outcome.sqlConfig or pc.selected
            logger.info("SQL 执行失败，回灌错误重试一轮: %s", firstErr)
            raiseIfCancelled()
            # 逻辑请求不变，进入第 N 次尝试（attemptKey 区分请求与尝试）。
            if currentExecutionContext() is not None:
                beginAttempt("sql_retry")
            try:
                retryResult = await self._nl2sql.generateSql(
                    retry_question, pc.classes, self._llmFactory(cfg), cfg,
                    plan=outcome.plan,
                    datasourceType=pc.ds.type, oracle_version=pc.ds.oracle_version,
                    schemaPrefix=pc.ds.username,
                    context=pc.contextPrompt, priorState=prior_state,
                    executionError=_summarizeExecutionError(firstErr),
                    fewShot=pc.fewShot, valueSamples=pc.valueSamples,
                    driftWarning=pc.driftWarning, maxRetries=0,
                    joins=pc.joins, scopeQuestion=scope_question,
                    # 会话必须一起带过去：语义快照闸门靠 session 取已发布快照。
                    # 缺席 ⇒ 这一轮确定地直读治理表 ⇒ **首次生成用快照、重试用直读**
                    # ⇒ 同一轮问答里两次 prompt 的 schema 口径不一致。
                    session=session,
                    # P2 D16：重试生成的 SQL **就是这一轮实际执行的 SQL** ⇒
                    # 它必须与首次生成**同一版**发布，否则「运行记录里记的那一版」
                    # 与「实际执行的那条 SQL 的口径」不是同一版 ⇒ 重放漂移。
                    # 本轮没走快照（outcome.semanticReleaseId is None）⇒ 重试也
                    # 确定地直读（directOnly），不许中途换成快照口径。
                    pinnedReleaseId=outcome.semanticReleaseId,
                    directOnly=outcome.semanticReleaseId is None,
                    # 批 4 Task 4.1：文档依据与 session/pinnedReleaseId 同属
                    # 「与首次生成保持一致」的集合 —— 漏传 ⇒ 重试那一次 SQL
                    # 阶段 prompt 丢掉文档口径，与本轮首次生成不一致。
                    documentContext=documentContext,
                )
            except Exception as genErr:
                # 重试生成本身失败：抛原始执行错误（异常类型与消息不变，行为与旧实现
                # 一致），但必须留痕，否则「重试为什么也没救回来」在日志里无从查证
                # （对外仍只报首次错误）。这次生成**确实调了 LLM**：generateSql 把
                # 已消耗的 token 挂在 Nl2SqlError 上交回（它自己不落账），所以不仅要
                # 记下失败原因，还要把用量一并交出（核心约束 #3——失败路径也是计量路径）
                logger.warning("回灌重试的 SQL 生成失败: %s", genErr, exc_info=True)
                _attachRetryFailure(firstErr, "生成失败", genErr)
                _attachRetryGenTokens(firstErr, self._consumedTokens(genErr))
                raise firstErr
            raiseIfCancelled()
            try:
                data = await self._runQuery(pc, dto, retryResult.sql)
            except Exception as retryErr:
                # 重试后仍执行失败：抛原始执行错误（对外异常类型与消息保持旧实现口径，
                # 不动 API 层的状态映射），但必须把三件事带出去，不能只进一行日志：
                # ①这次重试生成已消耗的 token（调用方落账，核心约束 #3）；
                # ②二次失败详情（用户可见的步骤文案要给出两段原因，M7）；
                # ③重试 SQL —— 它是「重试为什么也没救回来」唯一的证据，此前无处可查
                logger.warning(
                    "回灌重试后仍执行失败: %s（重试 SQL: %s）",
                    retryErr,
                    _clipText(retryResult.sql or "", _RETRY_SQL_LOG_LIMIT),
                    exc_info=True,
                )
                _attachRetryFailure(firstErr, "后仍执行失败", retryErr)
                _attachRetryGenTokens(
                    firstErr,
                    (retryResult.promptTokens, retryResult.completionTokens),
                )
                raise firstErr
            self._checkShareResult(outcome.plan, data, retryResult.sql)
            # P2 D16：重试那一版的发布与首次生成不同 ⇒ 这一轮**实际执行的 SQL**
            # 的口径已经和运行记录里记的那一版对不上 ⇒ 必须留痕（不许静默），
            # 并把「实际执行的那一版」交回调用方（第四元）⇒ 调用方据此改写
            # 运行记录（记实际执行的那版）并把死钉清掉。
            retryReleaseId = getattr(retryResult, "semanticReleaseId", None)
            if retryReleaseId != outcome.semanticReleaseId:
                logger.warning(
                    "回灌重试的语义发布与首次生成不一致：首次=%s 重试=%s"
                    "（该轮实际执行的 SQL 口径已与运行记录记录的版本不同）",
                    outcome.semanticReleaseId,
                    retryReleaseId,
                )
            return (
                data,
                retryResult.sql,
                (retryResult.promptTokens, retryResult.completionTokens),
                retryResult,
            )
        else:
            # L3 占比不变量核验（feat-nl2sql-share-denominator-guard）：Top-N 占比
            # 之和/单值 > 100% 数学上不可能（Top-N 是总量子集）→ 结果必然错误。
            # 放在 else（而非 try 体）里：violations 的 Nl2SqlError 直接向上传播，
            # 走既有失败路径（单步回退多步拆解 / 多步步级隔离），绝不带病返回，
            # 也绝不能被本函数的执行失败重试逻辑吞掉重生成（决策 3a：直接失败）。
            self._checkShareResult(outcome.plan, data, outcome.sql)
            return data, outcome.sql, (0, 0), None

    def _checkShareResult(
        self, plan: QueryPlan | None, data: list[dict], sql: str | None,
    ) -> None:
        """L3/L2 执行后核验：violations 抛 Nl2SqlError；warning 留痕（示警注入在渲染层）。"""
        shareCheck = checkShareInvariants(plan, data)
        if shareCheck.violations:
            logger.warning(
                "NL2SQL 占比不变量违规: %s sql=%s",
                shareCheck.violations, (sql or "")[:_RETRY_SQL_LOG_LIMIT],
            )
            raise Nl2SqlError(
                MSG_NL2SQL_SHARE_INVARIANT_FAILED,
                detail="; ".join(shareCheck.violations),
            )
        if shareCheck.warning:
            logger.warning("NL2SQL 占比歧义示警: sql=%s", (sql or "")[:_RETRY_SQL_LOG_LIMIT])

    async def _accountRetryGenUsage(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        exc: Exception,
        pc: _PipelineContext,
        outcome: _SqlOutcome,
    ) -> _RetryGenUsage | None:
        """把 `_runQueryWithRetry` 二次失败时随异常交回的「重试生成」用量落账。

        两种二次失败都覆盖：重试生成成功但重试执行又失败（用 `SqlResult` 的用量），
        以及重试生成自己就失败（用 `Nl2SqlError.tokens`）。两种情形都真的调了 LLM、
        都花了钱，必须写台账并计入总量（核心约束 #3 —— 失败路径也是计量路径）。
        返回用量增量供调用方累加；异常未携带用量（压根没走到重试，或该异常不带
        可计量信息）时返回 None，调用方无需判断。不改动入参。

        调用时机是「执行失败后、决定回退/上抛之前」（单步）或「隔离步骤时」（多步）：
        异常已在此收口，任何分支都不会重复落账。
        """
        pt, ct = _retryGenTokens(exc)
        if not (pt or ct):
            return None
        cfg = outcome.sqlConfig or pc.selected
        # 4-1：retry 路径无 cachedTokens（异常提取），multiplier 读出来仅保持口径一致；
        # cacheHitMultiplier=0 时与原行为完全等价。
        cacheHitMultiplier = await _readFloatConfig(
            session, "LLM_CACHE_HIT_MULTIPLIER", 0.0,
        )
        cost = self._costFor(cfg, pt, ct, cacheHitMultiplier=cacheHitMultiplier)
        await self._recordUsage(session, dto.sessionId, cfg, pt, ct, purpose="nl2sql", cost_source=COST_SOURCE_ESTIMATED)
        return _RetryGenUsage(tokens=pt + ct, cost=cost, modelName=cfg.model_name)

    @staticmethod
    def _columns(data: list[dict]) -> list[str]:
        return list(data[0].keys()) if data else []

    async def _chartStep(
        self,
        session: AsyncSession,
        dto: ChatRequest,
        pc: _PipelineContext,
        data: list[dict],
        intentChartType: ChartType | None = None,
        plan: QueryPlan | None = None,
    ) -> tuple[Any, dict, dict | None, dict, int, int, int | None]:
        """选图型 + 渲染负载（失败自动降级表格），有消耗时记录用量。

        优先级：客户端显式 dto.chartType > 意图抽取 intentChartType（3-3，"换成柱状图"）
        > 决策引擎按语义选型（见 chart_service.buildChart）。

        **plan 是决策引擎的主要信号源**：占比（`aggregations[].formula`）、排名
        （`rowLimit`/`sortBy`）、时间维（`groupBy`）都从它读。不传 plan 会让引擎
        退化成「只看列形状」，也就是这轮改造要消灭的旧行为 —— 两个调用点都必须传。

        返回 7-tuple (chartType, option, tableOption, rationale, promptTokens,
        completionTokens, cachedTokens)；`rationale` 已在此归一为线上形状
        ``{"code": str, "params": dict}``（`VisualRationale.to_dict()`，params.kind
        是枚举真值）。4-2（feat-token-cache）：cachedTokens 由 chart_service 透传，
        供 _summarizeUsage 按差额计费（chart 阶段占 token ~3%，但 bill 必须准确）。
        """
        columns = self._columns(data)
        build = await self._chart.buildChart(
            session=session,
            plan=plan,
            columns=columns,
            data=data,
            question=dto.question,
            forcedKind=dto.chartType,
            intentKind=intentChartType,
            llmClient=pc.client,
            modelConfig=pc.selected,
        )
        # 记账失败不能把图表（乃至整轮回答）一起带走，更不能让已知的 token 数丢失：
        # 多步路径的兜底 except 会把 token 报成 0，账没记上、用量还少报。所以记账
        # 自己兜住 —— 出事必须吵（error 日志，合规硬约束要求每次 LLM 调用可追溯），
        # 但返回值照常带上已经发生的消耗。
        try:
            await self._recordChartUsage(
                session, dto, pc.selected,
                build.promptTokens, build.completionTokens, build.cachedTokens,
            )
        except Exception:
            logger.error(
                "图表用量记账失败（图表仍返回，用量仍计入本轮汇总）: session=%s prompt=%s completion=%s",
                dto.sessionId, build.promptTokens, build.completionTokens, exc_info=True,
            )
        return (
            build.chartType,
            build.option,
            build.tableOption,
            build.rationale.to_dict(),
            build.promptTokens,
            build.completionTokens,
            build.cachedTokens,
        )

    async def _generateAnswer(
        self, session: AsyncSession, dto: ChatRequest, pc: _PipelineContext,
        data: list[dict], sql: str, *, user: object | None = None,
    ) -> tuple[Any, LlmConfig, tuple[int, int]]:
        """自然语言回答（失败时降级到最便宜可用模型重试一次）；用户明确选模型时跳过降级。

        ``user`` 非空且答案阶段开关打开时注入「文档依据」，与流式路径
        （``chat_stream_query`` 的 ``buildDocumentContext``）同口径。

        ⚠️ V1.3 A01：这里取的是**实际检索结果**（`buildDocumentContextResult`）
        ⇒ 计量侧**复用同一份结果并落日志**（命中条数 / 状态 / 是否不完整），
        **不重复检索**（禁止为了统计再查一次）。
        """
        # Task 2：阈值在持 session 的 async 调用方现读（await 不能写进 lambda，
        # 故在构造 lambda 前先算好再捕获）。
        full_data_threshold = await loadFullDataThreshold(session)
        from app.services.chat_document_context import buildDocumentContextResult

        documentContext = None
        if user is not None:
            contextResult = await buildDocumentContextResult(session, user, dto.question)
            documentContext = contextResult.context
            retrieval = contextResult.retrieval
            if retrieval is not None:
                logger.info(
                    "答案阶段文档依据：path=%s outcome=%s 条数=%d 不完整=%s",
                    retrieval.path,
                    retrieval.outcome,
                    len(retrieval.evidence),
                    retrieval.incomplete,
                )
        answerResp, answerConfig, wasted = await self._callWithFallback(
            session, dto.sessionId, pc.configs, pc.selected, "answer",
            lambda cfg: self._llmFactory(cfg).complete(
                messages=[
                    LlmMessage(role="system", content=_ANSWER_SYSTEM_PROMPT),
                    LlmMessage(
                        role="user",
                        content=self._buildAnswerPrompt(
                            dto.question, sql, data, history=pc.contextPrompt,
                            full_data_threshold=full_data_threshold,
                            documentContext=documentContext,
                        ),
                    ),
                ],
                model=cfg.model_name,
            ),
            forced=pc.forcedModel,
        )
        return answerResp, answerConfig, wasted

    def _summarizeUsage(
        self, outcome: _SqlOutcome, chartPt: int, chartCt: int,
        answerResp: Any, answerConfig: LlmConfig, wastedAnswer: tuple[int, int],
        primary: LlmConfig,
        cacheHitMultiplier: float = 0.0,
        chartCached: int | None = None,
    ) -> tuple[int, Decimal]:
        """汇总本轮全部 LLM 消耗（含降级前浪费），与 DB 审计行一致。返回 (tokens, cost)。

        cacheHitMultiplier（4-1，feat-token-cache）：DeepSeek cache hit 部分
        按 miss 单价 × 该比例计费（默认 0 = 命中免费；上线后默认 0.25 对齐 DeepSeek 当前价）。
        由调用方在 chat_service 入口一次性读 system_config.LLM_CACHE_HIT_MULTIPLIER 透传。

        chartCached（4-2，feat-token-cache 续）：chart 阶段的 cachedTokens 透传到
        _costFor；answer 阶段直接从 answerResp.cachedTokens 读。
        wasted 路径无成功响应（Nl2SqlError 携带累计 token，无 cachedTokens），
        保持 cachedTokens=None。
        """
        total = (
            outcome.promptTokens + outcome.completionTokens + outcome.wasted[0] + outcome.wasted[1]
            + chartPt + chartCt
            + answerResp.promptTokens + answerResp.completionTokens + wastedAnswer[0] + wastedAnswer[1]
        )
        cost = self._costForSql(outcome, primary, cacheHitMultiplier=cacheHitMultiplier)
        # 4-2：chart / answer cachedTokens 透传到 _costFor。
        cost += self._costFor(
            primary, chartPt, chartCt,
            cachedTokens=chartCached, cacheHitMultiplier=cacheHitMultiplier,
        )
        cost += self._costFor(
            answerConfig, answerResp.promptTokens, answerResp.completionTokens,
            cachedTokens=getattr(answerResp, "cachedTokens", None),
            cacheHitMultiplier=cacheHitMultiplier,
        )
        cost += self._costFor(primary, wastedAnswer[0], wastedAnswer[1])
        return total, cost

    def _costForSql(
        self, outcome: _SqlOutcome, primary: LlmConfig,
        cacheHitMultiplier: float = 0.0,
    ) -> Decimal:
        """SQL 阶段成本：捷径零消耗；两阶段按实际服务模型 + 主模型浪费分别计费。

        cacheHitMultiplier 透传给 _costFor（见该函数 docstring）。
        """
        cost = Decimal("0")
        if outcome.sqlConfig is not None:
            # 4-1（feat-token-cache）：两阶段 cached_tokens 合并计入成本修正。
            cost += self._costFor(
                outcome.sqlConfig, outcome.promptTokens, outcome.completionTokens,
                cachedTokens=outcome.cachedTokens,
                cacheHitMultiplier=cacheHitMultiplier,
            )
        cost += self._costFor(primary, outcome.wasted[0], outcome.wasted[1])
        return cost

    async def _recordChartUsage(
        self,
        session: AsyncSession, dto: ChatRequest, config: Any,
        chartPt: int, chartCt: int, chartCached: int | None = None,
    ) -> None:
        # 4-2（feat-token-cache）：chart 阶段 cachedTokens 透传到 _recordUsage →
        # _costFor 差额计费（chart LLM 也有 prompt cache 命中可能）。
        if chartPt + chartCt > 0:
            await self._recordUsage(
                session, dto.sessionId, config, chartPt, chartCt,
                purpose=USAGE_PURPOSE_CHART, cachedTokens=chartCached,
            )

    async def _recordAnswerUsage(
        self, session: AsyncSession, dto: ChatRequest, config: Any, resp: Any,
    ) -> None:
        # 4-2（feat-token-cache）：从 LlmResponse 读 cachedTokens 透传到 _recordUsage →
        # _costFor 差额计费。answer 阶段 schema prefix 同样命中 DeepSeek cache。
        await self._recordUsage(
            session, dto.sessionId, config,
            resp.promptTokens, resp.completionTokens,
            purpose=USAGE_PURPOSE_ANSWER, cachedTokens=getattr(resp, "cachedTokens", None),
        )

    @staticmethod
    def _consumedTokens(exc: Exception) -> tuple[int, int]:
        """提取异常携带的已消耗 token；无法计量时返回 (0, 0)。

        委托 `llm_retry_policy.consumedTokens`（SSOT）：`Nl2SqlError.tokens` 之外
        还读「逃逸异常上补挂的累计用量」（M4）—— 否则多轮生成中途抛错时，
        前几轮已测得的 token 会静默消失。
        """
        return consumedTokens(exc)

    async def _recordUsage(
        self,
        session: AsyncSession,
        sessionId: str,
        config: Any,
        promptTokens: int,
        completionTokens: int,
        *,
        purpose: str,
        cachedTokens: int | None = None,
        cost_source: str = COST_SOURCE_MEASURED,  # P1-2
    ) -> None:
        # 4-1（feat-token-cache，2026-09-28 续）：system_config.LLM_CACHE_HIT_MULTIPLIER
        # 控制 cache 命中部分的实付比例（默认 0 = 命中免费，回滚口径；上线后
        # 调到 0.25 对齐 DeepSeek 当前价）。每次 _recordUsage 内部读一次（DB 一次往返，
        # 简单且与 _readIntConfig 同口径——可后续提到 _summarizeUsage 一次读）。
        cacheHitMultiplier = await _readFloatConfig(
            session, "LLM_CACHE_HIT_MULTIPLIER", 0.0,
        )
        # 4-1（feat-token-cache）：cachedTokens 透传进成本计算（_costFor 按差额计）。
        cost = self._costFor(
            config, promptTokens, completionTokens,
            cachedTokens=cachedTokens, cacheHitMultiplier=cacheHitMultiplier,
        )
        await self._tokenUsage.recordUsage(
            session,
            sessionId=sessionId,
            modelConfigId=config.id,
            modelName=config.model_name,
            promptTokens=promptTokens,
            completionTokens=completionTokens,
            cost=cost,
            purpose=purpose,
            cost_source=cost_source,
        )

    async def _recordFailedUsage(
        self,
        session: AsyncSession,
        sessionId: str,
        config: Any,
        exc: Exception,
        *,
        purpose: str,
    ) -> None:
        """失败尝试的计量留痕（P1-07.T05：失败路径也是计量路径）。

        用于「失败且没有降级候选」的路径：此前直接 raise ⇒ 该次调用在
        ``session_token_usage`` 里彻底消失，账单看不出钱花在哪。

        口径：token 取异常里能提取到的（``consumedTokens``），取不到就是
        0/0 ⇒ **不伪造消耗**；成本按估算口径（``estimated``）。

        计量失败**不得**掩盖原始异常 ⇒ 整体 try/except，只留 warning。
        """
        promptTokens, completionTokens = self._consumedTokens(exc)
        try:
            await self._recordUsage(
                session, sessionId, config, promptTokens, completionTokens,
                purpose=f"{USAGE_PURPOSE_FAILED_PREFIX}{purpose}",
                cost_source=COST_SOURCE_ESTIMATED,
            )
        except Exception as usageExc:  # noqa: BLE001 - 计量失败不掩盖原始异常
            logger.warning(
                "失败尝试计量留痕失败（purpose=%s）: %s", purpose, usageExc
            )

    async def _recordDirectUsage(
        self,
        session: AsyncSession,
        sessionId: str,
        *,
        tokens_used: int,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        cost: float,
        model_name: str | None,
        purpose: str,
        cost_source: str = COST_SOURCE_MEASURED,  # P1-2
    ) -> None:
        """按已知计量写 token_usage（供 Agent/Tool 路径：模型配置未透传）。

        与 _recordUsage 的区别：ModelConfig 未透传到工具内部，无法用配置推算成本，
        直接落工具已计算的 total tokens + cost（modelConfigId=None）。tokens<=0
        （模板降级、无 LLM 调用）时跳过。审查 MEDIUM#2 修复。

        Phase 7 G2：拆分来源显式传 prompt/completion；未拆分来源（None）回退
        「全量计 prompt」，绝不让拆分量静默丢 0。
        """
        if tokens_used <= 0:
            return
        effective_prompt = (
            tokens_used if prompt_tokens is None else prompt_tokens
        )
        effective_completion = (
            0 if completion_tokens is None else completion_tokens
        )
        await self._tokenUsage.recordUsage(
            session,
            sessionId=sessionId,
            modelConfigId=None,
            modelName=model_name,
            promptTokens=effective_prompt,
            completionTokens=effective_completion,
            cost=Decimal(str(cost)),
            purpose=purpose,
            cost_source=cost_source,
        )

    @staticmethod
    def _costFor(
        config: Any,
        promptTokens: int,
        completionTokens: int,
        cachedTokens: int | None = None,
        cacheHitMultiplier: float = 0.0,
    ) -> Decimal:
        """按 model 单价计费。

        4-1（feat-token-cache，2026-09-28）：DeepSeek prompt cache 命中时
        cached_tokens 非零。

        ``cacheHitMultiplier`` 是「命中部分相对 miss 单价的折扣比例」——
        真实账单里，cache hit 仍按 miss 的 ~1/4（DeepSeek 2024 定价）/ ~1/10
        （DeepSeek V4 早期）计费，不是 0。默认 0 = 命中部分免费（与初版
        「差额计费」一致，可作回滚）；上线后调成 0.25 对齐 DeepSeek 当前价。

        等价 token 口径：
            billable = (prompt - cached) + cached × multiplier
        即「未命中按全额 + 命中按 miss×multiplier」= DeepSeek 实际账单模型。
        """
        if cachedTokens is not None and cachedTokens > 0:
            billablePrompt = max(
                0,
                (promptTokens - cachedTokens) + cachedTokens * cacheHitMultiplier,
            )
        else:
            billablePrompt = promptTokens
        # 4-1：单价来自 ORM Numeric 列但在测试里传 float；显式 str() 走
        # Decimal 路径，避免与 Decimal * float 的 TypeError。
        inputCost = (
            Decimal(billablePrompt) * Decimal(str(config.cost_per_1k_input)) / Decimal(1000)
        )
        outputCost = (
            Decimal(completionTokens) * Decimal(str(config.cost_per_1k_output)) / Decimal(1000)
        )
        return inputCost + outputCost

    @staticmethod
    def calculateCost(
        config: Any,
        promptTokens: int,
        completionTokens: int,
        cachedTokens: int | None = None,
        cacheHitMultiplier: float = 0.0,
    ) -> Decimal:
        """公开的成本计算入口（编排计量模块调用）。

        只委托 `_costFor`（既有口径 SSOT），不复制成本公式：编排侧与 Chat 侧
        必须共用同一套单价与 cache hit 折扣语义，否则两条链路的成本不可比。
        `_costFor` 本身与它的全部既有调用方保持字节不变。
        """
        return UsageMixin._costFor(
            config,
            promptTokens,
            completionTokens,
            cachedTokens=cachedTokens,
            cacheHitMultiplier=cacheHitMultiplier,
        )
