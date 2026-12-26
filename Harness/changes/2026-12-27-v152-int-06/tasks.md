# B3 · INT-06 三库真实等价与资源释放 · Tasks（T01 → Δ → T02～T08 / C01–C09）

- **代码提交**：`adb7fff4`（基线 `a625768c`；分支 `feat/v152-b3`）
- **迁移**：无（head `0233` 单头）；**开关**：零新增 / 零修改；**生产代码**：零改动
- 证据详见 `verification.md`、`deliverables/dialect-execution-record.csv`、`deliverables/resource-release.md`

## 1. 分步实施清单

| 任务 | 状态 | 内容与证据 |
|---|---|---|
| INT-06.T01 建立差异表 | 完成 | `baseline.md` §2 逐行（C01–C09）标记已满足/缺能力/缺证据/阻塞 + 来源/责任人；实际 HEAD `a625768c`、开关、隔离环境、迁移头 `0233`、依赖与角色；详细差异表 `deliverables/diff-table.md`（含 Δ 发现 Δ-01～Δ-08） |
| INT-06.Δ 真实三库对照 | 部分完成 / 两库待验 | 先核 `scripts/int06_crossdb_drill.py --help` 与配置 ⇒ 发现并修 Δ-01～Δ-04（`--dry-run` 未注册 / env 未读取 / MySQL·Oracle DSN 误传 / MySQL 不提交）；**PG 腿真实执行 15/15 摘要一致**（`deliverables/pg-drill-run.txt`、`pg-drill-run.csv`）；实际请求与失败响应：`oracle-connect-failure.txt`（DPY-6005, exit 1）、`mysql-demo-probe.txt`（8.0.46，仅 wms_demo 只读，无 int06 权限）；**未模拟成功** |
| INT-06.T02 定位断点并先交样例 | 完成（交接件已交，回执待收） | 登记实例/驱动/版本/角色/数据摘要/业务时区（`baseline.md` §1）；交接字段（协议 `v152-int06-three-db-v1`、拒绝样例、当前可用范围）见 `design.md` §4 与 `deliverables/handover-int06.md`；未在生产运行装载脚本 |
| INT-06.T03 增量接入 | PG 完成 / 两库待验 | 复用 15 场景 + PG 参照 + 生产 builder；逐行比业务键/精度/同值分页/午夜/空值/空分母（`test_c01_c03_truth_d1_d7_matches_task_anchors` 等）；已确认差异（D-01 Oracle 分页顺序）在 V1.5.1 已修并保持；本轮补月末/午夜与漏行阻断断言；上游缺陷无新增 |
| INT-06.T04 异常与恢复 | PG 完成 / 两库待验 | 真实 PG：超时（0.3s）→ 下一请求可复用 → 无残留后台查询 → 池归还；中途取消慢查询（先证 PG 侧 active=1）→ 复用 → 无残留；行数上限 `maxRows` + KPI `truncated=True` 截断提示；缺身份/缺资产归属 fail-closed 拒绝；分别保存执行前/拒绝时/恢复后原始记录（`deliverables/resource-release.md` + `resource-release-raw.txt`）；缺实例条目单列未执行 |
| INT-06.T05 完整走查 | 无界面任务：命令/原始摘要/退出码已存；Oracle/MySQL 实例侧待验 | PG：15 场景全量 + 取消/超时/恢复 + 行数上限（`verification.md` §1–§2）；`--dry-run` 三方言执行计划已存 `deliverables/dry-run-{oracle,mysql,postgresql}.txt` 可复核；Oracle 11g 不适用情况单列（`resource-release.md` §7）；无 UI 变更 |
| INT-06.T06 执行场景回归 | 完成（隔离 PG + 编译级；缺库不签三库等价） | C01–C09 见 §2；45 行记录表逐项注明**执行环境**、**绑定类型**、**预期**、**实际**（`dialect-execution-record.csv`）；缺实例/身份/批准记录单列（§3 阻塞）；未降级标准 |
| INT-06.T07 跨包联验 | 独立验证完成 / 回执待收 | 交付 `dialect-execution-record.csv`、`resource-release.md`、`handover-int06.md` 给 B1、A5、发布负责人；同一业务样本与版本（固定业务日 2026-12-14 / Asia/Shanghai / 件 / D1–D7 / 基线 `a625768c`）；运行号映射见 §2 文末；接收方回执**待回填** |
| INT-06.T08 回退与移交 | 完成（本包侧） | 归一后行集/合计等价（PG 实测）；缺库保留待验；`rollback.md`：关闭不兼容方言入口/保留其他只读服务/不换库扩权；按业务键归一等价、逐场景摘要与执行计划（`dialect-execution-record.csv` + `pg-drill-run.csv`）；零生产副作用 |

