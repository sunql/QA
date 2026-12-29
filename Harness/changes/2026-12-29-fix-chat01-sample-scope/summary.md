# 2026-12-29 · CHAT-01 样本面板授权范围适配（修复「请求的组织超出授权范围」提示）

## 问题

在 AIChatService（`/chat`）对话页出现全局错误提示：**「请求的组织超出授权范围」**。

- 复现：本地栈（main `4867b6eb` 之后镜像）登录 `admin`（DB 组织 `procurement`）打开 `/chat`；
  `GET /api/v1/answer-samples/procurement?orgs=A&groupBy=supplier&offset=0&limit=20` 返回 **403**
  `ORGANIZATION_OUT_OF_SCOPE`，响应拦截器弹全局 toast。
- 触发链（根因）：
  1. `AnswerSamplePanel` 位于 `Drawer forceRender` 内，挂载即执行 `load()`（即使抽屉默认关闭）；
  2. 初始组织范围硬编码 `INITIAL_ORGS = ["A"]`，请求固定带 `orgs=A`；
  3. V1.5.2 CHAT-01（#311）把 `/answer-samples/procurement` 的授权口径改为
     「DB 身份派生授权组织 ∩ 客户端筛选」，请求含授权外组织 ⇒ 403；本地/真实库的组织码是
     `procurement` 等，不含合成样本组织 `A`/`B` ⇒ 非 A/B 授权用户每次进入对话页即触发 403；
  4. 样本 API 未带 `silentErrors` ⇒ 默认全局错误 toast 弹出。

## 修复（前端，不改后端授权语义）

1. `frontend/src/components/chat/answer/AnswerSamplePanel.tsx`
   - 样本请求按需加载：仅在抽屉**展开**（`open === true`）且样本可用时调用 `load()`，
     进入对话页不再自动请求样本（不弹 403）；
   - 组织范围只从本人授权组织内构造（`useAuthStore` 的 `user.organizations` ∩ 样本组织 `A`/`B`）：
     - 初始（重置基准）：本人已授权的首个样本组织（有 A 时为 A）；无任何授权样本组织时
       不传 `orgs`，由服务端按本人全部授权组织派生（返回 `EMPTY / NO_ROWS_IN_SCOPE`，不越界）；
     - 「扩大范围到 A+B」仅当本人同时授权 A+B 时显示，避免前端主动构造越权请求；
     - 切换范围/重置仍走服务端往返（不本地过滤、不本地缓存）。
2. `frontend/src/api/answerSamples.ts`
   - `getProcurementAnswerSample` / `getProductionAnswerSample` 传 `silentErrors: true`：
     样本 403/失败由面板自己的状态横幅（失权/超时）呈现，不弹全局错误 toast。
3. 后端 `answer_scope` / `answer_samples` / `ai_application_query` 的授权语义**不变**
   （越界仍 403 `ORGANIZATION_OUT_OF_SCOPE`、DB 派生口径与集成测试零改动）。

## 测试

- `frontend/src/pages/__tests__/v15_chat_01.test.tsx`
  - 样本面板用例改为「打开抽屉后」驱动（面板按需加载）；
  - 新增：抽屉默认关闭时不请求样本；授权组织不含样本组织（`procurement`）时请求不带
    `orgs`、不显示「扩大范围到 A+B」、不出现 403 失权横幅；仅授权 A 时初始仅请求 A 且不显示扩大按钮。
- `frontend/src/tests/answerSamplesApi.test.ts`（新增）：能力/采购/生产路径、逗号序列化、
  空 `orgs` 不传参、`silentErrors: true` 透传。

## 追加（同 PR）：对象工作台扩展页签探测静默化（ONT-03/04/05）

**问题**：打开业务对象/对象工作台页时，三个扩展页签的可用性探测
（`GET /ontology-governance/workbench/{code}`、`GET /object-knowledge/workbench/{code}/knowledge`、
`GET /ontology-actions/capabilities?objectCode={code}`）在开关关闭时 404、或 ONT-05 非隔离沙箱时 403；
这些 API 未传 `silentErrors` ⇒ 响应拦截器弹全局 toast（如「仅隔离测试沙箱允许执行该操作」/
「Not Found」），而探测本应只决定页签是否显示（`probeXxx` 已 catch 并返回 false）。

**改动**：
- `api/ontologyGovernance.ts` / `api/objectKnowledge.ts` / `api/ontologyActions.ts`：对应读接口增加
  可选 `{ silentErrors?: boolean }` 参数（默认行为不变，既有测试调用签名不变）；
- `pages/object-workbench/objectWorkbenchSections.tsx`：三个 `probeXxx` 探测调用均传
  `{ silentErrors: true }`，不可用只隐藏页签、不弹 toast、不拖坏工作台导航。

**新增测试**：
- `src/tests/workbenchProbeSilent.test.ts`：三个 API 默认不带 `silentErrors`、传参时透传；
- `src/tests/objectWorkbenchSectionsProbe.test.ts`：三个页签 `isEnabled` 以 `silentErrors: true`
  探测，404/403 返回 false，成功返回 true。
- 定向：`workbenchProbeSilent + objectWorkbenchSectionsProbe + ont03/ont04/ont05 + ont_02 + v15_chat_01`
  = **7 files / 94 tests passed**；`tsc -b` exit 0。

## 验证

- `npx vitest run src/pages/__tests__/v15_chat_01.test.tsx src/tests/answerSamplesApi.test.ts`：36 passed
- `npx vitest run src/tests/ChatPage.test.tsx src/tests/pages.test.tsx src/tests/App.test.tsx src/pages/__tests__/v152_app02_entry.test.tsx`：54 passed
- 全量前端套件（追加前）：395 files / 4137 tests passed（exit 0）
- `npx tsc -b`：exit 0
- 无新增迁移、无 CI 面文件、无后端改动；本地重建前端镜像后可验证 `/chat` 不再弹提示。

