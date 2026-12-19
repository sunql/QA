# #248 CI Surface 变更书面裁决材料（merge-gate exit 6）

## 触发项

- 修改文件：`backend/app/tests/_pg_support.py`（`_truncateAll` 委托给新增的 `_pg_reset.executeReset`，并保留外层 `timedOperation` 与函数签名）。
- merge-gate `/ failure-set-diff` 判定 `CI_SURFACE_CHANGED`（exit 6）：基线/PR 两侧失败数均为 0，核心测试集合 OK，唯一原因是 PR 修改了 CI 相关面（测试支撑文件），并非测试失败。

## 变更边界

- 仅测试支撑：不改生产代码、迁移、`ci.yml`、分片算法、超时、测试清单顺序；不删除、跳过或重命名任何既有测试。
- 默认 `QA_TEST_PG_RESET=full` 时行为与原路径一致：清理 `public` 下除 `alembic_version` 外全部表、单事务 `TRUNCATE … RESTART IDENTITY CASCADE`，种子、引擎销毁、全局工厂恢复不变。
- `shadow` 只计算方案后仍执行 full；`selective` 仅在显式设置环境变量时启用；未知值告警并回退 full。
- 本 PR 新增 1 个集成测试文件 `backend/app/tests/integration/test_b03_pg_reset.py`。

## 隔离与安全核验（对应 B05 T04.1 例外场景）

- **实际状态判定**：以 `pg_class` / `pg_constraint` / `pg_depend` / `pg_sequences` / `pg_inherits` / `pg_trigger` catalog 与批量 `EXISTS(SELECT 1 …)` 为准，不依赖 `reltuples`、`pg_stat_user_tables` 或 Python 进程内状态；新增 `test_pg05_selectiveUsesActualRowsNotRelTuples` 证明空表 ANALYZE 后插行仍被识别。
- **RESTART IDENTITY**：所有 TRUNCATE 路径保留 `RESTART IDENTITY CASCADE`；PG03 对 serial/identity/nextval 回滚/删光行/非 1 起始/无归属序列做与 full 的下一值对等断言，并显式断言捕获的 SQL 含 `RESTART IDENTITY` + `CASCADE`。
- **多连接 / 原生 SQL 提交**：PG02 通过真实 API 与另一连接原生 SQL 提交后验证两侧均被清理、`alembic_version` 不变。
- **后台提交 / 并发写者 / 跨进程**：同库存在其他 `active` client backend 或 `pg_prepared_xacts` 时直接拒绝并定位（新增 `test_pg06_activeConcurrentWriterRefusedBeforeCleanup`）；`idle in transaction` 占锁仍按有限 `lock_timeout` 报 55P03 且不部分清理（PG06 锁冲突/取消耗例）。
- **迁移 / DDL / 特殊对象**：加锁后复核 catalog 表签名；新增表、重建表、TRUNCATE 触发器、RLS、分区继承、探测异常回退 full、权限不足与取消均按任务书处理（PG05/PG06）。
- **跨 schema 级联**：public 子表引用非 public 父表、以及非 public 子表引用 public 父表（`TRUNCATE … CASCADE` 会越界）均在清理前终止并保留数据（新增 `test_pg05_crossSchemaIncomingFkFailsClosed`）。

## 回归结果（rebase 到 main `12077da8` 后）

- `full` / `shadow` / `selective` 各 **48 passed**；`ruff check` 通过。
- 既有 CI 测试分片 9/9 通过；本文件提交后将以最新 base 重跑 CI。

## 请求裁决

- 请确认本 PR 修改 `_pg_support.py` 仅为测试夹具策略接入，不改变测试清单、分片、超时与默认行为；
- 请维护者 / bypass 账号对 `CI_SURFACE_CHANGED`（exit 6）作书面豁免决定。
- **合并后基线重算**：本 PR 与 #249 各新增 1 个 integration 文件（合计 +2）；按 `Harness/rules/测试规范.md`，应在两者都合并后**统一重算一次** CI 基线（`Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`），不要逐 PR 重算。
