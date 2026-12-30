# B03 · CI 与 Merge Gate 独立复核 — verification

- **复核时间**：2026-12-29（UTC）
- **复核对象**：main `d3d6731a` / PR #380 head `588a7360` / 门禁工具 `ci_failure_set`、`ci_report`、`ci_surface`、`ci_judge`、`ci_gh` / `.github/workflows/{ci,merge-gate}.yml`
- **命令来源**：全部 GitHub 查询为只读 `gh api` / `gh pr view`；原始 JSON 见 `artifacts/`；未改分支保护、未合并、未推生产。

## 1. G380 逐条件结论

| 条件（总控 §2 / B03 任务书 §3） | 实测值 | 结论 |
|---|---|---|
| ① 最新 #380 必需检查通过 | PR head `588a7360` 最新 CI run `52521029781` 9/9 job success；但唯一必需 check `merge-gate / failure-set-diff`（check run `162540925618`）= **failure**，工具 `tool_exit_code=6`、`core_check_exit_code=0`，原因 `CI_SURFACE_CHANGED` **归因到本 PR**（新增两个 playwright config）；13:58:55Z PR 评论记录「人工确认通过」（逐条核实未改 CI 行为），13:59:00Z 由 admin 合并（`enforce_admins=false`；分支保护 required check 仍记录 failure） | **未满足（GitHub 必需 check 非 success）**；仅有人工裁决记录，是否接受为「通过」需维护者确认 |
| ② 真实合并 | PR #380 `state=MERGED`，`merged_at=2026-12-29T13:59:00Z`，merge commit `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（= main） | **满足** |
| ③ 合并后 main 完整 CI 绿 | run `52536092597`（push/main/`d3d6731a`）：**completed 15:35:49Z，conclusion=success，9/9 job success**。但由它触发的 main push merge-gate run `52554008696`/check `162604268172` 于 15:37:05Z = **failure**（exit 6，`CI_SURFACE_CHANGED`，**归因不到本 PR**，基线 `d9f5f8f1` 滞后，非代码失败） | **满足（CI workflow 全绿）**；main push gate 另计假拦（见 §2） |
| ④ #375–#379 无遗留独有变更 | 5 个 closed PR 的 changed files 与 `origin/main`（`d3d6731a`）逐文件 `git diff --name-only` 为空（4/10/6/18/14 个文件全部一致） | **满足** |
| ⑤ 无待定误判 | #380 gate exit 6 已有人工裁决评论（13:58:55Z）；main push gate `52554008696` exit 6 已定性为「基线滞后 + 归因不到本 PR」假拦（非未知、非代码失败）；但该 check 结论仍为 failure（修复前通用标题） | **部分满足**（均已定性/裁决；结论记录仍为 failure） |

**G380 汇总结论**：条件 ②、④ 满足；条件 ③ main CI workflow 全绿（run `52536092597` 9/9 success），但其触发的 main push gate check `162604268172` exit 6 假拦；条件 ① 按字面不满足（PR required check 为 failure，虽有人工裁决与 admin bypass）；条件 ⑤ 两处 exit 6 均已定性/裁决。**在条件①未转为 success 或维护者明确承认人工裁决豁免前，G380 不得记为全绿。**

## 2. 合并后 main CI（run `52536092597`）

- 触发：`push` / `main` / `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`，`run_attempt=1`，`created_at=2026-12-29T13:59:02Z`
- **最终结果**：**completed 15:35:49Z，`conclusion=success`，9 个 job 全部 success**（原始：`artifacts/main-ci-run-52536092597-final.json`、`artifacts/main-ci-run-52536092597-jobs-final.json`）：
  - Frontend 14:14:05Z；unit shard 0/1/2/3 = 14:44:07/15:11:16/14:49:19/14:28:33Z；integration shard 0/1/2/3 = 15:13:36/15:00:38/15:04:39/15:35:49Z
  - 注：integration 分片 timeout 为 120 分钟（unit 90 分钟）；shard 3 约 96m40s 完成，未超时。
