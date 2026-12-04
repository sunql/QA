# 历史引用锁定版本 + 位置 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 引用带出文档版本 + 定位（页/章节/段/块），前端可点回**当时版本**的原文，历史会话回放也能看到引用卡片——补齐 V0.1 §6.5「历史引用使用当时保存的版本和位置，打开时按当前权限判断」与 §7 交付 3 验收「旧引用能定位旧原件」。

**Architecture:** v2 集合已有 `version_id`/`parse_run_id`/`block_ids`（批 3a 底座）⇒ 本批做**引用侧消费**：① `searchDocuments` v2 态返回补版本/定位字段（v1 态输出 key 集合**零变化**——批 3b 红线）② QA citations 组装带出 ③ `/documents/{key}/source?versionId=` 按当时版本取源件（ACL 先行 + 跨文档 versionId 拒绝）④ `loadFullMessages` select 加 citations（表列已存在，无需迁移）+ 前端历史回放还原。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Milvus；React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-12-04-historical-citation-version-anchor-design.md`

## Global Constraints

- **v1 输出契约零破坏**：`searchDocuments` 在 v1 态返回的 key 集合逐字不变（批 3b 红线）⇒ v2 新字段**只在 v2 态出现**（v1 态不新增 key）
- **ACL 不降级**：`/source?versionId=` 仍先过 `service.getDocument` 密级闸（403）/ 源件缺失（404）/ 存储不可用（503）三档语义不变
- **跨文档 versionId 拒绝**：解析版本必须带 `catalog_id` 约束（防拿 A 文档的 versionId 读 B 文档源件）
- **无迁移**：`session_message.citations` 已是 JSONB（加字段进 JSON 即可）
- **`loadHistory`（喂 LLM 上下文）保持丢弃 citations 不变**（刻意行为）；只改 `loadFullMessages`（历史面板）
- 真实 PG（`qa_metadata_test_sdd:5433` + `TEST_NEO4J_URI=bolt://localhost:7688`，DSN 配法见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-4-report.md`）；禁 sqlite
- TS strict / 无 `any` / 不用 `.at()`；i18n 双语；`camelCase` 函数；函数 < 50 行；文件 ≤ 800；ruff 只查改动文件
- 加性契约：`DocQaCitation` 新字段对旧数据为 undefined ⇒ 前端容错（`?? null`）
- 基线红不算：catalog 2（test_create_get_roundtrip/test_list_filter_by_security_level）、test_orm_check_constraints 2 红、菜单 2 红、chat 流式 1 红、alembic check 既有 diff、ruff 既有 import 债

## 文件结构图

```
backend/
  app/services/rag_service.py          # 改：v2 态返回补 version_id/parse_run_id/block_ids（v1 零变化）
  app/services/rag_qa_service.py       # 改：citations 组装带出版本/定位
  app/api/v1/documents.py              # 改：/source 加 versionId 可选参数 + 按版本取源件
  app/services/session_history_service.py # 改：loadFullMessages select 加 citations
  app/domain/schemas.py                 # 改：SessionMessageRead 加 citations
  app/tests/integration/test_citation_version_anchor.py  # 新
frontend/src/
  types/document.ts                     # 改：DocQaCitation 加字段
  components/documents/DocumentQaCitationList.tsx  # 改：显示位置 + 可点回
  stores/chatStore.ts                   # 改：历史回放还原 citations
  tests/DocumentQaCitation.test.tsx      # 新
```

---

### Task 1: 引用侧带出版本与定位（后端）

**Files:**
- Modify: `backend/app/services/rag_service.py`（v2 分支返回）、`backend/app/services/rag_qa_service.py`（citations 组装）
- Test: `backend/app/tests/integration/test_citation_version_anchor.py`（新建）

**Interfaces:**
- Consumes: 批 3a 的 v2 chunk 字段 `version_id`/`parse_run_id`/`block_ids`（`milvus_document_search.searchDocumentChunksV2` 已直出）
- Produces: `searchDocuments` 在 **v2 态**返回项额外含 `version_id` / `parse_run_id` / `block_ids`（**v1 态返回 key 集合不变**）；QA citations 事件里每项含 `versionId`/`parseRunId`/`pageNumber`/`sectionName`/`paragraphNo`/`blockIds`

