# 批 4a：图谱试点（供应商—合同—条款）—— 设计

> 交付 4 第一批。决策已定（用户确认）：**两批切分**（4a 图谱试点 / 4b 多模态）/
> **LLM 抽取+人工复核**（候选→四眼→发布入图）/ **音视频排除**（写入「不做」清单）。

依据：缺口分析 `2026-12-05-delivery4-graph-multimodal-gap-analysis.md`（G1-G5）；设计稿 V0.1 §5 Neo4j 行、
§6.5、§7 交付 4。批 3a/3b 底座：引用锚点 versionId/pageNumber/blockIds、发布链 VERIFIED→指针。

## 目标（按依赖顺序）

1. **T1 本体合同/条款类种子**（G1）：`ontology_class/property` 加 Contract/Clause 类与属性
   （**纯数据**：INSERT 种子 + syncOntologyNodes；类字段对齐抽取目标：条款号/类型/金额/日期/义务描述/页码锚点）
2. **T2 删除语义修复**（G2 前置）：`deleteDocument` 补清 `document_entity_relation` 行 + Neo4j 孤儿
   （Contract/SIGNED 按 document_id 反查删除）——**既有缺陷先修**，否则证据节点时代孤儿越积越多
3. **T3 抽取候选域**（G3）：新表 `contract_clause_candidate`（迁移 0192）——候选五态状态机
   （照 G3/G4 模式：CANDIDATE/NEEDS_EVIDENCE/ACCEPTED/REJECTED/MERGED）+ evidence_refs 非空约束
   + confidence + 页码/块锚点字段 + 四眼审核字段
4. **T4 LLM 条款抽取管线**（G5）：文档发布链完成（指针非空）后 Worker 触发（或手动）→ LLM 按块抽取
   （合同→供应商/条款/义务/金额/日期，**每个候选带 pageNumber+blockIds 锚点**）→ 候选落表
   （歧义/低置信标记 NEEDS_EVIDENCE）
5. **T5 复核 API + 发布入图**（G3/G4/G2）：候选复核端点（admin）确认/拒绝 → 确认后发布入图：
   Clause 节点（本体类约束）+ 事实关系（Contract—[HAS_CLAUSE]→Clause；供应商既有 SIGNED 不动）
   + **证据引用**（Clause 节点带 versionId/pageNumber/blockIds 属性——G4 桥接的图侧终点）
6. **T6 引用锚点↔图谱桥接**（G4）：`KnowledgeEvidenceSourceRef` 的 GRAPH 通道字段（object/recordKey）
   回填——引用可反查图节点
7. **T7 前端复核面**（最小）：候选列表/详情（带锚点跳原文）/确认/拒绝——照 DiscoveryReviewPage 模式缩版
8. **T8 端到端验证收口**

## 核心设计决策

### 触发时机（设计稿时序）

设计稿 §6 时序图：「W→W: 按策略构建和验证图谱证据」在向量发布之后。落地：
**文档发布链完成（published_index_run_id 非空）后，Worker 自动触发 LLM 抽取**（幂等：同版本已有候选则跳过）；
复核与发布是**人工后续**，不阻塞管线。

### 证据节点模型

- **Clause 节点**：`key = {document_id}:{clauseNo or seq}`，属性含 `documentId/versionId/pageNumber/blockIds/clauseType/amount?/date?/text?`（版本+页+块锚点齐备 ⇒ 追溯终点在图内）
- **事实关系**：`Contract—[HAS_CLAUSE {evidenceHash, versionId}]→Clause`——同文档同条款多版本 = 多节点（版本区分），**不做跨版本合并**（合并语义另批）
- **证据与发布**：候选 ACCEPTED 才入图（「合规确认后发布事实」）；REJECTED 候选永不入图

### 删除语义（T2 修复 + T5 补全）

