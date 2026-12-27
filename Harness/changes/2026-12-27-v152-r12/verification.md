# R12 · 验证记录（T02–T07 / C01–C09）

## 0. 环境与可复现命令（脱敏）

- 日期：2026-12-27（UTC）；worktree `…/.worktrees/v152-r12`；分支 `feat/v152-r12`；HEAD `fe2fe77e0ed325085945ef8c921f41dd30149e36`（= origin/main）。
- 工具链：Python 3.12.16（`backend/.venv`）、pytest 9.1.1；git 2.56.1；gh（只读 `--json` / `gh api`）。
- 隔离库：仅使用 `qa_metadata_test_v152_r12`（端口 5434）作为 `TEST_DATABASE_URL`，`TEST_NEO4J_URI=bolt://localhost:7688`；**未连接 5433 的 `qa_metadata`**；本次执行的测试均为 unit（无真实 DB 写入）。连接串不落归档。
- 锁：所有 `pytest` 调用均经 `python3 ~/.qa-tools/qa_pytest_lock.py` 串行化（同机其他线在跑）。
- 未做：`git push` / 开 PR / 合并 / 生产访问 / 触发新远端 CI 运行。

| # | 命令（工作目录） | 退出码 | 结果 |
|---|---|---:|---|
| E1 | `git rev-parse HEAD; git status --short; git log -1`（worktree 根） | 0 | HEAD `fe2fe77e`；工作区 clean |
| E2 | `git grep -nE 'failure-set-diff\|ci_failure_set\|merge-gate\|check_core_test_set' -- backend frontend .github Harness` | 0 | 命中 `.github/workflows/{ci,merge-gate}.yml`、`.github/scripts/check_core_test_set.py`、`backend/app/utils/ci_*.py`、守卫测试等 |
| E3 | `git ls-files backend/app/tests \| grep -E '/test_.*(ci_failure_set\|core_test_set).*py$'` | 0 | 4 个套件：`test_ci_failure_set.py`、`test_ci_failure_set_flakes.py`、`test_ci_failure_set_surface.py`、`test_ci_check_core_test_set_absolute.py` |
| E4 | `TEST_NEO4J_URI=… TEST_DATABASE_URL=…(qa_metadata_test_v152_r12) python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest <E3 的 4 个文件> -q`（backend） | **0** | **103 passed**, 1 warning in 58.78s |
| E5 | 扩展 CI 守卫单测（`test_ci_merge_gate_workflow.py`、`test_ci_head.py`、`test_ci_main_tip.py`、`test_ci_main_tip_note.py`、`test_ci_flakes.py`、`test_ci_report.py`、`test_ci_surface_reverse.py`、`test_ci_surface_frontend_reverse.py`、`test_ci_shard.py`、`test_ci_gh.py`） | **0** | **191 passed**, 1 warning in 98.83s |
| E6 | `backend/.venv/bin/python evidence/t05_counterexamples.py` | **0** | `OVERALL: PASS`（12 项断言，见 §5） |
| E7 | `backend/.venv/bin/python .github/scripts/check_core_test_set.py --repo sunql/QA --run 52096348659 --core-set .github/ci-core-test-set.json` | **0** | `结果：OK`；51 个核心套件声明、9 个 job 均 success |
| E8 | `backend/.venv/bin/python .github/scripts/check_core_test_set.py --repo sunql/QA --run 52104800025 --core-set .github/ci-core-test-set.json` | **0** | `结果：OK`；integration shard 0 failure 但失败文件非 coreIntegrationTests 且核心 job 均跑完 |
| E9 | `cd backend && .venv/bin/python -m app.utils.ci_failure_set --repo sunql/QA --base-run 52092428476 --pr-run 52096348659 --gate-title-file …` | **5** | `NEEDS_REVIEW`；净新增 0 / 净丢失 1（`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`） |
| E10 | `… ci_failure_set --base-run 52092428476 --pr-run 52104800025 …`（最终候选） | **3**（本机运行错误，非判定） | 本地复跑 2 次均受本机 GitHub 下载/gh 300s 超时限制（第 1 次报错 `Command ... repos/sunql/QA/actions/jobs/161074197657/logs ... timed out after 300 seconds` ⇒ exit 3 fail-closed；第 2 次在 `git/trees` 阶段过慢中止）。**同 SHA 同输入的工作流记录**：必需 check `161141328639` 退出码 1 `NEW_FAILURES`（净新增 1 / 净丢失 1，§2.4）；base run `52092428476` 的日志拉取/差集抽取已由 E9 在同一 base 上独立验证 |
| E11 | `… ci_failure_set --base-run 52092428476 --pr-run 52104759364 …`（取消 run） | **3** | `STALE_RUN`；净新增 0 / 净丢失 1；原因「PR run `52104759364` 跑的是 `ddb40635`，而分支 main 当前 head 已是 `fe2fe77e` ⇒ run 已过期」；PR 侧 9 个 job 均 cancelled/不可用 |
| E12 | `pytest --collect-only`（51 核心套件）→ `gen_baseline.py` → `diff -u` 与仓库 `baseline.csv` | **0** | `COLLECT_EXIT=0`（667 tests collected in 4.89s）；`GEN_EXIT=0`（unit 708 / integration 564=141×4 / core suites 51 / core nodes 667 / rows 1435）；`DIFF_EXIT=0`（diff 0 字节，见 §6.2） |

