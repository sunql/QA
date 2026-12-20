# P1-04 · 基线与复用判断（V1.4 第四批「运行态语义编译」）

- **日期**：2026-12-20
- **工作区**：`.worktrees/v14-p104`（分支 `feat/v14-p1-04`）
- **任务书标注基线**：`e8a82983`（2026-12-20 第四次重算 CI 基线）
- **实际 HEAD（开工时）**：`e8a8298301be29fd4fbf1c3295aef86f519e5372` —— 与任务书一致
- **迁移 head**：`0220 (head)`（A03）；本包**零迁移**
- **上游已合入**（直接复用，未重造）：A02（#260 P1-01 接口）、A03（#261 结论↔证据）、
  D03（#262 本体卡片）、ONT-03（发布基线 `semantic_release.base_release_id` / 迁移 0219）、
  D01（P0-01）、P1-05、D08 等。

---

## 1. 基线核对（开工前）

```bash
cd .worktrees/v14-p104
git status --short --branch          # ## feat/v14-p1-04 ... clean
git rev-parse HEAD                    # e8a8298301be29fd4fbf1c3295aef86f519e5372
cd backend
DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104 \
  .venv/bin/python -m alembic upgrade head   # 退出码 0，末行 "0220 (head)"
```

**任务书 §5 起始回归（改动前逐字执行）**：

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v14p104" \
MILVUS_URI="http://127.0.0.1:19531" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/unit/test_semantic_compiler_bindings.py \
  app/tests/unit/test_semantic_compiler_measures.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_nl2sql_semantic_guard.py \
  app/tests/unit/test_agent_tools_semantic_gate.py
