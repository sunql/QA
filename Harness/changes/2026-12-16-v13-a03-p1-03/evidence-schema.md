# 证据信封 schema（A03 · P1-03 · 专项交付）

> 包号：A03 · P1-03（V1.3 统一问答与融合评测 · W2–3）
> 代码提交：`be61b3fa`（代码）+ `8391549c`（回退演练），分支 `feat/v13-a03-p1-03`，基点 `origin/main b44d1f59`
> 迁移：`0218_evidence_envelope_binding`（down_revision = `0217`）
> 接收方：**A05**（覆盖率分母与逐结论映射消费）、**D06**（历史交付核对）

---

## 1. 为什么要有「信封」

存量 `evidence` 表只记「这条证据来自哪条 SQL / 哪个 wiki 页」，**记不下**
「说的是哪份资产的哪一版的哪一段，原件在哪，页框/单元格在哪」。
⇒ 文档引用无法**逐条回查原文**，换版后也无法证明旧引用仍指旧版。

本包引入**证据信封 v1**（`evidence-envelope-v1`）：一行的信封字段回答四个
必答问题 —— **资产 / 版本 / 片段 / 原件指针** —— 另附**定位符**（页框、
单元格、图片哈希、引用锚点）。

---

## 2. 列级契约（`evidence` 表，0218）

| 列 | 类型 | 可空 | 含义 | 存量行 |
|---|---|---|---|---|
| `asset_id` | VARCHAR(128) | 是 | 资产键（文档 `document_catalog.document_id` 或数据表资产键） | NULL = 未知 |
| `version_id` | INTEGER | 是 | 版本（`document_version.id`） | NULL = 未知 |
| `segment_id` | VARCHAR(128) | 是 | 片段（`document_block.block_id` 或 chunk_id） | NULL = 未知 |
| `original_pointer` | VARCHAR(512) | 是 | 原件指针**快照**（`document_version.source_key`） | NULL = 未知 |
| `step_id` | VARCHAR(64) | 是 | 执行内的**步骤** id（多步逐步关联） | NULL = 未知 |
| `locator` | JSONB (`none_as_null=True`) | 是 | 定位符（见 §3） | NULL = 未知 |

⚠️ **存量行恒 NULL = 「未知」，不是「没有出处」** ⇒ 消费侧**不得**把 NULL
默认成「当前版」「第一页」「第一个表格」。

索引：`ix_evidence_version_id`、`ix_evidence_asset_id`（**部分索引**，只覆盖
非 NULL 行 ⇒ 存量行不占索引空间）。

### 2.1 `claim_evidence` 表（0218）

| 列 | 类型 | 可空 | 含义 |
|---|---|---|---|
| `execution_id` | UUID | 是 | **绑定发生时**的执行号（数字结论 ↔ 规则结论的连接键） |
| `step_id` | VARCHAR(64) | 是 | 绑定时的步骤 id |

索引：`ix_claim_evidence_execution_id`（部分索引）。

⚠️ 绑定侧 `execution_id` 为 NULL 的行**不进**「本次执行的逐结论映射」
（见 §5）⇒ 映射的分母是「本次执行内**可归属**的绑定数」，未知量单独统计。

---

## 3. 定位符（`locator`）口径

定位符是**加性**结构：不同来源类型给不同字段；**坐标系必须显式写出**
（`coordSystem`）—— 仓内既有 PDF 页框口径是「归一化 0..1、左上原点」（见
`pdf_region_router` 模块头），但此前**只存在于注释里** ⇒ 跨系统消费无法
自证 ⇒ 本包把它固化成字段。

| `kind` | 字段 | 来源 |
|---|---|---|
| `pdf` | `page`（1-based）、`bbox`（归一化 0..1 四元组）、`coordSystem`、可选 `paragraphNo` / `sectionName` | `document_block.locator.pdfRegion` |
| `excel` | `sheet`、`cellRange`、`rowStart` / `rowEnd` / `colStart` / `colEnd`、可选 `printArea` | `document_block.locator`（Office 适配器） |
| `excelImage` | `sheet`、`cellRange`、`mediaSha256`、`anchor{objectId, anchorType, pageCoords}` | `graphic_evidence` 行 |
| `image` | `page`、`imageSha256`、`imageOrdinal` | `document_block.locator`（图像块） |
| `text` | `page` / `sectionName` / `paragraphNo` | 其余块 |

### 3.1 坐标系常量

```
COORD_SYSTEM_PDF_NORMALIZED = "normalized-0-1-top-left"
```

含义：bbox = `[x0, y0, x1, y1]`，取值 0..1，原点**左上角**。

### 3.2 「缺失即 unknown」红线

- 页框形状不对（元素数 ≠ 4 / 非数值）⇒ **不产出 `bbox`**（**不补 `[0,0,0,0]`**）
  ——补默认值会让回查定位到页面左上角，**看起来能点开、其实指错位置**；
