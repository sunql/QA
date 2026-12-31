"""Agent 运行时（Phase 6.4 feat-agent-runtime-mvp）。

``run(session, agent_code, input_text)`` 完整链路：

1. 注册解析：AgentRegistryService.getAgent → 不存在 NotFoundError(404)
2. 状态门禁：仅 ACTIVE 可运行 → ConflictError(409)
3. 工具解析：cache 绑定（无绑定的元数据 Agent → 409 不可运行）
4. 策略拦截（deny-by-default）：Agent 对 tool.data_object + tool.data_layers
   （每层）需有 READ / MASKED_READ 策略（data_layer=None 通配覆盖任意层）；
   FORBIDDEN / FORBIDDEN_WRITE 为显式否决，优先于任何 READ 授予。否则
   PermissionDeniedError(403)
5. 参数抽取：tool.arg_extractor(input_text) → None → ValidationError(422)
6. 执行 tool.handler → AgentRunRead（含 Token / 成本计量透传）

失败语义由全局 DomainError handler 映射（404 / 409 / 403 / 422），
chat 拦截路径捕获后转友好 answer（见 ChatService._handleAgentRun）。

依赖注入：registry（默认内置 agent_tool_registry）、agentService（默认
AgentRegistryService），便于单测替换为 fake。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.execution_context import (
    ENTRY_AGENT_RUNTIME,
    currentExecutionContext,
    enterExecutionContext,
    newExecutionContext,
    raiseIfCancelled,
    readPermissionVersionSafe,
    resetExecutionContext,
    updateExecutionContext,
)
from app.services.execution_recorder import currentOrNewExecution
from app.domain.enums import AgentPermission, AgentStatus
from app.domain.error_messages import (
    MSG_AGENT_NOT_RUNNABLE,
    MSG_AGENT_NOT_RUNNABLE_NO_TOOL,
    MSG_AGENT_RUN_BAD_INPUT,
    MSG_AGENT_RUN_DENIED,
    MSG_AGENT_RUN_FORBIDDEN,
)
from app.domain.exceptions import (
    ConflictError,
    LlmClientError,
    PermissionDeniedError,
    ValidationError,
)
from app.domain.models import AgentDefinition
from app.domain.schemas import AgentRunRead, _normalizeDataLayer
from app.infrastructure.business_db_pool import _assert_read_only
from app.infrastructure.llm.base_client import BaseLlmClient
from app.security.prompt_sanitizer import (
    UntrustedLabel,
    renderSecurityPreamble,
    wrapUntrusted,
    wrapUntrustedStructured,
)
from app.services.agent_binding_cache import agent_binding_cache
from app.services.agent_registry_service import AgentRegistryService
from app.services.agent_tool_config_registry import (
    AgentToolConfigRegistry,
    agent_tool_config_registry,
)
from app.services.agent_tool_guard import executeToolHandler
from app.services.agent_tools import (
    AgentTool,
    AgentToolContext,
    AgentToolRegistry,
)
from app.services.agent_tools_nl2sql import (
    TOOL_SCHEMAS,
    dispatch_tool_call,
    encodeExecuteSqlResult,
)
from app.services.supplier_name_resolver import SupplierNameResolver

logger = logging.getLogger(__name__)

LlmFactory = Callable[[object], BaseLlmClient]

# 策略 permission 分组（_enforcePolicies 判定用）
_DENY = (
    AgentPermission.FORBIDDEN.value,
    AgentPermission.FORBIDDEN_WRITE.value,
)
_READABLE = (
    AgentPermission.READ.value,
    AgentPermission.MASKED_READ.value,
)
# 只有这两条终止路径的回答会真正展示给用户；error / cost_cap 会降级 L2/L3，
# 轨迹卡没有可挂载的消息（2026-10-31 执行轨迹卡决策 4）。
_TRACEABLE_TERMINATIONS = frozenset({"answered", "max_iterations"})


def _recordToolInvocationEvidence(tool: AgentTool, execution: Any) -> None:
    """把本次工具调用记录进当前执行上下文的证据收集器（D08 · FIX-04）。

    载荷只含「哪个工具、哪个版本、哪把执行号」——不含参数与结果原文
    （与 l4_trace 同口径）。证据是**纯观测**：任何异常只留 warning。
    """
    try:
        context = currentExecutionContext()
        if context is None:
            return
        collector = context.evidenceCollector.record(
            "tool_invocation",
            {
                "toolName": tool.name,
                "toolVersion": getattr(tool, "version", None),
                "executionId": (
                    str(execution.executionId)
                    if getattr(execution, "executionId", None) is not None
                    else None
                ),
            },
        )
        updateExecutionContext(evidenceCollector=collector)
    except Exception:
        logger.warning(
            "agent_runtime.tool_invocation_evidence_failed (tool=%s)", tool.name,
            exc_info=True,
        )


async def _recordDirectRunUsage(
    session: AsyncSession,
    *,
    usageSessionId: str,
    config: Any | None,
    result: Any,
) -> None:
    """Agent 直跑（无父上下文）发生 LLM 调用时补写会话账本（V1.4 D04.02）。"""
    promptTokens = int(getattr(result, "prompt_tokens", 0) or 0)
    completionTokens = int(getattr(result, "completion_tokens", 0) or 0)
    if promptTokens + completionTokens <= 0:
        tokensUsed = int(getattr(result, "tokens_used", 0) or 0)
        if tokensUsed <= 0:
            return
        promptTokens = tokensUsed
    from app.services.utility_usage import recordUtilityUsage

    await recordUtilityUsage(
        session,
        sessionId=usageSessionId,
        purpose="agent_runtime_direct",
        promptTokens=promptTokens,
        completionTokens=completionTokens,
        modelName=getattr(result, "llm_model_name", None),
        config=config,
    )


async def _assertModelAuthorizedForDatasource(
    session: AsyncSession,
    datasource: Any | None,
    llm_config: Any | None,
) -> None:
    """受控数据源 + 模型配置 ⇒ 许可校验（V1.4 D04.02）。

    非受控 / 无数据源 / 无模型配置 ⇒ 不启用交集（零行为变化）。
    """
    if datasource is None or llm_config is None or session is None:
        return
    from app.services.model_gateway.sensitivity import (
        assertAuthorizedForControlledData,
        isControlledDatasource,
        resolveControlledModelAllowlist,
    )

    if not isControlledDatasource(datasource):
        return
    allowlist = await resolveControlledModelAllowlist(session)
    assertAuthorizedForControlledData(
        llm_config,
        allowlist=allowlist,
        datasourceId=getattr(datasource, "id", None),
    )



def _organizationOf(user: Any | None) -> str | None:
    """服务端身份里的首个组织/部门（仅用于执行上下文留痕；不参与授权判定）。"""
    departments = tuple(getattr(user, "departments", ()) or ())
    return str(departments[0]) if departments else None


class AgentRuntimeService:
    """轻量 Agent 调度器：注册 → 工具路由 → 策略拦截 → 执行。"""

    def __init__(
        self,
        *,
        registry: AgentToolRegistry | None = None,
        agentService: AgentRegistryService | None = None,
        resolver: SupplierNameResolver | None = None,  # Phase 6.5：名字→编码预解析
        bindingCache=None,  # 测试注入 fake；运行时默认使用模块级单例
    ) -> None:
        self._registry: AgentToolConfigRegistry = registry or agent_tool_config_registry
        self._agents = agentService or AgentRegistryService()
        self._resolver = resolver or SupplierNameResolver()
        if bindingCache is not None:
            self._cache = bindingCache
        # else 使用 run() 中从 module-level singleton 读取（向后兼容）

    async def run(
        self,
        session: AsyncSession,
        agent_code: str,
        input_text: str,
        *,
        llm_factory: LlmFactory | None = None,
        llm_config: Any | None = None,
        actor: str = "runtime",
        datasource: Any | None = None,
        user: Any | None = None,
        organization: str | None = None,
        usageSessionId: str | None = None,
    ) -> AgentRunRead:
        """执行一次 Agent 运行（入口包装：无父上下文时建立统一执行上下文）。

        - 独立直调（``POST /agents/{code}/run`` / 调度器）：无上下文 ⇒ 建一把；
        - 从 Chat 轮内被调起：已有上层执行上下文 ⇒ **复用外层执行号**
          （``currentOrNewExecution`` 取同一把号）⇒ 回答/证据/工具挂同一执行。

        ``usageSessionId``（V1.4 D04.02 / V7）：独立直调（``created=True``）且工具
        发生了 LLM 调用（tokens>0）时，把用量写入会话账本（purpose=
        ``agent_runtime_direct``）。Chat 路径不传该参数（由 chat 统一记账，防止双计）。
        """
        created = False
        token = None
        if currentExecutionContext() is None:
            context = newExecutionContext(
                entry=ENTRY_AGENT_RUNTIME,
                subject=actor,
                permissionVersion=await readPermissionVersionSafe(session),
                datasourceId=getattr(datasource, "id", None),
            )
            token = enterExecutionContext(context)
            created = True
        try:
            result = await self._runInContext(
                session,
                agent_code,
                input_text,
                llm_factory=llm_factory,
                llm_config=llm_config,
                actor=actor,
                datasource=datasource,
                user=user,
                organization=organization,
            )
        finally:
            if created and token is not None:
                resetExecutionContext(token)
        if created and usageSessionId:
            await _recordDirectRunUsage(
                session, usageSessionId=usageSessionId, config=llm_config, result=result
            )
        return result

    async def _runInContext(
        self,
        session: AsyncSession,
        agent_code: str,
        input_text: str,
        *,
        llm_factory: LlmFactory | None = None,
        llm_config: Any | None = None,
        actor: str = "runtime",
        datasource: Any | None = None,
        user: Any | None = None,
        organization: str | None = None,
    ) -> AgentRunRead:
        """执行一次 Agent 运行（见模块 docstring 完整链路）。"""
        entity = await self._agents.getAgent(session, agent_code)  # NotFoundError(404)

        # DB cache（唯一数据源）：cache miss → 409（无 dict fallback）。
        # getToolName 在未 warmUp 时抛 RuntimeError（如测试环境 lifespan 未触发）；
        # 转为 None 以触发 409（而非 500）。
        cache = getattr(self, '_cache', None) or agent_binding_cache
        try:
            tool_name = cache.getToolName(agent_code)
        except RuntimeError:
            tool_name = None
        if tool_name is None:
            raise ConflictError(
                MSG_AGENT_NOT_RUNNABLE_NO_TOOL.format(code=agent_code)
            )

        if entity.status != AgentStatus.ACTIVE.value:
            status_label = entity.status or "unknown"
            raise ConflictError(
                MSG_AGENT_NOT_RUNNABLE.format(
                    code=agent_code, status=status_label
                )
            )

        tool = await self._resolveTool(session, tool_name)
        self._enforcePolicies(entity, tool)
        if not getattr(tool, "read_only", True):
            raise ConflictError(
                MSG_AGENT_NOT_RUNNABLE.format(
                    code=entity.agent_code, status="tool_not_readonly"
                )
            )

        # Phase 6.5：供应商名→编码预解析（数字未命中时查 entity_mapping.name；
        # 失败 raise ValidationError → 全局 handler 422 + details.candidates）
        resolved = await self._resolver.resolve(input_text, session)
        input_text = self._resolver.apply(input_text, resolved)

        args = tool.arg_extractor(input_text)
        if args is None:
            raise ValidationError(
                MSG_AGENT_RUN_BAD_INPUT.format(code=agent_code, tool=tool.name)
            )

        # V1.4 D04.02：受控数据源 + 显式模型配置 ⇒ 许可校验（未授权外部模型在
        # 工具执行前拒绝，provider 调用 0 次）。
        await _assertModelAuthorizedForDatasource(session, datasource, llm_config)
        # P1-01（V1.3）：**同一执行上下文取号，避免重复创建** ——
        # 已有执行号（从 chat 轮内被调起）⇒ 复用；没有 ⇒ 为这次直调建一把。
        # 必须在工具执行**之前**取号：工具里的 execute_read_only 会把证据挂到
        # 当前执行号上 ⇒ 晚取号 ⇒ 证据挂不上。
        execution = currentOrNewExecution()
        activeContext = currentExecutionContext()
        # V1.4 P1-06 执行上下文契约：工具上下文携带 A02 执行号 / step / attempt /
        # 组织（全部服务端派生；客户端传入的角色/组织不作为授权依据）。
        ctx = AgentToolContext(
            llm_factory=llm_factory,
            llm_config=llm_config,
            actor=actor,
            datasource=datasource,
            user=user,
            execution_id=(
                str(execution.executionId)
                if execution.executionId is not None
                else None
            ),
            step_id=getattr(activeContext, "stepId", None),
            attempt=int(getattr(activeContext, "attempt", 0) or 0),
            organization=(
                organization if organization is not None else _organizationOf(user)
            ),
        )
        # D08（V1.4 FIX-04）：工具调用证据挂 **A02 同一执行号**，并记录执行时
        # 核验过的工具版本（V9「当前状态证据」的可观测面）。纯观测：失败只留
        # warning，不打断执行。
        _recordToolInvocationEvidence(tool, execution)
        raiseIfCancelled()
        result = await executeToolHandler(tool, session, args, ctx)
        return AgentRunRead(
            agent_code=entity.agent_code,
            agent_name=entity.agent_name,
            agent_owner=entity.owner,
            tool=tool.name,
            result=result.data,
            answer=result.answer,
            tokens_used=result.tokens_used,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost=result.cost,
            llm_model_name=result.llm_model_name,
            executed_at=datetime.now(UTC),
            execution_id=str(execution.executionId),
            tool_version=getattr(tool, "version", None),
        )

    async def _resolveTool(self, session: AsyncSession, name: str) -> AgentTool:
        """按名解析 AgentTool；**每次执行前核验当前态**（D08 · V9）。

        缓存命中也必须带当前状态证据：admin 停用/改配置走正式写路径，本进程
        的 registry 缓存可能仍持有旧装配（写后失效只覆盖本进程；跨副本的
        invalidate 根本收不到）⇒ 与编排 executor（``_resolveTool`` 同名方法）
        同口径：先 ``reload_one`` 从 DB 读当前行——enabled=false / 行不存在
        ⇒ 从缓存移除 ⇒ 409。代价是每次工具执行一次主键 SELECT（可接受）。

        tool 不存在或被禁用 → ConflictError(409 tool_unbound_or_disabled)。
        """
        await self._registry.reload_one(session, name)
        tool = self._registry.get(name)
        if tool is None:
            raise ConflictError(
                MSG_AGENT_NOT_RUNNABLE.format(
                    code=name, status="tool_unbound_or_disabled"
                )
            )
        return tool

    def enforcePolicies(self, entity: AgentDefinition, tool: AgentTool) -> None:
        """Public delegate for separate runtimes; policy semantics remain here."""
        self._enforcePolicies(entity, tool)

    def _enforcePolicies(self, entity: AgentDefinition, tool: AgentTool) -> None:
        """deny-by-default：工具读取的每个数据层都需被授权。

        - FORBIDDEN / FORBIDDEN_WRITE 为显式否决：对象匹配且层匹配（或 None 通配）
          即拒绝，优先级高于任何 READ 授予——防止跨层通配 READ 覆盖层级 FORBIDDEN。
        - 可读 = permission ∈ {READ, MASKED_READ}，且 data_layer 精确匹配或 None 通配；
          比较侧经 _normalizeDataLayer 归一化（strip+upper），历史非大写行同样生效。
        - 工具声明 data_layers：每层须可读；缺失任一层或任一层被显式禁止 → 403。
        - 工具不声明层（data_layers=()）→ 回退到 data_object 粒度（旧行为兼容），
          对象上任一 FORBIDDEN 同样优先于 READ。
        - MASKED_READ 视为可访问（敏感字段脱敏留待后续 Phase）。
        """
        if not tool.data_layers:
            # 层无关工具：对象粒度；显式否决优先于授予
            matching = [p for p in entity.policies if p.data_object == tool.data_object]
            if any(p.permission in _DENY for p in matching):
                raise PermissionDeniedError(
                    MSG_AGENT_RUN_FORBIDDEN.format(
                        code=entity.agent_code, object=tool.data_object, layer="任意"
                    )
                )
            if not any(p.permission in _READABLE for p in matching):
                raise PermissionDeniedError(
                    MSG_AGENT_RUN_DENIED.format(
                        code=entity.agent_code, object=tool.data_object, layer="任意"
                    )
                )
            return
        for layer in tool.data_layers:
            # 比较侧归一化（与写入边界 _normalizeDataLayer 一致）：历史/直改 DB 写入的
            # 非大写 data_layer（如 "feature"）也必须被识别，防 FORBIDDEN 漏判 fail-open。
            matching = [
                p
                for p in entity.policies
                if p.data_object == tool.data_object
                and _normalizeDataLayer(p.data_layer) in (None, layer)
            ]
            if any(p.permission in _DENY for p in matching):
                raise PermissionDeniedError(
                    MSG_AGENT_RUN_FORBIDDEN.format(
                        code=entity.agent_code, object=tool.data_object, layer=layer
                    )
                )
            if not any(p.permission in _READABLE for p in matching):
                raise PermissionDeniedError(
                    MSG_AGENT_RUN_DENIED.format(
                        code=entity.agent_code, object=tool.data_object, layer=layer
                    )
                )


# =============================================================================
# L4 Agent Loop — run_agent_loop
# =============================================================================


@dataclass(frozen=True)
class AgentLoopResult:
    """L4 Agent Loop 返回值。"""

    final_sql: str | None
    answer_text: str | None
    iterations_used: int
    tool_calls_made: list[str]
    total_cost_usd: float
    terminated_reason: str  # "answered" | "max_iterations" | "cost_cap" | "error"
    # 各轮 complete_with_tools 的用量累加值。调用方据此落 session_token_usage
    # 台账（核心约束 #3）——此前 Result 只有一个 USD 数字，token 数无从承载，
    # L4 的消耗因此整条游离在台账之外。
    prompt_tokens: int
    completion_tokens: int
    # 执行轨迹快照（2026-10-31，事后「执行轨迹卡」）：只含工具名/参数摘要/
    # 计数/耗时/状态，不含工具结果原文。尾部默认值保证既有构造点不被破坏。
    agent_trace: dict | None = None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

# L4 agent loop 系统提示：引导 LLM 区分"需要查数据的探索性问句"和"无需查数据的解释性
# 问句"。前者走 tool calling，后者直接文字作答（避免无限循环调工具）。
# 历史 bug：缺系统提示 → LLM 永远调用 tool_calls 直到 max_iterations → answer_text=None
# → chat_service 降级到 L2 fallback，L4 路径看似"被降级"实则 LLM 从未进入"answered"分支。
_L4_SYSTEM_PROMPT = (
    renderSecurityPreamble()
    + "\n\n"
    + """你是 NL2SQL 数据分析助手。会话可调用以下工具查询数据库：