## 1. C01–C09 验收矩阵结论

| 编号 | 检查项 | 结论 | 摘要与证据 |
|---|---|---|---|
| **R12.C01** | 基线 | **通过** | 实际 SHA `fe2fe77e` = origin/main；分支/worktree/环境/输入/现状/前置回执/第一处不符均在 `baseline.md`；复用台账第 12–15 次重算；差异清单见 `baseline-diff.md` |
| **R12.C02** | 核对矛盾 | **通过** | 每个 SHA（`1c5a3481` / `950fb31e` / `ddb40635` / `fe2fe77e` / `e3729816`，另 #329–#331）单列 CI、独立 workflow、回写 check、分支保护（§2–§3、`gate-runs.csv`）；所有字段经只读 API 实测可取，无「未知」必需字段；未沿用 PR 绿灯（#332 的必需 check 实为 failure） |
| **R12.C03** | 辨认门禁 | **通过** | 区分真实差集失败（`950fb31e` exit 1、`#332` exit 5、`fe2fe77e` exit 1）、取消（`ddb40635` exit 3 + 核心 exit 1）、历史 CI surface（`e3729816` exit 6）、归属差异（job check vs 必需 check、workflow run API head_sha vs check head_sha）；未发现工件丢失或写回异常；独立失败仍阻断（#332 合并前必需 check failure 留痕；当前候选 failure 阻断签收） |
| **R12.C04** | 重建差集 | **通过** | 同一 attempt=1 收齐 4 unit + 4 integration + frontend（9/9）；工作流同参数独立复跑：E7/E8（核心检查）、E9（#332 对差）、E11（取消 run 对差）；最终候选 E10 本地复跑受本机 gh 300s 超时限制，引用同 SHA 同输入工作流记录（check `161141328639` exit 1 `NEW_FAILURES`）；新增失败/核心缺失/不完整结果均不可放行；核心 51 文件无缺失/改名；未混用重跑或不同基线 |
| **R12.C05** | 回归反例 | **通过** | 离线 6 类反例 12 项断言均符合原判据（§5）；证据完整才 exit 0；旧 SHA 迟到 → exit 3；同 SHA 重跑由 `concurrency.head_sha` + `cancel-in-progress=true` 收敛、闸门自指 job 被剔除；写回失败路径无 `|| true` 进 `bash -e`（写回失败即 job failure 可见）+ 工具写报告/标题失败退出 3 |
| **R12.C06** | 冻结基线 | **通过** | `baseline.csv` 1435 行与 HEAD 树独立重算 0 差异；第 12–15 次重算前后数量/原因齐全（`baseline-diff.md`）；0 轮转；无空重算；未删失败用例 / 未降阈值 / 未改保护规则 / 未改核心集合定义 |
| **R12.C07** | 复核候选 | **待验（阻断签收）** | 最终候选 `fe2fe77e` 仅 1 轮（attempt=1）且必需 check `161141328639` = failure（exit 1 `NEW_FAILURES`）；无三轮完整运行（触发新远端运行无授权）；分支保护可读（无需交仓库管理员）；**不签发** |
| **R12.C08** | 回退 | **通过 / 经批准不适用（无脚本差异）** | 无脚本/门禁/迁移/测试差异可撤销；原严格门禁、阈值、失败证据全部保留；冻结清单见 `rollback.md` |
| **R12.C09** | 交接 | **通过** | 六件套 + `gate-runs.csv` + `baseline-diff.md` + `evidence/`；原始记录（run/check/job/API URL）可定位；未实测项单列并指定复跑人（§8） |

## 2. T02 · 每个 SHA 的 CI / 独立工作流 / 回写 check / 分支保护

> **分支保护（仓库级、对所有 SHA 生效，只读快照）**：`required_status_checks.contexts=["merge-gate / failure-set-diff"]`；`checks=[{context:"merge-gate / failure-set-diff", app_id:15368}]`；`strict=false`；`enforce_admins.enabled=false`；`required_linear_history=false`；`allow_force_pushes=false`；`allow_deletions=false`（`evidence/branch-protection-main.json`）。无按 SHA 独立的保护配置。

### 2.1 `1c5a3481`（#332 PR 头，反查起点）

| 项 | 实测值 |
|---|---|
| CI | run `52096348659`（#1027），workflow `CI`（401716516），event `pull_request`，head_branch `feat/v152-c5`，attempt 1，created `2026-12-27T10:40:41Z`，completed `11:53:02Z`，conclusion `success`；9 个 CI job 全 success（frontend + unit 0..3 + integration 0..3） |
| 独立工作流 | `merge-gate` run `52104458993`（#994），workflow_id `407228278`，event `workflow_run`，attempt 1，created `11:53:04Z`，completed `11:54:11Z`，conclusion `failure`；job `failure-set-diff`（id `161112811066`）；日志 env：`PR_RUN_ID=52096348659`、`HEAD_SHA=1c5a348103cc5268b4cb5a2ece7ea95cbf2fe469`、`PR_RUN_CREATED_AT=2026-12-27T10:40:41Z`、`RUN_EVENT=pull_request`、`RUN_BRANCH=feat/v152-c5`；`judged_kind=pull request`；`tool_exit_code=5`；`core_check_exit_code=0` |
| 回写 check | id `161113200082`，name `merge-gate / failure-set-diff`，head_sha `1c5a3481`，conclusion `failure`，started/completed `11:54:08Z`，title `退出码 5 ⇒ 不可通过（净新增 / 不可用 job / 核心集合缺失 / 待人工确认）`，summary 首行 `结论：不可合并（NEEDS_REVIEW）`（基线 run `52092428476` 失败 1 / PR 失败 0 / 净新增 0 / 净丢失 1）；详情 `https://github.com/sunql/QA/runs/161113200082` |
| 分支保护 | 见上（必需 `merge-gate / failure-set-diff`，app 15368；`enforce_admins=false`） |
| 合并事实 | PR #332 于 `2026-12-27T11:55:42Z` 由 `sunql` 合并（merge commit `ddb40635`），**合并时必需 check 为 failure**（`statusCheckRollup` 中该 check = FAILURE）；未查到 review 批准记录 |

