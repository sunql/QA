# B01 · V1.4 真实语义召回与版本恢复 —— 验证记录

- **日期**：2026-12-19
- **基线**：`b1c0e5a7`
- **环境**：macOS（darwin 27.3.0）· Python 3.x · pymilvus 3.0.1 · Milvus v2.4.6（`qa-milvus` 容器 :19530）· PostgreSQL 16（`qa-pg-a1` 容器 :5434）· Neo4j 5.23（`qa-neo4j-test` :7688）

## 1. 环境与隔离核对（执行前）

| 项 | 实测值 | 核对方式 |
|---|---|---|
| PG 测试库 | `qa_metadata_test_v14b01` @ `localhost:5434` | `psql -h localhost -p 5434 -U qa_user -l`（库存在）+ `alembic upgrade head` → **0218**（本包**无迁移**） |
| 禁连库 | `qa_metadata`（开发库）/ `qa_metadata_test` / 其它线 `qa_metadata_test_v14*` | 本轮**未连**（只**只读**读开发库 `embedding_provider` 一行取端点参数） |
| Milvus 逻辑库 | `qa_v14b01`（`MILVUS_TEST_DB_NAME`） | `MilvusClient.list_databases()` ⇒ 含 `qa_v14b01`；**`default` 库未 drop**（`guardIsolatedDatabase` 物理拦截） |
| `default` 库取证 | `default: ['b03_probe_wiki', 'query_embeddings']` ⇒ **无 `document_embeddings_v2`** ⇒ 本轮从未在默认库建/删 v2 集合 | `MilvusClient.list_collections()` 逐库列举 |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` | 测试容器 `qa-neo4j-test`；生产 `7687` 未连 |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...`（fcntl 互斥锁） | 全程单跑 |

## 2. 真实 embedding 服务可用性核实（**先核实，如实登记**）

| 探测 | 命令 | 结果 |
|---|---|---|
| 本机 ollama `:11434` | `curl -m 5 http://localhost:11434/api/tags` | **不可用**：`http=000`，`exit=7`（连接被拒） |
| 本机 oMLX `:8888`（`embedding_provider` 激活行 id=2） | `POST http://127.0.0.1:8888/v1/embeddings` | **可用**：HTTP 200，`model=bge-m3-mlx-8bit`，向量 1024 维，`usage.prompt_tokens=14` |
| 激活 provider 行 | 读 `embedding_provider`（本地开发库，只读） | id=2 `omlx bge-m3 8bit` / `http://127.0.0.1:8888/v1` / `bge-m3-mlx-8bit` / dim 1024 / `is_active=t`（另有 id=1 `omlx FP16` 与 id=3 `ollama` 均 `is_active=f`） |
| 模型许可（D04 口径） | `sensitivity.isInternalEndpoint("http://127.0.0.1:8888/v1")` | **True ⇒ 内部模型 ⇒ 受控数据恒授权**；样本不出内网 |
| 归一化 | 实测向量 L2 范数 | **1.000000**（\|norm-1\| < 1e-3）⇒ 与集合 L2 度量自洽 |

⇒ **真实模型可用** ⇒ 本轮「真实模型语义召回」为**实测**，**不是**外部待验；
**未**用确定性合成向量冒充语义结果（合成向量只出现在 V1.3 的既有用例里，
本包的新用例一律走真实模型）。

## 3. 实测命令与退出码

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `alembic upgrade head`（`DATABASE_URL` = `qa_metadata_test_v14b01`） | 0 | 头 **0218** |
| 2 | `uv sync --frozen --extra dev`（worktree `backend/`） | 0 | 依赖就绪（与 `uv.lock` 一致，基线与 main 无依赖漂移） |
| 3 | `pytest --collect-only -q`（本包三个新文件） | 0 | **14 条**收集成功（12 integration + 2 unit） |
| 4 | `pytest -q -p no:randomly`（本包三个新文件） | 0 | **14 passed** |
| 5 | 起始回归套件（任务书 §5 四个既有套件 + 本包三个新文件合跑） | 0 | **52 passed in 377s**（见 §5） |
| 6 | `ruff check`（本包 4 个新文件） | 0 | `All checks passed!` |
| 7 | `git diff --check` | 0 | 无空白问题（CSV 用 `lineterminator="\n"`） |

