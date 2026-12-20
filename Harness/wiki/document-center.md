---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/documents.py
  - backend/app/api/v1/document_versions.py
  - backend/app/api/v1/document_versions_lookup.py
  - backend/app/api/v1/document_artifacts.py
  - backend/app/api/v1/document_jobs.py
  - backend/app/api/v1/workbook_review.py
  - backend/app/services/document_service.py
  - backend/app/services/document_artifact_service.py
  - backend/app/services/document_artifact_read_service.py
  - backend/app/services/document_artifact_cleanup.py
  - backend/app/services/document_source_service.py
  - backend/app/services/document_preview_kinds.py
  - backend/app/services/document_preview_renderer.py
  - backend/app/services/document_clearance.py
  - backend/app/services/citation_anchor.py
  - backend/app/services/image_evidence_service.py
  - backend/app/domain/document_pipeline_models.py
  - backend/app/domain/document_index_models.py
  - backend/app/domain/document_image_models.py
  - backend/app/domain/models.py
  - backend/app/main.py
  - backend/app/dependencies.py
  - backend/scripts/parse_artifact_admin.py
  - frontend/src/pages/DocumentsPage.tsx
  - frontend/src/pages/DocumentPreviewPage.tsx
  - frontend/src/components/documents/DocumentQaCitationList.tsx
  - frontend/src/components/documents/DocumentVersionDrawer.tsx
  - frontend/src/components/documents/DocumentParseDrawer.tsx
  - frontend/src/components/documents/useDocumentProcessingPolling.ts
  - frontend/src/utils/documentFilters.ts
  - frontend/src/utils/useTablePagination.ts
  - frontend/src/api/document.ts
  - frontend/src/types/document.ts
  - frontend/src/App.tsx
tags: [文档域, 管理面, 目录与权限, 解析产物]
---

# 文档中心（管理面）

