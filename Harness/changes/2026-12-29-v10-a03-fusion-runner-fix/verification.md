# A03 · 验证（verification）

> 只登记真实执行的命令、退出码与产物；未跑/跳过/依赖不齐单列，不写成通过。
> 代码提交：`223353a1`（分支 `feat/a03-fusion-runner-fix`；基线 main `d3d6731a`）。
> 所有诊断均 `official=false`（候选预跑），**不是正式成绩，不能代替 A04**。

## 1. 环境

| 项 | 值 |
|---|---|
| 代码 SHA | `223353a113675bd3d163789c87cb5d3a8ce6e02a` |
| 单测/集成测试库 | `qa_metadata_test_a03 @ localhost:5434`（专用；alembic head 0234） |
| 诊断运行库 | `qa_metadata_test_a03run @ localhost:5434`（独立，避免 pytest 清理干扰） |
| 真实模型（本轮） | 本地 oMLX `Qwen4-35B-A3B-4bit @ http://127.0.0.1:8888/v1`（`disable_thinking=true`）；R17 的 `Qwen3.8-27B-4bit` 当前不在 oMLX `/v1/models`，模型差异已登记，不直接比较生成质量 |
| 共享栈 / 生产 / 5433 | 未触碰、未写入 |
| D01 `qa_metadata_test_d01` | 未写入（仅读取 `/tmp/qa_d01/d01.env` 环境变量用于本地模型密文/库口令） |
| Python | backend/.venv (Python 3.12.16)；pytest 全部经 `qa_pytest_lock.py` 串行 |

## 2. 测试命令与退出码

| # | 命令范围 | 退出码 | 结果 | 日志 |
|---|---|---:|---|---|
| T1 | 受影响单测 5 文件 + 融合集成 1 文件（`test_p1_09_review_gate.py`、`test_v15_int03_generation.py`、`test_v15_int03_roster.py`、`test_v15_int03_degradation.py`、`test_v10_a03_fusion_runner_fix.py`、`integration/test_v15_int03_fusion.py`） | **0** | **199 passed, 1 skipped**（跳过 = `TestRealModelFusion` 未配 `V15_INT03_MODEL_*` 环境变量，**不计成功**） | `artifacts/pytest-a03-final.log` |
| T2 | 定向（引用解析/生成 + A03 新测试）：`test_v15_int03_generation.py` + `test_v10_a03_fusion_runner_fix.py` | **0** | **68 passed** | `artifacts/pytest-a03-parser-targeted.log` |
| T3 | `ruff check`（新增/修改 Python 文件） | **0** | `All checks passed!` | 本节记录 |
| T4 | `git diff --check` | **0** | 无空白/CRLF 问题 | 本节记录 |

> 测试过程中 `qa_pytest_lock.py` 与其它包串行；`a03` 专用库避免 TRUNCATE 死锁（首轮曾因复用 D01 库出现 fixture 清理死锁 3 条，改专用库后全绿；未改断言、未删测）。

## 3. 诊断与计划执行（真实运行）

### 3.1 基线复现（归档真实记录，sha e3729816，模型 Qwen3.8-27B-4bit）

- 来源：`Harness/changes/2026-12-27-v152-int-03/artifacts/run`（原貌只读）；汇总 `artifacts/baseline-reproduction.json`、`artifacts/baseline-contract-runids.json`、`artifacts/baseline-conflict.json`。
- 8 题 × 4 模式 = **32** 主记录；32 唯一 `(sample,mode)`；32 唯一 `execution_id` / 32 唯一 `session_id`；attempt 全 1。
- **运行成功（runner）= 30/32 = 93.75%**（FAIL 2：FUSION-014 10/11 期望 0.3 实得 30）。
- **答案成功（评分器）= 24/32 = 75.00%**（`ANSWER_REFUSED` ×6 + `CITATION_ANCHOR_MISMATCH` ×2；分母仍 32，未更换）。
- 融合正确率 24/32=75.00%；引用准确率 24/32=75.00%（原口径）；核心指标 10/11 模式 **14/16=87.50%**；事实证据覆盖 32/32=100%；退化阻断 72/72；模式结果 184 行/46 题（PASS 30/FAIL 2/NOT_RUN 152）。
- 冲突场景（int-03）：1 PASS / 7 FAIL；FUSION-013 PASS 为容差 0.5 假绿（0.5 vs 0.3 差 0.2）。

