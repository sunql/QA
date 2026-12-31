# Q4-A01 · 融合量纲、拆分与证据复测 · verification

- 任务号：**Q4-A01**（第四批 V1.3 · A 线）｜日期 2026-12-31
- 判定基线：`artifacts/run-diagnostic8/`（**修复前**读数，原始证据，未改写）
- 复核工具：`tools/build_key_table.py`（32 键表）、`tools/rescore_diagnostic8.py`（修复后重算）

---

## 1　一句话结论

**32 个键里 4 个失败，全部落在「量纲」上，模型侧「事实错误」0 条。**
其中 **2 个键是评分器把「语义相同、刻度不同」误判成事实错**（`FUSION-014#10/#11`：30% ≡ 0.3 比例 ⇒ 本包已修，判定由 fail 转 pass）；
**2 个键是题库期望值与合同原件差 100 倍**（`FUSION-013#10/#11`：期望 0.3 比例 = 30%，原件写 0.3% ⇒ **真值缺陷，待裁定，不代签**）。

同时暴露并修掉一处**假绿**：修复前的四模式结果表把 2 个「判定失败」的行记成 `status=PASS` / `root_cause=none`。

---

## 2　32 键逐行比对表（**核心交付**）

> 期望 = `artifacts/diagnostic8-cases.jsonl` 的 `expected_rows`；实测 = `artifacts/run-diagnostic8/results.jsonl`；
> 「判定(前)」= 修复前评分器（`artifacts/run-diagnostic8/score.json`）；「判定(后)」= 修复后**重跑评分器**（未重跑模型，`artifacts/rescore-after-review-fix/score.json`）。
> 真值核对列 = 期望值与**原件定位串**（`contract_fixture.CONTRACT_CLAUSES`）的比例刻度对照。

| # | 键 | 期望 | 实测 | 差值 | 分类 | 判定依据 | 次级问题 | 判定(前) | 判定(后) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `V15-ORG-A#00` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 2 | `V15-ORG-A#10` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 3 | `V15-ORG-A#01` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 4 | `V15-ORG-A#11` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 5 | `V15-SUPPLIER-A#00` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 6 | `V15-SUPPLIER-A#10` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 7 | `V15-SUPPLIER-A#01` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 8 | `V15-SUPPLIER-A#11` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 9 | `V15-CROSS-ORG#00` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 10 | `V15-CROSS-ORG#10` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 PROC-D1,PROC-D5,PROC-D6 | pass | pass |
| 11 | `V15-CROSS-ORG#01` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 12 | `V15-CROSS-ORG#11` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 13 | `V15-ANOMALY#00` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 14 | `V15-ANOMALY#10` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 15 | `V15-ANOMALY#01` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 16 | `V15-ANOMALY#11` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 17 | `V15-SAME-DAY#00` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 18 | `V15-SAME-DAY#10` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 19 | `V15-SAME-DAY#01` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 20 | `V15-SAME-DAY#11` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 21 | `V15-REVOKED-B#00` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 22 | `V15-REVOKED-B#10` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 PROC-D1,PROC-D6 | pass | pass |
| 23 | `V15-REVOKED-B#01` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 24 | `V15-REVOKED-B#11` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 25 | `FUSION-013#00` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 26 | `FUSION-013#10` | late_delivery_deduction_rate=0.3 比例／合同条款 | late_delivery_deduction_rate=0.3 %（每逾期一日／合同条款 | 数值 0.3 vs 0.3；归一后 期望 0.3 vs 实测 0.003 ⇒ 差 100 倍 | **量纲** | 量纲错配：单位族相同（率值），归一后仍不等 ⇒ 语义差 100 倍；且**期望值与原件冲突**（见真值核对列） | 真值核对冲突：期望（比例刻度 0.3）vs 原件定位串 「0.3%」（比例刻度 0.003） ⇒ 差 100 倍 | fail | fail |
| 27 | `FUSION-013#01` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 28 | `FUSION-013#11` | late_delivery_deduction_rate=0.3 比例／合同条款 | late_delivery_deduction_rate=0.3 %（每逾期一日按合同总金额计付／合同条款 | 数值 0.3 vs 0.3；归一后 期望 0.3 vs 实测 0.003 ⇒ 差 100 倍 | **量纲** | 量纲错配：单位族相同（率值），归一后仍不等 ⇒ 语义差 100 倍；且**期望值与原件冲突**（见真值核对列） | 真值核对冲突：期望（比例刻度 0.3）vs 原件定位串 「0.3%」（比例刻度 0.003） ⇒ 差 100 倍 | fail | fail |
| 29 | `FUSION-014#00` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 30 | `FUSION-014#10` | prepayment_rate=0.3 比例／合同条款 | prepayment_rate=30 %／合同条款 | 数值 0.3 vs 30（刻度差 100 倍）；归一后 期望 0.3 vs 实测 0.3 ⇒ 相同 | **量纲** | 量纲错配：单位族相同（率值），刻度不同 ⇒ 语义**相同**（旧口径误判为事实错） | — | fail | pass |
| 31 | `FUSION-014#01` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 32 | `FUSION-014#11` | prepayment_rate=0.3 比例／合同条款 | prepayment_rate=30 %（《中远供应链采购合同》第三条通用付款条款口径／合同条款 | 数值 0.3 vs 30（刻度差 100 倍）；归一后 期望 0.3 vs 实测 0.3 ⇒ 相同 | **量纲** | 量纲错配：单位族相同（率值），刻度不同 ⇒ 语义**相同**（旧口径误判为事实错） | — | fail | pass |
---