> 文档域的**管理面**：目录 CRUD、密级 ACL、版本切换、原文/预览阅览、解析产物清单、文档-实体关联、处理任务运维。
> **边界**：上传→解析→索引→检索这条**管线**本身不在本页，SSOT 是 [[document-pipeline]]；本页只写「管线跑完之后，运营/管理员怎么管这些文档」。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/documents`（`DocumentsPage.tsx`） | `GET /api/v1/documents`（`documents.py:92`） | `document_catalog` | 列表：类型/密级/状态过滤 + 密级过滤；`limit` 默认 200、上限 1000（`document_service.py:59-60`） |
| 同上 | `POST /api/v1/documents`（`documents.py:714`） | `document_catalog` | 建档（201）；先过字典门 `ensureDocumentTypeInDictionary` |
| 同上 | `PUT /api/v1/documents/{id}`（`documents.py:731`） | `document_catalog` | 改名/改类型/改密级等；**类型未变则跳过字典门**（`documents.py:742-751`） |
| 同上 | `DELETE /api/v1/documents/{id}`（`documents.py:756`） | 多张子表 + Milvus + Neo4j + MinIO | 硬删；删除序见「业务逻辑」 |
| 同上 | `GET /api/v1/documents/{key}/source`（`documents.py:193`） | `document_catalog` / `document_version` | 取**原件字节**；`versionId` 可选 ⇒ 按引用当时版本取 |
| 同上 | `GET /api/v1/documents/{key}/preview`（`documents.py:270`） | 同上 | 统一预览；PDF/图片 **302** 到 `/source` |
| `/preview?documentKey=&versionId=#blk-*`（`DocumentPreviewPage.tsx`） | `GET .../preview/anchor`（`documents.py:389`） | `document_block` / `document_parse_run` | 引用锚点查询（PDF/图片/HTML 返回空数组） |
| 同上 | `GET /api/v1/documents/{key}/images`（`documents.py:508`） | `document_image_object` | 图片对象列表（默认最新 parse_run） |
| 同上 | `GET .../images/{imageId}/file`（`documents.py:620`） | `document_image_object` | 原图字节；**双重校验归属** |
| 版本抽屉 `DocumentVersionDrawer.tsx` | `GET .../{catalogId}/versions`（`document_versions.py:282`） | `document_version` | 版本历史（`version_no` 降序）；三态 PUBLISHED/PENDING/SUPERSEDED |
| 换版 | `POST .../{catalogId}/versions`（`document_versions.py:307`） | `document_version` + `document_processing_job` | **admin-only**；202 回执 + `Idempotency-Key` 必填 |
| 解析抽屉 `DocumentParseDrawer.tsx` | `GET .../{catalogId}/versions/{versionId}/blocks`（`document_versions.py:563`） | `document_block` | 块分页（游标 = `block_no`，`limit+1` 探测下一页） |
| 同上 | `GET .../{versionId}/runs`（`document_versions.py:620`） | `document_parse_run` | 解析运行清单（含 FAILED/PENDING） |
| 同上 | `POST .../blocks/{blockId}/review`（`document_versions.py:645`） | `document_block` + `audit_log` | **admin-only**；CAS 修订链（CONFIRM/CORRECT） |
| 解析产物清单 | `GET .../{catalogId}/versions/{versionId}/artifacts`（`document_artifacts.py:72`） | `document_parse_run`（三列） | 读 `manifest.json`；**哈希即承诺** |
| 解析产物条目 | `GET .../artifacts/{name}`（`document_artifacts.py:76`） | 同上 | 只准读清单登记的条目（允许列表） |
| 处理进度 | `GET .../{catalogId}/processing`（`document_jobs.py:228`） | `document_processing_job` | 阶段/状态/页数；**失败诊断仅 admin 可见** |
| 运维 | `POST .../{catalogId}/jobs`（`document_jobs.py:295`） | `document_processing_job` | **admin-only**；RETRY / REINDEX / REINDEX_INDEX |
| 运维 | `POST .../{catalogId}/index-runs/rollback`（`document_jobs.py:338`） | `document_index_run` | **admin-only**；回退上一 VERIFIED 批次 |
| 图谱重建 | `POST .../{catalogId}/graph/rebuild`（`documents.py:472`） | `contract_clause_candidate` → Neo4j | **admin-only**；REGRAPH 幂等重放 |
| 关联页签 | `GET/POST/PUT/DELETE /api/v1/documents/relations[...]`（`documents.py:771-870`） | `document_entity_relation` | 文档↔实体关联；**只要求登录，非 admin 也可写** |
| 关联候选下拉 | `GET /api/v1/documents/relations/targets`（`documents.py:804`） | 业务对象/本体类/指标 | 按 `entityType` 返回候选，`q` 为空返回前 N |
| 向量化 | `POST /api/v1/documents/{id}/vectorize`（`documents.py:679`） | `document_embeddings` | 读已存源件切块 embedding；幂等（先删旧向量） |
| AI 上下文开关 | `PUT /api/v1/documents/{id}` 带 `aiContextEnabled` | `document_catalog.ai_context_enabled` | 关闭后不参与知识检索/LLM 注入 |
| 作业指导书复核 | `POST .../workbook-review/...`（`workbook_review.py:59-133`） | `workbook_issue` 等四表 | **admin-only** 写面；见 [[document-review]] |

## 业务逻辑

### 密级闸（ACL）：三档错误，不是一档

`DocumentService.getDocument`（`document_service.py:263-288`）先取行，再按 `buildClearanceFilter`
（`document_clearance.py:49-86`）判定：

- **403** = 无密级权限（`HTTPException(403)`，文案「您无权查看此文档」）。
- **404** = 文档不存在（`NotFoundError`）。
- **503** = 对象存储不可用（`documents.py:232-235`）——**不是**「文件没了」。

`buildClearanceFilter` 的四档判定：`admin` 角色 / `compliance_officer` / `l3_acl` 任一命中 ⇒ 全密级
（`CLEARANCE_ALL`）；`restricted_access` 或 `restricted_viewer` ⇒ 受限密级；否则默认密级；
**无 DB 身份（anonymous）降级为最小权限**（`document_clearance.py:62-65`）。

⚠️ **列表端点与详情端点的 ACL 口径相同但实现位置不同**：列表用
`DocumentCatalog.security_level.in_(clearance_levels)`（`document_service.py:243-245`），
详情用逐行比较 `entity_level not in clearance_levels`（`:282`）。`security_level` 在 DB 里存
string（L1/L2/L3），代码用 `hasattr(entity.security_level, "value")` 兼容枚举/字符串两种形态
（`:277-281`）——**这是兼容写法，不是 ORM 声明的事实**，改动 DB 列类型会静默走 else 分支。

### 版本切换：三条硬约束

