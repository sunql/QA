# NAV-F01 · 门禁修复验证（仅补证）｜ Harness V1.3

> 状态：**PASS（候选 `96dbb8e6` 同 SHA：9 项 CI 全成功 + 独立必需检查 `merge-gate / failure-set-diff` 成功；无缺项/跳过/取消；F07 后按新候选重验）** ｜ 日期：2027-01-02
> B 线执行代理 ｜ 分支：`nav/nav-f01-f06` ｜ worktree：`.worktrees/nav-f01-f06`
> 基线：`origin/main = 96dbb8e6`（`#406` 合并后）｜ 证据分支起点 `b74c5e08`
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F01_门禁修复验证.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 性质：**仅补证**；未改动任何产品代码 / CI 规则；未改写已合修复。

## 0. 范围与分类

| 分类 | 内容 |
|---|---|
| 复用 | 已合修复 `Harness/changes/2027-01-02-merge-gate-main-push-freshness/summary.md`（`--judged-kind`、`--run-sha`、`resolveMainPushFreshness`、`ci_gh.mainPushRunMismatch`）；`.github/workflows/merge-gate.yml`（L178–L190 / L293–L294）；`backend/app/utils/{ci_failure_set,ci_head,ci_gh,ci_surface}.py`；`Harness/changes/2027-01-01-q4-merge-gate-exit5-arbitration/summary.md`（exit 5 先例，非 #404 的 exit 6 裁决） |
| 仅补证 | 对照 PR #404 头 `bce8c1c0` 九项成功 + exit 6 与实际合并事实；逐 run 比对 main CI × `workflow_run` merge-gate 的 run ID / attempt / 事件 / HEAD_SHA / judged-kind / 基线 run / 退出码 / 独立 check；按「被判提交」核对日志归属；运行 `pytest -k ci_` 与 `git diff --check`；跟踪最新 main CI `53240476894` 及其 merge-gate |
| 确需代码修改 | **未发现需要改动的代码/规则缺陷**（观察项 2 条见 §5，不构成阻断、未改） |
| 阻塞 | **无（本轮）**：最新 main CI `53240476894`（`96dbb8e6`）9/9 success；触发闸门 `#1208`（`53247083659`）`judged_kind=main push`、退出码 0、必需 check `164897968774` success 落在 `96dbb8e6`（详见 §4）。F07 后需按新候选重验 |

## 1. 结论摘要

