---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/procurement_knowledge.py
  - backend/app/api/v1/procurement_knowledge_documents.py
  - backend/app/api/v1/procurement_knowledge_entities.py
  - backend/app/api/v1/procurement_knowledge_graph.py
  - backend/app/services/knowledge/entry_adapter.py
  - backend/app/services/knowledge/facade.py
  - backend/app/services/knowledge/entity_search.py
  - backend/app/services/knowledge/graph_neighbors.py
  - backend/app/services/knowledge/document_search.py
  - backend/app/services/knowledge/domain_slice.py
  - backend/app/services/graph_traversal_service.py
  - backend/app/services/entity_mapping_service.py
  - backend/app/domain/procurement_object_catalog.py
  - backend/app/domain/graph_allowlist.py
  - backend/app/domain/knowledge_schemas.py
  - backend/app/infrastructure/neo4j_client.py
  - backend/app/main.py
  - backend/scripts/seed_menu_config.py
  - frontend/src/pages/ProcurementKnowledgePage.tsx
  - frontend/src/api/procurementKnowledge.ts
tags: [业务域, 采购]
---

# 采购知识（文档 / 实体 / 图谱 / 检索）

> 采购域对平台**知识面**的四个消费口：一个「域固定」的查询薄别名 + 实体解析 + 受控邻接 + 文档检索；
> 它**不生产知识**，只做统一编排（[[procurement-bindings]] 生产的源绑定、本体发布面、图谱与文档目录在这里被**读**）。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/procurement/knowledge`（`ProcurementKnowledgePage.tsx`）4 个 Tab | `POST /api/v1/procurement/knowledge/query` | —（只读发布面） | **薄别名**：域固定 `PROCUREMENT`，转交同一个 `knowledgeFacade` |
| 同上「实体」Tab | `GET /api/v1/procurement/knowledge/entities/search` | `entity_mapping` | ERP 码 / 名称 / 统一键 → 统一实体 + 全部源系统映射 |
| 同上「图谱」Tab | `GET /api/v1/procurement/knowledge/graph/neighbors` | Neo4j 业务实体子图 | 受控多跳邻接（白名单 label / 关系 / 边数上限） |
| 同上「文档」Tab | `POST /api/v1/procurement/knowledge/documents/search` | `document_catalog` / `document_entity_relation` + Milvus chunk | 密级闸 + 类型/实体/生效期过滤 + M2-1 契约回填 |
| （菜单 `item.procurementKnowledge` sort 2730） | — | — | ⚠️ **默认 `visible: False`**（`seed_menu_config.py:95`）⇒ 路由可达但导航里找不到 |

**装配**：`backend/app/main.py:870-909` —— 整组路由**只在 `settings.enableKnowledgeFacade` 打开时才注册**；
开关关 ⇒ **整组 404**（不是 403、不是空结果）。这四个 router 都挂在
`/api/v1/procurement/knowledge` 前缀下，带 `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`。

## 业务逻辑

### 1. 采购知识 = 本体发布面的**消费口**，不是它的生产方

采购域的知识来源有三条，彼此**互不替代**：

| 来源 | 生产者 | 本域怎么读 |
|---|---|---|
| 语义发布面（图谱 / 指标 / SQL 路） | [[semantic-release]] 的 Manifest 快照 | Facade 的 `releaseResolver` 钉住一版快照 ⇒ 四路同版 |
| 源绑定（类 → 物理表 / 属性 → 物理列） | [[procurement-bindings]] | 本体编译产物；本域不直接读绑定表 |
| 文档目录 + Milvus chunk | 文档管线 | `document_search` 的 `catalog.version` 持久可溯（`source=LIVE`） |

⚠️ **实现 ≠ 直觉**：`procurement_knowledge.py` 是**纯转发**——文件里**不许有任何分支 / 循环**
（`if` / `for` / `while` / `match`），由 `app/tests/unit/test_knowledge_procurement_alias.py` 的
**AST 守卫**钉住（`procurement_knowledge.py:3, 15-17`）。它做的全部事情是：读请求体 → 补固定域
`PROCUREMENT` → 转交 `knowledgeFacade` → 原样返回。

⚠️ 域**根本不出现在请求里**：`ProcurementKnowledgeQueryRequest` 不含 `domain` 字段，
`toCanonicalRequest()` 在**服务端**补上（`knowledge_schemas.py:174-191`）⇒ 调用方**没有任何机会**
把请求引到别的域。

### 2. 实体目录的来源：**两套目录，两套键**

- **统一实体目录** = `entity_mapping` 表（`enterprise_key` ↔ `enterprise_code` ↔ `source_code` ↔ `name`）。
  检索语义复用 `EntityMappingService.searchMappings`（AutoComplete 同款）：全数字 ⇒ `enterprise_key` 精确
  **且** ILIKE 兜底；否则 `enterprise_code` / `source_code` / **`name`** 三路 ILIKE 中缀
  （`entity_mapping_service.py:200-228`，GIN trigram 索引支撑 35w 行）。
- **业务名称** = MDM 目录 `loadMdmDirectory`（`entity_type='SUPPLIER'`），查不到 ⇒ 回落编码。

⚠️ **`matchScore` 是「组内最大值」，不是「查询词的匹配度」**：`buildEntityMatches` 先按
`enterprise_key` 分组（一实体一行 + `sourceMappings[]`），打分取组内**最高分**
（`entity_search.py:75`）。⇒ 一个统一实体只要有一条源映射精确命中，**整行就是 1.0**，
哪怕用户输入的是中文名。

⚠️ **打分只认 `enterprise_key` / `enterprise_code`**：`enterprise_key` 精确命中 = 1.0（**仅当 `q.isdigit()`**）、
`enterprise_code` 全等（大小写不敏感）= 0.9、前缀 = 0.8、其余 = 0.6（`entity_search.py:26-42`）。
⇒ **按中文业务名搜出来的行，`matchScore` 恒为 0.6**（因为中文名命中发生在 SQL 的 ILIKE 兜底里，
打分函数看不见它）。这不是 bug，但**不能拿 `matchScore` 当「搜索相关度」读**。

⚠️ 输入非纯数字 ⇒ `enterprise_key` 精确分支**永不触发**（`q.isdigit()` 为假）⇒ 最高只能拿 0.9。

### 3. 图谱：**两套本体血统**，label 不是类名

⚠️ **这是本域最容易踩的坑**：图谱的 `entityType` 用的是 **Lineage A（业务名类）**：

- `BUSINESS_ENTITY_LABELS` = `Supplier` / `ItemMaster` / `PurchaseOrder` / `Receipt` /
  `IncomingInspection` / `Contract` / `Clause`（`graph_allowlist.py:28-42`）
- `BUSINESS_RELATION_TYPES` = `SUPPLIES` / `CONTAINS` / `GENERATES` / `INSPECTED_BY` / `SIGNED` / `PLACES`

而 `procurement_object_catalog.py` 里的采购本体对象目录用的是 **Lineage B（表名类）**：
`DIM_SUPPLIER` / `DWD_PURCHASE_ORDER_DTL` / `DWD_GOODS_RECEIPT_DTL` …（`procurement_object_catalog.py:16-30`）。
⇒ **`graph/neighbors` 的 `entityType` ≠ `ontology_class.class_name`**。两套血统在仓内**互不相容**，
核对一律以 Lineage B 为准。

受控邻接的两层收窄（`graph_neighbors.buildNeighborsView`）：

1. **关系白名单交集**：请求 `relationTypes` ∩ `BUSINESS_RELATION_TYPES`；白名单外类型**静默丢弃**，
   但响应回填 `effectiveRelationTypes` ⇒ 调用方能看出哪些请求类型被丢了。
2. **边数上限** `MAX_NEIGHBOR_EDGES = 200` ⇒ 超限置 `truncated=True`（真实规模 92 万 `CONTAINS` 行，
   深跳子图不能原样塞进响应）（`graph_neighbors.py:26, 40-54`）。

⚠️ **非法 label ⇒ 422 而不是 500**：初版漏了这层，非法 label 抛 `ValueError` 直穿成 500（Q01 探针实证），
现由 API 层先查白名单再转 422（`procurement_knowledge_graph.py:43-49`）。
起点不存在 ⇒ `NotFoundError`（404），**通用消息不区分类型**，防侧信道（`graph_traversal_service.py:71-75`）。
`maxHops ∈ [1, 5]`。

### 4. 检索通道：**四路编排 + 入口级旁路**

统一查询（`POST /procurement/knowledge/query`）走 `KnowledgeFacade`，内部并行四路：
`GRAPH` / `SQL` / `RAG` / `METRIC`（`facade.py:85-90`）。

⚠️ **Facade 不调 LLM**：产出是「证据 + 确定性编排摘要」（`_draft` 是模板拼接，同输入同输出）
⇒ LLM 生成答案留在 chat / research / agent 通道（`facade.py:19-21, 343-351`）。

⚠️ **域不可见 ⇒ 不是 403**：返回空证据 + 每路 `status=DENIED` + `warnings=[域不可见]`
（`facade.py:156-157, 259-283`）⇒ 「不可见 = 查不到」，不泄露对象存在性。

⚠️ **单路失败不炸整轮**：某一路抛异常 ⇒ 该路 `status=DEGRADED` + `degradedReason`，
其余路照常返回（`facade.py:249-257`）。

⚠️ **证据去重先于冲突检测**：同 `(channel, kind, ref)` 只保留 `confidence` 最高的一条
（`facade.py:93-103, 186`）。`detectConflicts` 依赖「每路对同一对象只有一条主张」，
否则会自相矛盾 ⇒ **去重不是优化，是冲突检测的前置条件**。

⚠️ **实体收窄的交集为空 ⇒ 返回空切片，不回落成「全都给」**：请求的 `entity_types` ∩ scope 可见的
= `()` ⇒ 各路切片为空 + 一条警告（`facade.py:286-306`）。

⚠️ `scope.maxSecurityLevel` 本批**不消费** ⇒ 传了会显式给一条 `已忽略` 警告，
不许「传了却当没传」（`facade.py:309-313`）。

### 5. 文档检索：**入口级旁路**，默认走旧路径

`POST /procurement/knowledge/documents/search` 统一走
`services/knowledge/entry_adapter.retrieveEntryEvidence`（`procurement_knowledge_documents.py:63-72`）。

| 入口 | 旁路开关（env） | 默认 | 上限 |
|---|---|---|---|
| `chat` | `CHAT_DOC_CONTEXT_UNIFIED` | **关** | topK ≤ 3 |
| `agent` | `AGENT_PROCUREMENT_UNIFIED` | **关** | topK ≤ 20 |
| `api`（本域） | `PROCUREMENT_DOCUMENTS_UNIFIED` | **关** | topK ≤ 20 |

（`entry_adapter.py:62-82`）

⚠️ **旁路关 ⇒ 响应逐字不变**：旧路径只传调用方**本来就传**的参数，其余不进 kwargs
⇒ 连替身测试的函数签名都不用改（`entry_adapter.py:401-434`）。

⚠️ **两种失败方向相反，别记混**：

- `KnowledgeScopeError`（**权限口径不可解析**）⇒ **fail-closed**：空结果 + 降级，**不许**回落旧口径
  （回落 = 跳过域级授权 = fail-open）（`entry_adapter.py:300-304, 323-332`）。
- 其它异常 ⇒ **回落旧路径**（统一编排是增强项，它挂了不许把问答打挂）（`entry_adapter.py:305-319`）。

⚠️ **带文档侧收窄 ⇒ 只走文档路**：本体路（语义注册表 / 发布面）**无法消费** `documentTypes` /
`entityKeys` / `effectiveAt` ⇒ 若让它参与，合同类型限制与对象收窄在本体路上就**失效**
⇒ 规则是「带收窄 ⇒ 只走 `document`；不带 ⇒ 可走 `document` + `ontology`」
（`entry_adapter.py:211-230`）。本体路总开关 `UNIFIED_RETRIEVAL_ONTOLOGY` 也默认关。

⚠️ **灰度到人的白名单必须认 `userId`**：真实身份类型 `CurrentUser` 的**用户名就在 `userId`**
（JWT 路径 `userId=user.username`）⇒ 白名单只认 `username` 的话**永远匹配不到**
⇒ 「灰度到人」是假的，运维下一步就会清空白名单 = 全量开启。
⇒ 候选键列表 `_USER_KEY_ATTRS` 以 `userId` 打头（`entry_adapter.py:157-170`）。

⚠️ **七种 outcome 可区分，但对外话术里「受限」与「无命中」仍然相同**：
`DENIED` > `TIMEOUT` > `DEGRADED` > `PARTIAL` > `BUDGET_EXHAUSTED` > `EMPTY` > `OK`
（取最严重信号）（`entry_adapter.py:460-496`）；对外不泄露对象存在性。

⚠️ **旧路径（legacy）的三个 fail-closed 细节**（`document_search.py`）：

1. **无 catalog 行 ⇒ 丢弃**（密级 / 有效期无法核验 ⇒ 对齐「检索不返回未完成版本」）；
2. **非 ACTIVE 版本 ⇒ 丢弃**；
3. **先取后滤**：Milvus 侧不支持按文档类型 / 实体过滤 ⇒ 先按 topK 取回再内存过滤
   ⇒ **过滤后条数可能少于 topK**（`document_search.py:8-21`）。

#### 5.1 入口的**对外状态口径**（V1.4 · A01）

⚠️ **V1.3 的三个入口都只取 `evidence`** ⇒ 「查不动（超时 / 降级 / 预算封顶）」与
「查不到（零命中）」在对外形态里**完全一样** ⇒ 模型会把故障读成「库里就这些」。
⇒ V1.4 A01 补了一层**对外状态词表**（`entry_adapter.publicStatusOf`）：

| 内部 `outcome` | 对外状态词 | 理由 |
|---|---|---|
| `OK` | `OK` | 命中且完整 |
| `EMPTY` | `NOT_VISIBLE` | 查了，没查到 |
| `DENIED` | `NOT_VISIBLE` | **与 `EMPTY` 同词** ⇒ 不泄露对象存在性 |
| `TIMEOUT` / `DEGRADED` / `PARTIAL` / `BUDGET_EXHAUSTED` | `INCOMPLETE` | 「查不动」≠「查不到」 |
| `LEGACY` | `OK` / `NOT_VISIBLE` | 旧路径无状态口径 ⇒ 按有无证据判 |

⚠️ `incomplete=True` **优先于一切**（预算封顶 / 扩召无进展也会变成「可能不完整」）。

各入口的**承载方式不同**（对外契约**零破坏**）：

| 入口 | 承载 | 破坏性 |
|---|---|---|
| Chat | **注入块**追加「⚠️ 本次检索结果可能不完整……」 | 无（prompt 内部；**默认态逐字不变**） |
| Agent | `ToolResult.data.retrievalStatus` / `.retrievalIncomplete` / `.retrievalIncompleteReason` | 无（`data` 是自由 dict ⇒ 增量） |
| API | 响应头 `X-Retrieval-Status` / `X-Retrieval-Incomplete` | 无（**响应体不变**） |

⇒ **A02 侧**的四返回契约（检索结果 / 拒绝 / 空结果 / 部分成功）见
`backend/app/services/knowledge/entry_retrieval_port.py`（实现 `retrieval_execution_port.RetrievalPort`）
与 `Harness/changes/2026-12-17-v14-a01/four-return-contract.md`。

⚠️ **入口层的「拒绝」当前表现为 `DEGRADED`**：入口恒含**文档路** ⇒ 域闸只作用于**本体路**
⇒ `DENIED` 只在纯本体路出现；**对外一律 `NOT_VISIBLE`**（不泄露存在性）。

#### 5.2 检索接进 A02 的 `RetrievalPort` 契约（V1.4 · A02）

**变更**：[2026-12-17-v14-a02](../changes/2026-12-17-v14-a02/summary.md)

⚠️ **此前两侧没接上**：A01 的入口检索（`entry_adapter.retrieveEntryEvidence`）与
A02 的编排侧契约（`retrieval_execution_port.TwoPhaseRetrievalCoordinator`）在生产代码里
**没有任何调用方** ⇒ 两阶段取证（计划 / 回答共享同一份检索结果）在生产链路上**不可达**。

⇒ V1.4 A02 在 **`backend/app/services/retrieval_port_binding.py`** 接上线：

| 检索路由入口 | 业务入口 | 调用点 | 阶段 |
|---|---|---|---|
| `chat_sync` | Chat 同步 | `chat_document_context.buildDocumentContextResult` | plan（`forSql=True`）/ answer |
| `chat_stream` | Chat 流式 | 同上（同一函数，按执行上下文判定） | plan / answer |
| `agent` | Agent 制度 / 合同检索工具 | `agent_tools_procurement`（3 处） | answer |
| `api` | 采购文档检索 API | `procurement_knowledge_documents` | answer |

⚠️ **计划检索与回答检索是两次**（不是一次）：计划阶段用「子问题 + 召回对象键」，
回答阶段用「原问题 + 无对象键」⇒ 两者的 `(question, entityKeys, topK)` 不同 ⇒
协调器的共享缓存**不会**命中 ⇒ 计数如实记 2 次（不假装共享）。

⚠️ **开关默认全关** ⇒ 旧路径参数与调用点**逐字不变**；打开后也只是**多一层包装**
（检索实现仍是 `retrieveEntryEvidence` ⇒ 权限判定、密级闸、fail-closed 全部不变）。

### 6. 采购本体对象目录（`procurement_object_catalog.py`）

纯数据 + 纯函数（不吃 DB / session），是「采购本体对象清单」的仓内可执行版本：

- **10 个对象**（`V03_OBJECT_COUNT = 10`），处置 6 态：`EXISTING` / `ADD_BUSINESS_OBJECT` /
  `REVIVE_AND_ADD` / `REVIVE_ONLY` / `REPOINT` / `NOT_BUILT`。
- **7 个复活类** `REVIVED_CLASS_NAMES`：墓碑类被 `ontology_metric_source` 用 `class_id` 引用 ⇒
  编译器遇墓碑会**整条丢弃** ⇒ 指标只剩一半口径 ⇒ 静默口径漂移。复活必须**原地**做
  （新建 v2 行 ⇒ class_id 变 ⇒ 指标源仍指向旧 id ⇒ 照样被丢弃）
  （`procurement_object_catalog.py:276-298`）。
- **明确不建**：`CONTRACT`（源缺口，业务确认「采购合同：没有」）、`RFQ`（业务确认「寻源/招标/询价：没有」，
  `DWD_QUOTATION` 是空表）、`SUPPLIER_PERFORMANCE`（Derived，质量指标技术形态缺失）
  （`procurement_object_catalog.py:375-418`）。
  ⚠️ `CONTRACT` 的替代承载面是**文档目录**（`document_type='CONTRACT'`），
  但**实测当前 0 份合同文档、0 条合同关联 ⇒ 首期不可查**（登记为欠账）。

## 架构与数据流

```
前端 ProcurementKnowledgePage（4 Tab）
  │
  ├─ POST /procurement/knowledge/query            （薄别名：AST 守卫禁分支）
  │    └─ knowledgeFacade.query(body.toCanonicalRequest())
  │         ├─ resolveKnowledgeScope(...)        ← 权限口径**只推导一次**（四路共用）
  │         ├─ resolveKnowledgeRelease(...)      ← 钉住发布快照（同一次查询同一版）
  │         ├─ runGraphRoute / runSqlRoute / runRagRoute / runMetricRoute
  │         │     └─ 单路异常 ⇒ 该路 DEGRADED，不炸整轮
  │         ├─ _dedupeEvidence（(channel,kind,ref) 保留 confidence 最高）
  │         └─ detectConflicts（依赖去重后的「一对象一主张」）
  │
  ├─ GET  /procurement/knowledge/entities/search
  │    └─ EntityMappingService.searchMappings → buildEntityMatches（纯函数打分/分组）
  │
  ├─ GET  /procurement/knowledge/graph/neighbors
  │    └─ GraphTraversalService.traverse（label/关系白名单 + 404 + 深度[1,5]）
  │         └─ buildNeighborsView（关系交集 + 边数上限 200 + truncated）
  │
  └─ POST /procurement/knowledge/documents/search
       └─ retrieveEntryEvidence(entry="api")
            ├─ 旁路关 ⇒ searchProcurementDocuments（Milvus + 密级闸 + catalog 核验）
            └─ 旁路开 ⇒ UnifiedRetrievalService（一次 scope + 预算 + 融合排序）
