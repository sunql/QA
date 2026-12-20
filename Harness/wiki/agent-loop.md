# L4 Agent Loop（Phase 6.4，纯 Python async while loop）

> 本文只覆盖 L4 循环本体；Agent 子系统全貌（数据模型 / 管理面 / 路径 A 单工具
> 直跑 / chat 触发入口）见 [[agent-runtime]]。

> ⚠️ **2026-09-27 重写**：本文档原基于 LangGraph StateGraph 实现假设撰写（路径、节点定义、Checkpointing、LangSmith tracing 等均为**虚构/设计文档遗留**），实际代码是**纯 Python async while loop**。
>
> **路径更正**：
> - Agent Loop 实现在 `app/services/agent_runtime_service.py:960`（`run_agent_loop`；不在 `app/services/agent_loop.py` ——该文件不存在）
> - SQL Guard 实现在 `app/infrastructure/business_db_pool.py`（不在 `app/infrastructure/security/sql_guard.py` ——该文件不存在）
> - L4 由**探索性关键词**触发（`chat_l4.py:39` `_L4_EXPLORATORY_KEYWORDS`：为什么/怎么算/拆解/解释/如何/是什么…）
>   + `ENABLE_L4_AGENT_LOOP` 开关 + 「非显式分步」判定，**不是**「L2 失败升级」；
>   `IntentType.AGENT_RUN` 是**另一条意图**（用户指名 Agent ⇒ 路径 A 单工具直跑，见 [[agent-runtime]]）
>   ——V32 校正（2026-12-20 D10）

LangGraph 的设想被压测**否决**：

| 设想理由 | 实测否决 |
|---|---|
| Checkpointing：中途崩溃可从 checkpoint 恢复 | 实测：所有 handler 都是 async，StateGraph node 包装复杂；mock 难，测试覆盖低 |
| LangSmith tracing | 项目未启用 LangSmith；自建日志够用 |
| Deterministic termination | `while state["iterations"] < max_iterations` 足够确定 |

trade-off：去掉 LangGraph 后启动开销 -50ms，冷启动可忽略；换来的是简单可测。

## 调用入口

`chat_l4._handleNl2SqlAgent`（`app/services/chat_l4.py:42`）是 L4 的**兜底路由**入口：
命中条件 = `ENABLE_L4_AGENT_LOOP` 开关 + 探索性关键词 + 非显式分步问题；
命中后调 `_runL4AgentLoop`（`app/services/chat_l4.py:84`），**未命中即回落 L2/L3**。

⚠️ **V32 校正（2026-12-20 D10）**：此前本文写「L4 由 `IntentType.AGENT_RUN`
命中后调用」——与代码冲突。`IntentType.AGENT_RUN` 命中的是
`chat_service._handleAgentRun`（路径 A 单工具直跑，见 [[agent-runtime]]），
与 L4 循环是两条独立链路。

`_runL4AgentLoop` 调 `agent_runtime_service.run_agent_loop(...)` 拿 `AgentLoopResult`，
落到既有 `_saveQueryState` + `_recordUsage` 收尾链路。

## AgentLoopState / AgentLoopResult

两者均为 frozen dataclass（在 `app/services/agent_runtime_service.py`，**不是 `app/services/agent_loop.py`**）：

```python
# app/services/agent_runtime_service.py:426
@dataclass(frozen=True)
class AgentLoopResult:
    final_sql: str | None             # 最终 SQL（失败时为 None）
    answer_text: str | None           # 最终自然语言回答
    iterations_used: int              # tool-call 轮数
    tool_calls_made: list[str]        # 调过的工具名
    total_cost_usd: float
    terminated_reason: str            # "answered" | "max_iterations" | "cost_cap" | "error"
    prompt_tokens: int                # H2 修复后增（H1/H2 批）
    completion_tokens: int            # 同上
    agent_trace: dict | None = None   # 执行轨迹快照（工具名/参数摘要/计数/耗时/状态）
```

