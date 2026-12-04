# 变更：2026-12-04-historical-citation-version-anchor

- **日期**：2026-12-04
- **作者**：Claude / 5 任务批次（协调员派发，Task 1-5 各配独立审查 + 修复轮）
- **Phase**：文档域 · 引用锚点（交付 3 尾项：历史引用锁定版本 + 位置）
- **状态**：**in-review**（Task 1 + Task 2 完成并审查通过；Task 3-5 待收口）
- **关联变更**：[2026-12-03-batch3b-publish-and-retrieval-cutover](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)（批 3b 发布链与检索切换 v2 —— 本批消费其 `document_version` / `document_index_run` 底座）
- **迁移版本**：**无**（本批零迁移——只消费既有 `document_version.source_key` / `mime_type` 列与 `session_message.citations` JSONB）
- **设计稿**：`docs/superpowers/specs/2026-12-04-historical-citation-version-anchor-design.md`
- **分支**：`feat/citation-version-anchor`（Task 1 = `e8ba23a1`，Task 2 = `8456314d` + 修复轮）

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
| 2 | **原文源件支持按引用当时版本取**（`/source?versionId=`） | done 审查通过（含修复轮 1） | `8456314d` + 修复轮 |
| 3 | 历史会话回放还原引用（后端端点返回 citations） | 待派发 | — |
| 4 | 前端引用卡片（位置显示 + 可点回 + 历史回放） | 待派发 | — |
| 5 | 容器冒烟 / 收口 | 待派发 | — |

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
| `backend/app/tests/integration/test_citation_version_anchor.py` | Task 1 的 5 个**引用侧**用例（未动） |
| `backend/app/tests/integration/test_citation_version_anchor_source.py` | Task 2 的 12 个**源件侧**用例（**新建**，为 Task 3 腾出 800 行上限空间） |
| `Harness/wiki/document-pipeline.md` | 「交付 3 尾项」节补 §4 的两条限制说明 |

## 6. Task 4 硬验收项（交接）

1. **前端必须直接调 `/source?versionId=`**，**不得**走 `/preview?versionId=`——
   后者的 302 会丢 query ⇒ 静默返回当前版（不报错、版本错）⇒ 用户看到「点回原文」却拿到
   当前版，**静默错误**（见 §4.2）。
2. v1 态引用（`versionId=None`）⇒ 点回走**不带参数**的 `/source`（当前版）；UI **不要**给
   v1 引用渲染版本徽标（v1 集合无版本维度，假装能锁版本是撒谎）。
3. 引用卡片显示「第 N 页 · 章节名」（定位字段来自 `pageNumber` / `sectionName`）——
   v1 态这两个字段仍可用。

## 7. 关联

- 设计稿：`docs/superpowers/specs/2026-12-04-historical-citation-version-anchor-design.md`
- 缺口分析：`docs/superpowers/specs/2026-12-02-delivery3-versioned-vector-gap-analysis.md`
- Wiki：`Harness/wiki/document-pipeline.md`（交付 3 尾项节）
- 前序变更：[2026-12-03-batch3b-publish-and-retrieval-cutover](../2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)
