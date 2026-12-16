# B01 · P0-02 真实向量发布与恢复 — V1.3 回退方案

## 1. 本包的可回退面（极小）

本包**零生产代码改动** ⇒ 回退面 = **新增的两个测试文件 + 一个测试夹具模块**：

| 文件 | 性质 | 回退动作 |
|---|---|---|
| `backend/app/tests/integration/_p002_v13_support.py` | 新增测试夹具（非测试文件，不进 CI 分片） | 删除 |
| `backend/app/tests/integration/test_p0_02_v13_real_milvus.py` | 新增测试文件（13 条） | 删除 |
| `backend/app/tests/integration/test_p0_02_v13_recovery.py` | 新增测试文件（9 条） | 删除 |

```bash
# 整体回退（推荐：保留归档证据，只撤代码）
git rm backend/app/tests/integration/_p002_v13_support.py \
       backend/app/tests/integration/test_p0_02_v13_real_milvus.py \
       backend/app/tests/integration/test_p0_02_v13_recovery.py
```

**无迁移、无接口契约变化、无生产配置变化** ⇒ 回退不触碰任何生产行为。
删除后既有 `test_p0_02_acceptance.py`（12 条）与 `test_p0_02_batch1_recheck.py`（4 条）
**逐字不受影响**（本包未改这两处的任何一行）。

## 2. 回退触发条件

| 条件 | 说明 |
|---|---|
| 新增测试在 CI 上不稳定 | 每例 drop + 重建 v2 集合（Milvus 集合重建约 1–3s）+ flush 超时用例约 30–60s ⇒ **分片耗时上升**（实测本包 22 条 ≈ 228s） |
| 新增测试与其它线争用 Milvus | 本包只在**隔离库**（本地 `qa_v13b01` / CI `qa_ci`）里 drop v2 集合 ⇒ 同分片内其它文件若依赖 v2 集合的**既有行**会被清掉（集合本身会被 `ensureDocumentCollectionV2()` 重建） |
| 合成向量口径被误当作语义结论 | `design.md` §4 已声明边界；删除本包即消除该风险 |

## 3. 回退演练结果（本轮实测）

任务书 §6「回退演练　恢复两个版本指针的一致状态，保留失败候选证据，不删除有效集合」。

| 演练项 | 命令 / 节点 | 实测 |
|---|---|---|
| 恢复两个版本指针的一致状态 | `test_b0105_rollback_restores_old_pointer_and_real_query` | ✅ `rollbackToVerifiedRun` ⇒ `fromIndexRunId` / `toIndexRunId` 与 PG 实读指针逐字一致 |
| 保留失败候选证据 | `test_b0102_*`（5 条污染候选） | ✅ 批次保持 `WRITTEN` + 错误码；其向量**仍在集合里**（证据未删） |
| 不删除有效集合 | `test_b0104_flush_timeout_with_landed_data_is_not_duplicated` | ✅ 行数 3（未增）⇒ 无「重插导致同 vector_id 两行」 |
| 撤回本次发布适配后保留既有发布语义 | 本包零生产改动 | ✅ 无生产文件可撤；既有 C01–C04 / X01 / X02 语义逐字不变 |
| 冲突项 | — | **无**（本包未改生产文件 ⇒ 无冲突面） |

## 4. 回退后复验

```bash
cd backend && source /tmp/v13b01.env
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py
# 期望：16 passed（与 baseline.md 的基线逐字一致）
```

## 5. 残留风险

| 风险 | 说明 | 处置 |
|---|---|---|
| 真实向量可见性仍未在**生产** Milvus 上取证 | 本包在**隔离库**上取证；生产库是 `default`（本地开发库 / 线上库所在处）⇒ `guardIsolatedDatabase` **物理禁止**任何破坏性清理 | 属生产灰度范围（门控 Phase 5），本包不执行 |
| 真实语义模型（bge-m3）下的召回质量未证 | 本地 embedding 服务未运行 ⇒ 合成向量 | 外部待验，见 `verification.md` §6 |
| 删除本包后，V1.2 批次的「真实向量未证」阻塞项回归 | V1.2 归档 `summary.md` §未解除阻塞 #1 仍然挂着 | 删除本包 = 退回「替身口径」状态；**归档证据保留**（`Harness/changes/2026-12-16-v13-b01-p0-02/`）⇒ 该项仍可被下游引用 |
