# Q4-B05 → B06　预检表与运行参数（只读环境准备）

候选 SHA：`84167252972da724d04ee12684adc4aa5e906a82`（分支 `feat/q4-b05-three-db-semantic`）
日期：2026-12-31 ｜ 性质：**准备与核对**（准备完成**不计**正式成绩）

---

## 1　三库 × 15 例：授权与可达性总表（**唯一权威口径**）

| 库 | 15 例编号 | 目标实例（已登记 / 候选） | 网络可达 | 账号只读性（实测） | **是否已获准** | 缺什么 | 谁能解 |
|---|---|---|---|---|---|---|---|
| **PostgreSQL** | PG-01…PG-15 | `localhost:5434/qa_metadata_test_q4b05`（本包专用隔离库，alembic 0235） | OPEN | `qa_user` = **superuser**（唯一可登录角色）→ **非只读账号**；但**隔离测试库**，可写（本包已用它做 INT-06 装载复现） | **部分获准**：作为**隔离测试库**可跑（**本包已实跑 15/15 与参照相等**）；作为**正式参照源**待书面确认 | ①`qa_readonly` 账号不存在（两侧 PG 都无）；②「共享 5433/qa_business 可否作正式参照源」无书面确认（`B4/B05-PG`） | ①DBA（按 `scripts/db-readonly-account-setup.sql` 开只读账号）；②业务负责人 + 发布负责人（`B4/B05-PG` 口径确认） |
| **PostgreSQL**（正式参照源候选） | 同上 | `localhost:5433/qa_business`（dev/prod 同库，**只读**） | OPEN | `qa_user` = superuser → 非只读账号 | **待验**（`B4/B05-PG`，待补） | 该库是「数据质量缺陷触发集」（19/14/5 行，故意含 NULL/零值/重复/孤儿），**不是** INT-06 15 场景夹具 ⇒ 语义口径需书面界定 | 业务负责人 + 发布负责人 |
| **Oracle** | ORA-01…ORA-15 | `192.168.205.70:1521/X3V71ORA`（THBI，19c，生产业务库） | **OPEN**（服务层活，ORA-01017） | `THBI` = **DBA 角色 + UNLIMITED TABLESPACE** → **完全不是只读** | **未获准**（`B4/B05-ORA`，硬阻断） | ①非获准隔离实例（是生产业务库，226 表）；②`INT06`/`INT06_OTHER` owner 不存在；③无只读账号 | **DBA**（提供获准隔离实例 + 只读/装载账号 + owner）+ **发布负责人**（裁 Oracle 11g 适用性） |
| **Oracle** | 同上 | `10.179.1.81:1522/ORCLPDB`（LQ-Supply，12c+） | **CLOSED / 服务层超时** | — | **未获准** | 网络不可达，探测账号都连不上 | DBA / 网络 |
| **MySQL** | MY-01…MY-15 | `10.10.101.55:3306/srm_company_taihong`（SRM-TH-01，8.0.34，生产业务库） | **OPEN** | `mdm_sync` = **USAGE + 单库 SELECT**（实测：global 仅 USAGE、schema 仅 SELECT、无存储过程执行权）⇒ **账号本身只读** | **未获准**（`B4/B05-MYSQL`，硬阻断） | ①非获准隔离实例；②**无 `int06`/`int06_other` 库** ⇒ 夹具无处装载；③只读账号无 CREATE/DROP ⇒ `--load` 跑不了 | **DBA**（开只读最小权限账号 + 获准隔离实例与 `int06`/`int06_other` 库/owner） |
| **MySQL** | 同上 | `127.0.0.1:3306/wms_demo`（本地 demo，8.0.46） | OPEN | `qa_readonly` **存在且确为只读**（GRANT 仅 SELECT on `wms_demo`）但**口令未随包交付**；`harness_user` = ALL PRIVILEGES（非只读） | **未获准**（`B4/B05-MYSQL`；D01 已记「口令未交付 ⇒ 连通性待验」） | ①`qa_readonly` 口令未交付；②demo 库无 `int06*`；③demo 不得代替 R19 获准实例 | **DBA**（注入 `D01_MYSQL_RO_PASSWORD` 等价口令或新开获准账号）+ 安全负责人（明确「仅连通性练习、不得代替 R19」） |
| **MySQL** | 同上 | `127.0.0.1:1521` 本机 Oracle | **CLOSED** | — | 未获准 | 无实例 | DBA |

> **「已获准」= 0/3 库。** PG 有**隔离库可跑**的实跑证据（15/15），但
> **正式参照源口径未书面确认**；Oracle / MySQL **两库皆硬阻断**。
> ⇒ **B06 正式 45 例在当前授权下只能出 15/45（PG 腿），另 30 例必须记 BLOCKED，不得代签、不得用 mock 或 PG 结果替代。**