## 4. 逐项结果

### 4.1 本包新增用例（14 条，全绿）

| 用例 | 断言要点 | 结论 |
|---|---|---|
| `test_b0101_embedding_identity_matches_active_provider` | 生效身份 = 激活 provider；真实向量 1024 维；范数 ≈ 1；`prompt_tokens > 0`；端点内网 | **PASS** |
| `test_b0101_collection_contract_metric_and_dimension` | 隔离库 + `document_embeddings_v2` + schema dim 1024 + HNSW/L2/M=16/efConstruction=200 | **PASS** |
| `test_b0101_search_with_limit_above_64_after_reconnect` | `ef(80) ≥ limit(80)`；断连后重连；大 limit 检索不拒搜 | **PASS** |
| `test_b0102_real_model_semantic_recall_with_ground_truth` | 真值召回 + Recall@5 + 分母 + 漏召 + 干扰排名（证据落盘） | **PASS** |
| `test_b0102_two_versions_same_document_different_wording` | 两版同名文档；新版真值命中；旧版零交付；`version_id` = 新版 | **PASS** |
| `test_b0103_wrong_ownership_blocks_publish` | 数量/ID 同但归属错 ⇒ 禁止发布 + 指针不动 | **PASS** |
| `test_b0103_publish_requires_verified_count_ids_and_ownership` | 数量/ID/归属三关 ⇒ 才切指针；存储可见 ≠ 交付有效 | **PASS** |
| `test_b0103_flush_timeout_readback_before_any_rewrite` | 超时已落库 ⇒ 读回确认、**不重写**、可发布 | **PASS** |
| `test_b0103_flush_timeout_without_data_must_not_publish` | 超时未落库 ⇒ `FAILED` + 不得发布 + 指针不动 | **PASS** |
| `test_b0104_rollback_restores_old_version_and_query` | 回退 ⇒ 查询回旧版 + 历史定位一致 | **PASS** |
| `test_b0104_repeat_publish_is_idempotent` | 重放发布 ⇒ 指针不动、行数不增 | **PASS** |
| `test_b0104_isolated_cleanup_leaves_no_residue` | 隔离集合可整体清空；`default` 库未碰 | **PASS** |
| `test_every_milvus_search_goes_through_unified_hnsw_params` | 6 处 `collection.search` 全走 `hnswSearchParams` | **PASS** |
| `test_hnsw_call_sites_match_registered_inventory` | 调用点清单与登记一致 | **PASS** |

### 4.2 语义召回实测读数（真实模型）

固定提问：「统计供应商到货数量的时候，应该按哪个口径来算？」
模型：`omlx / bge-m3-mlx-8bit / 1024 维`；集合 `qa_v14b01.document_embeddings_v2`（HNSW / L2）

| rank | chunk_id | 语料键 | 角色 | L2 距离 | 归属 |
|---|---|---|---|---|---|
| 1 | `v1r1s0001` | `truth-a` | **truth** | 0.519304 | doc=真值文档 / version=1 / run=1 |
| 2 | `v1r1s0002` | `truth-b` | **truth** | 0.677052 | doc=真值文档 / version=1 / run=1 |
| 3 | `v2r1s0001` | `distractor-hard-a` | distractor-hard | 0.691878 | doc=干扰文档 / version=2 / run=2 |
| 4 | `v1r1s0003` | `filler-a` | filler | 0.739843 | doc=真值文档 / version=1 / run=1 |
| 5 | `v1r1s0004` | `filler-b` | filler | 0.764680 | doc=真值文档 / version=1 / run=1 |
| 6 | `v2r1s0003` | `distractor-far-a` | distractor-far | 0.844793 | doc=干扰文档 / version=2 / run=2 |
| 7 | `v2r1s0002` | `distractor-hard-b` | distractor-hard | 0.944422 | doc=干扰文档 / version=2 / run=2 |

