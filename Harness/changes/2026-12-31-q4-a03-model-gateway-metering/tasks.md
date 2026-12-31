# Q4-A03 · tasks · 任务分解与执行记录

日期：2026-12-31 ｜ 候选 SHA：`7d521874` ｜ 分支：`feat/q4-a03-model-gateway-metering`
工作区：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a03`
环境：后端 `backend/.venv`（软链主仓库）；`backend/.env` → PG `localhost:5434/qa_metadata_test_q4a03`（alembic **0235**，本包专用）、
Neo4j `localhost:7688`；共享库 `localhost:5433/qa_metadata` **只读 SELECT**。

---

## 0　执行前核对（任务书 §6 要求）

| 项 | 命令 | 结果 |
|---|---|---|
| 工作区状态 | `git status --short`（worktree 内） | 干净（无改动） |
| HEAD | `git rev-parse HEAD` | `7d521874efd0d12d34948757a5c02de0d7fe8a66` |
| 分支 | `git branch --show-current` | `feat/q4-a03-model-gateway-metering` |
| 基点 | `git log -1 --oneline` | `7d521874 feat(eval): Q4-A01 融合量纲归一化 + 假绿修复（含评审修复）—— 32 键复测` |
| main 对齐 | `git log --oneline -1 main` | `7d521874`（= HEAD，基点一致） |
| 专用库迁移 | `select version_num from alembic_version` | `0235` ✔ |
| 专用库表数 | `information_schema.tables` | 187 |

---

## 1　任务分解

| # | 任务 | 类型 | 产出 | 状态 |
|---|---|---|---|---|
| T1 | 模型编排：编排器 / 路由 / 能力→模型映射 / 真实读回 / 端点获准状态 | 只读审计 | baseline §1 | **完成** |
| T2 | 工具网关：注册 → 鉴权 → 调用 → 回传完整链路；因授权缺失走不通的工具 | 只读审计 + 实测探针 | baseline §2、evidence 01 | **完成** |
| T3 | 计量回归：逐条核对记录点 / 缺失点 / 口径不可比 | 只读审计 + **1 处代码修复** | baseline §3、evidence 02/03/04 | **完成** |
| T4 | 退役 / 降级路径 | 只读审计 | baseline §4 | **完成** |
| T5 | 未关问题登记（缺什么 / 谁能解 / 影响哪个下游） | 归档 | baseline §5 | **完成** |
| T6 | 六件套归档 + 提交 | 归档 | 本目录 | **完成** |

---

## 2　T1 · 模型编排（只读）

执行路径：
1. 读 `backend/app/api/v1/model_config.py`（`/api/v1/models` 全 CRUD）、`main.py:730` 的路由注册。
2. 读 `backend/app/services/model_router_service.py`（`selectModel` / `selectFallbackModel` /
   `filterByCapability` / 授权交集 / 预算 / 亲和 / 阈值 / 加权随机）。
3. 读 `backend/app/services/model_gateway/{authorization,capability,sensitivity}.py`
   （受控数据判据 = `data_source.table_acl_enabled`；授权名单 = `LLM_CONTROLLED_DATA_ALLOWED_MODELS`）。
4. grep 全量定位闸门登记点：`recordAuthorization` / `assertAuthorizedForControlledData` /
   `isAuthorizedForControlledData` / `filterAuthorizedForControlledData`。
5. 读编排链路的模型选定：`domain/agent_orchestration_schemas.py:141` →
   `services/agent_orchestration_run_service.py:454-466`。
6. 真实库读数：`llm_config` 7 行 / 4 active；`information_schema` 确认**无获准登记字段/表**。

关键结论：
- 编排链路**不走路由器**，只校验 `is_active` ⇒ **无受控数据授权闸门**（全仓零登记）。
- `MiniMax-M3`（active，公网 `api.minimax.cn`）**不在**授权名单。
- 授权名单 3 个模型中 **2 个单价为 0**。

---

## 3　T2 · 工具网关（只读 + 实测探针）

### 3.1 代码走查

| 文件 | 读到的内容 |
|---|---|
| `services/agent_tools.py:249-361` | `BUILTIN_HANDLERS` / `ARG_EXTRACTORS` / `AgentToolAssembly.assemble` |
| `services/agent_orchestration_validation.py:36-64` | `READ_ONLY_HANDLER_REFS`（只读白名单 ⇒ 直跑 409 / 编排 `AGENT_UNAVAILABLE`） |
| `services/agent_tool_config_registry.py:29-89` | `warmUp` / `invalidate` / `reload_one(populate_existing=True)` ⇒ 停用跨进程立即生效 |
| `services/agent_runtime_service.py:402-449` | `_enforcePolicies`（deny-by-default，对象 × 层） |
| `services/agent_orchestration_tool_executor.py:76-290` | `prepare()` / `invoke()` 两段式，六道闸 |
| `services/agent_tool_guard.py:25-45` | 统一超时边界；**不做权限判定** |
| `infrastructure/business_db_pool.py:582-590, 669-690` | `execute_read_only` 首行接 `_assertTableAccessPreflight` ⇒ 表级 ACL 在**适配器层**生效 |
| `services/data_access_guard.py:132-190, 264-315` | L0 可见性 / 开关 / legacy 口径 / `TableAccessDenied` |
| `services/model_gateway/*` | 受控数据模型授权 |

### 3.2 实测探针（`tools/probe_tool_gateway_acl.py`）

- 逐字复刻 `_enforcePolicies`（对象相等 + 层归一化匹配或 `None` 通配 + `FORBIDDEN` 优先），
  喂**真实库行**：`agent_orchestration_binding` × `agent_orchestration_profile` × `agent_definition`
  × `agent_access_policy` × `agent_tool_config`。
- 另复刻 `_assertLegacyMode` 的 `user ∪ role` 并集与 `table_name IS NULL` 通配语义，
  对 `purchase_history_query` / `quotation_query` / `quotation_compare` 的目标物理表做逐主体判定。

**踩坑记录（假红）**：首次跑出「23 条走不通」，根因是 `data_layers` 是 `jsonb` 而
**asyncpg 不自动解** ⇒ 字符串被按字符切分。修复后真值 **6 条**（`tools/.../probe_tool_gateway_acl.py::_layersOf`）。

**结论**：6 条编排绑定因 Agent ACL 走不通；3 个业务库工具在 L1 上对多数主体走不通。

---

## 4　T3 · 计量回归（只读 + 1 处代码修复）

### 4.1 只读核对

- 枚举全部真实 LLM 调用点（`.complete(` / `.completeStream(` / `.complete_with_tools(` /
  `.completeForPlanning(`）与落库动作，得到 37 条调用路径的落库判定。
- 真实台账读数（共享库只读）：`session_token_usage` 36 269 / `agent_orchestration_usage` 319 /
  `wiki_token_usage` 154。
- 口径核对：`cost_source` 四套词表；零单价模型的 0 元行；`model_name` ↔ `llm_config` 双向一致性；
  `execution_id` 覆盖率；`purpose` 分布。

### 4.2 复现出的明确代码缺陷 → TDD 修复

**缺陷**：`services/agent_runtime_service.py:1070` 的 `except Exception:` 吞掉异常，
不读 `LlmClientError.tokens`、不走 `consumedTokens` ⇒ **失败那一轮已消耗的 Token 不进台账**。

| 阶段 | 动作 | 结果 |
|---|---|---|
| RED | 新增 `backend/app/tests/integration/test_l4_failure_path_metering.py`（2 用例），先跑 | 用例 1 **失败**：`AssertionError: 失败那一轮的 LLM 用量必须落且仅落一条 l4_agent_loop 台账，实际 0 行`；用例 2 通过（反向防线本就成立）⇒ 原始日志 `evidence/02-red-log-l4-failure-metering.log` |
| GREEN（第一次尝试） | 在 `except` 分支加 `_addFailedRoundUsage` | 仍失败：0 行。**根因**：`state["total_cost"]` 是 float，`_cost_for_usage` 返回 `Decimal` ⇒ `float + Decimal` 抛 `TypeError` ⇒ 异常在 except 分支里再次穿出去 ⇒ 被 `chat_l4` 的 except 吞掉 ⇒ 台账仍空 |
| GREEN（修正） | `state["total_cost"] = float(state["total_cost"]) + float(_cost_for_usage(...))` | 2 passed ⇒ `evidence/03-green-log-l4-failure-metering.log` |
| 标签修正 | 初版断言 `cost_source='estimated'` ⇒ 实跑 `measured` | 核对 `services/token_usage_service.py:31-33` 的 SSOT：L4 的 `complete_with_tools` 是**非流式** ⇒ 异常携带的是**完整** provider usage ⇒ 属 `measured`（`estimated` 指「只有部分用量」）⇒ **改测试断言**（并在 baseline §3.2 如实记录该差异），不改生产标签 |
| 回归 | `test_l4_agent_loop_metering.py` + `test_l4_agent_loop.py` + `test_agent_runtime_api.py` + 本包新文件 | **24 passed, 1 skipped**（skip = Neo4j 图推理用例，本机 7688 实例未就绪，与本包无关） |

**改动文件**：
- `backend/app/services/agent_runtime_service.py`（+68 / -2）
- `backend/app/tests/integration/test_l4_failure_path_metering.py`（新增，2 用例）

### 4.3 只出证据、不改代码的缺口清单（附出处）

| # | 缺口 | 出处（file:line） |
|---|---|---|
| L-1 | 零 token 不落行 vs 编排侧记 `UNKNOWN` 行 | `services/utility_usage.py:115-123`、`services/chat_usage.py:445`、`services/rag_qa_service.py:383` vs `services/agent_orchestration_metering.py:465-470, 505-507` |
| L-2 | 流式中断 / 消费者放弃 ⇒ 无台账（chat / rag_qa / wiki_qa 三处均无） | `services/chat_stream_output.py:171,188`、`services/rag_qa_service.py:356`、`services/wiki_qa_service.py:291` vs `services/agent_orchestration_metering.py:518-535` |
| L-3 | learning 链 primary→fallback 失败路径丢 token（8 个服务共用） | `services/learning/llm_invoker.py:158-183` |
| L-4 | 研究 `MeteredClient` 不记失败 token、不包 stream/tool-calling | `services/research_agent_ports.py:469` |
| L-5 | 工具型 service 异常分支一律 0/0 | `services/feature_rule_llm_service.py:107`、`services/data_quality_rule_llm_service.py:149`、`services/contract_clause_service.py:428-431`、`services/document_relation_extraction_service.py:490-501`、`services/ontology_modeling/modeling_service.py:113-129`、`services/discovery_candidate_service.py:119-125`、`services/step_query_planner.py:216,299`、`services/chart_label.py:133-136`、`services/import_llm_enhancer.py:117-120` |
| L-6 | `feature_rules` 用 `createClient(None)` ⇒ 模型名恒 `gpt-4o-mini` ⇒ 成本恒 0；且 `OPENAI_API_KEY` 未配 ⇒ 生产实际 503 | `api/v1/feature_rules.py:141`、`infrastructure/llm/factory.py:141`（`settings` 无 `openaiModel` 字段） |
| L-7 | `/agents/{code}/run` 不注入 `llm_factory` ⇒ 该路径无 LLM 调用 | `api/v1/agent_runtime.py:88-94` |

### 4.4 口径不可比清单（M-1 ~ M-8）

见 baseline §3.3；全部由 `tools/probe_metering_ledger.py` 在真实台账上读出，
原始日志 `evidence/04-metering-ledger-probe.log`。

---

## 5　T4 · 退役 / 降级路径

- 编排开关：`ENABLE_AGENT_ORCHESTRATION=false` ⇒ 整组路由不注册（404），worker 不轮询
  （`main.py:940`、`workers/agent_orchestration_worker.py:133-134`）。
- 工具停用：写时 `invalidate` + 执行前 `reload_one(populate_existing=True)` ⇒ 跨进程立即生效，
  **旧会话/缓存无法绕过停用**（`services/agent_tool_config_registry.py:58-89`）。
- 版本切换 / 回滚：`version` 是并发计数，**无内置回滚**；只能靠 `audit_outbox` 的
  `before/after` 载荷手工再 PUT（`services/agent_tool_config_service.py:152-155,188-200`）。
- 与 B03「过滤后恒空」合并判读：语义注册表 RAG 闸门在维度全空时**返回空结果 200 而不抛错**
  （`services/semantic_registry_rag_gate.py:1-56`）；B03 已在生产实测 Milvus v2 metric 12 行 0 维度。
- 三档降级形态（拒绝 / 静默空 / 吞异常降级）见 baseline §4 表。

---

## 6　T5 · 未关问题

12 条（U-1 ~ U-12），每条写明「缺什么 / 谁能解 / 影响哪个下游」，见 baseline §5。

---

## 7　纪律自检

| 纪律 | 遵守情况 |
|---|---|
| 不代签、不自动发布、不合并、不推 main、不开 PR | ✔ 只在本地分支提交 |
| 不改 `.github/workflows/` / CI 基线 | ✔ 未触碰 |
| 不写 5433 | ✔ 对 5433 只做 SELECT（两个探针全是 SELECT） |
| 只跑自己包的用例文件 | ✔ 定向跑 4 个 integration 文件；未跑全量 |
| 密钥脱敏 | ✔ 产物中只出现「有/无 key」布尔与端点主机名；**无任何 api_key / password 值** |
| 真实 DB + 完整 API 链路 | ✔ 新测试走 `POST /api/v1/chat` + 真实 PG（`qa_metadata_test_q4a03`） |
| 证据可复核 | ✔ 每条结论标注 file:line / SQL / 测试名；原始日志在 `evidence/` |
| 如实记录失败与不确定项 | ✔ 假红坑（jsonb）、第一次 GREEN 失败（float+Decimal）、标签判断修正，均已写进 baseline/design/tasks |
| 先提交代码再写归档 | ⚠️ **偏差**：本次先写了归档草稿再提交代码。归档与代码在**同一次提交**内落地，未产生中间态提交 |
