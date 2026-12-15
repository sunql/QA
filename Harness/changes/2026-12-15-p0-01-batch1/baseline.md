# P0-01 统一数据权限 — V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/03_P0-01_统一数据权限_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `6edf8468`（origin/main） |
| 工作分支 | `feat/p0-01-data-permission`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境别名（不记录连接串/凭据）：

| 别名 | 值 |
|---|---|
| PG 共享测试库（运行套件） | `localhost:5433 / qa_metadata_test`（head `0212`） |
| PG 隔离演练库 | `localhost:5433 / qa_metadata_test_p001b1`（head `0212`，合成数据） |
| Neo4j 测试实例 | `bolt://localhost:7688` |
| Milvus | `qa_test`（本包未写入） |

## 已有实现（先跑特征测试，复用不重写）

P0-01 phase-a 已落地主体实现（归档 `Harness/changes/2026-12-12-p001-phase-a/`）：

| 能力 | 位置 |
|---|---|
| 契约（主体/数据源/资产集/行谓词/列/脱敏/版本/原因码） | `backend/app/services/data_permission_contract.py` |
| 结构化资产键 + 解析器 | `data_asset_key.py`、`data_asset_catalog.py`、`data_permission_resolver.py` |
| 执行守卫（legacy/asset 切换、改写、脱敏） | `data_access_guard.py`、`data_query_rewrite.py`、`business_db_pool.py` |
| 资产授权解析 / 写入 | `data_permission_asset_service.py`、`data_permission_grant_service.py` |
| 回填 / 调度核对 CLI | `scripts/p0_01_asset_key_backfill.py`、`scripts/p0_01_schedule_identity_audit.py` |
| 既有验收 | `test_p0_01_acceptance.py`、`test_p0_01_cross_entry_matrix.py`、`test_p0_01_execution_wiring.py`、`test_table_acl_end_to_end.py`、`test_agent_scheduler_identity.py` |

## 本批实测基线（改动前）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=... MILVUS_TEST_DB_NAME=qa_test

# 任务书 §5 起始回归（3 套件）
uv run pytest -q -p no:randomly test_table_acl_end_to_end.py test_agent_scheduler_identity.py test_p0_09_t01_asset_key_gate.py
→ 26 passed in 30.88s (exit 0)

# P0-01 全量既有套件（5 文件）
uv run pytest -q -p no:randomly test_p0_01_acceptance.py test_p0_01_cross_entry_matrix.py \
  test_p0_01_execution_wiring.py unit/test_p0_01_access_matrix.py unit/test_p0_01_query_rewrite.py
→ 55 passed in 36.79s (exit 0)
```

## 本批发现与 RED

按 V1.2 §3 T04/T05 与 §4 X01/X02 复测，发现三处可复现缺口（均先写失败用例）：

1. **T04 回填落库资产键缺 `database` 段**（新用例
   `test_t04_backfill_apply_key_matches_resolver_database`）
   - `_applyPlan` 用 `database=""` 构造 canonical key，而 `resolveAssetDecision`
     用 `datasource.database_name`（Oracle=THBI / PG/MySQL=库名）⇒ 迁移 resolved 的
     授权落库后判定仍 `DENIED_TABLE`（`v1:UNKNOWN:THBI:PURCHASE:ORDER_DETAIL` 未授权）。
   - RED：`assert outcome.decision.allowed` 失败（reasonCode=DENIED_TABLE）。
2. **T05 未解析视图被当普通表放行**（三个方言用例
   `test_t05_dialect_sql_shapes_and_unresolved_view[oracle/postgresql/mysql]`）
   - 目录条目 `object_type=VIEW` 且 `viewDependencies` 无写入方（依赖不可解析），
     原实现直接按资产键授权放行 ⇒ `allowed=True`。
   - RED：`assert unresolvedView.decision.allowed is False` 失败（3 方言）。
3. **T02 调度核对缺「按启用状态拆分 + 来源冲突」**（新用例
   `test_t02_schedule_identity_audit_breakdown_and_source_conflict`）
   - 既有 `_audit` 只有全局 ok/null/invalid；新增 active/inactive 分组与
     `source_conflict`（user_id 指向启用用户，但 agent.owner 恰为另一个启用用户名）。

其余 V1.2 项在既有实现上 PASS（补证用例）：
X01 禁用金额列聚合拒绝、T06 分组聚合、T07/T08 既有跨入口/灰度用例、C01–C06。
