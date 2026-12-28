# NAV-R02 · 证据与结论（Merge Gate 退出码与候选检查）

> 状态：**READY**（取证完成、候选矩阵已交 R08；无工具缺陷 ⇒ **不改 workflow / 不改工具**；#349 存在真实新增失败 ⇒ 交责任包）
> 日期：2026-12-28（取证窗口 2026-12-27T17:15Z ～ 2026-12-28T02:00Z）｜分支：`nav/nav-r02`｜worktree：`.worktrees/nav-r02`
> 仓库：`sunql/QA`（本 worktree 的 origin）｜开发基线：main `7a2be183eb737211175a92cbf8fec8db02ab62b0`
> 未 push、未开 PR、未合并、未改生产、未 checkout main、未 rebase/merge；只读 `gh` 取证 + 本地只读复算。

---

## 0. 结论摘要（先给判据）

1. **本轮没有发现工具缺陷 ⇒ 不改 `merge-gate.yml` / `ci_failure_set.py` / `check_core_test_set.py` / `ci_surface.py`。**
   观测到的每一个非 0 退出码都能落到**一条已写明的规则**上，且我用工具自身代码独立复算的 CI 相关面集合与闸门报告**逐字一致**（§4.3、§4.4）。改动 `ci_*` 属 CI 表面 ⇒ 改动本身会触发 exit 6 ⇒ 必须先出书面裁决材料；本次**没有确证缺陷**，故不动。
2. **本窗口 16 个 exit 3 全部来自「实际调用 `ci_failure_set` 返回 3」**（15 × `STALE_RUN` + 1 × 「一侧 run 一个 job 都没有」）。
   **`NO_BASELINE_KIND` 分支直接置 `code=3`（报告文本「找不到可用的 main push 基线」）在本窗口内一次都没有触发过。**
3. **闸门对 #349 判了真实的红**：exit 1 `NEW_FAILURES`，净新增 1 条，可复现（attempt 1 / attempt 2 两次同样报错）。这不是工具误判，是**真实测试失败** ⇒ 按规则交责任包（R03 / NAV-07），闸门侧不得放宽。
4. **exit 6（`CI_SURFACE_CHANGED`）是「按设计 fail-closed + 人工仲裁」，不是缺陷**：#348 / #350-old 命中 `backend/app/config.py`，是 **PR 自己改了 CI 表面文件**；#351 命中 `frontend/e2e/nav-centers.playwright.config.ts`，同样是 PR 自己改的。处置口径 = 书面裁决后由有权限账号显式合并（#348 已按此办理，`916936fc`）。
5. **两条历史结论需要更正（供 R08 / 总控对表）**：
   - 「#348 的闸门先 exit 2 `UNUSABLE_JOBS`」—— **证据不支持**。#348 在 exit 6 之前的那轮闸门是 **被并发取消（cancelled）** 的，**从未产出任何退出码、也没落 check-run**；被取消的 CI job 是 **`Frontend / typecheck + coverage`**，不是 `Backend / unit shard 3`。**exit 2 `UNUSABLE_JOBS` 实际属于 #349**（闸门 run `52194150599`）。
   - 「main 上历史 exit 3 两例」——两例属实（`0c51b4f7` = `STALE_RUN`、`2089a597` = 合并触发的 CI run 被后续 push 取消 ⇒ 一侧 0 job），但**本窗口还有 9 个同型 exit 3**（main 的 `7931358b`…`1d461769`，全部 `STALE_RUN`）+ `916936fc` 一例 ⇒ **main 侧共 12 个 exit 3**，全部是「信息不可用/对象过期」，没有一个是真实回归。
6. **「闸门抢跑」是系统性现象（不是缺陷，但必须按轮次读结论）**：`gh run rerun` 之后，**attempt 1 的完成已触发过一轮闸门**，那一轮会在 attempt 2 仍在飞时判定 ⇒ 判 `UNUSABLE_JOBS`（exit 2）⇒ PR 上先出现一个与候选质量无关的红（#349 / #351 / #348 三处同型，§4.6）。**结论只认「最后一次 attempt 完成之后的那一轮闸门」。**

---

## 1. 方法与口径（取证怎么做、怎么算「被判 HEAD」）

| 项 | 口径 |
|---|---|
| 被判 HEAD | 闸门日志 `HEAD_SHA:` 环境变量 = `github.event.workflow_run.head_sha` = **PR 头提交**（PR 侧 event=pull_request 时），main 直推时 = main 的 push 提交 |
| 闸门 run 自身的 `headSha` | **不等于被判 HEAD**。`workflow_run` 语义下闸门工作流跑在默认分支上 ⇒ Actions 列表里 merge-gate run 的 `headSha` = **触发那一刻 main 的 tip**（例：`52204055177` 的 `headSha=7a2be183`，但它判的是 #349 的 `f6871f76`）。**唯一权威关联 = check-run 的 `head_sha` + 闸门日志的 `HEAD_SHA`/`PR_RUN_ID`。** |
| check 归属 | 闸门用 `gh api POST /check-runs`（`--arg sha "${HEAD_SHA}"`）落库 ⇒ check 挂在**被判 HEAD**上，名字 `merge-gate / failure-set-diff`。查询必须带 **`filter=all`**：`gh api ".../check-runs?per_page=100"` 默认只返回同名 check 的**最新一个**，会把历史轮次整段丢掉（实测 #349 的 SHA 上有 2 个同名 check，默认视图只看得见后落的那个）。 |
| 同一 SHA 的多轮闸门 | 由 **concurrency 组** `merge-gate-${head_sha}` + `cancel-in-progress: true` 决定：新事件派发会**取消**上一轮 ⇒ 「取消 / 过期 / 排队」必须分列，不能一律记成「失败」。 |
| 分支保护 | `main` 的 required status check **只有** `merge-gate / failure-set-diff` 一个（`gh api repos/sunql/QA/branches/main/protection`）。仓库判据另有「9 个 CI job 全绿 + 闸门绿」两条，R08 的 S2 按后者判。 |
| 已知抖动白名单 | `.github/ci-known-flaky-tests.json` = **`{"entries": []}`（空）** ⇒ 本轮**没有任何用例**享受豁免 ⇒ 报告里的每一条失败都是实打实的净新增。 |
| 取证命令 | `gh pr view <n> -R sunql/QA --json ...`；`gh run view <id> -R sunql/QA --log`；`gh api repos/sunql/QA/commits/<sha>/check-runs?per_page=100&filter=all`；`gh api repos/sunql/QA/check-runs/<id>`（取 `output.title` / `output.summary`）；`gh api repos/sunql/QA/actions/runs/<id>/attempts/<n>/jobs`。 |

