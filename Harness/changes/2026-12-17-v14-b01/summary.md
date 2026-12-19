# 变更：v14-b01 —— B01 · V1.4 真实语义召回与版本恢复

- **日期**：2026-12-19
- **作者**：Claude（phase3-reconciler 会话）
- **Phase**：Harness V1.4 · W1–2 · B 线（数据与发布）· FIX-06 / V23
- **状态**：**in-review**（代码已提交 `d4b7babc`；**未合并 main / 未 push / 未开 PR**）
- **关联变更**：
  [2026-12-16-v13-b01-p0-02](../2026-12-16-v13-b01-p0-02/summary.md)（V1.3 · #225 真实集合发布/恢复取证 · 本包的前身）
  · [2026-12-15-p0-02-batch1](../2026-12-15-p0-02-batch1/summary.md)（发布状态机首版）
  · [2026-12-15-p1-07-batch2](../2026-12-15-p1-07-batch2/summary.md)（Embedding 身份绑定 · 换版不混用）
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列 / 零数据写入 ⇒ 不占迁移号；库头 0218 不动）
- **MEMORY**：待负责人登记（建议 slug `qa-system-v14-b01-real-semantic-recall`，
  路径 `~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-b01-real-semantic-recall.md`）
- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B01_真实语义召回与版本恢复_Harness_V1.4.md`
- **Wiki**：[Harness/wiki/document-pipeline.md](../../../wiki/document-pipeline.md) §「V1.4 · B01 真实语义召回与版本恢复」

---

## 1. 需求

**背景**（V1.4 总控 FIX-06 → B01）：#225（B01 · V1.3）已用**真实 Milvus v2 集合**
证了发布 / 回退的**机械口径**（行数、chunk_id 集合、归属、指针 CAS、topK、过滤、幂等、
隔离清理），但**向量是确定性合成向量**（当时本地 embedding 服务不可用）⇒ 其归档
明确登记「**真实语义模型下的召回质量 = 外部待验**」。

V1.4 B01 的增量就一条：**把向量换成真实模型，把语义召回测出来**。

**验收标准（用户视角、可测量）**：

1. 「真实模型语义召回」不再是待验项 ⇒ 有**可复核的实测读数**（模型身份、维度、度量、
   归一化、集合身份 + 真值召回率 / 排名 / 漏召 / 干扰排序）；
2. **不得**用合成向量冒充语义结果（端点不可用时如实登记为外部待验，不出假绿）；
3. 插入后**先核验数量 / ID / 归属**再切指针；flush 超时**先读回核验**，禁止假定失败
   直接重复写入；
4. 换版 / 恢复旧指针 / 重复运行 / 隔离清理四项在**真实模型向量**下均成立；
5. 交**同一份**版本清单给 A01 / B02 / C01（机器可读、可复跑）。

## 2. 设计评审

| 候选 | 做法 | 取舍 |
|---|---|---|
| **A. 直接调 HTTP `/v1/embeddings`** | 测试里 httpx 打端点拿向量 | ❌ 绕开 provider 类型守卫（H7）、维度守卫、身份闸 ⇒ 测的**不是生产链路**；且 `document_index_run.embedding_model` 的口径无从验证 |
| **B. env 回退路径**（`EMBEDDING_*` 环境变量） | 走 `EmbeddingClient()` 的 env 构造 | ❌ 绕开 `embedding_provider` 注册表 ⇒ **与生产口径不同**（生产是 registry 激活行）；且与批次身份口径解耦 |
| **C. 测试库重种激活 provider（采用）** | fixture 把激活行（base_url / model / dimension / 密文）种进**测试库**，密文用**测试进程自己的** Fernet 加密 ⇒ 生产解析路径（registry → 解密 → `EmbeddingClient` → `/v1/embeddings`）**原样**走通 | ✅ 生产链路原样；维度守卫与身份闸都被真实触发；凭据只进环境不进仓库 |
| **D. 复用 V1.3 夹具 + 换向量器** | 直接改 `_p002_v13_support.syntheticEmbedding` | ❌ 会把 V1.3 已归档的「机械口径（合成向量）」证据**语义混淆**（同一批用例前后向量口径不同）⇒ 违反「增量而非重写」 |

**最终决定**：**C**。配套两条约束：

- 真实模型参数经**环境变量**注入（`V14_B01_EMBEDDING_*`）⇒ 未注入时用例整体 **skip**
  （消息写明「禁止用合成向量冒充」），**不**静默回退；
- 批次 `embedding_model` 必须写**激活 provider 的 model_name**（不是 env 默认名）
  ⇒ 否则检索侧身份闸 fail-closed 丢批次。

**文件拆分决定**：初稿把 12 条用例放在一个文件（1160 行）⇒ 超仓库「文件 ≤ 800 行」
约束 ⇒ 拆成两个（503 / 602 行），共享件进 `_v14_b01_support.py`（551 行），
与 V1.3 的 `real_milvus` + `recovery` 两文件惯例一致。

## 3. 数据模型变更

**无**。本包零 DDL / 零新表 / 零新列 / 零数据写入 ⇒ **不占迁移号**（库头 0218 不动）。

生产侧只**读**既有结构：`document_catalog`（发布指针）/ `document_version` /
`document_parse_run` / `document_index_run` / `embedding_provider`。

## 4. 接口契约变更

**无**。本包**零生产代码改动** ⇒ 无 API / DTO / 状态机变化。

唯一新增的**可复核契约**是交接物 `handoff-manifest.json`
（契约名 `v14-b01-version-manifest-v1`）—— 只描述**既有**口径，不新增行为。

## 5. 实现要点

| 文件 | 作用 |
|---|---|
| `backend/app/tests/integration/_v14_b01_support.py`（551 行） | 真实模型接入件：配置读取（环境变量）· **测试库重种激活 provider** · 真实向量调用（走 `EmbeddingService`）· **自撰脱敏语料**（真值 / 硬干扰 / 远干扰 / 两版改写）· 共享写/读/发布助手 · 证据落盘 |
| `backend/app/tests/integration/test_v14_b01_real_semantic.py`（503 行，5 条） | B01.01（模型 / 维数 / 度量 / 归一化 / 集合身份 + 断连重连大 limit）· B01.02（真实模型召回 + 两版换版） |
| `backend/app/tests/integration/test_v14_b01_publish_recovery.py`（602 行，7 条） | B01.03（归属污染拒发 · 三关核验后切指针 · 超时先读回不重写 · 超时未落库拒发）· B01.04（回退 · 重放幂等 · 隔离清理 + 版本清单落盘） |
| `backend/app/tests/unit/test_v14_b01_hnsw_inventory.py`（196 行，2 条） | **HNSW 调用清点守卫**（AST，不是正则）：① 所有 `collection.search(...)` 的 `param` 必须取自 `hnswSearchParams(...)`（含 `**searchKwargs` 字典展开写法）；② 调用点清单与登记一致 ⇒ 新增/改名必须先登记 |

**关键路径**（全部走生产同款函数）：

```
EmbeddingService.embedWithUsage → getActiveEmbeddingClient（registry）
  → EmbeddingClient → POST {base}/v1/embeddings
