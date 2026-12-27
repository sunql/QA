# V1.5.2 R13 · 设计（design）

- **日期**：2026-12-27
- **状态**：已实现（本地分支；未 push / 未合并 / 未部署）

## 1. 边界与不变量

1. **只创建规则草稿**：专用动作复用 B2 `POST /api/v1/business-rules/from-candidate/{candidateId}`（201 `RuleCandidateReviewRead`），只落 `DRAFT` 规则版本；不写本体、不自动审批、不发布、不执行。
2. **普通接受不处理 RULE（防绕过保留）**：`modeling_review._buildDraft` 的 RULE 分支仍抛 409 `ONT08_EDIT_NOT_DRAFTABLE`，不落本体草稿、不写生效规则；仅替换过期提示并引导专用动作（`details.dedicatedAction`）。
3. **草稿不是可执行版本**：`evaluate` / `BusinessRuleRegistry` 仍只认 `PUBLISHED`（B2 既有行为，本轮未改）；`GET /approved` 只列已发布版本；`approved-rules.json` 只列已批准已发布正式版（本轮为空 + 待办，不代签）。
4. **不改有效期规则 / 应用向导 / 决策表求值**；不新增迁移（head 仍 `0233`）；不新增写路由。
5. **隔离**：仅授权隔离测试库（5434 `qa_metadata_test_v152_r13`）；不触碰 5433 生产库；不写既有基线库（只读取证）。

## 2. 后端设计

### 2.1 建模生成（T03，C4）— 修复真实定义丢失点

- 取证：v3 提示只列 `RULE: ruleCode, ruleName, domain, definition, description`，**没有说明 `definition` 是决策表对象** ⇒ 真实模型（基线 DB 候选 22/23）产出 `definition: "自然语言句子"` ⇒ 转草稿必然 422 `RULE_REVIEW_DEFINITION_INVALID`。
- 方案：`modeling_prompt._ruleDefinitionContract()` 由 **B2 `rule_model` 同一份 SSOT** 渲染（`TABLE_KEYS` / `ROW_KEYS` / `CONDITION_KEYS` / `RULE_OPERATORS` / `RULE_NULL_POLICIES` / `RULE_SEVERITIES` / `FIELD_CATALOGS` 各域字段），注入 system 提示；`PROMPT_VERSION` → `ont08-modeling-v4`（契约变更必须升版号，单测钉住）。
- 保存 / 序列化：`modeling_service._upsertCandidate` 原样存 `payload`（JSONB）；`GET /candidates` / `GET /candidates/{id}` 原样回读 ⇒ 集成用例断言 definition 对象逐字段相等（无丢字段）。
- **模型未生成有效定义时的入口**：前端 `ModelingRuleSection` 本地检查 `payload.definition`（缺失 / 非对象 / JSON 字符串解析失败 / 空），提前禁用「转业务规则草稿」并写明原因；提供「重新发起建模」按钮，按该候选 `runId` 对应运行预填 `sourceId` / `tableNames` / `documentIds` 打开发起建模弹窗（不伪造样本、不绕过模型重新生成）。

### 2.2 B2 转换契约最小补强（T06/T05，B2 责任域）

> 保持既有行为（合法路径 / 状态码 / 201 契约不变），仅补并发与可见性边界：

