# B3 · INT-06 三库真实等价与资源释放 · Design（V1.5.2 第 2 批）

- **代码提交**：`adb7fff4`（基线 `a625768c`；分支 `feat/v152-b3`）
- **性质**：**零生产代码改动**（仅测试/演练工具 + 测试断言 + 证据）；**零迁移**（head `0233` 不动）；**零新增开关**
- **交付物**：`deliverables/dialect-execution-record.csv`（45 行）、`deliverables/resource-release.md`、`deliverables/handover-int06.md`、`deliverables/diff-table.md`

## 1. 问题与边界

**目标**：同一脱敏快照在 Oracle / MySQL / PostgreSQL 上跑同一份生产 builder 生成的受控 SQL，
行键/行数/归一化数值/拒绝语义一致；并对手动取消慢查询、超时、行数上限、池归还、
跨组织/缺资产归属拒绝给出可核查记录。

**现实边界（本包口径不变）**：

- 本机**无 Oracle 实例**、**无获准 MySQL 隔离夹具实例**（`127.0.0.1:3306` 仅有
  `qa-mysql-demo/wms_demo` 只读演示源）⇒ **Oracle / MySQL 腿保留「待验」**；
- PostgreSQL 腿在隔离测试库 `qa_metadata_test_v152_b3` **真实执行**；
- 缺库**不得**用 PG 结果顶替，**不得**签「三库等价」，**不得**降级验收标准。

## 2. 结构（复用既有，不重写）

```
backend/app/tests/int06/
├── snapshot.py     方言中立快照 + 真值锚点 + 归一化/摘要（本轮仅 E1 ORDER_DATE 改月末）
├── ddl.py          列类型映射 + 三库 DDL/DML 生成（未改）
├── scenarios.py    15 场景（SQL 全由生产 builder 生成，未改）
└── loader.py       三驱动适配 + verifyLoadedSnapshot / snapshotRowCounts（本轮新增核对）
backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py       编译级 + CLI 配置（25 用例）
backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py  真实 PG 腿 + 资源释放（15 用例）
backend/scripts/int06_crossdb_drill.py                              逐库演练 CLI（本轮修配置缺陷）
```

> 新增用例全部放进**既有** unit / integration 文件 ⇒ **不新增测试文件**、不触发 CI 分片变化；
> 既有 integration 文件节点数 9 → 15（交 B5 冻结候选时按实际汇总）。

## 3. Δ 实测发现与最小修复（`adb7fff4`）

按任务书「先核 `scripts/int06_crossdb_drill.py` 帮助及配置」逐项核对，发现 **4 个配置/接线缺陷**
与 **3 组证据缺口**（均为测试/演练工具范围，不触生产）：

| # | 发现 | 影响 | 最小修复 | 断言 |
|---|---|---|---|---|
| Δ-01 | 文档/手册声称 `--dry-run`（默认），但 argparse **未注册**该参数 ⇒ 传了报 unrecognized arguments | 运行手册命令不可直接执行 | 注册 `--dry-run`（保留「无运行参数默认 dry-run」） | `unit::test_drill_accepts_documented_dry_run_flag` |
| Δ-02 | 手册/记录表 `rerunCommand` 用 `INT06_DIALECT` / `INT06_DSN` 环境变量，但脚本**从未读取**；无 `--dsn` 时直接退出 2 | 45 行「复跑命令」全部不可执行 | `--dialect`/`--dsn` 优先，未给则回落 env，默认方言 postgresql；`--help` epilog 列出 env | `unit::test_drill_reads_env_config_when_flags_absent`、`::test_drill_rejects_unknown_env_dialect`、`::test_drill_requires_dsn_for_run_mode`；`verification.md` PG 腿实测用 env 成功 |
| Δ-03 | `_connect` 对 MySQL/Oracle 把 **URL 字符串**当驱动参数直接传（`aiomysql.connect(dsn)` / `oracledb.connect(dsn)`）⇒ 一旦有实例必连错 | 两库腿拿到实例也跑不起来 | `_parseDsn` 解析 URL 成驱动关键字参数（含 percent-decode、Oracle `service_name`/缺件校验）；Oracle 同步 connect 放 `to_thread`；错误退出 2（不回显密码） | `unit::test_drill_parse_dsn_builds_driver_specific_params`、`::test_drill_parse_dsn_rejects_mismatch_or_missing_parts`(×4)；`deliverables/mysql-demo-probe.txt` 真实 MySQL 8.0.46 连通证据 |
| Δ-04 | `MySqlExecutor` 对 DDL/DML 不提交（默认非 autocommit）⇒ 装载的 INSERT 对后续查询不可见；且 `autocommit` 未开 | MySQL 腿即使连通也会「装载成功但查不到行」 | `_connect` MySQL `autocommit=True`；执行器按 `cursor.description` 区分查询/非查询，非查询显式 commit | `deliverables/mysql-demo-probe.txt`（SELECT/SHOW 结果正常）；实例到位后随 `--load` 复验 |
| Δ-05 | `loadSnapshot` 无装载行数核对 ⇒ 「故意漏装一行」只能靠摘要事后发现，且 V1.5.1 归档描述与实现不符 | C01「摘要差异提前阻止」无前置闸 | 新增 `snapshotRowCounts` / `verifyLoadedSnapshot`；`loadSnapshot(verify=True)` 装载后核对四表行数，缺行抛 `RuntimeError`（不进入对照） | `integration::test_c01_missing_row_blocks_comparison_before_equality`（删一行 ⇒ 行数不一致 + 15 场景摘要出现差异 + `_compare` 返回非零） |
| Δ-06 | C02 要求「月末、午夜」，快照只有日期边界/时区/空日期；无月末行、无午夜断言 | C02 缺证据 | E1 `ORDER_DATE` 改月末日 `2026-11-30`（窗内；不进入任何摘要列 ⇒ 15 摘要逐项不变）；补 D2 本地 `00:00+08` ⇒ UTC `前一日 16:00Z` 断言 | `unit::test_snapshot_covers_month_end_and_midnight_samples`、`integration::test_c02_midnight_and_month_end_samples` |
| Δ-07 | T04/T05 超时/取消/池归还/行数上限在旧归档全部「⛔ 待验」，只有 mock 级单测 | C05 缺证据 | 补 3 个真实 PG 节点（见 `resource-release.md`）：超时后复用、中途取消后复用、`maxRows` + KPI `truncated`；原始记录 `deliverables/resource-release-raw.txt` | `integration::test_c05_timeout_allows_next_query_and_no_runaway`、`::test_c05_cancel_slow_query_and_reuse_connection`、`::test_c05_row_limit_and_truncation_hint` |
| Δ-08 | Oracle / MySQL 无获准隔离实例 | 两库真实等价阻塞 | **不修、不模拟**：实际请求与失败响应入档（Oracle `DPY-6005` exit 1；MySQL 仅演示源只读探测）；记录表 30 行保持 `待验` | `deliverables/oracle-connect-failure.txt`、`deliverables/mysql-demo-probe.txt` |