- 页码缺失 ⇒ 不产出 `page`（**不填 1**）；
- 单元格范围缺失 ⇒ 不产出 `cellRange`（**不填 A1**）；
- 图片哈希缺失（纯形状 / 连线）⇒ 不产出 `mediaSha256`，但**锚点仍在**
  （「图片哈希缺失」≠「定位信息缺失」）。

---

## 4. 信封（`payload.envelope`）形状

```json
{
  "contract": "evidence-envelope-v1",
  "asset":   { "assetId": "DOC-A03-0001", "documentName": "合同与送货表" },
  "version": { "versionId": 1, "parseRunId": 1, "mimeType": "application/pdf",
               "sha256": "…" },
  "segment": { "segmentId": "b_1_0001" },
  "original":{ "pointer": "s3://qa-knowledge-sources/sources/…/contract-v1.pdf" },
  "locator": { "kind": "pdf", "page": 3, "bbox": [0.1,0.2,0.5,0.4],
               "coordSystem": "normalized-0-1-top-left" }
}
```

`original.pointer` 是**快照**（不是活链接）⇒ 版本行被清理后仍能说清
「当时指哪一份原件」，从而把「版本不存在」与「原件已被回收」**区分开**。

---

## 5. 逐结论映射契约（`claim-map-v1`）

`claim_evidence_service.buildClaimMap(session, executionId, stepId=None)` 返回
**一行 = 一个结论 × 一条证据**（角色 + 该证据的信封）。

| 字段 | 含义 |
|---|---|
| `contract` | `claim-map-v1` |
| `executionId` / `stepId` | 本次执行 / 本步（按**绑定时记录**的 `claim_evidence` 列过滤） |
| `claimId` / `claimText` / `claimType` / `pageId` | 结论侧 |
| `role` | `SUPPORTS` / `QUANTIFIES` / `DERIVED_FROM` |
| `evidenceId` / `sourceType` | 证据侧 |
| `evidenceExecutionId` | **证据侧**的执行号（与绑定侧并列呈现；不一致时**不静默择一**） |
| `assetId` / `versionId` / `segmentId` / `originalPointer` / `locator` / `contentHash` | 证据信封 |

粒度刻意到「结论 × 证据」：**一条结论多来源**与**同一来源多结论**两种关系
都要逐条可见（不可折叠成一对多）。

---

## 6. 角色与来源类型的相容性（沿用 0211 的稳定契约，**未扩**）

| 角色 | 允许的 `source_type` |
|---|---|
| `SUPPORTS` | 任意（文档型证据走这条） |
| `QUANTIFIES` | `SQL_QUERY` / `METRIC_RESULT`（数值/口径） |
| `DERIVED_FROM` | `WIKI_PAGE`（原文出处；跨页出处拒绑） |

⚠️ 本包**没有**给 `DERIVED_FROM` 增加 `DOCUMENT`：文档结论的「页」与
wiki 页不是同一维度，扩进去会让既有的**跨页伪造检查**失效。

拒绝原因码（7 个，沿用 0211，不变）：`CLAIM_NOT_FOUND` /
`EVIDENCE_NOT_FOUND` / `UNKNOWN_ROLE` / `ROLE_SOURCE_INCOMPATIBLE` /
`CROSS_PAGE_REFERENCE` / `UNVERIFIABLE_ORIGIN` / `ROLE_CONFLICT`。

---

## 7. 回查目标契约（`citation_target_service`）

| 状态 | 含义 | 处置 |
|---|---|---|
| `resolved` | 版本存在、归属该文档、可用 | 按该版本回查（`/documents/{key}/source?versionId=`） |
| `no_version` | 引用**没有版本维度**（v1 检索态） | 如实标注「版本未知」；**不得**按最新版顶替 |
| `unknown_version` | 版本行查不到 / 不属于该文档 | **拒绝**回查（404；与「不存在」同样处置，不泄露存在性） |

HTTP 面：`GET /api/v1/evidences/{evidence_id}/target`
- 200 `resolved` / 200 `no_version`；
- **403**：文档密级闸（无权）；
- **404**：未知版本 / 非文档型证据 / 证据未绑定资产。

---

## 8. 兼容性红线

1. `Evidence.claim_id`（单外键）**保留不动**；`claim_evidence` 是权威多对多关系；
2. `evidence.payload` 的既有形状（SQL_QUERY 六字段 / METRIC_RESULT 十字段）
   **不变**；信封放在 `payload.envelope` 子键下，**加性**；
3. `EvidenceRead` 只**加**字段（`executionId` / `assetId` / `versionId` /
   `segmentId` / `originalPointer` / `stepId` / `locator`），旧消费方零破坏；
4. 历史可见性：`no_version` 的引用**不**因此隔离（否则 v1 检索态的历史问答
   会被整段清空 = 过度处置）；`unknown_version` ⇒ 该条回答隔离。