### 2.2 `950fb31e`（第 14 次重算 / #332 的基线）

| 项 | 实测值 |
|---|---|
| CI | run `52092428476`（#1026），event `push`，head_branch `main`，attempt 1，created `10:06:24Z`，completed `11:39:19Z`，conclusion `failure`；8 job success；`Backend / integration shard 2`（job `161074197560`）failure：`ERROR app/tests/integration/test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id - Failed: Timeout (>600.0s) from pytest-timeout`；日志收尾 `1470 passed, 11 skipped, 3 warnings, 1 error in 5334.48s (1:28:54)` |
| 独立工作流（本次裁决） | run `52102909299`（#993），event `workflow_run`，attempt 1，created `11:39:21Z`，completed `11:40:18Z`，conclusion `failure`；日志 env：`PR_RUN_ID=52092428476`、`HEAD_SHA=950fb31e…`、`PR_RUN_CREATED_AT=10:06:24Z`、`RUN_EVENT=push`、`RUN_BRANCH=main`；`judged_kind=main push`；`tool_exit_code=1`；`core_check_exit_code=0` |
| 独立工作流（其他触发，同一 main tip） | `52092459445`（#992，triggered by cancelled CI `52092372505` / `92b540ca`；日志 `HEAD_SHA=92b540ca`，judged main push，`tool_exit_code=3`、`core_check_exit_code=1`）；`52104458993`（#994，triggered by #332 PR CI，judged `1c5a3481`，见 2.1）。API run 的 `head_sha` 为默认分支 tip `950fb31e`，**不代表被判 SHA** |
| 回写 check | `161108132605`，head_sha `950fb31e`，failure，started/completed `11:40:15Z`，title `退出码 1 ⇒ 不可通过…`；summary `NEW_FAILURES`：基线 run `52065082852`（`e3729816`）失败 0 / PR run `52092428476` 失败 1 / 净新增 1（`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`）/ 净丢失 0；核心 OK；详情 `https://github.com/sunql/QA/runs/161108132605` |
| 分支保护 | 同上 |
| 说明 | 该 failure 是真实失败（pytest setup 超 600s 超时），不是门禁异常；其失败集合成为 #332 的基线 |

### 2.3 `ddb40635`（#332 合并提交）

| 项 | 实测值 |
|---|---|
| CI | run `52104759364`（#1028），event `push` main，attempt 1，created `11:55:44Z`，updated `11:56:15Z`，conclusion `cancelled`；9 个 job 全部 `cancelled`（被 `ci.yml` concurrency 在 `fe2fe77e` 推送时取消） |
| 独立工作流 | run `52104816460`（#995），event `workflow_run`，attempt 1，created `11:56:17Z`，completed `11:57:04Z`，conclusion `failure`；日志 env：`PR_RUN_ID=52104759364`、`HEAD_SHA=ddb40635ac2e3e57341d4690a52b35902cd962e0`、`PR_RUN_CREATED_AT=11:55:44Z`、`RUN_EVENT=push`、`RUN_BRANCH=main`；`judged_kind=main push`；`tool_exit_code=3`；`core_check_exit_code=1` |
| 回写 check | `161114249973`，head_sha `ddb40635`，failure，started/completed `11:57:02Z`，title `退出码 3 ⇒ 不可通过…`；summary `STALE_RUN`：原因「PR run `52104759364` 跑的是 ddb40635，而分支 main 当前 head 已是 fe2fe77e ⇒ run 已过期」；报告同时列出 PR 侧 9 个 job 均 cancelled/不可用；核心集合 `结果：FAILED`（5 个核心 job cancelled）；`https://github.com/sunql/QA/runs/161114249973` |
| 归属注意 | 该 merge-gate run API 的 `head_sha` 显示 `fe2fe77e`（默认分支 tip），同 run 的 job check `161113983709`（name `failure-set-diff`）也挂在 `fe2fe77e` 上；**必需 check（API 写回）挂在 `ddb40635`**（日志 `HEAD_SHA`）。不能按 workflow run API `head_sha` 归因 |
| 分支保护 | 同上 |

### 2.4 `fe2fe77e`（第 15 次重算 / 当前 HEAD / 当前最终候选）

