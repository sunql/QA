# V1.5.2 R13 · 回退与移交（T08 / R13.C08）

- **原则**：关闭新增动作或回退前端改动，**草稿按原生命周期处置**，**保留映射审计**；不删除历史、不直接改生效表。
- **无数据迁移**：本包未新增/修改 alembic 迁移（head `0233`）⇒ 回退只涉及代码与前端动作，无 DDL 回滚。

## 1. 先关闭入口（最快止血）

1. **前端（推荐，最小回退）**：回退以下文件到基线 `fe2fe77e`：
   - `frontend/src/pages/discovery/modelingRuleSection.tsx`（删除）
   - `frontend/src/pages/discovery/ruleCandidate.ts`（删除）
   - `frontend/src/api/businessRules.ts`（删除）
   - `frontend/src/pages/discovery/ModelingPanel.tsx`、`modelingCandidateDetail.tsx`、`modelingActionModal.tsx`、`modelingColumns.tsx`、`modelingLabels.ts`
   - `frontend/src/i18n/zh-CN.ts`、`en-US.ts`（`ontologyModeling` 相关键）
   - `frontend/src/tests/ontologyModelingRule.test.tsx`（删除）
   ⇒ 界面不再显示「转业务规则草稿 / 重新发起建模」入口；普通接受 / 修改对 RULE 仍 409，无绕过。
2. **后端契约回退（可选）**：
   - `backend/app/services/ontology_modeling/modeling_review.py`：恢复 RULE 分支原文案（若保留新文案也无功能变化；仍是 409 不落草稿）。
   - `backend/app/services/ontology_modeling/modeling_prompt.py`：`PROMPT_VERSION` 与 RULE definition 契约回退到 `v3`（注意：已产出的 v4 运行记录仍可追溯其 `prompt_version`，不影响历史；回退后新运行重新按 v3 产出——**不建议**，因 v3 真实产出不可转草稿）。若只关前端入口，可保留 v4 提示（候选仍只进候选表，不生效）。
   - `backend/app/services/business_rule/rule_review.py` 与 `rule_catalog_service.py`：回退最小补强（同 code 事务级 advisory lock / 并发 409 / `NOT_PENDING.draftRef` / 文档过期 404）到基线；既有 B2 行为（201 DRAFT + 追踪）不变。
   - **不关闭** `POST /api/v1/business-rules/from-candidate/{candidateId}`（B2 既有契约，被审批/追踪依赖；如需彻底停用应按 B2 回退方案隔离，不在本包擅动）。
3. **业务处置**：已生成且未发布的规则草稿按 B2 既有生命周期处置：
   - 未审批草稿 `DRAFT`：由规则管理员在 B2 流程中撤回 / 不予审批；或保留待后续正式流程处理。
   - `APPROVED` 未发布：不自动生效（`evaluate` / registry 只认 `PUBLISHED`）；可退回编辑或不予发布。
   - 已发布 `PUBLISHED`：按 B2 `retire` / `rollback` 既有流程恢复上一版（本包不自动发布，正常回退不应出现已发布的行）。
   - 候选状态 `ACCEPTED` + `draftRef`：**保留**（映射审计），不删除候选 / 事件。

## 2. 保留映射审计（不得删除历史）

- `modeling_candidate.draft_ref = rule:{code}@{version}`、`decided_by / decided_time / decision_note`；
- `modeling_candidate_event` `ACCEPTED` 事件（`snapshot.reviewLink` 含 candidateId / sourceRefs / inputVersion / acceptedBy/At）；
- `business_rule_set.note` 的协议 JSON（`v152-rule01/1.0` 溯源：候选 id、来源坐标、输入版本、payload 摘要）；
- 审计 outbox（`business_rule_set_created` 等 transition）；
- 候选/规则草稿的读接口（`GET /ontology-modeling/candidates/{id}`、`GET /business-rules/{code}/review`）持续可查。
- 不删除历史；**禁止**直接删除 `business_rule_set` 行或改写候选事件。

## 3. 回退后复验

1. `grep -rn "转业务规则草稿\|business-rules/from-candidate" frontend/src` ⇒ 0 命中（若仅回退前端）；
2. 普通接受 RULE 仍 409 `ONT08_EDIT_NOT_DRAFTABLE`，不写 `knowledge_draft_change` / `business_rule_set`；
3. 既有 B2 套件（`test_v152_rule_01_ai_review.py`）与 ONT-08 套件（`test_v152_ont08_modeling.py`、`test_v15_ont08_modeling.py`）回归通过；
4. 数据库：无新增迁移，`alembic_version` 仍 `0233`；已生成草稿仍在且状态未被加重；
5. 映射审计仍可查（候选 `draftRef`/事件、规则 `review` 溯源）。

## 4. 责任人 / 触发条件

- **触发**：发现越权转换、错误正式发布、不可恢复数据变更、或业务要求下线该动作。
- **执行**：C4（前端 / 建模）+ B2（规则契约）；**不得**自行操作生产；生产回退由发布负责人按冻结版本与回退窗口执行。
- **回退窗口**：与 V1.5.2 第三批发布方案一致；本包不涉及生产启用。
