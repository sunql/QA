# APP-01（应用设计器）待修需求 —— 2026-12-24 用户实测反馈

> 用户在本地栈实测 `/admin/ai-applications` 后提出。
> **2026-12-25 更新**：422 根因**已查实**（见 §根因），需求 1/2 的**设计口径已定**（见 §设计），
> 实施派单见 §派单。PR #305（前端三态化 + 422 详情）已合并（main `38b1b7c6`）。

---

## 一、422 根因（**已查实**，2026-12-25）

### 复现与证据

```bash
# 不需要 token：测试 harness 直接打 preview
cd <worktree>/backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_app01' \
.venv/bin/python -m pytest app/tests/integration/test_zz_app01_repro.py -s -q
```

`POST /api/v1/ai-applications/designer/preview`，`selections.step="BASIC"`、`queryKind=null` ⇒ **422**，响应体：

```json
{
  "success": false,
  "error": "设计器配置不合法",
  "detail": null,
  "details": { "errors": [ { "field": "query.kind", "reason": "QUERY_INVALID",
                             "message": "未选择查询口径",
                             "fixEntry": "在向导第 7 步选择查询类型" } ] }
}
```

同一份「选全了」的 `selections`（`procSelections(world)`）⇒ **200**，清单正常返回。

### 链路（逐环节）

1. `ai_application_designer_build._buildQuery()`：`selections.query_kind is None`
   ⇒ 记一条 `DesignerProblem(field="query.kind", reason="QUERY_INVALID", message="未选择查询口径", fixEntry="在向导第 7 步选择查询类型")`。
2. `ai_application_designer_build.buildDesignerManifest()` 末尾 `_raiseProblems(problems)`
   ⇒ `raise ValidationError("设计器配置不合法", details={"errors": [...]})`。
3. `main.py::registerExceptionHandlers` 的 **`DomainError` 全局处理器**
   ⇒ `statusForError(exc)=422`，响应体 = `ErrorResponse{success,error,detail,details}`
   ⇒ **`detail` 恒为 `null`，结构化清单在 `details.errors[]`**。
   ⚠ **生产 `main.py` 与测试 harness 的 422 形状一致**（同一个 `DomainError` handler）⇒ 之前
   「生产没有全局 422 handler、走 FastAPI 默认 `{detail:[...]}`」的猜测**已被证伪**。
4. 前端 `client.ts::normalizeError()`：只取 `data.detail`（= `null`）与顶层 `data.error`（字符串）
   ⇒ **`details.errors[]` 被整体丢弃** ⇒ 前端**永远拿不到** `field/reason/message/fixEntry`
   ⇒ 「下方问题清单看不到」。
5. 前端 `runPreview()` 旧实现返回 `boolean`：422 异常 ⇒ `return false`
   ⇒ `handleNext` 统一提示「存在失效资源，已阻断推进」⇒ **真实原因被掩盖**。
   （PR #305 已修为三态 `ok`/`invalid`/`failed`，此项已修。）
6. **`buildDesignerManifest` 末尾也会 `_raiseProblems`** ⇒ `saveDesignerDraft`（草稿保存）**同样 422**
   ⇒ **第 1 步既不能预览、也不能存草稿** ⇒ 八步向导**根本走不下去**。

### 结论

- 422 **不是 pydantic 校验失败**，而是**领域层「还没填完」被当成硬错误**；
- 「第 1 步无法下一步」的根因 = **「未选择查询口径」在第 7 步才需要填，却被第 1 步的预览当作阻断项**；
- 「问题清单看不到」的根因 = **`normalizeError` 丢弃 `details`**（与 `detail` 字段名混淆）。

---

## 二、需求 1：向导补「负责人 / 组织范围」选择项（**在创建时维护**）

**现象**：新建应用后向导第一步显示「**负责人是空、组织范围是全组织**」。
**判定**：这两个值**不在向导里维护** ⇒ 取的是应用记录自身的默认值
（`ai_applications.owner` 未填 ⇒ 空；`organization_scope` 未填 ⇒ 默认「全组织」）。

### 后端已具备的能力（**不需要新建表、不需要迁移**）

