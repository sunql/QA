# 同 SHA 三轮回归（main `f46761a1`）—— 汇总

计划依据：`docs/1211/1214/QA_Development_Plan_V1.2.md`
- §3「P0-06 测试发布」行：「**冻结新候选后同 SHA 三轮**」
- §5「G1 权限与发布」放行依据之一：「同版三轮」

## 1. 做法

- 候选 SHA：**main `f46761a1`**（本轮四个 PR #215/#216/#217/#218 合入后的 main）
- CI run：**49750991830**（main push 事件）
- 三轮 = **同一 run 的三次 attempt**（attempt 1 = 原始 push 事件；attempt 2/3 = 复跑）
  ⇒ 代码完全相同（合并 commit 在派发那一刻已冻结），只有执行环境不同 ⇒ 测的是「稳不稳」
- 驱动脚本：`scripts/three_round_regression.sh`（轮 1 = 既有 run，轮 2/3 = 复跑）

## 2. 结果

| 轮 | 时间 | 9 个 CI 作业 | 失败用例 |
|---|---|---|---|
| attempt 1 | 08:12 → 09:08 | **9/9 success** | **0 条** |
| attempt 2 | 17:09 → 18:01 | **9/9 success** | **0 条** |
| attempt 3 | 18:02 → 19:41 | **9/9 success** | **0 条** |

> 三轮里唯一的红是 \`merge-gate / failure-set-diff\`（exit 6）：main 直推也过裁决，
> 本次是 **CI 相关面**差异（本次 main 带进了新迁移 \`0216\` 与三个种子脚本 ⇒ 闸门判
> 「两次 run 的 CI 定义不可比」）。**这是闸门的预防性假拦**（其设计明确
> 「偏好假拦而不是 fail-open」），不是测试失败 ⇒ 按既有惯例做了人工裁决留痕
> （PR #217/#218/#220 的评论里各有一份）。

## 3. 作业明细（三轮一致）

| 作业 | 轮1 | 轮2 | 轮3 |
|---|---|---|---|
| Frontend / typecheck + coverage | success | success | success |
| Backend / unit shard 0 | success | success | success |
| Backend / unit shard 1 | success | success | success |
| Backend / unit shard 2 | success | success | success |
| Backend / unit shard 3 | success | success | success |
| Backend / integration shard 0 | success | success | success |
| Backend / integration shard 1 | success | success | success |
| Backend / integration shard 2 | success | success | success |
| Backend / integration shard 3 | success | success | success |

## 4. 过程中的两个工具缺陷（已修，留档）

1. **守望脚本把「gh 瞬时失败」当成「run 失败」**：原版在 \`gh run view\` 返回空 status
   时直接退出等待循环 ⇒ 17:40 误判「复跑触发失败」并结束脚本（轮 2/3 差点没跑成）。
   ⇒ 修法：**空状态重试**（不退出）+ 以 **attempt 计数真的涨了**才算复跑触发成功。
2. **基线录制 fake 缺方法会把「失败形状」固化成基线**：共享 fake 若缺
   \`completeStream\`（流式）或 \`searchSimilarQueries\`（few-shot），链路直接
   AttributeError ⇒ 第一次录出来的「流式事件序」末尾是 \`error\`、没有 \`done\`。
   ⇒ 录基线前**必须确认被录链路走的是成功路径**。

## 5. 结论与未完项

- ✅ **G1 的「同版三轮」达成**：同一 SHA 连续三轮 9/9 全绿、0 失败用例。
- ⚠️ 本记录只覆盖**测试与判据**这一侧。G1 的其余放行依据仍缺：
  「J01–08 联合验收」「迁移恢复」（隔离库 0205→0216 已验，见
  \`2026-12-16-ont02-class-card-view/summary.md\` §4.1）、「存量核查」、
  「生产条件有证据」。
- ⚠️ **生产侧不在本轮范围**（负责人决定：生产验证顺延到后期统一发版窗口）。

## 6. 关联

- 计划：\`docs/1211/1214/QA_Development_Plan_V1.2.md` §3（P0-06 行）/ §5（G1）
- 记忆：\`qa-system-p006-test-baseline\`、\`qa-system-milvus-flush-quota\`
- 同批变更：\`2026-12-16-p101-chat-event-baseline\`、\`2026-12-16-ont02-class-card-view\`
