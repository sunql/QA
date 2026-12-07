# 变更：2026-12-05-batch5c-ops-dashboard

- **日期**：2026-12-07
- **作者**：Claude / 8 任务批次（每任务独立审查 + 修复轮；T8 控制器执行端到端）
- **Phase**：四期验收共通缺项 —— 运行看板
- **状态**：**done**（8 任务收口；真栈冒烟 + A5 回归回填）
- **迁移版本**：**0197**（任务时间列 + 6 索引）+ **0198**（部分索引 + 跨表索引）
- **设计稿**：`docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-batch5c-ops-dashboard.md`（执行中补了 T2 写入方与 T3 索引/回填，见 §2）
- **分支**：`feat/batch5c-ops-dashboard`

---

## 1. 需求

V0.1 设计稿 §7「运行看板按阶段记录队列等待、耗时、失败率、复核率和可用证据比例」+ §6.5「监控有效召回率」。
四期验收都提到但一直缺：无指标汇总端点、无前端页。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 迁移 0197：任务时间列（first/attempt/finished）+ 6 索引 | done 审查 Approved | `9bd4a07e` |
| 2 | **Worker 写任务时间戳**（计划补插：T1 只建列 ⇒ 窗口恒空） | done 审查 Approved | `001e3873` |
| 3 | **索引补强 0198 + 历史终态回填**（审查跟进：部分索引缺失 ⇒ 全表扫；历史行无 finished_at ⇒ 历史窗口无数据） | done 审查 Approved | `bd18a9b7` |
| 4 | 指标聚合服务（纯函数 + 只读快照 + 30s 缓存） | done 审查 Approved | `383b9a64` |
| 5 | 只读端点 + DTO + 双注册 | done 审查 Approved | `326a50b5` |
| 6 | 前端 API client + 类型 | done 审查 Approved | `151b5e68` |
| 7 | 前端看板页（路由/菜单/i18n/轮询/分页/组件拆分） | done 审查 Approved（修复轮 1） | `ab19f9c4` `496fe381` |
| 8 | 端到端验证 + A5 + 文档收口 | done | 本 commit |

## 3. 关键实现

### 3.1 数据模型（0197/0198）

- 0197：`document_processing_job` 加 `first_started_at` / `attempt_started_at` / `finished_at`（timestamptz 可空）+ 6 索引；零回填。
- 0198：`ix_document_job_finished_at` 改**部分索引**（`WHERE finished_at IS NOT NULL`）；补跨表索引
  `document_parse_run(created_time)` / `document_index_run(created_time)`；ORM⇄迁移对称。
- 回填脚本 `scripts/backfill_job_timestamps.py`：历史终态行 `finished_at = updated_time`（幂等；
  first/attempt 不冒充）；**onupdate 抑制技巧**：显式赋值 `updated_time` 自身防止 ORM onupdate 刷掉近似值。

### 3.2 Worker 写时间戳（T2）

领取 ⇒ `first_started_at = COALESCE(first_started_at, :now)`（跨重试保留）+ `attempt_started_at = :now`；
成功 ⇒ `finished_at = :now`；失败回队（未终态）⇒ finished_at 保持空；达上限 FAILED ⇒ 写值；
RETRY ⇒ 清 finished/attempt（新一轮从零算），first 保留。

### 3.3 指标聚合（T4）

- 纯函数：`ratio`（分母 0 ⇒ **None**，不返回 0.0）、`percentiles`（样本 <5 ⇒ p50/p95 None）、
  `severityFor`（`ok|warn|error|unknown`，阈值命名常量）。
- 查询层：**单请求内 `REPEATABLE READ READ ONLY` 同快照**（fresh session 契约）；六块指标
  （队列实时 / 窗口耗时 / 失败率 / 复核率 / 可用证据 / 召回快照）；`dataNotes` 只用 5 个词表 code。
- 缓存：TTL 30s、key=(windowHours, recallEngine)、只缓存成功响应、`asyncio.Lock` 防击穿、
  `clearOpsDashboardCache()` 供测试。
- SQL 独立 `ops_dashboard_sql.py`（守 800 行红线）；queueWait 排除历史行并计 `LEGACY_QUEUE_WAIT_MISSING`；
  index 耗时排除 RETIRED。

### 3.4 端点与前端

- `GET /api/v1/ops-dashboard/summary?windowHours=24&recallEngine=baseline`（admin；422 非法参数）；
  DTO `ops_dashboard_schemas.py`（CamelModel，与设计稿 JSON 示例逐字段一致）；**双注册**紧邻 `retrieval_eval`。
- 端点用 `getSessionFactory()` **fresh session**（`SET TRANSACTION` 须会话首句；勿复用 `Depends(getDb)`）。
- 前端 `/ops-dashboard`（`section.foundation`，sort_order 435）：`setTimeout` 链轮询（在途守卫 +
  hidden 暂停/恢复 + 切窗口重建计时）、`components/ops/` 6 文件拆分（主文件 382 行）、
  `useTablePagination`、null ⇒「—」、severity 四态 Tag、`dataNotes` i18n 映射。

## 4. 已知限制

- `timing.index` 按 `created_time` 落窗（与设计稿「终态落窗」措辞不一致；端点已挂账）。
- 集成测试形状断言偏浅（六块顶层键 + queueWait；深形状由 service 冒烟补齐）。
- hidden 初挂载仍会立即请求一次；hidden 暂停/恢复无直接测试。
- `document_pipeline_models.py` 856 行（既有债，本批 +30）。
- API 层无「缓存命中不重复查库」用例（服务层已覆盖）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0197/0198（列 + 部分/跨表索引，零回填）+ 回填脚本 |
| 后端 | 新 `ops_dashboard_service/sql/schemas/api`；Worker 三处 SQL 写时间戳；RETRY 清列 |
| 前端 | 新页 + API client + 类型 + 路由 + 菜单 + i18n + components/ops/ 拆分 |
| 菜单 | `item.opsDashboard`（section.foundation，sort 435） |

## 6. 硬验收项

- 比例分母 0 ⇒ null；样本 <5 ⇒ p50/p95 null；窗口按终态；单请求同快照
- Worker 真实写三列（领取/终态/RETRY 重置语义）
- admin 403 / 非法参数 422 / 双注册 / fresh session
- 前端：分页模板、i18n 双语键集一致、轮询不重入、null 显示「—」

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 指标单测 + service 冒烟 | 6 passed |
| 端点集成 + 路由守卫 | 7 passed |
| 菜单集成（含 /contract-clauses 预存漏同步一并修） | 7 passed |
| 前端页面 + 分页守卫 | 10 + 18 passed |
| 5c 回归（6 文件） | 90 passed + 2 既有基线红 |
| 前端全量 | 298 files / 2925 passed；tsc 0 |
| A5（v2 + corpus-only） | 逐项等于基线 |

## 8. 部署验证（真栈冒烟，2026-12-07）

重建后端镜像 + 两库升 0198 + 冒烟合同上传（Worker 写三列）：
- admin summary 200：六块指标齐全、severity 全 ok、`recall.passed=true`、
  `dataNotes=[{NO_PUBLISHED_PARSE_RUN,10}]`（如实登记旧链文档）；
- `windowHours=0` ⇒ 422；
- 403 由集成测试真断言（手动冒烟的复核员账号本就是 admin——四眼需要）；
- 前端页随镜像交付（菜单挂 foundation）。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-batch5c-ops-dashboard.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「运行看板」节
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §6.5、§7
