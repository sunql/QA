# P1-06 · 工具协议与状态机契约（T02 冻结）

**版本**：`v14-p106-runtime-contract-v1`　｜　**日期**：2026-12-20　｜　**基线**：`e8a82983`
**状态**：已冻结（代码与测试同源：`backend/app/services/agent_tool_types.py`、`agent_orchestration_validation.py`、`agent_orchestration_tool_executor.py`、`agent_orchestration_store.py`、`agent_tool_guard.py`、`agent_runtime_service.py`、`agent_orchestration_runner.py`、`mcp_server.py`）
**消费方**：**ONT-05**（C6 动作绑定）、**P1-08**（应用版本/禁用原因/执行标识）、D07/G1/G2 汇总
**对齐基线**：D08 `execution-policy.md`（工具停用三层/证据）、C03 `runtime-contract.md`（租约）、A02 `event-contract.md`（执行号/幂等/尝试）、ONT-05 任务书 §2 C6、`QA_Ontology_Upgrade_V1.0.md` §3.4 C6

> **边界**：P1-06 不开放业务写入；本契约冻结的是**只读工具协议与执行状态机**。
> 通用写动作/审批/幂等落单由 ONT-05 在隔离沙箱验证；本契约只提供消费面字段与执行上下文，不新增第二套审批/幂等引擎。

---

## 1. ToolDefinition / Result 统一协议（C01）

### 1.1 权威源与派生视图

- **唯一权威**：`AgentTool`（运行时注册/装配元数据，`agent_tool_types.py`）。
- **派生视图**：`ToolDefinition = toolDefinitionOf(tool)`（冻结 dataclass；深拷贝 `input_schema`；**不是第二份权威表**，不得反向写回）。
- **结果**：`ToolResult`（`data` / `answer` / token 计量字段 / 新 `error_code`）。
- **旧 Run 适配不变**：`AgentRuntimeService.run` 仍返回 `AgentRunRead`（既有字段集 + `executionId`/`toolVersion`，不新增/不删改）；L4 的 `agent_tools_nl2sql.ToolResult` 是 OpenAI tool-message 线适配形状，保持原样。

### 1.2 字段表

| 字段 | 类型 | 默认 | 语义 |
|---|---|---|---|
| `name` | `str` | — | 工具名（注册表/绑定/证据唯一键） |
| `version` | `int \| None` | `None` | 装配时 `agent_tool_config.version` 快照（D08；硬编码注册为 `None`） |
| `input_schema` | `dict` | — | 严格 JSON Schema object（`validateObjectSchema`） |
| `read_only` | `bool` | `True`（手工构造默认）；DB 装配按 `READ_ONLY_HANDLER_REFS` 派生（仅 BUILTIN 命中 ⇒ `True`，NL2SQL/未审 ⇒ `False` fail-closed） | **只读标记**；P1 边界：`False` 在执行前拒绝（编排 `AGENT_UNAVAILABLE`；runtime 409 `tool_not_readonly`） |
| `timeout_seconds` | `float \| None` | `None` | 单工具超时；`None` = 不单独设限（沿用编排 run `timeout_seconds` 预算 / 调用方） |
| `max_cost_usd` | `float \| None` | `None` | 单工具成本预算**声明元数据**（供 ONT-05/下游消费；P1-06 不单独强制，编排 run 级 `max_cost_usd` 照常强制；`None` = 未声明） |
| `data_object` / `data_layers` | `str` / `tuple` | — / `()` | ACL 主题与数据层（D08/既有） |
| `error_codes` | `tuple[str, ...]` | 全部 `ToolErrorCode` | 可用错误码集合 |

**`ToolResult.error_code`**（`str | None`，默认 `None`）取值（`ToolErrorCode`）：

