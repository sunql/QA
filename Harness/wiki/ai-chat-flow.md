---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/chat.py
  - backend/app/api/v1/session.py
  - backend/app/api/v1/session_guard.py
  - backend/app/services/chat_service.py
  - backend/app/services/chat_constants.py
  - backend/app/services/chat_l4.py
  - backend/app/services/chat_multistep.py
  - backend/app/services/chat_recall.py
  - backend/app/services/chat_context.py
  - backend/app/services/chat_usage.py
  - backend/app/services/chat_idempotency.py
  - backend/app/services/chat_document_context.py
  - backend/app/services/chat_stream_entry.py
  - backend/app/services/chat_stream_output.py
  - backend/app/services/chat_stream_query.py
  - backend/app/services/chat_stream_multistep.py
  - backend/app/services/chat_stream_persist.py
  - backend/app/services/intent_service.py
  - backend/app/services/chart_service.py
  - backend/app/services/citation_anchor.py
  - backend/app/services/stream_events.py
  - backend/app/domain/enums.py
  - backend/app/domain/multi_step_models.py
  - backend/app/domain/models.py
  - backend/app/dependencies.py
  - frontend/src/pages/ChatPage.tsx
  - frontend/src/stores/chatStore.ts
  - frontend/src/api/chat.ts
  - frontend/src/utils/sseStream.ts
  - Harness/changes/chore-chat-service-file-split/summary.md
tags: [业务域, 智能问答]
---

# SI智脑端到端问答主流程

> 一句话定位：SI智脑（chat 渠道）的一次问答 = 「归属守卫 → 幂等 → L1/L4 短路 → 规则意图分类 → 本体召回 → NL2SQL → 图表 → 答案 → SSE 流式回传 → 落库与计量」；边界在 **chat 渠道只做 NL2SQL 问答与流式回放，不产引用锚点、不做治理写面**，所有细节能力（意图矩阵、NL2SQL 引擎、图表规则、多步持久化）各有独立 SSOT，本文只做**主流程地图 + 步骤级陷阱**。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `ChatPage.tsx` → `/chat` | `POST /api/v1/chat` | `session_message` / `session_query_state` / `session_token_usage` | 同步问答（一次往返拿完整答案 + SQL + 图表） |
| 同上 | `POST /api/v1/chat/stream` | 同上 | **SSE 流式**（meta → plan → sql → chart → token×N → done / error） |
| 同上（输入联想） | `POST /api/v1/chat/suggest` | 历史查询向量集合 | 相似问法推荐（**按会话归属过滤**） |
| 同上（多步续跑） | `POST /api/v1/chat/multi-step/{runId}/resume` | `multi_step_run` / `multi_step_step` | 从失败步续跑 |
| 同上（历史） | `GET /api/v1/sessions` · `GET /api/v1/sessions/{id}/messages` | `session_message` | 会话列表 / 消息回放（`tail=true` 取最新 N 条） |
| 同上（复制） | `POST /api/v1/sessions/{id}/fork` | `session_ownership` | 复制公共示例为个人副本 |
| 同上（导出） | `POST /api/v1/sessions/{id}/export.pdf` | `session_message`（图表列） | 前端离屏导 PNG 回传，后端排版 |

> ⚠️ `backend/app/api/v1/messages.py` **不是**聊天消息接口 —— 它是**站内通知**
> （铃铛 badge，`GET /messages`、`POST /messages/{id}/read`、`GET /messages/unread-count`）。
> 聊天消息历史在 `backend/app/api/v1/session.py`。

## 业务逻辑

### 一次提问实际经过的步骤（有序）

图例：**【LLM】** = 产生 LLM 消耗；**【计量】** = 写 `session_token_usage`；
**【落库】** = 写 `session_message` / `session_query_state`。

