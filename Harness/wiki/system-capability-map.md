---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/scripts/seed_menu_config.py
  - backend/app/main.py
  - backend/app/api/v1
  - frontend/src/App.tsx
  - frontend/src/pages
  - frontend/src/api
  - backend/app/services/menu_config_service.py
tags: [业务域, 全景, 导航]
---

# 系统功能全景映射（菜单 → 页面 → API → 领域条目）

> **一句话**：本条是整个 QA System 的**功能清单 SSOT**——把「用户在菜单上看到什么」逐级映射到
> 「前端哪个页面」「后端哪个 API 前缀」「知识库哪一条条目」，供「我要了解 X 功能」时一步定位。

**定位与边界**：本条只做**映射与导航**，不复述各域的业务逻辑。各域的业务逻辑、架构、规则在
对应的领域条目里；本条是它们的**索引层**。

---

## 1. 三个事实源

| 事实源 | 位置 | 权威性 | 规模（2026-12-17 实测） |
|---|---|---|---|
| 菜单分区与叶码 | `backend/scripts/seed_menu_config.py` | **前端功能树 SSOT**（菜单存 DB，不是代码里的静态路由表） | 13 分区 + 68 叶 = 81 行；7 个叶默认 `visible=False` |
| 后端路由挂载 | `backend/app/main.py`（`include_router`） | 后端对外 API 清单 | **79 个挂载点** |
| 前端页面与路由 | `frontend/src/App.tsx` + `frontend/src/pages/` | 前端可交互面 | 83 处 `path=` 路由；109 个页面文件（77 顶层 + 32 子目录） |

后端端点总量：**77 个 API 模块 / 451 个端点**。

### ⚠️ 事实源之间的三处不一致（不要假设它们同步）

1. **菜单 ≠ 路由**。前端有 83 处路由，菜单只有 68 叶。
   - 菜单**没有**的页面（如 `/agent-orchestrations`、`/agent-tasks`、`/research/:id`、
     `/research/history`、`/research/:id/report`、`/documents/workbook-review/:catalogId`、
     `/data-quality/reports/*`）只能**直达 URL** 访问。
   - 菜单**有**的页面不一定有独立路由实现：`/data-quality/generate` 与 `/data-quality/reports`
     是 `<Navigate replace>` 到 `/data-quality?tab=...`（`frontend/src/App.tsx:135,138`）。
2. **菜单 seed 的 docstring 已漂移**。`backend/scripts/seed_menu_config.py:153` 写
   「幂等 upsert 9 个一级类 + 60 个叶子项。返回总行数（69）」，但实际数据是
   **13 个一级类 + 68 个叶子项 = 81 行**（`seed_menu_config.py:49-146`）。
   **以数据为准，不要引用那个 docstring。**
3. **后端模块 ≠ 菜单分区**。79 个挂载点里很多没有对应菜单入口（如 `id_mapping`、
   `evidences`、`term_dictionary`、`workbook_review`、`graph_traversal`、`kpi_diagnose`），
   它们是**被其它功能内部调用**的能力。

---

## 2. 菜单 → 功能 → 条目 主表

> `叶码` = `menu_config.code`（权限授权与收藏哨兵都以此为键，见 [[admin-console-observability]]）。

### 2.1 `section.aiAgent` — SI智脑

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.chat` | `/chat` | `ChatPage.tsx` | `/api/v1/chat` | [[ai-chat-flow]] |
| `item.home` | `/home` | `HomeDashboardPage.tsx` | `/api/v1/home` | [[home-dashboard]] |

### 2.2 `section.analytics` — 智能分析（整区默认隐藏）

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.supplier360` | `/supplier-360` | `Supplier360Page.tsx` | `/api/v1/supplier-360` | [[business-domain]] |
| `item.supplierRisk` | `/supplier-risk` | `SupplierRiskPage.tsx` | `/api/v1/supplier-risk` | [[business-domain]] |
| `item.reports` | `/reports` | `ReportsPage.tsx` | `/api/v1/reports` | [[business-domain]] |
| `item.adminFeatureRules` | `/admin/feature-rules` | `AdminFeatureRulesPage.tsx` | `/api/v1/feature-rules` | [[feature-catalog-rules]] |

