# P1-06 · 验证（verification）

- **日期**：2026-12-20　｜　**分支**：`feat/v14-p1-06` @ `.worktrees/v14-p106`
- **基线**：`e8a82983`　｜　**提交**：`b2104301`（T01–T05）、`ae93e558`（T06 归档）、评审修复提交（见 `git log`）
- **环境**：
  - PG：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14p106`（专用空库，conftest 自动 `alembic upgrade head` → `0220`；**未连 5433**）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`（**未连 7687**）
  - Milvus：`MILVUS_TEST_DB_NAME=qa_v14p106`；`MILVUS_URI=http://127.0.0.1:19531`（死端口，仅容错告警；未连接/未 drop 任何真实 Milvus 库）
  - pytest 串行：全部经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ... -p no:randomly`
- **迁移**：零迁移；`alembic heads` → `0220 (head)`；`git diff e8a82983..HEAD -- backend/alembic` 为空
- **新增 integration 文件数**：**0**（仅新增 unit 文件 `app/tests/unit/test_v14_p106_contract.py`；unit 分片按路径哈希，**无需重算 CI 基线**；未新增/删除/重命名任何 integration 文件）

## 1. 起始回归（任务书 §5 指定套件 + 本包新增/扩展单元）

```bash
cd .worktrees/v14-p106/backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14p106" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p106" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_agent_runtime_service.py \
  app/tests/unit/test_agent_orchestration_runner.py \
  app/tests/unit/test_agent_orchestration_runner_failures.py \
  app/tests/unit/test_agent_orchestration_runner_recovery.py \
  app/tests/unit/test_agent_tool_config_registry.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/integration/test_agent_runtime_api.py \
  app/tests/integration/test_agent_orchestration_runner_recovery.py \
  app/tests/integration/test_agent_orchestration_runner_recovery_pause.py \
  app/tests/integration/test_mcp_server.py \
  app/tests/integration/test_mcp_auth.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/unit/test_agent_orchestration_validation.py \
  app/tests/unit/test_agent_orchestration_tool_executor.py
```

- **结果**：`264 passed, 6 warnings in 133.21s`，**exit 0**（0 failed / 0 skipped；warnings 为 PyMilvus `connections.*` 弃用提示，与本包无关）
- 说明：任务书 §5 数组 12 个文件全部存在并收集；本包新增 `test_v14_p106_contract.py` + 扩展 `test_agent_orchestration_validation.py` / `test_agent_orchestration_tool_executor.py`。

**RED 基线证据（实现前，RED 提交前收集）**：

```
ERROR collecting app/tests/unit/test_v14_p106_contract.py
  ImportError: cannot import name 'MAX_TOOL_ARGUMENT_STRING_CHARS' from 'app.services.agent_orchestration_validation'
ERROR collecting app/tests/unit/test_agent_orchestration_validation.py
  ImportError: cannot import name 'MAX_TOOL_ARGUMENTS_CHARS' from 'app.services.agent_orchestration_validation'