| 项 | 实测值 |
|---|---|
| CI | run `52104800025`（#1029），event `push` main，attempt 1，created `11:56:08Z`，completed `13:08:37Z`，conclusion `failure`；frontend success，unit 0..3 success，integration 1..3 success，`Backend / integration shard 0`（job `161113969519`）failure；日志：`FAILED app/tests/integration/test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复 - AssertionError`，`assert [201, 409] in ([200, 201], [200, 200])`；收尾 `1 failed, 1433 passed, 17 skipped, 1 warning in 2832.21s (0:47:12)` |
| 独立工作流 | run `52113265838`（#996），event `workflow_run`，attempt 1，created `13:08:38Z`，completed `13:09:45Z`，conclusion `failure`；日志 env：`PR_RUN_ID=52104800025`、`HEAD_SHA=fe2fe77e0ed325085945ef8c921f41dd30149e36`、`PR_RUN_CREATED_AT=11:56:08Z`、`RUN_EVENT=push`、`RUN_BRANCH=main`；`judged_kind=main push`；`tool_exit_code=1`；`core_check_exit_code=0` |
| 回写 check | `161141328639`，head_sha `fe2fe77e`，failure，started/completed `13:09:42Z`，title `退出码 1 ⇒ 不可通过…`；summary `NEW_FAILURES`：基线 run `52092428476`（950fb31e）失败 1 / PR run `52104800025` 失败 1 / 净新增 1（`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`）/ 净丢失 1（`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`）；核心 OK；`https://github.com/sunql/QA/runs/161141328639` |
| 其他 check（非必需） | `failure-set-diff` job check `161113983709`（run #995，11:57:04，实际判 `ddb40635`）与 `161140934253`（run #996，13:09:45）；`merge-gate / failure-set-diff` 必需 check 仅 `161141328639` |
| 分支保护 | 同上；必需 check = failure ⇒ 阻止合并/签收 |

### 2.5 `e3729816`（第 13 次重算 / 950fb31e 的基线）

| 项 | 实测值 |
|---|---|
| CI | run `52065082852`（#1018），event `push` main，attempt 1，created `05:50:36Z`，completed `06:53:55Z`，conclusion `success`（9/9 job success） |
| 独立工作流 | run `52071572006`（#985），event `workflow_run`，attempt 1，created `06:53:57Z`，completed `06:55:19Z`，conclusion `failure`；日志：`PR_RUN_ID=52065082852`、`HEAD_SHA=e3729816`、`PR_RUN_CREATED_AT=05:50:36Z`、`RUN_EVENT=push`、`RUN_BRANCH=main`、`judged_kind=main push`、`tool_exit_code=6`、`core_check_exit_code=0` |
| 回写 check | `161007793446`，head_sha `e3729816`，failure，started/completed `06:55:15Z`，title `退出码 6 ⇒ 不可通过…`；summary `CI_SURFACE_CHANGED`：基线 run `51981204997`（`a6612ebd`）失败 0 / PR run `52065082852` 失败 0 / 净增 0 / 净丢 0；“两次 run 跑的 CI 相关面不同、但归因不到本 PR：`['backend/alembic/versions/0233_v152_int02_semantic.py','backend/app/tests/_testapp.py']`”；核心 OK |
| 分支保护 | 同上 |

### 2.6 复用：#329–#331（已合并）

| PR | head SHA | CI run | 独立 workflow run | 写回 check | 结论 |
|---|---|---|---|---|---|
| #329 | `58efd082ce2452d0dec200bfc5f72a1d8286cf5b` | `52079339291`（#1020）pull_request attempt 1 success（9/9） | `52089224736`（#988）workflow_run attempt 1 success；日志 `PR_RUN_ID=52079339291`、`HEAD_SHA=58efd082`、`tool_exit_code=0`、`core_check_exit_code=0` | `161064132823` head `58efd082` success，title `净新增 0 ⇒ 可合并` | `net_new=0/net_lost=0` exit 0 |
| #330 | `97511f15fd0b792873dcb66fb6fabc2cc6867a44` | `52079448025`（#1021）pull_request success（9/9） | `52088296341`（#987）success；`PR_RUN_ID=52079448025`、`HEAD_SHA=97511f15`、tool 0 / core 0 | `161061333676` head `97511f15` success `净新增 0 ⇒ 可合并` | exit 0 |
| #331 | `31948ed8c172898e60c041aabacfede5a6c8ba85` | `52080013521`（#1022）pull_request success（9/9） | `52091992408`（#989）success；`PR_RUN_ID=52080013521`、`HEAD_SHA=31948ed8`、tool 0 / core 0 | `161073017744` head `31948ed8` success `净新增 0 ⇒ 可合并` | exit 0 |

> 三者的 CI run job 列表均包含 GitHub 挂载的闸门自指 job `merge-gate / failure-set-diff`（如 #329 run 内第 10 个 job）；工具按 `GATE_JOB_NAME` 剔除，故 9 个 CI job 覆盖等价仍成立。

## 3. T03 · 辨认门禁（规则、归属与异常分类）

### 3.1 读到的门禁规则（未修改）

