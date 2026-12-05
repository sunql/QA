# 变更：2026-12-05-effective-time-publish-gate

- **日期**：2026-12-05
- **作者**：Claude / 4 任务批次（每任务独立审查 + 修复轮；Task 4 控制器执行端到端）
- **Phase**：交付 3 缺项 —— 生效时间闸门
- **状态**：**done**（4 任务收口；真栈冒烟 + A5 回归回填）
- **关联变更**：[批 3b 发布与检索切换](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)（本批消费其发布链）
- **迁移版本**：**无**
- **设计稿**：`docs/superpowers/specs/2026-12-05-effective-time-publish-gate-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-effective-time-publish-gate.md`
- **分支**：`feat/effective-time-publish-gate`

---

## 1. 需求

V0.1 设计稿 §2「新版本验证完成且满足生效时间后才替换当前发布版本」、§6.4「未来生效的候选版由周期
任务重新检查」的补齐。现状：`effective_at` 已由上传/换版写入，但发布链从不读它——索引一完成就无条件
替换在服务版本。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 闸门纯函数 + `writeV1`/`deferPointer` + Worker/INDEX_ONLY 接入 | done 审查通过（修复轮 1） | `73fad46b` + `3f95e131` |
| 2 | `promoteDueVersions` 到期促进 + runOnce 空闲轮接线 | done 审查通过（修复轮 1） | `60badf26` + `4b86ba35` + `24239cde` |
| 3 | `/processing` 加 `publishState`/`effectiveAt` | done 审查通过（修复轮 1） | `8291ec0f` + `f6d3b811` |
| 4 | 端到端验证 + A5 + 文档收口 | done | 本 commit |
| — | **终审修复波**（回退排除延后批次 / 非 PENDING 不延后 / 到期补条款抽取 / 促进批量上限） | done 复审 CLEARED | `87bd4236` |

## 3. 关键实现

### 3.1 语义

- `effective_at` 为空或 ≤ 今天（UTC）⇒ 索引完成即发布（现状逐字不变）。
- 未来生效 ⇒ 解析 + v2 影子写 + 对账照常（run VERIFIED）；**不写 v1**、不切 v2 指针、不切版本指针/
  投影；版本保持 PENDING；job 仍 SUCCEEDED。
- 只有 **PENDING 且未到期** 才延后：`PUBLISHED + 未来 effective_at`（legacy 同步上传 / ARCHIVE_ONLY 可达）
  REINDEX 时照常写 v1/切指针（版本指针由 `_buildVersionPublish` 非 PENDING 守卫保持不动）。

### 3.2 为什么跳过 v1

v1 集合按 `document_id` 删旧写新、无版本维度（`_writeV1`）；若未来版本照常写 v1，默认
`DOCUMENT_VECTOR_COLLECTION=v1` 下旧版会立即被替换，闸门失效。到期由 `INDEX_ONLY` 任务经既有链路
补写 v1（唯一写路径，不新造发布事务/不从 v2 反推）。

### 3.3 组件

| 组件 | 职责 |
|---|---|
| `document_version_publish_gate.py` | `isVersionPublishDue` / `todayUtc`；`gatedVersionPublish(snapshot, publishDue=)`；`runGatedIndexAndPublish`（只算一次到期，派生 writeV1/deferPointer） |
| `document_index_service.runIndexForVersion(writeV1=True)` | v1 段可跳过；默认保持既有行为 |
| `document_index_publish_service.verifyAndPublishIndexRun(deferPointer=False)` | `True` ⇒ run 仍 VERIFIED、跳过指针 CAS；返回加性 `deferred` |
| `document_version_promotion_service.py` | `promoteDueVersions`：PENDING + 到期 + catalog 最新版本 + 有 READY parse_run + 无活动任务 + 最新 job 非 FAILED ⇒ 登记 `INDEX_ONLY/INDEX/QUEUED`；`promoteDueVersionsThrottled` 60s；绝不抛 |
| `runOnce` 空闲分支 | 调用节流促进 |
| `GET /processing` | 加性 `publishState`（PUBLISHED / AWAITING_EFFECTIVE）+ `effectiveAt` |
| 回退端点 | `_resolveRollbackTarget` 两条路径都排除 **PENDING 版本**的延后批次（显式指定 ⇒ 409），防提前曝光/版本-索引不一致 |
| 条款抽取 | 全量管线仅 `publishDue` 时抽取；INDEX_ONLY 发布后补抽取（延后时 0 次，到期发布后 1 次） |
| 促进批量 | `PROMOTE_BATCH_LIMIT=50`，剩余候选下轮继续 |

