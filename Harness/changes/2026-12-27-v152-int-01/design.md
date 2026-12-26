# B1 · INT-01 统一查询与关联有效时点 · Design

## 1. 目标与边界

把「业务时点（`validityAt`）」收敛成**唯一服务**并下传到关联有效期判定，同时保持现行版对账与旧开关兼容：

- **改**：C04、C05、C08、C09；**联**：C03、C06；**验**：C01；**复**：C02、C07。
- **不改**：`relation_validity.py` 的区间语义（左闭右开为 C1 定稿）、`relation_access.py` 的默认 `validityAt=None` 语义、`object_instance_query.py`、C4 编译器、迁移。
- **默认关**：新增逐入口开关 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 默认空 ⇒ 不改变任何入口的默认行为；显式 `validityAt` 始终生效。边界切换待 C1 及业务签认。

## 2. 唯一时点服务（`backend/app/services/knowledge/validity_time.py`）

| 导出 | 语义 |
|---|---|
| `QUERY_TIME_PROTOCOL_VERSION` | `v152-int01-query-time-v1`（写进下游契约） |
| `parseValidityAt(value)` | `datetime` / `date` / ISO8601 字符串 → UTC 带时区；**naive 按签署业务时区 `Asia/Shanghai` 解释**；非法 ⇒ `ValidationError`（HTTP 422） |
| `businessDateOf(moment)` | UTC 时刻 → 业务时区当地日期（采购「工厂当地日期」口径） |
| `resolveQueryTime(validityAt?, now?)` | `QueryTimeContext{validityAt, timezone, businessDate, source}` |
| `fixedRequestValidityAt()` | 一次请求固定一次：写入 `ExecutionContext.shared` 键 `v152_int01.validityAt`（计划/回答阶段共用同一时刻） |
| `requestValidityAt(entry, explicit?)` | 显式优先 → 入口在 `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 名单内则取固定时刻 → 否则 `None`（旧行为） |
| `VALIDITY_TIME_ENTRIES` | `chat` / `agent` / `api` / `object_knowledge` / `workbench` |

## 3. 时点下传链路（Δ / T03）

```
HTTP/服务入口
 ├─ object_knowledge /knowledge -> buildKnowledgePanel(validityAt) -> 判定 basisStatus，回显 validityAt
 ├─ object_knowledge /instances|/metrics -> InstanceQueryParams.validityAt
 │    ├─ _businessToday -> UnifiedQueryRequest.validityAt / legacy 缓存键
 │    └─ _cacheKey 增 releaseId + validityAt
 ├─ POST procurement_knowledge/documents/search (body.validityAt)
 │    └─ retrieveForPhase(routeEntry=api) -> requestValidityAt -> options/旧路径
 ├─ chat (chat_sync/chat_stream) -> buildDocumentContext(validityAt?) -> retrieveForPhase
 ├─ agent tools -> retrieveForPhase(routeEntry=agent)
 └─ 统一检索入口 retrieveEntryEvidence(validityAt)
      ├─ 统一编排：UnifiedRequest.validityAt -> _defaultDocumentRoute -> searchProcurementDocuments(validityAt)
      │     （有效 validityAt ⇒ 只走文档路：本体路无法消费文档侧收窄）
      └─ 旧路径：仅在 validityAt 非空时附加 kwargs（旧调用形态/替身签名逐字不变）
            └─ document_search.searchProcurementDocuments(validityAt)
                 └─ resolveEffectiveRelations(documentIds, validityAt=moment)
                      ├─ entityKeys 过滤（relationsByDoc）
                      └─ related_entities 回填（displayRelationsByDoc 来源同一份）
