# NAV-F01 · 门禁修复验证（仅补证）｜ Harness V1.3

> 状态：**IN_PROGRESS（WAIT_CI）** ｜ 日期：2027-01-02
> B 线执行代理 ｜ 分支：`nav/nav-f01-f06` ｜ worktree：`.worktrees/nav-f01-f06`
> 基线：`origin/main = 96dbb8e6`（`#406` 合并后）
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F01_门禁修复验证.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`

## 0. 范围与分类

| 分类 | 内容 |
|---|---|
| 复用 | 已合修复 `Harness/changes/2027-01-02-merge-gate-main-push-freshness/`（`--judged-kind`、`--run-sha`、`resolveMainPushFreshness`、`ci_gh.mainPushRunMismatch`）；`.github/workflows/merge-gate.yml`；`backend/app/utils/ci_failure_set.py`、`ci_head.py`、`ci_gh.py`、`ci_surface.py`；`Harness/changes/2027-01-01-q4-merge-gate-exit5-arbitration/` 裁决先例 |
| 仅补证 | 核对 PR #404（head `bce8c1c0`）九项成功 + exit 6 事实；逐一对照 main CI run × workflow_run merge-gate 的 run ID / attempt / 事件 / HEAD_SHA / judged-kind / 基线 run / 退出码 / 独立 check；验证 main_push 不套 PR 新鲜度、PR 仍拦旧头；运行 `pytest -k ci_` 与 `git diff --check` |
| 确需代码修改 | 待核验（若发现工具缺陷，另立最小复现与红绿测试；不改规则降级） |
| 阻塞 | 待跟踪最新 main CI `53240476894` 及其 merge-gate（运行中记 `WAIT_CI`） |

## 1. 门禁对照表（待填）

_（实测中）_

## 2. 各 run 实测结论（待填）

_（实测中）_

## 3. 验证命令与退出码（待填）

_（实测中）_

## 4. 结论与剩余风险（待填）

_（实测中）_
