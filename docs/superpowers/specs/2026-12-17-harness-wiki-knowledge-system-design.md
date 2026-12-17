# Harness Wiki 知识体系补全设计（V1.0）

- 日期：2026-12-17
- 目标：把 QA System 的**前后端功能清单**逐个分析后，写入 `Harness/wiki/`，形成覆盖全系统的知识体系
- 状态：已批准（用户 2026-12-17 确认「可以」）

## 1. 背景与依据

本仓库没有一份叫「前后端功能清单」的文档。可用作事实源的是三处：

| 事实源 | 位置 | 权威性 |
|---|---|---|
| 菜单分区与叶码 | `backend/scripts/seed_menu_config.py` | **前端功能树的 SSOT**（13 分区 / ~55 叶） |
| 后端路由挂载 | `backend/app/main.py`（`include_router`） | 后端对外 API 清单（~75 个子路由） |
| 前端页面与路由 | `frontend/src/pages/`（~85 页）+ `frontend/src/App.tsx` | 前端可交互面 |

既有 `Harness/wiki/` 31 条覆盖 chat / nl2sql / document-pipeline / data-model / architecture 等主干，
但**采购域、数据质量、工作流、RBAC、文档管理、Wiki 管理、语义发布、检索评估、研究线**等大面积缺位。

## 2. 范围决策（用户已确认）

| 决策项 | 结论 |
|---|---|
| 清单来源 | 从代码库反推（读实现，不照抄过期盘点表） |
| 条目粒度 | 按业务域拆 ~25–30 条 |
| 既有 31 条 | **保留不动**，只被新条目链接 |
| 索引 | 更新 `Harness/agents/owner.md` + 新增 `Harness/wiki/README.md` 总索引 |

## 3. 产出物

1. `Harness/wiki/` 新增 **27 条**条目（其中 1 条为功能全景映射，由协调者最后写）
2. `Harness/wiki/README.md` — 全量索引（既有 31 + 新增 27），按业务域分组
3. `Harness/agents/owner.md` — Wiki 索引段补入新条目

## 4. 条目清单

