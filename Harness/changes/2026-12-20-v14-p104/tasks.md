# P1-04 · 任务对照表（Harness V1.4 · 第四批）

- **日期**：2026-12-20　|　**工作区**：`.worktrees/v14-p104`（分支 `feat/v14-p1-04`）
- **基线**：`e8a82983`（与任务书一致；见 `baseline.md`）
- **任务书**：`docs/1211/1214/QA_Batch4_Harness_V1.4/P1-04_运行态语义编译_Harness_V1.4.md`
- **登记口径**：**【复用】** 已有等价实现且证据有效 ／ **【复验】** 有实现但证据不足本轮补跑 ／
  **【补测】** 实现存在但覆盖不足只加测试 ／ **【缺口·最小修改】** 已复现缺口才改 ／ **【真实阻塞】** 环境或前置未备。
- 数字未知一律写 `unknown`，不写 0。

---

## 一、任务清单（T01～T06）

| 项 | 登记 | 结论与证据 |
|---|---|---|
| **T01** 现状核查、复现与路径登记 | 【复用】+【复验】 | 逐路径列文件/符号/调用者/测试节点/复用结论见 `baseline.md` §2 + `semantic-compiler-map.md`（HEAD `e8a82983`，行号逐一核对）。起始回归 126 passed（退出码 0）。未重写 `semantic_compiler` / `kpi_sql_compiler` / `nl2sql_semantic_guard` |
| **T02** 冻结 C4 受控查询契约与语义版本标识 | 【缺口·最小修改】 | 新增 `C4-contract.md`（输入输出/原因码/版本标识/分页·粒度·时间语义/与 C5 边界）+ 契约 DTO（`controlled_query_schemas.py`）+ 纯编译器 + 语义版本解析（`semantic_version_ref.py`，复用 ONT-03 发布版本 + `base_release_id`）。契约测试：`test_v14_p104_contract.py`（C01/C02/C03/C04/C05）+ `test_v14_p104_runtime.py`（C06/C07）+ 集成 `test_v14_p104_contract_api.py`。**零迁移**（唯一 head `0220`）。下游消费样例：`deliverables/c4-query-sample.json`、`semantic-version-sample.json` |
| **T03** 对象/指标/维度/条件解析 + 发布语义校验 | 【复用】+【缺口·最小修改】 | 复用 `compileManifest` / `compileFromRows` 产物（v2 manifest）为唯一语义事实源；复用 ONT-03 发布校验与发布流程（集成测试经 `createDraftFromManifest → markValidated → activate` 真实发布快照后编译）；**只补已复现缺口**：对象/属性/维度/指标/粒度/时间/分页/实例键解析与稳定原因码（G-1..G-3，见 `baseline.md` §3）。未发布/非 ACTIVE 拒绝（409/404）；`c4_property_not_in_class` / `c4_metric_class_mismatch` 等稳定码；解析逻辑纯函数可单测。证据：C01/C02/C05 + 单测 57 passed |
| **T04** 确定性 KPI 编译 + 受控 NL2SQL + 方言适配 | 【复用】+【补测】 | 复用 `kpi_sql_compiler`（`compileMetricSql` 确定性 SQL）与 `nl2sql_semantic_guard`（`findShareDenominatorIssues` / `checkShareInvariants`）未改算法；复用 `business_db_pool._assert_read_only` 只读校验与 `data_access_guard.assertTablesAllowed` 表/列/脱敏判定。**补测**：`test_v14_p104_runtime.py::test_c04_c06_kpi_sql_compile_is_deterministic_and_read_only`（重复编译 SQL 一致 + 只读 + 分母守卫）、`test_c06_dialect_compilation_differs_as_expected`（PG/Oracle/MySQL 编译级；未知方言 fail-closed）；集成 `test_c06_postgresql_real_execution_of_compiled_kpi_sql`（真实 PG 执行）。**Oracle/MySQL 无实例 ⇒ 待验**（C06 如实登记，不写 0） |
| **T05** 多步骤计划 | 【复用】+【补测】 | 复用 A02 `ExecutionContext` / `stepExecutionScope`（`execution_context.py:253`）+ `stepDependencyId`（`multi_step_persist_hooks.py:49`）+ `chat_multistep.py:914` / `chat_stream_multistep.py:419` 接线（A02/A03 既有，未改生产逻辑）。**补测**：`test_v14_p104_runtime.py::test_c07_multistep_plan_step_ids_align_with_execution_context`（步骤号稳定、执行号不变）+ `test_c07_both_multistep_entrypoints_wire_step_scope_and_dependency`（AST 确认两条入口调用 `stepDependencyId/stepDependencyScope/stepExecutionScope` 且受开关守卫）+ 集成 `test_c07_multistep_persisted_steps_align_with_execution_context`（真实 PG `multi_step_run/step` 行与步骤号对齐）。**与 A02 契约不冲突**（执行号跨步不变、重试复用同号） |
| **T06** 回归验收与交接归档 | 【复验】+【真实阻塞】 | 起始回归 + 本包新增 + 受影响旧套件命令/退出码见 `verification.md`；归档六件套 + 专项 + 样例齐备（`summary.md` §交接）。**正式验收真实阻塞**：① G1/G2 未签署 ⇒ 标准语义识别 ≥95% / 真实批准题基线 **未测（unknown）**；② 无 Oracle/MySQL 实例 ⇒ 方言实测待验；③ G3 300 题回放属 P1-09 联合回放，未在本包执行。未替代签署、未把模拟结果计入 G3 |

