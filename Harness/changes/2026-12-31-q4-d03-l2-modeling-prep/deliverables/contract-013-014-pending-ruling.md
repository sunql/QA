# Q4-D03 · 合同事实题 FUSION-013 / FUSION-014 —— 待裁定登记（**本包不裁定**）

> 来源：Q4-D03｜日期 2026-12-31｜候选 `84167252`｜来源材料 `backend/scripts/eval/corpus/contract_001.pdf`
> 性质：**登记缺口**。本包**不裁定**、不代签、不改金标、不改题库。

## 1　事实（已复核，可引用）

原文 `contract_001.pdf`（DOC-EVAL-001，合同编号 HT-2025-0001，共 1 页 7 条）：

| 条款 | 原文 |
|---|---|
| 第三条 付款方式 | 买方在合同签订后 10 个工作日内支付**合同总金额的 30%** 作为预付款；货到验收合格后 30 个工作日内支付 60%；余款 10% 作为质保金 |
| 第六条 6.1 违约责任 | 卖方逾期交货的，每逾期一日，按**合同总金额的 0.3%** 向买方支付逾期交货扣款（违约金） |

题库与金标现状（`backend/scripts/eval/fixtures/fusion/cases.jsonl` 第 13/14 行）：

| 题号 | 问题 | 题库期望值 | 单位 | 题库 notes | 锚点 |
|---|---|---|---|---|---|
| FUSION-013 | 供应商中远供应链供应的冷轧钢板采购合同，约定逾期交货扣款比例是多少？ | **0.3** | 比例 | 「复用 A5 检索金标 DOC-EVAL-001 的条款事实（0.3%/天）」；`breakdown.per_day = 0.003` | `DOC-EVAL-001#p1` |
| FUSION-014 | 冷轧钢板采购合同约定的预付款比例是多少？ | **0.3** | 比例 | 「复用 A5 金标 locator『30%作为预付款』」 | `DOC-EVAL-001#p1` |

## 2　缺口：同值异义（**待裁定**）

两题的**期望值字面都是 `0.3`**，但原文对应的**量纲互斥**：

| 题号 | 原文百分比 | 原文比例（小数） | 题库记录 | 差异 |
|---|---|---|---|---|
| FUSION-013 | 0.3% | **0.003** | 0.3 | 若按「比例」解读 ⇒ **差 100 倍** |
| FUSION-014 | 30% | **0.3** | 0.3 | 一致 |

⇒ 同一个字面 `0.3` 在两题里代表**两个不同的量**。**在裁定前，两题的期望值都不能定稿**。

**本包不裁定。** 理由：题库备注、锚点表与 `disputes.csv` 三处口径均已把该项登记为**未裁定**（`disputes.csv` 的 Q9，status=未裁定，affected=FUSION-013~020 共 8 题，blocked=8）；`anchors.csv` 的 FUSION-013 / FUSION-014 两行 `anchor_status` 均为 **`verified_anchor_truth_pending`**，detail 明写「量纲 0.3% vs 题库 0.3 待 A04 裁定（O-6）」。

## 3　裁定需要写明什么（交 A04 / 法务回写）

| # | 项 | 说明 |
|---|---|---|
| 1 | 每题存储单位 | 比例（0.003 / 0.3）还是百分数（0.3% / 30%）？ |
| 2 | 展示单位 | 答案对外呈现为 `0.3%` / `30%` 还是 `0.003` / `0.3`？ |
| 3 | 两题互斥关系 | 明确「题库字面 0.3 不等于同一物理量」，防止后续按字面比较判通过 |
| 4 | 依据 | FUSION-013 → 原文 p1 **第六条 6.1**；FUSION-014 → 原文 p1 **第三条**（题库锚点目前只到页级 `#p1`，**条款级锚点需 C 线 / 法务补**） |
| 5 | 生效有效期 | 裁定生效日 + 适用范围（合同 HT-2025-0001 / HT-2025-0002） |
| 6 | 署名与日期 | 业务签署（法务 / 合同负责人）+ QA 落账（A04） |

## 4　谁能裁（**谁能解这个缺口**）

| 角色 | 裁什么 | 依据 |
|---|---|---|
| **法务 / 合同负责人** | 条款真值（Q9）：013 到底是不是 0.3%/天、014 是不是 30% 预付款，以及是否仍有效 | `Harness/changes/2026-12-27-v152-r17/disputes.csv` Q9 行（status=未裁定） |
| **A04 / QA 评测负责人** | 量纲与单位口径（O-6）：存储单位 / 展示单位 / 两题互斥关系 | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/approval-checklist.csv` A01-013-014 行 |
| **C 线** | 条款级锚点映射（把 `#p1` 补到条款级，不补造页码） | 同上 A01-015-020 行的「不补造页码」约束 |

## 5　裁定后 D05 / A05 怎么复测

1. 裁定结论**回写** `disputes.csv` Q9 行（status / ruling / conclusion / conclusion_date）与 `approval-dossier.md` §5；
2. 若涉规则，按 `disputes.csv` 的 `required_to_close` 登记**获准规则版本与有效期**（回填 `Harness/changes/2026-12-27-v152-r13/approved-rules.json` 的 `rules[]`）；
3. **按同题号复测**（不改题号、不删题、不静默移出分母）；
4. 复测条件（`anchors.csv` retest_condition）：「业务确认 Q9 仍有效 + A04 修订量纲/单位口径后，A5 按同题号复测」。

> ⚠️ **裁定前**：013 / 014 属 `answerability=measured_value_conflict`（`pending-signatures.csv`），
> **不得**在 R18 台账或 G2 评分里写成「通过」，也**不得**用宽容差把 0.3 当 0.003 判过
> —— `backend/scripts/eval/fusion/v15_runner_judge.py:104-108` 记录**旧**实现写死 `abs(got - want) > 0.5`
> ⇒ 文档冲突值 0.5 对期望 0.3 的差 0.2 被**误判为通过**（O-16 的 1/8「通过」是假绿）；
> **现行实现已改为按期望行自带的 `tolerance`（默认 0）判定** ⇒ FUSION-013（期望 0.3 / 真值 0.003，差 0.297）
> 在 tolerance=0 下**判失败**。本包**沿用现行口径，不改 tolerance、不放宽判据、不把失败改写成通过**。

## 6　证据位置

- 原文抽取：`Harness/changes/2026-12-31-q4-d01-authorization-continuation/evidence/01-corpus-pdf-facts.log`（D01 抽取，本包**复核一致**：第六条 6.1 = 0.3%，第三条 = 30%）
- 题库：`backend/scripts/eval/fixtures/fusion/cases.jsonl` 第 13/14 行
- 锚点：`Harness/changes/2026-12-27-v152-r17/anchors.csv` FUSION-013 / FUSION-014
- 争议：`Harness/changes/2026-12-27-v152-r17/disputes.csv` Q9
- 待签：`Harness/changes/2026-12-27-v152-r17/pending-signatures.csv` FUSION-013 / FUSION-014（review_status=candidate、reviewer_ref 空）
