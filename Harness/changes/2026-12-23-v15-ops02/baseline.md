# OPS-02 基线（baseline）与 T01 功能差异表

- **任务包**：V1.5.1 · D 线 · 第 2 批 · OPS-02 服务健康、容量与恢复监控
- **任务书**：`docs/1220/QA_Harness_V1.5.1/D_平台与运营/OPS-02_服务健康、容量与恢复监控.md`
- **总控**：`docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`（§3 D 线第二批）
- **计划**：`docs/1220/QA_Development_Plan_V1.5.1.md`（§7 OPS-02）
- **worktree**：`.worktrees/v152-f`（分支 `feat/v15-ops02`）
- **基线 HEAD**：`8d4cd0bd`（`origin/main`）；开工前已快进到 `f9adb80d`
  （含 INT-05 #294、INT-06 #296、CHAT-01 #295）
- **迁移头**：基线 `0228`（唯一 head）⇒ 本包用 **`0229`**（`0228` 已被占）
- **新增开关**：**无**。外发渠道靠 `EXTERNAL_CHANNEL_NAMES`（空元组）fail-closed，
  不引入功能开关 ⇒ 不触发「两态表」新增行义务
- **已合并前置**：INT-08（#292，B03-QA 性能归因 + `scripts/ci/b03_experiment_guard.py`）、
  INT-05（#294，开放 REST/MCP + 只读端口）

---

## 1. Δ（首项差异验证）核实结论 ★

任务书 Δ：「逐服务核实心跳、最后采样时间、积压及恢复事件来源；停止隔离采样后再恢复
并重复上报。」

**核实方法**（静态 + 运行期双证）：

1. 静态：`git ls-files | grep -Ei 'ServiceStatusPage|OpsDashboardPage|health|ops'` ⇒
   既有能力集中在 `backend/app/services/service_status_service.py`、
   `backend/app/services/ops_dashboard_service.py`、`backend/app/api/v1/system.py`、
   `backend/app/api/v1/ops_dashboard.py`、`frontend/src/pages/ServiceStatusPage.tsx`、
   `frontend/src/pages/OpsDashboardPage.tsx`。
2. 运行期：读既有 `service_status_service.py`（235 行）⇒ **三态**
   （`up|down|not_configured`）、**无历史**、**无最近成功时间**、**无告警**、
   **无处置建议**、**无恢复记录**；`ops_dashboard_service.py`（679 行）⇒ 只提供
   队列/耗时/失败率/复核/证据/召回聚合，**无「服务是否健康」语义**，
   也**不区分未配置/停用/未知**。

**结论**：既有能力**不满足** C09 —— 「采样过期显示未知或过期」「恢复只关闭对应
事件」在基线上**没有载体**（没有历史采样表 ⇒ 无「过期」可言；没有周期状态 ⇒
无「只关闭对应事件」可言）。⇒ 本包的实质工作是**新增历史 + 周期 + 五态**，
而不是在旧状态页上打补丁。旧端点 `/api/v1/system/status` **保持原样**（回退面）。

---

## 2. T01 功能差异表（逐行登记）

