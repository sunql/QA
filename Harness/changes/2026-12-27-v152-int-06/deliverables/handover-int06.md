# INT-06 · 跨包交接（T02 / T07 · V1.5.2 B3）

- **协议版本**：`v152-int06-three-db-v1`
- **日期**：2026-12-27　**版本/基线**：`a625768c`（代码 `adb7fff4`）
- **接收方**：B1（样本/时点对齐）、A5（G3 失败题回放）、发布负责人（G3 证据）
- **回执状态**：独立验证已完成；**三处回执待收**（见 §6）

## 1. 当前可用范围（先说能用什么）

| 腿 | 状态 | 可用范围 |
|---|---|---|
| PostgreSQL | **可用（隔离测试库实测）** | 15/15 场景摘要与参照一致；真值 D1–D7 / 精度 / 分页并列值 / 时区 / 午夜 / 月末 / 空日期 / 空分母 / 漏行阻断 / 超时取消释放 / 行数上限均实测 |
| Oracle | **仅编译 + dry-run** | `--dry-run` 可复核 DDL/DML/15 场景执行计划（含 12c+ 分页顺序）；**运行结果待验**；Oracle 11g 不适用 |
| MySQL | **仅编译 + dry-run** | `--dry-run` 可复核执行计划；本机仅 `wms_demo` 只读演示源（8.0.46，权限不足、非获准隔离夹具实例）⇒ **运行结果待验** |

> **缺件单列**：缺实例（Oracle/MySQL 获准隔离实例）、缺身份（获准只读业务账号；PG 用隔离测试库夹具 owner）、缺批准记录（DBA/业务负责人对实例与装载的授权批准）。
>
> **缺库不签三库等价**：`dialect-execution-record.csv` 中 Oracle/MySQL 共 30 行结论为
> `待验（编译通过、运行待验；缺获准实例）`，45 行逐项注明执行环境与绑定类型
> （`literal-inline`，驱动绑定参数类型推断 D-16 未对照）。

## 2. 环境 / 驱动 / 角色 / 数据摘要 / 业务时区（T02 登记）

| 项 | 值 |
|---|---|
| PostgreSQL | 16.14（`localhost:5434` 隔离测试库 `qa_metadata_test_v152_b3`；驱动 asyncpg 0.31.0；执行账号 `qa_user` 夹具 owner，非生产只读账号） |
| MySQL（演示源） | 8.0.46（`127.0.0.1:3306`，`qa-mysql-demo` / `wms_demo` 只读；驱动 aiomysql 0.3.2；账号 `harness_user` 仅 `wms_demo` 权限） |
| Oracle | 无实例（`127.0.0.1:1521` 未监听；驱动 oracledb 4.0.2；**缺获准实例 + 只读账号 + `INT06`/`INT06_OTHER` owner**） |
| Python / 依赖 | 3.12 · SQLAlchemy 2.0.51 · sqlglot 30.22.0 · sqlparse 0.5.5 · pytest 9.1.1 |
| 数据摘要 | `deliverables/pg-reference-digests.json`（15 个场景摘要，PG 实测；与 V1.5.1 逐项相等） |
| 快照 | 订单 18 行（真值 8 + 边集 Z 10）、收货 9 行、影子异 owner 各 1 行；与 `backend/app/tests/int06/snapshot.py` 同一版 |
| 业务时区 | `Asia/Shanghai`（快照时刻固定 `+08:00`；午夜样本 `2026-12-14 00:00+08` ⇒ UTC `2026-12-13 16:00Z`） |
| 固定业务日 / 单位 | `2026-12-14` / 件（与 B1 `query-contract.json::fixedBusinessDate/timezone/unit` 一致） |
| 迁移 head / 开关 | `0233`（单头，无改动）；本包零新增开关；相关默认值 `UNIFIED_SEMANTIC_QUERY_ENTRIES=""`、`ENABLE_OBJECT_KNOWLEDGE=false`、`ENABLE_SEMANTIC_QUERY=false`、`KNOWLEDGE_RELATION_VALIDITY_ENTRIES=""` |

## 3. 与 B1 合同的同一样本 / 版本映射

