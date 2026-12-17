---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/procurement_copilot.py
  - backend/app/api/v1/procurement_agents.py
  - backend/app/api/v1/procurement_analytics.py
  - backend/app/domain/copilot_scenario_models.py
  - backend/app/domain/procurement_copilot_models.py
  - backend/app/domain/procurement_copilot_schemas.py
  - backend/app/services/copilot_scenario_render.py
  - backend/app/services/copilot_scenario_service.py
  - backend/app/services/copilot_scenario_slot_validation.py
  - backend/app/services/procurement_copilot.py
  - backend/app/services/procurement_copilot_conversation.py
  - backend/app/services/delivery_tracking_query.py
  - backend/app/services/delivery_tracking_overview.py
  - backend/app/services/pending_delivery_query.py
  - backend/app/services/procurement_query_utils.py
  - backend/app/services/data_permission_feature_access.py
  - backend/app/services/agent_orchestration_runner.py
  - backend/scripts/seed_copilot_scenarios.py
  - backend/scripts/seed_menu_config.py
  - backend/app/main.py
  - frontend/src/pages/ProcurementCopilotPage.tsx
  - frontend/src/components/copilot/ScenarioAdvancedParams.tsx
  - frontend/src/hooks/useFeatureAccess.ts
  - Harness/changes/2026-11-28-fix-scenario-slot-range/summary.md
  - Harness/changes/2026-11-21-i3-copilot-agent/summary.md
  - Harness/changes/2026-11-21-copilot-multiturn/summary.md
  - Harness/changes/2026-11-23-copilot-prod-fixes/summary.md
tags: [业务域, 采购]
---

# 采购 Copilot（场景化问答）

> 把「一句采购问题」翻译成**一次采购域只读 Agent 的编排运行**，再把这次运行的过程以 SSE 推给前端；
> 边界是**提问组装 + 场景化取数**，Copilot **不新造执行引擎**（复用 `AgentOrchestrationRunService.createRun`），
> 也**不含任何写操作**——所有取数都经只读 SQL 管线与本体绑定闸。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/procurement/copilot`（菜单 `item.procurementCopilot` sort 2700，**可见**，`backend/scripts/seed_menu_config.py:92`） | `GET /api/v1/procurement/copilot/scenarios` | `copilot_scenario` | 场景卡片墙数据源；`enabled=true` + `required_role` 过滤 |
| 同上 | `POST /api/v1/procurement/copilot/messages` | `procurement_copilot_conversation` / `_turn` / `agent_orchestration_run` | 统一对话入口；`mode=stream` 走 SSE，`mode=task` 走 202 任务引用 |
| 同上（侧栏「历史会话」） | `GET /api/v1/procurement/copilot/conversations` | `procurement_copilot_conversation` | **只列自己的**会话（按 `created_by` 过滤） |
| 同上 | `GET /api/v1/procurement/copilot/conversations/{id}` | 同上 + `agent_orchestration_run` | 会话详情（每轮的状态 / 答案 / pauseCode） |
| 同上 | `POST .../{id}/pin`、`DELETE .../{id}` | `procurement_copilot_conversation` | 置顶（`pinned_at`）/ 删除；别人的会话一律 404 |
| 同上（欢迎态统计卡） | `GET /api/v1/procurement/pending-delivery/summary`、`/sites`、`/delivery-tracking/overview` | 业务库（只读） | 零 LLM 的业务现状卡，不进编排 |
| （自由对话下拉） | `GET /api/v1/procurement/agents/catalog` | `agent_definition` / `agent_tool_config` | 采购 Agent 目录（`PROCUREMENT_` 前缀；**不暴露 handlerRef**） |

**装配**：Copilot router 挂在 `settings.enableAgentOrchestration` 条件内
（`backend/app/main.py:810-836`）⇒ **编排开关一关，整个采购 Copilot 面 404**（不是 403）。
路由级依赖统一是 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`。

## 业务逻辑

### 1. 场景是 DB 业务资产，不是前端硬编码

