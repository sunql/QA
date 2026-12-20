# ONT-06 缺口修复线 · 验证记录（verification）

- **日期**：2026-12-20
- **分支 / 基线**：`fix/v14-ont06-gaps` / `58b3d15c`
- **测试库（专用可销毁）**：`postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gapfix`（禁止 5433）
- **Neo4j**：`bolt://localhost:7688`（禁止 7687）
- **Milvus**：`MILVUS_TEST_DB_NAME=qa_v14gapfix`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**，本线不需要真实 Milvus）
- **串行执行**：所有 pytest 经 `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`
- **真实数据库**：真实 PostgreSQL + 完整 API 链路 + 真实数据库对象（无 sqlite / 无直接调 service 替代 API；源库为真实 PG 独立 schema `thbi` + 真实 `assertTablesAllowed` 守卫）
- **生产**：未部署、未连生产、未写生产任何行；生产数字 **unknown**

## 1. 复跑命令（全量环境变量）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14gapfix" \
TEST_NEO4J_URI="bolt://localhost:7688" \
MILVUS_TEST_DB_NAME="qa_v14gapfix" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <套件...>
```

## 2. 定向验证结果（按缺口）

| 验证项 | 套件 / 用例 | 结果 |
|---|---|---|
| ONT-06 全部 4 套件（修复后，含证据落盘） | `unit/test_v14_ont06_fixture_truth.py` + `integration/test_v14_ont06_{fixture_scope,readonly,cache_revocation}.py` | **15 passed**（16.91s，exit 0）；`V14_ONT06_EVIDENCE_DIR=../Harness/changes/2026-12-20-v14-ont06/evidence` 重新落盘 6 个证据文件 |
| C03/C04 查询口径 + 既有契约回归 | `unit/test_pending_delivery_contract.py`、`unit/test_agent_tools_procurement.py`、`integration/test_pending_delivery_summary_api.py`、`test_seed_procurement_bindings_api.py`、`test_procurement_chase_api.py`、`unit/test_procurement_chase_service.py` | 通过（见 §4 汇总） |
| C10 缓存新鲜度 | `test_v14_ont06_cache_revocation.py::test_t04_same_day_receipt_change_is_seen_without_clearing_cache` | passed（不清缓存即见补收后 D1 交齐） |
| C07 撤权历史重验 | `test_v14_ont06_cache_revocation.py::test_t05_revoke_b_computes_new_query_and_isolates_history`、`test_t05_full_data_revocation_denies_history_read`、`unit/test_agent_run_visibility.py` | passed（正常读取保留 / 收窄隔离 / 完全撤权 403 / 步骤观测隔离） |
| 既有 Agent/Copilot 正常读取回归 | `unit/test_procurement_copilot_conversation.py`、`integration/test_procurement_copilot_api.py`、`test_copilot_reuse_data_stamp.py`、`integration/test_agent_runs_api*.py`、`test_agent_orchestration_acceptance.py`、`test_agent_orchestration_runner_recovery*.py`、`unit/test_policy_decision_recorder.py`、`test_policy_fingerprint_write_guard.py`、`integration/test_p103_dependency_contract.py` | 通过（见 §4 汇总） |
| ONT-04 兼容回归 | `unit/test_v14_ont04_query_contract.py`、`integration/test_v14_ont04_instances.py`、`test_v14_ont04_knowledge_evidence.py` | 通过（见 §4 汇总） |

## 3. 缺口逐项复验结论

| 缺口编号 | 复验断言（修复后） | 结论 |
|---|---|---|
| **C03** | A 逾期 = **2 行 60**（D1 30 + D6 30）；D7 已关闭排除（不出现在明细）；D4 无日期单列：`summary.missingDateLines=1`、`missingDateQty=20`、`missingDateRows=[PO03-10]`、`overdueDays=null`；`summary.openQty=120`（D1+D2+D4+D6） | ✅ PASS |
| **C04** | A+供应商甲 = 1 行 30；A+B = **3 行 140**（D1=30 / D5=80 / D6=30）；A+B PO01-10 两行按 `orgCode` 区分 A=30 / B=80（来源→组织→订单号→行号分组）；D7 排除 | ✅ PASS |
| **C10** | 同日补收 +30 后**不清缓存**同参查询：D1 不再欠交（PO01-10 行消失）；复原夹具后（不清缓存）回到 30；`_pendingCacheKey` 区分 `dataStamp`；同参同日仍命中主查询缓存（仅重跑轻量新鲜度探针） | ✅ PASS |
| **C07** | 撤权前：会话/运行正常返回原答案（未误隔离）；撤 B 后：新查询按仅 A（total=4、PO01-10=30）；`GET /conversation/{id}` 与会话 `turn.answer` = `ISOLATED_HISTORY_CONTENT`（无 B/80/140）；`GET /agent-runs/{id}` `finalAnswer` 隔离；`/steps` 观测隔离；完全删授权 ⇒ 两读端点 **403** 且无旧正文；复制/导出仍 404 | ✅ PASS |
| **绑定 fail-closed** | 缺 `ORG_CODE` ⇒ `BINDING_MISSING_ORG_KEY`；缺状态键 ⇒ `BINDING_MISSING_STATUS`；来源键一侧缺失 ⇒ `BINDING_MISSING_SOURCE_KEY`（均 422/ValidationError，不猜） | ✅ PASS |
| **UNIT_GROUPING** | 仍未按单位隔离（保留 `BINDING_GAPS`） | ⚠️ 未关闭（登记） |
| **C11** | 术语候选/批准未实现（P1-09 approved=0） | ⛔ 真实阻塞（不在本线） |

## 4. 汇总回归（最终一次串行）

命令：见 §1；套件清单（ONT-06 4 + 新增 unit 1 + 受影响既有单元/集成 31）：

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/unit/test_agent_run_visibility.py \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_procurement_chase_service.py \
  app/tests/unit/test_policy_decision_recorder.py \
  app/tests/unit/test_policy_fingerprint_write_guard.py \
  app/tests/unit/test_procurement_copilot_conversation.py \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/integration/test_pending_delivery_summary_api.py \
  app/tests/integration/test_procurement_copilot_api.py \
  app/tests/integration/test_copilot_reuse_data_stamp.py \
  app/tests/integration/test_seed_procurement_bindings_api.py \
  app/tests/integration/test_procurement_chase_api.py \
  app/tests/integration/test_procurement_chase_numbering_api.py \
  app/tests/integration/test_procurement_chase_supplier_name_api.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_l0_entry_guards.py \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py \
  app/tests/integration/test_agent_runs_api.py \
  app/tests/integration/test_agent_runs_api_list.py \
  app/tests/integration/test_agent_runs_api_read_acl.py \
  app/tests/integration/test_agent_runs_api_steps.py \
  app/tests/integration/test_agent_runs_api_resume.py \
  app/tests/integration/test_agent_runs_api_cancel.py \
  app/tests/integration/test_agent_runs_api_create.py \
  app/tests/integration/test_agent_runs_api_history_audit.py \
  app/tests/integration/test_agent_orchestration_acceptance.py \
  app/tests/integration/test_agent_orchestration_runner_recovery.py \
  app/tests/integration/test_agent_orchestration_runner_recovery_pause.py \
  app/tests/integration/test_p103_dependency_contract.py
```

