# R12 · 固定基线（T01 / C01）

- **单号**：R12 · V1.5.2 第三批增补 · B线 · CI 独立门禁与基线核验
- **日期**：2026-12-27（UTC）
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-r12`
- **分支**：`feat/v152-r12`（未 rebase / 未 merge / 未 checkout main）
- **实际 HEAD**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`test(p0-06): 第十五次重算 CI 基线（V1.5.2 C5 ONT-10 合并后：0 变化）`）
- **origin/main**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`git ls-remote origin refs/heads/main` 实测；HEAD == origin/main）
- **起始工作区**：clean（`git status --short` 为空）
- **开放 PR**：`gh pr list --state open` → `[]`
- **远端操作**：未 `git push`、未开 PR、未合并、未触发任何新远端 CI 运行、未接触生产

## 1. 输入与规则

| 类别 | 路径 |
|---|---|
| 任务书 | `docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R12_CI独立门禁与基线核验.md` |
| 总控 | `docs/1220/QA_Harness_V1.5.2_R12-R18/00_总控与派单顺序.md` |
| 审计对照 | `docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md` |
| 规则 | `CLAUDE.md`、`Harness/rules/测试规范.md`（CI 合并判据 / 目录分片稳定性 / 基线重算纪律） |
| 闸门工作流 | `.github/workflows/ci.yml`、`.github/workflows/merge-gate.yml` |
| 闸门工具 | `backend/app/utils/ci_failure_set.py`（CLI 编排，791 行）、`ci_judge.py`（判定，504 行）、`ci_report.py`、`ci_surface.py`、`ci_head.py`、`ci_gh.py`、`ci_flakes.py`、`ci_pytest_log.py`、`ci_shard.py`、`ci_text.py` |
| 核心集合脚本 | `.github/scripts/check_core_test_set.py`（356 行）、`.github/ci-core-test-set.json`（v1，`zeroRedMode=absolute`，9 jobs / 51 coreIntegrationTests） |
| 基线文件 | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`（1435 数据行 + 表头） |
| 基线生成器 | `Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py` |
| 台账 | `Harness/changes/2026-12-17-v14-d07-ledger/README.md`（第 12–15 次重算） |

## 2. 目标 SHA 链与 GitHub 现状快照

| 角色 | SHA | 说明 |
|---|---|---|
| #332 PR 头 | `1c5a348103cc5268b4cb5a2ece7ea95cbf2fe469` | `feat/v152-c5`，CI #1027 |
| #332 合并提交 | `ddb40635ac2e3e57341d4690a52b35902cd962e0` | squash merge，2026-12-27T11:55:42Z，merged_by `sunql` |
| 第十三次重算 | `e37298169cd5d21f8f70a6f40c81e07901fec91a` | baseline 1428 → 1435 行（+7 核心节点） |
| 第十四次重算 | `950fb31e58a88bf3de0532d84dbcfe40f231e70a` | baseline 1435 → 1435（0 行变化）；#332 的基线 |
| 第十五次重算 / 当前 HEAD / 当前最终候选 | `fe2fe77e0ed325085945ef8c921f41dd30149e36` | baseline 1435 → 1435（0 行变化）；C5 合并后重算确认 |

已核对的仓库配置（只读 `gh api`）：

- workflow：`CI` id `401716516`（`.github/workflows/ci.yml`，active）；`merge-gate` id `407228278`（`.github/workflows/merge-gate.yml`，active）。
- `main` 分支保护可读：
  - `required_status_checks.contexts = ["merge-gate / failure-set-diff"]`
  - `required_status_checks.checks = [{"context":"merge-gate / failure-set-diff","app_id":15368}]`
  - `strict = false`
  - `enforce_admins.enabled = false`
  - `required_linear_history.enabled = false`
  - `allow_force_pushes.enabled = false`
  - `allow_deletions.enabled = false`
  - 快照：`evidence/branch-protection-main.json`
- 本机工具链：macOS（Darwin 27.4.0）、`backend/.venv` Python 3.12.16 / pytest 9.1.1、隔离测试库 `qa_metadata_test_v152_r12`（端口 5434，仅按仓库规则导出；未触碰 5433 的 `qa_metadata`）。

## 3. 前置回执与可复用证据

| 项 | 结论 | 证据 |
|---|---|---|
| 20 个 V1.5.2 包已合入 main | 是（#310–#316 / #320–#328 / #329–#331 / #332） | `git log --oneline -30`；台账第 12–15 次重算 |
| 第 12–15 次基线重算已提交 | 是 | `fac5c55f`（第 12 次，仅 README）/ `e3729816`（第 13 次，baseline.csv +7 行 + README）/ `950fb31e`（第 14 次，仅 README）/ `fe2fe77e`（第 15 次，仅 README） |
| 基线现状 | 1435 行 = 9 job + 51 core-suite + 667 core-node + 708 unit-file；integration 文件 564（141/141/141/141） | 离线 CSV 统计 + `git diff 85d85138..HEAD -- backend/app/tests/integration`（+14 个 `test_*.py`） |
| #329–#331 原检查 | 通过（独立复核） | 见 `verification.md` §2/§3 与 `gate-runs.csv` |
| #332 合并 | 已合并（admin，required check 为 failure 时经 `enforce_admins=false` 合入） | PR #332 API、check `161113200082`、`branch-protection-main.json` |
| 本包是否改动代码/门禁 | **否**（仅归档文档 + 证据；未改脚本/阈值/保护规则） | `git status --short` 仅新增 `Harness/changes/2026-12-27-v152-r12/` |

## 4. 第一处与预期不符的位置

1. **#332 的必需检查在合并时是 failure，不是绿灯**：`check 161113200082`（`merge-gate / failure-set-diff`，head `1c5a3481`）结论 `failure`，退出码 5 `NEEDS_REVIEW`（净新增 0 / 净丢失 1）。PR 于 2026-12-27T11:55:42Z 由 `sunql` 合入（`enforce_admins=false`）。
2. **当前 HEAD（最终候选 `fe2fe77e`）必需检查为 failure**：CI #1029（`52104800025`）integration shard 0 真实失败 1 条（`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`，断言 `[201, 409]`），gate 检查 `161141328639` 退出码 1 `NEW_FAILURES`。
3. **归属字段口径**：`merge-gate` 的 workflow run API `head_sha` 是触发时默认分支 tip（如 `#995`/`#996` 都显示 `fe2fe77e`），而**写回的必需 check 的 `head_sha` 才是被判 run 的 `head_sha`**（`161114249973` → `ddb40635`；`161113200082` → `1c5a3481`；`161141328639` → `fe2fe77e`）。以 check `head_sha` / 日志 `HEAD_SHA` 为准，不以 workflow run API `head_sha` 归因。
4. **历史异常（e3729816 主线直推 gate）**：`merge-gate #985`（`52071572006`）退出码 6 `CI_SURFACE_CHANGED`（未归因 CI 文件 `backend/alembic/versions/0233_v152_int02_semantic.py`、`backend/app/tests/_testapp.py`），check `161007793446` 为 failure；与总控 §5 的记载一致。
5. **依赖不足 / 外部阻塞**：T07「同一候选三轮完整运行」需要触发新远端运行，本单**无授权** ⇒ 标待验，解锁人：B5 主责 + D（发布条件）；当前候选的失败用例归 C3 / ONT-09（#324）修复或书面裁决。
