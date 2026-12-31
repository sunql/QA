# Q4-B05 · summary ｜ 三库语义集与只读环境准备

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B05_三库语义集与只读环境准备.md`
> 候选 SHA：`84167252972da724d04ee12684adc4aa5e906a82`（分支 `feat/q4-b05-three-db-semantic`，基点 = 派单时 main）
> 日期：2026-12-31 ｜ 性质：**准备与核对 —— 准备完成不计正式成绩**（正式 45 例 + 300 题属 **Q4-B06** / W4）
> **状态：DONE_WITH_CONCERNS** —— 六件套 + 四份 evidence + B06 预检表齐备；PG 腿 15/15 **实跑复现**；
> 但 **三库「已获准」= 0/3**，Oracle/MySQL 硬阻断、300 题空集 ⇒ **正式 45 例与 300 题均不可判**。
> 本包**不代签、不发布、不合并、不推 main、不开 PR**；`B4/B05-*` 全部保持「未获准 / 待验」。

---

## 1　一句话结论

**三库里只有 PostgreSQL 有一条可复现的实跑证据**（隔离库上 INT-06 PG 腿 15/15 场景摘要与参照逐项相等）；
**Oracle / MySQL 两库的 15 例全部 `not_executed`**（缺获准隔离实例、缺夹具库/owner、缺装载账号），
**300 题批准语义集为空（唯一题数 = 0，脚本 exit 3 / 结论 `unknown`）**
⇒ **正式 45 例现在只能出 15/45（PG 腿），300 题分母 `unknown`，G3（300 题 + 三库各 15 + 语义 ≥95%）不可判**；
且**「已获准可用」= 0/3 库** —— 端口通、服务层活、平台已登记、账号只读**四者都 ≠ 已获准**。

---

## 2　逐项验收登记（任务书 §6 / 根目录 05 表模板）

表列：`任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件`

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| §2.1 三库端口可达性 | `84167252` | 无（纯网络层） | `nc -z -G 8` / socket 探针逐条判定 10 个端口 | **8 OPEN / 2 CLOSED**（CLOSED：`127.0.0.1:1521` refused、`10.179.1.81:1522` timeout） | `evidence/01` | **DONE**；与 D01 `evidence/03` 逐项一致；**端口通 ≠ 已获准** |
| §2.1 Oracle 服务层活性 | `84167252` | Oracle 19c / 12c+ | 无效占位凭据下应拿到**协议级**响应 | `192.168.205.70/X3V71ORA` → **ORA-01017**（服务活）；`10.179.1.81:1522` → **DPY-6005 timeout 12.0s**；`127.0.0.1:1521` → **Connection refused** | `evidence/01` 补充段 | **DONE**；**服务活 ≠ 已获准**（THBI 持 DBA 角色，严禁任何写入） |
| §2.1 MySQL 版本核对 | `84167252` | 8.0.34 / 8.0.46 | banner 版本应与 `data_source` 登记一致 | `10.10.101.55` → **8.0.34**（= #10 登记值）；`127.0.0.1` → **8.0.46**（= #9 登记值） | `evidence/01` 补充段 | **DONE**；两项本次接手独立复现一致 |
| §1 PG 参照库语义集现状 | `84167252` | PG 16.15（5433）/ `qa_business` | 逐表结构 + 行数 + 语义 | 3 表（`PORDER`/`PORDERQ`/`BPSUPPLIER`）、**19 / 14 / 5** 行、13 列；PK 2 个；**`PORDERQ` 无 PK 无索引**；全库无 CHECK 约束 | `evidence/02` §1–§4 | **DONE**；**不是** INT-06 夹具（见 §5.1 注） |
| §1 PG 参照库缺陷分布 | `84167252` | 同上 | 应与 seed 脚本设计意图对齐 | 孤儿供应商 5 / NULL qty 3 / 零值 1 / 重复 PONUM 1 / 孤儿 PONUM 5；日期全为 `2026-12-10`；`SUM(QTY)=120.0000`、`SUM(ORDERQTY)=1580.0000`、distinct 供应商 10 | `evidence/02` §5 | **DONE**；seed **docstring 的「20 行」「3 行 BPSNUM」是注释笔误**，以函数体/实测为准 |
| §2.2 脚本 `--help` | `84167252` | — | 参数与退出码语义齐备 | 两脚本 `--help` 均 exit 0；`int06_crossdb_drill.py` = `--dialect/--dsn/--dry-run/--load/--emit-csv/--compare`；`int06_semantic_accuracy.py` = `--semantic-set/--emit-csv`，退出码 0/1/2/3 | `evidence/03` §0 | **DONE** |
| §2.2 三方言 dry-run | `84167252` | — | 3 方言均可编译出执行计划 | oracle / mysql / postgresql 各 **exit 0**；owner 命名与类型映射齐备 | `evidence/03` §1 | **DONE**（**编译级 ≠ 运行通过**） |
| §2.2 最小预检（PG 腿） | `84167252` | 隔离库 `qa_metadata_test_q4b05` / INT-06 快照 18+9+1+1 | 15 场景 digest 应与 PG 参照**逐项相等** | **`场景数：15；与参照不一致：0`**，exit 0；产出 CSV 15 行 `status` 全 `match` | `evidence/03` §2–§4 | **DONE —— PG 腿在本候选实跑复现 15/15** |
| §2.2 负例 · 缺 DSN | `84167252` | — | exit 2、无产物 | `缺少 DSN：请用 --dsn 或环境变量 INT06_DSN 提供目标隔离实例` ⇒ **exit 2** | `evidence/03` §5 N1 | **DONE** |
| §2.2 负例 · 未知方言 | `84167252` | — | exit 2 | `配置错误：未知方言：sqlite（允许：oracle, mysql, postgresql）` ⇒ **exit 2** | §5 N2 | **DONE** |
| §2.2 负例 · Oracle 不可达 | `84167252` | — | exit 1、**无 CSV** | `DPY-6005 … Connection refused` ⇒ **exit 1**；目标 CSV → **No such file** | §5 N3 | **DONE**；B06 须同时核对产物存在性 |
| §2.2 负例 · 参照文件不存在 | `84167252` | — | exit 2 | `参照摘要文件不存在：…` ⇒ **exit 2** | §5 N4 | **DONE** |
| §原包 §3 300 题唯一题数 | `84167252` | 确认语义集（空） | 分母应 `unknown`、exit 3 | **exit 3**；denominator/recognized/correct/accuracy **全 unknown**（9 行 summary 逐行可核）；**唯一题数 = 0** | `evidence/03` §6 | **DONE（盘点）**；集合本身仍缺（A5 + 业务负责人） |
| §只读身份 · MySQL SRM-TH-01 | `84167252` | `mdm_sync` @ 8.0.34 | 核 global/schema/table 三层授权 | global **仅 USAGE**；schema **仅 SELECT on srm_company_taihong**；table priv 空；routines 0；可见库 3 个、226 表 | `evidence/04` §2.1 | **DONE**；**修正 D01 表述**（该账号**确为只读**），但阻断点在**实例性质 / 夹具库 / 装载权** |
| §只读身份 · Oracle THBI | `84167252` | `THBI` @ 19.29.0.0.0 | 核系统权限与角色 | SYS PRIVS = `['ALTER SESSION','UNLIMITED TABLESPACE']`；ROLES = `['CONNECT','DBA']`；user_tables 226 | `evidence/04` §2.2 | **DONE**；**DBA 角色 ⇒ 绝非只读，严禁任何写入** |
| §只读身份 · Oracle LQ-Supply | `84167252` | 12c+ | 服务层应可达 | **DPY-6005 timeout 12.0s** ⇒ 服务层不可达 | `evidence/04` §2.3 | **DONE**（不可达） |
| §只读身份 · MySQL 本地 demo | `84167252` | 8.0.46 | 核 `qa_readonly` 存在性与授权 | `qa_readonly` **存在且确为只读**（GRANT 仅 SELECT on `wms_demo`）；`harness_user` = ALL PRIVILEGES（非只读）；**口令未交付** ⇒ 用仓库已发布凭据试连 **3 次全部 1045 Access denied** | `evidence/04` §2.4 | **DONE**；只读账号**连通性待验**（DBA 注入口令） |
| §只读身份 · PG 两侧 | `84167252` | PG 16.14（5434）/ 16.15（5433） | 应存在只读角色 | 5433 / 5434 **均只有 `qa_user`（superuser、canlogin）**，**无 `qa_readonly`** | `evidence/04` §3 | **DONE**；PG 侧只读账号**同样缺件**（DBA） |
| §5433 只读核对 | `84167252` | alembic `0235` | 应与 Q4-B02 结论一致 | `alembic_version=0235`；public **193** 表；`business_object` **10**（`published_release_id` 非空 **0**）；`semantic_release` **9**（ACTIVE 3 / ARCHIVED 3 / DRAFT 2 / VALIDATED 1）；`business_object_release_publication` **0** | `evidence/04` §4 | **DONE**；与 B02 **逐字一致**；10 个对象 `publishStatus` **全部「未知」** |
| §注册目录现状（300 题侧） | `84167252` | — | 登记目录可供 300 题关联 | `llm_config` 7 / **4 active**（`deepseek-chat` / `Qwen3.8-27B-4bit` / `MiniMax-M3` / `Qwen4-35B-A3B-4bit`）；`agent_definition` **16 全 active**；`ontology_class` 249；`ontology_property` 10405；`ontology_metric` 12；`kpi_catalog` 12；`data_domain` 5；`business_rule_set` **0** | `evidence/04` §5 | **DONE**；⚠️ 4 个 active 端点**无获准登记**（`B6/D03-MODEL`）；`business_rule_set` 0 ⇒ 规则链不可执行 |

**「本行是否计入正式成绩」**：以上 19 条**全部为准备与核对项**。
按任务书 §3「逐项给出准备状态与证据，缺口有责任人；**准备完成不计正式成绩**」——
**本包不产生任何正式成绩**；45 例与 300 题的计分在 **Q4-B06**。

---

## 3　三库各自的「已获准 / 未获准」状态

### 3.1 先固定四层口径（否则「通」会被读成「获准」）

| 层 | 判定内容 | 判据 |
|---|---|---|
| **L1 端口通** | TCP 握手成功 | socket 探针 |
| **L2 服务层活** | 完成协议握手并返回**协议级**响应（Oracle `ORA-01017` / MySQL banner） | `oracledb.connect` / socket banner |
| **L3 账号只读** | 实测该账号**没有**写权限（global / schema / table 三层） | `SHOW GRANTS` / `information_schema` / `user_sys_privs` |
| **L4 正式获准** | **DBA / 业务负责人 / 发布负责人书面批准**（实例性质 + 只读账号 + 可见表 + 有效期） | 审批清单 `B4/B05-*` |

⇒ **L1/L2/L3 全部通过，也只是「技术上可以试」，不等于 L4。**

### 3.2 逐库状态（**权威口径**；`deliverables/b06-precheck-table.md` §1 有同义表述）

| 库 | 候选实例 | L1 端口 | L2 服务 | L3 账号只读 | **L4 正式获准** | 本包实跑 |
|---|---|---|---|---|---|---|
| **PostgreSQL** | `localhost:5434/qa_metadata_test_q4b05`（**本包专用隔离库**） | ✅ | ✅ | ❌（唯一可登录角色 `qa_user` 是 **superuser**） | ❌（隔离测试库，非业务书面批准） | ✅ **15/15 相等，exit 0** |
| **PostgreSQL**（正式参照源候选） | `localhost:5433/qa_business`（dev/prod 同库） | ✅ | ✅ | ❌（同上 superuser；本包**以只读方式使用**） | ❌ **待验 `B4/B05-PG`** | ✅ 只读核对（19/14/5） |
| **Oracle** | `192.168.205.70:1521/X3V71ORA`（THBI，19c，生产业务库） | ✅ | ✅（ORA-01017） | ❌ **DBA 角色** | ❌ **未获准，硬阻断 `B4/B05-ORA`** | ❌ 15 例 `not_executed` |
| **Oracle** | `10.179.1.81:1522/ORCLPDB`（LQ-Supply，12c+） | ❌ 超时 | ❌ | — | ❌ 未获准（网络不可达） | ❌ |
| **MySQL** | `10.10.101.55:3306/srm_company_taihong`（SRM-TH-01，8.0.34，生产业务库） | ✅ | ✅ 8.0.34 | ✅ **账号实测只读**（仅 USAGE + 单库 SELECT） | ❌ **未获准，硬阻断 `B4/B05-MYSQL`** | ❌ 15 例 `not_executed` |
| **MySQL** | `127.0.0.1:3306/wms_demo`（本地 demo，8.0.46） | ✅ | ✅ 8.0.46 | ✅（`qa_readonly` 仅 SELECT，**口令未交付**） | ❌ 未获准（口令待验） | ❌ |
| **MySQL** | `127.0.0.1:1521`（本机 Oracle） | ❌ refused | ❌ | — | ❌ 无实例 | ❌ |

### 3.3 结论三条（**不合并、不折中**）

1. **「已获准可用」= 0 / 3 库。** PG 拿到的是**隔离库可跑**的实跑证据（15/15），
   **不是**「正式参照源」获批；Oracle 与 MySQL **两库皆硬阻断**。
2. **Oracle 的阻断是账号级 + 实例级的双重阻断**：`THBI` 持 **DBA 角色**（可建/改/删任意对象）
   ⇒ 在任何情况下**不得**对其执行装载/写入；本包只跑了 **4 条只读元数据 SELECT**。
3. **MySQL 的阻断不在账号权限**：两个候选实例上的账号**实测确为只读**（`mdm_sync` 仅单库 SELECT；
   demo `qa_readonly` 仅 SELECT）⇒ 阻断点是 **① 实例不是获准隔离夹具实例**
   **② 三个候选实例均无 `int06`/`int06_other` 库（夹具无处装载）**
   **③ 只读账号无 CREATE/DROP ⇒ `--load` 物理上跑不了**。
   ⇒ 这一条**修正 D01 交接件**的「`mdm_sync` 非只读」表述，但**不降低**硬阻断等级，
   只是把 DBA 的交付项说得更准。

### 3.4 与派单口径的差异登记（如实）

派单正文写「Oracle / MySQL 侧**账号非只读**」。按本包实测，**该表述不准确**：
Oracle `THBI` **确非只读**（DBA 角色）；但 MySQL 两侧账号**实测确为只读**。
⇒ 派单原文与实测的差异在此登记，**以实测为准**，不擅自改派单文件。

---

## 4　只读环境准备清单

### 4.1 清单（**每项标注是否已获准；未获准项不伪造连接串**）

| 项 | 需要什么 | 现状（实测） | **已获准？** | 谁能解 |
|---|---|---|---|---|
| PG · 只读账号 | `qa_readonly`（或等价）只读角色 | **5433 / 5434 均不存在**该角色；唯一可登录角色 `qa_user` 是 superuser | ❌ | **DBA**（`scripts/db-readonly-account-setup.sql` PG 段；应用层不自动执行） |
| PG · 连接串 | `postgresql://<ro_user>:<pwd>@localhost:5434/<db>` | **待验**（待只读账号开通后才成立） | ❌ | DBA |
| PG · 库名 | 隔离库 `qa_metadata_test_*`（本包 `qa_metadata_test_q4b05`） | ✅ 存在，alembic `0235`，public **187** 表 | ⚠️ 仅作**隔离测试库**可用 | 环境方（给 B06 分配独占隔离库） |
| PG · 表清单 | INT-06 夹具：`int06.dwd_purchase_order_dtl`（18）、`int06.dwd_goods_receipt_dtl`（9）、`int06_other.*`（各 1） | ✅ 本包已装载并核对行数 | ⚠️ 仅隔离库 | 同上 |
| PG · 正式参照源 | 共享 5433 `qa_business` 的 `business` 3 表 | ✅ 技术可读；语义口径**未确认** | ❌（`B4/B05-PG`） | **业务负责人 + 发布负责人** |
| ORA · 只读账号 | 只读/装载账号（另需 `INT06`/`INT06_OTHER` owner） | 无；现 `THBI` 持 DBA 角色 | ❌ | DBA |
| ORA · 连接串 | `oracledb://<ro_user>:<pwd>@<host>:1521/?service_name=<svc>` | **不写**（未获准，不伪造） | ❌ | DBA |
| ORA · 库名 / owner | `INT06` + `INT06_OTHER` | 不存在 | ❌ | DBA（预建 owner） |
| ORA · 版本裁定 | 12c+（`OFFSET m ROWS FETCH FIRST n ROWS ONLY`；**11g 不适用** 4 个分页场景） | 未裁定 | ❌ | **发布负责人**（R19 `oracle-11g-not-applicable.md`） |
| MYSQL · 只读账号 | 只读最小权限账号（`SELECT` only） | `mdm_sync`（SRM-TH-01）**实测确为只读**；demo `qa_readonly` 存在但**口令未交付** | ⚠️ **账号只读性成立，但实例未获准** | DBA（正式获准实例上的只读账号） |
| MYSQL · 连接串 | `mysql://<ro_user>:<pwd>@<host>:3306/int06` | **不写**（未获准） | ❌ | DBA |
| MYSQL · 库名 | `int06` + `int06_other` | 三个候选实例**均无** | ❌ | DBA |
| MYSQL · 版本 | 8.0.34（SRM-TH-01）/ 8.0.46（demo）；R19 要求 8.0.19+（`LIMIT` 稳定） | 已登记，banner 已核对 | — | — |
| 300 题批准语义集 | CSV：`questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus` | **空集**（仓库内无 300 题批准集；脚本实跑 **exit 3** / 结论 unknown） | ❌（`A-07` / `B4/B05-300`） | **A5 + 业务负责人** |

