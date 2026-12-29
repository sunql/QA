# B03 · CI 与 Merge Gate 独立复核 — design

## 1. 目标与边界

- 只读 GitHub/CI 事实；不自动合并、不改分支保护、不推生产、不新建门禁体系。
- 修复真实门禁缺陷而非绕过；沿用现有 required check 与失败集合对差判据。
- K 未冻结：本轮只做 G380 排查、门禁根因分类、影响测试表、R18 G1 证据整理与三次完整 CI 计划；**不伪造三次 CI**。
- 性能（R20）由 B05、业务路径（L1/L2/L3）由 D 线负责，本包只引用/交叉标注。

## 2. 门禁机制复核（独立验证）

### 2.1 退出码语义（线索 1 独立验证）

来源：`backend/app/utils/ci_failure_set.py` 模块 docstring + `_exitCodeFor()` + workflow 核心集合覆盖逻辑。

| 退出码 | 语义 | 代码位置 |
|---|---|---|
| 0 | 净新增 0 且所有 job 可用且覆盖等价且 CI 面未变 ⇒ 可合并 | `_exitCodeFor` |
| 1 | 净新增失败用例非空 ⇒ 不可合并 | `_exitCodeFor`（unusable 空时） |
| 2 | 存在不可用 job（cancelled/skipped/缺完成标记/无汇总行/汇总行不一致等）⇒ 复跑后对差 | `_exitCodeFor` |
| 3 | 运行错误 / STALE_RUN / 基线不可信 / 参数非法 / 白名单读不到 | `_exitCodeFor` + `_runMain` |
| 4 | 两次 run 的 job 覆盖不等价 ⇒ 对差不成立 | `_REASON_COVERAGE` |
| 5 | 净丢失失败用例非空 ⇒ 人工确认 | `_REASON_NEEDS_REVIEW` |
| 6 | 两次 run 的 CI 相关面不同（归因到 PR / 归因不到 PR / 判不出来）⇒ 人工确认或等基线前进 | `_REASON_CI_SURFACE` |

补充（workflow 层）：工具退出码 0 但核心测试集合检查 `CORE_CODE != 0` 时，最终 `code` 被覆盖为 `CORE_CODE`（`.github/workflows/merge-gate.yml`）。**结论：退出码语义与线索一致。**

### 2.2 exit 6 的成因拆分（线索 2 独立验证）

代码：`ci_surface._buildSurface`（`A ∪ P` 交集 CI 面清单）、`_ciSurfaceReason`（措辞）、`_applyCiSurfaceGuard`（guard）。

1. **归因到本 PR**：`P`（PR 自己改的文件）∩ CI 面清单非空 → reason 写「PR 改动了 CI 相关面」，须人工裁决。
2. **归因不到本 PR**：`A`（main 推进）∩ 清单非空且 `P` 无命中 → reason 写「两次 run 跑的 CI 相关面不同、但归因不到本 PR」；真实处置是**等含该改动的 main push run 跑完**（新基线），单纯推新 commit / rebase **不会**改变基线。
3. **判不出来**：`surface.error != None`（清单拉取失败）→ 同样 exit 6（原因不同，保守拦下）。

实测对照：

- PR #380 的 exit 6 属于 **①归因到本 PR**（两个新增 playwright config），**不是**归因不到本 PR 的假拦；同时报告里也列出了 `A` 的未归因 CI 文件（0234 迁移、v13-d01-before.playwright.config.ts）。
- PR #370（新增 0234 迁移）与 PR #372（新增 v13-d01-before.playwright.config.ts）的 gate 同样是归因到本 PR 的 exit 6（检查标题均为通用文案）。
- PR #371 的 gate 首轮不是 exit 6，而是 **exit 2 UNUSABLE_JOBS**（见 §2.4）。

**结论：线索 2 成立，但需补充第三种子情形（判不出来）与本次实测归类。**

### 2.3 分片/门禁时序（线索 3 独立验证）

实测证据（PR #371，head `58cabaab`）：

1. CI run `52473898287` attempt 1：07:34:19Z 启动，unit shard 2 / unit shard 3 在 09:04:44Z 被取消（90 分钟超时）→ run `conclusion=cancelled`；
2. `workflow_run` completed 触发 gate run `52487441384` attempt 1；等待步骤后于 09:30:22Z 得到 `tool_exit_code=2`，check `162390879699` 结论 `UNUSABLE_JOBS`（"Backend / unit shard 2 / unit shard 3 结论为 cancelled"），核心集合检查同时 FAILED；
3. PR CI 重跑 attempt 2（09:37:29Z 启动，10:55:29Z 全部 success）；
4. **未**自动产生新的 gate run；11:07:49Z 人工/外部触发 gate run `52487441384` attempt 2，`tool_exit_code=0`、`core_check_exit_code=0`，check `162445191264` 于 11:08:47Z success。