```

（新协议字段 `ToolDefinition`/`ToolErrorCode`/`AgentTool.read_only|timeout_seconds|max_cost_usd`/`ToolResult.error_code` 与执行上下文新字段在基线同样缺失；实现后 70 passed。）

**单文件阶段实测**（实现过程中，串行锁）：

| 命令 | 结果 |
|---|---|
| `pytest -q app/tests/unit/test_v14_p106_contract.py app/tests/unit/test_agent_orchestration_validation.py app/tests/unit/test_agent_orchestration_tool_executor.py` | **70 passed**，exit 0（28.97s） |
| `pytest -q app/tests/integration/test_agent_orchestration_worker_claim.py app/tests/integration/test_agent_orchestration_runner_recovery_pause.py app/tests/integration/test_agent_runtime_api.py app/tests/integration/test_mcp_server.py` | **56 passed**，exit 0（55.52s） |
| 评审修复后定向（契约/验证/装配/执行器/运行失败/运行服务/配置驱动/MCP/API 10 文件） | **181 passed**，exit 0（80.37s） |
| `pytest -q app/tests/integration/test_agent_orchestration_worker_claim.py`（租约 NULL 对齐后） | **19 passed**，exit 0（22.11s） |

## 2. 验收矩阵证据（逐项测试节点；均含于 §1/§3 绿色运行）

| 编号 | 节点（`backend/app/tests/...`，除非明示） | rc |
|---|---|---|
| **P1-06.C01** | `unit/test_v14_p106_contract.py::test_agentTool_protocol_defaults_are_read_only_and_backward_compatible`；`::test_agentTool_protocol_fields_accept_version_readonly_timeout_budget`；`::test_toolResult_carries_error_code_without_breaking_old_shapes`；`::test_toolDefinitionOf_exposes_unified_protocol_fields`；`::test_assembly_produces_unified_protocol_fields`；`::test_assembly_derives_read_only_from_whitelist_and_fails_closed_for_nl2sql`；`::test_runtime_direct_rejects_non_readonly_tool_before_handler`；旧 Run 适配：`integration/test_agent_runtime_api.py::TestLegacyPhysicalSeparation::test_legacy_run_with_multi_tool_profile_stays_legacy`（`_LEGACY_RUN_READ_KEYS` 逐键断言） | 0 |
| **P1-06.C02** | `unit/test_agent_orchestration_validation.py::test_oversized_argument_value_is_rejected_with_path_and_no_value_echo`、`::test_oversized_total_arguments_are_rejected`、`::test_deeply_nested_arguments_are_rejected_as_validation_error`；`unit/test_v14_p106_contract.py::test_arguments_at_the_bound_are_accepted`（新文件同名节点在 `test_v14_p106_contract.py`）、既有 `::test_unknown_arguments_are_rejected_before_handler`、`::test_schema_violations_report_paths_without_echoing_argument_values`；`unit/test_agent_orchestration_tool_executor.py::TestPlannerMistakes::test_schema_mismatch_is_planner_error`、`::test_unknown_argument_key_is_planner_error`、`::test_planner_error_does_not_leak_argument_values` | 0 |
| **P1-06.C03** | `unit/test_agent_orchestration_tool_executor.py::TestPlannerMistakes::test_acl_denial_wins_over_invalid_arguments`；`TestAclDenial::test_deny_by_default_pauses_with_permission_denied` 等 6 条；`integration/test_agent_runtime_api.py::TestRunFailures::test_run_missing_policy_deny_by_default_403`、`::test_run_forbidden_policy_403`、`::test_run_forbidden_overrides_wildcard_read_403`；`::TestClientSuppliedIdentityIgnored::test_client_supplied_roles_and_org_do_not_bypass_policy`（客户端伪造 roles/departments/actor/organization 仍 403）；`unit/test_v14_p106_contract.py::test_runtime_direct_tool_context_carries_execution_id`（服务端 organization 入上下文） | 0 |
| **P1-06.C04** | `unit/test_agent_orchestration_tool_executor.py::TestToolTimeout::test_invoke_enforces_declared_timeout_and_stops`、`::test_invoke_without_timeout_keeps_existing_behaviour`；`unit/test_agent_orchestration_runner_failures.py::test_tool_timeout_is_recorded_with_timeout_error_code`（超时落 FAILED 步骤 + `TIMEOUT` 错误码）；`unit/test_agent_orchestration_runner.py::test_budget_exhaustion_prevents_the_next_planner_call`（iteration/tool/cost/time 参数化）、`::test_legal_finish_crossing_cost_still_succeeds_after_metering`、`::test_cost_crossed_by_the_planner_blocks_the_next_handler_call`；`integration/test_agent_orchestration_worker_claim.py::test_guard_pauses_with_canonical_budget_detail`（真实 PG，含 `time`） | 0 |
| **P1-06.C05** | `integration/test_agent_orchestration_worker_claim.py::test_live_running_lease_is_not_reclaimable`、`::test_another_instance_does_not_reclaim_live_active_run`、`::test_stale_owner_cannot_renew_lease`、`::test_expired_lease_cannot_be_renewed_even_by_its_owner` | 0 |
| **P1-06.C06** | `integration/test_agent_orchestration_worker_claim.py::test_expired_run_is_reclaimed_exactly_once_under_concurrency`、`::test_completed_run_is_never_reclaimed_or_reversed[SUCCEEDED/FAILED/CANCELLED]`、`::test_expired_lease_is_recovered_into_a_fresh_window`、`::test_running_with_null_lease_until_is_recovered_as_expired` | 0 |
| **P1-06.C07** | `integration/test_agent_orchestration_runner_recovery_pause.py::test_resume_keeps_run_scoped_execution_identity_and_step_context`、`::test_cancel_requested_running_run_finalizes_without_further_calls`、`::test_resume_after_tool_failed_pause_replans_through_the_real_service`、`::test_replay_after_tool_schema_drift_pauses_and_stays_recoverable`；`integration/test_agent_orchestration_runner_recovery.py::test_crash_after_tool_row_creation_replays_the_same_step_and_args` 等 8 条；`integration/test_agent_runs_api_cancel.py::*`、`integration/test_agent_runs_api_resume.py::*`（相邻回归） | 0 |
| **P1-06.C08** | `integration/test_mcp_server.py::test_readonly_mcp_tool_inventory_is_explicit`、`::test_non_admin_cannot_call_write_mcp_tool`（DB 未被写）、`::test_admin_can_call_write_mcp_tool`、`::test_write_tool_is_fail_closed_when_identity_context_unset`、`::test_all_ten_tools_registered`；`integration/test_mcp_auth.py::test_nonAdminWriteToolCall_rejected`（HTTP `tools/call`，两写工具参数化）、`::test_adminWriteToolCall_rejectedByExternalGuard`、`::test_anonymousHandshakeAndToolsCall_forbidden`、`::test_nonBearerAuthorizationHeader_forbidden`、`::test_invalidBearer_isUnauthorized`、`::test_validBearer_handshakeSucceedsWithTokenIdentity` | 0 |
| **P1-06.C09** | `unit/test_v14_p106_contract.py::test_dispatch_single_tool_rejects_write_sql_before_executor`（`DELETE FROM users` 不触 `execute_read_only`）；`::test_runtime_direct_rejects_non_readonly_tool_before_handler`；`unit/test_agent_orchestration_tool_executor.py::TestPlannerMistakes::test_non_readonly_tool_is_rejected_before_arguments`、`TestCurrentStateLoss::test_non_builtin_handler_pauses`、`::test_handler_ref_removed_from_whitelist_pauses`；`integration/test_agent_orchestration_config_api.py::test_create_rejects_unknown_handler`（NL2SQL 绑定编排 422）；`integration/test_agent_runtime_api.py::TestLegacyPhysicalSeparation::*`；`unit/test_agent_orchestration_validation.py::test_read_only_whitelist_is_exactly_the_reviewed_set`（17 个只读 handler，未放宽） | 0 |
| **P1-06.C10** | `monkey-patch-audit.csv`（108 行逐条结论）+ `monkey-patch-audit.md`（生产侧 3 处：类方法挂载/Neo4j 薄转发/handler dict 均保留并附测试；无必须去除项） | — |

## 3. 受影响相邻旧套件回归（真实 PG / 串行）

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14p106" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p106" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_agent_orchestration_acceptance.py \
  app/tests/integration/test_agent_orchestration_config_api.py \
  app/tests/integration/test_agent_orchestration_worker_claim.py \
  app/tests/integration/test_agent_orchestration_worker_startup.py \
  app/tests/integration/test_agent_runs_api_cancel.py \
  app/tests/integration/test_agent_runs_api_create.py \
  app/tests/integration/test_agent_runs_api_history_audit.py \
  app/tests/integration/test_agent_runs_api_list.py \
  app/tests/integration/test_agent_runs_api_read_acl.py \
  app/tests/integration/test_agent_runs_api_resume.py \
  app/tests/integration/test_agent_runs_api_steps.py \
  app/tests/integration/test_agent_runs_api.py \
  app/tests/integration/test_agent_tool_acl.py \
  app/tests/integration/test_agent_tool_config_api.py \
  app/tests/integration/test_agent_tool_layer_contract.py \
  app/tests/integration/test_agent_tool_runtime_db_driven.py \
  app/tests/integration/test_l4_agent_loop.py \
  app/tests/integration/test_p103_t04_ontology_tool_version.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/unit/test_agent_loop_security.py \
  app/tests/unit/test_agent_tool_registry.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_v14_d10_agent_runtime_guard_order.py \
  app/tests/unit/test_agent_tool_layer_contract.py \
  app/tests/unit/test_agent_tool_config_schemas.py \
  app/tests/unit/test_agent_tool_config_service.py \
  app/tests/unit/test_agent_tool_assembly.py
```