- [ ] **Step 1: 写失败测试**（真实 PG + 打桩 Milvus；照 `test_search_cutover.py` 的开关态与 stub 形态）：
  - (1) v2 态：`searchDocuments` 返回项含 `version_id`/`parse_run_id`/`block_ids`（非空、等于写入值）
  - (2) **v1 态零破坏**：返回项的 key 集合**恰为 v1 既有集合**（断言 `set(out) == _V1_OUTPUT_KEYS`，不新增 key）
  - (3) QA citations 事件：v2 态每项含 `versionId`/`pageNumber`/`sectionName`/`paragraphNo`/`blockIds`
  - (4) 哨兵归一：`page_number=-1` ⇒ `pageNumber=None`；`section_name=""` ⇒ `sectionName=None`；`block_ids=""` ⇒ `[]`（**不产出 `[""]` 噪声**）
  - (5) v1 态 citations：版本字段为 None/[]，定位字段仍可用（v1 chunk 有 page/section）
- [ ] **Step 2: RED** → **Step 3: 实现**：
  - `rag_service.py`：v2 分支（`_searchDocumentsV2`）返回项补三字段（**v1 分支一行不动**）；哨兵归一集中在该分支
  - `rag_qa_service.py:158` citations 组装：把 chunk 的版本/定位字段映射为 camelCase 引用字段
  - **不改** `searchDocumentChunks`/`searchDocumentChunksV2`（Milvus 层字段已齐）
- [ ] **Step 4: GREEN** —— 跑新测试 + `pytest app/tests/integration/test_search_cutover.py -q`（v1 契约守卫必须仍绿）
- [ ] **Step 5: Commit** `feat(doc-qa): 引用带出文档版本与定位（v1 输出契约零变化）`

---

### Task 2: 按当时版本取源件（/source?versionId=）

**Files:**
- Modify: `backend/app/api/v1/documents.py`（`/source` 端点）、`backend/app/services/document_source_service.py`（按版本取源）
- Test: `backend/app/tests/integration/test_citation_version_anchor.py`（追加）

**Interfaces:**
- Consumes: `document_version.source_key`（当时版本的 MinIO 对象键）、Task 1 的引用字段
- Produces: `GET /api/v1/documents/{documentKey}/source?versionId=<int>`——不传 = 现状行为；传了 = 按该版本取源件

- [ ] **Step 1: 写失败测试**：
  - (1) 不传 versionId ⇒ 现状行为（当前版本源件，字节相同）
  - (2) 传本 catalog 的有效 versionId ⇒ 返回**该版本**的源件字节（造两版本不同字节断言）
  - (3) **跨文档 versionId ⇒ 404/403 拒绝**（不泄露他人源件）
  - (4) 不存在的 versionId ⇒ 404；ACL 无权限 ⇒ 403（密级闸先于版本解析）
  - (5) 存储不可用 ⇒ 503（三档语义不变）
- [ ] **Step 2: RED** → **Step 3: 实现**：
  - 端点加 `versionId: int | None = Query(default=None)`（**加性可选**）
  - 版本解析：`select(DocumentVersion).where(DocumentVersion.id == versionId, DocumentVersion.catalog_id == catalog.id)`——**catalog 约束强制**
  - 取源：按版本行的 `source_key`（**不是** catalog 的 storage_url）读对象存储；版本行缺 source_key ⇒ 404
  - ACL 顺序不变：`getDocument` 密级闸 → 版本解析 → 取源
- [ ] **Step 4: GREEN** + 回归 `pytest app/tests/integration/test_document_catalog_api.py app/tests/integration/test_document_source*.py -q`（若后者存在）
- [ ] **Step 5: Commit** `feat(doc-source): 原文源件支持按引用当时版本取（catalog 归属强校验）`

---

### Task 3: 历史回放带出引用（后端）

**Files:**
- Modify: `backend/app/services/session_history_service.py`（`loadFullMessages` select 加 `SessionMessage.citations`）、`backend/app/domain/schemas.py`（`SessionMessageRead` 加 citations 字段）
- Test: `backend/app/tests/integration/test_citation_version_anchor.py`（追加）

**Interfaces:**
- Produces: `GET /api/v1/sessions/{sessionId}/messages` 的每条消息含 `citations`（仅 doc_qa 的 assistant 行有值；chat 行 null）

- [ ] **Step 1: 写失败测试**：seed 一个含 citations 的 doc_qa assistant 行 ⇒ 历史端点返回该行含 citations（逐字段）；chat 行 citations 为 null
- [ ] **Step 2: RED** → **Step 3: 实现**（select 加列 + DTO 加字段；**`loadHistory`（喂 LLM 上下文）不动**）
- [ ] **Step 4: GREEN** + 回归 `pytest app/tests/integration/test_chat_history*.py -q`（先 glob 找实际文件名）
- [ ] **Step 5: Commit** `feat(chat-history): 历史消息带出引用（历史回放可还原引用卡片）`

---

### Task 4: 前端引用卡片（位置展示 + 点回当时版本）

**Files:**
- Modify: `frontend/src/types/document.ts`、`frontend/src/components/documents/DocumentQaCitationList.tsx`、`frontend/src/stores/chatStore.ts`
- Test: `frontend/src/tests/DocumentQaCitation.test.tsx`（新建）

