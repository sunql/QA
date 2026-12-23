# OPS-02 验证记录（verification）

- **worktree**：`.worktrees/v152-f`（分支 `feat/v15-ops02`）
- **基线**：`8d4cd0bd` → 快进到 `f9adb80d`（`origin/main`）
- **迁移头**：`0229`（唯一 head；`down_revision = "0228"`）
- **环境**：专用测试库 `qa_metadata_test_v152f`（`localhost:5434`）、Neo4j `7688`、
  Milvus 逻辑库 `qa_v152f`（`127.0.0.1:19531`）；**未触碰生产**
- **venv**：`backend/.venv`（主仓共享），**未**在本 worktree 重建
- **测试命令模板**

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152f"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152f"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly <files>
```

---

## 1. 本包新增用例（必跑）

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_v15_ops_02_health.py` | **0** | **26 passed** |
| `pytest -q -p no:randomly app/tests/integration/test_v15_ops_02_health_api.py` | **0** | **19 passed** |
| `pytest -q -p no:randomly app/tests/unit/test_v15_ops_02_health.py app/tests/integration/test_v15_ops_02_health_api.py` | **0** | **45 passed** |

### 1.1 前端

| 命令 | 退出码 | 结果 |
|---|---|---|
| `npx vitest run src/pages/__tests__/v15_ops_02.test.tsx` | **0** | **8 passed**（1 file） |
| `npx tsc -b` | **0** | 无类型错误 |
| `npm run build` | **0** | `✓ built in 4.11s`（4,122.89 kB 主 chunk，**沿用既有体积**，本包未新增动态导入） |
| `npm ci` | **0** | 依赖安装成功（worktree 内 `node_modules`） |

### 1.2 演练脚本

| 命令 | 退出码 | 结果 |
|---|---|---|
| `DATABASE_URL=... python scripts/v15_ops_02_fault_drill.py --out /tmp/ops02_drill.json` | **0** | **7 场景全部符合期望**（`allPassed=true`） |

---

## 2. 验收矩阵逐条回填

