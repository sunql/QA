# Q4-B05 · verification ｜ 三库语义集与只读环境准备

> 候选：`84167252972da724d04ee12684adc4aa5e906a82`（分支 `feat/q4-b05-three-db-semantic`，基点 = main）
> 环境：本包专用隔离测试库 `localhost:5434/qa_metadata_test_q4b05`（alembic `0235`）；5433 只读；外部实例只读元数据探测
> 性质：**准备与核对 —— 本包结论不计正式成绩**（正式 45 例 + 300 题属 Q4-B06）

---

## 1　实测记录（按 05 表格式）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| §2.1 三库端口可达性 | `84167252` | 无（纯网络层） | 预期：10 个端口逐条判定可达性 | 5 OPEN / 2 CLOSED / 3 远端 CLOSED（详见表） | `evidence/01` | **DONE**；与 D01 `evidence/03` 逐项一致 |
| §2.1 Oracle 服务层活性 | `84167252` | Oracle 19c / 12c+ | 预期：无效占位凭据下能拿到协议级响应 | `192.168.205.70` → **ORA-01017**（1.3s，服务活）；`10.179.1.81` → **DPY-6005 timeout**（12.0s）；`127.0.0.1:1521` → **Connection refused** | `evidence/01` | **DONE**；**服务活 ≠ 已获准** |
| §2.1 MySQL 版本核对 | `84167252` | 8.0.34 / 8.0.46 | 预期：banner 版本与登记一致 | `10.10.101.55` → `8.0.34`（= data_source#10 登记值）；`127.0.0.1` → `8.0.46`（= #9 登记值） | `evidence/01` | **DONE** |
| §1 PG 参照库语义集现状 | `84167252` | PG 16.14 / `qa_business` | 预期：逐表结构 + 行数 + 语义 | 3 表 / 19 + 14 + 5 行；13 列；PK 2 个、**PORDERQ 无 PK 无索引**；无 CHECK 约束 | `evidence/02` | **DONE**；**不是** INT-06 夹具（见 §3.2） |
| §1 PG 参照库缺陷分布 | `84167252` | 同上 | 预期：与 seed 脚本设计意图对齐 | 孤儿供应商 5 / NULL qty 3 / 零值 1 / 重复 PONUM 1 / 孤儿 PONUM 5；日期全为 `2026-12-10`；`SUM(QTY)=120.0000`、`SUM(ORDERQTY)=1580.0000` | `evidence/02` §5 | **DONE**；seed **docstring 的「20 行」「3 行 BPSNUM」是注释笔误**，以实测/函数体为准 |
| §2.2 脚本 `--help` | `84167252` | — | 预期：参数与退出码语义齐备 | 两脚本 `--help` 均 exit 0，参数与退出码完整抄录 | `evidence/03` §0 | **DONE** |
| §2.2 三方言 dry-run | `84167252` | — | 预期：3 方言均可编译出执行计划 | oracle/mysql/postgresql 各 **exit 0**；owner 命名与类型映射齐备 | `evidence/03` §1 | **DONE**（编译级，**不等于运行通过**） |
| §2.2 最小预检（PG 腿） | `84167252` | 隔离库 / INT-06 快照 18+9+1+1 | 预期：15 场景 digest 与 PG 参照**逐项相等** | **`场景数：15；与参照不一致：0`，exit 0**；夹具行数 order=18 receipt=9 other=1+1 | `evidence/03` §2–§3 | **DONE —— PG 腿在本候选实跑复现 15/15** |
| §2.2 负例（缺 DSN） | `84167252` | — | 预期：exit 2、无产物 | `缺少 DSN：请用 --dsn 或环境变量 INT06_DSN 提供目标隔离实例` ⇒ **exit 2** | `evidence/03` §5 N1 | **DONE** |
| §2.2 负例（未知方言） | `84167252` | — | 预期：exit 2 | `配置错误：未知方言：sqlite（允许：oracle, mysql, postgresql）` ⇒ **exit 2** | §5 N2 | **DONE** |
| §2.2 负例（Oracle 不可达） | `84167252` | — | 预期：exit 1、**无 CSV** | `DPY-6005 … Connection refused` ⇒ **exit 1**；`ls /tmp/q4b05_ora.csv` → **No such file** | §5 N3 | **DONE**；B06 须同时核对产物存在性 |
| §2.2 负例（参照文件不存在） | `84167252` | — | 预期：exit 2 | `参照摘要文件不存在` ⇒ **exit 2** | §5 N4 | **DONE** |
| §原包 §3 300 题唯一题数 | `84167252` | 确认语义集（空） | 预期：分母 `unknown`、exit 3 | **exit 3**；denominator/recognized/correct/accuracy **全 unknown**；唯一题数 **0** | `evidence/03` §6 | **DONE（盘点）**；集合本身仍缺（A5 + 业务负责人） |
| §只读身份 · MySQL SRM-TH-01 | `84167252` | `mdm_sync` @ 8.0.34 | 预期：核 global/schema/table 三层授权 | global **仅 USAGE**；schema **仅 SELECT on srm_company_taihong**；table priv 空；routines 0；可见库 3 个、226 表 | `evidence/04` §2.1 | **DONE**；**修正 D01 表述**（该账号确为只读），但**阻断点仍在实例性质/夹具库/装载权** |
| §只读身份 · Oracle THBI | `84167252` | `THBI` @ 19.29.0.0.0 | 预期：核系统权限与角色 | SYS PRIVS = `['ALTER SESSION','UNLIMITED TABLESPACE']`；ROLES = `['CONNECT','DBA']`；user_tables 226 | `evidence/04` §2.2 | **DONE**；**DBA 角色 ⇒ 绝非只读，严禁任何写入** |
| §只读身份 · Oracle LQ-Supply | `84167252` | 12c+ | 预期：服务层可达 | **DPY-6005 timeout 12.0s** ⇒ 服务层不可达 | `evidence/04` §2.3 | **DONE**（不可达） |
| §只读身份 · MySQL 本地 demo | `84167252` | 8.0.46 | 预期：核 `qa_readonly` 存在性与授权 | `qa_readonly` **存在**，GRANT 仅 `SELECT on wms_demo`；`harness_user` = ALL PRIVILEGES（非只读）；**口令未交付** ⇒ 用仓库已发布凭据试连 **3 次全部 1045 Access denied** | `evidence/04` §2.4 | **DONE**；只读账号**连通性待验**（DBA 注入口令） |
| §只读身份 · PG 两侧 | `84167252` | PG 16.14 | 预期：存在只读角色 | 5433 / 5434 **均只有 `qa_user`（superuser、canlogin）**，**无 `qa_readonly`** | `evidence/04` §3 | **DONE**；PG 侧只读账号**同样缺件**（DBA） |
| §5433 只读核对 | `84167252` | alembic `0235` | 预期：与 Q4-B02 结论一致 | `alembic_version=0235`；public **193** 表；`business_object` **10**（`published_release_id` 非空 **0**）；`semantic_release` **9**（ACTIVE 3 / ARCHIVED 3 / DRAFT 2 / VALIDATED 1）；`business_object_release_publication` **0** | `evidence/04` §4 | **DONE**；与 B02 **逐字一致**；10 个对象 `publishStatus` **全部「未知」** |
| §注册目录现状（300 题侧） | `84167252` | — | 预期：登记目录可供 300 题关联 | `llm_config` 7/**4 active**（`deepseek-chat`/`Qwen3.8-27B-4bit`/`MiniMax-M3`/`Qwen4-35B-A3B-4bit`）；`agent_definition` **16 全 active**；`ontology_class` 249；`ontology_property` 10405；`ontology_metric` 12；`kpi_catalog` 12；`data_domain` 5；`business_rule_set` **0** | `evidence/04` §5 | **DONE**；⚠️ `llm_config` 4 active **无获准登记**（`B6/D03-MODEL`）；`business_rule_set` 0 ⇒ 规则链不可执行 |

## 2　端口探针逐条结果

| 地址 | 本包实测 | D01 记录 | 一致？ |
|---|---|---|---|
| `127.0.0.1:3306`（本地 demo MySQL） | OPEN | OPEN | ✅ |
| `127.0.0.1:1521`（R19 预期本地 Oracle） | CLOSED（Connection refused） | CLOSED | ✅ |
| `10.10.101.55:3306`（SRM-TH-01） | OPEN（8.0.34） | OPEN | ✅ |
| `192.168.205.70:1521`（THBI Oracle） | OPEN（**ORA-01017 ⇒ 服务活**） | OPEN | ✅（本包**新增**服务层证据） |
| `10.179.1.81:1522`（LQ-Supply） | CLOSED / 服务层超时 | CLOSED | ✅ |
| `127.0.0.1:5433` / `5434` / `7688` / `19530` / `9000` | 全 OPEN | 全 OPEN | ✅ |

## 3　结论判定（**逐库分开，不合并**）

### 3.1 三库 × 15 例：已验证 vs 待授权

| 库 | 已验证 | 待授权 | 缺口（具体到库与用例） |
|---|---|---|---|
| **PG** | 15/15 场景 digest **实跑相等**（exit 0）；3 方言 dry-run 通过；4 个负例退出码齐备 | 正式参照源口径（`B4/B05-PG`）；PG 侧只读角色 | 参照口径**书面确认**（阻塞「正式参照源」认定，非阻塞隔离库预检） |
| **Oracle** | 编译级 dry-run 通过；**服务层活**（ORA-01017）；版本 19.29.0.0.0 实测；`THBI` 权限实测（DBA 角色） | **15/15 例全部未执行**（`not_executed`） | 缺**获准隔离实例** + **只读/装载账号** + `INT06`/`INT06_OTHER` **owner**；**Oracle 11g 适用性未裁定**（4 个分页场景 11g 不适用） |
| **MySQL** | 编译级 dry-run 通过；`mdm_sync` **只读性实测成立**；demo `qa_readonly` 存在性核实；版本 8.0.34 / 8.0.46 | **15/15 例全部未执行** | 缺**获准隔离实例** + `int06`/`int06_other` **库** + 具备 CREATE/DROP 的**装载账号**（只读账号物理上跑不了 `--load`）；demo 口令未交付 |

### 3.2 「PG 参照库」与「INT-06 夹具」必须分列

| | `qa_business.business`（共享 5433） | INT-06 夹具（隔离库 `int06` schema） |
|---|---|---|
| 表 | `PORDER`(19) / `PORDERQ`(14) / `BPSUPPLIER`(5) | `dwd_purchase_order_dtl`(18) / `dwd_goods_receipt_dtl`(9) + `int06_other` 影子各 1 |
| 性质 | **数据质量缺陷触发集**（NULL/零值/重复/孤儿引用） | **三库语义对照夹具**（真值锚点 D1–D7 + 边集 Z） |
| 能否当 15 场景夹具 | ❌ 不能（表结构/列名/口径全不同） | ✅ 就是它 |
| 本包实测 | 只读核对完成 | **15/15 相等（exit 0）** |

⇒ D01 交接件把 `qa_business` 称作「R19 的 PG 参照」在**技术可读**层成立，在**15 场景夹具**层**不成立**
⇒ 已在 `deliverables/b06-precheck-table.md` §1 分行列出，避免 B06 误用。

### 3.3 300 题侧

| 项 | 实测 |
|---|---|
| 唯一题数 / 批准 / 重复 / 缺失 / 有效 | **0 / 0 / 0 / 300 / 0** |
| 脚本实跑 | **exit 3**，分母 `unknown`（**不是 0、不是通过**） |
| 禁止事项 | 不得用 R19 `synthetic/`（6 行）冒充；不得用 40 题 FUSION 名册替代（那是 A04/A05 的另一口径，`review_status` 全 candidate） |
| 去重口径 | 只计 approved + 有批准人 + 有独立真值的唯一题；**重复题号 ⇒ 整表拒收 exit 2**（不是去重后继续） |

## 4　待验清单（**缺证 + 谁能解 + 复验条件**）

| # | 待验项 | 审批 ID | 谁能解 | 复验条件（可执行） |
|---|---|---|---|---|
| W1 | Oracle 获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner | `B4/B05-ORA` | **DBA** + 发布负责人（11g 裁定） | DBA 交付后跑 `INT06_DIALECT=oracle INT06_DSN='oracledb://…' int06_crossdb_drill.py --load --compare pg-reference-digests.json`，**期望 exit 0 且 15 行全 `match`** |
| W2 | MySQL 获准隔离实例 + `int06`/`int06_other` 库 + 可装载账号 | `B4/B05-MYSQL` | **DBA** + 安全负责人 | 同上（`INT06_DIALECT=mysql`），**期望 exit 0 且 15 行全 `match`**；装载后须读回 15 行核对（Δ-04） |
| W3 | 本地 demo `qa_readonly` 口令（连通性） | `B4/B05-MYSQL` | **DBA**（注入 `D01_MYSQL_RO_PASSWORD` 等价口令或新开账号） | 只做 `SELECT 1` / `SHOW GRANTS` 核对；**明确「仅连通性练习、不得代替 R19 获准实例」** |
| W4 | PG 参照源口径书面确认（可否作正式参照源、可见表、有效期、是否允许写夹具） | `B4/B05-PG` | **业务负责人 + 发布负责人** | 书面回填 `deliverables/b06-precheck-table.md` §2 的 `B4/B05-PG` 行 |
| W5 | 300 题批准语义集（唯一题号/确认意图/独立真值/批准人/批准状态） | `A-07` / `B4/B05-300` | **A5 + 业务负责人** | 交付后跑 `int06_semantic_accuracy.py --semantic-set <csv>`，**分母非 unknown** 才进统计 |
| W6 | PG 侧只读账号（5433 / 5434 均无 `qa_readonly`） | 新增观察 | **DBA** | 按 `scripts/db-readonly-account-setup.sql` PG 段开通后，用该账号跑 `SELECT` 通、`INSERT/UPDATE/DELETE` 被拒（库侧 42501 / `default_transaction_read_only`） |
| W7 | Oracle 11g 是否需支持 | R19 `oracle-11g-not-applicable` | **发布负责人** | 若需支持 → 另开 `ROWNUM` 分页分支并补 11g 实机对照（本包不做） |
| W8 | `llm_config` 4 个 active 端点的**获准登记**（非本包主责，仅登记） | `B6/D03-MODEL` | **环境方 + A 线** | D03 关闭 |

## 5　红线自检

| 红线 | 本包 | 证据 |
|---|---|---|
| 不写 5433（dev/prod 同库） | ✅ 5433 上执行的全部是 SELECT（`psql -c` 无 DML/DDL） | `evidence/02`、`evidence/04` 全部命令可逐条复现 |
| 不对任何非测试库执行写/TRUNCATE | ✅ 唯一写入 = `localhost:5434/qa_metadata_test_q4b05` 的 `int06`/`int06_other` schema | `evidence/03` §2–§3 |
| 不连未获准实例做写操作 | ✅ Oracle THBI 仅 4 条只读元数据 SELECT；MySQL SRM-TH-01 仅只读元数据 SELECT；未执行任何 INSERT/UPDATE/DELETE/CREATE/DROP | `evidence/04` §2 |
| 不改生产代码 / CI 基线 / workflows | ✅ 产物只在 `Harness/changes/2026-12-31-q4-b05-three-db-semantic/` | `git status --short` |
| 不代签 / 不自动发布 / 不合并 / 不推 main / 不开 PR | ✅ `B4/B05-*` 全部保持「未获准 / 待验」 | `verification.md` §4 |
| 不用 mock 替代真实验收 | ✅ PG 腿为**真实 PostgreSQL 实跑**；Oracle/MySQL 记 `not_executed` 而非 mock | `evidence/03` §2 |
| 密钥 / 口令脱敏 | ✅ 全部连接串口令写 `<redacted>`；账号名保留（是判据） | 全文 |
| 证据可复核（来源 / 命令 / 退出码） | ✅ 每条均含命令与退出码 | `evidence/*.log` |
| 不把「端口通」写成「已获准」 | ✅ 四层分离判定（`baseline.md` §5、`design.md` §3） | `design.md` §3 |
| 不把「准备完成」计成正式成绩 | ✅ `summary.md` 明示 | `summary.md` §2 |

## 6　复跑方式（本包全部结论可复现）

```bash
cd <worktree>/backend
# ① 端口（需允许出站网络；沙箱默认会拦截外部地址，须关闭沙箱或在本机网络下执行）
nc -z -G 8 <host> <port>
# ② PG 参照库语义（只读）
PGPASSWORD=<redacted> psql -h localhost -p 5433 -U qa_user -d qa_business -c "<见 evidence/02 各命令>"
# ③ PG 腿预检（写隔离库）
INT06_DIALECT=postgresql INT06_DSN='postgresql://<u>:<pwd>@localhost:5434/qa_metadata_test_q4b05' \
  .venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv /tmp/int06_pg.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json
# ④ 300 题（空集）
.venv/bin/python scripts/int06_semantic_accuracy.py \
  --semantic-set ../Harness/changes/2026-12-27-v152-r19/deliverables/semantic-set-empty-inventory.csv \
  --emit-csv /tmp/semantic-accuracy.csv
```
