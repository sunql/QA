# Q4-A04 · rollback ｜ 退化评估与 500 题名册准备（含 D-10 扩容）

**任务**：Q4-A04 ｜ **日期**：2027-01-01 ｜ **原则**：**历史名册只读；新版按版本退回；保留审批记录；拒绝跨版本拼接。**

## 1　本包改动面与回退

| 面 | 是否改动 | 回退方式 |
|---|---|---|
| 产品业务代码 / 迁移 / CI | **否** | 不适用 |
| 旧题库/旧名册/旧计划（`cases.jsonl` / `roster.jsonl` / `plans.jsonl`） | **否**（只读未改） | 不适用 |
| 共享库 5433 / 专用库 5434 | **否**（5433 未连接；5434 仅 SELECT alembic 版本） | 无数据变更 |
| 评测来源登记 `scripts/eval/fusion/sources.py` | **是**（新增 `PROD-SAMPLE` + 6 个 `DOC-EVAL-0xx` 来源登记，`truthPending=False`） | `git revert` 本包提交；不影响旧 40 题行为 |
| 新夹具 `cases-expansion.jsonl` / `roster-500.jsonl` / `plans-500.jsonl` | **是（仅新增）** | 删除三个新文件即回退 |
| 新构建器 `scripts/eval/build_fusion_expansion.py` | **是（仅新增）** | 删除文件 |
| 新单测 `test_q4_a04_roster_expansion.py` | **是（仅新增）** | 删除文件 |
| 本包目录 `Harness/changes/2027-01-01-q4-a04-degradation-500-roster/` | **是（仅新增）** | `git revert <commit>` 或删除目录 |

## 2　名册版本化与退回协议

1. **历史名册只读**：`roster.jsonl`（300 行）与 `cases.jsonl`（40 行）不在原地修改；本包未改。
2. **新版按版本发布**：本次扩容为新版本 `expansion-2027-01-01`（`roster-500.jsonl` / `cases-expansion.jsonl` / `plans-500.jsonl`，各自带 SHA-256）。旧版保留只读；不得跨版本拼接结果。
3. **退回步骤**：
   - 停用当前版本：从 `roster-500.jsonl` 切回 `roster.jsonl`（300 行）并同时撤销 `cases-expansion.jsonl` 引用；
   - 保留被退回版本的审批记录（`deliverables/approval-version-record.md`）与差异说明；
   - 若新版本已产出成绩，封存成绩、不与旧版对比；
   - 重跑 `tools/q4a04_roster_prepare.py` 与判定脚本，复核名册/基线摘要。
4. **审批记录留存**：D-10 授权（孙启琳 2027-01-01）记录在 `deliverables/approval-version-record.md` 与 `roster-500-summary.json#signoff`，回退时不得删除。
5. **退化基线版本化**：B-A01-32-CURRENT（`35c81adb…`）、B-A01-32-RAW（`9cc4e076…`）、B-A05-28x4（`ebb7f99f…`）只读保留；A06 新候选结果另存，不覆盖基线。

## 3　脚本回退与复验

| 场景 | 回退动作 | 复验 |
|---|---|---|
| 扩容构建器缺陷 | 删除新夹具与构建器；`git revert` | `python -m scripts.eval.build_fusion_expansion --check`（文件缺失时不适用）；旧夹具 SHA 不变 |
| 名册准备/判定脚本缺陷 | `git revert` 本包提交或恢复上一版本文件 | 重跑 `roster_prepare` + `judge review` + `small-sample`（预期 11/11） |
| 下游误用候选名册作 G5 正式名册 | 立即停用；按 `handoff-a06-frozen-roster.md` 标明「非正式、阻断 G5」 | `roster-500-summary.json#g5_blockers` 仍为阻断 |
| 下游把待批 60 题当已批 | 停用；改回 `candidate`（本包从未写成 approved） | `approved_count=28` 仅旧 28 题 |

回退后必查：`git status --short`、`git diff --check`、以及旧夹具 SHA 与基线一致。

## 4　不做回退的事

- 不删除/改写上游证据（A01/A02/A05/B06/D01/R17/R18/R19）；
- 不修改已签核 28 题的签核数据；
- 不自动发布、不自动重指派角色。
