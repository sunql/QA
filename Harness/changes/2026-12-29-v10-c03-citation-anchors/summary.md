# C03 · 文档引用锚点与建模来源实测 · summary

- **单号**：C03 ·《QA Harness 下一批收口 V1.0》C 线 · W0
- **日期**：2026-12-29
- **分支 / 基线**：`feat/c03-citation-anchors`，基线 `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`
  （worktree `.worktrees/c03`；独立分支，未合并、未开 PR）
- **状态**：**DONE_WITH_CONCERNS** —— 引用定位/版本契约、锚点映射、R17 复核、
  v4 建模来源负例技术侧完成并有真实运行证据；**锚点授权（A-04/A-05）、真实模型
  凭据（A-11）、正式 40×4 复跑（A-01）、真实 Milvus 召回（O-13）、
  O-14/O-15 按实际标 BLOCKED / NOT_RUN**（不补造、不代签）。
- **代码/迁移/CI**：仅 4 个源码文件 + 4 个测试文件；**无迁移**、无权限/评分/阈值/
  i18n 改动；新增 `Harness/changes/2026-12-29-v10-c03-citation-anchors/`。
- **远端**：提交并推送 `feat/c03-citation-anchors`；**未开 PR、未合并、未生产发布**。

## 1. 需求

承接 R17 O-5/O-10/N1 与 R18 L2 的文档/知识证据（已有 RAG 解析与候选机制只回归）：

1. 用仓内可用 PDF/Excel/Word/PPT 语料建立文档版本、页/段落/单元格/chunk 锚点映射，
   核对 R17 `anchors.csv`，确保引用可定位到**正确版本**与可见范围（业务授权原件缺 ⇒
   标 BLOCKED，不补造）；
2. 复现 O-5（文档级替代页级）、O-10（旧版本引用）、R17-N1（015～020 缺事实/错条款）；
3. 验证 v4 来源发现、候选来源/证据到模型对象；对普通用户不可访问来源、版本变更、
   删除/撤权、解析失败与空文本做负例；
4. 不做：伪造锚点、提升知识域权限、新增全套解析器、生产写入/5433 写入、自动合并。

验收标准：页级/单元格/段落锚点可定位原始文件正确版本；越权/旧版本撤回/删除不出现；
解析失败/空文本明确；负例零泄漏；缺授权/原件项标 BLOCKED。

## 2. 设计评审（≥2 候选）

详见 `design.md` §2。关键取舍：

| 议题 | 候选 A | 候选 B（选定） | 理由 |
|---|---|---|---|
| 页级引用放在哪 | 只在 A03 回答生成层拼 `#pN` | **生产文档检索证据 `ref` 页级优先**（`document_search`）+ `sourceRef.page/chunkId` | 引用定位属 C03；证据层持有真实页码/版本，A03 直接消费；无页码回落文档级不猜页 |
| 版本维度 | 新开版本化证据表 | **加性可选字段** `versionId/parseRunId/blockIds` 写入 `KnowledgeEvidenceSourceRef` | 无迁移、旧 JSON 兼容；v1=None=版本未知，不回落最新 |
| 建模解析失败/空文本 | 只改文档检索 | 文档检索剔除空文本 + **建模范围排除最新解析非 READY/无非空块** | 两者都是「来源」负例；建模范围当前不检查解析状态是缺口 |
| 锚点映射 | 只引用 R17 结果 | **只读复算工具**对 golden 85 例 + 55 语料重算并输出锚点目标 | 可复跑、不造锚点；R17 8/8 状态一致 |

## 3. 数据模型变更

无表/列/索引/迁移变更（迁移头仍 `0234`）。仅 Pydantic 契约加性可选字段：

- `KnowledgeEvidenceSourceRef`：`version_id: int|None`、`parse_run_id: int|None`、
  `block_ids: tuple[str,...] = ()`（camelCase 线格式 `versionId`/`parseRunId`/`blockIds`）。

## 4. 接口契约变更

- `POST /api/v1/procurement/knowledge/documents/search`（及 Chat 文档依据链路）证据：
  - `ref`：命中带页码 ⇒ `{documentId}#p{page}`；未知 ⇒ `{documentId}`（文档级，不猜页）；
  - `sourceRef.page` / `chunkId` 回填；`versionId` / `parseRunId` / `blockIds` 来自 v2 命中；
  - 显式空 `chunk_text` 命中被剔除（`snippet=None`，不产出证据/引用）。
- 完整契约见 `deliverables/citation-version-contract.md`（交 A03/B02/D03）。
- 不新增/修改 HTTP 路径、状态码、认证或权限。

## 5. 实现要点

- `backend/app/services/knowledge/document_search.py`：`_anchorRef` / `_chunkIdOf` /
  `_snippetOf`；`filterDocumentHits` 显式空文本剔除；`buildDocumentEvidence` 回填
  `ref`/`page`/`chunkId`/版本字段（归一复用 `citation_anchor` 哨兵口径）。
