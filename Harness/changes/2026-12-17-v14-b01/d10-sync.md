# B01 → D10 · V31 存储模型（实际行为 + 源码定位 + 回归结果）

**接收方**：D10（FIX-07 · V27–V35 差异清单；V31 = **存储模型**）。
本包按任务书 §6「同步给 D10 提供 V31 的实际行为、源码定位及回归结果」。

## 1. V31 · 存储模型（实际行为 + 源码定位）

### 1.1 向量底座（集合 / 维数 / 度量 / 索引）

| 项 | 实际行为 | 源码定位 |
|---|---|---|
| 集合名（v2 版本化底座） | `document_embeddings_v2`（SSOT 常量） | `backend/app/infrastructure/milvus_collections.py::DOCUMENT_EMBEDDINGS_V2_COLLECTION` |
| 集合名（v1 现役） | `document_embeddings` | 同上 `::DOCUMENT_EMBEDDINGS_COLLECTION` |
| 逻辑库（测试隔离） | `MILVUS_DB_NAME`（测试进程由 `MILVUS_TEST_DB_NAME` 注入） | `app/config.py::milvusDbName` · `app/tests/conftest.py`（root）· `app/tests/milvus_isolation.py::guardIsolatedDatabase` |
| 向量维数 | **1024**（模块常量，**不随 provider 变**） | `app/infrastructure/milvus_client.py::_DIM` |
| 索引 | **HNSW**，`M=16` / `efConstruction=200`，`metric_type=L2` | `app/infrastructure/milvus_client.py::_ensureEmbeddingIndex`（`create_index` 参数） |
| 检索参数 | `param=hnswSearchParams(limit)` ⇒ **`ef=max(64, limit)`**（Milvus 服务端硬校验 `ef>=k`） | `app/infrastructure/milvus_client.py::hnswSearchParams` |
| HNSW 调用点（**6 处，全部走统一函数**） | ① `milvus_client.py::searchQueryEmbedding` ② `milvus_client.py::searchWikiPageChunks` ③ `milvus_search.py::_searchCollection` ④ `milvus_registry_v2.py::_searchV2Collection` ⑤ `milvus_document_search.py::searchDocumentChunks` ⑥ `milvus_document_search.py::searchDocumentChunksV2` | 本包新增**静态守卫** `backend/app/tests/unit/test_v14_b01_hnsw_inventory.py`（AST；绕过统一函数即红；清单漂移即红） |
| 归一化 | **真实模型输出已 L2 归一化**（实测范数 1.000000）⇒ 与 L2 度量自洽（归一化后 L2 序 ≡ 余弦序） | 观测面：`_v14_b01_support.py::vectorNorm` + `test_b0101_embedding_identity_matches_active_provider` |

### 1.2 关系库侧存储模型（版本 / 批次 / 指针）