> ⚠️ **V28 校正（2026-12-20 D10）**：旧版贴的是**已不存在的字段**
> （`sql` / `success` / `iterations` / `cost_so_far_usd` / `tool_call_history` /
> `error` / `cost_cap_hit`）。现行字段集由
> `backend/app/tests/unit/test_v14_d10_wiki_doc_alignment.py` 与 dataclass 比对钉住
> （字段集不一致即红）。

**实现要点**：
- State 在循环内是**普通 dict**（不是 dataclass，循环内频繁就地更新；terminate 时才 freeze 为 `AgentLoopResult`）；
- 全程 single-session + `try/except` 在 while 内收敛异常为 `terminated_reason="error"`，不让异常逃逸（否则已花 token 凭空消失，H2 批实测抓出）；
- 终止条件有 4 个：`answered` / `max_iterations` / `cost_cap` / `error`；
  **「成功」不再由 `success` 字段表达**——由 `terminated_reason == "answered"`
  且 `answer_text` 非空共同表达（消费方：`chat_l4._buildL4ChatResponse`）。

## 5 NL2SQL Tools

5 个 tool 全部实现在 `app/services/agent_tools_nl2sql.py`：

| Tool | 作用 | 何时用 |
|---|---|---|
| `list_tables` | 列当前数据源所有表（table_name / table_type / remark） | LLM 不知道有哪些表 → JOIN 前发现 |
| `describe_table` | 取单表 columns + nullable + PK + FK refs | LLM 要写 WHERE/JOIN 前要列名 |
| `sample_rows` | 抽样 ≤5 行（带 SQL Guard） | LLM 不确定列值形态 |
| `execute_sql` | 执行 SELECT，**过 SQL Guard 后**由 `datasource_service.execute_readonly` 跑 | LLM 写完 SQL 要先验证 |
| `list_joins` | 取两表间 JOIN 边（`ontology_property` FK 图 + information_schema） | LLM 找到两张表但不知怎么连 |

每个 tool 都有 `cost_usd` 字段（按调用的 LLM 估计成本或固定常数），累加到 `cost_so_far_usd`。
`execute_sql` 调 SQL Guard 失败不抛异常，转写 `{"error": "...", "cost_usd": 0.0}` 让 LLM 自我修复。

### 工具结果契约（② 工具结果瘦身，2026-10-31）

工具结果占 L4 prompt 的 90%+（① 取证：92%，其中 describe_table 58.6% / list_joins 33.4%），
因此**创建期**（不是历史重写——改写旧消息会打断 prompt cache 前缀）按下列形态编码：

| Tool | 返回形态 | 关键点 |
|---|---|---|
| `list_tables` | `{"tables": [...]}` | 按 `source_table` 去重保序（同一物理表可对应多个 ontology_class） |
| `describe_table` | `{"table", "column_format", "columns": [[name, alias, data_type, source_column, flags, ref]]}` | 列式；`alias` 等于 name/source_column 时置 `""`；`flags` 取 `PK`/`FK`/`PK,FK`/`""`；`ref` 把 `ref_class_id` 解析成**目标表名**（class_id 对 LLM 无用） |
| `execute_sql` | `{"columns", "rows": [[...]], "row_count", ["truncated", "note"]}` | 行数上限 `L4_TOOL_ROW_CAP=100`；`row_count` 恒为**真实总数**；截断时带 `truncated`+`note`（提示在 SQL 内聚合）。执行器仍取全量 |
| `list_joins` | `{"count", "edges": ["TABLE.COL -> TABLE.COL (LEFT) # desc"]}` | 端点 class_id 解析成表名、不可解析的边跳过；反向重复边去重（列集合参与键，保留同表对不同列）；可选 `tables` 过滤（裸表名或 schema.table，大小写不敏感） |