### 2.3 `section.enterpriseWiki` — 企业 Wiki（13 叶）

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.documents` | `/documents` | `DocumentsPage.tsx` | `/api/v1/documents` | [[document-center]] |
| `item.wikiChat` | `/wiki-chat` | `WikiChatPage.tsx` | `/api/v1/semantic/knowledge` | [[wiki-chat-retrieval-eval]] |
| `item.wikiPages` | `/admin/wiki-pages` | `AdminWikiPagesPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiCategories` | `/admin/wiki-categories` | `AdminWikiCategoriesPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiImport` | `/admin/wiki-import` | `AdminWikiImportPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiLinks` | `/admin/wiki-links` | `WikiLinksPage.tsx` | `/api/v1/admin/wiki-links` | [[wiki-management]] |
| `item.wikiGraph` | `/admin/wiki-graph` | `AdminWikiGraphPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiConflicts` ⓘ | `/admin/wiki-conflicts` | `AdminWikiConflictsPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiSuggestions` ⓘ | `/admin/wiki-suggestions` | `AdminWikiSuggestionsPage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.wikiCoverage` ⓘ | `/admin/wiki-coverage` | `AdminWikiCoveragePage.tsx` | `/api/v1/wiki` | [[wiki-management]] |
| `item.retrievalEval` | `/retrieval-evals` | `RetrievalEvalPage.tsx` | `/api/v1/retrieval-evals` | [[wiki-chat-retrieval-eval]] |
| `item.contractClauses` | `/contract-clauses` | `ContractClauseReviewPage.tsx` | `/api/v1` | [[document-review]] |
| `item.opsDashboard` | `/ops-dashboard` | `OpsDashboardPage.tsx` | `/api/v1` | [[admin-console-observability]] |

ⓘ = seed 里 `visible=False`（用户手动关掉），路由仍可直达。

### 2.4 `section.research` — 研究

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.researchSession` | `/research` | `ResearchListPage.tsx` | `/api/v1/research` | [[research-workspace]] |
| `item.researchCompare` | `/research/compare` | `ResearchComparePage.tsx` | `/api/v1/research` | [[research-workspace]] |

### 2.5 `section.procurement` — 采购

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.procurementCopilot` | `/procurement/copilot` | `ProcurementCopilotPage.tsx` | `/api/v1/procurement` | [[procurement-copilot]] |
| `item.procurementRfq` ⓘ | `/procurement/rfq` | `ProcurementRfqPage.tsx` | `/api/v1/procurement/rfqs` | [[procurement-rfq]] |
| `item.procurementBindings` ⓘ | `/procurement/bindings` | `ProcurementBindingsPage.tsx` | `/api/v1` | [[procurement-bindings]] |
| `item.procurementKnowledge` ⓘ | `/procurement/knowledge` | `ProcurementKnowledgePage.tsx` | `/api/v1/procurement/knowledge` | [[procurement-knowledge]] |
| `item.procurementAgents` | `/procurement/agents` | `ProcurementAgentCatalogPage.tsx` | `/api/v1/procurement` | [[agent-platform]] · [[procurement-copilot]] |
| `item.procurementPendingDelivery` | `/procurement/pending-delivery` | `ProcurementPendingDeliveryPage.tsx` | `/api/v1/procurement` | [[procurement-chase-delivery]] |
| `item.procurementChase` | `/procurement/chase` | `ProcurementChasePage.tsx` | `/api/v1/procurement/chase` | [[procurement-chase-delivery]] |

### 2.6 `section.bizConfig` — 本体配置

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.kpiCatalog` | `/kpi-catalog` | `KpiCatalogPage.tsx` | `/api/v1/kpi-catalog` | [[kpi-catalog-governance]] |
| `item.kpiGovernance` | `/kpi-governance` | `KpiGovernancePage.tsx` | `/api/v1/admin/kpi` | [[kpi-catalog-governance]] |
| `item.features` | `/features` | `FeatureCatalogPage.tsx` | `/api/v1/features` | [[feature-catalog-rules]] |
| `item.businessObjects` | `/business-objects` | `BusinessObjectPage.tsx` | `/api/v1` | [[business-object-workbench]] |
| `item.objectWorkbench` | `/object-workbench` | `ObjectWorkbenchListPage.tsx` | `/api/v1` | [[business-object-workbench]] |