场景（卡片 / 槽位表单 / 提问模板 / chips / 结果渲染器）全部落在 `copilot_scenario` 表
（`backend/app/domain/copilot_scenario_models.py:28-63`）。加一个场景 = 往
`backend/scripts/seed_copilot_scenarios.py` 的 `SEEDS` 里追加一条并重跑脚本，
**前端零改动**。当前三个场景（`backend/scripts/seed_copilot_scenarios.py:102-236`）：

| scenario_code | 绑定 Agent | 结果渲染器 | 周期/期间类槽位 |
|---|---|---|---|
| `pending_delivery` | `PROCUREMENT_SOURCING` | `pending_delivery` | `monthsBack`（1..36）、`minOverdueDays`（≥0） |
| `supplier_risk` | `SUPPLIER_RISK_AGENT` | `supplier_risk` | 无（单供应商编码槽） |
| `delivery_tracking` | `DELIVERY_TRACKING_AGENT` | `delivery_tracking` | `monthsBack`、`anchorDay`、`periodIndex` |

⚠️ **写场景配置没有 API**：`CopilotScenarioService.save()`（`copilot_scenario_service.py:58-112`）
带完整的 fail-closed 校验（渲染器 / 槽位 type 白名单、`codePattern` 正则可编译、
`minimum`/`maximum` 必须是数值），但**只被单测调用**（`backend/app/tests/unit/test_copilot_scenario_service.py`）。
运维改配置只能走 SQL ⇒ **绕过全部这些校验**；写进非法 `result_renderer` 或坏 `codePattern`
不会立刻报错，而是运行时**静默降级**（`copilot_scenario_render.py:60` 的 `re.error → fail-closed 不命中`）。

### 2. 提问组装在服务端：冲突让位 + 模板替换

前端只传 `scenarioCode` + 结构化 `slots` + 用户文字；渲染在
`copilot_scenario_render.renderScenarioQuestion()`（`copilot_scenario_render.py:92-143`）：
- **冲突让位**：用户文字命中的维度（`conflictKeywords` 子串 或 `codePattern` 正则）**该槽位不进参数尾注**
  （`:127`）——按「以用户问题描述为准」的生产口径。
- **模板替换**：`{slot}` 占位用槽位值替换（`str.replace` 而非 `str.format`，模板里可能有别的花括号）。
- **仲裁尾注**：结尾固定追加「若上方括号内的参数与用户问题描述冲突，以用户问题描述为准。」（`:142-143`）。

⚠️ **两个反直觉点**：

- **必填槽位只在「用户没写文字」时才校验**：`if missing and not lead:`（`:117`）——
  用户一旦写了主句，**必填槽位缺失不再报 422**，请求照发。
- **冲突让位是「丢弃」不是「优先」**：用户文字里出现「供应商」二字 ⇒ `supplierKeys`
  槽位的值**整个从问题文本里消失**（不是排在后面）。此时若用户文字里又没给出具体供应商编码，
  工具就**没有任何供应商过滤条件** ⇒ 与「槽位填 1 ⇒ 查了所有供应商」同一类静默错误结果。

### 3. 槽位范围的两层防线（代码契约 + seed 补丁）★核心

2026-11-28 生产缺陷：到货跟踪场景「周期期序」填 `1` ⇒ **查询了所有供应商**。
根因是四环叠加（缺一不可）：①`periodIndex` 语义 `0=本期 / -1=上期`，正数非法；
②前端 number 槽位无范围校验；③工具报错后 **runner 记 FAILED 但不终止 run**，回主循环让 LLM 重规划；
④**场景槽位只拼进问题文本，没有「槽位 → 工具参数」的强制注入** ⇒ LLM 重规划时丢了 `supplierKeys`。

修复分两层防线，**真值来源不同**：