1. **归属强制**：任何带 `versionId` 的读取都强制 `id + catalog_id` 双条件。
   拿别的文档的 versionId ⇒ 404，**与「不存在」同码同文案** ⇒ 不泄露他人版本的存在性
   （`documents.py:165-190`；`document_versions_lookup.py:28-46` 把归属判定收敛到
   `document_source_service.resolveVersionForCatalog`，理由是「两份实现会漂移 ⇒ 越权窗口」）。
2. **同活动任务去重**：同 catalog 已有 QUEUED/LEASED/RUNNING ⇒ 409 + `deduplicated=true` +
   既有 `jobId`，**不新建版本行、不落对象**（`document_versions.py:410-421`）。
3. **同字节守卫**：与**当前发布版本**（按 `published_version_id` 指针，不是「最新的 PENDING」）
   sha256 相同 ⇒ 409（`document_versions.py:194-204`、`:428-440`）。
   指针 NULL ⇒ 跳过该守卫。注释明说：拿 PENDING 行做同字节判断会把「与待发布内容同字节的合法重试」
   误拒。

### 换版幂等：指纹 = catalogId + 内容哈希 + MIME + parseProfile

`document_versions.py:142-157`。**必须带 `catalogId`**：意图键是 `(actor_scope, key)` 全局唯一，
同一 admin 拿同一键打到不同 catalog 时必须判「同键不同内容」，不能让第二次请求重放别的目录的回执。
`parseProfile` 入指纹：同键同内容但档位不同 = 语义冲突（409）。

重放语义三档（`document_versions.py:389-408`）：
- 同键 + 同指纹 + 有 `response_ref` ⇒ **200** 重放首次回执；
- 同键 + 同指纹 + 无 `response_ref` ⇒ **409**「同幂等键的请求仍在处理中」；
- 同键 + 不同指纹 ⇒ **409**「同幂等键但内容不同」。

⚠️ **重放也要先接收文件**才能比较指纹 ⇒ 同键重放会**新建一个源对象**（内容寻址键含文件名，
同内容改文件名 ⇒ 不同对象名）。命中重放后调 `_discardReceivedObject` 删掉本次新建对象；
但 `created_object=False`（对象本就存在）时**不删**——它可能正是已提交目录/并发赢家引用的源文件
（`document_versions.py:160-175`）。

⚠️ **换版时旧 PENDING 被置 SUPERSEDED，但旧 PUBLISHED 不动**（`document_versions.py:452-463`）——
旧版本保持现行，直到 Worker 原子切换。0176 的部分唯一索引是 **PENDING-only**
（`WHERE status='PENDING'`），不是 PENDING∪PUBLISHED——换版期间两者共存是原子切换的前提。

### 预览分派：PDF/图片走 302，**302 保留 versionId**

`previewDocument`（`documents.py:270-368`）：

- TEXT / MARKDOWN / HTML / OFFICE ⇒ 服务端渲染自包含 HTML；
- **PDF / IMAGE ⇒ 302 到 `/source`**（原件直出，浏览器原生查看器，保真 100%、零服务端成本），
  分派条件在 `documents.py:325-330`；
- OFFICE 先试 LibreOffice→PDF（保真：列宽/合并/配色/条件格式都不丢），转换不可用 ⇒ 退回 HTML
  （`documents.py:332-349`）；`html=1` 强制跳过 PDF 分支直接出 HTML（页内高亮需要 HTML 内的
  `blk-*` 锚点，PDF 没有）。

🔺 **引用卡片对 PDF/图片直调 `/source?versionId=`**（前端 `DocumentQaCitationList.tsx` 的分流规则
`isHighlightableDocument`：**可高亮格式**走前端 `/preview` 页；**PDF/图片**走
`fetchDocumentSource` 打 `/source`）。前端这个做法本身**正确且更稳**（避免多一跳、
避免 query 语义再漂移），前端硬验收测试也钉住「必须直调 /source」
（`frontend/src/tests/DocumentQaCitation.test.tsx:107`）。

⚠️ **V34 校正（2026-12-20 D10）**：**后端 302 早已不丢 query**——
`documents.py:325-330` 明确在 302 的 Location 里拼上 `?versionId={versionId}`，
并有集成测试 `test_preview_pdf_redirect_preserves_version_id`
（`backend/app/tests/integration/test_document_source_api.py:358-386`）断言 `?versionId=` 在 `location` 里
（交接件：`Harness/changes/2026-12-17-v14-c01/v34-d10-sync.md`）。
⇒ 旧文档里「PDF/图片 302 不透传 query ⇒ 给 `/preview` 加 versionId 会静默返回当前版」的告警**已过时**；
但**改 302 行为前**仍必须先确认前端分流规则与后端 302 是否同步改，
否则会重新引入「静默返回当前版」的静默错版。

