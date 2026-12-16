# B01 · P0-02 真实向量发布与恢复 — V1.3 基线

## 提交与环境

| 项 | 值 |
|---|---|
| 任务书 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/B_Excel与索引发布/B01_P0-02_真实向量发布与恢复_Harness_V1.3.md` |
| 总控派单 | `docs/1211/1214/QA_Harness_Special_Batch3_V1.3/00_总控与派单顺序.md` |
| 开发起点 HEAD | `12699c55`（origin/main；含 PR #215/#216/#217/#218/#220/#221） |
| 工作分支 | `feat/v13-b01-p0-02`（基于 origin/main；**未 push**，合并由负责人做） |
| 工作区 | `.worktrees/v13-b01`（主检出目录未动） |
| 在审 PR（不移植） | #222（P1-01 切片三：执行号进 Agent 直调/API 入口）—— 与本包范围无交集 |

### 环境别名（隔离）

| 资源 | 值 | 隔离依据 |
|---|---|---|
| PostgreSQL | `postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13b01` | 库名匹配 `^qa_metadata_test($|_)` + 回环主机（`app/tests/_pg_support.py::assertTestDatabase` 双白名单） |
| Milvus | `http://localhost:19530`，逻辑库 **`qa_v13b01`** | `app/tests/milvus_isolation.py::guardIsolatedDatabase`：默认库 `default` 上任何破坏性清理直接抛错 |
| Neo4j | `bolt://localhost:7688`（容器 `qa-neo4j-test`） | `app/tests/_neo4j_support.py::resolveTestNeo4jUri`：生产端口 7687 直接拒绝 |
| 业务源 | 本地 THBI Oracle —— **只读**，本包未连接 | 全仓测试有 `forbidRealOracleConnections` 守卫 |

⚠️ **未连生产**：不部署、不外发业务内容、不代签验收。

### 复跑命令（环境变量）

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13b01"
export DATABASE_URL="$TEST_DATABASE_URL"
export MILVUS_URI="http://localhost:19530"
export MILVUS_TEST_DB_NAME="qa_v13b01"
export TEST_NEO4J_URI="bolt://localhost:7688"
export EMBEDDING_MODEL="bge-m3:latest"
export EMBEDDING_DIMENSION="1024"
export P002_V13_EVIDENCE_DIR=/tmp/v13b01-evidence   # 可选：证据 CSV 落盘目录
```

> ⚠️ `DOCUMENT_VECTOR_COLLECTION` **不在环境里设**：生产默认 `v1`（v2 切换 = 门控
> Phase 5，未切）⇒ 基线套件按 v1 跑；新增 V1.3 套件在**模块内**显式切 v2
> （P0-02 的指针 / 归属口径只在 v2 读路径上可验）。

## 已有实现（复用，不重建）

| 能力 | 位置（`backend/`） |
|---|---|
| 发布编排（对账 → VERIFIED → 指针 CAS → 保留窗口清理） | `app/services/document_index_publish_service.py::verifyAndPublishIndexRun` |
| 对账三关（数量 / chunk_id 集合 / 片段归属） | 同上 `_reconcileForPublish` / `_chunkSetMatches` / `_ownershipMatches` |
| 指针 CAS（单调前进 + 版本守卫） | 同上 `_PUBLISH_POINTER_SQL` |
| 回退（目标状态校验；RETIRED·PENDING·非 VERIFIED 拒绝） | 同上 `rollbackToVerifiedRun` / `_resolveRollbackTarget` |
| flush 超时恢复（查 → 补 flush → 再查） | `app/services/document_index_flush_recovery.py::recoverAfterFlushTimeout` |
| v2 影子写（确定性 vector_id，按 run 幂等） | `app/services/document_index_service.py::shadowWriteV2` |
| 检索侧批次过滤（fail-closed） | `app/services/rag_service.py::_filterHitsByPointer` / `_filterHitsByCatalogVisibility` |
| 换版不混用（模型 / 维度身份） | `app/services/model_gateway/embedding_identity.py` + `rag_service._filterHitsByEmbeddingIdentity` |
| 真实集合读写 / 检索 | `app/infrastructure/milvus_document_search.py`（`insertDocumentChunksV2` / `queryDocumentChunksV2` / `searchDocumentChunksV2`） |
| 既有验收（替身口径） | `app/tests/integration/test_p0_02_acceptance.py`（12 条）+ `test_p0_02_batch1_recheck.py`（4 条） |

## 本批实测基线（改动前）

```bash
cd backend
source /tmp/v13b01.env   # 见上「复跑命令」
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py
→ 16 passed, 15 warnings in 71.50s        EXIT=0
```

> ✅ V1.2 批次 `verification.md §5` 登记的「本地不稳定项」
> `test_c04_flush_timeout_without_data_marks_run_failed`（当时单跑挂住）**在本环境
> 未复现**（该用例本轮通过）。登记方式：既有项在本环境为绿，**不再列为不稳定**。

## 本批要补的缺口（V1.2 明确登记为「未执行」）

`Harness/changes/2026-12-15-p0-02-batch1/summary.md` §未解除阻塞 #1：

> **真实 Milvus 集合**上的可见性 / topK / 归属对账复跑：本批用集合替身
> （生产同款过滤 `_filterHitsByPointer`）⇒ **真实向量可见性未证**。

⇒ 本批（B01）在**真实集合**上补齐该取证（B01.01–B01.05），并新增故障注入用例。
