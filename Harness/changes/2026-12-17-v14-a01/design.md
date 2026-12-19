# A01 · V1.4 统一检索与业务域隔离 —— 设计评审

## 1. 需求（用户视角、可测量）

1. **三个业务入口必须真正消费检索结果**：拿到「查不动（超时 / 降级 / 预算封顶）」时，
   用户与模型必须能把它与「查不到（零命中）」**区分开**；拿到有依据的结果时，
   **必须标不完整**（不许把「这一路慢」读成「库里就这些」）。
2. **受限与无命中对外同词**：不许让探测者得到「存在但你没权限」的信号。
3. **跨组织同名对象必须隔离**（W1 优先项）：用 D01 角色快照建夹具，
   资产键**不含 datasourceId** ⇒ 必须带 `database` 段比对。
4. **向 A02 提供四种返回**：检索结果 / 拒绝 / 空结果 / 部分成功。

## 2. 候选方案对比

### 2.1 「入口是否消费返回值」的处置

| 方案 | 优点 | 否决 / 采纳理由 |
|---|---|---|
| **A. 改 `EntryRetrieval` 的形状**（加字段、把状态塞进 evidence） | 一次改完 | **否决**：evidence 是 `KnowledgeEvidenceRead`（对外契约）⇒ 往里塞状态会污染契约且破坏三个入口的证据语义 |
| **B. 入口各自读 `retrieval.outcome` 并各自决定怎么表达** | 最小 | **否决**：三份表达 ⇒ 迟早漂移；且 DENIED/EMPTY 的「同词」纪律必须有**唯一**实现处 |
| **C. 入口层加一个统一的「对外状态词」函数（`publicStatusOf`）+ 各入口按各自载体承载** | 单一词表 + 各入口零破坏 | **采纳**：词表只有一份（不漂移）；承载方式按入口契约选（注入块 / 工具 data / 响应头）⇒ **对外契约零破坏** |
| **D. 把状态做成对外 API 响应体的新字段** | 消费者最直观 | **否决**：响应体是冻结契约（`list[KnowledgeEvidenceRead]`）⇒ 破坏性变更 ⇒ 违反 V1.3 冻结 |

### 2.2 「普通超时标不完整」的载体

| 方案 | 优点 | 否决 / 采纳理由 |
|---|---|---|
| **A. 只在服务端日志记** | 零改动 | **否决**：任务书要求「**输出**有依据的结果并标不完整」⇒ 用户/模型看不到 ⇒ 等于没做 |
| **B. 在注入块 / 工具话术 / 响应头三处各写一句** | 立刻可见 | **采纳**（与 2.1-C 配套）：三处**措辞同源**（同一函数生成），载体不同 |
| **C. 改 prompt 模板（`answerPromptSection`）** | 集中 | **否决**：该函数在 `chat_service.py`（**A02 的文件**）⇒ 越界改他人主责文件 |

### 2.3 向 A02 提供四返回的**接法**

| 方案 | 优点 | 否决 / 采纳理由 |
|---|---|---|
| **A. 改 A02 的 `retrieval_execution_port.py`，让协调器直接调 `retrieveEntryEvidence`** | 一处 | **否决**：A02 的文件是**他人主责** ⇒ 总控要求「其它包需要改同文件时，先给失败测试或接口需求」⇒ 越界 |
| **B. A01 侧实现 A02 的 `RetrievalPort` 协议（A02 的模块**不动**）** | 零越界 | **采纳**：A02 的模块 docstring 本就写明「A01 合并后，把 `RetrievalPort` 的实现指向 `entry_adapter.retrieveEntryEvidence`」⇒ 本模块就是那句话的落地 |
| **C. 新写一套 A01↔A02 的 DTO** | 隔离 | **否决**：字段名本就对齐（A02 自述「字段对齐 A01 `EntryRetrieval`」）⇒ 再造一套必漂移 |

### 2.4 跨组织同名的隔离落点

