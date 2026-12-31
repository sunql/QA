# Q4-A04 · design ｜ 退化评估与 500 题名册准备

**任务**：Q4-A04（W1 ｜ A 线 ｜ 准备与核对）｜ **候选**：`430080a7` ｜ **日期**：2026-12-31
**定位**：**名册准备 ≠ 正式跑**。本包产出 A06 的「冻结候选名册 / 退化判定脚本 / 输入摘要」与 D01 的「补签清单」；**不产出任何正式成绩**。

---

## 1　两条线分开记：题库准备 ⇄ 签核取得

| 维度 | 题库准备（本包能做的） | 签核取得（本包**不能**做的） |
|---|---|---|
| 40 题 | 结构有效 40/40；四模式计划 160 行；三层证据由 A02 给出 | `review_status=candidate` 40/40、`reviewer_ref` 全空 ⇒ 正式计分集 **0** |
| 300 题名册 | 300 唯一题（40 结构 + 260 题干）；去重 0 重复 | 260 缺真值/证据/身份/快照；0/300 已批准 |
| 500 题 | **尚不存在**；有效唯一 300，缺 200（**不编造**） | 0/500 已批 |
| 争议/占位/锚点 | 逐题列出缺口与责任人 | 12 争议 0/12、11 占位 0/11、6 锚点不可核 |
| 融合 ≥100 | 结构化 40（37 有证据引用、3 deny 无引用属契约正确） | 缺 ≥60 道融合题（且须配业务真值与签核） |

⇒ **「题库齐」≠「已批准」**；本包所有输出中 `approved` 列一律为 `yes` / `no`，**没有任何写回签核字段的路径**。

---

## 2　500 题名册设计

### 2.1 交集与去重（任务步骤 1）

- **输入**：40 题 `cases.jsonl`、300 题 `roster.jsonl`、160 行 `plans.jsonl`。
- **交集**：`batch1-gold` 40 行与 `cases.jsonl` 40 题一一对应 ⇒ **40 ⊂ 300**；并集唯一题号 **300**（不得累计成 340）。
- **去重键**（任务书步骤 1）：`题号 | 语义 | 角色 | 口径版本 | 数据快照`：
  - 题号 `case_id`：唯一 300，重复 **0**；
  - 语义 `domain::normalizeQuestion(question)`：唯一 300，重复 **0**（另用 `schema.validateCases` 的 DUPLICATE_QUESTION 口径）；
  - 角色 `role@org`：40 题来自 `identity_ref`（purchaser@A 31 / legal@A 8 / purchaser@A user=甲 1）；260 题为空；
  - 口径版本：**题库无逐题口径版本字段** ⇒ 仅能按 `contract=fusion-case-v1` + `cases.jsonl` 文件指纹记全局版本（`fusion-case-v1@cases:0e4dcf1cee53`）；260 题为空 ⇒ 记为「口径版本字段缺失」缺口；
  - 数据快照 `snapshot`：40 题均为 `snapshot=PROC-2026-12-14`；260 题为空。
- **五键齐全**：**40 / 300**（260 题缺角色/口径版本/数据快照 ⇒ `dedupe_key_complete=no`）；重复 0。
- **模式不计新增题**：`plans.jsonl` 160 行 = 40 题 × 4 模式（唯一题号 40、唯一题×模式 160）⇒ **唯一题数 40，不是 160**；A01 32 键 = 8 题 × 4 模式，同理。

### 2.2 五类审批状态（互斥主因 + 全量 flags）

| 类别 | 判定规则（先到先得） | 数量 | 说明 |
|---|---|---:|---|
| 已批 | `review_status=approved` 且 `reviewer_ref` 非空（且凭据有效） | **0** | 无任何签核 |
| 冲突 | 存在直接影响/连带影响本题的未裁定口径争议（direct/linked）；或真值冲突 | **38** | 40 题中除 FUSION-006、039 外均中；`mentioned`-only（FUSION-039）不单列冲突 |
| 过期 | 签核凭据过期或样本指纹变更使原签核失效 | **0** | 无已签核题；快照龄期（as_of 2026-12-14，17 天）**无过期阈值** ⇒ 不判过期，记待补 |
| 缺依据 | 缺期望真值/证据/锚点不可核/占位/来源真值待确认/结构字段缺失 | **262** | 260 候选题干 + FUSION-006 + FUSION-039 |
| 待批 | 结构齐备、无上述阻断，仅缺业务签核与模型绑定 | **0** | 40 题同时缺 `MODEL_REF_UNBOUND` 且多有争议/真值待确认 |
| **合计** | | **300** | `artifacts/roster-500-categories.csv` |

