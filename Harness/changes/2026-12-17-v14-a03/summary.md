# A03 · V1.4 —— 摘要（summary）

> **一句话**：V1.3 交付的「证据信封 + 结论绑定 + 定位符」在生产链路上**一环都没接上**；
> 本包把这条链接上（结论 ↔ 证据 ↔ 执行步骤 ↔ SQL 引用 ↔ 资产/版本），
> 并补上导出件的引用块与回查端的明确原因码；**开关默认关 ⇒ 上线等价旧行为**。

---

## 1. 结论（逐项判断）

| 问 | 答 |
|---|---|
| **能否交接** | ✅ **可以** —— 六件套 + 4 份专项齐备；口径、字段、契约、复跑命令自洽；接收方 A05 / D06 的消费点已写明 |
| **能否验收（技术）** | ✅ **可以** —— A03.01–A03.04 的可执行部分全部跑绿（回归套件 + 本包 2 个新套件 + 前端 1 个套件），命令与退出码逐条登记 |
| **能否验收（业务 / G1-G2 签署）** | ❌ **不可以** —— G1 / G2 签署、G3 联调、第四批 P1-04 属**待签署后联调**；本包**未**替代签署、**未**把模拟结果计入 G3 |
| **是否可启用** | ⚠️ **代码可启用，生产放量不可** —— 开关默认 `legacy`（上线等价旧行为）；切 `candidate` 只写**事后可查**的表（`evidence` / `claim_evidence`）+ 导出件引用块，**不改任何对外响应**；但**放量前须**：① G1/G2 签署；② 切 v2 检索（否则版本维只在引用帧成立、证据层恒「版本未知」）；③ 重算 CI 基线 |

---

## 2. 复用 / 改动

### 2.1 复用（**未改**，直接继承）

- `claim_evidence_service` 的**校验与 7 个原因码**（`CLAIM_NOT_FOUND` /
  `EVIDENCE_NOT_FOUND` / `UNKNOWN_ROLE` / `ROLE_SOURCE_INCOMPATIBLE` /
  `CROSS_PAGE_REFERENCE` / `UNVERIFIABLE_ORIGIN` / `ROLE_CONFLICT`）；
- 0211 关联表、0210 执行号、0218 证据信封六列；
- A02 `execution_context`（`executionId` / `stepId`）与 `execution_recorder`
  （重试复用同号）；
- `evidence_record_service` 的 SQL / 指标证据落库与 best-effort 语义、
  `computeResultHash` 的固定口径；
- `document_evidence_service` 的信封 / 定位符 / 回查目标（**只放宽 `versionId`
  可空**）；
- `document_block.locator`、`graphic_evidence`（B04 锚点口径）、
  `document_version.source_key`；
- `history_visibility` 的隔离求值器、`document_service` 的密级闸、
  `filterVisibleEvidences`；
- `export_delivery_recheck.recheckExportDelivery`（交付前复核）、既有失权轮次隔离；
- V1.3 七组结构样例（**只作回归**，不是新证据）；C01 A05 原文真值（**外部待验**）。

### 2.2 改动（文件 + 位置）

