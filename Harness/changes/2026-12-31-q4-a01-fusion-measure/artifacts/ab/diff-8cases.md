# 受控 A/B 对照（**输入相同、仅代码不同**）

- before：`/tmp/q4a01-ab-before-8`｜after：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a01/Harness/changes/2026-12-31-q4-a01-fusion-measure/artifacts/ab/after-8`
- 行数：before 32 / after 32；**差异单元格 4**
- 新增列（after 才有）：exec_status, a04_status, retry_attempts

## 差异按列

| 列 | 差异行数 |
|---|---|
| `status` | 2 |
| `root_cause` | 2 |

## 差异明细

| 键 | 列 | before | after |
|---|---|---|---|
| `FUSION-014#10` | `status` | PASS | FAIL |
| `FUSION-014#10` | `root_cause` | none | runner_judge_divergence |
| `FUSION-014#11` | `status` | PASS | FAIL |
| `FUSION-014#11` | `root_cause` | none | runner_judge_divergence |
