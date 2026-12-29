# A03 · 摘要（summary）

```
工作包   QA Harness 下一批收口 V1.0 · A线 · A03｜融合问答运行链定向整改（W1）
基线     origin/main d3d6731a（#380 已合并）
分支     feat/a03-fusion-runner-fix（独立 worktree .worktrees/a03）
代码提交 223353a1（可 git revert 回退；证据提交随本目录后续提交）
状态     技术侧定向修复/回归完成；正式 40×4 与真值相关项 BLOCKED（未代签、未改题库）
```

## 1. 三判定

| 判定 | 结论 | 依据 |
|---|---|---|
| 能否交接 | 能（技术侧 + 未关闭清单） | 六件套（baseline/design/tasks/verification/rollback/summary）+ issue-closure.csv + handoff.md + artifacts |
| 能否验收 | 本包技术目标可验收；**G2 不可签** | A02-N1 执行接线、O-9 计分偏差、O-16 假绿、O-5/O-10 消费侧、R17-N2 身份构造已修并回归；正式 40×4 批准 0/40、O-6/O-7/O-8 题库口径、N1 015～020、规则空表均 BLOCKED |
| 能否启用 | 仅候选诊断；正式评分/发布不可启用 | 全部诊断 `official=false`；不替代 A04；未生产写入、未自动合并 |

## 2. 真增量（相对基线 d3d6731a）

1. **A02-N1 正式驱动接线**：新增 `v152_formal_run.py` + `run_fusion_formal.py`（独立 CLI，不改 A02 文件）：消费 A02 `plan-rows/plan-keys/plan-summary`；结构非法 exit 2 / 业务未签认 exit 3；逐键执行，主记录唯一，重试 `attempt>=2` 不覆盖失败，失败/异常保留，输出目录默认拒绝覆盖，`run-steps.jsonl` 逐步骤退出码；诊断 8×4 同 SHA 实跑 32/32 键一致 + 32 唯一执行号/会话号；formal40 实跑 exit 3（0 主记录）。
2. **O-9 逐模式期望计分**：`scoring.py`（`fusion-scorer-v1.5.0`）支持 `deny_modes`/`expected_decision_by_mode`/`modeExpectations`；样本导出 `deny_modes`；`decisionOf` 分离答/拒与运行状态（错答记 VALUE_MISMATCH）；deny 泄真扫描排除列表编号/日期并检查期望真值数字（含 0.3↔30 换算）。
3. **O-5/O-10 引用定位/版本消费**：`citation_locator.py` 页级优先（`sourceRef.page` ⇒ `DOC#pN`，无页码不猜页）；读取 `versionId/parseRunId/blockIds`（未知记 `unknown`，不回落最新版）；主记录新增 `retrieval_versions` 审计字段。
4. **O-16 假绿修复**：运行器数值对照由写死 `0.5` 改为按期望行 `tolerance`（默认 0）；`mentionsConflict` 严格措辞不降门槛（是否必须显式并列由业务裁定，BLOCKED）。
5. **R17-N2 身份构造**：`_evalUser` 按 `identity_ref` 构造 role/org/user（`role=legal` 不再固定 purchaser；`org=A+B` ⇒ departments A/B）；`_resolveEvalUser` 在配置 `V15_EVAL_IDENTITY_MAP` 且 B02 模块合入时走真实 DB 用户（fail-closed）。
6. **引用解析**：处理括注/编号/项目符号引用行（`DOC-EVAL-001《合同》第六条 6.1、6.2`、`[1] POLICY-PROC-001`、`- PROC-D1`），排除条款号/符号/单字母散文；中文散文仍丢弃、非法 ASCII 引用仍解析（安全不削弱）。
7. **回归与证据**：新增 29 个单测（含负例）；受影响单测+集成 **199 passed, 1 skipped**（退出码 0；skip 为真实模型集成用例未配凭据，不计成功）；真实模型诊断同 SHA 重跑（Qwen4）；baseline/after 复现对照；离线复算；formal40 闸门 + 结构反例实跑。

