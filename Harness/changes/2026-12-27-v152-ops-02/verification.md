# OPS-02 验证记录（verification · V1.5.2）

- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批）
- **分支/worktree**：`feat/v152-d4` / `.worktrees/v152-d4`
- **基线 SHA**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（`origin/main`）
- **本包提交**：
  - `b383aea2` `docs(ops02): 先交监控状态契约（probe-state.csv / alert-receipts.md / thresholds.md + 实际请求样例）`
  - `198788be` `feat(ops02): 停用名单统一由运行器裁决 + 快照过期详情明示，补监控可信度与恢复回归`
  - 本归档提交（`docs(ops02): …`，见 `git log`）
- **环境**：`APP_ENV=test`；`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d4`（独立库，**不碰 5433 的 `qa_metadata`**）；`TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v152_d4`；**未动生产/共享容器**
- **迁移头**：`0232 (head)`（单 head，`backend/.venv/bin/python -m alembic heads`）；**无迁移变更**
- **角色**：admin `{"X-User-Id": "ops-admin", "X-User-Roles": "admin"}`；viewer `{"X-User-Id": "ops-viewer", "X-User-Roles": "viewer"}`
- **开关**：未新增功能开关；涉及环境变量 `OPS_HEALTH_DISABLED_PROBES`、`OPS_HEALTH_NOTIFICATION_CHANNELS`（均测试内临时设置并还原）
- **运行号**：`V152-D4-20261227-01`；契约版本 `ops-health-state/v1`

---

## 1. 修改前基线（T01 / 起始测试）

命令（backend 目录，显式导出隔离 env，经 `/tmp/qa_pytest_lock.py` 串行）：

```bash
export APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d4' \
  MILVUS_TEST_DB_NAME='qa_v152_d4'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_ops_02_health.py \
  app/tests/integration/test_v15_ops_02_health_api.py
```

| 时点 | 退出码 | 结果 | 日志 |
|---|---:|---|---|
| 修改前（基线 `31f910ee`） | **0** | **45 passed**（unit 26 + integration 19），2 warnings，36.80s | `/tmp/v152d4_baseline.log` |

## 2. 本包定向测试（TDD：RED → 最小修复 → GREEN）

| 时点 | 命令/范围 | 退出码 | 结果 | 日志 |
|---|---|---:|---|---|
| RED · 停用名单缺口 | `pytest -q -p no:randomly app/tests/unit/test_v15_ops_02_health.py` | **1** | **1 failed, 28 passed**：`test_all_probes_honor_disabled_env` 失败（只有 4/13 探针检查 `disabledProbes`） | `/tmp/v152d4_red_unit.log` |
| RED · 过期 detail 缺口 | 同 55 节点组合（新增集成用例） | **1** | **1 failed, 53 passed**：`test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct` 失败（`detail='pg ok'` 未明示过期） | `/tmp/v152d4_green.log` |
| GREEN（修复后首跑） | `pytest -q -p no:randomly app/tests/unit/test_v15_ops_02_health.py app/tests/integration/test_v15_ops_02_health_api.py` | **0** | **55 passed**（unit 30 + integration 25），2 warnings，90.31s；**跳过 0** | `/tmp/v152d4_green2.log` |
| GREEN（最终树复跑：压缩行数/修 import 顺序后，772 行 ≤800、ruff 绿） | 同上 | **0** | **55 passed**，2 warnings，50.29s；末行 `EXIT=0` | `/tmp/v152d4_final.log` |

**本包新增节点**（不新增测试文件，详见 `tasks.md` §3）：
- unit +4：`test_all_probes_honor_disabled_env`、`test_disabled_probe_keys_parses_env_and_ignores_unknown`、
  `test_neo4j_probe_distinguishes_not_configured_disabled_and_abnormal`、
  `test_advisory_threshold_values_match_thresholds_deliverable`；
