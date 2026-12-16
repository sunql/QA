# D01 · P0-01 授权范围与调度身份复核 — V1.3 验证记录

环境别名：PG `localhost:5433/qa_metadata_test_v13d01`（隔离库，一次性可销毁）
+ Neo4j `bolt://localhost:7688` + Milvus `qa_test`（本包未写入）
+ MySQL `127.0.0.1:3306/wms_demo`（`qa-mysql-demo`，**只读**）
+ Oracle：**无实例**（1521 未监听）。

命令从 `backend/` 执行；**同机串行**跑 pytest（见 §6 并发假红记录）。

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d01"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j NEO4J_PASSWORD=*** MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与命令退出码

| # | 集合 | 结果 | 退出码 | 日志 |
|---|---|---|---|---|
| 1 | 起始套件（任务书 §5 三件套） | **27 passed** | 0 | `evidence/start-suites.log` |
| 2 | P0-01 九套件（沿用 V1.2 口径） | **93 passed** | 0 | `evidence/p001-nine-suites.log` |
| 3 | 本轮新增三套件（D01.01/02/04） | **18 passed** | 0 | `evidence/v13-new-suites.log` |
| 4 | ①②③ 合跑 | **111 passed** | 0 | `evidence/combined.log` |
| 5 | 相关回归（P0-07 acceptance + P0-08 c05） | **20 passed** | 0 | `evidence/p007-p008-regression.log` |
| 6 | 回退演练（撤回本包新增文件后复跑） | **30 passed** | 0 | `evidence/rollback-drill.log` |
| 7 | 调度身份演练 CLI（`p0_01_schedule_identity_drill run`） | 退出码 0 | 0 | `evidence/identity-audit-summary.json` |
| 8 | `git diff --check` | 无行尾空白 | 0 | — |

机器可读汇总：`evidence/exit-codes.txt`。

## 2. D01.01 · 授权范围复验（V13-01）

用例：`backend/app/tests/integration/test_p0_01_v13_scope_proof.py`（8 例，全绿）。

| 断言 | 实测 | 证据 |
|---|---|---|
| 对象 → 完整资产键映射与冻结夹具 `scope-fixtures.json` **逐字一致** | 一致（6 个对象，键形如 `v1:UNKNOWN:THBI:PURCHASE:PURCHASE_ORDER`） | `scope-proof.json` → `directoryHandoff.stableKeys` |
| 全权组：可见 **6**、可查 **5**（NCR 仅维护） | 6 / 5，差异集为空 | `scope-proof.json` → `scopes.full` |
| 两对象组：可见 **2**（PO、PO_LINE） | 2，差异集为空 | `scope-proof.json` → `scopes.two` |
| 无权组：可见 **0** | 0 | `scope-proof.json` → `scopes.none` |
| 同名异 owner 不扩权 | `twoUser` 持 `v1:UNKNOWN:THBI:FINANCE:PURCHASE_ORDER` ⇒ 可见仍为 2；该键**不属于任何对象的必需键** | `asset-check.csv` 第 3 行 `unlocked_object_codes` 为空 |
| 异 database 不扩权 | `twoUser` 在 `THBI2` 上下文可见 **0**；`crossUser` 在 `THBI2` 上下文可见 **1**（PO）；两上下文的键 `database` 段不同（`:THBI:` vs `:THBI2:`） | `scope-proof.json` → `scopes` + `asset-check.csv` 第 4 行 |
| 附属域只表归属 | SUPPLIER 挂 QUALITY，未授权 ⇒ 不可见 | 用例 ⑦ |
| 未绑类：可维护 / 可查询分开 | NCR 无维护权 ⇒ 不可见；有维护权 ⇒ 可见但**不可查询** | 用例 ⑦ |
| 主体 / 资产键 / **授权时点** / 可见集合 | 逐组落盘（`subject` / `grantedAssetKeys` / `authorizationPoint.policyVersion` + `grantWrittenAt` / `observed.visibleCodes`） | `scope-proof.json` |

