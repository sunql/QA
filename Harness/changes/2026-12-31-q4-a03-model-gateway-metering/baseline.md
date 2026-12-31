# Q4-A03 · baseline · 模型编排、工具网关与计量回归

日期：2026-12-31 ｜ 候选 SHA：`7d521874`（= main，第四批 W0 全部已合入）｜
分支：`feat/q4-a03-model-gateway-metering` ｜ 工作区：`.worktrees/q4-a03`
方法：读代码（只读）+ 共享库 `qa_metadata` **真实只读 SELECT**（5433）+ 本包专用测试库 `qa_metadata_test_q4a03`（5434，alembic 0235）

> **本包定位**：W1「准备与核对」。除非复现出明确代码缺陷，否则**只出证据**。
> 本包复现出 **1 个明确代码缺陷**（L4 失败轮 Token 漏记），已按 TDD 修复；其余全部是
> **配置 / 授权缺失**——**只出证据，不改配置**（改配置等于代授权）。

---

## 0　任务书与实际入口的对照（口径修正）

任务书 §2 写的是「从 `/models`、`/admin/tools`、`/agent-orchestrations` 和 `/agent-tasks` 追踪服务调用」。
仓库真实路由如下（`backend/app/main.py:730-937`）：

| 任务书写的 | 仓库真实 | 备注 |
|---|---|---|
| `/models` | `/api/v1/models` | ✅ 存在（`api/v1/model_config.py:35-91`） |
| `/admin/tools` | `/api/v1/agent-tools` | **无 `/admin/tools`**；后端 docstring（`agent_tool_config_service.py:3`）宣称的 `/admin/tools` UI **在前端不存在**（见 §2.6） |
| `/agent-orchestrations` | `/api/v1/agent-orchestrations` | ✅ 存在，**但仅在 `ENABLE_AGENT_ORCHESTRATION=true` 时注册**（`main.py:940-949`） |
| `/agent-tasks` | `/api/v1/agent-runs`、`/api/v1/agents/{code}/run` | **无 `/agent-tasks`**；对应物是 run 生命周期（`api/v1/agent_runs.py`）与 Agent 直调（`api/v1/agent_runtime.py:58`） |

⇒ 后续 B04 / B06 / D08 的接口清单应按上表右列写，不要沿用任务书左列。

---

## 1　模型编排：现有哪些编排器 / 路由 / 能力→模型映射

### 1.1 入口与鉴权

| 面 | 路由 | 鉴权 | 依据 |
|---|---|---|---|
| 模型配置 CRUD | `GET/POST/PUT/DELETE /api/v1/models` | 读：任意登录用户；写：`requireAdmin` | `api/v1/model_config.py:32,45-91` |
| 编排 profile 配置 | `/api/v1/agent-orchestrations` | `getCurrentUser`（任意登录用户可建） | `api/v1/agent_orchestrations.py:44-56` |
| 编排 run 创建 | `POST /api/v1/agent-runs` | `getCurrentUser`（任意登录用户可建） | `api/v1/agent_runs.py:50-68` |
| Agent 直跑 | `POST /api/v1/agents/{code}/run` | `getCurrentUser` | `api/v1/agent_runtime.py:58` |

### 1.2 路由器（chat / 研究链路）

`ModelRouterService.selectModel`（`services/model_router_service.py:80-159`）判定顺序：

1. 无候选 → `NoAvailableModelError`（:105-106）
2. 无 active → `NoAvailableModelError`（:107-109）
3. **能力过滤**（`filterByCapability`，:112-119）⇒ 跨能力不降级，无该能力 ⇒ `NoModelForCapabilityError`（503）
4. **授权交集**（`authz.intersects`，:121-137）⇒ 受控数据下交集为空 ⇒ `ControlledDataModelDenied`（403）
5. 会话累计成本超预算 ⇒ 取**合规集合内**最便宜（:139-143）
6. 会话亲和（前 N 轮沿用上一轮模型，:145-150）
7. 成本阈值过滤 ⇒ 空则降级最便宜（:152-156）
8. 加权随机（`_weightedChoice`，:215-228）

降级链 `selectFallbackModel`（:161-186）**共用同一份能力池与同一份授权交集**。

