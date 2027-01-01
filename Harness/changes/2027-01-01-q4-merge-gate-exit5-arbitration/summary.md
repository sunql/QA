# merge-gate 退出码 5 裁决 —— ca94337a main push（2027-01-01）

## 事实

- 闸门 run：`53076910603`（`workflow_run` → merge-gate / failure-set-diff，判 `main push`）
- 目标：`ca94337a`（main push，merge(q4-b06)；含 `fd94c86a` 分母 28 题）
- 结论：**退出码 5（净丢失失败用例非空）** ⇒ 须人工确认不是把失败藏起来了
- 差集：基线 run `53063012485`（`f004db42`）失败 2 条 → 本 run `53069301285`（`ca94337a`）失败 0 条
- **净丢失 2 条**：
  1. `app/tests/unit/test_v152_a02_formal_plan.py::TestAllGatesOpen::test_command_returns_ok_when_every_gate_is_open`
  2. `app/tests/unit/test_v152_a02_formal_plan.py::TestEmptyApprovedRulesBlocked::test_populated_rules_table_clears_the_blocker`

## 裁决：**不是藏失败**（净丢失成立，接受）

**根因**（日期炸弹）：这两个用例的规则登记夹具写 `effectiveToUtc: "2027-01-01"`；
`approved_rules` 的生效窗口是 UTC 左闭右开，**2027-01-01 当天该批规则即 EXPIRED**
（`loadApprovedRules` 返回空）⇒ 用例报 `APPROVED_RULES_EMPTY` / 退出码 3。是**时间相关**，
与产品逻辑无关（main `f004db42` 上同样失败，非本批引入）。

**修法**（`fd94c86a`，已随 `ca94337a` 合入）：把这两处夹具的 `effectiveToUtc` 由
`2027-01-01` 改成 `2028-01-01`（`git show fd94c86a -- backend/app/tests/unit/test_v152_a02_formal_plan.py`）。
测试意图未变（这些用例断言的是「规则非空 ⇒ 闸门放行」）。

**证据**：
- 本地（A05 分母 worktree）`test_v152_a02_formal_plan.py` + `test_v10_a03_fusion_runner_fix.py`：**76 passed**
- CI run `53069301285`（`ca94337a`）：**9/9 success**；核心测试集合检查 **OK**
- 无任何断言被删除 / 被 skip / 被改弱（只改了两处日期字面量）

## 结论

`ca94337a` 作为新绿基线；后续 merge-gate 以 `53069301285` 为基线重对差。

## 附：第二次（`d9c8473b` main push，run `53094537070`）

同一情形再次出现：基线 `53083058816`（`e09012c1`）失败 2 条 → `53089008197`（`d9c8473b`）失败 0 条；
净丢失 2 条仍是
`test_v152_a02_formal_plan.py::TestAllGatesOpen::test_command_returns_ok_when_every_gate_is_open` 与
`TestEmptyApprovedRulesBlocked::test_populated_rules_table_clears_the_blocker`。
根因同上（`effectiveToUtc=2027-01-01` 到期），**修法** = `f3b5cac6` 把这两个空规则表用例改用 tmp 空夹具
（因 `approved-rules.json` 已回填 1 条规则）；测试意图不变。裁决：**不是藏失败**，接受 `d9c8473b` 为绿基线。