| 编号 | 结果 | 测试节点 / 证据 |
|---|---|---|
| **C01** 五态可区分、可选组件停用不误判全站故障 | ✅ 通过 | `unit::test_health_statuses_are_exactly_five`、`test_site_rollup_ignores_disabled_optional_component`、`test_not_configured_is_distinguishable_from_disabled`；`integration::test_disabled_optional_component_does_not_fail_site`、`test_abnormal_optional_component_is_listed_but_not_site_failure`、`test_not_configured_is_distinguishable_from_disabled` |
| **C02** 隔离环境阻断单项探针 ⇒ 仅目标降级、其他仍更新、响应无连接串 | ✅ 通过 | `integration::test_blocked_probe_only_degrades_itself`（`milvus=abnormal` 且 `postgresql=normal`；响应正文不含 `hunter2` / `qa_user` / `postgresql://`）；`unit::test_blocked_probe_only_degrades_itself`、`test_probe_timeout_is_abnormal_not_unknown` |
| **C03** 积压 + 过期心跳 + 活跃执行同时存在 ⇒ 定位积压与过期项，**不重领任务** | ✅ 通过 | `integration::test_backlog_and_expired_lease_are_located_without_reclaiming`：种入 QUEUED(3h) / LEASED(租约过期) / RUNNING(心跳正常) 三个 catalog；`document_queue=abnormal`「队列积压 10800 秒」、`background_task=abnormal`「过期租约 1 个（活跃执行 2 个）」；**作业行 `(id,state,attempt,lease_until)` 前后逐字相等** ⇒ 监控零写入 |
| **C04** 过期备份及版本偏差 ⇒ 提示处置；**有备份 ≠ 恢复成功** | ✅ 通过 | `integration::test_backup_without_record_is_unknown_not_normal`（无记录 ⇒ `unknown`）、`test_backup_record_without_restore_drill_is_flagged`（有备份无恢复演练 ⇒ 明说「无恢复演练记录」）、`test_expired_backup_is_abnormal_with_remediation`（过期 ⇒ `abnormal` + 处置建议非空）、`test_migration_probe_reports_version`（`0229` 与代码 head 一致） |
| **C05** 连续三次异常后恢复两次 ⇒ 一个故障周期 + 一次恢复 + 未批准外发为零 | ✅ 通过 | `integration::test_three_abnormal_then_two_normal_is_one_episode`：3×异常 ⇒ 周期数 1 / `alertCount=1` / `recoveryCount=0` / `externalDeliveryCount=0`；2×正常 ⇒ `isOpen=false` / `recoveryCount=1` / `closedAt` 与 `recoveryNotifiedAt` 非空；`unit::test_three_abnormal_then_two_normal_is_one_episode_and_one_recovery` |
| **C06** 页面刷新与历史探针过期 ⇒ 失联显示未知或陈旧，**不继续显示实时正常** | ✅ 通过（**真浏览器未执行**） | 后端：`unit::test_snapshot_marks_stale_sample_as_unknown`、`integration::test_snapshot_without_samples_is_unknown_not_normal`、`test_all_probes_unknown_gives_unknown_site_status`；前端（组件级）：`v15_ops_02.test.tsx::展示五态且未知不着绿色`、`采样过期显式标注`、`刷新失败时提示状态可能过期，不静默沿用旧值` |
| **C07** 权限不足或依赖不可用时重复首个相关场景 ⇒ 拒绝或报告待验，不扩权，不把未知当成功 | ✅ 通过 | `integration::test_report_requires_admin`（viewer ⇒ **403**）、`test_probes_and_alerts_require_admin`（两个端点都 403）、`test_admin_can_read_report`；路由鉴权守卫 `app/tests/integration/test_route_auth_guard.py` 全绿 |
| **C08** 停新轮询与通知，保留原健康端点、任务队列及历史审计 | ⏸ **待验**（外部阻塞） | 回退方案见 `rollback.md`（**不删表、不改旧端点** ⇒ 历史审计与任务队列天然保留）；**回退演练未实际执行**（需独立演练窗口，与本包共用环境无法自证）—— 责任人：发布负责人；复跑条件：按 `rollback.md` 执行并记录前后版本/权限/业务结果/审计 |
| **C09** 停止隔离采样后再恢复并重复上报 ⇒ 采样过期显示未知或过期，恢复**只关闭对应事件**，不把缺数据当健康 | ✅ 通过 | `integration::test_unknown_does_not_close_open_episode`（unknown **不关闭**周期、`recoveryCount=0`）；`unit::test_unknown_does_not_close_episode`、`test_not_configured_does_not_close_episode`、`test_disabled_does_not_close_episode`；`unit::test_new_abnormal_after_recovery_opens_new_episode`（恢复后再异常 ⇒ **新周期 #2**，不误关别的探针） |

## 3. 状态区分与「未知不误判」证据（★ 重点）

### 3.1 五态可区分（机器证据）

`unit::test_health_statuses_are_exactly_five` ⇒ 词汇表恰为
`normal / abnormal / unknown / not_configured / disabled`。

`integration::test_not_configured_is_distinguishable_from_disabled` ⇒
同一份报告里 `neo4j=not_configured`、`llm=disabled` **并存且不相等**。

### 3.2 「未知不显示正常」的三条硬证据

1. **全站汇总**：`unit::test_site_rollup_unknown_never_becomes_normal`
   ⇒ required 探针出现 unknown ⇒ 全站 **unknown**（不是 normal）；
   `integration::test_all_probes_unknown_gives_unknown_site_status`
   ⇒ 端到端复验 `siteStatus == "unknown"`。
2. **历史快照**：无任何采样时 `integration::test_snapshot_without_samples_is_unknown_not_normal`
   ⇒ 13 个探针**全部** `unknown`、`lastSuccessAt` 全为 `null`、
   `siteStatus == "unknown"`（**缺数据绝不显示正常**）。
3. **前端着色**：`v15_ops_02.test.tsx::展示五态且未知不着绿色`
   ⇒ 未知 Tag 的 class **不含** `ant-tag-green`（灰色），正常才是绿色。

### 3.3 可选组件不误判全站故障

