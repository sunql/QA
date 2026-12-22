# INT-01 消费者清单（原有计算路径与默认开关）

> 基于 `00fd8735` 源码静态核对 + 本包隔离环境实测（非生产配置实测）。"默认开关"列以代码默认值为准。

| # | 入口 | 现有计算路径（调用链） | 数据来源 | 默认开关 | 统一服务入口 id | 本包状态 |
|---|---|---|---|---|---|---|
| 1 | 工作台 · 指标汇总（ONT-04） `GET /api/v1/object-knowledge/workbench/{code}/metrics/{metricCode}` | `api/v1/object_knowledge.getObjectMetricExplanation` → `services/object_metric_service.explainMetric` →（可选 C4 语义层 `object_metric_c4.consumeMetricC4`，受 `ENABLE_SEMANTIC_QUERY`）+ `object_instance_query.buildControlledSummarySql / buildControlledExcludedSql` | 元数据库 + 业务源只读（THBI 绑定） | 路由 `ENABLE_OBJECT_KNOWLEDGE=false`；统一入口 `UNIFIED_SEMANTIC_QUERY_ENTRIES=""`；C4 语义层 `ENABLE_SEMANTIC_QUERY=false` | `workbench_summary` | **已接线（开关默认关）**：`UNIFIED_SEMANTIC_QUERY_ENTRIES` 含该 id 时走 `runUnifiedQuery(kind="metric")`；否则旧路径逐字段不变 |
| 2 | 工作台 · 实例下钻（ONT-04） `GET /api/v1/object-knowledge/workbench/{code}/instances` | `api/v1/object_knowledge.getObjectInstances` → `services/object_instance_service.listInstances` → `object_instance_query` 受控 SQL（组织/关闭行/净收货冲销/单位/异常行） | 同上 | 路由 `ENABLE_OBJECT_KNOWLEDGE=false`；统一入口默认空 | `workbench_drilldown` | **已接线（开关默认关）**：开启时走 `runUnifiedQuery(kind="instances", withLines=True)`；加性字段 `semanticVersion`/`semanticReleaseId`/`queryHash` |
| 3 | 采购 · 待到货只读面 `GET /api/v1/procurement/.../pending-delivery/{summary,lines,sites}`（`procurement_analytics.py`） | `procurement_analytics` → `agent_tools_procurement.pendingDeliveryHandler` → `services/pending_delivery_query`（汇总/明细/行装配）+ `pending_delivery_sql.py`、`procurement_query_utils.py`、`pending_delivery_args.py` | 业务源只读（THBI） | 工具/路由既有开关；统一入口默认空 | `procurement_pending` | **未接线**（占位）：仍走既有采购 SQL；与 ONT-04 受控 SQL 口径部分重叠但实现独立 |
| 4 | 问答 / Chat 工具取数（工具 `pending_delivery_query` 等） | `services/agent_tools.py` 注册 → `agent_tools_procurement.pendingDeliveryHandler` → `pending_delivery_query`；采购催交查询 `procurement_chase_lookup` 同管线 | THBI 只读 + 文档检索 | `ENABLE_AGENT_ORCHESTRATION` / 工具配置；统一入口默认空 | `chat` | **未接线**（占位）：待 A 线 INT-04 / CHAT-01 适配，禁止页面/工具另写统计口径 |
| 5 | AI 应用查询引擎 | `services/ai_application_query.evaluateApplicationQuery`：`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE` 读取 `ai_application_dataset_row`（按 `dataset_key` + 授权组织） | 应用数据集表 `ai_application_dataset_row` | `ENABLE_AI_APPLICATIONS=false`；统一入口默认空 | `ai_application` | **未接线**（占位）：仍读既有数据集行；需先由统一服务产出/回填数据集（交 A 线 INT-04） |
| 6 | 开放 REST / MCP 外部接口 | `api/v1/open_api.py`（`open_api_adapter` / `open_api_delegation` / `open_api_registry`）+ `services/mcp_server.py`（`/mcp` 挂载 + `McpAuthMiddleware`）+ `mcp_external_guard` | 受托只读执行端口 | 外部授权由 D 线（`INT-05`）负责；统一入口默认空 | `external_rest` | **未接线**（占位）：按总控经 D 线消费同一服务，外部真实调用由 INT-05 验收 |
| 7 | 采购催交查询辅助 | `services/procurement_chase_lookup` → `pending_delivery_query` 同款管线 | THBI 只读 | 既有 | （归 `procurement_pending`） | **未接线**：只读红线不变 |

## 默认开关与回退粒度

- **总开关（逐入口）**：`UNIFIED_SEMANTIC_QUERY_ENTRIES`（默认空字符串）。空 ⇒ 所有入口走旧路径；逗号列表逐入口启用；移除某 id ⇒ 该入口单独回退。
- **路由开关**：`ENABLE_OBJECT_KNOWLEDGE`（默认 `false`）控制 ONT-04 工作台路由是否存在；本包不改变其默认值。
- **C4 编译开关**：`ENABLE_SEMANTIC_QUERY`（默认 `false`）控制 `/api/v1/semantic/query/plan` 与指标语义层；本包不改变其默认值。
- **应用开关**：`ENABLE_AI_APPLICATIONS`（默认 `false`）未变。

## 尚未接线原因（如实登记）

- 本包按总控优先做 ONT-04 汇总 / 下钻两入口与统一契约（最高优先阻塞下游）。
- 采购 / Chat / AI 应用 / 外部接口需各自的适配层与回归测试，留待后续 B 线批次与 A/D 联调；契约已冻结（`deliverables/c4-contract.md`），下游可按契约预对接。
