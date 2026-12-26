# CHAT-02 V1.5.2 设计与契约（design）

## 0. 目标与边界

**目标**：把 V1.5.1 的「明细面板 + 收藏 + 报告」与真实回答接通：

1. **目标供给**：消息生成（同步响应）、流结束（SSE `done`）、历史恢复
   （`GET /api/v1/sessions/{id}/messages`）三处由**服务端**给出同一形状的
   `analysisTarget`（协议 `chat02-target/v1`）；缺目标给显式 `unavailableReason`；
2. **运行号绑定**：`/chat-analysis/*` 带 `runId`（A1 运行号）或可解析的
   `executionId` 时，服务端据运行快照重建对象 / 指标 / 筛选 / 授权快照；
   客户端改写目标或筛选 ⇒ 409 拒绝；
3. **重试绑定**：分析件生成中断后重试绑定原操作（`Idempotency-Key` 幂等），
   不重复发放链接、不留半成品；同一键异内容 ⇒ 409；
4. **复用**既有下钻 / 收藏 / 报告 / 逐点重验 / `report_instance` 隔离，不重写。

**不做**：不新增迁移（迁移头保持 `0233`）；不改业务统计口径（采购 D1–D7 / 生产
73.33% 仍为演练口径）；不改 A1 / A2 / B1 / D1 上游实现；不把模拟成功当外部证据；
不代签 G1–G5。

## 1. 分析目标协议 `chat02-target/v1`

```json
{
  "protocolVersion": "chat02-target/v1",
  "source": "CHAT_KPI | APPLICATION_RUN | CLIENT_DECLARED",
  "objectCode": "PUR_ORDER_DETAIL | null",
  "metricCode": "OVERDUE_LINES | null",
  "runId": "A1 运行号 | null",
  "executionId": "执行号 | null",
  "filters": {
    "orgCodes": ["A"], "supplierKeys": [], "materialKeys": [],
    "dateFrom": null, "dateTo": null, "monthsBack": 12,
    "minOverdueDays": null, "overdueOnly": true
  },
  "authorizationScope": {
    "organizations": ["A"], "effectiveRoles": ["user"],
    "policyFingerprint": "fp-... | null", "policyVersion": 7,
    "policyAssets": ["..."] | null
  },
  "snapshot": {
    "semanticVersion": "2026.12.1 | null",
    "semanticReleaseId": null,
    "datasetSnapshot": { "datasetKey": "...", "runNo": 1, "sourceVersion": "..." },
    "rowKeysDigest": "sha256 | null",
    "rowCount": 2,
    "degradation": { "degraded": true, "reasons": ["UNIFIED_QUERY_NOT_BOUND"], "known": true }
  },
  "unavailableReason": "NO_METRIC_EVIDENCE | LEGACY_MESSAGE_NO_EXECUTION | METRIC_NOT_MOUNTED | null"
}
```

- 实现：`backend/app/services/chat_analysis_target.py`（**只读**、零迁移、不写任何表）。
- 来源：
  - `APPLICATION_RUN`：`ai_application_run`（归属 `principal == 当前 DB 身份`）的
    `result.runContract`（A1 `int04-run-contract-v1`）→ 对象 / 指标 / 授权组织 /
    语义版本 / 数据集快照 / 行键摘要 / 降级原因；
  - `CHAT_KPI`：聊天 L1 KPI 回答 —— `metricCode = kpi_code`，对象由
    `business_object_kpi` 反查；授权快照 = 执行时落库的 `session_message.policy_*`；
    历史恢复用 `session_message.execution_id` → `evidence(source_type=METRIC_RESULT).payload.metric_code`；
  - `CLIENT_DECLARED`：旧调用方未带运行号时的回显（兼容路径，不用于授权判定）。
- **筛选快照不猜**：只有显式登记的指标（`OVERDUE_LINES` / `PROCUREMENT_OVERDUE_LINES`）
  才有默认 `overdueOnly=true`；未登记 ⇒ `filters=null`；应用运行按
  `result.kind == OVERDUE_OPEN_LINES` 重建 `overdueOnly=true`。

## 2. 三处供给与前端消费