| 层 | 规则来源 | 真值位置 | 生产是否立即生效 |
|---|---|---|---|
| A（体验层） | `slot_schema[].minimum` / `maximum` | **DB**（可被管理员改、可过期） | ❌ 依赖 seed 补丁 |
| B-配置层（通用） | 同上（按 `slot_schema` 声明逐槽位比对） | **DB** | ❌ 依赖 seed 补丁 |
| **B-契约层（硬约束）** | `periodIndex ≤ 0`、`anchorDay ∈ 1..28` | **代码**（`copilot_scenario_slot_validation.py:56-62`） | ✅ **立即生效** |

- **契约层**：`copilot_scenario_slot_validation._validateContractRanges()`（`:164-192`）
  —— 只对**场景声明了**该槽位时生效（未声明 = 与本场景无关，不误报）。
  规则与工具契约同源：`delivery_tracking_query._resolveAnchor` 的
  「periodIndex 不能为正数（未结束的周期不可查询）」（`delivery_tracking_query.py:183-184`）
  与 `_MAX_ANCHOR_DAY = 28`（`:119`）。
- **A 防线（前端）**：`ScenarioAdvancedParams` 从 `slotSchema.minimum/maximum` 取范围
  （`frontend/src/components/copilot/ScenarioAdvancedParams.tsx:39-46`），越界判定
  `isOutOfRange`（`:56-61`）、默认值按范围夹取 `clampToRange`（`:64-68, 190-197`），
  下界兜底 `min={range.min ?? 0}`（`:203`）。
  ⇒ **A 防线完全依赖 DB 里的 min/max** ⇒ DB 没打上 seed 补丁 ⇒ 前端根本不限范围。
- **成对校验**（`:195-214`）：`periodIndex` 必须与 `anchorDay` 一起使用；**仅当场景同时声明这两个槽位时**
  才校验（2026-11-28 收窄，避免对「本就无此槽位」的场景误报）。

⚠️ **seed 补丁为何必要（生产上线的必做动作）**：`seed_copilot_scenarios` 用
`pg_insert(...).on_conflict_do_nothing(index_elements=["scenario_code"])`
（`backend/scripts/seed_copilot_scenarios.py:367-371`）⇒ **行已存在时不覆盖任何字段**
⇒ 存量库的 `slot_schema` 拿不到新增的 `minimum` / `maximum` ⇒ **A 防线与 B-配置层同时失效**。
两个例外处理：
- `RETIRED_SLOT_KEYS`（`:243-246`）：定向删除已退役槽位键（如 `pending_delivery.datasourceId`），
  管理员自加的槽位不动；
- `SLOT_FIELD_PATCHES`（`:263-273`）+ `_patchSlotFields()`（`:314-352`）：**只合并**登记字段到
  **已存在的同名槽位**，保留该槽位其它字段（`label` / `type` / `conflictKeywords` / `hint`），
  不新增槽位、不整体 upsert。

⇒ **上线必跑**（顺序：新镜像起来 → 再跑 seed → 复核）：
```bash
cd backend && python -m scripts.seed_copilot_scenarios
```
预期 stdout 出现 `patched delivery_tracking: merged slot fields for ['anchorDay', 'monthsBack', 'periodIndex']`
与 `patched pending_delivery: merged slot fields for ['minOverdueDays', 'monthsBack']`；
**重复执行幂等**（第二次无 `patched` 输出、无写库）。

⚠️ **补丁登记值是「权威值」**：每次跑 seed 都会把管理员手工改宽的 min/max **回滚到登记值**
（`_patchSlotFields` 用 `{**slot, **fields}` 覆盖）。这与「配置可被管理员调宽」的直觉相反。

### 4. 残余缺口：槽位只拼进问题文本，**不做强制注入**

`renderScenarioQuestion` 的产物是一段**自然语言 + 括号参数**的文本
（`copilot_scenario_render.py:143`），**没有任何「槽位 → 工具入参」的映射**。
工具参数由 **planner LLM 从文本里自由发挥**。

后果（与 §3 的第③④环同源）：
- 工具报错 → runner **不终止 run**（`backend/app/services/agent_orchestration_runner.py:683-690`：
  捕获异常 ⇒ 记 FAILED 工具步 ⇒ `return` 回主循环；只有**连续失败数**达到阈值才抛
  `OrchestrationPauseError(TOOL_FAILED)`，默认阈值 **2**（`:901-903`））
  ⇒ LLM 重新规划，**槽位可能丢失** ⇒ 静默的错误结果。