- list_tables / describe_table / sample_rows / list_joins：探索 schema（**仅在确实需要时**）
- execute_sql：执行只读 SELECT 查询

行为规则：
1. **判断问题类型**：
   - 需要查数据库才能回答（聚合、明细、筛选、对比、为什么某个数据是这样）→ 调用工具
   - 概念性问题（什么是 / 解释 / 如何理解领域术语 / 如何使用系统）→ 直接文字作答，无需调工具
   - 含糊不清 → 先回答"我理解你要问的是 X"，再决定是否需要查数据
2. **迭代预算**（硬约束）：
   - 探索阶段（list_tables / list_joins / describe_table / sample_rows）**最多 1 轮**且并发执行；同轮内可同时发出多个工具调用
   - 拿到 schema 立即写 execute_sql，**不要反复 describe 同一表**
   - 多步骤问题（topN + 子分析 + 聚合）**必须用一次 execute_sql + CTE/子查询合并**，不要拆成多次单 SQL 依次查询
3. **工具结果阅读**：
   - describe_table 的 columns 是数组行，字段顺序见返回的 column_format；list_joins 只给涉及的表（tables 参数过滤）
   - execute_sql 的 rows 与 columns 按位置对应；若带 truncated=true，仅前 100 行可见——**不要用部分行推总数**，需要的聚合/计数请写进 SQL
