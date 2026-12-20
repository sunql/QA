# P1-04 · 取证记录（命令 / 退出码 / 证据路径）

- **日期**：2026-12-20　|　**基线 HEAD**：`e8a82983`（+ 本包提交）
- **工作区**：`.worktrees/v14-p104`（分支 `feat/v14-p1-04`）
- **环境**：
  - PG：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104`（专用空库；alembic `0220 (head)`）
  - Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`（本包**未写入**图谱）
  - Milvus：逻辑库 `MILVUS_TEST_DB_NAME=qa_v14p104`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口** —— 本包不触碰向量/Milvus）
  - 串行锁：`python3 /tmp/qa_pytest_lock.py …`（同机多线共用）
  - 未连接 / 未修改生产库；未部署生产；未调用 LLM / 外部模型

## 0. 环境准备

```bash
cd .worktrees/v14-p104/backend
DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104" \
  .venv/bin/python -m alembic upgrade head     # 退出码 0；末行 "0220 (head)"
DATABASE_URL="$DATABASE_URL" .venv/bin/python -m alembic current   # 0220 (head)
```

## 1. 任务书 §5 起始回归（改动前）

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14p104"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/unit/test_semantic_compiler_bindings.py \
  app/tests/unit/test_semantic_compiler_measures.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_nl2sql_semantic_guard.py \
  app/tests/unit/test_agent_tools_semantic_gate.py
# → 126 tests collected（退出码 0）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/unit/test_semantic_compiler_bindings.py \
  app/tests/unit/test_semantic_compiler_measures.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_nl2sql_semantic_guard.py \
  app/tests/unit/test_agent_tools_semantic_gate.py
# → 126 passed in 64.02s（退出码 0）
```

## 2. 任务书 §5 最终回归（含 `test_v14_p104*.py`）

```bash
cd .worktrees/v14-p104/backend
suites=(app/tests/unit/test_semantic_compiler.py \
        app/tests/unit/test_semantic_compiler_bindings.py \
        app/tests/unit/test_semantic_compiler_measures.py \
        app/tests/unit/test_kpi_sql_compiler.py \
        app/tests/unit/test_nl2sql_semantic_guard.py \
        app/tests/unit/test_agent_tools_semantic_gate.py \
        app/tests/unit/test_v14_p104_contract.py \
        app/tests/unit/test_v14_p104_runtime.py \
        app/tests/integration/test_v14_p104_contract_api.py)
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q "${suites[@]}"
# → 191 tests collected in 1.32s（退出码 0）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly "${suites[@]}"
# → 191 passed in 77.64s（退出码 0）
# 代码重构后最终提交前重跑：191 tests collected in 1.45s → 191 passed in 78.80s（退出码 0）；git diff --check 退出码 0
cd .. && git diff --check      # 退出码 0（无输出）
```

> 代码重构（文件/函数拆分为 ≤800 / <50 行）后，本包新增三套件定向复跑见 §2.1（65 passed，退出码 0）；
> 受影响旧套件（126 例）未被重构改动，见 §1 / §4。

### 2.1 重构后复跑（新增文件定向）

```bash
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p104_contract.py \
  app/tests/unit/test_v14_p104_runtime.py \
  app/tests/integration/test_v14_p104_contract_api.py
