# OPS-02 设计契约（design · `ops-health-state/v1`）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批）
- **契约版本（协议版本）**：`ops-health-state/v1`（= V1.5.1 PR #299 已合并的
  `/api/v1/ops-health/*` JSON 契约；本包**不改字段形状**）
- **基线**：`31f910ee`；复用归档 `Harness/changes/2026-12-23-v15-ops02/`

## 1. 接口与权限

| 端点 | 方法 | 权限 | 说明 |
|---|---|---|---|
| `/api/v1/ops-health/report?mode=live\|snapshot` | GET | admin-only（`requireAdmin`） | `live`：实时跑探针 + 落采样 + 推进周期；`snapshot`：只读最近采样，**不写库、不触发通知** |
| `/api/v1/ops-health/probes` | GET | admin-only | 探针清单（来源/时限/阈值/处置建议/责任人） |
| `/api/v1/ops-health/alerts` | GET | admin-only | 告警周期与恢复记录 |
| `/api/v1/system/status` | GET | 既有（未改） | 旧三态健康端点（回退面） |
| `/api/v1/ops-dashboard/summary` | GET | 既有（未改） | 运行看板（队列/耗时/失败率） |

`GET /api/v1/ops-health/report` 返回裸 DTO（**无信封**，无 `success` 字段；camelCase）：

```
generated_at, mode, site_status, degraded_optional[], probes[], episodes[], notification{approved_channels[], external_delivery_count}
```

## 2. 状态契约（五态 SSOT）

`backend/app/services/ops_health/vocabulary.py`

| 状态 | 含义 | 何时出现 |
|---|---|---|
| `normal` | 正常 | 探针在时限内成功 / 指标在阈值内 |
| `abnormal` | 异常 | 探针失败 / 超时 / 指标越阈 |
| `unknown` | 未知 | 从未采样 / 采样过期 / 依赖不可读导致判不出 |
| `not_configured` | 未配置 | 部署未配置该组件 |
| `disabled` | 停用 | 在 `OPS_HEALTH_DISABLED_PROBES` 中主动停用（**13 探针统一**） |

硬不变式：
1. `unknown` **永不**折叠成 `normal`（全站汇总 `abnormal > unknown > normal`；缺数据不当健康）。
2. 只有 required 探针参与全站判定；optional 异常进 `degradedOptional`，
   停用/未配置不影响全站判定。
3. 只有显式 `normal` 才关闭打开中的故障周期；`unknown` / `not_configured` / `disabled`
   保持周期打开（不把缺数据当恢复）。

### 2.1 状态实例字段（交给 B4 的样例字段）

| 契约概念 | JSON 字段 | 类型/口径 |
|---|---|---|
| 状态 | `probes[].status` | `normal\|abnormal\|unknown\|not_configured\|disabled` |
| 心跳时间 | `probes[].lastSuccessAt`、`probes[].sampleAgeSeconds` | 最近一次 `normal` 采样时间；距最近采样的秒数（无样本 `null`） |
| 采样窗口 | `probes[].staleAfterSeconds`（清单）/ `probes[].isStale`（快照） | 超过 `staleAfterSeconds` ⇒ 快照 `unknown` + `isStale=true`，`detail` 明示「采样已过期」 |
| 实例样例 | `probes[]` 单行对象 | `key,group,required,status,latencyMs,value,detail,lastSuccessAt,sampleAgeSeconds,isStale,threshold,thresholdUnit,thresholdSource,remediation,owner,description` |
| 周期样例 | `episodes[]` 单行对象 | `probeKey,episodeNo,isOpen,openedAt,closedAt,lastSampleAt,lastStatus,lastDetail,alertCount,recoveryCount,externalDeliveryCount,alertNotifiedAt,recoveryNotifiedAt` |

13 探针逐项契约见 `deliverables/probe-state.csv`（机器可读，由 `catalog.py` 生成）。

## 3. 告警与恢复协议（交给 B4/B5/D1）

- **协议版本**：`ops-health-state/v1`；事件类型 `alert` / `recovery`；
  明细见 `deliverables/alert-receipts.md`。