| 错误码 | 语义 / 映射 |
|---|---|
| `INVALID_ARGUMENTS` | 参数非法/未知字段/超类型/超长（编排内以 `PlannerProtocolError` 反馈，不进 handler） |
| `PERMISSION_DENIED` | ACL 拒绝（编排暂停码 `PERMISSION_DENIED`；runtime 403；文案不含策略内部信息） |
| `TIMEOUT` | 单工具超时（编排落 FAILED 步骤 + 清洗错误码；直调记失败审计） |
| `BUDGET_EXHAUSTED` | 迭代/工具调用/成本/时间预算耗尽（暂停码 `BUDGET_EXHAUSTED` + `detail.budget ∈ {iteration,tool,cost,time}`） |
| `EXECUTION_FAILED` | handler 异常 / 编排 `TOOL_EXECUTION_FAILED` |
| `AGENT_UNAVAILABLE` | Agent/profile/绑定/工具配置不可用、非 BUILTIN、不在只读白名单、schema 损坏、`read_only=False` |

### 1.3 执行前校验顺序（`prepare()` 最早执行点；C02/C03）

```
assertExecutionAllowed（取消 → owner → 租约 → RUNNING → 四类预算）
  → loadActiveAgent(ACTIVE)
  → loadEnabledProfile(enabled)
  → assertSnapshotBinding(run.tool_bindings_snapshot)
  → loadEnabledBinding(enabled)
  → loadEnabledToolConfig(enabled)
  → assertReadOnlyBuiltin(BUILTIN + READ_ONLY_HANDLER_REFS)
  → resolveTool（reload_one + registry.get）
  → assertToolReadOnly(tool.read_only is True)
  → enforceAcl（deny-by-default；FORBIDDEN 优先）
  → validateArgs（schema 合法；参数为 object；全局尺寸边界；未知键；JSON Schema）
  → PreparedTool(tool, args=新副本, toolVersion=config.version)
invoke()（唯一 handler 调用点）→ executeToolHandler（可选 timeout）
```

- 权限/只读拒绝**先于**参数反馈：未授权调用不会拿到可纠正的参数提示，也不泄露 `data_object`/策略。
- 参数校验**从不调用 handler**；错误只含字段路径/schema 关键字/上限，**不回声参数值**。
- 全局边界：单字符串值 ≤ `MAX_TOOL_ARGUMENT_STRING_CHARS = 8000`；整个 arguments JSON ≤ `MAX_TOOL_ARGUMENTS_CHARS = 32000`；单工具可用 JSON Schema 声明更严约束。
- 越权/跨组织：授权主体/组织**只来自服务端身份/DB（`getCurrentUser`/`RequestScope`/用户部门）**；客户端入参中的 `roles`/`departments`/`actor`/`organization` 被忽略，不作为授权依据（集成测试 `TestClientSuppliedIdentityIgnored`）。

---

## 2. 执行上下文契约（A02 执行号对齐）

### 2.1 两层上下文

| 层 | 类型/位置 | 字段 | 说明 |
|---|---|---|---|
| 请求/运行级 | `ExecutionContext`（`execution_context.py`，A02） | `executionId`, `parentExecutionId`, `stepId`, `entry`, `routeMode`, `subject`, `permissionVersion`, `sessionId`, `datasourceId`, `cancelSignal`, `evidenceCollector`, `logicalRequestKey`, `attempt`, `attemptKey`, `stage`, `shared` | 沿 ContextVar 传播；不可变（`replace` 更新）；`CancellationSignal` 为共享可变信号（唯一有意例外） |
| 工具调用级 | `AgentToolContext`（`agent_tool_types.py`，新增 5 字段） | `execution_id`, `run_id`, `step_id`, `attempt`, `organization`（+ 既有 `llm_factory`/`llm_config`/`actor`/`datasource`/`user`） | frozen；全部**服务端派生**；每次工具调用只读传入 handler |

### 2.2 取值映射（实测口径）