| 文件 | 改动 | 对应项 |
|---|---|---|
| `backend/alembic/versions/0220_claim_evidence_execution_conclusion.py`（**新**） | `claim_evidence.claim_id` 放宽可空 + 新增 `session_id` + 索引；downgrade 不静默删数据 | A03.01 |
| `backend/app/domain/wiki_models.py` | `ClaimEvidence.claim_id` 可空 + `session_id` 列 | A03.01 |
| `backend/app/services/binding_modes.py`（**新**） | 三档模式的**单一真源**（零重依赖）+ 逐入口覆盖 + `exportCitationsEnabled` / `stepIdScopeEnabled` | A03.01–03 |
| `backend/app/services/evidence_binding_pipeline.py`（**新**） | `bindConclusionEvidence`（带开关、失败不抛异常）+ `BindingOutcome` | A03.01 |
| `backend/app/services/claim_evidence_service.py` | `bindClaimEvidence` 补 `autoCommit` + 上下文缺省；新增 `bindExecutionEvidence`；`buildClaimMap` 改外连接 + `claimKind` / `sessionId` | A03.01 |
| `backend/app/services/execution_context.py` | 新增 `stepExecutionScope` | A03.01 |
| `backend/app/services/chat_multistep.py` / `chat_stream_multistep.py` | 逐步执行时把**步骤号**放进统一执行上下文（受开关约束） | A03.01 |
| `backend/app/services/learning/claim_extractor.py` | 抽取时写「结论 ↔ 证据」绑定（`DERIVED_FROM`，**不 commit** ⇒ 同事务）+ 本轮抽取自己的执行号 | A03.01 |
| `backend/app/services/document_citation_evidence.py`（**新**） | 文档问答的引用 ⇒ 文档型证据（资产/版本/片段/原件指针/定位符） | A03.02 |
| `backend/app/services/rag_qa_service.py` | 落文档证据 + 绑到本次问答结论（best-effort） | A03.01/02 |
| `backend/app/services/export_citation_lines.py`（**新**） | 引用行（序号 / 版本 / 授权回查入口），纯函数 | A03.03 |
| `backend/app/services/pdf_export_service.py` | `ChatExportTurn.citations` + 「引用」块（受开关约束） | A03.03 |
| `backend/app/services/session_history_service.py` | 导出 payload 带引用（只保留有 `document_id` 的） | A03.03 |
| `backend/app/services/document_evidence_service.py` | 6 个回查原因码；`versionId` 允许 `None` | A03.02/04 |
| `backend/app/api/v1/evidences.py` | 回查端点返回 `reason`；404 的 detail 带稳定原因码 | A03.04 |
| `backend/app/domain/wiki_schemas.py` | `EvidenceTargetRead.reason`（加性） | A03.04 |
| `backend/app/api/v1/documents.py` / `app/domain/schemas.py` | 锚点端点增 `locator`（Excel 页签 + 单元格范围 + 行列起止） | A03.02 |
| `frontend/src/tests/DocumentQaCitation.test.tsx` | **只改注释**（「302 丢参」⇒「blob URL 的 query 被浏览器丢弃」；断言不变） | A03.02 |

### 2.3 迁移号

**0220**（`0217` D04 / `0218` A03 / `0219` ONT-03 已占）。

---

## 3. 逐环「生产上不可达」⇒ 现在是否接通

| 环 | 起点 | 现在 | 接通方式 | 默认态 |
|---|---|---|---|---|
| **结论 ↔ 证据** | `bindClaimEvidence` **无生产调用方** | ✅ **已接通** | `evidence_binding_pipeline.bindConclusionEvidence` + 页学习链接线 + 文档问答接线；新增 `bindExecutionEvidence` 支持**问答结论** | `legacy` ⇒ 不写 |
| **绑定 ↔ 执行步骤** | docstring 夸大，实现恒 `None` | ✅ **已接通** | `resolveBindingContext`（缺省取统一执行上下文） | `legacy` ⇒ 不写 |
| **执行 ↔ 步骤** | chat 多步 `step_id` **恒 NULL** | ✅ **已接通** | `execution_context.stepExecutionScope` + 多步逐步包裹 | `legacy` ⇒ 不设（`step_id` 仍 NULL = 旧行为） |
| **SQL 结果引用** | **已在生产**（`business_db_pool` 成功后钩子） | ✅ **已接通**（补步骤号 + 绑到问答结论 `QUANTIFIES`） | 同上 | `legacy` ⇒ 绑定不写；SQL 证据照旧落 |
| **资产与文档版本** | `persistDocumentEvidence` / `resolveLocatorForBlocks` **无生产调用方** | ✅ **已接通**（v2 态钉版本；v1 态显式「版本未知」） | `document_citation_evidence.persistCitationEvidence` + `rag_qa_service` 接线 | `legacy` ⇒ 不落 |
| **前端渲染** | doc_qa **有** / wiki_qa **有** / 主 chat **零引用** | ✅ doc_qa 已接通；⚠️ 主 chat **无引用可渲染**（后端不发 `citations` 事件 ⇒ 非「丢弃」） | 引用卡版本徽标 + 导出件引用块 | 导出件引用块随开关（默认关） |

---

## 4. 数值结论 + 合同解释两条链的绑定证据

见 `claim-map.jsonl`（4 行）与 `locator-check.csv`（PDF + Excel 读数）。