| # | 步骤 | 落点 | 消耗 |
|---|---|---|---|
| 1 | **归属守卫**：`assertSessionOwnership(sessionId, claim=True)`（`chat.py:107` / `:148`） | — | 0 |
| 2 | **数据权限复核**：`revalidateSessionReadAccess`（续问前复核已绑定数据源权限） | — | 0 |
| 3 | **幂等归一**：`normalizeIdempotencyKey(header)` ⇒ 确定性派生执行号 | `session_message` 唯一键 `(session_id, execution_id)` | 0 |
| 4 | **L1 KPI 短路**：`_runL1AndL4Preamble` 的第 1 段（`chat_stream_output.py:652-758`） | 【落库】`routing_layer='L1'`/`'L1C'`，`token_cost_usd=0.0` | **0 LLM** |
| 5 | **L4 Agent Loop 短路**：同上第 2 段（`chat_stream_output.py:760-773`） | 【落库】`routing_layer='L4'` | 【LLM】【计量】`l4_agent_loop` |
| 6 | **意图分类**：`classifyResult`（`intent_service.py:559`）—— **纯关键词规则，零 LLM** | — | 0 |
| 7 | **加载会话查询状态**：有上一轮状态 ⇒ **重分类**（可能升级为 REFINE / FOLLOW_UP） | 【落库】`session_query_state` | 0 |
| 8 | **本体召回**：向量 + 关键词双通道 + 分层加权 + JOIN 扩边（`chat_recall.py:260`） | — | 向量检索（非 chat token 口径） |
| 9 | **意图分流**（13 类早退，见下表） | 视分支 | 视分支 |
| 10 | **NL2SQL 主流水线**：ReAct 计划 → 校验 → SQL 生成 → 只读执行 | 【计量】`nl2sql`；【落库】`evidence`（SQL_QUERY 证据行，带 `session_id` + `execution_id`） | 【LLM】 |
| 11 | **图表**：规则决策 → 标准化 spec → option（歧义时 1 次分类器 LLM） | 【落库】`chart_type`/`chart_option` | 【LLM】`chart`（**仅歧义时**；规则直接命中 ⇒ **不产生 chart 计量行**） |
| 12 | **答案生成**：LLM 写文字回答 | 【落库】`session_message.answer` | 【LLM】`answer` |
| 13 | **流式回传**：SSE 逐帧下发；**正常路径的落库发生在流内**（`_storeSessionMessages` 在 `done` 之前） | 【落库】`interrupted=false` | 见下 |
| 14 | **兜底落库**：断连时由 `background=` 钩子补写，标 `interrupted=true` | 【落库】`interrupted=true` | — |

⚠️ **落库与计量是"最终一致"设计**：Token 计量在**每次 LLM 调用后立即提交**
（`_recordUsage`），消息落库在**独立事务**提交 ⇒ 后续环节失败时，已消耗的 Token
与成本**仍被记录**，不随本轮回滚（`chat_context.py:591-592`）。

### 路由分流的真实触发条件

**第一层（preamble，无状态前置）** —— `_runL1AndL4Preamble`（`chat_stream_output.py:639-775`）：

| 短路 | 触发条件 | 落点 |
|---|---|---|
| **L1**（KPI 直答） | KPI 目录命中（v2 包含式匹配 / v1 关键字）+ Tier A/C/LEGACY 分支成功 | `routing_layer='L1'` |
| **L1C**（KPI 歧义澄清） | 等长跨 KPI 并列 ⇒ 不猜、不执行 SQL | `routing_layer='L1C'` |
| **L1B**（Tier B 哨兵） | 计划为 Tier B ⇒ **不终结**，继续主流水线（`splitTierBPreamble` 拆包后 `preamble=None`） | 只挂 hint，仍按 `L2` 落库 |
| **L4** | `ENABLE_L4_AGENT_LOOP='true'`（读 **`system_config` 表**，非 env）+ 命中探索性关键词 + **非**显式分步问题 | `routing_layer='L4'` |

⚠️ **L4 开关是失败关闭**：查不到 / 值为 `'false'` / 查询抛错 ⇒ 一律返回 False ⇒ **L4 被禁用**
（`chat_l4.py:294-310`）⇒ 问题落到 L2 主流水线（安全默认值，不阻断主链路）。

⚠️ **L4 的关键词触发会让路给显式分步**（`chat_l4.py:69-72`）：问题命中
`StepQueryPlanner.is_explicit_multi_step`（「第X步」/「分步分析」/「先…然后…」）时
**不进 L4** —— 否则朴素子串会把整题截走，直接产出无计划、无 SQL 的大段文本
（2026-10-30 生产日志实锤单次 12~18 万 token）。

⚠️ **L4 失败一律降级到 L2/L3 主链，不阻断**（`chat_l4.py:116-123`）。但**可见性 403
也走这条降级**：L4 在进 agent loop **之前**就被拦下 ⇒ 一次 SQL 都没跑；降级后
`_buildPipelineContext` 会再次抛同一个 403 ⇒ 用户最终仍看到 403，SSE 仍以 error 事件收尾。

⚠️ **L4 与 `AGENT_RUN` 进的是 Agent 运行时的两个不同方法**：
L4 → `run_agent_loop`（`chat_l4.py:158`）；`AGENT_RUN` → `run`
（`chat_domain.py:352`）⇒ **两条独立入口**，不是同一条路径的两种叫法。

**第二层（意图分类后早退）** —— `chat_service.py:685-705`：