- **workflow_run 过滤**：`merge-gate.yml` L29–L32 仅由 `CI` 的 `completed` 触发；L59–L62 仅 `pull_request` 或 `push && head_branch == main`。非 main push / 其他事件不裁决。
- **并发取消**：`merge-gate.yml` L39–L41 `group: merge-gate-${{ github.event.workflow_run.head_sha }}`、`cancel-in-progress: true` ⇒ 同一目标 SHA 的新触发取消未完成的旧尝试；不同 SHA 互不覆盖（check 挂在各自 `head_sha`）。`ci.yml` L16–L18 `group: ci-${{ github.workflow }}-${{ github.ref }}`、`cancel-in-progress: true` ⇒ main 快速连续推送时旧 run 被取消（`ddb40635` 实例）。
- **默认分支工具版本**：`merge-gate.yml` L76 checkout `ref: ${{ github.event.repository.default_branch }}` ⇒ 闸门脚本/工具/白名单始终取自默认分支；`workflow_run` run 的 API `head_sha` 即触发时默认分支 tip（#985=`e3729816`、#987–#989=`e3729816`、#992–#994=`950fb31e`、#995–#996=`fe2fe77e`）。
- **基线选择**：`base-run` 只选本仓库 main 上的 `event=push`、`status=completed`、`conclusion != cancelled`；PR 用 `created_at <=` 判据 run 的 `created_at`，main 直推用严格 `<` 且排除自身（L143–L270）；工具侧 `ci_surface._baseTrustError` + `mainTipCutoff` 独立复核（只信服务端字段）。
- **写回逻辑**：`CHECK_NAME="merge-gate / failure-set-diff"`；payload `head_sha=${HEAD_SHA}`（`github.event.workflow_run.head_sha`）；`gh api -X POST .../check-runs`（L348–L350）无 `|| true`，`bash -e` 下失败 ⇒ 步骤/job failure 可见；最后 `exit "${code}"`（L352）。`code` 合成：工具非 0 优先，否则核心检查码；`first-main-push` 且 core=0 → `neutral`（不是通过）。
- **等待收敛**：L78–L90 最多 30 分钟轮询 job conclusion 为 null；超时仍交付工具 fail-closed 判定。
- **退出码语义**：`ci_failure_set` 0/1/2/3/4/5/6 见 `design.md` §3；`STALE_RUN`（`ci_head`）与 `UNUSABLE_JOBS` 同时存在时，`_applyFreshnessGuard` 覆盖为 `STALE_RUN`（`_exitCodeFor` reasonCode 优先 ⇒ 3）。

### 3.2 同名任务与 check 来源

| 来源 | check 名 | 挂在哪个 SHA | 是否必需 |
|---|---|---|---|
| merge-gate workflow 的 job（job id `failure-set-diff`，无 job 级 `name:`） | `failure-set-diff` | 触发它的 workflow_run run 的 API `head_sha`（默认分支 tip）——如 `161113983709` 在 `fe2fe77e`，但同 run 判的是 `ddb40635` | **否**（不在 required contexts） |
| merge-gate 步骤 API 写回 | `merge-gate / failure-set-diff` | 被判 run 的 `head_sha`（日志 `HEAD_SHA`）——`161113200082`→`1c5a3481`、`161108132605`→`950fb31e`、`161114249973`→`ddb40635`、`161141328639`→`fe2fe77e` | **是**（`app_id=15368`，branch protection context 精确匹配） |
| CI run 的 `actions/runs/{id}/jobs` 列表 | `merge-gate / failure-set-diff`（API check 也会出现在 CI run job 列表里，如 #332 的 `161113200082`） | CI run 的 head_sha | 否（工具按 `GATE_JOB_NAME` 剔除，不作为 CI job 评估） |

**按目标 head_sha 取最新有效尝试**：
- `1c5a3481`：必需的 `merge-gate / failure-set-diff` 仅 `161113200082`（attempt 1）。
- `950fb31e`：必需 check 仅 `161108132605`；同名 job check 3 个（`161074211097`/`161107811940`/`161112811066`）均非必需，且分别来自 #992/#993/#994；按目标 SHA 的最新有效必需 check 仍是 `161108132605`。
- `ddb40635`：必需 check `161114249973`；`fe2fe77e` 上另有 `failure-set-diff` job check（来自判 `ddb40635` 的 #995），**不得**当成本 SHA 的必需检查结果。
- `fe2fe77e`：必需 check 仅 `161141328639`（attempt 1）；同名 job check 有 `161113983709`（#995）与 `161140934253`（#996），均非必需；最新有效尝试为 #996 对应 job check。
- 同 SHA 重跑：`merge-gate` 通过 `concurrency` 组按 `head_sha` 取消旧尝试；新尝试写回的新 check run 的 `created_at` 更晚，成为最新结果（不复用旧结果）。已核查一个历史 rerun 实例：`270ea4bc…` 的 CI run `50589704066` attempt 2 于 `08:43:34Z` 完成，其必需 check `156143327729` 于 `08:44:16Z` 写入（`CI_SURFACE_CHANGED` failure）；检查列表仅此一条必需 check。

### 3.3 异常 / 失败分类（有证据才定因）