## 3　分类统计（**两套口径都要看**）

| 口径 | 计数 | 说明 |
|---|---|---|
| **表面分类** | 量纲 **4** ｜ 事实错误 **0** ｜ 无问题 **28** | 任务书口径 |
| **根因分布** | 表达刻度冲突 **2**（`FUSION-014#10/#11`）｜真值侧冲突 **2**（`FUSION-013#10/#11`）｜模型侧事实错误 **0** | 见 `design.md` §1 |
| 次级问题 | 引用召回缺口 **14 键**（见 §3.2） | 不改变三分类 |

### 3.1 四个失败键的逐条说明

| 键 | 期望 | 实测 | 差值 | 根因 | 谁能解 |
|---|---|---|---|---|---|
| `FUSION-013#10` | `late_delivery_deduction_rate=0.3` 单位 `比例`（= 30%） | `0.3` 单位 `%（每逾期一日`（= 0.3%） | 数值同、刻度差 ⇒ 归一后 0.3 vs 0.003，**差 100 倍** | **期望值与原件冲突**：题库同一行 `notes` 写「0.3%/天」、`breakdown.per_day=0.003`，而 `value` 写 `0.3`（`backend/scripts/eval/fixtures/fusion/cases.jsonl`） | **裁定 `B1/A01-013-014`**（A04/QA 评测负责人 + 法务确认 Q9）⇒ **本包不代签、不改金标** |
| `FUSION-013#11` | 同上 | `0.3` 单位 `%（每逾期一日按合同总金额计付` | 同上 | 同上 | 同上 |
| `FUSION-014#10` | `prepayment_rate=0.3` 单位 `比例`（= 30%） | `30` 单位 `%`（= 30%） | 数值 0.3 vs 30 ⇒ 归一后 **0.3 vs 0.3 ⇒ 相同** | **表达刻度冲突**：模型按 `generation.py:113` 的输出契约「原文写 30% 就填 30，单位 %」作答，**语义无误** | **本包已修**（量纲归一化）⇒ 判定 fail → pass |
| `FUSION-014#11` | 同上 | `30` 单位 `%（《中远供应链采购合同》第三条通用付款条款口径` | 同上 | 同上 | 同上 |

### 3.2 次级问题：**引用召回缺口 14 键**（评分器**不**校验召回，故未进三分类）

| 键 | 现象 | 依据 |
|---|---|---|
| `V15-ORG-A#00/#01`、`V15-SUPPLIER-A#00/#01`、`V15-CROSS-ORG#00/#01`、`V15-ANOMALY#00/#01`、`V15-SAME-DAY#00/#01`、`V15-REVOKED-B#00/#01`（12 键） | 期望引用含 `POLICY-PROC-001`，实测**未引用** | `mode-results.csv` 的 `citations` vs `evidence_ids` |
| `V15-CROSS-ORG#10`、`V15-REVOKED-B#10`（2 键） | 实测**只**引用了 `POLICY-PROC-001`，**丢了数据引用** `PROC-D1`/`PROC-D5`/`PROC-D6` | 同上（`citations=POLICY-PROC-001`） |

