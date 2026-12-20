# V1.4 D04 · 旧七条缺口 × 本次报告按实际调用点去重

- 日期：2026-12-19　｜　分支：`feat/v14-d04`　｜　基线：`origin/main 5f6e6e99`
- 输入 1（旧七条）：`Harness/changes/2026-12-16-v13-d04-p1-07/route-policy.csv` 的 7 行「无计量-缺口」
- 输入 2（本次报告）：`Harness/wiki/model-embedding-governance.md` §10 A–F

> 口径：**按当前代码实际调用点去重**；同一链路只登记一次；已落其他账本的不算「漏计」；
> 调用不存在的登记「无调用 / 不适用」；无法判定的许可/账单登记「外部待验 / unknown」。

## 1. 旧七条（route-policy.csv）实际核对

| # | 旧登记链路 | 旧登记点 | 当前实际调用点（2026-12-19） | 实际状态 | 处置 |
|---|---|---|---|---|---|
| 1 | 导入增强 LLM | `import_llm_enhancer.py:67` | `LocalImportService.build_preview` → `ImportLlmEnhancer.enhance_schema_with_usage`（`import_llm_enhancer.py`）；默认 `llm_client=None` ⇒ **0 次调用** | **真漏计（注入客户端时）**；默认生产未接客户端 | V1.4 已补：`enhance_schema_with_usage` 保留响应 usage（解析失败也保留），`LocalImportService` 落 `session_token_usage`（purpose=`import_schema_enhance`）并回填 `llmUsage`。许可：默认 0 调用；注入客户端时无受控许可闸 ⇒ 外部待验 |
| 2 | 数据质量规则 LLM 生成 | `data_quality_rule_llm_service.py:108` | 同文件 `parsePropertyDescriptions`（API `/data-quality/rules/generate/parse-descriptions`） | **真漏计** | V1.4 已补：`recordUtilityUsage` 落 `session_token_usage`（purpose=`dq_rule_parse`，合成会话 `dq-rule-parse:{classId}`；解析失败仍记） |
| 3 | 特征规则 LLM 解析 | `feature_rule_llm_service.py:71` | 同文件 `parseFeatureRuleDescription`（API `/feature-rules/parse-description`） | **真漏计** | V1.4 已补：落 `session_token_usage`（purpose=`feature_rule_parse`，合成会话 `feature-rule-parse:{data_object}:{data_layer}`） |
| 4 | 研究步骤 SQL 生成 | `research_agent_execution.py:403` | 同文件 `generateStepSql`（调 `Nl2SqlService.generateSql`，两阶段 + SQL Guard 重试） | **真漏计**（裸客户端 token 丢弃） | V1.4 已补：`MeteredClient` 包客户端 + `finally` 记账（purpose=`research_sql`；部分成功/超时仍记）；研究入口新增执行上下文（executionId=runStateId）与许可交集 |
| 5 | 本体发现候选生成 | `discovery_candidate_service.py:115` | 同文件 `generateCandidates` + `_recordMetering`：写 `discovery_run.prompt_tokens/completion_tokens/cost` | **旧登记已过时**：并非「无任何账本」，而是**独立运行账本**（与报告 B#8 一致），不在 `session_token_usage` | 不补写会话账本（避免跨账本双计）；登记为「已落账（运行账本，看板不可见）」；许可交集缺口保留外部待验 |
| 6 | 文档向量化 | `document_index_run_open.py:262` | **旧行号/描述不准确**：`document_index_run_open` 只记录 embedding 身份（0214），不调 embedding。实际调用点：`document_worker.py`（入库 INDEX）、`document_reindex_service.py`（INDEX_ONLY）、`document_vectorize_service.py`（手动向量化）、`rag_service.py`（RAG 文档索引/查询）、`knowledge/rag_route.py`、`knowledge_compiler_service.py`、`kpi_semantic_match_service.py`、`kpi_vector_graph_sync.py`、`ontology_service.py`（8 处） | **真漏计（全部 Embedding）** | V1.4 已补：`EmbeddingService` 门面统一计量（`generateEmbedding` / 带 purpose 的 `embedWithUsage` → `session_token_usage`；purpose 按入口）；`embedWithUsage` 不带 purpose 不落行（wiki 自行落 `wiki_token_usage`，防双计）；成本 0 且 `cost_source=unknown`（无单价字段，不是免费） |
| 7 | 查询向量写入 | `milvus_client.py:305` | **旧行号不准确**：`milvus_client.insertQueryEmbedding` 只写 Milvus，不生成向量。实际生成点：`EmbeddingService.storeQueryEmbedding` / `searchSimilarQueries`（`embedding_service.py`） | **真漏计** | V1.4 已补：`storeQueryEmbedding`（`query_embedding_store`，sessionId=chat 会话）/ `searchSimilarQueries`（`query_embedding_search`）落 `session_token_usage` |