| 入口 | `executionId`（`execution_id`） | `runId`（`run_id`） | `stepId`（`step_id`） | `attempt` | 主体 / 组织 |
|---|---|---|---|---|---|
| Agent 直调（`POST /api/v1/agents/{code}/run`） | 无外层上下文 ⇒ `currentOrNewExecution()` 新建一次；Chat 轮内调起 ⇒ 复用外层号 | `None` | 继承当前上下文 `stepId`（直调为 `None`） | 当前上下文 `attempt`（默认 0） | `actor`=服务端 `_user.userId`；`organization`=服务端 `_user.departments[0]` 经 `run(organization=…)` 传入（无则 `None`；**不取客户端入参**） |
| Agent 编排 run（Runner） | `UUID(run.run_id)`（= `executionId` 对外字段 = `runId`） | `run.run_id` | `PLAN/TOOL step.id`（字符串） | 当前上下文 `attempt` | `actor`=`run.created_by`；身份经 DB 还原为 `RequestScope(user)`；`organization` 不伪造（`None`，由 RequestScope/用户部门承载） |
| Chat / 流式 / L4 | 见 A02 `event-contract.md`（同一把号，逻辑幂等 uuid5） | — | — | `beginAttempt` +1，执行号不变 | `subject`=服务端身份 |
| 研究 / 检索 | 见 A02 / C03（turn_id/执行号收口） | — | — | — | — |

**重试复用同号（A02）**：`executionId` 不因重试变化（逻辑请求 uuid5 幂等键 / `beginAttempt` 只递增 `attempt`）；编排崩溃重放复用同一 `run_id` 与同一 `TOOL` 步骤行（`step_id` 不变、`tool_call_count` 只计一次）。
**工具调用证据（D08/FIX-04）**：`evidenceCollector` 的 `tool_invocation` 载荷 = `{toolName, toolVersion, executionId}`，与 `AgentRunRead.executionId` / `toolVersion` 同源；不含参数与结果原文。

### 2.3 样例（冻结）

```json
{
  "executionId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
  "runId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
  "stepId": "42",
  "attempt": 0,
  "entry": "agent_orchestration",
  "subject": "alice",
  "organization": null,
  "toolName": "wiki_search",
  "toolVersion": 3
}
```

---

## 3. 租约与状态机契约（与 C03 一致）

### 3.1 编排 run 租约（`agent_orchestration_run`）

| 字段 | 语义 |
|---|---|
| `status` | `QUEUED / RUNNING / PAUSED / SUCCEEDED / FAILED / CANCELLED`（终态：`SUCCEEDED/FAILED/CANCELLED`） |
| `lease_owner` | 持有者（worker 标识；`host:pid` 形式由 worker 侧生成） |
| `lease_until` | UTC tz-aware；`<= now` 或 **`IS NULL` 均视为过期**（与 C03 一致） |
| `cancel_requested` | 取消请求标志（RUNNING 只置位，不伪装终态） |
| `revision` | 每次状态迁移 +1（续租不改 revision） |
| `started_at` | 每次 `QUEUED→RUNNING` 重置（旧 owner 消耗的时间不计新 owner 的 `timeout_seconds`） |

**条件更新清单**：

| 操作 | WHERE | 语义 |
|---|---|---|
| 回收过期 | `status='RUNNING' AND (lease_until IS NULL OR lease_until <= now)`（`FOR UPDATE SKIP LOCKED` + 再次条件 UPDATE） | 单条原子迁移 ⇒ 并发只回收一次；同时重置 `lease_owner/lease_until/started_at=NULL` |
| 认领 | `status='QUEUED'`（`SKIP LOCKED`） | 一次一个 owner；写 `lease_owner`/`lease_until=now+lease`/`started_at=now`/`revision+1` |
| 续租 | `id=:id AND lease_owner=:me AND status='RUNNING' AND lease_until IS NOT NULL AND lease_until > now` | 持有者 + 未过期；否则 False |
| 执行前守卫 | 行锁重读（`populate_existing=True`） | 取消 → owner → 租约（<null/<=now 失效）→ RUNNING → 预算 |
| 步骤写入（PLAN/TOOL/暂停/成功/失败/取消） | 均经 `_lockLeasedRun` 校验 owner/租约/RUNNING | **失主拒写**；已完成终态不可被回收/反转 |

**预算**（`assertExecutionAllowed`）：`iteration_count >= max_iterations`、`tool_call_count >= max_tool_calls`、`Decimal(cost) >= Decimal(max_cost_usd)`、`now - started_at >= timeout_seconds` ⇒ `OrchestrationPauseError(BUDGET_EXHAUSTED, detail={"budget": <key>})`，且不继续调用后续步骤。**不变量**：与 C03 同款——多副本需共享时钟（偏差 < 租约/3）；应用时钟口径未改。