### 2.7 `ontologycon` — 本体治理

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.ontology` | `/ontology` | `OntologyPage.tsx` | `/api/v1` | [[ontology-model]] |
| `item.ontologyProperties` | `/ontology-properties` | `OntologyPropertyAdminPage.tsx` | `/api/v1` | [[ontology-model]] |
| `item.semanticRelease` | `/semantic-release` | `SemanticReleasePage.tsx` | `/api/v1/semantic/releases` | [[semantic-release]] |
| `item.discoveryReview` | `/discovery-review` | `OntologyDiscoveryPage.tsx` | `/api/v1/ontology-discovery` | [[ontology-discovery]] |

### 2.8 `serviceconfig` — 数据治理

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.dataQuality` | `/data-quality` | `DataQualityPage.tsx` | `/api/v1/data-quality/rules` | [[data-quality]] |
| `item.dataQualityRuleParams` | `/data-quality/rule-params` | `DataQualityRuleParamsPage.tsx` | `/api/v1` | [[data-quality]] |
| `item.dataQualityReport` | `/data-quality/reports` | `DataQualityReportListPage.tsx` | `/api/v1/data-quality/reports` | [[data-quality]] |
| `item.dataQualityGenerate` | `/data-quality/generate` | `DataQualityRuleGeneratePage.tsx` | `/api/v1/data-quality/rules/generate` | [[data-quality]] |
| `item.lineage` | `/lineage` | `LineagePage.tsx` | `/api/v1/lineage/edges` | [[data-lineage]] |
| `item.dataDomains` | `/data-domains` | `DataDomainPage.tsx` | `/api/v1/data-domains` | [[data-domain-dictionary]] |
| `item.entityMapping` | `/entity-mapping` | `EntityMappingPage.tsx` | `/api/v1/entity-mappings` | [[data-domain-dictionary]] |

### 2.9 `sectionprocess` — 流程管理

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.workflowInstances` | `/workflow` | `WorkflowInstancesPage.tsx` | `/api/v1/workflow` | [[workflow-engine]] |
| `item.workflowApprovals` | `/workflow/approvals` | `WorkflowApprovalsPage.tsx` | `/api/v1/workflow` | [[workflow-engine]] |
| `item.workflowDefinitions` | `/workflow/definitions` | `WorkflowDefinitionsPage.tsx` | `/api/v1/workflow` | [[workflow-engine]] |

### 2.10 `agentmg` — Agent 管理

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.agents` | `/agents` | `AgentRegistryPage.tsx` | `/api/v1/agents` | [[agent-platform]] |
| `item.agentRuntime` | `/agents/run` | `AgentRuntimePage.tsx` | `/api/v1/agents` | [[agent-platform]] |

