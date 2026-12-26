# OPS-02 基线（baseline）与 T01 差异表（V1.5.2）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批 · P1）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/D_平台与运营/D4_OPS-02_监控可信度与告警恢复.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`
- **worktree**：`.worktrees/v152-d4`（分支 `feat/v152-d4`）
- **基线 HEAD**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（`origin/main`）—— 开工时工作树干净
- **同主题归档（复用）**：`Harness/changes/2026-12-23-v15-ops02/`（PR #299，`b7a10eda`，V1.5.1）
- **实际迁移头**：`0232 (head)`（唯一；`alembic heads` 实测）⇒ 本包**不新增/不修改迁移**
- **新增开关**：**无**（沿用既有环境变量，见 §2）
- **隔离环境**：
  - PostgreSQL：`localhost:5434` 独立测试库 `qa_metadata_test_v152_d4`（容器 `qa-pg-a1`；
    **未触碰 5433 的 `qa_metadata`**）
  - Neo4j：`bolt://localhost:7688`（容器 `qa-neo4j-test`）
  - Milvus：逻辑库 `qa_v152_d4`（只做 `checkHealth`；不改动集合）
  - `APP_ENV=test`；`TEST_DATABASE_URL` 显式导出
- **依赖**：真实 PostgreSQL（alembic `upgrade head` 建表）、Neo4j 测试实例、Milvus 健康探测；
  外部数据源 / LLM 探针**只读配置、不连业务库、不发真实调用**
- **角色**（测试夹具）：
  - admin：`{"X-User-Id": "ops-admin", "X-User-Roles": "admin"}`
  - viewer：`{"X-User-Id": "ops-viewer", "X-User-Roles": "viewer"}`
- **已有主线后续改动核对**：
  - `#303`（GOV-01，`b2b5fa63`）已把「迁移头硬编码断言」改为动态取代码 head
    （`test_v15_ops_02_health_api.py::_codeHeadRevision`）⇒ **不重复调整**；
  - `#302`（ONT-08，`908d70f6`）迁移 0230、`#303` 迁移 0231 ⇒ `migration` 探针按动态 head 比对。

---

## 1. Δ 专项核实（V1.5.2）

| 核实项 | 结论 | 证据 | 处置 |
|---|---|---|---|
| 实际迁移头 | `0232 (head)` 单 head | `backend/.venv/bin/python -m alembic heads` ⇒ `0232 (head)` | 无需改迁移 / 无需改固定版本断言（#303 已动态化） |
| 13 探针清单 | 清单齐备：7 required + 6 optional | `backend/app/services/ops_health/catalog.py`；`GET /api/v1/ops-health/probes`；单测 `test_catalog_covers_required_scope` | 复用 |
| 五态与「未知≠正常」 | 五态 SSOT；`unknown` 不折叠为 `normal` | `vocabulary.py`；单测/集成（见 `verification.md`） | 复用 + 补测（见 §3） |
| 阈值来源 | 全部 `建议值（待确认）`，未签署；来源 `catalog.py` | `deliverables/thresholds.md`；守卫单测 | 保持待签（B5 性能 + 运维签署） |
| 外发渠道 | `EXTERNAL_CHANNEL_NAMES=()` ⇒ 结构上零外发 | `notifications.py`；单测 `test_external_channel_names_are_empty` | 保持零外发（未获准） |
| 停用开关行为 | **确认差异**：`OPS_HEALTH_DISABLED_PROBES` 原先只有 4 个依赖类探针自行检查 ⇒ 其余 9 个（含 `milvus`）列入名单仍会实际探测 | 静态核对 `probes_dependency.py` + `probes_platform.py` + `probes.py`；新增 RED 单测 `test_all_probes_honor_disabled_env` | **已最小修复**（运行器统一裁决）+ 补测 |
| 采样过期展示 | **确认差异**：快照过期时 `status=unknown`/`isStale=true`，但 `detail` 仍沿用旧采样文本（如「pg ok」） | 新增集成测试 `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct` 先 RED | **已最小修复**（过期详情明说「采样已过期…」）+ 补测 |
| 真实浏览器 / 独立回退窗口 | 环境无浏览器；无独立回退演练窗口 | 任务边界「真实浏览器和独立回退待验」 | **保留待验**（不伪造外部证据） |

