# Q4-B05 · design ｜ 三库语义集与只读环境准备

> 性质：准备与核对。本包**不产正式成绩**。下游 **Q4-B06**（W4）执行三库 45 例 + 300 题。

---

## 1　要解决的问题（任务书 §1–§3 拆解）

| # | 任务书要求 | 本包设计落点 |
|---|---|---|
| 1 | 「PG、Oracle、MySQL 三库连接与批准名册。开工先核实此前是否已有交付，只补缺项」 | §2 复用核对（D01 已交付探测结论）+ §3 分层授权模型（本包补的是**语义层**与**权限层**两块缺项） |
| 2 | 「按附录检查脚本及原交付目录，列可复用记录和缺口」 | §4 脚本 `--help` 与原交付目录盘点 + §7 缺口台账 |
| 3 | 「由 D01 分批提供授权，有条件的先做最小预检」 | §5 最小预检矩阵（每项标注是否已获准） |
| 4 | 原包补充 §1「核对 PG、Oracle、MySQL 的测试实例、只读身份、网络、版本和数据快照」 | §3 授权模型 + `evidence/01`（网络/版本）+ `evidence/02`（PG 数据快照）+ `evidence/04`（只读身份） |
| 5 | 原包补充 §2「按原 R19 各 15 例核对业务语义、方言、时间、空值、精度、分页、权限与预期」 | §6 三库语义一致性口径（L1–L7 七层） |
| 6 | 原包补充 §3「整理 300 题唯一 ID、问题、角色、预期、指标版本、来源、审批人、审批状态和模型/Agent/注册目录。核对去重及口径」 | §8 300 题侧盘点（**唯一题数 = 0**，登记目录现状） |
| 7 | 原包补充 §4「先查脚本 `--help`，再在隔离目录用已批准小样本做输入输出验证。缺字段、空集、重复键和权限不足要能识别」 | §4 + `evidence/03` §0/§5（4 个负面用例退出码） |
| 8 | 原包补充 §1「形成三库各 15 例的覆盖或缺口台账，逐库区分已验证与待授权」 | `deliverables/b06-precheck-table.md` §1 |
| 9 | 原包补充 §2「报告 300 题实际批准、重复、缺失和有效数量，禁止补造样本」 | §8 |
| 10 | 原包补充 §3「给出正式运行命令、环境条件与输出检查方法」 | `deliverables/b06-precheck-table.md` §5 |

## 2　复用边界（**已完成不重做**）

```
Q4-D01（已交付）                    本包（只补缺项）
├─ 三库端口可达性探测  ─────────►  独立复跑核对（不重做设计，evidence/01）
├─ data_source 8 行清单 ───────►  独立复核 + 逐行标注「已获准/未获准」
├─ PG 参照库行数 19/14/5 ─────►  ★ 补：逐表结构 + 语义剖面 + 缺陷分布（evidence/02）
├─ PG/Oracle/MySQL 结论 ──────►  ★ 补：账号权限实测层（evidence/04 §2）
└─ 300 题 unknown ────────────►  ★ 补：唯一题数盘点 + 登记目录现状（§8）
```

**不复用的东西**：
- ❌ D01 的 `qa_metadata_test_d01` 隔离库（**已不存在**）⇒ 本包用 `qa_metadata_test_q4b05`。
- ❌ D01 的 `d01_mysql_demo_ro` 数据源登记（属已消失的隔离环境）⇒ **不可复用于正式验收**。
- ❌ R19 的 `deliverables/synthetic/**`（6 行合成样例）⇒ **不可当 300 题批准集**。

## 3　授权模型（本包的核心设计：**四层分离**）

这是本包最重要的设计决定：**把「能不能连上」和「能不能用」拆成 4 个独立判定**，
任何一层不通过，实例就**不算已获准**。

```
第 1 层 · 网络可达      TCP 握手成功？
第 2 层 · 服务层活      协议握手有响应？（Oracle ORA-01017 / MySQL banner）
第 3 层 · 账号只读      账号三层授权核对无写权限？
第 4 层 · 业务获准      DBA/业务/发布负责人书面批准（实例性质 + 可见表 + 有效期）？
```

