# Q4-B01 · verification

> 每条结论标注**来源**（run id / job id / check id / 文件:行号 / 命令 + 退出码）。
> 证据脱敏：只出现仓库名 `sunql/QA`、分支名、SHA、run/check/job id 与公开 URL；
> **不记录任何口令、令牌、请求头**（闸门日志中的 `GH_TOKEN: ***` 已被 GitHub 掩码）。
> 库口令仅以「已配置」表述，**不复述**。

## 0. 复现用环境变量（不复述口令）

```
TEST_DATABASE_URL=postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_q4b01
TEST_DATABASE_URL=postgresql+asyncpg://<user>:<pw>@localhost:5435/qa_metadata_test   # 一次性隔离实例
TEST_NEO4J_URI=bolt://<user>:<pw>@localhost:7688
MILVUS_URI=http://localhost:19530   MILVUS_TEST_DB_NAME=qa_ci
MINIO_ENDPOINT=127.0.0.1:9000
QA_TEST_PG_RESET=selective|full
```

## 1. 复测总表（本包实跑）

| # | 范围 | 命令 | 退出码 | 结果 |
|---|---|---|---|---|
| 1 | 工作区基线 | `git status --short` / `git rev-parse HEAD` / `git log -1` | 0 | 干净；HEAD `d9d1ffcd`（= origin/main） |
| 2 | `test_b03_pg_reset.py`（隔离守卫，本包专用库） | `QA_TEST_PG_RESET=selective .venv/bin/python -m pytest app/tests/integration/test_b03_pg_reset.py -q -p no:randomly`（`TEST_DATABASE_URL=…5434/qa_metadata_test_q4b01`） | **1** | **24 passed / 1 failed**（唯一失败 = `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 的**库名前置断言** `assert current_database() == "qa_metadata_test"`，实得 `qa_metadata_test_q4b01`；见 §6 说明） |
| 3 | `test_b03_pg_reset.py`（隔离守卫，**规范库名**） | 同上，`TEST_DATABASE_URL=…5435/qa_metadata_test` | **0** | **25 passed**（与 `.github/workflows/ci.yml` 注释所载「25 passed（干净库、规范库名 `qa_metadata_test`）」一致） |
| 4 | `test_v15_ops_02_health_api.py` 整文件（selective） | `… -m pytest app/tests/integration/test_v15_ops_02_health_api.py -v -p no:randomly --durations=10`（5434 / q4b01） | **0** | **25 passed, 2 warnings in 21.30s** |
| 5 | 同文件 full 模式对照 | 同上，`QA_TEST_PG_RESET=full`，5435 | **0** | **25 passed in 32.66s** |
| 6 | 同文件 selective 模式对照 | 同上，`QA_TEST_PG_RESET=selective`，5435 | **0** | **25 passed in 25.36s** |
| 7 | 清理耗时 + 残留对照 | `/tmp/q4b01_cleanup_timing.py`（`_pg_support._truncateAll` × 3 + `EXISTS` 批查） | 0 | full **431.9ms** / selective **9.1ms**（首次 166.2ms）；残留非空表 **0 / 186**（两模式同） |
| 8 | **真实超时反例** | `/tmp/q4b01_negative_timeout.py`（真实 `ACCESS EXCLUSIVE` 锁 + 真实 `runProbes`） | 0 | `document_queue` / `background_task` ⇒ `status=abnormal`、**`detail='探测超时'`**、`latencyMs=5013/5010`；`postgresql` / `migration` 仍 `normal` ⇒ **断言 PASS** |
| 9 | CI 相关面只读复算 | `/tmp/q4b01_ci_surface.py`（`ci_gh.fetchNetChangedFiles` + `ci_surface.detectCiSurfaceChanges`） | 0 | 见 §5 |
| 10 | 分片归属复算 | `find app/tests/integration -name 'test_*.py' -print0 \| sort -z` + 下标 mod 4 | 0 | shard0=144 / shard1=144 / shard2=143 / shard3=143；`test_v15_ops_02_health_api.py` 第 548 项 ⇒ **shard 3** |

## 2. 整轮 CI 与独立门禁（结论：CI 通过；门禁 exit 5 属「净丢失」，已由本包给出人工确认材料）

### 2.1 main push（合并后 main 运行）

| 项 | 值 | 来源 |
|---|---|---|
| run | `52864739358`（event=push, head=`79c0e598`, created 2026-12-30T23:46:24Z, completed 2026-12-31T00:47:26Z, conclusion=**success**） | `gh run view 52864739358 --json ...` |
| Frontend / typecheck + coverage | success（23:46:31→00:03:40，17m09s），job `163654943756` | `gh run view --json jobs` |
| Backend / unit shard 0 | success（22m48s），job `163654943571` | 同上 |
| Backend / unit shard 1 | success（21m46s），job `163654943658` | 同上 |
| Backend / unit shard 2 | success（24m07s），job `163654943210` | 同上 |
| Backend / unit shard 3 | success（24m36s），job `163654943480` | 同上 |
| Backend / integration shard 0 | success（45m18s），job `163654943549` | 同上 |
| Backend / integration shard 1 | success（1h00m54s），job `163654943606` | 同上 |
| Backend / integration shard 2 | success（38m51s），job `163654943728` | 同上 |
| **Backend / integration shard 3** | **success（48m11s）**，job `163654943779` | 同上 |
| **9/9 判定** | ✅ 全部 `success` | 同上 |

**run 结论为 success，但 `jobs` 里还有一个 `merge-gate / failure-set-diff`（job `163684396306`）= failure。**
原因：`.github/workflows/merge-gate.yml` 由 `workflow_run: [CI] completed` 触发，GitHub 会把该 job
挂到**触发它的那轮 CI run** 的 job 列表（该文件第 49 行的注释明写了此行为）；
其 `workflow_name` 仍是 `CI`、`run_id` 仍是 `52864739358`（`gh api repos/sunql/QA/actions/jobs/163684396306`）。
⇒ **「9/9 全绿」指的是 9 个 CI 作业；闸门是第 10 个、且是判据本身，必须单独读。**

### 2.2 独立 merge-gate workflow run

| 项 | 值 |
|---|---|
| run | `52873339164`（workflow `merge-gate`，created 2026-12-31T00:47:29Z，conclusion=**failure**） |
| job | `163683985523`（`failure-set-diff`）= failure |
| 日志 | `judged_kind=main push` / `tool_exit_code=5` / `core_check_exit_code=0` / `gate_title=退出码 5（净丢失失败用例非空）⇒ 须人工确认不是把失败藏起来了` |

### 2.3 闸门报告全文要点（check-run `163684396306`）

```
结论：不可合并（NEEDS_REVIEW）
基线 run 52700568955（head b8979ad2f3b8…）：失败 1 条
PR    run 52864739358（head 79c0e598b98a…）：失败 0 条
净新增 0 条 / 净丢失 1 条
原因：净丢失失败用例 1 条 ⇒ 须人工确认不是「把失败藏起来了」
提示：两次 run 跑的 CI 相关面不同、但归因不到本 PR：['.github/workflows/ci.yml',
      'backend/alembic/versions/0235_business_object_release_publication.py']