- 工具失败回灌给 LLM 的是**泛化文案**「工具执行失败 / TOOL_EXECUTION_FAILED」
  （`:712-729`），不含具体契约信息 ⇒ LLM 无从判断「正数周期期序非法」。
- 契约层**只覆盖到货跟踪两个槽位**；其它工具的入参约束仍只有配置层（依赖 DB 的 min/max）。
- 成对校验收窄后的**潜伏项**：某场景若只声明 `periodIndex` 不声明 `anchorDay`，成对校验不生效
  ⇒ 仍会走到「工具报错 → runner 不终止 → 槽位丢失」的同类错结果（当前无此形态场景）。

### 5. 周期 / 期间类参数：三套窗口口径，别混

| 口径 | 窗口 | 定义处 |
|---|---|---|
| 显式区间 | `[dateFrom, dateTo)` | `delivery_tracking_query._resolveExplicit`（`:163-168`） |
| **24 日结算周期**（采购方口径） | 本期 = `[上月 24 日, 本月 24 日)`；上期再往前一个月 | `_resolveAnchor`（`:186-193`）+ `_anchorDate`（`:148-154`） |
| 自然月窗口 | `[today - N 月, today)` | `procurement_query_utils.monthsBackWindow`（`:53-55`） |

- **优先级：显式区间 > 24 日锚点 > monthsBack**（`delivery_tracking_query.resolveWindow`，`:212-239`）
  ⇒ 给了 `anchorDay` / `periodIndex` 时 `monthsBack` **被忽略**（seed 注释里写明了这一点）。
- **锚点基准日取「不晚于今天」的最近锚点日**（`:148-154`）⇒ 以它为右端点的周期**一定已经结束**
  —— 这是「未结束的周期不可查询」的业务含义。
- **`anchorDay` 上限 28**（`:119`）：29/30/31 在短月无对应日。
- ⚠️ **时间基准是 `date.today()`**（`delivery_tracking_query.py:373`）＝**服务器本地日期**，
  不是业务时区。若后端容器 TZ 不是采购方所在时区，**跨零点的日期边界会偏一天**。
  ⚠️ 待核：生产 `qa-backend` 容器的 TZ 设置（应查部署 compose / `.env`）。
- ⚠️ **同一份数据两个工具数字可能不同**：`dateWindowPredicate` 是**左闭右开**
  （`procurement_query_utils.py:58-71`，注释明写「待到货曾是闭区间 ⇒ 末日订单在两者间被算进/算不进」）。

### 6. 来源采购方口径：数据源由本体绑定唯一确定

**没有 `datasourceId` 槽位**。这是**硬规则**：数据源由**本体绑定**唯一确定，
不是用户可切的下拉框。落地证据：
- `pending_delivery` 的 `datasourceId` 槽位已**退役**（`seed_copilot_scenarios.py:84`、
  `RETIRED_SLOT_KEYS` `:243-246`）；
- `delivery_tracking` 从声明之初就没有该槽位（`:151-152`）；
- 前端 `buildScenarioSlots()` 只上送当前槽位值，注释即「数据源由后端本体绑定固定」
  （`frontend/src/pages/ProcurementCopilotPage.tsx:470-480`）；
- 工具侧 fail loud：`delivery_tracking_query` 拒绝调用方指定数据源
  （`delivery_tracking_query.py:480`）。

⚠️ **可见性靠前端 + fail-open**：`useFeatureAccess(THBI_DATASOURCE_ID)` 取表级可用性，
**请求失败 / 未知码一律返回 `true`**（`frontend/src/hooks/useFeatureAccess.ts:6-19, 71-73`）——
前端隐藏只是体验优化，**执行层 403 才是安全边界**（SQL Guard 表级守卫）。
服务端 `GET /copilot/scenarios` **只按 `required_role` 过滤，不按数据权限过滤**。

