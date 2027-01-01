# Q4-B06 · verification ｜ 验收记录（05 表模板）

日期：2027-01-01 ｜ 分支 `feat/q4-b06-three-db-semantic-acceptance` ｜ 执行 HEAD `f004db42`
环境：隔离库 `localhost:5434/qa_metadata_test_q4b06`（PostgreSQL 16.14，alembic 0235，public 187）｜
共享库 `localhost:5433`（**只读 SELECT**）｜Oracle / MySQL **未登录、未查询、未写入**

---

## 1　每包提交记录（根目录 05 表模板）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| §2.1 PG 腿 15 例正式验收 | 执行 HEAD `f004db42`；K 候选 `e3255fdb`（INT-06 脚本/夹具与 K 零差异）；未构建新镜像 | 隔离库 `qa_metadata_test_q4b06`；PG 16.14；alembic 0235；参照摘要 sha256 `568dcc5c…`（15 digest） | `cd backend && .venv/bin/python scripts/int06_crossdb_drill.py --dialect postgresql --dsn 'postgresql://qa_user:<redacted>@localhost:5434/qa_metadata_test_q4b06' --load --emit-csv deliverables/int06-pg-run.csv --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json`；预期 exit 0、15 场景 digest 与参照逐项相等 | **exit 0**；`场景数：15；与参照不一致：0`；CSV 15 行 `status=count({'match':15})`、`digest==expectedDigest` 逐行成立 | `evidence/02`；`deliverables/int06-pg-run.csv`（sha256 `6c3db8ef…`） | **通过（PG 腿 15/15 正式实测）**；责任人：B06 执行、D08/A06 复核；复验条件：同库同参照重跑 exit 0 且 15 行全 match |
| §2.1 夹具装载闸与运行后状态 | 同上 | 同上；夹具行数闸 | `psql … SELECT count(*)` 四表；预期 order 18 / receipt 9 / other 1+1；public 187 不变 | **order=18 / receipt=9 / other_order=1 / other_receipt=1**；`public_tables=187`；新增 schema `int06,int06_other` | `evidence/06` | **通过** |
| §2.1 Oracle 15 例 | 同上（**未执行**） | 无（未获准实例；未登录未发 SQL） | 本应 `--dialect oracle --load --emit-csv … --compare …`；实际仅 `--dry-run`（exit 0）+ TCP 探针 + 本机不可达负例 | **`not_executed` / BLOCKED**；dry-run exit 0；不可达负例 exit 1 且**无 CSV** | `evidence/04`；`deliverables/dialect-execution-record-b06.csv` | **BLOCKED（无正式成绩，不得用 PG 替代）**；责任：DBA（获准隔离实例+只读/装载账号+`INT06`/`INT06_OTHER` owner）+ 发布负责人（11g 裁定）+ 安全/业务负责人（授权）；复验条件：实例账号到位后实跑 exit 0 且 15 行全 match |
| §2.1 MySQL 15 例 | 同上（**未执行**） | 无（未获准实例；未登录未发 SQL） | 本应 `--dialect mysql --load --emit-csv … --compare …`；实际仅 `--dry-run`（exit 0）+ TCP 探针 | **`not_executed` / BLOCKED**；dry-run exit 0 | `evidence/04`；`deliverables/dialect-execution-record-b06.csv` | **BLOCKED（无正式成绩，不得用 PG 替代）**；责任：DBA（获准隔离实例+`int06`/`int06_other` 库+可 CREATE/DROP 装载账号）+ 安全负责人（授权）；复验条件：同上 |
| §3.1 300 题正式语义识别率 | 执行 HEAD `f004db42`；脚本与 K 零差异 | 输入 = `semantic-set-empty-inventory.csv`（**空清单，唯一题数 0**） | `.venv/bin/python scripts/int06_semantic_accuracy.py --semantic-set ../Harness/changes/2026-12-27-v152-r19/deliverables/semantic-set-empty-inventory.csv --emit-csv ../…/deliverables/semantic-accuracy-300-unknown.csv`；预期 exit 3 / 分母 unknown | **exit 3**；`分母=unknown；识别题数=unknown；错误题数=unknown；识别率=unknown；与95%差距=unknown；结论=unknown`；CSV 9 行 summary 全 unknown（仅 `targetPercent=95.00%`） | `evidence/03` §1；`deliverables/semantic-accuracy-300-unknown.csv`（sha256 `6db1fe66…`） | **不可判 / unknown（不得算 0、不得算通过）**；责任：A5 + 业务负责人（`A-07` / `B4/B05-300`）；复验条件：提供并冻结 300 题批准语义集后重跑，`denominator` 非 unknown 且 `result=pass` |
| §3.1 负例 · 语义集缺失路径 | 同上 | — | `--semantic-set <不存在路径>` | **exit 2**（配置错误：语义集文件不存在） | `evidence/03` §2 | **通过（拒绝且不伪造）** |
| §3.1 负例 · 缺 DSN / 未知方言 | 同上 | — | `drill.py --dialect oracle --load --emit-csv`（无 DSN）；`INT06_DIALECT=sqlite` | 各 **exit 2**；均**无 CSV** | `evidence/07` N1/N2 | **通过** |
| §3.1 负例 · 不可达（本地 127.0.0.1:1521） | 同上 | — | `INT06_DIALECT=oracle INT06_DSN='oracledb://<user>:<redacted>@127.0.0.1:1521/?service_name=FREE' … --load --emit-csv /tmp/… --compare …` | `执行失败：DPY-6005 … Connection refused`；**exit 1**；**CSV 不存在** | `evidence/04` §3 | **通过（失败不伪造产物）** |
| §3.1 300 题 synthetic 反例（**不记成绩**） | 同上 | 4 行合成样例（批准人 `synthetic-*`） | 仅用于演示脚本公式/正反例 | exit 1；分母 4、识别 3、错误 2、识别率 50.00%、fail | `evidence/03` §3 | **不进入正式分母**；不得冒充 300 题批准集 |
| §2.2 与 A03 核对模型/工具停用恢复 | 同上 | 5433 只读：`llm_config` 7/4 active（3 个零单价）；`agent_tool_config` 17（13 enabled / 4 disabled） | 代码只读核对 + 5433 SELECT；引用 A03 T2/T3/T4、U-1/U-2/U-8/W-7 | 计数与 A03 一致；候选树含 `_addFailedRoundUsage` 与测试；工具停用实现点命中 `invalidate`/`reload_one` | `evidence/05` | **核对通过（引用）**；未闭合：模型获准登记缺位（A03 U-1）、零单价（U-2）、词表四套（U-8）、**工具停用跨进程运行时实测 W-7 待验**（责任 B06/D08） |
| §3.1 无越权 / 读写边界 | 同上 | 5433 仅 SELECT；未触 Oracle/MySQL | 复核 5433 无 `int06*` schema、`qa_business` 行数不变；隔离库 public 187 不变 | `int06_schemas_in_5433=(none)`；`int06_schemas_in_qa_business=(none)`；`PORDER=19/PORDERQ=14/BPSUPPLIER=5`；`public_tables=187` | `evidence/06` | **通过（零越权写入）** |
| §4 交 A06、D08 原始评分与 G3 判定依据 | — | — | 产出 45 行记录、54 行逐条证据表、G3 判定件、manifest | 已产出（见下 §3） | `deliverables/` | **已交付；G3 结论 = 不可判** |
| §5 回退 | — | — | 无源表改动；隔离库夹具清理脚本见 `rollback.md` | 5433 零写入已复核；本包目录可 `git rm`/`git revert` | `rollback.md`、`evidence/06` | **通过** |
| 提交前 `git diff --check` | — | — | `git diff --check` | 见 §5 | — | **通过** |