核心测试集合检查（run 52864739358）：核心 job 全 success；核心集成套件：声明 51 个文件；结果：OK
```

**人工确认材料（本包提供，回应 exit 5 的「须确认不是把失败藏起来了」）**：

| 质疑 | 证据 | 结论 |
|---|---|---|
| 那条「消失」的失败是真的修好了吗？ | 基线 `52700568955` shard 3：`FAILED …test_backlog_and_expired_lease_are_located_without_reclaiming - AssertionError: assert '积压' in (('探测超时'))`，同 job 有 **9** 条 `probe … timed out after 5.0s` | 红是真的红 |
| 修复后同一用例通过了吗？ | `52864739358` shard 3：`1373 passed, 9 skipped, 44 warnings`，`timed out after` 行数 = **0** | 绿是真的绿 |
| 是不是把用例删了/藏了？ | 制品 `qa-perf-integration-52864739358-1-3` 的 `phases.jsonl` **逐相**记录该用例 setup/call/teardown 全 `passed`；该分片 `files.txt`（143 行）**含** `app/tests/integration/test_v15_ops_02_health_api.py`（第 137 行） | 用例**仍在分片内并被执行**，未删未藏 |
| 用例总数/跳过数变了吗？ | 基线 `1 failed, 1372 passed, 9 skipped`（合计 1373）→ 修复后 `1373 passed, 9 skipped`（合计 1373），**skipped 恒为 9** | 没有新增 skip、没有减用例 |
| 有没有被 `--deselect` / 改 collect 藏掉？ | #403 对 `.github/workflows/ci.yml` 的改动**只有** `QA_TEST_PG_RESET: selective` 环境变量（`git diff b8979ad2 79c0e598 -- .github/workflows/ci.yml`）；对 `backend/app/tests/` 的改动**只有** `test_b01_publish_responsibility_regression.py` | 无采集面裁剪 |
| 核心集合是否被缩小？ | 闸门报告「核心集成套件：声明 51 个文件 … 结果：OK」；`.github/ci-core-test-set.json` 本包**未改** | 核心集合未缩小 |

⇒ **exit 5 的「净丢失」= 修复前那一轮真实失败的用例在修复后通过了**，属于闸门设计上的
「须人工确认不是把失败藏起来」条款。本包给出上表六项证据。**最终放行裁决仍属人工/D09 职责，本包不代签。**

### 2.4 PR #403 侧的 CI 与闸门

| 项 | 值 |
|---|---|
| PR run | `52788060042`（event=pull_request, head=`dba1b06a`, **attempt 2**, created 2026-12-30T16:08:00Z, conclusion=**success**） |
| `Backend / integration shard 3` | job `163438943864`，**success**；`Shard 3: 143 test files` → `1373 passed, 9 skipped, 45 warnings in 3794.97s (1:03:14)` |
| PR head 上的闸门三轮 | ① `163437039399` **exit 1**（净新增 1 = `test_ontology_api.py::testCreateClassAutoSyncsEmbedding`；净丢失 1 = ops02 backlog）→ ② `163478984557` **exit 1**（同上）→ ③ `163479583431` **exit 5**（净新增 **0** / 净丢失 **1**） |
| 结论 | 按 NAV-R02 §4.6 的口径：**只认最后一次 attempt 完成之后的那一轮** ⇒ PR head 的最终闸门结论 = **exit 5**，且 exit 1 里那条净新增已在最终轮消失 |

## 3. 分片 3 的实证（任务书 §2 步骤 1 的核心问题）

### 3.1 分片归属复算（与 CI 同口径）

```
$ find app/tests/integration -name 'test_*.py' -print0 | LC_ALL=C sort > /tmp/integ_files.txt
$ wc -l < /tmp/integ_files.txt                      → 574
$ awk 'NR%4==1{a++} …' /tmp/integ_files.txt        → shard0=144 shard1=144 shard2=143 shard3=143
$ grep -n "test_v15_ops_02_health_api.py" /tmp/integ_files.txt
548:app/tests/integration/test_v15_ops_02_health_api.py     # 1-based 行号 ⇒ 0-based 下标 547
547 mod 4 = 3                                            ⇒ shard 3
```

CI 日志逐字印证：`Backend / integration shard 3 … Shard 3: 143 test files`（run `52864739358`，job `163654943779`）。
⇒ **复算与 CI 的分片文件数（144/144/143/143）逐字一致**，复算口径正确。

### 3.2 运行日志中的实证行（该用例的 pytest 结果）

**（a）CI 制品（main push run `52864739358`、attempt 1、shard 3）**
制品 `qa-perf-integration-52864739358-1-3` → `79c0e598b98a…/52864739358/1/3/phases.jsonl` **第 3715–3717 行**：

```
{"kind": "phase", "file": "backend/app/tests/integration/test_v15_ops_02_health_api.py",
 "test": "backend/app/tests/integration/test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming",
 "case": "6fba04f3c8c09ab7ff0f", "phase": "setup",   "outcome": "passed", "seconds": 0.339672, …}
{… "phase": "call",     "outcome": "passed", "seconds": 0.972639, …}
{… "phase": "teardown", "outcome": "passed", "seconds": 0.011563, …}
```

同制品的 `files.txt`（该分片文件清单，143 行）**第 137 行** = `app/tests/integration/test_v15_ops_02_health_api.py`。

**（b）CI 制品（PR run `52788060042`、attempt 2、shard 3）**
制品 `qa-perf-integration-52788060042-2-3` → `…/52788060042/2/3/phases.jsonl`：

```
… "test": "…::test_backlog_and_expired_lease_are_located_without_reclaiming",
    "phase": "setup",   "outcome": "passed", "seconds": 0.506156
