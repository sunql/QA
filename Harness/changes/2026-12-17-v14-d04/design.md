# V1.4 D04 · 模型默认值与用量核算 —— 设计（design）

## 1. 范围与边界

- 负责：模型新建默认值 SSOT、非 Chat 工具型 LLM / Embedding 统一计量、研究 SQL 计量与许可交集、Agent 直跑记账钩子与许可校验、差异分类与供应商汇总 unknown 口径、V38 亲和窗口对照取证。
- 不负责 / 不改：`agent_tool_config*` / `agent_catalog.py`（D08 独占）；路由策略实际行为（V38 未批不改）；A02 主编排；文档解析/索引发布主流程（仅加 purpose 参数）；生产部署与真实付费调用。
- 无新数据库迁移（复用 0217 执行号、三本账本、0214 身份绑定）。

## 2. 变更总览（按文件/符号）

| 主题 | 文件 | 变更 |
|---|---|---|
| 默认值唯一来源 | `backend/app/domain/schemas.py` | 新增 `LlmConfigDefaults` + `llmConfigDefaults()`（从 `LlmConfigCreate.model_fields` 读取，不复制常量） |
| | `backend/app/api/v1/model_config.py` | 新增 `GET /api/v1/models/defaults`（声明在 `/{configId}` 之前） |
| | `frontend/src/api/modelConfig.ts` / `types/modelConfig.ts` | 新增 `getModelDefaults()` / `ModelConfigDefaults`；`ModelConfigCreate` 数值字段可缺省 |
| | `frontend/src/pages/ModelConfigPage.tsx` | `openCreate` 读取后端默认值填充表单；移除前端硬编码 1/1/4096；编辑路径不读取默认值、保留历史/管理员显式值；缺省字段不提交由后端默认 |
| 工具型计量 | `backend/app/services/utility_usage.py`（新） | `extractResponseUsage` / `recordUtilityUsage`：camel/snake 兼容取 token、按 model_name 反查 `llm_config`、复用 `UsageMixin.calculateCost`、查不到 → cost=0 且 `cost_source=unknown`、零 token 不落空行 |
| | `feature_rule_llm_service.py` | LLM 返回后先记账（purpose=`feature_rule_parse`，合成会话 `feature-rule-parse:{obj}:{layer}`）；解析失败仍计 |
| | `data_quality_rule_llm_service.py` + `api/v1/data_quality_generate.py` | 同上（purpose=`dq_rule_parse`，合成会话 `dq-rule-parse:{classId}`；透传 model_config） |
| | `import_llm_enhancer.py` | 新增 `ImportLlmUsage` + `enhance_schema_with_usage()`；调用成功但 JSON 解析失败仍保留 usage；旧 `enhance_schema` 兼容 |
| | `local_import_service.py` | 使用 `enhance_schema_with_usage`（旧替身回退兼容），回填 `llm_usage`，落 `session_token_usage`（purpose=`import_schema_enhance`，`import-enhance:{dsId}`） |
| 研究 | `research_agent_ports.py` | 新增 `PURPOSE_SQL="research_sql"` |
| | `research_agent_execution.py` | `generateStepSql` 用 `MeteredClient` 包客户端，`finally` 记一次逻辑请求用量（失败/超时部分成功也记） |
| | `research_agent_model_resolution.py` | 按 `state["datasourceId"]` 构造 `AuthorizationContext`（受控+授权名单现读）；路由选择前登记/结束恢复；显式 `preferredModelId` 同样过许可闸；`ControlledDataModelDenied` 明确上抛不静默降级 |
| | `research_agent_service.py` | `runTurn` / `resumeTurn` 进入统一 `execution_context`（`executionId = runStateId`，含 datasourceId），计量行与工具证据共用执行号 |
| Embedding | `embedding_service.py` | 新增 `_recordEmbeddingUsage`（独立短命 session，best-effort）；`generateEmbedding(..., purpose, sessionId)` 经 `embedWithUsage` 自动计量；`storeQueryEmbedding` / `searchSimilarQueries` 带 purpose；`embedWithUsage` 仅当 `purpose` 非空才写会话账本（wiki 传空 → 不双计）；cost=0、`cost_source=unknown` |
| | 调用点 purpose | `document_worker.py`（document_index）、`document_reindex_service.py`（document_reindex）、`document_vectorize_service.py`（document_vectorize）、`rag_service.py`（document_rag_index/query）、`knowledge/rag_route.py`（knowledge_rag_query，关闭 L-P4-9）、`knowledge_compiler_service.py`（knowledge_compile）、`kpi_semantic_match_service.py`（kpi_semantic_match）、`kpi_vector_graph_sync.py`（kpi_vector_sync）、`ontology_service.py` 8 处（ontology_semantic_search / ontology_vector_sync） |
| Agent 直跑 | `agent_runtime_service.py` | `run(..., usageSessionId=None)`：仅独立直调（`created=True`）且 tokens>0 时写 `session_token_usage`（purpose=`agent_runtime_direct`，避免与 chat 双计）；`_runInContext` 在工具执行前对受控 datasource + llm_config 做许可校验 |
| | `api/v1/agent_runtime.py` | REST `/run` 传 `usageSessionId=f"agent-run:{agent_code}"`（当前 llm_factory=None、tokens=0 不落行） |
| 对账分类 | `usage_reconciliation_service.py` | 新增 `classifyUsageGap`（UNMETERED / COST_UNKNOWN / NO_COST_ZERO_PRICE / TOKEN_MISMATCH / MATCH，带 reason/owner/recheck）与 `reconcileProviderSummary`（供应商汇总缺失/字段 None ⇒ UNKNOWN 不写 0） |