### 4.2 脱敏声明

- 全部连接串口令写 `<redacted>`；`data_source.password_encrypted` **只取前 6 位前缀与长度**，**未取明文**。
- **账号名保留**（`qa_user` / `THBI` / `mdm_sync` / `qa_readonly` / `harness_user` / `lc019999`）——
  账号名**是判据**（只读性、角色、是否 superuser），不是秘密。
- 平台登记的密文口令在探测时**仅在内存中解密使用**，未写入任何产物文件、未进证据日志。

---

## 5　三库语义一致性口径

### 5.1 正式验收要比什么（**比归一化摘要，不比原始表、不比行数、不比字符串**）

| 层 | 规则 | 出处 |
|---|---|---|
| **L1 数据** | **同一份方言中立快照**：订单 18 行 / 收货 9 行 / 影子异 owner 各 1 行；固定业务日 `2026-12-14`、时区 `Asia/Shanghai`、单位「件」 | `app/tests/int06/snapshot.py`；`handover-int06.md` §2–§3 |
| **L2 SQL** | **同一份生产 builder**（`buildControlledSummarySql` / `buildControlledCountSql` / `buildControlledLinesSql`）按方言生成 ⇒ **只有方言碎片不同，差异只可能来自数据库** | `app/tests/int06/scenarios.py` 顶部 docstring |
| **L3 归一化列** | 汇总 9 列 / 明细 13 列 / 时刻 3 列（固定顺序、固定类型） | `scenarios.py:28-59` |
| **L4 类型映射** | `text / int / decimal(14,2) / date / timestamp_tz` → 三库物理类型；**同一列物理类型不同允许，语义必须一致**；⚠️ MySQL 无时区类型 ⇒ 存 UTC 朴素时间，归一化按 UTC 解读 | `ddl.py:44-70` |
| **L5 分页** | PG/MySQL：`LIMIT n OFFSET m`；Oracle 12c+：`OFFSET m ROWS FETCH FIRST n ROWS ONLY`（**偏移必须在前**，否则 ORA-00907）；**Oracle 11g 的 4 个分页场景不适用** | `app/services/procurement_query_utils.py:354-373`；R19 `oracle-11g-not-applicable.md` |
| **L6 比对** | 逐场景摘要 digest 与 `pg-reference-digests.json` **逐项相等**；任一不等 ⇒ 归因到该库/该方言 | `pg-reference-digests.json`；本包 `evidence/03` §2 |
| **L7 覆盖点** | 15 场景覆盖：业务语义（汇总/计数/逾期）、方言（3 种）、时间（时区归一/月末/午夜）、空值（空分母/缺日期）、精度（`10.554`/`0.054`/`-10` 冲销）、分页（同值并列排序）、权限（同名异 owner 不串入真值） | `scenarios.py:171-324` |