| 意图 | 处理器 | 消耗 |
|---|---|---|
| `CHITCHAT` | `_chitchatResponse`（模板） | **0 LLM、0 计量** |
| `DEFINE` / `MAP` / `METRIC` | `_handleDomainCommand`（本体治理指令） | 0 LLM |
| `SUPPLIER_360` | `_handleSupplier360` | 0 |
| `SUPPLIER_RISK` | `_handleSupplierRisk` | 【LLM】`supplier_risk` |
| `GRAPH_REASONING` | `_handleGraphReasoning`（图遍历摘要，**模板合成，不调 LLM**） | 0 |
| `AGENT_RUN` | `_handleAgentRun`（`chat_domain.py:294`） | 【LLM】`agent_run` |
| 其余（QUERY / NEW_QUERY / REFINE / FOLLOW_UP / CLARIFY） | `_handleGenericQuery` | 【LLM】`nl2sql` + `answer` |

⚠️ **`IntentType.AGENT_RUN` 与 L4 是两个独立触发器，不是「L2 失败升级」**：
- L4 = 探索性关键词（为什么 / 怎么算 / 拆解 / 解释 / 如何…）⇒ 走
  `_handleNl2SqlAgent`（`chat_l4.py:42`），`routing_layer='L4'`；
- `AGENT_RUN` = 用户**显式指名** Agent（如「用 supplier_risk_agent 评估供应商 100001」）
  ⇒ 由 `extractAgentCode` 命中（`intent_service.py`，优先级高于 supplier_360 / risk /
  graph）⇒ 走 `_handleAgentRun`，`routing_layer` 仍按 **L2** 落库。

⚠️ **L3 从未接线**：`ROUTING_LAYER_L3 = "L3"` 常量**仍然存在**
（`chat_constants.py:24`，注释写「多步持久化执行」），但全仓**零导入、零赋值点** ——
所有多步路径（`chat_multistep.py:637/803/1055`、`chat_stream_multistep.py:286`）落的都是
`ROUTING_LAYER_L2`。⇒ 按 `routing_layer='L3'` 过滤统计会**恒为空集**；
「L3 是多步路径」是**过时注释**。（`IntentType` 枚举里也**没有** L3 —— L1/L2/L4 是
**路由层**，不是意图；意图枚举 13 类见 `backend/app/domain/enums.py:186-224`，
`IntentType.L3` 全仓零命中。）

⚠️ **前后端路由层词表已不一致**：`backend/app/services/routing_metrics_service.py:15`
的 `_ROUTING_LAYERS = ("L1","L1C","L2","L3","L4")` **仍含 "L3"** ⇒ 后端指标接口
**恒返回一个空的 L3 桶**；而前端已在 `ac94416e`（2026-09-27「路由监控页 L3 真话化」）
把 L3 整块删除 ⇒ **后端多报一个永远为 0 的维度，前端不认**。

📌 **历史取证**（git 可查）：`72d34a1d`（2026-09-26）删掉 L3 CTE 串联引擎死代码
（`_executeChainedSteps` / `_executeSingleChainedStep`）；`ac94416e`（2026-09-27）的 SSOT
`Harness/changes/fix-routing-metrics-l3-truth/summary.md` 明写「L3 CTE 引擎已于 2026-09-27
删除 ⇒ 生产数据 `session_message.routing_layer` 只可能是 L1 / L2 / L4」。

⚠️ **同仓两处 SSOT 对同一段代码说法冲突**：`[[chat-service-assessment]]` 称
「L4 Agent Loop（5 工具迭代）由 `IntentType.AGENT_RUN` 单独触发」——**与代码不符**：
L4 由关键词触发（见上），且迭代上限早已从 5 改为 10（`agent_runtime_service.py:865`）。
以本文为准。

⚠️ **两处 `meta` 帧的 intent 来源不同**：
- **preamble 帧**（`chat_stream_entry.py:252`）用 `metaIntentOf(routing_layer)`
  （`chat_constants.py:46-57`）—— 只登记了 L1→`"KPI"`、L1C→`"clarify"`，**其余一律回落
  `META_INTENT_L4 = "AGENT_RUN"`**。当前只有 L1 / L1C / L4 会走到 preamble
  ⇒ 实际落到的都是已登记值，但这是**刻意的 fail-safe 兜底**：新增路由层若不在
  `metaIntentOf` 登记 ⇒ 前端会把它当 Agent 运行渲染（空图表卡 / 空轨迹位）。
- **主流水线帧**（`:304` 首帧、`:331` 重分类后第二帧）用 `result.intent.value`
  ⇒ 真实意图字面量（`"query"` / `"follow_up"` / `"agent_run"` …）。

⚠️ **流式会发两帧 `meta`**（首帧无状态分类 + 重分类后第二帧），前端**逐帧合并** ⇒
第二帧必须显式带全部字段（含把首帧旧值清成 `None` 的键），省略键清不掉
（`chat_stream_entry.py:292-333`）。非流式入口只有一次分类 —— **两个入口在
「同一问句给出相反的 Tier 观测」上曾不一致**，流式已对齐。