**判定矩阵（本包实测结果见 `evidence/01` 与 `evidence/04`）**

| 实例 | L1 网络 | L2 服务 | L3 只读 | L4 获准 | 结论 |
|---|---|---|---|---|---|
| PG `localhost:5434/qa_metadata_test_q4b05` | ✅ | ✅ | ❌（`qa_user` 是 superuser，但**隔离测试库**） | ⚠️ 仅隔离库 | **可跑（隔离环境）** |
| PG `localhost:5433/qa_business` | ✅ | ✅ | ❌（superuser；**只读使用**） | ❌ | **待验 `B4/B05-PG`** |
| Oracle `192.168.205.70:1521` | ✅ | ✅ | ❌（**DBA 角色**） | ❌ | **未获准（硬阻断）** |
| Oracle `10.179.1.81:1522` | ❌ | ❌ | — | ❌ | **未获准（不可达）** |
| MySQL `10.10.101.55:3306` | ✅ | ✅ | ✅（`mdm_sync` 仅 SELECT） | ❌ | **未获准（实例非隔离夹具、无 int06 库）** |
| MySQL `127.0.0.1:3306` demo | ✅ | ✅ | ✅（`qa_readonly` 仅 SELECT，**口令未交付**） | ❌ | **未获准（口令待验）** |

⇒ **当前「已获准可用」= 0/3 库。**

### 3.1 为什么 MySQL `mdm_sync` 只读却仍不算获准

这是本包**唯一一处对 D01 结论的修正**（必须写明，避免下游按错误前提行动）：

- **修正**：D01 记「SRM-TH-01 登记账号 `mdm_sync` **非只读**」。本包实测：
  `GRANT USAGE ON *.*` + `GRANT SELECT ON srm_company_taihong.*`，
  `information_schema.user_privileges` global 仅 `USAGE`、
  `schema_privileges` 仅 `SELECT`、`table_privileges` 空、`routines` 0 个
  ⇒ **该账号本身确实是只读的**。
- **但阻断点未变，反而更精确**：① 它是**生产业务库**（226 张业务表），不是 R19 要求的**获准隔离夹具实例**；
  ② 该库**没有 `int06` / `int06_other`** ⇒ 夹具**无处装载**；
  ③ 只读账号**无 CREATE/DROP** ⇒ `--load`（`DROP DATABASE` + `CREATE DATABASE`）**物理上跑不了**。
- ⇒ 对 B06 的影响：从「账号权限不合规」变为「**实例性质 + 夹具库不存在 + 需要一个可写但隔离的装载账号**」。
  ⇒ 这**不降低** B05-ORA/B05-MYSQL 的硬阻断等级，只是把 DBA 的交付项说得更准。

### 3.2 为什么 Oracle `THBI` 尤其危险

实测：SYS PRIVS = `['ALTER SESSION', 'UNLIMITED TABLESPACE']`，ROLES = `['CONNECT', 'DBA']`
⇒ 持 **DBA 角色**，可建/改/删任意对象。
⇒ 该实例**端口通 + 凭据有效**，是最容易被误当成「可用」的实例 ⇒ 必须在清单里显式标红：
**在任何情况下都不得对本实例执行装载/写入**。本包对它只跑了 4 条只读元数据 SELECT。

## 4　脚本与原交付目录盘点（任务书原包补充 §1）

| 检查项 | 结果 | 证据 |
|---|---|---|
| `int06_crossdb_drill.py --help` | 参数齐备（`--dialect/--dsn/--dry-run/--load/--emit-csv/--compare`）+ env 回退说明 + 退出码语义 | `evidence/03` §0 |
| `int06_semantic_accuracy.py --help` | 参数齐备（`--semantic-set/--emit-csv`）+ 退出码 0/1/2/3 + 输入列契约 | `evidence/03` §0 |
| 三方言 `--dry-run` | 3/3 exit 0，输出完整 DDL/DML/场景 SQL | `evidence/03` §1 |
| 原交付目录 | `2026-12-27-v152-int-06`（6 件套 + 11 个 deliverable）、`2026-12-27-v152-r19`（6 件套 + deliverable/） | `baseline.md` §3 |
| 复用判定 | INT-06 的 `pg-reference-digests.json` = **唯一比对基线**；R19 的 45 行记录表 = **现状台账**（不重跑、不改写） | — |