- `backend/app/domain/knowledge_schemas.py`：`KnowledgeEvidenceSourceRef` 版本加性字段。
- `backend/scripts/eval/fusion/contract_fixture.py`：合同命中补 `page_number=1`
  （语义=原件第 1 页；使 O-5 在合同题链路产出 `DOC-EVAL-001#p1`，与 golden 一致）。
- `backend/app/services/ontology_modeling/modeling_scope.py`：`_versionsByCatalog` /
  `_chosenVersion`（`published_version_id` 优先，否则 `version_no,id` 最大）/
  `_usableVersionIds`（最新解析非 READY 或无非空白文本块 ⇒ 排除；无解析记录放行）。
- `Harness/changes/2026-12-29-v10-c03-citation-anchors/tools/verify_anchors.py`：只读锚点
  映射 + R17 复核工具（输出 `deliverables/*`）。

## 6. 测试 / 验证

详见 `verification.md`。真实 PostgreSQL `qa_metadata_test_c03`（5434，head 0234）+ 串行
pytest 锁；不碰 5433/生产。实测结果：

- 单测/关联回归（6 文件）：**99 passed**（EXIT=0）；
- 引用/版本集成（4 文件，含新增 `test_c03_citation_anchor_contract.py` 2 例）：**35 passed**（EXIT=0）；
- 融合/建模集成（3 文件，含新增负例 3 例）：**37 passed, 1 skipped**（EXIT=0；skip=真实模型档未配，既有预期）；
- RED（基线源码 + 新增用例）：**7 failed, 25 deselected**（EXIT=1，证明用例非空转）；
- 首轮集成曾暴露本包实现缺陷（无解析记录文档被误排除，3 failed）→ 修复后重跑全绿；
- 锚点工具：85 用例 / 55 文档 / 81 正例 verified / R17 8/8 状态一致（复跑字节一致）；
- 覆盖：页级/版本回填、哨兵归一、空文本剔除、缺失键不误杀、camelCase 序列化、
  换版不漂移/Excel 单元格 locator/过期零证据、生产引用页级+无页回落、版本变更
  scope_key、解析失败/空文本排除、删除目录候选不可见。
- 回归：citation/version 4 文件、knowledge/facade/locator/chat-context、fusion、ont08
  modeling/recovery、`test_v14_p105_relation_fusion`（评审发现的调用方）。

**CI 基线**：测试节点变化 —— unit +5（`test_knowledge_document_search` 10→15）、integration +6（新 `test_c03_citation_anchor_contract` +2、`test_v152_ont08_modeling` 12→15、`test_v15_int03_fusion` 19→20 且 1 个用例改名）⇒ 需 B03/P0-06 按既有流程重算 CI 基线（本包不改 CI 文件）。

## 7. 安全审查

- 触发条件：检索证据/权限面（引用与版本）；已由 `code-reviewer` 审查（0 CRITICAL）。
  两处发现已修：① `filterDocumentHits` 空文本剔除对缺 `chunk_text` 的极简替身误杀 ⇒
  改为仅对显式空文本判定（不误杀调用方/不降断言）；② 建模空文本判定只在 PG `trim`
  （仅 ASCII 空格）⇒ 改 `btrim(text, " \t\n\r　")` 覆盖换行/制表/全角空格。
- 零泄漏：撤权/过期/归档/AI 关闭/删除/表授权回收 ⇒ 候选整条不可见（404/列表空）；
  检索不返回证据；跨文档 `versionId` 404、L3 403（既有回归）。
- 未扩权、未隐式发布、未改身份、未写生产/5433、未写明文凭据/口令；证据无密钥内容。

## 8. 部署验证

无部署（本包不发布、不改配置）。验证为隔离真实 PG 测试 + 只读工具 + D01 隔离库只读
检查（`llm_config=0`、8888=401 已登记为阻塞）。回退面见 `rollback.md`（4 源码文件
`git revert`，无迁移/无数据回写）。

## 9. 关联

- 任务书：`docs/1227/QA_Harness_下一批收口_V1.0/C线/C03_文档引用锚点与建模来源实测.md`
- 总控/交接：`00_总控与派单顺序.md`、`01_最新代码核查与复用清单.md`、`02_依赖与接口交接.md`
- 上游只读：`Harness/changes/2026-12-27-v152-r17/`（anchors/ledger）、`2026-12-27-v152-r18/`、
  D01 `Harness/changes/2026-12-29-v10-d01/`、A02 `Harness/changes/2026-12-29-v152-a02/`
- 本包交付：`deliverables/{citation-version-contract.md,o-issues-c03.md,d03-handoff.md,case-anchor-map.csv,document-anchor-map.csv,r17-anchors-recheck.csv,anchor-map-summary.json,d03-modeling-source-list.csv,business-authorization-blockers.csv}`
- Rules：`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`
- 下游：A03（回答引用页级/版本）、B02（检索证据契约）、D03（建模来源与阻塞）、A04（正式复跑）
