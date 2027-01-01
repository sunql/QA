# 变更：Q4 A05 · 正式口径分母改为 28 题（40 − 12 驳回题）

- **日期**：2027-01-01
- **分支 / 工作树**：`feat/q4-a05-formal28-denominator` / `.worktrees/q4-a05d`（基线 `f004db42` = main）
- **状态**：本地提交（未 push / 未开 PR / 未合入）
- **关联裁定**：D-11（FUSION-015~020 书面驳回，「从正式评分分母剔除」）、D-17（FUSION-016~021、025、029~031、033 书面驳回，「从正式题集剔除」）；2027-01-01 用户裁定：**正式分母 = 40 − 12 = 28 题，按 28 × 4 = 112 唯一计划键跑 G2**
- **迁移**：无（纯评测脚本与单测）

## 1. 背景与改动

现状 `FORMAL_CASE_COUNT = 40` 仍把 40 当正式分母 ⇒ 当前题库 28 题 approved 时正式 40×4 计划闸门
报 `APPROVAL_INCOMPLETE`（28 ≠ 40），且 `checkCaseIds` / `checkPlanKeys` 用全部 40 题（含 12 道
驳回题）推期望值。本次按 28 题有效分母收口：

| 文件 | 改动 |
|---|---|
| `backend/scripts/eval/fusion/v152_formal_plan_types.py` | `FORMAL_CASE_COUNT = 28`（`FORMAL_KEY_COUNT` 自动 = 112）；新增 `REJECTED_REVIEW_STATUS` / `effectiveFormalCases(cases)` / `rejectedCaseIds(cases)`；profile 键名保留 `formal40`，docstring / note 注明「口径名沿用历史名，自 2027-01-01 起按有效分母 28 题 / 112 键执行」；`explore` 同步 28/112 |
| `backend/scripts/eval/fusion/v152_formal_plan.py` | `buildFormalPlan` 进入校验前用 `effectiveFormalCases` 过滤（`review_status != "rejected"`），计划行/键与全部校验（caseIds / planKeys / caseFields / approval / businessGaps / anchors）只对 28 题生效；`planFixtureRows`（`plans.jsonl` 仍 160 行 40 题）按 `rejectedCaseIds` 过滤后再逐键比对（未知题号仍能被陈旧键检测捕获） |
| `backend/scripts/eval/fusion/v152_formal_run.py` | `PROFILE_SPECS` 的 `formal40` / `explore` 改用 `FORMAL_CASE_COUNT` / `FORMAL_KEY_COUNT`（28 / 112）；`_casesForProfile` 非 diagnostic8 口径同样过滤 rejected |
| `backend/scripts/eval/fusion/v152_formal_plan_checks.py` | 报错文案与 docstring 的「160 唯一键 / 40 题」措辞改为「唯一计划键（题数 × 4 组）/ 28 题正式」 |
| `backend/scripts/eval/fusion/v152_formal_plan_cmd.py` / `run_fusion_formal.py` / `run_fusion_v15.py` | docstring / CLI help 的 40×4 / 160 表述改为 28×4 / 112（`formal40` 口径名不变） |
| `backend/app/tests/unit/test_v152_a02_formal_plan.py` | 断言 160→112、40 题→28 有效题；新增：当前题库 28 approved 下 `APPROVAL_INCOMPLETE` 消失（`checkApproval` 返回空）且 12 道驳回题不出现在 plan keys；`_effective()` 过滤 helper；真值/锚点闸门用例改为在有效题集上构造（原依赖驳回题的 `TRUTH_PLACEHOLDER` / `ANCHOR_NOT_VERIFIABLE`）；2 处 `effectiveToUtc` 由 `2027-01-01` 改为 `2028-01-01`（原测试在 2027-01-01 当日起因规则窗口过期而失败，**在 main 上同样失败**，属日期腐化） |
| `backend/app/tests/unit/test_v10_a03_fusion_runner_fix.py` | 断言 160→112；formal40 阻塞用例改为构造「有效 28 题中 1 题未批准」以验证 `APPROVAL_INCOMPLETE`；新增当前题库 28 approved 无 `APPROVAL_INCOMPLETE` 且 112 键用例 |

**未改**：`backend/scripts/eval/fixtures/fusion/{cases,roster,plans}.jsonl`（`plans.jsonl` 仍为题库级 40×4 = 160 行）、
`scripts/eval/fusion/{disputes,sources,truth_status}.py` 的签核/争议/真值登记数据、`approved-rules` 相关逻辑、
`docs/1230/**`、`frontend/**`。

## 2. 旧断言 → 新断言