⚠️ **必须分列的两个东西**（否则 B06 会误用）：

| | `qa_business.business`（共享 5433，只读核对用） | INT-06 夹具（隔离库 `int06` / `int06_other` schema） |
|---|---|---|
| 表 | `PORDER`(19) / `PORDERQ`(14) / `BPSUPPLIER`(5) | `dwd_purchase_order_dtl`(18) / `dwd_goods_receipt_dtl`(9) + 影子各 1 |
| 性质 | **数据质量缺陷触发集**（NULL / 零值 / 重复 PONUM / 孤儿引用） | **三库语义对照夹具**（真值锚点 D1–D7 + 边集 Z） |
| 能否当 15 场景夹具 | ❌ 不能（表名/列名/口径全不同） | ✅ 就是它 |

⇒ D01 交接件把 `qa_business` 称作「R19 的 PG 参照」在**技术可读**层成立，在**15 场景夹具**层**不成立**。

### 5.2 现在能比多少

| 口径 | 现在 | 差额 | 责任 |
|---|---:|---:|---|
| 三库 45 例 | **15/45**（仅 PG 腿，实跑 15/15 相等、exit 0） | **30/45 缺**（Oracle 15 + MySQL 15），根因 = 无获准隔离实例 + 无只读/装载账号 + 无 `int06`/`INT06_OTHER` owner/库 | **DBA** + **发布负责人**（Oracle 11g 裁定） |
| 300 题语义识别率 | **0**（分母 `unknown`，脚本 **exit 3**） | **300/300 缺**（批准语义集为空集） | **A5 + 业务负责人**（`A-07`） |
| G3 判定 | **不可判**（三库不全 + 300 题空 ⇒ 语义 ≥95% 无分母） | — | A 汇总 / B / D 验工具网关 |

