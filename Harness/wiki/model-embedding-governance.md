---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/model_config.py
  - backend/app/api/v1/embedding_provider.py
  - backend/app/api/v1/session.py
  - backend/app/services/model_config_service.py
  - backend/app/services/model_router_service.py
  - backend/app/services/token_usage_service.py
  - backend/app/services/wiki_token_usage_service.py
  - backend/app/services/usage_reconciliation_service.py
  - backend/app/services/embedding_service.py
  - backend/app/services/embedding_provider_service.py
  - backend/app/services/chat_usage.py
  - backend/app/services/chat_service.py
  - backend/app/services/model_gateway/__init__.py
  - backend/app/services/model_gateway/capability.py
  - backend/app/services/model_gateway/sensitivity.py
  - backend/app/services/model_gateway/authorization.py
  - backend/app/services/model_gateway/embedding_identity.py
  - backend/app/infrastructure/security/crypto.py
  - backend/app/infrastructure/llm/factory.py
  - backend/app/infrastructure/llm/embedding_provider_factory.py
  - backend/app/domain/models.py
  - backend/app/domain/schemas.py
  - backend/app/config.py
  - backend/app/main.py
  - frontend/src/App.tsx
  - frontend/src/pages/ModelConfigPage.tsx
  - frontend/src/pages/EmbeddingProvidersPage.tsx
  - frontend/src/pages/UsagePage.tsx
  - frontend/src/api/modelConfig.ts
  - Harness/changes/2026-12-15-p1-07-batch2/metering-coverage.csv
  - Harness/changes/2026-12-16-v13-d04-p1-07/route-policy.csv
tags: [业务域, 模型与嵌入治理]
---

# 模型与嵌入治理（配置 CRUD / 能力与授权闸 / Token 计量 / 用量看板）