- T2 修复：`deleteDocument` 补清 `document_entity_relation`（DB 行）+ Neo4j `Contract`(key=document_id)/SIGNED 边（孤儿清理）
- T5 补全：文档删除时**同步清 Clause 节点**（按 documentId 属性反查）——证据删除语义 = 「删文档移除其全部证据与事实节点；多文档共指的事实节点保留，仅移除对应证据关系」（试点期事实节点为文档私有，共指语义批 4b/后续）

### 抽取锚点（LLM 输出契约）

LLM 必须对每个候选输出 `pageNumber` + `blockIds`（引用当时版本的块锚点）——prompt 要求模型引用输入块编号，
后端校验锚点必须存在于输入块集合（**幻觉锚点拒绝**）。

## 数据模型（迁移 0192）

```
contract_clause_candidate
  id                BigIntPk
  catalog_id        BigIntFk → document_catalog（RESTRICT）
  version_id        BigIntFk → document_version（RESTRICT）——抽取当时版本
  status            CHECK IN ('CANDIDATE','NEEDS_EVIDENCE','ACCEPTED','REJECTED','MERGED')
  clause_no         String(64) NULL      -- 条款号（如 5.2）
  clause_type       String(32)           -- obligation/penalty/payment/date/other
  title             String(255)
  content           Text                 -- 条款正文
  content_hash      String(64)           -- sha256 hex（幂等键成员）
  amount            String(64) NULL      -- 金额（抽取原文）
  effective_date    String(32) NULL      -- 日期（抽取原文）
  counterparty      String(255) NULL     -- 供应商（抽取原文，与 BusinessEntity key 对照）
  page_number       Int NULL             -- 锚点
  block_ids         JSONB                -- 锚点（数组）
  confidence        Float NULL           -- LLM 置信
  llm_model         String(64)           -- 抽取模型
  evidence_refs     JSONB                -- 非空约束（照 G3/G4：引用当时版本的证据）
  extracted_by      String(64) NULL      -- 抽取触发人（四眼对照；NULL ⇒ Task 5 必须显式拒绝复核缺省）
  reviewed_by       String(64) NULL      -- 四眼：reviewed_by != extracted_by
  reviewed_time     DateTime NULL
  -- 幂等（同版本重抽取不重复）。clause_no 可空 ⇒ 用**表达式唯一索引**
  -- (version_id, COALESCE(clause_no,''), content_hash)：普通 UNIQUE 会把
  -- NULL 当互不相等，幂等失效（先例：0166 uq_discovery_profile_scope）。
  UNIQUE INDEX (version_id, COALESCE(clause_no,''), content_hash)
```

## 影响面

- 迁移 0192（新表）；本体种子（纯数据）；Neo4j 证据节点（无 schema 迁移，图侧无 DDL）
- Worker：发布链后触发抽取（幂等守卫）
- 新 service：`contract_clause_service.py`（抽取编排+复核）+ `contract_graph_service.py`（入图）
- 前端：候选复核页（缩版 DiscoveryReview）
- LLM：新 prompt（条款抽取）——走既有 LLM service（记录 token）

## 明确不做（批 4b/后续）

- PPT 图片提取 / OCR 通用化 / PDF 扫描页图片对象（批 4b）
- 音视频（排除）
- 跨版本条款合并/共指（事实节点文档私有）
- 页内高亮
- 非合同类文档抽取（试点限 CONTRACT 文档类型）

## 测试与验收（设计稿 §7 交付 4 口径）

- 候选流水线：状态机全路径 + evidence_refs 非空 + 四眼
- LLM 抽取：锚点幻觉拒绝 + 幂等 + 失败不阻塞管线
- 入图：Clause 节点 + HAS_CLAUSE + 证据属性（versionId/pageNumber/blockIds）；REJECTED 不入图
- 删除语义：删文档 ⇒ Clause 节点/关系/document_entity_relation 零残留
- 追溯：图内 Clause 节点属性直接含页码/块锚点（无需跨库 join）
- 端到端：上传合同 → 发布 → 抽取候选 → 人工确认 → 入图 → **从关系追溯到页和条款**（图内属性直达）