### 3.2 取消 / 恢复 / 检查点

| 动作 | 语义 | 代码/测试 |
|---|---|---|
| `cancelRun`（QUEUED/PAUSED） | 立即 `CANCELLED` + `finished_at` | `agent_orchestration_run_service.py`、`test_agent_runs_api_cancel.py` |
| `cancelRun`（RUNNING） | 只置 `cancel_requested=true`，状态仍 `RUNNING`；Runner 在下一个安全点（步骤边界）观察到后走 `cancelRun` store 写终态 `CANCELLED`；当前已完成的只读工具观测保留，之后不再调用 LLM/工具 | `test_running_cancel_is_observed_after_the_current_tool_finishes`、新增 `test_cancel_requested_running_run_finalizes_without_further_calls` |
| 取消终态 run | 409 | `test_cancel_terminal_run_returns_409` |
| 崩溃恢复 | 唯一事实 = 已提交步骤行：RUNNING PLAN 复用行重规划（不再 +iteration）；RUNNING TOOL 用原参数重放（同一行、同一 `step_id`、`tool_call_count=1`）；已提交 PLAN 的 CALL_TOOL 重建动作（不重调 Planner）、FINISH/ASK_USER 直接收敛 | `test_agent_orchestration_runner_recovery*.py`（unit+真实 PG） |
| 恢复（`resumeRun`） | 仅 PAUSED；按 `pause_code` 校验补充输入/预算增量；复查当前 Agent/profile/模型/绑定（PERMISSION_DENIED 另复查当前 ACL）；回到 QUEUED；`run_id`/执行号不变 | `test_agent_runs_api_resume.py`、新增 `test_resume_keeps_run_scoped_execution_identity_and_step_context` |
| 重复副作用边界 | 崩溃重放**可能再次调用只读 handler**（同一 TOOL 行/同 step/同执行号，`tool_call_count` 只计一次）；写动作的幂等键/原子落单由 ONT-05 + 采购服务负责，本契约不提供写幂等 | `C07` 矩阵；ONT-05 C6 |

---

## 4. C6 动作执行消费面（交 ONT-05）

> 逻辑契约来源：`QA_Ontology_Upgrade_V1.0.md` §3.4 C6（`actionId、工具版本、目标键、参数摘要、审批凭据、幂等键、runId`；异常：变更参数重审；结果未知先查状态，不盲目重试）。
> **P1-06 不实现写动作**：本契约冻结字段名与来源，ONT-05 的绑定层填充并验证审批/幂等。

### 4.1 输入字段映射

| C6 输入 | 权威来源 / 取值 | P1-06 提供的承载 |
|---|---|---|
| `actionId` | 已注册动作/工具的业务标识（ONT-05 绑定对象；在当前只读工具上等价于工具名 `AgentTool.name`） | `ToolDefinition.name` + `PreparedTool.toolVersion` |
| `toolVersion` | 执行时核验的 `agent_tool_config.version` 快照 | `PreparedTool.toolVersion` / `AgentTool.version` / `AgentOrchestrationStep.tool_version` / 证据 `tool_invocation.toolVersion` |
| `targetKeys` | 服务端回查后的目标业务键集合（来自已校验参数；不是客户端原始入参） | `validateToolArguments` 通过后的 `PreparedTool.args`（schema 只读字段） |
| `paramDigest` | 规范化参数 JSON 的摘要（建议 SHA-256 over canonical JSON `sort_keys=True,separators=(",",":")`）；参数变化即摘要变化 ⇒ 重审 | 由 ONT-05/审批绑定计算；输入为 `PreparedTool.args` |
| `approvalCredential` | 工作流批准凭据（不透明令牌；绑定动作+目标+摘要+版本+提交身份） | P1-06 不签发、不解析；ONT-05/工作流负责，P1-06 不在只读路径透传 |
| `idempotencyKey` | 逻辑请求幂等键（`ExecutionContext.logicalRequestKey` 或业务唯一键） | A02：`deterministicExecutionId(sessionId, logicalRequestKey)` 同键同执行号；`attemptKey` 区分尝试 |
| `runId` | 编排运行标识 = 执行号 | `AgentOrchestrationRun.run_id` = `executionContext.executionId` = `AgentRunRead.executionId` |