授权交集的实现：`services/model_gateway/authorization.py` + `sensitivity.py`。
- 「受控数据」判据 = `data_source.table_acl_enabled`（`sensitivity.py:64-72`）。
- 授权名单 = `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（`sensitivity.py:55`），逗号分隔 `model_name`。
- 「内部模型」= provider 为 `ollama` 或 endpoint 指向内网（`sensitivity.py:75-102`）；其余为外部模型。

### 1.3 编排链路**不走路由器**（关键差异）

`AgentRunCreate.model_config_id: int = Field(ge=1)`（`domain/agent_orchestration_schemas.py:141`）
→ `AgentOrchestrationRunService._loadActiveModel`（`services/agent_orchestration_run_service.py:454-466`）
**只校验「存在」与 `is_active`**，**不做能力过滤、不做授权交集**。

⇒ **编排链路缺受控数据模型授权闸门**（见 §1.5 的登记点盘点）。

### 1.4 `llm_config` 真实登记（共享库，只读 SELECT）

`evidence/04-metering-ledger-probe.log` §1：

| id | model_name | provider | active | capability | 单价 in/out | 有密文 key | endpoint |
|---|---|---|---|---|---|---|---|
| 1 | deepseek-chat | openai_compatible_proxy | ✔ | chat | 0.0014 / 0.0028 | ✔ | api.deepseek.com |
| 3 | Qwen3.8-27B-4bit | openai_compatible_proxy | ✔ | chat | **0 / 0** | ✔ | host.docker.internal:8888 |
| 8 | kimi-k3 | moonshot | ✘ | chat | 0 / 0 | ✔ | api.minimax.cn |
| 9 | MiniMax-M3 | openai_compatible_proxy | ✔ | chat | **0 / 0** | ✔ | **api.minimax.cn** |
| 10 | gemma-4-31b-it-8bit | openai_compatible_proxy | ✘ | chat | 0 / 0 | ✔ | host.docker.internal:8888 |
| 11 | DeepSeek-V4-Pro-Qwen3.5-9B-bf16 | openai_compatible_proxy | ✘ | chat | 0 / 0 | ✔ | host.docker.internal:8888 |
| 12 | Qwen4-35B-A3B-4bit | openai_compatible_proxy | ✔ | chat | **0 / 0** | ✔ | host.docker.internal:8888 |

⇒ **7 行 / 4 active**（与 Q4-D01 的读数一致，已独立复核）。

**「获准」登记位：不存在。** `llm_config` 列 = `id, model_name, provider, api_endpoint,
api_key_encrypted, cost_per_1k_input, cost_per_1k_output, max_input_tokens, weight,
cost_threshold, is_active, created_time, updated_time, temperature, disable_thinking,
capability_type` ⇒ **无 approver / approval / granted_by / valid_from 类字段**；仓库也无
`model_approval` / `llm_config_approval` 类表（`information_schema` 全表枚举确认）。
⇒ **「存在」≠「已获准」**：模型端点的**业务获准登记仍然缺位**，责任方 = 环境方 + A 线（沿用 Q4-D01 `D03-MODEL`）。

### 1.5 受控数据模型授权闸门的登记点（实测 grep 全量）

`recordAuthorization`（`model_gateway/authorization.py:93`）全仓只有 **2 处**调用：

| # | 位置 | 覆盖链路 |
|---|---|---|
| 1 | `services/chat_service.py:1209`、`:1327` | Chat 主管线 |
| 2 | `services/research_agent_model_resolution.py:182` | 研究链路 |

另有 **1 处**显式断言（不依赖 ContextVar）：

| # | 位置 | 覆盖链路 |
|---|---|---|
| 3 | `services/agent_runtime_service.py:178-186`（`_assertModelAuthorizedForDatasource`） | Agent 直跑 |

**编排子系统（`agent_orchestration_*.py` / `agent_runs.py` / `agent_orchestrations.py`）零处**——
在 `services/agent_orchestration_*.py` 与两个路由文件里 grep `Controlled|allowlist|AUTHORIZED_MODELS`
**无命中**。

⇒ 编排 run 的 `model_config_id` 可以指向**未列入授权名单的 active 外部模型**：
当前库中 `MiniMax-M3`（id=9，endpoint `https://api.minimax.cn/v1`，公网）active 且
**不在** `LLM_CONTROLLED_DATA_ALLOWED_MODELS`（= `Qwen3.8-27B-4bit, Qwen4-35B-A3B-4bit, deepseek-chat`）
⇒ 编排链路的 Planner LLM 可被指派到该公网端点，而编排工具默认读的正是受控源（见 §2.4）。

### 1.6 能力→模型映射

`llm_config.capability_type` 取值受 CHECK 约束（`ck_llm_config_capability_type`，
写入边界 fail-fast：`services/model_config_service.py:55,112,162-164`），当前 7 行全为 `chat`。
`ai_application_designer_catalog.py:78` 按 `capability_type in ('chat','vision')` 过滤。
⇒ **当前无 vision 能力模型登记**；`vision` 能力在候选池里恒空 ⇒ 走 `NoModelForCapabilityError`（503）。

---

## 2　工具网关：注册 → 鉴权 → 调用 → 结果回传

### 2.1 注册表真实枚举（共享库 `agent_tool_config`，17 行）