## 2. 本次报告 §10 分类 × 实际调用点去重

| 报告条目 | 实际调用点 | 状态 | 去重/说明 |
|---|---|---|---|
| A1 导入增强 | 同旧 #1 | 已补计量；许可外部待验 | 合并为一行 |
| A2 数据质量规则 | 同旧 #2 | 已补计量 | 合并 |
| A3 特征规则 | 同旧 #3 | 已补计量 | 合并 |
| A4 研究 SQL | 同旧 #4 | 已补计量 + 执行号 + 许可交集 | 合并 |
| A5 本体发现候选 | 同旧 #5 | 已落 `discovery_run` 账本 | 去重：不重复记入会话账本 |
| B6 Wiki chat / 学习 / wiki 向量同步 / wiki 语义检索 | `wiki_qa_service.py` / `learning/llm_invoker.py` / `wiki_vector_service.py` | 已落 `wiki_token_usage`（独立账本） | 非漏计；看板不可见是账本边界，登记给 D07/D10 |
| B7 Agent 编排 | `agent_orchestration_metering.py` | 已落 `agent_orchestration_usage` | 非漏计；属编排域（A02/D05） |
| B8 本体发现 | 同 A5 | 已落 `discovery_run` | 同 A5 去重 |
| C9 合同条款抽取 | `contract_clause_service.py:285` | 已落 `session_token_usage`（合成会话 `contract-extract:{catalogId}`） | 非漏计 |
| C10 文档关系抽取 | `document_relation_extraction_service.py:213` | 已落 `session_token_usage`（合成会话 `document-relation-extract:{catalogId}`） | 非漏计 |
| D REST Agent 直跑 | `POST /api/v1/agents/{code}/run` → `AgentRuntimeService.run` | API 固定 `llm_factory=None` ⇒ supplier_risk 走 fallback_template，**当前 0 次 LLM 调用**；supplier_360/graph/procurement 工具无 LLM；`wiki_search` 的 embedding 落 `wiki_token_usage`（`wiki_vector_service.searchSemantic`） | V1.4 补了直跑记账钩子（tokens>0 时 `agent_runtime_direct`）与受控数据许可校验；当前无实际 LLM 花费可漏 |
| E Embedding 全部 | 见旧 #6/#7 与 `call-inventory.csv` | 已补门面统一计量 | 注意 `wiki_vector_service` 自带 `wiki_token_usage`，门面不带 purpose 防双计 |
| F `knowledge/rag_route.py` 注释承认漏记 | `_defaultEmbeddingGenerator` | V1.4 已补 `embedWithUsage(purpose="knowledge_rag_query")`，关闭 L-P4-9 | 合并到 Embedding |

## 3. 仍然存在 / 外部待验的缺口（不虚报）

| 缺口 | 原因 | 责任人 | 复验方式 |
|---|---|---|---|
| import 增强注入客户端时的受控许可闸 | 默认生产未注入客户端（0 调用）；注入路径无路由/许可判定 | 产品侧（口径）+ D04 | 明确 datasourceId 受控口径后补测 |
| DQ / 特征规则解析的受控许可闸 | 请求体只有 classId / data_object，无 datasourceId；处理的是元数据而非表行 | 产品侧 | 补 datasourceId 或另立敏感口径 |
| 本体发现候选的许可闸 | 无数据源上下文 | 产品侧 | 同上 |
| 合同条款 / 文档关系抽取的受控许可闸 | 以文档 security_level 而非表级 ACL 界定数据 | 产品侧 | 口径确定后补测 |
| doc_qa / 报表摘要的受控许可闸 | 沿用 V1.3 P1：入口无 datasourceId | 产品侧 | 同上 |
| 供应商实际账单汇总 | 未获得供应商控制台账单；且按要求不主动产生付费调用 | 发布负责人 / 采购管理员 | 导出脱敏汇总后调 `reconcileProviderSummary` |
| 生产灰度真实 provider 调用次数 | 不部署生产、不外发 | 发布负责人 / D07 | 按 D07 清单 |
| 研究/研究 SQL 等合成会话行在看板归属 | 会话账本 rows 使用合成 session_id（`embedding:*`、`import-enhance:*` 等），与管理会话列表口径不同 | D07/D10 | 看板消费方决定是否单列「非聊天来源」 |
