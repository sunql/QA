# Q4-B05 · baseline ｜ 三库语义集与只读环境准备

> **性质：准备与核对。** 本包**不产正式成绩**——正式的三库 45 例 + 300 题验收是下游 **Q4-B06**（W4）。
> 唯一需求来源：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B05_三库语义集与只读环境准备.md`
> 上游交接件：`Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/handoff-b05-b08-environments.md`（Q4-D01）

---

## 1　执行基线（任务书 §6 要求的前置核对）

| 项 | 值 | 取证方式 |
|---|---|---|
| 分支 | `feat/q4-b05-three-db-semantic` | `git rev-parse --abbrev-ref HEAD` |
| 基点 HEAD | `84167252972da724d04ee12684adc4aa5e906a82` | `git rev-parse HEAD` |
| 基点标题 | `docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）` | `git log -1` |
| 基点 = main？ | ✅ 是（`84167252` 即派单时 main，W0 Wave 1 已合入） | `git log --oneline -1 main` |
| 工作区 | 干净（仅本包产物目录未跟踪） | `git status --short` → `?? Harness/changes/2026-12-31-q4-b05-three-db-semantic/` |
| `git diff --check` | 通过（rc=0） | 提交前执行 |
| 采集日期 | 2026-12-31 | — |

### 1.1 与 main 的关系

`84167252` 是本包基点，也是采集时的 main ⇒ **无位移**，本包结论对 main 直接成立。

### 1.2 并行纪律（8 包同时跑）

- 本包**未运行 pytest**（只读探测为主，不需要单测）；**未跑全量套件**，不与其他包抢同库。
- 唯一写入目标是**本包专用隔离测试库** `localhost:5434/qa_metadata_test_q4b05`（`backend/.env` 的 `DATABASE_URL` 指向它）。
- **5433（dev/prod 同库）全程只读**：本包在 5433 上执行的语句**全部是 SELECT**（`psql -c` 无 DML/DDL），
  证据逐条留在 `evidence/02` 与 `evidence/04`。
- 未改生产代码、未改 `.github/workflows/`、未改 CI 基线文件；产物只在**本包独占目录**。

## 2　环境基线

| 用途 | 库 | 主机:端口 | 授权 | 本包实际使用 |
|---|---|---|---|---|
| 本包专用测试库 | `qa_metadata_test_q4b05` | `localhost:5434` | 写（隔离测试库） | ✅ 装载 INT-06 夹具 + 跑 PG 腿 15 场景 |
| PG 参照库（只读核对） | `qa_business` | `localhost:5433` | **只读 SELECT** | ✅ 结构/语义/缺陷分布 |
| PG 元数据库（只读核对） | `qa_metadata` | `localhost:5433` | **只读 SELECT** | ✅ `data_source` / `business_object` / `semantic_release` / `alembic_version` |
| MySQL 本地 demo | `wms_demo` | `127.0.0.1:3306` | 只读探测（`qa_readonly` 口令未交付 ⇒ 待验） | ⚠️ 仅账号/授权清单核对，**未执行 15 场景** |
| MySQL 生产业务源 | `srm_company_taihong` | `10.10.101.55:3306` | **未获准** | ⚠️ 仅只读元数据探测（版本/授权/表数） |
| Oracle 生产业务源 | `X3V71ORA` | `192.168.205.70:1521` | **未获准** | ⚠️ 仅只读元数据探测（版本/系统权限/角色） |
| Oracle LQ-Supply | `ORCLPDB` | `10.179.1.81:1522` | **未获准**（服务层不可达） | ❌ 仅端口探针 |
| Neo4j / Milvus / MinIO | — | `7688` / `19530` / `9000` | — | 本包未使用（三库语义口径不涉） |

驱动（`backend/.venv`）：`asyncpg 0.31.0`、`aiomysql 0.3.2`、`pymysql 2.2.8`、`oracledb 4.0.2`、
`sqlalchemy 2.0.51`；Python 3.12；PostgreSQL 16.14（5434 容器，aarch64-alpine）。

## 3　复用清单（**已完成不重做**）

| 上游 | 复用内容 | 本包动作 |
|---|---|---|
| **Q4-D01**（`2026-12-31-q4-d01-authorization-continuation`） | `handoff-b05-b08-environments.md` 交接件 + `evidence/03-datasource-probe.log` | **直接引用其三库探测结论**；本包**独立复跑端口探针**（逐项一致，见 `evidence/01`）⇒ 不重做探测设计，只补语义层与权限层 |
| **INT-06**（`2026-12-27-v152-int-06`） | `pg-reference-digests.json`（15 个 PG 摘要）、`handover-int06.md`、`diff-table.md`、`dialect-execution-record.csv` | **作为比对基线**；本包在本候选上**实跑复现 PG 腿 15/15 相等**（`evidence/03` §2） |
| **R19**（`2026-12-27-v152-r19`） | `dialect-execution-record.csv`（45 行）、`semantic-accuracy.csv`（9 行 summary 全 unknown）、`handover-r19.md`、`oracle-11g-not-applicable.md` | **作为现状台账引用**；本包**复跑两个脚本**验证口径仍成立（exit 3 / 15 match） |
| **Q4-B02**（`2026-12-31-q4-b02-0235-verify`） | 5433 只读核对结论（0235 / 193 表 / 关系表 0 行 / 指针全空） | **本包独立复核，逐字一致**（`evidence/04` §4） |
| **Q4-D01 审批清单** | `approval-checklist.csv` 的 `B4/B05-PG`、`B4/B05-ORA`、`B4/B05-MYSQL`、`B4/B05-300` 四行 | **沿用审批 ID 与责任角色**，本包只补证据与状态，不改批 |

## 4　本包明确**不做**的事

1. ❌ 不代签任何审批（`B4/B05-*` 全部保持「未获准 / 待验」）。
2. ❌ 不写 5433（dev/prod 同库）；不对任何非测试库执行写/TRUNCATE。
3. ❌ 不连未获准实例做写操作；Oracle/MySQL 侧**只做只读元数据探测**。
4. ❌ 不伪造连接串、不猜口令、不用 mock 替代真实验收。
5. ❌ 不跑 45 例正式验收（属 B06）、不跑 300 题（属 B06 + A5）。
6. ❌ 不改生产代码 / CI 基线 / `.github/workflows/`；不推 main、不开 PR、不合并。
7. ❌ 不用 R19 的 `deliverables/synthetic/**`（6 行合成样例）冒充 300 题批准集。

## 5　术语与口径定义（本包统一用词，避免下游歧义）

| 词 | 本包定义 | 判定依据 |
|---|---|---|
| **端口通** | TCP 三次握手成功 | `nc -z` |
| **服务层活** | 能完成协议握手并返回**协议级**响应（Oracle 返回 ORA-01017 / MySQL 返回版本 banner） | `oracledb.connect` / socket banner |
| **平台已登记** | `data_source` 表里有一行（含密文口令） | 5433 只读 SELECT |
| **账号只读** | 实测该账号**没有**写权限（global/schema/table 三层授权核对） | `SHOW GRANTS` / `information_schema` / `user_sys_privs` |
| **已获准可用** | **业务/发布/DBA 出具书面批准**（实例性质 + 只读账号 + 可见表 + 有效期） | 审批清单 `B4/B05-*` |
| **待验** | 证据不足或缺批准，明确写「谁能解」 | — |

⇒ **「端口通」「服务层活」「平台已登记」「账号只读」四者都 ≠ 「已获准可用」。**
