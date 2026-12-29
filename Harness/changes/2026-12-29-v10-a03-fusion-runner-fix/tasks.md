# A03 · 任务清单（tasks）

> 依据：`A线/A03_融合问答运行链定向整改.md` §2 执行步骤 + A02 `o-issues-tracking.csv` 分派给 A03 的项。
> 每个问题保留「修复前失败 → 修复后通过 → 负例」；无法在技术侧闭环的标 **BLOCKED**（真值/数据/上游）。

## 1. 计划任务与原状态

| # | 任务 | 来源 | 基线状态 | 本包处置 |
|---|---|---|---|---|
| T1 | 复现 8 题诊断：32 记录 / runner 30/32 / 融合与引用 24/32 / 核心 14/16；分开运行成功与答案成功 | 任务书 §2.1 | 已有归档（int-03/r17）；需固定口径复算 | 离线复算 `artifacts/baseline-reproduction.json`（原分母 32 不变；运行成功与答案成功分列） |
| T2 | O-5 引用粒度（文档级 vs 页级） | R17 O-5 / A02 1.4 | 生产文档级；2 条 `CITATION_ANCHOR_MISMATCH` | 新增 `citation_locator.py` 页级消费（C03 契约）；C03 未合入 ⇒ 端到端 BLOCKED（C03） |
| T3 | O-6 013/014 百分比量纲 | R17 O-6 / A02 1.1 | 题库 0.3 互斥；014 10/11 得 30 | **BLOCKED**（A04 题库 owner；本包不改题库） |
| T4 | O-7 拆分 breakdown | R17 O-7 | 013 `per_day=0.003` 与 `value=0.3` 差 100 倍；无生成契约 | **BLOCKED**（A04 题库/契约；评分器可检出，测试 `test_a0405_breakdown_is_checked`） |
| T5 | O-8 单位词表 | R17 O-8 | `unit=比例` vs `%` | **BLOCKED**（A04 统一词表；不改题库） |
| T6 | O-9 拒绝正确却计错 | R17 O-9 | 00/01 正确拒答判 `ANSWER_REFUSED`（6 条） | 已修逐模式期望 + `decisionOf` + deny 泄真格式数字；样本导出 `deny_modes`；正式题库逐模式真值仍 **BLOCKED**（A04 契约） |
| T7 | O-10 过期版本 | R17 O-10 | 依赖 C 线 v2 检索 | 本包消费版本维度（未知记 `unknown`，不回落最新版）；端到端 **BLOCKED**（C03 v2 检索） |
| T8 | O-16 冲突断言（原 1/8） | R17 O-16 | 1 PASS 是容差 0.5 假绿；6 数据题未显式并列 | 已修容差（0 默认）；措辞断言不降门槛；是否必须显式并列 **BLOCKED**（数据/口径负责人裁定） |
| T9 | N1 015～020 缺事实/错条款 | R17-N1 | 锚点不可核 / L2 未授权；6 题不可签 | **BLOCKED**（C03 原件锚点 + 法务 Q9）；正式驱动消费 plan-summary 阻断（禁执行） |
| T10 | A02-N1 160 唯一键执行接线 | A02 handoff 1.1 | generate 只产 8×4=32 | 新增 `v152_formal_run.py` + `run_fusion_formal.py`；正式 40×4 因批准 0/40 **BLOCKED**（exit 3），诊断 8×4 实跑验证 32 键 |
| T11 | A02-N2 正式驱动按新闸门写 | A02 handoff 1.2 | replay.sh 不可作正式驱动 | 新 CLI：不吞退出码；步骤写 `run-steps.jsonl`；输出目录默认拒绝覆盖；独立测试库（a03/a03run）；不改 replay.sh |
| T12 | R17-N2 身份构造（role=legal） | R17-N2 / A02 1.3 | `_evalUser` 固定 purchaser | 已按 `identity_ref` 构造 role/org/user；真实授权面 O-12 **BLOCKED**（D01/B02 映射） |
| T13 | 测试与证据 | 任务书 §3/§4 | — | 新增 29 单测（含负例）；既有受影响单测/集成回归；真实模型诊断（Qwen4）同 SHA 运行；六件套 + 证据 |

## 2. 原 R17 O 项映射（A03 相关）

| O 项 | 本包结论 | 证据 |
|---|---|---|
| O-5 | 技术侧消费已实现；端到端 BLOCKED（C03） | `citation_locator.py`、`TestCitationLocator`、`run-after-diagnostic8` 引用状态 |
| O-6 | BLOCKED（A04） | `baseline-reproduction.json` FUSION-014 10/11 30 vs 0.3 |
| O-7 | BLOCKED（A04） | 测试 `test_a0405_breakdown_is_checked`；题库 cases.jsonl 未改 |
| O-8 | BLOCKED（A04） | 同上 |
| O-9 | 技术侧 PASS；正式真值 BLOCKED（A04） | `TestPerModeExpectedDecision`；`after-offline-rescore.json`；诊断重跑 |
| O-10 | 技术侧消费 PASS；端到端 BLOCKED（C03） | `TestCitationLocator::test_versionDimensionsAreAuditedAndDistinct` |
| O-12 | 构造身份按 identity_ref 已修；真实授权面 BLOCKED（D01/B02） | `TestEvalIdentityFromIdentityRef` |
| O-16 | 假绿已修（容差）；裁定 BLOCKED（业务） | `TestRunnerValueTolerance`；冲突复跑（若跑） |
| R17-N1 | BLOCKED（C03/法务） | `plan-summary` 阻断门测试；A02 `ANCHOR_NOT_VERIFIABLE` |
| A02-N1 | 接线 PASS；正式执行 BLOCKED（批准 0/40） | `TestFormalPlanExecution`；`run-formal40`（exit 3） |