1. **PR #404 事实**：head `bce8c1c0` 的 9 项 CI 全成功；其独立必需检查 `merge-gate / failure-set-diff`（`main` 分支保护唯一必需检查；`enforce_admins=false`，`raw/branch-protection-main.json`）为 **failure（退出码 6 `CI_SURFACE_CHANGED`）**，原因是 #404 本身改动了 CI 相关面（`.github/CODEOWNERS`、`.github/workflows/merge-gate.yml`、`backend/app/tests/unit/test_ci_failure_set_judged_kind.py`、`test_ci_head.py` 等）⇒ 与基线 run 失败集合不可比。
2. **未见 #404 的仲裁原文**：仓内检索（`grep` Harness/docs、`git log --grep`）未检索到关于 #404 / `bce8c1c0` / `CI_SURFACE_CHANGED` exit 6 的人工裁决记录；PR #404 无评论、无 review。合并事实：`sunql` 于 `2027-01-01T18:29:39Z` 合并（merge commit `6af8e6e9`）。**按总控口径记为「自动门禁 exit 6 + 人工合并」，不得记为自动绿**。
3. **main 直推门禁行为已生效**：`#1212`（`53180798354`，`6af8e6e9`）触发的闸门 `#1195`（`53188694994`）日志 `judged_kind=main push`，没有套用 PR 新鲜度守卫（未出现 `STALE_RUN` exit 3）；但因其基线是 `53163546448`（`78d770e7`，不含 #404 的 CI 面改动），仍按规则退出 **6（CI_SURFACE_CHANGED）**。这是 #404 合入后首个 main push 的预期结果；下一轮 main push 以 `#1212` 为新基线后恢复通过。
4. **`#1196`（`53189062443`）不是 `6af8e6e9` 的闸门**：日志显示其 `PR_RUN_ID=53181758358` / `HEAD_SHA=6c93d570` / `RUN_EVENT=pull_request` / `RUN_BRANCH=fix/recall-vector-scope-ods` ⇒ 它是 **PR #405** 的闸门（成功），check 落在 `6c93d570`。仅因 `workflow_run` run 对象的 `head_sha` 显示为触发时 main 尖端 `6af8e6e9`，在 Actions 列表与 `6af8e6e9` 的 check-runs 上看起来像 `6af8e6e9` 多了一条成功闸门 ⇒ **必须按被判提交归属日志，不能只看 Actions 列表**（同类：#1194 run 对象头 `4cc8a4f3` 实判 PR #404 头 `bce8c1c0`；#1197 run 对象头 `09cdb0cd` 实判 PR #406 头 `97f58d02`）。
5. **`#1215`（`53189216260`，`09cdb0cd`，PR #405 合并）**：9 项成功；闸门 `#1198`（`53196560521`）`judged_kind=main push`、基线 `53180798354`（`6af8e6e9`）、退出码 **0**、check `success`（净新增 0 ⇒ 可合并），落在 `09cdb0cd`。
6. **`#1216`（`53240476894`，`96dbb8e6`，#406 合并后最新 main）**：**已完成 9/9 success**（03:12:50Z→04:17:07Z，无跳过/取消）；触发闸门 **`#1208`（`53247083659`）**：`judged_kind=main push`、`PR_RUN_ID=53240476894`、`HEAD_SHA=96dbb8e6`、基线 `53189216260`（`09cdb0cd`，失败 0 条）、退出码 **0**、`core_check_exit_code=0`、必需 check `164897968774` `success` 落在 `96dbb8e6`（详情 §4）。候选 `96dbb8e6` 满足「基础九项 + 独立必需检查同 SHA 成功、无未解释缺项/跳过/取消」的 F01 验收（S2 的 F01 部分 PASS；F07 后按新候选重验）。

## 2. 门禁对照表

机器可读版：`docs/nav/evidence/NAV-F01/gate-runs.csv`；原始 JSON：`docs/nav/evidence/NAV-F01/raw/run-*.json`、`check-runs-*.json`、`check-*.json/.txt`、`merge-gate-env-*.txt`。

| CI run | 事件 / 分支 / HEAD | CI 结果 | 触发闸门 run | 闸门 run 对象 head | judged（PR_RUN_ID→HEAD_SHA）/ kind | 基线 run（head） | 退出码 / check | 独立 check 归属 |
|---|---|---|---|---|---|---|---|---|
| `53163546448` #1210 | push / main / `78d770e7` | 9/9 success | `53170211212` #1193 | `78d770e7` | `53163546448` / `main push` | `53094648209`（`c04a78ac`） | 0 / success | `78d770e7`（check `164650830709`） |
| `53168587531` #1211 | pull_request / `fix/merge-gate-main-push-freshness` / `bce8c1c0`（PR #404） | 9/9 success | `53176482049` #1194 | `4cc8a4f3`（main 尖端） | `53168587531`→`bce8c1c0` / `pull request` | `53163546448`（`78d770e7`） | **6** / **failure** `CI_SURFACE_CHANGED` | `bce8c1c0`（check `164670462026`） |
| `53180798354` #1212 | push / main / `6af8e6e9`（#404 合并） | 9/9 success | `53188694994` #1195 | `6af8e6e9` | `53180798354`→`6af8e6e9` / `main push` | `53163546448`（`78d770e7`） | **6** / **failure** `CI_SURFACE_CHANGED` | `6af8e6e9`（check `164709108960`） |
| `53181758358` #1213 | pull_request / `fix/recall-vector-scope-ods` / `6c93d570`（PR #405） | 9/9 success | `53189062443` #1196 | `6af8e6e9`（main 尖端，**非被判头**） | `53181758358`→`6c93d570` / `pull request` | `53180798354`（`6af8e6e9`） | 0 / success | `6c93d570`（check `164710360275`） |
| `53183071289` #1214 | pull_request / `feat/system-config-create-api` / `97f58d02`（PR #406） | 9/9 success | `53191273516` #1197 | `09cdb0cd`（main 尖端，**非被判头**） | `53183071289`→`97f58d02` / `pull request` | `53180798354`（`6af8e6e9`） | 0 / success | `97f58d02`（check `164717505119`） |
| `53189216260` #1215 | push / main / `09cdb0cd`（#405 合并） | 9/9 success | `53196560521` #1198 | `09cdb0cd` | `53189216260`→`09cdb0cd` / `main push` | `53180798354`（`6af8e6e9`） | 0 / success | `09cdb0cd`（check `164734254671`） |
| `53240476894` #1216 | push / main / `96dbb8e6`（#406 合并） | **9/9 success**（04:17:07Z 完成） | `53247083659` #1208 | `96dbb8e6` | `53240476894`→`96dbb8e6` / `main push` | `53189216260`（`09cdb0cd`） | **0** / **success**（净新增 0） | `96dbb8e6`（check `164897968774`） |