- **结果**：`264 passed in 166.18s`，**exit 0**（0 failed / 0 skipped；含补充 5 个 unit 套件）
- 关键守卫保持：D08 三层停用矩阵、D10 运行链路守卫顺序、A02 执行上下文、P1-03 工具版本落库、L4 安全/成本、MCP 鉴权、编排接受/配置/取消/恢复全部通过。

## 4. 静态检查

| 项 | 结果 |
|---|---|
| `git diff --check` | **exit 0**（干净） |
| `ruff check`（新增文件 `agent_tool_guard.py` / `test_v14_p106_contract.py`） | **All checks passed**（0 告警） |
| `ruff check`（修改后的测试文件） | 新增行 0 告警；`test_mcp_server.py` 的 `asyncio`/`patch` 未用为基线存量（与基线同文件同码） |
| `ruff check`（修改后的生产文件） | 新增行 0 告警；`agent_runtime_service.py` I001/F821/F841、`agent_orchestration_runner.py` I001、`mcp_server.py` I001/F401 均为基线既有（未新增/未扩大） |
| 只读白名单 | `READ_ONLY_HANDLER_REFS` 仍 17 项；`_assertReadOnlyBuiltin` 未放宽；无新增业务写 handler/MCP 写工具 |
| 迁移 / schema | 零迁移；`alembic heads` = `0220 (head)`；`backend/alembic` diff 为空 |
| 明文凭据/个人信息/未脱敏业务正文 | 归档/测试/输出无（测试使用构造夹具；未输出 `.env`/生产数据） |
| 未 push / 未开 PR / 未合并 / 未部署 | ✅ |

