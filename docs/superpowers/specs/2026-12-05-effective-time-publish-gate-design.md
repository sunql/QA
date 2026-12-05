# 生效时间闸门（交付 3 缺项）—— 设计

> 2026-12-05。V0.1 设计稿 §2「新版本验证完成且满足生效时间后才替换当前发布版本」与 §6.4
> 「未来生效的候选版由周期任务重新检查」的补齐。现状：`document_version.effective_at` 已由
> 上传/换版写入，但发布链从不读它——索引一完成就无条件替换当前在服务版本。

## 目标

未来生效（`effective_at` > 今天）的版本：解析与索引**照常完成并验证**，但**不替换**当前在服务
版本——版本指针、v2 索引指针、catalog 投影与旧版检索结果全部保持不变；到期后由 Worker 周期
任务驱动既有链路完成切换。`effective_at` 为空或 ≤ 今天的版本行为**逐字不变**。

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `app/api/v1/documents.py:1116`、`document_versions.py:499` | 上传/换版写入 `effective_at`（`date`，可空） |
| `app/workers/document_worker.py:236-290` `_applyVersionPublish` | 索引完成即 PENDING→PUBLISHED + 旧版 SUPERSEDED + 刷新 catalog 投影，**不读 effective_at** |
| `app/services/document_index_publish_service.py:270-303` `_promoteAndSwitchPointer` | 对账通过即 VERIFIED + CAS 切 `published_index_run_id`，**不读 effective_at** |
| `app/services/document_index_service.py:93-100` `_writeV1` | v1 集合按 `document_id` 删旧写新，**无版本维度** |
| `app/services/document_sync_index_service.py:161-180` | 同步上传直接 PUBLISHED + 设指针（legacy，不 gate） |
| `app/api/v1/document_jobs.py:192-250` `GET /{catalogId}/processing` | 返回阶段/状态/页数，无生效态 |

## 核心语义

| 情形 | 行为 |
|---|---|
| `effective_at` 为空 / ≤ 今天（UTC 日期） | 维持现状：索引完成即发布 |
| `effective_at` > 今天 | 解析 + v2 影子写 + 对账**照常**（run 落 VERIFIED）；**跳过 v1 删旧写新**、**不切 v2 指针**、**不切版本指针/投影**；版本保持 PENDING；job 仍 SUCCEEDED |
| 到期 | 周期任务为该版本登记 `INDEX_ONLY` 任务 → 既有链路重跑索引段（v1 写 + v2 新 run + 发布）→ 版本指针/索引指针/投影一次切换 |
| 待生效期间又有新换版 | 沿用既有语义：残留 PENDING 被置 SUPERSEDED，新 PENDING 取代；被取代版本不再被促进 |
| 待生效期间用户 REINDEX / REINDEX_INDEX | 仍按闸门判定（未到期 ⇒ 再次延后） |
| 同步上传（legacy） | **不 gate**（A5/脚本依赖即时发布），文档化为已知边界 |

**为什么到期要重跑索引段而不是只切指针**：v1 集合无版本维度，若首次索引就写 v1，旧版在 legacy
检索（`DOCUMENT_VECTOR_COLLECTION` 默认 `v1`）里会被立即替换 ⇒ 闸门形同虚设。故未到期版本**不写
v1**；到期由 `INDEX_ONLY` 任务补写 v1 并发布。代价是未来版本到期时重新 embedding 一次
（与「到期日当天上传」的成本相同）；收益是**只有一条 v1/v2 写路径**（不新造「从 v2 反推 v1」的
第二套写入）。

## 架构与组件