> 模型与嵌入治理域解决的是「**系统用哪个模型跑、单价是多少、这次调用花了多少、哪些调用根本没记账**」：
> 它是模型路由的**治理面**（配置面 + 合规面 + 计量面 + 可观测面），边界止于「模型与向量服务的配置与账本」——
> 路由算法的六步判据（启用过滤 / 预算降级 / 会话亲和 / 成本阈值 / 加权随机 / 全超限降级）见 [[model-router]]，
> 指标与成本的口径分叉见 [[kpi-metric-technical-form]]，Agent 侧的模型选择见 [[agent-platform]]。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/models`（`ModelConfigPage`，菜单 `item.models`，sort 510） | `GET/POST /api/v1/models`、`GET/PUT/DELETE /api/v1/models/{configId}` | `llm_config` | 模型配置 CRUD（写接口需 admin） |
| `/embeddings`（`EmbeddingProvidersPage`，菜单 `item.embeddings`，sort 520） | `GET/POST /api/v1/embedding-providers`、`GET /active`、`GET/PUT/DELETE /{providerId}`、`POST /{providerId}/activate` | `embedding_provider` | 嵌入供应商注册表（单活互斥） |
| `/usage`（`UsagePage`，菜单 `item.usage`，sort 430） | `GET /api/v1/sessions/usage/global`、`/usage/daily`、`/usage/by-model`、`GET /api/v1/sessions/{id}/usage`、`/usage/list` | `session_token_usage` | 用量看板（只读会话账本） |
| 无前端 | `GET /api/v1/sessions` | `session_token_usage` | 会话列表（带用量汇总） |

> ⚠️ **表名纠正**：域模型里**没有** `ModelConfig` 表。ORM 类是 `LlmConfig`，表名 `llm_config`（`backend/app/domain/models.py:102`）。同理嵌入侧是 `EmbeddingProvider`（`models.py:202`），表 `embedding_provider`。

## 业务逻辑

### 1. 模型配置 CRUD 与「双层防御」

| 端点 | 鉴权 | 说明 |
|---|---|---|
| `GET /api/v1/models` | 仅登录 | 支持 `activeOnly`（**camelCase query**，见 `frontend/src/api/modelConfig.ts:8-11`） |
| `POST /api/v1/models` | `requireAdmin` | 校验 endpoint URL、`model_name` 唯一、API Key 加密写入 |
| `GET /api/v1/models/{id}` | 仅登录 | |
| `PUT /api/v1/models/{id}` | `requireAdmin` | 部分更新；**改 endpoint 必须同时给新 apiKey**，否则 422（防旧 key 泄露到新端点） |
| `DELETE /api/v1/models/{id}` | `requireAdmin` | **软删除**（`is_active=False`），并 invalidate 客户端缓存 |

**双层防御**：路由层 `Depends(requireAdmin)` + service 层 `_requireAdminActor(actor)`（`backend/app/services/model_config_service.py:39-48`）。⚠️ service 层 **actor 传 None 时直接跳过**（向后兼容内部调用）⇒ 内部调用方是隐式后门，写调用点时必须显式传 actor。

**写后失效**：`update` 与 `deactivate` 都调 `invalidateClient(configId)`（`model_config_service.py:172`、`:193`）+ `llmFactory.evictClient(configId)`（`:175`）⇒ 配置编辑/停用对运行中进程即时生效。**漏调这两个函数 = 编辑永不生效**（历史上 2026-10-03 MiniMax Connection error 的根因，见 [[model-router]]）。

### 2. API Key 加密：Fernet + SECRET_KEY（**不可轮换**）

`backend/app/infrastructure/security/crypto.py`：Fernet 对称加密，密钥取 `getSettings().secretKey`（即环境变量 `SECRET_KEY`）。

- 写入 `encryptApiKey`，读取 `decryptApiKey`；密文非法 ⇒ `ConfigError`（非静默失败）。
- 明文**永不回显**：`LlmConfigRead` 不含 api_key 字段（`backend/app/domain/schemas.py:434-449`）。
- 运行时解密 + env 回退：`backend/app/infrastructure/llm/factory.py:188-210` —— 优先解密配置密文，否则按 provider 回退 `settings.openaiApiKey` / `azureOpenaiKey` / `moonshotApiKey` / `deepseekApiKey` / `qwenApiKey`。

⚠️ **两条硬约束**：

1. **轮换 `SECRET_KEY` 会让所有已存 API Key 不可解密**（Fernet 密钥即解密密钥）⇒ 轮换必须与 provider 侧旧 key 吊销**同批**执行，否则整条模型链路 500。
2. `_getFernet()` 是**模块级单例**（`crypto.py:19-34`）⇒ 首次使用后密钥被固化，改 env 不即时生效（测试需 `resetFernet()`）。

### 3. 能力契约：跨能力不得降级

数据判据落在 `llm_config.capability_type`（迁移 0214，CHECK `ck_llm_config_capability_type`，取值 `chat`/`embedding`/`rerank`/`vision`，默认 `chat` ⇒ **存量行零行为变化**）。

- Chat 候选池 = `{chat, vision}`（`backend/app/services/model_gateway/capability.py:28-31`）—— vision 说 chat 协议，是 chat 的**超集**，排除它会让多模态退化成「无可用模型」。
- **embedding / rerank 永远不在 chat 池里**（根本不同的 API 形态）。
- 路由层在候选池进入加权/阈值/亲和**之前**先过能力闸，池空 ⇒ `NoModelForCapabilityError`（503，`backend/app/services/model_router_service.py:112-119`）。

⚠️ `capabilityOf` 对无法识别的能力值返回 `VISION`，注释自称「fail-closed：无法识别的能力不得被当成对话模型选中」（`capability.py:80-86`）—— 但 **VISION 恰在 chat 池内** ⇒ 实际效果是 **fail-open**（仍会被选中）。现实中由 DB CHECK 兜底（非法值进不了库），但**内存态构造的配置对象**会踩到。

### 4. 受控数据授权交集（路由层收口）

「受控数据」= 该次请求依赖的数据源**开启了表级数据权限**（`data_source.table_acl_enabled`，迁移 0201，默认 **false** ⇒ 上线零行为变化）。

- 「内部模型」= provider 为 `ollama` 或 endpoint 指向回环/私有网段/内网短名（`backend/app/services/model_gateway/sensitivity.py:60-70`）；其余为「外部模型」。
- 授权名单 = `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（逗号分隔 `model_name`）。**为空 ⇒ 没有任何外部模型被授权 ⇒ 默认拒绝**（符合 C04「敏感 + 仅外部模型可用 ⇒ 拒绝」）。
- 拒绝时抛 `ControlledDataModelDenied`（**403**，文案 passthrough 到用户，**不是 500 空体**）。

**为什么下沉到路由器**：受控数据授权闸此前**只**接在 chat 入口上，路由器本身不做交集 ⇒ L4 / report / doc_qa / wiki_qa / 研究等**不走 chat 入口**的链路都拿不到这道闸（`backend/app/services/model_gateway/authorization.py:3-16`）。下沉后，「选主模型」「沿用旧亲和模型」「降级到备选」三条路径共用同一份合规集合。

**为什么用 ContextVar 而不是加参数**：`ModelRouterService.selectModel(configs, prompt, ctx)` 被仓内**十余处测试替身**实现 ⇒ 加参数会让所有替身立刻 `TypeError`（替身形状 ≠ 生产形状）⇒ 改用 ContextVar 承载，**路由器公开签名零变化**（`authorization.py:85-99`）。⚠️ 代价：**默认 `controlled=False` ⇒ 不登记就不过滤**；调用方漏 `recordAuthorization` 即静默绕过闸门。

