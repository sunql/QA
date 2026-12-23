# OPS-02 实施清单（tasks）

- **包**：OPS-02 服务健康、容量与恢复监控（V1.5.1 · D 线 · 第 2 批）
- **分支**：`feat/v15-ops02`（worktree `.worktrees/v152-f`）
- **状态**：全部开发项已完成；**外发渠道**与**生产演练**为外部阻塞（见 §5）

---

## 1. 任务书步骤逐条对照

| 步骤 | 任务书要求 | 交付 | 状态 |
|---|---|---|---|
| Δ | 逐服务核实心跳/最后采样/积压/恢复事件来源；停止采样后再恢复重复上报 | `baseline.md` §1（核实结论：基线**不满足** C09，无历史载体）+ 集成测试 `test_unknown_does_not_close_open_episode` | ✅ 完成 |
| T01 | 建立差异表（入口/调用链/读写/权限/开关/测试），登记复用/仅补测/需修改/外部阻塞 | `baseline.md` §2（22 行差异表） | ✅ 完成 |
| T02 | 每项探针登记来源、时限、最后成功与责任人；先固定「未配置 Neo4j / 主动停用 / 超时」输入与断言 | `catalog.py`（13 项 × 来源/时限/阈值/处置/责任人）+ 单测 `test_every_probe_registers_source_remediation_and_owner`、`test_not_configured_is_distinguishable_from_disabled`；集成 `test_disabled_optional_component_does_not_fail_site` | ✅ 完成 |
| T03 | 复用现有连接检查并限制并发及超时；「隔离环境阻断单项探针」⇒ 仅目标降级、其他仍更新、响应无连接串 | `probes.py`（`asyncio.wait_for` 每项独立超时）+ `probes_dependency.py`（专用线程池）+ 集成 `test_blocked_probe_only_degrades_itself` | ✅ 完成 |
| T04 | 接入队列、索引、任务心跳与租约；「积压 + 过期心跳 + 活跃执行同时存在」⇒ 定位积压与过期项，**监控不擅自重领任务** | `probes_platform.py`（`probeDocumentQueue` / `probeIndexLatency` / `probeBackgroundTask`）+ 集成 `test_backlog_and_expired_lease_are_located_without_reclaiming`（断言行集合前后逐字相等） | ✅ 完成 |
| T05 | 核对备份时间、恢复记录、迁移版本与构建版本；「过期备份及版本偏差」⇒ 提示处置，**不能把有备份等同恢复成功** | `probeBackup` / `probeMigration` / `probeServiceVersion` + 集成 `test_backup_without_record_is_unknown_not_normal`、`test_backup_record_without_restore_drill_is_flagged`、`test_expired_backup_is_abnormal_with_remediation`、`test_migration_probe_reports_version` | ✅ 完成 |
| T06 | 按组件和故障周期去重，恢复后关闭；「连续三次异常后恢复两次」⇒ 一个故障周期与一次恢复，**未批准外发为零** | `episodes.py` + `service_health_alert_episode` + 集成 `test_three_abnormal_then_two_normal_is_one_episode`（告警 1 次 / 恢复 1 次 / 外发 0） | ✅ 完成 |
| T07 | 跨模块联验；页面刷新与历史探针过期 ⇒ 失联显示未知或陈旧，不能继续显示实时正常 | 快照模式 `OpsHealthService.snapshot()`（超 `staleAfterSeconds` ⇒ unknown）+ 前端刷新失败告警 + 集成 `test_snapshot_without_samples_is_unknown_not_normal`、`test_all_probes_unknown_gives_unknown_site_status` | ✅ 完成（**真浏览器复跑未执行**，见 §3） |
| T08 | 停新轮询与通知，保留原健康端点、任务队列及历史审计；权限不足时重复首个场景 ⇒ 拒绝或报告待验 | 回退方案 `rollback.md`（不停旧端点、不删表）；集成 `test_report_requires_admin` 等 3 条权限用例 | ✅ 完成（回退**未实际执行**，见 §3） |

