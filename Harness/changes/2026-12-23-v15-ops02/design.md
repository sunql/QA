# OPS-02 设计（design）

- **包**：OPS-02 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **分支**：`feat/v15-ops02`（worktree `.worktrees/v152-f`）
- **迁移**：`0229_service_health_monitor.py`（`down_revision = "0227"`）

---

## 1. 目标与边界

**要做**：在既有状态页/运行看板/健康检查/任务日志之上，增量给出
「每个组件现在怎么样、最近什么时候好过、坏了该谁做什么、这一轮坏到哪结束」的
可观测面。

**不做**（明确的非目标）：

- 不做任何**自动修复/自愈动作**（不重领任务、不重启依赖、不触发备份）；
- 不**外发**告警（邮件/短信/钉钉未获准）；
- 不改旧端点 `/api/v1/system/status` 与 `/api/v1/ops-dashboard/summary` 的语义；
- 不引入功能开关（外发靠**空名单** fail-closed，避免新增两态表义务）。

## 2. 状态词汇（五态 SSOT）

`backend/app/services/ops_health/vocabulary.py`

| 状态 | 含义 | 触发来源 |
|---|---|---|
| `normal` | 正常 | 探针在时限内成功 / 指标在阈值内 |
| `abnormal` | 异常 | 探针失败、超时、指标越阈 |
| `unknown` | 未知 | 未采样、采样过期、依赖不可用导致判不出、迁移版本不可读 |
| `not_configured` | 未配置 | 部署未配置该组件（MinIO / 数据源 / 模型 / Embedding） |
| `disabled` | 停用 | 可选组件被**主动**关闭（`OPS_HEALTH_DISABLED_PROBES`） |

**两条硬不变式**

1. `unknown` 永不折叠成 `normal`；全站汇总里 `unknown` 优先于 `normal`
   （`rollUpSiteStatus`：abnormal > unknown > normal）。
2. 只有 `required` 探针参与全站判定；可选探针异常只进 `degradedOptional`
   ⇒ **可选组件停用不误判全站故障**（C01）。

## 3. 组件与调用链

```
GET /api/v1/ops-health/report?mode=live|snapshot   (admin-only)
        │
        ├─ OpsHealthService.collect()                 ← live
        │    ├─ runProbes(ctx)  每项独立 asyncio.wait_for(超时)
        │    │    └─ PROBE_IMPLS[probeKey](ctx) → ProbeOutcome
        │    ├─ repository.insertSample(...)           ← 追加写采样
        │    ├─ episodes.applyStatus(...)              ← 推进故障周期
        │    │    └─ notifications.dispatch(...)       ← 外发闸门（零外发）
        │    └─ repository.lastSuccessTimes/allEpisodes
        │
        └─ OpsHealthService.snapshot()                ← snapshot（不发起探测）
             └─ repository.latestSamples(...) → 过期 ⇒ unknown

GET /api/v1/ops-health/probes    → catalog.PROBE_CATALOG（清单 + 阈值来源 + 责任人）
GET /api/v1/ops-health/alerts    → repository.allEpisodes（周期 + 恢复记录）
```

### 3.1 模块划分（`backend/app/services/ops_health/`）

| 文件 | 职责 | 行数量级 |
|---|---|---|
| `vocabulary.py` | 五态 SSOT + 全站汇总 | ~110 |
| `sanitize.py` | 端点/正文脱敏（密码、连接串、Bearer） | ~110 |
| `catalog.py` | 探针清单（13 项）+ 阈值来源 + 处置建议 + 责任人 | ~290 |
| `outcome.py` | `ProbeOutcome` / `ProbeContext` | ~50 |
| `probes_dependency.py` | PG / Milvus / MinIO / Neo4j / 数据源 / LLM / Embedding | ~270 |
| `probes_platform.py` | 队列 / 索引延迟 / 后台任务 / 备份 / 迁移 / 版本 | ~280 |
| `probes.py` | 注册表 + 运行器（独立超时、异常收敛） | ~130 |
| `episodes.py` | 周期状态机（纯函数） | ~190 |
| `notifications.py` | 外发闸门（允许名单 ∩ 已实现外发通道） | ~110 |
| `repository.py` | 两张表的读写（只碰自己的表） | ~230 |
| `service.py` | 编排 + 报告组装 | ~290 |

### 3.2 数据模型（迁移 `0229`）