**Interfaces:**
- Consumes: Task 1 的引用字段、Task 3 的历史端点 citations
- Produces: 卡片显示「第 N 页 · 章节」+ v2 引用显示版本徽标；点击跳 `/api/v1/documents/{document_id}/source?versionId=…`（新窗口 inline）；历史回放还原引用卡片

- [ ] **Step 1: 写失败测试**：`(1)` 渲染含 pageNumber/sectionName 的引用 ⇒ 显示位置文本；`(2)` 点击引用 ⇒ 跳转 URL 含 versionId（v2 引用）与不含（v1 引用走当前版）；`(3)` 历史回放消息带 citations ⇒ 渲染引用卡片
- [ ] **Step 2: RED** → **Step 3: 实现**：
  - `types/document.ts`：`DocQaCitation` 加 `versionId`/`parseRunId`/`pageNumber`/`sectionName`/`paragraphNo`/`blockIds`（**全 optional**——旧数据 undefined 容错）
  - `DocumentQaCitationList.tsx`：位置副标题（第 N 页 · 章节，pageNumber 为 null 时不显示）+ 版本徽标（v2）+ 点击跳 source（`window.open` 或 `<a target="_blank">`，**inline disposition**）
  - `chatStore.ts`：历史加载时把 citations 还原到消息上（现只在 SSE 时 patch）
  - i18n 双语（zh-CN + en-US）
- [ ] **Step 4: GREEN** + `npx vitest run src/tests/DocumentQaCitation.test.tsx` + `npx tsc --noEmit`
- [ ] **Step 5: Commit** `feat(doc-qa-ui): 引用卡片显示位置并可点回当时版本原文 + 历史回放还原引用`

---

### Task 5: 端到端验证 + 文档收口

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、`Harness/changes/2026-12-04-historical-citation-version-anchor/summary.md`、MEMORY

- [ ] **Step 1**: 后端相关集成回归（串行单进程）+ 前端全量 + ruff 改动文件
- [ ] **Step 2**: 容器冒烟（重建后端+前端镜像 + `qa-backend:offline` tag + recreate；手法见 `.superpowers/sdd/2026-12-02-batch3a-versioned-vector-foundation/task-8-report.md`）：上传真实样本 → 检索命中 → QA 引用带版本+页码 → 点回原文（当时版本）→ 核对返回字节是该版本源件
- [ ] **Step 3**: A5 回归（引用字段加性不改检索语义，跑一次确认五项不退步）
- [ ] **Step 4**: 文档（wiki 交付 3 节补「历史引用锁定版本+位置」已完成；summary 9 段；MEMORY 更新）
- [ ] **Step 5**: Commit `docs(vector): 历史引用锁定版本+位置 收口——冒烟回填 + wiki/记忆`

---

## 验证清单

- [ ] v1 输出 key 集合零变化（红线条，测试钉死）
- [ ] v2 引用带版本/解析批次/块链/页/章节/段
- [ ] 哨兵归一（-1 ⇒ None、"" ⇒ None、block_ids "" ⇒ []）
- [ ] `/source?versionId=` 按当时版本取源件；跨文档 versionId 拒绝
- [ ] ACL 三档语义不变（403/404/503）
- [ ] 历史端点返回 citations；`loadHistory` 仍丢弃（喂 LLM 上下文）
- [ ] 前端：位置显示 + 版本徽标 + 点回当时版本 + 历史回放卡片
- [ ] A5 五项不退步；前端全量绿；ruff 净新增 0
- [ ] 无迁移

## 关键陷阱（写给实现者）

1. **v1/v2 分叉点只在 `rag_service` 的 v2 分支**——`_searchDocumentsV2` 补字段，v1 分支一行不动（批 3b 红线）。
2. **哨兵值**：Milvus 2.4 无 NULL，页码/段号 -1、章节 ""、块链 "" ⇒ **引用侧必须归一为 None/[]**，否则前端显示「第 -1 页」或 `[""]` 噪声。
3. **versionId 必须带 catalog 归属约束**——否则可拿他人文档的 versionId 读源件（越权）。
4. **取源用版本行的 source_key**，不是 catalog 的 storage_url（那是当前版）。
5. **`loadHistory` 不要动**（喂 LLM 上下文的刻意丢弃）；只改 `loadFullMessages`（历史面板）。
6. **前端的旧数据容错**：citations 里新字段可能 undefined ⇒ `?? null` / `?? []`。
7. **同库并发 pytest 会 TRUNCATE 撞车**——串行单进程跑。
8. **milvus_document_search 直接 import 会循环**（须先 import milvus_client）——既有约束，新代码 import 走 `milvus_client` 门面。