# → 65 passed in 29.98s（退出码 0）  [50 unit contract + 7 unit runtime + 8 integration]
```

## 3. 本包新增测试

| 套件 | 节点数 | 结果 | 退出码 |
|---|---|---|---|
| `app/tests/unit/test_v14_p104_contract.py` | 50 | 50 passed | 0 |
| `app/tests/unit/test_v14_p104_runtime.py` | 7 | 7 passed | 0 |
| `app/tests/integration/test_v14_p104_contract_api.py` | 8 | 8 passed | 0 |

### 3.1 验收矩阵 → 真实测试节点

| 编号 | 测试节点 |
|---|---|
| C01 | `unit/test_v14_p104_contract.py::test_c01_valid_input_compiles_all_contract_fields`、`::test_c01_inherited_property_and_instance_ref_row_key`、`::test_c01_months_back_uses_left_closed_right_open_window`、`::test_c01_manifest_sample_is_valid_v2`；`integration/test_v14_p104_contract_api.py::test_c01_valid_request_compiles_from_published_release` |
| C02 | `unit/test_v14_p104_contract.py::test_c02_illegal_association_and_input_fail_closed`（参数化）、`::test_c02_object_not_found`、`::test_c02_object_not_queryable_when_domain_disabled_or_no_source_table`、`::test_c02_property_not_bound_when_missing_from_source_binding`、`::test_c02_instance_key_ambiguous_when_binding_lacks_org_key`、`::test_c02_source_not_bound_when_no_binding`、`::test_c02_request_dto_rejects_arbitrary_sql_and_forged_authority_fields`、`::test_c02_source_narrowing_accepts_server_allowed_source_and_normalizes`、`::test_c02_unrelated_object_allowed_for_its_own_metric`；`integration/test_v14_p104_contract_api.py::test_c02_illegal_association_and_arbitrary_sql_rejected` |
| C03 | `unit/test_v14_p104_contract.py::test_c03_org_outside_actor_departments_is_forbidden`、`::test_c03_actor_without_departments_is_forbidden`、`::test_c03_instance_ref_org_outside_actor_scope_is_forbidden`、`::test_c03_subject_without_user_id_is_rejected`、`::test_c03_admin_can_narrow_to_any_org_but_request_is_echoed`、`::test_c03_role_override_in_request_never_changes_scope`；`integration/test_v14_p104_contract_api.py::test_c03_unauthorized_object_org_and_column_fail_closed` |
| C04 | `unit/test_v14_p104_contract.py::test_c04_same_input_compiles_identically`、`::test_c04_explicit_window_hash_independent_of_today`、`::test_c04_semantic_change_changes_query_hash`；`unit/test_v14_p104_runtime.py::test_c04_c06_kpi_sql_compile_is_deterministic_and_read_only`；`integration/test_v14_p104_contract_api.py::test_c06_postgresql_real_execution_of_compiled_kpi_sql` |
| C05 | `unit/test_v14_p104_contract.py::test_c05_inactive_release_refused`（DRAFT/VALIDATED/ARCHIVED）、`::test_c05_release_domain_mismatch_refused`、`::test_c05_global_release_serves_any_domain`；`integration/test_v14_p104_contract_api.py::test_c05_unpublished_and_inactive_releases_refused` |
| C06 | `unit/test_v14_p104_runtime.py::test_c04_c06_kpi_sql_compile_is_deterministic_and_read_only`、`::test_c06_dialect_compilation_differs_as_expected`；`integration/test_v14_p104_contract_api.py::test_c06_postgresql_real_execution_of_compiled_kpi_sql` |
| C07 | `unit/test_v14_p104_runtime.py::test_c07_multistep_plan_step_ids_align_with_execution_context`、`::test_c07_both_multistep_entrypoints_wire_step_scope_and_dependency`；`integration/test_v14_p104_contract_api.py::test_c07_multistep_persisted_steps_align_with_execution_context` |
| C08 | `integration/test_v14_p104_contract_api.py::test_c08_forged_headers_and_datasource_override_rejected` |

### 3.2 回退演练节点

| 节点 | 断言 |
|---|---|
| `integration/test_v14_p104_contract_api.py::test_rollback_switch_off_hides_c4_routes_and_keeps_release_api` | `ENABLE_SEMANTIC_QUERY=false` ⇒ C4 路由 404；`ENABLE_SEMANTIC_RELEASE=true` ⇒ `GET /api/v1/semantic/releases` 仍 200 |
| `unit/test_feature_flags_two_state.py::test_开关关闭时整组路由不注册` / `test_开关打开时整组路由注册`（`ENABLE_SEMANTIC_QUERY`） | 两态路由表登记 |

## 4. 受影响旧套件（回归）

```bash
# 4.1 起始 6 套件 + 新增 2 单测 + 开关两态 + D09 启动校验
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_v14_d09_startup_validation.py \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/unit/test_semantic_compiler_bindings.py \
  app/tests/unit/test_semantic_compiler_measures.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_nl2sql_semantic_guard.py \
  app/tests/unit/test_agent_tools_semantic_gate.py \
  app/tests/unit/test_v14_p104_contract.py \
  app/tests/unit/test_v14_p104_runtime.py
# → 216 passed in 93.99s（退出码 0）

# 4.2 路由鉴权守卫 + 新集成套件
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_route_auth_guard.py \
  app/tests/integration/test_v14_p104_contract_api.py
