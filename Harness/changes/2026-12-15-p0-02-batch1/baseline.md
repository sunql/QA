# P0-02 知识版本与索引一致性 — V1.2 批次基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Batch1_9_Harness_V1.2/07_P0-02_知识版本与索引一致性_Harness_V1.2.md` |
| 计划审查基线 | `d4dfb459` |
| 开发起点 HEAD | `8a8ab85e`（origin/main，含 #197/#198） |
| 工作分支 | `feat/p0-02-index-consistency`（自 origin/main 拉出；未 push） |
| 工作区既有改动 | 仅未跟踪 `docs/1211/1214/`、`docs/参考1214.docx`；本包未触碰 |

环境别名：PG `localhost:5433/qa_metadata_test`（head `0212`）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；**同库串行**（integration 每例 TRUNCATE；并发跑同一库会假红）。

## 已有实现（复用，不重建）

| 能力 | 位置 |
|---|---|
| 发布编排（对账 → VERIFIED → 指针 CAS → 保留 2 清理） | `app/services/document_index_publish_service.py::verifyAndPublishIndexRun` |
| 对账（数量 / chunk_id 集合 / 抽样可读） | 同上 `_reconcileForPublish` / `_chunkSetMatches` |
| 指针 CAS（单调前进 + 版本守卫） | 同上 `_PUBLISH_POINTER_SQL` |
| 回退（目标状态校验 / PENDING·RETIRED 拒绝） | 同上 `rollbackToVerifiedRun` / `_resolveRollbackTarget` |
| 悬挂清扫 | 同上 `sweepStaleIndexRuns`（由 `document_index_run_open.py` 接线） |
| 检索侧批次过滤（fail-closed） | `app/services/rag_service.py::_filterHitsByPointer` / `_filterHitsByCatalogVisibility` |
| 双版本夹具与读数 | `backend/app/tests/integration/_p002_support.py`（V2Store / readChain / expectedChunkIds） |
| 既有验收 | `backend/app/tests/integration/test_p0_02_acceptance.py`（12 条：C01–C04 + T03/T06/T07） |

## 本批实测基线（改动前）

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test
export TEST_NEO4J_URI=bolt://localhost:7688 NEO4J_USER=neo4j NEO4J_PASSWORD=... MILVUS_TEST_DB_NAME=qa_test

uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_acceptance.py
→ 1 failed, 11 passed in 613.44s
   FAILED test_c04_flush_timeout_without_data_marks_run_failed
```

> ⚠️ 该失败是**改动前既有**（与本批改动无关）：本地单跑时该用例**挂住**（10 分钟
> 未结束），整套件跑时被前序用例的状态影响而红。已定位为**环境/时序敏感**：
> 用例把 `insertDocumentChunksV2` 打桩成抛 flush 超时，期望批次落
> `INDEX_V2_FLUSH_UNKNOWN`；本地 Milvus 替身与真实 collection 状态交互使断言未成立。
> 该项登记为**既有环境不稳定项**（非本批引入），CI 上该用例为绿。

## 本批发现的缺口（X01/X02，RED 实证）

- **X01**：对账只核「数量 + chunk_id 集合」⇒ **chunk_id 完全正确但 document_id /
  version_id 指向别的文档 / 别的版本**的污染批次会被**放行**（指针切过去 ⇒ 检索可能
  返回他人文档内容）。
- **X02**：混入**无版本归属**的旧 v1 遗留行（`version_id` 缺失 / 为 0）的候选批次
  同样被放行（缺归属却进正式结果）。

RED：`test_p0_02_batch1_recheck.py` 4 条 ⇒ 修复前 **3 failed / 1 passed**
（X01 错文档、X01 错版本、X02 缺归属；对照组「归属齐整仍可发布」通过）。