---

## 2. 逐 PR 取证表（候选矩阵的取证底稿）

### 2.1 #348 · NAV-02 · `nav/nav-02`

| 项 | 值 |
|---|---|
| 候选 SHA（headRefOid） | `8325ae5b93e0bf69444795c2d2eaebfbabea73fe` |
| 状态 | **MERGED**（`916936fc6a70c2cca36647368b91fad5d2899aa1`，2026-12-27T23:57:03Z） |
| CI run | `52178078915`（event=pull_request，head_sha=`8325ae5b`） |
| attempt 1 | 8/9 job 成功；**`Frontend / typecheck + coverage` = cancelled**（22:03:55→22:24:03）；run 于 23:13:35 完成 |
| attempt 2 | 对被取消的 Frontend job 做 `gh run rerun --job`（run attempt 2）：Frontend 23:19:26→23:34:59 success；其余 8 个 job 沿用 attempt 1 的时间戳；run 于 23:34:59 完成（success） |
| 闸门轮次 1 | run `52186496288`（created 23:13:35，由 attempt 1 完成触发）→ **cancelled**（23:35:15 被并发组取消）。日志停在「等待 job 结论收敛」第 16 轮（`null_conclusion_jobs=1`），**工具未运行、无退出码、无 check-run** |
| 闸门轮次 2 | run `52188931572`（created 23:35:01，由 attempt 2 完成触发）→ `tool_exit_code=6`、`core_check_exit_code=0` ⇒ check `161391341379` **failure**（https://github.com/sunql/QA/runs/161391341379） |
| 闸门结论 | `CI_SURFACE_CHANGED`：`['backend/app/config.py']`，**归因到 PR**（PR 侧 diff 确实含 `backend/app/config.py`，新增 `enableNavCenters` 字段） |
| 基线 run | `52152809833`（main `b63c7a93`），失败 0 条；PR run 失败 0 条 ⇒ **净新增 0**，红只来自 CI 表面 |
| 放行意见 | **已合并**（书面裁决：diff 仅新增 `enableNavCenters` 一个 Settings 字段，未改 conftest / workflow / 分片清单 / 用例）。历史结论，不影响新候选 |

> ⚠️ 更正：任务书背景里的「#348 闸门先 exit 2 `UNUSABLE_JOBS`（`Backend / unit shard 3` 被取消）」**与证据不符**。#348 的 SHA 上只有 **1 个** `merge-gate / failure-set-diff` check（`161391341379`，exit 6），没有任何 exit 2 的 check；被取消的 CI job 是 **Frontend**（不是 unit shard 3）；`exit 2 UNUSABLE_JOBS` 的 check 属于 **#349**（`161420192205`，见 §2.4）。

### 2.2 #345 · NAV-05 · `nav/nav-05`

| 项 | 值 |
|---|---|
| 候选 SHA | `7bddd89049fea3d24c6457f8a0992b5fa303ca7b` |
| 状态 | **MERGED**（`7a2be183eb737211175a92cbf8fec8db02ab62b0`，2026-12-28T01:05:46Z） |
| CI run | `52180248997` attempt 1，**9/9 全 success**（22:19:50→01:03:21） |
| 闸门轮次（有效） | run `52199376603`（created 01:03:23）→ `tool_exit_code=0`、`core_check_exit_code=0` ⇒ check `161417928813` **success**（https://github.com/sunql/QA/runs/161417928813），标题「净新增 0 ⇒ 可合并」 |
| 基线 run | `52178296369`（main `ac31c5ad`），失败 0 条；PR run 失败 0 条 |
| 历史轮次（已被覆盖） | run `52180290601`（22:20:10，判的是**旧 head `7c91b55c`**）→ `tool_exit_code=3` = `STALE_RUN`（check `161371016284`）。**旧 SHA 的结论不覆盖新 SHA** |
| 放行意见 | **✅ 可合并（已合并）**。这是本轮唯一一条「同一 SHA 上：9/9 全绿 + 闸门 exit 0 + core 0」的完整样本 |

### 2.3 #350 · NAV-04 · `nav/nav-04`

