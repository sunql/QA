# 语义编译现状映射（P1-04.T01 专项）

- **基线**：`e8a82983`（行号以基线为准；本包新增文件行号以本包提交为准）
- **口径**：每条路径给出 文件 / 符号 / 调用者 / 测试节点 / 复用结论。
- **登记**：复用 = 已有等价实现且证据有效；补测 = 实现存在只补测试；缺口 = 本包最小修改。

## 1. 语义清单编译（manifest）

| 文件 | 符号（基线行号） | 生产调用者 | 测试节点 | 结论 |
|---|---|---|---|---|
| `backend/app/services/semantic_compiler.py` | `compileFromRows:73`、`compileManifest:193`、`_buildIndexes:154`、`_compileJoins:311` | `discovery_diff_service.py:61`、`semantic_release_support.py:145` | `unit/test_semantic_compiler.py` | **复用**（C4 消费其 v2 manifest；未改） |
| `backend/app/services/semantic_compiler_sections.py` | `compileMetrics:43`、`compileKpis:169`、`compileBusinessObjects:244`、`compileDomains:230`、`resolveMeasure:131` | 经 `compileFromRows` | `unit/test_semantic_compiler.py` / `test_semantic_compiler_measures.py` | **复用** |
| `backend/app/services/semantic_compiler_bindings.py` | `compileSourceBindings:68`、`isPublishableBinding:112` | 经 `compileFromRows` | `unit/test_semantic_compiler_bindings.py` | **复用**（C4 读 `sourceBindings` 选集来源；候选/失效不进快照） |
| `backend/app/services/semantic_domain_slice.py` | `sliceManifestByDomain:172`、`sliceManifestForRelease:270`、`sliceManifestToDomain:375` | `semantic_release_support` / 知识切片 | `unit/test_semantic_domain_slice.py`（既有） | **复用**（域发布切片；C4 校验发布域与对象域一致） |

## 2. 语义发布 / 版本标识

| 文件 | 符号（基线行号） | 生产调用者 | 测试节点 | 结论 |
|---|---|---|---|---|
| `backend/app/services/semantic_registry_service.py` | `SemanticRegistry.getActive:140` / `getById:169` / `listReleases:180`、`verifySnapshotIntegrity:328`、`semanticRegistry:352` | 知识 Facade、Chat、Agent、语义发布 API、**新增** `semantic_version_ref` | `integration/test_semantic_registry_service.py` | **复用**（完整性校验 / 快照缓存） |
| `backend/app/services/semantic_release_service.py` | `createDraft:165`、`createDraftFromManifest:215`、`markValidated:415`、`activate:465`、`archive:616`、`rollback:636` | 语义发布 API、发现提案发布、**本包集成夹具** | `integration/test_semantic_release_service.py` / `test_semantic_release_api.py` | **复用**（C4 集成经真实发布流程生成 ACTIVE 快照） |
| `backend/app/services/semantic_release_checks.py` / `_design_checks.py` / `_domain_checks.py` | `evaluateManifestChecks:154`、`evaluatePublishChecks:174`、`evaluateDesignChecks:86`、`evaluateDomainChecks:124` | `semantic_release_service` | `unit/test_semantic_release_checks.py` 等 | **复用**（发布校验，未改判据） |
| `backend/app/services/semantic_release_baseline.py` | `decideBaseline:85`、`baselineCheck:110` | `semantic_release_service.activate` | `unit/` + `integration/test_v14_ont03_governance.py` | **复用**（`base_release_id` 口径进入 C4 `semanticBaseReleaseId`） |
| **新增** `backend/app/services/semantic_version_ref.py` | `resolveSemanticRelease:234`、`resolveSemanticVersionRef:280` | `runtime_semantic_compiler`；下游 ONT-05/P1-08/ONT-06 可调用 | `integration/test_v14_p104_contract_api.py::test_c05_*` / C01 | **缺口最小修改**（统一版本标识 + ACTIVE 裁决 + 稳定性错误码） |
| **新增** `backend/app/domain/semantic_version.py` | `SemanticVersionRef`、`semanticVersionRefFromSnapshot` | 上述服务 / C4 | 同上 | **缺口最小修改** |