### 会话归属与隔离

- **归属事实源** = `session_ownership` 登记表 ∪ `session_message.user_id`
  （`backend/app/api/v1/session_guard.py:1-23`）。登记表行有 `source ∈
  ('claim','backfill','public','fork')`、`is_public`、`change_version`
  （`backend/app/domain/models.py:1629-1674`）。
- **写入口原子认领**：`claim=True` 时 `INSERT .. ON CONFLICT DO NOTHING` ⇒ 并发访问
  同一 `sessionId` 只产生一个归属；认领到的归属者不是自己 ⇒ 403。
- **历史无主 ⇒ 拒绝**（不再自动认领）；**多归属者（冲突）⇒ 拒绝**。
- **公共示例副本按操作区分**：读 / 导出 / 复制放行；写 / 删 / 续问**一律拒绝**
  ⇒ 想接着问必须先 `fork`。
- ⚠️ **复制口径比读更严**：`copy=True` 时仅公共副本或**唯一拥有者是本人**的会话可复制；
  **管理员非拥有者一律 403**（`session_guard.py:113-116`、`:149-150`）—— 管理员能读他人
  会话用于排障，但复制会生成一份自己名下的会话（看起来像本人原生内容，丢失来源可信度）。
- ⚠️ **fork 不改源会话**（源会话只做 SELECT）；复制前逐条按**当前**可见性过滤
  （与 `/messages`、PDF 同一集合）。
- ⚠️ **副本刻意不复制三类数据**（`session_fork_service.py:11-18`）：
  `session_token_usage`（费用台账不是用户数据 —— 复制会让同一份回答的成本在两个会话里
  各算一遍）、`session_query_state`（追问锚点绑定源会话当时的权限上下文 ⇒ 复制等于把旧
  授权结论带进一个新会话）、以及执行遥测（`routing_layer` / `latency_ms` /
  `token_cost_usd` 置 `None` —— 副本没真的调过模型，照抄会把「0 次调用」标成有调用）。
- ⚠️ **被隔离的行保留 `sql_generated`、清空其余负载**（`session_fork_service.py:107-130`）：
  引用 / 图表 / 表格 / 依据 / 计划卡 / 步骤快照 / 轨迹**全部置 NULL**，内容换成占位文案，
  但**保留 SQL 与权限指纹** ⇒ 隔离可被复核；全清会让副本里没有 assistant 行。
- ⚠️ **fork 是单事务**（`session_fork_service.py:145-150`：写消息行 + 登记归属
  `source='fork'` 同一事务提交）—— 此前是「先 commit 消息、再用独立短会话登记归属」
  ⇒ 登记失败时**消息已落库**（孤立副本残留）。
- ⚠️ **仅有 usage / query_state 而无消息行的会话算「历史无主」** ⇒ 隔离，不是 fail-open
  （`session_ownership_service.py:77-79`）。
- ⚠️ **`visible_roles` 不属于会话隔离**：它是 `data_source.visible_roles`（数据源 L0 可见性，
  `assertDatasourceVisible`），与会话归属无关。
- ⚠️ **管理员判定口径在 chat 侧只看角色**：`session_guard._isAdmin` = `"admin" in
  user.roles`（`:51-52`），**没有 `isRealIdentity` 校验**；而 stub 默认角色就是
  `("user","admin")`（`backend/app/dependencies.py:68`）⇒ **stub 身份默认就是 admin**。
  同款判定也出现在 `_filterSuggestionsByOwnership`（`chat.py:238`）。
  （对比：工作流域用 `isRealIdentity and ADMIN_ROLE_CODE in roles` ⇒ **stub admin 不算 admin**。
  两个域口径**不一致**，见 [[workflow-engine]]。）
- ⚠️ **读路径还有一层隔离**：`GET /sessions/{id}/messages` 之后会跑
  `isolateUnverifiableHistory`（`session.py:231`）—— 历史 SQL 无法归因 / 引用的文档失权
  ⇒ 隔离相关回答（无法确定影响范围 ⇒ 不交付）。

### 引用锚点的版本 + 位置契约

⚠️ **chat 渠道恒不产引用**：`session_message.citations` 列在 `models.py:1374` 的注释写明
「citations（0047）：仅 doc_qa 的 assistant 行填引用 chunks JSON；**chat 恒 NULL**」。
更硬的证据：`_storeSessionMessages` 的签名里**根本没有 `citations` 参数**
（`chat_context.py:543-563`）⇒ chat 行**不可能**带引用。

引用锚点契约 lives 在 **RAG 问答**（doc_qa / wiki_qa）路径
（`backend/app/services/citation_anchor.py:80-95` `buildCitationAnchor`）：