### 3.4 FAILED 语义（防重试风暴）

促进候选要求「该 catalog 最新一条任务不是 FAILED」：任务 3 次失败进入 FAILED 后**停止自动促进**，
需人工 RETRY（RETRY 把同一行变 QUEUED ⇒ 活动条件继续挡住；再次成功后恢复促进）。这比设计稿失败表
更宽（任意 kind 的 FAILED 都会挡），是有意为之并在此登记：**操作者看到一个 FAILED 任务时必须 RETRY，
而不是等自动重试**。

## 4. 已知限制

- 同步上传（legacy `ensureSyncVersion`）不 gate（A5/脚本依赖即时发布）。
- `effective_at` 为日期粒度，不精确到时分；统一 UTC 日期。
- 到期不重新对账/再验证（复用既有发布链）。
- 首次发布即未来生效 ⇒ 指针保持 NULL（v2 fail-closed），到期后才可见。
- 促进节流为模块级 60s；多 Worker 实例下每个实例各自节流（候选查询幂等 + 活动任务唯一索引兜底）。
- `IntegrityError` 约束名判别在 asyncpg 下取 `exc.orig.__cause__` 才可靠（当前分支惰性但安全）。
- **UTC 日期语义**：`effective_at` 按 UTC 日界生效（北京时间 08:00 当天才到期）；运维/业务需知悉 +8h 后果。
- `document_worker.py` 终审后 **恰好 800 行**（上限边缘，无余量）；`promoteDueVersions` 批量截断无 ORDER BY（每轮最多 50，剩余下轮）。
- 延后版本仍会 stamp `vectorized_at`，文档列表 UI 会显示「已向量化」而不轮询 `/processing`（`publishState` 目前仅 API 可观测，前端消费另批）。
- legacy 手动「向量化」路径不 gate：对未来的 PENDING 版本点击手动向量化可提前写 v1/v2（既有边界，runbook 提示）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 无迁移/新表/新状态；`job.kind` 沿用 FULL/INDEX_ONLY |
| 后端 | 新 gate/promotion 服务；`runIndexForVersion`/`verifyAndPublishIndexRun` 加性参数；Worker 与 INDEX_ONLY 接入；`/processing` 加性字段 |
| 前端 | 无改动（新字段可选消费） |
| 测试 | 纯函数 / Worker 延后+正常+延后 INDEX_ONLY / 促进 8+ / E2E / processing 5 |

## 6. 硬验收项

- 未到期：job SUCCEEDED、v1 未写、v2 run VERIFIED、两个指针不动、版本 PENDING。
- 到期/过去/空：与现状逐字一致。
- 完整管线与 INDEX_ONLY 都受闸门约束。
- 促进条件/幂等/并发/FAILED 阻断；绝不抛。
- E2E：延后 → 到期 → 自动促进 → INDEX_ONLY 发布（v1 补写 + 切版 + 旧版 SUPERSEDED）。

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 纯函数 | 7 passed |
| Worker（含 3 个闸门用例 + 延后 INDEX_ONLY） | 29→ 全绿 |
| 促进 | 47 passed（含跨 catalog 变异判别、FAILED/RETRY/SUCCEEDED、漂移守卫） |
| `/processing` | 5 passed + 回归 21 |
| 批内回归（8 文件） | **123 passed + 2 既有基线红**；终审修复后 5 文件 **82 passed（含 real_milvus）** |
| ruff（改动文件） | 新文件 0；既有 B008 9 处（document_jobs.py 既有债） |
| worker 行数 | **797 / 800** |

## 8. 部署验证（真栈冒烟，2026-12-05）

重建后端镜像 + 重打 `qa-backend:offline` + recreate backend/worker（无迁移）：
1. 上传 v1（ALPHA，effective 空）⇒ 发布（version 97 / run 76），检索命中 ALPHA；
2. 换版 v2（BRAVO，effective +7d）⇒ job 27 SUCCEEDED；版本 98 PENDING；指针仍 97/76；
   `processing.publishState=AWAITING_EFFECTIVE`、`effectiveAt=2026-12-12`；BRAVO 检索不到；
3. 改 `effective_at=current_date` ⇒ ≤60s 后自动出现 `INDEX_ONLY` job 28 → SUCCEEDED；
   版本 98 PUBLISHED、97 SUPERSEDED、指针 98/78；BRAVO 检索第 1 命中、ALPHA 不再命中；
   `processing.publishState=PUBLISHED`。
4. **A5（v2 + `--corpus-only`）**：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0 —— 逐项等于基线。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-effective-time-publish-gate-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-effective-time-publish-gate.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「生效时间闸门」节
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §2、§6.4