### 5.3 差额在哪（逐库逐例的缺口定位）

| 库 | 15 例状态 | 具体缺什么 | 谁能解 |
|---|---|---|---|
| **PG** | ✅ 15/15 **已验**（digest 逐项相等） | 正式参照源口径**书面确认**（`B4/B05-PG`）；PG 侧**只读角色** | 业务负责人 + 发布负责人；DBA |
| **Oracle** | ❌ 0/15（`not_executed`） | 获准**隔离**实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner；**11g 适用性未裁定**（4 个分页场景悬空） | DBA + 发布负责人 |
| **MySQL** | ❌ 0/15（`not_executed`） | 获准**隔离**实例 + `int06`/`int06_other` 库 + 具备 CREATE/DROP 的**装载账号**（只读账号物理上跑不了 `--load`） | DBA + 安全负责人 |

### 5.4 不得做的三件事

① **不得**以 PG 单库结果冒充三库等价；
② **不得**以 `--dry-run` 编译级冒充运行通过；
③ **不得**以 R19 的 `deliverables/synthetic/**`（6 行合成样例）冒充 300 题批准集
（也**不得**用 40 题 FUSION 名册替代 —— 那是 A04/A05 的另一口径，`review_status` 全 candidate）。

---

## 6　未关问题清单（缺什么 / 谁能解 / 不解决的后果）