另：main push run `52507795261`（`187ca568`）的 `Backend / unit shard 2` 于 13:32:29Z 达到 90 分钟超时被标 cancelled → gate check `162526376233` 13:33:25Z 结论 exit 2 `UNUSABLE_JOBS`。

**结论：线索 3 成立。准确表述：CI run 因分片超时/取消而 completed（或结论未收敛）时 gate 会按不可用 job 判 exit 2；CI 重跑后需显式重跑 gate run（`gh run rerun <gate run id>`）才能刷新必需 check。**

### 2.4 concurrency cancel-in-progress 与基线滞后（线索 4 独立验证）

- `.github/workflows/ci.yml`：`concurrency.group = ci-${{ github.workflow }}-${{ github.ref }}` + `cancel-in-progress: true`。
- main 近期 push run（`artifacts/main-push-ci-runs-recent.json`）：
  - `09:36:03Z` `457b687b` → cancelled
  - `10:02:55Z` `694b8d00` → cancelled
  - `10:48:32Z` `0d3bf8e5` → cancelled
  - `11:09:15Z` `928dff6b` → cancelled
  - `11:09:31Z` `187ca568` → cancelled（13:32:29Z，因 unit shard 2 超时）
  - 最近一次**成功完成**的 main push run 停留在 `04:05:02Z` 的 `52445936498`（head `d9f5f8f1`，05:32:07Z success）
  - 下一次 main push run 是 `13:59:02Z` 的 `52536092597`（`d3d6731a`）
- ⇒ PR #380 的基线是 `52445936498`（`d9f5f8f1`），而 PR run 的 main 侧底座 `M_T=187ca568`，中间确有 main 的 CI 面推进（`0234` 迁移、`v13-d01-before.playwright.config.ts`）⇒ 这解释了报告里的「归因不到本 PR」提示与「基线 ≠ main 侧底座」提示。
- **影响**：基线停滞期间，凡是 main 侧推进含 CI 面文件的 PR 都会命中 exit 6；若 PR 自己没改 CI 面则是「归因不到本 PR」假拦，单纯推新 commit/复跑无法消除，必须等新 main push run 完成成为基线。

**结论：线索 4 成立。**

### 2.5 CI 相关面清单（线索 5 独立验证）

来源：`backend/app/utils/ci_surface.py::_CI_SURFACE_PATTERNS`：

- `.github/workflows/`、`.github/scripts/`、`.github/actions/`、`.github/CODEOWNERS`、`.github/ci-known-flaky-tests.json`、`.github/ci-core-test-set.json`
- 任意深度 `conftest.py` / `pytest.ini` / `setup.cfg` / `tox.ini` / `pyproject.toml`
- 后端 CI 工具模块 `backend/app/utils/ci_*.py`（含 shard/failure_set/text/gh/surface/head/pytest_log/judge/report/flakes/conftest_chain）、`backend/app/utils/__init__.py`
- `backend/alembic/versions/[^/]+\.py`、`backend/alembic/env.py`、`backend/alembic.ini`
- `backend/uv.lock`、`backend/uv.toml`、`uv.toml`、`backend/.python-version`、`backend/.env*`
- `docker/docker-compose*.y*ml`、测试支撑 `_pg_support` 等、seed 脚本、包 `__init__.py` 链、`.pyc`/`__pycache__`、`.so/.pyd` 遮蔽
- 前端：`frontend/package*.json|npm-shrinkwrap.json|pnpm*`、任意深度 `*.config.[\w.]+`、`tsconfig*.json`、`setup*.ts/js`、`vitest.workspace/projects.*`、`*.tsbuildinfo`、`.npmrc`、`.env*`
- CI 守卫用例 `backend/app/tests/**/test_ci_*.py`、`_ci_*_support.py`、两个非 `test_ci_` 守卫文件、变异取证脚本族

**结论：线索 5 成立；实际路径与清单比线索列举更广（如 `.github/scripts/`、`backend/app/utils/ci_*.py`、守卫用例与替身）。**

## 3. 失败根因分类表（独立归因）