⚠️ **「入口级上下文自动覆盖」是错的**：取证发现供应商风险 / Agent 直调 / L4 三条分支在 `_buildPipelineContext` **之前**就解析出 LLM 客户端 ⇒ 交集尚未登记 ⇒ 绕过授权闸。修正是**在解析客户端前显式登记**（提交 `cc51945b`）。⇒ 凡是有「早退分支」的编排，都不能假设入口级上下文自动覆盖。

### 5. 路由治理面（算法细节见 [[model-router]]）

| 判据 | 来源 | 口径陷阱 |
|---|---|---|
| 启用过滤 | `llm_config.is_active` | 无候选 ⇒ `NoAvailableModelError` |
| 会话预算降级 | `settings.sessionBudget`（env `SESSION_BUDGET`，默认 1.0 USD） | 判定**在亲和之前**（顺序：预算 → 亲和 → 阈值） |
| 会话亲和 | `ctx.priorModelId` + `ctx.sessionTurnCount < settings.sessionAffinityTurns`（默认 3） | ⚠️ **轮数按 `session_token_usage` 行数计**，不是对话轮数 ⇒ 一轮 chat 落 4 行 ⇒ **默认窗口 3 一轮即失效** |
| 成本阈值 | **每模型一行**的 `llm_config.cost_threshold`（默认 0.05 USD） | 触发条件是 **`>=`**（**达到即熔断**），不是 `>` |
| 加权随机 | `llm_config.weight`（整数，负数截为 0） | 权重全为 0 ⇒ 退化为**等概率**随机；存在正权重候选时权重 0 的模型永不被选中 |
| 全超限降级 | `_cheapest` = `min(cost_per_1k_input)` | 输入单价最低者，**不是**加权随机 |
| 授权交集 | `AuthorizationContext`（ContextVar） | 受控且交集为空 ⇒ 403 |

**成本估算公式**（仅输入成本）：`estPromptCost = tokenCount(modelName, prompt) × cost_per_1k_input / 1000`（`model_router_service.py:191`）。

### 6. 用户强制指定模型：绕过 router，但不绕过合规闸

`ChatRequest.modelId`（`backend/app/domain/schemas.py:2218`）⇒ `chat_service.py:1215-1238`：

- **完全不走 `selectModel`** ⇒ **绕过**会话预算、会话亲和、成本阈值、加权随机四道判据。
- 但**仍过**能力契约（不匹配 ⇒ 422 `MSG_MODEL_CAPABILITY_MISMATCH`）与受控数据授权闸（不通过 ⇒ 403）。
- 找不到或 `is_active=False` ⇒ 404 `MSG_MODEL_CONFIG_UNAVAILABLE`。
- `forced=True` 传入 `_callWithFallback` ⇒ **失败不降级**，直接抛原始异常（`chat_service.py:2716`）。
- 查找范围是**全量 configs**，不收窄到 `_usableModelConfigs`。
- 多步链路中「维持用户原始选择，不覆盖」（`chat_multistep.py:126`）。

### 7. 失败回退与留痕

`ChatService._callWithFallback`（`backend/app/services/chat_service.py:2690-2766`）：

- **什么算失败**：捕获 `LlmClientError`（调用失败）与 `Nl2SqlError`（NL2SQL 重试耗尽）。
- **可重试判定**：`_isRetryableLlmError`（仅 429/503/timeout 等临时故障）；**非临时 4xx 不降级**，直接留痕后抛。
- **次数**：主模型 1 次；降级模型再走 tenacity 退避重试（最多 2 次尝试，指数退避 1s~4s）。
- **降级留痕**：`purpose = f"fallback_{purpose}"`，`cost_source=estimated`，token 取自**异常携带的已消耗量**。
- **失败留痕**：`purpose = f"failed_{purpose}"`，`cost_source=estimated`（`backend/app/services/chat_usage.py:508-537`）。
- 无备选时抛原始异常（不静默吞错）。

⚠️ **既有条目 [[model-router]] 的两处描述已过时**（本文为准，未修改原条目）：

1. 原写「记录 **zero-token** 审计 usage」⇒ 实际取 `_consumedTokens(exc)`，`Nl2SqlError` 会携带**真实** token，可能非零。
2. 原写「应用范围：NL2SQL 与自然语言回答两个步骤」⇒ 实际调用点远多于此：clarify `chat_domain.py:108`、多步汇总 `chat_multistep.py:770`、流式输出 `chat_stream_output.py:161`、流式查询 `chat_stream_query.py:490`、流式多步 `chat_stream_multistep.py:252`、主回答 `chat_service.py:1570`。

