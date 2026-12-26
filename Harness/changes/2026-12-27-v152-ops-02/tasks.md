# OPS-02 实施清单（tasks · V1.5.2）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批 · P1）
- **分支**：`feat/v152-d4`（worktree `.worktrees/v152-d4`）
- **基线**：`31f910ee`（`origin/main`）
- **契约版本**：`ops-health-state/v1`
- **交付顺序**：先状态契约（`probe-state.csv` / `alert-receipts.md` / `thresholds.md`）→ 差异断言与最小修复 → 回归与证据 → 归档移交。

## 1. 步骤逐条（T01 → Δ → T02～T08）

| 步骤 | 任务书要求 | 本包交付 | 状态 |
|---|---|---|---|
| T01 | 建立差异表：实际 HEAD、开关、隔离环境、迁移头、依赖、角色；C01–C09 逐行登记已满足/缺能力/缺证据/被阻塞 + 来源与责任人 | `baseline.md` §1–§3（含实际 `alembic heads`=`0232`、角色、开关、隔离库） | ✅ |
| Δ | 核实际迁移头、替换固定版本断言；确认阈值来源与目标接收人；外发获批后才接通道；采样过期与未配置分开显示；保存实际请求与失败响应或待验说明 | `baseline.md` §1（`#303` 已动态化迁移头，不重复改；阈值来源与签署人见 `thresholds.md`；外发保持空名单 fail-closed）；`deliverables/probe-state-samples.json`（实际请求/响应：403 拒绝样例、unapproved channels 零外发样例、快照 stale 样例） | ✅（外发通道待签） |
| T02 | 定位断点并先交样例：心跳时间、采样窗口、状态、实例样例给 B4；核 13 探针配置、阈值来源、关闭行为；交接协议版本与拒绝样例、可用范围 | `design.md` §2–§3、§6；`deliverables/probe-state.csv`（13 行，由 `catalog.py` 生成）；`deliverables/alert-receipts.md`（协议版本 + 拒绝样例）；`deliverables/thresholds.md` | ✅（B4 回执待回） |
| T03 | 增量接入：隔离环境模拟过期心跳、队列积压、实例切换、未配 Neo4j、恢复；仅接获准告警目标；先写暴露差异的断言再最小修复 | 复用 T03/T04 既有集成用例；新增 `postgresql`/`neo4j` 真实探针状态区分单测、停用名单集成用例、快照过期/未配置区分用例；修复两处确认差异（运行器停用裁决、过期 detail） | ✅ |
| T04 | 异常与恢复：核实真实浏览器轮询、重复异常去重、恢复通知；独立窗口关闭新轮询与通知并恢复；关联 B5 签名单；保存执行前/拒绝时/恢复后记录 | 复用去重/恢复/零外发用例；新增并发重复上报用例与「恢复只关闭本探针周期」用例；`deliverables/thresholds.md` 签署单（B5 待填）；保存拒绝/恢复后样例于 `alert-receipts.md` 与 `probe-state-samples.json`；**真实浏览器与独立回退窗口待验** | ✅ 隔离 / ⏸ 真实浏览器+独立窗口 |
| T05 | 完整走查：`/status` 看探针、积压、版本；停采、连续异常、恢复、重复通知、未配置 Neo4j 与多实例；页面从菜单进入、直链、刷新、窄屏、键盘；保存后重进并核对后端 | 后端 API 完整链路覆盖上述状态（`/ops-health/report`、`/alerts`、`/probes`、旧 `/system/status`）；并发重复上报模拟多实例；前端复用既有组件测试（五态/刷新失败/非 admin 门禁/刷新按钮）；**真实浏览器走查待验**（环境无浏览器） | ✅ API / ⏸ 真实浏览器 |
| T06 | 场景回归：覆盖九行，先核既有输入再补正反例；重点「过期不误报健康、恢复不关闭其他实例、缺告警回执不签生产可用」；缺实例/身份/批准记录单列 | C01–C09 逐行见 §2；补测节点见 §3；缺 B5 性能、运维签署、外部告警回执、真实浏览器单列为待验（不降标准） | ✅ |
| T07 | 跨包联验：向 B4、B5、D1 交付三份文件；同业务样本与版本、跨系统运行号与映射、接收方成功/拒绝回执；未就绪先独立验证 | `deliverables/probe-state.csv`、`deliverables/alert-receipts.md`、`deliverables/thresholds.md`；运行号映射见 `verification.md` §8；**B4/B5/D1 回执未回 ⇒ 待回执** | ✅ 独立 / ⏳ 回执 |
| T08 | 回退与移交：停新轮询与通知，保留旧健康端点、任务队列、历史审计；恢复后重跑关键正反例、保留审计与最新撤权、无新增业务副作用；不可用依赖保留待验 | `rollback.md`（L0/L1/L2/L3 + 验证）；隔离 API 级用例 `test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`；**生产/独立窗口回退演练待验** | ✅ 隔离 / ⏸ 独立窗口 |

## 2. 验收矩阵逐项（C01–C09）

