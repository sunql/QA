# Q4-B06 · summary ｜ 三库45例与300题正式语义验收（PG 腿授权实测）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B06_三库45例与300题正式语义验收.md`
> 分支：`feat/q4-b06-three-db-semantic-acceptance` ｜ 基点/执行 HEAD：`f004db42b7ff478c099be8904f272cadd24f5e35`
> K 候选：`e3255fdb880e106651b32f470e050e16d93bdef5`（INT-06 相关脚本/夹具与本次 HEAD 零差异）
> 日期：2027-01-01 ｜ 性质：授权实测 ｜ **状态：DONE_WITH_CONCERNS**

---

## 1　一句话结论

按用户裁定（2027-01-01，**只做 PG 腿**）：

- **PG 腿 15 例正式通过**：隔离库 `qa_metadata_test_q4b06 @ localhost:5434`（PostgreSQL **16.14**、alembic 0235）
  实跑 `int06_crossdb_drill.py --dialect postgresql --load --emit-csv --compare` ⇒ **exit 0**，
  `场景数：15；与参照不一致：0`，CSV 15 行 `status=match`、`digest == expectedDigest` 逐行成立；
- **Oracle / MySQL 两库 15 例 = `BLOCKED / not_executed`**（缺获准隔离实例、夹具库/owner、装载账号；
  **未登录、未查询、未 mock、未用 PG 替代**）；
- **300 题 = `unknown`**（空集，唯一题数 0；脚本 **exit 3**，9 行 summary 全 unknown；**不得算 0、不得算通过**）；
- **G3 本包结论 = 不可判**（仅 PG **15/45**；300 题 unknown）。

---

## 2　逐项验收登记（05 表）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| PG 腿 15 例正式验收 | `f004db42`（K `e3255fdb`）；无新镜像 | 隔离库 `qa_metadata_test_q4b06`；PG 16.14；alembic 0235；参照 sha256 `568dcc5c…` | `drill.py --dialect postgresql --dsn 'postgresql://qa_user:<redacted>@localhost:5434/qa_metadata_test_q4b06' --load --emit-csv … --compare …`；预期 exit 0 且 15/15 相等 | **exit 0**；`场景数：15；与参照不一致：0`；15 行全 match | `evidence/02`；`deliverables/int06-pg-run.csv` | **通过（15/15，正式成绩 15/45）**；复验：同库同参照重跑 exit 0 |
| 夹具装载闸 / 运行后状态 | 同上 | 同上 | 四表行数 18/9/1/1；public 187 不变 | ✅ 18/9/1/1；public 187；schemas=`int06,int06_other,public` | `evidence/06` | **通过** |
| Oracle 15 例 | 同上 | 未获准（未登录未发 SQL） | 应 `--dialect oracle --load …`；仅 dry-run + TCP 探针 | **not_executed / BLOCKED**；dry-run exit 0 | `evidence/04` | **BLOCKED**；责任：DBA + 发布负责人 + 安全/业务负责人；补验：获准实例+账号+owner 后 exit 0/15 match |
| MySQL 15 例 | 同上 | 未获准（未登录未发 SQL） | 应 `--dialect mysql --load …`；仅 dry-run + TCP 探针 | **not_executed / BLOCKED**；dry-run exit 0 | `evidence/04` | **BLOCKED**；责任：DBA + 安全负责人；补验：获准实例+`int06`/`int06_other` 库+装载账号后 exit 0/15 match |
| 300 题语义识别率 | 同上 | 空清单（唯一题数 0） | `int06_semantic_accuracy.py --semantic-set 空清单 --emit-csv …`；预期 exit 3 / unknown | **exit 3**；9 项全 unknown | `evidence/03`；`deliverables/semantic-accuracy-300-unknown.csv` | **不可判 / unknown**；责任：A5 + 业务负责人（`A-07`/`B4/B05-300`）；补验：300 题批准集到位重跑 |
| 负面用例 | 同上 | — | 缺 DSN / 未知方言 / 不可达 / 语义集缺失 | exit 2 / 2 / 1（无 CSV）/ 2 | `evidence/04` §3、`evidence/07`、`evidence/03` §2 | **通过** |
| 与 A03 核对模型/工具停用恢复 | 同上 | 5433 只读：`llm_config` 7/4 active；`agent_tool_config` 17（13/4） | 代码只读 + 5433 SELECT + 引用 A03 | 与 A03 一致；W-7 跨进程运行时实测未做 | `evidence/05` | **核对通过**；未闭合项见 §4 |
| 无越权 / 5433 零写入 | 同上 | 5433 仅 SELECT | 复核无 `int06*` schema、`qa_business` 行数不变 | ✅ `(none)`；19/14/5 | `evidence/06` | **通过** |
| 交 A06、D08 原始评分与 G3 判定 | — | — | 45 行记录 + 54 行证据表 + 判定件 + manifest | 已产出 | `deliverables/handoff-a06-d08-g3-judgment.md` | **已交付；G3 = 不可判** |
| 提交前 `git diff --check` | — | — | `git diff --check` | 通过（rc=0） | `logs/commands.log` | **通过** |