### 2.11 `section.foundation` — 业务基础信息

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.datasource` | `/datasource` | `DatasourcePage.tsx` | `/api/v1/datasources` | [[datasource-local-import]] |
| `item.localImport` | `/local-import` | `LocalImportInitPage.tsx` | `/api/v1/datasources` | [[datasource-local-import]] |
| `item.dictionaryConfig` | `/dictionaries` | `DictionaryConfigPage.tsx` | `/api/v1/dictionaries` | [[data-domain-dictionary]] |
| `item.documentRelationReview` | `/admin/document-relations-review` | `DocumentRelationReviewPage.tsx` | `/api/v1` | [[document-review]] |
| `item.usage` | `/usage` | `UsagePage.tsx` | Token 用量查询 | [[model-embedding-governance]] |
| `item.graph` | `/graph` | `Neo4jGraphPage.tsx` | `/api/v1/system` + `/api/v1/graph` | [[platform-storage-layers]] |
| `item.vectors` | `/vectors` | `MilvusVectorsPage.tsx` | `/api/v1/system` | [[platform-storage-layers]] |

### 2.12 `section.auditSecurity` — 审计安全

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.adminAudit` | `/admin/audit` | `AdminAuditPage.tsx` | `/api/v1/audit` | [[audit-log-system]] |

### 2.13 `section.systemConfig` — 系统管理

| 叶码 | 路径 | 前端页面 | 后端前缀 | 领域条目 |
|---|---|---|---|---|
| `item.models` | `/models` | `ModelConfigPage.tsx` | `/api/v1/models` | [[model-embedding-governance]] |
| `item.embeddings` | `/embeddings` | `EmbeddingProvidersPage.tsx` | `/api/v1/embedding-providers` | [[model-embedding-governance]] |
| `item.status` | `/status` | `ServiceStatusPage.tsx` | `/api/v1/system` | [[admin-console-observability]] |
| `item.adminUsers` | `/admin/users` | `AdminUsersPage.tsx` | `/api/v1/users` | [[identity-rbac]] |
| `item.adminRoles` | `/admin/roles` | `AdminRolesPage.tsx` | `/api/v1/roles` | [[identity-rbac]] |
| `item.adminOrganizations` | `/admin/organizations` | `AdminOrganizationsPage.tsx` | `/api/v1/organizations` | [[identity-rbac]] |
| `item.adminMenus` | `/admin/menus` | `AdminMenusPage.tsx` | `/api/v1/menu-config` | [[admin-console-observability]] |
| `item.adminSystemConfig` | `/admin/system-config` | `AdminSystemConfigPage.tsx` | `/api/v1/admin/system-config` | [[admin-console-observability]] |
| `item.adminTools` | `/admin/tools` | `AdminToolsPage.tsx` | 运维工具集合 | [[admin-console-observability]] |
| `item.profile` | `/profile` | `ProfilePage.tsx` | `/api/v1/users` · `/api/v1/auth` | [[identity-rbac]] |
| `item.changePassword` ⓘ | `/change-password` | `ChangePasswordPage.tsx` | `/api/v1/auth` | [[identity-rbac]] |

---

## 3. 后端 79 个挂载点全景

> 挂载点 = `app.include_router(...)`。`ⓘ` = 该 router 自带 `APIRouter(prefix=...)`，`main.py` 侧不再加前缀。

### 3.1 AI 与问答

| 挂载点 | 模块 | 端点数 | 备注 |
|---|---|---|---|
| `/api/v1/chat` | `chat` | 4 | SI智脑对话入口 |
| `/api/v1/sessions` | `session` | 10 | 会话 |
| `/api/v1/messages` | `messages` | 2 | 消息 |
| `/api/v1` | `evidences` | 2 | 证据（被引用链使用） |
| `/api/v1/semantic/knowledge` | `knowledge_facade` | 1 | 知识 Facade 统一入口（Wiki Chat） |
| `/api/v1/research` | `research` | 10 | 研究 |
| `/api/v1/retrieval-evals` | `retrieval_eval` | 2 | A5 检索评估 |