### 3.1 未改动的设计口径（保持 V1.5.1）

- 数据只有一份（方言中立）；差异只可能来自方言（`snapshot.py`）。
- 对照 SQL 一律由 `object_instance_query` 生产 builder 生成（`scenarios.py`）。
- 摘要只用于**跨库相等性**，期望由业务真值锚点断言（不由摘要自证）。
- 时区三库归一：MySQL 存 UTC 朴素、PG/Oracle 带偏移转 UTC；`normalizeInstant` 输出 UTC ISO。
- 边集（组织 `Z`）与真值（`A`/`B`）隔离；影子 owner（`INT06_OTHER`）同名异 owner 不串库。
- Oracle 12c+ 分页顺序 `OFFSET m ROWS FETCH FIRST n ROWS ONLY`（#296 修复，保持）。

## 4. 交接字段（T02 / T07，详见 `deliverables/handover-int06.md`）

| 字段 | 值 |
|---|---|
| 协议版本 | `v152-int06-three-db-v1` |
| 对齐的上游契约 | B1 `v152-int01-query-time-v1`（`query-contract.json`）：固定业务日 `2026-12-14`、`Asia/Shanghai`、单位 `件`、D1–D7 同一业务样本 |
| 快照/版本 | 基线 `a625768c`；快照 `backend/app/tests/int06/snapshot.py`；摘要 `deliverables/pg-reference-digests.json`（15 项） |
| 运行号 | PG：`int06-v152-pg-20261227-01`；Oracle：`int06-v152-oracle-pending-20261227`；MySQL：`int06-v152-mysql-pending-20261227` |
| 绑定类型 | `literal-inline`（生产 builder 内联字面量 SQL；**驱动绑定参数类型推断未对照**，D-16 保留待验） |
| 当前可用范围 | **PG 隔离测试库真实执行（15/15 摘要一致）**；Oracle / MySQL 仅编译 + `--dry-run`，**运行待验** |
| 拒绝样例 | ①缺 `RequestScope`/缺少资产归属 ⇒ `TableAclUnavailable`（fail-closed，拒绝且不回退全表）；②同号跨组织 / 同表异 owner ⇒ 行集隔离不泄露；③未知方言/缺 DSN ⇒ 退出码 2；④Oracle 实例不可达 ⇒ `DPY-6005` 退出码 1（不把未知当成功） |
| 接收人 | B1（同快照/时点契约）、A5（G3 失败题回放）、发布负责人（G3 证据）；**回执待收** |

## 5. 与其他线的关系

| 线 | 关系 |
|---|---|
| B1 | 复用同一业务样本/时点（2026-12-14、Asia/Shanghai、件、D1–D7）；不修改 B1 代码 |
| A5 / 发布负责人 | 交 `dialect-execution-record.csv` + `resource-release.md`；对 G3 仅提供「PG 腿 + 编译级 + 两库待验」证据，不代签 |
| 生产 | **零改动**：无迁移、无开关、无 schema/路由/配置变更；演练只写隔离库自有 schema（`int06`/`int06_other`），测试 PG 只用隔离测试库 |