| id | name | data_object | data_layers | enabled | 说明 |
|---|---|---|---|---|---|
| 1 | supplier_360 | SUPPLIER | DIM, FEATURE | ✔ | |
| 2 | supplier_risk | SUPPLIER | DIM, FEATURE | ✔ | 含 LLM 风险点 |
| 3 | graph_traverse | SUPPLIER | DIM, DWD | ✔ | Neo4j |
| 4 | wiki_search | WIKI_PAGE | [] | **✘** | 对应 Agent 仍 active |
| 5 | wiki_read | WIKI_PAGE | [] | **✘** | 同上 |
| 6 | rule_evaluate | WIKI_RULE | [] | **✘** | 同上 |
| 7 | coverage_status | WIKI_COVERAGE | [] | **✘** | 同上 |
| 8 | material_search | MATERIAL | DIM | ✔ | 只读无 LLM |
| 9 | supplier_search | SUPPLIER | DIM | ✔ | 只读无 LLM |
| 10 | purchase_history_query | PURCHASE_ORDER | DWD | ✔ | 业务库只读 |
| 11 | quotation_query | SUPPLIER | DWD | ✔ | 业务库只读 |
| 12 | procurement_policy_search | DOCUMENT | FEATURE | ✔ | RAG |
| 13 | contract_document_search | DOCUMENT | FEATURE | ✔ | RAG |
| 14 | quotation_compare | PURCHASE_ORDER | DWD | ✔ | 业务库只读 |
| 15 | policy_compliance_check | DOCUMENT | FEATURE | ✔ | RAG |
| 20 | pending_delivery_query | PURCHASE_ORDER | DWD | ✔ | 业务库只读 |
| 21 | delivery_tracking_query | PURCHASE_ORDER | DWD | ✔ | 业务库只读 |

装配：`AgentToolAssembly.assemble`（`services/agent_tools.py:322-361`）
- `handler_ref` 必须在 `BUILTIN_HANDLERS` 白名单内（`agent_tools.py:249-271, 310-313`）；
- `read_only` **仅**由 `READ_ONLY_HANDLER_REFS` 白名单派生（`agent_orchestration_validation.py:36-64`，
  `agent_tools.py:360`）⇒ **不在白名单 ⇒ 直跑 409、编排 `AGENT_UNAVAILABLE`**。
- `nl2sql_default`（`agent_tools.py:269-271`）**不在只读白名单** ⇒ 注册表里没有任何 NL2SQL 工具能被调用；
  NL2SQL 工具（`list_tables` / `describe_table` / `sample_rows` / `execute_sql` / `list_joins`，
  `agent_tools_nl2sql.py:245-474`）**只在 L4 loop 内**由 LLM 调用，不经注册表。

### 2.2 三段执行链（各自独立的鉴权 / 参数 / 身份口径）

| 链 | 入口 | 鉴权闸 | 参数白名单 | 身份 | 计量落库 |
|---|---|---|---|---|---|
| A. Agent 直跑 | `POST /api/v1/agents/{code}/run`、Chat 拦截 | ①AgentAccessPolicy ②表级 ACL ③文档密级 | **无 schema 校验**（只 `arg_extractor`） | REST 直跑**不传 user/datasource**；Chat 两者都传 | `session_token_usage`（purpose=`agent_runtime_direct`） |
| B. Agent 编排 | `POST /api/v1/agent-runs` | `prepare()` 六闸 + 同一套 AgentAccessPolicy + 表级 ACL | `input_schema` 严格 JSON Schema | `ctx.actor=run.created_by`；**无 user、无 datasource** | `agent_orchestration_usage` + run/step 计数 |
| C. L4 NL2SQL | Chat L4 agent loop | 表级 `data_permission_grant` + 元数据库边界 | 工具自带 limit 归一 | `userId(dbUserId)` / `datasourceId` | `session_token_usage`（purpose=`l4_agent_loop`） |

### 2.3 鉴权三闸（fail-closed 点）

| 闸 | 判据 | 位置 | 失败形态 |
|---|---|---|---|
| ① AgentAccessPolicy（对象 × 层） | `data_object` 相等 + `data_layer` 归一化匹配或 `None` 通配；`FORBIDDEN` 优先否决 | `services/agent_runtime_service.py:402-449` | 403 `PermissionDeniedError`（编排转 `PERMISSION_DENIED` 暂停） |
| ② 表级 ACL（执行层唯一安全边界） | `user ∪ role ∪ org` 并集；admin 通配；**每次执行 `authoritative=True` 直读权威行** | `infrastructure/business_db_pool.py:582-590`（SQLAlchemy）/ `:669-690`（Oracle）→ `services/data_access_guard.py:132-190, 264-300` | 403 `TableAccessDenied` / 503 `TableAclUnavailable` |
| ③ 文档密级闸（仅 DOCUMENT 类工具） | `document_catalog.security_level ∈ clearance_levels` | `services/agent_tools_procurement.py:562-577`；`services/rag_service.py:499-503` | **半 fail-closed**：显式拒绝但以**空 evidence 形态**返回 |