| 路径 | 服务端承载 | 前端落点 |
|---|---|---|
| 消息生成（非流式） | `ChatResponse.analysisTarget`（仅目标非空时序列化；缺省时**不出现该键**，保持 P1-01 旧事件形状基线不变） | `sendMessage` 响应 patch `messages[].analysisTarget` |
| 流结束（SSE `done`） | L1 前奏分支 `done` 帧 `analysisTarget`（无目标不新增键） | `dispatchFrame("done")` → `StreamSummary.analysisTarget` → `chatStore` onDone（首发 + 续跑） |
| 历史恢复（刷新 / 旧会话） | `ChatMessageRead.analysisTarget`（`loadFullMessages` 批量解析，避免 N+1） | `toChatMessage` → `message.analysisTarget` |

**前端归一化入口**：`frontend/src/utils/analysisTarget.ts::analysisTargetFromChatMessage`：

1. `message.analysisTarget`（服务端 `chat02-target/v1`）→ 收窄；带 `unavailableReason`
   ⇒ `target=null` + 原因（不猜默认对象）；
2. 否则从 A1 `applicationRun` / A2 `answerCard` 的 `runContract` 派生
   （`objectCode` / `metricKey` / `runId` / `executionId` / `filters`；请求组织越界 ⇒
   `SCOPE_VIOLATION`，不建立目标）——**消费端契约**，真实运行带运行号也能下钻；
3. 无对象 / 指标 ⇒ `null`（`AnswerCard` 不渲染空壳面板；`MessageItem` 无诊断原因时不显示任何东西）。

`AnswerCard` 新增可选 `drilldownUnavailableReason`：有原因但不可下钻时显示
「暂不可下钻（原因：…）」，不渲染空壳按钮。

## 3. 运行号绑定与拒绝（服务端）

`bindAnalysisTarget(session, user, runId?, executionId?, objectCode?, metricCode?, filters?)`：

- **runId 优先**：`resolveApplicationRunTarget`
  - 不存在 / 非本人 ⇒ **404 `ANALYSIS_TARGET_NOT_FOUND`**（不泄露存在性）；
  - 运行未成功 ⇒ **409 `ANALYSIS_TARGET_UNAVAILABLE` / `RUN_NOT_SUCCEEDED`**；
  - 历史运行缺契约 / `unknown` / 无对象或指标 ⇒ **409 `ANALYSIS_TARGET_UNAVAILABLE` / `LEGACY_RUN_MISSING_CONTRACT`**；
  - 客户端 `objectCode` / `metricCode` 与快照不一致 ⇒ **409 `ANALYSIS_TARGET_MISMATCH`**；
  - 客户端非默认 `filters` 与快照不一致 ⇒ **409 `ANALYSIS_TARGET_FILTER_MISMATCH`**；
  - 请求默认（空）筛选 ⇒ 接受服务端重建筛选。
- **executionId**：仅当该执行号确有 `session_message` + `METRIC_RESULT` 证据
  （对象可反查）时绑定；他人执行号 ⇒ 404；无法解析的存量执行号按旧路径兼容
  （现有调用方传任意 `executionId` + objectCode/metricCode 不回归）。
- **旧路径**：沿用 `resolveObjectCode`（缺对象且指标无法反查 ⇒ 422），目标标
  `CLIENT_DECLARED`，仅作回显 / 诊断。

端点：

- `POST /drilldown`：请求新增 `runId`；响应 `analysisTarget` 回显实际绑定目标
  （对象 / 指标 / 筛选由服务端快照重建；运行契约的 `semanticReleaseVersion` 只回显在
  `analysisTarget.snapshot` 做追溯，**不**作为统一语义查询的钉住版本——两套发布号
  不是同一命名空间，不猜映射；统一查询按已激活发布 / 既有口径执行）；
- `POST /favorites`：请求新增 `runId`；收藏仍**只存定义**（问题 + 对象 + 指标 +
  筛选；附 `run_id` 追踪），不含任何结果值；
- `POST /exports`：请求新增 `runId`；`objectCode` 改为可省略（runId 存在时由快照重建）。

## 4. 报告生成中断 / 重试绑定（幂等）

- `POST /exports` 读取 `Idempotency-Key`（`normalizeIdempotencyKey`，≤128）：
  - 首次生成：写入 `params.idempotency_key` 与 `params.operation_key = "<owner>:<key>"`；
  - 重复投递同键同内容（title / question / object_code / metric_code / filters 全同）
    ⇒ **200 回放同一件**（同 id / 同 `downloadPath` / 同 `sharePath`），不产生第二行；
  - 同键异内容 ⇒ **409 `IDEMPOTENCY_KEY_REUSED`**；
  - 生成中断（取数 / 口径不可用）⇒ 在写行之前抛错 ⇒ **零半成品行**；恢复后同键重试
    ⇒ 201 生成一次（绑定原操作键）。