### 4.2 输出字段映射

| C6 输出 | 取值 |
|---|---|
| 执行标识 | `executionId`（= `runId`）、`stepId`、`attempt`、`toolName`、`toolVersion` |
| 决策 `decision` | `ALLOW`（prepare 通过） / `DENY`（权限/只读/状态拒绝） / `PAUSE`（`OrchestrationPauseError`） |
| `reasonCode` | 暂停码 `PauseCode:{NEEDS_INPUT,AMBIGUOUS,PERMISSION_DENIED,BUDGET_EXHAUSTED,TOOL_FAILED,PLANNER_OUTPUT_INVALID,AGENT_UNAVAILABLE,INFRASTRUCTURE_ERROR,IDENTITY_UNRESTORABLE}`；工具错误码 `ToolErrorCode:*`；HTTP 直调 404/409/403/422 |
| 有效期 `validUntil` | 租约到期 `run.lease_until`；预算上限（`max_iterations/max_tool_calls/max_cost_usd/timeout_seconds`）；工具版本以 `toolVersion` 为准（版本变更 ⇒ 旧批准失效，需重审） |
| 状态未知处置 | 崩溃/超时后：先按 `runId`/`executionId` 查 run + steps（`GET /api/v1/agent-runs/{runId}/steps`）与审批/内部任务状态；**不盲目重试**（重复请求由 C6 幂等键裁决） |

### 4.3 C6 样例（交 ONT-05；同时见 `handoff/ont05-c6-samples.jsonl`）

```json
{
  "input": {
    "actionId": "wiki_search",
    "toolVersion": 3,
    "targetKeys": ["supplier:100001"],
    "paramDigest": "sha256:8a1c…",
    "approvalCredential": null,
    "idempotencyKey": "session-42:req-7",
    "runId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f"
  },
  "output": {
    "executionId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
    "runId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
    "stepId": "42",
    "attempt": 0,
    "actionId": "wiki_search",
    "toolVersion": 3,
    "decision": "ALLOW",
    "reasonCode": null,
    "toolErrorCode": null,
    "validUntil": {
      "leaseUntil": "2026-12-20T10:01:00+00:00",
      "budgets": {"maxIterations": 5, "maxToolCalls": 5, "maxCostUsd": 1.0, "timeoutSeconds": 300}
    }
  }
}
```

> ⚠️ 上例 `approvalCredential = null` 仅因当前对象是**只读**工具；业务写动作的批准凭据必须非空并由 ONT-05 在调用前校验（本包不代签、不放开写路径）。

---

## 5. 给 P1-08 的版本标识 / 禁用原因 / 执行标识样例

### 5.1 版本标识（只增不改，None = 未知不回填）

| 标识 | 位置 |
|---|---|
| 工具配置版本 | `agent_tool_config.version`（写时 +1）→ `AgentTool.version` → `PreparedTool.toolVersion` / `AgentRunRead.toolVersion` / `agent_orchestration_step.tool_version` / 证据 `tool_invocation.toolVersion` |
| Agent 定义 | `agent_definition.version`；profile `revision`；run 快照 `profile_revision` |
| 语义发布钉住 | `agent_orchestration_run.semantic_release_id / semantic_release_version / semantic_manifest_hash`（P3c D27） |
| 执行标识 | `executionId`（直调/编排/chat 同名同义）、`runId`、`stepId`、`attempt`/`attemptKey` |

### 5.2 禁用/不可用原因