### 8. 嵌入供应商：单活互斥 + 身份绑定

`embedding_provider` 表：name 唯一、`provider_type`、`base_url`、`model_name`、`api_key_encrypted`（同一套 Fernet）、`dimension`（默认 1024）、`is_active`。
**单活互斥**由 partial unique index `uq_embedding_provider_active`（`WHERE is_active`，迁移 0014）兜底，service 层 `_clearOtherActives` 维护（`backend/app/services/embedding_provider_service.py:153`）。`provider_type` 白名单 `("ollama","omlx","openai_compatible")`（`backend/app/infrastructure/llm/embedding_provider_factory.py:48`）。

⚠️ **鉴权不对称**：嵌入供应商的写接口**没有** `requireAdmin`（`backend/app/api/v1/embedding_provider.py:40`），而模型配置写接口有 ⇒ **任意登录用户都能改掉全局向量模型**。这是真实缺口，不是设计。

⚠️ **Embedding 与 `llm_config` 是两套独立体系**：`embedding_provider` 表不走 `llm_config`；`capability_type='embedding'` 的 `llm_config` 行**当前无独立调用入口**（`backend/app/domain/enums.py:31` 同款说明适用于 `rerank`/`vision`）。

**嵌入身份绑定**（`backend/app/services/model_gateway/embedding_identity.py`）：

- 「Embedding 模型身份」= `(provider_type, model_name, dimension)`；当前身份 = `embedding_provider` 表的激活行（无激活行 ⇒ 回退 env 默认，与 `embedding_provider_factory` 的回退链一致）。
- 批次身份 = `document_index_run.embedding_model` / `embedding_dimension`（迁移 0214，写入侧记**实际** provider 的模型名）。
- ⚠️ **历史缺口**：`document_index_run.model_id` 记的是 **env 默认模型名**，不是真正建向量时用的模型 ⇒ 存量索引行**无法判定自己属于哪个模型**。
- 存量 run 身份未知 ⇒ **放行但记账**（UNKNOWN）—— 直接拒绝会让全部存量索引在换版前消失（生产上是检索全灭），比混用更糟；重建债登记在 `Harness/changes/2026-12-15-p1-07-batch2/`。

### 9. Token 计量：记录时机与三本账

**记录时机**（`backend/app/services/token_usage_service.py:60-110`）：`recordUsage` 在**每次 LLM 调用返回后立即调用**，内部 `session.add` + **`await session.commit()`**（自己提交事务，`:99-101`）。

- `cost_source` 必须在 `{measured, estimated, unknown}` 白名单内，写错 ⇒ **写入边界 fail fast**（`ValueError`，`:84-85`）。理由：写错口径是**静默的账单失真**。
- `execution_id`（迁移 0217）：显式传入优先，否则从 `execution_recorder.peekExecution()` 的当前执行上下文取（`:39-54`、`:97`）⇒ 同一轮里的多次调用自动归到同一把号。上下文里也没有 ⇒ 记 NULL（「未归属执行」，例如计划阶段先于执行号建立）⇒ **不编造号**。
- `request_time` 默认 `_utcnow = datetime.now(UTC)` ⇒ **库里存 UTC**（`backend/app/domain/models.py:174-176`）。

**三本账**：

| 账本 | 表 | 覆盖 | 写入方 |
|---|---|---|---|
| 会话账本 | `session_token_usage` | chat / nl2sql / 降级 / 失败留痕 / 报表 / 研究 / doc_qa / 合同 / 假设 | `TokenUsageService` |
| Wiki 账本 | `wiki_token_usage` | wiki_qa / 学习链路 / wiki 向量同步 | `WikiTokenUsageService`（**刻意不复用**会话服务：① sessionId 必填会污染会话维度报表；② `recordUsage` 自己 commit 会破坏导入任务原子边界 ⇒ wiki 侧只 add+flush，提交时机交调用方） |
| 编排账本 | `agent_orchestration_usage` | Agent 编排（run/step 级） | `AgentOrchestrationMetering`（见 [[agent-platform]]） |

**成本计算**（chat 侧 SSOT，`backend/app/services/chat_usage.py:581-618`）：

```
billablePrompt = (promptTokens - cachedTokens) + cachedTokens × cacheHitMultiplier
inputCost  = billablePrompt  × cost_per_1k_input  / 1000
outputCost = completionTokens × cost_per_1k_output / 1000
cost = inputCost + outputCost
```