```
service_health_probe_sample          （追加写）
  id, probe_key, status, latency_ms, value, detail, checked_at
  索引：ix_service_health_probe_sample_probe_key / _checked_at

service_health_alert_episode         （一个探针一次故障周期一行）
  id, probe_key, episode_no, is_open, opened_at, closed_at,
  last_sample_at, last_status, last_detail,
  alert_count, recovery_count, external_delivery_count,
  alert_notified_at, recovery_notified_at
  唯一：uq_service_health_episode_probe_no (probe_key, episode_no)
  索引：ix_service_health_alert_episode_probe_key
```

⚠️ 两表**只增**（采样追加、周期按 `(probe_key, episode_no)` 唯一）⇒ 幂等重跑安全。
⚠️ 索引名与 ORM `index=True` 的自动名**逐字一致**（Schema drift 守卫要求），
已用 `python -m app.infrastructure.schema_drift` 实测无 blocking 漂移。

### 3.3 周期与去重语义

```
无周期 --异常--> 开周期 #1（告警 1 次）
开周期  --异常--> 记入（**不重复告警**）
开周期  --未知/未配置/停用--> 保持打开（**缺数据不当恢复**）
开周期  --正常--> 关闭周期（恢复通知 1 次）
已关闭 --异常--> 开周期 #2（再次告警 1 次）
```

「连续三次异常后恢复两次」⇒ **1 个周期 / 1 次告警 / 1 次恢复**（C05）。

### 3.4 外发闸门

```python
EXTERNAL_CHANNEL_NAMES: tuple[str, ...] = ()        # 未获准 ⇒ 空
approvedChannelNames() = env(OPS_HEALTH_NOTIFICATION_CHANNELS) ∩ EXTERNAL_CHANNEL_NAMES
dispatch(...) ⇒ deliveredChannels = ()，externalDeliveryCount = 0
```

⚠️ 允许名单写什么都没用（交集恒空）⇒ **fail-closed**。
内部审计（`alert_notified_at` / `recovery_notified_at` / 计数）**不是外发**。

### 3.5 脱敏

- 端点只保留 `host:port`（`sanitizeHost`）：**报告里不出现连接串**；
- 自由文本经 `sanitizeText`：连接串 → `<redacted-connection-string>`、
  `Bearer x` → `Bearer <redacted>`、`password=…` → `password=<redacted>`、
  `user:pass@` → `<redacted>@`；
- 摘要长度上限 200 字符（超长截断，不原文透传）；
- `containsSecretLike()` 是**自检**（已脱敏值不再误判）⇒ 守卫可断言「零密钥」。

## 4. 探针清单（13 项）

见 `deliverables/probe-catalog.md`。required = 7
（postgresql / milvus / minio / document_queue / index_latency /
background_task / migration），optional = 6
（neo4j / external_datasource / llm / embedding / backup / service_version）。

**两条业务口径**（避免监控越权）：

- `external_datasource` **只读配置计数**，**不连业务库**（业务网与生产 DMZ 隔离，
  且采购只读）；端到端连通性由管理员「数据源 → 连接测试」负责。
- `llm` **不发起真实调用** ⇒ 不消耗 Token、不产生调用记录；上游可达性
  **不在本探针判定范围**（已在处置建议与本文件写明）。

## 5. 权限

三个端点全部 **admin-only**（`Depends(requireAdmin)`）：报告含基础设施端点、
构建版本、迁移版本 ⇒ 不给普通登录用户（C07「不扩权」）。
`requireAdmin` 依赖链含 `getCurrentUser` ⇒ 满足路由鉴权守卫。

## 6. 前端

- **增量**挂在 `ServiceStatusPage`（既有三态依赖卡片**保持原样**）；
- 新组件 `frontend/src/components/ops/ServiceHealthBoard.tsx`：
  五态 Tag（**未知用灰色，绝不绿色**）、最近成功时间、阈值来源（标注「建议值
  （待确认）」）、处置建议、责任人、告警周期表、外发次数 0 的明示；
- 非 admin **整块不渲染**（页面层门禁，连请求都不发）；
- 刷新失败 ⇒ 顶部告警「本次刷新失败，下方数据可能已过期」，**不静默沿用旧值**。

## 7. 性能

- 13 项探针**并发**，每项独立超时（默认 5s）⇒ 单项挂住不拖垮整体；
- 阻塞 SDK（Milvus / Neo4j / MinIO）走**专用线程池**（`max_workers=4`），
  不占满应用默认线程池（对齐 INT-08 的性能归因结论）；
- 报告端点**不做缓存**（每次实时探测）；历史查询走快照模式读 DB。
