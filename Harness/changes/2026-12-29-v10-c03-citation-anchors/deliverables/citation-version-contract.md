# C03 · 引用位置与版本契约（最小更正，交 A03 / B02 / D03）

> 事实来源：本包代码（`origin/main` = `d3d6731a`）+ 运行证据（`verification.md`）。
> 只约束**引用定位/版本**；不改评分器阈值、不改题库、不改身份。

## 1. 引用锚点（页 / 段落 / 单元格 / chunk）

| 载体 | 锚点格式 | 来源 | 说明 |
|---|---|---|---|
| PDF / PPT（页级） | `{documentId}#p{page}` | 命中 `page_number`（1-based） | 与 R17 题库 `citation_locator` 一致（如 `DOC-EVAL-001#p1`） |
| DOCX / XLSX 行块 / PPT 无页 | `{documentId}#para{paragraphNo}` | 解析块 `paragraph_no` | 仅作锚点映射；检索证据主口径为页级 |
| XLSX 单元格 | `{documentId}#cell={sheet}!{cellRange}` | `document_block.locator.sheet/cellRange`（适配器真实坐标） | 见 `case-anchor-map.csv`（`s-001` 等） |
| 检索 chunk | `{documentId}#p{page}` + `sourceRef.chunkId/blockIds` | `RagService.searchDocuments` 命中字段 | 无页码（v1 哨兵 `-1`/缺失）⇒ 文档级 `{documentId}`，**不猜页** |

最小更正点（`app/services/knowledge/document_search.py`）：

- `KnowledgeEvidenceRead.ref`：**页级优先**（命中带 `page_number` ⇒ `DOC#p{page}`）；
  页码未知 ⇒ 文档级 `DOC`。
- `KnowledgeEvidenceSourceRef`：回填 `page` / `chunkId`（I2-B 既有字段，
  原先 DOCUMENT 路未填）；新增加性可选版本字段 `versionId` / `parseRunId` /
  `blockIds`（v2 检索带版本时回填；v1 保持 `None`/`()` = **版本未知**）。
- 空文本命中（`chunk_text` 空白）在 `filterDocumentHits` 直接剔除，不产出证据/引用；
  `snippet` 为空时为 `None`（不伪造正文）。

## 2. 版本语义（历史引用锁定版本）

- **v2 检索**（`DOCUMENT_VECTOR_COLLECTION=v2`）命中带
  `version_id` / `parse_run_id` / `block_ids` ⇒ 证据与引用**钉住当时版本**。
- **v1 检索**无版本维度 ⇒ `versionId=None` = `no_version`（**不得**回落最新版顶替）。
- 换版（新版本发布）后：旧证据/旧引用仍指旧版本（`/source?versionId=` 返回旧版字节；
  `resolveLocatorForBlocks` 按旧版本块解析）；新检索命中新版 ⇒ 新证据指新版。
- 已清理/未知/跨文档版本 ⇒ `unknown_version` / `404`（不泄露他人原件）；密级闸先于
  版本解析（无权 ⇒ 403）。
- 撤权/过期（`ai_context_enabled=false` / `status != ACTIVE` / 删除目录行）⇒ 检索
  不返回该文档证据（零泄漏）；未授权来源候选在建模侧整条不可见（404）。

## 3. 解析失败 / 空文本（建模来源负例）

- 建模范围（`modeling_scope._loadDocuments`）：
  - 版本选择**确定性**：`catalog.published_version_id` 优先，否则 `version_no` 最大；
    换版 ⇒ `scope_key` 变化（旧版候选不冒充新版）。
  - 该版本**最新**一次解析非 `READY`（`FAILED`/`PENDING`）⇒ 不可作来源；
  - `READY` 但没有任何**非空** `DocumentBlock.text` ⇒ 不可作来源；
  - **无解析记录**（存量/夹具）保持旧行为放行，不误杀。
- 检索/证据：空文本命中剔除；解析失败文档无向量/块 ⇒ 无证据、无引用。

## 4. 建模来源与候选证据链（v4 契约）

- `prompt_version = ont08-modeling-v4`（`modeling_prompt.PROMPT_VERSION`）；
  `sourceRefs` 必须来自授权事实（表名/列名/`documentId` + `documentVersion`），
  无来源候选判 `INVALID`（不可采纳）。
- 候选 → 草稿只生成草稿、不写生效表；草稿组 `sourceType=AI_MODELING`、
  `sourceRef=candidate:{id}`；候选事件快照保留 `sourceRefs`。
- 生成后撤权 / 删除 / 表权限回收：`filterVisibleCandidates` 二次授权过滤
  （整条不可见，fail-closed）。
- **未验证**（外部阻塞）：真实 v4 模型调用（A-11 无凭据，8888 401）；
  真实授权 PDF/Excel 原件锚点（A-04 / A-05）；真实业务目录/发现源（D03）。

## 5. 文件责任与接口（交 A03 / B02 / D03）

| 文件 | 本包改动 | 下游接口 |
|---|---|---|
| `backend/app/domain/knowledge_schemas.py` | `KnowledgeEvidenceSourceRef` 加性 `version_id/parse_run_id/block_ids` | B02 检索证据装配 / A03 回答引用 |
| `backend/app/services/knowledge/document_search.py` | 页级 `ref` + `sourceRef` 定位/版本回填 + 空文本剔除 | B02 文档检索证据；A03 引用位置 |
| `backend/scripts/eval/fusion/contract_fixture.py` | 合同命中 `page_number=1`（语义：条款在原件第 1 页） | A03/A04 复跑时引用为 `DOC-EVAL-001#p1` |
| `backend/app/services/ontology_modeling/modeling_scope.py` | 版本确定性 + 解析失败/空文本排除 | D03 建模来源 |
| 测试 | `test_knowledge_document_search.py`、`test_c03_citation_anchor_contract.py`、`test_v15_int03_fusion.py`、`test_v152_ont08_modeling.py` | 回归 |

**兼容性**：`KnowledgeEvidenceSourceRef` 新字段全部可选（缺省 `None`/`()`）；
`ref` 由文档级变为页级仅在命中带 `page_number` 时发生（未知仍文档级）；
`ref` 的消费方使用 `sourceRef.documentId` 做预览，不受影响；评分器
`_citationStatus` 对允许锚点带 `#` 的题要求整串相等（页级命中即合规）。

## 6. 回退

按上表逐文件 `git revert` 本包提交即可；无迁移、无数据回写、无权限/开关变化。
回退后 `ref` 恢复文档级、建模范围恢复未过滤解析状态（原行为）。
