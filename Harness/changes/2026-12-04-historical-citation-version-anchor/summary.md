# 变更：2026-12-04-historical-citation-version-anchor

- **日期**：2026-12-04
- **作者**：Claude / 5 任务批次（协调员派发，Task 1-5 各配独立审查 + 修复轮）
- **Phase**：文档域 · 引用锚点（交付 3 尾项：历史引用锁定版本 + 位置）
- **状态**：**done**（5 任务全收口，各自独立审查通过；Task 5 端到端验证 + 冒烟回填 2026-12-05）
- **关联变更**：[2026-12-03-batch3b-publish-and-retrieval-cutover](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)（批 3b 发布链与检索切换 v2 —— 本批消费其 `document_version` / `document_index_run` 底座）
- **迁移版本**：**无**（本批零迁移——只消费既有 `document_version.source_key` / `mime_type` 列与 `session_message.citations` JSONB）
- **设计稿**：`docs/superpowers/specs/2026-12-04-historical-citation-version-anchor-design.md`
- **分支**：`feat/citation-version-anchor`（Task 1 = `e8ba23a1`；Task 2 = `8456314d` + 修复轮 `cc0966ad` / `058dcbfa`；Task 3 = `cfb9a8ae`；Task 4 = `abb94056`；Task 5 收口 = docs commit）

---

## 1. 需求

**背景（交付 3 尾项缺口）**：批 3a/3b 已把**向量侧**的版本维度做完（v2 集合含
`version_id` / `parse_run_id` / `block_ids`），但**引用侧**未消费 ⇒ 历史引用无法定位
「当时那一版」的原件。设计稿 §6.5「历史引用使用当时保存的版本和位置，打开时按当前权限判断」
+ §7 交付 3 验收「旧引用能定位旧原件」的补齐。

**四件（设计稿裁决）**：① 引用契约扩展（带出 `versionId` / 定位字段）② 前端卡片显示位置
+ 可点回 ③ **打开时按当时版本取源件**（`/source?versionId=`）④ 历史会话回放还原引用。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 后端引用侧带出版本 + 定位（`citation_anchor.py` 哨兵归一单点） | done 审查通过 | `e8ba23a1` |
| 2 | **原文源件支持按引用当时版本取**（`/source?versionId=`） | done 审查通过（含修复轮 1 + 复审修复轮 2） | `8456314d` + `cc0966ad` + `058dcbfa` |
| 3 | 历史会话回放还原引用（后端端点返回 citations） | done 审查通过 | `cfb9a8ae` |
| 4 | 前端引用卡片（位置显示 + 可点回 + 历史回放） | done 审查通过（LOW 顺手修在 Task 5） | `abb94056` |
| 5 | 容器冒烟 / 收口 | done（2026-12-05） | docs commit |

## 3. Task 2：按当时版本取源件（`/source?versionId=`）

**契约**：`GET /api/v1/documents/{documentKey}/source?versionId=<int>`
——**加性可选**；不传 = 现状行为（取 catalog 当前版 `storage_url`）；传了 = 取
**该版本自己的** `version.source_key`（当时版本的原件）。

**三条红线**（审查变异实测确认）：

| 红线 | 落点 | 变异实测 |
|---|---|---|
| ACL 不降级 | 密级闸（`service.getDocument`）先于版本解析；403/404/503 三档语义不变 | L3 + **不存在的** versionId ⇒ 403（证明顺序，不泄露版本存在性） |
| 跨文档 versionId 拒绝 | 版本解析 WHERE 带 `id` + `catalog_id`（归属硬约束）；「不存在」与「属于他人」同码同文案 | 删 `catalog_id` 条件 ⇒ 用例必红（200 + 他人正文泄露） |
| 加性 | `versionId is None` ⇒ 原 `loadSourceFile` 一行未改 | 换 `catalog.storage_url` ⇒ 3 例红 |

**归属规则单一事实源**：服务层 `document_source_service.resolveVersionForCatalog`
（WHERE 带 `id` + `catalog_id`）为唯一实现；API 层
`document_versions._loadVersionForCatalog` **改为委托**该服务层函数（只包
「None ⇒ 404」的 HTTP 语义）⇒ 消除两份实现漂移的越权窗口。

## 3a. Task 3：历史会话回放还原引用（后端）