写：shadowWriteV2 → insertDocumentChunksV2（15 字段，vector_id 显式主键）
发：verifyAndPublishIndexRun（对账三关 → VERIFIED → 指针 CAS）
读：queryDocumentChunksV2（归属）· searchDocumentChunksV2（topK/距离）
    · RagService.searchDocuments（v2 分支，交付面）
```

## 6. 测试

| 套件 | 条数 | 结果 |
|---|---|---|
| `test_p0_02_acceptance.py` + `test_p0_02_batch1_recheck.py`（既有基线） | 16 | **全绿**（合跑） |
| `test_p0_02_v13_real_milvus.py` + `test_p0_02_v13_recovery.py`（V1.3 真实集合取证） | 22 | **全绿**（合跑） |
| `test_v14_b01_real_semantic.py` + `test_v14_b01_publish_recovery.py` + `test_v14_b01_hnsw_inventory.py`（本包新增） | 14 | **全绿** |
| **合跑** | **52** | **52 passed in 377.13s / exit 0**（拆分前后两次合跑 376.06s / 377.13s ⇒ 拆分未带来额外耗时） |
| `ruff check`（本包 4 个新文件） | — | `All checks passed!` / exit 0 |
| `git diff --check` | — | 无空白问题（CSV 用 `lineterminator="\n"`） |

覆盖率：本包只增**测试件**、零生产代码 ⇒ 生产覆盖率**不变**；新增用例覆盖
「真实模型 × 真实集合」这条此前**未被任何用例覆盖**的路径。

## 7. 安全审查

| 项 | 结论 |
|---|---|
| 是否触发 security-reviewer | **是**（外部 API 调用 + 凭据处理）⇒ 本节逐项登记 |
| 凭据落库 | 明文 key **只进环境变量**；测试库里的密文用**测试进程自己的** Fernet 加密（根 conftest 把 `SECRET_KEY` 覆盖成临时密钥）⇒ 开发库密文解不开、也不被复用 |
| 凭据入仓 / 入档 | **无**：`collection-contract.json` / `handoff-manifest.json` 只记 `apiKeyPresent` 与 `apiKeyLength`（**无明文**） |
| 数据出网 | 端点 `http://127.0.0.1:8888/v1`（**回环**）⇒ 内部模型（`sensitivity.isInternalEndpoint` = True ⇒ 受控数据恒授权）；样本为**自撰脱敏**文本 ⇒ 无业务内容外发 |
| 生产数据 | **未连**生产 PG / 生产 Milvus（`default` 库）/ 生产 Neo4j（7687）；生产库取证被 `guardIsolatedDatabase` 物理拦截 |
| SQL 注入面 | 本包**不新增** SQL（只读 ORM + Milvus expr）；`document_id` 仍走既有白名单守卫（`validateDocumentId`） |
| 破坏性操作 | 只在**隔离库** `qa_v14b01` drop/recreate v2 集合；`default` 库全程未 drop（实测 `default` 库集合列表无 `document_embeddings_v2`） |
| 严重度 | **CRITICAL 0 / HIGH 0 / MEDIUM 0 / LOW 1**（LOW：凭据需经环境变量注入，CI 里须显式配置；未配置时用例 skip 而不是红 ⇒ 已在归档登记复跑条件） |

