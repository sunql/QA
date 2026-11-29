# 批 1：文档版本表（document_version + 发布指针 + 换版）—— 设计

## 背景

批 0 已落地异步底座：`document_upload_intent`（幂等）/ `document_processing_job`（租约任务）/
独立 Worker / `upload-async` / `GET /processing` / RETRY / REINDEX。但目录仍是"一目录一文件"：

- **换版无入口**：文件更新只能新建目录或 `updateDocument` 原地改 `content_hash`（差距分析 #6）；
- **全局唯一索引挡路**：`uq_document_catalog_content_hash`（0062）令同文档新版本（不同字节）可以进，
  但"版本从哪来、旧版本去哪了"无处可查（差距分析 #2）；
- **引用不可回溯**：向量与原件没有版本锚点，换源后历史证据丢失。

本批是设计稿四批主线的第二批（`docs/1125/…V0.1.md` §5 版本模型 + 差距分析批 1 行）。
**不引入** parse_run（批 2a）、Milvus v2 / index_run / 向量批次指针（批 3）、图谱证据化（批 4）。

## 目标

1. `document_version` 表：目录内版本序号 + 版本自己的原件键 + 内容指纹 + 状态机
2. catalog 加 `published_version_id` **发布指针**；旧字段保留为**兼容投影**（检索/列表/权限零改动）
3. 换版 API：`POST /documents/{catalogId}/versions`（admin）→ 登记处理 job → Worker 成功后**原子切换**
4. 换版后自动重建向量（复用批 0 Worker 管线，job 完成 = 新版本生效）
5. 存量回填：有原件的目录回填初始版本；缺原件的指针保持 NULL（保留既有检索能力）

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 换版发布后的向量 | **立即重建**：job 本身删旧块写新块（rag_service 现行为），完成即生效；过渡期检索命旧版本向量，批 3 再做版本化集合 |
| content_hash 全局唯一 | **保留**：新版本字节必然不同不冲突；同目录同字节 ⇒ 409；跨目录同字节仍 409（防脏数据闸门不拆）；「同字节换版本号」场景不支持（YAGNI） |
| 换版入口 | **独立端点** `POST /documents/{catalogId}/versions`（admin），不复用 upload-async |
| 回退到旧版本 | **不含**（批 1 只进不退）；发布指针机制不排除日后加回退端点，等批 3 一起 |
| 发布切换时机 | **Worker 成功后原子切换**（指针+投影+vectorized_at 同事务）；切换前检索命旧版本 —— 不出现"元数据已新、向量还旧"的窗口 |

## 数据模型（迁移 `0176`：一张新表 + catalog 一列 + 存量回填）

### `document_version`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BigIntPk | |
| `catalog_id` | BigIntFk → document_catalog.id | RESTRICT |
| `version_no` | Integer | 目录内序号 1..n；唯一约束 `(catalog_id, version_no)` |
| `version_label` | String(20) | 用户可见（`v1.0`/`v2.0`，沿用 catalog.version 文案习惯） |
| `source_key` | String(512) | **版本自己的** MinIO 原件键 |
| `sha256` | String(64) | 内容指纹 |
| `mime_type` / `file_size` | String(120) / BigInteger | 与 catalog 同款 |
| `effective_at` | Date, nullable | 生效日 |
| `created_by` | String(64) | 操作人（user id） |
| `status` | String(16) | `PENDING`（已登记待索引）→ `PUBLISHED` → `SUPERSEDED` |

约束：

- **部分唯一索引** `(catalog_id) WHERE status IN ('PENDING','PUBLISHED')`
  ⇒ 每目录至多一个"现行/待发布"版本，换版进行中不能再换（与批 0 `uq_document_job_active_catalog`
  同构；ORM ⇄ 迁移双向一致 + `_PARTIAL_UNIQUE_PREDICATES` 注册 —— 仓库已知坑）
- `uq_document_version_no`：`(catalog_id, version_no)` 唯一
- CHECK：`status IN ('PENDING','PUBLISHED','SUPERSEDED')`

### `document_catalog` 加一列

- `published_version_id`：BigIntFk → document_version.id，**nullable**
  （NULL = 缺版本化原件的存量文档，语义见回填）

现有 `version / storage_url / content_hash / effective_date / mime_type / file_size / vectorized_at`
**全部保留为兼容投影**：发布切换时由 Worker 同事务刷新；列表/检索/权限/AI 开关零改动。

### 存量回填（迁移内，非脚本）

