---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/agents.py
  - backend/app/api/v1/agent_runtime.py
  - backend/app/api/v1/agent_tools.py
  - backend/app/api/v1/agent_orchestrations.py
  - backend/app/api/v1/agent_runs.py
  - backend/app/api/v1/procurement_agents.py
  - backend/app/services/agent_registry_service.py
  - backend/app/services/agent_runtime_service.py
  - backend/app/services/agent_binding_cache.py
  - backend/app/services/agent_tool_config_registry.py
  - backend/app/services/agent_tool_config_service.py
  - backend/app/services/agent_tools.py
  - backend/app/services/agent_routing_service.py
  - backend/app/services/agent_catalog.py
  - backend/app/services/agent_scheduler_service.py
  - backend/app/services/agent_state.py
  - backend/app/services/agent_orchestration_validation.py
  - backend/app/services/agent_orchestration_planner.py
  - backend/app/services/agent_orchestration_tool_executor.py
  - backend/app/services/agent_orchestration_runner.py
  - backend/app/services/agent_orchestration_run_service.py
  - backend/app/services/agent_orchestration_config_service.py
  - backend/app/services/agent_orchestration_metering.py
  - backend/app/services/agent_orchestration_cost.py
  - backend/app/services/agent_orchestration_types.py
  - backend/app/services/chat_l4.py
  - backend/app/services/chat_domain.py
  - backend/app/services/intent_service.py
  - backend/app/services/routing_metrics_service.py
  - backend/app/domain/models.py
  - backend/app/domain/agent_orchestration_models.py
  - backend/app/config.py
  - backend/app/main.py
  - backend/app/workers/agent_orchestration_worker.py
  - backend/app/workers/agent_scheduler_worker.py
  - frontend/src/App.tsx
  - frontend/src/pages/AgentRegistryPage.tsx
  - frontend/src/pages/AgentRuntimePage.tsx
  - frontend/src/pages/AgentTaskPage.tsx
  - frontend/src/pages/AgentOrchestrationPage.tsx
tags: [业务域, Agent 管理域]
---

# Agent 管理域（注册表 / 授权 / 工具三层注册 / 三条执行路径 / 编排与调度）