> 核对要点
> - 以上 CI 与闸门 run 的 `attempt` 均为 **1**（`raw/run-*.json`）；`ci_event` 列与 `judged_event/judged_branch` 列分别记录触发事件与被判对象事件（PR 的 `workflow_run` 均可追溯 `PR_RUN_ID/RUN_EVENT/RUN_BRANCH`）。
> - `run 对象 head` 是 `workflow_run` 事件的 `head_sha`（PR 事件时 GitHub 把它记为触发时刻 main 尖端；main push 事件时即被判 main 提交）。**被判提交以日志中的 `HEAD_SHA` / `PR_RUN_ID` 对应 CI run 的 `head_sha` 为准**，独立 check 也按 `HEAD_SHA` 落库。
> - 因此 `6af8e6e9` 的 check-runs 列表里既有自身闸门 `#1195` 的 failure（check `164709108960`），也有 PR #405 闸门 `#1196` 的工作流 job 级 `failure-set-diff` success（`164709944435`）；后者**不能**算作 `6af8e6e9` 的独立必需检查通过。
> - `53189216260`（#1215）的 check-runs 里同样能看到 `#1197`（PR #406）的 job 级 success（`164716981647`）与 `#1198` 的 `merge-gate / failure-set-diff` success（`164734254671`，落在 `09cdb0cd`）。
> - 每次 CI 完成时 `jobs` 列表会含一条 `merge-gate / failure-set-diff`（由闸门 API 创建的同名 check 被并入展示）；判据已按 `GATE_JOB_NAME` 排除自身，不参与对差。

## 3. 逐项核对（任务书 §3）

### 3.1 PR #404 头 `bce8c1c0`：九项成功 + exit 6 + 合并事实

- **九项 CI 成功**（run `53168587531`，event=pull_request，attempt=1）：`Frontend / typecheck + coverage`、`Backend / unit shard 0/1/2/3`、`Backend / integration shard 0/1/2/3` — 全部 `success`（见 `raw/run-53168587531.json`）。
- **自动门禁 exit 6**：闸门 run `53176482049`（#1194），check `164670462026` 落在 `bce8c1c0`：
  - `judged_kind=pull request`；`PR_RUN_ID=53168587531`；`HEAD_SHA=bce8c1c0…`；`RUN_EVENT=pull_request`；`RUN_BRANCH=fix/merge-gate-main-push-freshness`。
  - 基线 `53163546448`（`78d770e7`，失败 0 条）→ PR run `53168587531`（`bce8c1c0`，失败 0 条）：`净新增 0 / 净丢失 0`。
  - 原因：PR 改动了 CI 相关面（`.github/CODEOWNERS`、`.github/workflows/merge-gate.yml`、`backend/app/tests/unit/test_ci_failure_set_judged_kind.py`、`backend/app/tests/unit/test_ci_head.py` 等；摘要截断于 20000 字节内，原文见 `raw/check-164670462026.txt`）⇒ `CI_SURFACE_CHANGED`，**须人工裁决**，不传 `--allow-ci-changes`。
  - 核心测试集合检查：`结果：OK`（`core_check_exit_code=0`）。