---

## 二、验收矩阵（任务书 §4）

| 编号 | 期望 | 判定 | 证据（测试节点） |
|---|---|---|---|
| **P1-04.C01** | 合法语义输入 → 通过发布语义编译，输出契约字段齐全（粒度/时间/版本） | **PASS（本包范围；下游 UI 联调待 ONT-04）** | 单测 `test_v14_p104_contract.py::test_c01_valid_input_compiles_all_contract_fields` / `test_c01_manifest_sample_is_valid_v2` / `test_c01_inherited_property_and_instance_ref_row_key` / `test_c01_months_back_uses_left_closed_right_open_window`；集成 `test_v14_p104_contract_api.py::test_c01_valid_request_compiles_from_published_release`（经 ONT-03 真实发布流程 + 完整 API 链路） |
| **P1-04.C02** | 非法关联（类/属性/指标不匹配）→ fail-closed，稳定原因码，不返回猜测结果 | **PASS** | 单测 `...::test_c02_illegal_association_and_input_fail_closed`（参数化 26 例：属性/维度/指标/条件/粒度/时间/分页/实例键/来源）+ `test_c02_object_not_found` / `test_c02_property_not_bound_when_missing_from_source_binding` / `test_c02_instance_key_ambiguous_when_binding_lacks_org_key` / `test_c02_source_not_bound_when_no_binding` / `test_c02_request_dto_rejects_arbitrary_sql_and_forged_authority_fields` / `test_c02_unrelated_object_allowed_for_its_own_metric`；集成 `...::test_c02_illegal_association_and_arbitrary_sql_rejected`（HTTP 422 + `details.code`，无 `queryHash`/`rows`） |
| **P1-04.C03** | 越权查询（无权列/对象/组织）→ 执行层拒绝；不泄露受限列或可反推汇总 | **PASS（C4 编译/守卫层）** | 单测 `...::test_c03_org_outside_actor_departments_is_forbidden` / `test_c03_actor_without_departments_is_forbidden` / `test_c03_instance_ref_org_outside_actor_scope_is_forbidden` / `test_c03_subject_without_user_id_is_rejected` / `test_c03_admin_can_narrow_to_any_org_but_request_is_echoed` / `test_c03_role_override_in_request_never_changes_scope`；集成 `...::test_c03_unauthorized_object_org_and_column_fail_closed`（真实 PG 资产授权：对象 403 / 组织 403 / 无权列 403 且不回显列名与值 / 脱敏列回填 `maskedProperties`；响应无计划字段） |
| **P1-04.C04** | 同一语义输入重复编译 → 确定性：SQL/结果摘要一致（不含易变时间） | **PASS** | 单测 `...::test_c04_same_input_compiles_identically` / `test_c04_explicit_window_hash_independent_of_today` / `test_c04_semantic_change_changes_query_hash`；`test_v14_p104_runtime.py::test_c04_c06_kpi_sql_compile_is_deterministic_and_read_only`（KPI SQL 逐字一致）；集成 `test_c06_postgresql_real_execution_of_compiled_kpi_sql`（PG 重复编译 SQL 一致） |
| **P1-04.C05** | 未发布/已失效语义版本 → 不进入运行态编译（按发布版本裁决） | **PASS** | 单测 `...::test_c05_inactive_release_refused`（DRAFT/VALIDATED/ARCHIVED 三态）/ `test_c05_release_domain_mismatch_refused` / `test_c05_global_release_serves_any_domain`；集成 `...::test_c05_unpublished_and_inactive_releases_refused`（真实 PG：无 ACTIVE→409；钉 DRAFT→409；不存在→404；激活 v1→200；归档后默认→409，钉归档→409；releaseId/version 不一致→409） |
| **P1-04.C06** | 方言适配（PostgreSQL 实测；Oracle/MySQL 无实例） | **PG 实测 PASS；Oracle/MySQL 待验（阻塞登记）** | PG 实测：集成 `...::test_c06_postgresql_real_execution_of_compiled_kpi_sql`（真实 PG 临时表执行 `SELECT SUM("OPEN_QTY") ...` 得 30）；编译级差异：单测 `test_c06_dialect_compilation_differs_as_expected`（PG 双引号 / MySQL 反引号 / Oracle 双引号 / 未知方言 fail-closed）；时间口径当前仅 Oracle 可渲染，PG/MySQL 待验。**Oracle/MySQL 实例不存在 ⇒ 真实对照 unknown** |
| **P1-04.C07** | 多步计划 + 步骤号/执行号 → 每步可定位、与 A02 上下文一致 | **PASS** | 单测 `test_v14_p104_runtime.py::test_c07_multistep_plan_step_ids_align_with_execution_context` / `test_c07_both_multistep_entrypoints_wire_step_scope_and_dependency`；集成 `...::test_c07_multistep_persisted_steps_align_with_execution_context`（真实 PG 落 `multi_step_run/step`，每数据步 `step_id == multi_step_step.id`，执行号恒 `run.id`，汇总步计入 `total_steps`） |
| **P1-04.C08** | 直接 API 绕过浏览器（伪造角色/组织/数据源）→ 服务端确定身份与来源，拒绝前端覆盖数据源 | **PASS** | 集成 `...::test_c08_forged_headers_and_datasource_override_rejected`：伪造 `X-User-Roles: admin` / `X-User-Departments: B` 仍按 DB 用户（org A / user 角色）判定；请求 B 组织 403 `c4_org_forbidden`；body 塞 `roles`/`userId`/`datasourceId` → 422；覆盖 `source` → 422 `c4_source_not_allowed`；响应不含凭据/主机 |

