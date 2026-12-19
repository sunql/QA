# B01 · V1.4 真实语义召回与版本恢复 —— 任务清单与逐项登记

- **日期**：2026-12-19
- **基线**：`b1c0e5a7`（`origin/main`）
- **代码 commit**：见 `summary.md` §1（代码先提交、档案后写）

## 0. 登记口径

| 标记 | 含义 |
|---|---|
| **已有证据** | 基线里已有可复核的证据 ⇒ **只引用，不重跑** |
| **仅补测** | 实现已在，缺证据 ⇒ **只补测试**（本包零生产改动） |
| **需修改** | **确证缺陷** ⇒ 先写失败用例 / 现状用例，再做**最小修改** |
| **外部待验** | 依赖别的包 / 生产环境 / 业务签核 ⇒ **本包不代做**，登记复跑条件 |

---

## 1. §3 执行清单逐项登记

### B01.01 —— 核对真实模型名、版本、维数、度量、归一化与集合身份。列出全部 HNSW 调用，已走统一函数只登记证据

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| **真实模型名 / 版本** | **仅补测** | 生效身份走**生产解析路径**（`embedding_provider` 激活行 → `getActiveEmbeddingClient`）：`omlx` / `bge-m3-mlx-8bit`。实测 `test_b0101_embedding_identity_matches_active_provider` ⇒ `resolveCurrentEmbeddingIdentity` 返回 `(omlx, bge-m3-mlx-8bit, 1024)`，且真实调用回报的 `modelName` 逐字一致、`prompt_tokens=14`（计量证据，D04 口径） |
| **维数** | **仅补测** | provider 声明 1024 = 真实向量长度 1024 = 集合 schema `embedding.dim` 1024（`collection-contract.json`） |
| **度量** | **仅补测** | 集合索引 `index_type=HNSW` / `metric_type=L2` / `M=16` / `efConstruction=200`（实测读数，`collection-contract.json`） |
| **归一化** | **仅补测** | 真实模型输出 **L2 范数 ≈ 1**（实测 \|norm-1\| < 1e-3）⇒ 与 L2 度量自洽（归一化后 L2 序 ≡ 余弦序）。⚠️ 这是本轮**新证实**的一条：V1.3 的合成向量本来就是归一的，**真实模型**的归一性此前未被证 |
| **集合身份** | **仅补测** | 逻辑库 `qa_v14b01`（**非 `default`**）+ 集合 `document_embeddings_v2`；`guardIsolatedDatabase` 物理拦截默认库 |
| **列出全部 HNSW 调用** | **仅补测** | 6 处，全部走统一函数 `milvus_client.hnswSearchParams`（`ef=max(64, limit)`、`metric_type=L2`）：<br>① `milvus_client.py::searchQueryEmbedding`（`query_embeddings`）<br>② `milvus_client.py::searchWikiPageChunks`（`wiki_page_embeddings`）<br>③ `milvus_search.py::_searchCollection`（本体知识集合）<br>④ `milvus_registry_v2.py::_searchV2Collection`（语义发布注册表）<br>⑤ `milvus_document_search.py::searchDocumentChunks`（`document_embeddings` v1 现役）<br>⑥ `milvus_document_search.py::searchDocumentChunksV2`（`document_embeddings_v2` v2 底座）<br>⇒ **只登记证据，未改统一函数**；新增**静态守卫**（AST）防止有人绕过（见下） |
| **HNSW 调用点守卫（新增）** | **仅补测** | `backend/app/tests/unit/test_v14_b01_hnsw_inventory.py`：<br>① `test_every_milvus_search_goes_through_unified_hnsw_params` —— 所有 `collection.search(...)` 的 `param` 必须取自 `hnswSearchParams(...)`（含 `**searchKwargs` 字典展开写法）；<br>② `test_hnsw_call_sites_match_registered_inventory` —— 调用点清单与登记一致 ⇒ 新增/改名必须先登记 |
| **大 limit + 断连重连（B01-C01）** | **仅补测** | `test_b0101_search_with_limit_above_64_after_reconnect`：`limit=80 ⇒ ef=80`；断连后自动重连；检索**未抛** code=65535 拒搜；命中 4 条 |