… "phase": "call",     "outcome": "passed", "seconds": 2.058795
… "phase": "teardown", "outcome": "passed", "seconds": 0.015384
```

同制品 `files.txt`（143 行）第 137 行同样含该文件。

**（c）CI 日志的通过计数**
- `Backend / integration shard 3 … 1373 passed, 9 skipped, 44 warnings in 2697.59s (0:44:57)`（run `52864739358`）
- `Backend / integration shard 3 … 1373 passed, 9 skipped, 45 warnings in 3794.97s (1:03:14)`（run `52788060042` attempt 2）

**（d）本地逐用例结果行（本包实跑，5434 / `qa_metadata_test_q4b01`，selective，退出码 0）**

```
app/tests/integration/test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming PASSED [ 52%]
…
======================= 25 passed, 2 warnings in 21.30s ========================
```

### 3.3 红的那一轮的对照（失败行原文）

run `52700568955`、job `163098699080`（`Backend / integration shard 3`，head `b8979ad2`）：

```
2026-12-30T08:32:27Z  app/tests/integration/test_v15_ops_02_health_api.py:413: AssertionError
2026-12-30T08:32:27Z  >       assert "积压" in (queue["detail"] or "")
2026-12-30T08:32:27Z  E       AssertionError: assert '积压' in (('探测超时'))
2026-12-30T08:32:27Z  WARNING  app.services.ops_health.probes:probes.py:88 probe postgresql timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe llm timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe external_datasource timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe embedding timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe document_queue timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe index_latency timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe background_task timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe backup timed out after 5.0s
2026-12-30T08:32:27Z  WARNING  … probe migration timed out after 5.0s
2026-12-30T08:32:35Z  FAILED app/tests/integration/test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming
                      - AssertionError: assert '积压' in (('探测超时'))
