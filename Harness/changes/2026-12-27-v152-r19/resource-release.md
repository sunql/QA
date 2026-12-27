# R19 · 资源释放记录（Oracle / MySQL 两库临时资源 + 本地快照）

- **日期**：2026-12-27
- **代码提交**：`560978b5`（基线 `fe2fe77e`）
- **范围**：R19.T07 —— 释放两库临时账号、临时库与本地快照，记录回收前后核查

## 1. 结论（先说事实）

| 项 | 本轮实况 |
|---|---|
| DBA 获准隔离实例 | **未提供**（未申请/未获得）⇒ Oracle / MySQL 两腿未进入装载/执行阶段 |
| 两库临时账号 | **未创建**（无 DBA 授权，未连接实例执行任何 `CREATE USER`/授权语句） |
| 两库临时库 / schema / owner | **未创建**（未执行 `--load`；无 `INT06`/`INT06_OTHER` owner 数据，无 MySQL `int06`/`int06_other` 库） |
| 本地快照 | **未生成本地持久快照**；单测用 `tmp_path` 临时目录自动清理；归档内仅保留**证据文件**与**明确标注的合成样例** |
| 测试库残留 | `qa_metadata_test_v152_r19` 仅 `public` schema，无 `int06`/`int06_other` schema/表残留（集成套件自清理） |
| 结论 | **无两库资源可回收**；无残留 owner 数据；原 15 场景与 PG 参照不变（integration 15 passed） |

## 2. 回收前 / 后核查（逐条命令与实测输出）

| # | 核查项 | 命令（脱敏） | 回收前 / 本次实测 | 回收后 / 复测 | 结论 |
|---|---|---|---|---|---|
| 1 | Oracle 监听 | `lsof -nP -iTCP:1521 -sTCP:LISTEN` | 无输出（无监听） | 同左 | 无 Oracle 实例；无残留连接/资源 |
| 2 | Oracle 连接 | `INT06_DIALECT=oracle … scripts/int06_crossdb_drill.py --load --emit-csv /tmp/r19_int06_oracle.csv --compare …` | `DPY-6005 … Connection refused`，exit 1，无 CSV | 同左（`deliverables/oracle-connect-failure.txt`） | 连接被拒；未产生 owner 数据 |
| 3 | MySQL 演示库 | 只读 `SELECT VERSION(); SHOW DATABASES;` @ `127.0.0.1:3306`（凭据不落盘） | `8.0.46`；库：`asset_demo, information_schema, mysql, performance_schema, srm, sys, wms_demo`；**无 `int06`/`int06_other`** | 同左（`deliverables/mysql-demo-probe.txt`） | 非获准实例；未装载、无残留 owner 数据 |
| 4 | PG 隔离测试库 | `information_schema.schemata` / `.tables`（5434 `qa_metadata_test_v152_r19`） | schemas `['public']`；`int06` 表 `[]` | 同左 | 无 int06 残留 schema/表 |
| 5 | 生产库 5433 | **未连接**（仅 `lsof` 观察到端口监听） | — | — | 红线未触碰 |
| 6 | 本地快照/临时文件 | `/tmp/r19_int06_oracle.csv` 等 | 不存在（Oracle 失败无产物） | 无 | 无残留 |
| 7 | 临时账号 | 未执行任何 DBA/建号语句 | — | — | 无临时账号需回收（未申请） |
| 8 | 原 15 场景 / PG 参照 | `pytest -q app/tests/integration/test_v15_int_06_crossdb_snapshot.py` | **15 passed**（exit 0） | 同左 | 原对照逻辑与参照未变 |
| 9 | 语义度量脚本产物 | 归档 `semantic-accuracy.csv`、`deliverables/**` | 有意保留的证据文件（非临时资源） | 同左 | 保留证据，无临时快照 |

## 3. 两库实例到位后的回收步骤（复跑时执行，本轮未执行）

1. **回收前**：记录 DBA 分配的临时账号、库/schema/owner（`INT06`/`INT06_OTHER` 或 `int06`/`int06_other`）及授权范围；确认实例为获准隔离实例且非生产。
2. **演练**：仅对隔离实例执行 `int06_crossdb_drill.py --load …`（自动 DROP/重建自有表）；业务源只读。
3. **回收**：按 DBA 流程撤销临时账号授权/删除临时账号；DROP 演练 schema/库（`INT06`/`INT06_OTHER`、`int06`/`int06_other`）；确认无残留 owner 对象。
4. **回收后核查**：同一 DSN 复跑连接应被拒（或账号不存在）；`SHOW DATABASES` / `info_schema` 无 `int06*` 对象；记录回收前后输出与脱敏证据。
5. **复跑条件（T04/T05）**：
   - Oracle：DBA 提供获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner；`INT06_DIALECT=oracle INT06_DSN=oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc> python scripts/int06_crossdb_drill.py --load --emit-csv /tmp/int06_oracle.csv --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json`（期望 exit 0、15 场景全部 `match`；并验证 Δ-04 提交修复在 MySQL 实机生效：装载后读回 15 行）。
   - MySQL：同上，DSN `mysql://<user>:<pwd>@<host>:3306/int06`；不得用演示源 `wms_demo` 代替。
   - 责任人：DBA / 业务负责人（供实例与账号）；B3（复跑与回填）。