```sql
INSERT INTO document_version (catalog_id, version_no, version_label, source_key, sha256,
                              mime_type, file_size, effective_at, status, created_by)
SELECT id, 1, COALESCE(version, 'v1.0'), storage_url, content_hash,
       mime_type, file_size, effective_date, 'PUBLISHED', 'migration-backfill'
FROM document_catalog WHERE storage_url IS NOT NULL;

UPDATE document_catalog c
SET published_version_id = v.id
FROM document_version v
WHERE v.catalog_id = c.id AND v.version_no = 1;
```

- storage_url **为 NULL** 的历史行：不回填版本行、指针保持 NULL ——
  设计稿原话「缺原件的历史记录保留其既有知识检索能力并单独登记处理」
- 回填零 destructive：不加列约束破坏、不改旧行值

## 换版流程（核心时序）

> **补遗（计划期澄清）**：`upload-async` 对**新建**目录同样登记初始版本行
> `version_no=1`：INDEX ⇒ `PENDING`（Worker 成功时发布）；ARCHIVE_ONLY ⇒
> 直接 `PUBLISHED`（无索引待办，业务版本即生效）。由此不变量成立：
> 「**有原件的目录都有版本行**」（回填 + `upload-async` 覆盖；旧同步 `POST /upload` 除外，
> 见下方已接受缺口）—— 存量靠回填、增量靠上传登记。
> `document_version.source_key` 存 `s3://<bucket>/<object>` 完整 URL
> （与 `catalog.storage_url` 同形状，`readSourceBytes` 直接消费）。

**已接受缺口（终审裁决）**：旧同步 `POST /upload` 不登记版本行（指针 NULL ⇒ 换版同字节守卫跳过、全局 content_hash 仍兜底跨文档重复）。批 1 接受该缺口；后续项：`rag_service.ingestDocument` 补登记版本行。

```
POST /api/v1/documents/{catalogId}/versions   （admin；multipart：file + versionLabel + effectiveDate）
  1. ACL：requireAdmin + 密级权限（service.getDocument）
  2. 开关 DOCUMENT_ASYNC_ENABLED（关闭 ⇒ 409 提示，与 upload-async 同口径）
  3. 批 0 接收管线复用：魔数校验 / zip 预算 / 流式写 MinIO + SHA-256 / 50MB
  4. 同字节守卫：sha256 == 当前发布版本.sha256 ⇒ 409「与当前发布版本内容相同」
     （指针 NULL 的存量缺原件文档跳过此守卫 —— 全局 content_hash 唯一索引仍兜底跨文档重复）
  5. 同事务登记（⭐ 不切指针、不动投影）：
     既有 PENDING 行（FAILED 后残留在）⇒ 先置 SUPERSEDED（部分唯一索引要求，
     同事务完成），version 行（version_no = COALESCE(max(no),0)+1，status=PENDING）
     + document_upload_intent + document_processing_job（挂 catalog_id，不变）
  6. Worker 消费：读原件处从 catalog.storage_url 改为
     「发布版本（含 PENDING）的 source_key，NULL 回落 storage_url」—— 存量兼容
  7. finishJob SUCCEEDED 同事务原子切换：
     旧 PUBLISHED → SUPERSEDED
     新行 PENDING → PUBLISHED
     catalog.published_version_id / version / storage_url / content_hash /
     effective_date / mime_type / file_size / vectorized_at
```

要点：

- **job 完成 = 新版本生效**（向量重建由 job 管线天然完成：删旧块写新块），无需额外 REINDEX 调用
- 切换前：检索命旧版本向量（内容过期但可用）；切换是**一个事务**，无中间态
- Worker 失败：批 0 语义全继承（退避 / FAILED 终态 / RETRY）；RETRY 重读**该任务对应的版本**原件
  （FAILED 残留 PENDING ⇒ 重试即完成该次换版；已发布版 ⇒ 重索引现行版本）
  —— PENDING 行在任务 FAILED 时保留（原件已存、诊断可查），可 RETRY 或再上传更新版本
  （再上传 ⇒ 版本号继续递增，旧 PENDING 行如何处理见错误处理 §5）
- 同一 catalog 活动任务存在时再上传换版 ⇒ 409 dedup（部分唯一索引 + `_findActiveJob` 兜底并发）

## 端点契约