| # | 问题 | 缺什么 | 谁能解 | **不解决的后果** | 审批 ID |
|---|---|---|---|---|---|
| **W1** | Oracle 获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner | 获准实例（非生产业务库）、账号、owner | **DBA** + 发布负责人（11g 裁定） | Oracle 15 例永久 `not_executed` ⇒ **三库等价不可证、G3 不可判**；若误用 `THBI`（DBA 角色）装载 ⇒ **污染生产业务库** | `B4/B05-ORA` |
| **W2** | MySQL 获准隔离实例 + `int06`/`int06_other` 库 + 可装载账号 | 获准实例、两个库、CREATE/DROP 账号 | **DBA** + 安全负责人 | MySQL 15 例永久 `not_executed` ⇒ 同上 | `B4/B05-MYSQL` |
| **W3** | 本地 demo `qa_readonly` 口令（连通性） | 口令注入（`D01_MYSQL_RO_PASSWORD` 等价口径）或新开账号 | **DBA** | 只读口径**无法端到端演练**；⚠️ **仅连通性练习，不得代替 R19 获准实例** | `B4/B05-MYSQL` |
| **W4** | PG 参照源口径书面确认 | 可否作正式参照源、可见表、有效期、是否允许写夹具 | **业务负责人 + 发布负责人** | 正式参照源身份悬空 ⇒ B06 出分后**无法裁定「与谁相同」** | `B4/B05-PG` |
| **W5** | 300 题批准语义集 | 唯一题号 / 确认意图 / 独立真值 / 批准人 / 批准状态 | **A5 + 业务负责人** | 语义准确率分母恒 `unknown` ⇒ **≥95% 门槛永远无法判定**；`exit 3` **不得记为「0 分」或「通过」** | `A-07` / `B4/B05-300` |
| **W6** | PG 侧只读账号（5433 / 5434 均无 `qa_readonly`） | 只读角色开通 | **DBA** | 所有 PG 访问靠 superuser ⇒ **「只读」无库侧强制**，最小权限与审计不成立 | 新增观察 |
| **W7** | Oracle 11g 是否需支持 | 书面裁定 | **发布负责人** | 4 个分页场景口径悬空；若需支持 → 另开 `ROWNUM` 分页分支并补 11g 实机对照（**本包不做**） | R19 `oracle-11g-not-applicable` |
| **W8** | `llm_config` 4 个 active 端点的**获准登记** | 获准登记 | 环境方 + A 线 | 300 题关联模型时**无合法选择**；`business_rule_set` 0 行 ⇒ **规则链不可执行** | `B6/D03-MODEL` / `B6/D03-RULES` |
| **W9** | 02 台账 `Q4-B05` 行状态更新 | 台账编辑动作 | **主控 / D10**（本包按派单指令**只提交本包产物目录**，未改 `docs/1230/02_*.csv`） | 台账仍显示「待核对」，与本包结论不同步 | — |

