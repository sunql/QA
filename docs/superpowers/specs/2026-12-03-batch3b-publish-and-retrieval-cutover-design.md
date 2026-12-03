# 批 3b：发布与检索切换 —— 设计

> 交付 3 第二批（收官批）。决策已定（用户确认）：**开关直切**（不做长期双读）/
> **每文档保留最近 2 个 VERIFIED 批次** / **A5 对基线零退步**（hit@3≥0.9877 等，跑两次对比逐项不退步）。
> 开工第一项（3a 台账 SSOT）：拆 `document_index_service.py` → `document_backfill_service.py`。

依据：缺口分析 `2026-12-02-delivery3-versioned-vector-gap-analysis.md`（G3-G6）+ 批 3a 底座 +
3b 台账七项（`qa-system-batch3a-versioned-vector.md`）。设计稿 V0.1 §6.4/§6.5/§6.6。

## 目标（按依赖顺序）

1. **T1 拆分（台账第一项）**：`document_index_service.py`(906) 的回填段迁 `document_backfill_service.py`（公开入口签名不变）；`document_pipeline_models.py`(814) 的 DocumentIndexRun 迁独立模块 `document_index_models.py`（或按域判断）；两处 >800 清零。**纯重构，测试全绿不改断言**。
2. **T2 状态机扩展**：index_run state CHECK 加 `VERIFIED`/`RETIRED`（ORM + 迁移 0190 两处同步——Task 3 顾虑 3 的坑）；VERIFIED = 候选批次经对账验证可发布。
3. **T3 catalog 批次指针**：迁移 0190 给 `document_catalog` 加 `published_index_run_id`（可空 BigIntFk → document_index_run，RESTRICT）；发布指针语义 =「当前生效向量批次」。
4. **T4 验证与发布**：Worker INDEX 完成后对账验证（预期主键数/关键片段可读/维度）→ index_run `VERIFIED` → 同事务切 `published_index_run_id`（CAS 式，照 published_version_id 模式）；**候选批次在 VERIFIED 前不可检索**。
5. **T5 检索切换 + 开关**：`searchDocuments` 走 v2（expr 按 published_index_run_id 过滤 + security_level 平移 + document_type 应用层过滤保留）；配置开关 `DOCUMENT_VECTOR_COLLECTION=v1|v2`（默认 v2 上线时切；一键回退 registry_v2 先例）；A5 依赖字段（document_id/page_number）从 v2 记录直出。
6. **T6 回退与清理**：回退 = 指针切回上一 VERIFIED 批次（同文档）；**保留最近 2 个 VERIFIED 批次**，更旧批次按 run 清理（`deleteDocumentChunksV2ByRun`）；v1 停写（开关在 v2 时）但集合保留。
7. **T7 REINDEX 语义修正**：REINDEX job 改为「读目标 parse_run 的 DB blocks → 只跑 INDEX」（跳过 PARSE/重新解析）——job 层加 kind 或复用 stage 语义（实现时定，报告 Interfaces）；REPARSE/REGRAPH 维持不做。
8. **T8 台账收尾**：回填幂等谓词裁决（`_hasWrittenRun` 加 `parse_run_id IS NOT NULL`——内联哨兵 run 不算已回填）；deleteDocument 补清 v2 影子（按 catalog 的全部 index_run 走 deleteByRun）；悬挂 PENDING/WRITING sweep（重开 run 时同版本旧行标 FAILED）；哨兵 run_no 竞态缓解（版本内取号）；构建雷入 runbook（backups/ 47G context + buildx 镜像源黑洞手法）。
9. **T9 A5 切换验证**：`--seed-corpus --run` 真跑（v2 检索）两次，逐项对比基线存档 `run-20261201T061314Z.json` 零退步；退出码 0。

## 明确不做

- 长期双读比对（已裁决开关直切）
- 历史引用 UI（消费方在更后续）
- REPARSE/REGRAPH（交付 4）
- MilvusClient API 迁移（独立技术债）
- 孤立对象核对（独立小批）

## 数据模型（迁移 0190）

```
document_catalog 加列：
  published_index_run_id  BIGINT NULL  FK→document_index_run.id  RESTRICT
    （当前生效向量批次指针；NULL = 尚无已验证批次——兼容存量）
document_index_run CHECK 扩：
  state IN ('PENDING','WRITING','WRITTEN','VERIFIED','RETIRED','FAILED')
  （RETIRED = 被 newer 批次取代/清理标记；ORM INDEX_RUN_STATE_CHECK 同步）
```

