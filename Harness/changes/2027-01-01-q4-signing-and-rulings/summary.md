# 第四批 · 逐题签核 / 12 项争议裁定 / 真值确认 —— summary（2027-01-01）

> 决定记录（SSOT）：[`decision-signing-and-disputes.md`](./decision-signing-and-disputes.md)
> 签核人：**孙启琳（sunql）**（五类业务签核角色兼任）　日期：**2027-01-01**

## 1　做了什么

| 项 | 结果 |
|---|---|
| 逐题签核 A04-40 | **28 题 `approved`**（`reviewer_ref = "sunql 孙启琳"`；凭据 `model_ref` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` 齐备） |
| 12 项争议 A04-12 | **Q1～Q12 全部裁定**（`DISPUTE_RESOLUTIONS` 登记；`DISPUTE_*` 缺件清零） |
| 真值确认 | `RECONFIRM`（013/014）与 `PENDING`（023）清零；来源登记册 8 条 `truthPending` → False |
| Q6 跨组织 | FUSION-003 / 004 / 005 身份 → `role=purchaser;org=A+B`；`scope.py` 支持多组织 org 串；`CROSS_ORG_SCOPE` 清零 |

签核后 precheck（`python -m scripts.eval.p1_09_review precheck`）：

```
按审核状态：{'approved': 28, 'rejected': 12}
业务已批准：28（候选 0 / 驳回 12）
口径争议登记：12 项（Q1～Q12）
缺件条数：301；按原因码：{'NO_BUSINESS_APPROVAL': 12, 'MODEL_REF_UNBOUND': 12,
  'ANCHOR_NOT_VERIFIABLE': 6, 'TRUTH_PLACEHOLDER': 11}