### 7. 同日同问复用 + 数据新鲜度戳

- **复用键 = 渲染后的问题文本 + 数据新鲜度戳 + 同用户 + 同 Agent + 同模型 + 当日**
  （`procurement_copilot._sameDayReusableRunId`，`:190-238`）；状态 ∈ {QUEUED, RUNNING, SUCCEEDED}
  才复用，**FAILED / CANCELLED 不复用**（给用户重试机会）。
- **数据新鲜度戳**（`_scenarioDataStamp`，`:241-277`）：场景分支取槽位里出现的实体键在
  `feature_value` 的最新 `computed_at`；**指标重算 ⇒ 戳变 ⇒ 相同问题文本不再命中旧 run**
  （“数据变了就重算”）。非场景分支 / 无可解析实体 ⇒ `""`，与旧行 `NULL` 同一复用桶。
- 复用命中 ⇒ 本轮 turn **直接指向既有 run**，零 LLM 成本。

### 8. 多轮会话与追问续跑

- 会话壳（`procurement_copilot_conversation`）与轮次映射（`procurement_copilot_turn`）
  是**独立两张表**，**不往 `agent_orchestration_run` 加列**（`procurement_copilot_models.py:1-13` 注释）。
- **会话绑定 Agent + 模型**：中途换场景/模型 ⇒ 前端必须开新会话（否则后端 422）。
- **追问 = 续跑同一 run，不是新开**（`prepareCopilotTurn`，`:348-359`）：上一轮停在
  `PAUSED/NEEDS_INPUT` ⇒ `resumeRun` 续跑；**续跑回复永远走自由文本，不做场景渲染**。
- 轮次表存**用户原文**（resume 会把补充输入以 `[补充]` 追加进 `run.question`，界面要展示原文必须单存）。

### 9. 可见角色（required_role）

`copilot_scenario.required_role`（`copilot_scenario_models.py:58`）：NULL = 全员可见；
非 NULL 时**用户角色不含它 ⇒ 该场景直接被跳过**（`procurement_copilot.py:101-102`）
⇒ **不回 403**——「卡片墙里看不见」比报错更符合场景目录语义。
⚠️ 但这只是**列表过滤**：`GET /copilot/scenarios` 之外，场景 `slot_schema` / 模板在
`POST /copilot/messages` 时按 `scenarioCode` **重新查库**（`getByCode`），
**不重复校验 `required_role`** ⇒ 知道 `scenario_code` 的用户可以直接构造请求调用该场景。

## 架构与数据流

```
前端 ProcurementCopilotPage
  ├─ GET  /procurement/copilot/scenarios ──► copilot_scenario（DB 配置驱动）
  │      └─ 前端再按 useFeatureAccess(THBI) 过滤（fail-open）
  └─ POST /procurement/copilot/messages  {scenarioCode, slots, message, mode}
         │
         ▼
   prepareCopilotTurn (procurement_copilot.py:319-405)
     ① 域前缀守卫（仅自由分支；场景分支由配置钉死 Agent）
     ② loadOrCreateConversation → listTurns → 追问续跑判定
     ③ _renderScenarioQuestion
          ├─ getByCode（场景必须存在且 enabled，否则 404）
          ├─ Agent 钉死校验（请求 agentCode ≠ 场景 agentCode ⇒ 422）
          ├─ validateScenarioSlotValues ⇒ 非法 ⇒ 422（不进 LLM）
          └─ renderScenarioQuestion（冲突让位 + 模板替换 ⇒ 一段自然语言）
     ④ _scenarioDataStamp（feature_value.computed_at）
     ⑤ _sameDayReusableRunId ⇒ 命中则 turn 指向旧 run（零成本）
     ⑥ createRun（AgentOrchestrationRunService：ACTIVE/profile/model_config/工具快照/预算全复用）
     ⑦ appendTurn + commit
         │
         ▼
   streamCopilotRun（polling 转发；ownSession 自开会话）
     copilot_run → copilot_step* → copilot_done / copilot_error(timeout)
         │  （执行由独立 Worker 拥有 lease/续租/恢复）
         ▼
   agent_orchestration_worker → runner → planner LLM → 工具调用（只读 SQL 管线）
```