| 字段 | 归一规则 | v1 集合的实际值 |
|---|---|---|
| `versionId` | 正整数保留；`0`/负/非整数 ⇒ `None` | **恒 `None`**（v1 集合无版本维度） |
| `parseRunId` | 同上（`0` = 内联路径哨兵） | **恒 `None`** |
| `pageNumber` | 1-based；`-1` 哨兵 ⇒ `None` | 有值（v1 chunk 已带定位符） |
| `sectionName` | 去空白；空 ⇒ `None` | 有值 |
| `paragraphNo` | ≥0 保留（段号 0 起编）；`-1` ⇒ `None` | 有值 |
| `blockIds` | 逗号串/列表 → 列表；空片段剔除 | **恒 `[]`** |

⚠️ **哨兵口径**：Milvus 标量不支持 NULL ⇒ 缺失值在**写入侧**落哨兵（页/段 `-1`、
章节/块链 `""`、版本/批次 `0`）。归一只发生在**引用契约层**；检索层
`searchDocuments` 仍返回哨兵原值（A5 评测按 `-1` 解释自身口径）。

⚠️ **chat 里的「文档依据」不是引用**：`chat_document_context.py` 在**答案阶段**把
制度文本注入提示词（`CHAT_DOC_CONTEXT` **默认 0 = 关**），但**不产生前端引用卡片**，
也不写 `citations` 列。文档还得先过运营开关 `ai_context_enabled=false` 才会被排除。

⚠️ **两个 RAG 渠道的引用形状不同**：`doc_qa` 走 `buildCitationAnchor`（带完整版本+位置
锚点，`rag_qa_service.py:227-230`）；`wiki_qa` **不套锚点层**（`wiki_qa_service.py:220`
只有 `{"id", **hit}`）—— wiki 命中没有版本/位置维度 ⇒ **不能把 doc_qa 的锚点契约套到
wiki_qa 上**。

⚠️ **「位置」不是单一字段**：契约里**没有 `position` 字段**，位置被拆成
`pageNumber` / `sectionName` / `paragraphNo` / `blockIds` 四个维度。

📌 **锚点背后的表**：`document_version`（版本）· `document_parse_run`（解析批次）·
`document_block`（`block_id` + `locator` JSONB + `section_path`）· `document_index_run`
（`version_id` FK）· `evidence`（SQL_QUERY 证据行，带 `session_id` + `execution_id`
作为与回答的连接键）· `claim_evidence`（结论↔证据多对多）。

### 流式失败与重试语义

- **SSE 帧格式**：`event: <name>\ndata: <json>\n\n`（`StreamEvent.toSse`），
  事件目录见 `backend/app/services/stream_events.py:53-69`：
  `meta` / `plan` / `sql` / `chart` / `token` / `done` / `error` /
  `multi_step_plan` / `step_plan` / `step_result` / `step_compressed` /
  `data_quality` / `class_recall` / `agent_trace`。
- ⚠️ **流必须以 `done` 或 `error` 收尾**：前端 `sendMessageStream` 在 EOF 时若没见到
  终帧就抛 `stream interrupted: no done/error before EOF`（`frontend/src/api/chat.ts:335`）。
  后端所有异常都转成结构化 `error` 事件（携带 `errorType`），不裸断连接。
- ⚠️ **前端自己解析 SSE，不用 `EventSource`**：`EventSource` **不支持 POST**、也不能带
  `Authorization` 头（`frontend/src/utils/sseStream.ts:4-6`）⇒ 原生 `fetch` +
  `ReadableStream`；跨 chunk 拼帧（只解析完整 `\n\n` 块），坏帧跳过不炸整条流。
- ⚠️ **断连兜底靠 `background=` 钩子，不是 `finally`**：断连时生成器停在 `yield` 上
  ⇒ `except CancelledError` / `finally` **都不触发**；只有 Starlette 收敛任务组之外的
  `BackgroundTask` 确定会跑到（`chat.py:141-144`、`chat_stream_persist.py:32-44`）。
  兜底写入走**独立会话**（请求会话在取消后不是可靠写入通道 —— 实测 asyncpg 连接已关
  而 SQLAlchemy 未察觉）。
- ⚠️ **断连那一轮的答复 token 根本不存在**（答复 token 只随终块到达）⇒ 不回填、不写假账；
  `token_cost_usd` 只是**真实成本的下界**（`chat_stream_persist.py:53-56`）。
- ⚠️ **`interrupted=true` 的 assistant 行不可当完整回答消费**：内容可能是半截答案，
  甚至一个 token 都没产出（`MSG_STREAM_INTERRUPTED_EMPTY`）。