```

## 4. 缓存隔离（Δ / T03 / C09）

| 缓存 | 位置 | 键新增维度 |
|---|---|---|
| 统一语义查询 | `unified_semantic_query._cacheKey` | `validityAt`（归一后 ISO）、解析后的 `semanticReleaseId`；已有 identity/orgCodes/semanticVersion/releaseId/today/dataStamp（行级） |
| legacy 对象实例/指标 | `object_instance_service._cacheKey` | `releaseId`、`validityAt`；已有 identity/orgCodes/today/policyVersion/semanticVersion/binding（仍无行级 dataStamp，已知差异） |
| 两阶段检索共享 | `retrieval_execution_port._cacheKey` + `retrieval_port_binding._retrievalCacheScope` | 追加 `cacheScope` 摘要 = `entry/routeEntry/identity/validityAt/effectiveAt/documentTypes`；scope 为空时旧键逐字不变 |

`queryHash` 同步纳入 `validityAt`（同权同时点同快照可复算；跨入口可比）。

## 5. 响应/轨迹回显（T02 可核查）

- `KnowledgePanelRead` 新增 `validity_at`（CamelCase `validityAt`）＝本次实际读取的业务时点（UTC 带时区）。
- 检索证据痕迹 `retrieval.call` 新增 `validityAt`（实际传给检索的业务时点，未启用为 `null`）。
- `UnifiedQueryOutcome` 新增 `validityAt`（归一后 UTC 时刻）。

## 6. 契约与交接物

- `deliverables/query-contract.json`：协议版本、单服务导出、入参、逐入口接线、缓存隔离、边界/拒绝样例、当前可用范围。
- `deliverables/boundary-diff.csv`：同一关系五组边界（含起点前补充）在对象知识 / 检索 `entityKeys` / `related_entities` / 旧路径 的预期与实际。
- `deliverables/consumer-inventory.md`：六+入口实际调用核实与旧开关兼容清单。

## 7. 代码改动清单（`8fcb18b1`）

| 文件 | 变更 |
|---|---|
| `backend/app/services/knowledge/validity_time.py` | **新增** 唯一时点服务（协议版本、解析、固定一次、逐入口开关） |
| `backend/app/services/knowledge/document_search.py` | `searchProcurementDocuments(validityAt=...)` → `resolveEffectiveRelations(validityAt=...)`（同时作用于 `entityKeys` 与 `related_entities`）；`None` 旧行为 |
| `backend/app/services/knowledge/unified_retrieval.py` | `UnifiedRequest.validityAt`；文档路透传；`_narrowRequest` 保留；`_routesFor` 收窄 |
| `backend/app/services/knowledge/entry_adapter.py` | `retrieveEntryEvidence(validityAt=...)`；统一/旧路径/回落透传；旧路径仅非空时附 kwargs；`_routesFor` 加 `validityAt` |
| `backend/app/services/retrieval_port_binding.py` | `EntryPortOptions.validityAt`、`retrieveForPhase(validityAt=...)`、逐入口 `requestValidityAt`、`cacheScope`、`retrieval.call.validityAt` |
| `backend/app/services/retrieval_execution_port.py` | `TwoPhaseRetrievalCoordinator.retrieve(cacheScope)` / `_cacheKey(..., cacheScope)` |
| `backend/app/services/chat_document_context.py` | `buildDocumentContext[Result](validityAt=...)` 透传 |
| `backend/app/api/v1/procurement_knowledge_documents.py` | 请求体 `validityAt` 透传 |
| `backend/app/api/v1/object_knowledge.py` | `/knowledge`、`/instances`、`/metrics` 增可选 `validityAt` query |
| `backend/app/schemas/object_knowledge.py` | `KnowledgePanelRead.validity_at` |
| `backend/app/services/object_knowledge_service.py` | `buildKnowledgePanel(validityAt=...)`；判定时点与业务日；回显 `validityAt` |
| `backend/app/services/object_instance_service.py` | `InstanceQueryParams.validityAt`；`_normalizeParams` 入口开关；`_businessToday`；缓存键加 `releaseId`/`validityAt` |
| `backend/app/services/object_metric_service.py` | 业务日推导、统一请求 `validityAt`、legacy 缓存键 |
| `backend/app/services/unified_semantic_query.py` | `UnifiedQueryRequest/Outcome.validityAt`；缓存键加 `validityAt`/`semanticReleaseId`；`queryHash` 纳入 `validityAt` |
| 测试 | 修改 5 个既有测试文件（**无新增测试文件**） |

## 8. 已知限制（不降级验收）

1. `KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 默认空：未显式传 `validityAt` 的旧调用保持旧行为（`resolveEffectiveRelations(validityAt=None)` 不启用有效期过滤）；生产默认开启需 C1 与业务签认。
2. 旧语义查询路径（`UNIFIED_SEMANTIC_QUERY_ENTRIES` 关闭）缓存仍无行级 `dataStamp`（沿用 #288 登记差异）。
3. 完整 C4 manifest 解释计划四列对照仍待 C1/下游提供真实发布快照。
4. `chat` / `ai_application` / `external_rest` 的数字查询语义仍走各自旧路径；本包只把业务时点打通到检索与关系判定（`agent`/`api`/`chat` 检索层已核实）。
5. Oracle / MySQL 实跑未做（SQL 结构复用 `SqlDialect`，交 B3）。