### 2.4 因授权缺失而走不通的工具（**真实库实测**，非推导）

`evidence/01-tool-gateway-acl-probe.log`（工具：`tools/probe_tool_gateway_acl.py`，逐字复刻
`_enforcePolicies` 的判定）。**21 条编排绑定中 6 条走不通**：

| # | Agent | 绑定工具 | 工具 data_object / layers | 该 Agent 的策略 | 缺什么 | 结果 |
|---|---|---|---|---|---|---|
| 1 | PROCUREMENT_MATERIAL_SEARCH_AGENT | policy_compliance_check | DOCUMENT / FEATURE | 无 DOCUMENT 策略 | `DOCUMENT×FEATURE` | 403 PERMISSION_DENIED |
| 2 | PROCUREMENT_SOURCING | policy_compliance_check | DOCUMENT / FEATURE | 无 DOCUMENT 策略 | `DOCUMENT×FEATURE` | 403 PERMISSION_DENIED |
| 3 | PROCUREMENT_PURCHASE_HISTORY_AGENT | quotation_query | SUPPLIER / DWD | 只有 `PURCHASE_ORDER×DWD` | `SUPPLIER×DWD` | 403 PERMISSION_DENIED |
| 4 | PROCUREMENT_SUPPLIER_SEARCH_AGENT | material_search | MATERIAL / DIM | 只有 `SUPPLIER×DIM` | `MATERIAL×DIM` | 403 PERMISSION_DENIED |
| 5 | PROCUREMENT_SUPPLIER_SEARCH_AGENT | supplier_360 | SUPPLIER / DIM+FEATURE | 只有 `SUPPLIER×DIM` | `SUPPLIER×FEATURE` | 403 PERMISSION_DENIED |
| 6 | SUPPLIER_RISK_AGENT | graph_traverse | SUPPLIER / DIM+DWD | 只有 `SUPPLIER×DIM,FEATURE` | `SUPPLIER×DWD` | 403 PERMISSION_DENIED |

L1 表级授权（`data_permission_grant`，legacy 口径；默认活跃源 id=1 THBI Oracle，
`table_acl_enabled=true`）：

| 工具 | 目标物理表 | 放行主体 | 403 主体 |
|---|---|---|---|
| purchase_history_query | `DWD_PURCHASE_ORDER_LINE`（`agent_tools_procurement.py:263`） | admin 通配 **6 人**（1/435/907/910/929/942） | **10 人** |
| quotation_query | `DWD_PURCHASE_QUOTATION_YEARLY_DTL`（`:359,433`） | admin 6 人 + **user 923**（个人授权，17 表） | **9 人** |
| quotation_compare | `DWD_PURCHASE_QUOTATION_YEARLY_DTL`（`:583,591`） | 同上 | **9 人** |

- `ROLE 36 (user)` 授 36 表，**不含** `DWD_PURCHASE_ORDER_LINE`、**不含** `DWD_PURCHASE_QUOTATION_YEARLY_DTL`。
- `DWD_PURCHASE_ORDER_LINE` 在**任何**授权行里都不存在（连 USER 923 的 17 表也没有）⇒
  `purchase_history_query` 对**所有非 admin** 恒 403。
- 附带发现：`ontology_class` id=20 `DWD_PURCHASE_ORDER_LINE` 的 `source_table` **为 NULL**
  ⇒ 与 B03「20 格缺 source_table 绑定」同类（本体侧未绑定物理表，工具侧却硬编码了该表名）。

### 2.5 与 B03「185 格无法判定」的对应

| B03 分类 | 格数 | 在工具网关上的落点 |
|---|---|---|
| 缺角色码 | 165（L0 40 + L1 50 + L2 75） | `roles` 只有 `admin`(1) / `user`(36) ⇒ 五类业务签核角色**在平台上无可登录身份** ⇒ L3 密级白名单 `l3_acl` **0 行**，任何用户都无法被授予更高密级；工具侧表现为 ③ 文档密级闸只能按默认 `["L0","L1"]` 判 |
| 缺 `source_table` 绑定 | 20（2 个业务对象 × 10 个非 admin 主体） | `business_object` 中 `PR`（采购需求）与 `ZZ_DEMO_OBJ` 的 `header_class_id` 为 NULL ⇒ 无 `source_table`；工具侧另有 `ontology_class` id=20 `DWD_PURCHASE_ORDER_LINE` 的 `source_table` 为 NULL |
| **新增（本包实测）** | **6 条编排绑定 + 19 个工具×主体组合** | §2.4 两张表 |

⇒ **B03 的 185 格是「授权数据本身缺」**；本包新发现的是**「配置与授权数据对不上」**
（编排绑定与 Agent ACL 两份清单互不知情）——两者是不同的缺口，**都需要登记方补齐**，
但**都不得由本包代签**。

### 2.6 工具配置写面