- integration +6（另强化 `test_probes_and_alerts_require_admin` 增补 snapshot 403）：
  `test_disabled_probes_env_marks_probes_disabled_without_probing`、
  `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`、
  `test_migration_version_drift_is_abnormal_with_remediation`、
  `test_recovery_closes_only_its_own_episode_and_does_not_repeat`、
  `test_concurrent_duplicate_reports_open_one_episode_and_one_recovery`、
  `test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`。

**CI 基线影响**：未新增 integration/unit **文件** ⇒ 分片文件面不轮转、`baseline.csv` 未改；
仅既有两文件节点数 +10（交 B5 按 P0-06 口径登记）。

## 3. 前端（无改动，复用复跑；任务书 §5）

| 命令 | 退出码 | 结果 | 日志 |
|---|---:|---|---|
| `npm run test -- src/pages/__tests__/v15_ops_02.test.tsx src/tests/opsHealthApi.test.ts src/tests/serviceHealthBoardRefresh.test.tsx` | **0** | **3 files / 13 tests passed**（jsdom 非断言噪声照旧） | `/tmp/v152d4_fe_test.log` |
| `npm run build` | **0** | `tsc -b && vite build` 成功，`✓ built in 19.71s`（主 chunk 4,199.37 kB，沿用既有） | `/tmp/v152d4_fe_build.log` |
| `git diff --check` | **0** | 无空白/行尾问题 | — |

> 本包**无前端改动** ⇒ 未新增 `api/*.ts` 导出、未新增分页列表；真实浏览器 E2E 仍**待验**（环境无浏览器）。

## 4. 隔离故障演练（当前 HEAD 复跑）

```bash
cd backend
DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_d4' \
  .venv/bin/python scripts/v15_ops_02_fault_drill.py \
  --out ../Harness/changes/2026-12-27-v152-ops-02/deliverables/fault-drill-v152.json
```

- 退出码 **0**；`allPassed=true`（7/7）；`databaseTarget=localhost:5434/qa_metadata_test_v152_d4`；
  日志 `/tmp/v152d4_drill.log`；证据 `deliverables/fault-drill-v152.json`。

| 场景 | 实际 | 判定 |
|---|---|---|
| `minio_not_configured` | `not_configured`「未配置对象存储（MINIO_ENDPOINT / 账号）」 | ✅ |
| `milvus_unreachable_closed_port` | `abnormal`「探测超时」（回环无监听端口 5s 收敛） | ✅ |
| `milvus_timeout` | `abnormal`「探测超时」（回环黑洞监听器） | ✅ |
| `optional_component_disabled` | `disabled`「已主动停用（OPS_HEALTH_DISABLED_PROBES）」（运行器统一裁决后的新详情） | ✅ |
| `queue_backlog_and_expired_lease` | `document_queue=abnormal`「队列积压 14400 秒（排队 1 个）」/ `background_task=abnormal`「过期租约 1 个（活跃执行 2 个）」 | ✅ |
| `expired_backup` | `abnormal`「备份已过期（距上次成功 259200 秒）」 | ✅ |
| `recovery` | `backup=normal`「距上次成功备份 0 秒；无恢复演练记录」/ `background_task=normal`「无过期租约（活跃执行 0 个）」 | ✅ |

> 演练只用本机回环假端口与独立测试库，**未停任何共享容器**；种入行脚本结束已清理。

## 5. 回归与守卫