- **幂等回放**：带 `Idempotency-Key` 的请求按 `sessionId + key` 派生**确定性执行号**
  （UUIDv5，`execution_context.py:92-99` `uuid.uuid5(IDEMPOTENCY_NAMESPACE, f"{sessionId}:{key}")`）；
  已有 assistant 行 ⇒ 直接回放（同步返完整 `ChatResponse`，流式返 `meta`+`token`+`done`），
  **不重复调模型、不重复写消息/查询状态/证据**（`chat_idempotency.py:9-13`）。
  查重键 = `(session_id, role='assistant', channel='chat', execution_id)`（`:49-63`）；
  落库前还有第二道查重（`chat_context.py:620-641`）。
  ⚠️ **不带该头 ⇒ 完全走旧语义**（重试 = 新一轮、新执行号）。
  ⚠️ **回放出来的 `intent` 是合成值，不是原意图**：`IntentType.QUERY.value if
  row.sql_generated else IntentType.CHITCHAT.value`（`chat_idempotency.py:71`、`:85`）
  ⇒ 有损重建，回放的意图可能与首次不同。
- ⚠️ **chat 流没有断点续传（research 才有）**：chat 的 SSE 帧**不带 `id:` 行**
  （`stream_events.py:114` 只有 `event:` + `data:`），后端**从不读** `Last-Event-ID`。
  ⚠️ 但前端 `sendMessageStream` **仍然会发这个头**（`frontend/src/api/chat.ts:292-295`）
  —— 且**无任何调用方传 `lastEventId`** ⇒ 这是一处「看起来有、其实没有」的 API 表面。
  对比：research 渠道**真实现了**（`research.py:710` 收 `lastEventId`、`:734-768`
  订阅+回放、帧带 `id:` 行）。
- ⚠️ **多步续跑另带幂等键**：前端 `resumeMultiStepRun` 用 `Idempotency-Key:
  resume-{runId}-{Date.now()}` ⇒ **每次点续跑都是新逻辑请求**（`frontend/src/api/chat.ts:498`）。
- ⚠️ **续跑兜底封口**：流跑完 run 仍 `running` ⇒ 显式标失败
  （`_sealAbandonedResume`，`chat.py:286-291`）—— 重新路由的结果不一定还是多步
  （首步这次成功了 ⇒ 单步优先策略不拆步）⇒ 多步链路根本没进，run 会永远停在 `running`。
- **重试预算**：`llm_retry_policy` + `allowRetry=attempt==0` ⇒ 只在第一次尝试允许重试；
  重试复用**同一个执行号**；失败路径也计量（`failed_<purpose>` 前缀，token 取不到就 0/0
  ⇒ **不伪造消耗**）。

## 架构与数据流

```
[前端] ChatPage.tsx → components/chat/* → stores/chatStore.ts
   │  api/chat.ts: sendMessage / sendMessageStream / resumeMultiStepRun
   ▼
[API] app/api/v1/chat.py（router 级 Depends(getCurrentUser)）
   │  ① assertSessionOwnership(claim=True)  ② revalidateSessionReadAccess
   │  ③ normalizeIdempotencyKey → 执行号
   ├─ POST /chat        → ChatService.processMessage（同步）
   └─ POST /chat/stream → StreamingResponse(text/event-stream)
        ├─ eventSource(): ChatService.processMessageStream
        │     ├─ L1/L4 preamble → meta / agent_trace / sql / chart / token / done
        │     └─ 主流水线 → meta(×1~2) → plan → sql → chart → token×N → done
        ├─ watcher: watchDisconnectForCancellation（客户端断流 ⇒ 取消信号）
        └─ background: persistIfInterrupted → 独立会话写 session_message(interrupted)
   ▼
[Service] ChatService（mixin 组合，见 Harness/changes/chore-chat-service-file-split/summary.md）
   RecallMixin · MultiStepMixin · StreamMixin · ContextMixin · UsageMixin ·
   DomainCommandMixin · L4Mixin · ChatStreamOutputMixin
   │  每一处 LLM 调用后立即 _recordUsage ⇒ session_token_usage
   ▼
[存储] session_message / session_query_state / session_ownership /
       session_token_usage / multi_step_run / multi_step_step
```

**落点与计量一览**

| 落点 | 何时写 | 内容 |
|---|---|---|
| `session_message`（user + assistant 双写） | `_storeSessionMessages`（`chat_context.py:543`） | `question` / `content` / `sql_generated` / `routing_layer` / `latency_ms` / `token_cost_usd` / `interrupted` / `chart_type` / `chart_option` / `table_option` / `visual_rationale` / `query_plan` / `steps_snapshot` / `agent_trace` / `execution_id` / `semantic_release_id` / `policy_fingerprint` |
| `session_query_state` | 每轮查询后 | `last_sql` / `last_plan` / `last_result_columns` / `turn_count` / `recent_rounds` / `last_execution_id` / `semantic_release_id`（下一轮钉住的发布） |
| `session_token_usage` | **每次 LLM 调用后立即** | `purpose`（`nl2sql`/`answer`/`chart`/`step_plan`/`follow_up_rewrite`/`multistep_global_filter`/`supplier_risk`/`agent_run`/`l4_agent_loop`/`clarify` + `fallback_`/`failed_` 前缀）· `cost_source`（`measured`/`estimated`） |
| `multi_step_run` / `multi_step_step` | 多步路径 | run 状态 / 步序 / 子问题 / SQL / 数据 / 图表 / token / 成本 / 尝试次数 |
| `evidence` | SQL 执行后（`evidence_record_service.py:125`） | SQL_QUERY 证据行；`session_id` + `execution_id` 是与回答的**连接键**（证据行在**执行时**落库，那时还没有 message_id） |
| `session_ownership` | 首次写入口原子认领 | `session_id` / `user_id` / `source` / `is_public` / `change_version` |