---

## 7　已发现的口径矛盾（**登记，不静默改**）

| # | 位置 | 矛盾内容 | 处置 |
|---|---|---|---|
| **C-1** | `deliverables/b06-precheck-table.md` §1 PG 行的「是否已获准」列 | 该格写「**部分获准**：作为隔离测试库可跑…」，而同文件下方注文写「**「已获准」= 0/3 库**」，`design.md` §3 也把 5434 判为「⚠️ 仅隔离库」而非获准 ⇒ **同一交付物内「获准」一词有两种含义** | **不改原文件**（硬规则）；本 summary §3.2/§3.3 给出**单一权威拆分口径**：`技术可跑` 与 `正式获准` 分列 ⇒ **B06 请以本节为准** |
| **C-2** | `baseline.md` §2 环境基线表的「授权」列 | 同列混用两种语义：5433 两行写「只读 SELECT」（指**本包的使用方式**），MySQL demo 行写「只读探测（口令未交付 ⇒ 待验）」（指**账号本身的可获准状态**） | 按 `baseline.md` §5 术语表（账号只读 = 实测无写权限）执行 ⇒ `qa_user` 实测为 superuser ⇒ **账号只读性不成立**，只有「本包以只读方式使用」成立。本 summary §4 按 §5 口径分列 |
| **C-3** | `verification.md` §1 第 1 行的端口分布 | 该行写「**5 OPEN / 2 CLOSED / 3 远端 CLOSED**」，合计 10 与探针数一致；但 `evidence/01` 的实测分布是 **8 OPEN / 2 CLOSED**，其自身 §2 表亦为 8 OPEN / 2 CLOSED ⇒ **该行分布数字与证据不符** | **不改原文件**；以 `evidence/01` 与 `verification.md` §2 表为准 ⇒ **8 OPEN / 2 CLOSED** |
| **C-4** | `b06-precheck-table.md` §2「PG-库名」写 public **187** 表，`evidence/04` §4 写 public **193** 表 | 二者分别对应 **5434 隔离库** 与 **5433 共享库**，**不是同一库** ⇒ 非数值矛盾，但并列易被误读 | 本次接手已独立复核：**5434 = 187、5433 = 193**（§8）⇒ 建议 B06 引用时**必须带实例端口** |
| **C-5** | 派单正文 vs 本包实测 | 派单写「Oracle / MySQL 侧端口通的源……**账号非只读**」；实测 **MySQL 两侧账号确为只读**（`mdm_sync` 仅单库 SELECT、demo `qa_readonly` 仅 SELECT） | 见 §3.4 ⇒ **以实测为准**；不改派单文件 |

---

