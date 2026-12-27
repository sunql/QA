# R19 · 语义识别率与 Oracle/MySQL 两库实机腿 · Design（V1.5.2 第三批）

- **代码提交**：`560978b5`（基线 `fe2fe77e`；分支 `feat/v152-r19`）
- **性质**：仅新增独立度量脚本 + 既有 unit 测试文件追加节点；**零生产代码改动、零迁移（head `0233`）、零开关变更**
- **未改动**：`backend/scripts/int06_crossdb_drill.py`、`backend/app/tests/int06/**`、PG 参照摘要、15 场景 SQL/摘要口径

## 1. 问题与边界

R19 要补 INT-06.C06 的度量：**确认语义集 → 分母、识别题数、错误题清单、识别率、与 95% 目标差距**。
仓库此前无任何实现（`int06_crossdb_drill.py` 只做三库摘要对照）。

本轮：
1. 补最小度量实现（新脚本 `backend/scripts/int06_semantic_accuracy.py`），不侵入 15 场景对照逻辑；
2. 盘点确认语义集：仓库无 A5 / 业务负责人提供的确认语义集（A5 名册批准 0，且是 R17 O 清单）⇒ 盘点为空，正式输出 `unknown`；
3. 两库实机腿：无获准隔离实例 ⇒ 实测探测录入证据并保持 `待验`，不造数、不代签。

## 2. 输入契约：确认语义集 CSV（`--semantic-set`）

一行一题，UTF-8（可带 BOM），表头必需列：

| 列 | 必需 | 含义 / 校验 |
|---|---|---|
| `questionId` | 是 | 唯一题号；**不得以 `O-` 开头**（R17 的 O 清单独立编号，冲突即拒收）；重复题号拒收 |
| `confirmedIntent` | 是列，值可空 | 确认意图 / 语义类别（留空 = 未识别）；非空值须在已知词表内 |
| `independentTruth` | 是 | 独立真值（必填，须在已知词表内） |
| `approvedBy` | 是列；`approved` 行必填 | 批准人 |
| `approvalStatus` | 是 | `approved` / `pending` / `rejected` / `candidate`；其他值拒收 |
| `candidateIntent` | 否 | 候选意图（可选列）；非空值须在已知词表内；只有候选意图、无确认意图 ⇒ 不进分母 |

**已知语义类别词表**：复用 `backend/app/domain/enums.py::IntentType` 的 13 个值
（`agent_run, chitchat, clarify, define, follow_up, graph_reasoning, map, metric, new_query, query, refine, supplier_360, supplier_risk`）。
**未知类别拒收（退出码 2）**，不静默跳过。

### 拒收规则（整体拒收，退出码 2，不产出结论 CSV）

- 缺必需列 / 文件不存在 / 空文件缺表头 / CSV 解析错误；
- 行内缺 `questionId`、缺 `approvalStatus` 或其值未知、缺 `independentTruth`；
- 题号重复；题号命中 `O-` 前缀（R17 命名空间冲突）；
- 任一类别字段非空但不在 `IntentType` 词表内；
- `approvalStatus=approved` 但缺 `approvedBy`。

> 「缺字段被拒」按结构性字段判定；`confirmedIntent` 留空是**合法观测值**（记为未识别错误，留在分母），
> 不是静默跳过；`independentTruth` 在每一行都必须存在。

## 3. 度量口径（逐行可复算）

归类：

| 条件 | 归类 | 原因 |
|---|---|---|
| `confirmedIntent` 空 且 `candidateIntent` 非空 | excluded | `candidate_only` |
| `approvalStatus=candidate` | excluded | `candidate_only` |
| `approvalStatus!=approved`（pending/rejected） | excluded | `unapproved` |
| `approvalStatus=approved`（且有批准人/真值） | eligible（进分母） | — |

> 「只有候选意图」的判定同时覆盖两种形态：`candidateIntent` 非空而 `confirmedIntent` 为空；或状态本身为 `candidate`。

分母只计 eligible 的唯一题（重复题号已在输入期拒收，不靠去重兜底）：