---

## 3　正式成绩与 G3 判定

| 口径 | 分子 / 分母 | 成绩 / 状态 |
|---|---|---|
| 三库 45 例 | **15 / 45** | PG **15/15 通过**；Oracle 0/15 `not_executed`；MySQL 0/15 `not_executed` |
| 300 题语义识别率 | unknown / unknown（唯一题数 0） | **unknown（exit 3）** |
| 语义 ≥95% | 无分母 | **不可判** |
| 模型计量 | — | 基础设施在（A03 核对 + 1 缺陷已修）；4 active 端点未获准、3/4 零单价、4 套词表、无本期样本 ⇒ 不可签通过 |
| 工具停用恢复 | — | 代码级 fail-closed 已核对；跨进程运行时实测（A03 W-7）未做 ⇒ 待验 |
| **G3** | — | **不可判（不得签通过）** |

逐条产物：
- `deliverables/dialect-execution-record-b06.csv`（45 行：15 PG 正式 + 15 Oracle 占位 + 15 MySQL 占位）
- `deliverables/b06-acceptance-evidence.csv`（54 行：45 三库 + 9 行 300 题 unknown）
- `deliverables/int06-pg-run.csv`（PG 腿原始 `--emit-csv`，15 行全 match）
- `deliverables/semantic-accuracy-300-unknown.csv`（300 题空集原始输出，9 行全 unknown）
- `deliverables/handoff-a06-d08-g3-judgment.md`（交 A06 / D08）
- `deliverables/b06-run-manifest.json`（版本/退出码/摘要/文件 sha256）

---

## 4　未关问题（concerns，如实登记）

| # | 问题 | 缺什么 | 谁能解 | 后果 / 复验条件 |
|---|---|---|---|---|
| W-1 | **Oracle 15 例 BLOCKED** | 获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner（+ 11g 裁定） | DBA + 发布负责人 + 安全/业务负责人 | 三库等价不可证；G3 不可判；补验：实跑 exit 0/15 match |
| W-2 | **MySQL 15 例 BLOCKED** | 获准隔离实例 + `int06`/`int06_other` 库 + 可 CREATE/DROP 装载账号（demo 口令未交付且不得替代） | DBA + 安全负责人 | 同上；补验：实跑 exit 0/15 match |
| W-3 | **300 题批准语义集为空** | 300 题 `questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus` 冻结集 | A5 + 业务负责人（`A-07` / `B4/B05-300`） | 语义 ≥95% 永久无分母；`exit 3` 不得记 0/通过 |
| W-4 | **PG 正式参照源书面确认（`B4/B05-PG`）待补** | 参照口径/可见表/有效期书面确认 | 业务负责人 + 发布负责人 | 本次按用户裁定以隔离库 + INT-06 参照摘要出 PG 腿正式成绩；治理口径待签字 |
| W-5 | **PG 侧无只读账号** | 5433/5434 均无 `qa_readonly`（唯一可登录 `qa_user` 为 superuser，B05 W6） | DBA | 「只读」无库侧强制；本次仅用于隔离库且 5433 只 SELECT |
| W-6 | **A03 W-7 工具停用跨进程运行时实测未做** | 获准环境停用→旧会话/缓存→再调（409/`AGENT_UNAVAILABLE`）→恢复实测 | B06 / D08 | G3「工具停用恢复」待验；补验条件已写 `evidence/05` |
| W-7 | **模型端点未获准 / 零单价 / 词表四套** | 获准登记位与批文、补齐成本单价、统一 `cost_source` | 环境方 + A 线 + 模型成本责任方 | G3「模型计量」不可签通过（A03 U-1/U-2/U-8） |
| W-8 | **02 台账 `Q4-B06` 行未更新** | 台账编辑 | 主控 / D10 | 本包按派单纪律只提交本包目录；台账不同步 |