| 项 | 值 |
|---|---|
| 当前候选 SHA | `ba6a889a6362a39809c1cb5128e71df0ea4e30db`（分支已合入最新 main `7a2be183` 并解冲突） |
| 旧候选 SHA（历史） | `17cdd68739dc1297f5f3ac2698746e4b3ab53a18` |
| 状态 | OPEN，`mergeable=MERGEABLE`，`mergeStateStatus=BLOCKED`（必需 check 尚未产出） |
| 旧 CI run | `52180214131` attempt 1，**9/9 全 success**（22:19:32→01:09:09） |
| 旧闸门 | run `52200087934`（created 01:09:10）→ `tool_exit_code=6`、`core_check_exit_code=0` ⇒ check `161419936654` **failure**（https://github.com/sunql/QA/runs/161419936654），`CI_SURFACE_CHANGED: ['backend/app/config.py']`，**归因到 PR** |
| **新** CI run | `52200864961` attempt 1（head `ba6a889a`，created 01:15:19）—— **取证窗口内一直在跑**：01:59 时 Frontend success、8 个后端分片仍 in_progress ⇒ **尚无闸门结论** |
| 新候选的 CI 相关面（本地**只读复算**，用 `app.utils.ci_surface.resolveCiSurface`） | base=`52178296369`（`ac31c5ad`）、pr=`52200864961`（`ba6a889a`）、M_T=`7a2be183` ⇒ **判定集命中 `backend/app/config.py`，但「归因不到本 PR」**（PR 侧 diff 不含它；它来自 **A 腿**：main 在 `ac31c5ad→7a2be183` 之间被 #348 改过 `config.py`） |
| 放行意见 | **待重跑（不需改代码）**。预测闸门结论 = exit 6 且措辞为「两次 run 跑的 CI 相关面不同、但归因不到本 PR」。**最小恢复动作见 §5.2** |

### 2.4 #349 · NAV-07 · `nav/nav-07`

| 项 | 值 |
|---|---|
| 候选 SHA | `f6871f76f06d10948c25ef4e4165bec971cb7c95` |
| 状态 | OPEN，`mergeable=CONFLICTING`、`mergeStateStatus=DIRTY`（**与最新 main 有冲突，需先 rebase**） |
| CI run | `52178389299` attempt 2（head `f6871f76`） |
| attempt 1 | `Backend / integration shard 3` 因 `socket.gaierror: [Errno -5] No address associated with hostname` 失败（`app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution`）⇒ `gh run rerun --failed` |
| attempt 2（有效） | 8/9 success；**`Backend / integration shard 3` = failure**（job `161400906902`，00:39:40→01:41:50），**同一条用例、同一个 gaierror** ⇒ **可复现 2/2，不是偶发** |
| 闸门轮次 1 | run `52194150599`（created 00:20:24，由 attempt 1 完成触发）→ 等待 job 结论收敛 **30 分钟全为 `null_conclusion_jobs=1`**（shard 3 仍在跑）→ `tool_exit_code=2`（`UNUSABLE_JOBS`，日志拉取失败）、`core_check_exit_code=0` ⇒ check `161420192205` **failure**（https://github.com/sunql/QA/runs/161420192205） |
| 闸门轮次 2（有效） | run `52204055177`（created 01:41:52，由 attempt 2 完成触发）→ `tool_exit_code=1`、`core_check_exit_code=0` ⇒ check `161432900031` **failure**（https://github.com/sunql/QA/runs/161432900031），`NEW_FAILURES`，**净新增 1 条** = `app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution` |
| 基线 run | `52178296369`（main `ac31c5ad`），失败 0 条 |
| 放行意见 | **🚫 不可合并 —— 真实新增失败 1 条（exit 1），交责任包（R03 / NAV-07）**。另：该 PR 的 diff 还命中 5 个 CI 表面文件（§4.4）⇒ 红修掉后**仍会**撞 exit 6，需另行书面裁决 |

### 2.5 #351 · NAV-08 · `nav/nav-08`

| 项 | 值 |
|---|---|
| 候选 SHA | `c978c25e1bec17427117d325e0c9667599f8c2aa` |
| 状态 | OPEN，`mergeable=MERGEABLE`，`mergeStateStatus=BLOCKED`（闸门 check 未产出） |
| CI run | `52186226602` attempt 2（head `c978c25e`）—— 02:03 时 8/9 success、**`Backend / integration shard 3` 仍在跑**（attempt 2 的 job `161426705308`，started 01:27:09）⇒ **最终闸门结论未出** |
| attempt 1 | 8/9 success；**`Backend / integration shard 3` = failure**（job `161375084575`，23:30:22→00:23:32）⇒ `gh run rerun --failed` |
| 闸门轮次 1（**抢跑**） | run `52202283649`（created **01:26:50**，由 **attempt 1** 的完成触发；此刻 attempt 2 已在跑）→ 等待 job 结论收敛 30 分钟全为 `null_conclusion_jobs=1` ⇒ `tool_exit_code=2`（`UNUSABLE_JOBS`，日志拉取 404）、`core_check_exit_code=0` ⇒ check `161438542655` **failure**（https://github.com/sunql/QA/runs/161438542655） |
| 闸门轮次 2 | **未出**（须等 attempt 2 完成后再由 `workflow_run` 触发） |
| 闸门 check（该 SHA） | `161438542655`（exit 2）。⚠️ 这是**复跑在飞时被抢跑触发**的红，**不是候选质量的结论** ⇒ 以最后一轮为准 |
| CI 相关面（只读复算） | base=`52178296369`、pr=`52186226602`、M_T=`ac31c5ad` ⇒ 命中 **`frontend/e2e/nav-centers.playwright.config.ts`**，**归因到 PR**（PR 自己新增的 Playwright 配置，命中 `^frontend/(?:.*/)?[\w.-]+\.config\.[\w.]+$`） |
| 放行意见 | **待 CI + 待裁决**。预测最终退出码 = **6**；且这一条**换基线也消不掉**（命中项在 PR 自己的改动里）⇒ 处置只能走**书面裁决 + 有权限账号显式合并**，或把该配置文件移出 CI 表面清单（**属改判据，须另出书面裁决材料**）。另：按总控，#351 本轮只是「验收准备」，是否合入 main 本身不在 R02 口径内 |

### 2.6 main（基线侧）

