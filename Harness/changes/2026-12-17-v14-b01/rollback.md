# B01 · V1.4 真实语义召回与版本恢复 — 回退方案

## 1. 本包的可回退面（极小）

本包**零生产代码改动** ⇒ 回退面 = **新增的两个测试文件 + 一个测试夹具模块 + 本归档目录**：

| 文件 | 性质 | 回退动作 |
|---|---|---|
| `backend/app/tests/integration/_v14_b01_support.py` | 新增测试夹具（非测试文件，不进 CI 分片） | 删除 |
| `backend/app/tests/integration/test_v14_b01_real_semantic.py` | 新增测试文件（5 条） | 删除 |
| `backend/app/tests/integration/test_v14_b01_publish_recovery.py` | 新增测试文件（7 条） | 删除 |
| `backend/app/tests/unit/test_v14_b01_hnsw_inventory.py` | 新增单元测试（2 条） | 删除 |
| `Harness/changes/2026-12-17-v14-b01/` | 归档证据 | 保留（证据不随代码回退而删） |

```bash
# 整体回退（推荐：保留归档证据，只撤代码）
git rm backend/app/tests/integration/_v14_b01_support.py \
       backend/app/tests/integration/test_v14_b01_real_semantic.py \
       backend/app/tests/integration/test_v14_b01_publish_recovery.py \
       backend/app/tests/unit/test_v14_b01_hnsw_inventory.py
```

**无迁移、无接口契约变化、无生产配置变化** ⇒ 回退不触碰任何生产行为。
删除后既有 `test_p0_02_acceptance.py` / `test_p0_02_batch1_recheck.py` /
`test_p0_02_v13_real_milvus.py` / `test_p0_02_v13_recovery.py`
**逐字不受影响**（本包未改这四处的任何一行）。

## 2. 回退触发条件

| 条件 | 说明 |
|---|---|
| 新增测试在 CI 上不稳定 | 每例 drop + 重建 v2 集合（Milvus 集合重建约 1–3s）+ flush 超时用例较慢 ⇒ **分片耗时上升**（本包 14 条实测约 105s） |
| 新增测试与其它线争用 Milvus | 本包只在**隔离库** `qa_v14b01`（CI 为 `qa_ci`）里 drop v2 集合 ⇒ 同分片内其它文件若依赖 v2 集合的**既有行**会被清掉（集合本身会被 `ensureDocumentCollectionV2()` 重建） |
| 真实 embedding 端点不稳定 | 本包 12 条 integration 用例在端点不可用时**整体 skip**（不是红）⇒ 端点抖动只会让本包「不取证」，不会让 CI 红 |
| HNSW 守卫误报 | `test_v14_b01_hnsw_inventory.py` 的清单若与实际调用点漂移（**新增** Milvus 检索调用点）⇒ 本守卫会红 ⇒ 这是**预期行为**（须先登记再改），不是回退理由 |
| 有人误把本包结论当语义质量放行依据 | `design.md` §3 / `verification.md` §4.2 已声明「结论限自撰语料」；删除本包即消除该风险 |

## 3. 回退演练结果（本轮实测）

任务书 §6「回退验证　恢复上次 verified 指针，保留异常 run，只清本轮带独立标记的集合」。

| 演练项 | 命令 / 节点 | 实测 |
|---|---|---|
| **恢复上次 verified 指针** | `test_b0104_rollback_restores_old_version_and_query` | ✅ `rollbackToVerifiedRun` ⇒ 返回 `fromIndexRunId=runV2` / `toIndexRunId=runV1`，与 PG 实读指针逐字一致；固定提问回到 **v1** 真值；v2 批次零交付；交付项 `version_id` / `index_run_id` 全指 v1 |
| **保留异常 run** | `test_b0103_wrong_ownership_blocks_publish` + `test_b0103_flush_timeout_without_data_must_not_publish` | ✅ 被拒候选批次保持 `WRITTEN` / `FAILED` + 错误码（`INDEX_V2_PUBLISH_CHUNK_MISMATCH` / `INDEX_V2_FLUSH_UNKNOWN`）；其向量**仍在集合里**（证据未删） |
| **只清本轮带独立标记的集合** | `test_b0104_isolated_cleanup_leaves_no_residue` | ✅ 只 drop **隔离库** `qa_v14b01.document_embeddings_v2`（4 行 → 0，集合不存在）；`default` 库**未被创建/删除**任何 v2 集合（`guardIsolatedDatabase` 物理拦截）；收尾 fixture 另按 `document_id` 逐文档清行 |
| **不重写（超时已落库）** | `test_b0103_flush_timeout_readback_before_any_rewrite` | ✅ 写入只发生 1 次 ⇒ 读回 4 行 == 期望 4 行（无「同 vector_id 两行」）⇒ 可正常发布 |
| **撤回本次发布适配后保留既有发布语义** | 本包零生产改动 | ✅ 无生产文件可撤；既有 C01–C04 / X01 / X02 / V13-01 / V13-02 语义逐字不变（V1.3 22 条复跑全绿） |
| **冲突项** | — | **无**（本包未改生产文件 ⇒ 无冲突面） |

## 4. 回退后复验

```bash
cd backend
python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py \
  app/tests/integration/test_p0_02_v13_recovery.py
```

预期：全部通过（本包三个文件已删 ⇒ 与基线 `b1c0e5a7` 的行为一致）。

## 5. 回退对下游的影响

| 下游 | 影响 |
|---|---|
| A01 / B02 / C01 / B03 | 已交付的 `handoff-manifest.json` **仍有效**（口径来自既有生产代码，与本包测试件无关）；本包删除后**不再**有新一批版本清单产出 ⇒ 下游若需再取证，按 `verification.md` §6 复跑配方即可 |
| 归档证据 | **保留**（`Harness/changes/2026-12-17-v14-b01/` 不随代码回退而删） |