- 单价单位是**美元 / 每 1k token**；全程 `Decimal`，**不四舍五入**，落库列 `Numeric(10,6)`。
- **cache hit 折扣** `cacheHitMultiplier` 由 `system_config.LLM_CACHE_HIT_MULTIPLIER` **现读**，默认 **0.0**（命中免费，回滚口径），上线后调 0.25 对齐 DeepSeek（`chat_usage.py:484-490`、`:594-601`）。
- 研究链路无 ModelConfig 透传 ⇒ 按 `model_name` 反查 `llm_config` 现算；查不到 ⇒ `modelConfigId=None`、成本 0、`cost_source=UNKNOWN` + warning（`backend/app/services/research_agent_ports.py:345-352`）。
- **Embedding 无单价字段** ⇒ cost 恒为 0（`backend/app/services/wiki_vector_service.py:56-58`）。

### 10. ⚠️ 漏计：哪些调用不走 `TokenUsageService`

按 `Harness/changes/2026-12-15-p1-07-batch2/metering-coverage.csv` 与代码核对：

**A. 完全不写任何账本（真漏计，5 条）**

| # | 链路 | LLM 调用点 |
|---|---|---|
| 1 | 导入增强 LLM（本地导入 Schema 增强） | `backend/app/services/import_llm_enhancer.py:67` |
| 2 | 数据质量规则 LLM 生成 | `backend/app/services/data_quality_rule_llm_service.py:108` |
| 3 | 特征规则 LLM 解析 | `backend/app/services/feature_rule_llm_service.py:71` |
| 4 | 研究链路-步骤 SQL 生成 | `backend/app/services/research_agent_execution.py:403`（只读 `result.sql`，丢弃 token） |
| 5 | 本体发现候选生成 | `backend/app/services/discovery_candidate_service.py:115` |

> `rerank` / `vision` 登记为「**无独立调用入口**」——**不虚报为已接入**（`backend/app/services/model_gateway/capability.py:42`、`:46`）。

**B. 写入别的账本 ⇒ 用量看板看不到**

| # | 链路 | 账本 |
|---|---|---|
| 6 | Wiki Chat / 学习链路 / wiki 向量同步 | `wiki_token_usage`（`wiki_qa_service.py:313`、`learning/llm_invoker.py:185`、`wiki_vector_service.py:68`） |
| 7 | Agent 编排 | `agent_orchestration_usage` |
| 8 | 本体发现候选 | `discovery_run` 表字段累加（`discovery_candidate_service.py:127`、`:277-285`） |

**C. 走会话账本但用合成 sessionId ⇒ 不属于任何聊天会话**

| # | 链路 | 合成 sessionId |
|---|---|---|
| 9 | 合同条款抽取 | `"contract-extract:" + catalogId`（`contract_clause_service.py:110`） |
| 10 | 文档关联抽取 | `"document-relation-extract:" + catalogId`（`document_relation_extraction_service.py:88`） |

**D. REST 直跑路径完全不落会话账本**

`POST /api/v1/agents/{code}/run` 及其 L4 循环**不写** `session_token_usage`（`backend/app/api/v1/agent_runtime.py` 全文无 `TokenUsage`；`agent_runtime_service.py:327` 注释只说「调用方据此落」）。只有 **chat 路径**的 `chat_l4._recordL4Usage` 才落账（`backend/app/services/chat_l4.py:190`、`:206`）⇒ **从 Agent 运行页直跑的 LLM 花费在会话账本里查不到**。

**E. Embedding 调用全部不计量**

`EmbeddingService.generateEmbedding` / `storeQueryEmbedding` / `searchSimilarQueries`（`backend/app/services/embedding_service.py:61`、`:82`、`:108`）以及 `document_index_run_open.py:227-265`、`milvus_client.py:305` 的向量化/查询向量写入 ⇒ **无 token、无成本**。

**F. 已知漏记但有注释承认**：`backend/app/services/knowledge/rag_route.py:29`。

**结论**：**用量看板只读 `session_token_usage`** ⇒ Wiki 账本、编排账本、discovery_run 账本、REST 直跑路径、全部 Embedding 调用、上述 5 条真漏计链路**全部不可见**。看板的总 Token / 总成本是**下界**，不是全站真实消耗。

### 11. 用量看板的口径

