# R19 · 语义识别率与 Oracle/MySQL 两库实机腿 · Verification（V1.5.2 第三批）

- **日期**：2026-12-27
- **基线 / 代码提交**：`fe2fe77e` / `560978b5`（分支 `feat/v152-r19` · `.worktrees/v152-r19`）
- **迁移 head**：`0233`（未改动）；**开关**：零新增/零修改；**生产代码**：零改动
- **隔离测试库**：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r19`（专用；未触碰 5433 `qa_metadata`）
- **测试环境**：`APP_ENV=test`、`TEST_NEO4J_URI=bolt://localhost:7688`、`TEST_DATABASE_URL` 显式导出；同机 pytest 经 `python3 ~/.qa-tools/qa_pytest_lock.py` 串行

## 1. 测试命令与结果（本轮实跑）

```bash
cd .worktrees/v152-r19/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r19' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly <套件>
```

| # | 阶段 / 套件 | 结果 | 退出码 |
|---|---|---|---|
| 1 | 改动前基线：`app/tests/unit/test_v15_int_06_dialect_equivalence.py` | **25 passed** | 0 |
| 2 | 先写测试后 RED：同文件（新脚本尚未创建） | `ImportError: cannot import name 'int06_semantic_accuracy'`（collection error） | 非 0 |
| 3 | GREEN：`app/tests/unit/test_v15_int_06_dialect_equivalence.py` | **40 passed**（原 25 + 新增 15） | 0 |
| 4 | 回归：`app/tests/integration/test_v15_int_06_crossdb_snapshot.py`（真实 PG） | **15 passed**（15 场景/真值/PG 参照不变） | 0 |
| 5 | `ruff check scripts/int06_semantic_accuracy.py app/tests/unit/test_v15_int_06_dialect_equivalence.py` | All checks passed | 0 |
| 6 | `git diff --check` | 无输出 | 0 |

**未跑 / 跳过项（单列）**

- Oracle / MySQL 实机执行：**无获准隔离实例**（跳过，不伪造；见 §3）。
- 全量套件 / 覆盖率：按测试执行纪律不跑全量（定向即可）；新脚本单测覆盖全部公开分支与拒收路径。
- 前端：本包无前端改动。

## 2. T02 盘点确认语义集（实际状态）

| 项 | 实况 |
|---|---|
| 输入来源 | 任务书要求 A5 / 业务负责人提供「确认语义集」；仓库内 `git grep` 无 `semantic-set` / 确认语义集文件 |
| 现有近似材料 | `Harness/changes/2026-12-27-v152-int-03/artifacts/approved-roster.csv` = R17 的 O 清单（40 题 `review_status=candidate`，`approver` 空，批准 0）⇒ **不是**确认语义集，也不得混号 |
| 本轮盘点结论 | 确认语义集 = **空** ⇒ 不进分母；分母/识别题数/错误题/识别率/差距均 `unknown`，**不算 0、不算通过** |
| 正式输出 | `semantic-accuracy.csv`（由空清单 `deliverables/semantic-set-empty-inventory.csv` 生成；exit 3，`result=unknown`） |
| 合成样例（非真实） | `deliverables/synthetic/synthetic-semantic-set.csv`（批准人 `synthetic-approver-*`、README 明示合成）→ `synthetic-semantic-accuracy.csv`：分母 4 / 识别题数 3 / 正确 2 / 错误 2（S-02 `mismatch`、S-03 `unrecognized`）/ 排除 2（S-05 `unapproved`、S-06 `candidate_only`）/ 识别率 50.00% / 与 95% 差距 45.00pp / `fail`（exit 1） |
| 复跑条件 | A5 / 业务负责人按 `design.md` §2 交付确认语义集 CSV（独立题号如 `S-xx`、确认意图/语义类别、独立真值、批准人、批准状态）后运行 `--semantic-set`；缺字段/重复题号/未知类别会拒收（exit 2） |

> 逐行复算（合成样例）：`accuracy = correct / denominator = 2 / 4 = 0.5000`；
> `accuracyPercent = 50.00%`；`gapTo95pp = 95.00 - 50.00 = 45.00`（正=未达标）。

## 3. T04/T05 两库实机腿（实际探测）