| main 提交 | push CI run | run 结局 | 闸门 run | 闸门结论 |
|---|---|---|---|---|
| `7a2be183`（#345 合入） | `52199672196`（created 01:06:27） | **取证窗口内一直 in_progress** | `52202283649`（in_progress）、`52204055177`（实为 #349 的重跑，判 `f6871f76`） | **未出**。⚠️ 注意 `52204055177` 在 Actions 列表里挂在 main 的 `headSha=7a2be183` 名下，**但它判的是 #349** |
| `916936fc`（#348 合入） | `52191364076`（created 23:57:05） | **cancelled**（被 #345 的 push 取消，01:06:05） | `52199715607` | `tool_exit_code=3` = **`STALE_RUN`**（判差时 main 已前进到 `7a2be183`）+ `core_check_exit_code=1`（9 个核心 job 里 6 个被取消）⇒ check `161418780995` failure |
| `ac31c5ad`（#346 合入） | `52178296369` | success（**本轮的基线 run**） | `52187879294` | `tool_exit_code=0`、`core_check_exit_code=0` ⇒ check `161381933263` **success** |
| `2089a597`（#347 合入） | `52178261687` | **cancelled** | `52178302053` | `tool_exit_code=3` = 「**有一侧的 run 一个 job 都没有**」⇒ check `161350533495` failure |
| `0c51b4f7`（#344 合入） | `52171969344` | **cancelled** | `52178301415` | `tool_exit_code=3` = **`STALE_RUN`**（main 已前进到 `ac31c5ad`）⇒ check `161350253148` failure |
| `b63c7a93`（基线重算） | `52152809833` | success（**#348 的基线 run**） | `52161610795` | `tool_exit_code=5` = `NEEDS_REVIEW`（**净丢失 1 条失败**：基线 `fe2fe77e` 失败 1 条、该 run 失败 0 条）/ `core=0` ⇒ check `161313794019` failure |

> **注意**：main 的 push 序列里 `cancelled` 极多（`ci.yml` 的 `cancel-in-progress` + 密集 push）⇒ 闸门在 main 直推侧大量拿到「不可比」的输入而判红。这是**设计上的 fail-closed**，不是缺陷；它对 PR 侧的实际影响是：**基线 run 的可选集合被压窄**（只有「completed 且 conclusion≠cancelled」的 main push run 能当基线），这正是 §5.2 恢复动作的由来。

---

## 3. 历史 exit 3 归因表（区分「分支直设 code=3」与「工具真的返回 3」）

`merge-gate.yml` 里 exit 3 有**两个来源**：

- **(a) `NO_BASELINE_KIND` 分支直设 `code=3`**（workflow 侧，**没有调用工具**），报告文本固定为「找不到可用的 main push 基线（判据 run 的 created_at=…）⇒ fail-closed」。
- **(b) `ci_failure_set` 真的返回 3**：`_exitCodeFor` 里 `verdict.reasonCode == _REASON_STALE_RUN` ⇒ 3（`ci_failure_set.py:446-449`）；另外 `_loadComparison` 拉取失败/某侧 0 job、`_invalidArgumentReason`、白名单读不到等也返回 3。

判定方法：看该 check 的 `output.summary` 首行是「结论：不可合并（…）」还是「错误：…」——**(a) 会给出「错误/找不到可用的 main push 基线」字样，(b) 会给出带基线 run / PR run 行的完整报告**。

