# OPS-02 告警处置与恢复手册（ops runbook）

- **交接对象**：发布负责人（接收告警与恢复手册）
- **包**：OPS-02 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **适用范围**：本手册只覆盖 OPS-02 探针所观测的组件；
  既有 `ServiceStatusPage`（旧三态依赖卡片）与运行看板的处置流程**继续有效**。
- ⚠️ **阈值尚未签署**：下表阈值均为「建议值（待确认）」，处置时请以「现象」为主、
  阈值为辅（见 `threshold-sources.md`）。

---

## 0. 怎么看（30 秒版）

1. 打开 **系统 → 服务状态** 页（`/service-status`）；admin 账号可见下方的
   **服务健康与恢复监控** 面板。
2. 先看 **全站状态**：
   - `正常` ⇒ 无 required 探针异常；
   - `异常` ⇒ 至少一个 required 探针异常 ⇒ 按 §2 处置；
   - `未知` ⇒ **不是「正常」** ⇒ 先看是不是监控自身失联（§3）；
   - `未配置` / `停用` ⇒ 该组件未部署或被主动关闭，**不判全站故障**。
3. 再看 **可选组件异常** 提示行：列出的组件异常但**不影响**全站判定，仍需处理。
4. 告警周期表给出「哪一次异常、什么时候开始、告警几次、恢复没有、外发几次」。

> ⚠️ **没有外发**：邮件/短信/钉钉**未获准**（见 §5）。目前告警只在系统内可见
> （看板 + 周期记录）。**不会**有人收到短信 —— 需要主动巡检。

## 1. 状态含义速查

| 状态 | 含义 | 你该做什么 |
|---|---|---|
| `normal` 正常 | 探针在时限内成功 | 无 |
| `abnormal` 异常 | 探针失败/超时/指标越阈 | 按 §2 定位 |
| `unknown` 未知 | 未采样 / 采样过期 / 依赖不可用导致判不出 | 按 §3 定位（**不要**当正常） |
| `not_configured` 未配置 | 部署未配置该组件 | 确认是否预期（如不部署 MinIO 则登记为停用） |
| `disabled` 停用 | 可选组件被主动关闭 | 确认停用是否有意（`OPS_HEALTH_DISABLED_PROBES`） |

## 2. 按探针的处置步骤

### 2.1 `postgresql`（元数据库，required）

- 现象：`abnormal`「元数据库不可达」。
- 步骤：① `docker ps` 看容器；② 检查连接池是否耗尽（`DB_POOL_SIZE` /
  `DB_MAX_OVERFLOW`，`system_config` 覆盖生效）；③ 确认 `alembic_version`
  与代码 head 一致（看 `migration` 探针）；④ 恢复后确认 `migration` 探针转 `normal`。
- 兜底：元数据库不可用 ⇒ 全站不可用 ⇒ 按既有《CentOS7 部署 / 回滚》手册处理。

### 2.2 `milvus`（向量库，required）

- 现象：`abnormal`「向量库不可达」或「探测超时」。
- 步骤：① 看 Milvus 容器与 etcd；② 确认集合未被误删；③ 若 `has_connection` 假活
  或 `code=106` ⇒ 按《Milvus 本地损坏重置》**清三卷 + 重建向量**；
  ⚠️ 重建后必须 **purge → seed → run** 并按 `--corpus-only` 口径复验。
- 兜底：检索能力不可用 ⇒ 问答链路降级（按既有 D 线处置）。

### 2.3 `minio`（对象存储，required）

- 现象：`not_configured`（未配 `MINIO_ENDPOINT`/账号）或 `abnormal`「对象存储不可达或桶缺失」。
- 步骤：① 确认是否部署 MinIO；② 确认环境变量；③ 确认桶 `qa-knowledge-sources` 存在；
  ④ 源文件留存依赖此桶 ⇒ 不可用时**上传会失败**。

### 2.4 `neo4j`（图库，optional）

- 现象：`abnormal` / `disabled` / `not_configured`。
- ⚠️ **可选组件**：异常**不判全站故障**。处置前先确认「是否有人主动停用」
  （`OPS_HEALTH_DISABLED_PROBES`）。

### 2.5 `external_datasource`（外部业务数据源，optional）

- 现象：`not_configured`（没有启用的数据源）/ `abnormal`（配置不可读）。
- ⚠️ 本探针**不连业务库** ⇒ 端到端连通性要人工用「数据源 → 连接测试」复测。
- 处置：核对 `data_source` 的 `is_active` 与 host/端口配置；业务库连通性问题
  按《生产连不到业务库》口径处理（先 `nc -z`）。

### 2.6 `llm`（模型配置，optional）

- 现象：`not_configured`（没有启用且凭据完整的模型）。
- ⚠️ 本探针**不发起真实调用** ⇒ **不消耗 Token**；「上游可达」不在判定范围。
- 处置：核对 `llm_config`（`is_active` + `api_key_encrypted`）。

### 2.7 `embedding`（optional）