---

## 2　正式成绩（原始评分）

| 口径 | 分子 / 分母 | 成绩 | 说明 |
|---|---|---|---|
| **三库 45 例** | **15 / 45** | PG 腿 15/15 通过（与参照逐项相等）；Oracle 0/15 `not_executed`；MySQL 0/15 `not_executed` | 仅 PG 腿出正式成绩（用户裁定） |
| **300 题语义识别率** | `unknown` / `unknown`（唯一题数 0） | **unknown（exit 3）** | 不得写 0、不得算通过 |
| **语义 ≥95%** | 无分母 | **不可判** | 需 A5 / 业务负责人批准语义集 |
| **G3 综合** | — | **不可判（不得签通过）** | 见 `deliverables/handoff-a06-d08-g3-judgment.md` |

逐库状态：

| 库 | 已执行 / 总例 | 通过 | 状态 | 退出码 | 阻断原因 / 责任 |
|---|---:|---:|---|---|---|
| PostgreSQL | 15 / 15 | **15** | **通过（正式）** | 0 | —（生效边界：隔离库 `qa_metadata_test_q4b06`） |
| Oracle | 0 / 15 | 0 | **BLOCKED / not_executed** | 未运行（dry-run 0） | 无获准隔离实例/只读与装载账号/`INT06`+`INT06_OTHER` owner；11g 未裁定。责任：DBA + 发布负责人 + 安全/业务负责人 |
| MySQL | 0 / 15 | 0 | **BLOCKED / not_executed** | 未运行（dry-run 0） | 无获准隔离实例/`int06`+`int06_other` 库/可 CREATE·DROP 装载账号；demo 口令未交付且不得替代。责任：DBA + 安全负责人 |
| 300 题 | 0 / unknown | — | **unknown** | **3** | 300 题批准语义集为空（唯一题数 0）。责任：A5 + 业务负责人 |