---

## 三、变更文件清单

**新增（生产）**：
- `backend/app/domain/controlled_query_schemas.py`（C4 DTO / 稳定原因码 / 错误类型）
- `backend/app/domain/semantic_version.py`（语义版本标识 dataclass）
- `backend/app/services/controlled_query_compiler.py`（纯编译入口）
- `backend/app/services/controlled_query_manifest.py`（manifest 解析 / 条件校验）
- `backend/app/services/controlled_query_validation.py`（指标 / 粒度 / 时间 / 分页 / 实例键）
- `backend/app/services/runtime_semantic_compiler.py`（运行态加载 + 授权接线）
- `backend/app/services/semantic_version_ref.py`（ACTIVE / 钉住发布解析）
- `backend/app/api/v1/semantic_query.py`（只读 `POST /api/v1/semantic/query/plan`）

**修改（生产，最小）**：
- `backend/app/config.py`：新增 `ENABLE_SEMANTIC_QUERY`（默认关）
- `backend/app/main.py` / `backend/app/tests/_testapp.py`：按开关挂载 `semantic/query` 路由
- `backend/app/domain/exceptions.py`：`statusForError` 增加 `ControlledQueryUnavailableError → 503`

**测试**：
- `backend/app/tests/_v14_p104_support.py`（共享 manifest 夹具，非 `test_` 前缀）
- `backend/app/tests/unit/test_v14_p104_contract.py`（C01–C05 纯逻辑）
- `backend/app/tests/unit/test_v14_p104_runtime.py`（C04/C06/C07 纯逻辑）
- `backend/app/tests/integration/test_v14_p104_contract_api.py`（**新增 integration 文件 1 个 ⇒ 需重算 CI 基线**）
- `backend/app/tests/unit/test_feature_flags_two_state.py`（登记 `ENABLE_SEMANTIC_QUERY` 两态）

**归档**：`Harness/changes/2026-12-20-v14-p104/` 六件套 + `C4-contract.md` + `semantic-compiler-map.md` + `deliverables/*`。

> ⚠️ **需重算 CI 基线**：新增 1 个 integration 测试文件
> `backend/app/tests/integration/test_v14_p104_contract_api.py` ⇒ 合并后按
> `Harness/rules/测试规范.md`「新增 integration 测试文件 ⇒ 合并后必须重算 CI 基线」统一重算
> `baseline.csv`（unit 文件是路径哈希分片，不轮转，无需重算；本批新增 unit 文件 2 个）。