| # | 文件名 | 定位 | 覆盖前端页 | 主要后端 |
|---|---|---|---|---|
| 1 | `system-capability-map.md` | 全景映射（菜单码→页面→API→service→表） | 全量 | `main.py` / `seed_menu_config.py` |
| 2 | `ai-chat-flow.md` | SI智脑端到端问答主流程 | ChatPage | `chat.py` `messages.py` `session.py` |
| 3 | `agent-platform.md` | Agent 注册/工具/运行时/编排/任务 | Agent*Page | `agents.py` `agent_tools.py` `agent_runtime.py` `agent_orchestrations.py` `agent_runs.py` |
| 4 | `model-embedding-governance.md` | 模型配置/路由/嵌入/Token 计量 | ModelConfig EmbeddingProviders Usage | `model_config.py` `embedding_provider.py` |
| 5 | `procurement-copilot.md` | 采购 Copilot（场景/槽位/工具） | ProcurementCopilot | `procurement_copilot.py` |
| 6 | `procurement-rfq.md` | 询价草稿 | ProcurementRfq | `procurement_rfqs.py` |
| 7 | `procurement-knowledge.md` | 采购知识检索/文档/实体/图谱 | ProcurementKnowledge | `procurement_knowledge*.py` |
| 8 | `procurement-chase-delivery.md` | 催货单 + 到货跟踪/待交付 | Chase PendingDelivery | `procurement_chase.py` `procurement_analytics.py` |
| 9 | `procurement-bindings.md` | 采购源绑定（M1-1.1） | ProcurementBindings | `procurement_bindings.py` |
| 10 | `data-quality.md` | 数据质量规则/参数/生成/报告 | DataQuality*（8 页） | `data_quality*.py` |
| 11 | `data-lineage.md` | 数据血缘 | Lineage | `data_lineage.py` |
| 12 | `data-domain-dictionary.md` | 数据域/编码映射/字典/术语 | DataDomains EntityMapping Dictionary | `data_domains.py` `entity_mapping.py` `dictionaries.py` `term_dictionary.py` |
| 13 | `datasource-local-import.md` | 数据源接入 + 本地导入 | Datasource LocalImport | `datasource.py` `local_import.py` |
| 14 | `ontology-model.md` | 本体模型（类/属性/关系/版本/图/向量） | Ontology OntologyProperties | `ontology.py` |
| 15 | `business-object-workbench.md` | 业务对象 + 对象工作台 | BusinessObject ObjectWorkbench | `business_object.py` `object_workbench.py` |
| 16 | `feature-catalog-rules.md` | Feature 目录 + Feature 规则 | FeatureCatalog AdminFeatureRules | `features.py` `feature_rules.py` |
| 17 | `semantic-release.md` | 语义发布（Manifest/校验/版本） | SemanticRelease | `semantic_releases.py` |
| 18 | `kpi-catalog-governance.md` | KPI 目录 + 治理 + 诊断 | KpiCatalog KpiGovernance | `kpi_catalog.py` `kpi_diagnose.py` |
| 19 | `document-center.md` | 文档中心（列表/版本/预览/产物） | Documents DocumentPreview | `documents.py` `document_versions.py` `document_artifacts.py` `document_jobs.py` |
| 20 | `wiki-management.md` | 企业 Wiki 管理（分类/条目/导入/冲突/建议/覆盖度/链接/图谱） | AdminWiki* | `wiki_import.py` `wiki_graph.py` `wiki_compile.py` `admin_wiki_links.py` |
| 21 | `wiki-chat-retrieval-eval.md` | Wiki Chat + 检索评估（A5） | WikiChat RetrievalEval | `knowledge_facade.py` `retrieval_eval.py` |
| 22 | `document-review.md` | 合同条款复核 + 文档关联复核 | ContractClauseReview DocumentRelationReview | `contract_clauses.py` `document_relations_review.py` |
| 23 | `research-workspace.md` | 研究会话/任务/对比/报告 | research/*（5 页） | `research.py` |
| 24 | `workflow-engine.md` | 工作流定义/实例/审批 | Workflow*（3 页） | workflow 相关 service |
| 25 | `identity-rbac.md` | 用户/角色/组织/数据权限/菜单授权 | Admin{Users,Roles,Organizations} | `users.py` `roles.py` `organizations.py` `rbac_grant.py` `data_permission.py` |
| 26 | `admin-console-observability.md` | 菜单/系统配置/审计/运行看板/路由指标/服务状态 | Admin{Menus,SystemConfig,Audit} OpsDashboard RoutingMetrics ServiceStatus | `menu_config.py` `system_config.py` `audit.py` `ops_dashboard.py` |
| 27 | `platform-storage-layers.md` | Neo4j / Milvus / 图谱浏览 / 向量管理 | Neo4jGraph MilvusVectors Graph Vectors | `graph.py` `vectors.py` |

## 5. 条目骨架（强制）

```markdown
---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/<x>.py
  - backend/app/services/<y>.py
  - frontend/src/pages/<Z>.tsx
tags: [业务域, <子域>]
---

# <标题>

> 一句话定位（这个域解决什么业务问题、边界在哪）。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |

## 业务逻辑

（核心流程、状态机、口径陷阱。凡是"看起来显然但实际不是"的地方必须写出来。）

## 架构与数据流

（组件链路，画出调用顺序与落点。）

## 接口契约

（关键端点 + 鉴权依赖 + 幂等/错误码。）

## 规则与约束

（硬约束 / 守卫 / 开关 / 阈值 / 灰度 / 已知缺口。）

## 相关条目

- [[既有条目]] — 为什么相关
- [[兄弟新条目]]
- [变更 SSOT](../changes/<x>/summary.md)
```

## 6. 写作纪律（agent 必须遵守）

1. **只写新文件**。禁止修改 `Harness/wiki/` 下任何既有条目，禁止改 `owner.md`（由协调者统一改）。
2. **事实必须可溯源**：关键结论带 `file:line`；读不到就写「待核」并列出应查文件，**禁止编造**。
3. **口径陷阱优先**：本系统最大的知识价值在"实现与直觉不一致"处（假绿、分母口径、fail-open、时区、可见角色）。
4. **链接用 `[[条目名]]`**（不带 `.md`），与既有条目一致；指向 `Harness/changes/` 的用相对路径。
5. **中文撰写**，术语沿用代码原名。
6. **条目长度 150–600 行**，函数/小节聚焦；超长说明该拆。
7. 结尾 `## 相关条目` 必须列出至少 3 条既有条目链接 + 兄弟条目。

## 7. 分工

10 个并行 agent，各写 2–5 条；`system-capability-map.md` 由协调者在全部完成后统一写（需引用全部条目名）。

| 组 | 条目 |
|---|---|
| G1 | #3 #4 |
| G2 | #19 #20 #22 |
| G3 | #21 #23 |
| G4 | #2 #24 |
| G5 | #5 #6 |
| G6 | #7 #8 #9 |
| G7 | #10 #11 #12 |
| G8 | #13 #14 #27 |
| G9 | #15 #16 |
| G10 | #17 #18 #25 #26 |

## 8. 收尾

1. 校验 27 个文件存在、无 `[[死链]]`、frontmatter 完整
2. 更新 `Harness/agents/owner.md` Wiki 索引
3. 新建 `Harness/wiki/README.md` 总索引
4. 提交（commit message 遵循 `docs: ...`）
