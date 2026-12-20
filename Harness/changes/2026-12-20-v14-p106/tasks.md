# P1-06 · 任务与验收对照表（tasks）

**基线**：`e8a82983`　｜　**分支**：`feat/v14-p1-06`　｜　**日期**：2026-12-20

## 1. T01–T06 对照表

| 编号 | 任务 | 登记 | 结果 |
|---|---|---|---|
| P1-06.T01 | 现状核查、路径与契约盘点 | **实际修改（文档 + 盘点）** | `baseline.md`（12 路径的符号/调用者/测试/结论）+ `monkey-patch-audit.csv`/`.md`（108 行：105 测试侧 + 3 生产侧，逐条归属与结论） |
| P1-06.T02 | 冻结工具/租约/执行上下文契约 | **实际修改（文档 + 契约测试）** | `contract.md`（v14-p106-runtime-contract-v1，含 C6 消费面与 P1-08 样例）；`handoff/` 样例；契約测试：`test_v14_p106_contract.py` + 编排验证/执行器/租约/恢复/API/MCP 节点；迁移核实唯一 head `0220`（零迁移） |
| P1-06.T03 | 统一 ToolDefinition/Result + 参数校验 + 权限/超时/预算 | **实际修改（G1/G2/G3/G4）** | 新字段 + `ToolDefinition`/`ToolErrorCode`；全局参数尺寸边界；`prepare` 权限/只读前置；`executeToolHandler` 超时守卫 + runtime/runner 接入；测试见 C01–C04 |
| P1-06.T04 | 检查点、租约、取消 | **复用（C03/既有）+ 仅补测 + 1 处对齐修复（G5）** | `_recoverOneExpired` 补 `lease_until IS NULL` 过期；新增过期并发只回收一次 / 终态不反转 / 活跃不回收 / 恢复执行号/step 上下文 / 取消收尾用例；既有崩溃恢复/暂停恢复复用 |
| P1-06.T05 | 只读 MCP 与 monkey patch 核查 | **复用鉴权边界 + 1 处加固（G7）+ 盘点** | `READ_ONLY_MCP_TOOL_NAMES`/`WRITE_MCP_TOOL_NAMES`；HTTP 写工具 admin 门禁；只读清单/越权拒绝测试；`monkey-patch-audit.*` 无必须去除项，生产侧 3 处保留并附理由 |
| P1-06.T06 | 回归验收与交接归档 | **实际修改（归档）+ 真实阻塞** | 起始回归 + 新增用例 + 受影响旧套件（见 `verification.md`）；六件套 + 契约 + 核查表 + 样例；正式联验依赖 G1/G2 签署与 ONT-05/P1-08 交付 ⇒ 标 **BLOCKED-下游**（不写 0、不伪造通过） |

## 2. 验收矩阵 C01–C10

