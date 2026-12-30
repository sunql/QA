# A03 · 下游交接（A04 / D03 / D01 / C03）

> 本文件只交技术侧接口、命令与待办；**不代签、不裁定业务口径、不宣称正式成绩**。
> 代码提交：`223353a1`（分支 `feat/a03-fusion-runner-fix`）。

## 1. 给 A04（融合 40 题四组正式验收）

### 1.1 正式执行器（消费 A02 160 唯一键）

```bash
cd backend
.venv/bin/python -m scripts.eval.run_fusion_formal \
  --profile formal40 \
  --plan-rows <A02>/plan-rows.jsonl \
  --plan-keys <A02>/plan-keys.jsonl \
  --plan-summary <A02>/plan-summary.json \
  --cases scripts/eval/fixtures/fusion/cases.jsonl \
  --approved-rules <D03 approved-rules.json> \
  --out-dir <全新目录> \
  --db-url postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_<独立库> \
  --model-ref <已登记模型名> \
  --doc-scenario normal
```

- 退出码：`0` 通过 / `1` 失败或缺键 / `2` 结构非法或拒绝覆盖 / `3` 业务未签认（正式口径阻塞、不调模型、不写主记录）/ `4` 模型或依赖不可用。
- 产物：`runs.jsonl`（主记录 attempt=1 唯一；重试 `attempt>=2` 不覆盖失败）、`results.jsonl`、`run-steps.jsonl`（逐步骤退出码）、`formal-run-summary.json`（键集合比对、唯一执行号/会话号、缺键、状态分布）。
- 正式 40×4 执行前置（当前均未满足）：业务批准 40/40（`review_status=approved` + `reviewer_ref` 非空）、12 争议裁定、占位真值、015～020 锚点可核（C03/法务）、`approved-rules.json` `rules[]` 非空且六字段合法、`user=甲` 真实身份映射。
- **禁止**用 8×4 预跑外推正式成绩；诊断结果只作技术对照。

### 1.2 评分器（`fusion-scorer-v1.5.0`）口径变化

- **O-9 逐模式期望**：正式题库须由 A04 明确写入 `deny_modes`（或 `expected_decision_by_mode: {"00":"deny", ...}`）；未写 ⇒ 回退题级 `expected_decision`，**不隐式推导**。文档事实题在答案增强关闭模式（00/01）无文档依据 ⇒ 正确行为为拒答；A04 裁定是否写入题库契约并升版。
- `decision` 语义：只表达答/拒，不再把「答错值」记成 `deny` ⇒ 错答计 `VALUE_MISMATCH`（旧批次曾误报 `ANSWER_REFUSED`）。
- deny 泄真检查：忽略行首列表编号与日期，改查期望真值数字（含 0.3↔30 百分数换算）/供应商名/证据引用串。
- **O-6/O-7/O-8 仍 BLOCKED（A04 题库 owner）**：013/014 量纲互斥（均 0.3，但一为 0.3% 一为 30%）、013 `breakdown.per_day=0.003` 与 `value=0.3` 差 100 倍且生成契约无 breakdown、`unit=比例` 与原文 `%` 词表不一致。修复后请升题库版本并重跑同题。
- **O-16 冲突**：运行器数值对照已改按期望行 `tolerance`（去掉写死 0.5 假绿）；`mentionsConflict` 措辞断言保持严格（不一致/冲突/相左/以查询结果为准）。是否必须显式并列说明由数据/口径负责人裁定；裁定前不得降门槛。
- 旧评分报告（`fusion-scorer-v1.4.0`）保留原貌；如需对照旧版本，按版本号归档。

### 1.3 正式评分命令

```bash
.venv/bin/python -m scripts.eval.run_fusion_v15 samples --out <新目录>/samples.jsonl
.venv/bin/python -m scripts.eval.run_fusion_v15 score \
  --cases <cases.jsonl 或 samples.jsonl> --results <runs/results.jsonl> \
  --out <score.json> [--allow-unapproved]
```

> `samples.jsonl` 的合同题 `toCase()` 已带 `deny_modes: ["00","01"]`；正式 40 题请以题库契约为准。

## 2. 给 D03（审批/发布）与 D01（隔离身份）

- 规则：`approved-rules.json` 须 `schemaVersion=v152-r13/1.0`、`rules[]` 非空且六字段完整（`ruleCode/formalVersion/effectiveFromUtc/effectiveToUtc/approvedBy/source`）；空表/撤销/冲突/过期均 fail-closed（B02 契约）。
- 身份：本包 `_evalUser` 已按 `identity_ref` 构造 role/org（`role=legal` 不再固定 purchaser）；**真实授权面**仍需：
  1. B02 `identity.py` 合入；
  2. 提供 `V15_EVAL_IDENTITY_MAP`（含 `role=purchaser;org=A;user=甲` 精确条目）；
  3. 对应 DB 用户/角色/组织真实授予（可撤权隔离身份）。
  未配置映射时仍使用构造身份 ⇒ **O-12 保持 BLOCKED**，不得宣称真实撤权已验。
- 诊断/正式运行须用全新输出目录与独立测试库（禁止 5433/生产）；`--resume` 才追加；不吞退出码。

## 3. 给 C03（引用锚点 / 版本）

- 本包已交付消费侧 `backend/scripts/eval/fusion/citation_locator.py`：证据 `ref` 页级优先；文档级 + `sourceRef.page` 正整数 ⇒ `DOC#pN`；无页码/`-1`/0 ⇒ 文档级不猜页；读取 `versionId/parseRunId/blockIds`（缺省 `unknown`，不回落最新版）；审计写主记录 `retrieval_versions`。
- C03 合入后请重跑诊断/正式（同 SHA）：预期 `DOC-EVAL-001` 页级引用 `DOC-EVAL-001#p1`、O-5 的 `CITATION_ANCHOR_MISMATCH` 结构性消失；旧版本失效/换版定位（O-10）须在 v2 检索集合（`DOCUMENT_VECTOR_COLLECTION=v2`）与真实版本数据上复测。
- 015～020 锚点（R17-N1）仍依赖 C03 提供含条款锚点与 ≥L2 身份的原件/目录；本包不补造页码、不换题。
- 主记录新增 `retrieval_versions`（加性字段）；`results.jsonl` 契约不变。

## 4. 给 A02 / 下游复测

- 未修改 A02 `v152_formal_plan*.py` 与 `run_fusion_v15.py`；本包执行器独立 CLI（`scripts.eval.run_fusion_formal`），消费 A02 `plan` 产物（`plan-rows.jsonl` / `plan-keys.jsonl` / `plan-summary.json`）。
- 计划一致性：诊断口径 8 题×4=32 键；正式 40×4=160 键；结构非法 exit 2、业务未签认 exit 3；`keys_match_plan` 布尔与缺键列表纳入 summary。