## 8　本次接手的独立复核（**未重跑 evidence 的既有动作；只做只读复核与产物核对**）

| # | 复核项 | 手段 | 实测 | 与既有记录 |
|---|---|---|---|---|
| R-1 | 端口可达性（7 个关键地址） | **python socket 探针**（非 `nc`） | `127.0.0.1:3306` OPEN；`127.0.0.1:1521` refused；`10.10.101.55:3306` OPEN；`192.168.205.70:1521` OPEN；`10.179.1.81:1522` timeout；`127.0.0.1:5433` OPEN；`127.0.0.1:5434` OPEN | ✅ 与 `evidence/01` **逐项一致** |
| R-2 | ⚠️ 探针工具差异 | `nc -z -G 8` 在本环境 | 对**全部**地址（含 5433，socket 判 OPEN）返回 CLOSED ⇒ **`nc` 在本环境不可用** | ⚠️ **不是网络差异**；复核须用同一探针，否则会把「工具失效」读成「网络不通」 |
| R-3 | Oracle 服务层 | `oracledb` 无效占位凭据 | `192.168.205.70/X3V71ORA` → **ORA-01017** | ✅ 一致 |
| R-4 | MySQL banner | socket recv 128 | `10.10.101.55` → **8.0.34**；`127.0.0.1` → **8.0.46** | ✅ 一致 |
| R-5 | 5433 只读核对 | 6 条只读 SELECT | alembic **0235**；public **193** 表；`business_object` **10**；`published_release_id` 非空 **0**；`semantic_release` **9**；`business_object_release_publication` **0** | ✅ 与 `evidence/04` §4 **逐字一致** |
| R-6 | 5434 隔离库状态 | 只读 SELECT | alembic **0235**；public **187** 表；夹具 `order=18 / receipt=9 / other_order=1 / other_receipt=1` | ✅ 与 `evidence/03` §3 一致 |
| R-7 | PG 角色现状 | `pg_roles` | 5433 与 5434 均**只有** `qa_user`（super=true, canlogin=true）+ PG 内置系统角色 ⇒ **无 `qa_readonly`** | ✅ 一致 |
| R-8 | `qa_business` 行数 | 只读 SELECT | `PORDER=19 / PORDERQ=14 / BPSUPPLIER=5` | ✅ 一致 |
| R-9 | PG 腿 15/15 | **读既有产物** `/tmp/q4b05_int06_pg.csv`（不重跑） | 15 行；`status` 计数 = **`{'match': 15}`**；`digest == expectedDigest` 逐行相等 | ✅ 佐证 `evidence/03` §2 |
| R-10 | 300 题空集 | **读既有产物** `/tmp/q4b05_sem_empty.csv` | 9 行 summary，`denominator/recognized/correct/errorCount/accuracy/accuracyPercent/gapTo95pp/result` **全 `unknown`** | ✅ 佐证 `evidence/03` §6（exit 3） |
| R-11 | 注册目录现状 | 只读计数 | `data_source` **8**；`llm_config` **7 / 4 active**；`agent_definition` **16**；`business_rule_set` **0** | ✅ 一致 |
| R-12 | PG 版本（新增事实） | `server_version` | **5434 = 16.14**；**5433 = 16.15**（`baseline.md` 只记了 5434 的 16.14） | ➕ **补记**：5433 实为 16.15，非矛盾 |

---

## 9　纪律自查

| 项 | 状态 | 证据 |
|---|---|---|
| 不写 5433（dev/prod 同库） | ✅ 5433 上执行的全部是 **SELECT**（`psql -c` 无 DML/DDL） | `evidence/02`、`evidence/04` 命令可逐条复现 |
| 不对任何非测试库执行写/TRUNCATE | ✅ 唯一写入 = `localhost:5434/qa_metadata_test_q4b05` 的 `int06`/`int06_other` schema | `evidence/03` §2–§3、`rollback.md` §1 A2 |
| 不连未获准实例做写操作 | ✅ Oracle THBI 仅 **4 条只读**元数据 SELECT；MySQL SRM-TH-01 仅只读元数据 SELECT；demo 仅账号/授权清单核对 | `evidence/04` §2 |
| 不改生产代码 / CI 基线 / `.github/workflows/` | ✅ 产物只在 `Harness/changes/2026-12-31-q4-b05-three-db-semantic/` | `git status --short` |
| 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR | ✅ `B4/B05-*` 全部保持「未获准 / 待验」 | §3、§6 |
| 不用 mock 替代真实验收 | ✅ PG 腿为**真实 PostgreSQL 实跑**；Oracle/MySQL 记 `not_executed` 而非 mock | `evidence/03` §2 |
| 密钥 / 口令脱敏 | ✅ 全部口令写 `<redacted>`；密文口令只取前缀与长度；**账号名保留**（是判据） | §4.2 |
| 证据可复核（来源 / 命令 / 退出码） | ✅ 每条含命令与退出码 | `evidence/*.log` |
| 不把「端口通」写成「已获准」 | ✅ 四层分离判定 | §3.1、`baseline.md` §5、`design.md` §3 |
| 不把「准备完成」计成正式成绩 | ✅ 本文件明示 | §1、§2 末 |
| 不改已落盘的五件套与 evidence | ✅ 前代理产物**零改动**；矛盾登记在 §7 | §7 |
| 并行纪律（只跑自己包的用例文件） | ✅ 本包**零代码变更、未跑 pytest、未跑全量套件** | `tasks.md` §4 |