⚠️ 诚实登记：`policyVersion` 实测为 **0** —— 隔离测试库 `permission_policy_version`
表**无行**（`readVersion` 对无行返回 0）。这不是「版本未变」的证据，而是
「该表在隔离库没有基线行」；**不得**据此推断生产版本。生产版本须在生产侧读取。

## 3. D01.02 · 三方言编译/执行分别记账（V13-02）

用例：`backend/app/tests/integration/test_p0_01_v13_dialect_execution.py`（3 例，全绿）。
台账：`dialect-execution.csv` / `dialect-execution.json`（**15 行 = 3 方言 × 5 场景**）。

| 方言 | 场景 | compile | execution | 实测行/列 | 结论 |
|---|---|---|---|---|---|
| postgresql | same_name_other_owner | denied（TABLE_ACCESS_DENIED） | 未执行（**连接前**拒绝） | — | PASS |
| postgresql | other_database | denied | 未执行 | — | PASS |
| postgresql | view_unresolved | denied | 未执行 | — | PASS |
| postgresql | column_mask | allowed（改写后 SQL 带 `WHERE orders.BUYER_CODE = 'BUYER_A'`） | **ok** | 2 行；列 `amount,id`；`amount` 全部为 `***` | PASS |
| postgresql | row_scope | allowed（`WHERE orders.BUYER_CODE = 'BUYER_A'`） | **ok** | 1 行；`cnt=2`、`total=8`（未收窄为 3 行 / 15） | PASS |
| mysql | same_name_other_owner | denied | 未执行 | — | PASS |
| mysql | other_database | denied | 未执行 | — | PASS |
| mysql | view_unresolved | denied | 未执行 | — | PASS |
| mysql | column_mask | allowed（`WHERE wms_order.CUSTOMER_ID = '1'`） | **ok** | 1 行；列 `id,total_amount`；`total_amount='***'` | PASS |
| mysql | row_scope | allowed（同上谓词） | **ok** | 1 行；`customer_id=1`（未收窄为 2 行） | PASS |
| oracle | same_name_other_owner | denied | **not_executed** | — | PASS（编译层） |
| oracle | other_database | denied | **not_executed** | — | PASS（编译层） |
| oracle | view_unresolved | denied | **not_executed** | — | PASS（编译层） |
| oracle | column_mask | allowed（`WHERE PURCHASE_ORDER.BUYER_CODE = 'BUYER_A'`） | **not_executed** | — | PASS（编译层） |
| oracle | row_scope | allowed（改写后 WHERE 带行谓词） | **not_executed** | — | PASS（编译层） |

**Oracle 的执行列写「未执行 + 原因 + 复跑命令」，不填零**：

- `notExecutedReason` = `本地无 oracle 实例（1521 未监听）`
- `rerunCommand` = `V13_ORACLE_HOST=<host> V13_ORACLE_PORT=1521 V13_ORACLE_SERVICE=THBI V13_ORACLE_USER=<user> V13_ORACLE_PASSWORD=<pwd> uv run pytest -q -p no:randomly app/tests/integration/test_p0_01_v13_dialect_execution.py -k oracle`

**口径备注（诚实登记）**：

1. MySQL 的 owner 即 database ⇒「同名异 owner」与「异 database」在 MySQL 上是**同一维度**；
   台账按各自写法分列记录，不把两者混成一条。
2. MySQL 的「同名异 owner」用例引用的是**另一个库里同名但该库没有**的表
   （`asset_demo.wms_order`）⇒ 本条只证明「同名不跨库放行」，
   **不**证明「同名异 owner 的物理存在表被拒」（MySQL 演示库无此表）。
   PostgreSQL 侧的同名异 owner 用例用的是**两个 schema 里真实存在的同名表**
   ⇒ 该证明在 PG 侧成立。