### 3.2 Agent

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/agents` | `agents` | 13 |
| `/api/v1/agents` | `agent_runtime` | 1 |
| `/api/v1/agent-tools` ⓘ | `agent_tools` | 4 |
| `/api/v1/agent-orchestrations` | `agent_orchestrations` | 4 |
| `/api/v1/agent-runs` | `agent_runs` | 4 |

### 3.3 本体与语义

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1` | `ontology` | **37**（单体量最大） |
| `/api/v1` | `business_object` | 3 |
| `/api/v1` | `object_workbench` | 6 |
| `/api/v1/ontology-discovery` | `ontology_discovery` | 23 |
| `/api/v1/semantic/releases` | `semantic_releases` | 7 |
| `/api/v1/admin/kpi` ⓘ | `kpi_diagnose` | 2 |
| `/api/v1/kpi-catalog` | `kpi_catalog` | 10 |

### 3.4 知识与文档

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1` | `wiki` | **43**（单体量最大） |
| `/api/v1` | `wiki_import` | 7 |
| `/api/v1` | `wiki_graph` | 8 |
| `/api/v1` | `wiki_compile` | 6 |
| `/api/v1/admin/wiki-links` ⓘ | `admin_wiki_links` | 3 |
| `/api/v1/documents` | `documents` | 20 |
| `/api/v1/documents` | `document_jobs` | 3 |
| `/api/v1/documents` | `document_versions` | 5 |
| `/api/v1/documents` | `workbook_review` | 4 |
| `/api/v1` | `document_artifacts` | 2 |
| `/api/v1` | `document_relations_review` | 2 |
| `/api/v1` | `contract_clauses` | 1 |
| `/api/v1` | `id_mapping` | 3 |

### 3.5 数据治理

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/data-quality/rules` | `data_quality` | 8 |
| `/api/v1/data-quality/scores` | `data_quality`（子 router） | — |
| `/api/v1` | `data_quality_rule_params` | 4 |
| `/api/v1/data-quality/rules/generate` | `data_quality_generate` | 4 |
| `/api/v1/data-quality/reports` | `evaluation_report` | 15 |
| `/api/v1/data-quality/reports` | `evaluation_report_share_resolve` | 1 |
| `/api/v1/lineage/edges` | `data_lineage` | 4 |
| `/api/v1/data-domains` | `data_domains` | 3 |
| `/api/v1/entity-mappings` | `entity_mapping` | 5 |
| `/api/v1/dictionaries` | `dictionaries` | 4 |
| `/api/v1` | `term_dictionary` | 1 |
| `/api/v1/features` | `features` | 8 |
| `/api/v1/feature-rules` ⓘ | `feature_rules` | 5 |

### 3.6 采购域

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/procurement` | `procurement_copilot` | 6 |
| `/api/v1/procurement` | `procurement_agents` | 1 |
| `/api/v1/procurement` | `procurement_analytics` | 4 |
| `/api/v1/procurement/rfqs` | `procurement_rfqs` | 9 |
| `/api/v1/procurement/chase` | `procurement_chase` | 9 |
| `/api/v1/procurement/knowledge` | `procurement_knowledge` | 1 |
| `/api/v1/procurement/knowledge` | `procurement_knowledge_entities` | 1 |
| `/api/v1/procurement/knowledge` | `procurement_knowledge_graph` | 1 |
| `/api/v1/procurement/knowledge` | `procurement_knowledge_documents` | 1 |
| `/api/v1` | `procurement_bindings` | 8 |

### 3.7 流程与治理

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/workflow` | `workflow` | 14 |
| `/api/v1/audit` | `audit` | 4 |
| `/api/v1/system` | `system` | 1 |
| `/api/v1/system` | `graph` | 2 |
| `/api/v1/system` | `vectors` | 2 |
| `/api/v1/graph` | `graph_traversal` | 1 |