> Agent 管理域解决的是「**谁能调什么工具、能调多少、调完留下什么痕迹**」这一组治理问题：
> 它把 Agent 从一段代码变成**一行可注册元数据 + 一套 deny-by-default 授权 + 一个可回放的运行轨迹**，
> 边界止于「Agent 平台自身」——L4 循环的内部算法见 [[agent-loop]]，运行时数据模型与逐路径细节见 [[agent-runtime]]，
> 工具双结构与新增工具的 checklist 见 [[agent-tool-maintenance]]，模型选择与成本口径见 [[model-embedding-governance]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/agents`（`AgentRegistryPage`） | `GET/POST/PUT/DELETE /api/v1/agents`、`GET /api/v1/agents/options` | `agent_definition`、`agent_access_policy` | Agent 注册表 + 访问策略 CRUD |
| `/agents`（同页，无独立路由） | `GET/POST/PUT/DELETE /api/v1/agents/{code}/policies[/{id}]` | `agent_access_policy` | 分层 ACL（deny-by-default） |
| `/agents/run`（`AgentRuntimePage`） | `POST /api/v1/agents/{agent_code}/run` | 只写 `audit_log`（**不写** `session_token_usage`） | 路径 A：单工具直跑 |
| `/agent-orchestrations`（`AgentOrchestrationPage`） | `GET/POST /api/v1/agent-orchestrations`、`GET /tool-options`、`GET/PUT /{agentCode}`、`POST /{agentCode}/toggle` | `agent_orchestration_profile`、`agent_orchestration_binding` | 路径 C：编排配置（多工具绑定） |
| `/agent-tasks`（`AgentTaskPage`） | `POST/GET /api/v1/agent-runs`、`GET /{runId}`、`GET /{runId}/steps`、`POST /{runId}/resume`、`POST /{runId}/cancel` | `agent_orchestration_run` / `_step` / `_usage` | 路径 C：运行与回放。**注意：内容是编排 run，不是定时任务** |
| 无前端消费者 | `GET /api/v1/agents/{code}/schedules` 等 5 个 | `agent_schedule`、`agent_run_log` | 定时调度（后端已实现，前端零 UI） |
| 无前端消费者 | `GET/POST/PUT/DELETE /api/v1/agent-tools[/{name}]`、`POST /{name}/toggle` | `agent_tool_config` | 工具元数据 CRUD（另有 `AdminToolsPage` `/admin/tools`） |
| 无前端消费者 | `GET /api/v1/procurement/agents/catalog` | `agent_definition` + `agent_tool_config` | 采购场景目录（只暴露能力面，不暴露 `handlerRef`） |

## 业务逻辑

### 1. 三条执行路径：彼此独立，互不调用

三条路径各有**独立入口、独立状态存储、独立生命周期**，且**不共用开关**。

| 维度 | 路径 A 直跑 | 路径 B L4 循环 | 路径 C 编排 |
|---|---|---|---|
| 开关 | **无开关**（`backend/app/api/v1/agent_runtime.py:58` 只挂 rate limit） | `ENABLE_L4_AGENT_LOOP`（`system_config` 表，`backend/app/services/chat_l4.py:52`） | `ENABLE_AGENT_ORCHESTRATION`（env，`backend/app/config.py:304`，**默认 false**） |
| 触发 | 显式 REST 调用 / chat 的 `AGENT_RUN` 意图 | chat 探索性关键词命中 | `POST /api/v1/agent-runs`，**不从 chat 触发** |
| 进程 | API 进程 | API 进程 | **独立 Worker 进程**（`backend/app/workers/agent_orchestration_worker.py`） |
| 可用工具数 | 1（`agent_definition.tool_name`） | 5 个 NL2SQL 工具（`TOOL_SCHEMAS`） | N（`agent_orchestration_binding`） |
| 落库 | 审计行 | `session_token_usage` | `agent_orchestration_run/step/usage` |
| 状态机 | 无 | 4 种终止原因 | 6 状态 + 9 暂停码 |

`ENABLE_AGENT_ORCHESTRATION` 的三个联动点必须同时成立：

1. **路由注册**：`backend/app/main.py:809` `if settings.enableAgentOrchestration:` 才 `include_router` `agent_orchestrations`（`:812`）、`agent_runs`（`:822`）、`procurement_copilot`（`:833`）⇒ 关闭时整组路由**不存在**（404）。
2. **Worker 轮询**：`backend/app/workers/agent_orchestration_worker.py:133` flag 关闭时直接返回，不轮询。
3. **工具删除检查**：`backend/app/services/agent_tool_config_service.py:70` `_orchestrationEnabled()` ⇒ flag 关闭时**完全不查**编排表（避免未迁移的库 500）。

配套上限（`backend/app/config.py:305-313`）：`AGENT_ORCHESTRATION_POLL_SECONDS=2.0`、`LEASE_SECONDS=60`、`MAX_ITERATIONS=20`、`MAX_TOOL_CALLS=30`、`MAX_COST_USD=5.0`、`MAX_TIMEOUT_SECONDS=900`、`MAX_OBSERVATION_CHARS=50000`、`MAX_PLANNER_CORRECTIONS=2`、`MAX_TOOL_FAILURES=2`。

⚠️ **实现 ≠ 直觉**：前端路由是**无条件下线注册**的（`frontend/src/App.tsx:159-160` 恒挂 `/agent-orchestrations` 与 `/agent-tasks`）⇒ flag 关闭时**页面能打开、接口全 404**，不是「菜单消失」。

### 2. 注册表与 `runnable` 派生字段

`AgentDefinition`（`backend/app/domain/models.py:2451`）是「一行注册元数据」：`agent_code`（唯一）、`status`（`active/draft/deprecated`，CHECK `ck_agent_status`）、`data_domains`/`data_layers`（JSONB 词表）、`tool_name`（**FK-by-name**，无 DB 外键）、`owner`、`version`；`policies` relationship 级联删除（`:2496`）。

`runnable` 是**派生字段**，不是列。两个地方算的 `runnable` **口径不同**：

- 注册表：`status == ACTIVE` **且** 绑定缓存里有 `tool_name`（`backend/app/services/agent_registry_service.py:56-70`；缓存未 warmUp 视为不可运行）。
- 采购场景目录：**只看工具 config 的 `enabled`**（`backend/app/services/agent_catalog.py:44-46`）—— **完全不查 `agent.status`**。

⇒ ⚠️ 一个 `status=deprecated` 但工具仍 enabled 的 Agent，在 `/procurement/agents/catalog` 里会显示 `runnable=true`，而实际调用会被 409 拒掉（`backend/app/services/agent_runtime_service.py:191-197`）。目录 docstring 声称含 `status=active` 判定，与实现不符。

### 3. 工具的三层注册

代码里没有「三层注册」这个词；按实现事实是三层，且**每一层的改动代价不同**：

| 层 | 载体 | 内容 | 生效时机 |
|---|---|---|---|
| **L1 执行体（代码侧）** | `backend/app/services/agent_tools.py`：`BUILTIN_HANDLERS`、`NL2SQL_HANDLERS`、`ARG_EXTRACTORS`、`_VALID_HANDLER_REFS` | handler 函数 + 白名单 + 参数提取器 | 进程导入即生效（**要发版**） |
| **L2 元数据（DB 侧 SSOT）** | `agent_tool_config` 表（`backend/app/domain/models.py:2686`），经 `AgentToolConfigRegistry` 装配成 `AgentTool` | description / `data_object` / `data_layers` / `input_schema` / `enabled` / `version` | lifespan `warmUp` 批量装配（`backend/app/main.py:392`、Worker `:94`），**免发版** |
| **L3 绑定** | 旧：`agent_definition.tool_name` 单列；新：`agent_orchestration_binding` 表 | Agent → 工具名 | 写入即生效 |

装配器 `AgentToolAssembly.assemble`（`backend/app/services/agent_tools.py:316`）逐级校验 `handler_kind → handler_ref → arg_extractor_kind`，任一不符直接 `ValueError`；工具的 `data_object`/`data_layers` 必须全大写，否则注册即报错（`agent_tools.py:110-127`）。

**两套绑定互不同步**：`agent_definition.tool_name`（路径 A）与 `agent_orchestration_binding`（路径 C）是两张表两套数据。给 Agent 配了编排 profile **不会**让它在路径 A 可运行，反之亦然。

### 4. 绑定缓存：无 TTL、无跨实例同步

`backend/app/services/agent_binding_cache.py` 只有 `dict[str, str|None]` + `_loaded` 标志：

- `warmUp` 只加载 `tool_name IS NOT NULL` **且 `status == ACTIVE`** 的行（`:21-28`）。
- 失效只有**写时失效**：`refreshOne`（create/update 用，`:43`）与 `invalidate`（软删/硬删用，`:37`）。**无 TTL、无定时刷新、无跨实例同步**——模块 docstring `:1-4` 自述「单实例部署；未来多实例切换 Redis」。
- ⚠️ `refreshOne` **不过滤 status**：用 `PUT /agents/{code}` 把 status 改成 deprecated，走的是 `refreshOne`（`agent_registry_service.py:246`）⇒ 已废弃 Agent 的绑定会被**写回缓存**。运行时另有 status 门禁兜底，但缓存已脏。
- ⚠️ 多实例部署下，A 实例改了绑定，B 实例缓存不同步 ⇒ B 仍跑旧工具。

`agent_tool_config_registry`（`backend/app/services/agent_tool_config_registry.py`）结构类似但多一个 `asyncio.Lock` 防并发 `reload_one` 竞态（`:74-86`），且 `reload_one` 在 DB 行不存在或 `enabled=False` 时会**把工具从缓存移除**。

⚠️ **禁用工具后路径 A 仍能执行**：`agent_tool_config_service` 的 `toggleEnabled`/`updateTool`/`deleteTool` **从不调用** `registry.invalidate()`（全仓 grep `agent_tool_config_registry.invalidate` 零命中）⇒ `AgentRuntimeService._resolveTool` 命中缓存时直接返回旧 `AgentTool`、**不检查 `enabled`**（`backend/app/services/agent_runtime_service.py:240-255`）。⇒ 通过 `/agent-tools/{name}/toggle` 禁用工具后，**直跑路径仍可调用该工具**，直到进程重启或缓存 miss。路径 C 不受影响（每次直查 DB，`backend/app/services/agent_orchestration_tool_executor.py:164`）。

### 5. 路径 A 直跑链路与授权拦截

`AgentRuntimeService._runInContext`（`backend/app/services/agent_runtime_service.py:163`）：

```
① getAgent                    → 404
② bindingCache.getToolName    → None ⇒ 409 agent_not_runnable_no_tool
③ status ≠ ACTIVE             → 409 agent_not_runnable
④ _resolveTool                → registry miss 时 reload_one；仍 miss ⇒ 409 tool_unbound_or_disabled
⑤ _enforcePolicies            → 403
⑥ 供应商名→编码预解析 → arg_extractor（None ⇒ 422）
⑦ tool.handler → AgentRunRead
```

⚠️ **步骤 ② 与 ③ 的顺序**：代码先查绑定再查 status（`:181-197`），与既有条目 [[agent-runtime]] 里写的「② status → ③ bindingCache」**相反** ⇒ 「没绑工具」的 409 优先级高于「非 ACTIVE」的 409。

策略拦截 `_enforcePolicies`（`:261-309`）是核心安全边界：deny-by-default；工具声明的**每一个** `data_layer` 都需 READ/MASKED_READ；`FORBIDDEN`/`FORBIDDEN_WRITE` **优先于任何 READ**（含通配）；比较前 `_normalizeDataLayer` 归一化大写（防历史小写行 fail-open）；工具不声明层时回退到 `data_object` 粒度。

### 6. 路径 B：L4 循环（细节见 [[agent-loop]]）

纯 Python async while（`backend/app/services/agent_runtime_service.py:908`），默认 `max_iterations=10`（2026-10-31 由 5 改 10）、`cost_budget_usd=0.5`。⚠️ `cost_per_1k_input/output` 默认 **0.0** ⇒ **不传单价则成本恒为 0**。四种终止原因 `answered`/`max_iterations`/`cost_cap`/`error`；中途异常收敛为「带累计 token 的正常返回」，不逃逸（否则已花的钱不进台账）。

轨迹卡只在 `answered`/`max_iterations` 两种终止下产生（`_TRACEABLE_TERMINATIONS`，`:98`）；`error`/`cost_cap` 降级到 L2/L3，没有可挂载的消息。

L4 由 chat 触发还需同时满足：命中探索性关键词（`chat_l4.py:39`）**且** 不属于显式分步问题（`chat_l4.py:71` 让路 `StepQueryPlanner.is_explicit_multi_step`）。

### 7. 语义路由：纯关键词评分，与注册表无关联

`backend/app/services/agent_routing_service.py`：**无 LLM、无状态**。置信度 = `min(1.0, 命中关键词数 × 0.4)`（`:29`）；阈值 `HIGH_CONFIDENCE=0.7` / `MEDIUM_CONFIDENCE=0.4`（`:24-26`）⇒ **单关键词命中永远只出建议卡片，不自动执行**；≥2 命中（0.8）才自动派发。

接线在 `backend/app/services/intent_service.py`：语义路由只在**确定性意图全部未命中后**生效（`_routeSupplierAgent`，`:381`），且有两道门禁——必须字面出现「供应商/supplier」+ 5~9 位编码（`:389`）、命中聚合量词则不路由（`:391`）。

⚠️ 三处易误读：

1. **词表只硬编码 3 个 `agent_code`**（`SUPPLIER_360_AGENT`/`SUPPLIER_RISK_AGENT`/`GRAPH_REASONING_AGENT`）⇒ 新注册的 Agent **永远不会**被语义路由命中；路由层与注册表**无任何关联**。
2. `_AGENT_KEYWORDS` 与 `_AGENT_REASONS` 是**两张独立字典**，`route()` 用 `top.agent_code` 直接索引后者（`:109`）⇒ 两表不同步会 `KeyError`。
3. 语义路由的门禁比确定性拦截**更窄**（要求编码紧跟「供应商」），「分析下供应商这块的风险 100001」类句式确定性拦截能命中、语义路由命中不了。

### 8. 路径 C：编排（多工具，可暂停可恢复）

**状态机**（`backend/app/domain/agent_orchestration_types.py:25`）：`QUEUED → RUNNING → {PAUSED, SUCCEEDED, FAILED, CANCELLED}`，DB CHECK `ck_agent_orchestration_run_status`（`backend/app/domain/agent_orchestration_models.py:148`）。

**9 个暂停码**：`NEEDS_INPUT` / `AMBIGUOUS` / `PERMISSION_DENIED` / `BUDGET_EXHAUSTED` / `TOOL_FAILED` / `PLANNER_OUTPUT_INVALID` / `AGENT_UNAVAILABLE` / `INFRASTRUCTURE_ERROR` / `IDENTITY_UNRESTORABLE`。

⚠️ **`pause_code` 的 DB CHECK 必须与迁移 0204 逐字一致**（`agent_orchestration_models.py:152-160` 自述）：0202 引入 `IDENTITY_UNRESTORABLE` 时漏了约束 ⇒ runner 写暂停态触发 `CheckViolation` ⇒ run 卡在 `RUNNING` ⇒ 租约过期重试 ⇒ **无限崩溃循环**。新增暂停码必须同步改迁移。

**只读白名单**（`backend/app/services/agent_orchestration_validation.py:36-64`）：`READ_ONLY_HANDLER_REFS` **19 个** handler；`nl2sql_default`/`execute_sql` **故意排除**。⚠️ 同文件 docstring 仍写「Only seven read-only BUILTIN handlers」⇒ **文档漂移**。不放行 ⇒ profile 绑不上工具 ⇒ 创建 run 时 409。

判定唯一事实源 `assertOrchestrationToolValid`（`:118`）= enabled + BUILTIN + 命中白名单 + `input_schema` 是严格 object schema（根 `type="object"`、`properties` 为 dict、禁 `patternProperties`、`additionalProperties` 必须 false 或缺省）。编排配置绑定与运行快照**共用**这一判定，不允许两条路径各自实现。

**Planner 契约**（`backend/app/services/agent_orchestration_planner.py`）：三种动作 `CALL_TOOL`/`ASK_USER`/`FINISH`，严格键集（`:103`），严格单 JSON 对象解析（**刻意偏离 `stripJsonFence`**，避免 FINISH 答案里的代码块被截断，docstring `:23-31`），拒重复键、拒非有限数，深度/长度预检（`_MAX_JSON_DEPTH=32`、`_MAX_PLANNER_CONTENT_CHARS=200_000`）。写进 system prompt 的工具目录**只暴露** `toolName`/`description`/`inputSchema`/`sortOrder`——`handler_ref` 永不到模型。

**run 创建时冻结**：Agent ACTIVE → profile enabled → model active → 至少一个当前有效工具绑定 → 预算在系统硬上限内 → 冻结语义发布（`backend/app/services/agent_orchestration_run_service.py:151-188`）。`tool_bindings_snapshot` 只存工具元数据，**不带 handler_ref**。

⚠️ **`resumeRun` 不刷新快照**（`_assertResumableConfig` 只复查不覆盖）⇒ 工具集**永久冻结**为创建时的集合，后来新绑的工具不会进入本次 run。

### 9. 编排计量与成本口径

三本账：**`agent_orchestration_usage`（唯一事实源）** + run/step 汇总列。

- 本地按单价算出的成本**永远是 `ESTIMATED`**；`MEASURED` 保留给 provider 上报成本；provider 未报 usage（缺 `usage` 块 / ollama 截断流 0/0 token）⇒ 记 `UNKNOWN` + `cost_complete=false`，**绝不记成「免费」**（`backend/app/services/agent_orchestration_cost.py:12-24`）。
- `isUnknownUsage` = 0/0 ⇒ **未知，不是免费**（`:72-80`）。
- 聚合真值表 `summarizeCostSources`（`:39-69`）：MEASURED+ESTIMATED ⇒ `MIXED`（run 级有 MIXED，**usage 级没有**）。
- `ToolResult.tokens_used`/`cost` 被**刻意忽略**（`backend/app/services/agent_orchestration_metering.py:28-30`）⇒ 避免双记。
- 事务纪律：**先锁 run 行（`SELECT ... FOR UPDATE`）→ 写 usage 行 → 折算 run/step 计数 → 提交**（`metering.py:32-41`）⇒ 并发记账器不会用局部聚合覆盖 `cost_source`。

### 10. 定时调度（Agent 任务）

`backend/app/services/agent_scheduler_service.py`：

- cron 用 `croniter` 校验（`:152`），5 位或 6 位（含秒）；`computeNextRun` 严格大于 `from_time`、UTC aware。
- **执行身份默认 = 创建者**；显式传 `user_id` 时必须能还原成启用用户，否则**创建即失败**（`:187-195`）。
- `agent_schedule.user_id` 为 NULL（用户被删 ⇒ `ON DELETE SET NULL`）⇒ **调度器跳过本次执行并写 error 日志**，**不放行**（不放行的理由：system 作用域会跳过 L0+L1 全部守卫，`backend/app/domain/models.py:2617-2621`）。
- claim 用**条件 UPDATE 前移 `next_run_at`**（`:368-379`），`rowcount != 1` ⇒ 并发抢占失败。
- 执行失败**不抛异常**，写 `status="error"` 日志且 `next_run_at` 已前移 ⇒ 避免 crash-loop。
- 停→启时若 `next_run_at` 已过期会**重算**，避免立即补跑（`:255-258`）。

⚠️ **前端无任何定时调度 UI**（`frontend/src` grep `schedules` 零命中）⇒ `/agents/{code}/schedules` 的 5 个端点**目前没有前端消费者**。

⚠️ **命名陷阱**：`agent_run_log` **表**（调度执行记录，含 `tokens_used`/`cost`）与审计日志里的 `entity_type="agent_run_log"`（`backend/app/api/v1/agent_runtime.py:95`）**不是同一回事**——REST 直跑路径只写审计日志，**不写** `agent_run_log` 表。

## 架构与数据流

### 注册 → 授权 → 执行的组件链路

```
[管理面]
  AgentRegistryPage ──► /api/v1/agents ──► AgentRegistryService
                                                 ├─ AclService.assertCanModify (写 ACL)
                                                 ├─ AuditService.record (before/after)
                                                 └─ agent_binding_cache.refreshOne / invalidate
                                                            │
                                                            ▼
  AdminToolsPage ──► /api/v1/agent-tools ──► AgentToolConfigService ──► agent_tool_config 表
                                                            │              （⚠️ 不 invalidate registry）
                                                            ▼
                                            AgentToolConfigRegistry（warmUp 批量装配 + reload_one）
                                                            │
[运行面]                                                    │
  路径A: POST /agents/{code}/run ──► AgentRuntimeService.run
                                        ①getAgent ②bindingCache ③status ④_resolveTool
                                        ⑤_enforcePolicies ⑥arg_extractor ⑦handler
  路径B: chat ──► intent_service ──► chat_l4 ──► run_agent_loop ──► dispatch_tool_call
                                        └─► session_token_usage (purpose=l4_agent_loop)
  路径C: POST /agent-runs ──► AgentOrchestrationRunService（创建即冻结快照，status=QUEUED）
                                        │
                                        ▼ Worker（独立进程，租约 claim）
                        AgentOrchestrationRunner ──► Planner ──► ToolExecutor(prepare/invoke)
                                             │                              └─► 只读白名单 + ACL
                                             └─► AgentOrchestrationMetering ──► agent_orchestration_usage
```

### 编排 Worker 与租约

- Worker 独立进程，**不得被 backend `depends_on` 拉起**（`docker/docker-compose.yml` 用 `profiles: [agent-orchestration]` opt-in）。
- claim 用 `FOR UPDATE SKIP LOCKED`（`backend/app/services/agent_orchestration_store.py:111`）。
- 租约过期会把 `RUNNING` **打回 `QUEUED`**（`store.py:230-271`）⇒ 崩溃的 run 会被重跑。工具调用已被限制为只读（白名单），但 **LLM 花费会重复**（usage 行会重复记）。
- 单轮流程：安全点（守卫+续租）→ 恢复分派（重规划 / 参数重放 / 直接重建动作 / 收敛）→ 规划轮 → prepare → 提交 PLAN → 执行 TOOL。

### 定时调度链路

```
agent_schedule 表 ──► agent_scheduler_worker（独立进程）
   claim: 条件 UPDATE 前移 next_run_at（rowcount!=1 ⇒ 抢占失败）
      └─► 还原 user_id 身份 → RequestScope(scope_kind="user", ...)
             └─► assertAuthorityAvailable() ──► AgentRuntimeService.run
                    └─► 写 agent_run_log（status/error/tokens_used/cost/actor=scheduler:{id}）
```

## 接口契约

| 端点 | 方法 | 鉴权 | 幂等 / 错误码 |
|---|---|---|---|
| `/api/v1/agents` | GET | `getCurrentUser` | 支持 `status`/`dataDomain`/`dataLayer`/`limit`(≤1000)/`offset` |
| `/api/v1/agents` | POST | `getCurrentUser`（**service 层不查 ACL**：新建无既有 entity） | `agent_code` 重复 ⇒ **409**（flush 与 commit 必须同在 try 内，否则裸 500，`agent_registry_service.py:180-198`） |
| `/api/v1/agents/{code}` | PUT | service 层 `assertCanModify`（owner + admin） | 部分更新（`exclude_unset`） |
| `/api/v1/agents/{code}` | DELETE | 同上 | 默认**软删除**（status→deprecated）；`?hard_delete=true` 才硬删 |
| `/api/v1/agents/{code}/policies` | POST/PUT/DELETE | 同上 | 唯一键 `(agent_id, data_object, data_layer)` |
| `/api/v1/agents/options` | GET | `getCurrentUser` | ⚠️ 未 warmUp 时 **500**（`agents.py:130` 直接调 `registry.all()`，无 try/except；同文件的 domains/layers 有兜底） |
| `/api/v1/agents/{code}/run` | POST | `getCurrentUser` + rate limit | 404 / 409(两码) / 403 / 422 |
| `/api/v1/agent-tools[/{name}]` | CRUD + `/toggle` | `getCurrentUser` | `name` 唯一 |
| `/api/v1/agent-orchestrations` | POST/GET | `getCurrentUser` + service 层 ACL | **profile 创建恒为 `enabled=False`**，启用须显式 toggle（`agent_orchestration_config_service.py:168`） |
| `/api/v1/agent-orchestrations/{agentCode}` | GET/PUT | 同上 | PUT 带**乐观锁 `revision`** |
| `/api/v1/agent-orchestrations/tool-options` | GET | `getCurrentUser` | 只读白名单内的工具，**不含 handlerRef** |
| `/api/v1/agent-runs` | POST | `getCurrentUser` + rate limit | **202**（异步排队，返回 `QUEUED`） |
| `/api/v1/agent-runs` | GET | `getCurrentUser` | **只返回自己的 run** |
| `/api/v1/agent-runs/{runId}` | GET | 同上 | 非创建者且非 admin ⇒ **404**（统一文案 `agent run not found`，不暴露存在性） |
| `/api/v1/agent-runs/{runId}/steps` | GET | 同上 | `afterStepNo` 闭区间下界 |
| `/api/v1/agent-runs/{runId}/resume` | POST | 同上 + rate limit | **202**；只有 `PAUSED` 可恢复 |
| `/api/v1/agent-runs/{runId}/cancel` | POST | 同上 + rate limit | 已结束（终态）不可取消 |

路由顺序坑（均为代码注释显式声明）：`/agents/options` 必须先于 `/{agent_code}`（`agents.py:112`）；`/agent-orchestrations/tool-options` 必须先于 `/{agentCode}`（`agent_orchestrations.py:14`）；`/embedding-providers/active` 同理（见 [[model-embedding-governance]]）。

全局依赖（`backend/app/main.py:802-828`）：每个 router 都挂 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`。

## 规则与约束

### 硬约束

1. **deny-by-default**：Agent 默认无任何数据访问权；`AgentAccessPolicy` 是唯一授权来源，删 Agent 级联清理策略（`backend/app/domain/models.py:2540`）。
2. **FORBIDDEN 优先于 READ**：含通配场景；比较前强制大写归一化（防历史小写行 fail-open，`agent_runtime_service.py:296`）。
3. **编排只读**：只允许 `READ_ONLY_HANDLER_REFS` 中的 BUILTIN handler；`nl2sql_default`/`execute_sql` 明确排除。
4. **编排运行不写工具**：工具调用的副作用被白名单限制为只读；但 LLM 花费在租约过期重跑时会**重复**。
5. **身份不可还原 ⇒ 拒绝执行**：定时调度 `user_id` 为 NULL、编排 `IDENTITY_UNRESTORABLE` 都走「暂停/跳过」而非 system 作用域放行。
6. **工具元数据的 `data_object`/`data_layers` 必须全大写**，否则注册即报错。
7. **`agent_tool_config.name` 不可改**：与 `agent_definition.tool_name` 形成 FK-by-name 引用，改名 = 新建工具行 + 迁移绑定（改名断链）。

### 开关清单

| 开关 | 位置 | 默认 | 关闭时表现 |
|---|---|---|---|
| `ENABLE_AGENT_ORCHESTRATION` | env（`config.py:304`） | `false` | 路由整组不注册（404）；Worker 不轮询；工具删除检查不查编排表 |
| `ENABLE_L4_AGENT_LOOP` | `system_config` 表（`chat_l4.py:52`） | 见部署配置 | chat 不进 L4 路径 |
| 编排系统硬上限 | `config.py:305-313` | 见上 | profile 默认值与 run 预算共用同一份上限（`assertWithinSystemCeilings`） |

### 已知缺口（写在这里以免被当成已实现）

| # | 缺口 | 证据 |
|---|---|---|
| 1 | **禁用工具后路径 A 仍可调用**（registry 缓存无 invalidate） | `agent_tool_config_service.py:290-313` vs `agent_runtime_service.py:240-255` |
| 2 | **绑定缓存无 TTL / 无跨实例同步**（多实例部署下改绑定只有本进程生效） | `agent_binding_cache.py:1-4` |
| 3 | **`AgentToolRegistry`（内存注册表）是死代码**：有 `register()/validate()/all()` 但生产从不实例化，真正的注册表是 DB-backed 的 | `agent_tools.py:98-150` |
| 4 | **语义路由与注册表无关联**：只硬编码 3 个 agent_code | `agent_routing_service.py:40-77` |
| 5 | **采购目录 `runnable` 口径与注册表不一致**（不查 agent.status） | `agent_catalog.py:44-46` |
| 6 | **编排暂停写入失败被吞**（`except Exception: logger.exception`）⇒ run 留在 RUNNING ⇒ 租约过期重跑 ⇒ 工具重复执行 + 重复计量 | `agent_orchestration_runner.py:861` |
| 7 | **工具失败计数用「轮入口」的尾部连续失败数** ⇒ 本轮刚产生的失败不计入本轮判定 ⇒ 可能多失败一次才暂停 | `agent_orchestration_runner.py:283`、`:653`、`:686` |
| 8 | **`_trailingFailedToolSteps` 只看尾部连续 FAILED**，中间隔着 PLAN 行的失败不计数 | `agent_orchestration_runner.py:905-917` |
| 9 | **runner 异常分类决定是否写终态**：`INFRASTRUCTURE_EXCEPTIONS` 外的异常（如 store 的 `RuntimeError`）直接判 FAILED 终态 | `agent_orchestration_runner.py:864-887`、`runner_support.py:34-41` |
| 10 | **快照 vs 当前状态双读**：断言过的行与执行的行可能不是同一行（跨会话并发修改竞态） | `agent_orchestration_tool_executor.py:250-257` |
| 11 | **编排工具上下文不传 `datasource`/`user`** ⇒ 走业务库的采购类工具会回退到默认活跃源 | `agent_orchestration_runner.py:677-679`、`agent_tool_types.py:44-47` |
| 12 | **定时调度后端已实现但前端零 UI** | `frontend/src` grep `schedules` 零命中 |
| 13 | **编排工具快照/装配两次读 DB**，存在跨会话竞态 | `agent_orchestration_tool_executor.py:164`、`:238` |

### 与既有条目不一致的地方（以本文为准，**不修改**既有条目）

- `Harness/wiki/agent-runtime.md` 引用的行号（`models.py:1552`、`agent_runtime_service.py:98`/`:182`）与当前代码不符；现已核实为 `models.py:2451`、`agent_runtime_service.py:101`/`:261`/`:852`。
- `Harness/wiki/agent-loop.md` 描述的 `AgentLoopResult` 字段（`sql`/`success`/`cost_so_far_usd`/`tool_call_history`/`cost_cap_hit`）与现实现（`final_sql`/`answer_text`/`iterations_used`/`tool_calls_made`/`total_cost_usd`/`terminated_reason`/`prompt_tokens`/`completion_tokens`/`agent_trace`）不一致；且 `max_iterations` 已由 5 改为 10。
- `Harness/wiki/agent-tool-maintenance.md` 的白名单快照已过时（现 `BUILTIN_HANDLERS` 13 个 + wiki 4 个，`ARG_EXTRACTORS` 15+）。

## 相关条目

- [[agent-runtime]] — Agent 运行时总览（数据模型 / 管理面 / 三条执行路径 / chat 接入），本文是它的「治理面 + 缺口清单」补充
- [[agent-loop]] — L4 Agent Loop 本体（纯 Python async while，非 LangGraph），路径 B 的算法细节
- [[agent-tool-maintenance]] — 工具「代码执行体 + DB 元数据」双结构与新增工具 checklist，工具三层注册的维护视角
- [[model-embedding-governance]] — 兄弟条目：模型与嵌入治理（配置 CRUD / 能力契约 / 授权交集 / Token 计量），编排与 L4 的模型选择都走它
- [[identity-rbac]] — 角色与权限基础面（`requireAdmin` / `AclService.assertCanModify` 的来源）
- [[audit-log-system]] — `agent_definition` / `agent_run_log` 审计写入面
- [[chat-service-capabilities]] — chat 侧意图管线与 `AGENT_RUN` 触发上下文
- [变更 SSOT：feat-agent-registry](../changes/feat-agent-registry/summary.md) — Phase 6.1 注册表与 ACL 起步
- [变更 SSOT：feat-agent-tool-binding](../changes/feat-agent-tool-binding/summary.md) — 硬编码 `AGENT_TOOLS` → PostgreSQL 绑定
- [变更 SSOT：feat-agent-tool-config-db](../changes/feat-agent-tool-config-db/summary.md) — 工具元数据上 DB（免发版）
- [变更 SSOT：feat-agent-orchestration](../changes/feat-agent-orchestration/summary.md) — 路径 C 的设计（三方案对比、只读白名单、Worker 隔离）
- [变更 SSOT：2026-12-16-v13-d04-p1-07](../changes/2026-12-16-v13-d04-p1-07/summary.md) — 路由许可交集下沉 + 执行号用量对账
