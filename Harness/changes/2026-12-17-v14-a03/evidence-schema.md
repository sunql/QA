# A03 · V1.4 —— 证据结构契约（evidence-schema）

> 接收方：**A05**（覆盖率分母）/ **D06**（历史交付核对）/ **D07**（口径评审）
> 契约版本沿用 V1.3：`evidence-envelope-v1` / `claim-map-v1`；本包**只加不改**
> （新增字段一律**加性**）。

---

## 1. 两张表

### 1.1 `evidence`（证据行）

| 列 | 类型 | 本包变化 | 含义 |
|---|---|---|---|
| `id` | BIGINT PK | — | 证据 id |
| `claim_id` | BIGINT FK `knowledge_claim.id`（可空） | — | **旧单 FK**（兼容双读保留）；文档/数值证据可为空 |
| `source_type` | VARCHAR(30) | — | `DOCUMENT` / `SQL_QUERY` / `METRIC_RESULT` / `WIKI_PAGE` |
| `source_id` | VARCHAR(128) | — | 资产键（文档 `document_id`）/ wiki 页 id |
| `asset_id` | VARCHAR(128) | — | **资产**（0218） |
| `version_id` | INTEGER | — | **版本**（`document_version.id`）；**NULL = 版本未知**（v1 检索态） |
| `segment_id` | VARCHAR(128) | — | **片段**（`document_block.block_id`） |
| `original_pointer` | VARCHAR(512) | — | **原件指针快照**（`document_version.source_key`） |
| `locator` | JSONB | — | **定位符**（见 §2） |
| `step_id` | VARCHAR(64) | — | **步骤号**（本包：chat 多步逐步写真值） |
| `execution_id` | UUID | — | **执行号**（P1-03.T04） |
| `session_id` | VARCHAR(64) | — | 会话 id |
| `content_hash` | VARCHAR(64) | — | 内容指纹（片段级） |
| `payload` | JSONB | — | SQL 六键 / 指标十一键 / 文档 `{"envelope": …}` |

### 1.2 `claim_evidence`（结论 ↔ 证据绑定行）

| 列 | 类型 | 本包变化 | 含义 |
|---|---|---|---|
| `id` | BIGINT PK | — | — |
| `claim_id` | BIGINT FK `knowledge_claim.id` | **改为可空**（0220） | 非空 ⇒ **wiki 结论**；NULL ⇒ **问答结论** |
| `session_id` | VARCHAR(64) | **新增**（0220） | 问答结论的会话 id |
| `evidence_id` | BIGINT FK `evidence.id` | — | — |
| `role` | VARCHAR(30) | — | `SUPPORTS` / `QUANTIFIES` / `DERIVED_FROM` |
| `execution_id` | UUID | — | 绑定发生时的执行号 |
| `step_id` | VARCHAR(64) | — | 绑定发生时的步骤号 |
| `created_time` | TIMESTAMPTZ | — | — |

**两类结论的读法**（⚠️ 读侧必须区分）：

| `claim_id` | 结论类型 | 结论正文在哪 | 定位键 |
|---|---|---|---|
| 非空 | wiki 结论 | `knowledge_claim.claim_text` | `claim_id` |
| NULL | 问答结论 | `session_message.content` | `session_id` + `execution_id`（+ `step_id`） |

**NULL 不是「没有结论」** ⇒ `buildClaimMap` 已由内连接改**外连接**（否则问答
结论那几行**整行丢掉**）。

---

## 2. 定位符（`locator`，加性）

坐标系必须显式写出：`normalized-0-1-top-left`（PDF 页框）。

| kind | 字段 | 来源 |
|---|---|---|
| `pdf` | `page`（1-based）、`bbox`（归一化 0..1 四元组）、`coordSystem` | `document_block.locator.pdfRegion` |
| `excel` | `sheet`、`cellRange`、`rowStart/rowEnd/colStart/colEnd` | Excel 适配器写进 `document_block.locator` |
| `excelImage` | `sheet`、`cellRange`、`mediaSha256`、`anchor{objectId, anchorType, pageCoords}` | `graphic_evidence`（B04 锚点口径） |
| `image` | `page`、`imageSha256`、`imageOrdinal`、`bbox` | `document_block.locator` |
| `text` | `page` / `sectionName` / `paragraphNo` | `document_block.locator` |