| 项 | B1 `v152-int01-query-time-v1` | 本包 `v152-int06-three-db-v1` |
|---|---|---|
| 固定业务日 | `2026-12-14` | `2026-12-14`（`snapshot.FIXED_TODAY`） |
| 业务时区 | `Asia/Shanghai` | 快照时刻固定 `+08:00`（与上海同偏移；无 DST 差异） |
| 业务样本 | D1–D7 + PO06 异常行 + 空分母/跨日边界 | 同一 D1–D7 + PO06（真值锚点逐值一致）；边集 Z 另置不污染真值 |
| 单位 | 件 | 件（不跨单位加总） |
| 版本 / 提交 | 契约 `p1-04/c4/v1`；基线 `31f910ee` 上合 `8fcb18b1` | 基线 `a625768c`；代码 `adb7fff4` |
| 运行号 | `v152-int01-query-time-v1` | `int06-v152-pg-20261227-01` / `int06-v152-oracle-pending-20261227` / `int06-v152-mysql-pending-20261227` |

## 4. 拒绝样例（可复现）

| 场景 | 触发方式 | 期望 / 实测 | 证据节点 |
|---|---|---|---|
| 缺身份 / 缺少资产归属 | 无 `RequestScope` 调 `execute_read_only` | `TableAclUnavailable`（fail-closed，拒绝且不回退全表） | `test_v15_int_06_crossdb_snapshot.py::test_c04_c07_missing_scope_is_rejected_fail_closed` |
| 同号跨组织 | A 查 `orgCodes=("A",)`；D5 属 B | `B:PO01:10` 不在 A 明细；A 汇总不含 B | `::test_c03_reversal_and_missing_date_and_closed_excluded` |
| 同表异 owner | 影子 schema 已装载同 PO 行 | `SHADOW_ROWS=1` 但 A 真值仍 `120.00` | `::test_c04_same_name_other_owner_does_not_leak` |
| 授权表/列缺失（P0-01） | 异 owner / 未授权列 / 无授权 | 403 拒绝（PG 真实、MySQL 演示源只读真实；Oracle 编译级） | `test_p0_01_acceptance.py` / `test_p0_01_v13_dialect_execution.py`（引用 B1 已合并重跑） |
| 未知方言配置 | `INT06_DIALECT=sqlite` | 退出码 2，stderr `未知方言` | `unit::test_drill_rejects_unknown_env_dialect` |
| 缺 DSN 运行 | `--load` 无 `--dsn` / 无 `INT06_DSN` | 退出码 2，提示 `INT06_DSN` | `unit::test_drill_requires_dsn_for_run_mode` |
| 漏装一行 | 删一条收货 | `RuntimeError` 行数不一致 + 摘要差异 + `_compare` 非零 | `integration::test_c01_missing_row_blocks_comparison_before_equality` |
| Oracle 实例不可达 | `--dialect oracle --load` 指向 1521 | `DPY-6005 Connection refused`，exit 1，无 CSV（不伪造成功） | `deliverables/oracle-connect-failure.txt` |

## 5. 消费方契约测试建议（不改本包断言）

- 消费 `deliverables/dialect-execution-record.csv`：断言 45 行（3×15）、`runId` / `executionEnvironment` / `bindingType` 非空、`postgresql` 行 `digest == expectedDigest`（15/15），Oracle/MySQL 行 `conclusion` 含 `待验`（**不得**断言三库等价）；
- 消费 `deliverables/pg-reference-digests.json`：与 `backend/app/tests/int06/scenarios.py` 生成的 15 摘要逐项比对；任一不等即归因到库/方言或快照漂移；
- 消费 `deliverables/resource-release.md`：C05 的 PG 项可复跑，Oracle/MySQL 项按 §7 列表保持待验。

## 6. 接收人与回执

| 接收方 | 交付物 | 状态 |
|---|---|---|
| B1（INT-01） | 同快照/时点映射（§3）、`dialect-execution-record.csv`、`pg-reference-digests.json` | 已交，**回执待收** |
| A5（INT-03） | `dialect-execution-record.csv`、`resource-release.md`（G3 失败题回放与三库证据） | 已交，**回执待收** |
| 发布负责人（G3） | 同上 + `diff-table.md` + `handover-int06.md` | 已交，**回执待收** |

## 7. 复跑条件（缺实例条目）

- Oracle：DBA 提供获准隔离实例 + 只读/装载账号 + `INT06` / `INT06_OTHER` owner；
  `INT06_DIALECT=oracle INT06_DSN=oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc> python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_oracle.csv --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json`（期望 exit 0、15 场景全部 `match`；随后按 `resource-release.md` §7 补超时/取消/行数/拒绝）。
- MySQL：同上，DSN `mysql://<user>:<pwd>@<host>:3306/int06`（脚本已修复 DSN 解析与 DDL/DML 提交；`--load` 仅许隔离实例）。