**为什么 SSE 只做轮询转发**：执行由独立 Worker 拥有（claim/lease/恢复/预算计量都在那边）。
Copilot 若自己执行就等于复制一份 runner，且绕过计量。

## 接口契约

| 端点 | 方法 | 鉴权 | 幂等 / 错误码 |
|---|---|---|---|
| `/api/v1/procurement/copilot/scenarios` | GET | 登录 + `getDataAccessScope` | 无副作用；`required_role` 不匹配 ⇒ **静默跳过**（非 403） |
| `/api/v1/procurement/copilot/messages` | POST | 同上 + 限流（`@limiter.limit(rateLimitValue)`） | `mode=task` ⇒ **202** `{runId,status,stepsUrl,conversationId,resumed}`；`mode=stream` ⇒ **200** SSE。创建期错误以 **HTTP 状态码**返回（404/409/422），**不会**变成 SSE 里的一条 error |
| `/api/v1/procurement/copilot/conversations` | GET | 登录 | **只列自己的**；`limit` 1..50 |
| `/api/v1/procurement/copilot/conversations/{id}` | GET | 登录（创建者） | 别人的会话 ⇒ 404（不泄露是否存在） |
| `/api/v1/procurement/copilot/conversations/{id}/pin` | POST | 创建者 | 204；`pinned_at` 跨设备同步 |
| `/api/v1/procurement/copilot/conversations/{id}` | DELETE | 创建者 | 204；连轮次一起删 |
| `/api/v1/procurement/agents/catalog` | GET | 登录 | 只列 `PROCUREMENT_` 前缀 Agent；**不暴露 handlerRef**；`Cache-Control: no-store` |

**请求体约束**（`procurement_copilot_schemas.py:28-47`，`extra="forbid"`）：
`message` ≤ 2000 字符（场景分支可空）；`agentCode` 1..64；`modelConfigId` **必填**
（后端**不替你选模型**，禁自动改派）；`mode` ∈ {stream, task}，默认 `stream`；
`conversationId` ≤ 36。

**SSE 事件**：`copilot_run`（含 `conversationId` / `resumed`，**只出现一次**）→
`copilot_step`* → `copilot_done`（含 `answer` / `totalTokens` / `cost` / `costComplete` /
`pauseCode` / `stepsUrl`）→ 超时则 `copilot_error`（`errorType=timeout`，**运行本身不受影响**，
调用方可用 `stepsUrl` 继续跟进）。轮询间隔 0.5s、单连接上限 120s、每轮最多 200 步
（`procurement_copilot.py:68-70`）。

## 规则与约束

**硬约束**
1. **只读**：所有采购取数走只读 SQL 管线 + 本体绑定 + SQL Guard 表级守卫；
   Copilot 本身**不提供任何写路径**。
2. **域前缀**：自由分支的 `agentCode` 必须 `PROCUREMENT_` 前缀（`procurement_copilot.py:106-109`）；
   **场景分支绕过该守卫**（`procurement_copilot.py:330-331`）——场景可绑
   `SUPPLIER_RISK_AGENT` 这类非 `PROCUREMENT_` 前缀的采购 Agent，但由「请求值 == 配置值」
   的钉死校验兜住。
3. **不复用执行引擎**：所有门槛（Agent ACTIVE / profile enabled / model_config / 工具快照 /
   预算上限 / 语义钉住）**原样复用** `AgentOrchestrationRunService.createRun`
   ⇒ 失败时返回的是编排服务本来的 404/409/422，而不是 Copilot 自己编的一套。
4. **创建先于流**：`prepareCopilotTurn` 在 SSE 开始吐字节**之前**完成（`procurement_copilot.py:150-152`）。