## 3. 复现数据对照（分开运行成功与答案成功）

| 指标 | 基线（归档，sha e3729816，Qwen3.8） | 变更后同 SHA（223353a1，Qwen4） |
|---|---|---|
| 8×4 主记录 / 唯一键 / 唯一执行号 / 唯一会话号 | 32/32/32/32 | 32/32/32/32（`keys_match_plan=true`） |
| **运行成功（runner PASS）** | **30/32 = 93.75%** | **30/32 = 93.75%**（FAIL 2 = FUSION-014 10/11，O-6） |
| **答案成功（评分器 pass，分母 32 不变）** | **24/32 = 75.00%** | **28/32 = 87.50%**（`fusion-scorer-v1.5.0`；失败 4 = 引用 3 + 缺引用 1，归 O-5/O-6） |
| 融合正确率 | 24/32 = 75.00% | 28/32 = 87.50% |
| 引用准确率 | 24/32 = 75.00% | 24/28=85.71%（answer-expected 分母）；**原 32 分母仍 24/32=75.00%**（并列登记，未用分母美化） |
| 核心指标（10/11） | 14/16 = 87.50% | 14/16 = 87.50%（FUSION-014 10/11 O-6） |
| 事实证据覆盖 | 32/32 = 100% | 32/32 = 100% |
| 退化阻断 | 72/72 | 72/72（baselineUnchanged=true） |
| 模式对照 | 18 SAME / 6 NA | 18 SAME / 6 NA |
| 冲突场景 | 1 PASS / 7 FAIL（FUSION-013 假绿） | 假绿已修（容差按期望行）；业务裁定 BLOCKED |

> 两次真实模型不同（R17 的 Qwen3.8 不在本机 oMLX；本轮用 Qwen4），只作技术对照，不做模型质量对比；全部为候选预跑（`official=false`）。

## 4. 未关闭 / BLOCKED（详见 verification.md §5 与 issue-closure.csv）

- **O-6 / O-7 / O-8**：题库量纲/breakdown/单位词表 ⇒ **A04 题库 owner**（修订并升版本后同题复跑）。
- **O-5 / O-10 端到端**：页级锚点与 v2 版本检索 ⇒ **C03**（消费侧已就绪；C03 合入后同 SHA 重跑）。
- **O-16 剩余**：是否必须显式并列说明 ⇒ **数据/口径负责人裁定**（不得降门槛）。
- **R17-N1 015～020**：锚点不可核 / L2 未授权 / 缺事实错条款 ⇒ **C03 + 法务/合同负责人（Q9）**。
- **O-12 真实授权面**：可撤权 DB 身份映射 ⇒ **D01 + B02**。
- **O-11**：`approved-rules.json` `rules=[]` ⇒ **B02 + 业务独立审批发布**。
- **正式 40×4（A02-N1 最终验收）**：业务批准 0/40、12 争议未裁定、11 占位未签、规则空表、N1 锚点 ⇒ **D03/业务签核**；当前驱动按新闸门 exit 3（0 主记录），不代签、不执行。
- **真实模型集成测试 1 skipped**：未配 `V15_INT03_MODEL_*`，不计成功；本轮真实模型经独立 CLI 诊断运行。

## 5. 提交与回退

- 分支：`feat/a03-fusion-runner-fix`（推送 `origin`）
- 代码提交：`223353a1`（`git revert 223353a1` 可整体回退；`rollback.md` 列按项回退面）
- 证据目录：`Harness/changes/2026-12-29-v10-a03-fusion-runner-fix/`（六件套 + `issue-closure.csv` + `handoff.md` + `artifacts/`）
- 未开 PR（控制器负责）；未合并；未生产发布；未改 `frontend/src/i18n/*.ts`、未改题库/审批状态、未写 5433/生产。