| 能力 | 位置 | 状态 |
|---|---|---|
| `AiApplicationCreate.organization_scope` / `.owner` | `backend/app/domain/ai_application_schemas.py:28-29` | ✅ 已存在（`extra="forbid"`） |
| 创建时校验组织存在 | `ai_application_service.py:226-235`（查 `Organization.code`，不存在 ⇒ `ValidationError`） | ✅ 已存在 |
| 列组织 | `GET /api/v1/organizations`（`api/v1/organizations.py:54`） | ✅ 已存在；前端 `api/organizations.ts` |
| 列人员 | `GET /api/v1/users`（`api/v1/users.py:104`） | ✅ 已存在；前端 `api/users.ts::listUsers` |
| `ai_application.organization_scope` / `.owner` 列 | `backend/app/domain/ai_application_models.py:53-54` | ✅ 已存在 |

⚠ **缺口**：`ai_applications` **没有更新元信息的端点**（router 里只有 `POST ""` 创建，没有 `PUT/PATCH`）
⇒ **已创建的应用无法补填 owner / organizationScope** ⇒ 这正是需求 2 里「已启用但没维护」的那批应用。

### 要求

1. **向导第一步**（BASIC）增加「**负责人**」「**组织范围**」两个选择项，
   候选分别来自 `GET /api/v1/users` / `GET /api/v1/organizations`（**不是自由文本**）；
2. **创建应用时一并维护**（新建对话框里也要有这两个选择项 ⇒ 创建即写库，不再靠默认值兜底）；
3. **已创建的应用也能补维护** ⇒ 需要一个**更新端点**（`PUT /api/v1/ai-applications/{appKey}` 或 PATCH），
   校验口径与创建一致（组织必须存在）；
4. `AiAppDesignerSelections` 若要带上这两个字段 ⇒ **后端 schema 必须同步加**
   （`extra="forbid"` ⇒ 前端多传一个字段就是 422）。

---

## 三、需求 2：**已启用但未维护**的应用**要能继续往下走**

### 口径（**已定**）

> 向导是**编辑草稿** ⇒ 「**还没填**」不阻断推进，**只列入清单并标「待维护」**；
> 「**填错了 / 资源失效 / 越界**」仍然**当场阻断**；
> **发布**这一步对**任何**未解决问题（含「待维护」）**一律阻断**。

### 落地要点

1. **后端区分两类问题**（新增 `severity`：`INCOMPLETE` / `INVALID`）：
   - `INCOMPLETE` = 该字段**还没选/还是空**（`query.kind` 空、`query.dataset` 空、缺分子/分母、
     未选模型/提示词 等）⇒ **不抛异常**，随清单返回；
   - `INVALID` = 值**填了但不对**（`query.kind` 非法枚举、数据集未登记、工具已停用、
     指标未发布、提示词含凭据/SQL、引用写工具、越界字段、组织不存在）⇒ **仍然 422**。
   ⚠ **分寸**：现有验收基线（`test_v15_app_01_designer.py::test_c02_*` / `test_c03_*`）
   **断言 preview 对「工具停用 / 指标未发布 / 凭据 / SQL / 写工具」返回 422** ⇒ 这两类**必须仍是 422**，
   契约不能动。
2. **preview 对只有 `INCOMPLETE` 的 selections 返回 200**，`manifest.validation.errors` 里列出待维护项
   （带 `field/reason/message/fixEntry`）；**draft 保存不再 422**（同一处 `_raiseProblems`）。
3. **发布闸门保持不变**：`handlePublish` 走 `validateAiApplicationVersion`，
   `validateManifest` 已经能产出「缺少 query 配置 / query.kind 缺失 / 工具停用 / 指标未发布」等问题
   ⇒ 任何未解决问题都在**发布**这一步被拦住，「清单零写入」的既有判据不受影响。
4. **前端**：
   - `normalizeError` **保留 `details`**（并从 `details.code` 取业务码）⇒ 422 的字段级清单不再丢；
   - 问题清单区块的渲染条件从「`manifest !== null && manifest.validation.errors.length > 0`」
     改成「**有清单就渲染**」（422 时用 `details.errors`）⇒ 「见下方问题清单」不再空白；
   - 「下一步」遇到 `INCOMPLETE` ⇒ **放行 + 提示待维护项**；遇到 `INVALID` ⇒ 阻断并展示清单。

---

## 四、设计（实施依据）

### 后端

