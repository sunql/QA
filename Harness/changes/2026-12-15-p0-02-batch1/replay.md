# P0-02 演练与恢复记录（T07/T08）

> 环境：真实 PostgreSQL（`qa_metadata_test`）+ Milvus v2 集合替身
> （`app/tests/integration/_p002_support.py` 的 `V2Store`）；**未连生产**。

## 1. 恢复路径现状（复用，不重写）

| 故障 | 恢复机制 | 证据节点 |
|---|---|---|
| flush 超时但**数据已落库** | 复查（对账）发现数量齐 ⇒ 不重复插入；幂等靠 `vector_id = i{run}s{seq}` 确定性主键（`insertDocumentChunksV2` 先 delete 后 insert） | `test_c04_flush_timeout_with_landed_data_does_not_duplicate` |
| flush 超时且**数据确未落库** | 批次标 `FAILED`（`INDEX_V2_FLUSH_UNKNOWN`），可重入重跑 | `test_c04_flush_timeout_without_data_marks_run_failed` |
| 对账查询瞬时异常 | 退避重查（`RECONCILE_ATTEMPTS=3`）⇒ 抖动不把可发布批次钉死 | `test_t07_reconcile_query_error_retries_before_failing` |
| 提交后消息重复 / 乱序 | 指针 CAS 单调前进（`published_index_run_id <= :run_id`）⇒ 旧 run 晚到不覆盖新批次；重复发布幂等 | `test_c02_late_run_does_not_overwrite_pointer` |
| 进程重启（消费者） | 状态以 DB 行为准（`document_index_run.state`）+ `sweepStaleIndexRuns` 清悬挂（PENDING/WRITING 且超龄） | `document_index_run_open.py`（恢复任务接线） |
| 向量已写但图未同步 | 图侧按事件补投；图向量最终对账（`kpi_vector_graph_sync` / `syncRegistryV2Embeddings`） | 事件链既有测试 |

> ⚠️ **恢复任务是否实际接线**（T07 完成判据之一）：`sweepStaleIndexRuns` 由
> `document_index_run_open.py` 调用（既有接线，**未改**）；本批只补证，未新增消费者。

## 2. 本批新增的恢复/发布缺口与修复（X01/X02）

### 缺口

发布链对账只校验两件事：**条数齐** + **chunk_id 集合一致**。
⇒ 一个 chunk_id 完全正确、但内容属于**别的文档 / 别的版本**的污染批次会被**放行**
（指针切过去 ⇒ 检索可能返回他人文档内容）。同理，混入**无版本归属**的旧 v1 遗留行
也会被放行（缺归属却进正式结果）。

### 修复（最小）

`document_index_publish_service`：

- 对账输出字段追加 `version_id`；
- 新增 `_ownershipMatches(rows, expectedDocumentId, expectedVersionId)`：
  逐行核 `document_id` == 该 catalog 的 document_id、`version_id` == 该 run 的
  version_id；行**缺归属**（`version_id` 为 0 / 缺失 / 非数字）⇒ 判不符；
- 不符 ⇒ 与集合错配共用错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH`（都属于
  「写进去了但写错了」），**保持 WRITTEN 可重试**，指针不动；
- 调用方传 `expectedDocumentId`（读 catalog）与 `expectedVersionId`（run.version_id）。

RED→GREEN 证据：`test_p0_02_batch1_recheck.py` 4 条（修复前 3 失败 / 1 通过）。

## 3. 四种状态的回退/拒绝口径（T08）

见 `release-fixture.json`：有效 / 候选 / 退役 / 不可恢复。

- **回退目标已失效**（RETIRED）⇒ `ConflictError`，不复活；
- **回退目标属于待生效版本**（PENDING）⇒ `ConflictError`；
- **回退目标非 VERIFIED** ⇒ `ConflictError`；
- **并发发布已动指针** ⇒ `ConflictError`（可重试）。

## 4. 未在本批执行（不伪造）

| 项 | 原因 |
|---|---|
| **真实 Milvus 集合**上的可见性复跑（隔离集合 + 真实 topK 与归属对账） | 本批用集合替身（生产同款过滤 `_filterHitsByPointer`）；真实 Milvus 复跑需隔离集合与时间窗，未执行 |
| 旧库 0205 → 实际头的连续迁移与恢复演练 | 属 P0-06/P0-09 联合批次，本包无迁移 |
| 生产灰度 | 禁止在本包执行 |
