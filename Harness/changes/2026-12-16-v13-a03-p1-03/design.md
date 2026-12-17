# A03 · P1-03 逐结论证据与原文回查 —— 设计（design）

> 包号：A03 · P1-03 · 分支 `feat/v13-a03-p1-03` · 代码 `be61b3fa`（代码）+ `8391549c`（回退演练）
> 字段级契约见 **`evidence-schema.md`**（专项交付，本文件只讲取舍）

---

## 1. 边界（不越界）

| 归属 | 本包**不**做 |
|---|---|
| A02（P1-01） | 不改 Chat 编排与执行号**生成**逻辑；只**读**统一执行上下文 |
| A01（P1-02） | 不改知识检索入口 |
| B01（P0-02） | 不改公共发布与版本指针 |
| B02（P0-04） | 不改 Office 适配器（只**读**其产出的 `locator`） |
| C01（P0-03） | 不改 PDF 解析（只**读**其产出的 `pdfRegion`） |
| D 线 | 不改权限判定与撤权屏障（只**消费**其判定结果） |

本包**只做一件事**：把「一次执行里的结论 ↔ 证据 ↔ 原件」这条链**落成数据**，
并让「按当时版本回查原件」成为**可判定**的事。

---

## 2. 三个设计决定

### 决定 1：信封进**列**，不进 payload

**候选 A**：全部塞进 `evidence.payload`（JSONB，零迁移）。
**候选 B**：`asset_id` / `version_id` / `segment_id` / `original_pointer` /
`step_id` / `locator` 各占一列 + payload 里放**信封**副本。

**选 B**，理由：

1. **可查询**：`locator-check.csv`、覆盖率分母、「某版本的证据有几条」这类
   统计需要 SQL 过滤（JSONB 路径查询要 GIN 索引，本仓没有）；
2. **ORM ↔ 迁移 SSOT**：仓内规则要求「列进 ORM + CHECK 进 ORM」，JSONB
   里的字段没有这条保障；
3. payload 仍是**加性**的（`payload.envelope`），既有消费方零破坏。

**代价**：一次迁移（0218）+ ORM 同步。已按「只加列、不回填」处理 ⇒
存量行 NULL = 未知。

### 决定 2：`original_pointer` 是**快照**，不是活链接

`document_version.source_key` 已经能给出原件指针，为什么还要存一份？

因为**版本行会被清理**（换版、清理策略、误删）。若证据只存 `version_id`：

- 版本行没了 ⇒ 「当时指哪一份原件」就**永久丢失** ⇒ 只能回答「查不到」，
  无法区分「版本不存在」与「原件已被回收」。

存快照 ⇒ 版本行没了也能说清「当时指的那一份是 `s3://…/contract-v1.pdf`」
⇒ **已失效链接**可以**精确归因**（A05 的「无法定位原因」要用）。

⚠️ 因此它**不是**活链接：`version_id` 才是活的那一半（回查时优先用它）。

### 决定 3：坐标系**固化成字段**

仓内 PDF 页框口径是「归一化 0..1、左上原点」，但**只写在模块注释里**
（`pdf_region_router` / `document_parser`）⇒ 跨系统消费（前端、评测脚本、
外部审核方）无法自证「这个 bbox 是什么坐标」。

⇒ `locator.coordSystem = "normalized-0-1-top-left"` 显式落库。
这不是新增口径，是把**既有口径**写成**可核对的事实**。

---

## 3. 数据流

```
一次执行（executionId）
  ├─ step-1（stepId）
  │    ├─ 数字结论：SQL_QUERY / METRIC_RESULT 证据
  │    │     └─ evidence.execution_id + evidence.step_id + payload(metric_version)
  │    └─ 规则结论：DOCUMENT 证据
  │          └─ evidence.{asset_id, version_id, segment_id, original_pointer, locator}
  └─ claim_evidence（claim_id × evidence_id × role × execution_id × step_id）
        └─ buildClaimMap(executionId) ⇒ claim-map.jsonl（结论 × 证据 逐条）
```

回查方向：

