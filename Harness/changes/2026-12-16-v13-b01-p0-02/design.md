# B01 · P0-02 真实向量发布与恢复 — V1.3 设计（增量 · 唯一改动归属）

## 1. 改动清单

| 文件 | 改动 | 归属 |
|---|---|---|
| `backend/app/tests/integration/_p002_v13_support.py`（新） | 真实 Milvus v2 集合的**共享夹具**：确定性合成向量（哈希向量器）、集合重置 / 直查 / 检索 / 清理、PG 侧 catalog·version·parse_run·index_run 落行件、v2 记录构造（生产同形 15 字段）、证据 CSV 落盘 | B01 独占（测试件） |
| `backend/app/tests/integration/test_p0_02_v13_real_milvus.py`（新） | **B01.01 / B01.02 / B01.03**：13 条用例（两版发布取证、污染候选四类、并发 / 迟到 / 半写中断、四态读取、旧版高相似、失权禁用） | B01 独占（测试件） |
| `backend/app/tests/integration/test_p0_02_v13_recovery.py`（新） | **B01.04 / B01.05**：9 条用例（flush 超时两种形态、对账有界重试、进程重启重放、乱序重发、模型 / 维度变化隔离、回退与非法回退拒绝、重放幂等、隔离集合清理记录） | B01 独占（测试件） |

**生产代码零改动**（`app/services/**`、`app/infrastructure/**`、`app/domain/**` 均未触碰）
⇒ 无迁移、无接口契约变化、无生产配置变化、无回归面。

> 为什么本包**只加测试、不改生产**：B01 的定位是「多属**复验 + 取证**；确认缺陷后才
> 最小改动，且**先写失败测试**」。本轮在真实集合上跑出的 22 条用例**全部通过**
> ⇒ **未确认任何生产缺陷** ⇒ 不做生产改动（详见 `verification.md` §4「缺陷判定」）。

## 2. 取证口径（真实集合上的机械口径）

### 2.1 四道关卡（与 V1.2 批次的替身口径**逐字一致**）

| 关卡 | 实现 | 真实集合上的验证 |
|---|---|---|
| 数量 | `queryDocumentChunksV2("index_run_id == N")` 行数 == `expected_count` | 真实集合直查（`realV2Rows`） |
| 片段集合 | `_chunkSetMatches`：`{chunk_id}` == `v{versionId}r{runNo}s{seq:04d}` | 真实行逐条比对 |
| 片段归属 | `_ownershipMatches`：逐行 `document_id` / `version_id` 落在本 run 上 | 真实行的 `document_id` / `version_id` 字段 |
| 指针 | `_PUBLISH_POINTER_SQL`（单调前进 + 版本守卫） | PG `document_catalog.published_index_run_id` 实读 |

### 2.2 可见性（交付面）口径

- 真实检索：生产同款 `searchDocumentChunksV2`（HNSW，`ef = max(64, topK)`，L2）；
- 交付过滤：生产同款 `_filterHitsByPointer`（命中批次 == catalog 指针，否则丢弃）
  + `_filterHitsByCatalogVisibility`（停用 / 归档 / 关闭 AI 上下文 ⇒ 丢弃）
  + `_filterHitsByEmbeddingIdentity`（模型 / 维度不符 ⇒ 丢弃）；
- 端到端读路径：生产同款 `RagService.searchDocuments`（v2 分支）。

### 2.3 唯一检索标记

`P002V13-<runTag>-<seq:04d>` 写进 chunk 正文（两版同名文件各有自己的 runTag）⇒
命中归属可**逐字**断言（不靠「看起来对」）。

## 3. 隔离设计（本包新增的两条约束）

| 约束 | 原因 | 实现 |
|---|---|---|
| Milvus **每例重建** v2 集合 | integration 每例 TRUNCATE 含 `RESTART IDENTITY` ⇒ `document_index_run.id` 每例从 1 重排 ⇒ 上一例的 `index_run_id == 1` 的行会被本例对账查询命中 ⇒ 对账被污染（**生产不存在**：id 是全局序列） | `_p002_v13_support.resetRealV2Collection()`：每例 drop + 重建 `document_embeddings_v2`；drop 前过 `guardIsolatedDatabase`（默认库 `default` 直接抛错） |
| 读前 **refresh 目录行** | 本模块 `dbSession` 是长会话（`expire_on_commit=False`）⇒ 身份映射里的 `document_catalog` 行仍是**发布前**的旧值 ⇒ 读路径按陈旧指针过滤 | `_delivered()` 读前 `await dbSession.refresh(catalog)`（与既有 `_p002_support.readChain` 同款处理） |

> ⚠️ 第二条是**测试会话形态**问题，**不是产品缺陷**：生产每请求新会话 ⇒ 目录行必然新鲜。

## 4. 合成向量的边界（必须随证据一起读）

本地 embedding 服务（ollama，`:11434`）**未运行** ⇒ 本包用**确定性哈希向量器**
（字符 bigram + 整词计数 + L2 归一，1024 维）产出向量：

- ✅ **可证**：真实集合的行数、chunk_id / 归属字段、指针 CAS、HNSW 检索的
  topK 实际值、距离序、fail-closed 过滤、幂等重放、清理语义；
- ❌ **不可证**：**真实语义模型（bge-m3）下的召回质量**、语义相似度排序的
  业务正确性 ⇒ 登记为**外部待验**（见 `verification.md` §6）。

## 5. 与其它包的关系

| 关系 | 内容 |
|---|---|
| B02（P0-04 Excel 换版） | 消费本包的**版本状态 + 索引标识**（`release-fixture.json` §handoff）⇒ 换版 B 的批次可按同一口径建夹具 |
| C01（P0-03 PDF 混排） | 同上；C01 的候选批次需给出 `version_id` / `run_no` / `chunk_id` 口径 |
| A01（统一知识检索接入） | 消费「读路径 fail-closed 三层过滤」口径与 `topk.csv` 实测读数 |
| B03（发布基线与真实恢复） | 消费 `recovery.md` 的恢复路径实测表 + 隔离集合清理记录 |
| PR #222（P1-01 切片三） | **范围无交集**（执行号贯通）⇒ 未移植其代码 |

## 6. 边界声明

- 不部署生产、不切生产流量、不外发业务内容、不代签验收；
- 业务源（THBI Oracle）**只读**，本包未连；
- 未改其它线负责的接口实现；未改 `document_index_publish_service.py` 的任何语义。