### 3.2 变更后同 SHA 诊断重跑（sha 223353a1，模型 Qwen4-35B-A3B-4bit）

- 命令（从 `backend/`，隔离库 `qa_metadata_test_a03run`）：
  `python -m scripts.eval.run_fusion_formal --profile diagnostic8 --plan-rows artifacts/plan-diagnostic8/plan-rows.jsonl --plan-keys artifacts/plan-diagnostic8/plan-keys.jsonl --out-dir artifacts/run-after-diagnostic8 --db-url <a03run> --model-ref Qwen4-35B-A3B-4bit`
- 退出码 **1**（有 FAIL，符合预期）；`status=COMPLETED`；`sha` 字段 = `223353a113675bd3d163789c87cb5d3a8ce6e02a`；`official=false`。
- 产物 `artifacts/run-after-diagnostic8/`：`runs.jsonl` 32 条、`results.jsonl` 32 条、`run-steps.jsonl`、`formal-run-summary.json`、`console.log`。
- **主记录 32/32；`keys_match_plan=true`；缺键 0；唯一执行号 32 / 唯一会话号 32**。
- **运行成功（runner）= 30/32 = 93.75%**（FAIL 2：FUSION-014 10/11 期望 0.3 实得 30；与基线运行成功数相同，O-6 未闭环）。
- 评分（`--cases samples.jsonl score --allow-unapproved`）退出码 **3**（候选集，非正式），`scorerVersion=fusion-scorer-v1.5.0`：**通过 28 / 失败 4 / 安全失败 0 / 缺记录 0；accuracy=0.875；citationAccuracy=24/28=0.857**。
  - 失败 4：`CITATION_ANCHOR_MISMATCH` ×3（FUSION-013 10/11、FUSION-014 10：生产引用仍文档级 `DOC-EVAL-001`，O-5 待 C03）+ `INCOMPLETE_CITATION` ×1（FUSION-014 11 模型未给有效引用）。
  - 引用原 32 全记录分母口径仍为 24/32=0.75（如实并列，未用分母变更美化）。
  - 核心指标（10/11）**14/16=87.50%**（同基线；FUSION-014 10/11 O-6）；事实证据覆盖 32/32=100%。
  - 合法拒答：FUSION-013/014 的 00/01 四条现在计过（O-9 修复生效；基线为 `ANSWER_REFUSED`×4）。
- 其它回归（同目录）：`mode-results` 退出 0（184 行/46 题；PASS 30/FAIL 2/NOT_RUN 152；唯一号 32/32）；`diff` 退出 0（18 SAME / 6 NA）；`degrade` 退出 0（72/72；baselineUnchanged=true，digest `8c81da01eec35362…`）；`approved-roster` 退出 **3**（批准 0/40；G2 不可签）。
- 汇总：`artifacts/after-reproduction-summary.json`。

> 运行成功与答案成功分开：runner 30/32；答案成功 28/32。两次运行模型不同（Qwen3.8 → Qwen4），只作技术对照，不做模型质量对比。

### 3.3 正式计划闸门 / 反例（同 SHA 223353a1）

| 场景 | 命令 | 退出码 | 结果 | 证据 |
|---|---|---:|---|---|
| formal40 业务未签认 | `run_fusion_formal --profile formal40 --plan-rows plan-formal40/... --plan-keys ... --cases cases.jsonl` | **3** | `BLOCKED_APPROVAL`；`APPROVAL_INCOMPLETE 0/40`；**未调模型、未写 runs/results**；`main_record_count=0`；160 期望键 | `artifacts/run-formal40-gate/formal-run-summary.json`、`run-steps.jsonl`、`console.log` |
| 结构非法（31 键） | `--profile diagnostic8 --plan-rows plan-rows-31.jsonl` | **2** | `REFUSED`；`PLAN_ROW_COUNT_MISMATCH 31≠32` / `KEY_COUNT_MISMATCH`；0 执行 | `artifacts/neg-structural/out/formal-run-summary.json`、`console.log` |
| 既有输出目录覆盖 | 同 formal40 再跑到既有 out-dir（无 --resume） | **2** | 拒绝覆盖、现有证据未改（见单测 `TestFormalPlanExecution`） | `tests/...test_cli_formal40_blocks_with_exit3_without_writes` |