- `session_history_service.loadFullMessages` 的 select 加 `SessionMessage.citations`
  （JSONB 裸 dict 透传，**不重定义键名**——落库 JSON 已是引用契约本体，重定义会让
  回放与实时两处渲染分叉）；DTO `ChatMessageRead.citations: list[dict] | None`；
  服务层 role 守卫 `citations=r.citations if r.role == "assistant" else None`
  （与 `sql` 字段同口径）。
- **红线**：`rag_qa_service.loadHistory` **未动**（喂 LLM 上下文的刻意丢弃）；
  无迁移；chat 行 citations 恒 NULL。
- **强断言**：回放 citations 与实时 SSE citations **逐字相等** + 逐字段
  （id/versionId/parseRunId/pageNumber/sectionName/paragraphNo/blockIds/document_id/
  chunk_text）；403 负向断言（他人访问带引用会话不泄露引用字节）。
- 顺手收口：`session_history_service.py` 的 11 个 `Any` F821 基线（HEAD 上就有，
  `from __future__ import annotations` 掩盖运行期爆炸）。

## 3b. Task 4：前端引用卡片

- `DocQaCitation` 加 6 个 optional 锚点字段（`| null`，混合键名契约注释）；位置副标题
  「第 N 页 · 章节名」逐段降级；`v{versionId}` 徽标仅 v2 渲染（v1 无版本维度，假装能锁
  版本是撒谎）；点击跳源件走 `fetchDocumentSource`（带 Bearer 取 blob → window.open）
  **直调 `/source?versionId=`**——`/preview` 零触碰（§4.2 硬验收）。
- 历史回放：`chatStore.toChatMessage` 经新 `utils/citationContract.ts` 的
  `asDocQaCitations` 边界收窄（逐条校验 v1 必填五字段，wiki 形状脏数据天然被滤掉）；
  i18n 双语 `docQaCitation` 段；`fetchDocumentSource` 加 versionId 第三参透传。
- **审查签核的两处偏差**：① 裸 URL 直开会 401（source 端点要 Bearer）⇒ blob 方案是
  「目的不是手段」的正确实现；② 徽标 `v{id}` 忠实于锚点数据（业务版本号需后端加字段）。
- **Task 5 顺手修（审查 LOW）**：弹窗被拦的退化下载文件名硬编码 `"document"` ⇒
  改用 `fetchDocumentSource` 返回的 `filename`（`DocumentsPage.tsx:646` 同款）。

## 4. 已知设计限制（**不是缺陷，是上游设计的既有约束**）

### 4.1 同步链文档的版本行为是「粗粒度记录」

**限制陈述**：同步链文档的版本行为粗粒度记录（复用**该 catalog 作用域内** `MAX(id)`
的版本行，从不为本次摄入的代际建行），历史版本定位**仅对 Worker 路径（按代际建行）
成立**；同步链文档的历史版定位需另批让同步链按代际建行并各写 `source_key`。

**根因**：`document_sync_index_service.ensureSyncVersion`（`:97-180`，其中复用块
`:132-159`）在同步链（同步上传 / 手动向量化）上**从不为「当前这次摄入的文件代际」建
版本行**——它复用该 **catalog 作用域**内 `MAX(document_version.id)` 的那一行：

```python
latest = (select(DocumentVersion)
          .where(DocumentVersion.catalog_id == catalog.id)   # ← catalog 作用域内
          .order_by(DocumentVersion.id.desc()).limit(1)      # ← 该作用域内 id 最大
          .scalars().first())
if latest is not None:
    ... return latest.id                                    # ← 复用，不为本次内容建行
```

⇒ **被复用的那一行的 `source_key` 反映的是「那一行当初被创建时」的对象**，而不是
「同步链本次摄入的这一代」：

- 只有同步链写过版本行的 catalog ⇒ 那一行是 `version_no=1` ⇒ `source_key` 指向**最早**
  一代的对象；
- catalog 里另有 Worker 路径写的版本行 ⇒ `MAX(id)` 取到**最新**那一行 ⇒ `source_key`
  指向**最新**一代的对象。

⇒ 两种情形下**同步链本次摄入的代际都没有自己的版本行** ⇒ `/source?versionId=` 对这类
文档只能定位到「**被复用的那一行**」的对象，**不保证**是引用当时那一代。

**影响面**：仅「按当时版本取源件」的**精度**受影响——字节能取到，但取到的**不一定是
引用当时那一版**。引用侧（`versionId` 字段本身）与 ACL 语义不受影响。