| 类别 | 审计 run 中的实例 | 判定 |
|---|---|---|
| **真实失败集合差** | ① `950fb31e` CI #1026：基线 `e3729816` 0 失败 → 本 run 1 失败（`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id` setup Timeout >600s），gate exit 1 `NEW_FAILURES`；② `#332` PR `52096348659`：基线（950fb31e）1 失败 → PR 0 失败，gate exit 5 `NEEDS_REVIEW`（净丢失 1）；③ 当前候选 `fe2fe77e`：基线 1 失败 → PR 1 失败（新失败 `test_同摘要并发确认幂等不重复`；净新增 1 / 净丢失 1），exit 1 `NEW_FAILURES` | 均为**真实差集**（工具按设计判定）：①③ 独立失败阻断；② 需人工确认，后经 admin 合入（`enforce_admins=false`） |
| **工件丢失 / 日志损坏** | 审计的 9 job × 关键 run 日志均可取（`gh api .../jobs/{id}/logs` 实际下载校验）；未观察到 404/截断；gate 自指 job 不拉日志（已知 BlobNotFound 路径被 `_withoutGateOwnJob` 前置剔除）。离线构造缺收尾汇总行 / 汇总数不符 / 日志拉取 RuntimeError ⇒ 判不可用并暴露原因 | 未发现工件丢失；损坏/拉取失败路径 fail-closed（退出码 2） |
| **回写异常** | 所有审计 run 的 merge-gate 均记录了 `gh api -X POST ... check-runs` 返回的 check id/URL；`gh api` 无 `|| true` 且处于 `bash -e`，写回失败会令 job failure；工具侧报告渲染/标题文件写入失败退出 3 | 未观察到写回异常；机制上可见且 fail-closed |
| **取消** | `ddb40635` CI #1028 全 9 job cancelled（被 `fe2fe77e` push 的 `ci.yml` concurrency 取消）；其 merge-gate #995：tool exit 3 `STALE_RUN`（main head 已是 `fe2fe77e`）+ core exit 1（核心 job 未跑完），check `161114249973` failure | 归类为**取消**（非真实业务失败）；同样阻断/不判通过 |
| **归属错误** | merge-gate run API `head_sha` = 默认分支 tip（#995/#996 = `fe2fe77e`），job check `failure-set-diff` 挂在该 tip 上；必需 check 按 `HEAD_SHA` 挂在被判 run 的 SHA。审计目标 run 的必需 check `head_sha` 全部正确（§2/§3.2） | 未发现必需 check 归属错误；已在 §3.2 固化取用口径（只取 `merge-gate / failure-set-diff` 且按 check `head_sha`） |
| **历史外部异常** | `e3729816` #985 exit 6 `CI_SURFACE_CHANGED`（未归因 CI 文件 `backend/alembic/versions/0233_v152_int02_semantic.py`、`backend/app/tests/_testapp.py`） | 历史 main 直推异常（与总控 §5 记载一致）；当前候选的判定单独进行，不沿用其结论 |
| **日志 404 兜底** | 审计 run 未出现 CI job 日志 404；**已知 404 实例**：API 写回的必需 check 作为伪 job 出现在 `actions/runs/{id}/jobs`（id=`161113200082`）时，`actions/jobs/161113200082/logs` 实测返回 404 `Not Found`；工具在拉日志前按 `GATE_JOB_NAME` 剔除，不会触发（离线 4c 已验证拉取失败路径）。拉取失败/超时（实测本机网络对 3MB 日志曾触发 `gh` 300s 超时）⇒ `ci_failure_set` 退出 3 fail-closed；可改用 check 摘要与执行链接（`commits/{sha}/check-runs`、`check-runs/{id}`）核对 | 404/超时处理 fail-closed；摘要/执行链接备用查证方式已记录 |

## 4. T04 · 重建差集（同一 attempt、工作流同参数）

### 4.1 同一尝试收齐 9 个 CI job 结果

| run | event/attempt | frontend | unit 0..3 | integration 0..3 | 结论 |
|---|---|---|---|---|---|
| `52096348659`（#332 PR） | pull_request / 1 | success | 4× success | 4× success | CI success；失败集合 0 |
| `52092428476`（950fb31e main push） | push / 1 | success | 4× success | shard 2 **failure**；0/1/3 success | CI failure；失败 1（timeout ERROR） |
| `52104759364`（ddb40635 main push） | push / 1 | cancelled | 4× cancelled | 4× cancelled | CI cancelled；失败集合不可用 |
| `52104800025`（fe2fe77e main push） | push / 1 | success | 4× success | shard 0 **failure**；1/2/3 success | CI failure；失败 1（并发断言） |
| `52065082852`（e3729816 main push） | push / 1 | success | 4× success | 4× success | CI success；失败集合 0 |
| `52079339291` / `52079448025` / `52080013521`（#329–#331） | pull_request / 1 | success | 4× success | 4× success | CI success；失败集合 0 |

- 未混用重跑（所有上述 run 均 `run_attempt=1`，9 个 job 全为完成态，除 `ddb40635` 被取消）。
- 覆盖等价：各 run 的 CI job 名集合均为 9 个（工具剔除自指 job `merge-gate / failure-set-diff` 后；被取消的 run 同样 9 个名，只是不可用）。

### 4.2 两个既有工具的独立复跑结果