结果：**320 passed, 1 warning in 322.89s (0:05:22)**，退出码 **0**（`/tmp/v14_gapfix_final_regression.log`）。
> 说明：本轮 320 项在 SQL 构形拆分（`53202650`）前完成；拆分仅移动纯 SQL 构形/导入
> 路径与可见性辅助去重，行为不变。拆分后另跑定向回归：

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py \
  app/tests/unit/test_agent_run_visibility.py \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_agent_tools_procurement.py \
  app/tests/unit/test_procurement_chase_service.py \
  app/tests/unit/test_pending_delivery_ontology_migration.py \
  app/tests/integration/test_pending_delivery_summary_api.py \
  app/tests/integration/test_seed_procurement_bindings_api.py \
  app/tests/integration/test_procurement_chase_api.py \
  app/tests/integration/test_agent_runs_api_read_acl.py \
  app/tests/integration/test_agent_runs_api_steps.py
```

结果：**120 passed in 81.38s (0:01:21)**，退出码 **0**（`/tmp/v14_gapfix_post_refactor.log`）。

## 5. 静态检查

- `ruff check`（本线新增/修改核心生产文件 + 新增单测）：
  `agent_run_visibility.py` / `pending_delivery_sql.py` / `pending_delivery_query.py` /
  `agent_orchestration_run_service.py` / `agent_orchestration_run_views.py` /
  `data_access_guard.py` / `policy_decision_recorder.py` / `procurement_copilot.py` /
  `procurement_query_utils.py` / `object_instance_query.py` / `procurement_analytics.py` /
  `pending_delivery_rows.py` / `seed_procurement_bindings.py` / `test_agent_run_visibility.py`
  ⇒ **All checks passed**（其余既有测试文件的存量 lint 未在本线扩散）。
- `git diff --check`：无输出。
- 未新增迁移（`alembic head` 保持 `0221`）；未触碰 `config.py` / `main.py` / `_testapp.py`。

## 6. 未执行 / 跳过 / unknown / 边界

- 未执行：生产部署/生产数据验证（禁止；生产数字 **unknown**）；真实 Oracle 连接
  （本机无实例且测试禁止）；前端测试/构建（本线未改前端；本 worktree 未安装
  `node_modules`，复用 ONT-06 前端 37 passed 记录）；P1-08 页面/E2E（未交付）。
- 跳过：本线测试无 `pytest.skip` / `xfail`。
- 替身边界：同 ONT-06（业务源用真实 PG schema `thbi` + `LocalThbiAdapter`，先过真实
  `assertTablesAllowed`；权限/查询引擎未替身）。
- **C07 边界**：执行时策略指纹只在 asset 口径产生（`data_access_guard` 既有口径）；
  legacy 口径沿用 D05/D06 既有边界（无结构化指纹）。ONT-06 夹具为 asset 口径。
- **生产绑定现状**：是否已绑定 `ORG_CODE`/状态/来源属性 **unknown**；查询层在缺失时
  fail-closed（422），种子脚本 `seed_procurement_bindings` 会 fail-fast 暴露缺口。
