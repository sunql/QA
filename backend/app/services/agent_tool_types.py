"""Agent 工具的类型契约（feat-wiki-knowledge M8 从 ``agent_tools`` 抽出）。

**为什么单独一个模块**：``agent_tools`` 是「工具注册表 + 内置 handler」，
``agent_tools_wiki`` 是「Wiki 领域 handler」；后者要构造 ``ToolResult``，
前者要 import 后者的 handler 去填 ``BUILTIN_HANDLERS``。若类型仍定义在
``agent_tools`` 里，两个模块就互为导入方 —— 循环。把**被双方共享的类型**
下沉到本模块即可解开，且不改变任何运行时身份（``agent_tools`` 仍 re-export
这些名字，既有 ``from app.services.agent_tools import ToolResult`` 全部照旧）。

本模块只有声明与派生视图（``toolDefinitionOf`` 由 ``AgentTool`` 派生，
不是第二份权威表）；
V1.4 P1-06 增补统一协议字段：``read_only`` / ``timeout_seconds`` /
``max_cost_usd`` / ``ToolResult.error_code`` 与冻结的 ``ToolErrorCode``。
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.llm.base_client import BaseLlmClient

logger = logging.getLogger(__name__)

LlmFactory = Callable[[Any], BaseLlmClient]


class ToolErrorCode(StrEnum):
    """统一工具协议错误码（V1.4 P1-06 冻结；只增不改）。"""

    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TIMEOUT = "TIMEOUT"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    AGENT_UNAVAILABLE = "AGENT_UNAVAILABLE"


# 字面量元组（不用模块级推导式）：`findImportTimeHooks` 会把「调用实参携带
# 本地可调用（ToolErrorCode）」判为 import 期不可证代码 ⇒ 传递闭包守卫红。
DEFAULT_TOOL_ERROR_CODES: tuple[str, ...] = (
    ToolErrorCode.INVALID_ARGUMENTS.value,
    ToolErrorCode.PERMISSION_DENIED.value,
    ToolErrorCode.TIMEOUT.value,
    ToolErrorCode.BUDGET_EXHAUSTED.value,
    ToolErrorCode.EXECUTION_FAILED.value,
    ToolErrorCode.AGENT_UNAVAILABLE.value,
)


@dataclass(frozen=True)
class AgentToolContext:
    """工具执行上下文（每次 run 注入；不可变）。"""

    llm_factory: LlmFactory | None = None
    # 与 llm_factory 成对：工具 handler 调 LLM 后要按**实际使用模型的单价**计量成本
    # （USD），单价只能来自真实 LlmConfig。只给工厂不给配置 ⇒ handler 无从定价，
    # 只能降级（见 SupplierRiskService._generateRiskPoints）。
    llm_config: Any | None = None
    actor: str = "runtime"
    # M3-2：业务库工具（purchase_history_query 等）的业务数据源绑定。
    # None ⇒ 工具回退默认活跃业务源（DataSourceService 语义，停用源 fail-closed）。
    datasource: Any | None = None
    # M3-4：文档类工具（procurement_policy_search）的密级闸数据源。
    # None ⇒ 该类工具 fail-closed（不检索——无密级核验 = 越权面）。
    user: Any | None = None
    # V1.4 P1-06 执行上下文契约（A02 执行号 + 编排 run/step 映射）。
    # 全部服务端派生，禁止来自客户端入参；重试复用同号（A02 口径）。
    execution_id: str | None = None
    run_id: str | None = None
    step_id: str | None = None
    attempt: int = 0
    organization: str | None = None


@dataclass(frozen=True)
class ToolResult:
    """工具执行结果。data 必须 JSON-serializable（camelCase alias 对齐 API 契约）。"""

    data: dict
    answer: str
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    llm_model_name: str | None = None
    # V1.4 P1-06：统一错误码（None = 成功）；取值见 ToolErrorCode。
    error_code: str | None = None


AgentHandler = Callable[[AsyncSession, dict, AgentToolContext], Awaitable[ToolResult]]
ArgExtractor = Callable[[str], dict | None]


@dataclass(frozen=True)
class AgentTool:
    """Agent 可调用的工具（function-calling 风格注册元数据）。"""

    name: str
    description: str
    data_object: str  # ACL 主题，与 AgentAccessPolicy.data_object 对齐
    input_schema: dict  # JSON Schema（供未来 LLM function calling 复用）
    arg_extractor: ArgExtractor  # 原始输入 → args dict；解析失败返回 None
    handler: AgentHandler  # 用解析后的 args 执行并返回 ToolResult
    data_layers: tuple[str, ...] = ()  # 工具读取的数据层（DIM/DWD/FEATURE…）；() = 层无关（回退到对象粒度）
    # D08（V1.4 FIX-04）：装配时的 ``agent_tool_config.version`` 快照 ——
    # 执行证据据此证明「用的是当前有效版本」。硬编码注册（非 DB 装配）为 None。
    version: int | None = None
    # V1.4 P1-06 统一工具协议字段（安全默认 + **不是**业务写入面）：
    # - ``read_only``：P1 只读边界；执行器对 False 的工具在执行前拒绝；
    # - ``timeout_seconds``：单工具超时（None = 不单独设限，沿用调用方预算）；
    # - ``max_cost_usd``：单工具成本预算声明（None = 不单独设限）。
    read_only: bool = True
    timeout_seconds: float | None = None
    max_cost_usd: float | None = None


@dataclass(frozen=True)
class ToolDefinition:
    """统一工具定义协议视图（V1.4 P1-06）。

    由 ``AgentTool`` 经 :func:`toolDefinitionOf` 派生；**不是**第二份权威表。
    下游（ONT-05 C6 / P1-08）消费名称、版本、schema、只读标记、超时/预算
    与错误码集合时使用本视图。
    """

    name: str
    version: int | None
    input_schema: dict
    read_only: bool = True
    timeout_seconds: float | None = None
    max_cost_usd: float | None = None
    data_object: str = ""
    data_layers: tuple[str, ...] = ()
    error_codes: tuple[str, ...] = DEFAULT_TOOL_ERROR_CODES


def toolDefinitionOf(tool: AgentTool) -> ToolDefinition:
    """从 ``AgentTool`` 派生不可变协议视图（深拷贝 schema，不改本体）。"""
    return ToolDefinition(
        name=tool.name,
        version=tool.version,
        input_schema=copy.deepcopy(tool.input_schema),
        read_only=tool.read_only,
        timeout_seconds=tool.timeout_seconds,
        max_cost_usd=tool.max_cost_usd,
        data_object=tool.data_object,
        data_layers=tuple(tool.data_layers),
    )