| 指标 | 实测值 |
|---|---|
| 请求 topK | 10 |
| **实际命中** | **7**（集合内共 7 行 ⇒ Milvus 返回 min(topK, 可用行数)） |
| **召回分母** | **2**（真值片段数，不是命中数、不是 topK） |
| **Recall@5** | **1.0**（窗口内真值 2/2） |
| **漏召** | **0**（`missedTruthKeys = []`） |
| 干扰排名 | 硬干扰第 3 名 / 远干扰第 6 名 ⇒ **真值未被挤出窗口** |

> ⚠️ 结论口径：召回率基于**自撰脱敏语料**（7 行）⇒ 证明「真实模型能按语义召回
> 真值且不被用词相近的干扰挤掉」，**不**代表业务语料上的召回率。

## 5. 起始回归套件（任务书 §5）

| 套件 | 条数 | 结果 |
|---|---|---|
| `test_p0_02_acceptance.py` + `test_p0_02_batch1_recheck.py`（V1.2/V1.3 基线） | 16 | **全绿** |
| `test_p0_02_v13_real_milvus.py` + `test_p0_02_v13_recovery.py`（V1.3 真实集合取证） | 22 | **全绿** |
| `test_v14_b01_real_semantic.py`（5 条）+ `test_v14_b01_publish_recovery.py`（7 条）+ `test_v14_b01_hnsw_inventory.py`（2 条，本包新增） | 14 | **全绿** |
| **合跑** | **52** | **52 passed in 377.13s / exit 0** |

⚠️ 耗时说明：Milvus 实例的 **flush 配额 0.1 qps**（约 10s/次 flush）是本机主要瓶颈
⇒ 本包每例都要「drop + 重建 v2 集合 + 若干次 flush」⇒ 分片耗时上升。
（拆分前后的两次合跑分别 376.06s / 377.13s ⇒ **拆分未带来额外耗时**。）

**可复现性**：本轮**两次独立运行**（拆分前 / 拆分后）的语义召回读数**逐字一致**
（L2 距离 `0.519304 / 0.677052 / …`、排名 `truth-a=1 / truth-b=2 / 硬干扰=3`、
`recallAtK=1.0`、`missedTruthKeys=[]`）⇒ 真实模型 + 固定语料 ⇒ 读数可复现。

## 6. 复跑命令（可复制）

```bash
# 0) 取真实 embedding 服务参数（**只读**开发库的激活 provider；凭据只进环境）
cd backend && DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5433/qa_metadata' \
  SECRET_KEY="$(grep '^SECRET_KEY=' <主检出>/backend/.env | cut -d= -f2-)" \
  uv run python /tmp/v14b01/embedding_env.py > /tmp/v14b01/embedding.env

# 1) 隔离环境变量
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14b01'
export DATABASE_URL="$TEST_DATABASE_URL"
export MILVUS_TEST_DB_NAME='qa_v14b01'
export TEST_NEO4J_URI='bolt://localhost:7688'
export V14_B01_EVIDENCE_DIR='/tmp/v14b01/evidence'
source /tmp/v14b01/embedding.env

# 2) 迁移（幂等）
cd backend && DATABASE_URL="$TEST_DATABASE_URL" uv run python -m alembic upgrade head

# 3) 套件（**串行**，走 fcntl 锁）
cd backend && python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py \
  app/tests/integration/test_p0_02_v13_recovery.py \
  app/tests/integration/test_v14_b01_real_semantic.py \
  app/tests/integration/test_v14_b01_publish_recovery.py \
  app/tests/unit/test_v14_b01_hnsw_inventory.py
```

⚠️ **未注入 `V14_B01_EMBEDDING_*` 时**：本包 12 条 integration 用例全部
`skip`（消息写明「真实 embedding 服务未注入 ⇒ 外部待验；禁止用合成向量冒充」），
**不会**回退到合成向量出假绿。

## 7. 未执行 / 未覆盖

见 `recovery.md` §4（生产库口径、生产切换、换模型重建、业务真实语料召回率）。