- **合并事实**：PR #404 `state=MERGED`，`mergedBy=sunql`，`mergedAt=2027-01-01T18:29:39Z`，`mergeCommit=6af8e6e9…`；无评论、无 review。
- **仲裁/裁决原文检索**：`git grep -nE 'bce8c1c0|53176482049|164670462026|退出码 6|CI_SURFACE'`（`Harness/`、`docs/`）仅命中本次任务书与总控的既定口径；`Harness/changes/2027-01-01-q4-merge-gate-exit5-arbitration/summary.md` 只涉及 `ca94337a`/`d9c8473b` 的 **exit 5** 裁决，**不是** #404 的 exit 6 裁决。⇒ **未见仲裁原文，不引用、不虚构自动通过**；按总控记为「exit 6 + 人工合并」。

### 3.2 `#1212`（`53180798354`，`6af8e6e9`）及其 `workflow_run` 闸门

- CI：push / main / `6af8e6e9`；9 项 job 全部 `success`（`Frontend / typecheck + coverage`、`Backend / unit shard 0/1/2/3`、`Backend / integration shard 0/1/2/3`）；**无 skip、无 cancel**。
- 闸门 `#1195`（`53188694994`，created `19:34:42Z`，completed `19:35:35Z`）：
  - 日志 env：`PR_RUN_ID=53180798354`、`HEAD_SHA=6af8e6e9…`、`RUN_EVENT=push`、`RUN_BRANCH=main` ⇒ `judged_kind=main push`；workflow 传入 `--judged-kind main_push --run-sha 6af8e6e9…`。
  - 基线 `53163546448`（`78d770e7`，失败 0 条）：净新增 0 / 净丢失 0；退出码 **6** `CI_SURFACE_CHANGED`（原因：与 #404 的 CI 面文件差异；`归因不到本 PR` 文案见 §5 观察 O1）。
  - 独立 check `164709108960` 落在 `6af8e6e9`，`failure`。
  - **未触发 STALE_RUN**：`main push` 口径不套用 PR 新鲜度守卫（日志 `judged_kind=main push`；`tool_exit_code=6` 而非 3）。
- 说明：`#1212` 之后 main 未再在同一窗口内前进；「main 已前进仍恒新鲜」的行为由单测覆盖（§3.4）。

### 3.3 `#1215`（`53189216260`，`09cdb0cd`）与 PR #405/#406 闸门

- `#1215`（push main `09cdb0cd`，#405 合并）：9/9 success；闸门 `#1198`（`53196560521`）`judged_kind=main push`、基线 `53180798354`（`6af8e6e9`）、退出码 **0**、check `164734254671` success 落在 `09cdb0cd`；核心测试集合检查 `OK`。
- PR #405 闸门 `#1196`（`53189062443`）：`judged_kind=pull request`，被判 `6c93d570`（run `53181758358`），基线 `53180798354`，退出 0，check `164710360275` success 落在 `6c93d570`。
- PR #406 闸门 `#1197`（`53191273516`）：`judged_kind=pull request`，被判 `97f58d02`（run `53183071289`），基线 `53180798354`，退出 0，check `164717505119` success 落在 `97f58d02`。
- `#1214`（`53183071289`，PR #406 CI，`97f58d02`）与 `#1213`（`53181758358`，PR #405 CI，`6c93d570`）均 9/9 success。
- `#1216`（`53240476894`，`96dbb8e6`）：**9/9 success**，无跳过/取消（见 `raw/run-53240476894.json`）；闸门 `#1208`（`53247083659`）`judged_kind=main push`、基线 `53189216260`（`09cdb0cd`）、退出码 0、check `164897968774` success（见 §4）。

### 3.4 修复行为验证：main_push 不套 PR 新鲜度 / PR 仍拦旧头

