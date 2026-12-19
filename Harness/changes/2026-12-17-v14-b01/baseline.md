# B01 · V1.4 真实语义召回与版本恢复 —— 基线

- **日期**：2026-12-19
- **基线 commit**：`b1c0e5a7`（`origin/main`，含 #225 B01 V1.3、B02 V1.3、C01 V1.3、A01/B05/D01/D02/D08 V1.4）
- **代码 commit**：`d4b7babc`（本包改动：4 个测试件，零生产代码）
- **分支**：`feat/v14-b01`（worktree `.worktrees/v14-b01`）
- **状态**：**in-review**（代码已提交；**未合并 main**、**未 push**、**未开 PR**）

## 1. 基线里已经有的（复用，不重做）

| 资产 | 位置 | 本包怎么用 |
|---|---|---|
| **#225 B01 V1.3 真实 Milvus v2 集合取证** | `Harness/changes/2026-12-16-v13-b01-p0-02/`（六件套 + `release-fixture.json` / `topk.csv` / `recovery.md` / `collection-cleanup.csv`） | **直接复用**：发布/恢复的机械口径（行数、归属、指针、topK、过滤、幂等、清理）已在 V1.3 取证 ⇒ 本包**不重做**，只补 V1.3 明确登记为「外部待验」的**真实模型语义召回** |
| **V1.3 真实集合夹具** | `backend/app/tests/integration/_p002_v13_support.py` | **直接复用**：`resetRealV2Collection` / `realV2Rows` / `insertIndexRun` / `insertParseRun` / `insertCatalogVersion` / `addVersionToCatalog` / `purgeRealV2ByDocument`（**不新建一套集合夹具**） |
| **V1.3 两个取证文件** | `test_p0_02_v13_real_milvus.py` / `test_p0_02_v13_recovery.py` | **作为起始回归套件**（任务书 §5 指定）⇒ 本包新增用例与它们合跑 |
| **发布链** | `backend/app/services/document_index_publish_service.py`（871 行） | **不改**：对账三关（数量 / chunk_id 集合 / 归属）→ VERIFIED → 指针 CAS（单调前进 + 版本守卫）→ 保留窗口清理；`rollbackToVerifiedRun` 独立 CAS（可反向） |
| **统一 HNSW 参数函数** | `app/infrastructure/milvus_client.py::hnswSearchParams`（`ef=max(64, limit)`，`metric_type=L2`） | **只登记证据，不改**：本包加**静态守卫**（AST）证明 6 个调用点全走它 |
| **真实 Milvus v2 检索/写入** | `app/infrastructure/milvus_document_search.py`（`insertDocumentChunksV2` / `queryDocumentChunksV2` / `searchDocumentChunksV2`） | **直接复用**（生产同款） |
| **Embedding 身份闸** | `app/services/model_gateway/embedding_identity.py` + `rag_service._filterHitsByEmbeddingIdentity` | **直接复用**：批次身份 = `embedding_model` + `embedding_dimension`；与当前生效身份不符 ⇒ 检索侧丢批次 |
| **Embedding 客户端 / provider 解析** | `app/infrastructure/llm/embedding_client.py` + `embedding_provider_factory.py` | **直接复用**（真实走 registry → 解密 → `/v1/embeddings`） |

## 2. 基线里**没有**的（本包补上）

| 缺口 | 证据 | 本包处置 |
|---|---|---|
| **真实模型下的语义召回结果**（V1.3 用合成向量 ⇒ 语义质量未证） | `2026-12-16-v13-b01-p0-02/summary.md` §未解除阻塞 #1：「本地 embedding 服务未运行 ⇒ 用合成向量 ⇒ 证的是机械口径，不证语义召回质量」 | **仅补测**（本包核心增量）：接真实模型 ⇒ 真值召回率 / 排名 / 漏召 / 干扰排序 |
| **HNSW 调用点无机器可核的清单** | `git grep hnswSearchParams` 只有 6 处命中，但**没有**任何断言「没有绕过统一函数的调用点」 | **仅补测**（新增 AST 守卫 `test_v14_b01_hnsw_inventory.py`） |
| **换版版本登记顺序的隐性约束无文档**（版本守卫取 `MAX(document_version.id)` ⇒ 换版版本必须**在上一版发布之后**登记，否则上一版批次被版本守卫拦下） | 本轮实跑中真实踩到（V1.0 先登记 v2.0 ⇒ v1.0 批次 `published=False`） | **仅补测 + 交接**：写进 `handoff-manifest.json` 的 `versionState.rule`（下游 B02 换版会踩同一个坑） |

## 3. 真实模型的服务端事实（先核实，如实登记）

| 项 | 核实结论 | 核实方式 |
|---|---|---|
| 本机 ollama `:11434` | **不可用**（连接被拒，exit 7） | `curl -m 5 http://localhost:11434/api/tags` |
| 本机 oMLX `:8888`（`embedding_provider` 激活行 id=2） | **可用** | `POST /v1/embeddings` → HTTP 200，`model=bge-m3-mlx-8bit`，`usage.prompt_tokens=14` |
| 激活 provider | `omlx` / `http://127.0.0.1:8888/v1` / `bge-m3-mlx-8bit` / dim 1024 | 读 `embedding_provider` 表（本地开发库，只读） |
| 模型许可（D04 口径） | **内部模型 ⇒ 恒授权**：端点在回环 ⇒ `sensitivity.isInternalEndpoint` = True ⇒ 不需要 `LLM_CONTROLLED_DATA_ALLOWED_MODELS` 名单 | `app/services/model_gateway/sensitivity.py` |
| 数据出网 | **不出**：端点 `127.0.0.1`，样本为**自撰脱敏**文本 | 语料见 `design.md` §3 |

## 4. 隔离纪律（本次实测遵守）

| 项 | 值 |
|---|---|
| 测试库 | `qa_metadata_test_v14b01` @ `localhost:5434`（**专属可销毁**；`alembic upgrade head` → **0218**，本包**无迁移**） |
| 禁连 | `qa_metadata`（开发库）/ `qa_metadata_test` / 其它线的 `qa_metadata_test_v14*` —— **本轮未连**（仅**只读**读开发库的 `embedding_provider` 一行取端点参数） |
| Milvus | 逻辑库 `qa_v14b01`（`MILVUS_TEST_DB_NAME`）；**`default` 库未 drop**（`guardIsolatedDatabase` 物理拦截） |
| Neo4j | `bolt://localhost:7688`（测试容器 `qa-neo4j-test`）；生产 `7687` 未连 |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...`（fcntl 互斥锁） |
| 样本 | **自撰脱敏**语料（无业务正文、无个人信息）；embedding 端点为**本机回环** |
| 未做 | 未部署生产、未外发业务内容、未代签验收、未 push、未开 PR、未改生产代码 |

## 5. 与其它包的协作边界

| 包 | 边界 |
|---|---|
| **B02**（表格解析 / 换版） | B01 **独占发布指针**（`document_index_publish_service.py` 的指针切换）。本包**未改**该文件 |
| **C01**（PDF 解析） | C01 管解析；本包只消费「已解析文本 → 向量」之后的发布/检索口径 |
| **A01**（统一检索） | A01 管检索编排入口；本包只证**底层 v2 底座的语义召回与批次口径** |
| **D04**（模型默认值与用量核算） | D04 提供「向量化记录」（本包实测了 `prompt_tokens` 计量）；模型许可口径沿用 D04 的内网/名单规则 |
| **B03**（候选版本回归与恢复对账） | 本包交**同一份版本清单**（`handoff-manifest.json`）给 B03 |
