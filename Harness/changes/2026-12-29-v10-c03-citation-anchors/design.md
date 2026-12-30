# C03 · 设计（design）

> 本文件只写本包**增量设计**与取舍；既有 RAG 解析/候选/版本机制只回归，不重写。

## 1. 本包定位与文件责任

按 `02_依赖与接口交接.md`「四线合并协调」：

- **A02** 管执行计划与评分输入；**A03** 管运行链与评分修复；**B02** 管身份/基础检索；
  **C03** 管**引用定位**（本包）。
- 本包只改引用定位/版本契约与建模来源范围校验；不改评分器、不改题库、
  不改身份/权限、不改 `i18n`、不加迁移。

## 2. 问题与最小修法

### 2.1 O-5 生产引用文档级 → 页级（`knowledge/document_search.py`）

**现状（基线）**：`buildDocumentEvidence` 恒写 `ref = catalog.document_id`；
`KnowledgeEvidenceSourceRef` 的 I2-B 字段 `page` / `chunk_id` 是空壳（从未回填）；
`contract_fixture._hit` 未带 `page_number`。题库 `citation_locator` 是页级
（`DOC-EVAL-001#p1`）⇒ 评分器结构性判 `CITATION_ANCHOR_MISMATCH`。

**修法**：

- `ref`：命中带 `page_number`（归一后正整数）⇒ `{documentId}#p{page}`；
  哨兵 `-1`/缺失/非整数 ⇒ `{documentId}`（文档级，**不猜页**）。
- `source_ref`：回填 `page`、`chunk_id`（既有字段）；加性回填版本维度
  `version_id` / `parse_run_id` / `block_ids`（v2 检索命中才有；v1 为 `None`/`()`）。
  归一复用既有 `citation_anchor` 哨兵口径（单一事实源，不另立一套）。
- `contract_fixture._hit`：补 `page_number=1`（语义：两条条款逐字取自
  `contract_001.pdf` 第 1 页，与 golden `c-001/c-002 expectedPages=[1]` 一致）。
  只改定位字段，不改条款文本/期望值/评分。

**兼容性**：

- `KnowledgeEvidenceSourceRef` 新字段全部可选 ⇒ 旧构造点零改动。
- `ref` 变页级仅当命中带页码；`sourceRef.documentId` 仍是前端预览键；
  `_citationStatus` 对允许锚点带 `#` 的题要求整串相等（新 `ref` 即合规）。
- `filterDocumentHits` 剔除空 `chunk_text` 命中（解析失败/空文档）⇒ 不产出
  可被引用的空证据。

### 2.2 O-10 版本维度进入知识证据

- v2 命中 `version_id`/`parse_run_id`/`block_ids` ⇒ `sourceRef.versionId` 等
  可交给 `resolveLocatorForBlocks` / `citation_target_service` 锁定**当时版本**；
- v1 无版本维度 ⇒ 保持 `None`（`no_version`，**不回落最新版**）。

### 2.3 建模来源负例（`ontology_modeling/modeling_scope.py`）

**缺口（基线）**：

1. `_loadDocuments` 的版本标签取自 dict 推导（查询无 `ORDER BY`）⇒ 多版本时
   不确定；
2. 不检查解析状态/文本：`FAILED`、`PENDING`、`READY` 但零非空块仍进入建模范围。

**修法（最小）**：

- 版本行按 `(version_no, id)` 升序；选 `catalog.published_version_id` 对应行，
  否则最后一个（最高版）；`scope_key` 继续包含版本标签 ⇒ 换版即新口径键；
- 该版本**最新**解析运行（`run_no` 最大）非 `READY` ⇒ 排除；
  `READY` 但无任何 `length(trim(text)) > 0` 的 `DocumentBlock` ⇒ 排除；
- **无解析记录**（存量/夹具）保持旧行为放行（避免误杀）。
- 候选读面二次授权（`modeling_redaction`）已在基线覆盖撤权/过期/删表/删目录；
  本包补「目录删除」与版本/解析负例测试，不改其逻辑。

### 2.4 锚点映射与 R17 复核（`tools/verify_anchors.py`，只读）

- 对 `golden.json` 85 用例 × `corpus/` 55 文件实测重算：
  - PDF/PPT 页级 `DOC#pN`；DOCX/XLSX 块 `DOC#paraN`；XLSX 单元格
    `DOC#cell=<sheet>!<range>`（取适配器 `locator` 真实坐标）；校验定位串命中；
  - 输出 `case-anchor-map.csv` / `document-anchor-map.csv` / 摘要；
- 复核 R17 `anchors.csv` 8 行：013/014 金标页+定位串命中且 L1 默认放行；
  015～020 `#clause-N` 不在 golden、原件缺事实/错条款、L2 ∉ 默认 `L0/L1`、
  `DOC-EVAL-002` 未播种 ⇒ 与 R17 状态逐行一致（`status_match=true`）；
- **不补造**页码/条款锚点；业务授权项写入
  `business-authorization-blockers.csv`（A-04/A-05/A-11）。

## 3. 明确不做

| 项 | 理由 |
|---|---|
| 新增解析器 / 改 `document_parser` / `office_adapters` | 已有解析与定位；本包只回归 |
| 改 `golden.json` / `cases.jsonl` / `roster.jsonl` / 题库 | A04/A02 所有；改则批次身份失效 |
| 补 015～020 锚点/页码、提升 L2 授权 | 缺业务授权原件；题书禁止补造/提权 |
| 改 `modeling_redaction` 授权口径 | 已在基线满足零泄漏；只补负例 |
| 真实模型 v4 重跑 | A-11 BLOCKED（`llm_config` 0、8888 401）；只做契约/链路技术验证 |
| 改 `i18n` / 生产配置 | 控制器独占 / 禁止生产写入 |
