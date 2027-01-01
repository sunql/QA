# Q4-B06 · tasks ｜ 任务清单与完成状态

日期：2027-01-01 ｜ 分支 `feat/q4-b06-three-db-semantic-acceptance` ｜ 基点/执行 HEAD `f004db42`

---

## 1　任务书 §2 执行步骤

| # | 任务书要求 | 落地动作 | 状态 | 证据 |
|---|---|---|---|---|
| §2.1 | 按下述原包运行，逐库保留方言差异、实际快照及脱敏输出 | PG 腿：隔离库 `qa_metadata_test_q4b06` 实跑 `int06_crossdb_drill.py --dialect postgresql --load --emit-csv ... --compare ...`，保留 CSV 与脱敏命令行 | **PG 完成（15/15 match，exit 0）** | `evidence/01`、`02`、`06`；`deliverables/int06-pg-run.csv` |
| §2.1 | 逐库（Oracle / MySQL） | 无获准隔离实例/账号/owner ⇒ 如实记 `BLOCKED / not_executed`；仅端口探针 + 编译级 dry-run；未登录未发 SQL | **BLOCKED（如实登记）** | `evidence/04`；`deliverables/dialect-execution-record-b06.csv` |
| §2.2 | 与 A03 核对模型、工具停用与恢复 | 代码只读核对 + 5433 只读 SELECT 核登记现状；引用 A03 T2/T3/T4 与 U-1/U-2/U-8/W-7 | **完成（含未闭合项登记）** | `evidence/05`；`design.md` §5 |

## 2　任务书 §3 验收与负面用例

| # | 要求 | 落地动作 | 状态 | 证据 |
|---|---|---|---|---|
| §3.1 | 三库各 15 例与 300 道有效批准样本分开统计 | 45 行记录与 300 题 9 行 summary 分表/分 `category` 统计，不合并 | **完成** | `deliverables/b06-acceptance-evidence.csv`（category=three_db_45 / 300q_semantic） |
| §3.1 | 语义 ≥95% | 300 题空集 → 分母 unknown；无阈值可判 | **不可判（unknown，exit 3）** | `evidence/03` |
| §3.1 | 无越权 | 仅本包专用 5434 隔离库写入；5433 只 SELECT；未触 Oracle/MySQL；未改权限数据 | **完成（边界核对通过）** | `evidence/01`、`06` |
| §3.1 | 空集为未知 | 空清单实跑 exit 3 / 9 行全 unknown；不写 0、不算通过 | **完成** | `evidence/03` |
| 负面用例 | 缺 DSN / 未知方言 exit 2；不可达 exit 1 无 CSV；语义集缺失 exit 2；空集 exit 3 | 逐条实跑并记录 | **完成** | `evidence/04` §3、`evidence/07`、`evidence/03` §2 |

## 3　任务书 §4 交付与交接

| # | 要求 | 落地动作 | 状态 | 证据 |
|---|---|---|---|---|
| §4 | 交 A06、D08 原始评分和 G3 判定依据 | `deliverables/handoff-a06-d08-g3-judgment.md` + 54 行逐条证据 CSV + 45 行记录 CSV | **完成** | `deliverables/` |

## 4　任务书 §5 回退

| # | 要求 | 落地动作 | 状态 | 证据 |
|---|---|---|---|---|
| §5 | 撤销临时测试连接，不修改源表 | 无持久“临时测试连接”对象（DSN 仅进程内）；本包无源表改动；隔离库夹具 schema 清理步骤见 `rollback.md`；5433 零写入已复核 | **完成** | `rollback.md`、`evidence/06` |

## 5　继承的正式执行要求（B06 任务书）

