# INT-06 · 资源释放与异常恢复（T04 / T05 交付物 · V1.5.2 B3）

- **日期**：2026-12-27　**基线**：`a625768c`　**代码提交**：`adb7fff4`　**分支**：`feat/v152-b3`
- **对应验收**：C05（中止慢查询后正常请求 / 连接可复用 / 无失控后台查询 / 截断有提示）、C04/C07（拒绝路径）
- **原始记录**：`deliverables/resource-release-raw.txt`（执行前 / 拒绝时 / 恢复后）；测试节点见 §5
- **迁移 / 开关 / 生产代码**：无改动

## 1. 结论（分离记账）

| 范围 | 结论 | 依据 |
|---|---|---|
| **PostgreSQL 隔离测试库**（真实 PG 16.14 + `BusinessDbAdapter.execute_read_only` 只读事务） | **通过** | 超时、中途取消、池归还、行数上限、截断提示、缺身份 fail-closed 全部真实执行（§2–§5） |
| **Oracle 获准隔离实例** | **待验（未执行）** | 本机 `127.0.0.1:1521` 未监听；实测请求 `DPY-6005 Connection refused`（exit 1） |
| **MySQL 获准隔离实例** | **待验（未执行）** | 本机 3306 仅 `qa-mysql-demo` / `wms_demo` **只读演示源**（8.0.46）；`harness_user` 仅 `wms_demo` 权限、无 `int06`/`int06_other` 隔离库；**未执行装载/压测** |

> **不得**据本节 PG 结果签「三库等价」或 G3 通过；Oracle / MySQL 条目保留待验，未补模拟结果。

## 2. 环境与安全边界

| 项 | 值 |
|---|---|
| 实例 | `qa-pg-a1` 容器：PostgreSQL 16.14（`localhost:5434/qa_metadata_test_v152_b3`，隔离测试库，**未触碰 5433 `qa_metadata`**） |
| 执行账号 | `qa_user`（隔离测试库夹具 owner，**非生产业务只读账号**） |
| 适配器 | `app/infrastructure/business_db_pool.py::_SqlaAdapter.execute_read_only`（只读事务 `SET TRANSACTION READ ONLY` + SQL Guard + 数据访问守卫 + 行数上限 + 超时） |
| 身份作用域 | 正常路径 `RequestScope(scope_kind="system")`（仅测试/内部豁免）；拒绝路径显式 `setScope(None)` |
| 慢查询样本 | `SELECT COUNT(*) AS C FROM generate_series(1, 200000000) AS g(n)`（通过 SQL Guard：非黑名单函数） |
| 副作用边界 | 业务源仅 SELECT；证据钩子在元数据测试库落 `SQL_QUERY` evidence（best-effort，非业务写入）；无消息/任务/ERP 写入 |

## 3. 执行前基线（pre）

来自 `deliverables/resource-release-raw.txt`：

```
[pre] warmup SELECT 1 -> [{'ok': 1}]
[pre] active slow queries = 0
[pre] pool checkedout = 0
```

（`active slow queries` = `pg_stat_activity` 中当前库 `state='active'` 且 `query ILIKE '%generate_series(1, 200000000)%'` 的会话数；`pool checkedout` = SQLAlchemy 连接池已借出连接数。）

## 4. 拒绝 / 中止时的可核查记录

### 4.1 超时（C05）— 0.3s 超时

```bash
# 实测值来自 /tmp/int06_release_evidence.py（数据库/账号见 §2；凭据未落盘）
# QUERY_TIMEOUT_SECONDS=0.3（测试内 monkeypatch pool.getSettings）
```

```
[timeout] rejected: TimeoutError:
[timeout] post-recovery SELECT 1 -> [{'ok': 1}]
[timeout] lingering active slow queries = 0
[timeout] pool checkedout = 0
```

- 拒绝类型：`TimeoutError`（`asyncio.wait_for(_run(), timeout)` 超时取消）；
- 恢复后同一适配器下一正常请求成功；PG 侧无残留慢查询；连接池归还（checkedout=0）；
- 对应节点：`test_v15_int_06_crossdb_snapshot.py::test_c05_timeout_allows_next_query_and_no_runaway`（0.3s）。

### 4.2 中途取消慢查询（C05）

```
[cancel] slow query active on PG before cancel = 1
[cancel] rejected: CancelledError
[cancel] post-recovery SELECT 1 -> [{'ok': 1}]
[cancel] lingering active slow queries = 0
[cancel] pool checkedout = 0
```

- 先轮询 `pg_stat_activity` 确认慢查询在 PG 侧**真正进入执行**（active=1）后再 `task.cancel()`（证明是「中途」取消而非未开始）；
- 取消后同一适配器正常请求成功、无失控后台查询、池归还；
- 对应节点：`test_v15_int_06_crossdb_snapshot.py::test_c05_cancel_slow_query_and_reuse_connection`。

### 4.3 行数上限与截断提示（C05）