```
上传/换版（effective_at）
   ↓
Worker _executePipeline
   ├─ publishDue = isVersionPublishDue(effective_at, today)
   ├─ runIndexForVersion(..., writeV1=publishDue)        # 未到期：跳过 v1 删旧写新
   ├─ verifyAndPublishIndexRun(..., deferPointer=not publishDue)   # VERIFIED 但不切指针
   └─ PipelineResult(publish=None if not publishDue)     # finishJob 不切版本
   ↓
Worker runOnce 空闲时 → promoteDueVersions()
   └─ 到期 PENDING 版本（且为该 catalog 最新版本、有 READY parse_run、无活动任务）
      ⇒ 登记 kind=INDEX_ONLY、stage=INDEX、state=QUEUED 的任务
   ↓
既有链路（INDEX_ONLY）→ v1 写 + v2 + 发布链 + finishJob 切版本（此时 publishDue=True）
```

### 1. `app/services/document_version_publish_gate.py`（新，纯函数）

```python
def isVersionPublishDue(effectiveAt: date | None, *, today: date) -> bool:
    """effective_at 为空或 ≤ today ⇒ 到期可发布。"""
    return effectiveAt is None or effectiveAt <= today

def todayUtc() -> date:
    return datetime.now(UTC).date()
```

### 2. Worker 闸门（`app/workers/document_worker.py`）

- `_executePipeline`：取 `snapshot["version_effective_at"]`（已有字段，`date | None`），算 `publishDue`。
- `runIndexForVersion(..., writeV1: bool = True)`：新增关键字参数；`False` 时跳过 `_writeV1`
  （v2 影子写与记账照常；v1 失败语义不变）。
- `verifyAndPublishIndexRun(..., deferPointer: bool = False)`：新增关键字参数；`True` 时
  `_promoteAndSwitchPointer` 只把 run 置 VERIFIED、**不执行指针 CAS**，返回
  `{"state": "VERIFIED", "published": False, "deferred": True, "retired": [...]}`（`deferred`
  为加性字段）。
- `PipelineResult.publish`：`publishDue` 为假时返回 `None` ⇒ `finishJob` 跳过版本切换（既有语义：
  `versionPublish is None` ⇒ 不切换）。
- `runOnce`：`claimed is None`（空闲）时调用 `await promoteDueVersions(session_factory, now=now)`
  ——**绝不抛**（异常 warning 后继续循环）；Worker 启动后首轮同样覆盖（首轮空队列即触发）。

### 3. `app/services/document_version_promotion_service.py`（新）

```python
async def promoteDueVersions(
    session_factory: async_sessionmaker[AsyncSession], *, now: datetime
) -> list[int]:
    """为「已到期但仍 PENDING」的版本登记 INDEX_ONLY 任务；返回新登记的 job id。

    候选条件（全部满足才登记）：
      1. document_version.status == 'PENDING'
      2. effective_at IS NOT NULL AND effective_at <= now.date()
      3. 该版本是所属 catalog 的最新版本（id == MAX(document_version.id)）
      4. 该版本存在 quality_status == 'READY' 的 parse_run（INDEX_ONLY 的前提）
      5. 该 catalog 无活动任务（QUEUED/LEASED/RUNNING）
    登记：DocumentProcessingJob(catalog_id, kind='INDEX_ONLY', stage='INDEX',
          state='QUEUED', next_run_at=now)；撞 uq_document_job_active_catalog
          （并发）⇒ rollback + 跳过。绝不抛。
    """
```

- 查询走 `document_version(effective_at, status)` 的现有列；数据量小（待生效版本是少数），不加索引、
  不加迁移。
- 候选逐个处理；单个失败只 warning，不影响其他。

### 4. 可观测（`GET /documents/{catalogId}/processing` 加性字段）

```json
{"publishState": "PUBLISHED" | "AWAITING_EFFECTIVE", "effectiveAt": "2026-12-20" | null}
```

判定：活动版本（既有 PENDING 优先口径）为 PENDING 且 `effective_at` > 今天 ⇒ `AWAITING_EFFECTIVE`；
否则 `PUBLISHED`。文档列表不新增状态枚举（仍 `searchStatus=NOT_PUBLISHED`）；版本抽屉已有
`effectiveAt` 展示。

