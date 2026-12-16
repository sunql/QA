# B01 · P0-02 真实向量发布与恢复 — V1.3 任务清单（B01.01–B01.05）

> 任务书 §3「本轮执行清单」。逐项登记：**已有证据 / 仅补测 / 需修改 / 外部待验**。

| 编号 | 任务书要求 | 本轮动作 | 登记 |
|---|---|---|---|
| **B01.01** | T04 隔离 Milvus 集合建立两版同名文件和唯一检索标记。记录模型、维度、运行号、实际 topK、PG 指针、命中归属及时间 | 真实库 `qa_v13b01` 内建 v2 集合；同名文件 `到货明细.txt` 的**两个版本**（v1.0 / v2.0）各自独立 index_run；正文带 `P002V13-<tag>-<seq>` 唯一标记；实测读数落 `topk.csv`（模型 `bge-m3:latest` / 维度 1024 / `run_no` / 请求 topK 10 / **实际命中 6 条**（集合内仅 6 行 ⇒ Milvus 返回 min(topK, 可用行数)）/ PG 指针 / 命中归属 `index_run_id`·`version_id`·`document_id` / 距离序） | **仅补测**（真实集合取证；生产语义未改） |
| **B01.02** | T05 先写错文档、错版本、缺归属和重复块，再测两个候选并发、旧运行迟到及半写中断。核对指针与事件只成功提交一次 | 四类污染候选（错 `document_id` / 错 `version_id` / 缺归属 `version_id=0` / 重复 chunk / 多出一行）**真实写入集合**后发布 ⇒ 全部**禁止发布**（错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH` / `INDEX_V2_PUBLISH_SURPLUS_ROWS`，指针不动）；两个候选**并发**争用旧指针 ⇒ 指针单调前进到较大 run id 且只提交一次；旧运行迟到 ⇒ VERIFIED 但不回滚指针；半写中断（批次停 WRITING）⇒ 片段确在集合里但**零交付**、旧版仍可读 | **仅补测**（真实集合故障注入；无缺陷 ⇒ 未改生产） |
| **B01.03** | T06 经原读取路径验证旧版、候选、发布、回滚四态。旧版高相似不得覆盖有效版，失权和禁用不交付 | 四态全部经**生产读取路径** `RagService.searchDocuments`（v2 分支）核验；旧版高相似：查询串逐字等于旧版片段正文 ⇒ 真实检索 **top1 就是旧版片段**（距离 0）⇒ 交付面仍只有指针批次（旧版零交付）；失权：停用 / 归档 / 关闭 AI 上下文 ⇒ 交付 0 条 | **仅补测**（真实集合 + 原读取路径；无缺陷 ⇒ 未改生产） |
| **B01.04** | T07 模拟 flush 超时、进程重启、乱序重发、模型或维度变化。先复查状态再有界重试，维度变化隔离重建，超时未证实可查不得发布 | flush 超时**已落库** ⇒ 复查确认后按已写入记账、**行数不增**（不重复插入）⇒ 可正常发布；flush 超时**未证实可查** ⇒ 批次 `FAILED` + `INDEX_V2_FLUSH_UNKNOWN` ⇒ **不得发布**（指针不动）；对账查询瞬时异常 ⇒ **有界重试**（3 次命中，2 次退避后成功）；进程重启（**新会话工厂**）重放发布 ⇒ 指针不动、行数不增（幂等）；乱序重发（先新版后旧版）⇒ 指针不回滚；模型换版 / 维度变化 ⇒ 旧批次**被隔离**（零交付，需重建） | **仅补测**（真实集合故障注入；无缺陷 ⇒ 未改生产） |
| **B01.05** | T08 反向切回旧指针与关联索引，核对真实业务查询和重放幂等，附隔离集合清理记录 | `rollbackToVerifiedRun` 反向切回旧批次（`fromIndexRunId` → `toIndexRunId` 实读）⇒ 真实业务查询回到旧内容、新版批次零交付；非法回退目标（不存在 / 非 VERIFIED / RETIRED）⇒ 拒绝（NotFound / ConflictError），指针不动；重放发布 ⇒ 指针不动、Milvus 行数不增；**隔离集合清理记录** ⇒ 删除隔离库的 `document_embeddings_v2` 后残留行归零（3 → 0），记录落 `collection-cleanup.csv` | **仅补测**（真实集合回退演练 + 清理记录；无缺陷 ⇒ 未改生产） |

## 复验矩阵（原编号 → 本轮节点）

| 原编号 | 本轮验证节点 | 结论 |
|---|---|---|
| P0-02.C01 旧版有效、候选写到一半中断 | `test_b0102_half_written_candidate_is_not_delivered` | ✅ 真实集合复验通过 |
| P0-02.C02 两个运行并发争用旧指针 | `test_b0102_two_candidates_concurrent_pointer_commits_once` + `test_b0102_late_old_run_does_not_overwrite_pointer` | ✅ 真实集合复验通过 |
| P0-02.C03 片段数量相等但 ID 不符 / 向量不可见 | `test_b0102_duplicate_chunk_row_blocks_publish` + `test_b0102_surplus_row_blocks_publish` | ✅ 真实集合复验通过 |
| P0-02.C04 flush 超时后实际已落库 | `test_b0104_flush_timeout_with_landed_data_is_not_duplicated` + `test_b0104_flush_timeout_without_data_must_not_publish` | ✅ 真实集合复验通过（**两种形态**） |
| P0-02.C05 提交后消息重复、乱序或进程重启 | `test_b0104_process_restart_replay_is_idempotent` + `test_b0104_out_of_order_resend_does_not_roll_pointer_back` + `test_b0104_reconcile_retries_are_bounded` | ✅ 真实集合复验通过 |
| P0-02.C06 发布后旧缓存命中、禁用或删除 | `test_b0103_old_version_high_similarity_does_not_override` + `test_b0103_revoked_or_disabled_catalog_is_not_delivered` | ✅ 真实集合复验通过 |
| P0-02.C07 回退目标已失效或权限收回 | `test_b0105_rollback_rejects_invalid_targets` + `test_b0105_rollback_restores_old_pointer_and_real_query` | ✅ 真实集合复验通过 |
| P0-02.X01 正确 ID 集合但错误文档或版本 | `test_b0102_foreign_document_candidate_is_not_published` + `test_b0102_wrong_version_candidate_is_not_published` | ✅ 真实集合复验通过 |
| P0-02.X02 旧无版本数据与当前候选共存 | `test_b0102_legacy_row_without_version_is_not_published` | ✅ 真实集合复验通过 |
| **P0-02.V13-01** 真实检索旧版可查→候选不可见→新版可查→回滚旧版 | `test_b0103_four_states_through_real_read_path` | ✅ 本轮取证通过 |
| **P0-02.V13-02** 向量返回条数相同但归属不符时拒绝发布 | `test_b0102_foreign_document_candidate_is_not_published` / `..._wrong_version_...` / `..._legacy_row_...` / `..._duplicate_chunk_...` | ✅ 本轮取证通过 |

## 本包未做的事（明确边界）

| 项 | 原因 |
|---|---|
| 改生产代码 | 22 条新用例**全部通过** ⇒ 未确认缺陷 ⇒ 按任务书「确认缺陷后才最小改动」不产生生产改动 |
| 真实语义模型（bge-m3）下的召回质量 | 本地 embedding 服务（ollama `:11434`）未运行 ⇒ 用合成向量（见 `design.md` §4）⇒ **外部待验** |
| 旧库迁移演练（0205 → 实际头） | 属 B03（P0-06 发布基线与真实恢复）范围，本包无迁移 |
| 生产灰度 / 切 `DOCUMENT_VECTOR_COLLECTION=v2` | 门控 Phase 5，未获发布授权 ⇒ 禁止在本包执行 |
| CI 全量门禁 / 覆盖率 | 本包**未 push** ⇒ 由 CI 在合并后跑 |
