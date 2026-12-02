# 交付 3（版本化向量与引用）缺口分析 —— 2026-12-02

依据：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §5/§6/§7 交付 3；
现状探查（2026-12-02，全量只读核查，证据 file:line 见正文）。
定位：V0.1 §7 四阶段中阶段 1 已完成、阶段 2 约八成，本分析覆盖阶段 3 全部缺口。

## 一、现状底座（可复用部分）

| 项 | 现状 | 复用价值 |
|---|---|---|
| PG 版本化 | `document_version`（`published_version_id` 发布指针）+ `document_parse_run`（supersedes 审计链）+ `document_block`（review_status/text/locator） | ✅ 交付 3 的 PG 前置全部就绪 |
| Worker 管线 | `document_worker.py`：原子领取/租约/PARSE→INDEX 段/finishJob 原子发布切换（CAS SQL） | ✅ 骨架可复用，INDEX 段需重写 |
| v2 建集合先例 | `milvus_registry_v2.py`（本体/KPI 治理维度）：「新集合 + 全量回填 + 开关回退」工程模式，`add_collection_field` 不可靠已裁决 | ✅ 模式可照搬；字段无关（治理字段 ≠ 文档字段） |
| HNSW 底座 | `_ensureCollection`/`hnswSearchParams`（M=16 efC=200 L2，ef=max(64,limit) 服务端硬校验） | ✅ v2 平移 |
| A5 基准 | 55 语料/85 用例/五项门槛，依赖 `document_id`+`page_number` 两个字段 | ✅ 回归红线：v2 必须保字段 |

## 二、缺口清单（按设计要求逐条，全部为「缺失」）

### G1 — Milvus v2 集合（§5）
现集合 `document_embeddings`：auto_id 主键（非显式 vector_id）、无版本/批次/block 字段、无 partition；
过滤维度仅 `security_level`（检索）+ `document_id`（删除）。字段清单 `milvus_client.py:353-372`。
**缺口**：schema 整体重建（显式主键 + version_id + index_batch + block_ids + parse_run_id + 现有定位字段平移）。

### G2 — document_index_run + 证据清单（§5，**最大结构性缺口**）
- `document_index_run` 表不存在。
- chunk_id = 位置序号 `chunk-{seq}`（`chunk_splitter.py:133-146`），换 parse run 后同序号指向不同内容 ⇒ **不是稳定引用键**。
- 切分输入是内存 blocks，与 `_persistParseRun` 落库的 document_block **无 id 传递**（worker 里两条平行线，`document_worker.py:721-757`）。
- 复核修订（CORRECTED 改 text）不会反映到向量。
**缺口**：index_run 表 + chunk→block_ids 关联 + 向量记录带 parse_run_id/block_ids + chunk_id 稳定化。

### G3 — 候选可见性与提前曝光窗口（§6.4）
Worker INDEX 段 = 「按 document_id 删旧 → 写新 → finishJob 才切发布指针」（`document_worker.py:775-781`）。
**INDEX 完成到发布切换之间，新候选向量已可检索**（提前曝光）；且删旧按 document_id 全删 ⇒ **旧版向量无回滚窗口**（§6.4 要求保留）。
**缺口**：批次状态（CANDIDATE/VERIFIED）+ 检索按发布批次过滤 + catalog 当前向量批次指针 + 旧批次保留与清理。

### G4 — published_version_id 未进检索链路（§6.5）
检索 Milvus expr 仅 security_level（`milvus_client.py:441-446`）；发布指针全仓 grep：检索路径**零命中**
（仅写侧/换版/复核使用）。document_type 过滤是应用层 PG 回查，不下推。
**缺口**：检索前置限定已发布版本/批次 +（顺带）document_type 下推评估。

### G5 — REINDEX 语义 + job 类型（§2/§3）
- job 表**无 job_type 列**（stage 仅 PARSE/INDEX，`document_pipeline_models.py:72-78`）；
- REINDEX = 重跑**全管线**含重新解析（`document_jobs.py:149-168`），违背「重建向量可沿用已确认解析结果」；
- REPARSE/REGRAPH 未实现（REGRAPH 属交付 4，本期不做）。
**缺口**：REINDEX 改为「读目标 parse_run 的 blocks → 切分 → 只跑 INDEX」+ job 语义扩展。

### G6 — 换版后旧向量交互（§6.4/§6.6）
换版 INDEX 按 document_id 全删 ⇒ 无新旧并存 ⇒ 回退（回到上一已验证批次）无从谈起；双读迁移无实现无设计。
**缺口**：与 G3 同根——按批次写、按批次删、发布指针选批次。

### G7 — 测试隔离与契约迁移（工程面）
- document 集合 drop 夹具（`test_rag_clearance.py:268-271`）**未过 `guardIsolatedDatabase` 闸门**（裸 pytest 防线仅剩 conftest env 钉库一层——曾发生「裸 pytest 删空线上向量」事故）；
- 集合名硬编码、未进 `milvus_collections.py` SSOT；
- ~15+ 处 monkeypatch `insertDocumentChunks/deleteDocumentChunks` 的 stub 语义需随 v2 同步；
- 字段契约测试 `test_milvus_document_fields.py` 需重写。

### G8 — 挂账在案
- 孤立对象核对（upload_intent 保留期，批 0 parked M2）——交付 3 相关但可独立成批；
- 换版接口不收 parseProfile（2b-iii-b 挂账）——影响换版后作业指导书关联，与本批弱相关。

## 三、风险与约束

1. **A5 回归红线**：v2 换集合必须保 `document_id`+`page_number` 输出字段；换集合是 A5 必测点（基线 hit@3=0.988）。
2. **线上向量数据**：现集合有真实文档向量 ⇒ 需要**回填**（重嵌入或直接复制？重嵌入成本=embedding 调用×chunk 数；复制=按 document_id 读旧写新）。
3. **Milvus 重启敏感**：ef>=k、flush 配额等既有约束（memory: qa-system-milvus-*）全适用于 v2 集合。
4. **测试会删集合**：隔离夹具改造必须在写入 v2 前完成（G7 先行），否则测试跑一次删一次候选数据。

## 四、建议切分（供裁决）

**方案 A（单大批）**：G1-G7 一次做完。量级≈批 2b-iii-b 的 1.5-2 倍，周期长、终审面大。
**方案 B（两批，推荐）**：
- **批 3a 数据底座**：index_run 表 + chunk→block 链接 + chunk_id 稳定化 + v2 集合 schema + 三条写入路径改造（按批次写）+ 测试隔离加固（G7 先行）。产物：向量全量带版本/批次落 v2，但检索仍走 v1（无行为变化，A5 零风险）。
- **批 3b 发布与检索切换**：批次状态机 + catalog 批次指针 + 候选可见性（检索过滤）+ 发布/回退 + REINDEX 语义修正 + 双读迁移 + v1 下线 + A5 切换验证。

方案 B 的关键收益：3a 结束时系统行为零变化（v2 只是影子写），风险隔离；3b 的切换有 A5 + 验收清单兜底。

## 五、明确不在本交付范围（沿设计稿）

- REGRAPH / Neo4j 文档证据（交付 4）
- 音视频（交付 4）
- 完整复核工作台 UI（阶段 2 残余，独立批）
- 孤立对象核对（独立小批，可与 3a 并行）