- 存储仍复用 `report_instance`（`CHAT_ANALYSIS_EXPORT` / `CHAT_QUERY_FAVORITE`），
  M4 台账隔离守卫（`CHAT_` 前缀）不改；零迁移。
- 下载 / 分享 / 复制 / 历史回看仍逐点重判权（既有实现）；分享链接只发令牌、接收人
  带自己身份重新取数，不跨用户交付。

## 5. 实时 L1 流式落库（历史恢复前提）

流式入口 L1/L1C 前奏此前**不落库**（同步入口落库），导致流式 KPI 回答刷新后历史
里没有消息、更无法恢复 `analysisTarget`。本包在 `chat_stream_entry`
`_processStreamInner` 的 preamble 分支补 `_storeSessionMessages`（与同步入口同字段：
`routing_layer` / `latency_ms` / `token_cost_usd=0` / `chart_*` / `visual_rationale`），
执行号由 `_runL1AndL4Preamble` 中新增的 `beginExecution`（仅 Tier A / LEGACY 真实
执行；Tier C 仅口径说明不建号）落库 → 与 `METRIC_RESULT` 证据同号。

## 6. 授权与隔离

- 运行归属：`ai_application_run.principal == resolveIdentity(user).userId`；admin
  不绕过他人运行归属（沿用 INT-04 `_loadRunOwned` 同口径）。
- 执行号归属：`session_message.user_id == user.userId`（他人 ⇒ 404）。
- 下钻 / 收藏 / 导出仍走统一语义查询的行级授权（D1 矩阵）；目标快照只做**重建**，
  不替代运行时判权。
- 撤销 / 失效 / 关开关行为不变（见 `rollback.md`）。

## 7. 上游联调注记（诚实登记）

- A1 隔离夹具的运行契约键为 `PO` / `PROCUREMENT_OVERDUE_LINES`（p108 世界），
  CHAT-02 既有下钻夹具的目录键为 `PUR_ORDER_DETAIL` / `OVERDUE_LINES`（ont04 世界）
  ⇒ 两套夹具不在同一对象 / 指标命名下；本包用例以 runContract 携带
  `PUR_ORDER_DETAIL` / `OVERDUE_LINES` 验证「服务端据运行号重建 → 同口径下钻」，
  A1 实际夹具键与 CHAT-02 指标目录的对应须在联合环境核对（登记 `drill-trace.json`
  的 `gaps`；不猜映射、不改上游）。
- A2 卡片载荷与 `applicationRun` 已在后端「同步 / done / 历史」字段形状上就绪；
  真实聊天负载当前由 L1 KPI 路径供给 `analysisTarget`；通用 NL2SQL 回答没有对象级
  目标 ⇒ 不发 `analysisTarget`（不猜默认对象）。

## 8. R1 · 统一查询实际执行（承接 A1 INT-04）

**开关 / 回退**：沿用 B1 逐入口开关 `UNIFIED_SEMANTIC_QUERY_ENTRIES`（含 `ai_application` 才接入）。
默认仍为空（未列入口 ⇒ 旧路径直查，保留 `UNIFIED_QUERY_NOT_BOUND` 降级）；
关闭接入 = 从名单移除 `ai_application`（不新增开关、不碰数据库）。

**链路**：

```
POST /api/v1/ai-applications/{appKey}/query
  → ai_application_runtime.runQuery（授权 / 版本 / 资源解析沿用）
  → unifiedQueryEnabled("ai_application") ?
       ├─ 是 → unified_semantic_query.runUnifiedQuery(UnifiedQueryRequest{application=ApplicationDatasetQuery})
       │        └─ ai_application_unified_adapter.runApplicationDatasetQuery
       │             ├─ 授权组织 ∩ 请求组织（intersectRequestedOrganizations，越界 403）
       │             ├─ requireRefresh 刷新记录校验（409 DATASET_NOT_REFRESHED 同旧路径）
       │             ├─ 数据集行（ai_application_dataset_row）→ 行级 dataStamp
       │             ├─ 口径复用 ai_application_query._evaluateOverdue / _evaluateRatio
       │             │    （同一 procurement_caliber；不另立第二套统计口径）
       │             ├─ citations / datasetProvenance / appKey / versionNo / manifestDigest 同旧形状
       │             └─ resolveSemanticVersion（语义发布号；失败只告警不编造）
       │         → 成功：result["unifiedQuery"] = {source: UNIFIED_SEMANTIC_QUERY, queryHash,
       │                  semanticVersion, dataStamp, validityAt, authorizedOrganizations,
       │                  metricCode, metricVersion, businessTime, ...}
       │         → 能力缺失（未知 kind / 缺适配参数）：state=UNAVAILABLE +
       │                  APPLICATION_QUERY_UNSUPPORTED ⇒ 回落旧直查（保留降级）
       │         → 权限 / 校验 / 冲突错误原样上抛（不换宽权限直查）
       └─ 否（或回落）→ evaluateApplicationQuery（旧直查，保留 _RESULT_CACHE 与降级）
  → buildRunContract(querySource=UNIFIED 若真实统一成功，否则 APP_DATASET_DIRECT_READ)
```

