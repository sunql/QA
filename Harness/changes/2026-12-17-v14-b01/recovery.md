# B01 · V1.4 恢复路径实测记录（B01.03 / B01.04）

> 环境：真实 PostgreSQL（`qa_metadata_test_v14b01` @ 5434）+ **真实 Milvus v2 集合**
> （逻辑库 `qa_v14b01`）+ Neo4j `bolt://localhost:7688` + **真实 embedding 模型**
> （`omlx` / `bge-m3-mlx-8bit` / 1024 维 / 本机回环 `:8888`）。
> ⚠️ 与 V1.3 的差别：向量是**真实模型**输出 ⇒ 本表既证机械口径（行数 / 归属 /
> 指针 / 过滤 / 幂等），**也证语义口径**（真值召回 / 排名 / 漏召）。

## 1. 恢复路径实测表（真实模型 + 真实集合）

| 故障 / 场景 | 恢复机制（既有实现，本包未改） | 本轮取证节点 | 实测结论 |
|---|---|---|---|
| flush 超时但**数据已落库** | 复查确认 ⇒ 按已写入记账，**不重复插入**（幂等靠 `vector_id = i{run}s{seq}` 确定性主键） | `test_b0103_flush_timeout_readback_before_any_rewrite` | ✅ 写入**只发生 1 次**（`calls == [4]`）；读回 4 行 == 期望 4 行（**未重写**）；chunk_id 集合逐条相符；发布 `VERIFIED` + `published=True`；指针指向该批次；交付后再读回仍 4 行 |
| flush 超时且**未证实可查** | 批次 `FAILED`（`INDEX_V2_FLUSH_UNKNOWN`）⇒ 不得发布 | `test_b0103_flush_timeout_without_data_must_not_publish` | ✅ `written=0` / `status=FAILED` / `error_code=INDEX_V2_FLUSH_UNKNOWN`；读回集合 **0 行**；发布 `published=False`；**指针不动**（`None`） |
| 数量同但**归属错**（version_id 错） | 对账第三关（归属核验）⇒ 禁止发布 | `test_b0103_wrong_ownership_blocks_publish` | ✅ 集合行数与 chunk_id 集合**都对**，但 `version_id` 落在别的版本 ⇒ `published=False`、批次保持 `WRITTEN`、`error_code=INDEX_V2_PUBLISH_CHUNK_MISMATCH`、**指针不动** |
| 存储可见 ≠ 交付有效 | 检索侧按 `catalog.published_index_run_id` fail-closed 丢弃未发布批次 | `test_b0103_publish_requires_verified_count_ids_and_ownership` | ✅ 指针未切时：集合里 4 行可查（存储可见）+ 真实模型能召回真值（语义有效）+ **生产读取路径 0 条**（交付无效）；发布后交付面出现且 `index_run_id` / `version_id` / `document_id` 逐条正确 |
| **换版**（同名文档 v1.0 → v2.0，真值改写） | 指针 CAS 单调前进 + 版本守卫（`MAX(document_version.id)`） | `test_b0102_two_versions_same_document_different_wording` | ✅ 指针 `runV1 → runV2`；固定提问命中**新版**真值（措辞与提问不同 ⇒ 语义命中）；旧版零交付；交付项 `version_id` = 新版版本 id（历史定位一致） |
| **恢复旧指针**（回退） | `rollbackToVerifiedRun`（独立 CAS，允许反向） | `test_b0104_rollback_restores_old_version_and_query` | ✅ 返回 `fromIndexRunId=runV2` / `toIndexRunId=runV1`；指针实读 = `runV1`；固定提问回到 **v1** 真值；v2 批次零交付；交付项 `version_id` / `index_run_id` 全指 v1 |
| **重复运行**（重放发布） | 指针 CAS 单调（`<=` ⇒ 同批次幂等空写） | `test_b0104_repeat_publish_is_idempotent` | ✅ 第二次发布 `state=VERIFIED`；指针不动；集合行数 4 → 4（**不增**） |
| **隔离清理** | 每例 drop + 重建 v2 集合（仅隔离库） | `test_b0104_isolated_cleanup_leaves_no_residue` | ✅ 清理前 4 行 → drop 后集合**不存在**；`default` 库**未 drop**（`guardIsolatedDatabase` 物理拦截）；记录见 `collection-cleanup.csv` |
| **大 limit 检索 + 断连重连** | 统一函数 `hnswSearchParams` 的动态 `ef=max(64, limit)` | `test_b0101_search_with_limit_above_64_after_reconnect` | ✅ `limit=80 ⇒ ef=80`（≥ limit）；断连后自动重连；检索**未抛** Milvus code=65535 拒搜；命中 4 条 |
| 对账查询瞬时异常 | 退避重查（`RECONCILE_ATTEMPTS=3`） | V1.3 已取证（`test_b0104_reconcile_retries_are_bounded`） | ✅ **沿用 V1.3 证据**（本轮未改该路径 ⇒ 不重跑） |
| 进程重启 / 乱序重发 / 模型维度变化 | 批次状态以 DB 为准 + 指针单调 + 身份闸隔离 | V1.3 已取证（`test_p0_02_v13_recovery.py`） | ✅ **沿用 V1.3 证据**（本轮未改该路径 ⇒ 不重跑） |