⚠️ 0188/0189 的 CHECK 两处同步是 Task 3 顾虑 3 点名的坑——ORM 常量与迁移字符串逐字对称。

## 检索切换语义（T5 核心）

```
searchDocuments(query, ...):
  switch settings.documentVectorCollection:      # 新配置，默认 v1（发布日切 v2）
    v2: hits = searchDocumentChunksV2(
          queryEmb,
          expr = security_level 过滤（clearance 平移）
                 + index_run_id IN (该 catalog 的 VERIFIED run 集合)   # 前置限定
          ...)
        # document_type 过滤沿用应用层 catalog 回查（命中后过滤，批 2b-ii 语义）
    v1: hits = searchDocumentChunks(... 现状)
  回填 document_name（既有逻辑）
```

- **前置限定的实现**：expr 按 `index_run_id` IN VERIFIED 集合——但检索不知道 catalog（按语义检索全库）。
  正确口径：**按 security_level 过滤后，命中后用 index_run_id 对账 catalog.published_index_run_id**——
  Milvus expr 无法先按 catalog 过滤（查询无 catalog 维度）。实现时二选一（报告定）：
  (a) expr 加 `published_batch` 标量字段（写入时由 service 决定该 chunk 是否属于已发布批次——
  但候选期未知未来发布 ⇒ 不可行）；(b) **命中后按 published_index_run_id 过滤**（与 document_type
  过滤同模式；检索仍全库 scope，但只返回当前生效批次）——**推荐 (b)**，与设计稿「检索尽可能前置限定，
  再做权威校验」的分层一致（Milvus 层限密级 = 前置；PG 层限批次 = 权威校验）。
- 受限补召回（§6.5「召回混入过期批次时受限补召回」）：命中被批次过滤丢弃过多时（< top_k 半数）
  warning 记录，不自动补召回（监控位，3b 不做自动补）。

## 发布/回退时序（T4/T6）

```
Worker INDEX 完成 → _shadowWriteV2 WRITTEN（3a 已有）
→ 对账验证（queryDocumentChunksV2 按 index_run_id 计数 == expected_count
   + 抽样关键片段可读 + 维度校验）→ VERIFIED
→ 同事务：catalog.published_index_run_id = index_run.id（CAS 比较 published_version_id）
→ 清理：该 catalog VERIFIED 批次 > 2 ⇒ 最旧批次 RETIRED + deleteDocumentChunksV2ByRun
```

- 回退 = 手动/接口把指针切回上一 VERIFIED 批次（**仅限保留窗口内的 VERIFIED 批次**；RETIRED 批次 = 已按 run 删除 v2 数据，**不可复活**——显式 409，不静默降级；Task 5 实现语义修订）。
- 发布失败的候选批次保持 WRITTEN（不阻塞 v1；v1 是 3a 的现行检索担当）。

## 测试与验收

- T1 纯重构：全部既有测试绿不改断言；两文件行数 ≤800
- 状态机/迁移：0190 round-trip；CHECK 扩展负例；ORM⇄迁移逐字
- 发布链：INDEX→对账→VERIFIED→指针切换（CAS）→清理旧批次（保留 2）；对账失败保持 WRITTEN
- 检索切换：开关两态的行为分叉；v2 路径批次过滤（过期批次命中被丢）；A5 字段直出
- 回退：指针切回上一 VERIFIED ⇒ 检索返回旧批次内容
- REINDEX：只跑 INDEX（不重新解析/不新建 parse_run）
- 台账收尾：回填谓词/删除清 v2/sweep/竞态 各一条回归
- **A5 真跑两次**（切换前后），逐项对比基线零退步（用户裁决口径）
- 容器冒烟：真实样本全管线 → 检索命中 → 回退验证

## 影响面

- 迁移 0190（catalog 加列 + CHECK 扩）先于镜像
- 配置新增 `DOCUMENT_VECTOR_COLLECTION`（默认 v1，A5 验证通过后发布日切 v2）
- worker/documents.py/rag_service/document_index_service 均有改动面
- 台账七项 + 终审新发现全部收敛