| 口径项 | 事实 |
|---|---|
| **分母** | 看板**没有任何比率/百分比分母**，全是绝对量求和：会话数 `COUNT(DISTINCT session_id)`、请求数 `COUNT(*)`、总 Token `SUM(total_tokens)`、总成本 `SUM(cost)` |
| 饼图「占比」 | 百分比由 ECharts 按 tokens 求和自动算，**不是**后端给的比率（`frontend/src/pages/UsagePage.tsx:202-215`） |
| **时间窗口** | ① 全局卡 / 会话列表 / 按模型：**无时间过滤**（全表历史）② 日趋势：**固定近 30 天**（端点不暴露参数，`backend/app/api/v1/session.py:94-100`） |
| **时区** | 存储 UTC；日趋势按 `requestTime.date()` 分桶（**UTC 日期**）；前端 `toLocaleString()` 展示**浏览器本地时区** ⇒ **日趋势桶与列表/明细时间可能差一天** |
| 日趋势分组 | SQL 只做时间窗过滤，**Python 侧按 `.date()` 分组**（跨库兼容妥协，`token_usage_service.py:287-307`） |
| **空数据** | 全局卡显示 0；会话表「暂无数据」；**无会话 ⇒ 明细卡片与明细表整块不渲染**；日趋势/饼图为空图 |
| 成本口径展示 | 白名单 `measured`/`estimated`/`unknown`；**未知值与历史 NULL 一律显示「未知」**，绝不把原始值拼进 i18n key（`UsagePage.tsx:37-53`） |
| ⚠️ 疑似缺陷 | 明细表最后一列标题是 `t("forms.usage.columns.actions")`（zh 值「合计」），但 `dataIndex="totalTokens"` ⇒ **不是成本合计列**，而是重复展示该行 totalTokens（`UsagePage.tsx:257-262`） |
| ⚠️ 权限面 | **全局端点（`/usage/global`、`/usage/daily`、`/usage/by-model`）无归属过滤** ⇒ 任何登录用户都能看全局总量（`backend/app/api/v1/session.py:85-108`）；会话列表/明细则按 `session_message.user_id` 子查询先收敛会话集合（`token_usage_service.py:210-217`） |
| ⚠️ 另一处权限面 | `DELETE /api/v1/sessions/{sessionId}` 会连带删除 `session_token_usage` 三表 ⇒ **拿到 sessionId 就能销毁成本台账**（`backend/app/api/v1/session.py:292-297`） |

### 12. 前后端默认值不一致（新建即生效）

| 字段 | 后端默认 | 前端表单默认 | 影响 |
|---|---|---|---|
| `weight` | **10**（`models.py:127`） | **1**（`frontend/src/pages/ModelConfigPage.tsx:62`） | 前端新建的模型权重远低于后端默认 |
| `cost_threshold` | **0.05 USD**（`models.py:128`） | **1 USD**（`ModelConfigPage.tsx:63`） | ⚠️ 前端新建的模型熔断阈值是后端默认的 **20 倍** ⇒ 前端建的模型几乎不会熔断 |
| `max_input_tokens` | 8000（`models.py:126`） | 4096（`ModelConfigPage.tsx:60`） | |
| `capability_type` | `chat` | `chat` | 一致 |
| `cost_per_1k_*` | `0` | 表单必填 | **默认 0 ⇒ 成本恒为 0**（单价不填就等于免费） |

## 架构与数据流

```
[配置面]
  ModelConfigPage ──► /api/v1/models ──► ModelConfigService
                        ├─ requireAdmin (route) + _requireAdminActor (service)
                        ├─ encryptApiKey (Fernet + SECRET_KEY)
                        ├─ invalidateClient + llmFactory.evictClient   ← 写后失效，必接
                        └─ llm_config 表（capability_type / weight / cost_threshold / cost_*）

  EmbeddingProvidersPage ──► /api/v1/embedding-providers ──► EmbeddingProviderService
                        ├─ ⚠️ 无 admin 限制
                        ├─ _clearOtherActives（单活）+ partial unique index 兜底
                        └─ embedding_provider 表

[路由面]  chat_service._buildRoutingContext → ModelRouterService.selectModel
              ① is_active 过滤
              ② 预算降级 (sessionBudget)          ── 见 [[model-router]]
              ③ 能力闸 filterByCapability(poolFor)   ← 空 ⇒ 503
              ④ 授权交集 authz.intersects            ← 受控且空 ⇒ 403
              ⑤ 会话亲和 (按 usage 行数!)
              ⑥ 成本阈值 (每模型一行, >= 熔断)
              ⑦ 加权随机（全 0 ⇒ 等概率）
              ⑧ 全超限 ⇒ _cheapest

[计量面]
  每次 LLM 调用返回 ──► TokenUsageService.recordUsage（自己 commit）
                          ├─ cost_source 白名单 fail-fast
                          ├─ execution_id ← execution_recorder.peekExecution()
                          └─ session_token_usage 表
  WikiTokenUsageService（只 flush 不 commit） ──► wiki_token_usage 表
  AgentOrchestrationMetering（先锁 run 行）  ──► agent_orchestration_usage 表
  UsageReconciliationService（三账本对账，纯函数只读）
                          └─ token 必须逐个相等；成本容差 1e-6

[可观测面]
  UsagePage ──► /sessions/usage/{global,daily,by-model} + /sessions/{id}/usage[/{list}]
                 只读 session_token_usage ⇒ 其余账本不可见
```

