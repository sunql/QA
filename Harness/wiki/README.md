# Harness Wiki 总索引

QA System 的知识体系入口。每条条目 = 一个业务域的**功能清单 + 业务逻辑 + 架构 + 接口契约 + 规则与约束**，
事实均从代码反推并带 `file:line` 溯源。

**怎么用**：
- 「我想了解 X 功能」→ 先读 [system-capability-map](system-capability-map.md)（菜单→页面→API→条目的全景映射），再进领域条目。
- `[[条目名]]` 为条目间链接（不带 `.md`）；`Harness/changes/<feature>/summary.md` 是各特性的变更 SSOT。
- 条目骨架（域条目统一结构）：功能清单 / 业务逻辑 / 架构与数据流 / 接口契约 / 规则与约束 / 相关条目。
- 维护规则：新增功能时**同步更新** [system-capability-map](system-capability-map.md) 与本索引。

---

## ① 全景与导航

| 条目 | 定位 |
|---|---|
| [system-capability-map](system-capability-map.md) | **功能清单 SSOT**：菜单分区（13/68）→ 前端路由（83）→ API 挂载（79/451 端点）→ 领域条目 |
| [architecture](architecture.md) | 系统架构与分层、执行漏斗 |
| [api-reference](api-reference.md) | API 契约总表 |
| [data-model](data-model.md) | 元数据与本体模型（entity_mapping SSOT） |
| [frontend](frontend.md) | 前端架构（Vite + React + SSE + 菜单渲染） |
| [frontend-theme](frontend-theme.md) | 主题与 ECharts token 双轨 |
| [config-reference](config-reference.md) | 环境变量 |
| [operations-runbook](operations-runbook.md) | 运维手册（部署/监控/备份/恢复/数据源接入超限） |
| [ai-roadmap](ai-roadmap.md) | AI 路线图 |

## ② AI 问答与 Agent

| 条目 | 定位 |
|---|---|
| [ai-chat-flow](ai-chat-flow.md) | SI智脑端到端问答主流程（步骤级陷阱） |
| [chat-service-assessment](chat-service-assessment.md) | Chat 服务 SSOT 评估 |
| [chat-service-capabilities](chat-service-capabilities.md) | Chat 能力清单 |
| [chat_multi_step_persistence](chat_multi_step_persistence.md) | 多步问答持久化 |
| [nl2sql-engine](nl2sql-engine.md) | NL2SQL Prompt 策略 + SQL Guard（4 层路由） |
| [chart-rendering](chart-rendering.md) | ECharts 生成规则 |
| [agent-platform](agent-platform.md) | Agent 管理域全景（注册/绑定/路径/编排） |
| [agent-runtime](agent-runtime.md) | Agent 运行时总览 |
| [agent-loop](agent-loop.md) | L4 Agent Loop 细节 |
| [agent-tool-maintenance](agent-tool-maintenance.md) | 工具三层注册与维护手册 |
| [model-embedding-governance](model-embedding-governance.md) | 模型配置/路由治理/嵌入/Token 计量 |
| [model-router](model-router.md) | 路由算法与成本模型 |
| [research-workspace](research-workspace.md) | 研究工作台（会话/任务/对比/报告） |
| [research_evidence_contract](research_evidence_contract.md) | 研究证据契约 |
| [research_platform_capabilities](research_platform_capabilities.md) | 研究平台能力 |

## ③ 知识与文档

| 条目 | 定位 |
|---|---|
| [document-pipeline](document-pipeline.md) | 文档解析管线（上传→解析→索引→检索）SSOT |
| [document-center](document-center.md) | 文档中心管理面（列表/版本/预览/产物/删除） |
| [document-review](document-review.md) | 合同条款复核 + 文档关联复核 |
| [wiki-management](wiki-management.md) | 企业 Wiki 管理面（分类/条目/导入/冲突/覆盖度/图谱） |
| [wiki-chat-retrieval-eval](wiki-chat-retrieval-eval.md) | Wiki Chat 知识 Facade + A5 检索评估 |
| [wiki-ontology-link](wiki-ontology-link.md) | wiki ↔ ontology 链接 + NL2SQL 业务规则注入 |
| [ontology-model](ontology-model.md) | 本体模型（类/属性/继承/版本/图与向量） |
| [ontology-discovery](ontology-discovery.md) | AI 本体发现底座 |
| [business-object-workbench](business-object-workbench.md) | 业务对象 + 对象工作台 |
| [data-quality](data-quality.md) | 数据质量（规则/参数/生成/报告/分享） |
| [data-lineage](data-lineage.md) | 数据血缘 |
| [data-domain-dictionary](data-domain-dictionary.md) | 数据域/编码映射/字典/术语 |
| [value-domain-modeling](value-domain-modeling.md) | 值域建模 |
| [datasource-local-import](datasource-local-import.md) | 数据源接入与本地导入 |
| [platform-storage-layers](platform-storage-layers.md) | 存储层（PG / Neo4j / Milvus） |

## ④ 指标与语义发布

| 条目 | 定位 |
|---|---|
| [kpi-catalog-governance](kpi-catalog-governance.md) | KPI 目录 / 治理 / 诊断 |
| [kpi-metric-technical-form](kpi-metric-technical-form.md) | 指标技术形态治理（口径权威链 SSOT） |
| [metric-pipeline](metric-pipeline.md) | 复杂指标管线（CTE 派生 / 冷指标晋升） |
| [semantic-release](semantic-release.md) | 语义发布（Manifest / 校验 / CAS） |
| [feature-catalog-rules](feature-catalog-rules.md) | Feature 目录与规则 |

## ⑤ 采购域

| 条目 | 定位 |
|---|---|
| [procurement-copilot](procurement-copilot.md) | 采购 Copilot（场景/槽位/工具编排） |
| [procurement-rfq](procurement-rfq.md) | 询价草稿 |
| [procurement-knowledge](procurement-knowledge.md) | 采购知识（文档/实体/图谱/检索） |
| [procurement-chase-delivery](procurement-chase-delivery.md) | 催货单 + 到货跟踪（导出三道护栏） |
| [procurement-bindings](procurement-bindings.md) | 采购源绑定 M1-1.1 |
| [business-domain](business-domain.md) | 业务域数据源与对象目录（WMS/SRM/采购域） |
| [supplier-receipt-workflow](supplier-receipt-workflow.md) | 供应商收货工作流 |

## ⑥ 身份、治理与流程

| 条目 | 定位 |
|---|---|
| [identity-rbac](identity-rbac.md) | 身份与权限（用户/角色/组织/菜单授权/表级 ACL） |
| [data-permission](data-permission.md) | 表级数据权限（执行层 ACL SSOT） |
| [audit-log-system](audit-log-system.md) | 审计日志系统 |
| [workflow-engine](workflow-engine.md) | 工作流（定义/实例/审批） |
| [admin-console-observability](admin-console-observability.md) | 管理台与可观测性（菜单/系统配置/看板/指标） |
| [home-dashboard](home-dashboard.md) | 默认首页（7 块口径） |

---

*索引生成于 2026-12-17（知识体系补全批次，58 条）。*