⚠️ **`session_message` 的 `routing_layer` 列长 10 字符**，值域 L1 / L1C / L2 / L4
（`ROUTING_LAYER_KPI_TIER_B='L1B'` 只在进程内用，不落库）。

⚠️ **落库点唯一 ⇒ 断连兜底的「解除点」也唯一**：`_storeSessionMessages` 是**一轮对话的
唯一落库点**，提交成功即解除该轮的断连兜底（`pending = False`）
（`chat_context.py:594-597`）—— 「唯一写入点即唯一解除点」，于是「哪条路径先落库后 yield」
不必逐个记住、也不会重复写。⚠️ 但**取消与该解除之间存在竞态**：取消只在 await 点投递，
提交返回到解除之间没有挂起点 ⇒ 相对取消是原子的（**提交过程本身被取消是明确不保证的**
）。

## 接口契约

| 端点 | 鉴权 | 幂等 / 错误 |
|---|---|---|
| `POST /api/v1/chat` | `getCurrentUser` + 归属守卫 + 数据权限复核 | `Idempotency-Key`（≤128 字符）⇒ 确定性执行号；命中已有 assistant 行 ⇒ 回放；归属不符 ⇒ 403；失权 ⇒ 403 / 503 |
| `POST /api/v1/chat/stream` | 同上（**首个数据帧之前**完成，否则只能发 error 帧） | 同上；断连 ⇒ `background` 兜底落库 `interrupted=true` |
| `POST /api/v1/chat/suggest` | `getCurrentUser` | 检索失败 ⇒ 返回空建议（不报错）；命中按会话归属过滤（admin 除外） |
| `POST /api/v1/chat/multi-step/{runId}/resume` | `getCurrentUser` + 归属守卫 + 权限复核 | `Idempotency-Key`；`fromStepIndex` / `modelOverride`（⚠️ `modelOverride` 会**跳过 router** 直选模型，但**仍**要过能力契约与受控数据授权闸，见下） |
| `GET /api/v1/sessions/{id}/messages` | `getCurrentUser` + 归属守卫 | `tail=true` 先倒序取最新 N 再翻正序；`before_id` 与 `tail` 同给时 **`before_id` 优先** |
| `POST /api/v1/sessions/{id}/fork` | `getCurrentUser` + **复制口径**守卫 | 源会话无消息 ⇒ 404；源会话失权 ⇒ 403 / 503 |
| `DELETE /api/v1/sessions/{id}` | `getCurrentUser` + 写口径守卫 | 硬删 message + token_usage + query_state 三表，单事务 |
| `POST /api/v1/sessions/{id}/export.pdf` | `getCurrentUser` + 归属守卫 | **POST 不是 GET**（图要随请求回传 PNG）；请求体 ≤ 限额（`export_limits`），违规 ⇒ 422 |

## 规则与约束

- **意图分类零 LLM**：`intent_service.py:1` 文件头明确「关键词匹配，不调用 LLM 以节省
  Token」⇒ 步骤 6/7 不产生任何 chat token 计量。
- **CHITCHAT 零 LLM、零计量**（模板回复）—— 读 `session_token_usage` 时不要期待它有行。
- **只读 SQL**：业务查询仅允许只读 SELECT，经 SQL Guard 校验（见 [[nl2sql-engine]]）。
- **权限判定有两层**：执行层守卫（唯一边界）+ 召回层 ACL 收敛（纵深第二层，**不是**安全边界）。
  权限指纹落 `session_message.policy_fingerprint` / `policy_version`（NULL = 未知，
  消费侧按「无法判定」处理）。
- **受控数据模型名单**：外部模型须在 `system_config` 名单内（见 [[model-router]]）。
  ⚠️ **显式指定 `modelId` 不受限可用池**：`dto.modelId is not None` 时从**全量**配置
  查找并**跳过 router**（`chat_service.py:1215-1219`）⇒ 「显式选择」不享受
  `authorizedPool` 收窄；但**仍**要过两道闸 —— 能力契约
  `isCapabilityCompatible(selected, CAPABILITY_CHAT_POOL)`（否则 422
  `MSG_MODEL_CAPABILITY_MISMATCH`）与受控数据授权
  `assertAuthorizedForControlledData`（`chat_service.py:1224-1236`）。
  ⇒ **绕过 router ≠ 绕过契约**。