⚠️ **缺失即未知**：取不到的字段**不填默认值、不猜页码**；块命中不了 ⇒
定位符为空 / 只有引用帧自带的页码章节段号 ⇒ **绝不回落「第一页」**。

---

## 3. 证据信封（`payload.envelope`，契约 `evidence-envelope-v1`）

```json
{
  "contract": "evidence-envelope-v1",
  "asset":   { "assetId": "DOC-A03-0001" },
  "version": { "versionId": 12, "parseRunId": 3 },
  "segment": { "segmentId": "b_1_0001" },
  "original":{ "pointer": "s3://qa-knowledge-sources/sources/<hash>/contract-v1.pdf" },
  "locator": { "kind": "pdf", "page": 3, "bbox": [0.1,0.2,0.5,0.4],
               "coordSystem": "normalized-0-1-top-left" }
}
```

**四个必答项**：资产 / 版本 / 片段 / 原件指针。⚠️ `version.versionId` 允许
为 `null` = **版本未知**（v1 检索态）—— **不省略、不回落当前版本**。

---

## 4. 回查目标（`GET /api/v1/evidences/{id}/target`）

| `status` | `reason` | 含义 |
|---|---|---|
| `resolved` | `RESOLVED` | 可定位（版本行在、归属该文档、指针在） |
| `no_version` | `NO_VERSION_DIMENSION` | 该证据**没有版本维度** ⇒ **不得以当前版本顶替** |
| `unknown_version` | `ORIGINAL_POINTER_MISSING` | 版本行在，但**原件指针**缺失或不可解析 |
| 404 | `NOT_DOCUMENT_EVIDENCE` | 不是文档型证据（SQL / 指标没有原件） |
| 404 | `NO_ASSET` | 证据未绑定资产 |
| 404 | `VERSION_ROW_MISSING` | **缺依赖**：版本行已清理 / 不属于该文档 |
| 403 | —— | 密级闸（文档密级不足） |

⚠️ 「原件对象在对象存储里被删」**不在本端点判定**（存储故障与「对象不存在」
不可区分 ⇒ 会把基础设施故障误报成 404）⇒ 该情形在**取件**端点
（`GET /documents/{key}/source?versionId=`）如实返回 404
（`MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND`）。

---

## 5. 结论 ↔ 证据映射（`claim-map.jsonl`，契约 `claim-map-v1`）

**一行 = 一个结论 × 一条证据**（粒度刻意不折叠）：

| 字段 | 说明 |
|---|---|
| `contract` | `claim-map-v1` |
| `executionId` / `stepId` | 本次执行 / 步骤（逐步互不覆盖） |
| `sessionId` | 问答结论所在会话（wiki 结论为空） |
| `claimId` / `claimText` / `claimType` / `pageId` | wiki 结论侧（问答结论为 `null`） |
| `claimKind` | `wiki` / `answer`（**新增**，读侧区分两类结论） |
| `role` | `SUPPORTS` / `QUANTIFIES` / `DERIVED_FROM` |
| `evidenceId` / `sourceType` | 证据侧 |
| `evidenceExecutionId` | 证据侧的执行号（与绑定侧不一致时**并列呈现**，不静默择一） |
| `assetId` / `versionId` / `segmentId` / `originalPointer` / `locator` / `contentHash` | 证据信封 |

**分母口径**：映射只含**绑定侧 `execution_id` 非 NULL**的行 ⇒ 分母 = 「本次
执行内可归属的绑定数」；NULL（未知）单独统计。

---

## 6. 本包的契约变更清单（全部加性）

| # | 变更 | 兼容性 |
|---|---|---|
| 1 | `claim_evidence.claim_id` 可空 + 新增 `session_id` | 旧行全非空 ⇒ 旧读侧（内连接语义）逐字不变 |
| 2 | `EvidenceTargetRead.reason` | 加性字段（旧客户端忽略） |
| 3 | `DocumentPreviewAnchorRead.locator` | 加性字段 |
| 4 | `ChatExportTurn.citations` | 加性字段；**导出件输出**受开关约束（默认关 ⇒ PDF 逐字节一致） |
| 5 | `buildClaimMap` 输出增 `sessionId` / `claimKind`；改外连接 | 行集合在「只有 wiki 结论」时不变 |
| 6 | `persistDocumentEvidence` / `buildDocumentEvidenceEnvelope` 的 `versionId` 允许 `None` | 传 int 时输出逐字不变 |
