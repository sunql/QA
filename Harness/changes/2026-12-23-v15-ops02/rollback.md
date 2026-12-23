# OPS-02 回退方案（rollback）

- **包**：OPS-02 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **原则**：**停新增、不毁存量**。回退后系统必须回到「有旧健康端点、有任务队列、
  有历史审计」的状态。

---

## 1. 回退分级

| 级别 | 动作 | 影响面 | 何时用 |
|---|---|---|---|
| **L0 停轮询/停通知**（首选） | 停掉调用 `GET /api/v1/ops-health/report` 的巡检；`dispatch()` 本就零外发 ⇒ 无需额外开关 | 只有巡检侧停，**端点仍可读** | 探针误报、负载过高、依赖不稳 |
| **L1 摘端点** | 从 `main.py` / `_testapp.py` 移除 `ops_health.router` 的 `include_router` | 三个端点 404 | L0 不足以止血 |
| **L2 停探针** | 设 `OPS_HEALTH_DISABLED_PROBES=<探针键,…>`（逗号分隔）⇒ 该探针报 `disabled` | 逐项停用 | 单个依赖（如 Milvus）不稳导致误报 |
| **L3 撤销迁移** | `alembic downgrade 0227` | **删表** ⇒ 采样与告警周期历史一并删除 | 只在必须回退代码且已导出历史时 |

## 2. L0 / L1 / L2 的执行细节

### L0 停新轮询与通知

```bash
# 1) 停掉调用报告端点的巡检/看板刷新（部署侧配置）
# 2) 确认外发为零（本包本就零外发）：
#    GET /api/v1/ops-health/report  → notification.externalDeliveryCount == 0
```

⚠️ **本包没有后台轮询任务**（没有 Celery/定时器在跑探针）⇒ L0 只是
「让调用方别再拉」，不需要杀任何进程。

### L1 摘端点

```python
# backend/app/main.py 与 backend/app/tests/_testapp.py
# 删除 ops_health.router 的 include_router 块
```

回退后：
- `GET /api/v1/system/status` **照常工作**（旧三态，未被本包改动）；
- `GET /api/v1/ops-dashboard/summary` **照常工作**；
- 任务队列、租约、后台任务 **不受影响**（本包只读）。

### L2 停探针

```bash
export OPS_HEALTH_DISABLED_PROBES="milvus,neo4j"
```

停用的探针报 `disabled`（**不是**异常、**不是**正常）⇒ 不会误判全站故障。
`disabled` 的探针**不参与**全站汇总（可选语义）。

## 3. L3 撤销迁移（⚠️ 会删数据）

```bash
cd backend
python -m alembic downgrade 0227
```

⚠️ **删表 ⇒ 删数据**：
- `service_health_probe_sample`（全部历史采样）
- `service_health_alert_episode`（全部告警周期与恢复记录）

⇒ **回退前必须先导出**（本包不提供自动导出，导出责任在回退执行人）：

```sql
COPY (SELECT * FROM service_health_probe_sample) TO '/tmp/ops02_samples.csv' CSV HEADER;
COPY (SELECT * FROM service_health_alert_episode) TO '/tmp/ops02_episodes.csv' CSV HEADER;
```

导出文件**含端点摘要与详情文本**（已脱敏）⇒ 按运维文档密级保存。

## 4. 回退前后必须核对（验收 C08）

| 项 | 期望 |
|---|---|
| 旧健康端点 `GET /api/v1/system/status` | 回退前后**行为一致**（旧三态，未被本包改动） |
| 运行看板 `GET /api/v1/ops-dashboard/summary` | 回退前后**行为一致** |
| 任务队列与租约 | `document_processing_job` 行集合**不变**（监控只读 ⇒ 本来就不变） |
| 历史审计 | `service_health_alert_episode` 保留（L0/L1/L2 不删表）；L3 前已导出 |
| 权限 | 回退**不扩权**：`/ops-health/*` 摘掉即 404；其余端点角色不变 |
| 业务结果 | 本包**零业务写入**（只读 + 两张自有新表）⇒ 无业务副作用 |

## 5. 立即停止条件（任一命中即停受影响路径）

- 探针响应里出现**密码 / 连接串 / 敏感正文**（守卫：`containsSecretLike`）；
- 监控**改写了**业务表（租约 / 作业状态）；
- 误判全站故障（可选组件异常把 `siteStatus` 判成 `abnormal`）；
- 探针把**未知**显示成正常。

处置：立即 L0/L1 摘端点，保留证据（采样表 + 服务端日志），再排查。

## 6. 遗留物（回退后仍然存在的东西）

| 物 | 说明 |
|---|---|
| 两张新表 | L0/L1/L2 下**保留**（含采样与告警历史，供复盘） |
| `system_config` 的 `OPS_BACKUP_*` 键 | 由**备份流程**回写，不由本包写 ⇒ 回退不影响 |
| 旧端点 | 完全未改 |

## 7. 回退演练状态

⏸ **未实际执行**（与本包共用环境，无法自证）。责任人：**发布负责人**；
复跑条件：独立演练窗口，按本文件 §4 逐项核对并记录前后版本、权限、业务结果与审计。
