# OPS-02 结论（summary）

- **包**：OPS-02 · 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **分支**：`feat/v15-ops02`（worktree `.worktrees/v152-f`），**未 push、未开 PR、未合并**
- **基线**：`8d4cd0bd` → `f9adb80d`（`origin/main`）
- **迁移**：`0229`（唯一 head；`down_revision = "0228"`）
- **新增开关**：**无**
- **状态**：开发与验证完成；**外发渠道 / 生产演练 / 阈值签署 / 回退演练** 为外部阻塞

---

## 1. 做了什么（一句话）

在既有状态页、运行看板、健康检查与任务日志之上，**增量**加了一套
「13 项探针 + 五态状态 + 历史采样 + 故障周期去重 + 恢复通知（零外发）」的服务
健康面，并把探针清单、阈值来源、故障演练与运维步骤作为交付物交给发布负责人。

## 2. 关键设计取舍

| 取舍 | 决定 | 理由 |
|---|---|---|
| 状态词汇 | **新增五态 SSOT**，旧三态端点**一字不改** | 回退面最小；旧 `/api/v1/system/status` 继续有效 |
| 「未知」 | 独立成态，**永不折叠成正常** | 验收 C06/C09 的硬要求；缺数据当健康是最危险的误判 |
| 可选组件 | 不参与全站汇总，异常进 `degradedOptional` | C01「可选组件停用不误判全站故障」；但异常**要看得见** |
| 告警 | 按 `(probe_key, episode_no)` 落**故障周期** | 「连续三次异常」= 一个周期 = 一次告警；恢复 = 一次通知 |
| 恢复判定 | **只有显式 `normal` 才关闭周期** | C09「不把缺数据当健康」 |
| 外发 | `EXTERNAL_CHANNEL_NAMES = ()`，允许名单取交集 | 无凭据无授权 ⇒ **结构上零外发**（不是「配错才为零」） |
| 阈值 | 全部 `建议值（待确认）` + 守卫 | 不得冒充已签署的 SLA |
| 业务副作用 | 探针**只读**，监控**不重领任务** | C03 硬要求；集成测试逐字比对作业行前后一致 |
| 外部数据源 / LLM | 只读配置核对，**不连业务库 / 不发真实调用** | 采购只读 + 业务网隔离；不消耗 Token |
| 功能开关 | **不新增** | 避免「两态表」新增行义务与 CI 红；外发靠空名单 fail-closed |

## 3. 验证结论（详见 `verification.md`）

- 后端新增用例：**45 passed**（unit 26 + integration 19），退出码 0；
- 前端新增用例：**8 passed**，退出码 0；`npx tsc -b` 与 `npm run build` 均 exit 0；
- 守卫回归：路由鉴权 + 两态表 **30 passed**；旧状态页/看板相关 **27 passed**；
- 迁移：`alembic heads` = `0229 (head)`（唯一）；Schema drift **无 blocking**；
- 隔离故障演练：**7 场景全通过**，脚本退出码 0，证据 `deliverables/fault-drill.json`。

## 4. 真实阻塞（如实登记，不代签）

| 阻塞 | 现状 | 责任人 | 复跑条件 |
|---|---|---|---|
| **外发渠道**（邮件/短信/钉钉） | 无凭据、无授权 ⇒ `EXTERNAL_CHANNEL_NAMES` 空 ⇒ 外发次数恒 0 | 运维 + 安全 | 凭据 + 签署到位后实现通道并登记名字，复跑 C05 |
| **阈值签署** | 全部 `建议值（待确认）`，守卫强制不得写「已确认」 | 发布负责人 + 平台运维 | 逐项签署、回填 `catalog.thresholdSource`、同步放宽守卫 |
| **生产故障演练** | 只有隔离环境证据 | 发布负责人 | 授权演练窗口 |
| **回退演练**（C08） | 方案已成（`rollback.md`），**未实际执行** | 发布负责人 | 独立演练窗口，逐项核对前后版本/权限/业务结果/审计 |
| **CI 基线重算** | 本包新增 1 个 integration + 1 个 unit 文件 ⇒ CI 会报 `CI_SURFACE_CHANGED`(exit 6)，属预期；**本包未改** `baseline.csv` | INT-08 负责人 | 按 P0-06 流程重算 |
| **真浏览器 E2E** | 本环境无浏览器；前端证据为组件级渲染 | 前端负责人 | 有浏览器环境时 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` |
| **发布负责人接收回执** | 手册已交付，**不代签接收** | 发布负责人 | 书面回执 |

## 5. 交接（按「复用 / 补测 / 实际修改 / 仍阻塞」）

**复用（零改动）**
- `GET /api/v1/system/status`（旧三态健康端点）—— 回退面；
- `GET /api/v1/ops-dashboard/summary`（运行看板）—— 队列/耗时/失败率口径；
- `document_processing_job`（租约与心跳）、`document_index_run`（索引延迟）、
  `llm_config`、`data_source`、`system_config` —— 数据源；
- `milvus_client.checkHealth` / `neo4j_client.getDriver().verify_connectivity` —— 探测手法。

**补测（新增断言，未改生产语义）**
- 旧状态页/看板相关回归（27 例）、路由鉴权与两态表守卫（30 例）。

**实际修改（新增，不改既有契约）**
- 新增 `backend/app/services/ops_health/`（11 个模块）；
- 新增 `backend/app/domain/ops_health_schemas.py`、`backend/app/api/v1/ops_health.py`；
- 新增 `backend/app/models/service_health.py` + 迁移 `0229`（两张新表）；
- 新增 `backend/scripts/v15_ops_02_fault_drill.py`；
- 前端新增 `types/opsHealth.ts`、`api/opsHealth.ts`、
  `components/ops/ServiceHealthBoard.tsx`；`ServiceStatusPage.tsx` **增量**挂载
  （admin-only）；i18n 中英文各 +1 组键；
- `service_status_service.py` 的 `_sanitizeEndpoint` 改为转调新的脱敏实现
  （**行为逐字不变**，旧用例 18 例全绿）。

**仍阻塞**：见 §4。

## 6. 未触碰的东西（纪律自证）

- 未修改 A（问答/应用）、B（查询/指标/规则）、C（本体/文档）线的任何契约；
- 未触碰生产（全部在 `qa_metadata_test_v152f` / `qa_v152f` / `7688` 隔离环境）；
- 未修改 `baseline.csv`；
- 未新增功能开关 ⇒ 无「两态表」新增行义务；
- 未代签 G1–G5；
- 数字未知一律写 `unknown`（无样本的指标、无备份记录、未注入版本 ⇒ `unknown`）。

## 7. 提交

1. `feat(v15-ops02): OPS-02 服务健康/容量/恢复监控（探针清单 + 五态 + 告警去重与恢复通知 + 隔离故障演练）`
2. `docs(v15-ops02): 归档 OPS-02 六件套与交付物（探针清单 / 阈值来源 / 故障演练 / 运维步骤）`
