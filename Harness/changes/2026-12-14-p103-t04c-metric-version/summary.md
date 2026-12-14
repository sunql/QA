# P1-03.T04 第三批：数字 ↔ 指标版本 — 汇总

任务书（P1-03 T04）：

> 在实际执行时写依赖快照；**数字关联执行记录和指标版本**，制度判断关联条款与生效期。
> 本体和工具记录发布号或调用版本，不记录明文密钥或原始敏感结果。

上游：T04 第一批（PR #195，执行号写入链 → 数字 ↔ 执行记录）；
T04 第二批（PR #195，同 PR：结论 ↔ 证据多对多绑定）。

---

## 结论先行

- **「数字 ↔ 执行记录」已由执行号（0210）接通；本批补上「数字 ↔ 指标版本」**：
  `METRIC_RESULT` 证据的 payload 新增两个字段 ——
  - `metric_version`：`KpiCatalog.version`（如 `v1.0`，KPI 定义的版本串）；
  - `metric_revision`：`KpiCatalog.revision_count`（每次编辑 +1 的修订号）。
  ⇒ 这个数字是在**哪一版 KPI 口径**下算出来的，可回溯。
- **旧调用不传 ⇒ `None` = 未知**（不猜、不回填）——与 T02 的状态口径一致。
- ⚠️ **本批只做了「指标版本」**；「本体和工具记录发布号或调用版本」仍待做，
  「制度判断 ↔ 条款与生效期」属 **T05**。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/app/services/evidence_record_service.py` | `buildMetricResultPayload` 新增 `metricVersion` / `metricRevision` 形参 → payload 落 `metric_version` / `metric_revision`；`scheduleMetricResultEvidence` 透传 |
| `backend/app/services/kpi_execution_service.py` | `execute(...)` 新增 `metricVersion` / `metricRevision`，随 `_scheduleEvidence` 下传 |
| `backend/app/services/chat_service.py` | 两个 METRIC_RESULT 落库点（TierA `_executeTierA` / L1 `_executeCalculationLogic`）传 `kpi.version` + `kpi.revision_count` |
| `backend/app/tests/unit/test_evidence_metric_result.py` | 九字段契约测试补两键（默认 None）；新增 `test_build_metric_result_payload_carries_metric_version` |
| `backend/app/tests/unit/test_kpi_execution_service.py` | 证据调度参数断言补两键；新增 `test_success_forwards_metric_version_to_evidence` |
| `backend/app/tests/integration/test_evidence_metric_result.py` | 断言落库 payload 的 `metric_version` / `metric_revision` == `kpi.version` / `kpi.revision_count` |

## 口径

| 事项 | 口径 |
|---|---|
| 版本字段 | `metric_version` = `KpiCatalog.version`（字符串）；`metric_revision` = `KpiCatalog.revision_count`（整数，与 `kpi_catalog_history.revision` 对齐） |
| 不知道版本时 | `None`（不猜、不回填） |
| 存放位置 | METRIC_RESULT 证据的 `payload` JSONB（**无迁移**：payload 本就在） |
| 影响面 | payload 只增两个键 ⇒ 旧读者忽略未知键（JSONB）；两处既有契约测试同步补键 |

## 开发期发现并修掉的一处回归（在 T04 分支上）

加指标版本测试时顺手跑了 `app/tests/unit/test_evidence_metric_result.py`，发现
**batch 1 的 `executionId` 关键字打坏了两个单测桩**（`fakePersist(*)` /
`fakeSqlPersist(*)` 不接受新 kwarg ⇒ `unexpected keyword argument 'executionId'`）。
batch 1 当时只跑了集成套件、没跑这个单测文件 ⇒ 漏了。已在 T04 分支
（`ea6cccbf`）修掉并补了「`executionId` 必须原样转发」的断言；本分支 rebase
在它之上。

## 未做（T04 仍剩）

| 缺口 | 现状 | 归属 |
|---|---|---|
| **本体和工具记录发布号或调用版本** | `nl2sql_wiki_trace` 无版本列；工具调用（agent orchestration step）无版本列 | 后续批次 |
| **制度判断 ↔ 条款与生效期** | chat 渠道没有制度解释来源（T02 已证） | **T05 定位原文** |
| **不记录明文密钥或原始敏感结果** | 既有 payload 不含明文密钥；本轮未扩大；未加守卫 | 可随 T08 审计 |