| # | 动作 | 预期 | 实际 | 退出码 / 产物 |
|---|---|---|---|---|
| 1 | `.venv/bin/python scripts/int06_semantic_accuracy.py --help` | 列出参数与退出码 | 列出 `--semantic-set` / `--emit-csv` 与 0/1/2/3 退出码 | 0 · `deliverables/semantic-accuracy-help.txt` |
| 2 | 空确认语义集清单 → `--emit-csv semantic-accuracy.csv` | 分母/识别率/差距 `unknown`，不写 0/不通过 | `分母=unknown；识别题数=unknown；错误题数=unknown；识别率=unknown；与95%差距=unknown；结论=unknown` | 3 · `semantic-accuracy.csv`、`deliverables/semantic-accuracy-empty-inventory.log` |
| 3 | 合成样例 → `--emit-csv deliverables/synthetic/synthetic-semantic-accuracy.csv` | 50.00% / 45.00pp / fail（逐行可复算） | 与预期一致 | 1 · `deliverables/synthetic/synthetic-semantic-accuracy.csv` |
| 4 | Oracle 实机：`INT06` 脚本 `--dialect oracle --dsn oracledb://<user>:<pwd>@127.0.0.1:1521/?service_name=THBI --load --emit-csv /tmp/r19_int06_oracle.csv --compare …/pg-reference-digests.json` | 实例不可达时明确失败，不伪造成功 | `执行失败：DPY-6005: cannot connect to database … [Errno 61] Connection refused`；无 CSV 产出 | 1 · `deliverables/oracle-connect-failure.txt` |
| 5 | MySQL 探测（只读 `SELECT VERSION(); SHOW DATABASES;` @ `127.0.0.1:3306` `qa-mysql-demo`） | 确认是否存在获准隔离库 | `8.0.46`；库：`asset_demo, information_schema, mysql, performance_schema, srm, sys, wms_demo`；**无 `int06`/`int06_other`** ⇒ 不执行 `--load` | 0 · `deliverables/mysql-demo-probe.txt` |
| 6 | 端口检查 `lsof -nP -iTCP:1521 -sTCP:LISTEN` | 无 Oracle 监听 | 无输出（无监听） | 0 · §5 `resource-release.md` |
| 7 | 记录表 `dialect-execution-record.csv` | 45 行（3×15）；PG 摘要与参照一致；两库 30 行待验 | 45 行：PG 15 行 `PASS`（复用 int06 PG 证据，`digest == expectedDigest` 15/15）、Oracle 15 行 `待验`、MySQL 15 行 `待验` | — |

> Oracle 11g：无 `row_limiting_clause`，分页场景不适用，单列见 `oracle-11g-not-applicable.md`（未获批准豁免，仍待负责人裁定）。
> 两库均未造数、未把演示源或 PG 结果冒充实机通过。

## 4. 验收矩阵（C01–C09 结论）

| 编号 | 结论 | 证据 |
|---|---|---|
| R19.C01 | **通过** | `baseline.md`；起始 `git status --short` 干净；实际 HEAD `fe2fe77e`（代码 `560978b5`） |
| R19.C02 | **待验（空集→unknown）；排除规则单测通过** | §2 实况；单测 4 个排除/unknown 节点；`semantic-accuracy.csv` 全 `unknown` |
| R19.C03 | **通过（实现侧）** | 新脚本 + 15 个新单测（含 7 类拒收）；合成样例逐行可复算；不改 15 场景逻辑 |
| R19.C04 | **待验（缺获准隔离实例）** | `oracle-connect-failure.txt`（DPY-6005 exit 1）；记录表 15 行待验；`oracle-11g-not-applicable.md` |
| R19.C05 | **待验（缺获准隔离实例）** | `mysql-demo-probe.txt`；记录表 15 行待验；缺 DSN/未知方言 exit 2 单测；Δ-04 待实机复验 |
| R19.C06 | **待验（阻塞）** | 缺两库 + 确认语义集空 ⇒ 全 `unknown`；不以编译级/PG/合成样例签通过 |
| R19.C07 | **通过（本单无两库资源可释放）** | `resource-release.md`（回收前后核查）；原 15 场景与 PG 参照不变（15 passed） |
| R19.C08 | **通过（本包侧）** | `rollback.md`；未改原对照逻辑；可停用/回退；证据保留 |
| R19.C09 | **通过（交接范围）；未实测项单列** | 六件套 + 3 附件 + `handover-r19.md` + `deliverables/**`；未实测项复跑人/条件见 `summary.md` §5 |

## 5. 结论口径（分离判断）

- **可合并**：是（本地分支，待负责人推送/评审）——零生产代码/零迁移/零开关；定向 40 + 15 passed；ruff / diff --check 通过；**未 push**。
- **可联调**：是（语义集输入/输出契约与两库复跑命令已交 `handover-r19.md`；回执待收）。
- **可验收**：**部分**——C01/C03/C07/C08/C09 本单侧通过；C02/C04/C05/C06 **待验**（外部阻塞）。
- **可启用（生产）**：否——未部署、未连生产、未签署；**缺两库与确认语义集不得签 C06 / G3 通过**。