> 残留（**不属于本包处置范围**，已登记进 D10 差异清单 ⇒ 交 C 线引用面作者）：
> `frontend/src/tests/DocumentQaCitation.test.tsx:107` 的**注释**仍按「302 不透传 query」的说法解释
> （断言本身仍然有效：必须直调 `/source`）。

### 解析产物清单：「哈希即承诺读原始字节」

三列（迁移 0196）：`document_parse_run.artifact_key` / `artifact_hash` / `coverage`，
三个 CHECK：`(artifact_key IS NULL) = (artifact_hash IS NULL)`、
`artifact_hash ~ '^[0-9a-f]{64}$'`、`jsonb_typeof(coverage)='object'`
（`document_pipeline_models.py:281-293`、`:332-337`）。

读取面 6 步校验，**任一步不符即拒读、不返回可疑字节**（`document_artifacts.py:10-26`）：

1. ACL（密级闸）⇒ 403；目录不存在 ⇒ 404；
2. 版本归属 `version.catalog_id == catalogId` ⇒ 404；
3. run 三列：`artifact_key` 为空 ⇒ 404 + `artifactStatus=MISSING`；
4. 读清单字节 ⇒ 体积上限守卫（`MAX_ARTIFACT_BYTES` = 64MB）超限 ⇒ 409 ⇒
   `verifyManifest(bytes, artifact_hash)` 不符 ⇒ **409**；
5. `name` 走**允许列表**（`resolveArtifactEntry`）：未登记 / `..` / 绝对路径 / 反斜杠 ⇒ **400**；
6. 读条目字节 ⇒ 同样体积守卫 ⇒ `verifyArtifactEntry` 不符 ⇒ **409**。

🔺 **返回的是被校验过的那份原始字节（不重序列化）** ⇒ 审计方按 `artifact_hash` 复算下载到的字节
必然成立（`document_artifacts.py:136-139`；`document_artifact_read_service.py:36-46`
「重序列化会破坏『哈希即承诺』」）。

🔺 **`artifactStatus` 只有两态是列表侧口径**：`deriveArtifactStatus`
（`document_artifact_read_service.py:74-88`）**不读对象存储**，只看 DB 两列 ⇒ `PRESENT` / `MISSING`。
理由：run 列表是 PG 元数据视图，不应因 MinIO 抖动失真。`HASH_MISMATCH` **只**由读取端点以 409 表达
（`document_artifacts.py:182-194`）——且 400（条目名非法）、503（存储故障）、409（**体积超限**）
**不带** `artifactStatus`（超限不是「状态结论」，只是拒读）。

🔺 **权威关系**：产物是**解析时点的不可变快照**（审计/导出/灾备）；**生效内容与检索仍以 PG 块行为准**——
复核只改块行、不重写快照（`document_artifacts.py:22-24`）。

产物对象键：`documents/{catalogId}/{versionId}/{parseRunId}/`（`document_artifact_service.py:115-117`）
——**文档私有派生数据**（不是内容寻址：同一份原件的两次解析产生不同键）。

### 删除：影子侧失败不阻塞主流程 + 严格删除序

`DocumentService.deleteDocument`（`document_service.py:430-667`）。四类影子侧清理，
**失败一律只 warning + 审计标记，不阻塞 DB 删除**：

| 影子侧 | 标记 | 失败后果 |
|---|---|---|
| Milvus v1 chunk + v2 影子 | `_vectorsDeleteFailed` | 已删文档的 chunk 仍会被检索到（知识泄漏 + 指向不存在的文档） |
| Neo4j Contract 孤儿节点 | `_graphDeleteFailed` | 图里留着已删文档的合同节点 |
| MinIO 解析产物（按前缀回收） | `_artifactsDeleteFailed` | MinIO 残留孤儿对象，且 DB 行已删 ⇒ 无从对账 |

🔺 **删除顺序是硬约束**（RESTRICT FK + 独立序列，踩过多次）：

1. **先清 `published_version_id` 指针**（FK 是 NO ACTION，0176）⇒ 否则删 version 行恒 500，
   而 Milvus 向量已被销毁 ⇒ 半删除态（`document_service.py:518-529`）。
