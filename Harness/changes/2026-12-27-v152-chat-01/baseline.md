# CHAT-01 V1.5.2 基线（baseline）与 T01 差异表

- **任务包**：V1.5.2 · A 线 · A2 · CHAT-01 真实回答卡片与证据权限（P0 · 第 1 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/A_AI与问答/A2_CHAT-01_真实回答卡片与证据权限.md`
- **总控**：`docs/1220/QA_Harness_V1.5.2_18/00_总控与派单顺序.md`
- **worktree**：`.worktrees/v152-a2`（分支 `feat/v152-a2`）
- **基线 HEAD**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（`origin/main`；未 rebase / 未 merge main）
- **迁移头**：`0232 (head)`（`python -m alembic heads` 实测；本包**不新增 / 不修改**迁移）
- **依赖环境**：Python 3.12.16（`backend/.venv` 复用）；Node v26.7.0 / npm 11.19.0；无新增依赖
- **隔离环境**：
  - PostgreSQL：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a2`（`qa-pg-a1`，**非** 5433 生产库 `qa_metadata`）
  - Neo4j：`bolt://localhost:7688`（`qa-neo4j-test`）
  - Milvus：`qa_v152_a2` / `http://127.0.0.1:19531`
- **开关**：
  - `ENABLE_ANSWER_SAMPLES` 默认 **false**（未改；样本演练面默认不可见）
  - `ENABLE_CHAT_ANALYSIS` 默认 false（既有，未改）
  - `ENABLE_AI_APPLICATIONS` 默认 false（既有，未改）
  - 本包**未新增开关**
- **角色 / 测试身份**（隔离库种入；授权按 DB 组织派生，admin 不绕组织范围）：

| 身份（`X-User-Id`） | 角色 | DB 组织 | 用途 |
|---|---|---|---|
| `orch-admin`（既有 `ADMIN_HEADERS`） | admin | A | 既有 60 件口径保持 |
| `chat01-ab` | analyst | A, B | 140 件 / 默认全授权范围 |
| `chat01-a` | analyst | A | 越权篡改筛选负例 |
| `chat01-none` | viewer | 无 | 无授权范围空卡 |

## 1. T01 差异表（对照 §4 C01–C09）

| 编号 | 处置 | 基线现状（来源） | 缺口分类 | 本包动作 | 责任人 |
|---|---|---|---|---|---|
| CHAT-01.C01 | 复 | 旧纯文本 / 空结果 / 中断三态已由 `AnswerStatusBanner` + `answerCardFromChatMessage` 覆盖（`Harness/changes/2026-12-23-v15-chat01/verification.md` §2.2；`frontend/src/pages/__tests__/v15_chat_01.test.tsx`） | 证据已有效；旧消息降级字段新增后**需回归** | 回归 C01 三例；补旧消息降级契约断言（`REAL_RUN_FIELDS_MISSING`） | 本包 |
| CHAT-01.C02 | 改 | 样本 `GET /answer-samples/procurement` 的 `orgs`/`suppliers` **直接来自客户端**、无服务端授权范围派生（旧归档 `design.md` §7.1 / `verification.md` §3.2 已登记缺口） | **缺能力**（范围误用缝） | 新增 `answer_scope`：DB 身份派生授权组织 ∩ 用户筛选；越界 403；无组织空卡不回落 A；补充范围切换清除旧明细测试 | 本包（A2）+ D1（身份） |
| CHAT-01.C03 | 联 | 样本服务端选图（line/bar/table 互斥）已验（V1.5.1 后端单测 + 集成 + 前端） | 样本证据有效；**真实路径待 A1** | 保留样本证据并回归；补真实运行 `RATIO_AGGREGATE` / 混合单位回退表格契约映射 | 本包 + A1 |
| CHAT-01.C04 | 联 | 样本服务端分页总量不变 / 追问 30 / 重置 60 已验（V1.5.1 单测+集成+前端） | 样本证据有效；**真实路径待 A1** | 保留样本证据；补「A+B 切回 A：140→60 且旧范围标签清除」测试；真实运行契约复用服务端 `total` | 本包 + A1 |
| CHAT-01.C05 | 联 | 失权后点引用只显示失权（前端 403 桩）；反馈带 `executionId` 落库（后端集成）已验；真实 PDF/Excel 换版/失权未验 | 前端行为有效；**真实撤权/换版待 C1+D1+A1** | 补「附件不可用时保留获准正文」断言；真实证据版本字符串（`v1`）保留展示、数值版本才传原件端点 | 本包 + C1 + D1 + A1 |
| CHAT-01.C06 | 改 | 旧流不覆盖新卡片（`streamGen` 代次锁）已验；**错误重试不重复展示未补测/未实现重试交互**（V1.5.1 归档待补） | **缺能力 + 缺证据** | 新增 `chatStore.retryMessage`（移除失败轮次后原位重发）+ 错误消息重试按钮；测试「一次重试只 1 张卡、1 个助手消息、旧流迟到不覆盖」 | 本包 |
| CHAT-01.C07 | 复 | 口径不可用 / 样本请求失败 / 样本未启用已有前端测试；真实查询越权 403 已有 INT-04 测试 | 证据有效；样本端点改服务端派生后需补 403 失权态 | 样本面板区分 403（失权横幅）与超时；回归既有三例 + 新增样本 403 / 无授权组织空卡 | 本包 + A1 |
| CHAT-01.C08 | 复 | 关样本开关 ⇒ 面板不渲染/端点 404 已验；原正文/证据路径保留 | **缺证据**：缺「关闭样本仍可展示真实消息」专项断言 | 补组件测试：`AnswerSamplePanel enabled={false}` 时真实消息卡片仍正常渲染；保留 #305 抽屉默认收起断言 | 本包 |
| CHAT-01.C09 | 联 | 卡片不自行重算（服务端 total/指标）与失权 403 不显示摘要已验（V1.5.1） | 前端证据有效；**真实撤权后重开待 D1/C1/A1** | 补范围越界（`SCOPE_VIOLATION`）整体隐藏断言与真实运行映射；交付 `scope-redaction.md` 拒绝样例 | 本包 + D1 + C1 + A1 |