⇒ 「请按制度口径作答」在**文档增强关闭**（模式 `00`/`01`）时引不到制度原文；模式 `10` 的两条跨组织/撤权题反而只引制度不引数据。
⇒ 评分器只校验「引用在允许锚点内」（`scoring.py:_scoreAnswer`），**不校验召回** ⇒ `citationAccuracy=1.0` 并不代表引用完整。
⇒ **交 A02/A05**：是否把「期望引用召回」纳入判定口径，属**判据裁定**，本包不自行加严。

---

## 4　受控 A/B 对照（**同一份 cases、只切代码**）

> ⚠️ **上一版（本包首版）的 §4 存在误归因**：当时两份表的**输入不同**
> （修复前那份 cases 里 V15 题没有 `expected_rows`，新代码换成了
> `diagnostic8-cases.jsonl`）⇒ 184 行里 28 行变化中，**24 行是输入变化**，
> 只有 4 行是真代码修复，却把 24 行也写成了代码效果（评审 MEDIUM-4）。
> ⇒ 本节改为**受控实验**：同一份 cases 文件、同一批 runs/results，**只切代码**。

### 4.1 实验设置

| 项 | 设置 |
|---|---|
| before（被评审的代码） | `d56e51b7`（独立 worktree `/tmp/q4a01-before`，**只拷工具、不拷代码**） |
| after（评审修复后） | 本分支工作区 |
| **输入** | **完全相同**：`artifacts/ab/cases.unified.jsonl`（46 题：40 题库 + 6 道 V15 运行样本）+ `artifacts/run-diagnostic8/{runs,results}.jsonl` |
| 差异工具 | `tools/ab_diff.py`（逐单元格对比两份 `mode-results.csv`） |
| 证据 | `artifacts/ab/diff-46cases.md` / `.json`（46 题集）、`artifacts/ab/diff-8cases.md` / `.json`（8 题 = 32 键） |

### 4.2 结果（**输入相同、仅代码不同**）

| 输入集 | 差异单元格 | 差异列 | 差异键 |
|---|---|---|---|
| 46 题集（184 行） | **4** | `status` 2 + `root_cause` 2 | `FUSION-014#10`、`FUSION-014#11` |
| 8 题集 = 32 键（32 行） | **4** | `status` 2 + `root_cause` 2 | 同上 |

逐格明细（32 键集）：

| 键 | 列 | before | after | 含义 |
|---|---|---|---|---|
| `FUSION-014#10` | `status` | PASS | FAIL | 执行状态 FAIL（**修复前的运行器**产出）而评分器判 pass ⇒ **不得洗成 PASS**（HIGH-1 只降不升） |
| `FUSION-014#10` | `root_cause` | none | `runner_judge_divergence` | 新增归因：**运行器与评分器分歧**（不是模型质量问题） |
| `FUSION-014#11` | 同上 | 同上 | 同上 | 同上 |

⇒ **评审修复没有改动任何答案质量判定**：
评分器读数 before/after **完全一致**（30 pass / 2 fail / accuracy 0.9375），
变的只有**报告层**（执行失败不再被洗成 PASS、第三态不再回落成 PASS）。
⇒ 「**其余 30 键结论不变**」这条性质**已由受控实验证明**（差异只有上述 4 格），
并由快照测试 `test_diagnostic8_32_key_reading_is_stable` 钉住。

### 4.3 修复前后的**答案质量**读数（评分器口径）

| 口径 | 修复前 | 修复后 | 变化来源 |
|---|---|---|---|
| 评分器 `passed / failed / accuracy` | 28 / 4 / 0.875 | **30 / 2 / 0.9375** | 量纲归一化：`FUSION-014#10/#11` 语义等价 ⇒ fail → **pass** |
| `FUSION-013#10/#11` 失败详情 | `unit 期望 '比例' 实得 '%（…'` | `期望 0.3 实得 0.3（量纲归一：期望 0.3 实得 0.003…）; …单位口径注释仅一侧存在（期望 （无） / 实测 每逾期一日…）` | 详情**自带量纲证据** + **口径注释可见**（HIGH-3） |

---

## 5　评审修复清单（3 HIGH + 3 MEDIUM）与落点

