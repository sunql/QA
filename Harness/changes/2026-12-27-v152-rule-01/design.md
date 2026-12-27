# V1.5.2 B2 · RULE-01 决策表与应用、AI建议联调 —— 设计

## 0. 一句话

**沿用 V1.5.1 的版本化决策表（只判定不执行 / 冲突挡发布 / 四眼审批 / 跨实例失效），
增量补一条「C4 AI 规则候选 → 人工审阅 → 规则版本」的可追踪通路：**
候选转审阅**只生成 DRAFT 规则版本**（不审批 / 不发布 / 不执行 / 不写生效版），
候选 ID / 来源 / 输入版本写入规则版本溯源；未获准规则**保持旧行为**；
获准（PUBLISHED）规则清单 + 命中原因以 `rule-review.json`、`replica-check.csv` 交 A4/A5/C4。

## 1. 协议版本与角色

| 项 | 值 |
|---|---|
| 协议版本 | **`v152-rule01/1.0`**（`rule_review.REVIEW_PROTOCOL_VERSION`） |
| 规则维护入口 | 既有 `business_rules` REST（无独立前端维护页 ⇒ 已核实：API 可完成审阅；业务自助 UI 需求**登记待确认**，本包不新增前端） |
| 写角色 | **admin**（建草稿 / 编辑 / 审批 / 发布 / 下线 / 回退 / 候选转审阅） |
| 审批 | 四眼：`approved_by != created_by`；审批绑定 `approved_digest` |
| 读角色 | 既有规则读/求值/试算：登录即可；**新增审阅视图**（含候选溯源）：**admin**（与 ONT-08 候选读面同档，未确认候选不得当结论） |
| 消费角色 | **A4/A5 仅消费 `status = PUBLISHED` 的规则版本**（A4 设计器目录/清单校验已要求 PUBLISHED/ARCHIVED；本包不改其契约） |

## 2. 候选 → 规则版本（Δ 核心）

### 2.1 输入约束（C4 `modeling_candidate`，`candidate_type = RULE`）

- `status` 必须为 `PROPOSED`（`INVALID` / 已处置 / 已接受 ⇒ 拒绝，防覆盖决定与重复处置）；
- `source_refs` 非空（沿用「无来源不自动采纳」）且**只含坐标**（表 / 列 / 文档 id + 版本，不含原文）；
- `payload` 沿用 C4 `ALLOWED_PAYLOAD_KEYS[RULE] = {ruleCode, ruleName, domain, definition, description}`；
- `payload.definition` 必须为决策表定义对象（或可解析为对象的 JSON 字符串），可在缺失
  `code/name/domain/description` 时由 `ruleCode / ruleName / domain / description` 补齐；
  若 `ruleCode` 同时存在则须与 `definition.code` 一致；
- 校验复用既有 `rule_model.parseTable`（无权字段 / 脚本表达式 / 运算符白名单 / 类型 /
  重复与同级冲突）⇒ **候选不是旁路，非法定义一律拒绝**（422，带 `issues` 明细）。

### 2.2 端点

| 方法 | 路径 | 权限 | 作用 |
|---|---|---|---|
| POST | `/api/v1/business-rules/from-candidate/{candidateId}` | admin | 规则候选转人工审阅：**只生成 DRAFT 规则版本**并建立双向追踪 |
| GET | `/api/v1/business-rules/{code}/review?version=` | admin | 审阅追踪：规则版本 + 候选溯源（ID/来源/输入版本/事件）+ 审批发布结果 + 行级命中原因 |
| GET | `/api/v1/business-rules/approved` | admin | **获准规则清单**（仅 `PUBLISHED`）+ 溯源 + 命中原因 |

> 既有端点（建草稿 / 编辑 / 审批 / 发布 / 下线 / 回退 / 求值 / 试算 / diff）**行为不变**。

### 2.3 追踪字段（不新增迁移 ⇒ 用既有 `business_rule_set.note` 存协议 JSON）

`business_rule_set.note`（0228 已建、此前未用）存规范化 JSON：

```json
{
  "protocolVersion": "v152-rule01/1.0",
  "candidateId": 12,
  "candidateType": "RULE",
  "candidateTargetKey": "rule:PUR_DELIVERY_DUE",
  "candidatePayloadDigest": "<sha256 canonical payload>",
  "candidateReason": "从 T_PO 结构抽取的逾期判定规则",
  "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
  "conflicts": [],
  "similarObjects": [],,
  "inputVersion": {
    "runId": 7, "scopeKey": "...", "modelVersion": "...", "promptVersion": "...",
    "sourceIds": [...], "tableNames": [...], "documentIds": [...]
  },
  "acceptedBy": "admin-user", "acceptedAt": "2026-12-27T00:00:00+00:00"
}
```

- 规则侧：`note` 的溯源 JSON **只读**（不改写定义/摘要）；审批结果 = 规则版本既有列
  `status / digest / approved_digest / approved_by / approved_at / published_by / published_at / effective_from / effective_to`；
- 候选侧：`modeling_candidate.status = ACCEPTED`、`draft_ref = "rule:{code}@{version}"`、
  `decided_by / decided_time / decision_note`，并写 `modeling_candidate_event`（`ACCEPTED`，快照含 `reviewLink`）；
- **同一事务**：规则版本 + 候选状态 + 事件 + 审计 outbox 一次提交（避免「孤立副本 / 有规则无追踪」）；
- `draft_ref` 长度上限 64 ⇒ 候选 `ruleCode` 须 ≤ 48（否则 422 可操作错误，见下）。