4. **回答语言**：与用户问题一致（默认中文）
5. **结束**：拿到足够信息后必须直接文字总结（**不要再发任何 tool_call**），纯文本响应即终止
6. **放弃条件**：若 1 轮探索 + 1 次 execute_sql 仍未拿到数据，请基于已有信息给出推断 + 明确说明数据缺口，**立即文字总结**，不要再调工具

历史反例：曾因 LLM 反复 describe_table 而耗尽 max_iterations，请严守上述预算。"""
)


def _build_system_message(prompt: str):
    """构造 system message，兼容 langchain 对象与 dict shim（dev venv 缺 langchain 时）。"""
    try:
        from langchain_core.messages import SystemMessage

        return SystemMessage(content=prompt)
    except ImportError:
        return {"role": "system", "content": prompt, "type": "system"}


def _to_llm_message(msg) -> LlmMessage:
    """把 langchain BaseMessage 或 dev shim dict 转为项目的 LlmMessage。"""
    from app.infrastructure.llm.base_client import LlmMessage

    # 兼容 langchain 对象与 dev shim dict
    msg_type = getattr(msg, "type", None)
    msg_content = getattr(msg, "content", None)
    if msg_type is None and isinstance(msg, dict):
        msg_type = msg.get("type")
        msg_content = msg.get("content")

    if msg_type == "system":
        # 缺此分支时 system 会掉进 fallback 的 str(msg)，以 user 角色 + repr 形态
        # 发给 provider（指令层级错误 + 每轮多付一份 repr 噪声）
        return LlmMessage(role="system", content=msg_content or "")
    if msg_type == "human":
        return LlmMessage(role="user", content=msg_content or "")
    if msg_type == "ai":
        # AI 消息可能带 tool_calls（langchain AIMessage.tool_calls / additional_kwargs）
        ai_tool_calls = (
            getattr(msg, "tool_calls", None)
            or (msg.get("tool_calls") if isinstance(msg, dict) else None)
        )
        ai_tool_calls_tup = (
            tuple(ai_tool_calls) if ai_tool_calls else None
        )
        return LlmMessage(
            role="assistant",
            content=msg_content or "",
            tool_calls=ai_tool_calls_tup,
        )
    if msg_type == "tool":
        # ToolMessage 必须保留 tool_call_id（OpenAI tool API 强约束）；
        # 历史 bug：未传导致 deepseek/openai 返回 400 'missing field tool_call_id'
        tool_call_id = (
            getattr(msg, "tool_call_id", None)
            or (msg.get("tool_call_id") if isinstance(msg, dict) else None)
        )
        tool_name = (
            getattr(msg, "name", None)
            or (msg.get("name") if isinstance(msg, dict) else None)
        )
        return LlmMessage(
            role="tool",
            content=msg_content or "",
            tool_call_id=tool_call_id,
            name=tool_name,
        )
    # fallback
    return LlmMessage(role="user", content=str(msg))


def _usage_tokens(usage: dict | None) -> tuple[int, int]:
    """从 ``LlmResponseWithTools.usage`` 取 ``(promptTokens, completionTokens)``。

    缺失 / 非数值一律回 0（provider 未返回 usage 时不能凭空编数）。
    """
    if not usage:
        return 0, 0
    return (
        int(usage.get("prompt_tokens", 0) or 0),
        int(usage.get("completion_tokens", 0) or 0),
    )


def _cost_for_usage(
    prompt_tokens: int,
    completion_tokens: int,
    *,
    cost_per_1k_input: float,
    cost_per_1k_output: float,
) -> Decimal:
    """按 model config 单价算 USD 成本（与 chat_service._costFor 同公式同口径）。

    单价由调用方从**真实 model config** 传入——agent loop 内部无从得知用的是哪个
    模型，此前硬编码 gpt-4o-mini 参考价的写法会让监控埋点上的 L4 成本与
    llm_config 里的单价脱钩（换模型后数字系统性失真，H2/H9 同类问题）。
    """
    return (
        Decimal(prompt_tokens) * Decimal(str(cost_per_1k_input))
        + Decimal(completion_tokens) * Decimal(str(cost_per_1k_output))
    ) / Decimal(1000)


def _addFailedRoundUsage(
    state: dict,
    exc: Exception,
    *,
    cost_per_1k_input: float,
    cost_per_1k_output: float,
) -> None:
    """把「失败的那一轮自己已消耗的 token」补进 loop 累计值（in-place）。

    只有 ``LlmClientError`` 携带**可信用量**：provider 已返回响应、但后处理解析
    失败时，``OpenAiClient`` 把已读取的 usage 挂在 ``LlmClientError.tokens`` 上抛；
    ``llm_retry_policy.consumedTokens`` 是本仓的用量 SSOT。别的异常即使恰好有
    ``.tokens`` 属性也不作数——那是巧合，不是计量契约（与
    ``agent_orchestration_metering._recordFailure`` 的判定同款）。

    异常不带 token（provider 直接失败、响应压根没收到）⇒ **不补**：零 token 不落行，
    与既有口径一致（不造 0/0 的假行）。

    Args:
        state: loop 状态（in-place 更新 ``prompt_tokens`` / ``completion_tokens`` /
            ``total_cost``）。
        exc: 本轮捕获的异常。
        cost_per_1k_input: 本次 model config 的输入单价（与成功轮同源）。
        cost_per_1k_output: 本次 model config 的输出单价（与成功轮同源）。
    """
    if not isinstance(exc, LlmClientError):
        return
    from app.services.llm_retry_policy import consumedTokens

    promptTokens, completionTokens = consumedTokens(exc)
    if promptTokens <= 0 and completionTokens <= 0:
        return
    state["prompt_tokens"] += int(promptTokens)
    state["completion_tokens"] += int(completionTokens)
    # ``state["total_cost"]`` 是 float（成功轮用的是 ``float(_cost_for_usage(...))``）
    # ⇒ 这里也必须转 float：``float + Decimal`` 会抛 TypeError，而本函数跑在
    # except 分支里，异常会再次穿出去、把整段计量补记悄悄吃掉。
    state["total_cost"] = float(state["total_cost"]) + float(
        _cost_for_usage(
            int(promptTokens),
            int(completionTokens),
            cost_per_1k_input=cost_per_1k_input,
            cost_per_1k_output=cost_per_1k_output,
        )
    )


def _lastExecutedSql(state: dict) -> str | None:
    """兜底 final_sql：取 loop 中最后一条**成功执行**的 execute_sql。

    L4 的系统提示词不要求模型输出围栏，实操上模型也几乎不会主动输出
    ``final_sql`` ⇒ 只靠 `_extract_final_sql` 时前端永远拿不到 SQL。
    这里以「真正跑通过的那条」为准；执行失败的 SQL 不记录（见
    `_dispatchSingleTool` 只在 execute_read_only 返回后追加）。
    """
    executed = state.get("executed_sqls") or []
    return executed[-1] if executed else None


def _extract_final_sql(messages: list) -> str | None:
    """从对话历史中提取 final_sql。

    约定：若 LLM 在最终 answer 中包含 ``final_sql`...` `` 格式，
    则从中取出 SQL 字符串。未命中时由 ``_lastExecutedSql`` 兜底。
    """
    import re

    for msg in reversed(messages):
        # 兼容 langchain AIMessage / ToolMessage 与 dev shim dict
        content = getattr(msg, "content", None)
        if content is None and isinstance(msg, dict):
            content = msg.get("content")
        content = content or ""
        # 匹配 ```final_sql ... ``` 或 ::final_sql:: ... ::
        match = re.search(
            r"(?:```final_sql|::final_sql::)\s*([\s\S]+?)(?:```|::)", content
        )
        if match:
            return match.group(1).strip()
    return None


def _extract_last_ai_content(messages: list) -> str | None:
    """从对话历史倒序寻找最后一条非空 AI 消息 content。

    用于 max_iterations 兜底：即便 LLM 最后一次响应触发了 tool_calls（被视为 continue），
    也可能伴随自然语言说明（如"基于以上结果..."），作为最终 answer_text 兜底。
    """
    for msg in reversed(messages):
        msg_type = getattr(msg, "type", None)
        if msg_type is None and isinstance(msg, dict):
            msg_type = msg.get("type")
        if msg_type != "ai":
            continue
        content = getattr(msg, "content", None)
        if content is None and isinstance(msg, dict):
            content = msg.get("content")
        if content and content.strip():
            return content
    return None


# ---------------------------------------------------------------------------
# AgentLoop step result (immutable dataclass per iteration)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _AgentLoopStepResult:
    """单次 LLM 调用的结果。"""

    ai_message: Any  # AIMessage | None
    tool_calls_to_run: list[Any]  # list[ToolCall]
    answer_text: str | None
    final_sql: str | None
    cost_incurred: float
    should_stop: bool
    stop_reason: str  # "answered" | "cost_cap" | "continue"
    # 本轮用量：即便 cost 撞上限（cost_cap 提前 return）也必须带出来——
    # 那一轮的钱已经花了，会计上不能因为「本轮没产出答案」就把它抹掉。
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # provider 报告的 prompt cache 命中 token；None = 字段缺失/不支持（≠ 0）
    cached_tokens: int | None = None


# ---------------------------------------------------------------------------
# AgentRuntimeService — run_agent_loop
# ---------------------------------------------------------------------------

QueryExecutor = object  # minimal type hint; the mock in tests has execute_read_only


async def _runAgentLoopIteration(
    *,
    messages: list,
    llm_client,
    tool_schemas: list[dict],
    cost_budget_usd: float,
    cumulative_cost: float,
    cost_per_1k_input: float,
    cost_per_1k_output: float,
    run_id: str | None = None,
    session_id: str | None = None,
    iteration: int = 0,
) -> _AgentLoopStepResult:
    """单次 LLM 决策迭代：调用 complete_with_tools，检查 cost cap。"""
    llm_messages = [_to_llm_message(m) for m in messages]
    response = await llm_client.complete_with_tools(
        messages=llm_messages,
        tools=tool_schemas,
        tool_choice="auto",
    )
    prompt_tokens, completion_tokens = _usage_tokens(response.usage)
    cached_tokens = getattr(response, "cachedTokens", None)
    _logIterationTokenProfile(
        run_id=run_id,
        session_id=session_id,
        iteration=iteration,
        response=response,
        messages=llm_messages,
        tool_schemas=tool_schemas,
    )
    cost_incurred = float(
        _cost_for_usage(
            prompt_tokens,
            completion_tokens,
            cost_per_1k_input=cost_per_1k_input,
            cost_per_1k_output=cost_per_1k_output,
        )
    )
    new_total = cumulative_cost + cost_incurred

    if new_total > cost_budget_usd:
        return _AgentLoopStepResult(
            ai_message=None,
            tool_calls_to_run=[],
            answer_text=None,
            final_sql=None,
            cost_incurred=cost_incurred,
            should_stop=True,
            stop_reason="cost_cap",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
        )

    ai_message = _buildAiMessage(response)

    if not response.tool_calls:
        return _AgentLoopStepResult(
            ai_message=ai_message,
            tool_calls_to_run=[],
            answer_text=response.content,
            final_sql=None,
            cost_incurred=cost_incurred,
            should_stop=True,
            stop_reason="answered",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
        )

    return _AgentLoopStepResult(
        ai_message=ai_message,
        tool_calls_to_run=response.tool_calls,
        answer_text=None,
        final_sql=None,
        cost_incurred=cost_incurred,
        should_stop=False,
        stop_reason="continue",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_tokens=cached_tokens,
    )


def _logToolResultProfile(
    *,
    run_id: str | None,
    session_id: str | None,
    iteration: int,
    tool_call_id,
    tool_name: str,
    raw_content: str,
    sent_content: str,
    row_count: int | None,
) -> None:
    """工具结果 raw vs sent 探针（转义放大 + 行数）。同迭代探针：失败只留 warning。"""
    from app.services import l4_token_profile

    if not logger.isEnabledFor(logging.INFO):
        return
    try:
        l4_token_profile.logToolResultProfile(
            l4_token_profile.buildToolResultProfile(
                runId=run_id,
                sessionId=session_id,
                iteration=iteration,
                toolCallId=str(tool_call_id) if tool_call_id is not None else None,
                toolName=tool_name,
                rawContent=raw_content,
                sentContent=sent_content,
                rowCount=row_count,
            )
        )
    except Exception:
        logger.warning(
            "agent_loop.token_profile_failed (tool_result tool=%s)", tool_name, exc_info=True
        )


def _logIterationTokenProfile(
    *,
    run_id: str | None,
    session_id: str | None,
    iteration: int,
    response,
    messages: list,
    tool_schemas: list[dict],
) -> None:
    """逐轮 token 构成探针（纯观测）。度量绝不允许打断循环：任何异常只留 warning。"""
    from app.services import l4_token_profile

    if not logger.isEnabledFor(logging.INFO):
        return
    try:
        profile = l4_token_profile.buildIterationProfile(
            runId=run_id,
            sessionId=session_id,
            iteration=iteration,
            modelName=getattr(response, "model", "") or "",
            messages=messages,
            toolSchemas=tool_schemas,
            usage=response.usage,
            cachedTokens=getattr(response, "cachedTokens", None),
        )
        l4_token_profile.logIterationProfile(profile)
    except Exception:
        logger.warning(
            "agent_loop.token_profile_failed run_id=%s iteration=%d",
            run_id,
            iteration,
            exc_info=True,
        )


def _buildAiMessage(response) -> Any:
    """把 LlmResponseWithTools 转 AIMessage（langchain）。dev venv 缺包时降级为 dict。

    tool_calls 序列化为 OpenAI 兼容格式（type=function + function.arguments 是 JSON 字符串），
    否则深求/openai 反序列化报错：messages[i]: unknown variant `tool_call`, expected `function`。
    AIMessage 用 langchain 的 tool_calls 结构（id/name/args），但其实只走 dict 兜底路径
    （langchain 只是类型注解占位，最终 _to_llm_message 序列化时按 OpenAI 格式）。
    """
    # OpenAI 兼容 tool_calls：{id, type:'function', function:{name, arguments(JSON 字符串)}}
    openai_tool_calls = [
        {
            "id": tc.id,
            "type": "function",
            "function": {
                "name": tc.name,
                "arguments": json.dumps(tc.args, ensure_ascii=False),
            },
        }
        for tc in response.tool_calls
    ]
    try:
        from langchain_core.messages import AIMessage
        return AIMessage(
            content=response.content or "",
            tool_calls=[
                {"id": tc.id, "name": tc.name, "args": tc.args}
                for tc in response.tool_calls
            ],
        )
    except ImportError:
        return {
            "role": "assistant",
            "content": response.content or "",
            "tool_calls": openai_tool_calls,
            "type": "ai",
        }


async def _dispatchSingleTool(
    *,
    tc,
    session: AsyncSession,
    executor,
    run_id: str | None = None,
    session_id: str | None = None,
    iteration: int = 0,
    executed_sqls: list[str] | None = None,
    trace_steps: list[dict] | None = None,
    pinned_release_id: int | None = None,
    userId: int | None = None,
    roles: tuple[str, ...] = (),
    datasourceId: int | None = None,
) -> Any:  # ToolMessage
    """处理单个 tool_call → ToolMessage。

    ``executed_sqls``：成功执行的 SQL 累积列表（调用方持有），
    供 loop 结束时兜底回填 final_sql；失败的 SQL 不进入。

    ``trace_steps``：执行轨迹收集器（调用方持有）。每次工具执行后追加一条
    摘要（参数 / 计数 / 耗时 / 成败），供事后「执行轨迹卡」落库与回放。

    身份（spec §9.2）：``userId`` = 元数据库 users.id（int，ACL 口径），
    ``roles`` = 角色 code，``datasourceId`` = 本 run 选定的数据源；透传给
    ``dispatch_tool_call`` 供读工具过滤候选表。``execute_sql`` 走业务库 adapter
    （执行层守卫按 adapter 自持的 datasourceId 判定），故这里不重复传身份。
    """
    import json

    from app.infrastructure.llm.base_client import ToolCall as Tc
    from app.services import l4_trace

    tc_adapter = Tc(id=tc.id, name=tc.name, args=tc.args)
    startedAt = time.monotonic()

    rowCount: int | None = None
    isError = False
    if tc.name == "execute_sql":
        try:
            sql = tc.args.get("sql", "")
            _assert_read_only(sql)
            rows = await executor.execute_read_only(sql)
            rowCount = len(rows)
            if executed_sqls is not None:
                executed_sqls.append(sql.strip())
            # 列式 + 行数上限：执行器取全量，只截喂给 LLM 的序列化（rowCount 仍真值）
            content = json.dumps(
                encodeExecuteSqlResult(rows),
                ensure_ascii=False,
                default=str,
            )
        except Exception as exc:
            isError = True
            content = json.dumps(
                {"error": type(exc).__name__, "detail": str(exc)},
                ensure_ascii=False,
            )
    else:
        result = await dispatch_tool_call(
            tc_adapter,
            session=session,
            pinnedReleaseId=pinned_release_id,
            userId=userId,
            roles=roles,
            datasourceId=datasourceId,
        )
        isError = bool(getattr(result, "is_error", False))
        content = result.content

    if trace_steps is not None:
        trace_steps.append(
            l4_trace.buildStep(
                index=len(trace_steps),
                iteration=iteration,
                tool=tc.name,
                args=tc.args,
                rawContent=content,
                isError=isError,
                elapsedMs=(time.monotonic() - startedAt) * 1000,
            )
        )

    # 工具结果是 JSON 数据：只转 & < >（引号保留），避免 &quot; 放大 + 保持可读
    safeContent = wrapUntrustedStructured(UntrustedLabel.AGENT_TOOL_RESULT, content)
    _logToolResultProfile(
        run_id=run_id,
        session_id=session_id,
        iteration=iteration,
        tool_call_id=tc.id,
        tool_name=tc.name,
        raw_content=content,
        sent_content=safeContent,
        row_count=rowCount,
    )
    try:
        from langchain_core.messages import ToolMessage
        return ToolMessage(content=safeContent, tool_call_id=tc.id, name=tc.name)
    except ImportError:
        return {
            "role": "tool",
            "content": safeContent,
            "tool_call_id": tc.id,
            "name": tc.name,
            "type": "tool",
        }


async def run_agent_loop(
    self,
    *,
    session: AsyncSession,
    user_id: int,
    question: str,
    llm_client,
    executor,
    ontology,
    # 2026-10-31：5 → 10。「为什么」类归因问题实测耗 5 轮在探表/试错 SQL 上
    # （list_tables + describe_table×3 + execute_sql×3），第 5 轮就到顶、从未进入
    # 写结论的轮次，用户只拿到 [L4:max_iterations] 前缀的半句话。成本仍由
    # cost_budget_usd 兜底（默认 0.5 USD），迭代上限只决定「有预算时能否收敛」。
    max_iterations: int = 10,
    cost_budget_usd: float = 0.5,
    cost_per_1k_input: float = 0.0,
    cost_per_1k_output: float = 0.0,
    sessionId: str | None = None,
    pinnedReleaseId: int | None = None,
    userId: int | None = None,
    roles: tuple[str, ...] = (),
    datasourceId: int | None = None,
) -> AgentLoopResult:
    """LLM 驱动的 agent loop（纯 Python async while 实现）。

    `pinnedReleaseId`（P3d D29）：会话钉住的语义发布 id（`session_query_state`
    的 P2 D16 快照）⇒ 本体读工具改读那一版快照；None = 直读治理表（与现状一致）。
    

    Architecture 偏差说明：本实现用纯 Python async while loop，未采用 LangGraph StateGraph，
    因为所有 handler 都是 async、StateGraph node 包装复杂且测试 mock 困难。
    AgentState TypedDict 保留为后续 LangGraph 升级占位（见 agent_state.py）。

    ``cost_per_1k_input`` / ``cost_per_1k_output``：来自**调用方解析出的 model config**，
    本函数无从得知实际用哪个模型，故单价必须由外部传入。二者为 0（默认）时
    ``total_cost_usd`` 恒为 0——调用方须显式传真实单价，否则 L4 成本会被静默低估。

    终止条件：answered / max_iterations / cost_cap / error
    """
    from app.services.agent_state import AgentState  # noqa: F401 — future LangGraph upgrade
    _logLoopStart(user_id, question)
    startedAt = time.monotonic()

    # 身份（spec §9.2）：user_id 字符串只用于审计日志；ACL 判定用 userId（dbUserId）。
    # datasourceId 是本 run 选定的数据源（读工具按「用户 × 数据源」过滤候选表）。
    state = _initLoopState(
        question, userId=userId, roles=roles, datasourceId=datasourceId
    )
    # 探针归因字段：runId 串起逐轮 profile / 工具结果行 / loop_end 汇总
    state["run_id"] = uuid.uuid4().hex[:12]
    state["session_id"] = sessionId
    # P3d D29：本 loop 的工具本体读钉住哪一版语义发布（None = 直读治理表）
    state["pinned_release_id"] = pinnedReleaseId
    state["cached_tokens"] = None
    messages = state["messages"]

    while state["iterations"] < max_iterations:
        raiseIfCancelled()
        try:
            await _runOneStep(
                state,
                llm_client,
                TOOL_SCHEMAS,
                cost_budget_usd,
                cost_per_1k_input=cost_per_1k_input,
                cost_per_1k_output=cost_per_1k_output,
            )

            if state["terminated_reason"] in ("answered", "cost_cap"):
                break

            raiseIfCancelled()
            await _executePendingToolCalls(
                state=state,
                session=session,
                executor=executor,
            )
        except Exception as exc:
            # 终止原因 error：中途失败（限流 / 超时 / 工具派发异常）时，**前面若干轮
            # 的钱已经花了**。这里必须收敛成「带累计 token 的正常返回」，而不是让
            # 异常穿出去——调用方（chat_service._runL4AgentLoop）的 except 在
            # _recordUsage 之前 return，异常一穿出去累计值就随之丢失，L4 的这部分
            # 花费既不在台账、也不在监控埋点里（核心约束 #3）。
            # 行为不变：结果 terminated_reason="error" → answer_text 为 None →
            # _maybeRunL4AgentLoop 照旧降级 L2/L3。
            #
            # ⚠️ **失败的那一轮自己**已消耗的 token 也要补进来（Q4-A03 修复）：
            # provider 已返回响应、但 tool_calls 后处理解析失败时，
            # ``OpenAiClient.complete_with_tools`` 把**已读取**的 usage 挂在
            # ``LlmClientError.tokens`` 上抛（失败路径用量携带，§15 末尾第 3 项）。
            # 此前本 except 把异常整个吞掉、既不读该字段也不走
            # ``llm_retry_policy.consumedTokens`` ⇒ **那一轮真实计费的钱在台账里
            # 彻底消失**（失败前几轮的累计值还在，失败的这一轮没了）。
            _addFailedRoundUsage(
                state,
                exc,
                cost_per_1k_input=cost_per_1k_input,
                cost_per_1k_output=cost_per_1k_output,
            )
            logger.warning(
                "agent_loop 迭代失败，按 error 终止（保留已消耗 token 以落台账）",
                exc_info=True,
            )
            state["terminated_reason"] = "error"
            break

    # max_iterations 兜底：若耗尽迭代但 LLM 在最后一轮仍有自然语言输出（即便伴生 tool_calls），
    # 用该内容作为 answer_text，避免 chat_service 因 answer_text is None 降级到 L2。
    # 历史 bug：5 次迭代都继续调工具 → answer_text=None → 路由 L2 看似生效实则 L4 失败。
    if (
        state["terminated_reason"] == "max_iterations"
        and state["answer_text"] is None
    ):
        fallback = _extract_last_ai_content(state["messages"])
        if fallback:
            state["answer_text"] = fallback

    # final_sql 兜底：显式围栏优先（answered 分支已取），否则回显最后一条**成功执行**
    # 的 SQL。实际被消费的终止原因是 answered 与 max_iterations（error / cost_cap 在
    # chat_l4 侧会降级 L2/L3，final_sql 随之丢弃）；这里统一算，避免两条分支各写一遍。
    if not state["final_sql"]:
        state["final_sql"] = _lastExecutedSql(state)

    _logLoopEnd(
        user_id=user_id,
        terminated_reason=state["terminated_reason"],
        iterations=state["iterations"],
        total_cost=state["total_cost"],
    )

    # 事后执行轨迹（2026-10-31）：只含工具名/参数摘要/计数/耗时/状态；
    # 没有工具调用（纯文字回答）时不出卡 —— 空轨迹卡是噪声；
    # error / cost_cap 会降级 L2/L3，轨迹无处挂载 —— 不出快照。
    from app.services import l4_trace

    traceSteps = state["trace_steps"]
    agentTrace = (
        l4_trace.buildTrace(
            steps=traceSteps,
            terminatedReason=state["terminated_reason"],
            iterations=state["iterations"],
            totalMs=(time.monotonic() - startedAt) * 1000,
        )
        if traceSteps and state["terminated_reason"] in _TRACEABLE_TERMINATIONS
        else None
    )

    from app.services import l4_token_profile

    if logger.isEnabledFor(logging.INFO):
        try:
            l4_token_profile.logLoopEndProfile(
                l4_token_profile.buildLoopEndProfile(
                    runId=state.get("run_id"),
                    sessionId=state.get("session_id"),
                    modelName=getattr(llm_client, "modelName", "") or "",
                    iterations=state["iterations"],
                    terminatedReason=state["terminated_reason"],
                    promptTokens=state["prompt_tokens"],
                    completionTokens=state["completion_tokens"],
                    cachedTokens=state.get("cached_tokens"),
                )
            )
        except Exception:
            logger.warning("agent_loop.token_profile_failed (loop_end)", exc_info=True)

    return AgentLoopResult(
        final_sql=state["final_sql"],
        answer_text=state["answer_text"],
        iterations_used=state["iterations"],
        tool_calls_made=state["tool_calls_made"],
        total_cost_usd=round(state["total_cost"], 6),
        terminated_reason=state["terminated_reason"],
        prompt_tokens=state["prompt_tokens"],
        completion_tokens=state["completion_tokens"],
        agent_trace=agentTrace,
    )


def _logLoopStart(user_id: int, question: str) -> None:
    """Audit log: loop start."""
    logger.info(
        "agent_loop.start user_id=%s question_len=%d",
        user_id,
        len(question),
    )


def _logLoopEnd(*, user_id: int, terminated_reason: str, iterations: int, total_cost: float) -> None:
    """Audit log: loop end."""
    logger.info(
        "agent_loop.end user_id=%s terminated=%s iterations=%d cost=%.6f",
        user_id,
        terminated_reason,
        iterations,
        total_cost,
    )


def _initLoopState(
    question: str,
    *,
    userId: int | None = None,
    roles: tuple[str, ...] = (),
    datasourceId: int | None = None,
) -> dict:
    """初始化 loop 状态。L1 防御：question 用 <user_question> 包裹。

    ``userId`` / ``roles`` / ``datasourceId``：工具层 ACL 身份（spec §9.2）。
    显式进 state 而不是当隐式 ContextVar 推断——调用链只有一条，易审计。
    """
    safeQuestion = wrapUntrusted(UntrustedLabel.USER_QUESTION, question)
    try:
        from langchain_core.messages import HumanMessage
        messages = [
            _build_system_message(_L4_SYSTEM_PROMPT),
            HumanMessage(content=safeQuestion),
        ]
    except ImportError:
        # dev/test venv 可能缺 langchain_core；用 dict shim
        messages = [
            _build_system_message(_L4_SYSTEM_PROMPT),
            {"role": "user", "content": safeQuestion, "type": "human"},
        ]

    return {
        "messages": messages,
        "iterations": 0,
        "total_cost": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "tool_calls_made": [],
        "executed_sqls": [],
        "acl_user_id": userId,
        "acl_roles": tuple(roles or ()),
        "acl_datasource_id": datasourceId,
        # 执行轨迹逐步累积（tuple：每步拼接新元组，不原地改历史）
        "trace_steps": (),
        "terminated_reason": "max_iterations",
        "final_sql": None,
        "answer_text": None,
    }


async def _runOneStep(
    state: dict,
    llm_client,
    tool_schemas: list[dict],
    cost_budget_usd: float,
    *,
    cost_per_1k_input: float,
    cost_per_1k_output: float,
) -> None:
    """执行一次 LLM step；in-place 更新 state。"""
    step = await _runAgentLoopIteration(
        messages=state["messages"],
        llm_client=llm_client,
        tool_schemas=tool_schemas,
        cost_budget_usd=cost_budget_usd,
        cumulative_cost=state["total_cost"],
        cost_per_1k_input=cost_per_1k_input,
        cost_per_1k_output=cost_per_1k_output,
        run_id=state.get("run_id"),
        session_id=state.get("session_id"),
        iteration=state["iterations"] + 1,
    )
    state["iterations"] += 1
    state["total_cost"] += step.cost_incurred
    state["prompt_tokens"] += step.prompt_tokens
    state["completion_tokens"] += step.completion_tokens
    if step.cached_tokens is not None:
        state["cached_tokens"] = (state.get("cached_tokens") or 0) + step.cached_tokens

    if step.should_stop:
        state["terminated_reason"] = step.stop_reason
        if step.stop_reason == "answered":
            state["messages"].append(step.ai_message)
            state["answer_text"] = step.answer_text
            state["final_sql"] = _extract_final_sql(state["messages"])
        return

    state["messages"].append(step.ai_message)
    state["pending_tool_calls"] = step.tool_calls_to_run


async def _executePendingToolCalls(*, state: dict, session, executor) -> None:
    """执行 pending tool_calls；in-place 更新 state.tool_calls_made / messages。

    轨迹收集用局部 list 累积，finally 里一次性回写 tuple —— 中途异常终止时
    已执行的步骤仍然保留（max_iterations / error 的轨迹恰恰最有诊断价值）。
    """
    traceSteps = list(state["trace_steps"])
    try:
        for tc in state.pop("pending_tool_calls", []):
            raiseIfCancelled()
            state["tool_calls_made"].append(tc.name)
            tm = await _dispatchSingleTool(
                tc=tc,
                session=session,
                executor=executor,
                run_id=state.get("run_id"),
                session_id=state.get("session_id"),
                iteration=state["iterations"],
                executed_sqls=state["executed_sqls"],
                trace_steps=traceSteps,
                pinned_release_id=state.get("pinned_release_id"),
                userId=state.get("acl_user_id"),
                roles=state.get("acl_roles") or (),
                datasourceId=state.get("acl_datasource_id"),
            )
            state["messages"].append(tm)
    finally:
        state["trace_steps"] = tuple(traceSteps)


# monkey-patch onto AgentRuntimeService (keeps original class untouched)
AgentRuntimeService.run_agent_loop = run_agent_loop