## 失败与边界

| 情形 | 行为 |
|---|---|
| 到期任务失败（embedding/Milvus 不可用） | 既有 job 退避重试（`60s × 2^attempt`，3 次后 FAILED）；用户可 RETRY；下一轮促进因「有活动任务/无 READY run」跳过 |
| 促进与删除/再换版并发 | 候选条件在事务内复核；活动任务唯一索引兜底；版本已被 SUPERSEDED ⇒ 条件 1 不满足 |
| 指针已被更新批次占用 | 既有 CAS 空转语义不变 |
| 待生效版本被删除 | `deleteDocument` 既有删除序（先清 job/version）不变；促进候选随之消失 |
| 首次发布（v1）即未来生效 | 指针保持 NULL ⇒ v2 态不可见（fail-closed，符合「未生效」）；v1 集合无该文档 chunk；到期后可见 |
| 时钟 | 统一 `datetime.now(UTC).date()`；不引入本地时区 |
| 幂等 | 促进多次调用：已登记的活动任务使条件 5 不满足 ⇒ 空转 |

## 测试与验收

- **纯函数**：`isVersionPublishDue` 三态（None / 过去 / 未来）。
- **Worker 集成**（真实 PG，沿用 `test_document_worker.py` 的 `_stubPipelineDeps` 形态）：
  1. 未来 effective ⇒ job SUCCEEDED、版本仍 PENDING、`published_version_id` 不变、v1 写被跳过
     （打桩计数）、v2 run 为 VERIFIED 且 `published_index_run_id` 不变；
  2. 到期后 `promoteDueVersions` ⇒ 新 `INDEX_ONLY` job；`runOnce` 消费后版本 PUBLISHED、旧版
     SUPERSEDED、指针与投影切换；
  3. 重复促进 ⇒ 空转（无第二个 job）；
  4. 有活动任务 / 非最新版本 / 无 READY run ⇒ 不登记；
  5. effective 为空或过去 ⇒ 与现状逐字一致（回归既有 worker 测试）。
- **API**：`/processing` 的 `publishState` 两态 + `effectiveAt`。
- **同步路径**回归：不受影响。
- **真栈冒烟**：上传未来生效版本 → 文档检索仍是旧内容 → 把 `effective_at` 改为今天 → Worker 空闲
  轮促进 → 检索到新内容；A5 不退步。

## 明确不做

- 同步上传路径 gate（legacy 即时发布语义）。
- 精确到时分的时间（沿用 `date` 粒度）。
- 到期时重新对账/再验证（复用既有发布链，不新增对账）。
- UI 独立「待生效」筛选、通知/提醒。
- 迁移：为 `effective_at` 加索引（待生效版本量级小）。

## 备选（未采纳）

- **只切指针不补 v1**（本设计初稿）：默认 `v1` 开关下闸门失效，不采纳。
- **从 v2 run 反推写 v1**：省一次 embedding，但新增第二条 v1 写路径（字段映射 + 分页 + 漂移风险），
  违背「不复制第二份写路径」，不采纳。
- **首次即延后整个 INDEX 段（job 自我 requeue 到生效日）**：无法在上传时暴露索引失败，且活动任务
  长期占用 catalog（阻塞再换版），不采纳。

## 任务切分（5 任务）

1. 纯函数 gate + Worker 闸门（v1 跳过 / 指针延后 / 版本不切）+ 测试
2. `promoteDueVersions` + `runOnce` 接线 + 测试
3. `/processing` 可观测字段 + 测试
4. 端到端冒烟 + A5 + 文档收口
5. （可选）合并进上述任务的回归清扫

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §2、§6.4
- 批 3b 发布链：`Harness/changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md`
- 批 4a/4b：`Harness/changes/2026-12-05-batch4a-graph-pilot/summary.md`、
  `Harness/changes/2026-12-05-batch4b-multimodal/summary.md`