- **合并后 main push gate（由 main CI 完成触发）**：
  - run `52554008696`（created 15:35:52Z，completed 15:37:08Z，conclusion=failure）；check run `162604268172`（15:37:05Z）= **failure**
  - 日志：`RUN_EVENT=push`、`RUN_BRANCH=main`、`judged_kind=main push`、`tool_exit_code=6`、`core_check_exit_code=0`
  - summary：`结论：不可合并（CI_SURFACE_CHANGED）`；基线 run `52445936498`（d9f5f8f1）失败 0；PR run `52536092597`（d3d6731a）失败 0；净新增/净丢失 0；原因「两次 run 跑的 CI 相关面不同、但归因不到本 PR」（`0234` 迁移 + `v13-d01-before/dev12/dev18-dev20` playwright configs）；标题为**修复前**通用文案「退出码 6 ⇒ 不可通过（…）」。
  - **定性**：这是 clue 4 的现场复现（`cancel-in-progress` 使基线停在 d9f5f8f1；main 推进 CI 面 ⇒ 归因不到本 PR 的假拦），非代码失败、非未知；下一个完成的主分支 push run 成为基线后即可消除。本包修复尚未合并，故此处仍是旧标题与「推一个新 commit 到 PR 分支」的旧处置文案。
  - 原始证据：`artifacts/main-push-gate-run-52554008696.json`、`...-jobs.json`、`...-check-162604268172.json`、`...log`、`artifacts/main-d3d6731a-check-runs-final.json`。

## 3. 本地验证（真实 PostgreSQL 5434 自建库；单 pytest 互斥锁）

环境：

- 测试库：`qa_metadata_test_b03_ci@127.0.0.1:5434`（`CREATE DATABASE` 自建；未触碰 5433；`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@127.0.0.1:5434/qa_metadata_test_b03_ci`）
- 锁：`python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest ...`（与其它线串行，唯一 pytest）
- Python：`.venv/bin/python` 3.12.16

| # | 命令（backend/ 下） | 结果 | 原始日志 |
|---|---|---|---|
| 1 | `pytest app/tests/unit/test_ci_gate_title.py -q`（接手时未补完 workflow） | 4 passed, 2 failed（workflow 标题采用守卫 FAIL，证明 RED） | — |
| 2 | `pytest app/tests/unit/test_ci_gate_title.py app/tests/unit/test_ci_main_tip_note.py app/tests/unit/test_ci_failure_set_surface.py app/tests/unit/test_ci_merge_gate_workflow.py app/tests/unit/test_ci_report.py app/tests/unit/test_ci_failure_set.py app/tests/unit/test_ci_failure_set_flakes.py -q`（补完实现后） | **148 passed**（67.98s），exit 0 | — |
| 3 | `pytest app/tests/unit/test_ci_*.py -q`（首轮全量，26 个 CI 套件） | 754 passed, **2 failed**, 1 skipped（359.15s），exit 1；两失败均为 `test_ci_codeowners.py`（新守卫用例 `test_ci_gate_title.py` 未入 CODEOWNERS） | `artifacts/pytest-all-ci-unit-first-run.log` |
| 4 | 修 CODEOWNERS 后 `pytest test_ci_codeowners.py test_ci_gate_title.py test_ci_merge_gate_workflow.py test_ci_main_tip_note.py test_ci_failure_set_surface.py -q` | **42 passed**（20.40s），exit 0 | — |
| 5 | `ruff check app/utils/ci_failure_set.py app/utils/ci_report.py app/tests/unit/test_ci_gate_title.py` | All checks passed（新增测试已 `ruff format`） | — |
| 6 | `pytest app/tests/unit/test_ci_*.py -q`（全量 26 套件，修 CODEOWNERS 后、评审补强前） | **756 passed, 1 skipped**（370.14s），exit 0（skipped = `test_ci_test_fixture_schema_contract.py:136` 空参数集） | `artifacts/pytest-all-ci-unit-rerun.log` |
| 7 | 评审补强后 `pytest test_ci_gate_title.py test_ci_failure_set.py test_ci_failure_set_flakes.py test_ci_failure_set_surface.py test_ci_report.py test_ci_merge_gate_workflow.py test_ci_main_tip_note.py test_ci_codeowners.py -q` | **164 passed**（80.95s），exit 0（首轮 163 passed/1 failed 是新增参数化用例自身把 exit 1「不可合并」误判成「可合并」子串；改为断言不以正向 `⇒ 可合并` 结尾后复跑全绿） | `artifacts/pytest-final-targeted.log` |
| 8 | 最终提交代码上 `pytest app/tests/unit/test_ci_*.py -q`（全量 26 套件） | **763 passed, 1 skipped**（362.94s），exit 0（skipped 同上，空参数集） | `artifacts/pytest-all-ci-unit-final.log` |

结论：接手时是真实 RED（2 条 workflow 契约失败），补完后转为 GREEN；首轮全量的 2 条失败是 **新守卫用例缺 CODEOWNERS 授权**（`test_every_ci_guard_test_has_a_codeowner`、`test_the_effective_owner_of_every_controlled_path_is_the_expected_one`），补 CODEOWNERS 条目后转绿。与门禁修复相关套件全绿；未降低任何覆盖率/安全断言。

