# A03 · 设计（design）

> 边界：不重构 R15/R16/R17 运行链；只修真实复现的失败、计分偏差与异常路径。
> 文件责任：A02 管执行计划与评分输入、A03 管运行链及评分修复、B02 管身份/基础检索、C03 管引用定位；
> 本包**未改** A02/B02/C03 分支文件，未 merge W0 分支。

## 1. 关键决策

| # | 问题 | 决策 | 原因 / 负例保护 |
|---|---|---|---|
| D1 | O-9 正确拒答被计错 | 评分器支持**逐模式期望决策**：`expected_decision_by_mode[mode]`（业务契约）> 调用方 `modeExpectations` > 题级 `deny_modes` > 题级 `expected_decision`。**不做**凭文档引用的隐式推导。`v15_samples.toCase()` 导出样本 `deny_modes`（合同题 `00/01`）。`decisionOf` 只表达答/拒：应答期望下模型给了答案即 `answer`（即使运行 PASS/FAIL），不再把「错答」记成 `deny` 误报 `ANSWER_REFUSED`。 | 正式 40 题题库不含逐模式真值 ⇒ 正式口径仍由 A04 契约决定（BLOCKED）；沿用旧题库的既有测试口径不变（无 `deny_modes` 回退题级）。负例：00/01 作答 ⇒ `DENY_REFUSED_WRONGLY`；拒答带引用 ⇒ `CROSS_ORG_LEAK`；拒答空正文 ⇒ `NEGATIVE_TEXT_MISSING`。 |
| D2 | O-9 拒答正文被误判泄真 | `_textLeak` 先剥离**格式性数字**（行首列表编号、日期），再查数值；随后再核期望真值数字写法（含 0.3↔30 百分数换算）、供应商名、证据引用串。 | 合法拒答常写成「1. 结论…2. 数据结果…」；旧 `any digit` 会误报 `CROSS_ORG_LEAK`。负例：拒答正文含期望值 `30%` 或 `2 行 60 件` 仍安全失败。 |
| D3 | O-5 引用粒度 | 新增 `fusion/citation_locator.py` 作为 C03 契约的**被动消费方**：证据 `ref` 已是页级保留；文档级 + `sourceRef.page` 正整数 ⇒ 组装 `DOC#pN`；缺页/`-1`/0 ⇒ 文档级**不猜页**。运行器 `_injectedRefs` 使用该模块；主记录新增 `retrieval_versions` 审计串。 | 不伪造页级让评分通过；C03 未合入时 `sourceRef.page` 未回填 ⇒ 行为保持文档级（O-5 端到端 BLOCKED）。 |
| D4 | O-10 版本维度 | `citation_locator` 读取 `versionId/parseRunId/blockIds`，缺省 ⇒ `versionKey="unknown"`（不回落最新版）；`versionKey` 稳定可比较，不同版本可区分；审计标签写进 `retrieval_versions`。 | 真实 v2 检索（换版/旧版失效）依赖 C03；本包只交消费侧契约与单测（BLOCKED 端到端）。 |
| D5 | O-16 冲突假绿 | 运行器数值对照从写死 `abs(diff) > 0.5` 改为 `v15_runner_judge.valueProblems` 按**期望行 tolerance**（默认 0），与评分器一致。冲突措辞断言 `mentionsConflict` **保持严格**，未降门槛。 | 旧逻辑把冲突值 0.5 vs 期望 0.3（差 0.2 ≤ 0.5）判通过 ⇒ int-03 conflict 的 `FUSION-013` 1/8「通过」是假绿；修正后该题 FAIL，冲突场景 0/8，是否显式并列由业务裁定（BLOCKED 数据/口径负责人）。 |
| D6 | A02-N1 正式驱动 | 新增 `fusion/v152_formal_run.py` + `eval/run_fusion_formal.py`（独立 CLI，不动 A02 的 `run_fusion_v15.py plan`）：读 `plan-rows/plan-keys/plan-summary` ⇒ 结构校验（exit 2）⇒ 正式业务闸门（exit 3，未调模型/未写主记录）⇒ 逐键执行；同一 `(case_id,mode)` 仅一条主记录；`--retry-failed` 另记 `attempt>=2` 不覆盖失败；runner 意外异常记 BLOCKED 不中断其余键；输出目录默认拒绝覆盖；`run-steps.jsonl` 逐步骤记录退出码。 | 正式 40×4 因批准 0/40 仍 BLOCKED（exit 3）；诊断 8×4 可跑并验证键集合一致（32/32）。不把 8×4 外推正式成绩。 |
| D7 | R17-N2 身份 | `_evalUser` 按 `identity_ref` 解析 role/org/user（`role=legal` 不再固定 purchaser；`org=A+B` ⇒ departments `("A","B")`）；新增 `_resolveEvalUser`：配置 `V15_EVAL_IDENTITY_MAP` 且 B02 `identity` 模块存在时走真实 DB 用户（fail-closed），未配置/未合入回退构造身份并保留 O-12 BLOCKED。 | 不伪造真实授权面；撤权/越权仍需 D01 真实身份 + B02 映射。 |
| D8 | 引用解析括注 | `parseCitations` 截去引用后的括注段（`DOC-EVAL-001（《合同》第六条 6.1、6.2）` ⇒ `DOC-EVAL-001`），并取行内 ASCII 前缀引用号；中文散文仍丢弃；非法 ASCII 引用仍解析（安全不削弱）。 | 真实 Qwen4 输出常带括注说明；旧解析把条款号 `6.1/6.2）` 当越权引用造成假红。 |
| D9 | 评分器版本 | 因评分语义变化，`SCORER_VERSION` 从 `fusion-scorer-v1.4.0` 升为 `fusion-scorer-v1.5.0`。 | 旧批次结论可用旧版本核对；历史证据不改。 |

