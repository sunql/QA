# B01 · V1.4 真实语义召回与版本恢复 —— 设计

- **日期**：2026-12-19
- **基线**：`b1c0e5a7`
- **配套**：`baseline.md`（复用与缺口）· `tasks.md`（逐项登记）· `verification.md`（实测）· `rollback.md`（回退）· `summary.md`（汇总）

## 1. 增量定位

V1.3（#225）回答的是「**发布/恢复的机械口径**在真实集合上是否成立」：
行数、chunk_id 集合、归属（document_id/version_id）、指针 CAS、topK、密级/批次
过滤、幂等、隔离清理。

V1.3 的向量是**确定性合成向量**（本地 embedding 服务当时不可用）⇒
「**真实模型下的语义质量**」在 V1.3 归档里明确登记为**外部待验**。

V1.4 B01 的增量就一条：**把向量换成真实模型，把语义召回测出来**。

```
V1.3（B01）                         V1.4（B01）
├─ 机械口径（真集合）  ✅ 已证       ├─ 机械口径（真集合）  ✅ 已证（V1.3 复用）
└─ 语义质量（合成向量）⚠️ 外部待验   └─ 语义质量（真模型）  ✅ 本包新增
```

**不做**：不改生产代码。V1.3 的 22 条机械口径用例本轮全部复跑通过 ⇒
没有确证缺陷 ⇒ 按任务书「确认缺陷后才最小改动」不产生生产 diff。

## 2. 真实模型接入设计

### 2.1 走**生产**解析路径，不是直接调 HTTP

生产口径的 embedding 端点由 `embedding_provider` 表的**激活行**决定：

```
EmbeddingService.embedWithUsage
  → getActiveEmbeddingClient()            # embedding_provider_factory
      → 读 embedding_provider 激活行       # registry
      → _assertProviderTypeKnown            # H7：类型必须在已知集合内
      → _assertDimensionMatches             # 声明维数 == 集合维数（fail-fast）
      → decryptApiKey → EmbeddingClient
          → POST {base_url}/embeddings       # OpenAI 兼容
```

⇒ 本包**不绕过**这条链：测试库里种一行激活 provider ⇒ 生产解析路径被**原样**
走通（含维度守卫与解密）。若改走「测试里直接 httpx 打 `/v1/embeddings`」，
就绕开了 provider 类型守卫、维度守卫与身份闸 ⇒ 测的不是生产链路。

### 2.2 凭据不进仓库：环境变量注入 + 测试库重种

测试进程里 `SECRET_KEY` 被根 conftest **无条件覆盖**为本次进程生成的临时
Fernet 密钥（`app/tests/conftest.py`）⇒ 开发库里那行 provider 的
`api_key_encrypted`（真实 SECRET_KEY 加密）**解不开**。

⇒ 处置：

| 环节 | 做法 |
|---|---|
| 取参数 | 运行脚本**只读**开发库的激活 provider 行 ⇒ base_url / model / dimension / 明文 key **写进环境变量**（`V14_B01_EMBEDDING_*`），**不进仓库、不进归档** |
| 测试库 | fixture 把这行 provider **重种**进测试库，`api_key_encrypted` 用**测试进程自己的** Fernet 加密（`encryptApiKey`）⇒ 生产解密路径可跑 |
| 归档 | 只记 `apiKeyPresent=true` 与 `apiKeyLength`（**无明文**）⇒ 见 `collection-contract.json` |
| 缺失 | 环境变量未注入 ⇒ 相关用例 `pytest.skip` ⇒ 归档登记为「外部待验」，**不静默改用合成向量** |

### 2.3 批次身份必须与激活 provider 对齐

`rag_service._filterHitsByEmbeddingIdentity` 会把「`document_index_run.embedding_model`
≠ 当前生效身份」的批次**丢弃**（fail-closed）。⇒ 本包写 `index_run` 时显式传
`embedding_model = 激活 provider 的 model_name`（不是 env 默认名）。

⚠️ 这是本轮实测踩到的真实约束：若按 V1.3 的默认值（env 的 `embeddingModel`）
写批次，交付面会**零命中**（被身份闸丢掉），而集合里行是有的 ⇒ 典型的
「存储可见 ≠ 语义/交付有效」。

## 3. 语料与真值口径设计

### 3.1 语料（**自撰脱敏**，不取业务正文）

| 文档 | 版本 | 片段 | 角色 |
|---|---|---|---|
| `到货统计口径说明（样例）` | v1.0 | 4 | `truth-a`、`truth-b`（真值）+ 2 个同文档无关片段（filler） |
| `到货统计口径说明（样例）` | v2.0 | 4 | 真值片段**改写**（语义等价、措辞不同）+ filler |
| `交付异常处理规范（样例）` | v1.0 | 3 | 2 个**硬干扰**（用词相近、答非所问）+ 1 个远干扰 |

固定提问（同义改写，与真值用词不同）：

> 统计供应商到货数量的时候，应该按哪个口径来算？

### 3.2 真值口径与召回分母

- **真值片段** = 能直接回答该提问的片段 = `truth-a`、`truth-b`（**2 条**）；
- **召回分母 = 2**（真值片段数）——**不是**命中数、**不是** topK、**不是**集合行数；
- `Recall@K = topK 窗口内命中的真值片段数 / 2`，K 取 5；
- **漏召** = 分母里没进窗口的真值片段（逐条列出，空则空数组）；
- 干扰片段与 filler **不计入分母**，但**记录排名**（用词相近却排在真值之后 ⇒
  证明真值不被挤掉）。

### 3.3 为什么真值要改写