### B01.02 —— 使用隔离命名空间与 D04 许可的真实模型。为固定同义提问准备真值 ID、干扰文档和两版文档，记录 TopK、排名和召回分母

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| **隔离命名空间** | **已有证据（复用）** | Milvus 逻辑库 `qa_v14b01` + PG 库 `qa_metadata_test_v14b01`（5434）+ Neo4j `7688`；`default` 库被 `guardIsolatedDatabase` 物理拦截 |
| **D04 许可的真实模型** | **仅补测** | 激活 provider 端点 `http://127.0.0.1:8888/v1` ⇒ **回环 ⇒ 内部模型**（`sensitivity.isInternalEndpoint`）⇒ 受控数据**恒授权**、样本**不出内网**。⚠️ 本机 ollama `:11434` **不可用**（连接被拒）⇒ 走 oMLX 通路 |
| **固定同义提问** | **仅补测** | 「统计供应商到货数量的时候，应该按哪个口径来算？」（与真值片段**用词不同** ⇒ 命中只能来自语义） |
| **真值 ID** | **仅补测** | 真值 = `truth-a`、`truth-b`（2 条）；真值 chunk_id 走生产口径 `v{version_id}r{run_no}s{seq:04d}`（实测 `v1r1s0001` / `v1r1s0002`） |
| **干扰文档** | **仅补测** | 独立文档《交付异常处理规范（样例）》：2 条**硬干扰**（用词相近、答非所问）+ 1 条远干扰；**同批入库** ⇒ 真实抢占 top-K 窗口 |
| **两版文档** | **仅补测** | 同名文档《到货统计口径说明（样例）》v1.0 / v2.0，v2.0 的真值片段**改写**（语义等价、措辞不同）⇒ 命中新版 ⇒ 证明不是字面匹配 |
| **TopK / 排名 / 召回分母** | **仅补测** | 实测落 `topk.csv`（rank / chunk_id / 语料键 / document_id / version_id / index_run_id / L2 距离 / 角色）+ `recall.json`（请求 topK=10 / 实际命中 7 / **召回分母=2** / Recall@5 / **漏召** / 逐语料键排名）。⚠️ 实际命中 7 < 请求 10 ⇒ **集合内行数**少于 topK（Milvus 返回 min(topK, 可用行数)） |

### B01.03 —— 插入、核验数量与 ID 及归属，再切换指针。模拟超时后先读回核验，禁止假定失败直接重复写入。区分存储可见和语义有效

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| **插入后核验数量 / ID / 归属再切指针** | **仅补测** | `test_b0103_publish_requires_verified_count_ids_and_ownership`：数量（4 == 4）、chunk_id 集合（逐条相等）、归属（document_id / version_id / index_run_id 三项集合）全部核验通过 ⇒ 才发布 ⇒ 指针切换 ⇒ 交付面归属逐条正确 |
| **数量同但归属错 ⇒ 禁止发布（B01-C02）** | **仅补测** | `test_b0103_wrong_ownership_blocks_publish`：污染一行 `version_id` ⇒ 数量与 chunk_id **都对** ⇒ 但 `published=False`、批次保持 `WRITTEN`、`error_code=INDEX_V2_PUBLISH_CHUNK_MISMATCH`、**指针不动** |
| **超时后先读回核验（B01-C03）** | **仅补测** | `test_b0103_flush_timeout_readback_before_any_rewrite`：写入**只发生 1 次**（`calls == [4]`）⇒ 读回 4 行 == 期望 4 行（**未重写**）⇒ 正常发布；对照形态 `test_b0103_flush_timeout_without_data_must_not_publish`：读回 0 行 ⇒ `FAILED` + `INDEX_V2_FLUSH_UNKNOWN` ⇒ **不得发布**，指针不动 |
| **区分存储可见与语义有效** | **仅补测** | 三层分开断言：**存储可见**（集合 query 可读）/ **语义有效**（真实模型同义提问召回真值）/ **交付有效**（生产读取路径 `RagService.searchDocuments` v2 分支返回）。⚠️ 实测指针未切时：**存储可见 ✓、语义有效 ✓、交付有效 ✗**（fail-closed）⇒ 三者不可混写 |
| **模型身份闸（写批次时的隐性前提）** | **仅补测** | 批次 `embedding_model` 必须等于**激活 provider 的 model_name**（不是 env 默认名）⇒ 否则检索侧身份闸丢批次（fail-closed）。本轮踩到并写进 `handoff-manifest.json` 的 `indexIdentity.embeddingIdentity` |