| 原因 | 触发 | 对外语义 |
|---|---|---|
| `tool_unbound_or_disabled` | 运行时工具配置缺失/disabled（执行前 `reload_one` 核验） | 409 Conflict |
| `AGENT_UNAVAILABLE` | Agent 非 ACTIVE / profile 禁用 / 绑定缺失或禁用 / 工具配置禁用 / 非 BUILTIN / 不在只读白名单 / schema 损坏 / `read_only=False` | 编排暂停（可恢复）；runtime 409（`tool_unbound_or_disabled` / `tool_not_readonly`） |
| `PERMISSION_DENIED` | ACL deny-by-default / FORBIDDEN / 分层失配 | 编排暂停（通用文案，不泄露策略）；runtime 403 |
| `BUDGET_EXHAUSTED` | 四类预算任一耗尽 | 编排暂停 `detail.budget` |
| `TOOL_EXECUTION_FAILED` | handler 抛错 / 超时 / 连续失败达阈值 | 编排 `TOOL_FAILED` 暂停；runtime 500 友好消息+审计 |
| `IDENTITY_UNRESTORABLE` | run.created_by 无法还原为 enabled 用户 | 编排暂停（不回落 system 作用域） |
| `PLANNER_OUTPUT_INVALID` / `NEEDS_INPUT` / `AMBIGUOUS` / `INFRASTRUCTURE_ERROR` | 规划/输入/依赖故障 | 编排暂停 |

样例（`handoff/p108-version-disable-execution-samples.json`）：

```json
{
  "versionIdentity": {
    "agentCode": "SUPPLIER_360_AGENT",
    "agentVersion": "v1.0",
    "toolName": "supplier_360",
    "toolConfigVersion": 3,
    "profileRevision": 2,
    "semanticRelease": {"releaseId": 12, "version": "2026.12.1", "manifestHash": "sha256:…"}
  },
  "disabledReasons": [
    {"code": "AGENT_UNAVAILABLE", "cause": "tool_config_disabled", "recoverable": true},
    {"code": "PERMISSION_DENIED", "cause": "acl_denied", "recoverable": false},
    {"code": "BUDGET_EXHAUSTED", "cause": "time", "recoverable": true}
  ],
  "executionIdentity": {
    "executionId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
    "runId": "7d0c9e1a-2f3b-4c5d-8e6f-0a1b2c3d4e5f",
    "stepId": "42",
    "attempt": 0
  }
}
```

---

## 6. 只读 MCP 边界（C08）

- **HTTP 入口**：`main.py` 把 `/mcp` 挂到 `McpAuthMiddleware(mcp.http_app(...))`；匿名/非 Bearer 403（`ErrorResponse`），无效 Bearer 401 `AUTH_INVALID`；身份经 `mcpCurrentUser` ContextVar 传递，工具不自造身份。
- **只读清单**（`READ_ONLY_MCP_TOOL_NAMES`，tag=`readonly`，5 个）：`wiki_status`、`wiki_search`、`wiki_read`、`wiki_graph_insights`、`wiki_graph_communities`。
- **非只读（既有 Wiki 治理，非业务写链）**：preview 3 个（不写库，仅 LLM 建议）；write 2 个（`wiki_update_dimension` / `wiki_update_community_topic`）——**HTTP 路径要求 admin 角色**（非 admin `PermissionDeniedError` → ToolError）；**身份上下文缺失一律 fail-closed 拒写**（不再回落默认 stub）；stdio CLI 在 `main()` 显式绑定本机进程身份（`MCP_USER_ID`/默认）后才可写。
- **不调用真实业务提交链**：MCP 无采购催交/发送/ERP 写回/工作流写工具；P1-06 未新增任何 MCP 写工具。

---

## 7. 迁移与兼容

- **迁移**：无（head 唯一 `0220`；无新表/列/索引/约束；`alembic upgrade head` 与旧数据兼容）。
- **兼容**：所有新增 dataclass 字段带默认值；旧 `AgentTool(...)` 构造点、`ToolResult(...)` 构造点、`AgentRuntimeService.run` 响应形状、旧编排 run 行（`tool_version=NULL`/`lease_until=NULL`）均按既有/已对齐语义处理。
- **回退**：本包无新开关；回退 = 回滚代码提交（不涉及数据/迁移/已发布语义）。既有行为等价性由基线套件 + 新增用例共同验证。