**转义通道**：工具结果用 `wrapUntrustedStructured`（`prompt_sanitizer.py`）——只转 `& < >`，
保留引号（免 `&quot;` 放大）；`&` 先转义保证数据里的 `&lt;/x&gt;` 无法一次解码还原，
`<`→`&lt;` + U+200B 打断关闭标签的防御不变。其余 label 仍用 5 字符版 `wrapUntrusted`。

实测（同题复跑 `l4-tool-slim-20261031-1`）：Σprompt 116,696 → 29,525（−74.7%），
describe_table 68,334 → 18,176 tokens，list_joins 38,931 → 2,046 tokens，
转义净增 116,120 → 156 字符。详见 `Harness/changes/2026-10-31-l4-tool-slimming/summary.md`。

### 消息角色契约（④ system 角色修复，2026-10-31）

`_to_llm_message` 必须把 `type == "system"` 的消息转成 `LlmMessage(role="system", ...)`。
`_initLoopState` 的消息 0 是 `_L4_SYSTEM_PROMPT`（安全前言 + 行为规则），**绝不能掉进 fallback**：
`role: str` 原样透传给 provider，一旦折成 `role="user"` + `str(msg)`，安全前言就降级为用户输入
（还外带 ~77 字符 repr 噪声）。`l4_token_profile` 已把 `system` 当独立桶，修复后逐轮组件应为
`system ~844 / user ~35` 而不是 `user ~913`。修复后同题复跑首次以 `answered` 结束
（前两次都是 `max_iterations`）——系统级指令让模型遵守了迭代预算。
详见 `Harness/changes/2026-10-31-l4-system-role/summary.md`。

**缓存口径**：`cachedTokens ÷ 本轮 prompt` 会低估命中率（分母含本轮新增）。唯一可命中的前缀是
**上一轮 prompt**，所以正确口径是 `cachedTokens ÷ P_{i-1}`；按下限 `ΣP_i − 0.75·ΣP_{<n}` 可快速判断
「缓存是否已到顶」——实测多次运行均低于下限，说明前缀本就对齐，无需再优化。

## BaseLlmClient.complete_with_tools

抽象方法在 `app/infrastructure/llm/base.py`，所有 LLM 客户端必须实现以支持 tool calling。
工具调用协议统一为 OpenAI function_call 形态（Ollama 用 JSON mode 结构化输出兜底）。

## 主循环（伪代码）

```python
# app/services/agent_runtime_service.py:1016（while 体）
state = _initLoopState(question)
while state["iterations"] < max_iterations:
    state["iterations"] += 1
    try:
        response = await client.complete_with_tools(messages, tools, model_config_id)
    except Exception as exc:
        state["terminated_reason"] = "error"
        state["error"] = str(exc)
        break
    # 累加本轮 token（成功路径，H2 修复）
    pt, ct = _usage_tokens(response.usage)
    state["prompt_tokens"] += pt
    state["completion_tokens"] += ct
    state["cost_so_far_usd"] += _cost_for_usage(...)
    # 终止判定：answered / cost_cap / max_iterations
    if response.has_final_sql and not response.tool_calls:
        state["terminated_reason"] = "answered"
        state["sql"] = _extract_final_sql(response)
        break
    if state["cost_so_far_usd"] >= max_cost_usd:
        state["terminated_reason"] = "cost_cap"
        break
    # 执行 tool → 把结果拼回 messages → 下一轮
    for tc in response.tool_calls:
        result = await _execute_tool(tc)
        messages.append(_tool_message(tc, result))
    # max_iterations 兜底（防止 LLM 最后一次响应伴生 tool_calls 被视为 continue）
# freeze
return AgentLoopResult(...)
```