```
[rowLimit] maxRows=3 -> rows = [1, 2, 3]
[rowLimit] KPI ok/truncated/rows = True True [1, 2]
```

- `execute_read_only(sql, maxRows=3)` 在 10 行结果上只取 3 行；
- 截断**提示**由 KPI Tier A 执行器提供：多取 1 行精确判截断 ⇒ `KpiExecutionResult.truncated=True`（`rowLimit=2` 时 5 行源只返回 2 行并置 `truncated=True`）；既有单测 `test_kpi_execution_service.py::test_row_limit_marks_truncated` 重跑通过；
- 对应节点：`test_v15_int_06_crossdb_snapshot.py::test_c05_row_limit_and_truncation_hint`。

### 4.4 缺身份 / 缺少资产归属 ⇒ fail-closed 拒绝（C04/C07）

```
[denied] rejected: TableAclUnavailable: 当前执行缺少数据访问身份（RequestScope），已拒绝执行（fail-closed）。
```

- 无 `RequestScope`（未识别身份/权限上下文）⇒ 拒绝执行，**不回退全表**、不返回任何行；
- 同号跨组织/影子异 owner 隔离：`test_c04_same_name_other_owner_does_not_leak`（影子 owner 装载 1 行，A 真值仍 120.00）；`test_c03_reversal_and_missing_date_and_closed_excluded`（D5 属 B，A 明细不可见）；
- 资产口径（同表异 owner / 异 database / 未授权列 / 行谓词前置聚合）：复用 P0-01 既有证据（`test_p0_01_acceptance.py`、`test_p0_01_v13_dialect_execution.py`，详见 `verification.md` §3）；
- 对应节点：`test_v15_int_06_crossdb_snapshot.py::test_c04_c07_missing_scope_is_rejected_fail_closed`。

## 5. 恢复后的记录（post）

```
[post] active slow queries = 0
[post] pool checkedout = 0
```

- 超时/取消两类异常后，同一 `_SqlaAdapter` 实例均可继续正常请求（`SELECT 1 AS ok` → `[{'ok': 1}]`）；
- 每类异常后轮询 `pg_stat_activity` 至残留慢查询为 0（上限 5s），并断言连接池 `checkedout() == 0`；
- 测试退出后 `adapter.dispose()` 释放引擎；无业务写入、无消息、无任务。

## 6. 复跑命令（PG）

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_b3' \
TEST_NEO4J_URI='bolt://localhost:7688' APP_ENV=test \
.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_int_06_crossdb_snapshot.py
```

（原始采集脚本 `/tmp/int06_release_evidence.py` 的执行输出已脱敏入档；凭据不落盘。）

## 7. 未执行条目（Oracle / MySQL 缺获准实例）

| 条目 | Oracle | MySQL | 复跑条件 |
|---|---|---|---|
| 超时后连接复用 / 池归还 | ⛔ 待验 | ⛔ 待验 | DBA 提供获准隔离实例 + 只读账号；在隔离库跑同款慢查询样本 |
| 中途取消慢查询 + 无残留后台查询 | ⛔ 待验 | ⛔ 待验 | 同上（需可观察 `v$session` / `information_schema.processlist` 或代理层） |
| 行数上限 / 截断提示 | ⛔ 待验 | ⛔ 待验 | 同上；经 adapter `maxRows` / KPI `rowLimit+1` 复验 |
| 跨组织 / 缺资产归属拒绝 | ⛔ 待验（仅编译级 P0-01 场景） | ⚠️ 仅演示源只读拒绝证据（P0-01 既有用例） | 同上 + 隔离业务表授权夹具 |
| 语法等价/数据摘要 15 场景 | ⛔ 待验（`--dry-run` 可复核执行计划） | ⛔ 待验（`--dry-run` 可复核执行计划） | `INT06_DIALECT=<库> INT06_DSN=<已修复 DSN> python scripts/int06_crossdb_drill.py --load --emit-csv ... --compare .../pg-reference-digests.json`；摘要须与参照逐项相等 |

### 已知不适用 / 限制

| 限制 | 说明 |
|---|---|
| Oracle **11g** 不适用 | 本包按 Oracle **12c+** 生成 `OFFSET m ROWS FETCH FIRST n ROWS ONLY`；11g 无 `OFFSET/FETCH`（需 `ROWNUM` 改写），当前 builder 不支持 11g ⇒ 视为不适用/需另开分支，不纳入验收 |
| 绑定参数类型推断（D-16） | 本包对照 SQL 为生产 builder 的 `literal-inline` 内联字面量；驱动绑定参数的类型推断未对照（待实例后适配器层补一轮） |
| 小数中点舍入 | 夹具刻意避开中点（10.554 / 0.054）；`10.555` 类中点三库可能不同，未覆盖 |
| 慢查询样本仅 PG | 三库各自的慢查询/取消语义（Oracle 连接级取消、MySQL KILL QUERY）待实例后补 |