| # | 要求 | 落地动作 | 状态 |
|---|---|---|---|
| 1 | 对照 R19 Harness 及 `int06_semantic_accuracy.py`；以批准语义集和 `--semantic-set` / `--emit-csv` 执行，空集不得得出成绩 | 空清单实跑：exit 3 / unknown；输出 `deliverables/semantic-accuracy-300-unknown.csv` | **完成（如实记 unknown）** |
| 2 | PG/Oracle/MySQL 各 15 条原 R19 用例在真实只读授权环境运行；记录版本、SQL 方言、字段映射、同语义结果、错误、拒绝和注册/模型版本。此前仅 PG 有记录，其他两库必须实测或 BLOCKED | PG：16.14 隔离库实跑 15/15；Oracle/MySQL：BLOCKED（缺口、责任、补验条件齐备）；记录方言/映射/版本/注册/模型版本 | **PG 完成；两库 BLOCKED** |
| 3 | 核对 G3 300 批准样本、统计口径及模型/Agent/注册目录关联；按原 G3 同一候选运行。缺数据申请，不扩建 DW、不接未批准生产源 | 300 集缺失（盘点全仓仅空清单 + synthetic）；未扩建 DW、未接未批准源；K 候选对齐核对；模型/注册目录现状引用 B05/A03 | **缺数据如实登记；未越界** |

## 6　自建执行任务（B06-xx）

| ID | 任务 | 状态 | 证据 |
|---|---|---|---|
| B06-01 | 核对 worktree / 分支 / HEAD / origin/main 与 K 候选；确认 INT-06 脚本与 K 零差异 | **DONE** | `evidence/01` |
| B06-02 | 核对隔离库 `qa_metadata_test_q4b06` 状态（0235 / 187 / 无 int06 schema）与参照摘要 sha256 | **DONE** | `evidence/01` |
| B06-03 | 编写隔离库守卫运行器 `tools/run_pg_leg.py`（防误连 5433、DSN 脱敏） | **DONE** | `tools/run_pg_leg.py` |
| B06-04 | 正式执行 PG 腿 15 场景（`--load --emit-csv --compare`） | **DONE（exit 0，15/15 match）** | `evidence/02`；`deliverables/int06-pg-run.csv` |
| B06-05 | 核对夹具装载行数（18/9/1/1）与运行后状态（public 187 不变） | **DONE** | `evidence/06` |
| B06-06 | Oracle / MySQL 15 例阻断登记（端口探针 + dry-run + 不可达负例 + 缺口/责任/补验条件） | **DONE（BLOCKED 如实记）** | `evidence/04` |
| B06-07 | 300 题空集盘点与实跑（exit 3 / unknown；缺失路径 exit 2；synthetic 仅反例） | **DONE（unknown 如实记）** | `evidence/03` |
| B06-08 | 与 A03 交叉核对模型/工具停用恢复与计量（代码 + 5433 只读） | **DONE** | `evidence/05` |
| B06-09 | 生成 45 行记录 CSV 与 54 行逐条证据 CSV（防伪：PG 未全 match 拒绝产出） | **DONE** | `tools/build_acceptance_records.py`；`deliverables/*.csv` |
| B06-10 | 负面用例（缺 DSN / 未知方言 exit 2，无 CSV） | **DONE** | `evidence/07` |
| B06-11 | 5433 零写入复核（无 int06 schema、`qa_business` 行数不变） | **DONE** | `evidence/06` |
| B06-12 | 六件套 + 交接件 + manifest + 提交前 `git diff --check` | **DONE** | 本目录；`logs/commands.log` |

## 7　明确未做 / 未改

- **未改任何产品代码**（`backend/`、`frontend/` 零改动）；因此无需 `ruff check` / pytest（本包性质为授权实测，无代码变更）。
- **未改** 配置/授权数据（`llm_config` / `agent_tool_config` / `data_permission_grant` / `system_config` 等零写入）。
- **未 push / 未开 PR / 未合并 / 未改 main**。
- **未更新** `docs/1230/.../02_四线派单与交付台账.csv`（按派单纪律只提交本包产物目录；台账由主控/D10 维护）。
- **未做** A03 W-7 的「工具停用跨进程运行时实测」（原因：需改配置数据且属 B06/D08 后续获准环境；已在 `evidence/05` 与 `verification.md` 记待验）。
