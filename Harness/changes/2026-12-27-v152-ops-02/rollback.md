# OPS-02 回退与移交（rollback · V1.5.2）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批）
- **沿用**：`Harness/changes/2026-12-23-v15-ops02/rollback.md`（V1.5.1 方案继续有效）
- **原则**：**停新增、不毁存量**。停新轮询与通知后，旧健康端点、任务队列与历史审计保持可用。

## 1. 回退分级（L0–L3）

| 级别 | 动作 | 影响面 | 何时用 |
|---|---|---|---|
| **L0 停轮询/停通知**（首选） | 停止调用 `GET /api/v1/ops-health/report?mode=live` 的巡检/看板刷新；`GET .../report` 本就无后台定时任务与真实外发（`EXTERNAL_CHANNEL_NAMES=()`） | 无采样/周期新增；端点仍可读；旧端点/队列/审计不动 | 探针误报、负载过高、依赖不稳 |
| **L1 摘端点** | 从 `backend/app/main.py` 与 `backend/app/tests/_testapp.py` 移除 `ops_health.router` 的 `include_router` | `/api/v1/ops-health/*` 404 | L0 不足止血 |
| **L2 停探针** | `OPS_HEALTH_DISABLED_PROBES=<探针键,…>`（13 探针统一生效，见 §3） | 该探针报 `disabled`（非异常/非正常），不触发探测 | 单个依赖不稳 |
| **L3 撤销迁移** | `alembic downgrade 0228`（**先导出两张表**） | 删两只本包表（采样/周期） | 只在必须回退代码且已导出历史时 |

> ⚠️ L3 会删除 `service_health_probe_sample` / `service_health_alert_episode`；导出命令见旧归档 `rollback.md` §3。

## 2. T08 要求与隔离证据（V1.5.2）

| 要求 | 隔离验证（当前 HEAD 31f910ee + 本包修复） | 状态 |
|---|---|---|
| 停新轮询后不新增采样/周期/通知 | `integration::test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`：live 一次后连续两次 `mode=snapshot` ⇒ 采样行数/周期行数**不变** | ✅ 隔离 |
| 通知只在 `live` 推进周期时产生；外发为零 | 同上 + `test_notification_gate_reports_zero_external_delivery`：`externalDeliveryCount=0` | ✅ 隔离 |
| 保留旧健康端点 | 同用例：`GET /api/v1/system/status` ⇒ 200，服务集合仍 `{postgresql, neo4j, milvus, embedding}`，响应无 `success` 字段 | ✅ 隔离 |
| 保留任务队列（无业务副作用） | 同用例：`document_processing_job` 的 `(id,state,attempt,lease_until)` 前后逐字相等 | ✅ 隔离 |
| 保留历史审计 | 同用例：`/api/v1/ops-health/alerts` 仍可读；快照不增删审计行 | ✅ 隔离 |
| 保留最新撤权 / 不扩权 | 同用例 + `test_probes_and_alerts_require_admin`：viewer 对 live/snapshot/probes/alerts 均 403 | ✅ 隔离 |
| 恢复后重跑关键正反例 | 同用例：恢复 `normal` 关闭周期（`recoveryCount=1`）→ 再次异常开新周期（2 行、1 行 open）；队列行仍不变 | ✅ 隔离 |
| 独立窗口/生产回退演练 | **未执行**（无独立演练窗口，不共用本包环境） | ⏸ **待验** |

## 3. L2 修复后的停用语义（本包变更）

- **修复前**：`OPS_HEALTH_DISABLED_PROBES` 只被 4 个依赖类探针自行检查
  ⇒ `OPS_HEALTH_DISABLED_PROBES="milvus,neo4j"`（旧手册示例）**实际只停用 neo4j**，milvus 仍探测。
- **修复后**：运行器 `probes.py::_runOne` 在调用实现前统一裁决 ⇒ 13 探针一致返回
  `disabled`（detail「已主动停用（OPS_HEALTH_DISABLED_PROBES）」）；required 探针停用
  不会把全站判成故障；打开中的周期保持打开（不算恢复）。
- 证据：`unit::test_all_probes_honor_disabled_env`、
  `integration::test_disabled_probes_env_marks_probes_disabled_without_probing`、
  故障演练 `optional_component_disabled`。

## 4. 立即停止条件（任一命中即停受影响路径）

- 探针响应/告警正文出现密码、连接串、Bearer 令牌或敏感正文（守卫：`containsSecretLike`、C02 用例）；
- 监控改写了业务表（租约/作业状态/业务数据）——由 C03/C08 断言行集合不变守卫；
- 可选组件停用/异常导致全站被误判故障（C01 守卫）；
- 探针把未知/过期显示成正常（C06/C09 守卫）；
- 任何越权（非 admin 读取 `/ops-health/*`）或新增业务写入。

处置：立即 L0（停轮询）/ L1（摘端点），保留采样与周期证据及服务端日志，再排查。

## 5. 本包代码回退点

本包仅两处生产行为变更（均在 `backend/app/services/ops_health/`）与测试增量：
- `probes.py`（运行器停用裁决）：可单独 `git revert` 对应 `feat(ops02)` 提交；
- `service.py`（快照过期 detail）：同提交；回退后不影响表结构与旧端点。
测试增量可保留（回退生产改动后 `test_all_probes_honor_disabled_env` / 过期用例会失败，
表明回退点生效）。