| # | 对象 / run | 现象 | 根因分类 | 是否代码失败 | 处置 / 结果 |
|---|---|---|---|---|---|
| 1 | PR #380 CI run `52521029781` | 9/9 job success，core OK | 无失败 | 否 | 代码/单测/覆盖率全部通过 |
| 2 | PR #380 gate check `162540925618` | exit 6，通用标题；归因到本 PR 的两个 playwright config | **检查关联（CI 相关面策略命中）** | 否（未改能压掉 FAILED 行的文件；两个 config 不参与 CI） | 13:58:55Z 人工裁决评论 + 13:59:00Z admin bypass 合并；**GitHub 必需 check 结论仍为 failure** |
| 3 | PR #380 旧 head `a958bb12` gate check `162503783664` | exit 3 STALE_RUN | **取消（concurrency）+ 已过期** | 否 | 新 commit `588a7360` 12:30:51Z 推送取消旧 run `52519845168`；门禁按规则拒判旧 run |
| 4 | PR #380 旧 gate run `52521090671` | 等待 job 收敛 23 分钟后才判 | 环境（API 收敛延迟） | 否 | 工具正确判 STALE_RUN(3) |
| 5 | main push run `52507795261`（`187ca568`） | gate check `162526376233` exit 2 UNUSABLE_JOBS | **超时→job cancelled**（unit shard 2 90m 上限） | 否 | 主分支 run 因超时未完成，被取消 job 失败集合不可信 ⇒ 需复跑 |
| 6 | PR #371 CI run `52473898287` attempt 1 | cancelled；gate check `162390879699` exit 2 UNUSABLE_JOBS | **超时→job cancelled**（unit shard 2/3 90m 上限） | 否 | CI rerun attempt 2 success（10:55:29Z）；gate 手动 rerun attempt 2 → success（11:08:47Z） |
| 7 | PR #370 gate | exit 6（新增 0234 迁移） | 检查关联（CI 面：迁移脚本） | 否 | 人工裁决路径；已合并 |
| 8 | PR #372 gate | exit 6（新增 playwright config） | 检查关联（CI 面：任意 depth `*.config.*`） | 否 | 人工裁决路径；已合并 |
| 9 | PR #369 / #374 / #371（attempt 2） | gate success（净新增 0） | 无 | 否 | — |
| 10 | main push run `52536092597`（`d3d6731a`） | 合并后 main CI | — | — | **结果见 verification.md §2** |

## 4. 真实门禁缺陷与最小修复

### 4.1 判定为真实缺陷（保留并完成上一位实现）

1. **失败路径 check 标题丢失归因路径**（呈现层缺陷）：
   - 实测：PR #380、#370、#372 的必需 check 标题都是通用文案，exit 6 的「归因到本 PR / 归因不到本 PR」在 UI 上不可分辨，且报告对「归因不到本 PR」仍输出「推一个新 commit」这一无效处置（基线未前进时推 commit/rebase 不改变 `A`，下次仍 exit 6）。
   - 修复：
     - `ci_report.gateFailureTitle()`：按退出码给出固定标题；exit 6 按 `attributedToPr`（True/False/None）分别写明「归因到本 PR ⇒ 须人工裁决 / 归因不到本 PR ⇒ 等 main push run 完成后重跑 / 判不出来 ⇒ 保守拦下」；**失败标题绝不出现正向「可合并」**（exit 1 的「不可合并」除外）。
     - 新增 `backend/app/tests/unit/test_ci_gate_title.py`（13 条守卫，含参数化 5）。
     - `ci_report.mainSideCiSurfaceNote()`：归因不到本 PR 时的正确处置说明。
     - `ci_failure_set._gateTitle()`：失败路径也返回标题（原先 `code != 0 → None`）。
     - `ci_failure_set._reportNotes()`：仅在 CI 面守卫**实际阻断（exit 6）**时才给 exit 6 专属处置（`--allow-ci-changes` 豁免或 exit 1/3 时不再写「同样的 exit 6」）；归因不到本 PR 时只给正确处置，不再同时给矛盾的「推一个新 commit」。
     - `ci_failure_set._reportAndFinish()`：失败路径标题文件写失败时保留原失败码（1/2/4/5/6），不改成 3；成功路径写不出标题仍 fail-closed 返回 3。
     - 笔记 `mainSideCiSurfaceNote()` 精简为 124 字符（< 200 截断上限）；workflow 清掉陈旧 `/tmp/gate_title.txt` 且仅在实际运行工具的分支记录 `TOOL_CODE`。
     - 守卫用例补强：workflow 顺序不变量（`TOOL_CODE` 早于 `code="${CORE_CODE}"`）与布尔结构（`|| … -ne 0`）、exit 6 未知分支、exit 1–5 标题、`--allow-ci-changes` 不出现退出 6 提示。
     - `.github/workflows/merge-gate.yml`：新增 `TOOL_CODE`（在核心集合覆盖 `code` 之前记录工具退出码）；标题文件读取改为按「`conclusion == success` 或 `TOOL_CODE != 0`」采用，**核心集合失败时仍不得采用工具的成功标题**。
     - `.github/CODEOWNERS`：把新守卫用例 `test_ci_gate_title.py` 加入授权面（`test_ci_*` 守卫与 CI 相关面同族；首轮验收失败的 2 条即为漏登）。
   - 不改变任何 PASS/FAIL 判据、不降低断言、不放宽 `--allow-ci-changes` 禁止（workflow 守卫 `test_merge_gate_never_passes_allow_ci_changes` 等仍全绿）。

