# A02 · 摘要（summary）

```
工作包   QA Harness 下一批收口 V1.0 · A线 · W0 · A02 融合问答真值与 40 题执行器准备
分支     feat/a02-fusion-roster-runner（worktree .worktrees/a02）
基线     d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a
状态     技术准备 DONE；正式 40×4 业务签认 **BLOCKED**（业务批准 0/40、12 争议 0 裁定、11 占位 0 签）
         正式 40×4 记录 0/160 ⇒ 不允许 A04 正式跑；本包不代签、不换题、不改既有证据
```

## 1. 本包结论

| 判定 | 结论 | 依据 |
|---|---|---|
| 能否交接 | **能**（技术侧） | 冻结名册 40 行、争议/占位状态表、O 问题追踪 23 行、执行器计划闸门 + 43 单测、160 键干跑与 8 条反例、`handoff.md`、六件套齐备 |
| 能否正式验收 | **不能** | 业务签认 0：批准 0/40、12 争议未裁定、11 占位未签、R13 规则空表、015～020 锚点阻塞；正式 160 记录 0 |
| 能否开启 A04 正式跑 | **不能** | 无业务签认（批准人/时间/范围/规则/真值版本）；只能技术准备 |

## 2. 本轮真增量

| # | 增量 | 结论 |
|---|---|---|
| 1 | **正式 40×4 计划闸门**（`plan` 子命令 + `v152_formal_plan*` 4 模块） | 由 40 题题库推导 **160 唯一键**（40×`00/10/01/11`）；逐键比对 `plans.jsonl`；校验身份/快照/锚点引用/approved-rules/版本/运行目录；**结构非法退出 2、业务未签认退出 3** |
| 2 | **三类口径分别出目录/统计** | `diagnostic8`(8→32) / `formal40`(40→160) / `explore`(40→160，`official=false`，须实验说明)；禁止共目录/覆盖旧证据 |
| 3 | **四组开关 + 统一语义开关冻结 0** | `00(0,0,0)/10(1,0,0)/01(0,1,0)/11(1,1,0)`；正式/诊断 `unified=1` 直接拒绝；新参数只走 `explore` 单列 |
| 4 | **冻结名册映射**（`roster-map.csv` 40 行 × 26 列） | 题号/域/签核角色/事实来源/引用定位/锚点状态/规则/快照与题版/身份/负面样例/期望/占位/签核/争议/缺件/预跑标记；`pre_run_ran=是` 仅 013/014 |
| 5 | **争议与占位状态表** | 12 争议：10 `待业务确认` + 2 `BLOCKED`（Q1 数据域缺金额/锚点、Q9 锚点不可核+占位）；11 占位全部 `BLOCKED`；均含责任人/确认维度/阻塞依据/关闭条件 |
| 6 | **O 问题追踪 23 行** | O-1～O-18 + R17-N1/N2 + 新增 A02-N1（generate 只产 8 题）、A02-N2（replay.sh 不可作正式驱动）、A02-N3（FUSION-039 争议归属）；增 `task_id` / `test_case`，分派 A03/B02/C03/A04/D01/D03/B04 |
| 7 | **干跑与反例证据** | 干跑 3 口径退出码均 3（业务阻塞，计划本体成立）；反例 8 条：未批准 3、重复 2、缺身份 2、缺锚点 2、空规则 2/3、覆盖目录 2、统一开关未冻结 2 |

## 3. 提交与变更面

| 文件 | 说明 |
|---|---|
| `backend/scripts/eval/run_fusion_v15.py` | 注册 `plan` 子命令（+47 行）；修复 docstring 重复标题 |
| `backend/scripts/eval/fusion/v152_formal_plan.py` | 装载 + `buildFormalPlan` 编排 |
| `backend/scripts/eval/fusion/v152_formal_plan_checks.py` | 逐项校验（结构类 + 业务类） |
| `backend/scripts/eval/fusion/v152_formal_plan_cmd.py` | 产物写出 + 报告 + 退出码 |
| `backend/scripts/eval/fusion/v152_formal_plan_types.py` | 类型 / 口径 / 阻断码 |
| `backend/app/tests/unit/test_v152_a02_formal_plan.py` | 43 单测节点（离线） |
| `Harness/changes/2026-12-29-v152-a02/**` | 六件套 + 名册/状态表 + O 追踪 + handoff + tools + artifacts |