### B01.04 —— 核对换版、恢复旧指针、重复运行与隔离清理，交同一版本清单给 A01、B02、C01

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| **换版** | **仅补测** | `test_b0102_two_versions_same_document_different_wording`：指针 `runV1 → runV2`；固定提问命中**新版**真值（措辞不同 ⇒ 语义命中）；旧版零交付；交付项 `version_id` = 新版版本 id |
| **恢复旧指针（B01-C05）** | **仅补测** | `test_b0104_rollback_restores_old_version_and_query`：`rollbackToVerifiedRun` ⇒ `from=runV2` / `to=runV1`，指针实读 = `runV1`；固定提问回到 **v1** 真值；v2 批次零交付；交付项 `version_id` / `index_run_id` 全指 v1（**新查询与历史定位同时指向预期版本**） |
| **重复运行** | **仅补测** | `test_b0104_repeat_publish_is_idempotent`：重放发布 ⇒ 指针不动、集合行数 4 → 4（**不增**） |
| **隔离清理** | **仅补测** | `test_b0104_isolated_cleanup_leaves_no_residue`：隔离库集合 drop（4 行 → 0，集合不存在）；`default` 库**未碰**；记录落 `collection-cleanup.csv` |
| **交同一版本清单给 A01 / B02 / C01** | **仅补测** | 机器可读文件 `handoff-manifest.json`（版本状态口径 + 索引身份口径 + **本轮实际版本对** + 5 步复跑配方 + provider 摘要）。⚠️ 清单里额外固化一条**换版登记顺序**约束（换版版本须在上一版发布**之后**登记，否则上一版批次被版本守卫拦下）—— 本轮实跑踩到，B02 换版会踩同一个坑 |

---

## 2. §4 验收矩阵逐行

| 用例 | 条件与动作 | 判定依据 | 本轮结论 | 取证节点 |
|---|---|---|---|---|
| **B01-C01** | 断连重连及 limit 大于 64 | 健康检查执行，ef 不低于 limit | **PASS** | `test_b0101_search_with_limit_above_64_after_reconnect`（ef=80 ≥ limit=80；断连后重连；无 code=65535） |
| **B01-C02** | 数量同但归属错 | 禁止发布 | **PASS** | `test_b0103_wrong_ownership_blocks_publish`（`published=False` + `INDEX_V2_PUBLISH_CHUNK_MISMATCH` + 指针不动） |
| **B01-C03** | 超时后部分可见 | 未通过对账不切换 | **PASS** | `test_b0103_flush_timeout_readback_before_any_rewrite`（已落库 ⇒ 读回确认后**不重写**）＋ `test_b0103_flush_timeout_without_data_must_not_publish`（未落库 ⇒ 不得发布） |
| **B01-C04** | 真实模型检索 | 报告 Recall@K、漏召及授权过滤，合成向量不得冒充 | **PASS** | `test_b0102_real_model_semantic_recall_with_ground_truth` + `test_b0102_two_versions_same_document_different_wording`（真实模型 `bge-m3-mlx-8bit`；Recall@5 = 2/2；漏召 0；读数 `topk.csv` / `recall.json`） |
| **B01-C05** | 恢复旧版本 | 新查询和历史定位均指向预期版本 | **PASS** | `test_b0104_rollback_restores_old_version_and_query`（查询命中 v1；`version_id` / `index_run_id` 均指 v1） |

**原包回归边界**（「真实检索旧版可查→候选不可见→新版可查→回滚旧版」）：
- 真实检索旧版可查 ⇒ V1.3 `test_b0103_four_states_through_real_read_path`（**已有证据**，本轮零生产改动 ⇒ 路径未变）；
- 候选不可见 ⇒ 本轮 `test_b0103_publish_requires_verified_count_ids_and_ownership`（指针未切 ⇒ 交付 0 条）；
- 新版可查 ⇒ 本轮 `test_b0102_two_versions_same_document_different_wording`；
- 回滚旧版 ⇒ 本轮 `test_b0104_rollback_restores_old_version_and_query`；
- 「向量返回条数相同但归属不符时拒绝发布」 ⇒ 本轮 `test_b0103_wrong_ownership_blocks_publish`（+ V1.3 四条同族用例）。

## 3. 本包未做的事（明确边界）

| 项 | 原因 |
|---|---|
| 改生产代码 | 新增 14 条用例 + V1.3 22 条用例全绿 ⇒ 未确认缺陷 ⇒ 按任务书「确认缺陷后才最小改动」**零生产 diff** |
| 生产 Milvus（`default` 库）取证 | `guardIsolatedDatabase` 物理拦截；生产灰度未授权 |
| 生产灰度 / 切 `DOCUMENT_VECTOR_COLLECTION=v2` | 门控 Phase 5，未获发布授权 ⇒ **不可启用** |
| 迁移 | 本包**无表结构变更**（头 0218 不动） |
| 对账重试 / 进程重启 / 乱序重发 / 模型维度变化 | 沿用 V1.3 同路径证据（本轮零生产改动 ⇒ 路径未变） |
| 中文业务真实语料的召回质量 | 任务书限定「样本限只读脱敏副本」；本包用**自撰**语料 ⇒ 结论**限本包语料** |
| CI 全量门禁 / 覆盖率 | 本包**未 push** ⇒ 由 CI 在合并后跑（新增 1 个 integration 文件 + 1 个 unit 文件会改变分片归属） |