## 2. 回退演练（撤回本轮发布适配，保留既有发布语义）

### 2.1 演练内容

1. **反向切回旧指针**：两版发布（指针 → v2 批次）后 `rollbackToVerifiedRun(targetIndexRunId=旧批次)` ⇒
   指针反向切回旧批次；返回值 `fromIndexRunId` / `toIndexRunId` 与 PG 实读逐字一致。
2. **关联索引核对**：旧批次的片段**仍留在集合里**（回退**不删**新批次向量）⇒
   回退面 = 指针；集合面 = 全量（可见性由指针决定）。
3. **真实业务查询**：回退后 `RagService.searchDocuments` 交付**旧批次**内容，新批次片段零交付。
4. **重放幂等**：同一发布事件重放 ⇒ 指针不动、Milvus 行数不增（4 → 4）。
5. **失败候选证据保留**：被拒的归属污染候选批次保持 `WRITTEN` + 错误码（可重试），其向量**仍在集合里** ⇒ 证据不删。

### 2.2 结论

| 项 | 结论 |
|---|---|
| 撤回本轮发布适配后，既有发布语义是否保持 | ✅ 保持（本包**零生产改动** ⇒ 无回退动作可执行） |
| 冲突项 | **无**（本包未改生产文件 ⇒ 无冲突面） |
| 有效集合是否被误删 | ✅ 未删（回退不删向量；清理只发生在**隔离测试库**的 v2 集合，且有记录） |
| 失败候选证据是否保留 | ✅ 保留（批次行 + 错误码 + 集合行均在） |

## 3. 隔离集合清理记录

| 项 | 值 |
|---|---|
| Milvus 逻辑库 | `qa_v14b01`（**测试隔离库**；`default` 库由 `app/tests/milvus_isolation.py::guardIsolatedDatabase` 物理拦截） |
| 集合 | `document_embeddings_v2` |
| 清理前残留行 | 4（本例批次） |
| 清理后残留行 | **0**（集合已 drop） |
| 清理动作 | 每例 drop + 重建 `document_embeddings_v2`（用例间零残留）；收尾 fixture 按 `document_id` 逐文档清行 |
| 证据文件 | `collection-cleanup.csv` |

清理命令（可复跑，**只作用于隔离库**）：

```bash
cd backend
export MILVUS_DB_NAME=qa_v14b01          # 隔离库；default 会被闸门拦死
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

## 4. 未执行 / 未覆盖（明确登记）

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 生产 Milvus（`default` 库）上的取证 | `guardIsolatedDatabase` 物理拦截；生产灰度未授权 | 生产发布授权后单独执行（不在本包范围） |
| 生产 `DOCUMENT_VECTOR_COLLECTION=v2` 切换后的端到端语义检索 | 门控 Phase 5，未获发布授权 ⇒ **不可启用** | 切换授权 + 生产索引回填完成后重跑本包套件（命令见 `verification.md` §6） |
| 换 embedding 模型 / 维度的重建演练 | 会污染既有批次身份 ⇒ 属重建债（P1-07 口径） | 换版窗口 + 重建脚本 `scripts/backfill_milvus_embeddings.py` |
| 对账重试 / 进程重启 / 乱序重发 / 模型维度变化 | **沿用 V1.3 同路径证据**（本轮零生产改动 ⇒ 路径未变） | 若发布链代码变更 ⇒ 重跑 `test_p0_02_v13_recovery.py` |
| 中文业务真实语料的召回质量 | 任务书限定「样本限只读脱敏副本」；本包用**自撰**语料 ⇒ 结论不可外推到业务语料 | 拿到脱敏真实语料后，用同一 `handoff-manifest.json` 的配方复跑 |