## 8. 部署验证

**本包零生产改动 ⇒ 无部署面**（不部署生产、不外发业务内容、不代签验收）。

冒烟等价物 = 本地隔离栈的**真实链路**取证：

| 项 | 结果 |
|---|---|
| 应用（真实 PG + 真实 Milvus + 真实 Neo4j） | 测试进程走**完整 API 链路**（`client` 夹具 ⇒ 真实 PG + `buildTestApp`）⇒ 非替身 |
| 迁移 | `alembic upgrade head` → **0218**，exit 0 |
| 真实模型端点 | `POST /v1/embeddings` → HTTP 200 / `model=bge-m3-mlx-8bit` / 1024 维 / `prompt_tokens=14` |
| 集合契约 | `qa_v14b01.document_embeddings_v2`：dim 1024 / HNSW / L2 / M=16 / efConstruction=200 |
| 语义召回 | 请求 topK=10 → 实际命中 7；**Recall@5 = 1.0**（分母 2）；**漏召 0**；真值排 1、2 名 |
| 隔离清理 | 隔离集合 4 行 → 0（集合已 drop）；`default` 库未创建/删除任何 v2 集合 |

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B01_真实语义召回与版本恢复_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（FIX-06：V23 → B01）
- 前身变更：[2026-12-16-v13-b01-p0-02](../2026-12-16-v13-b01-p0-02/summary.md)（V1.3 · #225）
- Embedding 身份：[2026-12-15-p1-07-batch2](../2026-12-15-p1-07-batch2/summary.md)
- Wiki：[Harness/wiki/document-pipeline.md](../../../wiki/document-pipeline.md) §「V1.4 · B01 真实语义召回与版本恢复」
- Rules：[Harness/rules/测试规范.md](../../../rules/测试规范.md) · [Harness/rules/变更记录强制规范.md](../../../rules/变更记录强制规范.md)
- MEMORY（待负责人登记）：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-b01-real-semantic-recall.md`
- 下游接收人：A01（统一检索）· B02（表格解析 / 换版）· C01（PDF 解析）· B03（候选版本回归与恢复对账）

---

## 附 A · 关键实测结论

| 项 | 结论 |
|---|---|
| **真实模型是否可用** | **可用**：本机 oMLX `http://127.0.0.1:8888/v1`，模型 `bge-m3-mlx-8bit`，1024 维，**L2 已归一化**（范数 1.000000），`prompt_tokens` 有回报。⚠️ 本机 ollama `:11434` **不可用**（连接被拒） |
| **模型许可（D04 口径）** | 回环端点 ⇒ **内部模型 ⇒ 受控数据恒授权**；样本不出内网 |
| **集合身份 / 度量 / 归一化** | 逻辑库 `qa_v14b01`（非 `default`）+ `document_embeddings_v2`；schema dim 1024；**HNSW / metric L2 / M=16 / efConstruction=200**；真实向量已归一化 ⇒ **L2 序 ≡ 余弦序** |
| **HNSW 调用清点** | **6 处，全部走统一函数**（`hnswSearchParams`，`ef=max(64, limit)`）⇒ **只登记证据，未改**；新增 AST 守卫防绕过 |
| **语义召回** | 请求 topK=10 → **实际命中 7**（集合内 7 行）；**召回分母 = 2**（真值片段数）；**Recall@5 = 1.0**；**漏召 0**；真值排第 1、2 名，硬干扰第 3 名；**两次独立运行读数逐字一致**（可复现） |
| **指针切换与读回** | 三关（数量 / chunk_id 集合 / 归属）通过才切；切后交付面归属逐条正确；**存储可见 ≠ 语义有效 ≠ 交付有效**（指针未切时交付 0 条） |
| **超时后不重复写入** | 已落库 ⇒ 读回确认（4 行 == 4）⇒ **写入只发生 1 次** ⇒ 可发布；未落库 ⇒ `FAILED` + `INDEX_V2_FLUSH_UNKNOWN` ⇒ **不得发布**，指针不动 |
| **换版 / 恢复 / 重复 / 清理** | 换版：指针前进 + 新版真值命中（旧版零交付）；恢复：指针反向切回 + 查询与 `version_id` 同时指旧版；重复：指针不动、行数不增；清理：隔离库集合可整体清空（4 → 0），**`default` 库未碰** |
| **生产代码改动** | **0**（未确证缺陷） |