## 2　只读环境准备清单（**每项标注是否已获准**；未获准项不伪造连接串）

| 项 | 需要什么 | 现状（实测） | **已获准？** | 谁能解 |
|---|---|---|---|---|
| PG-只读账号 | `qa_readonly`（或等价）只读角色 | **5433 / 5434 均不存在**该角色；唯一可登录角色 `qa_user` 是 superuser | ❌ | DBA（`scripts/db-readonly-account-setup.sql` PG 段；应用层不自动执行） |
| PG-连接串 | `postgresql://<ro_user>:<pwd>@localhost:5434/<db>` | **待验**（待只读账号开通后才成立） | ❌ | DBA |
| PG-库名 | 隔离库 `qa_metadata_test_*`（本包用 `qa_metadata_test_q4b05`） | ✅ 存在，alembic `0235`，public 187 表 | ⚠️ 仅作**隔离测试库**可用 | 环境方（给 B06 分配独占隔离库） |
| PG-表清单 | INT-06 夹具：`int06.dwd_purchase_order_dtl`（18 行）、`int06.dwd_goods_receipt_dtl`（9 行）、`int06_other.*`（各 1 行） | ✅ 本包已装载并核对行数 | ⚠️ 仅隔离库 | 同上 |
| PG-正式参照源 | 共享 5433/qa_business 的 `business` 3 表 | ✅ 技术可读；语义口径**未确认** | ❌（`B4/B05-PG`） | 业务负责人 + 发布负责人 |
| ORA-只读账号 | 只读/装载账号（Oracle 侧还需 `INT06`/`INT06_OTHER` owner） | 无；现 `THBI` 持 DBA 角色 | ❌ | DBA |
| ORA-连接串 | `oracledb://<ro_user>:<pwd>@<host>:1521/?service_name=<svc>` | **不写**（未获准，不伪造） | ❌ | DBA |
| ORA-库名/owner | `INT06` + `INT06_OTHER` | 不存在 | ❌ | DBA（预建 owner） |
| ORA-版本裁定 | 12c+（`OFFSET m ROWS FETCH FIRST n ROWS ONLY`；11g **不适用**分页 4 场景） | 未裁定 | ❌ | 发布负责人（见 R19 `oracle-11g-not-applicable.md`） |
| MYSQL-只读账号 | 只读最小权限账号（`SELECT` only） | `mdm_sync`（SRM-TH-01）**实测确为只读**；demo `qa_readonly` 存在但口令未交付 | ⚠️ 账号只读性成立，**但实例未获准** | DBA（正式获准实例上的只读账号） |
| MYSQL-连接串 | `mysql://<ro_user>:<pwd>@<host>:3306/int06` | **不写**（未获准） | ❌ | DBA |
| MYSQL-库名 | `int06` + `int06_other` | 三个候选实例**均无** | ❌ | DBA |
| MYSQL-版本 | 8.0.34（SRM-TH-01）/ 8.0.46（demo）；R19 要求 8.0.19+（`LIMIT` 稳定） | 已登记 | — | — |
| 300 题批准语义集 | CSV：`questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus` | **空集**（仓库内无 300 题批准集；脚本实跑 exit 3 / 结论 unknown） | ❌（`A-07`） | **A5 + 业务负责人** |

## 3　三库语义一致性口径（正式验收「要比什么」）

**比的是「同一语义在三库的归一化摘要」，不是比原始表、比行数。**

| 层 | 规则 | 出处 |
|---|---|---|
| L1 数据 | **同一份方言中立快照**（`app/tests/int06/snapshot.py`）：订单 18 行 / 收货 9 行 / 影子异 owner 各 1 行；固定业务日 `2026-12-14`、时区 `Asia/Shanghai`、单位「件」 | `handover-int06.md` §2–§3 |
| L2 SQL | **同一份生产 builder**（`buildControlledSummarySql` / `buildControlledCountSql` / `buildControlledLinesSql`）按方言生成 ⇒ **只有方言碎片不同，差异只可能来自数据库** | `app/tests/int06/scenarios.py` 模块 docstring |
| L3 归一化列 | 汇总 9 列（`UNIT,OPEN_LINES,OPEN_QTY,OVERDUE_LINES,OVERDUE_QTY,NORMAL_OPEN_LINES,NORMAL_OPEN_QTY,MISSING_DATE_LINES,EXCLUDED_ROWS`）；明细 13 列（`PO_NO,PO_LINE_NO,ORG_CODE,ITEM_CODE,SUPPLIER_CODE,UNIT,ORDERED_QTY,RECEIVED_QTY,OPEN_QTY,EXPECTED_DATE,OVERDUE_DAYS,LINE_STATUS,ORDER_AMT`）；时刻 3 列（`PO_NO,ORDER_TS,PROMISE_TS`） | `scenarios.py:28-59` |
| L4 类型映射 | 规范类型 → 三库物理类型（`text/int/decimal(14,2)/date/timestamp_tz`）。**同一列物理类型不同允许，语义必须一致**；⚠️ MySQL 无时区类型 ⇒ 存 UTC 朴素时间，归一化按 UTC 解读 | `ddl.py:44-70` |
| L5 分页 | PG/MySQL：`LIMIT n OFFSET m`；Oracle 12c+：`OFFSET m ROWS FETCH FIRST n ROWS ONLY`（**偏移必须在前**，否则 ORA-00907）；**Oracle 11g 4 个分页场景不适用** | `app/services/procurement_query_utils.py:354-373` |
| L6 比对 | 逐场景摘要 digest 与 `pg-reference-digests.json` **逐项相等**；任一不等 ⇒ 归因到该库/该方言。PG 参照 15 个 digest 已在本候选实跑复现（15/15 相等） | `pg-reference-digests.json`；本包 evidence/03 §2 |
| L7 覆盖点 | 15 场景覆盖 C01/C02/C03/C04/C09；业务语义（汇总/计数/逾期）、方言（三种）、时间（时区归一/月末/午夜）、空值（空分母/缺日期）、精度（`10.554`/`0.054`/`-10` 冲销）、分页（同值并列排序）、权限（同名异 owner 不串入真值） | `scenarios.py:171-324` |

