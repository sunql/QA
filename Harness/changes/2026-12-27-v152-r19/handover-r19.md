# R19 · 跨包交接（语义识别率输入/输出契约 + 两库实机腿复跑）

- **协议版本**：`v152-r19-semantic-accuracy-v1`
- **日期**：2026-12-27　**版本 / 基线**：`fe2fe77e`（代码 `560978b5`）
- **接收方**：A5 / 业务负责人（确认语义集）、R18 / D（G3 三库与 C06 证据）、B5（测试节点基线）、DBA / 发布负责人（两库实例 + Oracle 11g 裁定）
- **回执状态**：已交，**待回执**

## 1. 当前可用范围（先说能用什么）

| 腿 / 度量 | 状态 | 可用范围 |
|---|---|---|
| 语义识别率度量脚本 | **可用（输入为空 ⇒ unknown）** | `backend/scripts/int06_semantic_accuracy.py`：`--semantic-set` 输入，`--emit-csv` 输出分母/识别题数/错误题清单/识别率/95% 差距；合成样例 15 单测通过 |
| 确认语义集 | **缺（外部阻塞）** | 仓库无确认语义集（A5 名册批准 0，且为 R17 O 清单）⇒ 正式输出 `unknown`（exit 3），不算 0/不算通过 |
| PostgreSQL 15 场景 | **可用（复用）** | 复用 `Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json`；R19 复跑 integration 15 passed |
| Oracle 15 场景 | **待验（缺实例）** | R19 实测 127.0.0.1:1521 DPY-6005 exit 1；编译/dry-run 证据沿用 int06；Oracle 11g 不适用项单列 |
| MySQL 15 场景 | **待验（缺实例）** | R19 实测仅 `qa-mysql-demo` 8.0.46，无 `int06`/`int06_other`；Δ-04 提交修复待实机复验 |

> **缺件单列**：① 确认语义集（A5 / 业务负责人）；② Oracle/MySQL 获准隔离实例与只读/装载账号 + owner（DBA / 业务负责人）；③ Oracle 11g 是否支持由发布负责人裁定。
> **缺件不签通过**：C06 与 G3 维持待验，不得以编译级/PG 单库/合成样例充当通过。

## 2. 确认语义集输入契约（交 A5 / 业务负责人）

CSV（UTF-8），一行一题，必需列：

```csv
questionId,confirmedIntent,independentTruth,approvedBy,approvalStatus[,candidateIntent]
S-01,query,query,业务负责人A,approved,
```

| 列 | 说明 |
|---|---|
| `questionId` | 唯一题号；独立编号（如 `S-xx`）；**不得以 `O-` 开头**（R17 O 清单命名空间） |
| `confirmedIntent` | 确认意图 / 语义类别（系统识别并经确认；留空 = 未识别）；须为 `IntentType` 13 类之一 |
| `independentTruth` | 独立真值（必填；须为 `IntentType` 13 类之一） |
| `approvedBy` | 批准人（`approved` 行必填） |
| `approvalStatus` | `approved` / `pending` / `rejected` / `candidate` |
| `candidateIntent` | 可选；只有候选意图（`confirmedIntent` 空）的题不进分母 |

已知类别（`backend/app/domain/enums.py::IntentType`）：`agent_run, chitchat, clarify, define, follow_up, graph_reasoning, map, metric, new_query, query, refine, supplier_360, supplier_risk`。
缺必需列 / 缺字段 / 重复题号 / 未知类别 / 未知状态 / approved 缺批准人 / O- 冲突 ⇒ **整体拒收（exit 2）**，不静默跳过。

## 3. 复跑命令与判据

### 3.1 语义识别率（A5 / 业务负责人交付语义集后）

```bash
cd backend
.venv/bin/python scripts/int06_semantic_accuracy.py \
  --semantic-set <确认语义集.csv> \
  --emit-csv <归档目录>/semantic-accuracy.csv
```

| 退出码 | 含义 |
|---|---|
| 0 | 达标（accuracy ≥ 95%） |
| 1 | 未达标（列错误题清单与 95% 差距） |
| 2 | 输入/配置错误（缺列/缺字段/重复题号/未知类别/O- 冲突等） |
| 3 | 分母 `unknown`（空集/全未批准/全仅候选意图）——**不得当通过** |

输出 `semantic-accuracy.csv`：`denominator` / `recognized` / `correct` / `errorCount` / `accuracy` / `accuracyPercent` / `targetPercent=95.00%` / `gapTo95pp` / `result=pass|fail|unknown` + 错误题（`mismatch`/`unrecognized`）+ 排除题（`unapproved`/`candidate_only`）。

### 3.2 两库实机腿（DBA 提供实例后）

```bash
cd backend
# Oracle 12c+（owner INT06 / INT06_OTHER 由 DBA 预建；只读/装载账号）
INT06_DIALECT=oracle \
INT06_DSN='oracledb://<user>:<pwd>@<host>:1521/?service_name=<svc>' \
.venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv /tmp/int06_oracle.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json

# MySQL（库 int06 / int06_other；不得用 wms_demo 演示源代替；装载后读回 15 行验证 Δ-04）
INT06_DIALECT=mysql \
INT06_DSN='mysql://<user>:<pwd>@<host>:3306/int06' \
.venv/bin/python scripts/int06_crossdb_drill.py --load \
  --emit-csv /tmp/int06_mysql.csv \
  --compare ../Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json
```

判据：exit 0、15 场景摘要与 `pg-reference-digests.json` 逐项相等（业务键/精度/同值分页/午夜/空值）；
缺 DSN/未知方言 ⇒ exit 2；不可达 ⇒ exit 1（不把拒绝当通过）；Oracle 11g 不适用项见 `oracle-11g-not-applicable.md`；回收步骤见 `resource-release.md` §3。

## 4. 给 R18 / G3 的证据口径

- 三库证据：PG 15 行 PASS（复用 int06）+ Oracle 15 行待验 + MySQL 15 行待验 ⇒ **G3「三库」未通过，仅 PG 腿 + 编译级**；
- C06：缺两库 + 确认语义集空 ⇒ 分母/错误题/识别率 `unknown` ⇒ **待验（阻塞）**，不得签通过；
- 本单未代签任何关口（G1–G5、C06）。

## 5. 给 B5 的测试变化

- **未新增测试文件**（CI 分片不变）；
- 既有 `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py`：25 → **40** 节点（+15，见 `tasks.md` §3）；
- 既有 `backend/app/tests/integration/test_v15_int_06_crossdb_snapshot.py`：未改（15 节点）；
- 新增非测试脚本：`backend/scripts/int06_semantic_accuracy.py`。
