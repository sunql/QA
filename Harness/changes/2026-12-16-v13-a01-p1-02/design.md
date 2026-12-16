# A01 · P1-02 统一知识检索接入 —— 设计（design）

## 1. 范围与不做的事

**做**：把 Chat / Agent / API 三条入口**接到**批次 2 的统一编排层上，并把
「取多少、怎么排、结果完不完整、失败成什么样」这四件事**收敛到一处口径**。

**不做**（明确划界）：

| 不做 | 理由 |
|---|---|
| 不新建召回实现 | 复用 `searchProcurementDocuments` / `RagService` / 既有闸 |
| 不重写权限判定 | 复用 `permission.resolveKnowledgeScope` + 既有密级/目录/指针闸 |
| 不全局打开任何开关 | `ENABLE_KNOWLEDGE_FACADE` **保持默认关**；统一编排只由**入口级旁路**开启 |
| 不改 `chat_service.py` / `chat_stream_query.py` | **A02 独占**（总控 §4 共享边界） |
| 不动本体路（Facade 两行） | 语义级变更 ⇒ 本体路默认**不参与**（`UNIFIED_RETRIEVAL_ONTOLOGY` 默认关） |
| 不做迁移 | 零 DDL / 零新表 / 零新列 |

## 2. 候选方案对比（设计评审）

### 方案 A：直接在三个入口改调用（无旁路）

把 `searchProcurementDocuments(...)` 换成 `UnifiedRetrievalService().retrieve(...)`。

- 优点：改动最小、无新概念；
- 否决理由：**没有回退点**。统一编排一旦出问题，只能 `git revert` 或再发一版；
  且默认态就会改变**所有**用户的检索口径（回归面无法评估）。

### 方案 B：入口级旁路 + 旧路径保留（本包采用）

新增一层薄适配 `services/knowledge/entry_adapter.py`：入口调适配层，适配层按
**入口开关**决定走统一编排还是**原来那条**检索。

- 优点：① 旁路关 ⇒ **旧路径调用形态逐字不变**（连替身测试的函数签名都不用改）；
  ② 回退 = 逐入口关开关（**不发版**）；③ 三个入口**共用**一处口径；
- 代价：多一层间接；入口与统一编排之间多一个注入点（`documentSearchFn`）。

### 方案 C：把统一编排塞进 `searchProcurementDocuments` 内部

让既有检索函数自己决定要不要走统一编排。

- 否决理由：① **污染既有函数**（七处调用方共享同一入口语义）⇒ 无法逐入口灰度，
  与任务书「逐入口关闭新适配」的回退要求冲突；
  ② 旧调用方会**被动**改口径（连 Chat 以外的人也一起变）。

### 方案 D：全局开关（复用 `ENABLE_KNOWLEDGE_FACADE`）

- 否决理由：任务书明写「**禁止全局打开**」；且 Facade 开关的语义是「知识编排面
  是否对外存在（404）」，与「检索是否走统一编排」**不是一件事** ⇒ 语义混用。

**最终决定**：**方案 B**，并额外加**用户白名单**（灰度到人而不是灰度到全量）。

## 3. 分层与数据流

```
   三个入口（Chat / Agent / API）
        │  各自既有开关（CHAT_DOC_CONTEXT 等）+ 入口旁路开关
        ▼
  ┌──────────────── entry_adapter.retrieveEntryEvidence ────────────────┐
  │  ① 旁路关 ⇒ 旧路径（searchProcurementDocuments，形态逐字不变）      │
  │  ② 旁路开 ⇒ 统一编排：                                              │
  │       scope（一次）→ 预算（topK×5，可再扩召）→ 文档路（既有闸）      │
  │       → 融合（秩融合 + 稳定键）→ 状态（四类可区分）→ 不完整标记     │
  │  ③ 编排层异常 ⇒ 回落旧路径（增强项不许把问答打挂）                  │
  └──────────────────────────────────────────────────────────────────────┘
        │  EntryRetrieval（证据 + outcome + 计划 + 是否不完整）
        ▼
   各入口原有返回形状（Chat 注入块 / ToolResult / 证据列表）
```

**关键不变量**：过滤仍在既有闸里 ⇒ **扩召不扩大权限**（由构造保证）。

## 4. 数据契约

### 4.1 入口旁路（`entry_adapter`）

| 开关 | 默认 | 作用 |
|---|---|---|
| `CHAT_DOC_CONTEXT_UNIFIED` | **关** | Chat 入口走统一编排 |
| `AGENT_PROCUREMENT_UNIFIED` | **关** | Agent 工具走统一编排 |
| `PROCUREMENT_DOCUMENTS_UNIFIED` | **关** | API 入口走统一编排 |
| `UNIFIED_RETRIEVAL_USER_WHITELIST` | 空 | 非空 ⇒ **只有名单内**用户走新路径 |
| `UNIFIED_RETRIEVAL_ONTOLOGY` | **关** | 本体路（语义发布面）参与统一编排 |
| `UNIFIED_ROUTE_TIMEOUT_SECONDS` | 30 | 单路召回超时（软超时） |

