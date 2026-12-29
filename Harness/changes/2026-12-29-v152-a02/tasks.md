# A02 · 任务清单（tasks）

> 任务号 T1–T5 与 `o-issues-tracking.csv` 的 `task_id` 列对应；T0 为交付文档。

## T0 · 基线、六件套与复验记录

| 项 | 内容 |
|---|---|
| 状态 | DONE（技术侧） |
| 动作 | 读 R17 归档；固定基线 `d3d6731a`、输入哈希；补齐 baseline/design/tasks/verification/rollback/summary + handoff |
| 产物 | `baseline.md` `design.md` `tasks.md` `verification.md` `rollback.md` `summary.md` `handoff.md`；`artifacts/reverify-console.log`；`artifacts/pytest-a02.log` |
| 验收 | 六件套齐全；命令 + 退出码 + 产物路径可复查 |

## T1 · 读 R17 台账并建立 40 题名册映射

| 项 | 内容 |
|---|---|
| 状态 | DONE（技术侧） |
| 输入 | R17 `scorecard.md`、`o-issues-ledger.csv`、`pending-signatures.md/csv`、`disputes.csv`、`anchors.csv`、`l3-handoff.csv`、`artifacts/freeze-manifest.json`；40 题 `cases.jsonl` |
| 动作 | 逐题映射：题号 / 域名 / 签核角色 / 事实来源（evidence_refs）/ 引用定位（citation_locator）/ 锚点与状态 / 规则（applicable_rules + approved_rule_code）/ 版本（snapshot/as_of/question_version）/ 身份 / 负面样例 / 期望决策与真值 / 是否占位 / 签核状态 / 争议 / 缺件 / 是否预跑 |
| 产物 | `roster-map.csv`（40 行 × 26 列）、`tools/build_roster_map.py`（可重放生成器） |
| 验收 | 40 行；`pre_run_ran=是` 仅 FUSION-013/014（2 题来自正式 40）；deny 负例 3（027/028/032）；占位 11；无缺快照 / 无缺证据（deny 题按契约不带真值/证据）；`roster-map`/`placeholders-status` 重放字节一致 |

## T2 · Q1–Q12 争议与 11 占位逐条发起业务确认

| 项 | 内容 |
|---|---|
| 状态 | 技术侧 DONE / **业务侧 BLOCKED**（未代签、未裁定） |
| 动作 | 逐条登记责任人、选项、确认维度（分母/单位/时间/数据域/真实资料锚点）、阻塞依据、关闭条件、复测条件；真实资料锚点不存在 / 不可核的记 `BLOCKED` |
| 产物 | `disputes-status.csv`（12 行：10 待业务确认 + 2 BLOCKED[Q1/Q9]）、`placeholders-status.csv`（11 行全部 BLOCKED） |
| 验收 | 12 争议全部指向责任人且 `ruling/conclusion/approved_by` 为空（未代签）；11 占位全部 BLOCKED 且有 `blocked_by` / `owner` / `required_to_close`；不换题、不静默移出分母 |

## T3 · 执行器修复：40×4 计划闸门与 160 唯一键校验

| 项 | 内容 |
|---|---|
| 状态 | DONE（计划侧）；正式执行接线交 A03 |
| 动作 | 新增 `plan` 子命令与 `v152_formal_plan*` 模块；执行前校验 40 题 × 4 组 = 160 唯一键；逐键比对 `plans.jsonl`；校验 identity / snapshot / anchor ref / approved-rules / 版本 / 运行目录；结构非法退出 2、业务未签认退出 3；不覆盖既有证据；不复用 int-03 `replay.sh` |
| 产物 | `run_fusion_v15.py`（+`plan`）、`fusion/v152_formal_plan*.py`、`test_v152_a02_formal_plan.py`（43 节点）、`artifacts/dry-run/**`、`artifacts/illegal/**`、`artifacts/reverify-console.log` |
| 验收 | 干跑生成 160 唯一计划键（40 题 × 4 模式）；未批准⇒3、重复⇒2、缺身份⇒2、缺锚点⇒2、空规则集⇒2、覆盖目录⇒2、统一开关未冻结⇒2；`replay.sh` 未改动且不作正式驱动 |

## T4 · 固化四组 00/10/01/11 与统一语义开关冻结 0 / 新参数单列

| 项 | 内容 |
|---|---|
| 状态 | DONE |
| 动作 | 复用 `mode_flags.MODE_FLAG_MAP`；`plan-summary.json` 记录四组实际生效开关 + `CHAT_DOC_CONTEXT_UNIFIED=0`；`explore` 口径允许 `--unified 1` 但须 `--experiment-note` 且单独目录、`official=false` |
| 产物 | `plan-summary.json.mode_flags`、`PROFILES`、`checkUnifiedSwitch` / `checkExperimentNote` |
| 验收 | 正式/诊断 `unified=1` ⇒ `UNIFIED_SWITCH_NOT_FROZEN`（退出码 2）；`explore` 输出目录与正式/诊断分开且不可共目录（`PROFILE_DIR_MISMATCH`） |

## T5 · O1–O18 / N1 / N2 追踪与分派（issue → 任务 → 用例 → 证据）

| 项 | 内容 |
|---|---|
| 状态 | DONE（技术侧追踪）/ 跨线项按分派待办 |
| 动作 | 23 行台账：O-1～O-18、R17-N1、R17-N2、新增 A02-N1（generate 只产 8 题）、A02-N2（replay.sh 不可作正式驱动）、A02-N3（FUSION-039 争议归属口径差异）；列 `task_id`（对应本文件）与 `test_case`（单测节点或证据产物）；分派对齐 A03 / B02 / C03 / A04 / D01 / D03 / B04 |
| 产物 | `o-issues-tracking.csv`（23 行 × 13 列）、`handoff.md` |
| 验收 | 每条有 `task_id`、`test_case`、`a02_evidence`、`dispatch_to`、`retest_condition`；业务相关分母/答案明确由业务确认 |

## 状态总览

| 任务 | 技术侧 | 业务/下游 |
|---|---|---|
| T0 | DONE | — |
| T1 | DONE | 签核待业务 |
| T2 | DONE（发起确认） | **BLOCKED**（12 争议 0 裁定；11 占位 0 签；业务批准 0/40） |
| T3 | DONE（计划闸门） | 执行接线 A03；正式验收 A04 |
| T4 | DONE | — |
| T5 | DONE（追踪+分派） | 跨线（A03/B02/C03/A04/D01/D03/B04） |
