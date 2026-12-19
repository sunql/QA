# C02 · 设计说明（Harness V1.4）

## 1. 代码定位与改动面

| 文件 | 改动 | 说明 |
|---|---|---|
| `backend/app/services/wiki_import_service.py` | **修改**（-3 +8 行，L543-556） | 唯一生产代码改动：删除收尾段无条件重复的 `syncPagesBestEffort` 调用，保留 `wikiVectorSyncEnabled` 门控调用 |
| `backend/app/tests/integration/test_v14_c02_artifact_reconciliation.py` | 新增（419 行） | C02.01 四维对账 3 用例 |
| `backend/app/tests/integration/test_v14_c02_wiki_import_lifecycle.py` | 新增（192 行） | C02.02 生命周期 4 用例（含缺陷 RED 用例） |
| `backend/app/tests/integration/test_v14_c02_review_paths_audit.py` | 新增（295 行） | C02.03 审核路径 5 用例 |
| `Harness/changes/2026-12-17-v14-c02/**` | 新增归档 | 六件套 + deliverables |

**零改动确认**：`document_artifact_cleanup.py`（尾斜杠保护）、`document_artifact_service.py`、`scripts/parse_artifact_admin.py`、`document_service.py` 删除链、`ops_dashboard_*`、`document_relations_review.py`、`contract_clause_service.py`、`app/api/v1/router.py`（D09 死代码，不挂载）。

## 2. 关键设计决策

### D1 · C02.01 用显式 id 构造字符串前缀相邻（而非依赖自增）

TRUNCATE RESTART IDENTITY ⇒ 自增 id 跨用例重复且不可控。目录用 `1_000_001` / `10_000_010`（前者是后者的字符串前缀）、版本 `1`/`11`、运行 `1`/`10` 显式插入——只有显式 id 才能构造真正的相邻前缀风险面。产物键跨用例唯一性由 `cleanupArtifacts` 夹具按 `documents/{catalogId}/` 前缀兜底清理。

### D2 · C02.01 顺序链可观测采用"记录型打桩"而非真 Milvus 写入

真 Milvus v1 delete 带 flush（配额 0.1 qps，既有删除链集成测试同款打桩先例 `test_delete_document_relations._stubMilvus`）。v2 影子真函数照跑（unstub），其反查 expr 与逐 run 删除经打桩记录断言：`document_id == "…"` 反查 → `deleteDocumentChunksV2ByRun` 按 `[101, 202]` 精确删除——运行 ID 维度的向量回收契约由此证明。真 Milvus 全链路回归依赖既有 `test_document_delete_v2_shadow`（已有证据）。

### D3 · C02.02 缺陷修复的最小化

`wiki_import_service.execute` 收尾段结构为「开关内 1 次 + 无条件 1 次」。修复保留**开关门控**分支（`WIKI_VECTOR_SYNC_ENABLED` 是 config SSOT），删除无条件重复调用——而不是反过来保留无条件调用，否则开关语义（关闭=不写向量）被破坏。契约用例同时断言开=1 次、关=0 次，双向钉死。

### D4 · C02.03 "零值断言"固化现状

路径 A 审计缺失用 `AuditLog.entity_type IN (…)` 零值断言固化——这不是通过测试，而是把 V20 缺口变成**可回归检测的活证据**：未来谁补了审计，该断言会红，届时按 V37 决策单口径改写为正断言。

### D5 · C02.04 全部建议化

任务书明令"未批准不擅自增加全局双人流程"。风险分级与前后差异落 `deliverables/V37决策单.md`，零权限面/流程面/schema 改动。

## 3. 数据与环境隔离

- PG：`qa_metadata_test_v14c02`（localhost:5434；守卫 R4 禁 5433+qa_metadata_test 组合；R3 走 `resolveTestDatabaseUrl()`，测试代码未读 `settings.databaseUrl`）。alembic head `0218`。
- Milvus：`MILVUS_TEST_DB_NAME=qa_v14c02`（本轮 `db.create_database` 新建；未 drop default；未插向量）。
- Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`（条款 ACCEPT 用例真实入图 + `_clearFactGraph` 用例末清理）。
- pytest 串行：`python3 /tmp/qa_pytest_lock.py`（fcntl 排他锁）。

## 4. 已知坑与规避（本轮实测）

- **identity map 陈旧读**：API 会话提交后本会话 identity map 保留旧属性 ⇒ 先取标量再 `expire_all()`（expire 后属性访问触发同步懒加载 ⇒ MissingGreenlet）。见 `test_rejected_triple_is_requeued_by_next_extraction` 内注释。
- Milvus 测试库须先建库（pymilvus `db.create_database`），否则 list_collections/create_collection 报 `database not found`（best-effort 告警噪音）。