| 方案 | 优点 | 否决 / 采纳理由 |
|---|---|---|
| **A. 给 `document_catalog` 加 `datasource_id` 列 + 检索时按数据源过滤** | 彻底 | **否决（越界）**：schema 变更属 **D02 / D03 / C02**；且 A01 只独占「检索」不独占「文档生命周期」⇒ 总控要求先给接口需求 |
| **B. 给 `document_entity_relation.entity_key` 塞 database 段** | 复用现有比对 | **否决**：写入点有 6 处、键的语义空间是「本体 / 业务对象」⇒ 改键格式会污染既有抽取链（本体类名 / 指标名 / 企业编码） |
| **C. **取证 + 固化现状 + 交接口需求给归属包** | 边界清楚、零越界 | **采纳**：A01 独占检索 ⇒ 检索侧能证明的**结论**（哪一层隔离、哪一层不隔离）由本包负责；schema 侧的修复由归属包落地 |
| **D. 在召回层把 `database` 段补回比对** | 纵深更好 | **否决（本次不做）**：该函数是**纵深第二层**（自述「不是安全边界」），隔离实际由「授权集按 `datasource_id` 收窄」保证；改动会波及 `object_workbench_access` 的跨源并集口径 ⇒ 属 D01 的既有设计，登记给 D01 评估 |

## 3. 最终设计

### 3.1 对外状态词表（单一实现处）

`entry_adapter.publicStatusOf(retrieval) -> "OK" | "NOT_VISIBLE" | "INCOMPLETE"`

| 内部 `outcome` | 对外 | 理由 |
|---|---|---|
| `OK` | `OK` | 命中且完整 |
| `EMPTY` | `NOT_VISIBLE` | 查了，没查到 |
| `DENIED` | `NOT_VISIBLE` | **与 EMPTY 同词** ⇒ 不泄露存在性 |
| `TIMEOUT` / `DEGRADED` / `PARTIAL` / `BUDGET_EXHAUSTED` | `INCOMPLETE` | 「查不动」≠「查不到」 |
| `LEGACY` | `OK` / `NOT_VISIBLE` | 旧路径无状态口径 ⇒ 按有无证据判 |

⚠️ `incomplete=True` **优先于一切**（预算封顶 / 扩召无进展也会变成「可能不完整」）。

### 3.2 三个入口的承载方式（对外契约零破坏）

| 入口 | 承载 | 破坏性 |
|---|---|---|
| Chat | 注入块末尾追加「⚠️ 本次检索结果可能不完整……」 | 无（prompt 内部；默认态逐字不变） |
| Agent | `ToolResult.data` 新增 `retrievalStatus` / `retrievalIncomplete` / `retrievalIncompleteReason` + `answer` 话术尾巴 | 无（`data` 是自由 dict ⇒ 增量） |
| API | 响应头 `X-Retrieval-Status` / `X-Retrieval-Incomplete` | 无（**响应体不变**） |

### 3.3 四返回契约（A01 → A02）

`entry_retrieval_port.py`：`EntryRetrievalPort` 实现 A02 的 `RetrievalPort`；
`toRetrievalResult()` 逐字段映射；`summarizeOutcome()` 给落盘用的脱敏摘要。
详见专项 `four-return-contract.md`。

### 3.4 角色边界取证（按层）

| 层 | 隔离机制 | 本包动作 |
|---|---|---|
| 资产 / 授权层 | 资产键含 `database` 段 + 授权行 `datasource_id` 列 | **取证**（PASS） |
| 召回候选层 | `filterClassesByAssetKeys` 丢弃 `database` 段 | **取证 + 固化现状**（纵深不足） |
| 执行层 | 整串比较（`EffectiveAssetAccess.allowsAsset`） | **取证**（PASS） |
| 域层 | 域按主组织隔离（`deriveVisibleDomains` / `narrowDomainsByOrgs`） | **取证**（PASS） |
| 文档层 | **无组织 / 数据源维度** | **取证 + 固化现状 + 交接口需求**（缺口） |

## 4. 依赖注入点

| 注入点 | 用途 |
|---|---|
| `entry_adapter.retrieveEntryEvidence(..., documentSearchFn=...)` | 入口自带检索实现（单测替身走同一入口） |
| `unified_retrieval.UnifiedRetrievalService(scopeResolver=..., documentRoute=..., ontologyRoute=...)` | 编排层替身 |
| `scripts/v14_a01_route_diff.py` 的 `_stubSearch` / `_scopeStub` | 对照测量的替身召回 / 替身权限口径 |
| `app/tests/_v14_a01_support.patchVectorRecall` | 真实 PG 用例的向量召回替身（**不写 Milvus**） |