2026-12-30T08:32:35Z  1 failed, 1372 passed, 9 skipped, 44 warnings in 4802.00s (1:20:01)
```

修复后同一 job：`timed out after` 出现 **0** 次（`gh run view --job 163654943779 --log | grep -c "timed out after"` → `0`；基线同一命令 → `9`）。

## 4. NAV-R02 U1～U7 刷新（退出码 + 候选检查记录）

刷新口径：NAV-R02（2026-12-28）取证窗口为 2026-12-27T17:15Z～2026-12-28T02:00Z；本节按 2026-12-31 的**最新状态**刷新。

| # | NAV-R02 原文未决项 | 2026-12-31 状态 | 依据 | 归属 |
|---|---|---|---|---|
| **U1** | #349 的 `app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution` 在 CI 里 gaierror（可复现 2/2） | **候选侧闭合**：#349 **MERGED**（`95414789`，merged 2026-12-28T14:43:23Z）；该用例当前落在 **integration shard 0**（清单第 353 项，0-based 352 ⇒ 352 mod 4 = 0），run `52864739358` 的 `Backend / integration shard 0`（job `163654943549`）= success、**失败 0 条** ⇒ **未复现**；本轮 9 个 job 失败集合为空 | `gh pr view 349`；`gh run view --job 163654943549 --log` | 已闭合（待 D09 归档确认） |
| **U2** | #349 与最新 main 冲突（`mergeable=CONFLICTING`） | **闭合**：#349 已合并，冲突状态不再存在 | `gh pr view 349 --json state,mergedAt` | 已闭合 |
| **U3** | #349 修红后仍会撞 exit 6（4 个 seed 脚本属 CI 表面） | **闭合**：#349 头提交 `95414789` 上的闸门 check `161804101468` = **exit 6**（CI 表面差异）⇒ 已按 NAV-R02 §2.1 的口径走「书面裁决 + 有权限账号显式合并」，#349 现为 **MERGED** | `gh api repos/sunql/QA/commits/95414789/check-runs?per_page=100&filter=all` | 已闭合 |
| **U4** | #350 闸门尚未产出（CI 在跑），预计 exit 6 | **闭合**：#350 **MERGED**（`4f8b63eb`，merged 2026-12-28T09:06:14Z） | `gh pr view 350` | 已闭合 |
| **U5** | #351 闸门尚未产出，预计 exit 6（PR 自改 Playwright 配置） | **闭合**：#351 **MERGED**（`c978c25e`，merged 2026-12-28T02:30:49Z） | `gh pr view 351` | 已闭合 |
| **U6** | main push run `52199672196`（`7a2be183`）未跑完 ⇒ #350 的基线无法前移 | **闭合**：当前 main 最新 push run = `52864739358`（head `79c0e598`）**success**；且其 9 个 job 全绿 ⇒ 可作下一 PR 的基线 | `gh run list --workflow=ci.yml --branch=main` | 已闭合 |
| **U7** | `NO_BASELINE_KIND`（workflow 直设 `code=3`）从未被触发，缺线上样本 | **仍未触发**：近 5 轮 main push 的闸门退出码 = **6 / 6 / 6 / 1 / 5**，**无 exit 3**（`163092430454`=6、`162748446711`=6、`162604268172`=6、`163138934919`=1、`163684396306`=5） | `gh api .../commits/<sha>/check-runs?filter=all` 取 `output.title` | **仍未决**（工具线；若将来动工具必须先补这两个夹具） |

### 4.1 候选检查记录（刷新后的候选矩阵）

| 候选 | SHA | 9 项 CI | 闸门 check | 闸门结论 | 放行意见 |
|---|---|---|---|---|---|
| **PR #403** | head `dba1b06a` | ✅ 9/9 success（run `52788060042` attempt 2） | `163479583431` | **exit 5**（净新增 0 / 净丢失 1） | 已合并（`79c0e598`）；exit 5 的人工确认材料见 §2.3（**本包不代签**） |
| **main（合并后）** | `79c0e598` | ✅ 9/9 success（run `52864739358`） | `163684396306`（另见独立 run `52873339164` 的 job `163683985523`） | **exit 5**（净丢失 1 = ops02 backlog 用例） | 同上；**净丢失是修复生效的结果**，材料齐备待人工裁决 |
| **main（修复前）** | `b8979ad2` | ❌ 8/9（`Backend / integration shard 3` = failure，job `163098699080`） | `163138934919` | **exit 1**（净新增 1 = ops02 backlog 用例） | 历史红，已被 #403 根治 |
| **下一 PR 的基线 run** | `52864739358`（head `79c0e598`） | ✅ 9/9 success | — | 预计 **不触发 exit 6**（A 腿命中集合 = ∅，见 §5.2） | 待实际 PR 派发后复核 |

## 5. CI 基线重算的必要性判断

### 5.1 属于「CI 相关面」的文件（判据：`backend/app/utils/ci_surface.py::_CI_SURFACE_PATTERNS`）

| 文件 | 命中规则 | 为什么算 CI 面 |
|---|---|---|
| `.github/workflows/ci.yml` | `^\.github/workflows/` | 改它就能改「跑什么、怎么跑」⇒ 失败集合不可比 |
| `backend/alembic/versions/0235_business_object_release_publication.py` | 迁移脚本本体规则（`backend/app/utils/ci_surface.py:341` 起） | `alembic upgrade head` 会执行每个 revision 的 `upgrade()` ⇒ 库结构变了 ⇒ 失败集合不可比 |

### 5.2 为什么本轮会出现 exit 6 提示、以及下一 PR 会不会再出现

**只读复算（用工具自身函数，与闸门报告逐字一致）**：

```
$ .venv/bin/python /tmp/q4b01_ci_surface.py
### 当前闸门：base=b8979ad2(基线run 52700568955) → M_T=79c0e598
    净变更文件数 = 44
    CI 相关面命中 = ['.github/workflows/ci.yml',
                      'backend/alembic/versions/0235_business_object_release_publication.py']
    ⇒ exit 6 触发 = 是