### 3.8 身份与配置

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/auth` | `auth` | 4（**挂载两次**，见 §5.1） |
| `/api/v1/users` ⓘ | `users` | 10 |
| `/api/v1/roles` ⓘ | `roles` | 5 |
| `/api/v1/organizations` ⓘ | `organizations` | 6 |
| `/api/v1/data-permissions` ⓘ | `data_permission` | 6 |
| `/api/v1/menu-config` | `menu_config` | 4 |
| `/api/v1/admin/system-config` | `system_config` | 2 |
| `/api/v1/models` | `model_config` | 3 |
| `/api/v1/embedding-providers` | `embedding_provider` | 5 |
| `/api/v1` | `branding` | 1（**公开无鉴权**） |

### 3.9 数据源与分析

| 挂载点 | 模块 | 端点数 |
|---|---|---|
| `/api/v1/datasources` | `datasource` | 12 |
| `/api/v1/datasources` | `local_import` | 2 |
| `/api/v1/supplier-360` | `supplier_360` | 1 |
| `/api/v1/supplier-risk` | `supplier_risk` | 1 |
| `/api/v1` | `reports` | 4 |
| `/api/v1` | `ops_dashboard` | 1 |
| `/api/v1/home` | `home` | 4 |

---

## 4. 端点密度分布（判断复杂度用）

| 排名 | 模块 | 端点数 | 说明 |
|---|---|---|---|
| 1 | `wiki` | 43 | 企业 Wiki 全功能面（页面/分类/导入/冲突/建议/覆盖度） |
| 2 | `ontology` | 37 | 本体类/属性/关系/版本/继承 |
| 3 | `ontology_discovery` | 23 | AI 本体发现流水线 |
| 4 | `documents` | 20 | 文档 CRUD/上传/检索 |
| 5 | `evaluation_report` | 15 | 数据质量报告 |
| 6 | `workflow` | 14 | 工作流定义/实例/审批 |
| 7 | `agents` | 13 | Agent 注册表 |
| 8 | `datasource` | 12 | 数据源接入 |

**长尾**：51 个模块端点数 ≤ 5。改一个功能前，先确认它属于「大模块」还是「长尾」——
大模块（`wiki`/`ontology`/`ontology_discovery`）改动面广，回归成本高。

---

## 5. 跨切面规则（影响所有域）

### 5.1 ⚠️ `auth` router 被挂载了两次

`backend/app/main.py:949` 与 `backend/app/main.py:962-964` 挂的是**同一个** `app.api.v1.auth.router`
（该模块只定义了一个 router，4 个端点：`login` / `me` / `logout` / `password-policy`）。

- 第一次挂载**带** `rateLimitDep`；第二次挂载**不带任何依赖**。
- Starlette 按注册顺序匹配、**首个命中即返回** ⇒ 第二次挂载的路由**永远不可达**。
- 净效果：auth 端点**实际上**受 rateLimit 约束（第一次挂载生效），但这是**顺序的巧合**——
  若有人删掉第一次挂载，auth 会静默失去限流而没有任何测试报警。
- 同时会向 OpenAPI 注册**重复 operation id**（`login_api_v1_auth_login_post` 出现两次）。

**结论**：不要把「auth 无 `rateLimitDep`」当成现状；也不要依赖当前顺序。

### 5.2 菜单是 DB 数据，不是代码常量

- 菜单树存在 `menu_config` 表，前端启动时拉 `/api/v1/menu-config` 渲染（见 [[frontend]]）。
- **seed 只在「行不存在」时写入默认**；已存在的行**完全交给菜单管理 UI 维护**
  （`backend/scripts/seed_menu_config.py` 文件头「UI 优先策略」）。
  ⇒ **改 seed 不会覆盖用户在 UI 里改过的菜单**，这既是特性也是坑。
- **菜单行禁删**：删除叶子项会 FK 级联清掉 `permission_grant`（= 删用户授权数据）。
  `menu_config_service.py:408-420` 有 section 含子项 ⇒ 409 的守卫，但**叶子删除仍会级联**。
  ⇒ 清理菜单必须走「恢复脚本」而不是直接删（见 [[admin-console-observability]]）。

### 5.3 新增路由的三处登记

| 登记点 | 文件 | 漏了会怎样 |
|---|---|---|
| 路由挂载 | `backend/app/main.py` | 404 |
| 鉴权依赖 | `include_router(..., dependencies=[mustChangePasswordGuard, rateLimitDep, getDataAccessScope])` | 守卫测试红（`backend/app/tests/integration/test_route_auth_guard.py`） |
| 测试应用 | `backend/app/tests/_testapp.py` | 测试环境 404 / 假绿 |

### 5.4 公开端点白名单（无鉴权）

| 端点 | 原因 |
|---|---|
| `GET /api/v1/branding` | 登录页要显示系统名/标题，用户未登录 |
| `/api/v1/auth/{login,me,logout,password-policy}` | 登录流程本身 |
| `GET /api/v1/data-quality/reports/share/{token}` | 报告公开分享（**自带 token 解析**，见 [[data-quality]]） |

⚠️ branding 端点**只返回 4 个短字符串**（产品命名），不含租户/用户/业务数据；
改配置的**写**入口仍是 admin-only 的 `PUT /api/v1/admin/system-config/{key}`。

### 5.5 全局请求依赖（除 §5.4 白名单外）

绝大多数挂载点带三个依赖：`mustChangePasswordGuard`（强制改密）、`rateLimitDep`（限流）、
`getDataAccessScope`（数据可见范围）。**新增路由必须显式带上**，否则守卫测试会红。

---

## 6. 按需求类型的导航

| 我想了解… | 先读 | 再读 |
|---|---|---|
| 用户问一句话，系统做了什么 | [[ai-chat-flow]] | [[chat-service-capabilities]] · [[nl2sql-engine]] |
| 答案的图表怎么来的 | [[chart-rendering]] | [[ai-chat-flow]] |
| 模型怎么选、Token 花了多少 | [[model-embedding-governance]] | [[model-router]] |
| Agent 能做什么、工具怎么加 | [[agent-platform]] | [[agent-loop]] · [[agent-tool-maintenance]] |
| 文档上传后发生了什么 | [[document-pipeline]] | [[document-center]] |
| 知识条目怎么进、怎么查 | [[wiki-management]] · [[wiki-chat-retrieval-eval]] | [[wiki-ontology-link]] |
| 指标口径以谁为准 | [[kpi-catalog-governance]] | [[kpi-metric-technical-form]] · [[metric-pipeline]] |
| 采购业务（询价/催货/到货） | [[procurement-copilot]] · [[procurement-chase-delivery]] | [[procurement-rfq]] · [[business-domain]] |
| 数据质量规则与报告 | [[data-quality]] | [[data-lineage]] |
| 谁能看什么 | [[identity-rbac]] | [[data-permission]] · [[audit-log-system]] |
| 本体怎么建模 | [[ontology-model]] | [[business-object-workbench]] · [[data-model]] |
| 接入一个业务库 | [[datasource-local-import]] | [[operations-runbook]] |
| 上线、发版、回滚 | [[operations-runbook]] | [[admin-console-observability]] |
| 运行时状态、为什么慢 | [[admin-console-observability]] | [[model-embedding-governance]] · [[operations-runbook]] |

---

## 7. 维护规则

1. **新增功能时同步本条**：菜单叶 + 前端路由 + 后端挂载点，三处一起加，否则映射表会漂。
2. **本条只放映射，不放业务逻辑**。业务逻辑进对应领域条目，本条链接过去。
3. **计数（13/68/79/451）是 2026-12-17 的快照**，变更后请更新并标注日期。
4. **不要引用 `seed_menu_config.py:153` 的 docstring 数字**（已漂移，见 §1）。

---

## 相关条目

- [[architecture]] — 系统架构与分层
- [[frontend]] — 前端架构、菜单渲染与兜底
- [[api-reference]] — API 契约总表
- [[data-model]] — 元数据与本体模型
- [[operations-runbook]] — 发版 / 监控 / 备份 / 恢复
- [[home-dashboard]] — 默认首页 7 块口径
- [[audit-log-system]] — 审计日志
- [[identity-rbac]] — 身份与授权
- [[admin-console-observability]] — 管理台与可观测性