> 「待 A1 / D1 / C1」= 外部条件未到位，**保留待验**，不降级验收标准、不拿模拟成功替代外部证据。

## 2. 基线复用项（未重写）

- `#305` 样本抽屉（`38b1b7c6`）交互原样保留：入口按钮 + `Drawer` 默认收起 + `forceRender`。
- `AnswerCard` / `AnswerMetrics` / `AnswerScopeBar` / `AnswerDataView` / `AnswerEvidencePanel` /
  `AnswerStatusBanner` / `AnswerFeedbackBar` / `AnswerSamplePanel` 既有结构与组件测试。
- 后端样本聚合 / 服务端选图 / 服务端分页 / 生产 73.33% / 零总计划 EMPTY（`answer_sample_service.py`）。
- 反馈落库与校验（`answer_feedback.py` + `0227` 迁移）。
- 真实查询引擎授权组织判定语义（`ai_application_query._resolveOrganizations`，仅抽为共享纯函数）。
- `streamGen` 代次锁、引用重新鉴权（`openCitationEvidence` → `fetchDocumentSource`）。

## 3. 本包实际修改文件

### 后端（新增 1 + 修改 5）

- 新增 `backend/app/services/answer_scope.py`（授权范围派生 + 筛选求交 + 筛选清洗）
- 修改 `backend/app/api/v1/answer_samples.py`（采购样本端点接入服务端派生授权范围）
- 修改 `backend/app/services/answer_sample_service.py`（无授权组织空卡；协议字段 `chat01-card/v2` / `degraded` / `degradationReasons` / `runId`）
- 修改 `backend/app/services/ai_application_query.py`（`_resolveOrganizations` 复用 `intersectRequestedOrganizations`）
- 修改 `backend/app/tests/unit/test_v15_chat_01_answer_sample.py`
- 修改 `backend/app/tests/integration/test_v15_chat_01_answer_samples.py`（**既有 integration 文件，无新增文件** ⇒ 不新增 CI 分片条目）

### 前端（新增 4 + 修改 12）

- 新增 `frontend/src/utils/answerRunCard.ts`（真实运行结果 → 卡片映射 + 降级/范围校验）
- 新增 `frontend/src/utils/answerCardMessage.ts`（消息来源优先级：`answerCard` > `applicationRun` > 旧字段降级）
- 新增 `frontend/src/tests/answerRunCard.test.ts`（契约测试）
- 新增 `frontend/src/tests/fixtures/v152Chat01RunCards.ts`（运行夹具，与 `card-fixtures.json` 同源）
- 修改 `frontend/src/types/answerCard.ts`、`frontend/src/types/chat.ts`、`frontend/src/api/chat.ts`、
  `frontend/src/utils/answerCard.ts`、`frontend/src/stores/chatStore.ts`、`frontend/src/components/chat/MessageItem.tsx`、
  `frontend/src/components/chat/MessageList.tsx`、`frontend/src/components/chat/answer/AnswerCard.tsx`、
  `frontend/src/components/chat/answer/AnswerSamplePanel.tsx`、`frontend/src/pages/ChatPage.tsx`、
  `frontend/src/i18n/zh-CN.ts`、`frontend/src/i18n/en-US.ts`
- 修改 `frontend/src/pages/__tests__/v15_chat_01.test.tsx`

### 归档

- 新建 `Harness/changes/2026-12-27-v152-chat-01/`（六件套 + `deliverables/card-fixtures.json` + `deliverables/scope-redaction.md`）