| 文件 | 改动 |
|---|---|
| `backend/app/services/ai_application_designer.py` | `DesignerProblem` 增 `severity` 字段（默认 `INVALID`）；`_raiseProblems` 只在存在 `INVALID` 时抛；新增 `_incompleteProblem` 或 `_problem(..., severity="INCOMPLETE")` |
| `backend/app/services/ai_application_designer_build.py` | 把「值为空/未选」类问题改标 `INCOMPLETE`（逐条分类，**值存在但非法 ⇒ 保持 `INVALID`**）；`buildDesignerManifest` 把 `INCOMPLETE` 问题并入返回的 `validation.errors`（带 `fixEntry`） |
| `backend/app/domain/ai_application_schemas.py` | 新增 `AiApplicationUpdate`（`extra="forbid"`：`name`/`description`/`owner`/`organizationScope` 可选） |
| `backend/app/services/ai_application_service.py` | 新增 `updateApplication()`：组织存在性校验（复用创建路径的口径）+ `revision` 递增 + 审计 |
| `backend/app/api/v1/ai_applications.py` | 新增 `PUT /api/v1/ai-applications/{appKey}`（admin-only，与创建同权限口径） |

### 前端

| 文件 | 改动 |
|---|---|
| `frontend/src/api/client.ts` | `normalizeError` 保留 `details`（`AppError` 增 `details?: unknown`），并从 `details.code` 取业务码；`detail` 仍保留兼容 pydantic 数组 |
| `frontend/src/api/aiApplications.ts` | `aiApplicationValidationDetail()` 改为**优先读 `error.details.errors[]`**（`field/reason/message/fixEntry`），回退到 `error.detail` 数组；新增 `updateAiApplication()` |
| `frontend/src/components/aiApplications/AiAppDesignerWizard.tsx` | 第一步加「负责人 / 组织范围」选择项（候选来自 users / organizations）；问题清单**任何时候都渲染**；「下一步」遇 `INCOMPLETE` 放行、遇 `INVALID` 阻断 |
| `frontend/src/pages/AiApplicationsPage.tsx` | 新建对话框加「负责人 / 组织范围」选择项（创建即写库）；卡片展示 owner / organizationScope 的真实值 |

### 测试（**TDD，RED → GREEN**）

- 后端：preview 对「只缺 query.kind」返回 **200** 且 `validation.errors` 含 `query.kind`；
  preview 对「工具停用 / 凭据 / SQL / 写工具」**仍是 422**（既有 C02/C03 用例**不许改**）；
  draft 保存在只填第 1 步时 **201**；
  `PUT /ai-applications/{appKey}` 更新 owner / organizationScope 成功 + 组织不存在时 422。
- 前端：`api/aiApplications.ts` 必须有**直接 import 真实现 + 只 mock 底层 httpClient** 的测试文件
  （⚠ 页面测试 `vi.mock` 整个 API 模块 ⇒ 该模块覆盖率归 0 ⇒ 全局跌破 80% 阈值 —— 本批已踩 3 次）。

---

## 五、派单与状态

| 项 | 状态 |
|---|---|
| 根因查实 | ✅ 2026-12-25（本文 §一） |
| PR #305（三态化 + 422 详情 + 样本面板抽屉） | ✅ 已合并 main `38b1b7c6` |
| 需求 1 + 2 实施 | 🔄 派单中（分支 `fix/app01-designer-issues`，worktree `.worktrees/v153f`） |
| 实施结论 | ⏳ 完成后**追加到本文件**（§六）⇒ 中断也不丢 |

## 六、实施结论（代理完成后回填）

> 实施分支：`fix/app01-designer-issues`（worktree `.worktrees/v153f`）
> 提交：`7b0d6281`（后端）、`dd9bd148`（前端）
> ⚠️ **未新增 alembic 迁移**（需求不需要动表结构）。

### 6.1 后端改动（逐文件）

