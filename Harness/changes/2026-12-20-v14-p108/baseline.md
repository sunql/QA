# P1-08 基线（baseline）与 T01 盘点

- **任务书**：`docs/1211/1214/QA_Batch6_Harness_V1.4/P1-08_AI应用管理_Harness_V1.4.md`
- **实际 HEAD / 基线**：`58b3d15c`（`main`，分支 `feat/v14-p1-08`，worktree `.worktrees/v14-p108`）
  - 任务书引用基线 `9b375b1f` 更早；按实际 HEAD 核对，已包含 P1-04（C4 契约）、P1-05、P1-06（工具/租约/执行上下文契约）、
    ONT-03/04/05/06 与 P1-10 的合并提交。
- **上游依赖状态**：
  - 已有：P1-04 `ENABLE_SEMANTIC_QUERY`、P1-05 有效知识关联、P1-06 工具/租约/执行上下文、ONT-03 语义发布版、
    ONT-04 对象实例/指标/证据、ONT-05 C6 沙箱、ONT-06 采购真值夹具、P1-10 开放 API/MCP。
  - 真实阻塞：P1-09 **G3 正式批准题 = 0**；G1/G2 未签署；真实双应用/生产环境未提供。
- **复用边界**：不重写既有 Agent、语义编译器、检索、评分器；保留原入口/配置/运行记录；采购只做脱敏只读演示。

## 1. T01 路径盘点（文件 / 符号 / 测试节点 / 复用结论）

| 路径 | 文件 / 符号 | 既有测试节点（示例） | 复用结论 |
|---|---|---|---|
| 前端路由-采购入口 | `frontend/src/App.tsx`（`procurement/copilot`）→ `frontend/src/pages/ProcurementCopilotPage.tsx` | 组件/页面测试见 `frontend/src/pages/__tests__/ProcurementCopilotPage.test.tsx` | **保留原入口，不改**；新增 `/admin/ai-applications` 管理页 |
| 前端路由-编排/运行 | `frontend/src/App.tsx`：`agent-orchestrations`、`agent-tasks`、`agents/run` → `AgentOrchestrationPage.tsx` / `AgentTaskPage.tsx` / `AgentRuntimePage.tsx` | `e2e/agent-orchestration.spec.ts` | **保留**；应用运行面独立新增 |
| 会话创建/重开（旧） | `backend/app/services/procurement_copilot.py` `prepareCopilotTurn` / `streamCopilotRun`；`procurement_copilot_conversation.py` `getOwnedConversation`/`listOwnedConversations`；API `procurement_copilot.py` `postCopilotMessage`/`getCopilotConversation` | `integration/test_procurement_copilot_api.py`、`test_copilot_scenarios_api.py`、`test_copilot_reuse_data_stamp.py` | **保留原样**；P1-08 新增应用会话快照 `ai_application_session`（不自动绑定旧会话） |
| 服务端运行 | `backend/app/services/agent_orchestration_run_service.py` `createRun` / `resumeRun` / `_assertResumableConfig` / `resolveSemanticPin`；`agent_orchestration_runner.py`；`agent_runtime_service.py` `run` | `unit/test_agent_orchestration_runner.py`、`unit/test_agent_runtime_service.py`、`integration/test_agent_runs_api_create.py`、`test_agent_runs_api_resume.py` | **复用结论**：既有编排 run 不承载应用版本/授权约束；P1-08 用独立 `ai_application_run` 固定 app/version/digest/executionId/证据定位，未改 run 表与执行器 |
| 工具 | `agent_catalog.py` `buildProcurementCatalog`；`agent_orchestration_validation.py` `READ_ONLY_HANDLER_REFS` / `isOrchestrationToolValid`；`agent_tool_types.py`；`agent_tool_config_registry.py`；`agent_orchestration_tool_executor.py` | `unit/test_v14_d08_catalog_runnable.py`、`integration/test_agent_tools*.py`、P1-06 契约测试 | **复用**只读白名单与工具配置版本；P1-08 清单校验工具只读性/版本，运行期新增执行前只读守卫（不执行 handler） |
| 检索/证据知识 | A01/A02/A03/P1-05/ONT-04/ONT-06 既有检索与证据链路；`ai_knowledge_snapshot`（P1-08 新增快照引用表） | `integration/test_v14_ont06_fixture_scope.py`、`test_v14_p105_*` | **复用**知识引用模型；P1-08 只增加清单对知识快照的版本化引用与回查，不改检索器 |
| 缓存键 | 旧：`pending_delivery_query._PENDING_RESULT_CACHE`（身份+过滤+权限版本+绑定签名+today 等）；`semanticRegistry._activeCache`；`agent_tool_config_registry` | `test_copilot_reuse_data_stamp.py`、`test_v14_ont06_cache_revocation.py` | **未改旧缓存**；P1-08 应用结果缓存键 = 组织范围+appKey+versionId+versionNo+manifestDigest+有效角色+principal+过滤/参数；按应用失效 |
| 审计 | `backend/app/services/outbox_service.py` `OutboxService.enqueue` → `audit_outbox`；既有 `_enqueueAudit`（编排 run） | `integration/test_agent_orchestration_config_api.py::test_writes_emit_audit_outbox_with_before_and_after`、`test_agent_runs_api_history_audit.py` | **复用** `OutboxService` 写应用操作历史（entity_type=`ai_application`，action 在 payload） |
| 模型配置/语义版本 | `llm_config`、`semantic_release_models.SemanticRelease`（ONT-03） | `unit/test_semantic_release_service.py` | **引用校验**（不新建第二套版本体系） |
| 采购真值/条款 | `_v14_ont06_fixture.py` / `_v14_ont06_support.py`、`Harness/changes/2026-12-20-v14-ont06/fixtures/` | `test_v14_ont06_fixture_scope.py`（D1–D7）、`test_v14_ont06_fixture_truth.py` | P1-08 数据集 `ai_application_dataset_row` 按同口径装载 D1–D7（真实 PG），**未改写旧查询**；旧绑定缺口按 ONT-06 登记 |
| 既有回归套件 | `test_agent_runtime_service.py` / `test_agent_orchestration_runner.py` / `test_v13_a02_execution_context.py` / `test_semantic_release_service.py` / `test_kpi_sql_compiler.py` | 见 `verification.md` | 作为起始回归全部通过 |