2. **再清 job 行**（`document_processing_job.catalog_id` FK 是 RESTRICT，0175）（`:530-540`）。
3. **再清 `document_entity_relation` 行**——⚠️ **按业务编号 `entity.document_id` 删**，
   不是 `catalog.id`（表里存的是 DOC-xxx 字符串）⇒ 拿 catalog.id 比会一行都删不掉（`:541-553`）。
4. **子表先于父表**：`workbook_issue → inspection_item → process_step → graphic_relation →
   graphic_evidence → document_index_run → document_block → document_parse_run →
   contract_clause_candidate → document_version → catalog`（`:564-666`）。
5. ⚠️ **`document_version.id` 与 `document_catalog.id` 是不同序列** ⇒ 所有跨表比较必须用
   `versionIds` 子查询圈集合，**拿 `entity.id` 直比会漏删 + 留 FK 违约**（`:554-560`、`:598-603`、
   `:624-632`）。

🔺 **删除时按前缀回收，但必须带尾斜杠**：`deleteParseArtifacts`
（`document_artifact_cleanup.py:24-60`）逐 run 调 `deleteObjectsByPrefix(f"{prefix}/")`。
注释明说：**必须带尾斜杠**，否则 `documents/1/2/1` 会连带删 `documents/1/2/10/...`
（其它 run 的产物 ⇒ 数据丢失）。

🔺 **MinIO 源对象一律不动**（`document_service.py:657-660`）：内容寻址全局共享，
可能被其他文档引用（红线）。同理，**图片媒体对象（`media/{sha256}.{ext}`，
`image_evidence_service.py:183,243-251`）也不随删**——DB 行（`document_image_object`）被清，
**字节留在 MinIO**（`document-pipeline.md:883` 有实测记录：删 5 份冒烟文档后 docimage 行/catalog 归 0，
MinIO 媒体对象仍在）。

### 块复核：CAS + 行锁（防盲写与丢失修订）

`POST .../blocks/{blockId}/review`（`document_versions.py:645-748`）：

- **admin-only**（`requireAdmin` ⇒ 403）+ 密级闸。
- `expectedRevision` **必填**（pydantic 缺必填 ⇒ 422）⇒ 防止无保护的盲写覆盖他人修订。
- **行锁 `FOR UPDATE OF document_block`**：CAS 是「读 revision 再比对再写」，无锁时两个并发 CORRECT
  都能读到 revision=0 并双双通过检查（Read Committed 普通 SELECT 不加锁）⇒ 静默丢失一次修订，
  且两人都拿不到 409（`document_versions.py:670-676`）。
- `CONFIRM` ⇒ `review_status=CONFIRMED`，`revision`/`text` 不变；`CORRECT` ⇒ `text=correctedText.strip()`
  （`original_text` 不可变）、`revision+1`、`review_status=CORRECTED`。
- 无论哪种都落 `reviewed_by`/`reviewed_at` 并写一条 UPDATE 审计，**与业务成功/失败同事务**
  （`document_versions.py:735-748`）。

### 处理任务运维：RETRY 归零 attempt 是刻意的

`_retryFailedJob`（`document_jobs.py:131-194`）：最新 FAILED ⇒ QUEUED，**attempt 必须归零**。
Worker 的失败语义是「`attempt+1 >= 3` ⇒ FAILED（终态），否则回 QUEUED 并按 `60s × 2^attempt` 退避」。
FAILED 行必然 `attempt >= 3`，若 RETRY 保留计数 ⇒ 重试后只剩**一次**执行机会且失败即回 FAILED，
**退避阶梯永久失效**。

同时清 `finished_at` / `attempt_started_at`（批 5c/0197：新一轮 attempt ⇒ 清掉上一轮 attempt 起点与
终态时间，否则看板把「还在排队」的任务算进上一轮终态窗口），但**保留 `first_started_at`**
（看板要的是累计首次等待，人工重试不该抹掉历史起点）。

**去重语义先于 kind 分派**：同 catalog 存在活动任务 ⇒ 幂等返回既有任务（`deduplicated=true`），
**无论 kind 是 RETRY / REINDEX / REINDEX_INDEX**，且不改动任何既有行（RETRY 打到活动任务上时，
那条 FAILED 行保持 FAILED）（`document_jobs.py:315-327`）。

