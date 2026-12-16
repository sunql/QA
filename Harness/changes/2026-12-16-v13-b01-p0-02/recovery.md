# B01 · P0-02 恢复路径实测记录（T07 / T08）

> 环境：真实 PostgreSQL（`qa_metadata_test_v13b01`）+ **真实 Milvus v2 集合**
> （逻辑库 `qa_v13b01`）+ Neo4j `bolt://localhost:7688`。
> ⚠️ 向量为**确定性合成向量**（本地 embedding 服务未运行）⇒ 本表证的是
> **机械口径**（行数 / 归属 / 指针 / 过滤 / 幂等），**不证**语义召回质量。

## 1. 恢复路径现状（复用既有实现，本包只补真实集合取证）

| 故障 | 恢复机制（既有实现） | 本轮真实集合取证节点 | 实测结论 |
|---|---|---|---|
| flush 超时但**数据已落库** | 复查（`probeWriteLanded`）确认 ⇒ 按已写入记账（`ERROR_CODE_V2_FLUSH_UNKNOWN` 不落），**不重复插入**（幂等靠 `vector_id = i{run}s{seq}` 确定性主键） | `test_b0104_flush_timeout_with_landed_data_is_not_duplicated` | ✅ 行数 3（未增）；批次 `WRITTEN` / `written_count=3` / `error_code=NULL`；可正常发布 |
| flush 超时且**数据确未落库** | 复查未落库 ⇒ 补一次 flush 再查 ⇒ 仍不齐 ⇒ 批次 `FAILED`（`INDEX_V2_FLUSH_UNKNOWN`），可重入 | `test_b0104_flush_timeout_without_data_must_not_publish` | ✅ 集合行数 0；批次 `FAILED`；发布被拒（`published=False`），指针不动（**超时未证实可查不得发布**） |
| 对账查询瞬时异常 | 退避重查（`RECONCILE_ATTEMPTS=3`）⇒ 抖动不把可发布批次钉死 | `test_b0104_reconcile_retries_are_bounded` | ✅ 前两次异常、第三次成功 ⇒ 3 次查询后 `VERIFIED` + `published=True`（**有界重试**） |
| 提交后消息**重复** | 发布指针 CAS 单调前进（`published_index_run_id <= :run_id`）⇒ 重复发布幂等 | `test_b0104_process_restart_replay_is_idempotent` | ✅ 重放后指针不变、Milvus 行数不变（3 → 3） |
| 提交后消息**乱序**（旧批次晚到） | 同上 ⇒ 旧 run 晚到不回滚新批次 | `test_b0104_out_of_order_resend_does_not_roll_pointer_back` | ✅ 旧批次 `VERIFIED` 但 `published=False`；指针仍指向新版 |
| **进程重启**（消费者） | 状态以 DB 行为准（`document_index_run.state`）+ `sweepStaleIndexRuns` 清悬挂（PENDING/WRITING 且超龄） | `test_b0104_process_restart_replay_is_idempotent`（用**新会话工厂**模拟重启） | ✅ 重启后重放发布幂等（指针不动、行数不增） |
| embedding **模型 / 维度变化** | 批次身份（`embedding_model` / `embedding_dimension`，迁移 0214）与当前生效身份比对 ⇒ 不符即**隔离**该批次（`_filterHitsByEmbeddingIdentity`） | `test_b0104_model_or_dimension_change_isolates_old_batch` | ✅ 模型换版 ⇒ 旧批次零交付；维度 1024→512 ⇒ 旧批次零交付（**需重建才能恢复**） |
| 污染候选（错文档 / 错版本 / 缺归属 / 重复块 / 多出一行） | 对账第三关（归属核验）+ 片段集合核验 ⇒ 不符即禁止发布 | `test_b0102_foreign_document_candidate_is_not_published` / `..._wrong_version_...` / `..._legacy_row_...` / `..._duplicate_chunk_row_...` / `..._surplus_row_...` | ✅ 全部 `published=False`、指针不动、错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH` / `INDEX_V2_PUBLISH_SURPLUS_ROWS` |
| 半写中断（批次停 WRITING） | 指针不动 ⇒ 检索侧按指针 fail-closed 丢弃候选片段 | `test_b0102_half_written_candidate_is_not_delivered` | ✅ 候选片段**确在真实集合里**，交付面**零命中**；旧版仍可读 |
| **回退**（切回旧指针） | `rollbackToVerifiedRun`（独立 CAS，允许反向） | `test_b0105_rollback_restores_old_pointer_and_real_query` | ✅ 指针反向切回；真实业务查询回到旧内容；新版批次零交付 |
| **回退目标失效** | `_resolveRollbackTarget`：RETIRED / PENDING 版本 / 非 VERIFIED ⇒ `ConflictError`；不存在 ⇒ `NotFoundError` | `test_b0105_rollback_rejects_invalid_targets` | ✅ 三类目标全部拒绝；指针不动（不静默降级） |
| **恢复任务接线** | `sweepStaleIndexRuns` 由 `document_index_run_open.py::_openIndexRun` 调用（既有接线，**本包未改**） | 仅代码走查（未新增消费者） | ⚠️ 未单独取证（不在本包清单内） |

## 2. 回退演练（撤回本次发布适配，保留既有发布语义）

### 2.1 演练内容

1. **反向切回旧指针**：两版发布（指针 → 新批次）后 `rollbackToVerifiedRun(targetIndexRunId=旧批次)` ⇒
   指针反向切回旧批次；`published_index_run_id` 实读与返回值 `fromIndexRunId` / `toIndexRunId` 逐字一致。
2. **关联索引核对**：旧批次的片段**仍留在集合里**（回退**不删**新批次向量）⇒
   回退面 = 指针；集合面 = 全量（可见性由指针决定）。
3. **真实业务查询**：回退后 `RagService.searchDocuments` 交付**旧批次**内容，新批次片段零交付。
4. **重放幂等**：同一发布事件重放 ⇒ 指针不动、Milvus 行数不增（3 → 3）。
5. **失败候选证据保留**：被拒的污染候选批次保持 `WRITTEN` + 错误码（可重试），其向量**仍在集合里** ⇒ 证据不删。

### 2.2 结论

| 项 | 结论 |
|---|---|
| 撤回本次发布适配后，既有发布语义是否保持 | ✅ 保持（本包**零生产改动**，无回退动作可执行） |
| 冲突项 | **无**（本包未改生产文件 ⇒ 无冲突面） |
| 有效集合是否被误删 | ✅ 未删（回退不删向量；清理只发生在**隔离测试库**的 v2 集合，且有记录） |
| 失败候选证据是否保留 | ✅ 保留（批次行 + 错误码 + 集合行均在） |

## 3. 隔离集合清理记录

| 项 | 值 |
|---|---|
| Milvus 逻辑库 | `qa_v13b01`（**测试隔离库**；`default` 库由 `app/tests/milvus_isolation.py::guardIsolatedDatabase` 物理拦截） |
| 集合 | `document_embeddings_v2` |
| 清理前残留行 | 3（本例批次） |
| 清理后残留行 | **0** |
| 清理动作 | drop + 重建 `document_embeddings_v2`（每例一次 ⇒ 用例间零残留） |
| 证据文件 | `collection-cleanup.csv` |

清理命令（可复跑）：

```bash
cd backend && source /tmp/v13b01.env
uv run python - <<'PY'
from app.infrastructure.milvus_client import _connAlias, ensureDocumentCollectionV2
from app.infrastructure.milvus_collections import DOCUMENT_EMBEDDINGS_V2_COLLECTION
from pymilvus import Collection, utility
ensureDocumentCollectionV2()
if utility.has_collection(DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()):
    Collection(DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()).drop()
