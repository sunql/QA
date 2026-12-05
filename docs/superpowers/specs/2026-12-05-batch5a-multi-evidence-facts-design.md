# 批 5a：多证据 / 撤回语义（交付 4 设计原意）—— 设计

> 2026-12-05。V0.1 设计稿 §5 Neo4j 行「业务事实可用独立节点挂多个证据，带文档版本及图谱批次
> 引用」「支持多份文档证明同一事实。发布及撤回按证据范围处理，保留其他文档的有效证据」+
> §7 交付 4 验收「同一关系有多份证据时，撤回一份只移除对应证据」的补齐。
>
> **批 4a 挂账**：Clause 节点 key = `{document_id}:v{version_id}:{clause_no}` ⇒ **文档私有**，
> 「多份文档证明同一合同条款」在图里表现为 N 个互不相干的节点，撤回一份即节点消失，**无法**
> 表达「另一份文档仍证明同一事实」。

## 目标

1. **事实节点跨文档共享**：同一业务事实（如「供应商 X 与我方就 Y 产品的合同 Z」）在图里只有**一个**
   事实节点，多份文档（原件、扫描件、补充协议）各挂**一条证据边**指向它。
2. **撤回按证据范围**：撤回一份文档 ⇒ 只移除**该文档的证据边**；事实节点与其他文档的证据**保留**。
3. **证据可回溯**：事实节点上可查「哪些文档证明它」（证据列表：documentId/versionId/pageNumber/blockIds），
   图内即可完成「事实 → 证据 → 原文位置」。

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `app/services/contract_graph_service.py:70-75` | `clauseGraphKey = {document_id}:v{version_id}:{clause_no}` ⇒ 文档私有 |
| `contract_graph_service._writeClauseGraph` | 写 `Contract`（key=document_id）+ `Clause` 节点 + `HAS_CLAUSE` 边（边属性仅 evidenceHash/versionId） |
| `app/infrastructure/neo4j_client.py:760-782` | `listClauseNodes` 返回节点自身属性（documentId/pageNumber/blockIds 在**节点**上） |
| `neo4j_client.py:784-800` | `deleteClauseNodesByDocumentId` 按节点 `documentId` 属性 DETACH DELETE ⇒ 删文档即删节点 |
| `app/services/knowledge/clause_evidence.py` | GRAPH 路条款证据：从节点属性取锚点 |
| 生产图谱 | **无任何 `Clause` 节点**（批 4a 未部署）⇒ 模型可干净重构，无存量迁移 |

## 模型

```
(:Contract {key: document_id})                     # 文档级锚点（不动）
    -[:EVIDENCED_BY {documentId, versionId, pageNumber, blockIds, evidenceHash}]->
(:Fact {key: fact_key, factType, name, clauseType, amount, date, counterparty, evidenceCount})
```

- **证据边** `EVIDENCED_BY` 承载**文档维度**的锚点（documentId/versionId/pageNumber/blockIds/evidenceHash）；
  边身份 = **(documentId, versionId)**：同文档不同版本各自留证据，旧版候选晚确认不会把锚点回写成旧版。
- **事实节点** `Fact` 承载**业务事实**的稳定属性 + `evidenceCount`（证据条数）。
- 事实键 `fact_key`：**业务语义键**，与文档无关 ⇒ 不同文档指向同一事实节点。

### 事实键

`fact_key = f"{contractScope}#{clauseNo or clauseOrdinal}"`，其中 `contractScope` 取合同业务身份：

| 情形 | contractScope |
|---|---|
| 候选行有 `contract_no`（新增抽取字段，来自合同编号/标的） | 规范化后的合同编号，如 `ht-2026-1205-001` |
| 无合同编号（含 counterparty 缺失） | `doc-{document_id}` ⇒ **文档私有**（单证据，语义安全） |

- 规范化：小写、去空白与 `_`、**`/` 归一为 `-`**、保留连字符（`HT_2026/1205-001` → `ht-2026-1205-001`）、截断到 64 字符。
- **不再用 counterparty 作跨文档回落**：同一供应商可能有多份独立合同，同号条款会被误并为同一事实。缺合同编号时直接文档私有——放弃跨文档共享，换取不误并。
- `clauseNo` 缺失时用**候选 id 作为条款序号**（`clauseOrdinal`）：scope 强制 `doc-`，clausePart=`o{id}` ⇒ 同文档不同条款不同键、跨文档不共享（安全兜底）。

### 事实键的来源问题（重要取舍）

要让「同一事实」跨文档识别，**必须有一个跨文档稳定的业务标识**。选项：

| 标识 | 可得性 | 评价 |
|---|---|---|
| 合同编号 | 需从合同正文抽取（LLM） | ✅ 天然跨文档稳定；已在 4a 抽取管线内，扩一个字段成本低 |
| 合同编号 + 对方 + 金额 | 需抽取 | 更精确，但抽取噪声大 |
| 条款文本哈希 | 已有 `content_hash` | ❌ 不同合同的同款条款（常见模板）会误并 ⇒ 不可作为唯一键 |
| 文档 id | 已有 | ❌ 正是当前的缺陷根因 |