| 文件 | 改了什么 |
|---|---|
| `backend/app/services/ai_application_designer.py` | `DesignerProblem` 增 `severity` 字段（`INCOMPLETE` / `INVALID`，**默认 `INVALID`**）；`asDict()` 输出 severity；新增 `_incompleteProblem()` 与 `incompleteProblems()`；**`_raiseProblems()` 只在存在 INVALID 时抛 422**（待维护项不阻断）；新增常量 `DEFAULT_QUERY_KIND`。 |
| `backend/app/services/ai_application_designer_build.py` | 逐条把「还没选 / 还是空」类问题改标 `INCOMPLETE`（查询口径 / 数据集 / 分子分母 / 指标引用 / 模型 / 提示词）；「填了但不对」保持 `INVALID`；`buildDesignerManifest()` 把**待维护项写进清单过程态分区 `design.pendingIssues`**（带 field/reason/message/fixEntry/severity）。 |
| `backend/app/services/ai_application_manifest.py` | `Issue` 增 `severity`（默认 `INVALID`）并进 `asDict()`；新增 `_incompleteIssue()`；新增常量 `PENDING_ISSUES_KEY` / `SEVERITY_INCOMPLETE` / `SEVERITY_INVALID`；`validateManifest()` 新增 `_validatePendingIssues()`（**读回清单里的待维护项 ⇒ 发布闸门据此拦住未填完的草稿**）；`_validateQuery()` 的「缺失」类问题改为 INCOMPLETE（**仍是 error ⇒ 拦住发布**）。 |
| `backend/app/domain/ai_application_schemas.py` | `ValidationIssueRead` 增 `severity`（默认 `INVALID`，保证 severity 不被响应模型丢掉）；新增 `AiApplicationUpdate`（`extra="forbid"`：`name` / `description` / `owner` / `organizationScope`）。 |
| `backend/app/services/ai_application_service.py` | 新增 `updateApplication()`：组织存在性校验（**不存在 ⇒ 422**，与创建同口径）、只更新提供的字段、`revision` 递增、审计 outbox、提交后失效缓存。 |
| `backend/app/api/v1/ai_applications.py` | 新增 `PUT /api/v1/ai-applications/{appKey}`（admin-only，`requireAdminUser` + 服务端 admin 校验），返回 `ApplicationRead`。 |
| `backend/app/services/ai_application_issues.py`（新增） | 从清单模块拆出的**问题模型**：`Issue`（含 severity）/ 严重度常量 / 原因码→修复入口表 / 待维护项读写（`pendingIssues` / `pendingIssuesAsIssues`）。清单模块因此回到基线体积。 |
| `backend/app/services/ai_application_manifest.py` | 评审后增补：`_dedupeIssues()`（同一 `(field, reason)` 只保留一条，保留文案更具体的待维护项）；待维护项的读取搬到 issues 模块。 |

### 6.2 INCOMPLETE / INVALID 逐条分类清单

**INCOMPLETE（待维护 ⇒ 预览 200 / 草稿 201 / 放行推进；发布被拦）**

| field | reason | message | 产生位置 |
|---|---|---|---|
| `query.kind` | `QUERY_INVALID` | 未选择查询口径 | `_buildQuery`（`selections.query_kind is None`） |
| `query.dataset` | `QUERY_INVALID` | 未选择数据集 | `_buildQuery`（dataset 为空） |
| `query.metricCode` | `METRIC_NOT_REFERENCED` | 比例口径必须在第 3 步选中所引用的指标 | `_buildQuery`（RATIO_AGGREGATE 且无已选指标） |
| `query.numeratorMetric` | `QUERY_INVALID` | 缺少 numeratorMetric | `_buildQuery` |
| `query.denominatorMetric` | `QUERY_INVALID` | 缺少 denominatorMetric | `_buildQuery` |
| `modelConfigs.modelConfigId` | `MODEL_NOT_SELECTED` | 未选择模型配置 | `buildDesignerManifest` |
| `promptTemplates.content` | `PROMPT_NOT_FILLED` | 未填写提示模板内容 | `buildDesignerManifest` |
| `query` / `query.kind` / `query.dataset` / `query.numeratorMetric` / `query.denominatorMetric` | `QUERY_INVALID` | 缺少 query 配置 / query.kind 缺失 / … | 清单层 `validateManifest._validateQuery` |

**INVALID（硬错误 ⇒ 仍然 422，preview 与草稿保存都阻断）**

