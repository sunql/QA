# B03 · CI 与 Merge Gate 独立复核 — summary

- **任务**：W0 · B03（交付关口 G380 / R18.G1）
- **日期**：2026-12-29（UTC）
- **分支 / 基线**：`feat/b03-ci-gate-review` / `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（已合入 #380 的 main）
- **提交**：见 §7（fix commit + 证据 commit）；**未开 PR、未合并、未改分支保护、未推生产**
- **证据目录**：`Harness/changes/2026-12-29-v1-b03-ci-gate/`（六项齐全：baseline / design / tasks / verification / rollback / summary；附 `impact-test-matrix.md` 与 `artifacts/`）

## 1. 核心结论

1. **G380**：条件②真实合并、④#375–379 无遗留独有变更 **满足**；条件①最新必需检查按字面 **不满足**（`merge-gate / failure-set-diff` check `162540925618` = failure，exit 6 **归因到本 PR** 的两个 playwright config；13:58:55Z 人工裁决评论，13:59:00Z admin bypass 合并，GitHub check 仍 failure）；条件③ 合并后 main CI：`success`（CI run `52536092597` 9/9 job success，15:35:49Z；由它触发的 main push gate `52554008696` exit 6 归因不到本 PR 假拦）；条件⑤ main push gate：`52554008696`/check `162604268172` = failure exit 6（`CI_SURFACE_CHANGED` 归因不到本 PR；基线 d9f5f8f1 滞后，非代码失败）。⇒ **G380 不得记为无条件全绿**，需维护者确认是否承认人工裁决豁免。
2. **门禁失败根因**（详见 `design.md` §3）：PR #380 CI 9/9 success（非代码失败）；必需 check 失败是 **CI 相关面策略命中**（两个取景专用 playwright config，CI 不执行 playwright）+ **人工裁决**；另确认 **超时/取消→UNUSABLE_JOBS**（PR #371、main `187ca568`）与 **concurrency cancel-in-progress→基线滞后→归因不到本 PR 假拦**（main 多轮 push 被取消，基线停在 `d9f5f8f1`）。
3. **5 条线索独立验证**：全部成立；补充 exit 6 第三种子情形（`surface.error` 判不出来）；#380 实测归类为**归因到本 PR**（不是归因不到）。
4. **真实门禁缺陷修复（最小、可回退）**：失败路径 check 标题丢失归因路径 + 归因不到本 PR 的错误处置提示（推新 commit 无效）。
   - `ci_report.py`：`gateFailureTitle`（exit 6 分归因到本 PR / 归因不到 / 判不出来）、`mainSideCiSurfaceNote`、`_GATE_FAILURE_TITLES`；
   - `ci_failure_set.py`：失败路径也生成标题；`_ciSurfaceAttribution`；`_reportNotes` 仅在 CI 面守卫实际阻断时给 exit 6 专属处置并按归因二选一；失败路径标题文件写失败保留原失败码；
   - `.github/workflows/merge-gate.yml`：记录 `TOOL_CODE`（仅工具实际运行分支）；清掉陈旧标题文件；工具失败时采用工具失败标题（成功标题仍仅 `conclusion=success` 采用，核心集合失败不采用成功标题）；
   - `.github/CODEOWNERS`：登记新守卫用例 `test_ci_gate_title.py @sunql`；
   - 新增 `backend/app/tests/unit/test_ci_gate_title.py`（13 条守卫，含参数化 5）。
   - **判定语义未改**（display-only），未降覆盖率/安全断言。
5. **影响测试表**：18 个 PR（#333–342、#369–374、#380、#381）全部落在既有 job，无新增门槛；详见 `impact-test-matrix.md`。
6. **R18 G1 11 项 + J04/J07/J08**：沿用原清单四态（8 通过 / 0 阻断 / 3 待验），证据索引 `artifacts/g1-evidence-index.csv`；J04 策略未裁、J07 治理角色不存在、J08 存量口径未决 ⇒ 维持待验/保守隔离，**不代签**；性能归 B05、业务路径归 D 线。
7. **K 冻结后三次完整 CI**：**NOT_RUN**（K 未冻结）；执行计划见 `design.md` §7 + 模板 `artifacts/k-candidate-ci-runs.template.csv`；不伪造 run ID/计数。

## 2. 逐项验收登记（任务书 §6 模板）

| 验收项 | 实测值/结果 | 证据路径 | 状态 |
|---|---|---|---|
| 重新拉取 #380 head/main SHA/必需检查/run | head `588a7360`；main `d3d6731a`；必需 check `merge-gate / failure-set-diff`；PR CI `52521029781`、gate run `52535676237`/check `162540925618` | `baseline.md` §1；`artifacts/pr380*.json` | PASS（事实已核） |
| 失败归因（代码/超时/取消/环境/检查关联） | #380 检查关联（CI 面）+ 人工裁决；#371/#main `187ca568` 超时/取消→exit 2；旧 head stale exit 3 | `design.md` §3；`artifacts/*check*.json` | PASS（归因完成） |
| G380 逐条件 | ①未满足（check failure，人工裁决+bypass）；②满足；③CI 全绿（9/9 success）；main push gate 另计 exit 6 假拦；④满足；⑤main push gate `52554008696`/check `162604268172` = failure exit 6（归因不到本 PR；基线 d9f5f8f1 滞后） | `verification.md` §1–§2 | **FAIL/待确认**（①字面不满足） |
| 5 条线索独立验证 | 全部成立（exit 码 / exit 6 成因 / UNUSABLE 时序 / concurrency 基线 / CI 面清单） | `design.md` §2 | PASS |
| #375–379 无遗留独有变更 | 5 PR 全部文件与 origin/main 零差异 | `baseline.md` §1.5 | PASS |
| 影响测试表 | #333–342、#369–374、#380、#381 共 18 PR | `impact-test-matrix.md` | PASS |
| 门禁真实缺陷修复 | 4 代码/工作流文件 + CODEOWNERS + 新守卫用例；行为仅呈现层 | `design.md` §4；`artifacts/fix.diff` | PASS（可回退） |
| 本地单测/守卫 | 目标 7 套件 148 passed；首轮全量 754 passed/2 failed（缺 CODEOWNERS）→ 补后全量 756 passed/1 skipped（exit 0）；评审补强后定向 164 passed、最终全量 763 passed/1 skipped（exit 0） | `verification.md` §3；`artifacts/pytest-*.log` | PASS |
| R18 G1 11 项 + J04/J07/J08 | 8 通过/0 阻断/3 待验；J04/J07/J08 专项表 + 未签 | `verification.md` §4；`artifacts/g1-evidence-index.csv` | PASS（证据索引）；G1 整体 **阻断/待验** |
| K 同 SHA 三次完整 CI | NOT_RUN（K 未冻结；计划已交） | `design.md` §7 | NOT_RUN |
| 交付六项 + 提交推送 | 六项齐全；分支已提交并推送（`git push -u origin feat/b03-ci-gate-review`） | 本目录；`summary.md` §7 | PASS |

## 3. 本地验证摘要

- 接手时 `test_ci_gate_title.py`：4 passed / 2 failed（workflow 未接通）→ 补完实现后 **148 passed**（7 个相关套件）。
- 首轮全量 26 个 CI 套件：**754 passed / 2 failed / 1 skipped**；两失败均为 `test_ci_codeowners.py`（新守卫用例未入 CODEOWNERS）⇒ 补 `.github/CODEOWNERS` 后全量复跑 **756 passed / 1 skipped / exit 0**（370.14s）；最终提交代码全量复跑 **763 passed / 1 skipped / exit 0**（362.94s）。
- 评审补强后（MEDIUM/LOW 修复）定向 8 套件：164 passed（80.95s，exit 0）；静态：`ruff check` 通过、新增测试 `ruff format`、`bash -n` 对 merge-gate 两个脚本 exit 0、标题采用条件真值表验证通过（success 采用 / core 红且 tool 0 不采用 / tool 失败采用）。
- 测试库：`qa_metadata_test_b03_ci@127.0.0.1:5434`（自建；未触碰 5433）；全程单 pytest 互斥锁。

## 4. 未修复但已上报的根因（不在最小修复范围）

1. `ci.yml` main push `cancel-in-progress: true` 导致基线滞后（clue 4）；建议后续评估 main push 不取消或按 SHA 分组。
2. unit shard 90 分钟超时导致 cancelled → UNUSABLE（PR #371、main `187ca568`）；不改门槛。
3. `workflow_run` 不因 CI rerun 自动重触发 gate（需 `gh run rerun <gate run id>`）；属操作注意点。
4. CI 相关面清单纳入不参与 CI 的 playwright 取景 config ⇒ 需人工裁决（fail-closed 方向）；不放宽清单。

## 5. 阻塞 / 待下游

- **K 冻结**（A/B/C/D 各线技术项 + D01 环境）→ 之后按 `design.md` §7 跑同 SHA 三次完整 CI；任一代码/配置变更需重锁 SHA/重跑。
- **G380 必需检查字面条件**：需维护者确认人工裁决 + admin bypass 是否视作通过，或按替代 PR 流程取得 check success。
- **R18.G1 阻断项**：三轮同 SHA CI（B03 待 K）、R20 12 份记录（B05）、恢复窗口（发布/运维）、业务签认与 J04/J07/J08 裁决（D 线/业务/安全）；本包不代签。
- **L1/L2/L3** 业务路径与 G2–G5 归 D 线；性能归 B05。

## 6. 回退

见 `rollback.md`：仅需 revert fix commit（4 文件+CODEOWNERS+测试）或删除证据目录；无迁移/密钥/分支保护改动。

## 7. 提交记录

- fix commit：`d245dc9fb550e93b5b23a992116f878d1171d3c9`（`fix(ci-gate): 失败路径 check 标题区分归因路径并补齐守卫`）
- docs/evidence commit：本证据目录提交（`docs(b03): CI 与 Merge Gate 独立复核证据（G380/门禁修复/G1）`）
- branch：`feat/b03-ci-gate-review` → `git push -u origin feat/b03-ci-gate-review`；未开 PR、未合并。