说明（代码评审后补强）：评审发现并已修复/补测的 MEDIUM/LOW 项——① `_reportNotes` 仅在 CI 面守卫实际阻断（exit 6）时给 exit 6 专属处置（`--allow-ci-changes` / exit 1/3 不再出现「同样的 exit 6」）；② 归因不到本 PR 的报告测试改为真实 `M_T≠M_base` 且断言正确处置出现、无效「推一个新 commit 到 PR 分支」不出现；③ workflow 守卫钉住顺序（`TOOL_CODE` 早于核心集合覆盖 `code`）与布尔结构（`|| … -ne 0`）；④ 补齐 exit 6 未知（`surface.error`）与 exit 1–5 标题用例；⑤ 失败路径标题文件写入失败保留原失败码；workflow 清掉陈旧标题文件且仅在实际运行工具分支记录 `TOOL_CODE`；`mainSideCiSurfaceNote` 精简到 124 字符（< 200 截断上限）；移除未用参数 `reasonCode`。

### 3.1 全量 CI 套件复跑（最终）

- 首轮（含 codeowners 漏登）：`artifacts/pytest-all-ci-unit-first-run.log`（754 passed / 2 failed / 1 skipped，exit 1）
- CODEOWNERS 修复后全量复跑（评审补强前版本）：`artifacts/pytest-all-ci-unit-rerun.log`（**756 passed / 1 skipped / exit 0**，370.14s）
- 评审补强后（最终代码）定向 8 套件：`artifacts/pytest-final-targeted.log`（**164 passed / exit 0**，80.95s）
- 最终提交代码全量复跑：`artifacts/pytest-all-ci-unit-final.log`（**763 passed / 1 skipped / exit 0**，362.94s）

## 4. R18 G1 的 11 项与 J04/J07/J08 证据（按原清单）

原清单来源：`Harness/changes/2026-12-27-v152-int-07/G1.md` §1（J01–J08 + X01–X03，共 11 项）；明细索引：`artifacts/g1-evidence-index.csv`。
状态沿用原清单四态（通过 8 / 阻断 0 / 待验 3 / 经批准不适用 0）；**本包不代签、不把待验写为通过**。

| 编号 | 场景 | 四态 | 原证据节点（当前 main 路径已核对存在） | J04/J07/J08 专项 |
|---|---|---|---|---|
| J01 | 同名异 owner 资产键隔离 | 通过 | `backend/app/tests/integration/test_p0_09_t01_asset_key_gate.py`（11 节点） | — |
| J02 | 部分撤权四入口一致 | 通过 | `backend/app/tests/integration/test_p0_09_t02_visible_history.py`（10 节点） | — |
| J03 | 范围收窄（单步 + 多步聚合） | 通过 | `test_p0_09_v13_d07_scope.py`（2 节点）+ `test_p103_dependency_contract.py::TestJ03FingerprintNarrowing` | — |
| J04 | 制度文档失权（仅撤原件 / 数据收窄 / 下载面） | **待验** | `test_p0_09_v13_d07_doc.py`（既有 2 + 新增 3 节点，含 `test_j04_v152_*` 三条）；`Harness/changes/2026-12-27-v152-int-07/J04-decision.md` | 技术两条路径分别验证（存量历史整条隔离 / 生成面保留授权事实）；**策略选项 A/B/C 未签**（签署区留空）；`partial_isolation` 样本 #287 已留档 |
| J05 | 导出生成与交付之间撤权 | 通过 | `test_p0_09_batch1_recheck.py` + `test_p0_07_v13_d05.py::test_d05_03d` | — |
| J06 | 公共示例读写 + 复制回滚 + 并发副本 | 通过 | `test_p0_09_t03_public_example.py`（19 节点）+ `test_p0_09_batch1_recheck.py` | — |
| J07 | 无主 / 混合 / 管理员 / 治理 | **待验** | `test_session_guard_api.py` + `test_p0_09_t03_public_example.py::TestAdminUnownedAudit` + `test_v14_d06_history_ownership.py` | 「经授权治理人员」角色不存在（D-02；`test_governance_role_is_not_introduced` 固化）；沿用 `visibility.py` 保守隔离（owner IS NULL 仅 admin，可见性 fail-closed），**不自动认领/不扩权**；见 `Harness/changes/2026-12-27-v152-r14/J07-J08.md` |
| J08 | 旧消息缺依赖 / 恢复授权 / 存量无依赖历史 | **待验** | `test_p103_dependency_contract.py` + `test_p103_t02_legacy_baseline.py` + `test_v14_d06_history_ownership.py::test_d06_03/04` + `test_v15_int_07_run_visibility.py` | 存量无依赖历史口径未决（D-03/D-04）；依赖未知 ⇒ `ERROR`/`NOT_RUN` 不记零、不自动关单；保守隔离、不猜未知依赖来源；见 R14 `J07-J08.md` |
| X01 | 复制登记故障注入与并发 | 通过 | `test_p0_09_v13_d07_scope.py` + `test_p0_09_batch1_recheck.py` | — |
| X02 | 构建 PDF 后撤权再交付 | 通过 | `test_p0_09_batch1_recheck.py` + `test_p0_07_v13_d05.py::test_d05_03d` | — |
| X03 | 副本生成后再撤权（三面） | 通过 | `test_p0_09_v13_d07_scope.py` + `test_v15_int_07_run_visibility.py` | — |