**代码事实（只读核对，未改）**
- `.github/workflows/merge-gate.yml`：L178–L190 按 `RUN_EVENT=push && RUN_BRANCH=main` 选 `TOOL_JUDGED_KIND=main_push`（否则 `pull_request`）；L293–L294 传 `--judged-kind` 与 `--run-sha "${HEAD_SHA}"`（事件 payload 独立绑定）。
- `backend/app/utils/ci_failure_set.py`：L358 `--judged-kind`（默认 `pull_request`）、L365 `--run-sha`；L390–L417 `_resolveFreshness` 按 kind 分流（`main_push` → `resolveMainPushFreshness`，其它 → `resolveHeadFreshness`）。
- `backend/app/utils/ci_head.py`：L169 `resolveMainPushFreshness`（前提含 `ci_gh.mainPushRunMismatch`；main 前进时核对被裁决 commit 仍在 main 主线 `fetchMergeBaseSha`，否则失败关闭）；L72 `resolveHeadFreshness` 保留 PR 口径。
- `backend/app/utils/ci_gh.py`：L220–L244 `MAIN_BRANCH/MAIN_PUSH_EVENT` 与 `mainPushRunMismatch`（SSOT）；`ci_surface._baseTrustError`（L479–L500）复用同一函数。

**实测（单测，见 §6 退出码）**
- `test_ci_failure_set_judged_kind.py::test_main_push_kind_does_not_apply_the_pr_freshness_guard`：禁止调用 PR 新鲜度守卫 + `main 已前进` ⇒ 退出码 0 且报告留痕。
- `test_ci_failure_set_judged_kind.py::test_pull_request_kind_is_still_blocked_by_a_stale_run`：默认 PR 口径 + 过期 run ⇒ 退出码 **3**（仍拦截旧头）。
- `test_main_push_kind_still_blocks_on_net_new_failures`：main_push 仍按净新增拦（退出码 1）；`test_main_push_kind_still_blocks_when_the_run_is_not_a_main_push_run`：前提不成立 ⇒ 退出码 3（fail-closed）；`test_unknown_judged_kind_is_rejected`。
- `test_ci_head.py` 新增 `resolveMainPushFreshness` 正/反向用例（main 前进恒新鲜、前提不成立/无法核对/非本仓/fork/事件不符均失败关闭）。
- `test_ci_merge_gate_workflow.py::test_merge_gate_passes_the_judged_kind_to_the_tool`：钉住 workflow 接线。

**历史回归对照**：修复前 `#1192`（`53100995597`，判 `c04a78ac` main push）日志 `tool_exit_code=3`（`STALE_RUN`）；修复后 `#1195`/`#1198`/`#1208` 同为 main push，未再出现 exit 3。

**PR 侧旧头拦截（线上实测，非仅单测）**：2027-01-02 其他线 PR 的闸门在同批窗口出现 exit 3：
- `#1199`（`53242470455`）：`judged_kind=pull request`、`PR_RUN_ID=53241530324`、`HEAD_SHA=0cca80bf`、`RUN_BRANCH=fix/nav-f02-v07-mobile-overflow` ⇒ `tool_exit_code=3`（`STALE_RUN`）；
- `#1206`（`53246998620`）：`judged_kind=pull request`、`PR_RUN_ID=53246974817`、`HEAD_SHA=ac35e549`、`RUN_BRANCH=nav/nav-f03` ⇒ `tool_exit_code=3`。
证据：`raw/merge-gate-env-53242470455.txt`、`raw/merge-gate-env-53246998620.txt`、`raw/run-53242470455.json`、`raw/run-53246998620.json`。⇒ **PR 口径仍拦截旧头**（默认 `--judged-kind pull_request` 未放松）；这两条是其他线 PR 的闸门，不属于候选 `96dbb8e6` 的必需检查。

### 3.5 日志归属（按被判提交，不只看 Actions 列表）

