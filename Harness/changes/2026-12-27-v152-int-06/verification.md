# B3 · INT-06 三库真实等价与资源释放 · Verification（V1.5.2 第 2 批）

- **日期**：2026-12-27
- **基线 / 代码提交**：`a625768c` / `adb7fff4`（分支 `feat/v152-b3`）
- **迁移 head**：`0233`（单头，无改动）；**开关**：零新增/零修改；**生产代码**：零改动
- **隔离库**：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3`（未触碰 5433 `qa_metadata`）
- **测试环境**：`APP_ENV=test`、`TEST_NEO4J_URI=bolt://localhost:7688`、`TEST_DATABASE_URL` 显式导出；同机 pytest 经 `/tmp/qa_pytest_lock.py` 串行

## 1. 测试命令与结果（全部本轮实跑）

```bash
cd backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3' \
/tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <套件>
```

| # | 套件 | 结果 | 退出码 |
|---|---|---|---|
| 1 | `app/tests/unit/test_v15_int_06_dialect_equivalence.py` | **25 passed**（原 14 + 新增 11） | 0 |
| 2 | `app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | **15 passed**（原 9 + 新增 6） | 0 |
| 3 | 套件 1 + 2 合跑 | **40 passed** | 0 |
| 4 | 邻接单测：`test_kpi_execution_service.py` + `test_business_db_pool_row_limit.py` + `test_business_db_pool_readonly.py` + `test_datasource_pool.py` | **149 passed** | 0 |
| 5 | 回归：`app/tests/integration/test_v15_int_01_unified_semantic_query.py`（INT-01 权限/依赖/逐入口回退/真值） | **未在本轮重复跑**：同机 pytest 锁被其他线长时间占用；引用 B1 已合并重跑 **34 passed**（105.72s，含该文件），B3 未改其依赖的生产路径 | 0（B1 记录，`2026-12-27-v152-int-01/verification.md` §1 表） |
| 6 | `ruff check`（5 个改动文件） | All checks passed | 0 |
| 7 | `git diff --check` | 无输出 | 0 |

**未跑 / 跳过项（单列）**

- Oracle / MySQL 实例测试：**无获准隔离实例**（跳过，不伪造；见 §2 失败响应与 §4）。
- 全量套件：不跑（执行体纪律：只跑定向；配额）。
- P0-01 资产归属/异 owner 拒绝用例：**引用既有证据**（本轮改动仅 `tests/int06/*` 与演练脚本，不影响 `business_db_pool`/`data_access_guard`；未重跑，见 §3）。
- INT-01 integration 回归：**本轮未重复跑**（同机 pytest 锁长时间排队）；引用 B1 已合并重跑 34 passed（`Harness/changes/2026-12-27-v152-int-01/verification.md`）。

## 2. 演练 CLI 与真实/失败请求（Δ 证据）

| # | 命令 / 动作 | 预期 | 实际 | 退出码 / 产物 |
|---|---|---|---|---|
| 1 | `.venv/bin/python scripts/int06_crossdb_drill.py --help` | 列出 `--dry-run` + env 配置 | help 含 `--dry-run` 与 `INT06_DIALECT`/`INT06_DSN` 说明 | 0 · `deliverables/drill-help.txt` |
| 2 | `.venv/bin/python scripts/int06_crossdb_drill.py --dialect oracle --dry-run` | 打印 Oracle DDL/DML/15 场景（不连库） | `OFFSET m ROWS FETCH FIRST n ROWS ONLY` 分页顺序可见 | 0 · 三方言执行计划 `deliverables/dry-run-{oracle,mysql,postgresql}.txt` |
| 3 | `INT06_DIALECT=postgresql INT06_DSN='postgresql://qa_user:***@localhost:5434/qa_metadata_test_v152_b3' .venv/bin/python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_pg_run.csv --compare ../Harness/changes/2026-12-23-v15-int06/deliverables/pg-reference-digests.json` | 15 场景摘要与参照一致 | `场景数：15；与参照不一致：0`（**env 配置 + DSN 修复生效**；`--load` 自动行数核对通过） | 0 · `deliverables/pg-drill-run.txt`、`pg-drill-run.csv` |
| 4 | `INT06_DIALECT=oracle INT06_DSN='oracledb://qa_user:<pwd>@127.0.0.1:1521/?service_name=THBI' ... --load --emit-csv /tmp/int06_oracle_fail.csv --compare ...` | 实例不可达时明确失败、不伪造成功 | `执行失败：DPY-6005: cannot connect to database ... Connection refused`；**无 CSV 产出** | 1 · `deliverables/oracle-connect-failure.txt` |
| 5 | 修复后 DSN 探测真实 MySQL 8.0.46（`qa-mysql-demo`，只读 `SELECT VERSION()` / `SHOW DATABASES`） | 驱动可连、库可见性可证 | `version 8.0.46`；可见库仅 `information_schema`/`performance_schema`/`wms_demo`（无 `int06`，`harness_user` 无建库权限）⇒ **不执行 `--load`** | 0 · `deliverables/mysql-demo-probe.txt` |

> 失败响应与待验说明均为**实际请求/实际探测**；未用模拟成功替代外部证据。Oracle / MySQL 记录表 30 行保持 `待验`。

## 3. 资源释放与异常恢复原始记录（C05 / C04 / C07）

采集命令（输出脱敏入档，`deliverables/resource-release-raw.txt`）：

```bash
cd backend
APP_ENV=test TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3' \
DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3' \
/tmp/qa_pytest_lock.py .venv/bin/python /tmp/int06_release_evidence.py
```

| 阶段 | 观测（逐字见 `resource-release-raw.txt`） |
|---|---|
| 环境 | PostgreSQL 16.14 · 隔离测试库 `qa_metadata_test_v152_b3` · 账号 `qa_user`（夹具 owner，非生产只读） |
| **执行前** | `SELECT 1` → `[{'ok': 1}]`；active slow queries = 0；pool checkedout = 0 |
| **超时拒绝**（0.3s） | `TimeoutError`；恢复后 `SELECT 1` → `[{'ok': 1}]`；残留慢查询 = 0；checkedout = 0 |
| **中途取消** | 取消前 PG 侧 active = 1；`CancelledError`；恢复后 `SELECT 1` → `[{'ok': 1}]`；残留 = 0；checkedout = 0 |
| **行数上限** | `maxRows=3` ⇒ `[1, 2, 3]`；KPI `rowLimit=2` ⇒ `ok=True, truncated=True, rows=[1,2]` |
| **缺身份拒绝** | `TableAclUnavailable: 当前执行缺少数据访问身份（RequestScope），已拒绝执行（fail-closed）。` |
| **恢复后 / 退出** | active slow queries = 0；pool checkedout = 0；`adapter.dispose()` 释放引擎 |

> 说明：采集脚本配置 `DATABASE_URL` 对齐隔离测试库后，`execute_read_only` 成功的正常查询在**元数据测试库**落 `SQL_QUERY` evidence（best-effort 审计）；业务源仅 SELECT，无业务写入/消息/任务。

## 4. 验收矩阵（C01–C09 逐行回填）

| 编号 | 结果 | 证据（节点 / 文件） |
|---|---|---|
| INT-06.C01 | **通过（PG 隔离真实）/ 待验（Oracle、MySQL）** | `test_v15_int_06_crossdb_snapshot.py::test_c01_missing_row_blocks_comparison_before_equality`；`unit::test_drill_compare_flags_missing_row_digest_as_mismatch`；`::test_pg_digests_match_checked_in_reference`；`dialect-execution-record.csv` 两库 30 行待验 |
| INT-06.C02 | **通过（PG）/ 待验（两库）** | `::test_c02_precision_and_date_boundary`、`::test_c02_midnight_and_month_end_samples`、`::test_c02_timezone_normalizes_to_same_instant`、`::test_c09_empty_denominator_is_empty_not_zero`；`unit::test_snapshot_covers_month_end_and_midnight_samples` |
| INT-06.C03 | **通过（PG）/ 待验（两库）** | `::test_c01_c03_truth_d1_d7_matches_task_anchors`、`::test_c03_reversal_and_missing_date_and_closed_excluded`、`::test_c03_pagination_tie_rows_have_no_duplicate_or_missing`、`::test_c09_same_day_extra_receipt_changes_only_that_row` |
| INT-06.C04 | **部分通过（PG 真实拒绝 + 隔离；MySQL 仅演示源只读拒绝；Oracle 编译级）** | `::test_c04_same_name_other_owner_does_not_leak`、`::test_c04_c07_missing_scope_is_rejected_fail_closed`；既有 P0-01 证据（`test_p0_01_acceptance.py::test_c01_same_name_other_owner_denied`、`test_p0_01_v13_dialect_execution.py::test_v13_02_dialect_compile_and_execution_ledger`，本轮未重跑：未触碰 `business_db_pool`/`data_access_guard`） |
| INT-06.C05 | **部分通过（PG 真实）；Oracle/MySQL 待验** | `::test_c05_timeout_allows_next_query_and_no_runaway`、`::test_c05_cancel_slow_query_and_reuse_connection`、`::test_c05_row_limit_and_truncation_hint`；`test_kpi_execution_service.py::test_row_limit_marks_truncated`（重跑）；`deliverables/resource-release.md` + `resource-release-raw.txt` |
| INT-06.C06 | **待验（阻塞）** | 无确认语义集 + 缺 Oracle/MySQL 实例；分母/识别率/错误题清单 = `unknown`；缺库不能算通过 |
| INT-06.C07 | **通过（本包侧 + PG 真实）；两库实例拒绝待验** | `test_v15_int_01_unified_semantic_query.py::test_c07_permission_and_unavailable_dependency`（引用 B1 已合并重跑）；`unit::test_drill_rejects_unknown_env_dialect`、`::test_drill_requires_dsn_for_run_mode`；`oracle-connect-failure.txt` |
| INT-06.C08 | **通过（本包侧；范围限制）** | `test_v15_int_01_unified_semantic_query.py::test_c08_per_entry_rollback_restores_old_path`（引用 B1 已合并重跑）；零新增开关/零生产代码改动；`rollback.md` |
| INT-06.C09 | **部分通过（PG）；Oracle/MySQL 待验** | `::test_c02_timezone_normalizes_to_same_instant`、`::test_c02_precision_and_date_boundary`（显式窗）、`::test_c09_empty_denominator_is_empty_not_zero`、`::test_c01_c03_truth_d1_d7_matches_task_anchors`；`dialect-execution-record.csv` 45 行（15 PASS / 30 待验） |

## 5. 新增/修改测试节点（交 B5）

- **未新增** integration / unit 测试文件（不触发新文件重算；`baseline.csv` 未改）。
- 修改既有 integration 文件：`backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py` 9 → **15** 节点（+6，见 `tasks.md` §3）；
- 修改既有 unit 文件：`backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` 14 → **25** 节点（+11）；
- 其余改动：`backend/app/tests/int06/{loader,snapshot}.py`（夹具）、`backend/scripts/int06_crossdb_drill.py`（工具）。
- 既有 integration 文件节点数变化会使后端 job 汇总计数变化，交 B5 冻结候选时按实际重算；本包不自行调分片或改覆盖率。

## 6. 结论口径（分离判断）

- **可合并**：是（本地分支 `feat/v152-b3`，`adb7fff4` + 归档提交；零生产代码/零迁移/零开关；定向回归 40 + 149 通过；ruff / diff --check 通过；未 push）。
- **可联调**：是（隔离契约 `handover-int06.md` 已冻结；下游回执待收）。
- **可验收**：**部分**——C01/C02/C03/C07/C08 本包侧通过；C04/C05/C09 PG 通过、两库待验；C06 阻塞待验。
- **可启用（生产）**：否——未部署、未连生产、未签署；**缺 Oracle/MySQL 实例不得签三库等价或 G3 通过**。