# → 12 passed in 11.67s（退出码 0）
```

## 5. 迁移

- `alembic current` = `0220 (head)`；本包**零迁移**（无新增表/列/索引；旧数据兼容见 `design.md` D7）。
- `test_check_schema_drift.py` 等未因本包改动（未改 ORM 模型）。

## 6. 跳过 / 阻塞 / 未知（诚实登记）

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| 正式验收：Oracle / MySQL / PG 三方言对照 | **待验（unknown）** | 本机无 Oracle / MySQL 实例；PG 已实测（C06）。仅编译级差异单测（PG/Oracle/MySQL）；获得实例后按 `C4-contract.md` 方言与 `kpi_sql_compiler` 实跑 |
| 正式验收：标准语义识别 ≥95% | **待验（unknown）** | 以 G1/G2 验证版本为基线；G1/G2 **未签署** ⇒ 不执行、不写 0、不替代签署、不计入 G3 |
| G3 300 题回放 / P1-09 题库 | **未执行** | 属 P1-09 联合回放；本包只交 C4 与语义版本标识 |
| ONT-04 / ONT-05 / P1-08 / ONT-06 联调 | **未执行** | 消费方并行线尚未接入本契约；本包交契约 + 服务入口 + 样例 |
| 生产冒烟 / docker compose | **未执行** | 本包不部署生产；开关默认关 |
| 全量 unit / 全量覆盖率 | **未执行** | 仓库全量 unit 本地会挂（`测试规范.md`）；覆盖率门禁由 CI 分片给出（≥80% 门槛不变）；本包未跑全量覆盖率 |
| Neo4j / Milvus 真实读写 | **不涉及** | 本包不触碰图谱/向量；Neo4j 仅环境隔离；Milvus 用死端口 |

## 7. 依赖与替身说明

- 数据库：真实 PostgreSQL（`qa_metadata_test_v14p104`，Alembic `upgrade head` 建表，真实行）。
- API：完整链路（`buildTestApp` + `AsyncClient`/`ASGITransport`，路由/依赖/异常处理）。
- 外部服务：LLM 未调用（C4 编译无 LLM）；业务库未连接（C4 编译仅读元数据库 + 调
  `assertTablesAllowed` 判定权限，不执行 SQL；C06 真实 PG 执行使用测试库临时表
  `CREATE TEMP TABLE "c4_pg_probe"`，不持久化）。
- 依赖版本：`uv` 锁文件既有依赖（未新增依赖）；`alembic 0220`。

## 8. 证据文件路径

| 路径 | 内容 |
|---|---|
| `Harness/changes/2026-12-20-v14-p104/baseline.md` | HEAD / 起始回归 / 复用判断 / 缺口 |
| `Harness/changes/2026-12-20-v14-p104/design.md` | 候选方案 / 配置 / 迁移 / 安全 |
| `Harness/changes/2026-12-20-v14-p104/tasks.md` | T01–T06 / C01–C08 对照 |
| `Harness/changes/2026-12-20-v14-p104/rollback.md` | 回退方案与恢复对账 |
| `Harness/changes/2026-12-20-v14-p104/summary.md` | 变更 SSOT + 交接结论 |
| `Harness/changes/2026-12-20-v14-p104/C4-contract.md` | **专项**：C4 契约冻结文档 |
| `Harness/changes/2026-12-20-v14-p104/semantic-compiler-map.md` | **专项**：现状映射 + 同权对照 + 复跑命令 |
| `Harness/changes/2026-12-20-v14-p104/deliverables/c4-query-sample.json` | 脱敏 C4 响应样例（含语义版本标识） |
| `Harness/changes/2026-12-20-v14-p104/deliverables/semantic-version-sample.json` | 语义版本标识样例（给 ONT-05 / P1-08 / ONT-06） |

## 9. CI 基线声明

⚠️ **需重算 CI 基线**：本包新增 1 个 integration 测试文件
`backend/app/tests/integration/test_v14_p104_contract_api.py` ⇒ 合并后按
`Harness/rules/测试规范.md` 在当批全部合入后统一重算 `baseline.csv`（integration 分片按
排序后下标 mod 4 切分）。新增 unit 文件 2 个（路径哈希分片，不轮转，无需重算）。

---

## 合并注记（2026-12-20 · 变基到含 #267 P1-10 / #263 ONT-04 的 main 后）

- 与 #263（ONT-04）在 `backend/app/main.py`、`backend/app/tests/_testapp.py`、
  `backend/app/tests/unit/test_feature_flags_two_state.py` 三处冲突（两边各新增一块
  独立开关路由挂载 / 两态表条目）⇒ **双方保留**：
  - `main.py` / `_testapp.py`：`ENABLE_OBJECT_KNOWLEDGE`（ONT-04）与
    `ENABLE_SEMANTIC_QUERY`（P1-04）两个条件挂载块共存，各带同款依赖；
  - 两态表：`ENABLE_OBJECT_KNOWLEDGE` 与 `ENABLE_SEMANTIC_QUERY` 两条 `_ROUTE_GATES` 共存。
- 变基后复跑：`test_feature_flags_two_state.py` + `test_v14_p104_contract.py` +
  `test_v14_p104_runtime.py` + `test_v14_p104_contract_api.py` +
  `test_route_auth_guard.py` + `test_app_wiring.py` + `test_v14_d09_route_dedup.py`
  ⇒ **101 passed**（57.02s，exit 0）。

---

## 合并注记 2（2026-12-20 · 变基到含 #264 ONT-05 的 main 后）

- 与 #264（ONT-05）在 `backend/app/main.py`、`backend/app/tests/_testapp.py`、
  `backend/app/tests/unit/test_feature_flags_two_state.py` 冲突 ⇒ **双方保留**：
  `ENABLE_ONTOLOGY_ACTIONS` 与 `ENABLE_SEMANTIC_QUERY` 两个条件挂载块 / 两态表条目共存。
- 变基后复跑：`test_feature_flags_two_state.py` + `test_v14_p104_contract.py` +
  `test_v14_p104_runtime.py` + `test_v14_p104_contract_api.py` +
  `test_route_auth_guard.py` + `test_app_wiring.py` + `test_v14_d09_route_dedup.py`
  ⇒ **103 passed**（65.99s，exit 0）。