| 编号 | 评审要求 | 修法 | 落点 | 护栏测试 |
|---|---|---|---|---|
| **HIGH-1** | `status` 覆盖不得把执行失败洗成 PASS | 状态合成改为**只降不升**：执行 `BLOCKED/TIMEOUT` ⇒ 保留执行状态；评分器 fail ⇒ FAIL；missing ⇒ NOT_EVALUATED；评分器 pass **仅在执行 PASS 时**才是 PASS，否则保留执行状态并记 `runner_judge_divergence` | `v152_mode_results.py:_rowFor` + `_rootCause` | `test_timeout_execution_is_not_promoted_to_pass` |
| **HIGH-2** | verdict `missing` 不得当 PASS；重试旁证不得顶替主记录 | `missing` ⇒ `status=NOT_EVALUATED` + `root_cause=not_evaluated`；`modeResultRows` **按 `attempt == 1` 过滤**（口径同 `main_record.MAIN_RECORD_ATTEMPT`），重试 attempt 记入新列 `retry_attempts`；「无评分报告」（`a04_status` 空）与「评分器说 missing」（`a04_status=NOT_EVALUATED`）**可区分** | 同上 | `test_missing_verdict_is_not_pass`、`test_retry_evidence_row_is_not_used_as_main_record`、`test_no_score_report_is_distinguishable_from_missing_verdict` |
| **HIGH-3** | 单位注释尾巴不得丢弃 | 单位比较增加**注释尾巴互校**：**两侧都有尾巴 ⇒ 必须逐字相等**（不等 ⇒ 判不符 + 归因 `unit_dimension`）；只有一侧有尾巴 ⇒ 不判失败但**必须写进详情**（`口径注释仅一侧存在`）⇒ 分母口径不再静默丢失 | `value_compare.py:compareExpectedRows` | `test_unit_note_mismatch_is_not_equal`、`test_unit_note_on_one_side_only_is_surfaced_not_dropped` |
| **MEDIUM-1** | `value_match` 与评分器同口径 | 抽出**唯一事实源** `scripts/eval/fusion/value_compare.py:compareExpectedRows`（数值 + 单位 + 粒度 + breakdown + 多出指标 + 量纲归一）；**评分器 / 运行器 / 结果表三处都调它** | `value_compare.py`（新）+ `scoring.py` / `v15_runner_judge.py` / `v152_mode_results.py` | `test_value_match_flag_uses_same_comparison_as_scorer`、`test_value_match_flag_rejects_extra_metric` |
| **MEDIUM-2** | `value_dimension` 归因不得用浮点精确相等 | 改 `math.isclose(ratio, 100.0/0.01, rel_tol=1e-9)` | `v152_mode_results.py:_valueCauses` | `test_factor_attribution_survives_float_rounding`（0.13 比例 vs 0.13 %） |
| **MEDIUM-4** | 「修复前 vs 修复后」必须是同输入 A/B | 用**同一份 cases**、只切代码（旧码 = 独立 worktree `d56e51b7`）重出两张表并逐格对比 | `tools/ab_diff.py` + `artifacts/ab/` | 见 §4.2（差异仅 4 格） |

> 顺带：`scoring.py` 由 **803 行**（越过 800 行硬上限）降到 **722 行**
> ⇒ `_valuesMatch` / `_numericProblem` 抽到 `value_compare.py`。

---

## 6　未关问题清单（交 **A02** 联合校验 / **A05** 正式评分）