---

## 3　G3 判定依据（交 A06、D08；详见 `deliverables/handoff-a06-d08-g3-judgment.md`）

- **三库**：15/45（PG 15/15；Oracle 0/15 not_executed；MySQL 0/15 not_executed）⇒ 不满足「三库各 15」。
- **300 题**：分母 `unknown`（空集，exit 3）⇒ 不能计算识别率，不能判 ≥95%。
- **模型计量**：A03 已确认 37 条调用路径记录点 + 修复 L4 失败轮漏记；但 4 个 active 端点未获准登记、3/4 零单价、4 套 `cost_source` 词表；本包无 300 题计量样本 ⇒ 不可签通过。
- **工具停用恢复**：A03 代码级 fail-closed 核对通过；跨进程运行时实测（W-7）未做 ⇒ 待验。
- **G3 结论：不可判（仅 PG 15/45；300 题 unknown）。不得签通过。**

---

## 4　纪律自查

| 项 | 状态 | 证据 |
|---|---|---|
| 不写共享 5433（`qa_metadata` / `qa_business`） | ✅ 5433 全部语句为 SELECT；无 `int06*` schema；`qa_business` 行数不变 | `evidence/01`、`06` |
| 不写任何 Oracle / MySQL 实例 | ✅ 未登录、未查询、未写入；仅 TCP 探针 + dry-run | `evidence/04` |
| 唯一写入 = 本包隔离库 `qa_metadata_test_q4b06` | ✅ 仅 `int06`/`int06_other` 夹具 schema；public 187 不变 | `evidence/06` |
| 口令/凭据不进仓库或产物 | ✅ 所有日志 DSN 均 `<redacted>`；真实口令仅进程内从 `.env` 读取 | `evidence/02`、`logs/commands.log` |
| 不用 PG 替代 Oracle/MySQL，不 mock | ✅ 两库记 `not_executed`，evidence/CSV 明确 BLOCKED | `evidence/04`；`deliverables/*.csv` |
| 不把空集算通过/算 0 | ✅ 300 题记 unknown，exit 3；synthetic 不进入分母 | `evidence/03` |
| 不把准备完成当正式成绩 | ✅ 仅 PG 腿计正式成绩 15/45；其余 BLOCKED/unknown | 本文件 §2 |
| 不改产品代码 / CI / 配置数据 | ✅ 本包无 `backend/`、`frontend/`、`.github/` 改动 | `git status --short` |
| 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR | ✅ 仅本地分支提交；G3 记不可判 | §3 |
| 证据可复核（命令、退出码、SHA） | ✅ `logs/commands.log`、各 `evidence/*.log`、`manifest.json` | — |