结构缺陷：0
```

⇒ **已批准 28 题零缺件**；余下缺件全部来自 12 道驳回题（12×2 + 6 + 11 = 41 条）与 260 道名册候选题。

## 2　改了什么

| 文件 | 改动 |
|---|---|
| `backend/scripts/eval/fusion/disputes.py` | 新增 `DisputeResolution` + `DISPUTE_RESOLUTIONS`（Q1～Q12）+ `disputeResolutionOf` / `isDisputeResolved` |
| `backend/scripts/eval/fusion/approval.py` | `_disputeGaps`：已裁定的争议不再列缺件 |
| `backend/scripts/eval/fusion/roster_check.py` | `DisputeDisposition` 增 `ruling`；已裁定 ⇒ `status=已裁定` + `required_to_close=已裁定：孙启琳 2027-01-01` |
| `backend/scripts/eval/fusion/truth_status.py` | `RECONFIRM_CASE_IDS → ()`、`PENDING_CASE_IDS → ()`（注释写明裁定依据） |
| `backend/scripts/eval/fusion/sources.py` | 8 条来源 `truthPending → False`（注释写明签认）；`DOC-EVAL-002` 的 `anchorVerifiable=False` 不变 |
| `backend/scripts/eval/fusion/scope.py` | `orgCodesOf` + `scopeFigures` 支持多组织 org 串（`A+B`）；新增 `ProcurementRow` 导入 |
| `backend/scripts/eval/fusion/manifest.py` | `buildApprovedManifest` / `_approvedCaseEntry` 透传 `today` / `sampleFingerprint`（签核后凭据判定同口径；缺省仍不适用） |
| `backend/scripts/eval/p1_09_review.py` | `manifest` 子命令把 `today` / `fingerprint` 传给 `buildApprovedManifest` |
| `backend/scripts/eval/build_fusion_cases.py` | 新增 `_SIGNED_CASE_IDS`（28）/ `_SIGNER_REF` / `_SIGNED_AT` / `_VALID_UNTIL` / `_SIGNED_MODEL_REF` / `_SIGNED_FIXTURE_SHA256` / `_IDENTITY_CROSS_ORG`；`_case()` 套签核字段；003 / 004 / 005 用 `org=A+B`；`buildRoster` 带 `reviewer_ref`（ROSTER_NO_REVIEW_EVIDENCE 要求） |
| `backend/scripts/eval/fixtures/fusion/{cases,roster,plans}.jsonl` | 由构建器重新生成（fixture == 构建器输出） |
| 单测 4 个文件 | 见 §3（断言更新到签核后的真实状态） |

## 3　验证（本机，`backend/`，venv）

| 测试文件 | 结果 |
|---|---|
| `test_p1_09_review_gate.py` | **50 passed** |
| `test_v14_a04_recompute.py` | **21 passed** |
| `test_v15_int03_roster.py` | **46 passed** |
| `test_v152_a02_formal_plan.py` | **43 passed** |
| `test_p1_09_cases.py` | **21 passed** |
| `test_q4_a01_unit_convention.py` | **33 passed** |
| `test_v15_int03_generation.py` | **39 passed** |
| `test_v15_int03_dedupe.py` | **11 passed** |
| `test_v15_int03_degradation.py` | **17 passed** |
| `test_v14_a05_main_record.py` | **20 passed** |
| `test_v10_a03_fusion_runner_fix.py` | **29 passed** |
| `test_v10_b02_identity_and_rules.py` | **24 passed** |

合计 **354 passed**（`pytest -q -p no:randomly`）。

CLI 复核：
- `python -m scripts.eval.validate_cases --input cases.jsonl --expected-count 40 --plans plans.jsonl --roster roster.jsonl` ⇒ **结论：通过**
- `python -m scripts.eval.p1_09_review precheck` ⇒ 退出码 **0**（有业务批准）

## 4　断言更新的正当性（改既有测试）

签核把题库从「40 candidate」推进到「28 approved / 12 rejected」+「12 项争议已裁定」+「来源真值已确认」
+「跨组织身份 A+B」。以下断言描述的是**签核前**的状态，必须随事实更新（测试意图不变）：

| 测试 | 旧断言 | 新断言 |
|---|---|---|
| `test_a0402_precheck_reports_zero_business_approval` → `..._signed_and_rejected_counts` | approved 0 / candidate 28 | approved 28 / candidate 0 / rejected 12 |
| `test_a0402_precheck_never_signs_on_behalf_of_business` | candidate 28 且 reviewer_ref 为空 | approved 28 均带 reviewer_ref；预检仍不改任何字段 |
| `test_a0402_placeholder_and_anchor_gaps_are_flagged` | 013 有 `TRUTH_RECONFIRM` | 013 已确认（无该缺件）；016 占位、015 锚点不可核仍成立 |
| `test_a0402_cross_org_scope_gap_flags_only_out_of_scope_cases` | 003/004/005 有 `CROSS_ORG_SCOPE` | 003/004/005 无（`org=A+B`）；改回 `org=A` 仍标 |
| `test_a0402_review_cli_exit_codes` / `test_a0405_precheck_default_exit_code_blocks_without_approval` | 题库默认 ⇒ 退出码 3 | 全 candidate 副本 ⇒ 3；签核后题库 ⇒ 0 |
| `test_a0404_current_approved_snapshot_is_empty_set` → `..._is_signed_set` | approvedCount 0 / 空集哈希 | approvedCount 28；`approvedWithOpenGaps=[]` |
| `test_a0404_truth_change_changes_snapshot_hash` | 1 题 | 28 题（整批签核） |
| `test_a0405_candidate_set_cannot_be_scored_as_passed` / `..._score_cli_blocks_on_unapproved_set` | 用题库当 candidate 集 | 构造全 candidate 副本（意图：候选集不得判过） |
| `test_a0405_approved_set_is_the_only_scorable_set` | 「1 approved + 其余 candidate」 | 全 candidate 副本里只标 1 题 approved |
| `test_a0405_truth_status_uses_explicit_list_not_free_text` / `..._source_truth_pending_appears_in_gap_table` | 013 有 `TRUTH_RECONFIRM`；001 有 `TRUTH_PENDING` | 已确认（无该缺件）；8 条来源 truthPending 全 False |
| `test_a0405_manifest_lists_approved_cases_with_open_gaps` | 手工标 1 题 approved | 去掉 001 的 `model_ref` ⇒ 仍列缺件码 |
| `test_v14_a04_recompute.py` 6 处 | 40 unbound / 3 CROSS_ORG / official 空集 / precheck 3 / 473 行 | 28 bound + 12 unbound / 0 CROSS_ORG / official 28 / precheck 0 / 301 行 |
| `test_v15_int03_roster.py` 10 处 | 全部未绑定 / disputeOpen 12 / officialReady 0 / approved 0 / CLI 退出 3 | 28 绑定 + 12 未绑定 / disputeOpen 0 / officialReady 28 / approved 28 / CLI 退出 0（带 `--sample-fingerprint`） |
| `test_v152_a02_formal_plan.py::test_approval_does_not_silently_pass_other_gates` | 断言 `DISPUTE_OPEN` 在 | 断言 `DISPUTE_OPEN` 不在（已裁定）；`TRUTH_PLACEHOLDER` / `ANCHOR_NOT_VERIFIABLE` 仍在 |

## 5　回退

`git revert <本提交>`（题库 / 争议登记 / 真值登记 / scope / manifest / 单测一并回退）。
无迁移；代码类改动未写 5433（D-08 的 system_config 变更另见 `applied-2027-01-01-d08-d18.md`，有当日备份）。

## 6　残项（下游）

- **正式分母 40 → 28**：`FORMAL_CASE_COUNT=40` 未改 ⇒ 正式 40×4 计划仍报 `APPROVAL_INCOMPLETE`（28 ≠ 40）⇒ 待 A05 / D 线裁定「分母口径」。
- **单价补齐（U-2）**：3 个 active 模型单价为 0（需模型成本责任方提供真实单价，未代填）。
- 015～020 法务复核（Q9 残项）。
- 落库类：D-08 / D-18 / D-12 见 `Harness/changes/2026-12-31-q4-authz-decisions/applied-2027-01-01-d08-d18.md` 与 `decision-d12-separation-of-duties.md`。
