# A02 · 基线（baseline）

> **任务包**：QA Harness 下一批收口 V1.0 · A线 · W0 · A02 融合问答真值与 40 题执行器准备
> **任务书**：`docs/1227/QA_Harness_下一批收口_V1.0/A线/A02_融合问答真值与40题执行器准备.md`
> **执行日期**：2026-12-29
> **分支 / worktree**：`feat/a02-fusion-roster-runner` · `.worktrees/a02`
> **基线 SHA**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（`origin/main` 同步点）

## 1. 实际 SHA 与环境

| 项 | 值 | 依据 |
|---|---|---|
| 基线 HEAD | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a` | `git rev-parse HEAD` |
| 分支 / worktree | `feat/a02-fusion-roster-runner` · `.worktrees/a02`（不碰主检出） | `git branch --show-current` |
| Python | 3.12（沿用 `backend/.venv`） | `.venv/bin/python --version` |
| 串行纪律 | 单 pytest 经 `~/.qa-tools/qa_pytest_lock.py` | 本包实测 |
| 数据库 | **未连接 / 未写入**（本包纯离线计划校验；不碰 5433，不建库） | 无 DB 调用 |
| 模型 | **未调用**（`plan` 子命令不调模型、不召回） | 代码审阅 + 实测 |

## 2. 输入冻结（与 R17 归档逐字一致）

| 输入 | 路径 | SHA-256 | 是否改动 |
|---|---|---|---|
| 题库（40 题） | `backend/scripts/eval/fixtures/fusion/cases.jsonl` | `0e4dcf1cee53797367b03aaf429fbd0b45a0000100807e5e27b41da80845a649` | ❌ 未改 |
| 名册（300 行） | `backend/scripts/eval/fixtures/fusion/roster.jsonl` | `287282b80175bf5a96e21ea4916425c1573b27d13c49799030b5ed0ebb4ae593` | ❌ 未改 |
| 计划（160 行） | `backend/scripts/eval/fixtures/fusion/plans.jsonl` | `f49d308d5f9e2c76b4b3b33c1f9ae67648faaebaeb5a5fc5278f25ac0ccdfce8` | ❌ 未改 |
| 检索金标 | `backend/scripts/eval/golden.json` | `58ce7af5adb1809823e1e655045f898721282cb5d332e6ca738295792ce34867` | ❌ 未改 |
| R13 获准规则登记（只读） | `Harness/changes/2026-12-27-v152-r13/approved-rules.json` | `4ca3b5abbf94608e7cdb4277afab9b8f44d16f6dcb9898851c86017878ed1702` | ❌ 未改；`rules: []` |
| R17 归档 | `Harness/changes/2026-12-27-v152-r17/` | — | ❌ 未改（只读引用） |
| int-03 `replay.sh`（历史诊断脚本） | `Harness/changes/2026-12-27-v152-int-03/artifacts/replay.sh` | — | ❌ 未改；**不作正式驱动** |

## 3. 前置状态回执（R17 归档读数）

| 项 | 状态 | 依据 |
|---|---|---|
| 8 题 × 4 组候选预跑 | 32/32 条记录（仅 **2 题** FUSION-013/014 来自正式 40 题） | R17 `scorecard.md` / `run-index.csv` |
| 正式 40 题业务批准 | **0 / 40**（`review_status=candidate`、`reviewer_ref` 空） | `cases.jsonl` / 规划干跑 |
| 正式 40×4 记录 | **0 / 160** | R17 `freeze-manifest.json` `formalRun.status=NOT_RUN` |
| 12 项口径争议 | **12 / 12 未裁定** | R17 `disputes.csv` |
| 11 个真值占位 | **11 / 11 未签** | R17 `pending-signatures.csv` |
| 015～020 锚点 | 不可核（`DOC-EVAL-002#clause-N` 不在 golden；原件无对应事实；L2 未授权） | R17 `anchors.csv` / `R17-N1` |
| 获准规则登记 | `rules: []`（无已批准已发布正式规则） | R13 `approved-rules.json` |

## 4. 接手状态：已实现（保留并复核） vs 本次补齐

### 4.1 接手时工作区已存在（保留，不推倒重来）

| 资产 | 路径 | 复核结论 |
|---|---|---|
| 名册映射 | `roster-map.csv` | 40 行；本次补齐 `citation_locator` / `question_version` 两列 |
| 争议状态表 | `disputes-status.csv` | 12 行；本次补齐 `confirm_dimensions` / `blocking_basis` 并把锚点不可核项标 `BLOCKED` |
| 占位状态表 | `placeholders-status.csv` | 11 行；全部 `BLOCKED`（锚点不可核 / 真值待业务给出） |
| O 问题追踪 | `o-issues-tracking.csv` | 23 行（O-1～O-18 + R17-N1/N2 + A02-N1/N2/N3）；本次补 `task_id` / `test_case` 列并刷新分派任务号 |
| 生成器 | `tools/build_roster_map.py` | 纯离线只读；本次扩展争议维度与名册两列 |
| 执行器 | `backend/scripts/eval/fusion/v152_formal_plan*.py`（4 文件） | 计划闸门 + 校验 + 命令 + 类型；复核通过 |
| CLI 接线 | `backend/scripts/eval/run_fusion_v15.py`（+`plan` 子命令） | 复核通过；修复 docstring 重复标题 |
| 单测 | `backend/app/tests/unit/test_v152_a02_formal_plan.py` | 本次补快照/版本/不可追溯来源 4 个用例（39 → 43 passed） |
| 干跑与反例证据 | `artifacts/dry-run/**`、`artifacts/illegal/**`、`artifacts/*console.log` | 保留原貌；本次新增 `reverify-console.log` / `pytest-a02.log` |

### 4.2 接手时尚缺（本次补齐）

| 缺口 | 处理 |
|---|---|
| Q1–Q12 只列状态，未标出「核定维度（分母/单位/时间/数据域/锚点）」与结构性阻塞依据 | `disputes-status.csv` 增加 `confirm_dimensions` / `blocking_basis`；锚点不可核项（Q1/Q9）记 `BLOCKED` |
| 名册缺 `question_version` / `citation_locator` 映射 | `roster-map.csv` 增列（来自 R17 `roster-diff.csv`，零臆造） |
| O 台账缺显式「任务 → 用例」列、部分分派仍是旧批次任务号 | `o-issues-tracking.csv` 增 `task_id` / `test_case` 列并把分派对齐 A03/B02/C03/A04/D01/D03/B04 |
| 快照 / 版本 / 不可追溯来源校验缺单测 | 新增 4 个单测（`MISSING_SNAPSHOT`、`VERSION_UNDECLARED`、`MODEL_REF_UNDECLARED`、`SOURCE_UNTRACEABLE`） |
| 缺 A03/B02/C03 交接物 | 新增 `handoff.md` |
| 缺六件套（baseline / design / tasks / verification / rollback / summary） | 本次补齐 |
| 缺显式命令 + 退出码复验记录 | 新增 `artifacts/reverify-console.log`（8 条命令逐条退出码） |
| 未提交 / 未推送 | 提交并推送分支（见 `summary.md`） |

## 5. 边界

- 本包只做**名册与真值技术侧 + 执行器计划闸门**；**不代签任何题/争议**、不裁定口径、不换题。
- 业务批准等 D01 授权申请 / D03 签认到位；此前正式口径一律 **BLOCKED**。
- 不生产写入、不碰 5433、不调用模型、不改 R17 / int-03 / R13 历史证据。
