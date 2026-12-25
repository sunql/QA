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

⏳ 待填。