## 2. T01 旧采购入口行为录制（同一用户的成功与拒绝样例）

| 样例 | 入口/服务 | 输入 | 旧行为（复用复现） | 证据节点 |
|---|---|---|---|---|
| 拒绝：非采购域 Agent | `POST /api/v1/procurement/copilot/messages` → `assertProcurementAgent` | `agentCode=SUPPLIER_RISK_AGENT` | 422 `MSG_COPILOT_NOT_PROCUREMENT_AGENT`（采购前缀守卫） | `unit/test_v14_p108_manifest.py::test_t01_legacyEntry_and_orchestration_symbols_preserved`；既有 `integration/test_procurement_copilot_api.py::test_non_procurement_agent_is_rejected_422` |
| 成功：采购域 Agent | 同上（`PROCUREMENT_*` 前缀） | `agentCode=PROCUREMENT_SOURCING` | 进入 `AgentOrchestrationRunService.createRun`（ACTIVE/profile/model/绑定/语义钉住全套校验） | 既有 `test_procurement_copilot_api.py` 与 `test_agent_runs_api_create.py`（未改，回归通过） |
| 入口前缀目录 | `GET /api/v1/procurement/agents/catalog` → `buildProcurementCatalog` | `PROCUREMENT_*` agent 行 + 工具 config | `runnable = ACTIVE && tool.enabled`（D08 口径） | 既有 `unit/test_v14_d08_catalog_runnable.py`；P1-08 符号存在性测试 |
| 会话重开/归属 | `GET /api/v1/procurement/copilot/conversations/{id}` → `getOwnedConversation` | 他人会话 | 404（不泄露存在性） | 既有 `test_procurement_copilot_api.py` / `test_copilot_pin_api.py` |

## 3. T01 先写的两条失败测试（RED 记录）

在实现前先写并运行 `test_v14_p108_red.py`（临时，已并入正式 C01/C08 测试后删除）：

1. **缺版本仍发布**：`POST /api/v1/ai-applications` 未实现 ⇒ 404 != 201（AssertionError）；
2. **跨应用读取**：`GET /api/v1/ai-applications/does-not-exist/resolve` 未实现 ⇒ 404（断言要求明确 403 拒绝）。

结果：`2 failed`（exec: `pytest app/tests/integration/test_v14_p108_red.py`，2026-12-20）。
正式回归测试节点：`test_v14_p108_management.py::test_c01_missingSemanticVersion_blocksPublish_withFieldPath_stableKept`、
`test_v14_p108_runtime.py::test_c08_singleAuthorized_swapsAppAndSessionIds_rejected_noLeak`。

## 4. 缺口判定（行为）

- 既有 `buildProcurementCatalog` 仅按 `PROCUREMENT_` 前缀筛选 + Agent ACTIVE/工具启用；
  `AgentOrchestrationRunService` 仅固定 profile/指令/工具快照/语义发布三要素；**均无应用稳定键、不可变清单版本、
  应用授权/组织范围交集、灰度受众、停用/退役、运行 app/version/digest 关联、恢复时权限/资源重验** ⇒ 按任务书补齐最小应用管理层，
  不改既有执行核心。
