# B1 · INT-01 统一查询与关联有效时点 · Rollback

## 1. 配置开关回退（推荐；逐入口，无需改代码/无迁移）

| 步骤 | 操作 | 效果 |
|---|---|---|
| 1 | `KNOWLEDGE_RELATION_VALIDITY_ENTRIES=""`（或删除该 env）并重启 backend | 所有入口默认不再固定请求时点 ⇒ `validityAt=None` ⇒ 关联有效期过滤**不启用**（与改造前逐条一致） |
| 2 | 仅停某入口：从逗号列表移除对应 id（`chat` / `agent` / `api` / `object_knowledge` / `workbench`） | 该入口回旧行为，其余入口不受影响 |
| 3 | 语义查询入口回退：从 `UNIFIED_SEMANTIC_QUERY_ENTRIES` 移除 `workbench_drilldown` / `workbench_summary`（或清空） | 对应入口回 legacy 只读路径（逐字段与 #288 接线前一致；加性字段默认 null） |
| 4 | 检索入口回退：关闭 `CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` / `CHAT_DOC_CONTEXT_UNIFIED` / `AGENT_PROCUREMENT_UNIFIED` / `PROCUREMENT_DOCUMENTS_UNIFIED` / `V14_A02_RETRIEVAL_PORT_*` | 对应入口回旧检索路径（未启用时点时不附加 `validityAt` kwargs，调用形态逐字不变） |
| 5 | 对象知识面板回退：`ENABLE_OBJECT_KNOWLEDGE=false` | 整组路由 404（原有开关，本包未改默认值） |
| 6 | 回退前后如发生过业务数据或关系变更 | 调 `clearUnifiedQueryCache()` / `clearObjectInstanceCache()` 或重启进程清进程内缓存；旧路径缓存不含行级 `dataStamp`（TTL 内可能返回旧行，已登记差异） |

- **显式参数**：若调用方主动传 `validityAt`，REST 路由层仍会解析并生效；回退时调用方停止传参即可（HTTP 服务端无额外状态）。
- **无迁移**：本包不新增/修改迁移，无 downgrade。
- **进程内缓存**：统一语义查询 `_UNIFIED_CACHE`、对象实例/指标 `_INSTANCE_CACHE`、两阶段检索共享缓存（`ExecutionContext.shared`，请求级自然消失）——重启或清空即可。

## 2. 代码回退（整包撤销）

- 回退提交 `8fcb18b1`（`git revert 8fcb18b1`），涉及 14 个源码文件 + 5 个既有测试文件；删除 `backend/app/services/knowledge/validity_time.py`。
- 无数据库副作用：全链路只读（业务源只允许 SELECT；测试写入仅限授权隔离库）。
- 无后台任务/向量/图写入。

## 3. 回退后复验清单

1. `GET /api/v1/object-knowledge/workbench/{code}/knowledge`（无 `validityAt`、开关空）⇒ 与改造前 `basisStatus` 一致（墙钟 `_now()` 口径），响应仅多加性 `validityAt` 若代码未回退时；整包回退后无该字段。
2. `GET .../instances` 与 `.../metrics`（开关空）⇒ 旧路径 `source="LEGACY_PENDING_DELIVERY_QUERY"`（`ENABLE_SEMANTIC_QUERY` 关闭时 `c4.available=false`），rows/summary 与 C02 真值一致。
3. 文档检索（`validityAt` 不传、入口开关空）⇒ `searchProcurementDocuments` 对过期/未生效关联仍按旧行为命中（`resolveEffectiveRelations(validityAt=None)`）；`related_entities` 与 `entityKeys` 与改造前逐条一致。
4. 权限拒绝（403 `OBJECT_INSTANCE_FORBIDDEN`）与缺绑定 `UNAVAILABLE` 语义保持不变（C01/C07）。
5. 确认迁移头仍 `0232`、无新增后台写入、无业务副作用。
6. 回退后重跑 `app/tests/integration/test_v15_int_01_unified_semantic_query.py`（9 条既有用例）与 `test_v14_ont04_knowledge_evidence.py` 既有 10 条，确认全绿。

## 4. 任何越权/泄露/业务写入时的停止顺序

1. 立即清空 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 与相关检索入口开关并重启 backend；
2. 清进程内缓存；
3. 停止对应检索/知识路由（如 `ENABLE_OBJECT_KNOWLEDGE=false`、关闭知识检索开关）；
4. 保留日志与请求摘要，交安全/D 线复核后再恢复。