| 位置 | 旧断言 | 新断言 |
|---|---|---|
| `test_v152_a02_formal_plan.py` DryRun | `FORMAL_KEY_COUNT == 160`，`len(rows/uniqueKeys/keys) == 160` | `FORMAL_CASE_COUNT == 28`，`FORMAL_KEY_COUNT == 112`，`len(...) == 112` |
| 同上 mode 覆盖 | `len(caseIds) == 40` | `len(caseIds) == 28`（有效题集），并新增 `rejected` 12 题与 plan keys 不相交 |
| `test_no_approval_blocks...` | `_formal(_cases())` 直接断言 `APPROVAL_INCOMPLETE` | 构造 1 道有效题 `review_status=candidate` 后断言 `APPROVAL_INCOMPLETE` |
| `test_approval_does_not_silently_pass_other_gates` | 断言 `TRUTH_PLACEHOLDER` / `ANCHOR_NOT_VERIFIABLE`（此前由驳回题贡献） | 断言 `APPROVED_RULES_EMPTY` 仍在、无 `DISPUTE_OPEN`；另新增 `test_truth_placeholder_and_unverifiable_anchor_still_block` 用有效题集构造 `FUSION-016 #clause-3` 验证 |
| `test_unverifiable_anchor_blocks_as_business_gap` | 依赖 `_cases()` 自带不可核锚点 | 显式把 `cases[0].evidence_refs` 设为 `DOC-EVAL-002#clause-3` |
| explore / summary / key 文件 | `160` | `112` |
| `test_all_gates_open` | 40 道 deny 负例 / 160 键 | 28 道有效 deny 负例 / 112 键 |
| `test_v10_a03` formal40 阻塞 / executePlan / CLI | 消费 `_PLANS` 160 行 + `_CASES` 40 题，断言 160 | 过滤后 28 题 / 112 行 / 112 键；阻塞用例显式留 1 题未批准 |
| 规则有效期（2 处） | `effectiveToUtc = 2027-01-01` | `2028-01-01`（修日期腐化） |

## 3. 验证（命令与结果）

在 `.worktrees/q4-a05d/backend`：

- `.venv/bin/python -m pytest app/tests/unit/test_v152_a02_formal_plan.py app/tests/unit/test_v10_a03_fusion_runner_fix.py -q` ⇒ **76 passed**
- `.venv/bin/ruff check <全部改动 py 文件>` ⇒ **All checks passed!**
- `git diff --check` ⇒ 无输出（CLEAN）
- `.venv/bin/python -m scripts.eval.p1_09_review precheck --out /tmp/precheck_a05d.csv` ⇒ exit 0；
  40 题（approved 28 / rejected 12），业务已批准 28；缺件仅落在驳回 12 题与 260 名册候选
  （`NO_BUSINESS_APPROVAL` 12 / `MODEL_REF_UNBOUND` 12 / `ANCHOR_NOT_VERIFIABLE` 6 / `TRUTH_PLACEHOLDER` 11）
- `.venv/bin/python -m scripts.eval.run_fusion_v15 --cases scripts/eval/fixtures/fusion/cases.jsonl plan
  --out-dir /tmp/a05d_plan_check --profile formal40 --plans scripts/eval/fixtures/fusion/plans.jsonl
  --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json
  --candidate-version test-sha --model-ref test-model` ⇒ 题数 28 / 计划键 112 / 计划本体成立；
  阻断分布 `{'SAMPLE_FINGERPRINT_UNKNOWN': 28, 'APPROVED_RULES_EMPTY': 1}`，
  **`APPROVAL_INCOMPLETE` 已消失**（exit 3 仍来自样本指纹未传 + 获准规则空表，均为另两个前置）

## 4. 回退

- `git revert <本分支提交>` 即可（纯脚本与测试改动，无迁移、无数据写入、无前端依赖）；
- 无状态残留：`plans.jsonl` / `cases.jsonl` 未改，无需数据回滚。

## 5. 遗留 / 注意事项

- `fixtures/fusion/plans.jsonl` 仍为 40 题 × 4 = 160 行（题库级清单）；正式口径的 112 键由
  `buildFormalPlan` / `prepareFormalPlan` 过滤驳回题后推导。若后续重生成该文件，应保持题库级 40 题口径；
- `APPROVED_RULES_EMPTY`（`Harness/changes/2026-12-27-v152-r13/approved-rules.json` 的 `rules[]` 为空）
  仍是正式计划 blocker，本次按任务边界**未改**；
- `p1_09_review precheck` 仍对 12 道驳回题列缺件（其 `review_status=rejected`，不进正式分母），属预期；
- 正式计划在真实 CLI 下若未传 `--sample-fingerprint`，还会出现 28 条 `SAMPLE_FINGERPRINT_UNKNOWN`
  （既有行为，传样本指纹即消）；与本次分母改动无关。