---

## 10　回退 / 提交记录

### 10.1 回退

**本包无不可逆动作。** 回退 = 丢弃本包产物 + 清理隔离库内 INT-06 夹具 schema。

```bash
# ① 清理隔离库内的 INT-06 夹具（⚠️ 只对 qa_metadata_test_q4b05 执行）
PGPASSWORD=<redacted> psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4b05 -c \
  "DROP SCHEMA IF EXISTS int06 CASCADE; DROP SCHEMA IF EXISTS int06_other CASCADE;"

# ② 清理 /tmp 临时产物
rm -f /tmp/q4b05_*

# ③ 清理归档
git rm -r Harness/changes/2026-12-31-q4-b05-three-db-semantic/
# 或：git revert <本包 commit SHA>
```

| 核查项 | 期望 | 实测基线 |
|---|---|---|
| 隔离库无 `int06%` 残留 | 空 | — |
| 隔离库 `public` 未受影响 | **187**（回退前后相同） | ✅ 复核 |
| 5433 未被写 | `0235` / 关系表 **0** | ✅ 复核（§8 R-5） |
| 外部实例无残留对象 | 无 `int06` 相关对象 | ✅（本包零写入） |

⇒ **建议**：`evidence/` 与 `deliverables/` 即使回退也作为**只读证据**保留
（回退代码 ≠ 回退事实；Oracle/MySQL 未获准、300 题空集这些事实不会因回退而消失）。

### 10.2 提交记录

| 项 | 值 |
|---|---|
| 分支 | `feat/q4-b05-three-db-semantic` |
| 基点 / 采集时 HEAD | `84167252972da724d04ee12684adc4aa5e906a82`（= 派单时 main） |
| 提交内容 | `Harness/changes/2026-12-31-q4-b05-three-db-semantic/`（六件套 + `evidence/01–04` + `deliverables/b06-precheck-table.md`） |
| 提交命令 | `git add Harness/changes/2026-12-31-q4-b05-three-db-semantic/` → `git commit -m "docs(q4-b05): 三库语义集与只读环境准备"` |
| 边界 | **只提交本包目录**（未 `git add -A`）；**未 push、未开 PR、未合并、未发布、未代签** |
| 02 台账 | **未改** `docs/1230/.../02_四线派单与交付台账.csv`（派单指令限定只提交本包目录；台账编辑归主控 / D10）⇒ 见 §6 W9 |

### 10.3 给 B06 的三条硬提示

1. **先看 §3 的四层口径**：PG 隔离库的 15/15 是**实跑证据**，**不是**「三库已获准」；
   Oracle / MySQL 的 15 例现在**只能记 BLOCKED**，**不得**用 PG 结果或 mock 顶替。
2. **输出检查要同时看退出码与产物是否存在**：drill 不可达时 **exit 1 且无 CSV**；
   accuracy 空集时 **exit 3**。⇒ 只见退出码会把「不可达」误判成「有结果但不达标」。
3. **300 题与 45 例分开统计**（G3 内也分列）：300 题侧 `denominator` 必须**非 `unknown`** 才进分母。

---

## 附　本包六件套清单

| 文件 | 内容 |
|---|---|
| `baseline.md` | 基线 / 环境 / 复用清单 / 明确不做 / 术语口径 |
| `design.md` | 四层授权模型、复用边界、L1–L7 语义口径、缺口台账、300 题盘点 |
| `tasks.md` | 任务书 §2 逐条落地 + 原包 O1–O4 / S1–S3 + 自建 B05-1…B05-11 |
| `verification.md` | 05 表七列逐条实测记录 + 待验清单 + 红线自检 + 复跑方式 |
| `rollback.md` | 回退面清单、回退步骤、核查表、不可逆项（无） |
| `summary.md` | 本文件 |
| `evidence/01-port-probe.log` | 端口 + Oracle 服务层 + MySQL banner |
| `evidence/02-pg-reference-semantics.log` | PG 参照库逐表结构 / 语义剖面 / 缺陷分布 / 样本 |
| `evidence/03-int06-pg-leg-reproduce.log` | 脚本 `--help`、三方言 dry-run、PG 腿实跑、负例退出码、300 题空集 |
| `evidence/04-readonly-env-inventory.log` | 只读身份实测 + 5433 只读核对 + 注册目录现状 |
| `deliverables/b06-precheck-table.md` | 预检表 + 三库语义口径 + 正式运行命令 + 输出检查方法 |