3. 「视图解析不出」依赖目录条目标 `object_type=VIEW` 且无基表依赖
   （`data_asset_catalog.buildAssetCatalog` 当前不产出 `viewDependencies`
   ⇒ 任何 VIEW 条目都按「解析不出」fail-closed）。这是**既有实现**的行为，本包未改。

## 4. D01.03 · 调度身份核对（隔离副本）

演练 CLI：`backend/scripts/p0_01_schedule_identity_drill.py`（退出码 0，幂等，造数后清场 0 残留）。
台账：`identity-audit.csv`（逐条调度）+ `evidence/identity-audit-summary.json`（计数与对账）。

| 启用状态 | total | 有效 ok | 缺失 null_identity | 停用/失效 invalid_user | 来源冲突 source_conflict | 待补录 pending |
|---|---:|---:|---:|---:|---:|---:|
| 启用（active） | 4 | 1 | 1 | 1 | 1 | **2** |
| 停用（inactive） | 2 | 1 | 1 | 0 | 0 | 1 |
| 合计 | 6 | 2 | 2 | 1 | 1 | 3 |

**总数对账**（`evidence/identity-audit-summary.json` → `reconciliation`）：

| 判据 | 实测 |
|---|---|
| `totalSchedules == ok + null + invalid + conflict` | 6 == 6 ✅ |
| `active + inactive == total` | 4 + 2 == 6 ✅ |
| 放行门槛 `byActive.active.pending` | **2 > 0 ⇒ BLOCK**（不放行） |
| 资产歧义（`multi_match` + `zero_match`） | 1 + 1 = **2**（同名跨 owner / 目录里没有） |

**生产**：`production-schedule-identity-steps.md`（CLI `production-steps` 子命令输出，退出码 0）。
生产启用任务缺身份的真实数量**未知**，本包**不写零、不放行**。

## 5. D01.04 · 权限系统异常 ⇒ 受限内容不进生成 / 重排 / 导出

用例：`backend/app/tests/integration/test_p0_01_v13_failure_isolation.py`（7 例，全绿）。
故障注入：把 `getSessionFactory` 换成会抛的替身（**不改生产代码**）。

| 面 | 实测 |
|---|---|
| **生成** | `execute_read_only` 抛 `TableAclUnavailable`（受控失败 503 类）；**0 行**；适配器 `_engine` 仍为 `None` ⇒ **未建立业务连接**（补上 C06 此前没有的「无数据」断言） |
| **重排** | 资产授权读失败 ⇒ 召回层**必须披露** `tableAclSkipped=acl_unavailable`；同一故障下执行层 `assertTablesAllowed` **仍拒绝** ⇒ 受限**数据**不进入重排结果 |
| **导出** | `recheckExportDelivery` **此前零覆盖**，本轮补四条：权威源不可用 ⇒ `TableAclUnavailable`（不交付字节）；引用解析不出 ⇒ `TableAclUnavailable`（不交付）；授权已撤 ⇒ `TableAccessDenied`（不交付）；授权有效 ⇒ 放行（对照） |

⚠️ **口径留痕（不改，只登记）**：召回层是**纵深第二层**（fail-open + 披露），**不是**安全边界 ——
权限系统异常时它**不**收窄候选类 ⇒ 未授权类的 `source_table` **可能**进入 LLM 上下文。
这是**既有设计口径**（`recall_datasource_filter` 的 docstring 明写），
改动它属召回层口径（D03/D04 范围），**不在本包**。本包只登记该残留面：
受限**数据**（行/列值）在任何情况下都进不了生成与重排结果。

## 6. 并发假红记录（如实登记）