- 周期键：`(probe_key, episode_no)`（一探针一周期一行；`episodes.py` 纯函数状态机）。
- 去重：周期内重复异常不重复告警（`alertCount=1`）；显式 `normal` 只关闭**该探针**
  的打开周期一次（`recoveryCount=1`）；恢复后再次异常开新周期 `episode_no+1`。
- 并发/重复上报：`service_health_alert_episode` 按 `(probe_key, episode_no)` upsert
  ⇒ 两个并发 `live` 上报仍只产生一个周期、一次告警、一次恢复。
- 外发闸门：`approvedChannelNames() = env(OPS_HEALTH_NOTIFICATION_CHANNELS) ∩
  EXTERNAL_CHANNEL_NAMES`，后者为 `()` ⇒ **结构上零外发**；`approvedChannels=[]`、
  `externalDeliveryCount=0`。内部审计（表字段）≠ 外发回执；**缺外部回执保持待验**。

## 4. 数据模型（复用，无迁移）

- `service_health_probe_sample`：追加写采样（状态/耗时/值/脱敏详情/时间）。
- `service_health_alert_episode`：故障周期（唯一 `(probe_key, episode_no)`；告警/恢复计数与时间戳）。
- 迁移 `0229` 已在 main；当前实际单头 `0232`（本包**不改迁移**）。

## 5. 本包变更（V1.5.2 最小修复，两处）

### 5.1 停用名单统一由运行器裁决（确认差异修复）

- **问题**：`OPS_HEALTH_DISABLED_PROBES` 原仅供 4 个依赖类探针（`neo4j` /
  `external_datasource` / `llm` / `embedding`）自行检查；其余 9 个探针（含
  `milvus`、`postgresql`、`document_queue`、`backup` 等）列入名单后仍会实际探测。
  回退手册 L2 的示例 `OPS_HEALTH_DISABLED_PROBES="milvus,neo4j"` 实际只停用 neo4j。
- **修复**：`backend/app/services/ops_health/probes.py::_runOne` 在调用实现前先判定
  `definition.key in ctx.disabledProbes` ⇒ 返回 `disabled`
  （detail「已主动停用（OPS_HEALTH_DISABLED_PROBES）」），不执行探针实现。
  原有探针内检查保留（直接调用实现时的兼容）。
- **语义**：disabled 不参与异常/未知判定；required 探针被停用不会误判全站故障；
  打开中的周期保持打开（不算恢复）。

### 5.2 快照过期详情明示

- **问题**：快照模式下采样超过 `staleAfterSeconds` 时 `status=unknown`、
  `isStale=true`，但 `detail` 仍返回上一次采样文本（可能是「pg ok」），
  与「未知/陈旧」语义相冲突。
- **修复**：`backend/app/services/ops_health/service.py::snapshot` 在过期分支把
  `detail` 设为「采样已过期（无法判定，不显示正常）」，不再沿用旧文本。
  未过期（含新鲜 `not_configured`）仍原样返回采样状态与详情（**过期与未配置分开显示**）。

### 5.3 测试增量（不新增文件）

- `backend/app/tests/unit/test_v15_ops_02_health.py` +4 节点
- `backend/app/tests/integration/test_v15_ops_02_health_api.py` +6 节点（另强化 1 既有节点）
- 详见 `verification.md`；**未**新增 integration/unit 文件 ⇒ CI 分片文件面不变
  （节点数变化清单交 B5）。

## 6. 交接字段与下游接收人

| 接收人 | 交付物 | 字段/内容 | 回执状态 |
|---|---|---|---|
| B4（运行状态联查） | `deliverables/probe-state.csv` | 13 探针状态域、心跳时间/采样窗口、实例样例字段、禁用开关、契约版本；运行号映射见 `verification.md` §5 | ⬜ 未回 |
| B5（性能/门禁/冻结） | `deliverables/thresholds.md` + 节点汇总 | 逐项阈值建议值 + 签署单 + 新增测试节点清单 + CI 文件面未变（仅节点数变化） | ⬜ 未回 |
| D1（权限/证据/G1） | `deliverables/alert-receipts.md` + `rollback.md` | 告警/恢复协议、内部审计样例、拒绝样例、外发零与待验边界、回退步骤与隔离验证 | ⬜ 未回 |

**当前可用范围**：内部看板/接口与隔离验证可用；正式阈值、生产外发、生产可用签署
**不可用**（缺签署与外部回执）。