| 能力 | 基线证据 | 基线判定 | 本包结论 |
|---|---|---|---|
| 核心依赖探测（PG/Neo4j/Milvus/Embedding） | `service_status_service.py`（4 个探测函数，每项独立超时 5s，阻塞 SDK 走专用线程池） | **复用** | 复用其**探测手法**（并发 + 独立超时 + 线程池隔离）；扩展到 13 项探针 |
| 状态词汇 | `ServiceStatus.status`：`up|down|not_configured`（3 态） | **需修改** | 新增五态 SSOT `ops_health/vocabulary.py`；**旧端点语义不动** |
| 「未配置 vs 停用 vs 未知」 | 基线只有 `not_configured`；无「停用」，无「未知」 | **需修改** | 新增 `disabled` / `unknown` 两态并给出可区分断言（C01） |
| 「未知不显示正常」 | 基线：探测失败 ⇒ `down`（不会误显示正常，但**没有未知**这一档） | **需修改** | `unknown` 独立成态；快照模式下过期采样 ⇒ `unknown`（C06/C09） |
| 最近成功时间 | 基线**无**（只有本次 `checkedAt`） | **需修改** | 新增 `service_health_probe_sample` 历史表 ⇒ `lastSuccessAt` |
| 探针清单（来源/时限/阈值/责任人/处置建议） | 基线**无** | **需修改** | 新增 `ops_health/catalog.py`；`GET /ops-health/probes` 直接暴露 |
| 处置建议 | 基线**无**（失败只给通用文案） | **需修改** | 每项探针登记 `remediation` + `owner` |
| 告警去重 | 基线**无** | **需修改** | 新增周期状态机 `ops_health/episodes.py` + `service_health_alert_episode` 表 |
| 恢复通知 | 基线**无** | **需修改** | 周期关闭时通知一次；`recoveryNotifiedAt` 只写一次 |
| 外发渠道 | 基线**无** | **外部阻塞** | `EXTERNAL_CHANNEL_NAMES = ()` ⇒ 结构上零外发；邮件/短信/钉钉**无凭据、无授权** ⇒ 登记阻塞 |
| 队列积压 | `ops_dashboard_service.py` 有 `queue.oldestQueuedSeconds` + severity（口径在看板，不在状态页） | **复用** | 复用同一数据源（`document_processing_job`），新增**独立探针**与阈值口径 |
| 索引延迟 | 看板 `timing.index`（avg/p50/p95） | **复用** | 复用数据源（`document_index_run`），新增 p95 阈值探针；**无样本 ⇒ unknown** |
| 后台任务心跳 / 租约 | 看板有 `queue.byState`；**租约过期**未单列 | **需修改** | 新增 `background_task` 探针：过期租约数 + 活跃执行数；**只报告不重领**（C03） |
| 备份新鲜度 / 恢复记录 | 基线**无** | **需修改** | 新增 `backup` 探针：读 `system_config` 两个键；**有备份 ≠ 恢复成功**（C04） |
| 迁移版本 | 基线**无** | **需修改** | 新增 `migration` 探针：比对 `alembic_version` 与代码 head |
| 服务构建版本 | 基线**无** | **需修改** | 新增 `service_version` 探针：读 `APP_VERSION`/`GIT_SHA` 等；未注入 ⇒ unknown |
| 外部数据源 | 基线**无**（只有管理员手动「连接测试」） | **需修改** | 新增 `external_datasource` 探针：**只读配置计数，不连业务库** |
| MinIO 对象存储 | 基线**无** | **需修改** | 新增 `minio` 探针：桶存在性；未配置 ⇒ `not_configured` |
| LLM | 基线**无** | **需修改** | 新增 `llm` 探针：**只核对配置**，不发起真实调用（不消耗 Token） |
| 旧健康端点 | `GET /api/v1/system/status` | **保留** | **不改语义**；回退面 |
| 运行看板 | `GET /api/v1/ops-dashboard/summary`（admin-only, 30s 缓存） | **保留** | 不改；OPS-02 是**独立**端点组 |

## 3. 复用与依赖对照

- **性能对照**：引用 INT-08（#292）的 B03-QA 性能归因结论 —— 探针**每项独立超时**
  （默认 5s）、阻塞 SDK 走**专用线程池**（`max_workers=4`），避免占满应用默认线程池；
  探针**不进入请求关键路径**（独立端点、可单独停用）。
- **后台任务**：复用**租约与心跳**语义 —— 探针只读 `document_processing_job.lease_until`
  与 `state`，**不重领、不改租约**（集成测试断言行集合前后逐字相等）。
- **既有健康检查**：`service_status_service.py` 的探测手法被复用，但**状态词汇分离**
  （旧三态不动，新五态另立 SSOT），避免改旧端点造成回归。

## 4. 阈值来源口径（★ 未签署）

初版全部阈值标 `建议值（待确认）`（`catalog.ADVISORY_SOURCE`）。
**没有任何一条被写成「已确认」**，单元测试
`test_threshold_source_is_not_presented_as_confirmed` 逐项守卫。
签署责任人：**发布负责人 + 平台运维**（复跑条件见 `verification.md` §5）。