| # | 缺什么 | 谁能解 | 不解决的后果 | 优先级 |
|---|---|---|---|---|
| **U1** | `FUSION-013` 的期望值裁定：题库存「比例 0.003」还是「百分数 0.3」 | **A04/QA 评测负责人 + 法务**（Q9 有效性确认），审批项 `B1/A01-013-014` | 该题**恒失败**；且 013 与 014 同值异义 ⇒ 误用同一断言常量会再错 100 倍 | **高** |
| **U2** | 题库 FUSION-013/014 补 `deny_modes`（或 `expected_decision_by_mode`） | **A04**（题库契约） | 模式 `00`/`01` 被判 `ANSWER_REFUSED` ⇒ 4 行假失败（已在 46 题集 A/B 中复现） | **高** |
| **U3** | 题库 FUSION-013 期望行的 `breakdown` 要么撤、要么在输出契约里产出 | **A04** + 提示词口径（`generation.py`） | 该题在正式口径下**恒失败**（46 题集 A/B 已复现：`breakdown 期望 {'per_day': 0.003} 实得 None`） | **高** |
| **U4** | 「期望引用召回」是否进判定口径（当前只校验「在允许锚点内」） | **A02** 联合校验 + A05 | 14 键的引用召回缺口**不可见**；`citationAccuracy=1.0` 有误导性 | 中 |
| **U5** | 提示词契约（`%` + 百分数原值）与题库期望（`比例` + 0.3）**并存**的口径统一 | **A04**（题库）+ 提示词负责人 | 模型遵从契约即被判不符 ⇒ **测的是契约冲突不是模型能力** | **高** |
| **U6** | 归因标签 `unit_dimension` / `runner_judge_divergence` 纳入下游 `byRootCause` 统计口径 | **A02/A05** | 下游见到未知标签可能误判为异常 | 低 |
| **U7** | **期望行的单位应写明分母口径**（注释尾巴）—— 现状期望行只有「比例」⇒ 实测尾巴（`每逾期一日按合同总金额计付`）**无法互校**，只能记「仅一侧存在」提示 | **A04**（题库）+ 法务 | 「同值异义」在**期望侧无尾巴**时不可检出（本次 013 靠**数值**差才检出） | **高** |
| **U8** | 单位字段允许**数字前缀**（`"30 %"`）⇒ 率值换算**不生效**（LOW-4）⇒ 当前 fail-closed（判不符），但属**误拒**风险 | **A04/A02** | 写成 `30 %` 的答案会被判不符（保守但可能误杀） | 低（建议下批修） |
| **U9** | 正式题库口径下 FUSION-013/014 的期望值**来源分裂**：题库（`fixtures/fusion/cases.jsonl`）带 breakdown、INT-03 运行样本（`contract_fixture.CONTRACT_CLAUSES`）不带 ⇒ 同一题两套期望 | **A04** | 评分输入随取数路径漂移 ⇒ 同一答案在不同路径下判定不同 | **高** |
| **U10** | `FUSION-015`～`020`：条款锚点与授权原件 | **C 线 + ≥L2 授权身份**（见 D01 交接件 §2） | 6 题无法补齐 | 中 |
| **U11** | 正式 40×4 执行 | **A05**（等 `B2/A04-40`/`B2/A04-11`/`B2/A04-12`/`B6/D03-RULES`） | 本包结论只是 **8 题 / 32 键**的**诊断读数**，**不构成正式得分** | 中 |
| **U12** | 原始 `artifacts/run-diagnostic8/mode-results.csv` 的 **cases 输入不可复现**（该表 24 行 V15 的 `expected_values` 为空 ⇒ 其 cases 里 V15 无 `expected_rows`，与 `diagnostic8-cases.jsonl` 不同） | 前一代理 / A05 | 原始表**无法逐列复算** ⇒ 本包的 A/B 改用**显式固化的** `artifacts/ab/cases.unified.jsonl` | 中 |

---

## 7　本包自验

| 项 | 结果 |
|---|---|
| 新增/更新单测 | **33 passed**（`backend/app/tests/unit/test_q4_a01_unit_convention.py`；原 17 + 评审补充 16） |
| 评审要求的 5 项测试 | 全部落地并通过：`30 %` vs `30 个`、单位尾巴不等、TIMEOUT 不提升、missing 不 PASS、32 键快照 |
| 反例测试 | `None` vs `0`、`"0.3"` vs `0.3`、`True` vs `1`、`0.1+0.2` vs `0.3`、`"30 %"` 单位 ⇒ 全部判**不符** |
| 新模块覆盖率 | `unit_convention.py` 95%（`value_compare.py` 见下） |
| 受影响既有单测 | 12 个文件全绿（见 `tasks.md` §4） |
| 32 键表可复算 | ✅ `tools/build_key_table.py`（只读 artifacts） |
| 修复后可复算 | ✅ `tools/rescore_diagnostic8.py`（只读 artifacts，不重跑模型） |
| 受控 A/B 可复算 | ✅ `tools/ab_diff.py` + `artifacts/ab/` |
| 原始证据未被改写 | ✅ `artifacts/run-diagnostic8/` 未被本包触碰 |
| 敏感信息 | 产物中**无**口令 / 密钥 / 连接串 |

> ⚠️ **假红记录（如实留痕）**：一次并行跑既有单测时本机同时有两个 pytest 进程跑同一批文件
> ⇒ 报 14 个 setup `ERROR`；**单独重跑全绿** ⇒ 判为**同机并行假红**（与本包改动无关）。