| field | reason | 说明 |
|---|---|---|
| `query.kind` | `QUERY_KIND_UNSUPPORTED` | 非法枚举（值填了但不对） |
| `query.dataset` | `DATASET_NOT_FOUND` | 数据集未登记 |
| `query.numeratorMetric` / `query.denominatorMetric` | `QUERY_INVALID` | 字段名不合法（非标识符形态） |
| `query.numeratorMetric` / `query.denominatorMetric` | `FIELD_NOT_IN_DATASET` | 字段不在该数据集载荷里 |
| `semanticRelease.releaseId` | `SEMANTIC_RELEASE_NOT_PUBLISHED` | 语义发布不存在/未发布 |
| `objects.objectCodes` | `OBJECT_NOT_FOUND` | 业务对象不存在 |
| `metrics.metrics` | `METRIC_NOT_PUBLISHED` | 指标不存在/未发布 |
| `knowledgeSnapshots.snapshotIds` | `KNOWLEDGE_SNAPSHOT_NOT_FOUND` / `KNOWLEDGE_REF_INVALID` | 快照不存在 / 条目已失效 |
| `tools.toolNames` | `TOOL_NOT_FOUND` / `TOOL_DISABLED` / `TOOL_NOT_READONLY` | 工具不在获准清单 / 已停用 / 非只读 |
| `modelConfigs.modelConfigId` | `MODEL_DISABLED` / `MODEL_NOT_CHAT` | 模型停用 / 能力不支持问答 |
| `promptTemplates.content` | `CREDENTIAL_IN_TEXT` / `SQL_IN_TEXT` | 提示词含凭据 / 含任意 SQL |
| `rolePolicy.allowedRoles` | `ROLE_NOT_FOUND` | 角色不存在 |
| `rules.code` | `RULE_NOT_FOUND` / `RULE_NOT_PUBLISHED` | 决策表不存在 / 未发布 |
| （请求体越界字段） | pydantic `extra=forbid` | `sql` / `connectionString` / `toolUrl` 等 ⇒ 422 |

⚠️ **既有验收基线未改一字**：`test_c02_retired_resource_is_located_not_silently_dropped`
（工具停用 / 指标未发布 ⇒ 仍 422）与 `test_c03_out_of_scope_configuration_is_rejected`
（凭据 / SQL / 写工具 / 越界字段 ⇒ 仍 422）**原断言未动**，只新增了用例。

### 6.3 前端改动（逐文件）

| 文件 | 改了什么 |
|---|---|
| `frontend/src/api/client.ts` | `AppError` 增 `details?: unknown`；`normalizeError()` **保留 `details`**，业务码优先取 `details.code`（其次 `detail.code`）⇒ 领域异常的 `details.errors[]` 与 `details.code` 不再被丢弃。 |
| `frontend/src/api/aiApplications.ts` | 新增 `aiApplicationErrorIssues()`（读 `details.errors[]`，缺 severity 按 `INVALID` 保守处理）；`aiApplicationValidationDetail()` **优先读字段级清单**（回退 pydantic `detail` 数组）；`aiApplicationErrorCode()` 优先取 `details.code`；新增 `updateAiApplication()`（`PUT /ai-applications/{appKey}`）。 |
| `frontend/src/types/aiApplications.ts` | `AiApplicationValidationIssue` 增 `severity?: string`。 |
| `frontend/src/hooks/useOwnerScopeOptions.ts`（新增） | 负责人 / 组织范围候选项：来自 `GET /users` 与 `GET /organizations`（取值 = 用户名 / 组织编码）；失败降级为空清单（不阻断页面）。 |
| `frontend/src/components/aiApplications/AiAppOwnerScopeFields.tsx`（新增） | 两个**选择项**（不是自由文本）；`testIdPrefix` 避免与向导 testid 重复。 |
| `frontend/src/components/aiApplications/AiAppDesignerIssueList.tsx`（新增） | 问题清单区块（field/reason/**severity**/message 四列）；由 `AiAppDesignerWizard.tsx` 抽出（顺带瘦身）。 |
| `frontend/src/components/aiApplications/AiAppDesignerWizard.tsx` | 第一步加「负责人 / 组织范围」选择项（改动即调更新端点落库）；「下一步」**遇 INCOMPLETE 放行 + 提示待维护项、遇 INVALID 阻断**、**请求失败（422）不推进**；问题清单**有清单就渲染**（422 用 `details.errors`）；发布校验不通过时也回填清单。 |
| `frontend/src/pages/AiApplicationsPage.tsx` | 新建应用对话框加「负责人 / 组织范围」（**创建即写库**）；向导回传更新后的应用 ⇒ 详情与卡片同步刷新。 |
| `frontend/src/components/aiApplications/AiApplicationCard.tsx` | 卡片加「**进入设计器**」入口（**已创建的应用也要能补维护** ⇒ 此前 UI 上根本没有打开既有应用向导的入口）。 |
| `frontend/src/i18n/zh-CN.ts` / `en-US.ts` | 新增 `designer.severityLabels`（待维护 / 错误）、`designer.issueSeverity`、`designer.pendingItems`、`designer.ownerScopeHint`、`designer.scopeSaved`、`designer.ownerScopeLoadFailed`、`designer.open`（中英键集一致 ⇒ 既有键集守卫仍绿）。 |