## 2. 验收矩阵（C01–C09 逐行）

| 编号 | 处置 | 输入与操作 | 必须断言 | 本包动作与结论 | 证据节点 / 文件 |
|---|---|---|---|---|---|
| INT-06.C01 | 验 | 三库相同行集，故意漏装一行 | 摘要差异提前阻止对照 | **通过（PG 隔离真实）/ 待验（Oracle、MySQL）**：删一条收货后 `verifyLoadedSnapshot` 抛「行数不一致」，15 场景摘要出现差异，`_compare` 返回非零（不等） | `integration::test_c01_missing_row_blocks_comparison_before_equality`、`unit::test_drill_compare_flags_missing_row_digest_as_mismatch`、`test_pg_digests_match_checked_in_reference` |
| INT-06.C02 | 验 | 测试月末、午夜、空日期与零分母 | 三库按同一业务时区和批准精度输出 | **通过（PG）/ 待验（两库）**：月末 E1 `2026-11-30` 在窗内计入；D2 本地午夜 `00:00+08` ⇒ UTC 前一日 `16:00Z`；D4 空日期 `MISSING_DATE_LINES=1`；空分母 0 行 + 计数 0（不降级 0%）；精度 10.554/0.054 ⇒ 10.50 | `integration::test_c02_precision_and_date_boundary`、`::test_c02_midnight_and_month_end_samples`、`::test_c02_timezone_normalizes_to_same_instant`、`::test_c09_empty_denominator_is_empty_not_zero`、`unit::test_snapshot_covers_month_end_and_midnight_samples` |
| INT-06.C03 | 验 | 分页边界有同值行及同号不同组织 | 无重复漏行，D1～D7 对账一致 | **通过（PG）/ 待验（两库）**：D1–D7 真值 2 行 60 件 / 甲 1 行 30 件 / A+B 3 行 140 件；D6 净收 50（冲销 -10）；D7 关闭排除；D5（B/PO01:10）A 不可见；并列值 `Z:PO12/13/14` 跨页无重漏（4 页 8 键） | `integration::test_c01_c03_truth_d1_d7_matches_task_anchors`、`::test_c03_reversal_and_missing_date_and_closed_excluded`、`::test_c03_pagination_tie_rows_have_no_duplicate_or_missing` |
| INT-06.C04 | 验 | 授权 A 查 B 或缺少资产归属 | 各库均拒绝，不能回退全表 | **部分通过（PG 真实拒绝 + 影子异 owner 不串库；MySQL 演示源只读拒绝见 P0-01；Oracle 仅编译）**：缺 `RequestScope` ⇒ `TableAclUnavailable` fail-closed；影子 owner 已装载 1 行但 A 真值仍 120.00；P0-01 同表异 owner/异 database/未授权列场景拒绝 | `integration::test_c04_same_name_other_owner_does_not_leak`、`::test_c04_c07_missing_scope_is_rejected_fail_closed`、`test_p0_01_acceptance.py::test_c01_same_name_other_owner_denied`（引用/重跑记录见 verification） |
| INT-06.C05 | 验 | 中止慢查询后发正常请求 | 连接可复用，无失控后台查询，截断有提示 | **部分通过（PG 真实）/ 待验（两库）**：超时 0.3s 拒绝 → 下一正常请求成功 → 残留 active slow=0 → pooled checkedout=0；中途取消（PG 侧 active=1 后 cancel）→ 下一请求成功 → 残留 0 → checkedout=0；`maxRows=3` 取 3 行；KPI `rowLimit=2` ⇒ `truncated=True` | `integration::test_c05_timeout_allows_next_query_and_no_runaway`、`::test_c05_cancel_slow_query_and_reuse_connection`、`::test_c05_row_limit_and_truncation_hint`、`unit::test_kpi_execution_service::test_row_limit_marks_truncated`、`deliverables/resource-release.md` |
| INT-06.C06 | 验 | 以确认语义集逐题对照独立真值 | 列出分母、错误题、识别率与 95% 目标差距，缺库不能算通过 | **待验（阻塞）**：未提供「确认语义集」且缺 Oracle/MySQL 实例 ⇒ 分母 `unknown`、识别率 `unknown`、错误题清单 `unknown`；**不得**以编译级/PG 单库算通过 | `verified? no`；阻塞登记 `summary.md` §4 / `resource-release.md` §7 |
| INT-06.C07 | 验 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | **通过（本包侧 + PG 真实；两库实例拒绝待验）**：INT-01 权限拒绝 403 / 依赖不可用 `UNAVAILABLE`（不给零值，引用 B1 已合并重跑）；缺 scope fail-closed；未知方言/缺 DSN 退出码 2；Oracle 不可达退出码 1 且不产出成功 CSV | `test_v15_int_01_unified_semantic_query.py::test_c07_permission_and_unavailable_dependency`、`unit::test_drill_rejects_unknown_env_dialect`、`::test_drill_requires_dsn_for_run_mode`、`oracle-connect-failure.txt` |
| INT-06.C08 | 验 | 禁用不兼容的方言入口，保留其他数据库只读服务 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | **通过（本包侧；范围限制）**：本包零新增开关/零生产代码改动 ⇒ 回退面 = 既有逐入口开关（INT-01）；INT-01 逐入口回退节点引用 B1 已合并重跑；`rollback.md` 给出禁用/恢复/校验/副作用步骤；执行期 SQL_QUERY 证据落元数据测试库、业务源仅 SELECT | `test_v15_int_01_unified_semantic_query.py::test_c08_per_entry_rollback_restores_old_path`、`verification.md` §2、`rollback.md` |
| INT-06.C09 | 验 | 三库回放同一跨日样本和空分母样本 | 排序归一后行键与业务值等价，缺实例只记待验 | **部分通过（PG）**：显式窗 `summary_Z_window` 7 行 174.15（左闭右开 E3 纳入/E4 排除）、默认窗 8 行 181.15；`summary_EMPTY=[]`、`count_EMPTY=0`；跨日 E_TZ 归一 UTC；**缺实例只记待验**（记录表两库 30 行 `待验`） | `integration::test_c02_precision_and_date_boundary`、`::test_c09_empty_denominator_is_empty_not_zero`、`::test_c02_timezone_normalizes_to_same_instant`、`dialect-execution-record.csv` |