## 3. 确定性 KPI 编译 + 语义守卫 + 方言 + SQL Guard

| 文件 | 符号（基线行号） | 生产调用者 | 测试节点 | 结论 |
|---|---|---|---|---|
| `backend/app/services/kpi_sql_compiler.py` | `compileMetricSql:475`、`loadAndCompileMetricSql:653`、原因码 `32–47` | `chat_service.py:2089` | `unit/test_kpi_sql_compiler.py` | **复用**（C04/C06 补确定性与 PG 实测；未改） |
| `backend/app/services/nl2sql_semantic_guard.py` | `findShareDenominatorIssues:158`、`checkShareInvariants:216`、`shareAmbiguityWarning:285`、`extractSqlIdentifiers:318`、`measureColumnIdentifiers:335`、`denominatorContractWarning:385` | `chat_service.py:955`、`chat_stream_query.py:460`、`chat_usage.py:222`、`nl2sql_service.py:866` | `unit/test_nl2sql_semantic_guard.py` | **复用**（C06 以编译 SQL 过守卫；未改） |
| `backend/app/services/nl2sql_dialects.py` | `DialectRegistry:164`、`checkSqlDialect:586`、`resolveDialect:682` | NL2SQL / 采购工具 | 既有方言测试 | **复用**（编译级 PG/Oracle/MySQL 差异；Oracle/MySQL 实例待验） |
| `backend/app/infrastructure/business_db_pool.py` | `_assert_read_only:175`、`execute_read_only:582/669` | 所有业务 DB 访问 | `integration/test_table_acl_end_to_end.py` 等 | **复用**（只读守卫；C06 断言编译 SQL 通过） |
| `backend/app/services/data_access_guard.py` | `assertTablesAllowed:132` | `business_db_pool` 两个执行体 | `integration/test_table_acl_end_to_end.py` / `test_p0_01_acceptance.py` | **复用**（C4 运行态编译调用它做表/列/脱敏判定） |
| `backend/app/services/data_permission_resolver.py` | `resolveAssetDecision:189`、`_loadCatalog:470` | `data_access_guard._assertAssetMode`、影响面 | `integration/test_p0_01_acceptance.py` | **复用** |
| `backend/app/services/object_workbench_access.py` | `resolveObjectTableAccess:127` | ONT-04 实例页、**本包** `runtime_semantic_compiler` | `integration/test_v14_ont04_*`（并行线） | **复用**（对象级授权） |
| `backend/app/services/ontology_binding_resolver.py` | `resolveBinding:372` | 采购确定性查询 | `integration/test_ontology_binding_resolver_api.py` | **参考**（C4 读发布快照 `sourceBindings`，不读治理绑定表） |

## 4. 多步 / 执行上下文

| 文件 | 符号（基线行号） | 生产调用者 | 测试节点 | 结论 |
|---|---|---|---|---|
| `backend/app/services/execution_context.py` | `ExecutionContext:176`、`stepExecutionScope:253`、`executionScope:243`、`newExecutionContext:279` | `chat_service`、`chat_multistep`、`chat_stream_multistep`、Agent Runtime、证据绑定 | `unit/test_v13_a02_execution_context.py`、`integration/test_v14_a03_binding_pipeline.py` | **复用**（C07 断言步骤号/执行号对齐） |
| `backend/app/services/multi_step_persist_hooks.py` | `stepDependencyId:49` | `chat_multistep.py:903`、`chat_stream_multistep.py:408` | **本包新增** `unit/test_v14_p104_runtime.py::test_c07_*` | **复用 + 补测** |
| `backend/app/services/step_query_planner.py` | `StepQueryPlanner:133`、`rule_based_split:251` | `chat_multistep` / `chat_stream_multistep` | `unit/test_chained_step_plan.py` 等 + 本包 C07 | **复用 + 补测** |
| `backend/app/services/chat_multistep.py` / `chat_stream_multistep.py` | 步骤循环 `:914` / `:419`（`stepDependencyScope` + `stepExecutionScope` 守卫） | Chat 同步 / 流式 | 本包 C07 AST + 集成 | **复用**（未改生产逻辑） |