---

## 5　纪律自查

- ✅ 不写共享 5433（全部 SELECT）；不写任何 Oracle/MySQL 实例（未登录）；
- ✅ 唯一写入 = 本包隔离库 `qa_metadata_test_q4b06` 的 `int06`/`int06_other` 夹具 schema；public 187 不变；
- ✅ 口令/凭据不进仓库或产物（DSN 一律 `<redacted>`）；
- ✅ 不用 PG 替代 Oracle/MySQL、不 mock、不代签；
- ✅ 空集不算通过、不写 0；不用 synthetic 冒充 300 题批准集；
- ✅ 不改产品代码/配置/授权数据/CI/镜像；不 push / 不开 PR / 不合并 / 不改 main；
- ✅ 每条证据含命令、退出码、SHA 与产物路径；失败记录保留（`evidence/03` synthetic 反例、`evidence/04` 不可达负例、`evidence/07` 配置错误）。

---

## 6　提交记录

| 项 | 值 |
|---|---|
| 分支 | `feat/q4-b06-three-db-semantic-acceptance` |
| 基点 / 执行 HEAD | `f004db42b7ff478c099be8904f272cadd24f5e35`（= 当时 origin/main） |
| 提交内容 | `Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance/`（六件套 + `tools/` + `evidence/01–07` + `logs/commands.log` + `deliverables/`） |
| 边界 | 只提交本包目录；未 push、未开 PR、未合并、未改 main |
| 02 台账 | 未改（见 W-8） |

---

## 附　本包目录清单

| 路径 | 内容 |
|---|---|
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套 |
| `tools/run_pg_leg.py` | PG 腿运行器（隔离库守卫 + 脱敏 DSN） |
| `tools/build_acceptance_records.py` | 生成 45 行记录与 54 行逐条证据 CSV |
| `evidence/01-env-baseline.log` | git/版本/参照摘要/双库基线 |
| `evidence/02-pg-leg-run.log` | PG 腿正式实跑（exit 0 / 15 match） |
| `evidence/03-semantic-300-unknown.log` | 300 题空集（exit 3 / unknown）+ 缺失路径（exit 2）+ synthetic 反例 |
| `evidence/04-oracle-mysql-blocked.log` | Oracle/MySQL BLOCKED（端口探针/dry-run/不可达负例/缺口与责任） |
| `evidence/05-a03-model-tool-crosscheck.log` | 与 A03 核对模型/工具停用恢复与计量 |
| `evidence/06-post-run-state.log` | 运行后夹具行数 / public 187 / 5433 零写入 |
| `evidence/07-negative-cases.log` | 缺 DSN / 未知方言 exit 2 |
| `logs/commands.log` | 命令与退出码清单 |
| `deliverables/*.csv` / `*.md` / `*.json` | 45 行记录、54 行证据表、原始输出、G3 交接件、运行清单 |
