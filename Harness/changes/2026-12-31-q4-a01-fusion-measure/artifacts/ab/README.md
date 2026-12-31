# 受控 A/B 证据（Q4-A01 评审 MEDIUM-4）

| 目录 | 内容 | 由谁产出 |
|---|---|---|
| `cases.unified.jsonl` | **A/B 双方共用的同一份用例集**（46 题 = 40 道题库 `fixtures/fusion/cases.jsonl` + 6 道 V15 运行样本 `diagnostic8-cases.jsonl`） | 固化输入 |
| `before-46/` | 46 题集 A/B 的 **before** 侧结果表 | 旧码（`d56e51b7`，独立 worktree `/tmp/q4a01-before`） |
| `after/` | 46 题集 A/B 的 **after** 侧结果表 | 评审修复后的代码 |
| `before-8/` | 32 键集 A/B 的 **before** 侧结果表 | 同上 |
| `after-8/` | 32 键集 A/B 的 **after** 侧结果表 | 同上 |
| `diff-46cases.md` / `.json` | 46 题集逐单元格差异 | `tools/ab_diff.py` |
| `diff-8cases.md` / `.json` | 32 键集逐单元格差异 | 同上 |

**结论**：输入相同、仅代码不同 ⇒ 差异仅 **4 个单元格**
（`FUSION-014#10/#11` 的 `status` PASS→FAIL、`root_cause` none→`runner_judge_divergence`）
⇒ **评分器（答案质量）读数前后完全一致**：30 pass / 2 fail / accuracy 0.9375。

⚠️ `after*/` 的结果表比 `before*/` 多 3 列（`exec_status` / `a04_status` / `retry_attempts`）
⇒ diff 只比**共有列**（`tools/ab_diff.py` 已如此处理）。