## 附 B · 交付物清单（本目录）

| 文件 | 内容 |
|---|---|
| `baseline.md` | 复用资产、基线缺口、真实模型服务端事实、隔离纪律、协作边界 |
| `design.md` | 真实模型接入设计、语料与真值口径、三层可见性、HNSW 守卫设计、超时先读回设计、证据落盘、不做的事 |
| `tasks.md` | §3 执行清单 **B01.01–B01.04** 逐项登记（已有证据 / 仅补测 / 需修改 / 外部待验）+ §4 验收矩阵逐行 |
| `verification.md` | 环境核对、真实模型可用性核实、实测命令与退出码、逐项结果、语义召回读数表、复跑命令 |
| `rollback.md` | 可回退面、回退触发条件、回退演练结果、回退后复验、对下游影响 |
| `recovery.md` | 恢复路径实测表（12 行）、回退演练、隔离集合清理记录、未执行项 |
| `summary.md` | 本文件 |
| `release-fixture.json` | 发布/回退状态机夹具 + embedding 身份/度量/归一化口径 + 语义召回口径 + handoff |
| `topk.csv` | 实测读数：rank / chunk_id / 语料键 / document_id / version_id / index_run_id / L2 距离 / 角色 |
| `recall.json` | 提问、模型、维数、请求 topK、实际命中、**Recall@K**、**召回分母**、**漏召**、逐语料键排名 |
| `collection-contract.json` | 集合身份 + 度量 + 索引参数 + provider 摘要（**无凭证明文**） |
| `collection-cleanup.csv` | 隔离集合清理记录（清理前/后行数 + 闸门） |
| `handoff-manifest.json` | **交 A01 / B02 / C01 / B03 的同一份版本清单**（机器可读、可复跑） |
| `d10-sync.md` | **交 D10 的 V31（存储模型）同步件**：集合/维数/度量/索引 + 版本/批次/指针口径 + 三条隐性约束 + 回归结果 + 待验清单 |

## 附 C · 交 A01 / B02 / C01 的版本清单（形式与内容）