| 链 | 结论 | 证据 | 角色 | 执行号 / 步骤号 | 资产与版本 |
|---|---|---|---|---|---|
| **数值** | 问答结论（`claim_id=NULL`，`session_id` + `execution_id` + `step_id` 定位） | `Evidence(SQL_QUERY)`：SQL 原文 + `result_hash` + `row_count` + `datasource_id` | `QUANTIFIES` | 有 / `step-1` | — |
| **合同解释** | wiki 结论（`knowledge_claim`） | `Evidence(WIKI_PAGE)`：同页 + `content_hash` | `DERIVED_FROM` | 有 / `step-1` | — |
| **合同解释（原件）** | 同上 | `Evidence(DOCUMENT)`（PDF） | `SUPPORTS` | 有 / `step-1` | `asset_id` + `version_id` + `segment_id` + `original_pointer` + `locator`（页 3 / 页框 / 坐标系） |
| **合同解释（表格）** | 同上 | `Evidence(DOCUMENT)`（Excel） | `SUPPORTS` | 有 / `step-1` | 同上 + `locator.graphics`（`mediaSha256` + `anchor`） |

⇒ **两条引用独立可追溯**（`role` 不同、`evidenceId` 不同、各自带信封），
**不串步骤**（`step_id` 逐步分列，多步互不覆盖）。

---

## 5. PDF 页区域 / Excel 单元格锚点读数 + 换版后不跳最新

| 项 | 读数 |
|---|---|
| PDF 页 | **3**（真值常量 `CONTRACT_PDF_PAGE`） |
| PDF 页框 | **`[0.1, 0.2, 0.5, 0.4]`** |
| PDF 坐标系 | **`normalized-0-1-top-left`** |
| Excel 页签 | **`送货表`** |
| Excel 单元格范围 | **`A1:D3`**（`rowStart=1` / `colStart=1`） |
| Excel 原图锚点 | `kind=excelImage` + **`mediaSha256`**（图片哈希）+ **`anchor{objectId, anchorType}`** |
| **换版后旧回答** | 发布指针移到 v2 后，旧证据仍 `versionId=v1` / `originalPointer=v1` / **`locator.page=3`（页框不漂移）** |

⚠️ **诚实边界**：上表是 **v2 检索态**（chunk 带 `version_id`）的结论。
**当前默认是 v1**（`DOCUMENT_VECTOR_COLLECTION` 默认 `v1`）⇒ 引用**无版本维度**
⇒ 证据层 `version_id` 恒 NULL ⇒ 回查端点如实返回 `status="no_version"` +
`reason=NO_VERSION_DIMENSION`，前端显式标橙色「版本未知」——
**绝不回落当前版本**。切 v2 属 B01 / B03 域。

---

## 6. 导出模板缺项与补法 + 交付前权限复核

| 项 | 起点 | 补法 |
|---|---|---|
| **序号** | **缺**（导出件整体丢弃引用） | `export_citation_lines.buildCitationLines` ⇒ `[n]`（与正文里的 `[n]` 同号） |
| **版本** | **缺** | `版本 {versionId}`；无版本维度 ⇒ `版本未知（该引用无版本维度，不得以当前版本顶替）` |
| **授权回查入口** | **缺** | `/api/v1/documents/{document_id}/source?versionId={v}`（**站内相对路径**，须回系统内带身份重新授权） |
| 导出件落引用块 | — | `ChatExportTurn.citations` + `pdf_export_service` 的「引用」块（**受开关约束**；默认档 PDF 与 V1.3 **逐字节一致**） |

**交付前复核（已有，本包核验未改）**：`assertSessionOwnership` →
`revalidateSessionDataAccess` → `buildExportPayload`（失权轮次**整轮隔离**）→
`recheckExportDelivery`。**禁止长期公开地址**：回查入口是相对路径；全仓无
预签名机制；唯一公开地址是数据质量报告分享（**1–30 天**过期、可吊销）。

---

## 7. 撤权后四类面结论

| 面 | 结论 | 判据 |
|---|---|---|
| **历史** | ✅ 该轮**隔离**（正文中性占位、引用置空） | `history_visibility._isolateMessage` |
| **导出** | ✅ 同上（不交付失权轮次；**引用不落进导出件**） | `session_history_service._turnFromRows(hidden=True)` |
| **预览 / 原件** | ✅ **403**（密级闸，先于任何字节/缓存读），不回显原件 | `document_service.getDocumentByCode` |
| **缩略图** | ⚠️ **本仓无独立缩略图通道** ⇒ **无法取证** | 缺口 **G2**（V1.3 已登记，本包复认） |