**为什么现在不修**：修它要改同步链的版本建行策略（按代际建行 + 各写 `source_key`），
会牵动「版本行 sha256 与内容哈希脱钩守卫」「发布链 CAS」「`published_version_id` 指针」
三处既有语义 ⇒ 属**另批**范围，不在本批（尾项补齐）的红线内。

**Worker 路径（异步换版 / `upload-async` / `POST /versions`）不受此限**：那条路径**按代际
建行**（每次换版插一行 PENDING，`source_key` 指向该代原件）⇒ 历史版本定位成立。

### 4.2 `/preview` 端点的 302 会丢弃 query 参数

`documents.py:312-317` 的 `RedirectResponse`（PDF / 图片原件直出）**不透传** query 参数：

```python
return RedirectResponse(
    url=f"/api/v1/documents/{documentKey}/source",   # ← 没有 ?versionId=
    status_code=status.HTTP_302_FOUND,
)
```

⇒ 给 `/preview?versionId=` 加参会**静默返回当前版**（不报错、版本错）⇒ **前端必须直接调
`/source?versionId=`**（Task 4 硬验收项，见 §6）。

## 5. 影响面

| 文件 | 改动 |
|---|---|
| `backend/app/api/v1/documents.py` | `/source` 加 `versionId` 可选参数 + `_loadSourceByVersion` / `_sourceFileResponse` |
| `backend/app/services/document_source_service.py` | `resolveVersionForCatalog` / `buildVersionSourceFile` / `loadVersionSourceFile` / `objectNameFromSourceKey` / `filenameFromSourceKey` |
| `backend/app/services/messages_zh.py` | `MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND` |
| `backend/app/api/v1/document_versions.py` | `_loadVersionForCatalog` 改为**委托**服务层（归属规则去重） |
| `backend/app/services/citation_anchor.py` | **新建**（113 行）哨兵归一单点（Task 1） |
| `backend/app/services/rag_service.py` | 只改 v2 分支（`_searchDocumentsV2` +3 字段）；v1 分支一行未动（批 3b 红线） |
| `backend/app/services/rag_qa_service.py` | citations 组装挂 camelCase 锚点字段（加性，snake_case 原字段逐字保留） |
| `backend/app/services/session_history_service.py` | `loadFullMessages` select 加 citations；顺手收口 11 个 `Any` F821 基线 |
| `backend/app/domain/schemas.py` | `ChatMessageRead.citations`（裸 dict 透传） |
| `backend/app/tests/integration/test_citation_version_anchor.py` | 引用侧 5 用例（Task 1）+ 历史回放 3 用例（Task 3） |
| `backend/app/tests/integration/test_citation_version_anchor_source.py` | 源件侧 12 用例（Task 2 **新建**） |
| `frontend/src/`（7 改 2 新） | `types/document.ts`、`types/chatHistory.ts`、`api/document.ts`、`components/documents/DocumentQaCitationList.tsx`、`stores/chatStore.ts`、`i18n/{zh-CN,en-US}.ts`；新 `utils/citationContract.ts`、`tests/DocumentQaCitation.test.tsx`（7 用例） |
| `Harness/wiki/document-pipeline.md` | 「交付 3 尾项」节：完成态 + §4 两条限制 + 尾项挂账 |

## 6. Task 4 硬验收项（交接）

1. **前端必须直接调 `/source?versionId=`**，**不得**走 `/preview?versionId=`——
   后者的 302 会丢 query ⇒ 静默返回当前版（不报错、版本错）⇒ 用户看到「点回原文」却拿到
   当前版，**静默错误**（见 §4.2）。
2. v1 态引用（`versionId=None`）⇒ 点回走**不带参数**的 `/source`（当前版）；UI **不要**给
   v1 引用渲染版本徽标（v1 集合无版本维度，假装能锁版本是撒谎）。
3. 引用卡片显示「第 N 页 · 章节名」（定位字段来自 `pageNumber` / `sectionName`）——
   v1 态这两个字段仍可用。

## 7. 测试汇总（Task 5 汇总核对）