并发冲突收敛：撞部分唯一索引 ⇒ 复查赢家；查到 ⇒ 202 + `deduplicated`；查不到（赢家已被推进到终态
或整体回滚）⇒ **明确 409**（语义 = 可重试），而不是抛 500（500 会让前端误判服务端故障，
也无法区分「稍后重试」与「永久失败」）（`document_jobs.py:107-128`）。

### 前端分页与筛选：全在客户端，服务端只给 200 条

`DocumentsPage.tsx:855-876`：**列表拉取一次**（`listDocuments()` 不带 limit ⇒ 服务端默认 200），
然后 `filteredDocs = docs.filter(...)` **客户端过滤**，再用 `useTablePagination()`（无 `serverTotal`
⇒ 客户端分页）切页。

⚠️ 后果：**超过 200 篇文档时，第 201 篇起在 UI 上根本不可见**（服务端 `_MAX_LIMIT=1000` 但前端
从不传 limit ⇒ 恒取默认 200）。筛选也只在这 200 条里筛。

⚠️ 处理进度轮询只问**当前页可见、且 `vectorizedAt` 为空**的行（`DocumentsPage.tsx:155-157`
`needsProcessingPoll`）：判据只有一条——**已建好知识索引的文档不可能还有在跑的任务**，
逐行去问只会换来一排 404（2026-11-29 用户反馈「控制台一屏红字以为坏了」）。
**不**按创建时间收窄：老文档也可能停在 FAILED（要显示「重试」入口），按时间窗会把它藏掉。

⚠️ 分类（`wiki_category`）与覆盖度是**两套不相交**的维度——文档中心的筛选里没有分类轴，
覆盖度看板也没有（见 [[wiki-management]]）。

### 引用锚点：camelCase / snake_case 混合契约

引用对象 = 既有 snake_case 原字段（`document_id` / `page_number` / `section_name` …，逐字保留）
**+ 新增 camelCase 锚点**（`versionId` / `parseRunId` / `pageNumber` / `sectionName` /
`paragraphNo` / `blockIds`）。前端类型注释明说这是「混合键名契约——JSONB 存的本体即此形状，
SSE 帧逐字同源」（`frontend/src/types/document.ts:199-210`）。

**不要期望统一 camelCase**。哨兵归一在**引用层单点**（`citation_anchor.py:80-95`）：
`page_number:-1 ⇒ pageNumber:null`、`section_name:"" ⇒ null`、`block_ids:"" ⇒ []`、
`version_id:0 ⇒ null`（0 是 Milvus 侧「无版本」哨兵，不是合法版本号）。

🔺 **归一只发生在引用契约层，检索层透传契约不许动**：`searchDocuments` 返回的
`page_number`/`section_name`/`paragraph_no` **仍是哨兵原值**（A5 评测按 `-1` 解释自身口径，
批 3b 的 `test_v2_mode_passthrough_a5_fields_and_sentinels` 已钉死）
（`citation_anchor.py:14-17`）。改检索层归一会连带改坏 A5 基线。

### 引用打开原件：两条分流

`DocumentQaCitationList.tsx:135-179`：

- **可高亮格式**（Office/TXT/MD/HTML）⇒ 先查锚点端点，拿到 `blk-*` ⇒ 打开前端 `/preview` 页
  （同源 URL，**可带 hash**；blob URL 带 hash 会被浏览器丢弃 ⇒ 不用 blob）。
  锚点查询失败/为空 ⇒ **静默降级**为整篇预览（不打断用户，`silentErrors` 不弹 toast）。
- **PDF / 图片** ⇒ 直调 `fetchDocumentSource`（打 `/source`、带鉴权）取 blob 再开原件。

⚠️ **不能 `window.open` 裸 source 路径**：source 端点要 Bearer（裸 URL 会被后端判「请先登录」）
⇒ 全仓统一「取 blob 再开」（`document.ts:182-193`）。弹窗被拦时降级为 `<a download>` 下载
（文件名用接口返回的 filename，不硬编码）。

## 架构与数据流