- **并发 / 双击 / 超时重试**：
  - 同一候选：`_loadForUpdate`（`SELECT … FOR UPDATE`）串行化；第二请求读到 `status=ACCEPTED` ⇒ 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING`，`details.draftRef` 给出已有草稿引用（`rule:{code}@{version}`）⇒ 可回到已有草稿；不重复建单、不重复事件。
  - 不同候选撞同一 `ruleCode`：**事务级 advisory lock**（`business_rule_service.lockCode` = `pg_advisory_xact_lock(hashtext('business_rule_set:{code}'))`）把「检查在途草稿 + 算 nextVersion + 插入」串行化（否则两事务都先判 `openDraft` 为空、后一个 `nextVersion` 看到 1 会算成 2 ⇒ 同 code 两个在途草稿；并发用例首次运行实际复现了 `[201,201]` 并捕获该竞态）。既有唯一约束 `(code, version)` + `submitCandidate` 捕获 `IntegrityError` ⇒ `rollback`（候选保持 PROPOSED）+ 409 `RULE_REVIEW_DRAFT_EXISTS`（不再 500）作为第二道兜底。**不按名称猜同一候选复用**：仅报明确冲突。
- **过期 / 不可见来源（C05）**：`_assertSourcesStillVisible` 在加载候选后检查 `source_refs` 的 `documentId` 对应 `DocumentCatalog`：非 `ACTIVE` 或 `ai_context_enabled=false`（或文档行缺失）⇒ 与 ONT-08 建模读面同口径按「不存在」返回 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`（不泄露存在性 / 不暴露来源坐标）。表维度在 admin 路由是全表旁路（与 `modeling_redaction` 口径一致），本轮不扩权。
- **错误契约（C05）**：不存在 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`；已驳回 / 已作废 / 已接受 409 `RULE_REVIEW_CANDIDATE_NOT_PENDING` + `status` + `draftRef`；无来源 422 `RULE_REVIEW_SOURCE_REQUIRED`；缺定义 422 `RULE_REVIEW_DEFINITION_MISSING`；非法定义（非法运算符 / 跨域字段 / 非对象 / 非 JSON）422 `RULE_REVIEW_DEFINITION_INVALID` + issues；编码不一致 422 `RULE_REVIEW_CODE_MISMATCH`；超长 422 `RULE_REVIEW_CODE_TOO_LONG`；已有未发布草稿 409 `RULE_REVIEW_DRAFT_EXISTS`；非 RULE 422 `RULE_REVIEW_CANDIDATE_NOT_RULE`。响应只含脱敏状态 / 候选 id / 规则编码，不含堆栈 / SQL / 路径。
- **权限**：写面 `requireAdmin` 不变（普通用户 403）。

### 2.3 普通接受提示（T05）

`modeling_review.py` RULE 分支消息改为：
「RULE 候选不能走普通接受 ⇒ 请改用「转业务规则草稿」专用动作（`POST /api/v1/business-rules/from-candidate/{candidateId}`）；该动作只生成规则草稿，不写本体、不自动审批或发布」
`details` 保留 `code=ONT08_EDIT_NOT_DRAFTABLE` / `candidateType=RULE`，移除 `pendingPackage`，新增 `dedicatedAction`。普通接受 / 修改仍 409 且零写入。

## 3. 前端设计（C4）

### 3.1 专用动作（T04）

- API：`api/businessRules.ts::createBusinessRuleFromCandidate(candidateId)` → `POST /business-rules/from-candidate/{id}`，body `{}`，`silentErrors: true`；类型 `RuleCandidateReviewResult`（`protocolVersion / candidateId / draftRef / rule{code,version,status,…}`）。
- 入口：展开候选详情（`modelingCandidateDetail.tsx`）→ `ModelingRuleSection`（仅 RULE 渲染）：
  - 一句话动作说明：「只生成规则草稿，生效版不变；不会自动审批或发布。」
  - 规则定义状态中文展示（已提供 / 缺失 / 不可用）+ 前置禁用原因（状态非 PROPOSED / 无来源 / 缺定义 / 定义非法）。
  - 「转业务规则草稿」按钮 → 确认弹窗（`modelingActionModal` `kind="rule"`；无备注输入，因为 B2 契约不接受 body）→ 201 后：
    - 顶部成功提示映射 `rule.code` / `rule.version` / `rule.status`（中文：草稿/已批准/已发布/已归档，未知回退原值）/ `draftRef` / 候选号；
    - 重新加载候选与基线 ⇒ 原候选行显示「已接受」+ `draftRef=rule:CODE@N`；展开详情给出「规则 CODE 第 N 版（草稿）」与规则审阅指引（不进入本体草稿页）。
- 行内普通接受 / 修改仍禁用（`aria-disabled=true`），提示改为引导展开详情使用专用动作；合并 / 驳回不受影响。

### 3.2 状态与竞态（T05）

- **忙态**：弹窗确认按钮 `okButtonProps.loading`（**不用** antd `confirmLoading`，后者在加载时吞掉取消，用户无法切换候选）。
- **失败保留输入**：catch 仅弹错误、不清空 `note` / `patchText` / `mergedIntoKey`，弹窗保持打开可修改重试。
- **切换候选取消迟到响应**：`actionSeqRef` 在 `openAction` / `closeAction` / 切换范围 / 提交开始时递增；每个提交捕获序号，响应返回若序号已变则丢弃（不关新弹窗、不写成功回执、不刷新提示）。
- **错误提示**：`describeError` 拼「处置失败：<后端原文>（<原码>）（<中文怎么办>）」（原码已包含在原文时不重复）；`errorHintFor` 映射 `RULE_REVIEW_*` 全部错误码 + 既有 `ONT08_*` / 403。
- **双语**：`i18n/zh-CN.ts`、`en-US.ts` 的 `ontologyModeling.*` 同步新增键；新增测试断言键集完全一致且无空值。
- **界面规范自检**：枚举中文（候选类型 / 状态 / 规则版本状态）、契约标识符旁注（`rule:CODE@N` 旁给中文解释）、顶部说明/动作一句话说明、无新增输入项、前置禁用覆盖后端前提（类型 / 状态 / 来源 / 定义缺失与不可解析）、错误中文+可操作 + 保留原码。

## 4. 替代方案与取舍

| 议题 | 备选 | 取舍 |
|---|---|---|
| RULE 候选如何进入规则审阅 | A. 普通 accept 内部直接转规则草稿；B. 新增独立端点；C. 复用 B2 既有 `from-candidate` + 前端专用动作 | **选 C**：不重写流程、不扩权、保留「普通接受不处理 RULE」的防绕过；B2 契约/权限/追踪已就绪 |
| 缺定义 / 非法定义 | A. 前端私下拼定义；B. 后端新增 patch 定义接口；C. 旧候选不可转 + 提供「重新发起建模」入口 + v4 提示修复生成 | **选 C**：不伪造样本、不新增接口；从生成点修复；旧候选走重新生成 |
| 同规则编码并发 | A. 按 code 复用已有草稿；B. 唯一约束 + 显式 409 冲突 | **选 B**（任务「不按名称猜同一候选」）：不把两个候选混成一单 |
| 过期文档来源 | A. 不检查（admin 可凭 id 转换）；B. 与建模读面同口径 404 | **选 B**：与 ONT-08 撤权口径一致、不泄露来源坐标；不影响既有表来源样本 |

## 5. 无数据模型 / 无迁移

- 不新增 / 修改 alembic 迁移（head `0233`）。
- 复用 `business_rule_set.note` 溯源 JSON、`modeling_candidate.draft_ref / decision_note`、事件表；无新表 / 新列 / 新索引。
