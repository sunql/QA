# OPS-02 告警与恢复回执契约（alert-receipts）

- **契约版本**：`ops-health-state/v1`
- **运行号**：`V152-D4-20261227-01`（基线 `31f910ee`；隔离测试库 `qa_metadata_test_v152_d4`）
- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批）
- **交接对象**：B4（运行状态联查）、B5（门禁/冻结）、D1（权限/证据/G1）
- **关联文件**：`probe-state.csv`（状态契约）、`thresholds.md`（阈值与签署单）、`probe-state-samples.json`（实际请求/响应样例）

## 1. 协议与回执定义

| 项 | 值 |
|---|---|
| 协议版本 | `ops-health-state/v1` |
| 事件类型 | `alert`（故障周期开启）/ `recovery`（显式 `normal` 关闭周期） |
| 周期键 | `(probe_key, episode_no)`（一探针一周期一行） |
| 内部审计载体 | `service_health_alert_episode`：`alert_count`、`recovery_count`、`alert_notified_at`、`recovery_notified_at`、`external_delivery_count` |
| 外部回执 | **当前不存在**（`EXTERNAL_CHANNEL_NAMES=()`，无凭据/无授权） |
| 外发闸门 | `approvedChannels = env(OPS_HEALTH_NOTIFICATION_CHANNELS) ∩ EXTERNAL_CHANNEL_NAMES = ()`（fail-closed） |

**规则**：
1. 一个周期内重复异常 ⇒ 不重复告警（`alertCount=1`，`alertNotifiedAt` 首开周期时间）。
2. 只有显式 `normal` 关闭**该探针**的周期一次（`recoveryCount=1`，`recoveryNotifiedAt` 落库）；
   `unknown` / `not_configured` / `disabled` 不关闭周期（不把缺数据当恢复）。
3. 恢复后再次异常 ⇒ 新周期 `episode_no+1`，重新告警一次。
4. 并发/重复上报按 `(probe_key, episode_no)` upsert ⇒ 仍一个周期、一次告警、一次恢复。
5. **缺外部回执 ⇒ 告警可启用状态保持待验；不得据此签「生产可用」。**

## 2. 执行前 / 拒绝时 / 恢复后记录（实际样例见 `probe-state-samples.json`）

| 阶段 | 输入 | 预期 | 实际（隔离验证） | 证据 |
|---|---|---|---|---|
| 执行前（无采样） | `GET /ops-health/report?mode=snapshot`（admin） | 全部 `unknown`，`siteStatus=unknown`，`lastSuccessAt=null` | 集成 `test_snapshot_without_samples_is_unknown_not_normal`：13 探针全 `unknown`、`siteStatus=unknown` | `verification.md` §2 |
| 连续异常（3 次） | 同一探针连续 3 次 `abnormal` | 1 个周期、`alertCount=1`、`externalDeliveryCount=0` | 集成 `test_three_abnormal_then_two_normal_is_one_episode` 前半段 | 同上 |
| 恢复（2 次正常） | 该探针 `normal` 两次 | `isOpen=false`、`recoveryCount=1`、`recoveryNotifiedAt` 非空、`externalDeliveryCount=0` | 同上后半段 | 同上 |
| 恢复隔离 | 两探针同时开周期，仅其一恢复 | 仅该探针周期关闭；另一探针仍 `isOpen=true`、`recoveryCount=0` | 集成 `test_recovery_closes_only_its_own_episode_and_does_not_repeat` | 同上 |
| 并发重复上报 | 两个并发 `live` 上报（异常→恢复） | 一个周期、`alertCount=1`、`recoveryCount=1`、外发 0 | 集成 `test_concurrent_duplicate_reports_open_one_episode_and_one_recovery` | 同上 |
| 拒绝时（权限） | viewer 请求 `/report`、`/report?mode=snapshot`、`/probes`、`/alerts` | 403，不泄露、不扩权 | 集成 3 个权限用例 + 实际样例 `rejection_viewer_report` / `rejection_viewer_snapshot` | `probe-state-samples.json` |
| 拒绝时（未批准外发） | env `OPS_HEALTH_NOTIFICATION_CHANNELS=email,sms,dingtalk` + `live` 上报 | `approvedChannels=[]`、`externalDeliveryCount=0`、无外发 | 既有单测 `no_external_channel_is_approved` + 实际样例 `live_report.notification` | 同上 |
| 未批准确认 | 外发渠道未获授权 | **不建通道**；仅内部审计 | 代码 `EXTERNAL_CHANNEL_NAMES=()` fail-closed | `notifications.py` |
| 恢复后重跑 | 停新轮询 → 快照只读 → 恢复 → 再异常 | 审计不增（快照）、旧端点可用、恢复关闭、再异常开新周期 | 集成 `test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit` | 同上 |

> 实际 HTTP 请求/响应片段（脱敏 JSON）见 `deliverables/probe-state-samples.json`。

## 3. 拒绝样例（可直接转给接收方）

1. **权限拒绝（viewer）**：`GET /api/v1/ops-health/report` → **403**
   （`GET /api/v1/ops-health/report?mode=snapshot` 同样 403；`/probes`、`/alerts` 同样 403）。
2. **未批准外发渠道**：配置 `OPS_HEALTH_NOTIFICATION_CHANNELS=email,sms,dingtalk`
   ⇒ 响应 `notification.approvedChannels=[]`、`notification.externalDeliveryCount=0`
   ⇒ 请求被静默拒绝（fail-closed），**不外发、不报错、不假装成功**。
3. **未配置/停用/未知不可当正常**：新鲜 `not_configured` 保持 `not_configured`；
   采样过期 ⇒ `unknown` + `isStale=true` + detail「采样已过期（无法判定，不显示正常）」；
   停用 ⇒ `disabled`（13 探针统一）。
4. **缺告警回执**：无外部回执时不签生产可用；告警仅在内部审计/看板可见。

## 4. 外部回执（待验）

| 事件 | 目标渠道 | 接收人 | 发送状态 | 外部回执（messageId/时间） | 结论 |
|---|---|---|---|---|---|
| alert | 邮件/短信/钉钉（未获准） | — | 未启用 | **无** | ⏸ 待验（缺凭据+授权） |
| recovery | 邮件/短信/钉钉（未获准） | — | 未启用 | **无** | ⏸ 待验（缺凭据+授权） |

启用条件：① 运维/安全签署；② 凭据到位；③ 实现通道并登记到 `EXTERNAL_CHANNEL_NAMES`；
④ 复跑 `test_no_external_channel_is_approved` 并改为真实投递契约测试；⑤ 本文件 §4 回填真实回执。

## 5. 下游接收回执（跨包联验 T07）

| 接收包 | 交付文件 | 运行号/版本映射 | 接收方回执 | 备注 |
|---|---|---|---|---|
| B4 | `probe-state.csv`、`probe-state-samples.json` | 待接收方回填其运行号 ↔ `V152-D4-20261227-01` / `ops-health-state/v1` | ⬜ 未回 | 同业务样本/冻结版本由 B4 回填 |
| B5 | `thresholds.md`、本文件、测试节点清单 | 同上 | ⬜ 未回 | 阈值签署单待 B5 性能实测 |
| D1 | 本文件、`rollback.md`、`verification.md` | 同上 | ⬜ 未回 | G1 证据与撤权矩阵引用 |

**当前可用范围**：内部状态契约 + 内部告警/恢复审计 + 隔离环境回归可用；
**不可用**：正式阈值 SLA、外部告警投递、生产「可启用」签署（缺签署与回执）。