### 6.4 新增 / 修改的测试

**后端**（全部加在**既有**测试文件里 ⇒ 不新增集成测试文件 ⇒ 不触发 CI 分片重算）

- `backend/app/tests/integration/test_v15_app_01_designer.py`（**新增 3 例**，既有 6 例断言未改）：
  1. `test_preview_allows_incomplete_selections_and_lists_pending_items` —— 只填第 1 步 ⇒ **200**，`validation.errors` 含 `query.kind` / `query.dataset`，全部 `severity=INCOMPLETE`，清单 `design.pendingIssues` 同步。
  2. `test_draft_with_only_first_step_saves_but_publish_is_blocked` —— 草稿 **201**；`validate` ⇒ `valid=false` 且含 `("query.kind","INCOMPLETE")`；`publish` ⇒ **409 `VERSION_NOT_VALIDATED`**，已发布版本数 0。
  3. `test_update_application_maintains_owner_and_organization_scope` —— `PUT` 更新负责人 / 组织范围成功并落库；组织不存在 ⇒ **422** 且不写入。
- `backend/app/tests/unit/test_v15_app_01_designer_unit.py`（**新增 3 例**）：待维护问题不抛异常 / 硬错误抛异常且 details 带 severity / `asDict()` 带 severity。

**前端**

- `frontend/src/api/__tests__/aiApplications.test.ts`（**+5 例**）：`updateAiApplication` 的 method/URL/payload；`aiApplicationErrorCode` 优先 `details.code`；`aiApplicationErrorIssues` 读 `details.errors[]` 且缺 severity 按 `INVALID`；`aiApplicationValidationDetail` 优先字段级清单。
- `frontend/src/components/aiApplications/__tests__/AiAppOwnerScopeFields.test.tsx`（**新增 3 例**）：候选来自清单、选中负责人即回调、选中组织范围即回调。
- `frontend/src/components/aiApplications/__tests__/AiAppDesignerWizard.test.tsx`（**+3 例**）：INCOMPLETE 放行 + 展示清单；**422 用 `details.errors` 展示清单并阻断推进**；第一步维护负责人（走更新端点）。
- `frontend/src/pages/__tests__/p1_08.test.tsx`（**+1 例**）：新建应用时一并维护负责人 / 组织范围（创建即写库）。

### 6.5 测试结果与覆盖率

| 范围 | 命令 | 结果 |
|---|---|---|
| 后端 · 设计器集成 | `pytest app/tests/integration/test_v15_app_01_designer.py` | **13 passed**（既有 6 + 新增 7） |
| 后端 · 设计器发布 | `pytest app/tests/integration/test_v15_app_01_designer_publish.py` | 9 passed（未改断言） |
| 后端 · 设计器单测 | `pytest app/tests/unit/test_v15_app_01_designer_unit.py` | **24 passed**（既有 21 + 新增 3） |
| 后端 · 受影响面回归 | designer + publish + unit + `test_v14_p108_manifest` + `test_v15_int_04_contract` + `test_v14_p108_management` + `test_v14_p108_runtime` + `test_v15_int_04_apps` + `test_route_auth_guard` + `test_app_wiring` | **77+ passed**（两轮：改动前 65 / 改动后 77） |
| 前端 · 全量 | `vitest run --coverage` | **348 文件 / 3380 用例全绿** |
| 前端 · 覆盖率 | 同上 | **functions 81.59%**（阈值 80）、lines 87.76%、branches 82.42%、statements 87.76% |
| 前端 · 本批相关模块覆盖率 | 同上 | `api/aiApplications.ts` functions **100%**；`AiAppOwnerScopeFields.tsx` 100%；`AiAppDesignerIssueList.tsx` 100%；`useOwnerScopeOptions.ts` 100%；`AiAppDesignerWizard.tsx` functions 95.83% |
| 前端 · 类型 | `tsc -b` | 通过 |
| 前端 · 分页模板守卫 | `vitest run src/tests/listPaginationTemplate.test.ts` | 9 passed |

测试库：独立库 `qa_metadata_test_app01`（5434），未碰 5433 上的 `qa_metadata`。

### 6.6 已知遗留问题