| 工具 / run 对 | 命令参数（同 workflow） | 退出码 | 关键输出 |
|---|---|---:|---|
| `ci_failure_set`：base `52092428476` / PR `52096348659`（#332） | `--repo sunql/QA --base-run ... --pr-run ... --gate-title-file /tmp/r12_title_332.txt` | **5** | `结论：不可合并（NEEDS_REVIEW）`；基线失败 1 / PR 失败 0；净新增 0 / 净丢失 1；原因「净丢失失败用例 1 条 ⇒ 须人工确认不是『把失败藏起来了』」；清单 `app/tests/integration/test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`；逐 job 全部可用（基线 9 + PR 9）；**与 check `161113200082` 完全一致** |
| `check_core_test_set`：run `52096348659` | `--repo sunql/QA --run 52096348659 --core-set .github/ci-core-test-set.json` | **0** | 9 job 全 success；核心套件声明 51 个；`结果：OK` |
| `ci_failure_set`：base `52092428476` / PR `52104800025`（fe2fe77e） | 同参数 | 本地未完成（网络超时 exit 3）；同输入工作流记录 **1** | **工作流同输入记录**（check `161141328639`）：`结论：不可合并（NEW_FAILURES）`；基线失败 1 / PR 失败 1；净新增 1（`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`）/ 净丢失 1（`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`）；核心 OK。本地复跑首次因 `gh api` 300s 超时返回 3（见 §0 E10），未用本地失败替代工作流结论 |
| `ci_failure_set`：base `52092428476` / PR `52104759364`（ddb40635） | 同参数 | **3** | `结论：不可合并（STALE_RUN）`；基线失败 1 / PR 失败 0；净新增 0 / 净丢失 1；原因「PR run `52104759364` 跑的是 ddb40635…，而分支 main 当前 head 已是 fe2fe77e ⇒ run 已过期」；PR 侧 9 job 全部 cancelled/不可用；**与 check `161114249973` 完全一致** |
| `check_core_test_set`：run `52104800025` | 同参数 | **0** | 核心 job 全 success；integration shard 0 failure 但失败文件不在 51 个核心套件内；`结果：OK` |

> `ci_failure_set` 的 workflow 侧输出另见 check 摘要：`161108132605`（950fb31e，exit 1）、`161113200082`（#332，exit 5）、`161114249973`（ddb40635，exit 3）、`161141328639`（fe2fe77e，exit 1）、`161007793446`（e3729816，exit 6）、`161064132823`/`161061333676`/`161073017744`（#329–#331，exit 0）。

### 4.3 核心缺失与改名

- 两次核心检查独立复跑（#332 / 最终候选）均 `exit 0 OK`：定义中的 9 个 job 全部出现在 CI run；核心 job（frontend + unit 0..3）conclusion ∈ {success, failure}；`coreIntegrationTests` 51 个文件逐个 `is_file()` 校验通过（无缺失/改名）；除闸门自指 job 外无未分类额外 job。
- 基线核心节点：`baseline.csv` 667 行 core-node 的 51 个 suite 与 `.github/ci-core-test-set.json` 51 项一一对应（无孤立 / 越界）；无重命名。独立 `gen_baseline.py` 重算结果见 §6.4。

## 5. T05 · 回归反例（离线构造，真实判定代码）

脚本：`evidence/t05_counterexamples.py`；输出：`evidence/t05_output.txt`；执行：`backend/.venv/bin/python evidence/t05_counterexamples.py` ⇒ **exit 0，`OVERALL: PASS`**。

| # | 场景 | 构造 | 期望 | 实测 |
|---|---|---|---|---|
| 1 | 完整零新增 | base/PR 同失败集合 `{A,B}`（unit shard 0 红，收尾与标记自洽） | exit 0 `MERGEABLE` | **PASS**：exit 0，结论 MERGEABLE，净增 0/净丢 0 |
| 2 | 新增失败 | PR 多 `C` | exit 1 `NEW_FAILURES` | **PASS**：exit 1，净新增 1 |
| 3 | 缺分片 | base 有 unit shard 0+1，PR 只有 shard 0 | exit 4 `COVERAGE_MISMATCH` | **PASS**：exit 4 |
| 3b | cancelled 分片 | PR shard 1 conclusion cancelled | exit 2 `UNUSABLE_JOBS` | **PASS**：exit 2 |
| 4a | 损坏日志（无 pytest 收尾汇总行） | status=1 + FAILED 行 + 无汇总行 | exit 2 | **PASS**：exit 2，UNUSABLE_JOBS |
| 4b | 损坏日志（汇总数不符） | 汇总说 1 failed，日志 2 条 FAILED | exit 2 | **PASS**：exit 2 |
| 4c | 日志拉取失败（工件不可得） | `fetchJobLog` 抛 `RuntimeError("gh api failed: BlobNotFound")` | 不可用且原因显式含「日志拉取失败」 | **PASS**：`isUsable=False`，原因：`…（日志拉取失败：gh api failed: BlobNotFound）` |
| 5 | 旧 SHA 迟到 | 新鲜度 `isFresh=False`（分支 head 已变） | exit 3 `STALE_RUN` | **PASS**：exit 3，STALE_RUN |
| 6 | 同 SHA 重跑（闸门自指 job） | PR run 含同名 job `merge-gate / failure-set-diff`（failure），其余绿 | exit 0；剔除自指 job | **PASS**：exit 0 MERGEABLE |
| 6b | 同 SHA 重跑并发契约 | 读取 `merge-gate.yml` 的 `concurrency` | group 含 `head_sha`；`cancel-in-progress=true` | **PASS**：`{'group': 'merge-gate-${{ github.event.workflow_run.head_sha }}', 'cancel-in-progress': True}` |

