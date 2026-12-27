# R17 · 评分卡（scorecard）

```
工作包   V1.5.2 R17 · 评测真值、证据锚点及争议清理（A5 牵头）
基线     fe2fe77e0ed325085945ef8c921f41dd30149e36（分支 feat/v152-r17）
证据 SHA e37298169cd5d21f8f70a6f40c81e07901fec91a（int-03 候选预跑；基线评测代码与证据分支 `feat/v152-a5` 逐字一致，R17 仅改 approved_rules 接入）
环境     local-pg:qa_metadata_test_v152_a5@localhost（证据）· 离线文件复算（recheck）
模型     Qwen3.8-27B-4bit（prompt: data=fe709f79ca6f4905 / document=b0b6366fe67dae16）
样本     snapshot=PROC-2026-12-14 · as_of=2026-12-14 · 题库 cases.jsonl sha256=0e4dcf1cee53…
状态     候选预跑 **技术对照**；**正式 40×4 待验**（批准 0 / 争议 12 未裁定）⇒ **G2 不可签**
```

## 1. 分母口径（正式 vs 候选，分开列）

| 集合 | 题数 | 模式 | 唯一主记录 | 说明 |
|---|---:|---|---:|---|
| 正式集合（G2 要求） | 40 道**业务批准**题 | 4（00/10/01/11） | **0 / 160** | 批准题 = **0**（review_status=candidate、reviewer_ref 为空）⇒ 正式分母**为空** ⇒ 准确率 = unknown（不写 0）⇒ **不签 G2** |
| 候选预跑（本轮可用的唯一实测） | 8 题（6 采购数据样本 + 2 合同事实题） | 4 | **32 / 32** | 32 唯一 `execution_id` / 32 唯一 `session_id`；attempt 全 =1；`(sample_id, mode)` 唯一；**8×4 不得外推正式成绩** |

- 复核命令：`run-index.csv`；`artifacts/run-integrity.json`；`artifacts/recheck/mode-results.csv`（184 行：PASS 30 / FAIL 2 / NOT_RUN 152）。
- 40 题题库中仅 **2 题**（FUSION-013/014）进了候选运行；其余 **38 题**记 `NOT_RUN`（152 行占位，**不写 0**）。

## 2. 分子 / 分母（按模式、融合、引用分开）

### 2.1 按模式（候选预跑：每模式 8 条主记录）

| 模式 | 主记录 | runner PASS/FAIL | 评分器 pass/fail | citations 非空（数据 6 / 合同 2） | 说明 |
|---|---:|---|---|---|---|
| `00` | 8 | PASS 8 / FAIL 0 | pass 6 / fail 2 | 6/6 · 0/2 | 合同题 00 期望拒答（无依据）；评分器按 `ANSWER_REFUSED` 判失败（O-9 题库无模式期望） |
| `10` | 8 | **PASS 7 / FAIL 1** | pass 6 / fail 2 | 6/6 · 2/2 | 2 FAIL：runner=FUSION-014（30 vs 0.3，O-6）；scorer=FUSION-013 引用锚点（O-5）+ FUSION-014 拒答（O-9） |
| `01` | 8 | PASS 8 / FAIL 0 | pass 6 / fail 2 | 6/6 · 0/2 | 合同题 01 答案增强关 ⇒ 期望拒答；SQL 摘要与 00 全等（无获准规则） |
| `11` | 8 | **PASS 7 / FAIL 1** | pass 6 / fail 2 | 6/6 · 2/2 | 同 10（FUSION-014 量纲 + FUSION-013 引用锚点） |

- runner 合计：PASS **30/32 = 93.75%**，FAIL **2/32**（均 FUSION-014 10/11）。
- 评分器合计：pass **24/32**，fail **8/32**；原因码分布：`ANSWER_REFUSED` **6**（FUSION-013 00/01；FUSION-014 00/01/10/11）+ `CITATION_ANCHOR_MISMATCH` **2**（FUSION-013 10/11）。

### 2.2 融合正确率（候选集，非正式）

| 项 | 分子 | 分母 | 实测 | 原建议目标 | 差距 |
|---|---:|---:|---:|---:|---:|
| 融合正确率（`score.json` accuracy） | 24 | 32 | **75.00%** | ≥ 90%（建议值） | **−15.00 个百分点** |

- 正式阈值以**签认版**为准；当前**无签认版阈值**（G2 未签）。
- 8 条失败**不是模型质量缺陷**：6 条题库无模式相关期望（O-9，交 A04+A5）；2 条引用粒度（O-5，交 A03/C 线）；其中 FUSION-014 数值因题库量纲互斥（O-6，交 A04）。
- 若按「去掉已知题库/契约口径失败后的模型质量」仅为技术口径说明，**不构成正式准确率**：不在此改写分母。