### 下一 PR：base=79c0e598(基线run 52864739358) → M_T=d9d1ffcd(main tip)
    净变更文件数 = 1
    CI 相关面命中 = []
    ⇒ exit 6 触发 = 否
```

**结论 1（与任务书背景的假设不同，需更正）**：**「下一 PR 会因 CI 面变更判 exit 6 ⇒ 必须重算 CI 基线」不成立。**
exit 6 的 A 腿是「**基线 run 的 head → PR 事件派发时 main 的 tip**」的净变更。
本轮闸门之所以命中，是因为它的基线 run 还是**修复前**的 `52700568955`（head `b8979ad2`）；
一旦基线 run 前移到 `52864739358`（head `79c0e598`），A 腿只剩 1 个非 CI 面文件 ⇒ **命中集合 = ∅**。
闸门自己的标题即写明处置：「等含该改动的 main push run 完成后重跑本 PR」——
`52864739358` 正是那个 run。⇒ **不需要为此重算 CI 基线。**

### 5.3 但 `baseline.csv` 确实另有陈旧（与 exit 6 无关，且**重算仍然必要**）

| 维度 | 基线记录 | 当前 HEAD（`d9d1ffcd`） | 偏差 |
|---|---|---|---|
| integration 文件数 | 口径基点 `f2e45d72` 时 **567** | **574**（+7） | index-mod-4 **轮转** |
| `core-suite` 行（51） | 记录的分片号 | 用当前口径复算 | **46/51 不一致** |
| `core-node` 行（676） | 记录的分片号 | 用当前口径复算 | **630/676 不一致** |
| `unit-file` 行（709） | 709 个 unit 文件 | 当前 **715** 个 | **缺 6 个**：`test_business_object_publish.py`、`test_business_object_responsibility.py`、`test_ci_gate_title.py`、`test_v10_a03_fusion_runner_fix.py`、`test_v10_b02_identity_and_rules.py`、`test_v152_a02_formal_plan.py` |
| `job` 行（9） | Frontend 40min / unit 90min ×4 / integration 120min ×4 | `.github/workflows/ci.yml:30/64/238` = 40 / 90 / 120 | ✅ 一致 |
| unit 分片归属（709 行） | 路径哈希 | 用 `assignShard` 复算 | ✅ **0 条不一致**（哈希口径不轮转） |

**复现命令**（本包口径，可被复核）：

```
# core-suite / core-node 的分片复算
find app/tests/integration -name 'test_*.py' -print0 | LC_ALL=C sort > /tmp/integ_files.txt
# 对每行 node 取其文件在列表中的 0-based 下标 % 4
# unit-file 的分片复算
backend/.venv/bin/python -c "from app.utils.ci_shard import assignShard; print(assignShard('<相对 app/tests/unit 的路径>', 4))"
```

**重算该怎么做（交批次末基线包，本包不动表）**：

1. 在**候选 commit**（B04 锁定的 K）上跑
   `Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py <repoRoot> <out.csv> <collect-out>`；
2. `<collect-out>` = 该 commit 上 `pytest --collect-only` 的输出（`core-node` 行的来源）；
3. 提交信息沿用「第十八次重算 CI 基线（…：+N integration / +M unit / 轮转说明）」的口径；
4. **判据文件 `.github/ci-core-test-set.json` 本包不得改** —— 按批次末由基线包统一入集（与本包任务书的边界一致）。

## 6. 隔离守卫复测的失败项说明（诚实记录，不掩盖）

`test_b03_pg_reset.py::test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 在本包**专用库**
（`qa_metadata_test_q4b01`）上失败，原因是该用例自身写死了库名：

