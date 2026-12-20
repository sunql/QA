# A03 · V1.4 —— 任务台账（tasks）

> 分支 `feat/v14-a03`（基点 `fedbee6e`）· 专用测试库 `qa_metadata_test_v14a03`（alembic head **0220**）
> 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/A_问答与评测/A03_结论证据与导出定位_Harness_V1.4.md`

---

## 1. 逐项执行清单（任务书 §3）

| 编号 | 任务书要求 | 状态 | 改动文件 | 证据 |
|---|---|---|---|---|
| **A03.01** | 把一条数值和一条合同解释分别绑定执行步骤、SQL 结果引用、资产与文档版本，检查页面渲染链 | **完成（需修改）** | `alembic/versions/0220_*.py`（新）、`app/domain/wiki_models.py`、`app/services/binding_modes.py`（新）、`app/services/evidence_binding_pipeline.py`（新）、`app/services/claim_evidence_service.py`、`app/services/execution_context.py`、`app/services/chat_multistep.py`、`app/services/chat_stream_multistep.py`、`app/services/learning/claim_extractor.py`、`app/services/document_citation_evidence.py`（新）、`app/services/rag_qa_service.py` | `test_v14_a03_binding_pipeline.py`（16 例）；`binding-reachability.csv`；`verification.md` §3 |
| **A03.02** | 复用版本化预览，核验 PDF 页及区域、Excel 工作表与单元格和原图锚点。换版后旧回答不可跳最新 | **完成（需修改 + 外部待验）** | `app/api/v1/documents.py`（锚点带 `locator`）、`app/domain/schemas.py`、`app/services/document_evidence_service.py`（原因码）、`app/api/v1/evidences.py`、`app/domain/wiki_schemas.py` | `test_v14_a03_citation_export_and_revoke.py`（PDF 页框/坐标系、Excel 页签+单元格+图片哈希+锚点、换版后仍指旧版、无版本维度不回落） |
| **A03.03** | 检查导出模板，若缺引用补序号、版本和授权回查入口。下载及导出交付前复核当前权限，禁止长期公开地址 | **完成（需修改）** | `app/services/export_citation_lines.py`（新）、`app/services/pdf_export_service.py`、`app/services/session_history_service.py` | `test_v14_a03_citation_export_and_revoke.py`（引用行三要素、导出件带/不带引用块、撤权轮次隔离） |
| **A03.04** | 核对撤权后历史、导出、预览和缩略图。缺依赖或原件返回明确原因，提供正正确位与不可定位各一例 | **完成（需修改 + 缺口登记）** | `app/services/document_evidence_service.py`（6 个原因码）、`app/api/v1/evidences.py`、`app/domain/wiki_schemas.py` | `test_v14_a03_citation_export_and_revoke.py`（撤权后导出隔离、预览 403、版本行清理 ⇒ 404 + 原因码） |

### 1.1 四态登记（任务书 §1 要求）

| 编号 | 登记 |
|---|---|
| A03.01 | **需修改**（绑定服务在生产上零调用方；`claim_evidence.claim_id` NOT NULL ⇒ 问答结论无处安放；chat 多步 `step_id` 恒 NULL；`bindClaimEvidence` docstring 夸大）。复用：0211 关联表、0210 执行号、0218 信封列、A02 统一执行上下文、`claim_evidence_service` 的校验与 7 个原因码 |
| A03.02 | **需修改**（文档证据**生产上一处都不落** ⇒ 回查端点永远 404；锚点端点不返页框/单元格/图片锚点；回查端点无「不可定位原因码」）。复用：`document_block.locator`、`graphic_evidence`、`document_version.source_key`、`document_source_service` 的版本化取件、`citation_anchor` 归一 |
| A03.03 | **需修改**（V1.3 缺口 G1：导出件整体丢弃引用 ⇒ 无序号、无版本、无回查入口）。复用：既有交付前复核（`recheckExportDelivery` + `_hiddenAssistantIds`） |
| A03.04 | **需修改**（回查端点无原因码；缩略图通道本仓不存在）。复用：`history_visibility` 隔离、`document_service` 密级闸、`filterVisibleEvidences` |

### 1.2 「已有证据 / 仅补测 / 需修改 / 外部待验」逐项

| 编号 | 已有证据 | 仅补测 | 需修改 | 外部待验 |
|---|---|---|---|---|
| A03.01 | SQL / 指标证据落库（`business_db_pool` ⇒ `scheduleSqlQueryEvidence`）**已在生产** | 执行号继承、幂等、拒绝口径 | 绑定服务接线、步骤号、结论可挂问答 | G1 签署、G3 联调 |
| A03.02 | 版本化取件（`/source?versionId=`）、`citation_target_service`、`/preview/anchor` 的页码/章节/段号 | 无版本维度不回落、撤权后 404 | 锚点带完整定位符、回查原因码、文档证据落库 | **v1→v2 检索切换（B01/B03）**；真实语料定位符覆盖率（C01/A01） |
| A03.03 | 交付前复核（`recheckExportDelivery` + 失权轮次隔离）**已在生产** | 导出件引用三要素 | 导出件引用块 | — |
| A03.04 | 历史隔离、预览 403 | 缩略图**无通道** | 回查原因码 | **G2 签署**（缩略图通道需另包） |

---

## 2. 验收矩阵逐项（任务书 §4）

| 编号 | 输入与验收要求 | 状态 | 依据 |
|---|---|---|---|
| **A03-C01** | 同一结论引用两类证据 ⇒ 可分别回查，不串步骤 | **复验通过** | `test_v14_a03_binding_pipeline.py::test_claim_map_contains_both_conclusion_kinds`（一条结论 × 条款证据 + 数值证据，各带自己的角色与步骤号）；`test_multi_step_bindings_do_not_overwrite_each_other`（多步互不覆盖） |
| **A03-C02** | 同名文件换版 ⇒ 旧版页框与单元格不漂移 | **复验通过** | `test_old_answer_does_not_jump_to_latest_version`（发布指针移到 v2 后，旧证据仍指 v1：版本 id、原件指针、页框 3 全不变） |
| **A03-C03** | 原件缺失 ⇒ 无猜测页码、无假链接 | **复验通过** | `test_missing_version_row_returns_explicit_reason`（版本行被清理 ⇒ 404 + `VERSION_ROW_MISSING`，**不回显**原件指针）；`test_evidence_without_version_dimension_is_honest`（无版本维度 ⇒ `no_version` + `NO_VERSION_DIMENSION`，**不回落当前版本**） |
| **A03-C04** | 导出后撤权再访问受控资源 ⇒ 拒绝读取，不宣称能收回已离线下载的文件 | **复验通过（口径澄清）** | `test_revoked_document_isolates_answer_and_drops_citations`（撤权后该轮被隔离，导出件不含正文与引用）；`test_revoked_document_preview_is_denied`（预览 403、不回显原件）。⚠️ **离线文件收不回** —— 本包**不宣称**能收回已下载的文件（PDF 是离线件） |

**原包回归边界**（任务书 §4 末段）

| 项 | 结果 |
|---|---|
| 同一结论含数字和合同条款，两条引用独立可追溯 | **通过** —— `claim-map.jsonl` 两条行角色分别为 `QUANTIFIES` / `SUPPORTS`，各自带信封（数值侧无版本维、条款侧有版本维 + 片段 + 原件指针） |
| 换版后回看原回答仍指旧版 | **通过** —— 见 A03-C02 |
| 撤权后原文及截图均不可读 | **原文通过**；**截图无通道**（本仓无独立缩略图通道，V1.3 缺口 G2 复认） |

---

## 3. 逐环「生产上不可达」⇒ 现在是否接通

| 环 | 起点 | 现在 | 接通方式 | 默认态 |
|---|---|---|---|---|
| 结论 ↔ 证据 | `bindClaimEvidence` 无调用方 | **已接通** | `evidence_binding_pipeline.bindConclusionEvidence` + 页学习链接线 + 文档问答接线 | `legacy` ⇒ 不写 |
| 绑定 ↔ 执行步骤 | docstring 夸大，实现恒 `None` | **已接通** | `resolveBindingContext`（缺省取上下文）+ `bindExecutionEvidence` | `legacy` ⇒ 不写 |
| 执行 ↔ 步骤 | chat 多步 `step_id` 恒 NULL | **已接通** | `execution_context.stepExecutionScope` + 多步逐步包裹 | **默认就生效**（不写库，只改上下文里的步骤号 ⇒ 证据行的 `step_id` 从 NULL 变真值；**默认档下 SQL 证据本就不落**，故对旧行为零影响） |
| SQL 结果引用 | **已在生产**（`business_db_pool`） | **已接通**（补步骤号 + 绑到问答结论） | 同上 | `legacy` ⇒ 绑定不写；SQL 证据照旧落 |
| 资产与文档版本 | `persistDocumentEvidence` 无调用方 | **已接通**（v2 态钉版本；v1 态显式「版本未知」） | `document_citation_evidence.persistCitationEvidence` | `legacy` ⇒ 不落文档证据 |
| 前端渲染 | doc_qa 有 / wiki_qa 有 / 主 chat 无引用可渲染 | **doc_qa 已接通**；主 chat **无引用可渲染**（后端不发 `citations` 事件 ⇒ 非「丢弃」） | 引用卡版本徽标 + 导出件引用块 | 导出件引用块随开关（默认关） |

---

## 4. 未做 / 不越界（逐条写明）

| 项 | 原因 |
|---|---|
| 切 v2 检索（版本维度真正进生产） | B01 / B03 域 |
| 缩略图通道 + 「撤权后截图不可读」取证 | V1.3 缺口 G2，需另包（**无通道可测**） |
| 主 chat `MessageItem` 渲染引用 | 后端不发 `citations` 事件 ⇒ 无引用可渲染；回放路径的 citations 仅 `doc_qa` 通道有值 |
| G1 / G2 签署、G3 联调、第四批 P1-04 | 总控口径：**待签署后联调** |
| 生产部署 / 放量 | 禁止 |
| `Evidence.payload` 补 `params` 与结果行 | 会改既有 payload 契约（`computeResultHash` 口径固定 ⇒ 改即作废历史 hash）；本包**登记**不改 |