**形式**：机器可读 JSON（`handoff-manifest.json`，契约 `v14-b01-version-manifest-v1`），
**同一份**给四方（A01 / B02 / C01 / B03）⇒ 避免三方各自推导版本/批次标识。

| 段 | 内容 |
|---|---|
| `versionState` | `document_version` 状态取值（`PENDING`/`PUBLISHED`/`SUPERSEDED`）、版本指针列（`document_catalog.published_version_id`）、**换版登记规则**（版本守卫取 `MAX(document_version.id)` ⇒ 候选批次必须挂在最新版本上；**换版版本须在上一版发布之后登记**）、回退限制（PENDING 批次不可作回退目标） |
| `indexIdentity` | `document_index_run` 的 6 个状态取值、`run_no` 唯一性、**chunk_id 口径**（`v{version_id}r{run_no}s{seq:04d}`）、**vector_id 口径**（`i{index_run_id}s{seq:04d}` ⇒ 按 run 幂等）、**embedding 身份**（`embedding_model` + `embedding_dimension` 必须是**实际** provider 模型名；不符即隔离该批次）、发布指针列与集合名 |
| `versionPairUsedThisRound` | 本轮**实际**两版同名文档（v1.0 / v2.0）的 `documentId` / `versionId` / `versionLabel` / `indexRunId` / `chunkIds` + 回退后的指针批次 |
| `fixtureRecipe` | 5 步可复跑配方（建目录+版本 → 落 parse_run + index_run → 真实模型向量 + 生产同款 `insertDocumentChunksV2` → 生产同款 `verifyAndPublishIndexRun` → 三路读数） |

⚠️ 清单里**不含**凭证明文、**不含**业务正文（语料为自撰脱敏样本）。

## 附 D · 未解除阻塞 / 待决

1. **生产库口径未取证**：`default` 库的 Milvus 取证被 `guardIsolatedDatabase` 物理拦截；
   生产灰度未授权 ⇒ 本包结论**限隔离库口径**。
2. **不可启用**：生产检索开关 `DOCUMENT_VECTOR_COLLECTION` 仍为默认 `v1`
   （v2 切换 = 门控 Phase 5，未获发布授权）⇒ 本包**零生产改动**也**无启用面**。
3. **业务真实语料的召回率未知**：本包用自撰脱敏语料（7 行）⇒ 结论**限本包语料**；
   拿到脱敏真实语料后按 `handoff-manifest.json` 的配方复跑即可。
4. **换 embedding 模型 / 维度的重建演练**未做（属重建债，P1-07 口径）。
5. **CI 全量门禁 / 覆盖率**：本包**未 push** ⇒ 由 CI 在合并后跑
   （新增 2 个 integration 文件 + 1 个 unit 文件 ⇒ **分片归属会变**，需重算基线）。
6. **对账重试 / 进程重启 / 乱序重发 / 模型维度变化**：沿用 V1.3 同路径证据
   （本轮零生产改动 ⇒ 路径未变）⇒ 若发布链变更须重跑。
7. **MEMORY 条目**待负责人登记（路径见 frontmatter）。

## 附 E · 判定

| 问 | 判定 | 依据 |
|---|---|---|
| **能否交接** | **能** | 六件套 + 7 份专项产物齐备；**同一份版本清单**（`handoff-manifest.json`）已按机器可读格式交付 A01 / B02 / C01 / B03；复跑命令可复制（`verification.md` §6） |
| **能否验收** | **能（限本包范围）** | B01.01–B01.04 逐项有**真实模型 + 真实集合**上的实测读数；B01-C01…C05 逐行 PASS；新增 14 条用例全绿 + 既有 38 条复跑全绿（合跑 52 passed / exit 0）。⚠️ 验收结论**限本包范围**（隔离库 + 自撰语料），**不**构成生产放行依据 |
| **是否可启用** | **不可** | ① 生产检索开关 `DOCUMENT_VECTOR_COLLECTION` 仍为默认 `v1`（v2 切换 = 门控 Phase 5，未获发布授权）；② 本包零生产改动 ⇒ 无启用面；③ 生产库口径 + 业务真实语料召回率均未取证 ⇒ 不得据此做生产放行结论（总控 §5） |