**可见角色 / 开关 / 阈值**
- 编排总开关：`ENABLE_AGENT_ORCHESTRATION`（默认关）⇒ 关闭时整个面 **404**。
- 场景开关：`copilot_scenario.enabled`（DB，seed 管理）。
- 渲染器白名单 `{pending_delivery, supplier_risk, delivery_tracking, generic_table, none}`、
  槽位 type 白名单 `{number, dateRange, entityMulti, dictMulti, text}`
  （`copilot_scenario_models.py:18-25`）——**未知值不渲染**（fail-closed）。
- 数值范围：配置层读 DB 的 min/max；**契约层写死在代码**（管理员改宽**不会**放宽契约层）。
- 行数上限：`MAX_LIMIT = 50`（`procurement_query_utils.py:19`）；欠交量 ≥ 1e6 判脏行剔除
  （`OPEN_QTY_SANITY_MAX`，`:26-29`，判据是**欠交量**不是订购量）。
- 会话轮数上限 `MAX_TURNS_PER_CONVERSATION = 50`（`procurement_copilot_models.py:27`）。

**已知缺口**
1. **槽位 → 工具参数无强制注入**（§4）——最核心的残余缺口，根治方向二选一：
   (a) 编排层加「槽位 → 工具入参」映射（不经 LLM 自由发挥）；
   (b) 工具步 FAILED 即终止 run 并把错误回灌。
2. **契约层只覆盖到货跟踪两个槽位**；新增工具需在
   `copilot_scenario_slot_validation.py` 同步登记契约层规则。
3. **场景配置无写 API**（§1）⇒ SQL 改配置绕过全部 fail-closed 校验。
4. **`required_role` 只在列表生效**，`POST /messages` 不复校（§9）。
5. **必填槽位在有主句时不校验**（§2）。
6. **冲突让位会丢弃槽位值**（§2）⇒ 与「查了所有供应商」同类风险。
7. ⚠️ **待核**：生产 `qa-backend` 容器的 TZ（影响 `date.today()` 的窗口边界）——
   应查 `/opt/qa-system/docker/` 的 compose / `.env`。
8. ⚠️ **待核**：`DELIVERY_TRACKING_AGENT` / `PROCUREMENT_SOURCING` 的
   `agent_orchestration_profile` 是否在生产库已启用（profile 未启用 ⇒ `createRun` 409）——
   应查生产 `agent_orchestration_profile` 表。

## 相关条目

- [[business-domain]] — 采购域对象目录（QUOT / INV / PAY / ASN）与本体绑定背景；Copilot 的取数全部经它定义的类
- [[supplier-receipt-workflow]] — 供应商收货模式（零库存 / 非零库存）口径，是欠交量与到货率计算的语义前提
- [[nl2sql-engine]] — 只读查询与本体绑定解析的底座（采购取数管线的上游）
- [[data-permission]] — 表级数据权限与 `feature-access`（Copilot 场景卡片的可见性判定）
- [[agent-loop]] — 编排 runner 的工具失败 / 重规划循环（§4 放大器的机制来源）
- [[agent-runtime]] — Worker 侧 claim/lease/恢复：Copilot 只做轮询转发的原因
- [[model-router]] — `modelConfigId` 必填、禁止后端自动改派的模型口径
- [[procurement-chase-delivery]] — 兄弟条目：催货单 + 待交付（Copilot 到货跟踪结果卡的下游闭环）
- [[procurement-bindings]] — 兄弟条目：采购源绑定（本体绑定解析 = 数据源唯一确定的机制）
- [[procurement-rfq]] — 兄弟条目：询价草稿（采购域另一条写路径，边界与本条目相反：只写元数据库）
- [变更 SSOT：场景槽位范围约束（本次修复的权威来源）](../changes/2026-11-28-fix-scenario-slot-range/summary.md)
- [变更 SSOT：I3 采购 Copilot 入口](../changes/2026-11-21-i3-copilot-agent/summary.md)
- [变更 SSOT：Copilot 多轮会话](../changes/2026-11-21-copilot-multiturn/summary.md)
- [变更 SSOT：采购 Copilot 生产三修](../changes/2026-11-23-copilot-prod-fixes/summary.md)
