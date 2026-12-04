# 历史引用锁定版本 + 位置 —— 设计（交付 3 尾项）

> 2026-12-04。V0.1 设计稿 §6.5「历史引用使用当时保存的版本和位置，打开时按当前权限判断」
> 与 §7 交付 3 验收「旧引用能定位旧原件」的补齐。批 3a/3b 已把**向量侧**的版本维度做完
> （v2 集合含 version_id/parse_run_id/block_ids），但**引用侧**未消费 ⇒ 尾项缺口。

## 缺口（实测定位）

| 环节 | 现状 | 缺口 |
|---|---|---|
| v2 集合 | ✅ 有 `version_id` / `parse_run_id` / `block_ids` / `page_number` / `section_name` / `paragraph_no` | 无 |
| 引用产出 | `rag_qa_service.py:158` `citations = [{"id": idx+1, **c}]` 直接展开 chunk | **v2 chunk 的版本/定位字段未消费**；v1 chunk 本身无版本字段（v1 集合无版本维度） |
| 引用契约 | `DocQaCitation` 5 字段（id/document_id/document_name/chunk_text/score） | 无 version/定位维度 |
| 前端卡片 | `DocumentQaCitationList.tsx` 只显示文档名 + 分数 + 文本 | **不显示页码/章节；不可点回原文** |
| 打开原文 | `GET /documents/{key}/source`（ACL 先行）取**catalog 当前版本**的源文件 | **不按引用当时版本取** |
| 历史回放 | `session_message.citations`（JSONB，0047）已持久化引用；但 `loadHistory` 丢弃 citations（那是**喂 LLM 上下文**的刻意行为，不是存储丢失）；前端 `chatStore` 只在 **SSE 事件**时拿 citations | **历史会话回放拿不到引用卡片** |

## 设计（用户裁决：完整四件）

### ① 引用契约扩展

`DocQaCitation` 增字段（**加性，旧调用方零破坏**）：

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `versionId` | `number \| null` | v2 chunk 的 `version_id` | null = v1 集合（无版本维度）或旧数据 |
| `parseRunId` | `number \| null` | v2 chunk 的 `parse_run_id` | 溯源用 |
| `pageNumber` | `number \| null` | chunk `page_number`（哨兵 -1 ⇒ None） | 已有 `searchDocuments` 直出 |
| `sectionName` | `string \| null` | chunk `section_name`（哨兵 "" ⇒ None） | 同上 |
| `paragraphNo` | `number \| null` | chunk `paragraph_no` | 同上 |
| `blockIds` | `string[]` | v2 chunk `block_ids`（逗号串 ⇒ 列表；空 ⇒ []） | 证据块链 |

**v1 路径**：v1 集合无版本字段 ⇒ v1 态引用 versionId=null、定位字段仍可从 v1 chunk 取（page/section/paragraph 已有）⇒
**「点回原文」对 v1 仍可用（当前版本），但「锁定当时版本」只对 v2 成立**——这是 v1 集合无版本维度的固有限制，
在 UI 上如实表达（v1 引用不显示版本徽标，不假装能锁版本）。

### ② 前端卡片

- 显示「第 N 页 · 章节名」；v2 引用额外显示版本徽标（如「v2」）。
- 引用带 `versionId` ⇒ 点击跳 `/documents/{documentId}/source?versionId=…`（新窗口 inline）。
- 无 versionId（v1）⇒ 点击跳现有 `/documents/{documentId}/source`（当前版本）。
- 定位（page/section）以 tooltip/副标题呈现；不做页内高亮（预览渲染器的高亮能力另批——设计稿 §2「点击片段跳转原页」的高亮部分本批不实现，登记缺口）。

### ③ 打开时按当时版本取源

- 新增 `GET /api/v1/documents/{documentKey}/source?versionId=<int>`（**加性可选参数**；不传 = 现状行为）。
- 版本解析：`document_version.id = versionId AND catalog_id = catalog.id`（**必须带 catalog 约束**——
  否则可拿 A 文档的 versionId 去读 B 文档的源件）。
- ACL 先行不变：`service.getDocument` 的密级闸（403）/ 源件缺失（404）/ 存储不可用（503）三档语义不变。
- MinIO 对象键：按 `document_version.source_key` 取（**先读 version 行的 source_key**，不是 catalog 的
  storage_url）——这才是「当时版本」的真身。

### ④ 历史会话回放引用

- 后端：会话历史查询端点（读 `session_message` 的接口）**返回 citations**（仅 doc_qa 的 assistant 行；
  chat 行仍 NULL）。
- 前端：`chatStore` 历史加载时把 citations 还原到消息上（现只在 SSE 时 patch）。
- `loadHistory`（喂 LLM 上下文）**保持丢弃 citations 不变**——刻意行为，不动。

## 数据模型

**无新表**：`session_message.citations` 已是 JSONB（加字段进 JSON 即可，无需迁移）。

## 影响面

| 文件 | 改动 |
|---|---|
| `backend/app/services/rag_service.py` | `searchDocuments` 返回补 v2 版本/定位字段（v1 保持零新增字段的既有输出契约！） |
| `backend/app/services/rag_qa_service.py` | citations 组装带出版本/定位 |
| `backend/app/api/v1/documents.py` | `/source` 加 `versionId` 可选参数 + 按版本取源件 |
| `backend/app/api/v1/chat_history*.py`（先定位） | 历史端点返回 citations |
| `frontend/src/types/document.ts` | `DocQaCitation` 加字段 |
| `frontend/src/components/documents/DocumentQaCitationList.tsx` | 显示位置 + 可点回 |
| `frontend/src/stores/chatStore.ts` | 历史回放还原 citations |

## 约束

- **v1 输出契约零破坏**：`searchDocuments` 在 v1 态返回的 key 集合不变（批 3b 的红线）⇒ v2 的新字段**只在 v2 态出现**（或统一出现但 v1 恒 null/空——**取其一并在实现时定，测试钉死**）。
- ACL 不降级：按 versionId 取源件**同样过密级闸**（403 语义不变）。
- 越权防护：`versionId` 必须校验归属该 catalog（防跨文档读源件）。
- 真链溯源：`blockIds` 只在 v2 有（v1 为 []）。
- 前端：引用卡片可点开（新窗口）；i18n 双语；`DocQaCitation` 加字段是**加性**（旧数据缺字段 ⇒ undefined，前端容错）。
- 无迁移；A5 零影响（检索返回字段加性，不改排序/过滤）。

## 测试与验收

- 后端集成：v2 态 QA 引用带出版本/定位；v1 态引用契约零破坏（key 集合断言）；`/source?versionId=` 取当时版本源件
  （**跨文档 versionId ⇒ 404/403 拒绝**）；历史端点返回 citations。
- 前端：引用卡片显示「第 N 页」；点击带 versionId 跳 source；历史回放显示引用卡片。
- A5 回归（引用字段加性不改检索语义）。
- 容器冒烟：上传 → 检索命中 → 引用带版本 → 点回当时版本源件。

## 明确不做

- 页内高亮（预览渲染器高亮能力另批）
- v1 集合补版本维度（v1 已定下线，批 3c 前不做）
- 引用导出/引用报告
