# L2.02 第5行 · 缺口登记 ｜ 缺 definition 的 RULE 候选（422 RULE_REVIEW_DEFINITION_MISSING）

**任务**：Q4-D05 ｜ **日期**：2027-01-01 ｜ **环境**：5434 / `qa_metadata_test_q4d05`（5433 只读克隆）

## 1　结论

- **原断言**：缺 definition RULE 候选 → 界面禁用+写明原因+可重新发起建模；强制请求
  `POST /api/v1/business-rules/from-candidate/{id}` → **422 `RULE_REVIEW_DEFINITION_MISSING`**，
  不生成草稿，候选保持 PROPOSED。
- **本次实测**：**缺 definition 的真实 RULE 候选不存在**（素材缺口）。已实测的是**真实候选 #16**
  （克隆自 5433 的真实建模 run#1，prompt `ont08-modeling-v2`，`payload.definition` 为自然语言字符串
  「当采购单位 PO_UOM 与价格单位 PRICE_UOM 不一致时…」）：
  - 强制请求 `from-candidate/16` → **422 `RULE_REVIEW_DEFINITION_INVALID`**（"definition 不是合法 JSON"），
    不生成规则草稿，候选保持 `PROPOSED`、`draft_ref IS NULL`、`UNIT_MISMATCH_CHECK` 规则列表 `[]`；
  - 界面侧：`ruleCandidate.ts::inspectRuleDefinition` 对 `missing` 给出禁用按钮 + 原因
    `ruleConvertBlock.definitionMissing`「规则定义缺失（模型没有给出 payload.definition）⇒ 请重新发起建模」
    + `regenerate` 入口（组件单测 `src/tests/ontologyModelingRule.test.tsx` 13 passed）。
- **因此本节结果**：`待验`（不允许把 INVALID 分支冒填为 MISSING；**禁止合成候选**——见 L2.02 第7行契约）。

## 2　为什么没有素材

- 5433 克隆的真实候选 16 条里唯一 RULE 是 #16（definition 为非空字符串 → INVALID，不是「缺字段」）。
- 本包两次真实 v4 建模（`run#4` 13 条 / `run#5` 26 条）：
  - 唯一 RULE 候选 #55 `rule:PO_TOTAL_QTY_CHECK` 的 `payload.definition` 为**合法决策表对象**
    （`parseTable` 可通过 → 已用于 L2.02 #4 转 DRAFT 与 L2.04 #12 审阅发布）；
  - v4 提示（`PROMPT_VERSION="ont08-modeling-v4"`）要求 RULE 的 `payload.definition` 是决策表定义对象，
    模型据此总会给 `definition` 字段，**未产出「缺 definition 字段」的候选**。

## 3　责任角色

| 缺什么 | 责任角色 | 说明 |
|---|---|---|
| 缺 definition 的真实 RULE 候选素材（真实建模范围/提示/来源批准） | **业务建模人员**（发现源/范围批准）＋ **C 线**（ONT-08 真实建模提示与范围）＋ **环境方**（获准模型凭据/配额） | 不得以合成候选/手写 payload 冒充真实候选 |
| 发现源书面批准（A-06） | 业务建模人员 | 本次以用户 2027-01-01「授权都通过 admin 授权」前提 + 克隆 `discovery_source#1` ACTIVE 执行，无单独纸面表单 |
| 强制 422 MISSING 的回归用例 | 后端 B 线（`rule_review.py` 的 `CODE_DEFINITION_MISSING` 分支既有单测覆盖） | 待真实素材到位后按同题号复测 |

## 4　补验条件（可执行）

1. 由业务建模人员 + C 线放行一次真实 v4 建模范围（真实模型），**产出一条 `candidateType=RULE` 且
   `payload` 不含 `definition`（或为 null/空串）的 PROPOSED 候选**（禁止合成）；
2. 以 admin 身份对该候选执行 `POST /api/v1/business-rules/from-candidate/{candidateId}`；
3. 期望：HTTP **422**、`details.code == "RULE_REVIEW_DEFINITION_MISSING"`、`candidate.id` 原样；
   `GET /candidates/{id}` 仍 `PROPOSED`、`draftRef=null`；`GET /business-rules` 不新增该 code；
4. 界面复验：该候选 RULE 详情区按钮 disabled，理由文案为 `ruleConvertBlock.definitionMissing`，
   且「重新发起建模」入口可用。

## 5　证据索引

- `evidence/l2_02_and_12_rule.json` → `L2_02_row5`（from-candidate/16=422 INVALID、cand16 保持 PROPOSED）
- `evidence/l2_01_modeling_run2.json` → run#5 候选清单（唯一 RULE #55，definition 为对象）
- `logs/requests.jsonl` → `L2.02-5.from-candidate-16-invalid-def` 原始请求/响应
- `logs/vitest_ontologyModelingRule.log` → 前端 missing/invalid 禁用与重新建模 13 passed