**关键点**：

- 统一请求携带：`orgCodes = resolved.authorizedOrganizations`（当前授权组织）、
  `application.authorizedOrganizations`、`semanticVersion = resolved.semanticReleaseVersion`、
  `application.metricVersion`（清单指标版本）、
  `validityAt`（`asOfDate` 转 naive datetime，按 B1 契约由 `parseValidityAt` 解释为业务时区；
  生产 `period` 由 `application.filters/parameters` 携带，`businessTime.period` 回显）、
  `filters` / `parameters`（原样服务端入参）；
- **仅真实统一调用返回结果时**才把 `querySource` 记为 `UNIFIED_SEMANTIC_QUERY`：
  `buildRunContract` 的 `degradation.reasons` 不再出现 `UNIFIED_QUERY_NOT_BOUND`；
  能力缺失回落 / 开关关闭仍标 `UNIFIED_QUERY_NOT_BOUND`；
- 缓存：统一分支缓存键含身份 / 授权组织 / 数据集 / 应用版本 / 筛选 / 参数 / 语义版本 /
  时点 / **行级 dataStamp**（`org_code + row_key + payload` 摘要）⇒ 等量换行后摘要变、
  明细键变（不复用旧缓存）；旧直查缓存在关闭接入时照旧；
- 无权：应用解析阶段拒绝（`APPLICATION_NOT_AUTHORIZED`）；统一适配器内请求组织越界 ⇒
  403 `ORGANIZATION_OUT_OF_SCOPE`（异常直抛，不回落旧路径，不换宽权限）。

## 9. R2 · 真实运行 → 消息 → 下钻目标（承接 A2 CHAT-01）

**纯映射函数（A6/APP-02 调用）**：`frontend/src/utils/runReadMessage.ts::messagePatchFromRunRead(run)`：

```ts
messagePatchFromRunRead(run: unknown): {
  applicationRun: Record<string, unknown>;   // 交给 A2 answerCardFromApplicationRun（卡片 + 获准引用）
  executionId: string | null;                // 反馈 / 统一追踪键
  analysisTarget: AnalysisTargetPayload | null; // chat02-target/v1（含 runId / filters / unavailableReason）
  unavailableReason: string | null;
} | null
```

- 输入 = R1 `POST /api/v1/ai-applications/{appKey}/query` 的 `RunRead`
  （`runId` / `executionId` / `status` / `result.runContract` / `result.citations`）；
- **只映射**服务端字段（不解析文本数字、不自行拼查询）；下钻请求带 `runId`，
  由 `POST /api/v1/chat-analysis/drilldown` 按**当前主体**重新鉴权并重建筛选 / 授权快照；
- 失败 / 缺目标：`status != SUCCEEDED` ⇒ `RUN_<status>`；缺结果 ⇒ `RUN_RESULT_MISSING`；
  缺契约 / 历史 `unknown` 契约 / 缺对象指标 ⇒ `LEGACY_RUN_MISSING_CONTRACT`；
  请求范围越界 ⇒ `SCOPE_VIOLATION`（不建立目标）；原回答仍可读（卡片降级/诊断），
  不渲染空壳下钻面板；
- 消息管线（实时 / 流式 / 历史）与 `MessageItem` 接线见 §2；本包同时确认
  **首次丢失点**：修复前 ① 真实消息无服务端 `analysisTarget`；② 流式 L1/L1C 未落库
  （刷新后无消息、无目标）；③ 前端无 `RunRead → 消息` 纯映射（A2 只消费消息字段）；
  修复后同一 `runId` 贯穿"响应 → 消息 → 点击明细 → 收藏/报告 → 历史重开"。