| 面 | 结果 |
|---|---|
| 后端相关回归（5 文件串行单进程，真实 PG `qa_metadata_test_sdd`） | **2 failed, 105 passed in 877.70s**——2 failed 恰为 catalog 两条**既有基线红**（`test_create_get_roundtrip` / `test_list_filter_by_security_level`，与本批改动前后一致） |
| 引用侧 + 源件侧（各任务报告） | 引用 5 + 源件 12 = 17 passed；Task 3 追加 3 例（历史回放）= 8 passed |
| 前端全量 | `npx vitest run` **294 files / 2903 tests 全绿**；`npx tsc --noEmit` 干净；`DocumentQaCitation.test.tsx` 7/7 |
| ruff（`git diff 4e6165fd..HEAD -- backend/` 11 个 .py） | **净新增 0**——逐文件对照：基线 `documents.py`=54 / `schemas.py`=30 / `document_versions.py`=15 / `rag_service.py`=8 / `rag_qa_service.py`=3，HEAD 逐一同数；5 个新文件自身 0 告警（对照法：同 cwd 下分别跑后 diff 统计） |
| A5 检索评估 | `--run --corpus-only` ⇒ **passed=True**（85 cases / corpus=55 / git_sha=`abb94056`），五项**逐项等于**基线 `run-20261201T061314Z`：hit@3=0.987654 / hit@5=1.0 / mrr=0.983951 / pageHitRate=1.0 / negativeRejectRate=1.0；归档 `run-20261204T160546Z.json` |

## 8. 部署验证（Task 5 容器冒烟，真栈 2026-12-05）

**手法**：`buildx` 镜像源黑洞照旧（本地 tag `FROM` 远端元数据解析挂死）⇒ 本地 registry
（registry:2 @5001）push base + `--build-arg RUNTIME_BASE=localhost:5001/...` + 仓内临时
Dockerfile 副本去 `# syntax=` 首行（**坑**：`-f /tmp/...` 会让 dockerfile sender 遍历
`/private/tmp`，对 root 属主文件 xattr 失败 ⇒ 整次构建报 `error from sender`——临时
Dockerfile 必须放仓内）。前端走 `build_frontend_image.sh --npm-registry npmmirror`
（bundle 自检过）。`qa-system-backend:latest` 重建 + `qa-backend:offline` tag +
recreate backend / document-worker / frontend；镜像 grep 自检 `citation_anchor`
（6 处）/ `versionId` 端点参数 / 前端 bundle `doc-qa-citation-version`+`versionBadge` 全命中。

**冒烟链路**（临时注入 `DOCUMENT_VECTOR_COLLECTION=v2`，验后还原——dev 默认 v1）：

1. 临时账号 `smoke_cva`（DB 直插 bcrypt rounds=12 + 系统管理员 role；**未触碰任何既有
   账号**）；样本 = eval 样本的微调副本（改 `docProps/core.xml` 绕内容去重 409）⇒
   `upload-async` 202（catalog 342 / DOC-5B2DC512C691 / jobId 17）。
2. Worker：version **85 PUBLISHED**（source_key = 该代原件 `s3://` URL）+ parse_run 70 +
   index_run **64 VERIFIED 40/40**（bge-m3）+ 指针 `published_index_run_id=64` /
   `published_version_id=85`。
3. v2 检索命中：`version_id=85` / `parse_run_id=70` / 真块 `block_ids=["b_1_0002","b_1_0003"]`。
4. **QA `qa_citations` 事件**：`versionId:85` / `parseRunId:70` / **`pageNumber:null`
   （chunk 侧 `page_number:-1` 哨兵在引用层归一实证）** / `sectionName` / `paragraphNo` /
   `blockIds`——snake_case 原字段逐字保留。LLM 流式一次失败（本地模型服务器 oMLX 内存
   上限 507，**外部环境非本批代码**），重跑成功（qa_done tokensUsed=1606）。
5. **历史回放**：`GET /sessions/{sid}/messages` assistant 行 citations 2 项与实时 SSE
   逐字段一致；user 行恒 null（role 守卫）。
6. **按当时版本取源件**：`/source?versionId=85` 200，sha256 `46f0dec9…` 与上传原件
   **逐字节相同**；跨文档 versionId（84⇒342）真栈 404 同文案。
7. 清理：删文档 204（catalog/version/index_run DB 级联清，v1/v2 Milvus 双 0——批 3b
   接线的 v2 影子清理真栈实证）；临时账号 DELETE；`.env` 还原 + recreate 回 v1；
   registry 容器/临时 tag/临时文件全清。

## 9. 关联

- 设计稿：`docs/superpowers/specs/2026-12-04-historical-citation-version-anchor-design.md`
- 缺口分析：`docs/superpowers/specs/2026-12-02-delivery3-versioned-vector-gap-analysis.md`
- Wiki：`Harness/wiki/document-pipeline.md`（交付 3 尾项节）
- 前序变更：[2026-12-03-batch3b-publish-and-retrieval-cutover](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)