## 2. 交付物清单

| 交付物 | 路径 |
|---|---|
| 探针清单 | `deliverables/probe-catalog.md`（机器可读源：`backend/app/services/ops_health/catalog.py`；接口：`GET /api/v1/ops-health/probes`） |
| 阈值来源 | `deliverables/threshold-sources.md`（全部 `建议值（待确认）`） |
| 故障演练 | `deliverables/fault-drill.json`（7 场景，`allPassed=true`，退出码 0）+ `backend/scripts/v15_ops_02_fault_drill.py` |
| 运维步骤 | `deliverables/ops-runbook.md`（告警处置 + 恢复手册，交给发布负责人） |

## 3. 未执行 / 待验项（如实登记）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| 真浏览器 E2E（`e2e/v15_ops_02.spec.ts`） | 本环境**无浏览器**；前端证据为组件级渲染（vitest） | 前端负责人 | 有浏览器环境时跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` |
| **回退演练**（T08 实际停轮询/停通知） | 回退会停掉本包端点，与本包共用一个环境，无法自证 | 发布负责人 | 独立演练窗口：按 `rollback.md` 执行并记录前后版本/权限/业务结果/审计 |
| **阈值签署** | 全部阈值为「建议值（待确认）」 | 发布负责人 + 平台运维 | 签署后回填 `catalog.thresholdSource` 并跑 `test_threshold_source_is_not_presented_as_confirmed`（该守卫需同步放宽） |
| **外发渠道启用** | 邮件/短信/钉钉**无凭据、无授权** | 运维 + 安全 | 拿到凭据 + 签署后实现通道并把名字加进 `EXTERNAL_CHANNEL_NAMES` |
| **生产故障演练** | 无生产演练窗口授权 | 发布负责人 | 授权窗口内按 `ops-runbook.md` 走一次 |
| CI 基线重算 | 本包**新增 1 个 integration 文件**（见 §4） | INT-08 负责人 | 按 P0-06 流程重算 `baseline.csv`（**本包未改** `baseline.csv`） |

## 4. 对 CI 基线的影响（★ 需重算）

新增测试文件（CI 分片会按 `find ... | sort` 下标轮转 ⇒ **新增文件会改变分片归属**）：

- `backend/app/tests/integration/test_v15_ops_02_health_api.py`（**新增 integration**）
- `backend/app/tests/unit/test_v15_ops_02_health.py`（新增 unit）

⇒ **CI 门禁会报 `CI_SURFACE_CHANGED`（exit 6）**，属预期。
本包**未改** `baseline.csv`（纪律要求），基线重算交 INT-08 统一做。

## 5. 外部阻塞（不代签）

| 阻塞 | 影响 | 责任人 | 复跑条件 |
|---|---|---|---|
| 外发渠道（邮件/短信/钉钉）无凭据、无授权 | 告警只在系统内可见（看板 + 审计），**不外发**；`externalDeliveryCount` 恒 0 | 运维 + 安全 | 签署 + 凭据到位后实现通道并登记到 `EXTERNAL_CHANNEL_NAMES` |
| 阈值未签署 | 全部阈值为「建议值（待确认）」，不可作为 SLA 引用 | 发布负责人 + 平台运维 | 逐项签署并回填来源 |
| 生产演练窗口未授权 | 只有**隔离环境**演练证据 | 发布负责人 | 授权窗口 |
| 「发布负责人接收告警与恢复手册」的**真实回执** | 本包只交付手册，**不代签接收** | 发布负责人 | 书面回执 |

## 6. 提交计划（conventional commits，中文）

1. `feat(v15-ops02): OPS-02 服务健康/容量/恢复监控（探针清单 + 五态 + 告警去重与恢复通知 + 隔离故障演练）`
2. `docs(v15-ops02): 归档 OPS-02 六件套与交付物（探针清单 / 阈值来源 / 故障演练 / 运维步骤）`