- `POST/PUT/DELETE /api/v1/agent-tools*` 一律 `getAdminOnlyActor`（`api/v1/agent_tools.py:70,84,97,110`）。
- `AgentToolConfigService.__init__` 里 `self._acl = acl`（`agent_tool_config_service.py:64`）
  **此后从未被使用** ⇒ owner-based ACL 在这条链路上是死代码。
- 前端**没有** `/admin/tools` 页面：`frontend/src/api/agentTools.ts` 只有 API client，
  `toggleAgentTool` / `updateAgentTool` 仅出现在 `frontend/src/tests/agentTools*.test.ts`
  ⇒ 后端 docstring 宣称的「业务人员通过 /admin/tools UI CRUD」**不成立**。
- 启动 seed 覆盖：`main.py:407` 每次 lifespan 调 `seedAgentToolConfigs`，
  `_needsUpdate`（`scripts/seed_agent_tool_configs.py:360-372`）+ `upsertSeed`
  （`services/agent_tool_config_service.py:317-357`）会**全量覆写**
  `data_object / data_layers / input_schema / handler_kind / handler_ref / arg_extractor_kind`
  ⇒ admin 为修 403 而改的授权主体/参数白名单**重启即丢**（`enabled` 不受影响 ⇒ 停用是持久的）。

### 2.7 编排工具上下文丢身份与数据源

`AgentToolContext` 在编排 runner 里构造（`services/agent_orchestration_runner.py:701-716`）时
**不传 `datasource`、不传 `user`**：
- `ctx.datasource is None` ⇒ `_resolveBusinessDatasource`（`services/agent_tools_procurement.py:297-317`）
  回退 `is_default=True` 的活跃源 = **ds=1 THBI Oracle（唯一 `table_acl_enabled=true` 的源）**；
- 文档类工具靠 `ctx.actor` 反查身份（`:562-577`），反查失败 ⇒ ③ 闸以**空 evidence** 返回。
- 对照：Chat 路径两者都给（`services/chat_domain.py:352-364`）⇒ **同一工具在 Chat 可用、在编排静默空**。

编排 runner **有** RequestScope（`services/agent_orchestration_runner.py:259-284`，
按 `run.created_by` 还原身份；还原失败 ⇒ `IDENTITY_UNRESTORABLE` 暂停，**不回落 system 作用域**）
⇒ L1 表级闸在编排链路**是生效的**，主体是 run 发起人。

---

## 3　计量回归：逐条核对记录点 / 缺失点 / 口径不可比

### 3.1 落库载体（真实台账，共享库只读）

| 表 | 行数 | 写入方 | 口径列 |
|---|---|---|---|
| `session_token_usage` | **36 269** | Chat 主管线、研究链路、工具型 LLM（`utility_usage.recordUtilityUsage`） | `cost_source` ∈ {`measured`, `estimated`, `unknown`, **NULL**} |
| `agent_orchestration_usage` | **319** | 编排 Planner / TOOL（`agent_orchestration_metering.py`） | `cost_source` ∈ {`ESTIMATED`, `UNKNOWN`}（**大写**） |
| `wiki_token_usage` | **154** | Wiki 导入 / 学习 / 问答 | **无 `cost_source` 列** |
| `modeling_run` / `discovery_run` | — | 本体建模候选 / 发现候选 | 各自表内字段，**不进前两张表** |

⇒ **四套口径**：小写词表、大写词表、无标签列、表外。跨表求和时**标签不可对齐**。

### 3.2 词表分裂（逐字对照）

| 语义 | chat 侧 SSOT（`services/token_usage_service.py:31-33`） | 编排侧（`services/agent_orchestration_metering.py:14-16`） |
|---|---|---|
| provider 上报 token + `llm_config` 单价 | `measured` | **MEASURED =「provider 上报的成本」**（本地单价算出的一律 ESTIMATED） |
| 本地单价算出的成本 | `measured`（同一口径下也叫 measured） | `ESTIMATED` |
| 无法定价 | `unknown` | `UNKNOWN` |
| provider 未报 usage | `unknown` | `UNKNOWN`（记 **UNKNOWN 行**） |

⇒ **同一个词（measured）在两套 SSOT 里指不同东西**；且编排侧规定
「本地单价算出的成本**永远**只是 ESTIMATED」，chat 侧却把它叫 `measured`。
⇒ G3「模型计量」若跨表汇总，**口径不可比**。

### 3.3 「记录了但口径不可比」的具体形态（真实数据）