### 4.2 已确认但**不在本包最小修复范围**的根因（上报，不静默绕过）

1. `ci.yml` 的 `concurrency: cancel-in-progress: true` 会取消上一轮 main push run ⇒ 一旦连续推 main，基线长期停留在旧 run ⇒ PR 的 exit 6「归因不到本 PR」假拦。建议后续单独评估是否对 main push 改为不取消（或改为按 SHA 分组）；本包不改 concurrency（属 CI 策略/成本面，且会改变 CI 运行面）。
2. unit shard 90 分钟超时导致 job `cancelled` ⇒ UNUSABLE_JOBS / 需重跑；本包不改超时阈值（不降门禁，只记录）。
3. `workflow_run` 不会因 CI rerun 再次触发 gate ⇒ 必须显式 rerun gate run（操作注意点，写入证据与计划）。
4. CI 相关面清单把不参与 CI 的 playwright 取景配置也纳入 ⇒ 触发人工裁决；为 fail-closed 方向，本包不放宽清单。

### 4.3 回退设计

修复集中在 4 个文件、3 个代码文件 + 1 个测试文件，可单独 revert（见 `rollback.md`）。

## 5. 影响测试表

见 `impact-test-matrix.md`（#333–#342、#369–#374、#380、#381）。

## 6. R18 G1 证据

- 11 项原编号（INT-07 `G1.md`：J01–J08 + X01–X03）逐项映射见 `verification.md` §4；J04/J07/J08 沿用未决/保守隔离状态，不代签。
- 性能归 B05，业务路径归 D 线，本包不重复认领。

## 7. K 冻结后同 SHA 三次完整 CI 执行计划

前置：K 冻结（固定 SHA、镜像、配置、测试数据快照；确认无在途代码变更）。执行纪律：

1. **固定引用**：为候选 SHA 建只读标签/分支（如 `candidate/k-v1`）指向该 SHA，不再推新 commit；记录 `git rev-parse`。
2. **三次独立运行**：按顺序触发 `gh workflow run ci.yml --ref <candidate-ref>`（ci.yml 支持 `workflow_dispatch`），每次等该 run 完成后再触发下一次（避免同 ref `cancel-in-progress` 互相取消）。若候选以 PR 形式运行，则在同一 head SHA 上以 PR 事件 run 为准；注意每个 run 记录 `runId`、`run_attempt`、`event`、`head_sha`、`workflow=CI`、`created_at/run_started_at/updated_at`、`conclusion`、每个 job 的 `conclusion`、日志 URL。
3. **计入规则**：仅当 `head_sha == K SHA`、`conclusion == success`、9 个 job 全部 `completed/success`（无 cancelled/skipped）且核心测试集合检查通过时计数；取消/跳过/异 SHA/失败不计数并重跑补足。
4. **必需检查**：`merge-gate / failure-set-diff` 仅在 `pull_request` 或 `push main` 事件跑；若 K 候选通过 PR 触发，CI 完成后若 gate 为 `UNUSABLE_JOBS`（超时/cancelled）或需要刷新，按证据中的结论 `gh run rerun <gate-run-id>` 重跑 gate run（不是重跑 CI）；若以 `workflow_dispatch` 计三次 CI，则 gate 必需检查单独按既有 PR 流程取得，不把 `workflow_dispatch` 伪装成必需 check。
5. **产出**：`artifacts/k-candidate-ci-runs.csv`（3 行：runId/SHA/workflow/event/时间/结论/日志链接/计入与否）+ 原始 API JSON + 每 job 结论；任一变更重锁 SHA 重跑。
6. **不执行**：K 未冻结，本轮不触发任何三次完整 CI（当前未 push 生产、未开 PR、未改保护）。
