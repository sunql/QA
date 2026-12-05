# 批 5d：页内高亮 + REGRAPH（图谱证据重建）—— 设计

> 2026-12-06。交付 3/4 的 P3 尾项：
> - **页内高亮**：V0.1 §2「点击片段跳转原页或对应行列」——引用卡片点回原文后**定位到具体位置**；
>   §7 交付 2 验收「用企业文件验证混合 PDF 扫描页覆盖…关键合同字段人工核对」依赖定位能力。
> - **REGRAPH**：设计稿 §6.6「图谱通道独立启停」、§5「发布及撤回按证据范围处理」——
>   图谱证据（Fact + 证据边）**缺重建入口**（批 5a 终审已确认：`seedGraphRelations` 只重建
>   Contract/SIGNED，**不能**重建事实与证据边；删文档中途失败后证据丢失只能人工重新 ACCEPT）。

## 目标

1. **页内高亮**：引用卡片点击原文 ⇒ 打开后**定位到命中位置**（高亮 + 滚动），按格式分档实现。
2. **REGRAPH**：一条管理动作，按文档重建图谱证据（Contract 锚点 + Fact + 证据边），幂等、可重复、
   不重跑解析/向量。

## 现状（实测定位）

| 位置 | 现状 |
|---|---|
| `app/api/v1/documents.py:272-320` `previewDocument` | PDF/图片 ⇒ **302** 到 `/source`（浏览器原生查看器）；TEXT/MD/HTML/OFFICE ⇒ 服务端渲染自包含 HTML |
| `app/services/document_preview_renderer.py:408-422` | 分派表：MD/HTML/TXT/IMAGE/OFFICE 服务端渲染；**PDF 不在服务端渲染**（无 PDF 渲染器） |
| `frontend/src/components/documents/DocumentQaCitationList.tsx` | 点引用 ⇒ `fetchDocumentSource(documentId,"inline",versionId)` ⇒ blob URL ⇒ `window.open`（**blob URL 无法带锚点**） |
| `app/domain/schemas.py:3234-3250` `DocumentJobCreate` | kind 枚举 `RETRY|REINDEX|REINDEX_INDEX`；`document_processing_job.kind` CHECK `('FULL','INDEX_ONLY')`（迁移 0191） |
| `app/services/graph_relation_service.py:89` `seedGraphRelations` | 重建 Contract 节点 + `Supplier-SIGNED->Contract` 边；**不重建** Fact/证据边 |
| `app/services/document_service.py:145` | 已注明「事实节点与证据边（不存在 seedGraphRelations 之类的旁路重建）」 |

## 设计

### 一、页内高亮（按格式分档）

| 格式 | 现状 | 本批目标 | 实现 |
|---|---|---|---|
| **OFFICE**（docx/xlsx/xls/pptx） | 服务端渲染 HTML | ✅ **真高亮**：块级锚点 + 滚动定位 + 高亮样式 | 渲染时给每个块加 `id="blk-{block_no}"`；新增只读端点 `GET /documents/{key}/preview/anchor?versionId=&blockIds=` 返回 `[{blockId, anchorId, page, sectionName, paragraphNo, textExcerpt}]`；前端打开 `/preview#blk-0007` 并滚动+高亮 |
| **TEXT/MD/HTML** | 服务端渲染 HTML | ✅ 弱形式：按段落号定位（无 bbox） | 同上锚点机制（段落级） |
| **PDF** | 302 → 浏览器原生查看器 | ⚠️ **只能「打开原件 + 提示页号」** | 引用卡片显示「第 N 页」，点击仍打开原件（服务端不渲染 PDF ⇒ 无区域高亮能力）。**不做**服务端 PDF 页图渲染 |
| **IMAGE** | 302 → 原图 | — | 无高亮 |

- 高亮定位信息来自**块 locator**（`page`/`paragraphNo`/`sectionName`/`pdfRegion` bbox）——DB 已有，
  无需新解析。PDF 的 bbox 存在但无渲染器 ⇒ 仅用于「未来若接 PDF 渲染」的预留。
- **锚点接口复用既有权限**：先过 `_resolveDocument` 密级闸；`blockIds` 必须在该版本下存在（防越权取他人块）。
- 前端：`DocumentQaCitationList` 点击引用时：若格式可高亮 ⇒ 打开 `/preview#anchor`（Office/TXT）
  并在 iframe 内滚动高亮；PDF/图片维持现状（打开原件）+ 页号提示。