`integration::test_disabled_optional_component_does_not_fail_site`
⇒ 7 个 required 探针正常 + 6 个 optional 探针 `disabled`
⇒ `siteStatus == "normal"`、`degradedOptional == []`。

`integration::test_abnormal_optional_component_is_listed_but_not_site_failure`
⇒ optional 探针异常 ⇒ `siteStatus` 仍为 `normal`，但 `degradedOptional`
**列出该组件**（异常要看得见，只是不判全站故障）。

### 3.4 告警正文无密码 / 连接串 / 敏感正文

`unit::test_alert_payload_has_no_secret_or_connection_string`
⇒ payload 里 `hunter2`、`sk-abcdef123456` **均不存在**，
且 `containsSecretLike(payload) == false`。

`integration::test_blocked_probe_only_degrades_itself`
⇒ 响应正文不含 `hunter2` / `qa_user` / `postgresql://`
（端点只保留 `host:port`）。

`unit::test_sanitize_endpoint_strips_userinfo_and_query`、
`test_sanitize_text_masks_key_value_pairs`、
`test_sanitize_text_masks_connection_string`、
`test_summarize_truncates_long_text` ⇒ 脱敏四类形态 + 截断。

## 4. 故障演练结果（隔离环境，7 场景）

证据文件：`deliverables/fault-drill.json`（`allPassed=true`，脚本退出码 **0**）。
脚本：`backend/scripts/v15_ops_02_fault_drill.py`。

| 场景 | 实际观测 | 判定 |
|---|---|---|
| `minio_not_configured` | `not_configured`「未配置对象存储（MINIO_ENDPOINT / 账号）」 | ✅ |
| `milvus_unreachable_closed_port` | `abnormal`「探测超时」5001ms（连回环上无人监听的端口；SDK 内部重试后由**探针超时**收敛） | ✅ |
| `milvus_timeout` | `abnormal`「探测超时」5001ms（连上但不回话的本地监听器 ⇒ **真实超时**） | ✅ |
| `optional_component_disabled` | `disabled`「Neo4j 已主动停用（可选组件）」 | ✅ |
| `queue_backlog_and_expired_lease` | `document_queue=abnormal`「队列积压 14400 秒（排队 1 个）」；`background_task=abnormal`「过期租约 1 个（活跃执行 2 个）」 | ✅ |
| `expired_backup` | `abnormal`「备份已过期（距上次成功 259200 秒）」 | ✅ |
| `recovery` | `backup=normal`「距上次成功备份 0 秒」；`background_task=normal`「无过期租约（活跃执行 0 个）」 | ✅ |

⚠️ 演练**只在本机回环**制造故障（拒绝连接的端口 + 不回话的 socket 监听器），
**未停任何共享容器**（Milvus/MinIO 实例未受影响）。
⚠️ 演练种入的行在脚本结束时已清理（`document_catalog` / `document_processing_job` /
`system_config` 的演练键）。

## 5. 阈值来源（★ 未签署）

`deliverables/threshold-sources.md` 逐项列出阈值、来源与签署责任人。
**全部标 `建议值（待确认）`**；守卫
`unit::test_threshold_source_is_not_presented_as_confirmed` 断言
`thresholdSource` 必须含「待确认」且**不得**含「已确认」。

签署责任人：**发布负责人 + 平台运维**；复跑条件：签署后回填
`catalog.ProbeDefinition.thresholdSource` 并同步放宽该守卫。

## 6. 回归与守卫

| 命令 | 退出码 | 结果 |
|---|---|---|
| `pytest app/tests/integration/test_route_auth_guard.py app/tests/unit/test_feature_flags_two_state.py` | **0** | **30 passed** |
| `pytest app/tests/unit/test_service_status_service.py`（**不设** `MILVUS_URI`） | **0** | **18 passed** |
| `pytest app/tests/unit/test_ops_dashboard_service_smoke.py app/tests/unit/test_ops_dashboard_metrics.py app/tests/integration/test_service_status_api.py app/tests/integration/test_ops_dashboard_api.py` | **0** | **9 passed** |
| `python -m alembic heads` | **0** | `0229 (head)`（唯一） |
| `python -m app.infrastructure.schema_drift` | **0** | **无 blocking 漂移**（仅既有历史残留警告 `procurement_object_reconciliation_journal`，非本包） |