补充证据：

- 现有关键单测 E4：**103 passed / exit 0**（覆盖 `cancelled`、缺标记、汇总不一致、信号杀死、标记族/分片错配、多标记、外部 job 自指剔除、真实嵌套网关、退出码 0–6、stale run、`check_core_test_set` absolute 模式等）。
- 扩展守卫单测 E5：**191 passed / exit 0**（`test_ci_merge_gate_workflow.py`、`test_ci_head.py`、`test_ci_main_tip.py`、`test_ci_main_tip_note.py`、`test_ci_flakes.py`、`test_ci_report.py`、`test_ci_surface_reverse.py`、`test_ci_surface_frontend_reverse.py`、`test_ci_shard.py`、`test_ci_gh.py`；98.83s）。
- 写回失败可见性：`merge-gate.yml` L348–L352 的 `gh api -X POST` 无 `|| true`，步骤在默认 `bash -e` 下失败即 job failure；工具侧 `_printReport` 渲染异常、`_writeGateTitle` 写失败均返回 3（已由现单测覆盖：`test_main_returns_three_when_report_rendering_fails`、`test_main_returns_three_when_the_title_file_cannot_be_written`）。
- 旧结果不覆盖新结果：`merge-gate` 并发组按 `head_sha` + `cancel-in-progress=true`；新触发取消未完成旧尝试；不同 SHA 的 check 各自挂在对应 `head_sha`；同 SHA 新 check run 的 `created_at` 晚于旧 check（真实 rerun 实例 `270ea4bc` / run `50589704066` attempt 2 ⇒ check `156143327729` 08:44:16Z）。

**修改结论**：未复现判定/归属缺陷 ⇒ **未修改任何脚本、阈值、门禁逻辑，未新增/修改测试文件**。

## 6. T06 · 冻结基线

### 6.1 基线差异证明

见 `baseline-diff.md`（第 12–15 次重算链、各包新增测试清单、0 轮转证明、前端 vs 后端分界）。**无变化 ⇒ 不再空重算**。

### 6.2 独立重算输出

```text
collect-only: 667 tests collected in 4.89s                                          # COLLECT_EXIT=0
gen_baseline: unit files: 708 per shard: {0: 160, 1: 189, 2: 181, 3: 178}            # GEN_EXIT=0
              integration files: 564 per shard: {0: 141, 1: 141, 2: 141, 3: 141}
              core suites: 51 core nodes: 667
              rows written: 1435 → /tmp/r12_baseline.csv
diff -u baseline.csv /tmp/r12_baseline.csv: 0 字节                                          # DIFF_EXIT=0
```

独立重算结果 1435 行 = `job` 9 + `core-suite` 51 + `core-node` 667 + `unit-file` 708，与仓库 `baseline.csv` **逐字节一致**（`diff` 0 字节、退出码 0）⇒ 无变化，不再空重算。完整输出见 `evidence/baseline-gen.txt`。

## 7. T07 · 复核候选（最终候选 = `fe2fe77e`）

- **最终候选定义**：全部 20 包已合入 main，当前 HEAD = origin/main = `fe2fe77e`（第 15 次重算）。
- **运行现状（实测）**：
  - CI run `52104800025`（#1029），attempt 1（唯一），conclusion `failure`；失败：`Backend / integration shard 0` → `test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`（`assert [201, 409] in ([200, 201], [200, 200])`；`1 failed, 1433 passed, 17 skipped, 1 warning in 2832.21s`）。
  - 独立门禁 run `52113265838`（#996）→ 必需 check `161141328639` = failure（exit 1 `NEW_FAILURES`，净新增 1 / 净丢失 1）。
  - 核心检查 `core_check_exit_code=0`（该失败文件不在 51 个核心集成套件；核心 job 均完成）。
  - 不存在其他 attempt / 其他候选 SHA；**未触发新远端运行（无授权）**。
- **三轮要求**：未满足（只有 1 轮，且该轮必需检查失败）。**失败或未查明的必需检查阻止签收** ⇒ 当前候选**不予签收**；历史异常（#332 合入时 exit 5；e3729816 #985 exit 6）与当前候选分开判定，不互相沿用。
- **分支保护配置**：可读（`evidence/branch-protection-main.json`），无需交仓库管理员。
- **待跑项 / 复跑条件**：
  1. 由 C3/ONT-09（#324）定位并修复 `test_同摘要并发确认幂等不重复` 的并发失败（或由责任人出具书面裁决；R12 不改阈值/不删用例）；产生新 SHA；
  2. B5 主责、D 核发布条件：在**同一冻结 SHA** 上执行 3 轮完整 CI + 独立检查（每轮 9 个 job 完整、attempt 可核查、必需 check 结果可查）；
  3. 若修复新增 `integration/test_*.py` ⇒ 合并后按纪律一次重算 `baseline.csv` 并复核 0 轮转/差异证明。

## 8. 回退与未实测项

- 回退/移交见 `rollback.md`（无脚本差异；保留原严格门禁与失败证据；冻结清单 F1–F4）。
- **未实测项**：最终候选三轮完整运行与转绿（外部授权 + 上游修复后方可执行）；真实浏览器/业务联验不在 R12 范围（由 R18/D 总控）——本单**不代签 G1–G5**。