| # | 形态 | 实测读数 | 依据 |
|---|---|---|---|
| M-1 | **零单价模型产生「看起来完整的 0 元账单」** | active 且 `cost_per_1k_input=0 and cost_per_1k_output=0` 的模型：`MiniMax-M3`、`Qwen3.8-27B-4bit`、`Qwen4-35B-A3B-4bit` ⇒ session 侧 **309 行**（含 175 行 Qwen3.8 `cost_source=NULL`）与编排侧 **32 行**（Qwen3.8，`cost=0E-8`）的 cost 恒 0，但标签是 `measured`/`estimated`/`ESTIMATED` ⇒ **读者无法区分「真免费」与「没配单价」** | `evidence/04-...log` §3 |
| M-2 | **受控数据授权模型恰好是零单价模型** | `LLM_CONTROLLED_DATA_ALLOWED_MODELS` 的 3 个模型中，**2 个单价为 0**（Qwen3.8-27B-4bit、Qwen4-35B-A3B-4bit）⇒ **受控数据流量的成本完全不可见** | 同上 §1 |
| M-3 | **台账名与配置行不一致 ⇒ 成本挂到了别的模型** | `model_config_id=1`（配置名 `deepseek-chat`）但台账 `model_name='deepseek-flash'` **11 行**，cost **0.064890**，用途 `contract_clause_extract` / `document_relation_extract` ⇒ 成本按 deepseek-chat 的单价算、却挂在 deepseek-flash 名下；`deepseek-flash` **不在 `llm_config`**（未登记） | 同上 §4b |
| M-4 | **未登记模型 ⇒ 查不到单价** | `deepseek-flash`（115 行，`model_config_id=NULL`，`cost_source=NULL`，`cost=0`，用途 research_hypothesis/research_report）；`bge-m3-mlx-8bit`（33 493 行 embedding，`cost_source=unknown`） | 同上 §4a |
| M-5 | **历史行无口径标签** | `cost_source IS NULL` **2 361 行**、cost **38.530804**（占 session 侧总金额的 81%），时间跨度 2026-09-10 ~ 2026-10-14（P1-2 标注口径之前） | 同上 §2 |
| M-6 | **按执行号归并对账不可行** | `execution_id IS NULL` **36 180 / 36 269**（99.75%） | 同上 §4c |
| M-7 | **`session_id` 语义混杂** | 真实 chat 会话 UUID ↔ 合成键（`feature-rule-parse:{obj}:{layer}`、`dq-rule-parse:{classId}`、`agent-run:{code}` 等）⇒ 非会话行**无法按会话聚合** | `services/utility_usage.py:88-161`、`services/chat_usage.py:539-579` |
| M-8 | **`cost_source=NULL` 的写入路径仍在** | `TokenUsageService.recordUsage` 的 `cost_source` 默认值是 `COST_SOURCE_UNKNOWN`（`services/token_usage_service.py:71`），但 `recordUtilityUsage` 在「查不到 `llm_config`」时写 `unknown`、在「查到」时写 `measured`（`services/utility_usage.py:140-143`）；**`wiki_token_usage` 根本没有该列** | 同上 |

### 3.4 漏记（缺失点）：逐条核对结果

**A. 已复现并修复的明确代码缺陷（本包唯一改代码项）**

> **L4 Agent Loop：失败的那一轮自己已消耗的 Token 完全不进台账。**

- 缺陷：`services/agent_runtime_service.py:1070` 的 `except Exception:` 把异常**整个吞掉**，
  既不读 `LlmClientError.tokens`，也不走 `services/llm_retry_policy.py:99` 的 `consumedTokens`。
- 触发形态：`infrastructure/llm/openai_client.py:392-406` —— provider 已返回响应（含 usage）、
  但 `tool_calls` 后处理解析失败时，**已读取**的 usage 被挂到 `LlmClientError.tokens` 上抛
  （这正是 §15 末尾第 3 项「失败路径也是计量路径」的约定）。
- 后果：该轮**真实计费**的钱在 `session_token_usage`、监控埋点 `session_message.token_cost_usd`、
  会话成本报表里**全部消失**。
- 规模参照：真实台账 `purpose='l4_agent_loop'` **37 行**、`prompt_tokens` 合计 **3 153 102**、
  cost **4.163486** ⇒ L4 是真实花钱的大户；`chat_l4.py:60` 的注释也记着「单次 12~18 万 token」。
- 修复：见 `tasks.md` §T3、证据 `evidence/02-red-*.log` 与 `evidence/03-green-*.log`。

**B. 只出证据、不改代码的缺口（配置 / 授权 / 口径类）**

