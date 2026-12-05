# 交付 4（图谱与多模态扩展）缺口分析 —— 2026-12-05

依据：V0.1 设计稿 §5 Neo4j 行、§7 交付 4（「供应商—合同—交付条款试点，再纳入 PPT 和图片等」）；
现状探查（2026-12-05，全量只读核查，证据 file:line 见探查报告）。定位：V0.1 四阶段前三阶段已完成
（批 0/1/2a/2b-i/2b-ii/2b-iii/3a/3b + 尾项），本分析覆盖阶段 4 全部缺口。

## 一、现状底座（可复用部分）

| 项 | 现状 | 复用价值 |
|---|---|---|
| Neo4j 业务实体图 | BusinessEntity 白名单 6 种 label（Supplier/ItemMaster/PO/Receipt/IQC/**Contract**）+ 6 种关系（SUPPLIES/CONTAINS/GENERATES/INSPECTED_BY/SIGNED/PLACES）；批量 MERGE 写路径、MATCH 防孤立、遍历 API 齐备；真实数据 ~51 万节点/35 万供应对 | ✅ 实体图基础设施就绪，Contract label 已在白名单 |
| 本体图 | Class/Property/Metric/KpiCatalog 四 label；syncOntologyNodes；发布镜像（Release* + 台账 + 写目标闸门）——**带版本/批次入图的形态先例**（release_id/mirror_of/manifest_hash） | ✅ 「带批次引用入图」模式可参照 |
| document_entity_relation | 文档级 doc→entity 关联（0164 无外键，应用层校验）；被图（SIGNED 边来源）与检索（entity hints）双消费 | ✅ 文档级证据链底座就绪；页/条款粒度需在此之上加 |
| G3/G4 发现流水线 | 候选五态状态机 + evidence_refs 非空约束 + confidence + 四眼审核 + 发布出口唯一——「候选→证据→确认→发布」模式成熟（但绑定本体域） | ✅ 模式可复制到合同条款抽取域 |
| KPI 图先例 | 「向量只为 PUBLISHED 建，图节点全状态保留（DRAFT/DEPRECATED）」 | ✅ 全状态建节点/发布面过滤的先例 |
| /ocr-image sidecar | b64 进/文本出，per-image fault；唯一调用方 Excel Worker | ✅ OCR 缝可复用，需通用化 |
| PPTX 适配器 | 页级原生提取：标题/正文/表格块（页号=幻灯片序号） | ✅ 文本/表格就绪；图片部分缺失 |
| 3b 引用锚点 | citations 带 versionId/pageNumber/blockIds（版本+位置齐备） | ✅ 追溯终点的一半已在引用侧 |

## 二、缺口清单（按设计要求，等级：就绪/部分/缺失）

### G1 — 本体合同/条款类定义【缺失】
`ontology_class` 无 Contract/条款类（grep `clause|条款` 零命中）；Contract 仅以 BusinessEntity label +
文档类型枚举存在。「以本体约束合同、条款及关系」需先建类与属性（本体表/syncOntologyNodes/SUBCLASS_OF
基础设施齐备，纯数据工作 + 种子）。

### G2 — 证据节点模型 + 按证据删除语义【缺失】
- 业务事实「独立节点挂多个证据，带文档版本及图谱批次引用」——证据节点模型无；
- 「撤回一份只移除对应证据」——按证据删除语义无；现状删文档**不触 Neo4j 也不清 document_entity_relation**（0164 无外键）⇒ **孤儿 Contract/SIGNED 残留**（这是既有缺陷，交付 4 必须先修）；
- Neo4j 业务边唯一属性 `source` 字符串，节点仅 key/code/name/source ⇒ **图内无页/条款锚点**，追溯需跨库 join。

### G3 — 抽取候选流水线（合同条款域）【部分→需新建域】
G3/G4 的「候选五态 + evidence_refs 非空 + confidence + 四眼审核 + 发布出口唯一」模式可复制，但现有流水线
绑定本体 schema 域 ⇒ 合同条款抽取需新表/新状态 + 新复核面（发现/复核 UI 可参照）。

### G4 — 引用锚点 ↔ 图谱证据桥接【缺失】
两端各自存在（3b 锚点 versionId/pageNumber/blockIds；Neo4j 节点），中间「图谱事实挂证据」层缺失；
`KnowledgeEvidenceSourceRef` 已预留 GRAPH 通道字段（object/recordKey/syncBatch）但零回填。

### G5 — LLM 抽取管线【缺失】
「模型抽取」——无文档抽取 LLM 管线（现有 LLM 用途：chat/NL2SQL/摘要）。需定：抽取什么字段、prompt 形态、
成本控制、歧义标记规则。这是交付 4 的**核心新能力**。

### G6 — PPT 图片提取【缺失】
`pptx_adapter.py` 对图片 shape **零处理**（无文本框即跳过，连位置都不记录）；备注（notes_slide）也不读。

### G7 — 图片 OCR 通用化【部分】
`/ocr-image` 缝就绪；需从 Excel Worker 专用 → 通用管线可调（PDF 扫描页图片/PPT 图片/独立图片文档）。

### G8 — PDF 扫描页图片对象【缺失】
paddle sidecar `_SKIP_LABELS = {"image", "chart"}` **显式丢弃**图片/图表版面块（bbox 有但被 skip）⇒
扫描页图片无字节留存也无位置记录。

### G9 — 音视频【缺失（符合计划）】
零代码、MIME 不接受。设计稿自述「纳入后续格式扩展」⇒ **本交付不做**（建议明确排除并入档）。

## 三、风险与量级判断

1. **G5 LLM 抽取是核心新能力**：抽取质量/成本/歧义率都是未知数 ⇒ 试点（少量真实合同文档）先行，
   用 G3/G4 复核面兜底歧义。
2. **G2 孤儿残留是既有缺陷**：删文档留 Neo4j 孤儿 + document_entity_relation 残留——交付 4 做证据节点
   时必须先修删除语义，否则孤儿越积越多。
3. **本体类是纯数据**：G1 的合同/条款类定义 = 本体种子（INSERT + syncOntologyNodes），无代码风险。
4. **多模态（G6-G8）与图谱（G1-G5）几乎正交**：PPT 图片提取/OCR 通用化不依赖图谱域 ⇒ 可并行或分批。
5. **音视频排除后**，交付 4 = 图谱试点 + 图片/扫描页多模态两条线。

## 四、切分建议（供裁决）

**方案 A（单大批）**：G1-G8 一次做完。量级 ≈ 批 2b-iii-b 的 2 倍以上（LLM 管线 + 新域 + Neo4j 证据模型
+ 复核 UI + 多模态三件），风险集中。

**方案 B（两批，推荐）**：
- **批 4a 图谱试点**：G1 本体合同/条款类种子 → G2 证据节点模型 + 删除语义修复（含孤儿清理）→ G3 抽取
  候选流水线（复用 G3/G4 模式）→ G5 LLM 条款抽取（试点：真实合同文档小集）→ G4 引用锚点↔图谱证据桥接
  → G6 不含。
- **批 4b 多模态**：G6 PPT 图片提取 + G7 OCR 通用化 + G8 PDF 扫描页图片对象。

方案 B 收益：图谱试点先验证「抽取→复核→发布→追溯」闭环（LLM 质量未知数最大的部分先暴露）；
多模态是机械性工作（提取/OCR/存储），放后批不阻塞图谱验证。

## 五、明确不做（建议）

- 音视频转写/时间戳/关键帧（G9——设计稿自述后续格式扩展）
- Neo4j 向量检索（文档向量检索已在 Milvus，Neo4j 只做关系/证据）
- 交付 3 尾项遗留的页内高亮（与本交付正交，已另批登记）
