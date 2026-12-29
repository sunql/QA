# B03 · CI 与 Merge Gate 独立复核 — rollback

## 1. 可回退范围

本包只改 4 个代码/工作流文件 + 新增 1 个证据目录；**未改**分支保护、未改 `ci.yml` concurrency/timeout、未改 CI 相关面清单、未改覆盖率/安全断言、未改任何业务代码或迁移。

| 文件 | 变更性质 |
|---|---|
| `.github/workflows/merge-gate.yml` | 记录 `TOOL_CODE`；失败路径采用工具标题（成功标题仍仅 `conclusion=success` 时采用） |
| `backend/app/utils/ci_failure_set.py` | `_ciSurfaceAttribution` + 失败标题（`_gateTitle`）+ 归因处置提示二选一 |
| `backend/app/utils/ci_report.py` | `_GATE_FAILURE_TITLES`、`gateFailureTitle`、`mainSideCiSurfaceNote` |
| `backend/app/tests/unit/test_ci_gate_title.py` | 新增 6 条守卫用例 |
| `.github/CODEOWNERS` | 登记 `test_ci_gate_title.py @sunql`（否则 codeowners 守卫 2 条失败） |
| `Harness/changes/2026-12-29-v1-b03-ci-gate/` | 本目录证据（删除即回退证据，不影响运行） |

## 2. 回退步骤（二选一）

### A. 仅回退门禁修复（保留证据）

```bash
git revert --no-edit <fix-commit-sha>   # 见 summary.md 记录的 fix commit
# 或：
git checkout <fix-commit-sha>^ -- \
  .github/workflows/merge-gate.yml \
  .github/CODEOWNERS \
  backend/app/utils/ci_failure_set.py \
  backend/app/utils/ci_report.py \
  backend/app/tests/unit/test_ci_gate_title.py
```

回退后恢复的行为：
- 失败路径 check 标题统一为 workflow 原通用文案：
  `退出码 ${code} ⇒ 不可通过（净新增 / 不可用 job / 核心集合缺失 / 待人工确认）`
- `_gateTitle` 对非 0 退出码返回 `None`（工具不写失败标题文件）；
- 归因不到本 PR 时报告仍会给出 `mainTipRemedyNote`（推新 commit）而非专属处置；
- 不影响判定逻辑与退出码，**不会**改变闸门红绿结论。

### B. 回退整个分支

```bash
git checkout main   # 或控制器基准分支；本包未合并到 main
git branch -D feat/b03-ci-gate-review
git push origin --delete feat/b03-ci-gate-review   # 仅当远端已推送且需撤回
```

## 3. 回退后复核

1. `cd backend && TEST_DATABASE_URL=... .venv/bin/python -m pytest app/tests/unit/test_ci_merge_gate_workflow.py app/tests/unit/test_ci_main_tip_note.py app/tests/unit/test_ci_failure_set_surface.py -q` 应保持通过（这些用例在修复前即存在；新增 `test_ci_gate_title.py` 随回退删除）。
2. 观察下一轮 PR gate：失败 check 标题应恢复为通用文案；判定码不变。
3. 工作流改动会移除 `gate title` 采用失败路径逻辑 ⇒ 无需数据库/配置回滚（无迁移、无环境变量、无密钥变更）。

## 4. 风险

- 修复仅影响 check 标题/报告提示文本，不影响 pass/fail；回退无数据风险。
- 回退 commit 自身会命中 CI 相关面（`.github/workflows/` 与 `ci_*.py` 在清单内）⇒ 回退 PR 同样触发 exit 6，需按既有「人工裁决 + bypass」流程处理，不是新引入问题。