v2.0 的真值片段换了措辞（「以采购订单行的到货数量为准」→「按采购订单行对应的
实际到货数量计算」）。⇒ 若命中的是 v2.0 批次，命中只能来自**语义**，
不可能来自字面重合 ⇒ 这是「真实模型语义召回」而非「字符串匹配」的判据。

## 4. 存储可见 / 语义有效 / 交付有效（三层分开测）

| 层 | 判据 | 本包用例 |
|---|---|---|
| **存储可见** | `queryDocumentChunksV2(index_run_id == N)` 能读到行（数量 / chunk_id / 归属） | `test_b0103_publish_requires_verified_count_ids_and_ownership` 第 1 步 |
| **语义有效** | 真实模型向量检索能把真值片段召回（集合级 `searchDocumentChunksV2`） | 同上第 3 步 + `test_b0102_*` |
| **交付有效** | 生产读取路径（`RagService.searchDocuments` v2 分支）返回该批次片段 | 同上第 4 步（指针切换后） |

指针未切时：**存储可见 ✓、语义有效 ✓、交付有效 ✗**（fail-closed）⇒
这三个词在归档里必须分开写，不能混成「能查到」。

## 5. HNSW 调用清单守卫（只登记证据，不改统一函数）

Milvus 服务端硬校验 `ef >= k`（`ef` 写死 64 而 `limit=80` ⇒ code=65535 拒搜）。
仓库把这条收敛在唯一函数 `milvus_client.hnswSearchParams`（`ef=max(64, limit)`）。

⇒ 新增**静态守卫**（AST，不用正则 —— 正则分不清 `re.search` 与
`collection.search`）：

- `test_every_milvus_search_goes_through_unified_hnsw_params`：所有
  `collection.search(...)` 的 `param` 必须取自 `hnswSearchParams(...)`
  （**含** `searchKwargs = {..., "param": ...}` + `collection.search(**searchKwargs)`
  的字典展开写法）；
- `test_hnsw_call_sites_match_registered_inventory`：调用点清单与登记一致
  ⇒ 新增/改名调用点必须先登记。

清单（6 处，见 `test_v14_b01_hnsw_inventory.py` 模块 docstring）：

| # | 位置 | 集合 |
|---|---|---|
| 1 | `milvus_client.py::searchQueryEmbedding` | `query_embeddings` |
| 2 | `milvus_client.py::searchWikiPageChunks` | `wiki_page_embeddings` |
| 3 | `milvus_search.py::_searchCollection` | 本体知识集合 |
| 4 | `milvus_registry_v2.py::_searchV2Collection` | 语义发布注册表 |
| 5 | `milvus_document_search.py::searchDocumentChunks` | `document_embeddings`（v1 现役） |
| 6 | `milvus_document_search.py::searchDocumentChunksV2` | `document_embeddings_v2`（v2 底座） |

## 6. 超时后「先读回、不重写」的设计

`insertDocumentChunksV2` 的幂等实现是「先 delete 再 insert」⇒ **重插**在 flush
边界竞态下会产生同一 `vector_id` 的两行 ⇒ 新增的「多出片段」检测会让该批次
永远对不上账。

⇒ 本包用两种形态分别取证：

| 形态 | 手法 | 期望 |
|---|---|---|
| 超时但**数据已落库** | 包一层：先真写再抛 flush 超时 | 写入**只发生一次**；读回条数 == 期望条数（**不重写**）；批次可正常发布 |
| 超时且**未落库** | 包一层：直接抛 flush 超时 | 批次 `FAILED` + `INDEX_V2_FLUSH_UNKNOWN`；读回为空 ⇒ **不得发布**，指针不动 |

## 7. 证据落盘

`V14_B01_EVIDENCE_DIR` 指向的目录（可选）⇒ 实测读数**由代码写出**，避免人工誊抄：

| 文件 | 内容 |
|---|---|
| `topk.csv` | 排名 / chunk_id / 语料键 / document_id / version_id / index_run_id / L2 距离 / 角色 |
| `recall.json` | 提问、模型、维数、请求 topK、**实际命中数**、Recall@K、**召回分母**、**漏召**、逐语料键排名 |
| `collection-contract.json` | 集合身份（库名 / 集合名 / 维数 / 索引类型 / 度量 / 索引参数 / provider 摘要） |
| `collection-cleanup.csv` | 隔离清理记录（清理前/后行数 + 闸门） |
| `handoff-manifest.json` | **交 A01 / B02 / C01 / B03 的版本清单**（版本状态口径 + 索引身份口径 + 本轮版本对 + 复跑配方） |

CSV 一律 `lineterminator="\n"`（默认 CRLF 会让 `git diff --check` 报 trailing
whitespace）。

## 8. 本包不做的事（边界）

| 不做 | 原因 |
|---|---|
| 改生产代码 | 12 条新用例 + 22 条 V1.3 用例全绿 ⇒ 未确证缺陷 |
| 生产 Milvus（`default` 库）取证 | `guardIsolatedDatabase` 物理拦截；生产灰度未授权 |
| 生产灰度 / 切 `DOCUMENT_VECTOR_COLLECTION=v2` | 门控 Phase 5，未获发布授权 ⇒ **不可启用** |
| 迁移 | 本包**无表结构变更**（头 0218 不动） |
| 换 embedding 模型 / 维度 | 会污染既有批次身份 ⇒ 属重建债（V1.2 批次的「换版不混用」口径） |
| 业务正文语料 | 任务书限定「样本限只读脱敏副本」；本包用**自撰**语料 ⇒ 更保守但可复现 |