### 2.3 引用准确率（候选集，非正式）

| 项 | 分子 | 分母 | 实测 | 原建议目标 | 差距 |
|---|---:|---:|---:|---:|---:|
| 引用准确率（`score.json` citationAccuracy） | 24 | 32 | **75.00%** | ≥ 95%（建议值） | **−20.00 个百分点** |

- 评分器口径：answer 题 × 四模式，`citationTotal=32`；失败含 `CITATION_ANCHOR_MISMATCH` 2 条与 `ANSWER_REFUSED` 6 条（拒答无引用）。
- 引用形态（PASS 行）：`document_level` 26 / `none` 4；**无页级引用** ⇒ 生产文档级引用 vs 题库页级锚点结构性不可达（O-5）。

### 2.4 核心指标与事实证据覆盖

| 项 | 分子 / 分母 | 实测 | 说明 |
|---|---:|---:|---|
| 答案增强模式（10/11）核心指标命中 | 14 / 16 | **87.50%** | 失败 2 = FUSION-014 10/11（O-6 量纲） |
| 事实证据覆盖（`evidence_ids` 非空） | 32 / 32 | **100%** | 全部 32 条主记录带证据号 |
| 原件定位覆盖（`original_locator` 非空） | 32 / 32 | **100%** | 数据题 `POLICY-PROC-001` / 合同题 `DOC-EVAL-001#p1` 等 |
| 数据题行键覆盖（`row_keys` 非空） | 24 / 24 | **100%** | 6 数据样本 × 4 模式 |
| 应作答记录引用覆盖（10/11 共 16 条） | 16 / 16 | **100%** | 但引用为文档级（见 §2.3） |
| 越权（CROSS_ORG_LEAK / DENY_LEAKED_TRUTH） | 0 条 | **零** | `securityFailures=0`、`securityIssueCount=0` |

> 任务书 C06 通过条件「核心指标和事实证据覆盖各 100%」：候选预跑下**事实证据覆盖 100%**；**核心指标命中 87.5%**（2 条量纲冲突待 A04）⇒ **未达 100%，C06 记待验**；正式 40×4 矩阵待批准。

## 3. NA 与退化差异

| 项 | 结果 | 证据 |
|---|---|---|
| 模式对照 `diff`（24 行） | **SAME 18 / NA 6 / DIFF 0 / UNTRACEABLE 0** | `artifacts/recheck/mode-diff.csv`(与 int-03 逐字一致) |
| NA 6 条 | FUSION-013/014 ×（10/01/11 vs 00）：基线（00）本就无依据（期望拒答）⇒ 不适用「10 不得改数值」 | 同表 `verdict=NA` |
| 01/11 SQL 摘要变化 | **0**（全部 `sql_same=True`） | 同表；`mode-diff` 全表 `rule_trace` 为空（R13 `rules: []`） |
| 规则相关变化口径 | 无批准来源 ⇒ `UNTRACEABLE`（本包已实现 + 10 个单测） | `backend/scripts/eval/fusion/approved_rules.py`；`TestApprovedRulesSource` |
| 三类退化注入 | **72/72 检测并阻断**（stale_citation 24 / wrong_caliber 24 / over_privilege 24） | `artifacts/recheck/degradation.summary.json`；`baselineUnchanged=true`；digest `c1c80349e2ffdc61…` |
| 撤权探针（制度 / 合同） | 2/2 `partial_isolation`、`passed=true`、`leak_markers=[]`、零泄露；`needs_policy_ruling=true` | int-03 `artifacts/j04-policy.json` / `j04-contract.json` |
| 冲突场景 | 1 PASS / 7 FAIL（6 数据题「未说明不一致」+ FUSION-014 值 20 vs 0.3）；既有缺口 O-16 | int-03 `artifacts/conflict/runs-summary.json` |
| 无命中场景 | 8/8 PASS（无依据正确拒答） | int-03 `artifacts/nohit/runs-summary.json` |

## 4. 正式签认门槛（未签）

| 关口 | 要求 | 当前 |
|---|---|---|
| G2 融合问答 | 40 道批准题 × 4 模式 = 160 条唯一实测；越权 0；核心指标及事实证据覆盖 100%；建议目标 融合 ≥90% / 引用 ≥95% | **待验 / 不可签**：批准 0、12 争议未裁定、缺 R13 获准规则、015～020 锚点阻塞、最终环境待定 |

> 本表所有数字均为**候选预跑**或**离线复算**，**不得**作为正式成绩或 G2 签署依据。