- **知识增强 / 文档上下文两个开关默认关**：`CHAT_DOC_CONTEXT`（默认 0）、
  `CHAT_DOC_CONTEXT_UNIFIED`（默认关）⇒ 默认行为与「没装这些功能」逐字相同。
- **图表服务端只发结构、不发颜色**；颜色由前端主题层补；任一环节失败**降级为表格**
  （绝不产空图）（见 [[chart-rendering]]）。
- **落库截行要双向披露**：表格 `rows` 全量，落库截到 200 行并打 `truncated: true`
  —— PDF 与前端回放**都必须**如实标注（只标一侧 ⇒ 另一侧读者以为那是完整结果）。
- **导出取图窗口必须对齐**：导出只覆盖最近 500 轮，`/messages` 默认按 `id.asc()` 返回
  **最早**那批 ⇒ 长会话下两个窗口不相交 ⇒ 导出的 PDF **全是占位框且不报任何错**
  ⇒ 必须用 `tail=true`。
- **导出请求必须自带 Bearer**：该调用刻意绕开 `httpClient`（二进制响应）⇒ 也绕开了拦截器
  的 Bearer 注入 ⇒ 少了它一律 403；头走 SSOT `api/authHeaders.ts`，nginx 会剥掉 `X-User-*`。
- **答案流式有 45 秒分块超时**：`_STREAM_CHUNK_TIMEOUT_SECONDS = 45.0`
  （`chat_stream_output.py:87`），超时抛 `LlmClientError` ⇒ 走结构化 `error` 事件。
- **ErrorType 十值枚举**（`backend/app/services/stream_events.py:72-96`）：
  `domain` / `llm` / `internal` / `provider_transient` / `provider_protocol` /
  `schema_reference` / `sql_syntax` / `db_connectivity` / `permission` / `query_timeout`。
- ⚠️ **L4 的计量有重复块（潜在双计费）**：`chat_l4.py:181-214` `_recordL4Usage` 里
  同一段记账出现两次（`:190-197` 与 `:206-213`，参数与 `purpose` 完全相同）。
  第一个 `if` 在 `:198` 就 `return` ⇒ 第二段当前是**死代码**；但一旦有人删掉那个提前
  return，L4 就会被**双计费**。
- ⚠️ **已知缺口**：
  - ⚠️ **embedding 的 token 不进 chat 台账**：`session_token_usage` 没有 embedding 的
    `purpose` 常量也没有写入点（`chat_constants.py:64-81` 的用途词表里没有）⇒
    向量召回/文档入库的 embedding 消耗**在 chat 账单里查不到**。
  - ⚠️ 待核：chat 渠道是否**应当**产引用锚点（当前 `citations` 恒 NULL 是设计还是遗留）
    —— 应查 `Harness/changes/` 里 doc_qa / 制度解释相关的变更记录。
  - ⚠️ 待核：`semantic_release_id`（本体发布号）在 chat 答案上的写入覆盖率
    —— 注释写「NULL = 未知（没走快照 / 降级直读 / 存量行），不回填」。

## 相关条目

- [[chat-service-capabilities]] — chat 能力侧的既有 SSOT（13 类意图、NL2SQL 引擎、图表契约）
- [[chat-service-assessment]] — chat 的缺陷侧评估；本篇只写主流程与陷阱，不重复评估结论
- [[chat_multi_step_persistence]] — 多步 run/step 表与续跑机制的 SSOT
- [[nl2sql-engine]] — 两阶段 NL2SQL、SQL Guard、召回与 schema 构造
- [[chart-rendering]] — 图表决策规则表、标准化 spec、渲染降级契约
- [[model-router]] — 模型选择、降级重试、成本估算与受控模型名单
- [[data-permission]] — 执行层守卫、权限指纹与失权复核
- [[home-dashboard]] — 近期提问块的 chat 数据源与归属口径
- [[agent-loop]] — L4 Agent Loop 本体（循环、工具、终止条件）
- [[agent-runtime]] — Agent 运行时与工具注册
- [[document-pipeline]] — 文档版本 / 块证据链（引用锚点的数据来源）
- [[research_evidence_contract]] — 研究线的证据契约（chat 之外的引用体系）
- [[workflow-engine]] — 审批面的 `isRealIdentity` 口径（与 chat 侧管理员判定**不一致**）
- [变更 SSOT：chat_service.py 拆分为 8 文件](../changes/chore-chat-service-file-split/summary.md)