| # | check（可核查 URL） | 被判 HEAD | 闸门 run | 退出码 | 归因 | 来源 | 是否真实失败 |
|---|---|---|---|---|---|---|---|
| 1 | [161242347933](https://github.com/sunql/QA/runs/161242347933) | `7931358b` | `52143492384` | 3 | `STALE_RUN` | **(b)** 工具返回 | 否（main 已前进） |
| 2 | [161246098468](https://github.com/sunql/QA/runs/161246098468) | `6c9192a8` | `52145091630` | 3 | `STALE_RUN` | **(b)** | 否 |
| 3 | [161253696935](https://github.com/sunql/QA/runs/161253696935) | `24f0e513` | `52148405790` | 3 | `STALE_RUN` | **(b)** | 否 |
| 4 | [161259452740](https://github.com/sunql/QA/runs/161259452740) | `f605496a` | `52150185171` | 3 | `STALE_RUN` | **(b)** | 否 |
| 5 | [161261247013](https://github.com/sunql/QA/runs/161261247013) | `d17921ab` | `52150755519` | 3 | `STALE_RUN` | **(b)** | 否 |
| 6 | [161264941910](https://github.com/sunql/QA/runs/161264941910) | `ddf960845` | `52151921059` | 3 | `STALE_RUN` | **(b)** | 否 |
| 7 | [161264949203](https://github.com/sunql/QA/runs/161264949203) | `e3eb5a57` | `52151947617` | 3 | `STALE_RUN` | **(b)** | 否 |
| 8 | [161267717918](https://github.com/sunql/QA/runs/161267717918) | `fd303918` | `52152753548` | 3 | `STALE_RUN` | **(b)** | 否 |
| 9 | [161267883677](https://github.com/sunql/QA/runs/161267883677) | `1d461769` | `52152836710` | 3 | `STALE_RUN` | **(b)** | 否 |
| 10 | [161313794019](https://github.com/sunql/QA/runs/161313794019) | `b63c7a93` | `52161610795` | **5** | `NEEDS_REVIEW`（净丢失 1 条；`core=0`） | **(b)** | 需人工确认 |
| 11 | [161350253148](https://github.com/sunql/QA/runs/161350253148) | `0c51b4f7` | `52178301415` | 3 | `STALE_RUN` | **(b)** | 否 |
| 12 | [161350533495](https://github.com/sunql/QA/runs/161350533495) | `2089a597` | `52178302053` | 3 | 「有一侧的 run 一个 job 都没有」 | **(b)** | 否（run 被取消） |
| 13 | [161418780995](https://github.com/sunql/QA/runs/161418780995) | `916936fc`（main） | `52199715607` | 3 | `STALE_RUN` | **(b)** | 否（#345 已合入，main 前进） |
| 14 | [161371016284](https://github.com/sunql/QA/runs/161371016284) | `7c91b55c`（#345 旧 head） | `52180290601` | 3 | `STALE_RUN` | **(b)** | 否（旧 SHA） |
| 15 | [161357668151](https://github.com/sunql/QA/runs/161357668151) | `cff934b4`（#350 旧 head） | `52180251887` | 3 | `STALE_RUN` | **(b)** | 否（旧 SHA） |
| 16 | [161350835299](https://github.com/sunql/QA/runs/161350835299) | `e0471224`（#349 旧 head） | `52178430229` | 3 | `STALE_RUN` | **(b)** | 否（旧 SHA） |
| 17 | [161349785976](https://github.com/sunql/QA/runs/161349785976) | `dea93bab`（#348 旧 head） | `52178116814` | 3 | `STALE_RUN` | **(b)** | 否（旧 SHA） |

**汇总：16 个 exit 3，全部来自 (b)（工具真的返回 3）；(a) `NO_BASELINE_KIND` 分支在本窗口一次都没有触发。**
⇒ 「exit 3 ⇒ 工具坏了」这个推论**不成立**：exit 3 的语义是「**信息不可用 / 对差对象已过期 ⇒ 不判可合并**」，属于**正确的 fail-closed**，不是失败判据。

> 同一窗口内还有**非 main 分支**上的闸门轮次（判据同为 (b)），一并记录以免下次对表时误认：
> `52138351329`→`269ffb09` exit 5；`52141630758`→`637ce2b1` exit 2；`52143116847`/`52151369039`→`b9b9fef5` exit 1 / exit 5；`52143404869`→`1ee5d16d` exit 5；`52145847700`→`887a3ef4` exit 5；`52149916452`→`ac639e01` exit 5；`52150537255`→`7c64aa3b` exit 5；`52150700957`→`23b91f38` **exit 3**；`52151655072`→`68aafe9b` exit 5；`52152501609`→`637ce2b1` exit 5；`52162877627`→`0cbb37e6`（nav/nav-01）exit 0。
> ⚠️ 这张表同时印证 §1 的口径：**merge-gate run 自身的 `headSha`（列表里显示的主线 tip）≠ 被判 HEAD** —— 例如 `52143404869` 在 Actions 列表里挂在 `7931358b` 名下，但它实际判的是 `1ee5d16d`（`feat/v152-r14`）。**只有闸门日志的 `HEAD_SHA` + check-run 的 `head_sha` 才权威。**

配套核对（任务书要求）：
- **当时可用的 main push**：见 §2.6。基线候选只取 `event=push` + `head_branch=main` + `status=completed` + `conclusion≠cancelled`；本窗口内**被取消的 main run 有 9 个**（`d17921ab`/`f605496a`/`ddf960845`/`e3eb5a57`/`fd303918`/`1d461769`/`0c51b4f7`/`2089a597`/`916936fc`），它们**不可**当基线（闸门已按此排除）。
- **完整分片结束标志**：工具要求 `UNIT_SHARD_DONE` / `INTEGRATION_SHARD_DONE shard=N status=<pytest 退出码>`；缺标志 ⇒ 该 job 判「不可用」⇒ 退出码 2。本窗口两例 exit 2（#349 轮次 1、#351 轮次 1）属于**更靠前的一层**：被复跑的 job 结论**为空**（仍在跑）⇒ 日志端点 404/不可读 ⇒ 工具在「日志拉取失败」这一层就判「不可用」⇒ exit 2。两种情况都属**正确的 fail-closed**，都不是「用例真红」。
- **日志 / 制品可读性**：#349 闸门轮次 1 的报告里明确写了「日志拉取失败：gh api repos/sunql/QA/actions/jobs/161400906902/logs …（已截断）」⇒ 制品当时**不可读** ⇒ 判 UNUSABLE 正确。
- **报告内容**：每个 check 的 `output.summary` 首行即「结论：不可合并（<REASON>）」或「结论：可合并（MERGEABLE）」，并列出基线 / PR 两侧逐 job 的「可用 / 不可用 + 失败条数」清单 ⇒ 结论**可复核**。
- **`core_check_exit_code`**：`0` **仅说明核心集合这一项通过**（核心 job 全 success + 核心套件未被缩小），**不等于可合并**。本窗口实测：#348 = `6/0`（工具红、核心绿）；#349 轮次 1 = `2/0`；#349 轮次 2 = `1/0`；#345 = `0/0`；main `916936fc` = `3/1`（工具红**且**核心红：9 个核心 job 里 6 个被取消）。⇒ **必须两个码一起看**。

---

## 4. 是否需要工具修复

### 4.1 判定：不需要 ⇒ **不改 workflow、不改工具**

| 判据 | 结论 |
|---|---|
| 最新候选是否均通过？ | **否**：#349 = exit 1 真实新增失败（交责任包）；#350/#351 = 闸门未出（CI 在跑）。⇒ 但**没有一条指向工具缺陷** |
| 是否存在持续性故障（工具自身反复误判）？ | **否**：16 个 exit 3 全部有明确归因；唯一的 exit 1 是真实用例失败；2 个 exit 6 都是**规则命中**（PR 确实改了 CI 表面文件）；1 个 exit 5 是「净丢失失败」需人工确认（设计如此） |
| 是否有规则**误触发**（命中了不该命中的东西）？ | **未发现**。我用工具自身代码（`app.utils.ci_surface.resolveCiSurface`）对 #348 / #350-old / #349 / #350-new / #351 五个候选独立复算 CI 相关面集合，**结果与闸门报告逐字一致**（§4.3 / §4.4）⇒ 判据实现与设计一致 |
| 改动的风险与成本 | 改 `ci_failure_set.py` / `ci_surface.py` / `check_core_test_set.py` / `merge-gate.yml` **本身属 CI 表面**（清单里 `^backend/app/utils/ci_*.py$`、`^\.github/workflows/`、`^\.github/scripts/`）⇒ 改动会让自己 exit 6 ⇒ 必须先出书面裁决材料 + 重算 CI 基线。**在没有确证缺陷的前提下不做这一步**（会削弱一条当前正正确拦住 3 个候选的守卫） |

### 4.2 六类场景的现状覆盖（若将来要改，夹具必须覆盖这六类）

| 场景 | 现状是否有对应判据 | 本轮是否实际触发 |
|---|---|---|
| 无基线 | 有：`NO_BASELINE_KIND=error` ⇒ 直接 `code=3`（报告「找不到可用的 main push 基线」） | **未触发**（本窗口 0 次） |
| 旧 SHA 迟到 | 有：`_applyFreshnessGuard` ⇒ `STALE_RUN` ⇒ 3 | **触发 15 次**（§3） |
| 缺日志 | 有：job 结论空 / 日志拉取失败 ⇒ 判「不可用」⇒ 2 | **触发 1 次**（#349 轮次 1） |
| 核心缺失 | 有：`check_core_test_set.py` ⇒ `core_check_exit_code` | **触发 1 次**（main `916936fc`，6 个核心 job 被取消） |
| 真实新增失败 | 有：`NEW_FAILURES` ⇒ 1 | **触发 1 次**（#349） |
| 正常通过 | 有：0 | **触发 1 次**（#345） |

⇒ 六类**都已有判据**，且五类在本窗口被真实触发过。**没有需要新建夹具的空白场景。**

### 4.3 独立复算 A：#348 / #350-old 的 exit 6 归因

```
git diff --name-only <merge_base> <PR head> | grep backend/app/config.py
# 8325ae5b(#348) → backend/app/config.py   ⇒ 命中 ✔
# 17cdd687(#350旧) → backend/app/config.py  ⇒ 命中 ✔
```
⇒ 闸门报告的「PR 改动了 CI 相关面：['backend/app/config.py']」**归因正确**。

### 4.4 独立复算 B：三个未出结论的候选（本地只读，调用工具自身函数）

```
backend/.venv/bin/python -c "from app.utils.ci_surface import resolveCiSurface, detectCiSurfaceChanges; ..."
```

| 候选 | base run | pr run | 判定集命中 | PR 归因 | 未归因 | 预测闸门退出码 |
|---|---|---|---|---|---|---|
| #350-new `ba6a889a` | `52178296369`（`ac31c5ad`） | `52200864961` | `backend/app/config.py` | 无 | **`backend/app/config.py`** | **6**（措辞：归因不到本 PR） |
| #351 `c978c25e` | `52178296369` | `52186226602` | `frontend/e2e/nav-centers.playwright.config.ts` | **有** | 无 | **6**（措辞：PR 改动了 CI 相关面） |
| #349 `f6871f76` | `52178296369` | `52178389299` | `backend/app/config.py` + `backend/scripts/seed_{menu_config,agent_orchestration_menu,ai_applications_menu,permission_grant}.py` | **有**（5 项） | 无 | 6（但会被 exit 1 抢先，见 §4.5） |

补充事实：`backend/app/config.py` 在 **main（`7a2be183`）与 #349 / #350 旧 head 的内容完全一致**（`git diff` 为空）⇒ #350-new rebase 后该文件已不在 PR 侧 diff 里，命中**只来自 A 腿**（main 自己在 #348 里改过它）。

### 4.5 exit 1 与 exit 6 的先后（#349）

`ci_failure_set._applyCiSurfaceGuard` 只在「**本该判可合并**」时才生效 ⇒ 真实失败（exit 1）**先于** CI 表面（exit 6）生效。
⇒ **#349 现在报 exit 1，修掉红灯后**才会轮到 exit 6（5 个 PR 侧 CI 表面文件，其中 `config.py` rebase 后会消失，**4 个 seed 脚本不会消失** —— 已核对：`seed_menu_config.py` 等 4 个文件在 main 与 #349 上**内容不同**（如 `seed_menu_config.py` 差 212+/74-））。

### 4.6 附带发现（不是缺陷，但必须写进交接口径）：**「闸门抢跑」是系统性现象**

`merge-gate` 的触发条件是 `workflow_run: [CI] completed`。当用 `gh run rerun --failed` / `--job` **复跑**时：
**attempt 1 的完成已经触发过一轮闸门 ⇒ 那一轮闸门会在 attempt 2 仍在跑的时候开始判定** ⇒
被复跑的 job 结论为空 ⇒ 工具判 `UNUSABLE_JOBS`（exit 2）⇒ PR 上先出现一个**与候选质量无关的红**。

本窗口三处同型：

| PR | attempt 1 完成 | 抢跑闸门 | 结果 | 最终轮次 |
|---|---|---|---|---|
| #349 | **00:20:22**（attempt 1 里最后一个 job `integration shard 0` 完成；shard 3 早在 23:03:48 就失败了） | `52194150599`（00:20:24 起判，01:09:53 才跑到工具） | exit 2 | `52204055177` ⇒ exit 1（真实失败） |
| #351 | 01:26:47 | `52202283649`（01:26:50 起判） | exit 2 | 未出（预期 exit 6） |
| #348 | 23:13:35（Frontend 被取消） | `52186496288` | **cancelled**（并发组把上一轮取消） | `52188931572` ⇒ exit 6 |

⇒ **交接口径：PR 的闸门结论必须取「最后一次 attempt 完成之后的那一轮闸门」；抢跑轮次的 exit 2 不构成候选质量的结论。**
（这不是工具缺陷：闸门在「job 结论未收敛 / 日志不可读」时判 exit 2 是**正确的 fail-closed**；但它会在 PR 上留下一个会被下一轮覆盖的红，**读结论的人必须认轮次**。）

---

## 5. 候选矩阵（交 NAV-R08）

> 「必需检查齐备」= 该候选 SHA 上的 **9 个 CI job 全部 completed 且 success** + **闸门 check `merge-gate / failure-set-diff` 已落库且 conclusion=success**。
> **main 的基础绿不替代 PR 的闸门结论**；**旧 SHA 的历史结论不覆盖新 SHA**。

| PR | 候选 SHA | 必需检查齐备？ | 闸门结论（同一 SHA） | 放行意见 | 最小恢复动作 | 责任线 |
|---|---|---|---|---|---|---|
| **#345** NAV-05 | `7bddd890` | ✅ 9/9 + 闸门 success | `tool_exit_code=0` / `core_check_exit_code=0`（check `161417928813`） | **✅ 可合并**（已合并 `7a2be183`） | — | — |
| **#348** NAV-02 | `8325ae5b` | ✅ 9/9，但闸门红 | `tool_exit_code=6`（CI 表面 `config.py`）/ `core=0`（check `161391341379`） | **已合并** `916936fc`（书面裁决已办）；历史结论不适用新 SHA | — | — |
| **#350** NAV-04 | `ba6a889a` | ⏳ CI `52200864961` 在跑（01:59：Frontend success、8 分片 in_progress） | **未出**；预测 **exit 6**（归因不到本 PR，A 腿的 `config.py`） | **待重跑**（不需改代码） | ① 等 main push run **`52199672196`（`7a2be183`）跑绿**；② 在 `nav/nav-04` 上再推一个 commit 触发**新的 CI 事件派发** ⇒ 基线换成 `52199672196` ⇒ A 腿为空（已本地复算验证：命中集合 = ∅）⇒ 闸门可判 0 | B（分支）+ D（基线） |
| **#349** NAV-07 | `f6871f76` | ❌ 8/9，`Backend / integration shard 3` = **failure**（可复现 2/2） | **exit 1 `NEW_FAILURES`**（净新增 1 条）/ `core=0`（check `161432900031`） | **🚫 不可合并** | ① 交 R03/NAV-07 定位并修复 `test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution`（§5.1 附根因线索）；② **rebase 到最新 main**（当前 `mergeable=CONFLICTING`）；③ 红修掉后仍会撞 **exit 6**（4 个 seed 脚本属 CI 表面）⇒ 需书面裁决 | **R03 / NAV-07**（B 复核权限语义） |
| **#351** NAV-08 | `c978c25e` | ⏳ CI `52186226602` attempt 2 在跑（8/9 success，integration shard 3 未完） | **轮次 1 = exit 2 `UNUSABLE_JOBS`（抢跑，非最终结论，check `161438542655`）**；最终轮次未出；预测 **exit 6**（PR 自改 `frontend/e2e/nav-centers.playwright.config.ts`） | **待 CI + 待裁决** | ① 等 attempt 2 完成 → 由 `workflow_run` 触发的新闸门轮次给最终结论；② 命中项在 PR 自己的改动里 ⇒ 换基线消不掉 ⇒ 走**书面裁决 + 有权限账号显式合并**（或另出材料把该配置移出 CI 表面清单） | R04/A（测试 PR）+ D（裁决） |
| **main** | `7a2be183` | ⏳ CI `52199672196` 在跑 | **未出** | — | 跑绿后即可作为 #350 的新基线（见 §5.2） | D |

### 5.1 #349 红灯的根因线索（供 R03 直接接手）

- 失败用例：`app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution`
- 报错：`socket.gaierror: [Errno -5] No address associated with hostname`（attempt 1 与 attempt 2 **完全相同**）
- **该用例在 main 上是通过的**（基线 run `52178296369` 的 integration shard 2 success、失败 0 条）
- **机制线索（已用工具自身的分片口径复算）**：integration 分片不是哈希分片，而是 **「`find … | sort` 后的下标 mod 4」**（`.github/workflows/ci.yml` 的 `for ((i=shard_index; i<${#all_test_files[@]}; i+=SHARD_COUNT))`）。#349 的提交 `b7d12b8a` 新增了 `backend/app/tests/integration/test_nav_migration.py`（main 上**不存在**）⇒ 它排在 `test_p0_07_v13_d05.py` **之前** ⇒ 后者下标 **346 → 347** ⇒ **从 shard 2 挪到 shard 3**（复算口径：runner 为 `C`/字节序；实测 #349 的该用例确实出现在 `Backend / integration shard 3` 的文件清单里，与复算一致）。
  ⇒ **加一个 integration 测试文件会整体挪动后续文件的分片归属**（`test_nav_migration.py` 的加入使 566→567 个文件，其后每个文件的分片都变了）。同一个用例换了邻居后出现 DNS 解析失败 ⇒ 指向**同进程内的测试间污染/环境变量污染**，而不是该用例自身的逻辑缺陷。
- ⇒ R03 需要的最小动作：**在 #349 的对应版本上，用「与 CI 同口径的分片清单」复现 shard 3 的用例集合，定位污染源**；若确认是分片归属抖动，则**责任线在 CI 分片口径**（`ci.yml` 的 index-mod-N），而不是 NAV-07 的产品代码。
- ⚠️ 提醒：`ci.yml` 属 CI 表面 ⇒ 任何针对分片口径的改动都会触发 exit 6 ⇒ 须先出书面裁决材料。

### 5.2 #350 的最小恢复动作（已本地复算验证）

```
# 基线换成 main 的 7a2be183 push run 后，同一候选的 CI 相关面命中集合 = ∅
resolveCiSurface('sunql/QA', '52199672196', '52200864961')
  → netChanged CI-surface: ()   PR-attributed: ()
```
⇒ 动作序列：**① 等 `52199672196`（main `7a2be183` 的 push CI）跑绿；② 在 `nav/nav-04` 上推一个新 commit（哪怕是空提交）以产生一次新的 CI 事件派发**（单纯 rerun 无效 —— 合并 commit 在派发那一刻已冻结，闸门报告里已写明这条处置）；③ 闸门重判，基线 = `52199672196`，A 腿为空 ⇒ 不再因 main 自己的 `config.py` 变更被判 exit 6。

---

## 6. 回归与自检

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `cd backend && python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q app/tests/unit/test_ci_merge_gate_workflow.py app/tests/unit/test_ci_failure_set.py app/tests/unit/test_ci_failure_set_surface.py app/tests/unit/test_ci_check_core_test_set_absolute.py` | **0** | **99 passed**, 1 warning（pymilvus 既有 `pkg_resources` 弃用提示） |
| 2 | `gh api "repos/sunql/QA/branches/main/protection" --jq '.required_status_checks.contexts'` | 0 | `["merge-gate / failure-set-diff"]`（唯一必需 check） |
| 3 | `cat .github/ci-known-flaky-tests.json` | 0 | `{"entries": []}` ⇒ 本轮无任何豁免 |
| 4 | `resolveCiSurface` 只读复算（§4.4 / §5.2） | 0 | 与闸门报告逐字一致 |
| 5 | `git status --short` | 0 | 仅新增 `docs/nav/evidence/NAV-R02.md`；**未改任何 `.github/` 或 `backend/app/utils/ci_*`** ⇒ 本包**不触发** exit 6 |

**本包无代码改动 ⇒ 无需 CI 重跑、无需重算 CI 基线。** 提交：`docs(nav-r02): 记录 Merge Gate 退出码取证与候选矩阵`（本地提交，**不 push**）。

---

## 7. 未决项与责任线

| 编号 | 未决项 | 责任线 | 最小恢复动作 |
|---|---|---|---|
| U1 | #349 的 `test_d05_03a_query_barrier_revocation_blocks_execution` 在 CI 里 gaierror（可复现 2/2） | **R03 / NAV-07**（B 复核权限语义） | 按 §5.1 用同口径分片清单复现 shard 3 邻居集合，定位污染源 |
| U2 | #349 与最新 main 冲突（`mergeable=CONFLICTING`） | B / NAV-07 | rebase 到 `7a2be183`（rebase 会同时消除 `config.py` 的 CI 表面命中） |
| U3 | #349 修红后仍会撞 exit 6（4 个 seed 脚本属 CI 表面） | D（裁决） | 出书面裁决材料后由有权限账号显式合并 |
| U4 | #350 闸门尚未产出（CI 在跑），且预计 exit 6 | B + D | §5.2 的三步 |
| U5 | #351 闸门尚未产出（CI 在跑），预计 exit 6（PR 自改 Playwright 配置） | R04/A + D | 等 CI 真结论；命中项在 PR 侧 ⇒ 书面裁决 |
| U6 | main push run `52199672196`（`7a2be183`）未跑完 ⇒ #350 的基线无法前移 | D | 等其跑绿（这是 U4 的前置） |
| U7 | `NO_BASELINE_KIND` 分支（workflow 直设 `code=3`）在本窗口**从未被触发**，其「真·首次 main push ⇒ neutral」与「有历史但无可用基线 ⇒ fail-closed」两条路径**缺少线上样本** | D（工具线） | 若将来要动工具，**必须先补这两个夹具**（属任务书 §执行清单第 3 条的六类之一） |

---

## 8. 数据来源（可核查）

- PR 元数据与 check rollup：`gh pr view {345,348,349,350,351} -R sunql/QA --json ...`
- 闸门 check：`gh api repos/sunql/QA/commits/<sha>/check-runs?per_page=100&filter=all`（**必须 `filter=all`**）；`gh api repos/sunql/QA/check-runs/<id>`（`output.title` / `output.summary`）
- 闸门日志：`gh run view <merge-gate-run-id> -R sunql/QA --log`（取 `HEAD_SHA:` / `RUN_BRANCH:` / `RUN_EVENT:` / `PR_RUN_ID:` / `judged_kind=` / `tool_exit_code=` / `core_check_exit_code=` / `null_conclusion_jobs=`）
- CI run 与 attempt：`gh run view <id> -R sunql/QA --json attempt,headSha,event,status,conclusion`；`gh api repos/sunql/QA/actions/runs/<id>/attempts/<n>/jobs`
- 失败用例原文：`gh run view 52178389299 -R sunql/QA --job 161400906902 --log`（`FAILED app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution - socket.gaierror: [Errno -5] No address associated with hostname`）
- 分片归属复算：`git ls-tree -r --name-only <sha> -- backend/app/tests/integration | grep '/test_.*\.py$' | sed 's|^backend/||' | LC_ALL=C sort` 后取下标 mod 4（与 `.github/workflows/ci.yml` 的 integration 切分同口径）
- CI 表面判定复算：`backend/app/utils/ci_surface.resolveCiSurface('sunql/QA', <base>, <pr>)`（只读；不落库、不改工作区）

**脱敏**：本文只含仓库名 `sunql/QA`、分支名、SHA、run/check id 与公开 URL；未记录任何账号、令牌或请求头（闸门日志中的 `GH_TOKEN: ***` 已被 GitHub 掩码）。