- 零迁移、零前端、零生产/DB 写入、零模型调用；题库/名册/计划/金标 SHA 与 R17 冻结清单一致；R17 / int-03 / R13 证据未改。
- 测试：`test_v152_a02_formal_plan.py` **43 passed**（经 `qa_pytest_lock.py`），退出码 0；日志 `artifacts/pytest-a02.log`。

## 4. 关键发现 / 新登记

| 编号 | 发现 | 归属 |
|---|---|---|
| A02-N1 | `generate` 只按 `--sample-set` 产 8 题（32 键），正式 160 键执行接线必须由 A03 完成；本包已交付 160 键计划 | A03 |
| A02-N2 | int-03 `replay.sh` 缺 `--approved-rules`、吞退出码、`rm -rf` 默认目录、默认旧库 ⇒ 禁止作正式驱动；未改脚本 | A04（正式运行时按 `plan` 闸门写新驱动） |
| A02-N3 | FUSION-039 的 Q12 归属在 `disputes.csv`（affected_cases 无 039）与三处名册（记 Q12）不一致；按代码 `mentionedCases` 记为 `DISPUTE_MENTIONED`，未改原台账 | D03 裁定 Q12 时一并确认 |

## 5. 遗留阻塞与复跑条件

| 阻塞 | 责任人 | 复跑条件 |
|---|---|---|
| 业务批准 0/40 | 业务各签核角色 + D01 授权申请 / D03 签认 | 逐题 `review_status=approved` + `reviewer_ref` + 时间/范围/规则/真值版本 → 正式 `plan` 退出码 0 → A04 40×4 |
| 12 争议（Q1/Q9 BLOCKED；其余 10 待业务确认） | 法务/合同、采购业务、数据口径、安全权限、会话产品 | 裁定并回写审批册；涉规则回填 R13 `approved-rules.json` |
| 11 个真值占位 | 各题签核角色（`placeholders-status.csv`） | 给出真值或驳回（拒绝则另立题号） |
| R13 获准规则空表 | 业务负责人 + D01 + B02 | 四眼审批发布后回填 `rules[]` |
| 015～020 锚点不可核 / L2 未授权 | C03 + 法务/合同 | 提供含条款锚点与 ≥L2 授权的原件版本 |
| 正式 40×4 与 G2 | A04（执行）/ A03（接线） | 以上齐备 + A03 接线完成 + 新目录执行 |
| 真实召回 / 真实授权面 / 三库 / 双 registry | B02 / C03 / A03 / D01 / B04 / D 线 | 见 `o-issues-tracking.csv` |

## 6. 交付文件清单

| 文件 | 用途 |
|---|---|
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` | 六件套 |
| `roster-map.csv` | 冻结名册 40 题映射 |
| `disputes-status.csv` | Q1–Q12 争议状态表（含确认维度/阻塞依据） |
| `placeholders-status.csv` | 11 个占位状态表（全部 BLOCKED） |
| `o-issues-tracking.csv` | O-1～O-18 / R17-N1/N2 / A02-N1～N3：issue → 任务 → 用例 → 证据 |
| `handoff.md` | 给 A03 / B02 / C03 的交接物与接受条件 |
| `tools/build_roster_map.py` | 名册与状态表生成器（只读离线） |
| `artifacts/dry-run/**` | formal40 / diagnostic8 / explore 干跑产物 |
| `artifacts/illegal/**` | 未批准/重复/缺身份/缺锚点/空规则/统一开关未冻结反例产物 |
| `artifacts/dry-run-console.log` / `illegal-input-console.log` | 原始控制台输出与退出码 |
| `artifacts/reverify-console.log` | 8 条复验命令 + 退出码 |
| `artifacts/pytest-a02.log` | 单测原始日志（43 passed） |
