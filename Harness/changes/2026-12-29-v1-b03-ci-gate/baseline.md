# B03 · CI 与 Merge Gate 独立复核 — baseline

- **日期**：2026-12-29（UTC）
- **仓库**：`sunql/QA`
- **分支 / worktree**：`feat/b03-ci-gate-review` / `.worktrees/b03`
- **基线 SHA**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（= 开工时 `origin/main`，即 #380 合并提交）
- **测试库**：`qa_metadata_test_b03_ci@127.0.0.1:5434`（本包自建；未触碰 5433）
- **证据目录**：`Harness/changes/2026-12-29-v1-b03-ci-gate/`（原始 JSON 见 `artifacts/`）
- **状态**：接手前一位被 429 中断的工作；保留其未提交改动并完成收口。

## 1. 接手时的现场（逐项核实）

### 1.1 工作树已有改动（上一位留下，未提交）

| 文件 | 接手时状态 | 本次处理 |
|---|---|---|
| `.github/workflows/merge-gate.yml` | 仅新增 `TOOL_CODE=0` 与注释（**未接通**） | 补完 `TOOL_CODE` 赋值与失败标题采用条件 |
| `backend/app/utils/ci_failure_set.py` | `_ciSurfaceAttribution` + `_reportNotes` 归因提示 + `_gateTitle` 失败标题 | 保留；修正提示二选一（避免矛盾处置） |
| `backend/app/utils/ci_report.py` | `_GATE_FAILURE_TITLES` + `gateFailureTitle` + `mainSideCiSurfaceNote` | 保留（复核通过） |
| `backend/app/tests/unit/test_ci_gate_title.py` | 上一位新增 6 条用例（其中 2 条 workflow 守卫当时 FAIL） | 保留并补强为 **13 条**（含参数化 5：未知 surface / exit 1–5 标题 / allow-ci-changes 不出现 exit 6 提示 / 顺序与布尔结构不变量）；`ruff format` 并补入 `.github/CODEOWNERS`（`test_ci_*` 守卫授权面，否则 `test_ci_codeowners` 2 条失败） |
| `.github/CODEOWNERS` | 新守卫用例未登记授权面 ⇒ 首轮全量 `test_ci_codeowners` 2 条 FAIL | 新增 `backend/app/tests/unit/test_ci_gate_title.py @sunql`，复跑转绿 |

### 1.2 分支保护与必需检查（只读查询）

`artifacts/branch-protection-main.json`：

- `required_status_checks.checks` = **仅** `merge-gate / failure-set-diff`（app_id 15368，来源 GitHub Actions）
- `required_status_checks.strict` = `false`
- `enforce_admins` = `false`（管理员可绕过必需检查合并）
- `restrictions` = `null`

### 1.3 PR #380（G380 对象）

`artifacts/pr380.json` / `pr380-head-check-runs.json`：

| 项 | 值 |
|---|---|
| state | MERGED |
| head | `588a73609fffdea123e111a8ae0b379fdc23e271` |
| base | `187ca568cfb7c1a64ad8f958eb3c929873be2232`（= #374） |
| merged_at | `2026-12-29T13:59:00Z` |
| merged_by | `sunql` |
| merge commit | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（= 当前 main） |
| 改动 | 53 files / 15 commits（多为 docs/nav 截图与前端代码） |

PR 最新 CI run `52521029781`（head `588a7360`）：

- `event=pull_request`，`created_at=2026-12-29T12:30:51Z`，`updated_at=13:56:33Z`，`conclusion=success`
- 9 个 job 全部 `success`（Frontend / typecheck + coverage、Backend / unit shard 0–3、Backend / integration shard 0–3）

PR 最新必需检查 `merge-gate / failure-set-diff`（check run `162540925618`）：

- `started_at=13:57:46Z`，`completed_at=13:57:46Z`，**`conclusion=failure`**
- 标题（修复前通用文案）：`退出码 6 ⇒ 不可通过（净新增 / 不可用 job / 核心集合缺失 / 待人工确认）`
- summary 首行：`结论：不可合并（CI_SURFACE_CHANGED）`
- 基线 run `52445936498`（head `d9f5f8f1`，失败 0）；PR run `52521029781`（head `588a7360`，失败 0）；净新增/净丢失 0
- 归因到本 PR 的 CI 相关面文件（`P`）：
  - `frontend/e2e/v13-dev12.playwright.config.ts`（PR 纯新增）
  - `frontend/e2e/v13-dev18-dev20.playwright.config.ts`（PR 纯新增）
- 归因不到本 PR 的 CI 面文件（`A`，main 侧推进）：`backend/alembic/versions/0234_business_object_published_release.py`、`frontend/e2e/v13-d01-before.playwright.config.ts`
- gate run `52535676237` 日志：`tool_exit_code=6`、`core_check_exit_code=0`

人工裁决：

- PR #380 评论 `2026-12-29T13:58:55Z`（sunql）标题「门禁裁决：CI_SURFACE_CHANGED —— 人工确认通过」（见 `artifacts/pr380-comments.json`），逐条说明两个 playwright 配置为取景专用、CI 不执行 playwright、未改任何能压掉 FAILED 行的文件，显式豁免并准予合并。
- 13:59:00Z 由 `sunql` 合并；因 `enforce_admins=false`，GitHub 上必需 check 仍是 `failure`。

### 1.4 合并后 main CI（run `52536092597`）

- `event=push`、`head_branch=main`、`head_sha=d3d6731a`、`created_at=2026-12-29T13:59:02Z`
- **最终（15:35:49Z completed）：`conclusion=success`，9/9 job success**（`artifacts/main-ci-run-52536092597-final.json`、`...-jobs-final.json`）
- 由它触发的 main push merge-gate run `52554008696`（15:35:52Z）/ check `162604268172`（15:37:05Z）= **failure exit 6**（`CI_SURFACE_CHANGED`，**归因不到本 PR**，基线 d9f5f8f1 滞后；非代码失败；详见 `verification.md` §2）

### 1.5 #375–#379 无遗留独有变更（独立复核）

方法：本地 `git fetch origin pull/{375..379}/head`，逐个 PR 取其 changed files，与 `origin/main`（`d3d6731a`）做 `git diff --name-only origin/main <pr-ref> -- <files>`。

| PR | 状态 | 改动文件数 | 与 main 同名文件差异 |
|---|---|---|---|
| #375 | CLOSED（未合并） | 4 | 空（逐字节一致） |
| #376 | CLOSED（未合并） | 10 | 空 |
| #377 | CLOSED（未合并） | 6 | 空 |
| #378 | CLOSED（未合并） | 18 | 空 |
| #379 | CLOSED（未合并） | 14 | 空 |

⇒ #375–#379 的独有内容全部已在 main，**无遗留独有变更**。文件清单见 `artifacts/pr375-files.json` … `pr379-files.json`。

### 1.6 在途 PR（不裁决，仅记录）

| PR | head | 状态 | 本轮 CI |
|---|---|---|---|
| #381（样板作用域补齐） | `cd3eb943` | OPEN | run `52541571645`（pull_request，created 14:29:06Z，进行中；frontend success，其余跑中） |
| #382（UI-V15-B 证据） | `4a157df0` | OPEN | run `52544066709`（pull_request，created 14:42:42Z，queued） |