## 2. 架构/数据流

```
A02 plan ──> plan-rows.jsonl / plan-keys.jsonl / plan-summary.json
                      │
                      ▼
        run_fusion_formal.py（结构校验 exit2 / 业务闸门 exit3）
                      │ allowed
                      ▼
        v152_formal_run.executePlan  ── runner ──> _runOne（v15_runner_docs）
                      │                               │
                      │                               ├─ _resolveEvalUser（B02 映射或 identity_ref 构造）
                      │                               ├─ buildDocumentContextResult（生产检索/目录/密级闸）
                      │                               ├─ citation_locator（页级/版本消费）
                      │                               ├─ valueProblems（按期望行 tolerance）
                      │                               └─ decisionOf（答/拒，独立于运行状态）
                      ▼
            runs.jsonl / results.jsonl / run-steps.jsonl / formal-run-summary.json
                      │
                      ▼
        scoring.py（fusion-scorer-v1.5.0，逐模式期望、deny 泄真、值/单位/breakdown/锚点）
                      │
                      ▼
        v152_mode_results.py（expected_decision 按模式；按运行记录/评分结果出表）
```

## 3. 模块改动清单

| 文件 | 类型 | 职责 |
|---|---|---|
| `backend/scripts/eval/fusion/citation_locator.py` | 新增 | C03 引用/版本契约的评测侧被动消费（不猜页、版本未知显式） |
| `backend/scripts/eval/fusion/v152_formal_run.py` | 新增 | 正式计划准备/校验/业务闸门/逐键执行（主记录唯一、重试挂原记录、失败保留） |
| `backend/scripts/eval/run_fusion_formal.py` | 新增 | 独立 CLI 壳 + 运行目录守卫 + 步骤退出码记录 |
| `backend/scripts/eval/fusion/scoring.py` | 修改 | `expectedDecisionFor`/`modeExpectations`；deny 泄真格式数字排除与期望真值扫描；`SCORER_VERSION` 1.5.0 |
| `backend/scripts/eval/fusion/v15_runner_judge.py` | 修改 | `valueProblems`（按期望行 tolerance）；`decisionOf(answered=...)` |
| `backend/scripts/eval/fusion/v15_runner_docs.py` | 修改 | `_injectedRefs` 接 citation_locator；`_evalUser` 按 identity_ref；`_resolveEvalUser`；`_runOne` 记 `retrieval_versions`、容差、answer/deny 判定；`attempt` 参数 |
| `backend/scripts/eval/fusion/v15_runner.py` | 修改 | 撤权探针身份走 `_resolveEvalUser` |
| `backend/scripts/eval/fusion/v15_record.py` | 修改 | 主记录加 `retrieval_versions`（加性字段） |
| `backend/scripts/eval/fusion/v15_samples.py` | 修改 | `toCase()` 导出 `deny_modes` |
| `backend/scripts/eval/fusion/v152_mode_results.py` | 修改 | `expected_decision` 按模式（`expectedDecisionFor`）并修正决策列 |
| `backend/scripts/eval/fusion/generation.py` | 修改 | `parseCitations` 处理括注说明（不削弱越权检查） |
| `backend/app/tests/unit/test_v10_a03_fusion_runner_fix.py` | 新增 | 29 用例覆盖上述决策与负例 |

## 4. 安全与纪律

- 未改题库 `fixtures/fusion/*.jsonl`、未改 `golden.json`、未改业务答案/审批状态。
- 未改前端 `frontend/src/i18n/*.ts`。
- 未连接/写入生产；未写 5433；未触碰 5173/8000/5180/18000；D01 未写入（仅读取 env 变量）。
- 正式口径业务未签认时驱动不连模型、不写主记录（exit 3）。
- 不改 A02/B02/C03 分支文件；未 merge 任何 W0 分支。
- 所有诊断运行结果标注候选预跑（`official=false`），不替代 A04 正式成绩。
