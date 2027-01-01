# Q4-B06 · baseline ｜ 三库45例与300题正式语义验收（PG 腿授权实测）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B06_三库45例与300题正式语义验收.md`
> 分支：`feat/q4-b06-three-db-semantic-acceptance` ｜ 基点（执行时 HEAD = main）：`f004db42b7ff478c099be8904f272cadd24f5e35`
> 日期：2027-01-01 ｜ 性质：**授权实测**（正式成绩只覆盖用户裁定允许的 PG 腿）
> 上游：Q4-B04（K 锁定）、Q4-B05（三库语义集与只读环境准备）、Q4-D01（授权缺口）、Q4-A03（模型/工具/计量）、R19 / INT-06

---

## 1　用户裁定（2027-01-01）——本包执行边界

用户明确裁定：

1. **本包只做 PG 腿**：对 PostgreSQL 腿出**正式成绩 15/15（三库口径 15/45）**；
2. **Oracle / MySQL 两库 15 例如实记 `BLOCKED / not_executed`**——缺获准隔离实例、夹具库/owner、装载账号；
   **不得用 PG 结果替代、不得 mock、不得代签、不得虚假通过**；
3. **300 题**如实记 **`unknown`**（唯一题数 = 0，脚本 `exit 3` / 分母 unknown）——**不得写 0、不得算通过**；
4. **G3 本包结论 = 不可判**（仅 PG 15/45；300 题 unknown）。

---

## 2　执行基线

