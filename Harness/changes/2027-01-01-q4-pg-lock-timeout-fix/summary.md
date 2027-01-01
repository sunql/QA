# PostgreSQL 重置 `lock_timeout` 偶发 —— 根因分析与处置

> 日期 2027-01-01 ｜ 触发：B04 三轮 CI 的 attempt 2（run `52962902434`）失败
> 关联：#403 dba1b06a 那次同型失败

## 1　现象（两次实测）

| 时间 | run / attempt | 失败 |
|---|---|---|
| 12-30 | `52788060042` attempt 1（head `dba1b06a`） | `test_ontology_api.py::testCreateClassAutoSyncsEmbedding` **ERROR at setup** |
| 12-31 | `52962902434` attempt 2（head `e3255fdb`） | `test_v15_int02_draft.py::test_关联区间重叠被拒绝` **ERROR at setup** |

共同点：**`_pg_reset` 的 `TRUNCATE … RESTART IDENTITY CASCADE` 报
`asyncpg.exceptions.LockNotAvailableError: canceling statement due to lock timeout`**。

## 2　根因机制（**已用本地实验复现确认**）

`_executePlanned`（selective）的顺序：`_applyLockTimeout(3s)` → 目录查询 →
**`LOCK TABLE … IN SHARE ROW EXCLUSIVE MODE`（成功）** → 探测 → `TRUNCATE`（要 `ACCESS EXCLUSIVE`）。

PostgreSQL 锁矩阵里「**与 SHARE ROW EXCLUSIVE 相容、却与 ACCESS EXCLUSIVE 冲突**」的
**只有 `ACCESS SHARE`（纯读）** ⇒ **唯一可能是：另一个会话开着「读事务」**。

本地实验（5434 真 PG）：
- 连接 C：`BEGIN; SELECT …`（开着的读事务）→ A 的 `TRUNCATE` ⇒
  **`LockNotAvailableError: canceling statement due to lock timeout`**（与 CI 逐字一致）
- 连接 B：排队想写（`INSERT`，会被我们的 SRE 挡住）→ A 的 `TRUNCATE` ⇒
  **`DeadlockDetectedError`**（不是 CI 里那条）

⇒ 不是「排队写者」，是「**持 ACCESS SHARE 的读事务**」。

## 3　为什么日志里看不到是谁

PG 默认 `log_lock_waits = off`，也不打 `pg_stat_activity`。⇒ **无法事后定位**。
另外旁证：CI 的 PG 盘 IO 极慢（`checkpoint complete … write=118–218 s`，4 万+ sync files），
一次普通读事务也可能拖过 3 秒。

## 4　处置（两件）

### 4.1 加诊断（**下次一犯就能看到是谁**）

`backend/app/tests/_pg_reset.py`：
- 新增 `_isLockTimeoutError(exc)` —— **沿异常链**找 `LockNotAvailableError`
  （SQLAlchemy 会用 `DBAPIError` 包一层，直接 isinstance 判不到）。
- 新增 `_logLockTimeoutBlockers(engine)` —— 超时后**另开一条连接**查
  `pg_stat_activity`（`pid / state / wait_event / xact_age / pg_blocking_pids / query 摘要`）
  写 WARNING 日志；**纯诊断**（查询失败只告警，原异常原样 re-raise）。
- `executeReset` 的 non-recoverable 出口挂上：`if _isLockTimeoutError(exc): await _logLockTimeoutBlockers(engine)`。

本地实验验证（模拟读事务 + `QA_TEST_PG_RESET_LOCK_TIMEOUT_MS=1500`）输出：
```
WARNING pg_reset 锁超时诊断：lock_timeout=1500ms，当前非 idle 活动会话 1 条
WARNING   pg_reset 持锁候选 pid=112896 state=idle in transaction wait=Client/ClientRead xact_age=2s blockers=[] q=SELECT count(*) FROM "agent_tool_config"
```
⇒ 持锁会话被完整打出来（`idle in transaction` + 正在跑的 SELECT）。

### 4.2 放宽锁等待上限

`.github/workflows/ci.yml`：**unit + integration 两个 job 的 env 都加**
`QA_TEST_PG_RESET_LOCK_TIMEOUT_MS: "30000"`（原默认 3000ms；设计预留旋钮，上限 60000）。
⇒ 30 秒内等到读事务结束就过；真锁冲突仍会在 30s 后 fail-closed（语义不变）。

## 5　验证

- 守卫测试 `test_b03_pg_reset.py`：**24 passed / 1 failed**
  —— 失败的是 `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup`（**既有已知**：
  它断言 `current_database() == "qa_metadata_test"` ⇒ 本地跑在 `qa_metadata_test_q4b04` 必挂；
  用规范库名即 25 passed）。
- 诊断函数在本地实验里确已打出持锁者（见 §4.1）。

## 6　未做 / 待后续

- **没有定位出「是哪个测试/哪个连接持了读事务」** —— 要让 `pg_stat_activity` 诊断在 CI 再犯时
  抓到它（§4.1 就是为此）。
- 不排除「读事务来自上一测试残留的会话/后台任务」这类假设，但本地插桩
  （`_PENDING_SYNC_TASKS` / `asyncio.create_task` spy）**没有测到**该两测试会建后台任务 ⇒
  假设未获证实。
