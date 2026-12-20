# P1-05 · 本体数据知识融合 · rollback（恢复前后对账）

## 1. 改动面（可回退的最小单元）

| # | 改动 | 文件 | 回退方式 |
|---|---|---|---|
| R1 | 新增 5 个服务模块 + 1 个 CLI + 5 个测试文件 | `app/services/knowledge/relation_*.py`、`scripts/p105_relation_report.py`、`app/tests/**/test_v14_p105_*` | **整体删除**（无外部引用方 ⇒ 删除即回退） |
| R2 | `createRelation` 增统一状态检查（未决候选 ⇒ 409） | `app/services/document_service.py` | 移除该守卫（**注意**：会恢复「未审项可生效」的旁路 ⇒ 见 §3 风险） |
| R3 | `deleteDocument` 连带清 `document_entity_relation_candidate` | `app/services/document_service.py` | 移除那一段 `delete`（**注意**：会恢复「删文档后候选成孤儿」） |
| R4 | `GET /api/v1/documents/relations` 增权限收窄 | `app/api/v1/documents.py` | 去掉 `scope=scope` 实参（**注意**：会恢复越权枚举 ⇒ 见 §3） |
| R5 | `document_search` 关联摘要改走统一生效口径 + 可见业务对象码收窄 | `app/services/knowledge/document_search.py` | 还原为直接 `select(DocumentEntityRelation)` + 不收窄 |
| R6 | 新增 `neo4j_client.deleteBusinessRelation`（**只撤边、保留节点**） | `app/infrastructure/neo4j_client.py` | 删除该函数（**纯新增**，无既有调用方 ⇒ 删除无副作用） |
| R7 | `DocumentService.listRelations` 增可选 `scope` 参数 | `app/services/document_service.py` | 删除该参数（默认值 `None` ⇒ 行为与改前**逐字相同**） |
| R8 | 安全修复 H1/H2/M1/M2/M5/L1/L2/L3（注册表口径、单条读/写面收窄、未知密级 fail-closed、SQL 计数的下推、目标下拉收窄、隐藏计数去重、409 去 id、导出 0600） | `api/v1/documents.py`、`document_service.py`、`knowledge/relation_access.py`、`document_search.py`、`relation_inventory.py`、`relation_impact.py`、`scripts/p105_relation_report.py` | 逐项回退对应 hunk（**注意**：任一回退都会恢复对应越权/泄漏面 ⇒ 见 §3） |
| R9 | 安全修复 M3/M4（复核不吞未决冲突；同步 Neo4j 放线程池） | `document_relation_extraction_service.py`、`knowledge/relation_reconcile.py` | 还原异常处理 / 改回同步调用（**注意**：会恢复半截态或阻塞事件循环） |

**回退顺序（倒序）**：R9 → R8 → R7 → R6 → R5 → R4 → R3 → R2 → R1。

## 2. 恢复后对账（必须逐项核对）

| 对账项 | 恢复后应满足 | 核对命令 |
|---|---|---|
| 生效关联总数 | 与改动前一致（本包**未改**生效关联的写入语义，只加了一道「未决候选」守卫 ⇒ 正常路径下**总数不变**；被守卫拦下的写入会从「成功」变「409」） | `python -m scripts.p105_relation_report --out-dir /tmp/p105-after` ⇒ 读 `relation-map.csv` 行数 |
| 来源分桶 | `REVIEWED` + `UNATTRIBUTED` 之和 = 生效总数 | 同上（`countsBySource`） |
| 候选队列 | 未因回退而丢数据（本包**只删**文档时连带清的候选 ⇒ 回退后这些候选会重新变成孤儿 ⇒ 见 §3） | `SELECT status, count(*) FROM document_entity_relation_candidate GROUP BY status;` |
| 图投影 | 权威库 ↔ 图投影**逐条一致**（`MATCHED` 覆盖全部） | `python -m scripts.p105_relation_report --out-dir /tmp/p105-after` ⇒ `graph-replay.csv` 中 `state != MATCHED` 的行数应为 0（或仅剩 `GRAPH_NODE_MISSING`：主数据节点未入图，属主数据补齐范围） |
| 授权面 | 受限身份看到的关联数 = 0（L3 文档）；按 id 读单条返回 404；写面 404；目标下拉 422 | `GET /api/v1/documents/relations?documentId=<L3 文档>` 带 `X-User-Roles: user`；`GET /api/v1/documents/relations/{id}`；`GET /api/v1/documents/relations/targets?entityType=SUPPLIER` |
| 图结构 | `Contract` 节点与 `SIGNED` 边的**数量**与恢复前一致（`deleteBusinessRelation` 只撤边不删节点 ⇒ 撤边后节点仍在 ⇒ 属预期） | `GET /api/v1/graph/nodes`（`graph.py:39`） |