## 4　现在能比多少，差额在哪

| 口径 | 现在 | 差额 | 责任 |
|---|---|---|---|
| 三库 45 例 | **15/45**（仅 PG 腿，本包实跑 15/15 相等） | **30/45 缺**（Oracle 15 + MySQL 15），根因 = 无获准隔离实例 + 无只读/装载账号 + 无 `int06`/`INT06_OTHER` owner/库 | DBA + 发布负责人（Oracle 11g 裁定） |
| 300 题语义识别率 | **0**（分母 `unknown`，脚本 exit 3） | **300/300 缺**（批准语义集空集） | A5 + 业务负责人（`A-07`） |
| G3 判定 | **不可判**（三库不全 + 300 题空 ⇒ 语义 ≥95% 无分母） | — | A 汇总 / B / D 验工具网关 |

**⚠️ 不得做的三件事**（与任务书「验收与负面用例」一致）：
① 不得以 PG 单库结果冒充三库等价；② 不得以 `--dry-run` 编译级冒充运行通过；
③ 不得以 R19 的合成样例（`deliverables/synthetic/**`，6 行）冒充 300 题批准集。

## 5　B06 正式运行参数（**待授权后按此执行**；本包不执行）

```bash
cd backend
# PG（隔离库；本包已验证可跑，exit 0 / 15 match）
INT06_DIALECT=postgresql \
INT06_DSN='postgresql://<user>:<pwd>@localhost:5434/<隔离库>' \
.venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv <out>/int06_pg.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json

# Oracle 12c+（owner INT06/INT06_OTHER 由 DBA 预建）
INT06_DIALECT=oracle \
INT06_DSN='oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc>' \
.venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv <out>/int06_oracle.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json

# MySQL（库 int06 / int06_other；不得用 wms_demo 演示源代替）
INT06_DIALECT=mysql \
INT06_DSN='mysql://<user>:<pwd>@<host>:3306/int06' \
.venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv <out>/int06_mysql.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json

# 300 题语义识别率（A5/业务负责人交付批准语义集后）
.venv/bin/python scripts/int06_semantic_accuracy.py \
  --semantic-set <批准语义集.csv> \
  --emit-csv <out>/semantic-accuracy.csv
```

**输出检查方法**
- `int06_crossdb_drill.py` 退出码：`0` = 全部 match；`1` = 有不一致**或**执行失败（含不可达）；`2` = 配置错误（缺 DSN / 未知方言 / 参照文件不存在）。
  ⇒ **不可达也退 1，但无 CSV 产出** ⇒ B06 须同时核对「CSV 是否存在」，不能只看退出码。
- `int06_semantic_accuracy.py` 退出码：`0` = 达标（≥95%）；`1` = 未达标；`2` = 输入/配置错误（整表拒收）；`3` = 分母 `unknown`。
  ⇒ **`3` 绝不可记为「0 分」或「通过」**。
- 逐场景核对：`<out>/int06_<dialect>.csv` 的 `status` 列应 15 行全为 `match`；任一 `mismatch` ⇒ 归因到该库/该方言。
- 300 题侧：`<out>/semantic-accuracy.csv` 的 9 行 summary 的 `denominator` 必须**非 `unknown`** 才进入分母统计。
- **45 例与 300 题分开统计**（任务书原包验收补充 §2、§3；B06 §3.1）—— 不得合并成一个「语义准确率」。
- 记录每库的**版本、SQL 方言、字段映射、同语义结果、错误、拒绝、注册/模型版本**（B06 §继承的正式执行要求 2）。