| 编号 | 要求 | 结论 | 绑定测试节点（详见 `verification.md` §2） | 类型 |
|---|---|---|---|---|
| P1-06.C01 | 工具定义/结果统一协议字段齐全；旧 Run 适配不变 | **PASS（本包验证）** | `unit/test_v14_p106_contract.py::test_agentTool_protocol_defaults_are_read_only_and_backward_compatible`、`::test_toolDefinitionOf_exposes_unified_protocol_fields`、`::test_toolResult_carries_error_code_without_breaking_old_shapes`、`::test_assembly_produces_unified_protocol_fields`；旧 Run：`integration/test_agent_runtime_api.py::TestLegacyPhysicalSeparation` 等 | 实际修改 |
| P1-06.C02 | 参数非法/未知字段/超长/类型不符 → 执行前拒绝，不调 handler | **PASS（本包验证）** | `unit/test_agent_orchestration_validation.py::test_oversized_argument_value_is_rejected_with_path_and_no_value_echo`、`::test_oversized_total_arguments_are_rejected`、既有 `::test_unknown_arguments_are_rejected_before_handler` 等；`unit/test_agent_orchestration_tool_executor.py::TestPlannerMistakes::test_schema_mismatch_is_planner_error`、`::test_unknown_argument_key_is_planner_error`、`::test_planner_error_does_not_leak_argument_values` | 实际修改 |
| P1-06.C03 | 未授权 / 跨组织调用 `prepare()` 最早拦截；不泄露数据 | **PASS（本包验证）** | `unit/test_agent_orchestration_tool_executor.py::TestPlannerMistakes::test_acl_denial_wins_over_invalid_arguments`、`TestAclDenial::*`；`integration/test_agent_runtime_api.py::TestRunFailures::test_run_missing_policy_deny_by_default_403` 等；`::TestClientSuppliedIdentityIgnored::test_client_supplied_roles_and_org_do_not_bypass_policy` | 实际修改（顺序）+ 补测 |
| P1-06.C04 | 超时 / 预算超限停止并记录，不继续调用 | **PASS（本包验证）** | `unit/test_agent_orchestration_tool_executor.py::TestToolTimeout::test_invoke_enforces_declared_timeout_and_stops`；`unit/test_agent_orchestration_runner.py::test_budget_exhaustion_prevents_the_next_planner_call`（四类 budget 参数化）、`::test_cost_crossed_by_the_planner_blocks_the_next_handler_call`；`integration/test_agent_orchestration_worker_claim.py::test_guard_pauses_with_canonical_budget_detail`（含 time）；`integration/test_l4_agent_loop.py::test_agent_loop_cost_cap`、`::test_agent_loop_max_iterations_cap` | 实际修改（超时）+ 复用（预算） |
| P1-06.C05 | 活跃任务遇另一实例启动不被回收（C03 同口径） | **PASS（本包验证）** | `integration/test_agent_orchestration_worker_claim.py::test_live_running_lease_is_not_reclaimable`、`::test_another_instance_does_not_reclaim_live_active_run`；`::test_renew_keeps...`（`test_stale_owner_cannot_renew_lease` / `test_expired_lease_cannot_be_renewed_even_by_its_owner`） | 仅补测 + 复用 |
| P1-06.C06 | 过期任务只回收一次；已完成不反转 | **PASS（本包验证）** | `integration/test_agent_orchestration_worker_claim.py::test_expired_run_is_reclaimed_exactly_once_under_concurrency`、`::test_completed_run_is_never_reclaimed_or_reversed`（3 终态参数化）、`::test_expired_lease_is_recovered_into_a_fresh_window`、`::test_running_with_null_lease_until_is_recovered_as_expired` | 实际修改（NULL 对齐）+ 补测 |
| P1-06.C07 | 取消后恢复/重试：检查点可恢复、执行号复用 A02、无重复副作用 | **PASS（本包验证）** | `integration/test_agent_orchestration_runner_recovery_pause.py::test_resume_keeps_run_scoped_execution_identity_and_step_context`、`::test_cancel_requested_running_run_finalizes_without_further_calls`、`::test_resume_after_tool_failed_pause_replans_through_the_real_service`；`integration/test_agent_orchestration_runner_recovery.py::test_crash_after_tool_row_creation_replays_the_same_step_and_args` 等；`integration/test_agent_runs_api_cancel.py::*`、`test_agent_runs_api_resume.py::*` | 复用 + 补测 + 上下文填充 |
| P1-06.C08 | 只读 MCP 清单仅只读；越权拒绝 | **PASS（本包验证）** | `integration/test_mcp_server.py::test_readonly_mcp_tool_inventory_is_explicit`、`::test_non_admin_cannot_call_write_mcp_tool`、`::test_admin_can_call_write_mcp_tool`、`::test_all_ten_tools_registered`；`integration/test_mcp_auth.py::test_anonymousHandshakeAndToolsCall_forbidden`、`::test_invalidBearer_isUnauthorized`、`::test_validBearer_handshakeSucceedsWithTokenIdentity` | 实际修改（admin 门禁）+ 补测 |
| P1-06.C09 | 直接 API / 流式 / 恢复入口绕过只读限制 → 执行前拒绝，业务写入 0 | **PASS（本包验证）** | `unit/test_v14_p106_contract.py::test_dispatch_single_tool_rejects_write_sql_before_executor`（写 SQL 不触执行器）；`unit/test_agent_orchestration_tool_executor.py::test_non_readonly_tool_is_rejected_before_arguments`、`TestCurrentStateLoss::test_non_builtin_handler_pauses`、`::test_handler_ref_removed_from_whitelist_pauses`；`integration/test_agent_orchestration_config_api.py::test_create_rejects_unknown_handler`（NL2SQL 不可绑编排）；`integration/test_agent_runtime_api.py::TestLegacyPhysicalSeparation::*` | 实际修改 + 补测 |
| P1-06.C10 | monkey patch 核查 | **PASS（盘点完成）** | `monkey-patch-audit.csv`（108 行逐条）+ `monkey-patch-audit.md`（生产侧 3 处结论与测试） | 盘点（无必须去除项） |

## 3. 真实阻塞（不写 0、不伪造通过）

| 项 | 状态 | 责任方 / 复跑条件 |
|---|---|---|
| 正式联验（G3 300 题回放 / 联合场景） | **BLOCKED-下游**：G1/G2 候选尚未签署；**ONT-05 未交付**（C6 动作绑定/审批）、**P1-08 未交付**（应用版本运行） | G1/G2 签署方；ONT-05；P1-08。本包交付 `contract.md` §4/§5 + `handoff/` 样例供消费；联验在依赖就绪后按同 SHA/版本/角色/数据重跑 |
| 标准任务成功率 ≥90%（真实量化） | **unknown（未测）**：需 G1/G2 验证版本基线与业务样本，本包不读生产、不用模拟结果充数 | 发布负责人 / 评测（P1-09 样本） |
| 真实多副本部署下停用/租约传播 | **BLOCKED-下游（需部署环境）**：本包纪律禁止部署；已用真实 PG 并发会话覆盖回收/认领语义 | 发布负责人；复跑见 `verification.md` §5 |
| 采购实际催交/外发/ERP 写回 | **不适用（禁止）**：P1 只读边界未放宽，业务写入 0；演示仅脱敏只读 | ONT-05/ONT-06 负责 |
| 进程内 SSE 事件总线多副本广播 | 未解决（C03 登记，属 P1-06 范围登记项，本包不涉及事件路由改动） | 后续批次 / 多副本启用前置 |

## 4. 交接承诺

- **可交接**：是（六件套 + 契约 + 核查表 + handoff 样例）。
- **可验收（本包范围）**：是（C01–C10 均绑定真实测试节点，见 `verification.md`）；**不代签 G1/G2/G3**。
- **可启用**：**代码可合入（零迁移、默认只读不变）**；生产启用需批次合入 + 发布负责人放行 + G1/G2 通过；正式联验因下游未交付标阻塞。