ensureDocumentCollectionV2()
print("cleaned", DOCUMENT_EMBEDDINGS_V2_COLLECTION)
PY
```

## 4. 未在本包执行（不伪造）

| 项 | 原因 | 复跑条件 / 命令 |
|---|---|---|
| **真实语义模型（bge-m3）下的召回质量** | 本地 embedding 服务（ollama `:11434`）未运行 ⇒ 用合成向量 | 起 ollama（`EMBEDDING_API_BASE=http://localhost:11434/v1`）后，把 `_p002_v13_support.syntheticEmbedding` 换成真实 embedding 服务，重跑本包两个新文件 |
| 旧库 0205 → 实际头的连续迁移与恢复演练 | 属 B03（P0-06 发布基线与真实恢复）范围，本包无迁移 | 见 B03 任务书 |
| 生产灰度 / 切 `DOCUMENT_VECTOR_COLLECTION=v2` | 门控 Phase 5，未获发布授权 | 获授权后按发版 runbook |
| CI 全量门禁 / 覆盖率 | 本包**未 push** | 合并后由 CI 跑（integration 分片按文件路径哈希切分） |
| `sweepStaleIndexRuns` 的**实际接线**取证 | 不在本包清单（B01.01–B01.05）内 | 见 `document_index_run_open.py::_openIndexRun`；T03 交接 |