```

**落点**：元数据库（发布快照 / `entity_mapping` / `document_catalog`）+ Milvus（chunk）+ Neo4j（业务子图）。
**不写任何业务库**（本域是纯读面）。

## 接口契约

| 端点 | 鉴权 | 限流 | 关键错误码 |
|---|---|---|---|
| `POST /procurement/knowledge/query` | 登录（`getCurrentUser`） | `30/minute`，scope `knowledge:query` | 422（请求体）/ 401 |
| `GET /procurement/knowledge/entities/search` | 登录 | router 级 `rateLimitDep` | 422（`q` 长度 1..100，`limit` 1..100） |
| `GET /procurement/knowledge/graph/neighbors` | 登录 | 同上 | **422**（非法 `entityType` / 非法 `maxHops`）、**404**（起点不存在） |
| `POST /procurement/knowledge/documents/search` | 登录 | 同上 | 422（`topK ≤ 20` / `documentTypes ≤ 10` / `entityKeys ≤ 20`） |

- **幂等**：本域全为只读 GET / POST 查询 ⇒ 无写副作用，天然幂等。
- **错误包络**：查询类错误统一走平台错误包络；**域不可见不是 403**（是 200 + 空证据 + DENIED 状态）。
- **缓存**：四个端点全部 `Cache-Control: no-store`。
- **整组 404**：`ENABLE_KNOWLEDGE_FACADE` 关 ⇒ 四个端点**对外完全不存在**。

## 规则与约束

| 约束 | 落法 |
|---|---|
| 薄别名无逻辑 | AST 守卫禁分支 / 循环（`procurement_knowledge.py:16-17`） |
| 域不可自选 | 请求体无 `domain` 字段，服务端补 |
| 入口级旁路默认全关 | 三个 `*_UNIFIED` env + `UNIFIED_RETRIEVAL_ONTOLOGY` + `ENABLE_KNOWLEDGE_FACADE` |
| 统一编排不许放大条数 | `_clampTopK` 按入口夹紧（3 / 20 / 20） |
| 权限口径 fail-closed | `KnowledgeScopeError` ⇒ 空 + 降级，不回落 |
| 增强项不许把问答打挂 | 其它异常 ⇒ 回落旧路径 + 记降级原因 |
| 图侧 label / 关系白名单 | `graph_allowlist.py`（代码级唯一事实源，CQL 不可参数化） |
| 文档检索先取后滤 | Milvus 不支持按类型/实体过滤 ⇒ 过滤后可能少于 topK |

### 已知缺口

| # | 缺口 |
|---|---|
| 1 | 菜单 `item.procurementKnowledge` **默认隐藏**（`seed_menu_config.py:95`）⇒ 路由可达但导航不可见 |
| 2 | 统一编排的 `PROCUREMENT_DOCUMENTS_UNIFIED` 默认关 ⇒ 实际跑的是旧检索路径 |
| 3 | 合同对象（`CONTRACT`）首期不可查：0 份合同文档 / 0 条合同关联 |
| 4 | `matchScore` 不是「查询相关度」⇒ 不宜直接当排序依据展示。⚠️ **V1.4 A01 已修「中文名恒 0.6」**（`name` 补全等 0.85 / 前缀 0.75 两档；编码侧 1.0/0.9/0.8/0.6 逐字不变）⇒ 但它仍只是**字符串匹配强度**，不是语义相关度 |
| 5 | 图谱 label 与本体类名分属两套血统，跨域引用时需人工对齐 |
| 6 | **文档层没有组织 / 数据源维度** ⇒ 跨组织**同名对象**在文档检索链上**不可分辨**；且文档密级闸**只按密级**放行（不读 `user.departments`）⇒ 零授权主体仍拿得到 L1 文档。⚠️ 属**跨包**边界（D02 / D03 / C02：文档 ↔ 数据源绑定）⇒ 证据与接口需求见 `Harness/changes/2026-12-17-v14-a01/role-boundary.md` |

## 相关条目

- [[ontology-discovery]] — 本体的发现与差异引擎，产出本体类 / 属性，是本域图谱与 SQL 路的口径底座
- [[wiki-ontology-link]] — Wiki 与本体的链接面，与本域的「实体 → 统一键」是同一套键空间的消费者
- [[nl2sql-engine]] — Facade 的 SQL 路最终落到 NL2SQL 引擎与 SQL Guard
- [[document-pipeline]] — 文档检索的证据来源（文档目录 + Milvus chunk + 版本）
- [[semantic-release]] — 发布面（Manifest 快照）是本域四路里图谱 / 指标 / SQL 三路的版本口径来源
- [[procurement-bindings]] — 兄弟条目：源绑定（类 → 物理表 / 属性 → 列）的治理与确认流转
- [[procurement-chase-delivery]] — 兄弟条目：催货单与待交付分析
- [变更 SSOT：P4 知识 Facade](../changes/feat-knowledge-facade/summary.md)（四路编排 + 采购薄别名的总账）
- [变更 SSOT：M2-2a 采购实体解析](../changes/2026-11-20-m2-2a-entities-search/summary.md)
- [变更 SSOT：M2-2b 受控邻接](../changes/2026-11-20-m2-2b-graph-neighbors/summary.md)
- [变更 SSOT：M2-3 采购文档检索](../changes/2026-11-20-m2-3-documents-search/summary.md)
- [变更 SSOT：M2-1 Evidence 契约](../changes/2026-11-20-m2-1-evidence-contract/summary.md)
- [变更 SSOT：M4-3 知识检索页](../changes/2026-11-21-m4-3-knowledge-catalog/summary.md)
