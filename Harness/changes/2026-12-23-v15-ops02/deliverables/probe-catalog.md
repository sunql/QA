# OPS-02 探针清单（probe catalog）

- **包**：OPS-02 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **机器可读源**：`backend/app/services/ops_health/catalog.py`（SSOT）
- **接口**：`GET /api/v1/ops-health/probes`（admin-only，返回同形状）
- **说明**：本清单与代码**同源生成**，不手写 ⇒ 不会与实现漂移。

## 汇总

- 探针总数：**13**
- 参与全站判定（required）：**7** —— `postgresql`、`milvus`、`minio`、`document_queue`、`index_latency`、`background_task`、`migration`
- 可选（optional，不误判全站故障）：**6**

## 明细

| 探针 | 分组 | 参与全站判定 | 时限(s) | 过期(s) | 阈值 | 阈值来源 | 处置建议 | 责任人 | 说明 |
|---|---|---|---|---|---|---|---|---|---|
| `postgresql` | dependency | 是 | 5 | 300 | — | 建议值（待确认） | 检查元数据库容器存活与连接池耗尽；确认 alembic 迁移已到 head。 | 平台运维 | 元数据库连通性（SELECT 1）。 |
| `milvus` | dependency | 是 | 5 | 300 | — | 建议值（待确认） | 检查 Milvus 容器与 etcd；确认集合未被误删；必要时按《Milvus 本地损坏重置》清卷重建。 | 平台运维 | 向量库连通性（checkHealth / list_collections）。 |
| `minio` | dependency | 是 | 5 | 600 | — | 建议值（待确认） | 检查 MinIO 容器与 MINIO_ENDPOINT/账号配置；确认桶 qa-knowledge-sources 存在。 | 平台运维 | 对象存储连通性（桶存在性）。未配置 ⇒ not_configured。 |
| `neo4j` | dependency | 否 | 5 | 600 | — | 建议值（待确认） | 检查 Neo4j 容器与 NEO4J_URI；可选组件，停用不影响全站判定。 | 平台运维 | 图库连通性（verify_connectivity）。可选。 |
| `external_datasource` | dependency | 否 | 5 | 900 | — | 建议值（待确认） | 用「数据源 → 连接测试」逐个复测；本监控只核对配置，不发起业务库连接。 | 数据管理员 | 外部业务数据源的**配置**可用性（只读计数，不连业务库）。 |
| `llm` | dependency | 否 | 5 | 900 | — | 建议值（待确认） | 检查 llm_config 中是否存在 is_active 且凭据完整的模型；必要时补配置。 | 平台运维 | LLM 模型配置可用性（**不发起真实调用**，不消耗 Token）。 |
| `embedding` | dependency | 否 | 5 | 900 | — | 建议值（待确认） | 检查 EMBEDDING_API_BASE / 激活的 provider 与凭据。 | 平台运维 | Embedding 服务连通性（GET /models）。未配置 ⇒ not_configured。 |
| `document_queue` | pipeline | 是 | 5 | 300 | 900 秒（最老排队时长） | 建议值（待确认） | 检查文档 worker 是否存活/是否被限流；查看 QUEUED 任务是否集中于某一 stage。 | 平台运维 | 文档处理队列积压（最老 QUEUED 任务等待时长）。 |
| `index_latency` | pipeline | 是 | 5 | 900 | 60000 毫秒（p95） | 建议值（待确认） | 查看 index run 失败率与向量写入耗时；确认 Milvus flush 配额未耗尽。 | 平台运维 | 索引写入延迟（近 24h p95）。**无样本 ⇒ unknown**，不冒充正常。 |
| `background_task` | pipeline | 是 | 5 | 300 | 0 个（过期租约数） | 建议值（待确认） | 确认 worker 是否宕机；**由运维按流程回收租约**，本监控只报告不重领。 | 平台运维 | 后台任务租约与心跳（过期租约数 / 活跃执行数）。只读，不重领任务。 |
| `backup` | platform | 否 | 5 | 86400 | 86400 秒（距上次成功备份） | 建议值（待确认） | 按备份手册执行备份并回写 OPS_BACKUP_LAST_SUCCESS_AT；恢复演练另记 OPS_BACKUP_LAST_RESTORE_AT。 | 发布负责人 | 备份新鲜度。**无备份记录 ⇒ unknown**；有备份**不等于**恢复成功。 |
| `migration` | platform | 是 | 5 | 3600 | — | 建议值（待确认） | 在受控窗口执行 alembic upgrade head；确认部署镜像与迁移版本一致。 | 发布负责人 | 数据库迁移版本与代码 head 的一致性。 |
| `service_version` | platform | 否 | 5 | 86400 | — | 建议值（待确认） | 确认镜像 tag 与 APP_VERSION / BUILD_SHA 一致；发版后回写。 | 发布负责人 | 服务构建版本可读性。未注入版本 ⇒ unknown。 |

## 五态口径

| 状态 | 含义 | 何时出现 |
|---|---|---|
| `normal` | 正常 | 探针在时限内成功 / 指标在阈值内 |
| `abnormal` | 异常 | 探针失败、超时、指标越阈 |
| `unknown` | 未知 | 未采样、采样过期、依赖不可用导致判不出、迁移版本不可读 |
| `not_configured` | 未配置 | 部署未配置该组件 |
| `disabled` | 停用 | 可选组件被主动关闭（`OPS_HEALTH_DISABLED_PROBES`） |

**硬不变式**：`unknown` 永不折叠成 `normal`；可选探针异常/停用不把全站判成故障。

## 停用与配置开关（环境变量）

| 变量 | 作用 | 默认 |
|---|---|---|
| `OPS_HEALTH_DISABLED_PROBES` | 逗号分隔的探针键 ⇒ 该探针报 `disabled` | 空（全部启用） |
| `OPS_HEALTH_NOTIFICATION_CHANNELS` | 外发允许名单 ∩ `EXTERNAL_CHANNEL_NAMES`（空） ⇒ **恒空** | 空 |
| `APP_VERSION` / `BUILD_VERSION` / `GIT_SHA` / `IMAGE_TAG` | `service_version` 探针的取值来源 | 未注入 ⇒ `unknown` |

## 已知判定边界（如实标注）

- `external_datasource`：**只读配置计数，不连业务库**（业务网与生产 DMZ 隔离 + 采购只读）；
  端到端连通性由管理员「数据源 → 连接测试」负责。
- `llm`：**不发起真实调用** ⇒ 不消耗 Token；上游可达性**不在**本探针判定范围。
- `index_latency`：统计窗口近 24h；**无样本 ⇒ `unknown`**，不冒充正常。
- `backup`：读 `system_config` 的 `OPS_BACKUP_LAST_SUCCESS_AT` / `OPS_BACKUP_LAST_RESTORE_AT`；
  **有备份 ≠ 恢复成功**；无记录 ⇒ `unknown`。
