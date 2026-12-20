# P1-06 · V1.4 基线（baseline）与 T01 现状核查

- **日期**：2026-12-20
- **包号**：P1-06 · Agent Runtime（WBS P1-06.01–05 / C01–C10）
- **分支 / worktree**：`feat/v14-p1-06` @ `.worktrees/v14-p106`
- **基线提交**：`e8a8298301be29fd4fbf1c3295aef86f519e5372`（`origin/main`，2026-12-20 第四次重算 CI 基线；开工时工作树 clean）
- **迁移唯一 head**：`0220`（`0220_claim_evidence_execution_conclusion.py`，`alembic heads` 输出 `0220 (head)`）
- **环境**：隔离 PG `qa_metadata_test_v14p106@localhost:5434`；Neo4j `bolt://localhost:7688`（未用）；Milvus `qa_v14p106`（测试以死端口 `http://127.0.0.1:19531` 规避真实连接）；未连业务源、未部署、未 push
- **起始状态**：本包代码改动前，任务书 §5 指定套件全量可收集；本包新增 / 修改用例前的既有证据见各包归档（D08 `ff8ec459`、C03、A02、D04）

## 1. 现状盘点（文件 / 符号 / 调用者 / 测试 / 复用结论）

| # | 文件 | 关键符号与行号（基线） | 生产调用者 | 既有测试节点（示例） | 结论 |
|---|---|---|---|---|---|
| 1 | `backend/app/services/agent_tool_types.py` | `AgentToolContext`(:30)、`ToolResult`(:48)、`AgentTool`(:65)、`AgentHandler`(:60) | `agent_tools.py` re-export；`agent_runtime_service.py:309`；`agent_orchestration_runner.py:677`；`agent_orchestration_tool_executor.py:52`；`agent_tools_procurement/wiki.py`、`delivery_tracking_query.py`、`pending_delivery_query.py`、`api/v1/procurement_analytics.py:118` | `test_agent_runtime_service.py`、`test_agent_orchestration_validation.py`、`test_agent_orchestration_tool_executor.py`、`test_agent_tool_layer_contract.py` | **需扩展**：既有类型为唯一权威；补统一协议字段（`read_only`/`timeout_seconds`/`max_cost_usd`/`error_code` + `ToolDefinition` 派生视图 + 执行上下文 `execution_id/run_id/step_id/attempt/organization`），全部带默认值兼容旧 Run |
| 2 | `backend/app/services/agent_orchestration_tool_executor.py` | `AgentOrchestrationToolExecutor`(:62)、`prepare`(:76)、`invoke`(:108)、`_assertSnapshotBinding`(:182)、`_assertReadOnlyBuiltin`(:199)、`_validateArgs`(:206)、`_resolveTool`(:242)、`_enforceAcl`(:269) | `agent_orchestration_runner.py:130`（默认执行器）；`test_agent_orchestration_worker_startup.py::test_prepare_reaches_tool_resolution_with_warmed_registry` | `test_agent_orchestration_tool_executor.py`（prepare/invoke 全程） | **需最小修改**：① 权限/只读标记判定提前到参数校验之前（C03）；② `invoke` 走统一超时守卫（C04）；③ 拒绝 `read_only=False` 的装配工具 |
| 3 | `backend/app/services/agent_runtime_service.py` | `AgentRuntimeService`(:187)、`run`(:213)、`_runInContext`(:258)、`_resolveTool`(:356)、`enforcePolicies`(:374)、`AgentLoopResult`(:426)、`_dispatchSingleTool`(:852)、`run_agent_loop`(:960)、类挂载 `AgentRuntimeService.run_agent_loop = run_agent_loop`(:1295基线; 改动后同文件末尾) | `api/v1/agent_runtime.py:47`；`agent_orchestration_runner.py:133`；`agent_orchestration_run_service.py:143`；`agent_scheduler_service.py:144`；`chat_service.py:545`；`chat_l4.py:91`；`workers/agent_scheduler_worker.py` | `test_agent_runtime_service.py`、`test_agent_runtime_api.py`、`test_v13_a02_execution_context.py`、`test_agent_loop_final_sql.py`、`test_agent_loop_security.py`、`test_v14_d10_agent_runtime_guard_order.py` | **需扩展**：工具上下文填充 A02 执行号 / step / attempt / 组织；统一走超时守卫；拒绝非只读工具；保留既有 D08 执行前 `reload_one` 与 D10 守卫顺序（绑定→状态）不变 |
| 4 | `backend/app/services/agent_orchestration_runner.py` | `AgentOrchestrationRunner`(:105)、`runClaimed`(:139)、`_drive`(:273)、`_safetyPoint`(:291)、`_resumePersisted`(:311)、`_executeTool`(:637) | `workers/agent_orchestration_worker.py:230` | `test_agent_orchestration_runner*.py`、`test_agent_orchestration_runner_recovery*.py`（unit+integration） | **复用 + 补上下文**：已有检查点/租约/取消/预算状态机；`_executeTool` 的 `AgentToolContext` 补 `execution_id`(=run_id)/`run_id`/`step_id`/`attempt` |
| 5 | `backend/app/services/agent_orchestration_store.py` | `claimNext`(:76)、`renewLease`(:144)、`assertExecutionAllowed`(:166)、`_assertBudgets`(:213)、`_recoverOneExpired`(:232)、`getOrCreatePlanStep`(:273)、`getOrCreateToolStep`(:323)、`completePlanStep`、`completeToolStep`、`pauseRun`、`succeedRun`、`cancelRun`、`failRun` | Runner / Worker / RunService（`getRun` 等）；`agent_orchestration_worker.py:176` | `test_agent_orchestration_worker_claim.py`（真实 PG 并发 claim / 租约 / 守卫 / 预算）、`test_agent_orchestration_runner_recovery*.py`、`test_p103_t04_ontology_tool_version.py` | **需对齐一处**：C03 口径 `lease_until IS NULL` 视为过期 ⇒ `_recoverOneExpired` 回收条件补 `OR lease_until IS NULL`（原仅 `is_not(None) AND <= now`）；其余复用 |
| 6 | `backend/app/services/agent_tools.py` | `AgentToolRegistry`(:98)、`BUILTIN_HANDLERS`(:249)、`NL2SQL_HANDLERS`(:269)、`ARG_EXTRACTORS`(:273)、`_VALID_HANDLER_REFS`(:~305)、`AgentToolAssembly.assemble`(:316) | `agent_tool_config_registry.py:18,38,89`；`agent_tool_config_service.py:37`（`_VALID_HANDLER_REFS`） | `test_agent_tool_registry.py`、`test_agent_tool_layer_contract.py`、`test_agent_tool_config_registry.py` | **复用**：装配器保持；`AgentTool.version`（D08）与新增协议字段默认值兼容 |
| 7 | `backend/app/services/agent_orchestration_validation.py` | `READ_ONLY_HANDLER_REFS`(:36)、`validateObjectSchema`(:91)、`assertOrchestrationToolValid`(:118)、`systemCeilings`(:144)、`validateToolArguments`(:172)、`serializeObservation`(:206) | 编排配置服务、执行器、Runner、run service | `test_agent_orchestration_validation.py` | **需扩展**：补全局参数长度/总大小边界（C02），保留「只报路径不回显值」 |
| 8 | `backend/app/services/agent_tool_config_registry.py` | `AgentToolConfigRegistry`(:23)、`warmUp`、`get/has/all`、`invalidate`、`reload_one`(:67) | `agent_runtime_service._resolveTool`；`run_service._resolveCurrentTool`；`api/v1/agent_tools.py`（提交后精确失效）；`agent_orchestration_worker.warmUpWorkerCaches` | `test_agent_tool_config_registry.py`、`test_agent_tool_runtime_db_driven.py`、`test_v14_d08_tool_disable_matrix.py` | **复用（未改）**：D08 已交付三层停用有效性 |
| 9 | `backend/app/services/agent_orchestration_run_service.py` | `AgentOrchestrationRunService`(:128)：`createRun`(:156)、`resumeRun`(:295)、`cancelRun`(:357)、`_buildToolSnapshot`(:514)、`_resolveCurrentTool`(:619) | `api/v1/agent_runs.py` | `test_agent_runs_api*.py`、`test_agent_orchestration_runner_recovery_pause.py` | **复用**：恢复/取消语义既有；`resumeRun` 的当前配置复查 + PERMISSION_DENIED 当前 ACL 复查保持 |
| 10 | `backend/app/services/mcp_server.py` | `mcp = FastMCP`(:201)、`READ_ONLY` 工具 5 个 + `write-preview` 3 个 + `write` 2 个（`wiki_update_dimension`:582、`wiki_update_community_topic`:616）、`_openContext`(:160)、`_resolveCurrentUserId`(:112) | `main.py:1131,1139`（`Mount("/mcp", McpAuthMiddleware(...))`）；CLI `main()` | `test_mcp_server.py`（10 工具真数据流通）、`test_mcp_auth.py`（403/401/有效 Bearer） | **需最小加固**：新增只读清单常量 + 写工具 HTTP 角色门禁（非 admin 拒绝，C08 越权拒绝）；不改既有 10 工具注册与 stdio 语义 |
| 11 | `backend/app/api/mcp_auth.py` | `mcpCurrentUser`(:47)、`getMcpCurrentUser`(:53，fail-closed)、`McpAuthMiddleware`(:91，Bearer→ContextVar/403) | `main.py:1130`；`mcp_server.py:83` | `test_mcp_auth.py`（匿名/非 Bearer/无效 Bearer 403/401、有效 Bearer 身份） | **复用（未改）**：现有 HTTP 鉴权边界已足够；写工具角色门禁在 `mcp_server` 侧读取 `mcpCurrentUser` |
| 12 | `backend/app/services/execution_context.py` | `ExecutionContext`（executionId/parentExecutionId/stepId/entry/routeMode/subject/permissionVersion/sessionId/datasourceId/cancelSignal/evidenceCollector/logicalRequestKey/attempt/attemptKey/stage/shared）、`CancellationSignal`、`ExecutionCancelledError`、`newExecutionContext`、`currentOrNewExecution` | Chat/Agent/L4/研究/检索各入口 | `test_v13_a02_execution_context.py`、`test_v13_a02_p101_contracts.py` | **复用（未改）**：T02 契约冻结引用其字段口径（A02） |

