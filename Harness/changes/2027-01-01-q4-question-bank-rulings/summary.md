# 题库裁定落盘（D-03 / D-11 / D-17）—— 2027-01-01

> 依据：`Harness/changes/2026-12-31-q4-authz-decisions/decision-authorization-batch.md`
> （孙启琳 2026-12-31 的 20 条决定：D-03 = A01-013-014；D-11 = A01-015~020；D-17 = A04-11）
> 签核人：孙启琳（五类业务签核角色兼任）

## 1　改了什么

### D-03 · FUSION-013 真值口径（以合同原文为准）

| 题 | 改前 | 改后 | 依据 |
|---|---|---|---|
| **FUSION-013** `late_delivery_deduction_rate` | `value: 0.3`（比例） | **`value: 0.003`**（比例） | 合同原文「合同总金额的 **0.3%**」= 比例 **0.003**（A02 的 `notes`/`breakdown.per_day=0.003` 也都指向 0.003） |
| FUSION-014 `prepayment_rate` | 0.3 比例 | 不变（30% = 0.3） | 原文「30%作为预付款」 |

- 同步改：`scripts/eval/build_fusion_cases.py`（题库构建器）、`scripts/eval/fusion/contract_fixture.py`（CONTRACT_CLAUSES 的 value）
- 说明：013 的 `breakdown.per_day` 原本就是 0.003，未改

### D-11 + D-17 · 12 题书面驳回（`review_status: rejected`）

`review_status: candidate → rejected`，`reviewer_ref: "孙启琳 2027-01-01 书面驳回（D-11/D-17）"`

| 由 | 题号 |
|---|---|
| **D-11**（015~020 从正式评分分母剔除，待法务复核） | `FUSION-015` `016` `017` `018` `019` `020` |
| **D-17**（11 道占位题书面驳回） | `FUSION-016` `017` `018` `019` `020` `021` `025` `029` `030` `031` `033` |
| **实际驳回并集** | `FUSION-015` `016` `017` `018` `019` `020` `021` `025` `029` `030` `031` `033`（**12 题**） |

- **改的文件**：`scripts/eval/fixtures/fusion/cases.jsonl`（40 题 → candidate 28 / rejected 12）、
  `scripts/eval/fixtures/fusion/roster.jsonl`（同理 candidate 28 / pending 260 / rejected 12）
- **构建器**：`build_fusion_cases.py` 加 `_REJECTED_CASE_IDS`（12 题 frozenset）+ `_REJECTED_REF`，
  在 `_case()` 里统一套用（**fixture 必须 == 构建器输出**，`test_a0404_fixtures_on_disk_match_builder` 守卫）

### 连带更新的测试

| 测试 | 旧断言 | 新断言 |
|---|---|---|
| `test_p1_09_review_gate.py::test_a0402_precheck_reports_zero_business_approval` | `candidateCount == 40` | **`candidateCount == 28` + `rejectedCount == 12`** |
| `test_p1_09_review_gate.py::test_a0402_precheck_never_signs_on_behalf_of_business` | `all(candidate)` + `all(not reviewer_ref)` | **candidate 28 / rejected 12**；candidate 的 `reviewer_ref` 仍为空（未代签） |
| （`test_expectedRowsMirrorTheCaseLibrary` 靠 `contract_fixture` 的 value 修好，未改断言） | 0.3 == 0.003 失败 | 已通过 |

## 2　验证

- 相关单测 **240 passed**（`test_p1_09_review_gate` / `test_v152_a02_formal_plan` /
  `test_v10_a03_fusion_runner_fix` / `test_v15_int03_roster` / `test_v15_int03_generation` /
  `test_q4_a01_unit_convention`）
- 改后数据一致性：cases = candidate 28 / rejected 12；roster = candidate 28 / pending 260 / rejected 12；
  FUSION-013 rows value=0.003（unit 比例）；FUSION-014 value=0.3（不变）
- integration 的 `test_v15_int03_fusion.py` 只断言**原文文本**含 "0.3%"（未变）⇒ 不受影响

## 3　未做 / 注意

- **truth_status.py 的三个名单未改**（`PLACEHOLDER_CASE_IDS` / `RECONFIRM_CASE_IDS` / `PENDING_CASE_IDS`）：
  它们描述「为什么驳回」的登记册；驳回后仍会被 `_truthGaps` 列入缺件清单（不阻断）。
- **未代签 `review_status: approved`** —— 只做了驳回；其余 28 题仍是 candidate（未批准）。
- FUSION-013 的 `notes` 追加了裁定注释（「[2027-01-01 裁定 D-03…]」）。
- 未动 `truth_status`、未动 `approved_rules`、未改任何产品代码。