### 3.4 离线复算（归档 int-03 结果 + 新评分器）

- `artifacts/after-offline-rescore.json`：对 int-03 归档 32 条结果用 `fusion-scorer-v1.5.0` 按逐模式期望（合同题 00/01 期望拒答）重算：通过 **28** / 失败 **4** / 安全失败 0；`accuracy=0.875`；`citationAccuracy=24/28=0.857`（原 32 分母 0.75）。
- 失败 4：`CITATION_ANCHOR_MISMATCH` ×2（013 10/11）+ `ANSWER_REFUSED` ×2（014 10/11：归档结果行的 `decision` 由旧运行器记 `deny`，需同 SHA 重跑确认；上面 3.2 同 SHA 重跑已确认新运行器记 `answer`，因引用锚点失败仍判 FAIL）。

## 4. 逐项问题闭环（详见 `issue-closure.csv`）

| 项 | 修复前（失败复现） | 修复后（通过/状态） | 负例 | runId 绑定 | 状态 |
|---|---|---|---|---|---|
| O-5 | 基线 `CITATION_ANCHOR_MISMATCH`×2（013 10/11，执行号 900ffc83… / 见 baseline-contract-runids.json） | `citation_locator` 页级消费已实现；同 SHA 重跑仍 `CITATION_ANCHOR_MISMATCH`×3（生产未合 C03，文档级）；端到端待 C03 | page 缺失/-1/0 ⇒ 文档级不猜页；已页级保留 | after 013#10/#11 execution_id（after-reproduction-summary.json） | **PARTIAL/BLOCKED（C03）** |
| O-6 | 基线 FUSION-014 10/11：期望 0.3 实得 30；核心 14/16 | 同 SHA 重跑同样 30 vs 0.3；核心 14/16；题库未改 | 错答记 VALUE_MISMATCH，不做口径换算 | baseline/after FUSION-014 10/11 execution_id | **BLOCKED（A04）** |
| O-7 | 013 breakdown.per_day=0.003 与 value=0.3 差 100 倍；契约无 breakdown | 未改题库（A04）；评分器可检出 | `test_a0405_breakdown_is_checked`（已有通过） | 013 10 execution_id | **BLOCKED（A04）** |
| O-8 | unit=比例 vs 模型 % | 未改词表（A04） | `test_a0405_unit_and_granularity_are_checked` | 013 10 execution_id | **BLOCKED（A04）** |
| O-9 | 基线 `ANSWER_REFUSED`×6（00/01 正确拒答被计错；014 10/11 错答被旧 decisionOf 记 deny） | 逐模式期望 + decisionOf + deny 泄真格式数字；同 SHA 通过 28/32（00/01 四条合法拒答计过）；offline rescore 28 | TestPerModeExpectedDecision 5 用例：deny 模式作答/拒答带引用/空正文/编号拒答/真值泄露 | baseline 013#00 34a9354a…；after 013#00/014#00 execution_id | **FIXED_TECH / 正式真值 BLOCKED（A04）** |
| O-10 | 无版本维度 | `citation_locator` 消费 versionId/parseRunId/blockIds（缺省 unknown）；`retrieval_versions` 审计；v2 端到端 BLOCKED | 版本键可区分、未知不回落最新 | after 013#10 retrieval_versions | **PARTIAL/BLOCKED（C03 v2）** |
| O-12 / R17-N2 | 基线 `_evalUser` 固定 purchaser | `_evalUser` 按 identity_ref（legal/A+B/user=甲）；`_resolveEvalUser` B02 映射 fail-closed；真实授权面 BLOCKED | TestEvalIdentityFromIdentityRef 3 用例 | after 013#10 principal_alias=role=legal;org=A | **FIXED构造 / 真实授权 BLOCKED（D01+B02）** |
| O-16 | 冲突 1 PASS/7 FAIL；FUSION-013 假绿（0.5 vs 0.3 容差 0.5） | `valueProblems` 按期望行 tolerance（默认 0）⇒ 假绿消失；措辞断言保持严格；业务裁定是否显式并列 BLOCKED | `test_conflict_value_0_5_vs_0_3_is_failure` + 措辞正反 | baseline conflict runs（baseline-conflict.json） | **FIXED_FALSE_GREEN / 裁定 BLOCKED** |
| R17-N1 | 015～020 锚点不可核/L2 未授权/缺事实 | 未补造页码/未换题；正式驱动消费 plan-summary 阻断（ANCHOR_NOT_VERIFIABLE） | `test_plan_summary_blockers_block_formal_even_if_cases_approved` | formal40 gate summary（exit3） | **BLOCKED（C03+法务 Q9）** |
| A02-N1 | generate 仅 8×4=32；无 160 键执行接线 | 新执行器消费 plan 键；诊断 8×4 实跑 32 键一致、32 唯一号；formal40 实跑 exit3（批准 0/40，0 主记录）；160 唯一主记录待签认 | TestFormalPlanExecution（结构 exit2、业务 exit3、160 唯一合成、重试不覆盖、意外异常 BLOCKED、覆盖守卫） | after-diagnostic8 32 execution_ids；formal40 gate summary | **FIXED_WIRING / 正式执行 BLOCKED（业务签认）** |

