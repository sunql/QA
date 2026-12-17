---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/wiki.py
  - backend/app/api/v1/wiki_import.py
  - backend/app/api/v1/wiki_graph.py
  - backend/app/api/v1/wiki_compile.py
  - backend/app/api/v1/admin_wiki_links.py
  - backend/app/domain/wiki_models.py
  - backend/app/domain/wiki_schemas.py
  - backend/app/domain/wiki_learning_models.py
  - backend/app/domain/wiki_coverage_models.py
  - backend/app/domain/wiki_graph_insight.py
  - backend/app/domain/wiki_compile_models.py
  - backend/app/domain/wiki_compile_schemas.py
  - backend/app/services/wiki_import_service.py
  - backend/app/services/wiki_page_service.py
  - backend/app/services/wiki_category_service.py
  - backend/app/services/wiki_link_service.py
  - backend/app/services/wiki_conflict_service.py
  - backend/app/services/wiki_suggestion_service.py
  - backend/app/services/wiki_compile_service.py
  - backend/app/services/learning/conflict_detector.py
  - backend/app/services/learning/coverage_tracker.py
  - backend/app/services/learning/structure_suggester.py
  - backend/app/services/learning/progressive_upgrader.py
  - backend/app/services/knowledge_graph/graph_data.py
  - backend/app/dependencies.py
  - backend/app/main.py
  - frontend/src/pages/AdminWikiCategoriesPage.tsx
  - frontend/src/pages/AdminWikiPagesPage.tsx
  - frontend/src/pages/AdminWikiImportPage.tsx
  - frontend/src/pages/AdminWikiConflictsPage.tsx
  - frontend/src/pages/AdminWikiSuggestionsPage.tsx
  - frontend/src/pages/AdminWikiCoveragePage.tsx
  - frontend/src/pages/WikiLinksPage.tsx
  - frontend/src/pages/AdminWikiGraphPage.tsx
  - frontend/src/api/wikiImport.ts
  - frontend/src/App.tsx
tags: [知识域, Wiki管理面, 导入与复核, 覆盖度]
---

# 企业 Wiki 管理面