| 闸门 run | Actions/run 对象 head | 日志 HEAD_SHA（被判） | 日志 PR_RUN_ID | 结论归属 |
|---|---|---|---|---|
| `53176482049` #1194 | `4cc8a4f3` | `bce8c1c0` | `53168587531` | `bce8c1c0`（PR #404） |
| `53188694994` #1195 | `6af8e6e9` | `6af8e6e9` | `53180798354` | `6af8e6e9`（main #1212） |
| `53189062443` #1196 | `6af8e6e9` | `6c93d570` | `53181758358` | `6c93d570`（PR #405） |
| `53191273516` #1197 | `09cdb0cd` | `97f58d02` | `53183071289` | `97f58d02`（PR #406） |
| `53196560521` #1198 | `09cdb0cd` | `09cdb0cd` | `53189216260` | `09cdb0cd`（main #1215） |
| `53247083659` #1208 | `96dbb8e6` | `96dbb8e6` | `53240476894` | `96dbb8e6`（main #1216） |
| `53242470455` #1199 / `53246998620` #1206 | `96dbb8e6` | `0cca80bf` / `ac35e549` | `53241530324` / `53246974817` | 各 PR 头（F02 / F03；PR 侧 exit 3） |

⇒ 判据：`PR_RUN_ID` 指向的 CI run 的 `head_sha` 才是被判提交；独立 check 也落在该 SHA。`workflow_run` run 对象 `head_sha` 对 PR 事件不表示被判头（GitHub 记为当时默认分支尖端）。

## 4. 最新 main CI 与 merge-gate（`#1216`，最终实测）

| 项 | 实测（2027-01-02T04:25Z 核对完成） |
|---|---|
| CI run | `53240476894`（#1216，push / main / `96dbb8e6`，attempt **1**，created `2027-01-02T03:12:50Z`，completed `2027-01-02T04:17:07Z`） |
| CI 结论 | **completed / success**；9 项 job **全部 success**，无 skipped、无 cancelled：`Frontend / typecheck + coverage`（03:31:15Z）、`Backend / unit shard 0/1/2/3`（03:40:34 / 03:31:31 / 03:37:28 / 03:28:51Z）、`Backend / integration shard 0/1/2/3`（04:07:06 / 04:17:06 / 04:06:17 / 03:57:40Z） |
| 触发闸门 | **`53247083659` #1208**（`workflow_run`，run 对象 head `96dbb8e6` / main，attempt 1，created `04:17:09Z`，completed `04:24:34Z`，conclusion **success**） |
| 闸门判定（日志） | `PR_RUN_ID=53240476894`；`HEAD_SHA=96dbb8e6…`；`RUN_EVENT=push`；`RUN_BRANCH=main` ⇒ **`judged_kind=main push`**；`--judged-kind main_push --run-sha 96dbb8e6…` |
| 基线 / 差集 | 基线 `53189216260`（`09cdb0cd`，失败 0 条）→ 被裁决 `53240476894`（`96dbb8e6`，失败 0 条）；**净新增 0 / 净丢失 0**；`tool_exit_code=0`；`core_check_exit_code=0`（核心测试集合 `结果：OK`） |
| 独立必需检查 | `merge-gate / failure-set-diff`（check `164897968774`）`completed/success`，`head_sha=96dbb8e6…`，`started_at=completed_at=2027-01-02T04:24:31Z`（`raw/check-164897968774.json/.txt`） |
| 同 SHA check-runs 说明 | `96dbb8e6` 的 `check_runs` 共 22 条 = 9 条 CI job success + 1 条 **必需** `merge-gate / failure-set-diff` success + 12 条**非必需** `failure-set-diff` job 级检查（11 failure + 1 success，来自同一时间窗内其他线 PR 的 `workflow_run` 闸门；其 run 对象 head 恰为触发时 main 尖端 `96dbb8e6`，实判各 PR 头——如 #1199 判 `0cca80bf`、#1206 判 `ac35e549`，均 exit 3 STALE_RUN）。**必需上下文只有一条且 success**（分支保护上下文名 `merge-gate / failure-set-diff`）；那 12 条 job 级检查不是候选 CI 的 job，也不匹配必需上下文名 |
| 结论 | **PASS（F01 验收满足）**：候选 `96dbb8e6` 基础九项与独立必需检查同 SHA 成功，无未解释缺项/跳过/取消。**F07 后按新候选重验**；S2 最终登记由 D/B 按候选冻结时点复核 |

> 复核命令：`gh run view 53240476894 --repo sunql/QA --json …`、`gh run view 53247083659 --repo sunql/QA --json …`、`gh api "repos/sunql/QA/commits/96dbb8e6/check-runs?per_page=100" --paginate`、`gh api repos/sunql/QA/check-runs/164897968774`；原始文件见 `raw/run-53240476894.json`、`raw/run-53247083659.json`、`raw/check-runs-96dbb8e6.json`、`raw/check-164897968774.{json,txt}`、`raw/merge-gate-env-53247083659.txt`。