> ⚠️ **`max_iterations` 不是「大点好」**：实测 LLM 反复 `describe_table` 是**prompt 没设预算**的问题（`agent_runtime_service.py:476` 注释），不是上限太小。改 `_L4_SYSTEM_PROMPT` 加探索≤1 轮 + 一次 CTE 引导即可。
>
> ⚠️ **V28 校正（2026-12-20 D10）**：现行默认值是 **10**（`run_agent_loop(..., max_iterations: int = 10)`，`agent_runtime_service.py:973`），不是旧文档写的 5 —— 2026-10-31 由 5 提到 10（「为什么」类归因问题实测 5 轮耗在探表/试错 SQL 上，第 5 轮就到顶、从未进入写结论的轮次）；成本仍由 `cost_budget_usd`（默认 0.5 USD）兜底。默认值与本文的写法由
> `backend/app/tests/unit/test_v14_d10_wiki_doc_alignment.py` 对照函数签名钉住。

## Cost Cap 机制

```python
MAX_COST_USD = 5.0  # env MAX_AGENT_LOOP_COST_USD 可覆盖
state["cost_so_far_usd"] += _cost_for_usage(...)
if state["cost_so_far_usd"] >= MAX_COST_USD:
    state["terminated_reason"] = "cost_cap"
    break
```

耗尽时返回当时累计的 best-effort SQL（可能空/无效 → 落 "cannot answer"）。

## SQL Guard 双层检查

虽然 SQL Guard 在 `app/infrastructure/business_db_pool.py`（不在 `security/sql_guard.py`），
但 L4 的 SQL Guard 检查**双层**（这条设计仍成立）：

1. **Tool handler 层**（`agent_tools_nl2sql.execute_sql`）：执行前 `sql_guard.check(sql)`，
   `SqlSafetyError` 转 `{"error": "...", "cost_usd": 0.0}` 给 LLM 自愈；
2. **Executor 层**（`datasource_service.execute_readonly`）：连接池层加 `fetchmany(5000)` 行数兜底
   + 客户端 `asyncio.wait_for(queryTimeoutSeconds)`（**没有**连接级 / 服务端 `statement_timeout`，
   也没有库侧只读账号 —— 库侧只读兜底见提案
   `Harness/changes/2026-09-26-sql-guard-db-side-readonly-proposal.md`，未排期）。

```python
# 在 execute_sql tool 内
try:
    sql_guard.check(sql)
except SqlSafetyError as exc:
    return {"error": f"SQL Guard rejected: {exc}", "cost_usd": 0.0}
return await datasource_service.execute_readonly(datasource_id, sql)
```

双层保证 tool handler 被绕过时畸形 SQL 仍被截在连接池层。

## Tool Selection Prompt（`_L4_SYSTEM_PROMPT`）

```text
你是一个 SQL 专家 agent。可用 5 个工具：list_tables / describe_table / sample_rows /
execute_sql / list_joins。目标：生成能回答用户问题的 SELECT SQL。

策略：
1. 用 list_tables 发现可用表
2. 用 describe_table 理解列 schema
3. 用 list_joins 找外键关系
4. 用 sample_rows 验证数据模式
5. 用 execute_sql 在交付前验证 SQL

每次 tool 调用后分析结果再决策。拿到有效 execute_sql 结果时直接回答 SQL。
execute_sql 不要调超过 3 次 —— 先打磨 SQL 再重试。
预算：{cost_so_far_usd:.4f} USD 已用 / {max_cost_usd} USD 上限。
```

> 关键预算提示（[L4 iteration budget]）：**explore ≤ 1 轮**，避免「反复 describe_table
> 耗尽 max_iterations」陷阱（实测：曾因 LLM 反复 describe_table → answer_text=None → 整步失败）。

## 错误恢复

| 错误 | 恢复 |
|---|---|
| `execute_sql` 返 0 行 | 迭代：精修 WHERE / JOIN 条件 |
| `execute_sql` 抛 timeout | 计入 iteration；≥ 3 次 timeout → end with best effort |
| LLM rate limit | backoff 2s, retry 1 次；仍失败 → end |
| SQL Guard 拒绝 | 跳过 `execute_sql` tool 结果，让 LLM 重新生成 |
| Tool 在该数据源不可用 | 返空结果，LLM 继续 |