## 5. 本包新增 C4 路径（缺口最小修改）

| 文件 | 符号 | 调用者 | 测试节点 |
|---|---|---|---|
| `backend/app/domain/controlled_query_schemas.py` | `ControlledQueryRequest` / `ControlledQueryPlanRead` / `C4_REASON_*` / 错误类型 | `controlled_query_*`、`runtime_semantic_compiler`、API | 全部 C01–C05/C08 用例 |
| `backend/app/services/controlled_query_compiler.py` | `compileControlledQueryPlan:440`、`CompiledControlledQuery` | `runtime_semantic_compiler` | `unit/test_v14_p104_contract.py` |
| `backend/app/services/controlled_query_manifest.py` | `ManifestView`、`requireObject`、`resolveBinding`、`resolveOrgScope`、`validateDimensions`、`normalizeCondition`、`resolveOrgProperty`、`bindingKeyProperties` | 编译器 | 同上 |
| `backend/app/services/controlled_query_validation.py` | `validateMetrics`、`validateGrain`、`validateTimeWindow`、`validatePagination`、`validateInstanceRef`、`canonicalHash` | 编译器 | 同上 |
| `backend/app/services/runtime_semantic_compiler.py` | `actorScopeFromUser:62`、`compileRuntimeControlledQuery:170` | API 端点（下游可直调服务） | `integration/test_v14_p104_contract_api.py` |
| `backend/app/api/v1/semantic_query.py` | `compileQueryPlan`（`POST /plan`） | HTTP 入口（开关 `ENABLE_SEMANTIC_QUERY`） | 集成 C01/C02/C03/C05/C08/回退 |

## 6. 同权对照（证据）

| 对照面 | 权威侧 | C4 侧 | 结果 |
|---|---|---|---|
| 语义版本标识 | `semantic_release` 行（id / version / manifest_hash / schema_version / base_release_id） | 响应 `semanticReleaseId` / `semanticVersion` / `semanticManifestHash` / `semanticSchemaVersion` / `semanticBaseReleaseId` | **逐字段相等**（集成 `test_c01_valid_request_compiles_from_published_release`） |
| 来源选择 | 发布快照 `sourceBindings` BASE 绑定（`datasourceName` + `schemaName` + `sourceTable`） | 响应 `source.sourceKey / datasourceName / bindingRole` | **逐字段相等**；请求覆盖来源被 422 拒绝（C08） |
| 组织可见性 | 主体 DB `users` → `user_organizations` → `organizations.code` | 响应 `effectiveOrgCodes`（请求只能收窄） | 伪造 `X-User-Departments: B` 不生效；DB org A 生效（C08） |
| 对象/列权限 | `data_permission_asset_grant`（`allowed_columns` / `masked_columns`） | 403 `c4_object_forbidden` / `c4_column_forbidden`；`maskedProperties` 语义属性名 | **一致**（集成 C03） |
| 发布波态 | `semantic_registry` ACTIVE 快照（发布流程激活） | 运行态编译只接受 ACTIVE；DRAFT/VALIDATED/ARCHIVED 拒绝 | **一致**（集成 C05）；草稿内容不进入运行态 |

## 7. 复跑命令（本包相关）

```bash
cd .worktrees/v14-p104/backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14p104"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14p104"
export MILVUS_URI="http://127.0.0.1:19531"

# 单测（契约 / 运行时 / 起始回归 / 开关两态 / D09）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_p104_contract.py \
  app/tests/unit/test_v14_p104_runtime.py \
  app/tests/unit/test_semantic_compiler.py \
  app/tests/unit/test_semantic_compiler_bindings.py \
  app/tests/unit/test_semantic_compiler_measures.py \
  app/tests/unit/test_kpi_sql_compiler.py \
  app/tests/unit/test_nl2sql_semantic_guard.py \
  app/tests/unit/test_agent_tools_semantic_gate.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/unit/test_v14_d09_startup_validation.py

# 集成（真实 PG + 完整 API 链路 + 回退）
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_p104_contract_api.py \
  app/tests/integration/test_route_auth_guard.py
```