**最小预检（在隔离目录、用已批准小样本）**：本包唯一「已获准可写」的环境是
`localhost:5434/qa_metadata_test_q4b05` ⇒ 在其上跑 INT-06 PG 腿（**已批准的小样本** = INT-06 快照 18/9/1/1 行）
⇒ 15/15 相等。Oracle / MySQL 侧**不满足「已批准小样本」前提** ⇒ 只做 dry-run 与只读元数据探测。

## 5　最小预检矩阵（`evidence/03` §5 负面用例）

任务书要求「缺字段、空集、重复键和权限不足要能识别」——两个脚本各自的判别能力：

| 脚本 | 失败模式 | 退出码 | 是否有产物 | 位置 |
|---|---|---|---|---|
| `int06_crossdb_drill.py` | 缺 DSN | **2** | 无 | `evidence/03` §5 N1 |
| | 未知方言（`sqlite`） | **2** | 无 | N2 |
| | Oracle 实例不可达（DPY-6005） | **1** | **无 CSV** | N3 |
| | 参照摘要文件不存在 | **2** | 无 | N4 |
| | 场景摘要不一致 | **1** | **有 CSV**（`status=mismatch`） | 脚本 `:288-291` |
| `int06_semantic_accuracy.py` | 空语义集（分母 unknown） | **3** | 有 CSV（全 unknown） | `evidence/03` §6 |
| | 缺必需列/缺字段/重复题号/未知类别/未知状态/approved 缺批准人 | **2**（整表拒收） | 无 | 脚本 `:81-133` |
| | 达标 / 未达标 | 0 / 1 | 有 | — |

⇒ **B06 的输出检查必须同时看退出码与产物是否存在**：
Oracle 不可达时 drill **退 1 且不产 CSV** ⇒ 只看退出码会把「不可达」误判成「有结果但不达标」。

## 6　三库语义一致性口径（L1–L7）

正式验收**比的是「同一语义在三库的归一化摘要 digest」**，不是比原始表、比行数、比字符串。

| 层 | 内容 | 出处 |
|---|---|---|
| **L1 数据** | 同一份**方言中立**快照：订单 18 行 / 收货 9 行 / 影子异 owner 各 1 行；固定业务日 `2026-12-14`、业务时区 `Asia/Shanghai`、单位「件」 | `app/tests/int06/snapshot.py`；`handover-int06.md` §2 |
| **L2 SQL** | 同一份**生产 builder**（`buildControlledSummarySql` / `buildControlledCountSql` / `buildControlledLinesSql`）按方言生成 ⇒ **只有方言碎片不同**，差异只可能来自数据库 | `app/tests/int06/scenarios.py` 顶部 docstring |
| **L3 归一化列** | 汇总 9 列 / 明细 13 列 / 时刻 3 列（固定顺序、固定类型） | `scenarios.py:28-59` |
| **L4 类型映射** | `text/int/decimal(14,2)/date/timestamp_tz` → 三库物理类型；**同一列物理类型不同允许，语义必须一致**；⚠️ MySQL 无时区类型 ⇒ 存 UTC 朴素时间，归一化按 UTC 解读 | `ddl.py:44-70` |
| **L5 分页** | PG/MySQL `LIMIT n OFFSET m`；Oracle 12c+ `OFFSET m ROWS FETCH FIRST n ROWS ONLY`（**偏移在前**，否则 ORA-00907）；**Oracle 11g 的 4 个分页场景不适用** | `app/services/procurement_query_utils.py:354-373`；R19 `oracle-11g-not-applicable.md` |
| **L6 比对** | 逐场景 digest 与 `pg-reference-digests.json` **逐项相等**；任一不等 ⇒ 归因到该库/该方言 | `pg-reference-digests.json`；`evidence/03` §2 |
| **L7 覆盖点** | 15 场景覆盖：业务语义（汇总/计数/逾期）、方言（3 种）、时间（时区归一/月末/午夜）、空值（空分母/缺日期）、精度（`10.554`/`0.054`/`-10` 冲销）、分页（同值并列排序）、权限（同名异 owner 不串入真值） | `scenarios.py:171-324` |