## 5. 工具缺陷与观察项

- **工具缺陷**：**未发现**需要代码修复的工具缺陷。main push 不套 PR 新鲜度、PR 仍拦旧头、前提失败关闭、CI 面差异仍退出 6，均实测/单测成立；`pytest -k ci_` 结果见 §6。
- **失败分离（§3 第 3 点）**：`#404` / `#1212` / `#1215` / `#1213` / `#1214` 的 CI 九项均 `success`、失败集合均为 0 条，仅门禁侧退出 6（CI 面差异）或 0（可合并），**不存在需要分离的新增/历史测试失败**；首轮闸门日志与 check 报告已原样留档（`raw/check-164670462026.txt`、`raw/check-164709108960.txt`、`raw/merge-gate-env-*.txt`）。PR 旧头拦截由单测 `test_pull_request_kind_is_still_blocked_by_a_stale_run`（退出 3）与 `test_main_returns_three_when_pr_run_is_stale` 等钉住，未改规则降级。
- **取消 run 的处置（规则核对）**：`merge-gate.yml` 取基线时显式排除 `conclusion == cancelled` 的 run（`jq select(.conclusion != "cancelled")`）；`ci_failure_set` 对不可用/取消 job 判 `UNUSABLE_JOBS`（退出 2）。**被取消的旧提交 run 不算当前通过**：本证据分支两次早期 CI（run `53241158251` / `b74c5e08` 与 `53242677453` / `159b5682`）因后续证据提交触发 `concurrency` 被取消，均未计为通过；候选 `96dbb8e6` 的 #1216 未被取消，已完成 9/9 success 并已核对独立必需检查（#1208 success）。
- **观察 O1（LOW，未改）**：main push 退出 6 的 check 标题/提示沿用 PR 归因文案（「归因不到本 PR ⇒ main 侧推进造成的假拦 ⇒ 等含该改动的 main push run 完成后重跑本 PR」），对「main 直推本身就是 CI 面改动来源」（如 #1212 = 合并 #404）语义不贴合；`summary.md` §2.1 L-3 已记录为「标题属呈现层，不改动 `ci_report` 退出码映射」的已接受项。不影响退出码/判据（仍 fail-closed 退出 6，需人工裁决）。
- **观察 O2（GitHub 行为，非本仓缺陷）**：PR 的 `workflow_run` 闸门 run 对象 `head_sha` 显示为触发时 main 尖端，而日志/check 归属被判 PR 头。已在 §3.5 给出按 `PR_RUN_ID`→被判提交的归属口径；后续核对不得据 Actions 列表归属。**实证**：`96dbb8e6` 的 check-runs 混入了 12 条其他线 PR 闸门的 job 级 `failure-set-diff`（非必需上下文），必需上下文 `merge-gate / failure-set-diff` 唯一且 success。

## 6. 验证命令与退出码