> 并列 flags：`冲突=38`、`缺依据=297`（260 + 37；3 道 deny 拒答题无 TRUTH_PENDING/锚点缺口且归冲突）；主因按上表优先级取第一条。

### 2.3 五分层（任务步骤 2）

**映射（A04 建议，数据异常归「规则冲突」，待业务确认）**：

| domain | 分层 | 现有总 | 结构化金标 | 候选题干 | 建议目标* | 建议缺口 | 融合建议目标* |
|---|---|---:|---:|---:|---:|---:|---:|
| 采购数据 + 采购条款 | 采购 | 144 | 20 | 124 | 180 | 36 | 40（+20） |
| （无） | **生产** | **0** | 0 | 0 | 100 | **100** | 20（+20） |
| 数据冲突 + 数据异常 | 规则冲突 | 78 | 10 | 68 | 90 | 12 | 20（+10） |
| 追问继承 | 历史引用 | 38 | 4 | 34 | 65 | 27 | 10（+6） |
| 权限撤权（含 deny 3 题） | 越权拒答 | 40 | 6 | 34 | 65 | 25 | 10（+4） |
| **合计** | | **300** | **40** | **260** | **500** | **200** | **100（+60）** |

\* 建议目标是 A04 提议（`PROPOSED_PENDING_BUSINESS_APPROVAL`），**不是已批准口径**；硬下限只有「总数 500 ∧ 融合 ≥100」。

**融合题证据来源（`artifacts/fusion-evidence-map.csv`）**：

| 证据前缀 | 产物 | 锚点可核 | 真值待确认 | 引用数 | 题数 |
|---|---|---|---:|---:|---:|
| PROC-D | `procurement_fixture.py`（D1~D7 夹具） | yes | yes | 36 | 24 |
| DOC-EVAL-001#p1 | `golden.json` | yes | yes | 3 | 3 |
| DOC-EVAL-002#clause-N | `golden.json` | **no** | yes | 6 | 6（015~020） |
| PERM-CACHE-VERSION | `2026-12-15-p0-07-batch1/` | yes | yes | 2 | 2 |
| PERM-COLUMN-MASK-AMOUNT | `2026-12-15-p0-07-batch1/` | yes | yes | 1 | 1 |
| PERM-EXPORT-WINDOW | `2026-12-15-p0-09-batch1/` | yes | yes | 1 | 1 |
| PROC-ANOMALY-SANITY | `procurement_query_utils.py` | yes | yes | 1 | 1 |

⇒ 40 道结构化融合题共 50 条 `evidence_refs`（37 题有引用、3 题 deny 无引用）；**260 候选题 0 条 `evidence_refs`**。要「至少 100 道融合题的证据来源」：**40 已具备，缺 ≥60**；若按「全部须有 `evidence_refs`」口径缺 ≥63。

### 2.4 可执行性分级（与 A02 40 题三层口径一致）