**裁决**：事实键以**合同编号**为唯一跨文档标识（4a 抽取管线扩一个 `contract_no` 字段）；
缺合同编号 ⇒ 文档私有。**不再**用 `{counterparty}+{合同类型}` 作次级回落（终审裁决 I2：
同供应商多份独立合同会被误并）。条款文本哈希**只做辅助校验**（同一 fact 的多条证据若
`clauseType`/`amount`/`counterparty` 冲突 ⇒ 记 warning，不阻止入图）。

## 撤回语义

- 撤一份文档 ⇒ `MATCH ()-[e:EVIDENCED_BY]->(f:Fact) WHERE e.documentId = $docId` ⇒ 删**该文档全部版本证据边**
  ⇒ 逐边 `f.evidenceCount - 1`；归零 ⇒ 删除事实节点（否则留空事实）。
- **发布补偿**：commit/中途失败只删**本次新增的那条证据边**（按 documentId+versionId 探测/删除）；
  预存在的边绝不删；事实属性 `ON CREATE SET`（后续发布不改写既有事实）。
- 实现须**幂等**：删同一文档两次 ⇒ 第二次无副作用（`evidenceCount` 不得变负）。
- 边删除与计数更新必须在**同一 Cypher** 内完成（避免中间态）。

## 组件

| 组件 | 职责 |
|---|---|
| `app/domain/graph_allowlist.py` | 新增 `FACT_LABELS = {"Fact"}`、`FACT_RELATION_TYPES = {"EVIDENCED_BY"}`（与既有 `BUSINESS_*` 分开：事实节点不是业务实体） |
| `app/infrastructure/neo4j_client.py` | `upsertFactNode`、`linkFactEvidence`、`deleteEvidenceByDocument`（删边+计数−1+归零删事实）、`listFacts`（读事实+证据聚合） |
| `app/services/contract_graph_service.py` | 事实键计算（`buildFactKey`）+ 入图编排（Contract 锚点 → Fact 节点 → EVIDENCED_BY 边） |
| `app/services/contract_clause_service.py` | 抽取时产出 `contract_no`（新增候选列） |
| `app/services/knowledge/clause_evidence.py` | GRAPH 路读**事实 + 证据**（证据边属性里的页/块锚点，不再取节点属性） |

## 数据模型（迁移 0195）

```
contract_clause_candidate
  + contract_no  String(64) NULL     -- 合同编号（抽取所得；事实键主标识）
```

（Fact 节点在 Neo4j，不落 PG；PG 只存候选与抽取产物。）

## 失败与边界

| 情形 | 行为 |
|---|---|
| 抽取无合同编号 | 直接文档私有（单证据），语义安全；不按 counterparty 跨文档共享 |
| 同一 fact 的两条证据属性冲突（金额不同） | 记 warning，保留两条证据（**不做自动仲裁**——人工复核在候选层做） |
| 删文档时图不可达 | warning + `_graphDeleteFailed`，DB 删除照常（既有语义） |
| 撤回时 evidenceCount 已归零 | 幂等：无副作用，不变负 |
| 事实节点无证据（历史脏数据） | 读取时跳过（`evidenceCount <= 0` 不产出证据） |

## 测试与验收

- **事实键**：同一合同编号 + 条款号 ⇒ 相同 fact_key；不同合同编号 ⇒ 不同；
  无合同编号 ⇒ 文档私有（即使 counterparty 相同，两文档也不同键）。
- **入图**：两文档同事实 ⇒ 图里 **1 个** Fact 节点 + **2 条** EVIDENCED_BY 边，`evidenceCount=2`。
- **撤回**：撤其中一份 ⇒ 该边消失、`evidenceCount=1`、Fact 节点与另一条证据**仍在**；撤第二份 ⇒
  `evidenceCount=0`、Fact 节点删除。
- **幂等**：重复撤同一文档 ⇒ 计数不变、不为负。
- **检索**：GRAPH 路条款证据返回**事实 + 其证据列表**（含各证据的页/块）。
- **不误删**：撤文档 A 不影响文档 B 的事实与证据。
- 真栈：上传两份「同合同号」的合同文档 → 图里 1 个事实节点 2 条证据 → 撤一份 ⇒ 事实仍在。

## 明确不做

- 事实的自动仲裁/去重/合并（冲突只 warning）；
- 合同级事实（合同本身作为共享事实）——本批只做**条款事实**；
- 事实版本（同一事实的多版语义）；
- 证据边的双向检索（只按文档撤回与按事实聚合）；
- 图谱写入批次台账（`graphBatchId` 先写进证据边，不建批次表）。

## 任务切分（7 任务）

1. **T1** 白名单 + Neo4j 事实读写原语（upsertFact/linkEvidence/deleteEvidence/listFacts）
2. **T2** 事实键计算 + 候选表 `contract_no` 列（迁移 0195）+ 抽取管线扩字段
3. **T3** 入图编排改造（Fact + 证据边，替代文档私有 Clause）
4. **T4** 撤回语义（删证据 + 计数 + 归零删事实；接入 deleteDocument）
5. **T5** GRAPH 路检索改造（事实 + 证据聚合）
6. **T6** 端到端 + A5 回归
7. **T7** 文档收口

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §5、§7
- 批 4a：`Harness/changes/2026-12-05-batch4a-graph-pilot/summary.md`（Clause 节点与挂账）
- 批 4b：`Harness/changes/2026-12-05-batch4b-multimodal/summary.md`