```
DocumentsPage（客户端筛选 + 客户端分页）
  ├─ listDocuments()  ──► GET /api/v1/documents
  │                       └─ DocumentService.listDocuments
  │                           ├─ buildClearanceFilter（密级）
  │                           └─ document_catalog（ORDER BY id DESC）
  ├─ handleOpenSource ──► GET /api/v1/documents/{key}/source
  │                        └─ _loadSourceByVersion（versionId ⇒ 强制 catalog_id 归属）
  │                            └─ loadSourceFile / loadVersionSourceFile → MinIO
  ├─ handlePreview  ───► GET /api/v1/documents/{key}/preview
  │                        ├─ PDF/IMAGE ⇒ 302 → /source?versionId=
  │                        ├─ OFFICE ⇒ LibreOffice→PDF（缓存按 content_hash+CONVERTER_VERSION）
  │                        └─ 其它 ⇒ renderPreview（HTML 消毒 + blk-* 锚点）
  ├─ DocumentVersionDrawer ──► GET .../{catalogId}/versions
  ├─ DocumentParseDrawer  ──► GET .../versions/{versionId}/blocks（游标 = block_no）
  ├─ useDocumentProcessingPolling ──► GET .../{catalogId}/processing（仅未向量化行）
  └─ 引用点击 ──► fetchDocumentPreviewAnchors → /preview?…#blk-*
                 或 fetchDocumentSource → /source?versionId=

删除链：
DELETE /api/v1/documents/{id}
  ├─ Milvus deleteDocumentChunks（v1） + v2 影子按 run 清   ┐
  ├─ Neo4j deleteBusinessEntityNode("Contract", docId)      ├ 失败只 warning
  ├─ MinIO deleteObjectsByPrefix("documents/{c}/{v}/{r}/")  ┘ + 审计标记
  └─ 同事务：清 published_version_id → 清 job → 清 entity_relation（按业务编号）
             → 子表按序清 → 清 version 行 → 删 catalog
```

## 接口契约

### 通用

- 所有路由挂在 `/api/v1/documents` 下，router 级依赖：`mustChangePasswordGuard` + `rateLimitDep`
  + `getDataAccessScope`（`main.py:765-800`）。
- ⚠️ **路由注册顺序有硬约束**：`document_jobs` / `document_versions` / `workbook_review` 必须
  **早于** `documents` 注册——它们的路径带 `{catalogId:int}` 约束，比 `documents` 的
  `{documentKey}`（str）更精确（`main.py:760-775`）。`_testapp.py` 顺序必须保持一致。
- `documentKey` **可传自增 id，也可传业务编号 DOC-xxx**（`_resolveDocument`，
  `documents.py:149-162`）——采购知识检索的证据里存的是业务编号。

### 错误码语义（三档，别混）

| 情形 | 状态码 | 处置 |
|---|---|---|
| 无密级权限 | 403 | 找管理员授权 |
| 文档/版本/块/产物不存在 | 404 | — |
| 版本归属不符（跨文档） | 404 | **与「不存在」同码同文案** ⇒ 不泄露存在性 |
| 对象存储不可用 | 503 | 稍后重试（**不是**「文件没了」） |
| 产物字节哈希不符 | 409 | **拒读，不返回可疑字节** |
| 产物条目名不在允许列表 | 400 | 换名 |
| 产物体积超限 | 409 | 拒读（不带 `artifactStatus`） |
| 同幂等键不同指纹 | 409 | 换幂等键 |
| 同 catalog 已有活动任务 | 409 + `deduplicated=true` | 等当前任务 |
| 块 revision 不匹配 | 409 | 刷新后重试（CAS） |

### 幂等与并发

- `POST /upload-async`、`POST .../versions`：**`Idempotency-Key` 必填**（≤64 字符），作用域
  `(actor_scope, key)`；指纹含 `catalogId` + 内容哈希 + MIME + `parseProfile`。
- `POST .../jobs`（RETRY/REINDEX）：靠**部分唯一索引** `uq_document_job_active_catalog`
  兜底，同 catalog 至多一条活动任务。
- `POST .../blocks/{blockId}/review`：**CAS + `FOR UPDATE`**。
- `POST .../graph/rebuild`：**幂等**（复用 5a 的 `publishFactToGraph`，MERGE 命中、计数不增）。
- `POST .../index-runs/rollback`：回退不删新批次（原指针批次仍在保留窗口内，可再切回）。

### 开关

- `DOCUMENT_ASYNC_ENABLED` 关 ⇒ `upload-async` 与换版都 **409**「异步上传暂未启用，请使用
  POST /documents/upload」（`documents.py:1013-1017`；`document_versions.py:345-349`）。
- `DOCUMENT_GRAPH_CLEANUP_ENABLED`：删文档时的 Neo4j 清理开关；**开关调用时读 `os.environ`**
  （`getSettings` 的 lru_cache 陷阱）。