本机曾出现一次 `p007-p008-regression` **exit=3**（pytest-timeout >600s，1 failed / 3 passed / 1 error）。
根因：同时跑了两条 pytest（另一条是回退演练），二者争用**同一个**测试库
`qa_metadata_test_v13d01` 的 TRUNCATE ⇒ 互锁。
**该次不是真实失败**：单独**串行**复跑 **exit=0（20 passed）**。
教训（与既有记录一致）：**同机只允许一个包跑 pytest**；假红先查并发。
本记录同时说明：本包所有**最终**结论均取自串行执行。

## 7. 覆盖与其它检查

| 检查 | 结果 |
|---|---|
| `ruff check`（本包 5 个新文件） | **All checks passed** |
| `git diff --check` | exit 0（CSV 用 `lineterminator="\n"`，无行尾空白） |
| 迁移 | **无**（`alembic versions/` 未动） |
| 覆盖率门槛 | 本包为**新增测试**，未改生产代码 ⇒ 不引入新覆盖率缺口；全量 80% 门禁由 CI 分片给出（本包未 push） |

## 8. 未执行 / 待外部条件（不得以空报表充数）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| Oracle 真实执行（行/列） | 本机无实例（1521 未监听）；业务源只读 | `dialect-execution.csv` 的 `rerunCommand` 列（需实例凭据） |
| 生产调度身份核对（真实数） | 生产数**未知**；需维护窗口 + 只读连接 | `production-schedule-identity-steps.md` §1–§3 |
| 生产补录写操作 | 需审批 + 备份，不在 P0-01 范围 | `p0_01_schedule_identity_audit apply --i-understand`（审批后） |
| 生产灰度 / 流量切换 | 本包只做隔离演练 | 门槛：生产 `byActive.active.pending == 0` 且有可复核证据 |
| CI 全量门禁与覆盖率 | 本包未 push | 合并后 CI 跑 |
| 「同名异 owner 的物理存在表被拒」在 **MySQL** 上的证明 | 演示库无同名表 | 需一个含同名跨 schema 表的 MySQL 实例（PostgreSQL 侧已成立） |

## 9. CI 复跑修复（2026-12-16 晚，PR #223 CI 两条红）

PR #223 首轮 CI 两条红，均**本包新文件**的问题，已修：

| CI 失败 | 根因 | 修法 |
|---|---|---|
| `unit shard 3`：`test_no_script_hardcodes_production_account` 报 `scripts/p0_01_schedule_identity_drill.py:['ZJTH']` | 演练脚本里造隔离数据源时写了**生产连接账号**作占位 | 改非生产占位 `drill_account`（该数据源是隔离副本里的假行，永不会被连）；并加注释说明为何不得用生产账号 |
| `integration shard 0`：`test_p0_01_v13_dialect_execution.py::test_v13_02_dialect_compile_and_execution_ledger` ⇒ `ConnectionRefusedError 127.0.0.1:3306` | **CI 没有 qa-mysql-demo 服务** ⇒ MySQL 真实执行用例直接连失败（本地有 MySQL 所以本地绿） | `_mysqlWorld` 先探活（`adapter.test()`）：不可达 ⇒ `adapter=None` ⇒ 台账该方言「只跑编译、执行列 `not_executed` + 原因 + **复跑命令 `MYSQL_RERUN`**」（不填零、不造假）；`test_v13_02_mysql_real_execution_or_skip_with_reason` 加 `world.adapter is None` 的显式 `pytest.skip`（写清原因与复跑命令） |

修复后本地实测（专用库 `qa_metadata_test_v13d01`）：

| 命令 | 结果 |
|---|---|
| `pytest test_no_production_host_in_tests.py test_p0_01_v13_scope_proof.py test_p0_01_v13_dialect_execution.py test_p0_01_v13_failure_isolation.py -q -p no:randomly` | **27 passed** |
| `V13_MYSQL_PORT=3999`（模拟 CI 无 MySQL）跑 dialect 套件 | **2 passed, 1 skipped**（skip 原因写明 + 复跑命令） |
| 可达（本地 MySQL 3306）跑 dialect 套件 | **3 passed** |