## 3. 新增/修改测试节点汇总（交 B5）

**未新增 integration / unit 测试文件**（不触发新文件重算）；修改既有文件：

| 文件 | 变化 | 新增节点 |
|---|---|---|
| `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` | 14 → **25** 节点（+11） | `test_snapshot_covers_month_end_and_midnight_samples`、`test_drill_accepts_documented_dry_run_flag`、`test_drill_reads_env_config_when_flags_absent`、`test_drill_rejects_unknown_env_dialect`、`test_drill_requires_dsn_for_run_mode`、`test_drill_parse_dsn_builds_driver_specific_params`、`test_drill_parse_dsn_rejects_mismatch_or_missing_parts`（4 参数）、`test_drill_compare_flags_missing_row_digest_as_mismatch` |
| `backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | 9 → **15** 节点（+6） | `test_c01_missing_row_blocks_comparison_before_equality`、`test_c02_midnight_and_month_end_samples`、`test_c04_c07_missing_scope_is_rejected_fail_closed`、`test_c05_timeout_allows_next_query_and_no_runaway`、`test_c05_cancel_slow_query_and_reuse_connection`、`test_c05_row_limit_and_truncation_hint` |
| `backend/app/tests/int06/loader.py` | 辅助函数（非测试） | `snapshotRowCounts`、`verifyLoadedSnapshot`；`loadSnapshot(verify=True)` 默认核对 |
| `backend/scripts/int06_crossdb_drill.py` | 工具脚本（非测试） | `--dry-run`、`INT06_DIALECT`/`INT06_DSN` env 回落、`_parseDsn`、DSN 错误退出码 2 |

> 既有 integration 文件节点数 9 → 15 会使后端 job 汇总计数变化，交 B5 在冻结候选时按实际重算；
> 本包不自行调分片或改覆盖率、未改 `baseline.csv`。

## 4. 运行号与跨系统映射（T07）

| 系统 / 包 | 运行号 | 映射 |
|---|---|---|
| B3 INT-06 · PG 腿 | `int06-v152-pg-20261227-01` | 15 场景摘要 = `pg-reference-digests.json`；`dialect-execution-record.csv` 的 15 个 `postgresql` 行 |
| B3 INT-06 · Oracle 腿 | `int06-v152-oracle-pending-20261227` | 15 行 `待验`；复跑条件 = DBA 提供获准隔离实例 + 只读账号 + `INT06`/`INT06_OTHER` owner |
| B3 INT-06 · MySQL 腿 | `int06-v152-mysql-pending-20261227` | 15 行 `待验`；复跑条件 = DBA 提供获准隔离实例 + 只读/装载账号 + `int06`/`int06_other` 库 |
| B1 INT-01 | `v152-int01-query-time-v1` 契约 | 同一业务样本/版本：固定业务日 `2026-12-14`、`Asia/Shanghai`、单位 `件`、D1–D7 与 PO06 异常行；`boundary-diff.csv` 五组边界 |
| A5 INT-03 / 发布负责人 | 待收接 | 交付 `dialect-execution-record.csv` + `resource-release.md` + `handover-int06.md`；G3 仅部分证据（Oracle/MySQL 待验） |