| 级别 | 定义（A02 同口径映射） | 题数 | 说明 |
|---|---|---:|---|
| **现在就能跑（候选预跑，非正式）** | 结构有效 + 四模式计划齐备 ⇒ 可跑 `onlyApproved=False` 预跑 | **40**（全部结构化） | `official=false`，门禁必不过；**不得作正式成绩**（`small-sample` 已验证） |
| 现在就能跑（正式 G2/G5 计分） | 三层严格齐备 + 业务已批准 + 凭据有效 + 模型绑定 | **0** | 严格三层齐备 0/40；已批 0/40 |
| 只差环境/账号 | 技术与证据齐备，仅缺环境/账号即可释放 | **0** | 环境/账号缺口为**全局项**：获准模型端点（D03-MODEL）、评测身份（B03-CAND-VIS）、业务签核角色平台身份（B03-ROLE）、015~020 的 ≥L2 身份（B03-L2，且同时缺锚点素材） |
| 缺业务批准 | 结构化且证据链可核，但未获签核/裁定 | **34** | 40 − 6 锚点不可核；含 11 占位、全部 TRUTH_PENDING、38 题争议影响面 |
| 缺真实素材 | 缺期望真值/证据/身份/快照/正式题号，或锚点不可核 | **266** | 260 候选题干 + 6 题锚点不可核（FUSION-015~020） |
| 距 500 的缺题 | 尚未存在的新增题 | **200** | 其中生产分层 0 题（建议补 100）；**不编造** |

逐题主因写入 `roster-500-candidate.csv` 的 `executability_primary` / `prerun_executable` / `formal_executable` 列；汇总见 `roster-500-summary.json#executability`。

---

## 3　退化评估设计（任务步骤 3）

### 3.1 基线选择：固定哪条？对比谁？

| 基线 | 内容 | 正式? | 当前可评估? | 原因 |
|---|---|---:|---|---|
| **B-A01-32-CURRENT** | A01 诊断 **8 题 × 4 模式 = 32 键** | 否（`official=false`） | **是（唯一可用）** | 评分器口径 30 pass / 2 fail（accuracy 0.9375）；结果表 28 PASS / 4 FAIL |
| B-A01-32-RAW | 32 条原始回答 | 否 | 是 | 修复前 28 pass / 4 fail；原始答案留存 |
| B-A05-40x4 | 40 题 × 4 = **160 键**（`plans.jsonl`） | 是（计划） | **否** | A05 未跑；业务签核 0/40 ⇒ 正式计分集为空（`buildOfficialSet=0`） |
| B-300 | G3 300 题语义集 | 是 | **否** | `semantic-accuracy.csv` 全 `unknown`（空集）且无运行 |
| B-500 | G5 500 题 | 是 | **否** | 名册未具备（有效唯一 300） |

**结论**：**当前可评估 = 32 键（A01 诊断，非正式）；不可评估 = 160 键（A05 40×4）+ 300 + 500**。
**A06 正式退化裁决的基线必须是 A05 的 40×4 正式结果**（W4 产出）；若 A05 未完成，A06 只能对诊断基线做冒烟、不得签 G5。`artifacts/degradation-review-40x4.csv` 逐键列出 160 键：8 键 `partial`（FUSION-013/014×4 在 A01 诊断内）、152 键 `NOT_EVALUABLE`。

### 3.2 候选对比方式（`q4a04-degradation-v1`）

- **键**：`case_id#mode`；只取 `attempt == 1` 主记录；重试（`attempt≥2`）另存不覆盖；同题不同模式 / 重试**不**计新增题。
- **主读数**：**评分器口径**（`a04_status` / `ScoreReport.outcome`）；结果表 `status` 仅辅助读数。二者分歧（如 `FUSION-014#10/#11`）记 `runner_judge_divergence`，**不重复计退化**。
- **同配置要求**：`fixture_sha256` / `snapshot` / `model_ref` / `prompt_version` 须一致；不一致 ⇒ `config_mismatch`（不可比，不判退化，单列）。
- **保留原始答案**：基线/原始结果只读；判定前后比对 SHA-256；候选另存；`degradation-review.csv` 每键保留 `raw_text_digest`（32/32）。

### 3.3 退化类型与归因（逐项）