### 6.1 三库各 15 例的覆盖与缺口台账

| 覆盖维度 | PG | Oracle | MySQL |
|---|---|---|---|
| 15 场景已实跑 | ✅ **15/15 相等**（本包实跑，`evidence/03` §2） | ❌ 0/15（`not_executed`） | ❌ 0/15（`not_executed`） |
| 编译级 dry-run | ✅ 3/3 exit 0 | ✅（含 Oracle 11g 不适用标注） | ✅ |
| 只读账号就绪 | ❌（无只读角色） | ❌ | ⚠️ 账号只读性已实测成立，但实例未获准 |
| 夹具 owner/库就绪 | ✅（隔离库已装载） | ❌（`INT06`/`INT06_OTHER` 不存在） | ❌（`int06`/`int06_other` 不存在） |
| 负例（缺配置/不可达/不一致） | ✅ 已验（exit 2/1） | ✅ 已验（exit 1 + 无 CSV） | ✅ 已验（exit 2/1） |
| **合计可用** | **15/15** | **0/15** | **0/15** |

⇒ **45 例中现在能比 15 例（PG），差 30 例**。

### 6.2 PG 参照库 vs INT-06 夹具：**两个不同的东西，不可混用**

| | `qa_business.business`（共享 5433） | INT-06 夹具（隔离库 `int06` schema） |
|---|---|---|
| 表 | `PORDER`(19) / `PORDERQ`(14) / `BPSUPPLIER`(5) | `dwd_purchase_order_dtl`(18) / `dwd_goods_receipt_dtl`(9) + `int06_other` 影子各 1 |
| 设计意图 | **数据质量缺陷触发集**（NULL/零值/重复 PONUM/孤儿引用） | **三库语义对照夹具**（真值锚点 D1–D7 + 边集 Z） |
| 用途 | 数据质量规则评估 | INT-06 15 场景 digest 比对 |
| 对本包的意义 | 「PG 参照源」候选（`B4/B05-PG` 待确认） | **15 场景比对基线的实际载体**（PG 腿已复现） |

⇒ D01 交接件把 `qa_business` 称作「R19 的 PG 参照」在**「技术可读」层成立**，
但在**「15 场景夹具」层不成立** ⇒ 本包在预检表里把两者**分行列出**，避免 B06 误用。

## 7　缺口台账（与审批清单的对应关系）

| 审批 ID | 缺什么 | 本包补到哪 | 剩余 | 谁能解 |
|---|---|---|---|---|
| `B4/B05-PG` | PG 参照库口径书面确认 | 补：结构/语义/缺陷分布/是否 INT-06 夹具（evidence/02） | **书面确认仍缺** | 业务负责人 + 发布负责人 |
| `B4/B05-ORA` | Oracle 获准隔离实例 + 只读/装载账号 + owner | 补：服务层活性、版本、账号权限实测、11g 判定复述 | **全部仍缺** | DBA + 发布负责人 |
| `B4/B05-MYSQL` | MySQL 获准隔离实例 + 只读账号 + `int06` 库 | 补：`mdm_sync` 只读性实测（修正 D01）、demo `qa_readonly` 存在性 + 口令未交付核实、实例性质与夹具库缺口定位 | **实例/夹具库/账号全部仍缺** | DBA + 安全负责人 |
| `B4/B05-300` | 300 题批准语义集 | 补：唯一题数盘点 = 0、脚本实跑 exit 3、登记目录现状 | **仍缺** | A5 + 业务负责人 |
| （新增观察）`qa_readonly` PG 角色 | PG 侧也无只读角色 | 补：5433/5434 均只有 superuser `qa_user` | **仍缺** | DBA（`scripts/db-readonly-account-setup.sql`） |

