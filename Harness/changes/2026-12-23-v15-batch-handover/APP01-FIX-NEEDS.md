# APP-01（应用设计器）待修需求 —— 2026-12-24 用户实测反馈

> 用户在本地栈实测 `/admin/ai-applications` 后提出。**已复现的前端缺陷**已修（PR #305，5 个提交）；
> 本文件记录**尚未实现**的两项需求 + 422 根因的排查线索。

## 需求 1：向导补「负责人 / 组织范围」选择项（**在创建时维护**）

**现象**：新建应用后向导第一步显示「**负责人是空、组织范围是全组织**」。
**判定**：这两个值**不在向导里维护** ⇒ 现在取的是应用记录自身的默认值
（`ai_applications.owner` 未填 ⇒ 空；`organization_scope` 未填 ⇒ 默认「全组织」）。
**要求**：
- 向导第一步增加「**负责人**」与「**组织范围**」两个选择项；
- **候选来自系统里真实的组织与人员**（组织表 / 用户表），不是自由文本；
- **在创建应用时一并维护**（而不是事后靠默认值兜底）；
- 写入 `selections`（或等价的草稿字段）⇒ 由后端校验；
  ⚠️ 后端 `AiAppDesignerSelections` 是 `extra="forbid"` ⇒ **新增字段必须同步加到后端 schema**，否则又是 422。

## 需求 2：**已启用但未维护**的应用**要能继续往下走**（不能卡死在第一步）

**现象**：应用已启用，但某些资源没维护 ⇒ 点「下一步」**走不下去**
（提示「存在失效资源，已阻断推进（见下方问题清单）」，而**清单又看不到**）。
**根因链（已查实）**：
1. `POST /designer/preview` 返回 **422** ⇒ 向导拿不到 `manifest` ⇒ **问题清单区块不渲染**
   （渲染条件 `manifest !== null && manifest.validation.errors.length > 0`）⇒ 「见下方清单」下面空白；
2. 前端 `handleNext` 在**任何** `runPreview()` 失败（含 422 异常）时都 `return` ⇒ **第一步卡死**，后续八步全走不到；
3. 异常提示被覆盖：catch 里 `setNotice(error)` 被 `handleNext` 的 warning 覆盖 ⇒ **真实原因被掩盖**。
   ⇒ 第 2、3 点**已修**（`runPreview` 三态化 `ok`/`invalid`/`failed`；只有 `invalid` 才提示「失效资源」）。
**仍需做**：
- ⚠️ **产品口径待定**（需拍板）：「已启用但未维护」是否**允许带警告继续推进**？
  建议：**允许** —— 向导是编辑草稿，未维护项先**列入清单**并标「待维护」⇒ **只在「发布」这一步阻断**，
  用户可先走完八步、补齐待维护项再发布。
  （若产品要求「失效资源必须先修才能继续」，则保持阻断，但**必须把清单渲染出来**、且**不得**用 422 掩盖。）
- 无论哪种口径：**清单必须渲染得出来**（manifest 为 null 时也要能显示「无法校验」的原因）。

## 附：422 根因排查线索（供接手者直接用）

- **已排除**（静态逐字段比对）：字段集合（前端 20 = 后端 20，含 `step`）、`queryKinds`（两侧都是
  `OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`）、`AiAppDesignerMetricSelection` 嵌套结构
  （`metricCode`/`version`）、`queryKind` 枚举 ⇒ **剩下是某个字段的「值」不合约束**。
- **最可能**：① `metricCode` 空串（`Field(min_length=1)`）；② `appKey` 不符
  `^[a-z0-9][a-z0-9_-]{1,63}$`（创建应用时已过同一 pattern ⇒ 可能性低）；
  ③ `version` 传了数字（后端是 `str | None`）；④ `promptVersion`/`ruleVersion`/`releaseId` 越界。
- **复现办法（不需要 token）**：用测试 harness `backend/app/tests/_testapp.py`（注册了 auth override
  与 pydantic-core 422 handler）直接打 `/api/v1/ai-applications/designer/preview`，
  用真实库 + 真实 catalog 取 `selections` ⇒ 看 422 的 `detail` 数组。
  ⚠ **生产 app（`main.py`）没有全局 422 handler** ⇒ 走 FastAPI 默认（`{detail:[{loc,msg,type}]}`）；
  而 `/api/v1/open/*` 走**自定义** handler（字段名进 `details.fields`）—— 两者形状不同，别混。
- **前端已具备**：`aiApplicationValidationDetail()`（`frontend/src/api/aiApplications.ts`）从
  **`AppError.detail`**（数组）提取 `loc` + `msg` ⇒ 422 会显示字段级原因
  （⚠ 错误已被 `client.ts` 拦截器 `normalizeError` 成 `AppError`，**`error.response` 已丢失**）。