## 接口契约

| 端点 | 方法 | 鉴权 | 幂等 / 错误码 |
|---|---|---|---|
| `/api/v1/models` | GET | 登录 | `activeOnly` 为 camelCase |
| `/api/v1/models` | POST | **admin** | `model_name` 重复 ⇒ 422（service 手工查，非 DB 约束） |
| `/api/v1/models/{id}` | GET | 登录 | 不存在 ⇒ 404 |
| `/api/v1/models/{id}` | PUT | **admin** | 改 endpoint 未给新 key ⇒ 422；部分更新（`exclude_unset` + `exclude_none`） |
| `/api/v1/models/{id}` | DELETE | **admin** | 软删除（`is_active=false`）⇒ 204 |
| `/api/v1/embedding-providers` | GET/POST | 登录（**无 admin**） | name 重复 / 单活冲突 ⇒ 422（`_commitOrConflict` 捕获 IntegrityError，不裸 500） |
| `/api/v1/embedding-providers/active` | GET | 登录 | 无激活 ⇒ 404 |
| `/api/v1/embedding-providers/{id}` | PUT | 登录 | `api_key=null` 显式传才表示「清除 key」（`exclude_none` 会丢，需单独还原） |
| `/api/v1/embedding-providers/{id}/activate` | POST | 登录 | 清其他激活 + 置位 |
| `/api/v1/embedding-providers/{id}` | DELETE | 登录 | 软删除（`is_active=false`）⇒ 204 |
| `/api/v1/sessions/usage/global` | GET | 登录 | ⚠️ **无归属过滤** |
| `/api/v1/sessions/usage/daily` | GET | 登录 | 固定 30 天 |
| `/api/v1/sessions/usage/by-model` | GET | 登录 | ⚠️ **无归属过滤** |
| `/api/v1/sessions/{sessionId}/usage` | GET | 登录 + 归属校验 | 非归属 ⇒ 403 |
| `/api/v1/sessions/{sessionId}/usage/list` | GET | 同上 | 明细行，含 `costSource` |

路由顺序坑：`/embedding-providers/active` 必须声明在 `/{providerId}` **之前**，否则被路径参数吞掉（`backend/app/api/v1/embedding_provider.py:50`）；`/sessions/usage/*` 同理（`session.py:83`）。

## 规则与约束

### 硬约束

1. **API Key 明文永不回显**：`LlmConfigRead` / `EmbeddingProviderRead` 均不含明文 key。
2. **`SECRET_KEY` 不可轮换**（除非与 provider 侧旧 key 吊销同批）。
3. **能力契约**：`chat` 池 = `{chat, vision}`；跨能力**不得降级**。
4. **受控数据默认拒绝**：授权名单为空 ⇒ 无外部模型被授权 ⇒ 403。生产上线前**必须先写** `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`，否则受控数据源的问答会**明确失败**。
5. **成本来源必须显式标注**：`measured`（provider 上报）/ `estimated`（部分用量估算）/ `unknown`（无法定价）——**unknown ≠ 免费**。
6. **`cost_source` 写入边界 fail fast**：不在白名单 ⇒ `ValueError`，不允许静默失真。
7. **执行号不编造**：上下文里没有 ⇒ 记 NULL（「未归属执行」）。
8. **embedding 换版必须重建**：存量 run 身份未知 ⇒ 放行但记账（已知债）。

### 开关与阈值

| 项 | 位置 | 默认 |
|---|---|---|
| `LLM_CONTROLLED_DATA_ALLOWED_MODELS` | `system_config` | 空 ⇒ 默认拒绝外部模型 |
| `LLM_CACHE_HIT_MULTIPLIER` | `system_config`（现读） | **0.0**（命中免费，回滚口径） |
| `Think_Hide` | `system_config`（迁移 0108 补种） | `'0'`（字节级透传） |
| `SESSION_BUDGET` | env | 1.0 USD |
| `SESSION_AFFINITY_TURNS` | env | 3（⚠️ 按 usage **行数**计） |
| `cost_threshold` | `llm_config` 每行 | 0.05 USD（前端默认 1，**不一致**） |
| `LLM_REQUEST_TIMEOUT_SECONDS` | env（迁移 D04） | 120（SDK 默认是 600，收紧了） |
| `LLM_SDK_MAX_RETRIES` | env（D04） | 0（SDK 内部重试关闭，总尝试 6 ⇒ 2） |
| `data_source.table_acl_enabled` | 迁移 0201 | false（⇒ 受控闸默认不生效） |

### 已知缺口

