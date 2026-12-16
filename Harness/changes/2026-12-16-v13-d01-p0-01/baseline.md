# D01 · P0-01 授权范围与调度身份复核 — V1.3 基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/D_本体与模型权限/D01_P0-01_授权范围与调度身份复核_Harness_V1.3.md` |
| 总控派单 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md` |
| 基线（origin/main） | `3271b723` |
| 本包提交 | `60d1ca6c`（D01.01）+ `c7b7433e`（D01.02/03/04） |
| 工作分支 | `feat/v13-d01-p0-01`（工作区 `.worktrees/v13-d01`；**未 push**） |
| 生产代码改动 | **无**（本包只新增测试与一个只读/演练 CLI） |

环境别名（不记录连接串/凭据）：

| 别名 | 值 | 用途 |
|---|---|---|
| PG 隔离测试库 | `localhost:5433 / qa_metadata_test_v13d01` | 全部套件 + 演练副本（一次性可销毁） |
| Neo4j 测试实例 | `bolt://localhost:7688`（容器 `qa-neo4j-test`） | 夹具隔离 |
| Milvus | `qa_test`（`MILVUS_TEST_DB_NAME`） | 本包**未写入** |
| MySQL 演示源 | `127.0.0.1:3306 / wms_demo`（容器 `qa-mysql-demo`） | **只读** SELECT（真实执行对照） |
| Oracle | **无实例**（本机 1521 未监听） | 只记编译层 |
| 业务源（本地 THBI Oracle） | 生产只读 | 本包**未连接** |

> 隔离纪律复核：本包只连 `qa_metadata_test_v13d01`；未连/未清 `qa_metadata`、
> `qa_metadata_test`；未 drop 任何共享集合；Milvus 未写入；MySQL 只跑 SELECT；
> 生产未发布、未外发业务内容、未代签验收。

## 既有实现（复用，不重建权限服务）

| 能力 | 位置 | 本包是否改 |
|---|---|---|
| 目录可见范围契约（纯函数） | `backend/app/services/data_permission_object_scope.py`（`deriveObjectScope`） | 否 |
| 完整资产键 / 方言折叠 | `backend/app/services/data_asset_key.py`（`canonicalAssetKey` / `foldIdentifier` / `parseAssetKeyReference`） | 否 |
| 权威资产目录 | `backend/app/services/data_asset_catalog.py`（`buildAssetCatalog` / `loadDatasourceAssetCatalog` / `defaultOwnerFor`） | 否 |
| 有效资产授权解析 | `backend/app/services/data_permission_asset_service.py`（`resolveEffectiveAssets`） | 否 |
| 执行守卫（唯一安全边界） | `backend/app/services/data_access_guard.py`（`assertTablesAllowed`） | 否 |
| 行/列/脱敏改写 | `backend/app/services/data_query_rewrite.py`（`injectRowPredicates` / `restrictProjectedColumns` / `applyColumnMasks`） | 否 |
| 业务库适配器（三方言） | `backend/app/infrastructure/business_db_pool.py`（`_SqlaAdapter` / `_OracleAdapter`） | 否 |
| 敏感操作权威复核 | `backend/app/services/sensitive_access_gate.py` | 否 |
| 导出交付前复核 | `backend/app/services/export_delivery_recheck.py`（`recheckExportDelivery`） | 否 |
| 召回层资产过滤 | `backend/app/services/recall_datasource_filter.py`（`applyTableAclRecallFilter`） | 否 |
| 调度身份核对 CLI | `backend/scripts/p0_01_schedule_identity_audit.py` | 否 |
| 资产键回填 CLI | `backend/scripts/p0_01_asset_key_backfill.py` | 否 |
| 冻结契约夹具 | `Harness/changes/2026-12-15-p0-01-batch1/scope-fixtures.json`（`p0-01-scope-v1`） | 否 |

## 差异清单：与未合并 PR #221 的关系

`feat/p101-chat-event-baseline`（PR #221）相对 `3271b723` 的改动面：

```
backend/app/api/v1/ontology.py
backend/app/domain/agent_orchestration_schemas.py
backend/app/domain/schemas.py
backend/app/services/agent_runtime_service.py
backend/app/services/execution_recorder.py
backend/app/services/ontology_class_grouping_service.py
backend/app/services/rag_qa_service.py
backend/app/services/wiki_qa_service.py
```

**结论：无交集。** #221 改的是「执行号 / Agent 编排 / 事件基线」，
本包负责的 P0-01 授权范围与调度身份**核心文件**
（`data_permission_*` / `data_access_guard` / `data_query_rewrite` /
`business_db_pool` / `sensitive_access_gate` / `export_delivery_recheck` /
`recall_datasource_filter` / `agent_schedule` 相关）**逐字未被 #221 触及**。
⇒ 本包**未移植** #221 的任何代码，也不依赖 #221 合并。

## 本轮实测基线（改动前，`3271b723`）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d01
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=*** MILVUS_TEST_DB_NAME=qa_test
```

| 集合 | 结果 | 退出码 | 日志 |
|---|---|---|---|
| 起始套件（任务书 §5：`test_table_acl_end_to_end` + `test_agent_scheduler_identity` + `test_p0_09_t01_asset_key_gate`） | **27 passed** | 0 | `evidence/start-suites.log` |
| P0-01 九套件（沿用 V1.2 口径） | **93 passed** | 0 | `evidence/p001-nine-suites.log` |
| 相关回归（P0-07 acceptance + P0-08 c05） | **20 passed** | 0 | `evidence/p007-p008-regression.log` |

三组均**改动前即绿** ⇒ 本包不是「修红」，而是**在绿基线上补证**。