- `denominator = |eligible|`（为 0 ⇒ `unknown`，**不是 0、不是通过**）
- `recognized = |{eligible: confirmedIntent 非空}|`
- `correct = |{eligible: confirmedIntent == independentTruth}|`
- `errorCount = denominator - correct`
- `errors`：eligible 中 `confirmedIntent != independentTruth` 的逐题；`confirmedIntent` 空 ⇒ `unrecognized`，非空不等 ⇒ `mismatch`
- `accuracy = correct / denominator`（输出 4 位小数；百分比 2 位）
- `accuracyPercent = round(accuracy * 100, 2)`
- `gapTo95pp = round(95.00 - accuracyPercent, 2)`（**百分点**；正=未达标，负=超出）
- `result`：分母 `unknown` ⇒ `unknown`；`accuracy >= 0.95` ⇒ `pass`；否则 `fail`

## 4. 输出契约：`semantic-accuracy.csv`

统一长表（`--emit-csv`）：

```csv
recordType,metric,value,unit,questionId,confirmedIntent,independentTruth,reason,note
```

- `recordType=summary`：`denominator`、`recognized`、`correct`、`errorCount`、`accuracy`、`accuracyPercent`、`targetPercent`(95.00%)、`gapTo95pp`、`result`；`note` 写出代入式（如 `代入：2 / 4 = 0.5000`）；`unknown` 时值原样写 `unknown`。
- `recordType=error`：错误题清单（题目字段 + `reason=mismatch|unrecognized`）。
- `recordType=excluded`：排除题（`reason=candidate_only|unapproved`），便于复核分母。

## 5. 退出码

| 码 | 含义 |
|---|---|
| `0` | `result=pass`（accuracy ≥ 95%） |
| `1` | `result=fail`（accuracy < 95%） |
| `2` | 输入/配置错误（缺 `--semantic-set`、文件不存在、缺列/缺字段、重复题号、未知类别/状态、approved 缺批准人） |
| `3` | 分母 `unknown`（空集 / 全未批准 / 全仅候选意图）——**不得当通过** |

沿用 `int06_crossdb_drill.py` 的「配置错误 2 / 执行失败 1」语义，并为「无法判定（unknown）」增加退出码 3
（与仓库既有 `semantic_graph_sync.py` / `verify_migration.py` 等「判不出≠成功」退出码 3 约定一致）。

## 6. 脚本结构（`backend/scripts/int06_semantic_accuracy.py`，398 行）

| 函数 | 职责 |
|---|---|
| `loadSemanticSet(path)` | 读 CSV + 表头/逐行校验；不合规抛 `SemanticSetError`（带行号） |
| `_validateRow` / `_normalizeRow` | 单行校验（题号、状态、字段、类别词表、R17 冲突、approvedBy） |
| `evaluateSemanticSet(rows)` | 纯函数：归类 → 指标/错误题/排除题（返回新 dict，不改输入） |
| `_summaryRecords` / `_detailRecords` | 组装长表输出行（含代入式） |
| `writeAccuracyCsv(path, report)` | 写 `semantic-accuracy.csv` |
| `main(argv)` | argparse、错误分级、退出码 |

## 7. 测试策略（TDD：先 RED 后 GREEN）

- 先向既有 `backend/app/tests/unit/test_v15_int_06_dialect_equivalence.py` 追加 15 个节点；首次运行红（`ImportError: cannot import name 'int06_semantic_accuracy'`）。
- 实现后 40 passed（原 25 + 新 15）。
- 所有合成输入在测试与 `deliverables/synthetic/` 均**明确标注 synthetic**，批准人写作 `synthetic-approver-*`，不冒充真实语义集。
- 既有 integration 文件未改；复跑 15 passed 证明 15 场景与 PG 参照不变。

## 8. 两库实机腿与 Oracle 11g

- T04/T05 不改脚本、不造数据：实测探测（Oracle 1521 未监听 DPY-6005 exit 1；MySQL 仅演示源 8.0.46 无 `int06` 库）写入证据；`dialect-execution-record.csv` 45 行中 30 行保持 `待验`、PG 15 行复用并标注。
- Oracle 11g 无 `row_limiting_clause`（`OFFSET/FETCH` 为 12c+）⇒ 分页场景（`lines_Z_page1..4`）在 11g 不适用，单列于 `oracle-11g-not-applicable.md`；未获批准前不记为豁免通过，仍需发布负责人裁定/另开 `ROWNUM` 分支。

## 9. 明确不做

- 不生成/补造确认语义集；不改写 A5 / R17 名册。
- 不改 15 场景对照逻辑、不改 PG 参照摘要、不改生产代码、不加迁移/开关。
- 不连生产、不申请/创建两库临时账号或库、不把演示源或 PG 结果冒充两库实机结果。
- 不代签 C06 / G3。