## 3. 回退风险（**明令**）

| 回退动作 | 风险 | 处置 |
|---|---|---|
| 回退 R4（去掉 `scope`） | **恢复越权枚举**：任何登录用户可列出任意文档的关联（含跨文档对象名） | ⚠️ 仅在「接口完全不可用」的应急场景执行，且**必须**同步用 ACL / 网关侧收紧该端点；**不得**作为常态回退 |
| 回退 R2（去掉未决守卫） | **恢复「未审项可生效」旁路** | 同上；且必须登记为待复修 |
| 回退 R3（不连带清候选） | **恢复「删文档后候选成孤儿」** ⇒ 复核通过会为已删文档写出生效关联 | 同上 |
| 回退 R5 | 关联摘要恢复**不收窄** ⇒ 越权对象名进 LLM 上下文 | 同上 |
| 回退后候选队列 | 被 R3 清掉的候选**不会自动回来**（无备份）⇒ 回退前应先导出候选快照 | 回退前先跑 `p105_relation_report` 并留存 `relation-map.csv` |

## 4. 故障消费者的暂停与恢复（任务书 §6「回退」）

任务书要求：「暂停新关系写入和故障消费者，复核历史目标的有效性与当前授权后
恢复已批准关系，按修订重放图事件。旧路径不具备授权条件时暂时关闭关联展示。」

本包对应的可执行动作：

1. **暂停新关系写入**：把 `POST /api/v1/documents/relations` 与
   `POST /api/v1/document-relations-review/*/review` 置于网关 / 限流层（**本包
   不新增应用内开关** ⇒ 见 design §5：开关化的正确性等于「可以关掉正确性」）。
2. **暂停故障消费者**：C3 影响分析的下游（ONT-03 激活前重验）先停用
   `relation_impact` 的调用面（ONT-03 侧开关）。
3. **复核历史目标的有效性与当前授权**：
   `p105_relation_report` 的 `relation-map.csv`（来源可证性 + 键形态 + 异常）
   + `authorized-relations.csv`（当前授权口径下的可见集）。
4. **恢复已批准关系**：只恢复 `source=REVIEWED` 且当前授权可见的行；
   `UNATTRIBUTED` 的行**需人工确认**后再恢复（因为它们**没有**审核痕迹）。
5. **按修订重放图事件**：`relation_reconcile.replayDocumentRelations`
   （**默认 `dryRun=True` 预演** ⇒ 先看 `graph-replay.csv` 再显式
   `--apply` ⇒ 走增量路径，**不**全量清库重建）。
6. **旧路径不具备授权条件时暂时关闭关联展示**：把
   `GET /api/v1/documents/relations` 的 `scope` 保留（即不关闭授权过滤），
   同时把 `related_entities` 的回填临时置空（ONT-04 / Chat 侧）。

## 5. 已验证的回退动作（本包实测）

| 动作 | 实测 | 结果 |
|---|---|---|
| `replayDocumentRelations(dryRun=True)` **不改数据** | `test_c07_replay_reconciles_and_never_returns_revoked` | ✅ 图侧边数不变 |
| 补偿走**增量**（不触发 `resetGraph` / `deleteBusinessGraph`） | `test_c07_replay_is_incremental_not_full_rebuild` | ✅ 断言「全量重建调用列表为空」 |
| 撤边**保留节点** | `neo4j.deleteBusinessRelation` 只 `DELETE r`（不 `DETACH DELETE` 节点） | ✅ Contract 节点仍在 |
| 同步 Neo4j 调用不阻塞事件循环 | `test_m4_replay_offloads_sync_neo4j_calls_to_worker_thread` | ✅ 补边/撤边均在工作线程 |

## 6. 未测项

- **恢复时间**：无生产基线 ⇒ **unknown**（不写 0）。生产灰度后按 verification §7
  的口径测（断图服务 → 恢复 → 跑导出 CLI → 读 `graph-replay.csv` 收敛时间）。
- **数据回滚**：本包**未新增迁移** ⇒ **无需** `downgrade`；唯一的数据副作用是
  「删文档时连带清候选」（历史文档若曾删除，其候选已被清掉 ⇒ 不可恢复 ⇒
  见 §3 的「回退前先导出候选快照」）。