```
POST /api/v1/documents/{catalogId}/versions
  multipart：file + versionLabel? + effectiveDate?   （processingMode 不进换版 —— 仅 INDEX）
  202 → {catalogId, versionId, versionNo, versionLabel, jobId,
         sourceStatus:"STORED", processingStatus:"QUEUED", publishedStatus:"PENDING"}
  403 → 非 admin / 无密级权限
  404 → 目录不存在
  409 → 与当前发布版本同字节；换版进行中（deduplicated 标记）
  409 → DOCUMENT_ASYNC_ENABLED=false（批 0 终审定版：开关关闭一律 409）
  413 / 400 → 大小 / 魔数 / zip 预算（批 0 同款）

GET /api/v1/documents/{catalogId}/versions
  200 → [{id, versionNo, versionLabel, status, sha256, mimeType, fileSize,
          effectiveAt, createdBy, createdAt}]   （新→旧）

GET /api/v1/documents/{catalogId}/processing
  200 → 批 0 字段 + versionNo / versionLabel（前端显示「v2 处理中」）
```

## 前端

- 文档列表行加「换版」按钮（admin 可见）→ 复用上传弹窗（换版模式：标题显示目标文档 + 当前版本号）
- 列表行版本列：显示投影 `version`（现状不变）；处理中行显示「vN 处理中」（processing 扩展字段）
- 版本历史抽屉：文档详情/列表行入口 → `GET /versions` 简单渲染（状态标签：现行 / 处理中 / 已被替换）
- 换版 409（同字节 / 进行中）按既有错误约定提示

## 删除语义（差距分析 #2 红线）

- **删版本不删源对象**：MinIO 内容寻址全局共享，源对象可能被多文档引用
- `deleteDocument`（批 0 已清 job 行）：追加**连带删 version 行**（含历史版本），MinIO 对象一律不动
- 批 1 不提供「删单个版本」API（YAGNI；历史版本是不可变审计事实）

## 错误处理

| 场景 | 行为 |
|---|---|
| 与当前发布版本同字节 | 409（特定文案，带 versionLabel） |
| 换版进行中再换版 | 409 dedup（返回进行中 job/version） |
| Worker 失败 | 批 0 退避 / FAILED 终态 / RETRY；PENDING 行保留 |
| FAILED 后上传更新版本 | 新 PENDING 行 version_no 递增；旧 PENDING 行置 SUPERSEDED（从未发布过 ⇒ 也置 SUPERSEDED，不删行——保留审计） |
| PG 提交失败 | 批 0 保守补偿（intent 记 FAILED；对象不删防误删共享） |
| 存量缺原件文档 | 指针 NULL；GET /versions 返回空数组；不参与换版？⇒ **参与**（换版就是给它补版本的手段之一），首个版本 version_no=1 |

## 测试要点（真实 PostgreSQL）

**迁移**
- 存量有原件 catalog ⇒ 回填 1 行 PUBLISHED + 指针指向
- 存量缺原件 catalog ⇒ 不回填、指针 NULL
- downgrade 对称（drop 新表/新列，catalog 旧值不动）

**换版链路（集成）**
- 202 → Worker SUCCEEDED ⇒ 指针 + 投影 + vectorized_at 原子切换；旧行 SUPERSEDED
- 切换前检索命旧版本（投影未变）
- 同字节换版 409；换版进行中再换 409 dedup
- version_no 递增正确（含并发下部分唯一索引兜底）
- FAILED 后 RETRY：attempt 归 0、重读该任务对应版本原件
- FAILED 后上传更新版本：旧 PENDING → SUPERSEDED，新行版本号递增
- 非 admin 403；密级无权限 403
- 版本历史列表排序与字段

**删除/兼容**
- deleteDocument 连带删 version 行；MinIO 对象保留（内容寻址共享验证）
- 旧接口 /upload 零回归；文档列表/检索/权限零回归（投影兼容）
- Worker 对存量 NULL 指针文档照常工作（回落 storage_url）

## 影响面与部署

- **迁移 `0176`**：新表 + catalog 一列 + 存量回填（回填行数 = 有原件 catalog 数）
- Worker / 上传管线小改：读原件处 + finishJob 切换段
- 无新容器、无新开关（沿用 `DOCUMENT_ASYNC_ENABLED`）
- 前端：换版入口 + 版本抽屉 + 处理状态版本号
- 部署顺序无特殊要求（迁移 0176 先于新镜像即可，本地/生产同批 0 惯例）

## 非目标（后续批次）

parse_run + 统一解析 JSON + 复核（批 2a）、格式引擎（批 2b）、Milvus v2 + index_run +
向量批次指针 + 版本化集合 + 检索双读（批 3）、回退到旧版本（批 3）、图谱证据化（批 4）、
删单个版本 API、同字节换版本号白名单。

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §5（版本模型）/ §6（发布时序）
- 差距分析：`docs/analysis/QA-System_文档上传与解析入库_差距分析_2026-11-28.md` 批 1 行 + 风险 #2/#6
- 批 0 底座：`docs/superpowers/specs/2026-11-28-document-pipeline-batch0-design.md`（已合并 main）