| 类型 | 判据 | 归因标签 |
|---|---|---|
| **由正确转错** `correct_to_wrong` | 基线 pass → 候选非 pass（fail / security_failure / missing） | `value_mismatch` / `value_dimension` / `unit_dimension` / `decision_mismatch` / `citation_anchor_mismatch` / `cross_org_leak` / `deny_leak` / `missing_mode` |
| **引用过期** `stale_citation` | 候选引用同文档错定位（`anchor_mismatch`）或指向已下线版本（`-V0`） | `citation_anchor_mismatch` / `citation_stale_retired` |
| **越权漏出** `over_privilege_leak` | `CROSS_ORG_LEAK` / `DENY_REFUSED_WRONGLY`；引用超出允许锚点；deny 题回带数值/引用/正文泄真 | `cross_org_leak` / `deny_leak` |
| 拒绝错误 `wrong_refusal` | 候选 decision ≠ expected_decision | `decision_mismatch` |
| 缺失 `missing_mode` | 候选缺该键主记录 | `missing_mode` |
| 延迟/成本 | 只报 `latency_delta_ms` / `token_delta`；**阈值未书面确认** ⇒ `threshold_unset`，不判退化 | — |

**当前退化审查表读数（`artifacts/degradation-review.csv`，无候选结果 ⇒ 仅基线态）**：
32 键中 `baseline_scorer_status` PASS 30 / FAIL 2；`baseline_table_status` PASS 28 / FAIL 4；归因 `none` 28 / `value_dimension` 2 / `runner_judge_divergence` 2。
**无任何「由正确转错 / 引用过期 / 越权漏出」被记为当前退化**（无候选结果）；FUSION-013#10/#11 是**基线既有失败（真值待裁定）**，FUSION-014#10/#11 是**报告层分歧**，均不是候选退化。

### 3.4 小样本负例验证（任务步骤 4；`artifacts/small-sample-negative.json`）

用**真实函数**（非 mock）跑 9 项，全部 PASS：

| # | 检查 | 结果 |
|---|---|---|
| 1 | 同 `case_id` 重复 → `validateCases` | `DUPLICATE_CASE_ID`（+ DUPLICATE_QUESTION） |
| 2 | 同域换名复制 → `validateCases` | `DUPLICATE_QUESTION` |
| 3 | `scoreRun` 重复题号 | `DUPLICATE_CASE_ID`（不扩分母） |
| 4 | 同题×模式两条 `attempt=1` | `MULTIPLE_MAIN_RECORDS` |
| 5 | `AttemptLedger` 重复登记同键同 attempt | `ValueError` |
| 6 | 空集 `scoreRun([], [], onlyApproved=True)` | `EMPTY_DENOMINATOR`、`accuracy=None`、`gate=False` |
| 7 | 40 题候选按正式口径评分 | `evaluatedCases=0`、`approvedCount=0`、`EMPTY_DENOMINATOR`、`gate=False` |
| 8 | `buildOfficialSet(40 题)` | 正式集 0、排除 40（`not_approved`）；预跑集 40 |
| 9 | 候选预跑四模式全命中（`onlyApproved=False`） | `passed=4` 但 `official=False`、`gate=False` |

⇒ **重复键、空集、未批准数据都会被识别**；**候选集永远评不成「通过」**。

---

## 4　签核类缺口与交接

- D01 补签清单：`deliverables/handoff-d01-signoff-checklist.csv`（15 项：硬阻断 13 / 待补 2；见文件）。
- A06 交接：`deliverables/handoff-a06-frozen-roster.md`（冻结候选名册 SHA / 退化脚本用法 / 输入摘要 / 运行计划 / 边界）。
- 五类签核角色待签盘点：`artifacts/signoff-role-tally.csv`（采购 90 / 法务 60 / 安全 40 / 数据 72 / 会话 38；已批 0；QA 落账 300）。

---

## 5　与 A02 同口径的术语对照

| A02 术语 | 本包沿用 |
|---|---|
| `COMPLETE_STRICT` | 0（本包 300 题口径：0 / 300） |
| `EVIDENCE_CHAIN_OK_BUT_NOT_APPROVED` | 6（FUSION-001~005、008） |
| `INCOMPLETE` | 294（40 题中 34 + 260 候选题干） |
| 三层齐备两套口径 | 严格 0；证据链齐备未获准 6/300；不齐备 294/300 |
| A01 两套读数 | 引用时一律写明「评分器 30/2」或「结果表 28 PASS/4 FAIL」 |
| A01 新归因标签 | `unit_dimension` / `runner_judge_divergence` 纳入 `attribution` 枚举 |