| 命令 | 退出码 | 关键输出 |
|---|---|---|
| `git fetch origin main && git status --short && git rev-parse origin/main` | 0 | `origin/main = 96dbb8e6…`；worktree 干净（仅本包证据新增） |
| `gh run view 53180798354 --repo sunql/QA --json headSha,status,conclusion,jobs` | 0 | `headSha=6af8e6e9…`、`status=completed`、`conclusion=success`、9 jobs success + merge-gate failure（见 `raw/run-53180798354.json`） |
| `gh api "repos/sunql/QA/commits/$SHA/check-runs" --paginate`（`6af8e6e9` / `bce8c1c0` / `09cdb0cd` / `96dbb8e6`） | 0 | 见 `raw/check-runs-*.json`：`bce8c1c0` 9 success + 必需 check failure；`6af8e6e9` 9 success + 必需 check failure（另 PR #405 非必需 job check）；`09cdb0cd` 9 success + 必需 check success；`96dbb8e6` 9 success + 必需 check success + 12 条非必需 PR 闸门 job 级 failure-set-diff（11 failure / 1 success，已解释） |
| `(cd backend && .venv/bin/python -m pytest app/tests/unit -k ci_ -q)` | **0** | 791 selected：**790 passed, 1 skipped**, 11510 deselected, 652.77s（`raw/pytest-ci.txt`；跳过项 `test_ci_test_fixture_schema_contract.py:136` 为 empty parameter set；8 个 `judged_kind` 用例全过） |
| `git diff --check` | 0 | 无输出（无空白错误 / 冲突标记） |
| `gh api repos/sunql/QA/branches/main/protection` | 0 | 必需检查唯一 = `merge-gate / failure-set-diff`；`strict=false`；`enforce_admins=false`（`raw/branch-protection-main.json`） |
| `gh run view 53247083659 --repo sunql/QA --json …` / `gh run view 53247083659 --repo sunql/QA --log` | 0 | #1208 success；`judged_kind=main push`、`tool_exit_code=0`、`core_check_exit_code=0`（`raw/merge-gate-env-53247083659.txt`） |
| `gh run list --repo sunql/QA --workflow merge-gate --limit 30 --json …` | 0 | 列出 #1193–#1210 及历史 run，用于对照 |

## 7. 复测与后续

- [x] `#1216` CI `53240476894` 完成 ⇒ 9/9 success；触发闸门 `#1208`（`53247083659`），attempt 1，`judged_kind=main push`，基线 `53189216260`（`09cdb0cd`），退出码 0，必需 check `164897968774` success 落在 `96dbb8e6`。
- [x] `pytest app/tests/unit -k ci_ -q` 完成 ⇒ 退出码 **0**；790 passed / 1 skipped（empty parameter set，已解释）/ 11510 deselected；652.77s（`raw/pytest-ci.txt`）。
- [x] 候选 `96dbb8e6` 基础九项 + 独立必需检查同 SHA 成功、无未解释缺项/跳过/取消 ⇒ **F01/S2 的候选基础项 PASS**（同 SHA `merge-gate / failure-set-diff` = `164897968774`）。
- [ ] **F07 后按新候选重验**：若候选前进到新 SHA，重复 §3.2/§4 的核对（CI 九项 + `workflow_run` 闸门 judged-kind/基线/退出码/必需 check）；运行中候选必须记 `WAIT_CI`，禁止放行。
- [ ] **#404 仲裁**：未见 exit 6 的仲裁原文（§3.1）；如需归档签字，由主控/D09 补记，本包不代签。此项不改变对 `96dbb8e6` 的 F01 结论（其必需检查已由 #1208 正常通过），但 `bce8c1c0` / `6af8e6e9` 上的 failure check 留在历史中，**不得改写为自动绿**。

## 8. 证据索引与责任

| 证据 | 路径 |
|---|---|
| 门禁对照表 | `docs/nav/evidence/NAV-F01/gate-runs.csv` |
| run 原始 JSON（含 #1208、#1199/#1206 等） | `docs/nav/evidence/NAV-F01/raw/run-*.json` |
| check-runs 原始 JSON（8 个 SHA，含最终 `96dbb8e6`） | `docs/nav/evidence/NAV-F01/raw/check-runs-*.json` |
| 闸门 check 详情（JSON + 脱敏文本，含 `164897968774`） | `docs/nav/evidence/NAV-F01/raw/check-*.json`、`check-*.txt` |
| 闸门日志关键行（judged_kind/exit/title） | `docs/nav/evidence/NAV-F01/raw/merge-gate-env-*.txt` |
| pytest 结果摘要 | `docs/nav/evidence/NAV-F01/raw/pytest-ci.txt` |
| 分支保护（必需检查配置） | `docs/nav/evidence/NAV-F01/raw/branch-protection-main.json` |

- 责任：B 线执行（本包）；复核 D 线；裁决 D09/F08。
- 约束遵守：仅补证，未改产品/CI/规则；未合并 PR、未推 main、未写生产/5433；证据不含凭据。
- 分支/PR：`nav/nav-f01-f06`；Draft PR #407（禁止合并）；证据提交见 git log。
