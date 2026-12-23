# CHAT-01 基线（baseline）与 T01 盘点

- **任务包**：V1.5.1 · A 线 · CHAT-01 回答卡片、图表与证据展示（第 2 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/A_AI与问答/CHAT-01_回答卡片、图表与证据展示.md`
- **总控**：`docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`（§3 A 线第二批 = 双应用实测 + CHAT-01）
- **worktree**：`.worktrees/v152-a`（分支 `feat/v15-chat01`）
- **基线 HEAD**：`8d4cd0bd`（`origin/main`）
- **迁移头**：基线 `0226`（唯一 head）→ 本包新增 **`0227`**（`answer_feedback`）⇒ 迁移后仍**单 head**
- **开关默认**：`ENABLE_ANSWER_SAMPLES` 默认 **False**（新增）；`ENABLE_AI_APPLICATIONS` /
  `ENABLE_SEMANTIC_QUERY` 默认 False（既有，未改动）

## 1. T01 路径盘点与复用结论

| 能力 | 既有实现 | 既有证据 | 本包结论 |
|---|---|---|---|
| 图表渲染（ECharts + 主题 + 数字格式 + PNG 导出 + 表格折叠） | `frontend/src/components/chat/ChartRenderer.tsx`、`utils/chartContract.ts`、`theme/chartTheme.ts`、`theme/chartFormat.ts` | `src/tests/ChartRenderer.test.ts` | **复用**（回答卡片的图区直接用 `ChartRenderer`，不自造渲染器） |
| 服务端图表规格与渲染（`ChartSpec` → 不含颜色的 ECharts option） | `backend/app/domain/chart_spec.py`、`app/services/chart_renderer.py` | `test_chart_*` | **复用**（样本按维度选图后交给既有渲染器，不另写 option 生成） |
| 分页模板（页大小档位 / 快速跳页 / 总数） | `frontend/src/utils/useTablePagination.ts` | `src/tests/listPaginationTemplate.test.ts` + 白名单守卫 | **复用**（回答卡片的明细表走模板，不硬编码分页） |
| 对话消息渲染（正文 / 图 / 计划 / SQL / 引用） | `frontend/src/components/chat/MessageItem.tsx`（409 行） | `src/tests/MessageItem.test.tsx` | **扩展**（新增「回答卡片」分区：指标 / 范围 / 证据 / 反馈；正文与图仍走既有渲染，避免同段内容出现两次） |
| 引用原件打开（含版本锚点 / 撤权 403） | `frontend/src/components/documents/DocumentQaCitationList.tsx`、`api/document.ts::fetchDocumentSource` | `src/tests/DocumentQaCitationList.test.tsx` | **复用并收紧**：既有组件**内联**引用正文；本包的回答卡片只展示标识，正文须**重新鉴权**后才出现（C05/C09） |
| 执行号（`executionId`） | 后端 `ChatResponse.execution_id` + SSE `done` 帧已带号（`app/api/v1/chat.py` L186–194） | `test_v15_int_03_*` | **复用 + 补前端接线**：前端此前**没接**这个字段（`types/chat.ts` / `api/chat.ts` / `stores/chatStore.ts` 均无）⇒ 反馈入口无从关联执行 ⇒ 本包补齐透传 |
| 反馈落点 | **无**（仓库无任何反馈表 / 端点） | — | **新增** `answer_feedback` 表 + `POST /api/v1/answer-feedback`（OPS-01 消费） |
| 统一查询结果契约（`total` / `unit` / `mixedUnits` / `state` / `dataStamp`） | INT-01 `backend/app/services/unified_semantic_query.py`（`UnifiedQueryOutcome`） | `test_v15_int_01_*` | **参照**：回答卡片的字段命名与它同形（`state` / `total` / `unit` / `mixedUnits`），真实联调时同一归一化器可吃两类来源 |
| 真实运行结果契约（`metrics` / `asOfDate` / `filters` / `rows`） | INT-04 `backend/app/services/ai_application_query.py`（`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`） | `test_v14_p108_runtime.py` | **参照**：本包的标准响应样本与它**同形**，前端只写一个归一化器 |
| 标准响应样本 | **不存在**（`标准响应样本` 只出现在任务书里） | — | **新增** `backend/app/services/answer_sample_service.py`（D1–D7 + 生产双行演练样本） |

## 2. 本包新增 / 修改文件

### 新增（后端）

- `backend/app/services/answer_sample_service.py` —— 标准响应样本（服务端聚合 / 分页 / 排序 / 选图）
- `backend/app/api/v1/answer_samples.py` —— `GET /api/v1/answer-samples/{capabilities,procurement,production}`
- `backend/app/domain/answer_feedback_models.py` —— `answer_feedback` ORM
- `backend/alembic/versions/0227_answer_feedback.py` —— 迁移 `0227`（`down_revision = "0226"`）
- `backend/app/api/v1/answer_feedback.py` —— `POST /api/v1/answer-feedback`
- `backend/app/tests/unit/test_v15_chat_01_answer_sample.py`（18 例）
- `backend/app/tests/integration/test_v15_chat_01_answer_samples.py`（12 例）—— **新增 integration 文件 ⇒ 需重算 CI 基线**

### 新增（前端）

- `frontend/src/types/answerCard.ts` —— 回答卡片契约
- `frontend/src/utils/answerCard.ts` —— 系统边界收窄 + 对话消息 → 卡片映射（**不做算术**）
- `frontend/src/api/answerSamples.ts`、`frontend/src/api/answerFeedback.ts`
- `frontend/src/components/chat/answer/` —— `AnswerCard` / `AnswerMetrics` / `AnswerScopeBar` /
  `AnswerDataView` / `AnswerEvidencePanel` / `AnswerStatusBanner` / `AnswerFeedbackBar` / `AnswerSamplePanel`
- `frontend/src/tests/fixtures/v15Chat01AnswerSamples.ts` —— **真实后端响应快照**（逐字导出）
- `frontend/src/pages/__tests__/v15_chat_01.test.tsx` —— 组件测试（17 例）

### 修改

- `backend/app/config.py`（`enableAnswerSamples`，默认关）
- `backend/app/main.py`、`backend/app/tests/_testapp.py`（两个新路由的装配，**门禁分层与既有路由一致**）
- `backend/app/domain/models.py`（注册新 ORM ⇒ metadata / drift 校验看得见这张表）
- `frontend/src/types/chat.ts`、`frontend/src/api/chat.ts`、`frontend/src/stores/chatStore.ts`（`executionId` 透传）
- `frontend/src/components/chat/MessageItem.tsx`（渲染回答卡片）
- `frontend/src/pages/ChatPage.tsx`（挂标准响应样本面板）
- `frontend/src/i18n/zh-CN.ts`、`frontend/src/i18n/en-US.ts`（`answerCard.*` 各 87 行，两份同步）

## 3. 前置冻结与真实依赖缺口

- **业务口径仍待签**：总控 §9.1 的两套真值是**演练口径**（超产 / 零计划 / 返工 / 单位 / 时区规则
  未由生产负责人核定，总控 §5.1）⇒ 本包所有数字都标注为演练样本，**不代签 G1–G5**。
- **INT-04 真实联调未完成**：本包的样本端点是「先用标准响应样本做展示」的落地；真实运行
  （`AiApplicationRun.result`）的接线**待 INT-04 交付后**按同一归一化器接入（登记为待验）。
- **真实采购源 / 生产 MES 不可从开发环境访问**：Oracle THBI / MES 的连接与映射由生产负责人与
  DBA 提供（**unknown**）。
- **撤权负例的真实环境未跑**：C09 的撤权样本需 INT-07 的 J04 引用样本与 D 线的撤权身份
  （**待验**）；本包已实现前端侧的「重新鉴权后才显示正文」并在组件测试里用 403 桩验证。
- **OPS-01 未开工**：反馈表与端点是本包交付给 OPS-01 的落点；OPS-01 的消费与运营视图**待其开工**。