```
citation / evidence
  └─ resolveCitationTarget / resolveEvidenceTarget
        ├─ resolved        → /documents/{key}/source?versionId=N（按当时版本取字节）
        ├─ no_version      → 如实标注「版本未知」（**不**按最新版顶替）
        └─ unknown_version → 404（拒绝回查；与「不存在」同样处置）
```

---

## 4. 与既有契约的相容

| 既有契约 | 本包的处理 |
|---|---|
| `Evidence.claim_id`（单外键） | **保留不动**；`claim_evidence` 是权威多对多 |
| 7 个拒绝原因码（0211） | **不扩不改** |
| 角色 ↔ 来源类型相容表 | **不扩**（`DERIVED_FROM` 仍只接 `WIKI_PAGE`） |
| `citation_anchor` 归一口径 | **不碰**（引用侧继续用它） |
| `/documents/{key}/source?versionId=` | **不碰**（字节面已具备：403/404/503 三档） |
| `history_visibility` 文档级复核 | **扩展**一维：版本行已清理 ⇒ 隔离 |
| `EvidenceRead` DTO | **只加字段** |

---

## 5. 为什么「没有版本号」不等于「版本已失效」

历史可见性里若把 `no_version` 也判为不可追溯 ⇒ **v1 检索态的整段历史问答
会被清空**（默认配置 `DOCUMENT_VECTOR_COLLECTION=v1` ⇒ 引用本来就没有版本
维度）⇒ 过度处置。

⇒ 分成两个状态：

- `no_version`：**不隔离**（历史保留），但回查面**如实标注**「版本未知」，
  前端卡片显式打「版本未知」标（`DocumentQaCitationList`），
  **不得**让人误以为打开的就是被引用的那一版；
- `unknown_version`：**隔离**（引用带版本号，而那个版本已经没了 ⇒ 不可追溯）。

---

## 6. TDD 落点

| 缺陷 | 先写的失败用例 | 最小修改 |
|---|---|---|
| 证据记不下资产/版本/片段/原件指针 | `test_document_evidence_binds_asset_version_segment_and_pointer` | 迁移 0218 + `document_evidence_service` |
| 坐标系无处可存 | `test_pdf_block_locator_carries_page_bbox_and_coord_system` | `locator.coordSystem` 字段 |
| 绑定不记执行号/步骤号 | `test_multi_step_bindings_do_not_overwrite_each_other` | `claim_evidence.execution_id/step_id` |
| 引用复核不看版本 | `test_history_isolates_citation_whose_version_was_deleted` | `_citationVersionsUnverifiable` |
| 没有「按证据绑定版本回查」的端点 | `test_evidence_target_endpoint_rejects_deleted_version` | `GET /evidences/{id}/target` |

⚠️ 缺陷来源：**任务书判据 vs 现状的差**（`baseline.md` §4.2 逐条列出），
不是线上事故。因此本包**未做**「先制造线上缺陷再修」的表演式 RED，
而是**先写判据用例**（在实现前即存在）→ 实现 → GREEN。

---

## 7. 迁移编号协调（D04）

见 `baseline.md` §3。要点：本包 = `0218`，down_revision = `0217`（D04 的
迁移，本分支逐字携带）⇒ **D04 先合、A03 后合**。

---

## 8. 已知不做

| 项 | 原因 |
|---|---|
| 给 `DERIVED_FROM` 增加 `DOCUMENT` | 会让既有「跨页出处」伪造检查失效（文档的「页」与 wiki 页不同维） |
| 导出 PDF 里带引用链接 | `ChatExportTurn` 无 citations 字段；加它会动 `pdf_export_service` 的排版契约（**超本包范围**，登记为缺口 G3） |
| 采购知识检索证据带文档版本 | `sourceRef` 只有 `documentId`、无版本 ⇒ 属 P1-09/A04 题库链（**不越界**） |
| 前端 `fetchDocumentPreview` 加 versionId | 当前**无任何调用方**持有版本号 ⇒ YAGNI；版本锁定的预览走 `/preview?documentKey=&versionId=`（已具备） |
| 把证据写进 Milvus / 业务库 | 本包只落元数据库 |