### 2.4 状态与不变量

```
candidate: PROPOSED ──(from-candidate)──► ACCEPTED
rule:      DRAFT ──approve(四眼)──► APPROVED ──publish(冲突闸门)──► PUBLISHED ──retire/rollback──► ARCHIVED
```

1. **候选不自动执行**：`from-candidate` 只落 `DRAFT`；不审批、不发布、不触发外部动作；
2. **未获准不影响执行**：`evaluate` / `BusinessRuleRegistry` 只认 `PUBLISHED`；DRAFT/APPROVED 期间
   默认求值仍走旧生效版（没有已发布版则 404，不返回空命中当成功）；
3. **同级冲突挡住发布**：候选带入的同优先级矛盾行 ⇒ `PRIORITY_CONFLICT`（带 `rowIds`，两边来源都保留），
   发布 422；规则停留在 APPROVED，生效版不变；
4. **四眼 + 摘要绑定**：审批人 ≠ 创建人；审批后改定义 ⇒ 旧批准失效（409）；
5. **跨实例一致**：发布 / 下线 / 回退在写事务内 `pg_notify`，提交才广播；
   两实例按有效期 `resolve(code, at)` 取到同一版本与同一结论；失效版本缓存查不到；
6. **无业务写入**：本链路只写 `business_rule_set` / `business_rule_trial_run` /
   `modeling_candidate(_event)` / `audit_outbox`，不写任何业务表。

### 2.5 拒绝样例与错误码

| 场景 | HTTP | code |
|---|---|---|
| 非 admin 调转审阅 / 审阅读面 / 获准清单 | 403 | 既有鉴权 |
| 候选不存在 | 404 | `RULE_REVIEW_CANDIDATE_NOT_FOUND`（message 含 id） |
| 候选类型不是 RULE | 422 | `RULE_REVIEW_CANDIDATE_NOT_RULE` |
| 候选不是 PROPOSED（INVALID / 已处置） | 409 | `RULE_REVIEW_CANDIDATE_NOT_PENDING` |
| 候选无 sourceRefs | 422 | `RULE_REVIEW_SOURCE_REQUIRED` |
| 候选 payload 缺 definition | 422 | `RULE_REVIEW_DEFINITION_MISSING` |
| definition 非对象 / JSON 解析失败 | 422 | `RULE_REVIEW_DEFINITION_INVALID` |
| ruleCode 与 definition.code 不一致 | 422 | `RULE_REVIEW_CODE_MISMATCH` |
| ruleCode 过长（>48）无法容纳追踪引用 | 422 | `RULE_REVIEW_CODE_TOO_LONG` |
| 定义校验不通过（字段无权 / 脚本 / 运算符 / 类型） | 422 | `RULE_REVIEW_DEFINITION_INVALID` + `details.issues[]` |
| 同 code 已有未发布草稿 | 409 | `RULE_REVIEW_DRAFT_EXISTS` |
| 审批人 = 创建人 | 409 | 既有四眼拒绝 |
| 发布含未决冲突 | 422 | `details.issues[]` 含 `PRIORITY_CONFLICT`（`rowIds` 保留） |

## 3. 交接字段（rule-review.json / replica-check.csv）

`deliverables/rule-review.json`（协议 + 样例）包含：
- `protocolVersion = v152-rule01/1.0`、端点、角色、状态机、拒绝样例；
- `samples.validRuleDefinition`（合法规则版本：采购判定模板，digest 可复算）；
- `samples.conflictSample`（同优先级相反结论的两行，发布预期 422 + `rowIds`）；
- `samples.hitReasons`（D1–D7 的结论 / 命中行 / 解释 / 来源轨迹）；
- `samples.candidatePayload`（C4 RULE 候选 payload 的最小合法样例）。

`deliverables/replica-check.csv`：两实例（热 / 冷）一致性核对表（同一规则版本 / 样本 / 时点，逐事实预期 vs 实际 + 状态 + 退出码）。

## 4. 下游接收口径

| 接收方 | 用到的字段 | 口径 |
|---|---|---|
| A4（APP-01 带规则发布） | `GET /business-rules/approved`、`rule-review.json` 的 `samples.validRuleDefinition/conflictSample` | 仅选 `PUBLISHED` 规则 `{code, version}`；退役 / 未发布 / 冲突未决不可选；旧审批引用变更规则须重验 |
| A5（INT-03 融合评测） | `rule-review.json` 的 `samples.hitReasons` + `GET /{code}/review` | 01 模式记录生效规则 `code@version` + 命中行 / 原因 / 输入来源 |
| C4（ONT-08 建模） | `deliverables/c4-rule-review-sample.json`（脱敏样例：候选来源 / 规则版本 / 条件 / 动作 / 冲突 / 拒绝原因）+ `POST /business-rules/from-candidate/{candidateId}` 契约 | 规则候选**转审阅**（返回 `draftRef = rule:{code}@{version}`）；只落 DRAFT；`RULE` 不走对象/关系草稿映射；C4 真实候选回收后复跑双向链路 |
| A4（APP-01） | `deliverables/a4-stable-version.json`（稳定版号 `PROCUREMENT_LINE_JUDGEMENT@1`，digest 绑定） | 仅选 PUBLISHED/ARCHIVED；未发布/退役/冲突未决不可选；旧审批引用变更版本不得直接发布 |