## Token 构成探针（feat/l4-token-profiling，2026-10-31）

纯观测，不改循环行为、不改台账。探针异常只留 `agent_loop.token_profile_failed` warning。

| 日志 TAG | 时机 | 内容 |
|---|---|---|
| `L4_TOKEN_PROFILE`（event=iteration） | 每轮 `complete_with_tools` 之后、cost_cap 判定之前 | runId/sessionId/iteration/modelName、provider 实测 prompt/completion、cachedTokens（None=缺失，0=未命中）、组件 tiktoken 估值（system/toolSchemas/user/assistant/tool:\<name\>）、scale=P/Σest |
| `L4_TOKEN_PROFILE`（event=loop_end） | run 结束返回前 | 累计 prompt/completion/cached、iterations、terminatedReason（丢轮时对照台账 `Σ逐轮==台账` 校验） |
| `L4_TOOL_RESULT` | 每条工具结果 wrapUntrusted 之后 | rawChars/sentChars/escapeExpansion（转义放大）/rowCount（仅 execute_sql） |

- 组件 token 是 **tiktoken（cl100k_base）估值**，每轮用 provider 真实 prompt_tokens 标定（`scale_i = P_i / Σest_i,c`）；报告分母永远以 provider 实测为准。
- `LlmResponseWithTools.cachedTokens` 新字段（与 `LlmResponse.cachedTokens` 同口径）；usage dict **不加** cached_tokens 键（`agent_orchestration_cost.usageFromMapping` 会读它，加键会改变编排链路成本口径）。
- run_agent_loop 新增可选 `sessionId` 参数（chat_l4 传 `dto.sessionId`）；runId=uuid4().hex[:12] 每次生成，串起逐轮/工具/汇总行。
- 离线分析：`Harness/changes/2026-10-31-l4-token-cost-profiling/analyze_token_profile.py`（薄壳）→ `app/services/l4_token_profile_report.py`（解析/聚合/渲染）。

## 关联文件（实际路径）

| 组件 | 实际路径 |
|---|---|
| Agent Loop 实现 | `app/services/agent_runtime_service.py:960`（`run_agent_loop`） |
| AgentLoopResult | `app/services/agent_runtime_service.py:426` |
| Agent tool 集合 | `app/services/agent_tools_nl2sql.py`（5 tool） |
| BaseLlmClient | `app/infrastructure/llm/base.py` |
| SQL Guard | `app/infrastructure/business_db_pool.py`（`_assert_read_only` / `_assertNoHiddenWrites`） |
| 数据源只读执行 | `app/services/datasource_service.py:execute_readonly` |
| L4 入口 | `app/services/chat_l4.py:42 _handleNl2SqlAgent` → `:84 _runL4AgentLoop` |
| 路由层上下文 | `Harness/wiki/nl2sql-engine.md`（4 层路由章节） |

## 与旧版的差异（按 §2.3 H2 / §15 残差）

- ❌ LangGraph StateGraph（虚构） → ✅ 纯 Python async while loop
- ❌ `app/services/agent_loop.py`（不存在） → ✅ `app/services/agent_runtime_service.py:960`
- ❌ `app/infrastructure/security/sql_guard.py`（不存在） → ✅ `app/infrastructure/business_db_pool.py`
- ❌ Checkpointing / LangSmith tracing（虚构能力） → 无对应实现
- ❌ 连接级 `statement_timeout`（不存在） → 仅客户端 `asyncio.wait_for`
- ✅ AgentLoopResult 加 `prompt_tokens` / `completion_tokens` / `terminated_reason` 字段（H2 批修复计量盲区；
  当时的 `cost_cap_hit` 字段已不存在，终止原因统一由 `terminated_reason` 表达 —— V28 校正）
- ✅ while 体 `try/except` 收敛异常为 `terminated_reason="error"`，保留已花 token（H2 批防丢账）