| 项 | 值 | 取证 |
|---|---|---|
| worktree | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-b06` | `pwd` |
| 分支 | `feat/q4-b06-three-db-semantic-acceptance` | `git rev-parse --abbrev-ref HEAD` |
| 执行 HEAD | `f004db42b7ff478c099be8904f272cadd24f5e35`（= 当时 origin/main） | `git rev-parse HEAD origin/main` |
| K 候选代码 SHA（引用 B04） | `e3255fdb880e106651b32f470e050e16d93bdef5` | `Harness/changes/2026-12-31-q4-b04-candidate-lock/K清单.md` §15 |
| INT-06 脚本/夹具相对 K 候选的差异 | **空**（`backend/app/tests/int06`、`backend/scripts/int06_crossdb_drill.py`、`backend/scripts/int06_semantic_accuracy.py`） | `git diff --stat e3255fdb..HEAD -- ...`（`evidence/01`） |
| 工作区 | 干净（仅本包未跟踪产物目录） | `git status --short` |
| 共享 5433（`qa_metadata` / `qa_business`） | **只读 SELECT，零写入** | `evidence/01`、`evidence/06` |

### 2.1　环境基线

| 用途 | 库 | 主机:端口 | 授权/使用 | 本包实际使用 |
|---|---|---|---|---|
| 本包专用隔离库（唯一写入目标） | `qa_metadata_test_q4b06`（alembic `0235`，public `187` 表） | `localhost:5434`（容器 `qa-pg-a1`，PostgreSQL **16.14**） | 隔离测试库；本包专用 | ✅ 装载 INT-06 夹具 + 跑 PG 腿 15 场景 |
| 共享元数据库（只读） | `qa_metadata`（alembic `0235`，PostgreSQL 16.15） | `localhost:5433` | **只读 SELECT** | ✅ 只做 A03 模型/工具登记现状核对 |
| 共享业务库（只读） | `qa_business`（`business` 3 表：19/14/5） | `localhost:5433` | **只读 SELECT** | ✅ 只核对行数未被改动 |
| Oracle（未获准） | THBI `X3V71ORA`（19c，生产业务库，DBA 角色）/ LQ-Supply（不可达） | `192.168.205.70:1521` / `10.179.1.81:1522` | **未获准：未登录、未发 SQL** | ❌ 15 例 `not_executed`；仅 TCP 探针 + `--dry-run` |
| MySQL（未获准） | SRM-TH-01（8.0.34，生产业务库）/ 本地 demo（8.0.46） | `10.10.101.55:3306` / `127.0.0.1:3306` | **未获准：未登录、未发 SQL** | ❌ 15 例 `not_executed`；仅 TCP 探针 + `--dry-run` |
| 参照摘要 | `Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json` | — | 只读 | ✅ sha256 `568dcc5c8378633ec59598a3bdd3f69e69b45831354f9f3400989a2179a00fb5`；15 digest |

驱动/运行时：Python 3.12.16（`backend/.venv`）、asyncpg 0.31.0、aiomysql 0.3.2、oracledb 4.0.2。

### 2.2　运行前状态（`evidence/01`）

- 5434 `qa_metadata_test_q4b06`：`alembic = 0235`、`public_tables = 187`、`schemas = public`（**无** `int06`/`int06_other`）。
- 5433 `qa_metadata`：`llm_config = 7`（active 4）、`agent_tool_config = 17`（enabled 13 / disabled 4）。
- 5433 `qa_business`：`PORDER=19` / `PORDERQ=14` / `BPSUPPLIER=5`。

---

## 3　复用清单（已完成不重做）

| 上游 | 复用内容 | 本包动作 |
|---|---|---|
| **Q4-B05**（`2026-12-31-q4-b05-three-db-semantic`） | 三库四层口径（端口通/服务活/账号只读/正式获准）、端口与只读身份结论、`b06-precheck-table.md`、`evidence/01–04` | **引用**其 Oracle/MySQL 阻断结论与只读身份实测；本包独立复核端口与 **PG 腿正式实跑** |
| **Q4-B04**（`2026-12-31-q4-b04-candidate-lock`） | K 清单（候选 `e3255fdb`、冻结镜像、依赖锁指纹、三轮 CI、签发记录） | 作为候选基线引用；记录 K 与本次执行 HEAD 的差异（仅 docs/test infra，INT-06 相关零差异） |
| **INT-06**（`2026-12-27-v152-int-06`） | `pg-reference-digests.json`（15 场景参照摘要）、`handover-int06.md` | **15 项 digest 逐项比对基准**（PG 腿 15/15 match） |
| **R19**（`2026-12-27-v152-r19`） | `dialect-execution-record.csv`（45 行结构）、`semantic-accuracy.csv`（9 行 unknown）、`semantic-set-empty-inventory.csv`、`handover-r19.md` | 沿用 45 行记录结构与 300 题输入契约；语义集空清单用于正式实跑（exit 3） |
| **Q4-A03**（`2026-12-31-q4-a03-model-gateway-metering`） | 模型编排/工具网关/计量回归结论（`summary.md`、`verification.md`、`evidence/01–04`） | **交叉核对**模型/工具停用与恢复、计量登记现状（`evidence/05`） |
| **Q4-D01**（`2026-12-31-q4-d01-authorization-continuation`） | `approval-checklist.csv`（`B4/B05-ORA`、`B4/B05-MYSQL`、`B4/B05-PG`、`B4/B05-300`、`A04-300`） | 沿用审批 ID、责任角色与补验条件，不改批、不代签 |

---

## 4　本包明确不做

1. ❌ 不写共享 5433（`qa_metadata` / `qa_business`）；本包对 5433 的全部语句均为 **SELECT**。
2. ❌ 不登录、不查询、不写入任何 Oracle / MySQL 实例（生产源未获准）；两库 15 例只记 `BLOCKED / not_executed`。
3. ❌ 不用 PG 结果替代 Oracle/MySQL，不用 mock / `--dry-run` 编译级替代运行通过。
4. ❌ 不伪造 300 题语义集，不把空集（unknown / exit 3）写成 0 或通过，不用 synthetic 样例/40 题名册冒充。
5. ❌ 不改产品代码、不改配置/授权数据、不改 CI 基线、不构建/替换镜像。
6. ❌ 不 push、不开 PR、不合并、不改 main；只在分支上本地提交。
7. ❌ 不代签 G3 / G1–G5；只交原始评分与判定依据给 A06、D08。

---

## 5　口径定义（沿用 B05，避免「通」被读成「获准」）

| 词 | 定义 |
|---|---|
| **正式成绩** | 在隔离环境实际执行、退出码 0/符合预期、且包含逐条可追溯证据的结果 |
| **BLOCKED / not_executed** | 未获授权或资源缺失，**未执行**；不计入通过，不给分数（不是 0 分） |
| **unknown** | 分母不存在（空集/未批准）；**不是 0，不是通过** |
| **不可判** | 缺少必要输入（库或题集），既不能判通过也不能判失败 |
| **已获准** | 业务/发布/DBA/安全书面批准（实例性质 + 只读/装载账号 + 表范围 + 有效期） |