## 5. 未执行项 / 真实阻塞 / unknown

| 项 | 状态 | 原因 / 复跑入口 |
|---|---|---|
| 正式联验（G3 300 题回放、联合场景 E06–E09） | **BLOCKED-下游** | G1/G2 未签署；ONT-05（C6 动作绑定/审批/幂等）与 P1-08（应用版本运行）未交付；本包交付 `contract.md` §4/§5 + `handoff/ont05-c6-samples.jsonl` + `handoff/p108-version-disable-execution-samples.json`。依赖就绪后按同 SHA/版本/角色/数据复跑 |
| 标准任务成功率 ≥90% | **unknown（未测）** | 需 G1/G2 验证版本基线与 P1-09 批样本；不以模拟结果充数（不写 0） |
| 真实多副本部署下停用/租约传播 | **BLOCKED-下游（无部署环境）** | 纪律禁止部署；已用真实 PG 并发独立会话覆盖回收/认领/续租/守卫。部署后复跑：两副本停用副本 A 后副本 B 新请求 409；未到期活跃 run 不被副本 B 回收 |
| 多副本 SSE 事件总线广播 | 未解决（C03 已登记，属后续/多副本前置） | 本包未改事件路由 |
| Neo4j 真实图查询 / Milvus 真实向量 | 本包未依赖（Milvus 死端口；未连生产/共享库） | 与本包契约无关；相关既有测试所触外部依赖在运行中无 skip 记录 |
| 全量 unit / 覆盖率门禁 | 按规则不由执行体跑（`Harness/rules/测试规范.md`） | CI 分片执行；本包定向 + 相邻回归全绿 |