## 5. 跳过 / 未跑 / BLOCKED（单列）

| 项 | 原因 | 责任人 | 待办/复跑条件 |
|---|---|---|---|
| O-6 / O-7 / O-8 | 题库量纲互斥、breakdown、单位词表；本包不改题库 | A04（题库 owner） | 修订题库并升版本 → 按同名册同 SHA 复跑 |
| O-5 端到端 | C03 页级证据未合入 main（生产 `ref` 仍文档级） | C03 | C03 合入后同 SHA 复跑；预期 `DOC-EVAL-001#p1` |
| O-10 端到端 | 依赖 C03 v2 检索版本数据（换版/旧版失效） | C03 | v2 集合 + 版本数据就绪后复跑 |
| O-16 裁定 | 是否必须显式并列说明未裁定 | 数据/口径负责人 | 裁定后复跑；不得降门槛 |
| R17-N1 015～020 | 锚点不在 golden、原件错条款/缺事实、L2 未授权 | C03 + 法务/合同负责人（Q9） | 提供含条款锚点与 ≥L2 原件版本/目录 → 同题复测 |
| O-12 真实撤权 | D01 真实可撤权身份 + B02 identity 映射未交付/未合入 | D01 + B02 | 提供 `V15_EVAL_IDENTITY_MAP` + DB 用户/角色/组织 → 复跑 |
| O-11 规则 | `approved-rules.json` `rules=[]` | B02 + 业务独立审批 | `rules[]` 非空六字段合法 → 重跑 T05 diff |
| 正式 40×4（A02-N1 最终验收） | 业务批准 0/40、12 争议未裁定、11 占位未签、规则空表、N1 锚点 | D03/业务签核 | 签认齐备后 `run_fusion_formal --profile formal40` 新目录执行；160 唯一主记录 |
| 真实模型集成测试（1 skipped） | 未配 `V15_INT03_MODEL_*` 环境变量 | A04/环境方 | 配凭据后跑 `TestRealModelFusion`（本轮真实模型经独立 CLI 诊断运行，不冒充其通过） |
| 模型差异 | R17 模型 Qwen3.8-27B-4bit 当前不可用；本轮用 Qwen4-35B-A3B-4bit | 环境方/A04 | 如需与 R17 质量比较，需恢复同模型并复跑；技术对照不直接比分数 |

## 6. 未关闭原因与交接

- 见 `issue-closure.csv`、`handoff.md`、`summary.md`。
- 正式 G2：**不可签**（业务批准为空；本包不代签、不发布、不合并）。