---

## 5　复跑方式（可复核）

```bash
# 0) 前置：worktree .worktrees/q4-b06；backend/.env 的 DATABASE_URL 指向 5434 qa_metadata_test_q4b06
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-b06
PKG=Harness/changes/2027-01-01-q4-b06-three-db-semantic-acceptance

# 1) PG 腿正式运行（隔离库守卫 + DSN 脱敏）
python3 $PKG/tools/run_pg_leg.py $PKG/deliverables/int06-pg-run.csv ; echo "EXIT=$?"

# 2) 300 题空集（exit 3）
(cd backend && .venv/bin/python scripts/int06_semantic_accuracy.py \
  --semantic-set ../Harness/changes/2026-12-27-v152-r19/deliverables/semantic-set-empty-inventory.csv \
  --emit-csv ../$PKG/deliverables/semantic-accuracy-300-unknown.csv) ; echo "EXIT=$?"

# 3) 重建 45 行 + 54 行证据 CSV
python3 $PKG/tools/build_acceptance_records.py

# 4) 提交前空白检查
git diff --check
```

---

## 6　待验清单（缺口 · 责任 · 补验条件）

| # | 待验项 | 责任角色 | 补验条件 |
|---|---|---|---|
| V-1 | Oracle 15 例 | DBA + 发布负责人 + 安全/业务负责人 | 获准隔离实例 + 只读/装载账号 + `INT06`/`INT06_OTHER` owner（+ 11g 裁定）后实跑 exit 0 / 15 match |
| V-2 | MySQL 15 例 | DBA + 安全负责人 | 获准隔离实例 + `int06`/`int06_other` 库 + 可 CREATE/DROP 装载账号后实跑 exit 0 / 15 match |
| V-3 | 300 题批准语义集 | A5 + 业务负责人 | 提供并冻结 `questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus` 300 题；重跑 `semantic_accuracy.py`，`denominator` 非 unknown 且 `result=pass` |
| V-4 | PG 正式参照源书面确认 | 业务负责人 + 发布负责人 | `B4/B05-PG` 口径确认（本轮依据用户裁定以隔离库 + INT-06 参照摘要出 PG 腿正式成绩） |
| V-5 | PG 侧只读账号 | DBA | 两侧 5433/5434 均无 `qa_readonly`（B05 W6）；本次以隔离库 superuser `qa_user` 运行，只读最小权限未库侧强制 |
| V-6 | 模型端点获准登记 / 单价 / 词表 | 环境方 + A 线 + 模型成本责任方 | `llm_config` 获准登记位与 4 个 active 端点批准；补齐零单价；统一 `cost_source` 词表（A03 U-1/U-2/U-8） |
| V-7 | 工具停用跨进程运行时实测 | B06 / D08（A03 W-7） | 获准环境停用工具后用旧会话/旧缓存再调核对 409/`AGENT_UNAVAILABLE`，恢复 enabled 后核对恢复成功 |
| V-8 | 02 台账 `Q4-B06` 行状态 | 主控 / D10 | 按本包产物更新台账（本包按派单纪律未改 `docs/1230/.../02_*.csv`） |

---

## 7　备注（过程记录）

- `tools/run_pg_leg.py` 首次调用时因脚本自身 compare 路径相对化写法抛 `ValueError`（**未触库**）；修正后正式运行，正式结果见 `evidence/02`。
- `qa_business` 三表为**大写标识符**（`business."PORDER"` 等），查询须加引号（B05 记录一致；本包首次查询未加引号报错后改用引号，属查询写法问题，非数据变化）。