- 现象：`not_configured` / `abnormal`。
- 处置：核对 `EMBEDDING_API_BASE` 或激活的 provider；注意**维度不匹配**会让
  客户端直接抛错。

### 2.8 `document_queue`（队列积压，required）

- 现象：`abnormal`「队列积压 N 秒（排队 M 个）」。
- 步骤：① 看 worker 容器是否存活/被限流；② 看积压是否集中在某个 `stage`
  （用运行看板的 `queue.byStage`）；③ 确认 Milvus flush 配额（0.1 qps）未耗尽。
- ⚠️ 监控**不会**替你重领任务。

### 2.9 `index_latency`（索引延迟，required）

- 现象：`abnormal`「索引 p95 N 毫秒」/ `unknown`「近 24h 无索引样本」。
- `unknown` **不等于**正常：先确认是不是**根本没有文档在处理**（业务停了）
  或采样窗口没数据。

### 2.10 `background_task`（后台任务租约，required）

- 现象：`abnormal`「过期租约 N 个（活跃执行 M 个）」。
- 步骤：① 确认 worker 是否宕机；② 按既有**租约回收**流程回收过期租约
  （只回收 `lease_until` 已过期的行，**不影响**别的副本正在跑的任务）。
- ⚠️ **监控只报告，不重领**（集成测试已断言作业行前后逐字相等）。

### 2.11 `backup`（备份新鲜度，optional）

- 现象：`unknown`「没有备份成功记录」/ `abnormal`「备份已过期」。
- 处置：① 按备份手册执行备份；② 成功后回写 `system_config`：
  `OPS_BACKUP_LAST_SUCCESS_AT = <ISO8601>`；
  ③ 做过恢复演练后回写 `OPS_BACKUP_LAST_RESTORE_AT`。
- ⚠️ **有备份 ≠ 恢复成功**：详情里会写「无恢复演练记录」—— 两者都要有。

### 2.12 `migration`（迁移版本，required）

- 现象：`abnormal`「迁移版本 X 与代码 head Y 不一致」/ `unknown`「迁移版本不可读」。
- 处置：在受控窗口执行 `alembic upgrade head`；确认部署镜像与迁移版本一致。
- ⚠️ 回退时**先 downgrade 再换镜像**（既有回滚口径）。

### 2.13 `service_version`（构建版本，optional）

- 现象：`unknown`「未注入构建版本」。
- 处置：发版时注入 `APP_VERSION` / `GIT_SHA` / `IMAGE_TAG` 之一。

## 3. 「未知」怎么查（不要当正常）

| 现象 | 排查 |
|---|---|
| 报告整体 `unknown` | 监控自身失联：看服务端日志；刷新一次；确认报告端点可达 |
| 单个探针 `unknown` 且详情「从未采样」 | 该探针**还没有成功采样过**（刚上线 / 一直没跑成功） |
| 单个探针 `unknown` 且详情「采样已过期」 | 采样超过 `staleAfterSeconds` ⇒ 监控**很久没跑成功**了 ⇒ 查该依赖 |
| 页面提示「本次刷新失败，下方数据可能已过期」 | 前端拿不到新数据 ⇒ **不要**继续相信页面上的绿色 |

## 4. 恢复演练与验证

- **恢复的定义**：探针回到 `normal` ⇒ 周期关闭、**恢复通知记 1 次**、
  `recoveryNotifiedAt` 落库；**缺数据不算恢复**（`unknown` / `not_configured` /
  `disabled` 都**不关闭**周期）。
- **验证方式**：刷新报告 → 看该探针状态、`lastSuccessAt`（最近成功时间）、
  周期表的「已恢复 + 恢复次数 1 + 外发次数 0」。
- **演练脚本**（隔离环境，7 场景）：
  `backend/scripts/v15_ops_02_fault_drill.py`（退出码 0 = 全场景符合期望），
  证据见 `deliverables/fault-drill.json`。
- **生产演练**：需演练窗口授权（当前**未执行**）。

## 5. 外发通知（当前为 0）

- `EXTERNAL_CHANNEL_NAMES` 为**空元组** ⇒ 允许名单写什么都没用（fail-closed）。
- 报告里 `notification.externalDeliveryCount` **恒为 0**，
  `approvedChannels` **恒为空**。
- 启用条件：① 拿到凭据；② 拿到运维/业务签署；③ 实现通道并把名字加进
  `EXTERNAL_CHANNEL_NAMES`；④ 在 `verification.md` §5 登记并复跑 C05 用例。

## 6. 交班检查单

- [ ] 全站状态不是 `未知`（未知要查，不要放过）
- [ ] 无 required 探针 `异常`
- [ ] 「可选组件异常」提示行里的组件都已确认
- [ ] `background_task` 无过期租约（或已按流程回收）
- [ ] `migration` 与代码 head 一致
- [ ] `backup` 不是 `未知`（有备份记录）且详情里**有**恢复演练记录
- [ ] 周期表里没有长时间未关闭的 `进行中` 周期