**开工基线测试（修改前，当前 HEAD）**：`test_v15_ops_02_health.py` + `test_v15_ops_02_health_api.py`
⇒ **45 passed**，退出码 0（日志 `/tmp/v152d4_baseline.log`）。

---

## 2. T01 功能差异表（对照验收矩阵 C01–C09）

| 编号 | 处置 | 验收必须断言 | 基线判定 | 证据来源 | 本包动作 | 责任人 |
|---|---|---|---|---|---|---|
| C01 | 复 | 未配置 Neo4j、主动停用及超时：状态可区分，可选组件不误判全站故障 | **已满足 + 缺真实探针证据** | 单测 `test_health_statuses_are_exactly_five` / `test_site_rollup_ignores_disabled_optional_component` / `test_not_configured_is_distinguishable_from_disabled`；集成 `test_disabled_optional_component_does_not_fail_site`、`test_abnormal_optional_component_is_listed_but_not_site_failure`、`test_not_configured_is_distinguishable_from_disabled`；故障演练 `optional_component_disabled` / `milvus_timeout` | 复用；补真实探针单测 `neo4j_probe_distinguishes...`；补集成 `disabled_probes_env...`（验证停用对所有探针对称生效）；修复停用运行器缺口 | D4 |
| C02 | 复 | 阻断单项探针：仅目标降级、其他组件仍更新、响应无连接串 | **已满足** | 集成 `test_blocked_probe_only_degrades_itself`（正文不含 `hunter2`/`qa_user`/`postgresql://`）；单测 `blocked_probe_only_degrades_itself`、`probe_timeout_is_abnormal_not_unknown`；故障演练 `milvus_unreachable_closed_port` / `milvus_timeout` | 复用；复跑演练（当前 HEAD） | D4 |
| C03 | 联 | 积压 + 过期心跳 + 活跃执行同时存在：定位积压与过期项，监控不重领任务 | **已满足** | 集成 `test_backlog_and_expired_lease_are_located_without_reclaiming`（作业行 `(id,state,attempt,lease_until)` 前后逐字相等）；故障演练 `queue_backlog_and_expired_lease` | 复用；复跑 | D4 |
| C04 | 联 | 过期备份及版本偏差：提示处置，不能把有备份等同恢复成功 | **部分满足 + 缺版本偏差负例** | 集成 `test_backup_without_record_is_unknown_not_normal`、`test_backup_record_without_restore_drill_is_flagged`、`test_expired_backup_is_abnormal_with_remediation`、`test_migration_probe_reports_version`（仅一致正例）；故障演练 `expired_backup` | 复用；补集成 `test_migration_version_drift_is_abnormal_with_remediation`（detail 含「不一致」+ 代码 head + remediation 非空） | D4 |
| C05 | 验 | 连续三次异常后恢复两次：一个故障周期 + 一次恢复 + 未批准外发为零 | **已满足（内部审计）；外发签署待验** | 集成 `test_three_abnormal_then_two_normal_is_one_episode`；单测 `three_abnormal_then_two_normal...`、`no_external_channel_is_approved`、`external_channel_names_are_empty`；`test_notification_gate_reports_zero_external_delivery` | 复用；补并发重复上报用例佐证去重；外发渠道签署**外部阻塞** | D4 / 运维+安全（签署） |
| C06 | 验 | 页面刷新与历史探针过期：失联显示未知或陈旧，不继续实时正常 | **缺集成证据 + 确认差异（过期 detail 沿用旧文本）** | 单测 `snapshot_marks_stale_sample_as_unknown`；集成 `test_snapshot_without_samples_is_unknown_not_normal`、`test_all_probes_unknown_gives_unknown_site_status`；前端 `v15_ops_02.test.tsx`「展示五态且未知不着绿色」「采样过期显式标注」「刷新失败时提示状态可能过期，不静默沿用旧值」 | 修复过期 detail；补集成 `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`；前端复用（真浏览器**待验**） | D4 / 前端负责人（真实浏览器） |
| C07 | 复 | 权限不足或依赖不可用：拒绝或待验，不扩权，不把未知当成功 | **已满足** | 集成 `test_report_requires_admin`、`test_probes_and_alerts_require_admin`、`test_admin_can_read_report`；路由鉴权守卫 `test_route_auth_guard.py`；全站 unknown 用例 | 复用；补 `snapshot` 亦 403 断言 | D4 |
| C08 | 验 | 停新轮询与通知，保留旧健康端点、任务队列及历史审计；恢复后重跑关键正反例，保留审计与最新撤权，无新增业务副作用 | **缺证据（隔离补测）+ 外部阻塞（独立回退窗口）** | 旧归档 `rollback.md`（不删表、不改旧端点）；前端刷新测试；**未执行**生产/独立回退演练 | 补隔离 API 级用例 `test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`（快照只读不增审计；旧 `/system/status` 200；作业行不变；viewer 403；恢复后正反例重跑）；**独立窗口保留待验** | D4 / 发布负责人（独立演练） |
| C09 | 联 | 停止隔离采样后再恢复并重复上报：采样过期显示未知/过期；恢复只关闭对应事件；缺数据不当健康 | **部分满足 + 缺证据（过期快照/恢复隔离/并发重复上报）+ 确认差异（停用名单不全）** | 集成 `test_unknown_does_not_close_open_episode`；单测 `unknown_does_not_close_episode`、`not_configured_does_not_close_episode`、`disabled_does_not_close_episode`、`new_abnormal_after_recovery_opens_new_episode` | 修复停用运行器 + 过期 detail；补集成 `test_snapshot_marks_stale_unknown...`、`test_recovery_closes_only_its_own_episode_and_does_not_repeat`、`test_concurrent_duplicate_reports_open_one_episode_and_one_recovery` | D4 |