```
app/tests/integration/test_b03_pg_reset.py:231
E  - qa_metadata_test
E  + qa_metadata_test_q4b01
E  AssertionError
```

该断言是**用例的前置条件**（“即使 engine.url 库名合法，连接后实际 `current_database()` 不符也必须零清理”），
其**被测行为**（实际库名不符 ⇒ 零清理）位于该断言之后的伪连接段。
本包专用库带 `_q4b01` 后缀 ⇒ 前置条件不成立 ⇒ 用例提前失败。

⇒ 为复现 CI 的**规范库名**口径，另起一次性隔离实例（`localhost:5435/qa_metadata_test`）重跑同一文件：
**25 passed**（退出码 0）。两层结果都记录在 §1（#2 为 24 passed/1 failed，#3 为 25 passed）。
**这不是产品缺陷，也不是 #403 引入的回归。**

## 7. 未决 / 缺口

| 编号 | 内容 | 责任 |
|---|---|---|
| 缺口 #23 | merge-gate exit 5（净丢失 1 条）的**最终人工裁决**（本包只提供六项确认材料，**不代签**） | 主控 / D09 |
| 缺口 #24 | `baseline.csv` 陈旧（46/51 + 630/676 分片列不符、缺 6 个 unit 文件）⇒ 需在批次末**第十八次重算** | 基线包（B04 锁 K 后） |
| 缺口 #25 | `main` tip `d9d1ffcd` **无对应的 CI run**（`gh api .../commits/d9d1ffcd/check-runs?filter=all` 返回空；`gh run list --workflow=ci.yml --branch=main` 最新仍是 `52864739358`）⇒ main tip 当前**没有 CI 证据** | 主控（确认是派发未触发还是尚未入队） |
| NAV-R02 U7 | `NO_BASELINE_KIND` 仍无线上样本 | 工具线（不属本包范围） |
| 缺口 #26 | 本包本地 Python 为 **3.12**，CI 为 **3.13**（`pymilvus` 的 `setuptools<81` 约束在两侧均生效）；本地结论与 CI 结论一致，但**版本差异未消除** | 记录项 |

## 8. 脱敏声明

本文只含仓库名 `sunql/QA`、分支名、SHA、run / check / job id 与公开 URL；
数据库口令、Neo4j 口令、令牌**均未写入**（复现用环境变量段用 `<user>:<pw>` 占位）。
闸门日志中的 `GH_TOKEN: ***` 由 GitHub 自身掩码。