## 2. 复用 / 需适配 / 需扩展 判定

- **已有（直接复用，不改）**：D08 工具三层停用 + `reload_one(populate_existing)` + `toolVersion` 证据；A02 统一执行上下文/执行号/幂等（`ExecutionContext`、`currentOrNewExecution`、uuid5 逻辑请求键、attemptKey）；P1-07 / D04 模型网关计量与受控许可；C03 租约协议范式；编排状态机（检查点/续跑/暂停码/预算/取消）；MCP Bearer 鉴权边界；`_assert_read_only` / business_db_pool 只读执行层。
- **需适配（最小修改）**：
  1. `AgentOrchestrationToolExecutor.prepare` 权限/只读判定前置（C03）；
  2. `AgentOrchestrationStore._recoverOneExpired` 把 `lease_until IS NULL` 视作过期（对齐 C03）；
  3. `MCP write` 工具 HTTP 角色门禁（C08）。
- **需扩展（新增契约字段/边界/测试）**：
  1. `AgentTool` / `ToolResult` 统一协议字段 + `ToolDefinition` 派生视图 + `ToolErrorCode`（C01）；
  2. `validateToolArguments` 全局尺寸边界（C02）；
  3. 单工具超时守卫 `executeToolHandler`（C04）；
  4. `AgentToolContext` 执行上下文五字段并在 runtime/runner 填充（T02）；
  5. 真实 PG 契约测试（C05/C06/C07）+ unit 契约测试（C01/C02/C03/C04/C09）+ MCP inventory/越权（C08）。

## 3. Monkey patch 清单（T01 交付）

- 全表：`monkey-patch-audit.csv`（P1-06 相关测试 105 处 + 生产侧 3 处，共 108 行；按 `category` 分类并逐行给结论）。
- 摘要与生产侧结论：`monkey-patch-audit.md`。
- 结论先行：**无必须去除的 monkey patch**；所有测试侧替身均为隔离/外部依赖边界，生产侧 3 处（类方法挂载、Neo4j 薄转发、handler 注册表 dict）保留并附理由与测试。

## 4. 边界核对

- P1 不开放业务写入：`READ_ONLY_HANDLER_REFS` 未放宽（仍 17 个只读 handler）；`_assertReadOnlyBuiltin` 未放宽；新增 `AgentTool.read_only` 默认 True 且执行器拒绝 False。
- 未新增迁移（head 仍 `0220`，无新表/列/索引）；未改 `raw/`；未调用采购外发/催交/ERP/真实业务提交；未 push / 开 PR / 合并 / 部署。