| # | 缺口 | 证据 |
|---|---|---|
| 1 | **5 条 LLM 链路完全不落账**（导入增强 / DQ 规则 / 特征规则 / 研究步骤 SQL / 本体发现） | 见 §10 A 表 |
| 2 | **全部 Embedding 调用无 token 无成本** | `embedding_service.py:61`、`:82`、`:108` |
| 3 | **REST 直跑 Agent 路径不落会话账本** | `agent_runtime.py` / `agent_runtime_service.py` |
| 4 | **看板只读一张账** ⇒ Wiki / 编排 / discovery_run / REST 直跑全部不可见 | `UsagePage` API 集合 |
| 5 | **全局用量端点无归属过滤** | `session.py:85-108` |
| 6 | **删会话连带销毁成本台账** | `session.py:292-297` |
| 7 | **嵌入供应商写接口无 admin 限制** | `embedding_provider.py:40` |
| 8 | **前端默认 weight / costThreshold 与后端不一致** | `ModelConfigPage.tsx:62-63` |
| 9 | **`capabilityOf` 对未知能力 fail-open**（注释自称 fail-closed） | `model_gateway/capability.py:80-86` |
| 10 | **授权交集靠 ContextVar，默认不过滤** ⇒ 漏登记即绕过 | `model_gateway/authorization.py:85-99` |
| 11 | **doc_qa / wiki_qa / 研究 / 报表入口无 `datasourceId`** ⇒ 无法判定受控 ⇒ 授权闸不生效 | `Harness/changes/2026-12-16-v13-d04-p1-07/summary.md` §7 P1 |
| 12 | **会话亲和按 usage 行数计** ⇒ 默认窗口 3 在多行记账下**一轮即失效** | D04 summary §5.3 |
| 13 | **存量索引 embedding 身份未知 ⇒ 换版前放行** | `model_gateway/embedding_identity.py:32-40` |
| 14 | **明细表最后一列 i18n 键与 dataIndex 不符** | `UsagePage.tsx:257-262` |

### 灰度与回滚

- 受控数据授权闸默认**不生效**（`table_acl_enabled=false`）⇒ 灰度期零行为变化；开启前必须先写授权名单。
- `Think_Hide` / `LLM_CACHE_HIT_MULTIPLIER` 走 `system_config`（运行时 KV，不需发版），admin 改值即时对新请求生效。
- 路由许可交集与执行号对账是 D04 包新增（`Harness/changes/2026-12-16-v13-d04-p1-07/`），**未部署生产**前真实 provider 调用计数仍属「外部待验」。

## 相关条目

- [[model-router]] — 路由算法与成本模型的 SSOT（本文讲治理面：配置 / 合规 / 计量 / 看板）
- [[kpi-metric-technical-form]] — 指标技术形态与成本口径分叉（指标侧的口径权威链）
- [[agent-platform]] — 兄弟条目：Agent 管理域（编排的计量与模型选择都落在本文的治理面内）
- [[audit-log-system]] — 审计写入面（模型配置变更的 before/after 留痕）
- [[config-reference]] — 环境变量清单（`SECRET_KEY` / `SESSION_BUDGET` / `SESSION_AFFINITY_TURNS` / `LLM_*`）
- [[data-permission]] — 表级数据权限（`table_acl_enabled` 是受控数据的同源判据）
- [[nl2sql-engine]] — NL2SQL 是最大的 chat 计量消费方
- [[document-pipeline]] — 文档向量化（Embedding 身份绑定的批次侧）
- [变更 SSOT：feat-phase1-model-router](../changes/feat-phase1-model-router/summary.md) — 模型路由 + Token 计量的起点
- [变更 SSOT：feat-model-config-cache-invalidation-think-hide](../changes/feat-model-config-cache-invalidation-think-hide/summary.md) — 缓存失效与 `Think_Hide`
- [变更 SSOT：feat-embedding-provider-registry](../changes/feat-embedding-provider-registry/summary.md) — 嵌入服务注册与切换
- [变更 SSOT：fix-embedding-provider-type-guard](../changes/fix-embedding-provider-type-guard/summary.md) — `provider_type` 取值域守卫
- [变更 SSOT：fix-llm-metering-blindspots](../changes/fix-llm-metering-blindspots/summary.md) — 计量盲区 H1/H2/H8/H9 的根因与「三套成本口径混在一张表」的历史
- [变更 SSOT：2026-12-15-p1-07-batch2](../changes/2026-12-15-p1-07-batch2/summary.md) — 能力契约 / 敏感路由 / 嵌入身份绑定；`metering-coverage.csv` 是计量覆盖的权威清单
- [变更 SSOT：2026-12-16-v13-d04-p1-07](../changes/2026-12-16-v13-d04-p1-07/summary.md) — 许可交集下沉 + 重试总预算 + 执行号用量对账；`route-policy.csv` 是全链路路由策略权威清单
