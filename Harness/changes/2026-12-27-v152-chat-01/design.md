# CHAT-01 V1.5.2 设计与契约（design）

## 0. 目标与边界

**目标**：把 V1.5.1 的「回答卡片展示层」推进到 **真实回答 + 证据权限** 口径：

1. 样本端点的组织/供应商筛选**不再由客户端充当授权输入** ⇒ 服务端从 DB 身份派生授权范围并与筛选求交；
2. 真实运行结果（A1 `applicationRun` / 规范化 `answerCard`）**映射到消息卡片**，缺数据给**明确状态 + 显式降级标记**；
3. 重试去重、旧流隔离、引用撤权重开不泄露；
4. 保持样本面与真实面隔离、保持 #305 抽屉原交互、开关默认关。

**不做**：不改业务统计口径（采购 D1–D7 / 生产 73.33% 仍为演练口径，业务签核 `unknown`）；
不新增迁移；不新增后端 integration 文件；不重写既有组件/样本聚合/反馈落点；不拿模拟成功替代真实外部证据。

## 1. 服务端授权范围派生与筛选求交

### 1.1 新模块 `backend/app/services/answer_scope.py`

- `resolveAuthorizedOrganizations(session, user)`：复用 `ai_application_resolution.resolveIdentity`
  从 **DB**（`users` / `user_roles` / `user_organizations`）解析当前用户，返回排序后的授权组织 code。
  - 身份不可信（无 `dbUserId` / 用户停用）⇒ `PermissionDeniedError`（403 `IDENTITY_UNTRUSTED`），fail-closed。
- `normalizeListFilter(values)`：清洗筛选列表（去空白 / 去重保序），上限 **20 个**、单个 **≤64 字符**；
  超限 ⇒ `ValidationError`（422，`FILTER_VALUE_TOO_LONG` / `TOO_MANY_FILTER_VALUES`）。
- `intersectRequestedOrganizations(authorized, requested)`（**纯函数**，样本端点与真实查询引擎共用）：
  - `requested` 为空 ⇒ 返回全部 `authorized`（排序）；
  - `requested` 含授权外组织 ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`（与真实查询引擎同码，**不泄露授权列表**）；
  - 全部在授权内 ⇒ 返回 `requested ∩ authorized`（排序）；
  - `authorized` 为空且无请求 ⇒ 空元组。
- `resolveScopedOrganizations(session, user, requested)` = 上面两步组合。

### 1.2 样本端点（`api/v1/answer_samples.py`）

`GET /answer-samples/procurement`：
- 新增 `session: AsyncSession = Depends(getDb)`；
- `orgScope = await resolveScopedOrganizations(session, _user, _splitKeys(orgs))`（**服务端派生**，`orgs` 仅作筛选）；
- `supplierScope = normalizeListFilter(_splitKeys(suppliers))`（仅收窄，不扩权）；
- 传给 `sampleProcurementCard(orgs=orgScope, suppliers=supplierScope, ...)`。

`GET /answer-samples/production` 不接收 orgs/suppliers，保持既有行为（仅新增协议字段）。

### 1.3 `answer_sample_service.sampleProcurementCard`

- 删除 `orgs or (SAMPLE_ORG_A,)` 默认回落；**空组织范围 ⇒ 空卡**（`state=EMPTY`、
  `reason=NO_AUTHORIZED_SCOPE`、`metrics=[]`、`rows=[]`、`total=0`、`chartType=null`）。
- 返回卡片新增协议字段：`protocolVersion="chat01-card/v2"`、`degraded=false`、
  `degradationReasons=[]`、`runId=null`（生产样本同样）。

### 1.4 真实查询引擎对齐

`ai_application_query._resolveOrganizations` 改调 `intersectRequestedOrganizations`（去重复实现）。
既有语义（403 `ORGANIZATION_OUT_OF_SCOPE` / 默认全部授权组织）逐字保持；由既有
`test_v14_p108_runtime.py` 越权用例回归。

## 2. 回答卡片协议 `chat01-card/v2`

在 V1.5.1 `AnswerCardModel` 基础上新增显式字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `protocolVersion` | string | 缺省 `chat01-card/v1`（旧样本/旧消息）；真实运行/新样本为 `chat01-card/v2` |
| `degraded` | boolean | 显式降级标记（服务端返回或归一化器判定） |
| `degradationReasons` | string[] | 稳定原因码（见 §3.2） |
| `runId` | string \| null | A1 运行号（跨系统追踪；样本/旧消息 null） |
| `evidence[].versionId` | number \| string \| null | 兼容真实知识快照的字符串版本（如 `v1`）与文档数值版本 |

### 2.1 前端归一化入口

```
MessageItem
  └─ answerCardFromChatMessage(message)        utils/answerCardMessage.ts
       1) message.answerCard   → normalizeAnswerCard()        (utils/answerCard.ts)
       2) message.applicationRun → answerCardFromApplicationRun() (utils/answerRunCard.ts)
       3) 旧字段（KPI/citations/queryPlan/executionId）→ legacy 卡片 + degraded=true (REAL_RUN_FIELDS_MISSING)
       4) 无内容 → null（旧纯文本不套卡）