## 8　300 题侧盘点（任务书原包补充 §3）

| 项 | 实测 | 出处 |
|---|---|---|
| 仓库内确认语义集 | **空集**（唯一存在的语义集文件是 R19 的 `semantic-set-empty-inventory.csv`，**只有表头 0 行**） | `evidence/03` §6 |
| 唯一题数 | **0** | 同上 |
| 已批准 / 重复 / 缺失 / 有效数量 | **批准 0 / 重复 0（无数据）/ 缺失 300 / 有效 0** | 同上 |
| 脚本实跑 | `--semantic-set <空清单>` ⇒ **exit 3**，denominator/recognized/correct/accuracy **全 unknown** | `evidence/03` §6 |
| 合成样例 | `2026-12-27-v152-r19/deliverables/synthetic/synthetic-semantic-set.csv` = **6 行**，明确标注 synthetic ⇒ **不可充当 300 题批准集** | R19 `deliverables/synthetic/README.txt` |
| 唯一题号命名空间 | `S-xx`（**不得以 `O-` 开头**，那是 R17 O 清单命名空间） | R19 `handover-r19.md` §2 |
| 语义类别全集 | `IntentType` **13 类**：`agent_run, chitchat, clarify, define, follow_up, graph_reasoning, map, metric, new_query, query, refine, supplier_360, supplier_risk` | `backend/app/domain/enums.py:186+` |
| **模型/Agent/注册目录现状**（5433 只读） | `llm_config` 7 行 / **4 active**（`deepseek-chat`、`Qwen3.8-27B-4bit`、`MiniMax-M3`、`Qwen4-35B-A3B-4bit`）；`agent_definition` **16 个全部 active**；`ontology_class` 249 / `ontology_property` 10405 / `ontology_metric` 12 / `kpi_catalog` 12 / `data_domain` 5；`business_rule_set` **0 行** | `evidence/04` §5 |
| ⚠️ 注册目录 ≠ 获准 | `llm_config` 有 4 个 active 但**无获准授权登记**（审批项 `B6/D03-MODEL`，D01 已记）；`business_rule_set` 0 行 ⇒ **规则链不可执行** | D01 `approval-checklist.csv` |

⇒ **去重口径**（R19 已定）：只计 `approved` + 有批准人 + 有独立真值的**唯一题号**；
空集 / 未批准 / 仅候选意图**不进分母**；重复题号 ⇒ **整表拒收 exit 2**（不是去重后继续）。

## 9　交付形态

六件套 + 2 个证据目录：

```
Harness/changes/2026-12-31-q4-b05-three-db-semantic/
├── baseline.md    ← 基线 / 环境 / 复用 / 明确不做 / 术语口径
├── design.md      ← 本文件
├── tasks.md       ← 任务书逐条落地矩阵
├── verification.md← 实测命令 / 退出码 / 结论 / 待验清单
├── rollback.md    ← 回退（本包零生产改动，可全量丢弃）
├── summary.md     ← 结论 + 交接 B06 + 责任签认清单
├── evidence/
│   ├── 01-port-probe.log            端口 + Oracle 服务层 + MySQL banner
│   ├── 02-pg-reference-semantics.log PG 参照库逐表结构/语义/缺陷分布/样本
│   ├── 03-int06-pg-leg-reproduce.log PG 腿实跑 + dry-run + 负面用例 + 300 题空集
│   └── 04-readonly-env-inventory.log 授权模型实测 + 5433 只读核对
└── deliverables/
    └── b06-precheck-table.md         预检表 + 三库语义口径 + 正式运行参数
```

## 10　不可逆性

本包**无不可逆动作**：
- 未建账号、未改授权、未建/删库、未发布、未合并、未推 main。
- 唯一写入是**隔离测试库** `qa_metadata_test_q4b05` 内的 `int06` / `int06_other` schema（INT-06 夹具，18/9/1/1 行）——
  该 schema 由脚本 `--load` 幂等重建，删除即回退。
- 5433 与所有外部实例**零写入**。