**可定位一例**：`200` + `status=resolved` + `reason=RESOLVED` + `versionId` +
`locator`（页 3 / 页框 / 坐标系）。
**不可定位两例**：① 版本行被清理 ⇒ `404` + `reason=VERSION_ROW_MISSING`
（**不猜页码、不回显原件指针**）；② 无版本维度 ⇒ `200` +
`status=no_version` + `reason=NO_VERSION_DIMENSION`（**不回落当前版本**）。

---

## 8. 实测命令与退出码

见 `verification.md` §9（逐条登记）。要点：

- `alembic upgrade head` ⇒ **0**（0219 → 0220）
- 本包新套件 ⇒ **0**（16 + 12 passed）
- 全量回归套件（起始套件 + 本包 2 个新文件 + 两条绑定相关既有文件）⇒ **0**
- 前端 `DocumentQaCitation.test.tsx` ⇒ **0**（8 passed）
- `git diff --check` ⇒ **0**

**本轮发现并修复的 4 个问题**（回归失败 → 最小修改 → 复跑绿）见
`verification.md` §7.1；其中 **#1 是「假绿陷阱」**（测试用 `user=None` ⇒
逐条可见性复核不生效 ⇒ 断言恒不成立）。

---

## 9. 交付物

| 文件 | 接收方 |
|---|---|
| `Harness/changes/2026-12-17-v14-a03/evidence-schema.md` | A05 / D06 / D07 |
| `Harness/changes/2026-12-17-v14-a03/claim-map.jsonl` | A05 / D06 |
| `Harness/changes/2026-12-17-v14-a03/locator-check.csv` | A05 / D06 |
| `Harness/changes/2026-12-17-v14-a03/coverage-denominator.json` | A05 |
| `Harness/changes/2026-12-17-v14-a03/binding-reachability.csv` | D07 / 评审 |
| `Harness/changes/2026-12-17-v14-a03/binding-chain-map.md` | 起点事实（上游固化，本包复用） |

---

## 10. 剩余阻塞

| # | 阻塞 | 归属 | 复跑条件 |
|---|---|---|---|
| 1 | **G1 / G2 签署** | 总控 | 签署后按总控顺序重跑 `verification.md` §7.3 |
| 2 | **G3 联调**（G1/G2 候选 + 第四批 P1-04） | 总控 | 前置项完成后联调；本包**未**把模拟结果计入 G3 |
| 3 | **切 v2 检索**（版本维度真正进生产） | B01 / B03 | 切 `DOCUMENT_VECTOR_COLLECTION=v2` 后重跑 `verification.md` §4 |
| 4 | **缩略图通道 + G2 取证** | 另包 | 有通道后单独取证 |
| 5 | **重算 CI 基线** | 本包**遗留** | 本批新增 **2** 个 integration 测试文件（`test_v14_a03_binding_pipeline.py` / `test_v14_a03_citation_export_and_revoke.py`）⇒ 分片下标轮转 ⇒ 需重算；**本批累计待重算 = #260（A02）+4 + 本包 +2** |
| 6 | 真实语料定位符覆盖率 | C01 / A01 | 授权脱敏语料到位后跑 `verification.md` §4 同款断言 |
| 7 | `evidence.payload` 补 `params` / 结果行 | 另包 | 会改既有 payload 契约（`computeResultHash` 口径固定） |

---

## 11. 合规自检

| 项 | 结果 |
|---|---|
| 明文凭据 / 个人信息 / 未脱敏业务正文 | **无**（测试库里的文档 id 为 `DOC-A03-*` 合成值；正文为合成条款） |
| 生产变更 / 生产流量 | **无** |
| 采购实际催交 / 发送 / ERP 写回 | **无**（本包未做业务侧演示） |
| 擅自推送 / 合并 / 开 PR | **无**（只在本分支提交，**未 push**） |
| 代签验收 | **无** |
| 迁移号冲突 | **无**（0220） |
| 破坏性操作 | 测试库专用（`qa_metadata_test_v14a03`）；Neo4j 指向 `7688` 测试实例；Milvus 逻辑库 `qa_v14a03`（**未** drop `default` 库集合） |