# 收集：126 tests collected（退出码 0）
# 执行：126 passed in 64.02s（退出码 0）
```

---

## 2. 复用判断（现状核查结论）

| 组件 | 位置（HEAD `e8a82983`） | 调用者（生产） | 测试节点 | 复用结论 |
|---|---|---|---|---|
| 语义清单编译（纯核心 + 薄加载） | `backend/app/services/semantic_compiler.py:73 compileFromRows` / `:193 compileManifest` + `semantic_compiler_sections.py` + `semantic_compiler_bindings.py` | `discovery_diff_service.py:61`、`semantic_release_support.py:145` | `test_semantic_compiler.py` / `test_semantic_compiler_bindings.py` / `test_semantic_compiler_measures.py` | **复用**：C4 以发布快照 manifest 为唯一语义事实源，不重写编译器 |
| 语义发布 / Registry（ACTIVE 快照） | `semantic_registry_service.py:140 getActive` / `:169 getById` / `:328 verifySnapshotIntegrity`；`semantic_release_service.py:165/215/415/465/616/636` | 知识 Facade / Chat / Agent / 语义发布 API | `test_semantic_release_service.py` / `test_semantic_release_api.py` / `test_semantic_registry_service.py` | **复用**：C4 只通过 `semantic_version_ref` 读 ACTIVE / 钉住发布；不直读治理表 |
| 发布校验（闸门 + 契约 + 设计码 + 基线/影响） | `semantic_release_checks.py` / `semantic_release_design_checks.py` / `semantic_release_domain_checks.py` / `semantic_release_baseline.py` | `semantic_release_service.markValidated/activate` | `test_semantic_release_checks.py` / `..._design_checks.py` / `..._domain_checks.py` / `test_v14_ont03_*.py` | **复用**：C4 集成用例经真实 `createDraftFromManifest → markValidated → activate` 发布快照 |
| 确定性 KPI SQL 编译 | `kpi_sql_compiler.py:475 compileMetricSql` / `:653 loadAndCompileMetricSql` | `chat_service.py:2089` | `test_kpi_sql_compiler.py` | **复用**：C04/C06 只补确定性与 PG 实测；`compiled_*` 原因码不变 |
| 语义守卫（占比分母 / 标识符） | `nl2sql_semantic_guard.py:158 findShareDenominatorIssues` / `:216 checkShareInvariants` / `:285 shareAmbiguityWarning` / `:318/:335` | `chat_service.py:955`、`chat_stream_query.py:460`、`chat_usage.py:222`、`nl2sql_service.py:866` | `test_nl2sql_semantic_guard.py` | **复用**：C06 断言编译 SQL 过只读守卫与 L1 守卫；未改守卫 |
| SQL Guard 只读校验 | `backend/app/infrastructure/business_db_pool.py:175 _assert_read_only` / `:582/:669 execute_read_only`；`data_access_guard.py:132 assertTablesAllowed`；`data_permission_resolver.py:189 resolveAssetDecision` | 所有业务查询执行点 | `test_route_auth_guard.py` / `test_table_acl_end_to_end.py` / `test_p0_01_acceptance.py` | **复用**：C4 运行态编译调用 `assertTablesAllowed` 做表/列/脱敏判定；C03 以真实 PG 资产授权验证 |
| 方言注册表 | `nl2sql_dialects.py:164 DialectRegistry` / `:586 checkSqlDialect` / `:682 resolveDialect` | NL2SQL / 采购工具 | `test_nl2sql_dialects*.py`（既有） | **复用**：C06 只核对 PG 实测（真实 PG 执行）；Oracle/MySQL 无实例 ⇒ 待验 |
| 多步计划 / 步骤号 / 执行号 | `execution_context.py:253 stepExecutionScope`；`multi_step_persist_hooks.py:49 stepDependencyId`；`chat_multistep.py:914` / `chat_stream_multistep.py:419` | Chat 同步/流式多步 | `test_v13_a02_execution_context.py` / `test_v14_a03_binding_pipeline.py` / **本包新增** `test_v14_p104_runtime.py` + 集成 C07 | **复用 + 仅补测**：既有接线已存在；本包补「每步可定位 + 与 A02 执行号一致」的断言，不改生产逻辑 |
| 业务对象访问判定 | `object_workbench_access.py:127 resolveObjectTableAccess` | ONT-04 实例页 | `test_v14_ont04_*.py`（并行线） | **复用**：C4 对象级授权判定调用它 |
| 知识 Facade 发布面（参考，不复用降级） | `knowledge/release_context.py:60 resolveKnowledgeRelease` | 知识四路 | `test_semantic_release_api.py` | **不复用其降级语义**：知识路径降级为空结果；C4 必须 fail-closed（未发布 ⇒ 409） |

---

## 3. 已复现的缺口（本包实际修改范围）

| # | 缺口（可复现） | 最小修改 |
|---|---|---|
| G-1 | **没有 C4 受控查询契约**：对象 code / 受控条件 / 维度 / 指标 / 粒度 / 时间 / 分页 / 实例引用的结构化输入与规范化输出不存在（ONT-04 只能自建 legacy 查询并在响应里标 `c4.available=false`） | 新增 `controlled_query_schemas.py` + 纯编译三件套（`controlled_query_manifest/validation/compiler`） |
| G-2 | **没有统一的「语义版本标识」解析入口**：下游各自编版本号（e.g. ONT-05 `"ONT05-SANDBOX-V1"`）或直接 `semanticVersion=null` | 新增 `domain/semantic_version.py` + `semantic_version_ref.py`（复用 ONT-03 发布行 + `base_release_id`，ACTIVE 裁决） |
| G-3 | **未发布 / 非 ACTIVE 版本没有运行态拒绝入口**：Registry 只提供 `getActive/getById`，`getById` 可直接读草稿/归档；C05 需要稳定原因码 | `resolveSemanticRelease` 强制 ACTIVE + 域校验 + 完整性错误 → 503；稳定 `c4_release_*` |
| G-4 | **受控查询没有「对象/列权限 + 脱敏属性回填」接线**：C4 请求若直接透传会绕过列允许集 / 脱敏 | `runtime_semantic_compiler` 调 `resolveObjectTableAccess` + `assertTablesAllowed`，越权 fail-closed（403 `c4_object_forbidden` / `c4_column_forbidden`）；脱敏列映射回语义属性名 `maskedProperties` |
| G-5 | **无权进入运行态查询的 API 面**：无 `ENABLE_SEMANTIC_QUERY` 开关与 `semantic/query` 路由（无法验证 C08「直接 API 绕过浏览器」与回退） | 新增只读 `POST /api/v1/semantic/query/plan` + 独立开关（默认关）+ 两态登记 |

**未复现缺口（不改）**：`semantic_compiler` 编译口径、`kpi_sql_compiler` 方言/聚合口径、
`nl2sql_semantic_guard` 守卫算法、多步 `stepExecutionScope` 接线、发布状态机与校验项、
`business_db_pool` 只读校验、`data_access_guard` 策略注入。

---

## 4. 明确未复用 / 未替代（避免误以为已覆盖）

- **G1 / G2 签署**：未替代；正式验收（Oracle/MySQL/PG 对照、标准语义识别 ≥95%）**以 G1/G2
  验证版本为基线**（当前未签署）⇒ 本包标注真实阻塞，不写 0。
- **Oracle / MySQL 实例**：本机无实例 ⇒ 只做编译级方言差异（单测）与如实登记待验。
- **采购真实业务库 / 生产环境**：未连生产、未部署生产、未触发外发 / 催交 / ERP 写回。
- **ONT-04 的实际消费接线**：ONT-04 并行线尚未消费本契约（其当前以 legacy 口径运行并标
  `c4.available=false`）⇒ 本包只交契约、样例与可调用的服务入口，联调归 ONT-04 / 第六批。
- **C3 影响面 / P1-05 关联**：归 P1-05 / ONT-03，未在本包重造。
