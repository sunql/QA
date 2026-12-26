# INT-01（V1.5.2）消费者清单与时点接线核实

基线 `31f910ee`，代码提交 `655bfbe3`。默认开关以代码默认值为准；实际调用以隔离测试/单测为据。

| # | 入口 | 现有路径 | 业务时点（validityAt）接入方式 | 默认开关 | 本包核实 |
|---|---|---|---|---|---|
| 1 | 工作台 · 指标汇总 `/object-knowledge/workbench/{code}/metrics/{metricCode}` | `api/v1/object_knowledge` → `object_metric_service.explainMetric` → 统一服务或 legacy | 显式 query `validityAt`；或 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 含 `workbench` 时固定当前时刻；`_normalizeParams` → `InstanceQueryParams.validityAt` → `UnifiedQueryRequest.validityAt` / 缓存键 / `queryHash` | `UNIFIED_SEMANTIC_QUERY_ENTRIES=""`；`KNOWLEDGE_RELATION_VALIDITY_ENTRIES=""` | 已核实（`test_validity_at_query_param_derives_business_day_and_isolates_hash`、`test_workbench_entry_switch_fixes_validity_at_in_normalize_params`） |
| 2 | 工作台 · 实例下钻 `/object-knowledge/workbench/{code}/instances` | `object_instance_service.listInstances` | 同上；业务日由 `businessDateOf(validityAt)` 推导 | 同上 | 已核实（同上 + C02–C04/C09 既有用例重跑） |
| 3 | 对象知识面板 `/object-knowledge/workbench/{code}/knowledge` | `object_knowledge_service.buildKnowledgePanel` | 显式 query `validityAt` 或 `object_knowledge` 开关；判定 `basisStatus` 并回显 `validityAt` | 同上 | 已核实（四组边界集成用例） |
| 4 | 文档检索 API `POST /procurement/knowledge/documents/search` | `procurement_knowledge_documents` → `retrieveForPhase(routeEntry=api)` → `retrieveEntryEvidence` → `searchProcurementDocuments` | 请求体 `validityAt` 逐层透传；未给时按 `api` 开关固定当前时刻 | 路由 `ENABLE_KNOWLEDGE_FACADE`；旁路 `PROCUREMENT_DOCUMENTS_UNIFIED`；`V14_A02_RETRIEVAL_PORT_*` 默认关 | 已核实（单测 `test_legacy_path_forwards_validity_at_only_when_present` + 字段透传） |
| 5 | 问答 Chat（同步 / 流式） | `chat_service._documentContextForPlan` / `chat_stream_query` → `chat_document_context` → `retrieveForPhase(routeEntry=chat_sync/chat_stream)` | `validityAt`（可显式）→ 端口/旧路径；`chat` 开关默认关 | `CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` 默认关；`CHAT_DOC_CONTEXT_UNIFIED` 默认关 | 已核实到检索层（`TestValidityTimeContract`、`test_switch_default_fixes_validity_at_per_entry`）；chat 数字查询仍走旧语义查询路径 |
| 6 | Agent 工具（制度合规 / 制度检索 / 合同检索） | `agent_tools_procurement` → `retrieveForPhase(routeEntry=agent)` | 同上（`agent` 开关） | `AGENT_PROCUREMENT_UNIFIED` 默认关 | 已核实到检索层（单测） |
| 7 | AI 应用查询 | `ai_application_query`（数据集表） | 未接线（待 A1 INT-04 用统一查询产出/回填） | `ENABLE_AI_APPLICATIONS=false` | 未接线（登记） |
| 8 | 外部 REST / MCP | `open_api` / `mcp_server`（D2 INT-05） | 契约已给；未接线 | 外部授权由 D2 负责 | 待 D2 联调（登记） |

## 缓存隔离

- 统一语义查询：`_cacheKey` 含 identity/orgCodes/过滤/分页/today/policyVersion/semanticVersion/releaseId/semanticReleaseId/validityAt/dataStamp（行级）。单测 `test_validity_at_and_release_id_isolate_cache_and_hash`。
- legacy 对象实例缓存：`_cacheKey` 含 identity/orgCodes/过滤/today/policyVersion/semanticVersion/releaseId/validityAt；无行级戳（已知差异）。
- 两阶段检索共享缓存：`TwoPhaseRetrievalCoordinator._cacheKey` 追加 `cacheScope`（entry/routeEntry/identity/validityAt/effectiveAt/documentTypes 摘要）；旧键在 scope 为空时逐字不变。单测 `TestValidityTimeContract::test_port_path_forwards_validity_at_and_cache_is_timed_isolated`。

## 旧开关兼容

- `retrieveEntryEvidence` 旧路径仅在 `validityAt` 非空时附加 `validityAt` kwargs ⇒ 未启用时旧调用形态/替身签名不变。
- `UnifiedRequest` 默认 `validityAt=None` ⇒ 文档检索 `resolveEffectiveRelations(validityAt=None)` 旧行为（不启用有效期过滤）。
- `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 默认空 ⇒ 所有入口 `requestValidityAt` 返回 `None`（显式参数除外）。