- **明确不做**：服务端 PDF 渲染、页图生成、bbox 区域框选高亮（PDF）、跨文档合并预览。

### 二、REGRAPH（图谱证据重建）

**语义**：给定文档（catalog），从其**当前发布版本**的 **ACCEPTED 条款候选**重放图谱写入：
Contract 锚点 + Fact 节点 + EVIDENCED_BY 证据边（与批 5a 入图路径**同一函数**，保证幂等与一致）。

- **入口**：`POST /api/v1/documents/{catalogId}/graph/rebuild`（admin，`requireAdmin`）
  ⇒ 返回 `{"rebuiltFacts": n, "rebuiltEdges": n, "skipped": n}`。
- **幂等**：同事实同版本重复重建 ⇒ MERGE 命中、计数不增（同批 5a 语义）。
- **失败语义**：Neo4j 不可达 ⇒ 502/503 + 不改 DB（无 DB 改动）；单条失败 ⇒ 跳过该条 + warning，
  继续其余（返回 `skipped` 计数）。
- **范围**：只重建**该文档**的证据；不动其它文档；不动本体图；不动 Supplier/ItemMaster 等业务实体图
  （那些由 `seedGraphRelations` 负责，两者职责分离）。
- **不做**：批量重建全库、图谱队列任务（job kind 扩 'REGRAPH'）、撤回语义（撤回是删证据，非重建）。

**为何不入 job 队列**：`document_processing_job.kind` CHECK 是 `('FULL','INDEX_ONLY')`，扩值要动迁移 +
Worker 分派 + stage 语义（REGRAPH 无 PARSE/INDEX 段）；而重建是**幂等、秒级**的管理动作 ⇒
同步端点更直接。若未来需批量，再另开异步通道。

## 数据模型

**无迁移**（无新表/新列）：REGRAPH 只读既有候选表与图；页内高亮只读既有块 locator。

## 影响面

| 层 | 变化 |
|---|---|
| 后端 | 预览锚点端点（只读）+ 渲染器加块锚点 id；REGRAPH 端点 + 重建编排（复用批 5a 入图函数） |
| 前端 | 引用卡片点击分流（可高亮 ⇒ /preview#anchor；PDF/图片 ⇒ 现状）+ iframe 滚动高亮 |
| 图谱 | REGRAPH 写路径复用批 5a（幂等） |

## 失败与边界

| 情形 | 行为 |
|---|---|
| 文档无 ACCEPTED 候选 | 重建 0 条 ⇒ 返回计数 0 + 说明（不报错） |
| 文档无发布版本 | 404（无可重建的事实来源） |
| 非 admin | 403 |
| 旧版本候选（superseded） | 不重建（只取当前发布版本） |
| 预览锚点请求的 blockIds 不属于该版本 | 忽略未知 id（不泄露） |
| Office 渲染失败（预览返回提示页） | 无锚点 ⇒ 前端降级为「打开预览」 |

## 测试与验收

- **预览锚点**：Office 文档渲染 HTML 含 `blk-` 锚点 id；锚点端点返回块号/页/摘要；未知 blockIds 被忽略；
  密级 403；跨文档 versionId 404。
- **前端**：引用点击对 Office 打开 `/preview#blk-…`；PDF 仍打开原件（页号提示）。
- **REGRAPH**：造 1 文档 2 ACCEPTED 候选 ⇒ 重建 ⇒ 图里 1 Fact + 2 边；重复重建 ⇒ 计数不变（幂等）；
  非 admin 403；无候选 ⇒ 0；清空图后重建 ⇒ 事实与边恢复。
- 真栈：上传含图合同 → 确认条款 → 人工清掉该文档图证据 → REGRAPH ⇒ 事实/边恢复，检索仍能命中。

## 明确不做

服务端 PDF 渲染与页图、PDF bbox 区域高亮、图谱队列任务与批量重建、跨文档预览合并、
图片内表格结构化。

## 任务切分（5 任务）

1. **T1** 预览块锚点（渲染器加 id + 锚点端点）
2. **T2** 前端引用点击分流与 iframe 滚动高亮
3. **T3** REGRAPH 重建编排（复用批 5a 入图）+ 端点
4. **T4** 端到端验证（预览高亮 + REGRAPH 恢复）
5. **T5** 文档收口

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §2、§5、§6.6、§7
- 批 5a：`Harness/changes/2026-12-05-batch5a-multi-evidence-facts/summary.md`（证据写入函数、撤回语义）
- 批 3b：`Harness/changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md`（发布链）