```

- `normalizeAnswerCard` 是**唯一收窄边界**：未知形状返回 `null`；`degradationReasons`
  兼容 `degradedReasons` 别名；`evidence.versionId` 接受数值或非空字符串。
- 真实运行 `answerCardFromApplicationRun(run, fallbackExecutionId)`：
  - 输入：`AiApplicationRun` 读模型 `{runId, executionId, status, result}`；
    `result` 为 `ai_application_query` 输出（`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`）。
  - 输出：经 `normalizeAnswerCard` 的 `AnswerCardModel`；非对象 ⇒ `null`。

## 3. 真实运行映射规则（`utils/answerRunCard.ts`）

### 3.1 字段映射（逐字取服务端，不在前端重算）

| 来源（`result.*`） | 卡片字段 |
|---|---|
| `organizationCodes`（服务端有效范围） | `scope.organizationCodes`（**必填数组**；缺失 ⇒ `SCOPE_MISSING`） |
| `filters.supplierKeys` / `filters.organizationCodes` | `scope.supplierKeys` / 范围校验（请求组织必须在授权内） |
| `filters.period`/`siteCode`/`unit` 或顶层同名字段 | `scope.period` / `siteCode` / `unit` |
| `OVERDUE_OPEN_LINES`：`overdueLines` / `overdueQty` / `overdueByUnit` | 指标 `overdueLines` / `overdueQty`；`mixedUnits = overdueByUnit 单位数 > 1`；`total = overdueLines` |
| `OVERDUE_OPEN_LINES`：`rows` | `rows`（原样）；固定列定义 `OVERDUE_COLUMNS`；行集缺失保留指标并加 `ROWS_MISSING` |
| `RATIO_AGGREGATE`：`numerator` / `denominator` / `value` / `displayText` / `status` / `reason` | 指标 `completedQty` / `plannedQty` / `completionRate`（`status=NO_DATA` ⇒ `EMPTY`，`completionRate=null` 不写 0%） |
| `citations[]`（`citationId`/`documentId`/`versionId`/`locator`） | `evidence[]`（`kind="policy"`，标题=文档名/快照/citationId，`handle=documentId`，版本原样） |
| `dataset` / `appKey` / `versionNo` / `manifestDigest` | `evidence[]` 的 `kind="data"`（数据来源与条款分开） |
| `answer.answerStatus`（≠ `OK`） | 追加降级原因（如 `LLM_UNAVAILABLE`、`MODEL_NOT_FOUND`） |
| `degraded` / `degradationReasons` / `degradedReasons`（run 或 result） | 透传；`degraded=true` 且无原因 ⇒ `SERVER_DEGRADED` |
| `run.status`（≠ `SUCCEEDED`/`OK`） | 卡片 `UNAVAILABLE` / `RUN_<status>` |
| `runId` / `executionId`（或消息 `executionId` 兜底） | `runId` / `executionId`（反馈入口据此挂原执行） |

- `chartType`：服务端未给图型时，逾期明细回退 **table**（`OVERDUE_OPEN_LINES` 有行时；
  `visualRationale=CHAT01_DETAIL_TABLE`），**不发明趋势/条形图**；混合单位强制 `mixedUnits=true` + 表格。
- 有行 + `answerCard` 规范载荷时，渲染走既有 `ChartRenderer` / `useTablePagination` 模板，不新增分页实现。

### 3.2 显式状态与降级原因码

| 原因码 | 触发 | 卡片状态 |
|---|---|---|
| `SCOPE_MISSING` | `result.organizationCodes` 不是数组 | `UNAVAILABLE` |
| `SCOPE_VIOLATION` | 行 `orgCode` 或 `filters.organizationCodes` 超出 `organizationCodes` | `UNAVAILABLE`（行/合计/图/引用全清空） |
| `NO_AUTHORIZED_SCOPE` | 授权组织为空且无行 | `EMPTY`（无指标/行） |
| `METRICS_MISSING` | 核心指标缺失 | `UNAVAILABLE` |
| `RESULT_<STATUS>` | 比率结果非 `OK`/`NO_DATA` | `UNAVAILABLE` |
| `RUN_<STATUS>` | 运行状态非成功 | `UNAVAILABLE` |
| `RUN_RESULT_MISSING` | 运行结果缺失 | `UNAVAILABLE` |
| `UNSUPPORTED_RESULT_KIND` | 未识别 `kind` | `UNAVAILABLE` |
| `ROWS_MISSING` | 缺 `rows` 但指标存在 | 保留指标 + `degraded` |
| `SERVER_DEGRADED` | 服务端 `degraded=true` 无原因 | `degraded` |
| `LLM_<ANSWER_STATUS>` | 模型不可用/失败/缺模型 | 保留数据 + `degraded` |
| `REAL_RUN_FIELDS_MISSING` | 旧消息只有 KPI/引用/计划/执行号 | 可读 + `degraded` |

> 「未知/缺数据」不写成 0 或成功；样本/真实两边都不做算术。

### 3.3 样本端点与真实运行承载

- `ChatResponse` / SSE `done` / `ChatMessage` 前端类型增加可选 `answerCard?: unknown`、`applicationRun?: unknown`；
  `api/chat.ts` 的 `done` 帧透传；`chatStore` 在 `onDone`、非流式分支、历史 `toChatMessage` 回填；
- 后端 `ChatResponse` **本包未改字段**（A1 将按契约在同步响应 / `done` / 历史行提供；字段缺省时走旧消息降级路径）；
- `ENABLE_ANSWER_SAMPLES` 只管样本端点/面板；真实消息渲染不依赖该开关。

### 3.4 普通响应与流式末包差异

| 链路 | 承载位置 | 字段提取 | 回填落点 |
|---|---|---|---|
| 普通（非流式） | `ChatResponse`（`POST /api/v1/chat`） | `normalizeChatResponse` 透传 `answerCard` / `applicationRun`；`chatStore` 非流式分支 patch | 最后一条助手消息（`patchLastMessage`） |
| 流式 | SSE `done` 帧（`POST /api/v1/chat/stream`） | `dispatchFrame("done")` 取 `d.answerCard ?? null`、`d.applicationRun ?? null` → `StreamSummary` | `onDone` patch（`streamGen === gen && currentAssistantMessageId` 守卫） |
| 历史回放 | `GET /api/v1/sessions/{id}/messages` | `toChatMessage` 透传同名字段（缺省 null） | `loadSessionMessages` 替换 messages |

- 两者最终走**同一个** `answerCardFromChatMessage` 归一化器；`done` 帧与同步响应字段同形。
- 流式差异：既有的 `chart` 事件仍可先于 token 到达（旧消息图表走 `message.chartType/chartOption`）；
  真实运行卡片自带 `result`/`rows`，不依赖 `chart` 帧；若 `done` 同时带 `answerCard` 与旧字段，
  **`answerCard` 优先**，避免同一回答出现两张卡。
- 历史回放：后端当前 `ChatMessageRead` 未含 `answerCard`/`applicationRun`；前端已兼容读取。若 A1 未落库，
  历史消息走旧字段 + `REAL_RUN_FIELDS_MISSING` 显式降级（不伪装完整），列为联调前置项。

## 4. 重试去重与旧流隔离（C06）

- `chatStore.retryMessage(messageId)`：
  - 前置：`loading=false` 且已选数据源；目标必须是 `isError` 的 assistant 消息，前一条必须是 user 消息；
  - 动作：**不可变**过滤掉失败的用户+助手轮次（`messages.filter`），清 `error/interrupted`，调用
    `sendMessage(question, true, null)` 原位重发一次；
  - 效果：一次重试后只存在 1 个用户消息 + 1 个助手消息 + 1 张回答卡片，不重复堆叠；
  - 旧流：`sendMessage` 领新 `streamGen` 代次 ⇒ 旧失败流迟到的 `onToken/onDone` 被 `isCurrent()` 丢弃。
- `MessageItem` 错误分支新增可选 `onRetry` ⇒ `message-retry` 按钮；`MessageList` → `ChatPage` 接线到 store。

## 5. 证据撤权（C05/C09）

- 卡片只展示引用标识（标题 / 版本 / 位置）；正文须点击「打开」时经 `fetchDocumentSource` **重新鉴权**。
- 版本锚点：仅数值 `versionId` 传 `fetchDocumentSource` 第 3 参；真实快照的字符串版本（`v1`）在卡片上展示
  「版本 v1」，不传错类型。
- 403/401 ⇒ `answer-evidence-forbidden`，**不渲染 `answer-evidence-content`**；
  答案已获准正文**保留**（附件不可用不抹正文）；408/504 ⇒ timeout；其它 ⇒ error。
- 反馈入口：`executionId` 缺失不显示入口；提交走 `POST /api/v1/answer-feedback`（服务端派生 actor、只增不改）。

## 6. 样本面板（保留 #305 交互）

- Drawer 默认关闭、入口按钮 `answer-sample-open`，内容 `forceRender`（关闭不占布局）；不重写。
- 请求失败分类：403/401 ⇒ `AnswerStatusBanner kind="forbidden"`；其它 ⇒ `timeout`；不伪造旧卡。

## 7. 下游交接

- `deliverables/card-fixtures.json`：协议版本、规范卡片、真实运行夹具、拒绝样本、重试夹具；
- `deliverables/scope-redaction.md`：授权派生/求交/脱敏规则、身份矩阵、样本-真实隔离、下游消费要点与回执状态。