| 命令 | 退出码 | 结果 | 日志 |
|---|---:|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_service_status_service.py app/tests/unit/test_feature_flags_two_state.py app/tests/integration/test_route_auth_guard.py app/tests/integration/test_service_status_api.py app/tests/unit/test_ops_dashboard_service_smoke.py app/tests/integration/test_ops_dashboard_api.py` | **0** | **59 passed**，1 warning，70.64s（旧端点/看板/鉴权/两态表守卫） | `/tmp/v152d4_regression.log`（末行 `EXIT=0`） |
| `python -m alembic heads` | **0** | `0232 (head)`（唯一） | — |
| `ruff check app/services/ops_health/probes.py app/services/ops_health/service.py app/tests/unit/test_v15_ops_02_health.py app/tests/integration/test_v15_ops_02_health_api.py` | **0** | `All checks passed!` | — |

## 6. 实际请求 / 响应样例（Δ：实际请求与失败响应）

证据文件：`deliverables/probe-state-samples.json`（运行号 `V152-D4-20261227-01`，基线 `31f910ee`，隔离库
`localhost:5434/qa_metadata_test_v152_d4`，已脱敏，无连接串/口令）：

| 样例 | 请求（角色/开关） | 预期 | 实际 |
|---|---|---|---|
| 权限拒绝 | `GET /api/v1/ops-health/report`，viewer | 403 | **403** `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}` |
| 权限拒绝（快照） | `GET .../report?mode=snapshot`，viewer | 403 | **403**（同上） |
| 采样过期 vs 未配置 | snapshot，admin；种入 postgresql 2h 前 normal、neo4j 新鲜 not_configured | 过期⇒unknown+isStale；未配置保持 not_configured | `postgresql=unknown, isStale=true, sampleAgeSeconds=7200, detail=采样已过期（无法判定，不显示正常）`；`neo4j=not_configured, isStale=false`；`siteStatus=unknown` |
| live 上报 + 未批准外发 | live，admin；`OPS_HEALTH_NOTIFICATION_CHANNELS=email,sms,dingtalk` | 未获准⇒无外发；异常/未配置/正常可区分 | `siteStatus=abnormal`；`degradedOptional=["backup"]`；`notification.approvedChannels=[]`、`externalDeliveryCount=0`；`milvus=abnormal`、`backup=abnormal`（周期 open，alertCount=1，externalDeliveryCount=0）、`neo4j=not_configured`、`postgresql=normal` |
| 重复上报 | 同状态再报一次；`GET /ops-health/alerts` | 周期不重复、外发 0 | episodes 仍 2 条（backup/milvus），各 `alertCount=1`、`externalDeliveryCount=0` |
| 探针清单 | `GET /ops-health/probes`，admin | 13 项（7 required + 6 optional），阈值来源全待确认 | `count=13, required=7, optional=6, thresholdSources=["建议值（待确认）"]` |

## 7. 验收矩阵逐条回填（C01–C09）

| 编号 | 结论 | 测试节点 / 证据（SHA 31f910ee + `198788be`，隔离环境） | 预期 / 实际 | 阻塞 / 复跑条件 |
|---|---|---|---|---|
| OPS-02.C01 | **通过** | 既有 `unit::test_health_statuses_are_exactly_five` / `test_site_rollup_ignores_disabled_optional_component` / `test_not_configured_is_distinguishable_from_disabled`；既有 `integration::test_disabled_optional_component_does_not_fail_site`、`test_abnormal_optional_component_is_listed_but_not_site_failure`、`test_not_configured_is_distinguishable_from_disabled`；**新增** `unit::test_neo4j_probe_distinguishes_not_configured_disabled_and_abnormal`、`integration::test_disabled_probes_env_marks_probes_disabled_without_probing`；故障演练 `optional_component_disabled` / `milvus_timeout`（退出码 0） | 未配置/停用/超时可区分，可选组件不误判全站故障 ⇒ 实际五态独立、disabled/not_configured 不参与全站故障、超时=abnormal | — |
| OPS-02.C02 | **通过** | 既有 `integration::test_blocked_probe_only_degrades_itself`（断言正文无 `hunter2`/`qa_user`/`postgresql://`）；`unit::test_blocked_probe_only_degrades_itself`、`test_probe_timeout_is_abnormal_not_unknown`；故障演练 `milvus_unreachable_closed_port` / `milvus_timeout` | 仅 milvus 降级 abnormal、postgresql 仍 normal；响应无连接串 ⇒ 实际符合 | — |
| OPS-02.C03 | **通过** | 既有 `integration::test_backlog_and_expired_lease_are_located_without_reclaiming`（种入 QUEUED 3h / LEASED 过期 / RUNNING 活跃；作业行前后逐字相等）；故障演练 `queue_backlog_and_expired_lease` | 定位积压与过期项、监控不重领 ⇒ 实际 `document_queue=abnormal`、`background_task=abnormal`、行集合相等 | — |
| OPS-02.C04 | **通过** | 既有 `integration::test_backup_without_record_is_unknown_not_normal`、`test_backup_record_without_restore_drill_is_flagged`、`test_expired_backup_is_abnormal_with_remediation`、`test_migration_probe_reports_version`（动态 head）；**新增** `integration::test_migration_version_drift_is_abnormal_with_remediation`；故障演练 `expired_backup` / `recovery` | 过期备份提示处置、有备份≠恢复成功、版本偏差 abnormal+remediation ⇒ 实际符合（drift detail 含「不一致」与代码 head，`remediation` 非空） | — |
| OPS-02.C05 | **通过（内部审计）** / 外发回执**待验** | 既有 `integration::test_three_abnormal_then_two_normal_is_one_episode`、`test_notification_gate_reports_zero_external_delivery`；**新增** `integration::test_concurrent_duplicate_reports_open_one_episode_and_one_recovery`；`unit::test_three_abnormal_then_two_normal_is_one_episode_and_one_recovery`、`no_external_channel_is_approved`、`external_channel_names_are_empty` | 3 异常 + 2 正常 ⇒ 1 周期 / alertCount=1 / recoveryCount=1 / externalDeliveryCount=0 ⇒ 实际符合（含并发重复上报仍 1/1/1/0） | 真实外发渠道：运维+安全签署与凭据后实现通道并补回执；复跑 C05 |
| OPS-02.C06 | **通过（后端+组件级）** / 真实浏览器**待验** | 既有 `unit::test_snapshot_marks_stale_sample_as_unknown`、`integration::test_snapshot_without_samples_is_unknown_not_normal`、`test_all_probes_unknown_gives_unknown_site_status`；**新增** `integration::test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`；前端 `v15_ops_02.test.tsx`（含「采样过期显式标注」「刷新失败…不静默沿用旧值」）、`serviceHealthBoardRefresh.test.tsx`（13 passed，退出码 0）；实际响应样例 `snapshot_stale_vs_not_configured` | 失联/过期显示 unknown/陈旧，不能继续显示实时正常 ⇒ 实际 stale⇒unknown+isStale+detail 明示过期；前端未知不着绿、失败提示过期 | 真实浏览器环境复跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts`（当前无浏览器环境） |
| OPS-02.C07 | **通过** | 既有 `integration::test_report_requires_admin`（viewer 403）、`test_probes_and_alerts_require_admin`（含 snapshot 403 强化）、`test_admin_can_read_report`；`app/tests/integration/test_route_auth_guard.py`；实际样例 `rejection_viewer_report` / `rejection_viewer_snapshot` | 拒绝/待验、不扩权、未知不当成功 ⇒ 实际 viewer 均 403；unknown 不折叠 normal | — |
| OPS-02.C08 | **隔离补测通过** / 独立窗口回退演练**待验** | **新增** `integration::test_stopping_live_polling_preserves_legacy_endpoint_queue_and_audit`（快照只读不增审计；旧 `/api/v1/system/status` 200；作业行逐字不变；viewer 403；恢复关闭周期/再异常开新周期）；`rollback.md`；`git diff --check` 退出码 0 | 停新轮询与通知后保留旧端点/队列/审计，恢复后正反例可重跑，无新增业务副作用 ⇒ 实际符合（隔离） | 发布负责人独立演练窗口执行 `rollback.md` 并记录前后版本/权限/业务/审计 |
| OPS-02.C09 | **通过** | 既有 `integration::test_unknown_does_not_close_open_episode`；`unit::test_unknown_does_not_close_episode`、`test_not_configured_does_not_close_episode`、`test_disabled_does_not_close_episode`、`test_new_abnormal_after_recovery_opens_new_episode`；**新增** `integration::test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct`、`test_recovery_closes_only_its_own_episode_and_does_not_repeat`、`test_concurrent_duplicate_reports_open_one_episode_and_one_recovery` | 采样过期显示未知/过期；恢复只关闭对应事件；缺数据不当健康 ⇒ 实际符合（恢复只关对应探针周期，其他探针仍 open） | — |

## 8. 运行号与跨系统映射（T07）

| 系统/包 | 运行号 | 版本/SHA | 契约版本 | 映射/说明 | 回执 |
|---|---|---|---|---|---|
| D4 OPS-02（本包） | `V152-D4-20261227-01` | `31f910ee` + `b383aea2` + `198788be` | `ops-health-state/v1` | 本文件 + `deliverables/*` | — |
| B4 | 待接收方回填 | 待回填 | 同上 | 同一 `probe_key` 与五态域；样本见 `probe-state.csv` / `probe-state-samples.json` | ⬜ 未回 |
| B5 | 待接收方回填 | 待回填（性能实测/冻结） | 同上 + `thresholds.md` | 阈值签署单 + 新增节点清单 | ⬜ 未回 |
| D1 | 待接收方回填 | 待回填（G1 证据） | 同上 | `alert-receipts.md` / `rollback.md` / `verification.md` | ⬜ 未回 |

## 9. 未执行 / 待验（单列，不静默通过）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| 真实外发渠道与告警回执 | `EXTERNAL_CHANNEL_NAMES=()`，无凭据/授权 ⇒ 外发恒 0 | 运维 + 安全 | 签署 + 凭据到位后实现通道并登记名字；复跑 C05 + 回填真实回执 |
| 阈值签署 | 全部 `建议值（待确认）` | B5 + 平台运维 + 发布负责人 | 按 `thresholds.md` 签署单回填 `catalog.py` 与守卫测试 |
| 真实浏览器 E2E | 本环境无浏览器 | 前端负责人 | 有浏览器环境跑 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` 留脱敏证据 |
| 生产/独立窗口回退演练（C08） | 无独立演练窗口（不自与本包共用环境演） | 发布负责人 | 按 `rollback.md` 在独立窗口执行并记录前后版本/权限/业务/审计 |
| 生产故障演练 | 无生产演练窗口授权 | 发布负责人 | 授权窗口内按 `ops-runbook.md` 执行 |
| 下游接收回执（B4/B5/D1） | 已交付三份文件与样例，回执未回 | B4 / B5 / D1 | 接收方反馈成功/拒绝回执后回填 `alert-receipts.md` §5 与本节 |
| 全量后端套件 | 配额约束，本包只跑定向与相邻回归 | — | 由 CI 统一执行 |

## 10. 失败与重试记录

1. **TDD RED（预期）**：新增 `test_all_probes_honor_disabled_env` 在修改前失败（`1 failed, 28 passed`）⇒ 证明 `OPS_HEALTH_DISABLED_PROBES` 停用缺口真实存在；修复 `probes.py` 后转绿。
2. **TDD RED（预期）**：新增 `test_snapshot_marks_stale_unknown_and_keeps_not_configured_distinct` 首次运行失败（`detail='pg ok'` 未明示过期）⇒ 修复 `service.py` 过期分支 detail 后转绿。
3. 修复后合并复跑：**55 passed**，退出码 0（`/tmp/v152d4_green2.log`）。
4. 归档前整理：压缩新增集成用例排版使文件 772 行（≤800 行上限）并修正 import 顺序（ruff `All checks passed!`，退出码 0）⇒ 最终树复跑 **55 passed**，退出码 0（`/tmp/v152d4_final.log`）。