1. **「空集合法的分区」不列为待维护**：语义发布 / 业务对象 / 指标 / 知识快照 / 工具 / 角色
   在清单契约里允许空集（必须给 `emptyReason`，空集不代表全量）⇒ **没有**为它们生成待维护项。
   ⇒ 「一个对象都没选」的草稿不会被待维护项拦住（但发布仍要过 `validateManifest`）。
   若业务要求「只读应用必须选对象/指标」，需另立口径（会动既有清单契约 ⇒ 影响摘要与已发布版本）。
2. **未选口径时清单里的 `query.kind` 写空串**（评审后改：原写占位值 `OVERDUE_OPEN_LINES`）。
   理由：占位值会让清单层看不出「口径没选」⇒ 发布闸门只能依赖清单自带的待维护清单
   （而待维护清单**可被客户端整份 manifest 覆盖剥离**）⇒ 闸门改为**内容驱动**
   （清单层自己报「query.kind 缺失」）。已发布清单不受影响（发布要求口径已选）。
3. **改组织范围会让既有草稿的 `organizationScope` 与应用不一致** ⇒ `validateManifest` 报
   `ORG_SCOPE_MISMATCH` ⇒ 需要重跑向导保存（**未自动重算草稿**）。
   ⚠️ **已生效版本**（active / gray）同理会不一致 ⇒ **每次解析都 409** ⇒ 线上只读应用当场不可用
   ⇒ 端点对这种情形**直接 409 拦住**（`details.code = ACTIVE_VERSION_ORG_SCOPE_MISMATCH`），
   宁可显式拒绝也不静默打断。**代价**：已发布应用改组织范围需要先退役/重建应用
   （清单的 organizationScope 由服务端从应用推导 ⇒ 没有「先发布新范围版本再改」的路）。
   ⇒ **已知取舍**，若业务需要「已发布应用改范围」，得另立口径（例如把 organizationScope
   从清单内容里拿掉，改为运行时按应用当前值取）。
4. **前端「负责人 / 组织范围」是「改动即落库」**（即时 `PUT`），不是随草稿保存；PUT 失败会提示错误并保留原值。
   ⚠️ 改动带 `expectedRevision`（乐观锁）⇒ 别人先改过就会 409（向导走冲突提示路径）；
   两个选择项在请求期间禁用（避免连发两次写请求）。
5. **`AiAppDesignerWizard.tsx` 仍有 784 行**（逼近 800 上限），`renderStep` 仍是长函数 —— 本批抽出了问题清单组件
   与负责人/组织范围维护位，未做整体拆分（留给后续批次）。
   `backend/app/services/ai_application_manifest.py` 评审后从 922 行降到 835 行
   （仍高于 800 —— **该文件在改动前就已是 852 行**，本批已把它压回基线附近）。
6. **CI 面**：未新增后端集成测试文件（新增用例都落在既有文件里）⇒ 预期**不**触发 `CI_SURFACE_CHANGED`；
   但本分支新增了 2 个前端测试文件 + 2 个前端源码文件，后端 CI 分片不受影响。
   前端覆盖率全局 functions 81.59%（> 80 阈值）⇒ 预期不触发覆盖率闸门。
7. **未跑后端全量单测 / 全量集成**（只跑了受影响面 + 路由守卫）；本批未触碰其它域。
8. `ai_application.owner` 取**用户名**（既有口径），`organization_scope` 取**组织编码** —— 与创建路径一致，
   但**未校验 owner 必须是存在的用户**（创建路径也没有）⇒ 这是既有口径，本批未扩大。

### 6.7 评审发现与处理（后端 + 前端各一轮 code review）

**后端**（2 HIGH / 5 MEDIUM / 5 LOW）—— 全部处理：