G1 出口条件核对（沿用 INT-07 `G1.md` §4）：

| G1 通过条件 | 当前状态 | 说明 |
|---|---|---|
| 11 项逐项可查 | 达成 | 上表 + `artifacts/g1-evidence-index.csv` |
| 权限与数据阻断项清零 | 隔离环境先验达成；本包未新增越权 | INT-07 原 28 套件 382 passed / 2 skipped；本包 B03 不改业务代码 |
| 独立门禁 | **B03 已复核；仍有未满足项** | 必需 check `merge-gate / failure-set-diff` 在 #380 为 exit 6 人工裁决；见 §1 |
| 三轮同 SHA 完整 CI | **NOT_RUN** | K 未冻结；执行计划见 `design.md` §7（不伪造计数） |
| 迁移对账 | 本包零迁移；main 当前迁移位列到 `0234_business_object_published_release.py`（#370 合入） | INT-07 原零迁移先验；#380 未改迁移 |
| 恢复对账 | 隔离先验（INT-07 `rollback.md`）；**生产恢复演练窗口仍缺**（R18 blockers B-09） | 不把隔离证据当生产通过 |
| 生产未知项不得代签 | 达成（纪律） | 未写 0/未写已核对；不代签 |
| 业务签认 | 0（未签） | 不代签；A5 正式名册批准 0 / J04-J08 未裁 |

汇总：**G1 维持「阻断/待验，不可冻结」**（缺 K 三轮 CI、R20 12 份记录、恢复窗口、业务签认与 J04/J07/J08 裁决）；本包只提供门禁复核与证据索引。性能 12 组记录/恢复归 **B05**；L1/L2/L3 业务路径实测归 **D 线**；本包不代跑、不代签。

## 5. 独立验证的 5 条线索

| 线索 | 独立结论 | 关键证据 |
|---|---|---|
| 1 退出码语义 0/1/2/3/4/5/6 | 成立（另有 workflow 核心集合覆盖 `code` 的行为） | `design.md` §2.1，`ci_failure_set.py::_exitCodeFor` |
| 2 exit 6 两种成因（归因本 PR / 归因不到） | 成立；补充第三种子情形（判不出来）；#380 实测属于**归因到本 PR**，非「归因不到」假拦 | `design.md` §2.2；PR #380 check `162540925618` summary/reason；#370/#372 同型 |
| 3 分片未完成/取消时判 UNUSABLE_JOBS；复跑需重跑 gate run | 成立 | `design.md` §2.3；PR #371 attempt1 exit 2（`162390879699`）→ CI attempt2 success → gate attempt2 success（`162445191264`）；main `187ca568` 同型（`162526376233`） |
| 4 `ci.yml` concurrency 按 ref + cancel-in-progress ⇒ 基线滞后 | 成立 | `design.md` §2.4；`artifacts/main-push-ci-runs-recent.json`（09:36–11:09 多轮 main push 全 cancelled；最近完成基线停在 `52445936498`/`d9f5f8f1`） |
| 5 CI 相关面清单范围 | 成立，且实际清单更广 | `design.md` §2.5；`ci_surface.py::_CI_SURFACE_PATTERNS` |

## 6. 约束与纪律核对

- 未新建门禁体系；沿用既有 `merge-gate / failure-set-diff`、`check_core_test_set.py`、失败集合对差；未降覆盖率/安全断言。
- 只读 GitHub/CI：未自动合并、未改分支保护、未推生产、未开 PR。
- 未并发跑 pytest（均经 `~/.qa-tools/qa_pytest_lock.py`）；测试库为 5434 自建 `qa_metadata_test_b03_ci`，未触碰 5433。
- 同一 worktree / 同一分支完成（`.worktrees/b03` / `feat/b03-ci-gate-review`）。
- 证据在 `Harness/changes/2026-12-29-v1-b03-ci-gate/`，六项交付齐全（baseline/design/tasks/verification/rollback/summary）。
- 取消/跳过不算 PASS：本报告未将 cancelled/skipped/stale 记作通过（§1、§2、§4 均按四态/未运行标注）。