| 编号 | 处置 | 结论 | 证据（详见 `verification.md`） | 阻塞 / 复跑条件 |
|---|---|---|---|---|
| OPS-02.C01 | 复 | **通过**（隔离） | 既有单测/集成 + 新 `unit::test_neo4j_probe_distinguishes_not_configured_disabled_and_abnormal`、`integration::test_disabled_probes_env_marks_probes_disabled_without_probing`；故障演练 `optional_component_disabled` | 无 |
| OPS-02.C02 | 复 | **通过**（隔离） | 既有 `integration::test_blocked_probe_only_degrades_itself`（无连接串）；单测；故障演练 `milvus_unreachable_closed_port` / `milvus_timeout`（当前 HEAD 复跑） | 无 |
| OPS-02.C03 | 联 | **通过**（隔离） | 既有 `integration::test_backlog_and_expired_lease_are_located_without_reclaiming`；故障演练 `queue_backlog_and_expired_lease` | 无 |
| OPS-02.C04 | 联 | **通过**（隔离） | 既有备份三例 + 新 `integration::test_migration_version_drift_is_abnormal_with_remediation`；故障演练 `expired_backup` / `recovery` | 无 |
| OPS-02.C05 | 验 | **通过（内部审计）**；外发回执**待验** | 既有 `integration::test_three_abnormal_then_two_normal_is_one_episode`、`test_notification_gate_reports_zero_external_delivery`；新 `integration::test_concurrent_duplicate_reports_open_one_episode_and_one_recovery` | 外发渠道需运维/安全授权与凭据（本包不代签） |
| OPS-02.C06 | 验 | **通过（后端+组件级）**；真实浏览器**待验** | 既有单测/集成 + 新 `integration::test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`；前端 `v15_ops_02.test.tsx` / `serviceHealthBoardRefresh.test.tsx` | 无浏览器环境；有环境跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` |
| OPS-02.C07 | 复 | **通过**（隔离） | 既有 `integration::test_report_requires_admin`、`test_probes_and_alerts_require_admin`（补 snapshot 403）、`test_admin_can_read_report`；`test_route_auth_guard.py` | 无 |
| OPS-02.C08 | 验 | **隔离补测通过**；独立窗口回退演练**待验** | 新 `integration::test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`；`rollback.md` | 发布负责人独立演练窗口（不共用本包环境） |
| OPS-02.C09 | 联 | **通过**（隔离） | 既有 `invalid/unknown` 不关周期用例 + 新 `snapshot stale`、`recovery_closes_only_its_own_episode...`、`concurrent_duplicate_reports...` | 无 |

## 3. 新增测试节点汇总（交 B5；**不新增测试文件**）

**unit** `backend/app/tests/unit/test_v15_ops_02_health.py`（+4 节点）：
1. `test_all_probes_honor_disabled_env`
2. `test_disabled_probe_keys_parses_env_and_ignores_unknown`
3. `test_neo4j_probe_distinguishes_not_configured_disabled_and_abnormal`
4. `test_advisory_threshold_values_match_thresholds_deliverable`

**integration** `backend/app/tests/integration/test_v15_ops_02_health_api.py`（+6 节点，另强化 1 既有节点）：
1. `test_disabled_probes_env_marks_probes_disabled_without_probing`
2. `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`
3. `test_migration_version_drift_is_abnormal_with_remediation`
4. `test_recovery_closes_only_its_own_episode_and_does_not_repeat`
5. `test_concurrent_duplicate_reports_open_one_episode_and_one_recovery`
6. `test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`
- 强化（节点不变）：`test_probes_and_alerts_require_admin` 增补 `snapshot` 403 断言。

**CI 基线影响**：**未新增文件** ⇒ 分片文件面与 `baseline.csv` 不轮转；仅上述既有测试文件的节点数增加（交 B5 按 P0-06 口径登记，本包**未改** `baseline.csv`）。

## 4. 外部阻塞 / 待验（不代签）

| 项 | 现状 | 责任人 | 复跑条件 |
|---|---|---|---|
| 外发渠道与真实回执 | `EXTERNAL_CHANNEL_NAMES=()`，外发恒 0；无真实外部回执 | 运维 + 安全 | 凭据+签署后实现通道并登记名字；复跑 C05 并补回执 |
| 阈值签署 | 全部 `建议值（待确认）` | B5 + 平台运维 + 发布负责人 | 按 `thresholds.md` 签署单回填 `catalog.py` 并更新守卫 |
| 真实浏览器 E2E | 本环境无浏览器；仅组件级测试 | 前端负责人 | 有浏览器环境跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` 并留存脱敏证据 |
| 独立窗口回退演练（C08） | 仅隔离 API 级与 `rollback.md` | 发布负责人 | 独立窗口按 `rollback.md` 执行，记录前后版本/权限/业务/审计 |
| 生产故障演练 | 仅隔离演练（本机回环 + 隔离测试库） | 发布负责人 | 授权演练窗口 |
| 下游接收回执（B4/B5/D1） | 已产出交付物；**回执未回** | B4/B5/D1 | 接收方反馈成功/拒绝回执后回填 `alert-receipts.md` §5 |