- `DOCUMENT_RELATION_EXTRACT_ENABLED`（system_config）：关联抽取总开关，**缺失 ⇒ 默认开启**。

## 规则与约束

### 硬约束

1. **删除序红线**：block → parse_run → version → catalog，全部 RESTRICT FK；必须先清
   `published_version_id` 指针。跨表 id 序列独立 ⇒ 一律走子查询。
2. **MinIO 源对象与图片媒体对象一律不动**（内容寻址全局共享）。
3. **产物前缀回收必须带尾斜杠**。
4. **产物返回原始字节**（不重序列化）⇒「哈希即承诺」成立。
5. **ACL 先行**：原文/图片/块/产物都比检索片段敏感，不许在这些端点里绕过目录权限直查表。
6. **字典门四条写路径共用 helper**：类型在字典外 ⇒ 400 绝不落库（否则共享列表端点
   `model_validate` 500）（`documents.py:1026-1027`）。

### 上限与守卫

| 上限 | 值 | 位置 |
|---|---|---|
| 列表 limit | 默认 200 / 上限 1000 | `document_service.py:59-60` |
| 上传大小 | `MAX_UPLOAD_BYTES`（50MB 提示） | `documents.py:903-908` |
| 锚点 blockIds | ≤50 个，超 ⇒ 400 | `documents.py:371-372,439-443` |
| 锚点 blockIds 串长 | ≤2000 字符 | `documents.py:397` |
| 块分页 limit | 默认 20 / 上限 100 | `document_versions.py:118-120,573-575` |
| 产物字节 | 64MB（`MAX_ARTIFACT_BYTES`），超限**不截断**直接拒 | `document_artifact_service.py:55,105-111` |
| 关联目标 limit | 1..50 | `documents.py:811` |
| 幂等键长度 | ≤64 字符 | `document_versions.py:114` |

### 已知缺口

- ⚠️ **文档-实体关联的写端点只要求登录**（`documents.py:852-870` 的 POST/PUT/DELETE 用
  `getCurrentUser`，非 admin 也可写）——与「文档目录写面」的口径不一致。
- ⚠️ **`/preview` 与 `/preview/anchor` 的 200/404 语义不同**（不是 bug）：
  无发布版本时 `/preview` 仍可读 `catalog.storage_url` 的当前版（200），而锚点端点按版本定位
  ⇒ 直接 404（`documents.py:408-411` 明说）。
- ⚠️ **同步链文档的 `versionId` 只能解析到粗粒度一行**：`ensureSyncVersion` 复用 catalog 作用域
  `MAX(id)` 版本行、从不按代际建行 ⇒ `/source?versionId=` 对同步链文档取不到真正的历史版本
  （Worker 路径按代际建行不受限）。修它牵动 sha256 脱钩守卫/发布链 CAS/指针三处 ⇒ 另批。
- ⚠️ **`artifactStatus` 在 run 列表侧只有两态**（PRESENT/MISSING），不读对象存储 ⇒ 列表永远看不出
  哈希不符。
- ⚠️ **解析产物没有前端入口**：产物端点只有 API + CLI（`backend/scripts/parse_artifact_admin.py`
  的 `rebuild`/`verify`/`prune` 三动作），UI 上看不到清单。
- ⚠️ **`document_upload_intent` 表在删文档时保留不动**（清理期是 parked 项 M2）。

## 相关条目

- [[document-pipeline]] — 文档管线（上传→解析→索引→检索）的 SSOT；本页只写管理面
- [[document-review]] — 合同条款复核 + 文档关联复核（抽取候选的复核流水线）
- [[wiki-management]] — 企业 Wiki 管理面（分类/页面/导入/覆盖度/图谱）
- [[data-permission]] — 数据表权限与密级（`buildClearanceFilter` 的授权语义）
- [[audit-log-system]] — 文档写操作的审计契约（DELETE 审计要求 `after=None`）
- [[metric-pipeline]] — 指标链路（`document_entity_relation` 的下游消费方之一）
- [变更 SSOT：批 5b 解析产物清单](../changes/2026-12-05-batch5b-parse-artifact-manifest/summary.md)
- [变更 SSOT：批 4a 图谱试点](../changes/2026-12-05-batch4a-graph-pilot/summary.md)
- [变更 SSOT：历史引用锁定版本+位置](../changes/2026-12-04-historical-citation-version-anchor/summary.md)
- [变更 SSOT：批 3b 发布与检索切换 v2](../changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md)