| 项 | 实际行为 | 源码定位 |
|---|---|---|
| 版本表 / 状态 | `document_version`；`PENDING` / `PUBLISHED` / `SUPERSEDED` | `app/domain/document_pipeline_models.py` |
| 版本指针 | `document_catalog.published_version_id` | `app/domain/models.py::DocumentCatalog` |
| 批次表 / 状态 | `document_index_run`；`PENDING` / `WRITING` / `WRITTEN` / `VERIFIED` / `RETIRED` / `FAILED` | `app/domain/document_index_models.py` |
| 批次号 | `run_no` 版本内唯一（`UNIQUE(version_id, run_no)`）⇒ 撞车重取号，不丢整批 | `app/domain/document_index_models.py::DocumentIndexRun` |
| **chunk_id 口径** | `v{version_id}r{run_no}s{seq:04d}`（seq 从 1 起）⇒ **期望集合可由批次行推导** | `app/services/document_index_publish_service.py::expectedChunkIdsOfRun` |
| **vector_id 口径** | `i{index_run_id}s{seq:04d}`（**显式主键** ⇒ 按 run 幂等重写） | `app/infrastructure/milvus_document_search.py::insertDocumentChunksV2`（先按主键 delete 再 insert） |
| **embedding 身份** | `embedding_model` + `embedding_dimension`（迁移 0214）；写入侧记**实际** provider 模型名；与当前生效身份不符 ⇒ 检索侧**隔离**该批次 | `app/domain/document_index_models.py` · `app/services/model_gateway/embedding_identity.py` · `app/services/rag_service.py::_filterHitsByEmbeddingIdentity` |
| **发布指针** | `document_catalog.published_index_run_id`（**单调前进**；回退用**独立 CAS** 允许反向） | `app/services/document_index_publish_service.py::_PUBLISH_POINTER_SQL` / `_ROLLBACK_POINTER_SQL` |
| 发布指针的**版本守卫** | `run.version_id = MAX(document_version.id)` ⇒ 候选批次必须挂在**最新**版本上 | 同上 `_PUBLISH_POINTER_SQL` |
| 对账三关 | 数量 == `expected_count` ∧ chunk_id 集合一致 ∧ 归属（document_id/version_id）落在本 run | `app/services/document_index_publish_service.py::_reconcileForPublish` / `_ownershipMatches` |
| 保留窗口 | 每 catalog/version 保留最近 **2** 个 VERIFIED 批次；超窗最旧 ⇒ `RETIRED` + 按 run 删向量（指针批次豁免） | 同上 `RETAINED_VERIFIED_RUNS` / `_retireExcessVerifiedRuns` |
| 解析批次溯源 | v2 记录带 `parse_run_id`（哨兵 0 = 内联路径，拒绝进发布链） | 同上 `_verifyAndPublishInner`（`SENTINEL_PARSE_RUN_ID` 防御） |

### 1.3 三条隐性约束（本轮实跑踩到，已固化进交接清单）

1. **批次 `embedding_model` 必须等于激活 provider 的 `model_name`** —— 写 env 默认名会被身份闸
   **fail-closed 丢批次**（集合有行、交付零命中 ⇒ 「存储可见 ≠ 交付有效」）。
2. **换版版本必须在上一版发布之后登记** —— 版本守卫取 `MAX(document_version.id)`；
   先登记 v2.0 再发 v1.0 ⇒ v1.0 批次被**版本守卫**拦下（`published=False`），不是被对账拦下。
3. **flush 超时 ≠ 写失败** —— 必须**先读回核验**（查 → 补 flush → 再查），**禁止**假定失败直接
   重复写入（重插 ⇒ 同 `vector_id` 两行 ⇒ 「多出片段」检测让批次永远对不上账）。

## 2. 回归结果（本轮实测）

| 套件 | 条数 | 结果 |
|---|---|---|
| 任务书 §5 起始套件（`test_p0_02_acceptance` + `test_p0_02_batch1_recheck` + `test_p0_02_v13_real_milvus` + `test_p0_02_v13_recovery`） | 38 | **全绿** |
| 本包新增（`test_v14_b01_real_semantic` 5 + `test_v14_b01_publish_recovery` 7 + `test_v14_b01_hnsw_inventory` 2） | 14 | **全绿** |
| **合跑** | **52** | **52 passed / exit 0** |
| `ruff check`（本包 4 个新文件） | — | `All checks passed!` / exit 0 |

## 3. 待验 / 未知（交 D10 登记差异清单）

| 项 | 状态 | 复跑条件 |
|---|---|---|
| 生产 Milvus（`default` 库）上的存储模型读数 | **未取证**（`guardIsolatedDatabase` 物理拦截破坏性清理；本包只在隔离库取证） | 生产发布授权后按 `verification.md` §6 复跑 |
| 生产检索开关 `DOCUMENT_VECTOR_COLLECTION=v2` 切换后的存储/检索行为 | **未取证**（门控 Phase 5，未获发布授权） | 切换授权 + 全量回填完成后复跑 |
| 业务真实语料下的语义召回率 | **未取证**（本包用自撰脱敏语料 ⇒ 结论限本包语料） | 拿到脱敏真实语料后按 `handoff-manifest.json` 的 5 步配方复跑 |
| 换 embedding 模型 / 维度后的**重建债** | 未做（属 P1-07 重建债口径） | 换版窗口 + `scripts/backfill_milvus_embeddings.py` |