| # | 缺口 | 性质 | 位置 |
|---|---|---|---|
| L-1 | **零 token 不落行**（provider 未上报 usage ⇒ **完全没有台账行**） | 口径分歧：编排侧记 `UNKNOWN/FAILED` 行，chat 侧不落行 ⇒ 「台账有行」在两套口径下不等价于「真的调过 LLM」 | `services/utility_usage.py:115-123`、`services/chat_usage.py:445`、`services/rag_qa_service.py:383` |
| L-2 | **流式中断 / 消费者提前放弃 ⇒ 已花 token 无台账** | chat 流式、rag_qa、wiki_qa **三处均无**编排侧那套「放弃流补记 + `flushPendingRecords`」 | 对照 `services/agent_orchestration_metering.py:518-535` |
| L-3 | **知识学习链路的 primary→fallback 降级失败路径 token 丢失** | 8 个 learning 服务共用 `services/learning/llm_invoker.py:158-183`，落库只在成功路径 | `services/learning/llm_invoker.py` |
| L-4 | **研究链路 `MeteredClient` 不记录失败路径 token** | 只包装 `complete`，不包装 `completeStream` / `complete_with_tools` | `services/research_agent_ports.py:469` |
| L-5 | **各工具型 service 的「LLM 抛异常」分支一律写 0/0** | feature_rule / data_quality / contract_clause / document_relation / modeling / discovery / step_query_planner / chart_label / import_llm_enhancer | 见 `tasks.md` §T2 附表 |
| L-6 | **`feature_rules` 用 `createClient(None)` ⇒ 模型名恒为 `gpt-4o-mini`（配置里无此字段）** | 反查 `llm_config` 必落空 ⇒ 成本恒 0 + `cost_source=unknown`；且 `settings.openaiApiKey` 在 `docker/.env` **未配置** ⇒ 该端点在生产实际恒 503 | `api/v1/feature_rules.py:141`、`infrastructure/llm/factory.py:141` |
| L-7 | **`/agents/{code}/run` 不注入 `llm_factory`** | 该路径的 LLM 用量恒 0（不是漏记，是**根本没跑**） | `api/v1/agent_runtime.py:88-94` |

### 3.5 已落库但**没有**对应登记的调用路径（不是漏记，是「从未被走到」）

`session_token_usage.purpose` 真实分布（36 269 行）里**不存在**：
`supplier_risk`、`agent_run`、`agent_runtime_direct`、`ai_application_query`、`hypothesis`、
`feature_rule_parse`、`dq_rule_parse`、`import_schema_enhance`、`knowledge_compile`、
`kpi_semantic_match`、`report_summary`（只有 1 行）、`document_rag_index` 等
⇒ 这些路径在生产库**从未产生过调用**（或从未成功执行）。
⚠️ 这**不能**读成「这些路径的计量是完备的」——只是**没有样本**。

---

## 4　退役 / 降级路径（端点不可用时的行为）

| 场景 | 行为 | 位置 | 判读 |
|---|---|---|---|
| 编排子系统的「停用」 | `ENABLE_AGENT_ORCHESTRATION=false` ⇒ **整组路由不注册**（404），worker 不轮询 | `main.py:940`、`workers/agent_orchestration_worker.py:133-134` | **不是 fail-closed 的 403，是「面不存在」的 404** |
| 工具停用 | 写时 `invalidate(name)`（本进程）+ 每次执行前 `reload_one` 重读 DB（`populate_existing=True`）⇒ **跨进程立即生效，旧会话/缓存无法绕过停用** | `services/agent_tool_config_registry.py:29-89`、`services/agent_tool_config_service.py:290-313` | fail-closed：直跑 409 `tool_unbound_or_disabled`；编排 `AGENT_UNAVAILABLE` 暂停 |
| 工具版本切换 / 回滚 | `version` 只是**并发计数**（`agent_tool_config_service.py:188`），**无内置回滚**；只能靠 `audit_outbox` 的 `before/after` 载荷手工再 PUT 一次 | `services/agent_tool_config_service.py:152-155,188-200` | 回滚后 version 继续递增；若回滚的是 `data_object`，**下次启动被 seed 覆盖**（§2.6） |
| 模型端点不可用 | `createClient` 无 key ⇒ 返回 `None` ⇒ 503 `LLMUnavailableError`；编排侧 `_UnavailableLlmClient` 抛 `LLMUnavailableError` 且**记一条 `UNKNOWN/FAILED` 行** | `infrastructure/llm/factory.py:164`、`services/agent_orchestration_metering.py:683-716` | 编排侧有台账；chat 侧部分路径不落行（L-1） |
| LLM 失败降级 | 供应商失败 → 记录后**原样重抛**，**不请求备用模型** | `services/agent_orchestration_metering.py:407-414` | 编排侧 fail-fast；降级链只在 chat 路由层（`selectFallbackModel`） |
| 检索「过滤后恒空」 | 语义注册表 RAG 闸门：有作用域时按治理维度过滤 v2，**维度全空 ⇒ 返回空结果（200）而不是抛错** | `services/semantic_registry_rag_gate.py:1-56` | **fail-closed 但静默**。B03 已在生产实测命中：Milvus v2 metric 集合 **12 行 0 维度**（与后端启动日志 `🚨 语义注册表 RAG v2 有行但治理维度全空：{'metric': 12}` 吻合）⇒ 生产 metric 召回恒空 |
| 文档密级闸拿不到身份 | 返回 `{"evidence": []}` + 文案「无法核验文档密级（缺少用户身份）」 | `services/agent_tools_procurement.py:506-514, 690-694, 756-760` | **静默空**（不是拒绝）；编排会把它当正常 observation 继续走，**不暂停、不告警** |
| 工具执行连续失败 | 落 `error_code`，连续失败到上限 ⇒ `TOOL_FAILED` 暂停 | `services/agent_orchestration_runner.py:753-771, 722-728` | fail-closed |
| 编排身份还原失败 | `IDENTITY_UNRESTORABLE` 暂停，**不回落 system 作用域** | `services/agent_orchestration_runner.py:276-284` | fail-closed |
| Chat 内 Agent 失败 | 降级 L2/L3，**不向用户抛领域异常** | `services/chat_domain.py:310-320` | UI 上看不到 403/409 原因 |
| 语义发布钉不住 | 静默降级为「直读治理表」+ warning | `services/agent_tools_semantic_gate.py:55-86` | 静默 |