⚠️ **一处假红已排除（环境因素，非回归）**：
`test_service_status_service.py::test_milvus_up` 在**设置**
`MILVUS_URI=http://127.0.0.1:19531` 时失败（该既有用例断言**默认**端点
`http://localhost:19530`）；**不设**该环境变量后 18 例全绿 ⇒ 与本包改动无关。

## 7. 未执行项（★ 单列，不静默通过）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| 真浏览器 E2E（`e2e/v15_ops_02.spec.ts`） | 本环境无浏览器 | 前端负责人 | 有浏览器环境时 `npm run test:e2e -- e2e/v15_ops_02.spec.ts` |
| **回退演练**（C08） | 与本包共用环境，无法自证 | 发布负责人 | 独立演练窗口，按 `rollback.md` 执行 |
| **阈值签署** | 未签署 | 发布负责人 + 平台运维 | 逐项签署并回填来源 |
| **外发渠道** | 无凭据、无授权 | 运维 + 安全 | 凭据 + 签署到位后实现通道 |
| **生产故障演练** | 无演练窗口授权 | 发布负责人 | 授权窗口 |
| CI 基线重算 | 新增 1 个 integration 文件 | INT-08 负责人 | 按 P0-06 流程重算 `baseline.csv`（本包**未改**） |
| 全量后端套件 | 配额约束，本包只跑定向用例 | — | 由 CI 统一执行 |

## 迁移链顺延接线（2026-12-23）

开发期 `0229` 的 `down_revision` 写作 `0227`（为避开当时**未合入**的 0228 / RULE-01）；
RULE-01（PR #297）合并后 **0228 已在 main** ⇒ 若不改，0228 与 0229 同从 0227 分叉 ⇒ **双 head**。
⇒ 已改为 `down_revision = "0228"` ⇒ 链 `0229 → 0228 → 0227 → 0226 → …`；`alembic heads` = **0229 (head) 单 head** ✓
⇒ 归档（summary/verification/baseline/design/rollback）中的链描述同步更新。
复跑：`test_v15_ops_02_health.py` + `test_v15_ops_02_health_api.py` ⇒ **45 passed**。

## CI 修复（PR #299 unit shard 3 红）

- **真实缺陷**：`service_health_probe_sample` 与 `service_health_alert_episode` 两张新表在
  **迁移 0229 里有 CHECK 约束**，但 **ORM 未声明** ⇒ 守卫
  `test_orm_check_constraints` 报「ORM 缺少 CHECK 约束声明（DB 有、ORM 没有 ⇒
  alembic autogenerate 会提议 DROP）」⇒ 已在 `backend/app/models/service_health.py`
  补 `CheckConstraint`（表达式与迁移**逐字一致**）⇒ 复跑 **4 passed**。

### ⚠️ 附带发现：alembic 会「跳过」中途插入的迁移（本包开发期踩到）

本包开发期间，worktree 基于的 main **尚无 0228（RULE-01）**，链是 `0227 → 0229`
⇒ 该库被 upgrade 到 `0229`（`business_rule_set` 表从未建立）。
之后 rebase 引入 0228 ⇒ alembic 看到当前版本已是 `0229` ⇒ **视 0228 为已应用**
⇒ 0228 的表**永远缺失**（守卫报「ORM 建模了但 DB 里没有这张表」）。

⇒ **处置**：drop + recreate 库后 `alembic upgrade head` ⇒ 日志确认
`0227 -> 0228`、`0228 -> 0229` **逐个执行** ⇒ 表齐全 ⇒ 守卫全绿。
⇒ **部署纪律（重要）**：**中间插入的迁移必须让所有已升级的环境重跑完整链**
（drop/recreate 或 `alembic stamp` + 手工建表），**不能**只在新环境上跑；
否则该环境的迁移链会出现「版本号已越过、实际未执行」的**静默缺口**。
⇒ 本包已把 0229 的 `down_revision` 接到 **0228**（而非 0227）⇒ 新环境链完整；
⚠️ 但**任何曾单独应用过 0229 的环境**（仅本包开发期的本地库）需重建。