入口上限（**对齐既有，不许放大**）：Chat ≤ 3 / Agent ≤ 20 / API ≤ 20。

### 4.2 状态口径（`EntryRetrieval.outcome`）

优先级（**取最严重信号**）：`DENIED` > `TIMEOUT` > `DEGRADED` > `PARTIAL` >
`BUDGET_EXHAUSTED` > `EMPTY` > `OK`。

⚠️ **对外话术**里「受限」与「无命中」**仍然相同** ⇒ 不泄露「存在但无权」。

### 4.2.1 域可见性闸的**边界**（review HIGH-2 后的定论）

| 层 | 授权来源 | 域不可见时 |
|---|---|---|
| **文档路** | **文档级密级闸**（`document_clearance`）——旧路径同口径 | **照跑**（不因域不可见返空） |
| **本体路**（语义发布面按域组织） | 域可见性（`KnowledgeScope.isDomainVisible`） | route 级 `DENIED`；整体记 `DEGRADED`（`domainVisible=False`） |
| 纯域级查询（只配本体路） | 域可见性 | 整轮 `DENIED`（无文档路可回落） |

⇒ 「旁路只改取多少、怎么排，**不改能看什么**」这条纪律**只在文档路上成立**
（文档路与旧路径同口径）；本体路是**域级**语义，域不可见就该拒。

### 4.2.2 权限口径不可解析 ⇒ **fail-closed**（review M3）

`resolveKnowledgeScope` 失败 ⇒ 抛 `KnowledgeScopeError` ⇒ 适配层返回
**空 + `DEGRADED`**，**不回落旧口径**（回落 = 跳过域级授权 = fail-open）。

### 4.2.3 路选择（review M1）

本体路**无法消费文档侧收窄**（`documentTypes`/`entityKeys`/`effectiveAt` 在
Facade 请求里没有对应字段）⇒ **带文档侧收窄 ⇒ 只走文档路**。

### 4.3 扩召与无进展（`unified_retrieval._expandLoop`）

- 窗口：`fetchK = topK × 5`（既有 `planExpansion`），**预算 = 扩召可达的最大窗口**；
- 触发再扩召的三个条件同时成立：交付条数不足 **且** 上一窗口**被填满**（库里还有更多）
  **且** 预算还有余地 **且** 轮数未超上限（3）；
- ⚠️ **软超时的边界**（review M4）：`asyncio.wait_for` 只能中断**会 await** 的路；
  真实 Milvus 调用是**同步阻塞**的 ⇒ 超时只能在它返回**之后**才被观察到；
- **无进展停止**：一轮扩召**没有带来任何新候选**（候选重复）⇒ 立即停止，
  标记「结果可能不完整」（X01）——**不许无限翻页，也不许静默当作「就这些」**。

### 4.4 稳定键（`fusion.stableKey`）

`种类 / 引用 / 版本 / 发布 / 片段 / 内容指纹`：

- **版本**：`version` 缺省回退 `release_version`；
- **发布**：`release_id` ⇒ **不同发布版的同一条知识不互相覆盖**；
- **不含通道** ⇒ 同一知识被多路召回时**合并**（保留来源通道集合）。

## 5. 与既有接口的兼容

- `chat_document_context.buildDocumentContext(...)` **签名与返回逐字不变**（薄包装）；
  新增 `buildDocumentContextResult(...)` 返回「注入块 + 实际检索结果」；
- `agent_tools_procurement` 三个 handler 的**返回形状不变**
  （`data.evidence` 仍是 `KnowledgeEvidenceRead` 的 JSON）；
- `procurement_knowledge_documents` 的**响应契约不变**（仍是 `list[KnowledgeEvidenceRead]`），
  **404 门禁与请求参数约束原样保留**；
- `searchProcurementDocuments` 的签名**未改**（新增能力以新参数/新模块落地）。

## 6. 迁移决定

**零迁移、零 DDL、零新表、零新列**（本包只加服务层模块 + 测试 + 脚本）。
不抢占任何迁移编号。

## 7. 风险与边界

| 风险 | 说明 | 处置 |
|---|---|---|
| 统一编排把**本体语义结果**混进答案/工具输出 | 语义级变更（不只是多取几条） | 本体路**默认关**，需显式打开 |
| 扩召让**取数成本**上升（3 → 15） | Milvus 取数变多 | 扩召倍数与预算封顶；取数窗口可观测（`route-diff.csv`） |
| 编排层异常**炸掉问答** | 增强项失败不许带崩主流程 | 适配层捕获 ⇒ 回落旧路径 + 显式标记降级 |
| 入口旁路被**顺手全局打开** | 违反任务书「禁止全局打开」 | 三个开关默认关 + 白名单 + 文档与本档案登记 |