## 3. 计量口径（逻辑请求 / 尝试 / 供应商请求 / 计量单位）

| 维度 | 口径 |
|---|---|
| 逻辑请求 | 一次用户提问 / 一次研究步骤 SQL 生成 / 一次工具解析调用等业务意图。研究 SQL 一次逻辑请求 = 1 行 `research_sql`（内部两阶段 + 重试累加）；chat nl2sql 行 = plan+sql 合并 1 行 |
| 尝试（attempt） | 同一模型瞬态重试由客户端层 `TOTAL_ATTEMPT_BUDGET=2` 约束；应用层重试窗口 `suppressClientRetry` 不叠乘；失败/降级留痕行 `failed_*` / `fallback_*` 与成功行分列，不重复计费 |
| 供应商请求 | 实际 HTTP 调用次数受重试总额与并发信号量约束；未授权请求在路由/许可闸被拒 ⇒ provider 调用 0 次（单测/集成用计数替身自证） |
| 计量单位 | LLM：prompt / completion / cached tokens + USD（`per 1k` 单价，`UsageMixin.calculateCost`，cache 折扣读 `system_config.LLM_CACHE_HIT_MULTIPLIER`）；Embedding：prompt tokens（`usage.prompt_tokens`）；成本：`llm_config` 可定价 ⇒ measured；无匹配/无单价 ⇒ unknown（cost=0 不等于免费）；零 token（provider 未报）⇒ 不落空行，差异分类记「未计量」 |

## 4. 账本边界（三本账 + 运行账本）

- 会话账本 `session_token_usage`：chat / research / utility LLM / Embedding（V1.4 起）/ 合同 / 文档关系 / 假设 / 报表 / doc_qa。
- Wiki 账本 `wiki_token_usage`：wiki_qa / 学习 / wiki 向量同步 / wiki 语义检索（门面 `embedWithUsage` 不带 purpose，**防双计**）。
- 编排账本 `agent_orchestration_usage`：Agent 编排（A02/D05 域）。
- 运行账本 `discovery_run`：本体发现候选（独立账本，不复制进会话账本）。
- 非会话合成键：`embedding:<purpose>`、`import-enhance:<dsId>`、`dq-rule-parse:<classId>`、`feature-rule-parse:<obj>:<layer>`、`report-<uuid12>`、`contract-extract:<catalogId>`、`document-relation-extract:<catalogId>`、`agent-run:<agentCode>`、`document-index:<versionId>` 等；执行号优先执行上下文（A02），用户显式 sessionId 优先（如 chat `storeQueryEmbedding`）。

## 5. 「统一 SDK 是否已落账」核查结论

- **统一客户端层已存在且在链路中统一使用**：`factory.createClient` → `OpenAiClient` / `OllamaClient`；`EmbeddingService` → `EmbeddingClient` / `embedding_provider_factory`；均已有 `SDK_INTERNAL_MAX_RETRIES=0`、显式超时、`TOTAL_ATTEMPT_BUDGET=2` 与并发信号量。
- **但「统一落账」在 V1.4 前不完整**：客户端层负责调用/重试，不负责写账本；落账分散在各业务调用点。实证漏口 4 类（5 条 LLM 链路 + 全部 Embedding + Agent 直跑 + 研究 SQL 的 token 丢弃）= 见 `dedup-gaps.md`。其中「本体发现」实为已落 `discovery_run` 运行账本（旧登记已去重更正）。
- V1.4 后：清单内所有实际调用点均已落三本账之一（或明确 N/A/不可达），剩余缺口全部是**受控许可口径**或**供应商真实账单**（外部待验，不虚报）。

## 6. 许可校验

- 复用 0217 口径：受控 = `data_source.table_acl_enabled=true`；授权名单 = `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（空 = 默认拒绝外部模型）；内部模型（ollama / 回环 / 私网）恒授权。
- V1.4 新增覆盖：研究链路（按会话 datasourceId + 显式模型）、Agent 直跑（受控 datasource + llm_config）。仍缺：doc_qa / 报表 / 发现 / 合同 / 文档关系 / DQ / 特征 / 导入注入（均无 datasourceId 或非表级 ACL；保持现状并登记外部待验）。

## 7. 默认值与历史配置

- 新建唯一来源：`GET /api/v1/models/defaults` → `LlmConfigCreate` 字段默认（weight 10、cost_threshold 0.05、max_input_tokens 8000、cost_per_1k 0、capability_type chat、disable_thinking false）。
- 历史配置/管理员显式值：编辑路径不读取默认值；后端 `LlmConfigUpdate` 仍 `exclude_unset/exclude_none` 部分更新；显式 POST 字段不被默认覆盖；无任何批量重写历史行。

## 8. V38 亲和窗口（只取证不改）

- 现状：`sessionTurnCount = COUNT(session_token_usage rows)`；一轮 4 次 provider 调用落 3 行 ⇒ 默认窗口 3 一轮即失效。
- 交付：`round-vs-calls.csv` + `v38-affinity-decision.md`；**未修改** `ModelRouterService` 与默认配置；建议按完成问答计轮、调用费用仍逐次记录，待业务批准。