| 级别 | 问题 | 处理 |
|---|---|---|
| HIGH | 显式 `null` 被静默忽略 ⇒「清空负责人/组织范围」假成功 | 改用 `dto.model_fields_set` 区分「没传」与「传了 null」；无变化不写库不审计 |
| HIGH | 改组织范围会**立刻打断已发布应用**（每次解析 409） | 新增 `_assertOrgScopeChangeIsSafe` ⇒ 命中时 409 显式拒绝 |
| MEDIUM | 未选口径写占位值 ⇒ 发布闸门只靠「清单自带待维护清单」（可被剥离） | 不写占位（写空串）⇒ 闸门**内容驱动** |
| MEDIUM | 指标引用「填了但不在已选指标里」被当成「还没填」 | 改判 INVALID（值填了但不对） |
| MEDIUM | 同一字段在 errors 里出现两行 | 按 `(field, reason)` 去重（保留文案更具体的待维护项） |
| MEDIUM | 新端点无乐观锁 | `expectedRevision`（不匹配 ⇒ 409 `REVISION_CONFLICT`） |
| MEDIUM | 测试没钉住「只缺 query.kind」的承重场景 | 新增用例（该场景下发布仍被拦住） |
| LOW | 清单模块逼近体积上限 | 拆出 `ai_application_issues.py`（922 → 835 行） |
| LOW | 空 PUT 也写库 + 写审计 | 无变化 ⇒ 不写库不审计 |
| LOW | `owner` 未校验用户存在 | 登记为**既有口径**（创建路径同样不校验），本批未扩大 |

**前端**（3 HIGH / 6 MEDIUM / 8 LOW）—— 全部处理：

| 级别 | 问题 | 处理 |
|---|---|---|
| HIGH | `normalizeError` 保留 `details` **无测试保护**（变异后全量仍绿） | `client-error.test.ts` 补 2 例（details 深等保留 / `details.code` 优先） |
| HIGH | 「硬错误阻断」断言**恒真**（断言的是第 5 步 testid） | 断言改为第 2 步 + 补「200 + INVALID ⇒ 阻断」用例；**变异验证**：删掉阻断判定 ⇒ 2 条用例变红 |
| HIGH | 清空负责人/组织范围静默失效且误报成功 | 服务端支持显式 null（见后端 HIGH-1）+ 前端补清空用例 |
| MEDIUM | 422 的 `details.field` 形态不被识别 ⇒ 只剩「HTTP 422」 | `aiApplicationValidationDetail` 增 `details.field` 分支；向导 422 分支补 `err.message` 兜底 |
| MEDIUM | 警告区块被标成「错误」 | 问题清单组件增 `showSeverity` / `title` / `testId`（警告不渲染严重度列、testid 不重复） |
| MEDIUM | `useOwnerScopeOptions` 静默吞异常 + `Promise.all` 一损俱损 | `allSettled` 各自降级 + 失败提示 + `console.warn`；停用账号不作负责人候选 |
| MEDIUM | 预览失败时残留上一轮问题清单 | `runPreview` 开头清空 |
| MEDIUM | 元信息写入无并发保护 | 前端带 `expectedRevision` + 409 冲突提示 + 请求期间禁用选择项 + 丢弃过期响应 |
| LOW | 选择项在请求期间可连点 / 旧响应覆盖新值 | 禁用 + 请求序号丢弃过期响应 |
| LOW | 未设组织范围时看不出「全部组织」 | 占位显示「全部组织」（与既有展示口径一致） |
| LOW | 问题清单 rowKey 撞车 | 改用下标做 key |

### 6.8 口径说明（与需求文档的差异 / 补充）

- **负责人 / 组织范围没有进 `AiAppDesignerSelections`**（需求 §二.4 写的是「若要带上 ⇒ 后端 schema 同步加」，
  属**条件句**）。理由：这两个值是**应用级元信息**（`ai_application` 行），不是**版本内容**；
  进了选择键会让「用户改了组织范围但应用还没改」与清单里的 `organizationScope` 不一致 ⇒
  `validateManifest` 报 `ORG_SCOPE_MISMATCH` ⇒ 向导第 1 步反而被自己的改动卡住。
  ⇒ 改为：向导第 1 步的两个选择项走**独立的更新端点**（`PUT /ai-applications/{appKey}`）落库，
  预览 / 草稿仍只用清单里服务端推导的 `organizationScope`。
- **`AiAppDesignerSelections` 的 schema 一字未改** ⇒ `extra="forbid"` 的越界防护与既有前端契约完全不变。
- **`severity` 是新增的响应字段**（`ValidationIssueRead` / `details.errors[]`）⇒ 旧客户端忽略它即可，
  但**旧前端**（不认识 severity）会把待维护项当硬错误 ⇒ 阻断推进（保守退化，可接受）。
- **发布闸门口径未放宽**：待维护项进的是 `errors`（不是 `warnings`）⇒ `valid=false` ⇒
  「只填了第 1 步」的草稿**发不出去**（集成用例断言 publish ⇒ 409）。