## 6. 代码评审与安全评审处置（本包自审，非代签验收）

| 评审 | 结论 | 处置 |
|---|---|---|
| `code-reviewer`（b2104301 vs e8a82983） | **APPROVE**：0 CRITICAL / 0 HIGH / 5 MEDIUM / 3 LOW | MEDIUM 全部修复：①直调 HTTP 组织上下文从服务端 `_user.departments` 经 `run(organization=…)` 传入（单测断言）；②`read_only=False` 直调改为 `ConflictError` 409（契约 AGENT_UNAVAILABLE 口径）；③MCP 写工具身份缺失 fail-closed + stdio CLI 显式本机身份；④MCP 越权 HTTP 端到端测试（两写工具 + admin 放行）与 fail-closed 直测；⑤只读顺序测试改为非法参数断言（钉住顺序）。LOW：超时落 FAILED 步骤写 `TIMEOUT` 错误码（单测）；超大参数断言改为校验字段路径；CSV LF / 归档提交已修正。残留 accepted：直调 runtime 径未调用 `validateToolArguments`（HTTP 入口输入上限 4000/2000 字符，无 API 绕过路径） |
| `security-reviewer`（b2104301 vs e8a82983） | **APPROVE**：0 CRITICAL / 0 HIGH / 1 MEDIUM / 3 LOW | MEDIUM 修复：`AgentToolAssembly` 按 `READ_ONLY_HANDLER_REFS` 派生 `read_only`（BUILTIN 命中 True；NL2SQL/未审 False，fail-closed），消除默认 True 的 fail-open；已补装配 + runtime 拒绝测试。LOW：参数边界捕获 `RecursionError` → 领域 `ValidationError`（已测）；`max_cost_usd` 明确为声明元数据不单独强制（契约已注明）；TOCTOU 由装配派生 + resolve 后 `_assertToolReadOnly` 收口（残留跨会话行切换极小窗口记录在案） |

> 评审后补充/加强契约、装配、超时错误码、MCP fail-closed 与 HTTP 越权用例；最终起始回归 **264 passed**（见 §1）。

---

## 合并注记（2026-12-20 · 变基到含 #267 P1-10 的 main 后）

- 与 #267（P1-10）在 `backend/app/services/mcp_server.py` 发生 import 行冲突
  （`ExternalMcpReadOnlyGuard` / `PermissionDeniedError`）⇒ **双方保留**。
- P1-10 的 `ExternalMcpReadOnlyGuard` 对**外部 HTTP `/mcp/`** 的写工具一律拒绝
  （`[SCOPE_INSUFFICIENT] 该工具未对外部客户端开放`），比本包原先的
  「HTTP 写工具必 admin」**更严**（符合 P1-10 任务书「直接点名也拒绝」）。
- 合并后外部 HTTP 写工具调用语义 = **外部只读守卫优先**；本包
  `_requireAdminForWriteTool` 保留（对 stdio / 内部进程身份路径仍生效，纵深防御）。
- 对齐测试（`backend/app/tests/integration/test_mcp_auth.py`）：
  - `test_nonAdminWriteToolCall_rejected`：断言改为接受外部守卫文案或 admin/无权文案；
  - `test_adminWriteToolCall_passesRoleGate` → **`test_adminWriteToolCall_rejectedByExternalGuard`**
    （admin 外部写工具调用也由外部只读守卫拒绝）。
- 复跑：`test_mcp_auth.py` + `test_mcp_server.py` + P1-10 两个集成套件 +
  `test_v14_p106_contract.py` + `test_ci_conftest_chain.py` ⇒ 见本轮提交说明。
