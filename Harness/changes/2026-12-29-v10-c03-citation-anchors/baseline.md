# C03 · 基线（baseline）

> 任务：《QA Harness 下一批收口 V1.0》C线 C03｜文档引用锚点与建模来源实测（W0）
> 基线：`origin/main` = `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（#380 合并后）
> 分支 / worktree：`feat/c03-citation-anchors` · `.worktrees/c03`
> 日期：2026-12-29

## 1. 前置依赖状态（只读引用，不改上游文件）

| 上游 | 状态 | 本包可见证据 |
|---|---|---|
| D01（PR #384，`feat/d01-env-auth` @ `518baa1f`） | 已交付（opened） | `Harness/changes/2026-12-29-v10-d01/`：隔离环境 5181/18001、PG `5434/qa_metadata_test_d01`（head 0234）、6 身份/14 权限矩阵；`approval-checklist.csv`：**A-04 BLOCKED（2/8）、A-05 BLOCKED（0 授权）、A-11 BLOCKED（真实模型凭据 0/1）** |
| A02（PR #385，`feat/a02-fusion-roster-runner` @ `396df774`） | 已交付（opened） | `Harness/changes/2026-12-29-v152-a02/`：`roster-map.csv`（40 题含 `citation_locator`/`anchor_status`）、`o-issues-tracking.csv`（O-5/O-10/R17-N1→C03；O-13/O-14/O-15 联 C03+B02）、`handoff.md` §3 |
| B02（`feat/b02-fusion-permission-rules`，进行中） | 未交付检索接口 | 本包只做不依赖其接口的定位/版本/负例；接口部分登记等待 |
| B01（PR #383） | 已交付 | 与 O-5/O-10 无关 |
| R17（#340） | 已合并 | `Harness/changes/2026-12-27-v152-r17/{anchors.csv,o-issues-ledger.csv,artifacts/anchors-verify.json}` |
| R18（#339） | 已合并 | `Harness/changes/2026-12-27-v152-r18/L2.csv`（L2.01/L2.02/L2.03/L2.05/L2.06） |

## 2. 环境（隔离，不触碰共享/生产）

| 项 | 值 |
|---|---|
| HEAD / 分支 | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a` / `feat/c03-citation-anchors`（从 `origin/main` 建 worktree） |
| 测试库 | PG `localhost:5434 / qa_metadata_test_c03`（本包新建，`alembic upgrade head` → `0234`） |
| Milvus 逻辑库（测试 env） | `MILVUS_TEST_DB_NAME=qa_c03_test`（未连共享/生产） |
| Neo4j（测试 env） | `bolt://localhost:7688`（D01 非共享实例） |
| 禁止 | `5173/8000/5433 qa_metadata`、生产；未写入 |
| Python | 3.12.16（worktree `backend/.venv`，由主仓 venv 复制并修正 editable 指向 c03） |
| 串行纪律 | 全部 pytest 经 `python3 ~/.qa-tools/qa_pytest_lock.py` |

## 3. 已实现 vs 尚缺（先查已有实现，只做缺口/回归）

| 能力 | 现有实现（基线） | 本包处置 |
|---|---|---|
| v2 检索命中带 `version_id/parse_run_id/block_ids` + 页码 | `rag_service._searchDocumentsV2`、`citation_anchor.buildCitationAnchor` | 回归（`test_citation_version_anchor*.py`） |
| 引用锚点（RAG QA citations，camelCase versionId/pageNumber/...） | `rag_qa_service.py` + `citation_anchor.py` | 回归 |
| 历史引用锁定版本（`/source?versionId=`、`resolveCitationTarget`） | `citation_target_service.py`、`document_evidence_service.py`、`document_source_service` | 回归（换版不漂移/跨文档 404/密级 403） |
| 文档型证据（PDF 页/页框、Excel 页签/单元格/图片锚点） | `document_evidence_service.buildBlockLocator/buildGraphicLocator`、`resolveLocatorForBlocks` | 回归 + 锚点映射工具 |
| **生产文档检索证据 `ref` 仍文档级（O-5）** | `knowledge/document_search.buildDocumentEvidence` 只写 `ref=document_id`；`sourceRef.page/chunkId`（I2-B 字段）从未回填；`contract_fixture._hit` 无 `page_number` | **最小更正**：页级 `ref`（`DOC#pN`）+ `sourceRef.page/chunkId` + 版本字段；`contract_fixture` 命中补 `page_number=1` |
| **知识证据无版本维度（O-10）** | `KnowledgeEvidenceSourceRef` 无 version 字段 | **最小更正**：加性 `versionId/parseRunId/blockIds` |
| R17 `anchors.csv` 核对（013/014 可核；015～020 不可核/错条款/L2 未授权/未播种） | R17 已复核（`artifacts/anchors-verify.json`） | 复算工具复现（`verify_anchors.py`）；**不补造**；业务授权 BLOCKED |
| PDF/Excel 锚点映射（页/单元格/段落/chunk） | `golden.json` 85 用例 + `corpus/` 55 文件；`build_corpus` 生成期自检 | 新增只读映射工具输出 `case/doc-anchor-map.csv`（55 文档/81 正例 verified） |
| v4 建模来源发现（`ont08-modeling-v4`） | `modeling_prompt.PROMPT_VERSION`、`modeling_scope.resolveScope`、`modeling_redaction`、`modeling_review` | 回归；**缺口**：`_loadDocuments` 版本选择依赖返回顺序、未排除解析失败/空文本 ⇒ 最小更正；真实模型调用 BLOCKED（A-11 8888 401/`llm_config` 0） |
| 建模负例（不可访问/撤权/续拒/删除） | `test_v152_ont08_modeling.py`（过期/密级/撤权/403）、`test_v152_ont08_recovery.py` | 回归 + 补版本变更/解析失败/空文本/删除负例 |
| 真实 Milvus 召回（O-13） | 无（R17 沿用确定性替身） | NOT_RUN（联 B02，接口未交付） |
| 建模漏报分母真值集（O-14） / 驳回证据（O-15） | 真值集仅采购三表固定清单；`decided=0` | BLOCKED（业务建模人员/授权快照/真实候选） |

## 4. 现有测试盘点（基线回归范围）

- 引用/版本：`test_citation_version_anchor.py`、`test_citation_version_anchor_source.py`、`test_p103_v13_a03_locator.py`、`test_p103_v13_a03_citation_target.py`、`test_v14_a03_citation_export_and_revoke.py`
- 检索/密级：`test_search_cutover.py`、`test_documents_clearance.py`
- 知识证据：`test_knowledge_document_search.py`、`test_knowledge_facade_contract.py`、`test_chat_document_context.py`、`test_v15_int03_fusion.py`
- 建模：`test_v15_ont08_modeling.py`、`test_v152_ont08_modeling.py`、`test_v152_ont08_recovery.py`
- 锚点/语料：`test_build_corpus.py`

## 5. 缺口清单（本包只做这些）

1. O-5：生产文档检索证据文档级 → **页级 `ref` + `sourceRef.page/chunkId`**；`contract_fixture` 命中补页码；
2. O-10：知识证据补**版本维度**（加性字段），换版不漂移回归；
3. R17-N1：复算核对锚点（BLOCKED 保持，不补造）；
4. 解析失败/空文本负例：检索剔除空文本命中；建模范围排除解析失败/空文本版本；版本选择确定性；
5. 锚点映射交付（页/段落/单元格/chunk target）+ D03 可用来源清单；
6. 明确 BLOCKED：A-04/A-05（锚点授权）、A-11（真实模型）、O-13/O-14/O-15（联 B02/业务）。