> 企业知识库（Wiki）的**运营面**：分类树、知识条目、批量导入、冲突检测、结构化建议、
> 覆盖度看板、链接管理、知识图谱。边界：**wiki↔ontology 链接的业务语义**（NL2SQL 注入通道）
> 由 [[wiki-ontology-link]] 负责，本页只写「链接怎么建、怎么撤、怎么查」的管理动作。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/admin/wiki-categories` | `GET /wiki/categories/tree`（`wiki.py:189`）<br>`POST /wiki/categories`（`:202`）<br>`PATCH /wiki/categories/{id}`（`:229`）<br>`DELETE /wiki/categories/{id}`（`:263`） | `wiki_category` | 分类树（自引用 `parent_id`）；**任何已认证用户可写** |
| `/admin/wiki-pages` | `GET /wiki/pages`（`wiki.py:281`）<br>`POST`（`:298`）<br>`GET /{pageId}`（`:370`）<br>`PATCH`（`:377`）<br>`DELETE`（`:486`）<br>`POST /batch-delete`（`:501`）<br>`POST /{pageId}/reclassify`（`:394`）<br>`POST /{pageId}/classify/preview`（`:417`）<br>`POST /{pageId}/structure/recompute`（`:1040`） | `wiki_page` | 知识条目 CRUD + 重新分类 + 结构重算 |
| `/admin/wiki-import` | `GET /wiki/import/models`（`wiki_import.py:92`）<br>`POST /preview`（`:114`）<br>`POST /preview-file`（`:126`）<br>`POST /execute`（`:204`）<br>`GET /tasks`（`:229`）<br>`GET /tasks/{id}`（`:253`）<br>`POST /tasks/{id}/retry`（`:275`） | `wiki_import_task` + `wiki_page` | 批量导入 + 台账 + 重试 |
| `/admin/wiki-conflicts` | `POST /wiki/pages/{pageId}/conflicts/detect`（`wiki.py:809`）<br>`GET /wiki/pages/{pageId}/conflicts`（`:844`）<br>`GET /wiki/conflicts`（`:861`）<br>`POST /wiki/conflicts/{id}/resolve`（`:894`） | `knowledge_conflict` + `learning_feedback` | 冲突检测与处置 |
| `/admin/wiki-suggestions` | `POST /wiki/pages/{pageId}/suggestions`（`wiki.py:917`）<br>`GET /wiki/pages/{pageId}/suggestions`（`:957`）<br>`GET /wiki/suggestions`（`:974`）<br>`POST /wiki/suggestions/{id}/accept`（`:1001`）<br>`POST /wiki/suggestions/{id}/reject`（`:1020`） | `wiki_structure_suggestion` | 结构化建议生成与采纳 |
| `/admin/wiki-coverage` | `GET /wiki/coverage`（`wiki.py:1158`）<br>`GET /wiki/coverage/overview`（`:1182`）<br>`POST /wiki/coverage/refresh`（`:1222`）<br>`GET /wiki/coverage/domains`（`:1246`）<br>`GET/POST /wiki/coverage/mappings`（`:1261`/`:1277`）<br>`DELETE /wiki/coverage/mappings`（`:1299`） | `coverage_cell` + `class_domain_mapping` | 覆盖度矩阵（派生快照） |
| `/admin/wiki-links`（`WikiLinksPage.tsx`） | `GET /api/v1/admin/wiki-links`（`admin_wiki_links.py:88`）<br>`POST`（`:104`）<br>`DELETE /{id}`（`:124`）<br>`PATCH /{id}`（`:138`）<br>`GET /linkables`（`:156`） | `wiki_ontology_link` | **整组 admin-only**；软删撤销 |
| `/admin/wiki-graph` | `GET /wiki/graph/relevance`（`wiki_graph.py:63`）<br>`GET /communities`（`:87`）<br>`POST /communities/recompute`（`:98`）<br>`POST /communities/{key}/topic-suggest`（`:123`）<br>`PATCH /communities/{key}`（`:199`）<br>`GET /graph/view`（`:240`）<br>`GET /graph/insights`（`:315`）<br>`POST /graph/insights/rescan`（`:399`） | `knowledge_community` + `wiki_graph_insight` | 图谱视图 / 社区 / 洞察 |
| **无前端页面** | `POST /wiki/compile/tasks`（`wiki_compile.py:37`）<br>`POST /tasks/{id}/run`（`:49`）<br>`GET /tasks`、`/tasks/{id}`、`/tasks/{id}/items`（`:64`起）<br>`PATCH /compile/claims/{claimId}`（`:126`） | `wiki_compile_task` + `wiki_compile_item` | 批量跑四条学习机制；**UI 上不可达** |

## 业务逻辑

### 分类树：只有环检测，没有深度上限；删除是硬删

`wiki_category` 自引用树（`parent_id` → `wiki_category.id`，`ondelete="SET NULL"`，
复合索引 `(parent_id, sort_order)`，`wiki_models.py:225-274`）。

- **环检测有**（`wiki_category_service.py:104-114`）：`parent_id == category_id` ⇒ `CycleError`；
  `parent_id` 是自身后代 ⇒ `CycleError`（递归 CTE `_isDescendant`，`:156-175`）⇒ API 映射 **422**。
- ⚠️ **深度上限没有**：代码里只有一句「分类树深度预期 ≤ 5 层」的注释（`:161-163`），
  **不是校验**。前端也只做 parent 下拉的可视缩进。
- ⚠️ **软删除没有**：分类是硬删（`session.delete(row)`，`:124-127`）；子分类因 `ON DELETE SET NULL`
  **升为根**，而不是被删（`:128`）。这与「软删」语义相反——子分类会变成孤儿根节点。

### 知识条目：状态可自由跳档，没有 publish 端点

`wiki_page` 关键字段（`wiki_models.py:126-222`）：`page_id` / `title` / `content` / `content_hash` /
`dimension` / `structure_stage` / `auto_classification` / `status` / `authority_level` /
`version` / `imported_via_task_id` / `valid_from` / `valid_to` / `category_id`。

- 状态五态 `DRAFT / REVIEW / APPROVED / EFFECTIVE / EXPIRED`（`wiki_models.py:91-97`）。
- 维度八态 `OBJECT / RULE / PROCESS / CONCEPT / METRIC / POLICY / DOCUMENT / FAQ`
  （`wiki_models.py:55-64`）。
- 结构阶段 `MARKDOWN / SEMI_STRUCTURED / FULLY_STRUCTURED`（`:100-104`）。
- **新建恒为** `status="DRAFT"`、`structure_stage="MARKDOWN"`、`version="v1.0"`
  （`wiki_page_service.py:598-601`）。
- 🔺 **状态可自由切换，没有 ladder 校验**：后端只做白名单校验
  （`wiki_page_service.py:286-290,649-650`）；前端明确这样实现——「状态可自由切换，因为 `status`
  不参与 `learning_feedback` 写回」（`AdminWikiPagesPage.tsx:80-83`）。
- `PATCH` 的三个副作用：改 `dimension`（含显式 null）**同事务**写一条 `learning_feedback`
  （`wiki_page_service.py:676-683`）；改 `content` 同步重算 `content_hash`（`:656-663`）；
  `category_id` 非 null 时预校验分类存在（`:664-671`）。
- ⚠️ **读面无对象级 ACL**：wiki 模块完全不用 `AclService.assertCanModify`。
  文件头自述「任何已认证用户都能改删任意条目，本轮刻意不做角色细分」（`wiki.py:47-49`）。

### 导入的幂等：**没有幂等键，靠内容派生的 page_id**

🔺 **知识导入路径没有 `Idempotency-Key`**。全仓 `Idempotency-Key` 只在 document 上传
（`documents.py:1068-1077,1129-1145`）与 procurement RFQ（`procurement_rfqs.py:70`）。
导入的幂等靠**内容派生的 `page_id`**：

- 生成：`generatePageId(title, sourceRef, content)` → `PAGE-<SLUG>-<8位大写hash>`
  （`wiki_page_service.py:251-271`），slug 与 hash 均截断至 64 字符总长。
- 身份摘要 `_identityDigest(sourceRef, title, content)` = sha256(**8 字节大端长度前缀**拼接三字段)
  （`:222-248`）——刻意不用 NUL 分隔（`:233-238` 说明其非单射性）。
- **后缀只取 8 位十六进制 = 32 bit**（`:139-142`）。
- 🔺 **作用域是全局的**，不按用户/租户/任务隔离。`sourceRef` 参与派生 ⇒ 「同标题同正文但不同来源」
  = 两条知识；「同一份文件重跑」来源相同 ⇒ 仍合并。
- 🔺 **`wiki_import_task.page_ids` 不是幂等依据**——它只是写时的快照，读侧 0 处使用
  （`wiki_learning_models.py:181-194`；原文曾声称可用来跳过已成功项，是「从未实现的声称」，已改正）。

**重放行为**（`wiki_import_service.py:652-666`）三档：

| 既有行状态 | 结果 | 计入 |
|---|---|---|
| `content_hash` **相同** | `DuplicatePageError` | `skipped_pages`（**不是失败**；catch 顺序刻意在 `ConflictError` 之前，`:465-477`） |
| `content_hash` **不同** | `ConflictError` | `failed_pages` |
| 任一侧为 NULL（0061 前的历史行） | `ConflictError` | `failed_pages` |

⚠️ **判重必须「用值判内容、用 None 判行存在」**：`content_hash` 可空，「行存在但哈希为 NULL」与
「行不存在」在标量查询里都是 `None`（`:657-661`）。⇒ 历史行一律走**冲突（失败）**而非跳过。

⚠️ **指纹不一致不产生 HTTP 409**：冲突发生在单条草稿内部，只累加 `failed_pages`，
任务最终状态 `PARTIAL`（有其它产出）或 `FAILED`（全败）（`:530-538`）。唯一会返回 409 的是
`POST /wiki/pages`（单条创建）的显式重名（`wiki_page_service.py:582-586`）。

⚠️ **并发竞态判「失败」而非「重复」**：先查后插挡不住两个并发请求同时通过检查，第二个 INSERT
在 flush 时以主键冲突出现 ⇒ 转 `ConflictError` 走单条失败分支（PARTIAL），而不是冒成 500 毁掉整批。
代码注释明说：「重复判定宁可漏（记成失败，人来处置）也不能错（静默丢一份内容不同的文档）」
（`:713-721`）。

### 导入的重试：**新建任务、不重跑分类、可能悄悄拉低覆盖率**

`POST /wiki/import/tasks/{task_id}/retry`（`wiki_import.py:275-303`）→ service
`WikiImportService.retry`（`wiki_import_service.py:330-389`）：

- **权限**：任务发起人或 admin，否则 **404（不是 403）**（`wiki_import.py:296-298`）。
- **反查**：按原任务 `page_ids` 查 `WikiPage`，用**当前行**的 title/content 拼回 drafts；
  已被删除的条目**跳过**（不强行占位）（`:352-374`）。
- **全部失效 ⇒ 422**「原任务条目已全部失效，无法重试」（`:373-374`）；无 `page_ids` ⇒ 422（`:349-350`）。
- 🔺 **不重跑分类**：`auto_classify=False`（`:381`）——「分类已在原任务跑过，重跑不该再花钱」。
  复用原 `selected_model_id / fallback_model_id / source_type / source_ref / task_type`，
  新任务挂 `retry_of_task_id`（`:376-386`）。
- **新任务另起一条** `wiki_import_task`（不是改原任务）；`retry_of_task_id` 是 `ondelete=SET NULL`
  ⇒ 原任务被删不影响重试链（`wiki_learning_models.py:211-215`）。
- 🔺 **重试是幂等的**：已存在的条目全部命中 `content_hash` 相同 ⇒ 全部进 `skipped_pages`、
  `success_pages=0`；由于 `failedPages==0` 且 `classificationGap==0`，**新任务状态是 `SUCCEEDED`
  而非 PARTIAL**（状态判定 `:530-538`：`FAILED` 仅在 `pageIds` 与 `skippedPages` 皆空且
  `failedPages>0` 时）。
- 🔺 **副作用**：被删除过的条目会被重建为 `status="DRAFT"`、`dimension=None`、
  `auto_classification=None`（`:698-711`）⇒ **重建条目不进覆盖度矩阵**（矩阵要求
  `dimension IS NOT NULL`）⇒「重试」可能悄悄拉低覆盖率。
- 前端只在 `FAILED`/`PARTIAL` 任务上显示重试按钮（`AdminWikiImportPage.tsx:417-421`）。

其它导入语义：切分规则是**确定性**的——取最浅标题层级，最浅层出现 ≥2 次才切，否则整篇一条
（`wiki_import_service.py:118-157`）；空源 ⇒ 422（`:130-131`）；单条失败不毁整批（SAVEPOINT 隔离
`:456`、逐条 commit `:491`）；分类失败不阻断入库（`dimension=None`，任务记 PARTIAL，`:521-529`）；
草稿数上限 `MAX_IMPORT_DRAFTS=200`（`wiki_schemas.py:38,601-603`）；上传上限 `MAX_UPLOAD_MB`
默认 1024MB ⇒ 413（`wiki_import.py:87-88,160-165`）。

🔺 **`POST /wiki/import/preview-file` 有副作用**：留存源文件到对象存储 + 登记 `document_catalog`
（`wiki_import.py:186-199`）——「预览过但没导入」也会留存（刻意决定）。且文件按**内容寻址**去重。

### 冲突检测：四类，只有一类要 LLM

类型四选一（`wiki_learning_models.py:92-97`）：`CONTRADICTION`（LLM）、`STALENESS`（确定性）、
`GAP`（确定性）、`OVERLAP`（确定性）。严重度 `CRITICAL/HIGH/MEDIUM/LOW`；检出手段 `RULE/LLM`；
处置动作 `RESOLVED/IGNORED/MERGED`。

- **STALENESS**：本文**传出**关系中 `downstream_type='PAGE'` 且目标 `status='EXPIRED'` 或
  `valid_to < now()`（**排除** `SUPERSEDES`）（`conflict_detector.py:164-205`）。
- **GAP**：关系指向的 PAGE / ONTOLOGY_CLASS / ONTOLOGY_METRIC 目标不存在
  （**`ENTITY_MAPPING` 刻意不查**，35 万行大表）（`:207-287`）。
- **OVERLAP**：标题归一化后相同（归一化 = 去空白 + 中英标点 + `casefold()`）（`:96,105-107,289-326`）。
- **CONTRADICTION**：候选集 = 已有 PAGE 关系的至多 5 个（`_MAX_CONTRADICTION_CANDIDATES=5`），
  候选为空则**不调模型**；模型回传的 pageId 必须在候选集内，否则丢弃（`:330-408`）。
- **落库幂等**：`ON CONFLICT DO NOTHING` + `RETURNING`，靠部分唯一索引
  `uq_knowledge_conflict_open`（`conflict_type+page_ids` 且 `resolved_at IS NULL`）。
  ⚠️ **`page_ids` 必须排序去重**，否则唯一索引形同虚设（`:488-509`）。
- **LLM 失败不丢确定性三路结果**，记 `llmStatus="FAILED"`（`:144-151`）。

处置（`wiki_conflict_service.py:136-184`）：动作白名单外 ⇒ 422；**重复处置 ⇒ 409**；
`SELECT ... FOR UPDATE` 行锁防并发双写反馈；同时写 `resolved_at` + `resolution_action` +
`learning_feedback`（`RESOLVED/MERGED→CONFIRM`、`IGNORED→REJECT`，`:52-56`）。
⚠️ `RESOLVED` 与 `IGNORED` 语义**不可合并**（后者 = 误报，用于算误报率）。

### 结构化建议：接受会写回并物化，终态不可逆

产出者 `StructureSuggester.suggestForPage`（`structure_suggester.py:313-425`）。
触发维度 `RULE / PROCESS / METRIC / CONCEPT`（`:52-66`）；抽取状态 `SKIPPED/SUCCEEDED/FAILED/INVALID`；
**不给 `modelId` 也仍然有用**（确定性预筛照跑并报 `triggeredKind`，`wiki.py:930-934`）；
已有同维度 PENDING 建议则跳过（不重复调模型，`structure_suggester.py:367-378`）。

`extracted_structure` 的 JSON 形状随维度变化（`wiki_learning_models.py:435-441`）：
RULE → `{"conditions":[{field,operator,value,unit}],"action":{...}}`；
PROCESS → `{"steps":[{seq,name,actor_role,action}],"trigger":...}`；
METRIC → `{"formula","numerator","denominator","unit"}`；
CONCEPT → `{"term","definition","aliases"}`。

🔺 **接受会写回，且同事务**（`wiki_suggestion_service.py:206-214`）：
`materializeArtifact` + `applyStructureStage`。**RULE → upsert `wiki_rule_executable`；
PROCESS → upsert `process_workflow`；METRIC/CONCEPT 不物化**（返回 None，
`progressive_upgrader.py:209-234`）。规则写入用 UPSERT（`page_id` 唯一），避免「改完正文重抽再接受」
撞唯一键变 500（`:216-218,257-269`）。

🔺 **终态不可逆**：重复接受 / 接受后拒绝 ⇒ **409**（`wiki_suggestion_service.py:177-182`）。
拒绝**保留行**并盖终态（`wiki.py:1030`）。

### 覆盖度看板：分母是「格」不是「条目」

🔺 **看板没有「百分比」指标**。分母是**矩阵格数**：
格集合 = 每个**生效本体类** × 该类的**每个业务域** × **8 个知识维度**（`coverage_tracker.py:460-467`）。

- 未标域的类占位 `UNASSIGNED` 哨兵域（`:461`，常量 `wiki_coverage_models.py:62`）。
- 类集合 = `ontology_class` 中 `valid_to IS NULL` 且**按 class_name 去重取最早 id**（`:370-387`）。
- 域轴是**一对多**（一个类可映射多个域，每个域各出一套 8 格）。

每格的 `page_count` / `approved_count`：
- 只统计**已确认**（`confirmed IS TRUE` 且 `rejected_at IS NULL`）的 `downstream_type='ONTOLOGY_CLASS'`
  关系（`:431-435`）；
- 「已生效」口径 = `status IN ('APPROVED','EFFECTIVE')` **且** `valid_to IS NULL OR valid_to > NOW()`
  （`:415-418`，常量 `COVERAGE_ACTIVE_STATUSES`，`wiki_coverage_models.py:71-74`）⇒
  **DRAFT/REVIEW 不计入**；
- `dimension IS NOT NULL` 过滤（`:436`）。

状态判定优先级（顺序即优先级，`coverage_tracker.py:484-495`）：
`page_count==0` → MISSING；`approved==0` → OUTDATED（有失效）否则 PARTIAL；
`approved<page` → PARTIAL；否则 COMPLETE。

**分母口径的五个陷阱**：

1. 🔺 **域轴不切分计数**：`counts` 只按 `(dimension, class_name)` 分组（`:437`），
   `_buildCells` 对同一类的每个域**复制同一组数字**（`:464-467`）⇒ 一个类挂 2 个域 ⇒
   两行格子的 `page_count` 完全相同。**域只放大分母，不切分分子**。
2. 🔺 **summary 不受 domain 过滤**：`GET /wiki/coverage/overview` 的 `domain` 参数只作用于
   **gaps**；`summarize(db)` 无参 ⇒ 顶部汇总永远全量（`wiki.py:1208-1210,1335-1348`；
   `coverage_tracker.py:227-244`）。
3. 🔺 **`includeUnassigned` 默认 False 也只作用于 gaps**：`summary.totalCells` **含** UNASSIGNED 格，
   `unassignedCells` 单独汇报（`:183-207,236-239`）⇒「缺口数 + 汇总数」对不上是设计而非 bug。
4. 🔺 **`gapLimit=0` 不表示「不要缺口」**：`_boundedLimit(limit<=0)` 回退到 `DEFAULT_GAP_LIMIT=200`
   （`coverage_tracker.py:547-551`，常量 `:78`），而 API 声明 `gapLimit ge=0`（`wiki.py:1194-1200`）。
5. 🔺 **MISSING 优先排序发生在 LIMIT 之后**：SQL `ORDER BY domain, class_name` + `LIMIT`，
   随后才在 Python 里按 `_gapSortKey` 重排（`:200-225,554-556`）⇒「MISSING 排前面」
   **只在被 LIMIT 截断的那个子集内**成立。

⚠️ **覆盖度完全没有 `wiki_category` 维度**（矩阵三轴是 dimension × class × domain）⇒
「分类」与「覆盖度」是两套不相交的维度，问「某分类覆盖率」无此接口。

⚠️ **矩阵是派生快照**：读接口返回上次刷新的结果，刷新是显式动作（`wiki.py:1171-1174`）。
`POST /wiki/coverage/refresh` 是幂等全量重算，用途是**自愈**（类被软删、域标注被摘掉后重刷一次旧格
就消失）（`wiki.py:1222-1243`；`coverage_tracker.py:125-153`）。

**孤儿条目统计**（矩阵看不见的缺口）：有维度但无任何**已确认** ONTOLOGY_CLASS 关系的条目数
（`coverage_tracker.py:246-274`，常量 `GAP_UNLINKED`）。

### 图谱：**不是 Neo4j**，是内存 networkx + PostgreSQL

🔺 **wiki 图谱不落 Neo4j**（全仓 grep `neo4j` 在 `backend/app/services/wiki_*.py` 与
`backend/app/api/v1/wiki*.py` 无命中）。图在**内存 networkx** 里现装，数据源是 PG
（`knowledge_graph/graph_data.py:1-13`）：

- **节点** = `WikiPage`（`status != 'EXPIRED'`）——过期知识不参与知识发现（`:44-54`）。
- **边** = `KnowledgeRelation` 且 `confirmed=True` + `rejected_at IS NULL` +
  `downstream_type='PAGE'`；**指向本体类/指标的关系不入图**（那是「知识-业务锚点」，不参与社区检测）
  （`:56-75`）。
- **未确认候选刻意不入图**：「审核机制的意义就是挡住低置信度误连，图分析若把候选也算进去，
  审核就形同虚设」（`:10-12`）。
- 社区落库 `knowledge_community` / `knowledge_community_member`（`wiki_models.py:506-570`）；
  洞察落库 `wiki_graph_insight`（kind × key 唯一，`wiki_graph_insight.py:33-68`）。
- **社区编号跨次重算不稳定**（Louvain 固有），`community_key` 仅「单次重算内稳定」
  （`wiki_models.py:506-517`）。

图谱端点的几个非直觉点：
- `GET /wiki/graph/relevance`：节点不存在或两端相同 ⇒ **全零分，不 404**（`wiki_graph.py:63-84`）。
- `GET /wiki/graph/view`：节点按度数降序截断 `_MAX_GRAPH_NODES=500`，`includeIsolated` 默认 False
  （`:240-307`，常量 `:58-60`）。
- `GET /wiki/graph/insights`：未扫描过时三类列表**均空**（不是 404）（`:315-396`）。
- 🔺 `POST /wiki/graph/communities/recompute` 会**覆盖人工命名的 `topic`**（全量删旧写新，
  `wiki_graph.py:138-146`）；`/topic-suggest` **只读不写**（`:123-196`）。

### compile：不是编译代码，是批量跑四条学习机制

`POST /wiki/compile/tasks` + `POST /wiki/compile/tasks/{taskId}/run`（`wiki_compile.py:37-62`）：
每条 page 依次执行 **关系发现(RELATION) → 结构化建议(STRUCTURE) → 冲突检测(CONFLICT) →
事实抽取(CLAIM)**（`wiki_compile_service.py:120-151`）。

- scope 三选 `ALL / PAGE_IDS / DIMENSION`；PAGE_IDS 上限 200。
- 任务状态 `PENDING/RUNNING/SUCCEEDED/PARTIAL/FAILED`，item 状态
  `PENDING/RUNNING/DONE/SKIPPED/FAILED`（`wiki_compile_models.py:13-24`）。
- 🔺 **一次 run 只处理 50 个 pending item**（`_pendingItems` 的 `limit(50)`，`wiki_compile_service.py:177-184`），
  其余留 PENDING 需再触发一次。
- 🔺 **僵尸 item 不会被自动回收**：`_reclaimStaleItems` 定义了但**无调用点**
  （`:186-195`）；`STALE_RUNNING_MINUTES=30` 常量未被使用（`wiki_compile_models.py:25`）。
- `run` 只允许从 PENDING/FAILED 启动，否则 **409**（`wiki_compile.py:55-56`）。
- ⚠️ **`/wiki/compile/*` 没有前端页面**（`frontend/src` 内 grep 无命中）⇒ 这套能力在管理面 UI 上不可达。

## 架构与数据流

```
AdminWikiImportPage
  ├─ GET  /wiki/import/models         → 可选模型（usable = is_active 且 createClient 非 None）
  ├─ POST /wiki/import/preview        → 确定性切分（不落库、不调模型、不计费）
  ├─ POST /wiki/import/preview-file   → 上传→文本（★有副作用：留存源件 + 登记 catalog）
  └─ POST /wiki/import/execute        → 逐条 _importOne：
        page_id = generatePageId(title, sourceRef, content)
        ├─ 查 WikiPage.content_hash by page_id
        │   ├─ 相同 → DuplicatePageError → skipped_pages
        │   └─ 不同/NULL → ConflictError → failed_pages
        ├─ 可选分类（LLM）→ dimension / auto_classification
        └─ INSERT wiki_page（DRAFT/MARKDOWN/v1.0）→ flush 撞 IntegrityError → ConflictError
      ⇒ task.status = SUCCEEDED | PARTIAL | FAILED（判定见 wiki_import_service.py:530-538）

AdminWikiConflictsPage
  POST /wiki/pages/{id}/conflicts/detect
    └─ ConflictDetector：STALENESS / GAP / OVERLAP（确定性）+ CONTRADICTION（LLM，候选 ≤5）
        └─ ON CONFLICT DO NOTHING + RETURNING（uq_knowledge_conflict_open）
  POST /wiki/conflicts/{id}/resolve → FOR UPDATE → resolved_at + resolution_action + learning_feedback

AdminWikiSuggestionsPage
  POST /wiki/pages/{id}/suggestions → StructureSuggester → wiki_structure_suggestion（PENDING）
  POST /wiki/suggestions/{id}/accept → materializeArtifact（rule/process 才物化）
                                  → applyStructureStage → learning_feedback(STRUCTURE)

AdminWikiCoveragePage
  POST /wiki/coverage/refresh → coverage_tracker.refresh
     类(valid_to IS NULL, 按 class_name 去重取最早 id) × 域(含 UNASSIGNED) × 8 维度
     ⇒ UPSERT coverage_cell（唯一键 dimension+class_id+domain）
     ⇒ 孤儿格自愈（删 last_refreshed_at < runAt 的行）
  GET  /wiki/coverage/overview → summary（全量，不受 domain 过滤）+ gaps（受过滤/受 gapLimit）+ unlinked

AdminWikiGraphPage
  GET /wiki/graph/view → loadKnowledgeGraph（内存 networkx）
     节点 = WikiPage(status != EXPIRED)
     边   = KnowledgeRelation(confirmed, rejected_at IS NULL, downstream_type='PAGE')

POST /api/v1/admin/wiki-links → wiki_link_service → wiki_ontology_link（软删撤销）
```

## 接口契约

### 鉴权（⚠️ 与「管理面」这个名称严重不符）

| 路由组 | 门禁 |
|---|---|
| `/wiki/**`（`wiki.py`） | router 级仅 `Depends(getCurrentUser)`（`wiki.py:151-158`）；**唯一例外** `POST /wiki/vector-sync` 用 `getAdminOnlyActor`（`:1316-1320`） |
| `/wiki/import/**` | router 级 `getCurrentUser`（`wiki_import.py:73-77`）；`/tasks` 与 `/tasks/{id}`、`/tasks/{id}/retry` 额外做**横向隔离**（非 admin 只看/只重试自己的任务，否则 **404**）（`:241-247,268-271,296-298`） |
| `/wiki/graph/**` | 仅 `getCurrentUser`（`wiki_graph.py:52-56`） |
| `/wiki/compile/**` | 仅 `getCurrentUser`（`wiki_compile.py:23`） |
| `/api/v1/admin/wiki-links/**` | **全部** `getAdminOnlyActor`（`admin_wiki_links.py:93,107,127,142,164`） |

⚠️ **未 admin 门的高成本端点**（任何已认证用户可触发 LLM 费用）：
`POST /wiki/compile/tasks`（scope=ALL ⇒ 全库逐页跑四条机制）、`POST /wiki/compile/tasks/{id}/run`、
`POST /wiki/graph/insights/rescan`、`POST /wiki/graph/communities/recompute`、
`POST /wiki/graph/communities/{key}/topic-suggest`、`POST /wiki/chat`（SSE）、
`POST /wiki/import/execute`（草稿数 × LLM 调用相乘）、以及各类 detect/extract 端点。

⚠️ **stub 认证默认给 admin**：`DEFAULT_STUB_ROLES=("user","admin")`
（`dependencies.py:68-76`）。生产必须 `AUTH_MODE=real` / stub 关闭，否则任意客户端可伪造 admin。

### 错误码语义

- **404** = 不存在 **或** 无权访问（导入台账的横向隔离刻意用 404 而非 403，避免探测存在性）。
- **403** = 非 admin（`getAdminOnlyActor` / `requireAdmin`）。
- **409** = 重复处置冲突（`wiki_conflict_service.py:153-158`）、建议终态不可逆
  （`wiki_suggestion_service.py:177-182`）、链接重复（`wiki_link_service.py:86-92`）。
- **422** = 白名单外取值（分类环、冲突处置动作、suggestion status、coverage 状态筛选、重复处置动作
  非法）——**刻意不是空列表**：空态与参数错误必须两种反馈
  （`wiki_conflict_service.py:72-94`、`wiki_suggestion_service.py:72-84`）。
- **413** = 上传超限（`MAX_UPLOAD_MB`，默认 1024MB）。
- **404**（coverage mappings 删除）= 无此行。

### 链接管理的额外契约

- `weight` ∈ [0,1]（Decimal）：请求模型校验 + service 二次校验
  （`admin_wiki_links.py:27,32`；`wiki_link_service.py:70-71,122-124`）。
- `ontology_type` 白名单 `class|property|metric`（`models.py:3314-3317`）。
- actor 必须有 `dbUserId`（stub auth 不允许写审计，`wiki_link_service.py:72-75`）。
- **撤销是软删**（写 `revoked_time`，不删行，`wiki_link_service.py:95-107`）；
  活动唯一索引 `uq_wol_active(page_id, COALESCE(chunk_id,''), ontology_type, ontology_id)
  WHERE revoked_time IS NULL`（`models.py:3305-3313`）⇒ **再插同 key 走「撤销复活」，
  必须新建一行而非原地 UPDATE**。
- `chunk_id` 可空：NULL = page 级语义，非空 = chunk 级定位（`models.py:3282`）。
- **无 FK** 指向本体三表（本体可改名，硬 FK 拖累回滚），存在性由 service 层校验（`:3283-3286`）。
- `linkables` 口径：class 过滤 `valid_to IS NULL`（墓碑类不进下拉）；property/metric 是硬删、
  **无** `valid_to` 列，不加过滤（`wiki_link_service.py:222-227`）；
  **统一 `ORDER BY name, id` 后才 `LIMIT`**（否则返回随机 N 条，`:245-247,274-276,301-304`）。
- ⚠️ **没有「校验/试链」端点**——`linkables` 的 `Literal` 422 是唯一的校验语义。

## 规则与约束

### 硬约束

1. **身份派生 page_id 是导入幂等的唯一依据**（32 bit 后缀；作用域全局）。
2. **`page_ids` 台账不是幂等依据**（写只快照）。
3. **重试不重跑分类**（`auto_classify=False`）。
4. **覆盖度分母是矩阵格数**（类 × 域 × 8 维度），域只放大分母不切分分子。
5. **覆盖度只认「已确认」的关系 + 「已生效」的条目**（DRAFT/REVIEW 不计）。
6. **冲突 `page_ids` 必须排序去重**（否则唯一索引形同虚设）。
7. **建议终态不可逆**；**冲突重复处置 409**。
8. **链接撤销是软删**；再插同 key 必须新建行。
9. **图谱只收「已确认的 PAGE↔PAGE 关系」与「非 EXPIRED 页面」**。

### 开关

- `WIKI_INJECTION_ENABLED`：wiki↔ontology 注入总闸（见 [[wiki-ontology-link]]）。
- `DOCUMENT_RELATION_EXTRACT_ENABLED`（system_config）：**缺失 ⇒ 默认开启**。

### 已知缺口

- ⚠️ **分类树无深度上限**（只有环检测）；分类删除是硬删，子分类**升根**而非被删。
- ⚠️ **页面状态可自由跳档**，没有 publish 端点也没有 ladder 校验。
- ⚠️ **wiki 读面无对象级 ACL**——任何已认证用户可改删任意条目（`wiki.py:47-49` 自述刻意如此）。
- ⚠️ **分类/页面/导入/图谱/compile 全组只有「已认证」门**，唯二 admin-only 是
  `/wiki/vector-sync` 与整个 `admin_wiki_links`。
- ⚠️ **`/wiki/compile/*` 没有前端页面** ⇒ 批量学习机制在 UI 上不可达。
- ⚠️ **僵尸 compile item 不会被自动回收**（`_reclaimStaleItems` 无调用点）。
- ⚠️ **`recompute` 会覆盖人工命名的 topic**。
- ⚠️ **批量删除不设产品上限**，上限是 asyncpg 绑定参数硬顶 32767；且**入站关系刻意不删**
  （多态外键无 FK）（`wiki_schemas.py:40-63`、`wiki_page_service.py:762-766`）。
- ⚠️ **`page_id` 生成对中文标题会折叠成 `UNTITLED`**（slug 只保留 ASCII 安全子集），
  唯一性靠哈希后缀（`wiki_page_service.py:263-271`）。
- ⚠️ **`total` 语义两套**：`/wiki/pages` 的 total = 全部条目数（分页器用），
  `/wiki/pages/search` 的 total = 命中数（`wiki.py:323-329`；`wiki_page_service.py:435-439`）。
- ⚠️ **域词表无白名单**（只 strip+upper + 长度 ≤100），刻意不复用 `AGENT_DATA_DOMAINS`
  （`coverage_tracker.py:529-544`；`wiki_coverage_models.py:17-23`）。
- ⚠️ **stub 认证默认给 admin**（生产必须关）。

## 相关条目

- [[wiki-ontology-link]] — wiki↔ontology 链接的 SSOT（业务语义、NL2SQL 注入通道、本体侧口径）
- [[ontology-discovery]] — 本体发现流水线（覆盖度矩阵的本体类来源）
- [[data-permission]] — 数据权限与主体模型（wiki 导入台账的横向隔离是「同一套思路的轻量版」）
- [[audit-log-system]] — 审计记录契约（冲突处置、建议审核写 `learning_feedback`）
- [[nl2sql-engine]] — NL2SQL 执行链（wiki 规则经注入通道进入 SQL 生成）
- [[business-domain]] — 业务域（覆盖度矩阵的域轴来源；域词表刻意不复用 `AGENT_DATA_DOMAINS`）
- [[document-center]] — 文档中心管理面（`/wiki/import/preview-file` 会登记 `document_catalog`）
- [[document-review]] — 复核类功能（与 wiki 的冲突/建议复核是两套独立机制）
- [变更 SSOT：wiki 知识层 M1–M5](../changes/feat-wiki-knowledge/summary.md)
- [变更 SSOT：P1 内容派生身份去重](../changes/feat-wiki-dedup/summary.md)
- [变更 SSOT：P0 溯源地基](../changes/feat-wiki-provenance/summary.md)
- [变更 SSOT：知识缺口操作入口](../changes/feat-wiki-gap-actions/summary.md)