---

## 3. 复用 / 补测 / 实际修改 / 仍阻塞

**复用（零改动，同 SHA 复跑）**
- 13 探针、五态 SSOT、故障周期状态机、外发闸门、脱敏实现、`/api/v1/ops-health/*` 三端点、
  `/api/v1/system/status`（旧三态，不改）、`ops-dashboard/summary`、`ServiceHealthBoard` / `ServiceStatusPage`；
- 旧归档 `Harness/changes/2026-12-23-v15-ops02/` 的六件套与交付物；
- `#303` 已动态化的迁移头断言（不重复调整）。

**补测（新增断言，既有文件；不新增测试文件）**
- `backend/app/tests/unit/test_v15_ops_02_health.py`：+4 节点
- `backend/app/tests/integration/test_v15_ops_02_health_api.py`：+6 节点（并强化 1 个既有节点断言）
- 前端复用既有 3 个文件复跑（无改动）

**实际修改（最小修复，两处生产行为）**
- `backend/app/services/ops_health/probes.py`：停用名单改由运行器统一裁决（13 探针一致）；
- `backend/app/services/ops_health/service.py`：快照过期时 `detail` 明示「采样已过期（无法判定，不显示正常）」。

**仍阻塞 / 待验（不代签）**
- 外发渠道（邮件/短信/钉钉）无凭据无授权 ⇒ 外发为零是结构结果，真实外发回执**待验**；
- 阈值签署（B5 性能实测 + 运维签署）**未签** ⇒ `deliverables/thresholds.md` 保持建议值；
- 真实浏览器 E2E（本环境无浏览器）**待验**；
- 生产/独立窗口回退演练（C08）**待验**；
- 下游 B4、B5、D1 接收回执**未回**（只完成独立验证与契约交付）。