⇒ **降级形态分三档**：① 显式拒绝（403/409/暂停）——Agent ACL、表级 ACL、工具停用、身份不可还原；
② **静默空/静默降级**——文档密级闸、语义发布钉住、检索维度全空；
③ **异常吞掉降级**——Chat 内 Agent 失败、L4 失败。
**② 与 ③ 在 UI 上都表现为「有结果但没结果」**，与 B03 的「过滤后恒空」是同一族问题。

---

## 5　未关问题（缺什么 / 谁能解 / 影响哪个下游）

| # | 问题 | 缺什么 | 谁能解 | 影响下游 |
|---|---|---|---|---|
| U-1 | **模型端点无业务获准登记** | `llm_config` 无获准字段 / 无获准表 | 环境方 + A 线（沿用 D01 `D03-MODEL`） | B06（G3 模型计量）、D08（上线判断）、D05/D06 |
| U-2 | **3/4 active 模型单价为 0** | `cost_per_1k_input/output` | 模型成本责任方 + 环境方 | B06 三库 300 题的成本对账、G3 |
| U-3 | **`roles` 只有 admin/user** | 五类业务签核角色码 | 业务负责人 + 独立授权人 | D05（无法产出「实际激活的规则版本」）、D08 |
| U-4 | **6 条编排绑定与 Agent ACL 对不上** | 补 6 组 `agent_access_policy` 或改绑定 | 采购业务负责人 + 平台管理员 | B04（候选锁定）、D04（界面可用性）、B06 |
| U-5 | **`DWD_PURCHASE_ORDER_LINE` 无任何授权行** | `data_permission_grant` 补该表（且本体 `source_table` 为 NULL 需一并绑定） | 数据权限责任人 + 本体建模人 | B06（采购历史场景恒 403）、D06 |
| U-6 | **编排链路无受控数据模型授权闸门** | 在 `_loadActiveModel` 补 allowlist 交集 | A 线（代码）+ 安全负责人（授权名单） | D08（上线）、D06 |
| U-7 | **编排工具上下文丢 `datasource` / `user`** | `AgentToolContext` 补两个字段 | A 线（代码） | B06、D06（三端一致性） |
| U-8 | **计量词表四套** | 统一 `cost_source` 词表与大小写 | A 线（代码）+ D08（口径裁决） | G3「模型计量与工具停用恢复」 |
| U-9 | **流式中断无台账**（L-2） | 提炼「放弃流补记」为公共 mixin | A 线（代码） | G3、B06 |
| U-10 | **`execution_id` 覆盖率 0.25%** | 执行号贯通 | A 线（代码，P1-03.T04 链） | D07（反馈↔执行双向追踪） |
| U-11 | **工具配置 admin 改动重启即丢** | seed 覆盖策略 | 平台管理员 + A 线 | B09（菜单与写路径） |
| U-12 | **`/admin/tools` UI 不存在** | 前端页面 | C 线（前端）+ 平台管理员 | B09、D04 |

---

## 6　本包改动清单

| 文件 | 性质 | 说明 |
|---|---|---|
| `backend/app/services/agent_runtime_service.py` | **代码修复** | 新增 `_addFailedRoundUsage`；`run_agent_loop` 的 `except` 分支补记失败轮用量（+68 行 / -2 行） |
| `backend/app/tests/integration/test_l4_failure_path_metering.py` | **新增测试** | 2 个用例（RED→GREEN），真实 PG + 完整 API 链路 |
| `Harness/changes/2026-12-31-q4-a03-model-gateway-metering/**` | 归档 | 六件套 + `tools/`（2 个可复跑探针）+ `evidence/`（4 份原始日志） |

**未改**：任何配置、授权数据、CI 文件、`.github/workflows/`、`llm_config` 行、`agent_access_policy` 行、
`data_permission_grant` 行、`system_config` 行。
