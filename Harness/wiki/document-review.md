---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/contract_clauses.py
  - backend/app/api/v1/document_relations_review.py
  - backend/app/api/v1/documents.py
  - backend/app/api/v1/workbook_review.py
  - backend/app/domain/contract_clause_models.py
  - backend/app/domain/contract_clause_schemas.py
  - backend/app/domain/document_pipeline_models.py
  - backend/app/domain/schemas.py
  - backend/app/services/contract_clause_service.py
  - backend/app/services/contract_clause_prompt.py
  - backend/app/services/contract_graph_service.py
  - backend/app/services/contract_regraph_service.py
  - backend/app/services/document_relation_extraction_service.py
  - backend/app/services/document_relation_extraction_prompt.py
  - backend/app/services/document_relation_targets.py
  - backend/app/services/ops_dashboard_service.py
  - backend/app/services/ops_dashboard_sql.py
  - backend/app/services/document_service.py
  - backend/app/workers/document_worker.py
  - backend/app/dependencies.py
  - backend/app/main.py
  - frontend/src/pages/ContractClauseReviewPage.tsx
  - frontend/src/pages/DocumentRelationReviewPage.tsx
  - frontend/src/types/contractClause.ts
  - frontend/src/App.tsx
tags: [文档域, 复核, 合同条款, 文档关联]
---

# 复核类功能（合同条款复核 + 文档关联复核）

> 两条**互相独立**的复核流水线：① 合同条款复核（LLM 抽条款 → 人工裁决 → ACCEPTED 才入图谱）；
> ② 文档关联复核（LLM 抽文档↔本体关联 → 低置信候选人工裁决 → 转正写生效关联）。
> **边界**：解析块级复核（CONFIRM/CORRECT + CAS）在 [[document-center]]；wiki 冲突/建议复核在
> [[wiki-management]]——三套复核机制**状态机、权限、审计各不相同**，不要互相套用。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/contract-clauses`（`ContractClauseReviewPage.tsx`） | `GET /api/v1/contract-clauses`（`contract_clauses.py:53`） | `contract_clause_candidate` | 五态筛选 + 服务端分页；`requireAdmin` |
| 同上 | `POST /api/v1/contract-clauses/{candidateId}/review`（`contract_clauses.py:93`） | `contract_clause_candidate` + `audit_log` | 决策 `ACCEPT`/`REJECT`；`getAdminOnlyActor` |
| `/admin/document-relations-review`（`DocumentRelationReviewPage.tsx`） | `GET /api/v1/document-relations-review`（`document_relations_review.py:43`） | `document_entity_relation_candidate` | 三态筛选；裸数组、**无分页参数**；`getAdminOnlyActor` |
| 同上 | `POST /api/v1/document-relations-review/extract?catalogId=`（`:56`） | 同上 + `document_entity_relation` | 手动补跑抽取；LLM 不可用 ⇒ 503 |
| 同上 | `POST /api/v1/document-relations-review/{candidateId}/review`（`:73`） | 同上 | 决策体是**布尔** `accept`；`getAdminOnlyActor` |
| （无页面） | `POST /api/v1/documents/{catalogId}/graph/rebuild`（`documents.py:472`） | `contract_clause_candidate` → Neo4j | **admin-only**；REGRAPH 幂等重放 |
| 作业指导书复核（第三套） | `GET/POST /api/v1/documents/{catalogId}/workbook-review/...`（`workbook_review.py:59-133`） | `workbook_issue` 等四表 | 写面 `requireAdmin`；与本文两条流水线独立 |

## 业务逻辑

### 流水线 A：合同条款复核

#### 复核对象：一次 LLM 抽取出的一个条款候选

表 `contract_clause_candidate`（ORM `ContractClauseCandidate`，`contract_clause_models.py:78-188`，
迁移 0192）。一行 = 一个条款候选，关键字段：

| 字段 | 含义 |
|---|---|
| `catalog_id` / `version_id` | 归属；两条 FK 均 `ondelete="RESTRICT"`（`:107-118`） |
| `status` | 五态（见下）；默认 `'CANDIDATE'` |
| `clause_no` / `clause_type` / `title` / `content` | 条款内容；`clause_no` **可空** |
| `amount` / `effective_date` / `counterparty` / `contract_no` | 业务字段 |
| `page_number` / `block_ids` | 锚点（`block_ids` 是 JSONB 数组） |
| `confidence` | `[0,1]`，CHECK（`:53-55`） |
| `llm_model` | 抽取模型标识 |
| `evidence_refs` | JSONB 数组，**非空 CHECK**（`:50-52`） |
| `extracted_by` / `reviewed_by` / `reviewed_time` | 四眼输入与结论 |
| `content_hash` | 幂等唯一键成员 |

**唯一索引** `uq_contract_clause_candidate_scope` = `(version_id, COALESCE(clause_no,''), content_hash)`
（`:87-93`）。⚠️ `COALESCE` **不可省**：`clause_no` 可空，PG 的 UNIQUE 把 NULL 当互不相等 ⇒
直建唯一索引等于没建（与 `uq_discovery_profile_scope` 同款坑）。

**产生方式**：纯 LLM 抽取（`contract_clause_service.extractContractClauses`，`:233-305`），
前置守卫顺序 NOT_CONTRACT → AI_CONTEXT_DISABLED → NOT_PUBLISHED → NO_PARSE_RUN → ALREADY_EXTRACTED。
**先记账再解析**（`:285-296`）：先落 Token 计量，再解析 LLM 响应。

抽取期就定下的状态（`contract_clause_prompt.py`）：
- `confidence < 0.6` ⇒ **NEEDS_EVIDENCE**（`:44,329-336`）；
- 所引块**全无页码**（DOCX/XLSX）⇒ 强制 **NEEDS_EVIDENCE** + `pageNumber=NULL`
  （`:252-256`）——控制器裁决：**缺页不是幻觉**；
- 锚点硬校验：`blockIds` 非空且 ⊆ 输入块集合，否则该条**整条丢弃**（`:305-327`）；
- 条款类型词表 `{obligation, penalty, payment, date, other}`，非法类型整条丢弃（`:42,226-227`）。

触发点：worker 发布成功后（`document_worker.py:646-656`）、reindex 服务
（`document_reindex_service.py:130-133`）。**失败被守卫吞成 warning，绝不阻塞发布**
（`contract_clause_service.py:576-599`）。

#### 结论状态机：五态 + 两值决策词表（两套，别混）

| 词表 | 取值 | 位置 |
|---|---|---|
| 候选状态（表列 CHECK） | `CANDIDATE` / `NEEDS_EVIDENCE` / `ACCEPTED` / `REJECTED` / `MERGED` | `contract_clause_models.py:40-44`；CHECK 字面量 `:47-49`；API 侧 `Literal` 重复定义 `contract_clauses.py:39-41` |
| **复核决策**（请求体） | `ACCEPT` / `REJECT` | `contract_clause_schemas.py:63`；服务端再定义一份 `contract_clause_service.py:127-128` |

**合法迁移**（`_assertDecidable`，`contract_clause_service.py:628-634`）：

```
ACCEPTED + ACCEPT            → 允许（"幂等重发布"）
CANDIDATE / NEEDS_EVIDENCE + 任意决策 → 允许
REJECTED / MERGED + 任意决策 → ConflictError → 409
ACCEPTED + REJECT            → ConflictError → 409
```

🔺 **终态不可逆**：`ACCEPTED → REJECTED` 与 `REJECTED → ACCEPTED` **都不可能**（409）。
⚠️ **四眼检查早于终态检查**（`:740-741`）⇒ 抽取人重试一条已终态项，**先撞 422**（四眼同 actor）
而不是 409 —— 错误码语义会误导调用方。

🔺 **`MERGED` 是死状态**：全仓只有常量、CHECK、API `Literal`、前端类型出现，
**没有任何代码写入它**（`contract_clause_models.py:44,48`；`contract_clauses.py:40`）。
但仪表盘把它算进「已复核」与验收率分母（`ops_dashboard_sql.py:229`）。

#### 落库：审计进通用 audit_log，图写 fail-closed

`reviewContractClauseCandidate`（`contract_clause_service.py:722-775`）的执行序：

1. **定位 + 行锁**：`SELECT ... FOR UPDATE`（`:730-736`）⇒ 并发复核被串行化，胜负由
   **先拿到锁者**决定（非「最后写入者胜」）。
2. **四眼**：`_assertFourEyes`（`:620-625`）——`extracted_by` 缺失 ⇒ 422（NULL 会让 SQL 比较失效）；
   `extracted_by == reviewerId` ⇒ 422。
3. **终态判定**（`_assertDecidable`）。
4. **审计先写**（`:752-765`）：`entity_type="CONTRACT_CLAUSE_CANDIDATE"`，
   action ACCEPT→`"APPROVE"`、REJECT→`"REJECT"`（`:131-134`）；
   `before={"status": 旧状态}`、`after={"status": 新状态, "reviewedBy", "decisionNote"}`；
   `actor_departments` 来自 `admin.departments`（`contract_clauses.py:109`）——
   **部门只进审计，不用于授权**。
5. **改状态**：写 `status` / `reviewed_by` / `reviewed_time`。
6. **ACCEPT ⇒ 先写图**（`_publishCandidate`，`:637-661`）：Neo4j `Contract` 锚点节点 → `Fact` 节点
   → `EVIDENCED_BY` 证据边（`contract_graph_service.py:180-255`）。
   **图写失败 ⇒ `session.rollback()`，DB 保持未决策**（fail-closed）。
7. **commit**（`_commitReviewOrCompensate`，`:705-720`）：失败 ⇒ rollback + **精确补偿**。

⚠️ **备注不进候选表**：`note` 只进审计（`contract_clause_schemas.py:59`
「`note` 仅入审计（候选表无备注列）」）。⚠️ **拒绝不要求理由**（`note` 可选）
⇒ `audit_log.after_json.decisionNote` 可能为 `null`。

🔺 **补偿是精确的**：只撤「本次新增」的证据边/事实，**预存在的兄弟证据一律保留**
（`:660-687`；注释明说「不按 `wasPreExisting=False` 无条件删事实」——写前探测与 commit 之间，
另一份文档可能已给同一事实加上兄弟证据并提交）。

🔺 **审计与业务同事务，不单独 commit**（`audit_service.py:105-107`）。
⚠️ **进程被 kill 的窗口无补偿**：图已写、DB 未 commit ⇒ 图里残留未 ACCEPTED 的事实
（代码注释承认此风险形态，`:142` 的 `MSG_COMPENSATION_FAILED`）。

#### 权限：强制四眼

- 列表 GET：`requireAdmin`（`contract_clauses.py:63`）⇒ 非 admin **403**。
- 复核 POST：`getAdminOnlyActor`（`:98`）⇒ 非 admin **403**。
- **部门作用域：无**。部门只进审计。
- 🔺 **强制四眼**：`reviewed_by != extracted_by`，服务层拒绝（`:620-625`）。
  由于 worker 抽取时 `extracted_by` = 文档版本 `created_by` 或 `"system:document-worker"`
  （`:332-343`）⇒ **上传/换版该文档的人不能复核它的条款**。

#### 撤回 / 修订路径：**没有**

全仓在 `contract_clauses.py` / `contract_clause_service.py` / `contract_graph_service.py` /
`contract_regraph_service.py` 中 grep `reopen|revise|withdraw|undo|revoke|revert` **零命中**。

🔺 **图侧写入不可逆**：`removeFactFromGraph` / `removeFactEvidenceFromGraph` /
`removeFactIfNoEvidenceFromGraph` **只被补偿路径使用**（`:672,683`；全仓无其它调用点）
⇒ **没有 API 能把一条 ACCEPTED 条款从图里摘掉**。唯一的管理动作是
`POST /api/v1/documents/{catalogId}/graph/rebuild`（`documents.py:472-506`），
它只是**按当前发布版本的 ACCEPTED 候选重放**（`contract_regraph_service.py:77-116`），
**只增不减**。

⚠️ 文档删除会连带删候选行（`document_service.py:652-656`），但图里的 Fact 节点是否随之清理，
**未验证**（`contract_graph_service.py:263-270` 注释只说「Contract 节点是文档级锚点，
不在此回滚（删文档清理负责）」）。

### 流水线 B：文档关联复核

#### 复核对象：一条「文档 ↔ 本体对象」的关联候选

表 `document_entity_relation_candidate`（`document_pipeline_models.py:877-916`）。
**生效表是另一张** `document_entity_relation`（与候选表同构但独立，候选**不参与检索定位**）。

字段：`document_id`（业务编号字符串）/ `entity_type` / `entity_key` / `relation_type`（默认 `"OTHER"`）/
`confidence` / `reason`（可空）/ `status`（默认 `"PENDING"`）/ `extracted_by` / `reviewed_by` /
`reviewed_time`。

🔺 **部分唯一索引与去重口径不一致**（`document_pipeline_models.py:887-892`）：
索引 `uq_doc_rel_candidate_pending` = `(document_id, entity_type, entity_key)`
**不含 `relation_type`**，且只覆盖 `status='PENDING'`；
而抽取去重与复核查重**都含 `relation_type`**（`document_relation_extraction_service.py:428-456,760-769`）
⇒ 同一 (doc, entity) 的**第二种 relation_type** 不在 `existing` 里 → 走 `_writePendingCandidate`
→ 撞部分唯一索引 → `IntegrityError` 被吞成 `return False`（`:549-568`）
⇒ **该关系被静默丢弃**（计入 `skipped`，不报错）。

#### 产生方式：LLM 抽取 + 置信度分流

`extractAndRouteRelations`（`document_relation_extraction_service.py:571-668`）：

- 🔺 **阈值 `AUTO_RELATION_THRESHOLD = 0.85`**（`document_relation_extraction_prompt.py:21`）：
  - `confidence ≥ 0.85` ⇒ **直接写生效关联 `document_entity_relation`**，
    **根本不进复核队列**（`:639-652`）；
  - `confidence < 0.85` ⇒ 写 PENDING 候选（`:654-667`、`:538-568`）。
- **白名单纪律**：`entityKey` 必须命中本体类名/指标名/`类名.属性名` 或其别名，
  别名**映射回规范名**；不在白名单的整条丢弃（`:134-149,626-634`）。
- 触发点：worker 发布后（`document_worker.py:658-664`，`extractedBy="document-worker"`）
  与手动端点 `POST /extract`（`document_relations_review.py:56-70`，`extractedBy=_admin.userId`）。
- 总开关 `DOCUMENT_RELATION_EXTRACT_ENABLED`（system_config），**缺失 ⇒ 开**
  （`:86,179-188`）。

#### 结论状态机：三态 + 布尔决策（与流水线 A 不同）

| 词表 | 取值 | 位置 |
|---|---|---|
| 候选状态 | `PENDING` / `ACCEPTED` / `REJECTED` | `document_relation_extraction_service.py:97-104`；CHECK `document_pipeline_models.py:30`；API `Literal` `document_relations_review.py:40` |
| **复核决策** | **布尔** `accept: bool`（true=转正，false=否决） | `domain/schemas.py:3510-3512` |

⚠️ **两条流水线不是同一个枚举**：共有字面量只有 `ACCEPTED`/`REJECTED`；A 多
`CANDIDATE`/`NEEDS_EVIDENCE`/`MERGED`，B 多 `PENDING`；决策载荷一个是字符串枚举，一个是布尔。

**合法迁移**：`status != PENDING` ⇒ **409**（`document_relation_extraction_service.py:727-730`）；
CAS `rowcount != 1` 再抛一次 409（`:749-753`）。⇒ **终态同样不可逆**。

#### 落库：CAS 是唯一裁决点，**但完全没有审计**

`reviewRelationCandidate`（`document_relation_extraction_service.py:704-789`）：

1. 无锁读候选 ⇒ 不存在 ⇒ 404；`status != PENDING` ⇒ 409。
2. **条件 UPDATE**（`WHERE id=? AND status='PENDING'`）⇒ `rowcount != 1` ⇒ rollback + 409
   ⇒ **唯一裁决点**，避免「关联已写、状态却没抢到」的脏写。
3. `accept=True` ⇒ 查生效关联是否已存在；不存在则 `DocumentService().createRelation(...)`
   （自带 commit，会一并提交 CAS）；**并发下已存在 ⇒ `ConflictError` 被吞成幂等接受**（`:781-785`）。
4. `accept=False` ⇒ 只置 REJECTED，**不写生效关联**。

🔺 **完全没有审计**：`document_relation_extraction_service.py` 全文无 `audit` 调用
（全仓 grep 无命中）⇒ **复核决策不留痕**。这是 A/B 最刺眼的差异。

🔺 **无备注字段**：`CandidateReviewRequest` 只有 `accept`（`domain/schemas.py:3510-3512`）。

#### 权限：非 admin 不能复核，但**没有四眼**

- 列表 GET / 复核 POST / 手动抽取：全部 `getAdminOnlyActor` ⇒ 非 admin **403**。
- **部门作用域：无**，B 连部门都不写。
- 🔺 **没有四眼**：全仓无 `extracted_by` 与 `reviewerId` 的比较
  （`document_relation_extraction_service.py:704-789`）⇒ 触发 `POST /extract` 的 admin
  （`extractedBy=_admin.userId`）**可以复核自己刚触发的候选**；
  worker 路径 `extracted_by="document-worker"` 时任何 admin 都能审。

#### 撤回 / 修订路径：**没有，但生效关联可以事后删**

- 🔺 **候选表没有 reopen/revise 端点**（与 A 同样零命中）。
- ⚠️ **ACCEPT 写出的 `document_entity_relation` 行可以事后删**：
  `DELETE /api/v1/documents/relations/{relationId}`（`documents.py:863-870`）——
  但该端点**只要求登录**（`getCurrentUser`），非 admin 也可调；**且删除不会把候选行改回 PENDING**
  ⇒ **候选表与生效表可以漂移**（候选仍显示 ACCEPTED，关联已不存在）。删除亦不写审计。

#### 🔺 REJECTED 的候选会被重新排队

抽取的 `existing` 集合只含「生效关联 + PENDING 候选」（`:441-456`），**不含 REJECTED**；
而部分唯一索引也不覆盖 REJECTED 行 ⇒ 重新抽取会为同一键**新建一条 PENDING**。
而 worker **每次发布后都会重跑抽取**（`document_worker.py:658-664`）
⇒ **人工拒绝过的项可能在下次发布后重新出现在待复核队列**。
（与流水线 A 的 `ALREADY_EXTRACTED` 守卫形成鲜明对比：A 的幂等守卫只看「同版本有没有候选行」，
不看状态 ⇒ REJECTED 的版本**不会重新抽取**，除非换版本。）

### 两条流水线的对照表

| 维度 | A 合同条款 | B 文档关联 |
|---|---|---|
| 候选表 | `contract_clause_candidate` | `document_entity_relation_candidate` |
| 状态枚举 | 五态（含 `NEEDS_EVIDENCE`/`MERGED`） | 三态（`PENDING`/`ACCEPTED`/`REJECTED`） |
| 决策载荷 | `decision: "ACCEPT"|"REJECT"` | `accept: bool` |
| 进复核队列的条件 | 全部进队列 | **confidence < 0.85 才进**；≥0.85 直接生效 |
| 抽取幂等守卫 | 同版本有任意候选行 ⇒ ALREADY_EXTRACTED | 无「已抽过」守卫（靠集合去重 + 唯一索引） |
| 四眼 | **强制**（`reviewed_by != extracted_by`） | **无** |
| 备注 | 有（只进审计） | **无** |
| 审计 | 有（`audit_log`，APPROVE/REJECT） | **完全没有** |
| 并发控制 | 悲观行锁 `FOR UPDATE` | 乐观 CAS（条件 UPDATE） |
| ACCEPT 副作用 | 写 Neo4j（Fact + EVIDENCED_BY 边） | 写 `document_entity_relation` 行 |
| 副作用可逆性 | 不可逆（无摘除 API） | 生效关联可删（但候选不改回 ⇒ 漂移） |
| 列表分页 | 服务端分页（`{rows,total}` 信封） | **无分页参数**，服务端硬上限 200 条，前端客户端分页 |
| 决策冲突码 | 409（终态）/ 422（四眼） | 409（终态 / CAS 失败） |

### 前端行为

**ContractClauseReviewPage.tsx**（路由 `App.tsx:208`）：

- 服务端分页（`useTablePagination({ serverTotal: total })`，`:100-102`），后端信封 `{rows,total}`
  （`:107-110`）；默认 `limit=20`（`api/contractClauses.ts:36`），后端上限 200。
- 状态筛选 Select，选项 = 五态顺序（`:43-49,277-288`）。
- 列：`clauseNo` / `title` / `clauseType` / `pageNumber`（null 显示 `—`）/ `confidence`
  （两位小数，null 显示 `—`）/ `status` Tag / `reviewedBy` / **打开原文**。
- **打开原文直调 `/source?versionId=`**（`fetchDocumentSource(evidenceRefs[0].documentId ?? catalogId,
  "inline", versionId)`，`:129-151`）⇒ **必须直调 `/source?versionId=`**（`:9-11`）。
  ⚠️ **V34 校正（2026-12-20 D10）**：前端注释里「`/preview` 的 302 会丢参数」这个**理由已过时**
  ——后端 302 早已保留 `versionId`（`documents.py:325-330`，集成测试
  `test_preview_pdf_redirect_preserves_version_id` 钉住）。直调 `/source` 的做法本身仍然正确
  （少一跳、避免 query 语义再漂移），但不要再按「302 会丢参」去理解它。
- 操作按钮**仅 admin 渲染**（非 admin 连按钮都不渲染，`:236-258`）。
- 决策弹窗：AntD Modal + `Input.TextArea` 备注，**备注可空**（`:96,325-330`），
  提交体 `note: note.trim() || null`（`:167-170`）。
- 🔺 **无批量操作**，一次一条。
- 🔺 **对终态行仍渲染「接受/拒绝」按钮**（`:242-255` 不看 `row.status`）⇒ 点已复核的行必得 409。
  （流水线 B 只对 `status === "PENDING"` 的行渲染按钮，`:170` —— 两页不一致。）

**DocumentRelationReviewPage.tsx**（路由 `App.tsx:210-213`）：

- 裸数组 ⇒ **客户端分页**（`useTablePagination()` 无 `serverTotal`，`:72`）；默认筛选 `PENDING`。
- 列：`documentId` / `entityType` / `entityKey`（ellipsis）/ `relationType` / `confidence`
  （Tag，≥0.85 绿 / <0.85 橙，`:31-32,139-143`）/ `reason` / `status`。
- 仅 admin；**且仅 PENDING 行渲染按钮**，其余显示 `—`（`:165-193`）。
- 逐行 loading（被操作行 id 记入 `reviewingId`）。
- **无备注输入框**（请求体只有 `accept`），**无批量操作**。

## 架构与数据流

```
流水线 A（合同条款）
Worker 发布成功 ──► runContractClauseExtractionGuarded（失败只 warning）
   └─ extractContractClauses
       ├─ 守卫：NOT_CONTRACT / AI_CONTEXT_DISABLED / NOT_PUBLISHED / NO_PARSE_RUN / ALREADY_EXTRACTED
       ├─ LLM 调用（先记 Token 再解析）
       ├─ 锚点校验（blockIds ⊆ 输入块；全无页码 ⇒ 强制 NEEDS_EVIDENCE）
       └─ INSERT contract_clause_candidate（status ∈ {CANDIDATE, NEEDS_EVIDENCE}）
            │                                    五态 CHECK + evidence_refs 非空 CHECK
            ▼
POST /contract-clauses/{id}/review（getAdminOnlyActor）
   └─ reviewContractClauseCandidate
       ├─ SELECT ... FOR UPDATE
       ├─ _assertFourEyes（422）
       ├─ _assertDecidable（409）
       ├─ audit_log.record（APPROVE / REJECT）   ← 先写
       ├─ status/reviewed_by/reviewed_time
       ├─ [ACCEPT] publishFactToGraph（Neo4j）    ← fail-closed：失败 ⇒ rollback
       └─ commit（失败 ⇒ rollback + 精确补偿本次新增的事实/证据边）

流水线 B（文档关联）
Worker 发布成功 / POST /extract
   └─ extractAndRouteRelations
       ├─ 白名单映射（别名 → 规范名）+ existing 集合（生效关联 + PENDING 候选）
       ├─ LLM 抽取（≤20 块、每块 ≤600 字符）
       └─ 逐条路由
            ├─ confidence ≥ 0.85 ⇒ _writeAutoRelation → document_entity_relation（直接生效）
            └─ confidence < 0.85 ⇒ _writePendingCandidate → document_entity_relation_candidate(PENDING)
                                    └─ 撞 uq_doc_rel_candidate_pending ⇒ IntegrityError ⇒ return False ⇒ skipped
   ▼
POST /document-relations-review/{id}/review（getAdminOnlyActor）
   └─ reviewRelationCandidate
       ├─ 无锁读（PENDING 校验 ⇒ 409）
       ├─ 条件 UPDATE ... WHERE status='PENDING'（rowcount≠1 ⇒ 409）  ← 唯一裁决点
       ├─ [accept] 查重 + createRelation（ConflictError ⇒ 幂等接受）
       └─ commit（无审计）

管理动作：POST /documents/{catalogId}/graph/rebuild（admin）
   └─ rebuildDocumentFacts：按当前发布版本的 ACCEPTED 候选重放 publishFactToGraph（幂等、只增不减）
```

## 接口契约

### 端点明细

**A. `GET /api/v1/contract-clauses`**（`contract_clauses.py:53-90`）

- 依赖：`requireAdmin` + `getDb`。
- Query：`status`（`Literal` 五态，非枚举值 ⇒ **422**，不静默返回空页）、`catalogId`（≥1）、
  `versionId`（≥1）、`limit`（1..200）、`offset`（≥0）。
- Response：`ContractClauseCandidatePage {rows, total}`（`contract_clause_schemas.py:51-55`）。
- 副作用：响应头 `Cache-Control: no-store`（候选是未确认结论，不进浏览器与代理缓存）。

**A. `POST /api/v1/contract-clauses/{candidateId}/review`**（`:93-111`）

- 依赖：`getAdminOnlyActor` + `getDb`；`candidateId: int ≥ 1`。
- Body：`ContractClauseReviewRequest` = `{decision: "ACCEPT"|"REJECT", note?: string ≤ 2000}`，
  `extra="forbid"`（`contract_clause_schemas.py:58-64`；上限常量 `:16`）。
- Response：`ContractClauseCandidateRead`。
- 错误：404 候选不存在；422 非法决策 / 四眼违规 / 备注超长；409 终态。

**B. `GET /api/v1/document-relations-review`**（`document_relations_review.py:43-53`）

- 依赖：`getAdminOnlyActor` + `getDb`；Query：`status`（`Literal` 三态），省略 = 全量。
- Response：**裸数组** `list[DocEntityRelationCandidateRead]`。
- ⚠️ **无分页参数**；服务端硬上限 200 条（`MAX_CANDIDATE_LIST_LIMIT`，`:93`），按 `id desc`（`:697`）。

**B. `POST /api/v1/document-relations-review/extract?catalogId=`**（`:56-70`）

- 依赖：`getAdminOnlyActor` + `getSessionFactoryDep`。
- Response：`{auto, pending, skipped}`（`document_relation_extraction_service.py:668`）。
- 错误：404 目录不存在；503 LLM 不可用（`LLMUnavailableError`）；422 回复不合法。

**B. `POST /api/v1/document-relations-review/{candidateId}/review`**（`:73-87`）

- 依赖：`getAdminOnlyActor` + `getDb`；Body：`CandidateReviewRequest {accept: bool}`。
- Response：`DocEntityRelationCandidateRead`。
- 错误：404；409（终态 / CAS 失败）。

**REGRAPH `POST /api/v1/documents/{catalogId}/graph/rebuild`**（`documents.py:472-506`）

- 依赖：`requireAdmin`；ACL 同 `/source`（`_resolveDocument` 密级闸 ⇒ 403/404）。
- **Neo4j 不可达 ⇒ 503，且不写任何图**（预检在任何写之前）。
- 只重建该文档当前发布版本的 ACCEPTED 候选，不动其它文档/本体图/业务实体图；
  单条失败由服务层跳过并计入 `skipped`，其余继续。

### 错误码

| 情形 | A 合同条款 | B 文档关联 |
|---|---|---|
| 非 admin | 403 | 403 |
| 候选不存在 | 404 | 404 |
| 终态再决策 | 409 | 409 |
| 并发抢不到 | （行锁串行化，不会并发失败） | 409（CAS rowcount≠1） |
| 四眼违规 | **422** | —（无此检查） |
| LLM 不可用 | —（抽取在 worker 内，失败只 warning） | 503（手动 extract） |
| 非法枚举值 | 422（`Literal`） | 422（`Literal`） |

### 幂等

- A：**无显式幂等键**。但 `ACCEPTED + ACCEPT` 被显式放行（`:631-632`）⇒ **重放 POST 会
  ① 再写一条 `audit_log`（APPROVE）② 再跑一遍图写（图侧 upsert/MERGE，幂等）
  ③ 覆盖 `reviewed_by/reviewed_time`** ⇒ **审计出现多条 APPROVE，图无副作用**。
- B：**CAS 天然幂等**：重复提交第二次 `rowcount=0` ⇒ 409；ACCEPT 时关联已存在 ⇒ 幂等接受。

## 规则与约束

### 硬约束

1. **只 ACCEPTED 入图**（批 4a 红线）——REJECTED 永不入图。
2. **锚点幻觉拒绝**：`blockIds` 非空 ⊆ 输入块集合；有页码块要求 `pageNumber` 命中；
   **全无页码块 ⇒ `pageNumber=NULL` + 强制 NEEDS_EVIDENCE**（缺页不是幻觉）。
3. **证据非空**：`evidence_refs` 非空是 DB CHECK（`contract_clause_models.py:50-52`）。
4. **四眼**（仅 A）：`reviewed_by != extracted_by`。
5. **图写 fail-closed**：图写失败 ⇒ rollback ⇒ 状态保持未决策。
6. **REGRAPH 幂等**：复用批 5a 的 `publishFactToGraph` ⇒ MERGE 命中、计数不增。
7. **抽取失败不阻塞管线**（worker 内守卫吞成 warning）。
8. **删除序**：删文档连带删候选行（`document_service.py:652-656`，按 `catalog_id` 删最稳——
   两把 FK 都是 RESTRICT 且 `catalog.id` 直接可得）。

### 阈值与开关

| 项 | 值 | 位置 |
|---|---|---|
| 条款抽取低置信阈值 | `confidence < 0.6` ⇒ NEEDS_EVIDENCE | `contract_clause_prompt.py:44` |
| 关联自动生效阈值 | `AUTO_RELATION_THRESHOLD = 0.85` | `document_relation_extraction_prompt.py:21` |
| 关联抽取总开关 | `DOCUMENT_RELATION_EXTRACT_ENABLED`（缺失 ⇒ 开） | `document_relation_extraction_service.py:86` |
| 抽取块数 / 块长上限 | ≤20 块、每块 ≤600 字符 | `document_relation_extraction_service.py:109-110` |
| 冲突候选上限（wiki 对照） | ≤5 | （见 [[wiki-management]]） |

### 已知缺口

- 🔺 **两条流水线都没有撤回/修订路径**；A 的图副作用不可逆（无摘除 API）。
- 🔺 **B 完全无审计** ⇒ 复核决策不留痕。
- 🔺 **B 无四眼** ⇒ 可自审自批。
- 🔺 **B 的 REJECTED 候选会被 worker 下次发布后的重抽取重新排队**。
- 🔺 **B 的部分唯一索引不含 `relation_type`** ⇒ 第二种关系类型被静默丢弃。
- 🔺 **A 的 `MERGED` 是死状态**，但计入仪表盘验收率分母（`ops_dashboard_sql.py:229`）。
  ⚠️ 仪表盘 `ratio()` 分母为 0 ⇒ 返回 `None` 而非 0.0（`ops_dashboard_service.py:96-100`），
  **不存在除零异常**。
- 🔺 **A 的四眼检查早于终态检查** ⇒ 错误码误导（422 vs 409）。
- 🔺 **A 重复 ACCEPT 会重复写审计**。
- ⚠️ **A 的列表默认含终态**（不带 `status` 返回全部五态）⇒ 页面上 ACCEPTED/REJECTED 与待复核混排；
  且**前端对终态行仍显示按钮** ⇒ 点已复核的行必得 409。
- ⚠️ **B 的列表无分页**：服务端硬上限 200 + 客户端分页 ⇒ **超过 200 条的候选在页面上不可见**，
  且排序 `id desc` ⇒ 旧的被淹掉。
- ⚠️ **A 的删除幂等守卫只看「有没有候选行」**：一次抽取若全部候选被锚点校验丢弃（`extracted=0`），
  同版本重跑**会再次调 LLM 并计费**（注释 `contract_clause_service.py:24-26`）。
- ⚠️ **A 的失败补偿有窗口**：进程被 kill（图已写、DB 未 commit）⇒ 图里残留未 ACCEPTED 的事实。
- ⚠️ **生效关联的 DELETE 只要求登录**（非 admin 也可写），且删除不写审计、不改回候选状态 ⇒ 漂移。

### P1-05（V1.4 · 本体数据知识融合）对本页的更新

变更档案：`Harness/changes/2026-12-17-v14-p105/`（分支 `feat/v14-p1-05`）。

**关键结论：两条审核路径都约束运行态，但「关系记录存在」**不能**当作「已批准」。**

- **都约束运行态**：B 的非批准态候选**不写** `document_entity_relation`
  ⇒ 运行态（`knowledge/relation_access.resolveEffectiveRelations` →
  `document_search` 的 `entityKeys` 过滤与 `related_entities` 回填）读不到；
  A 的非 ACCEPTED 候选**不产生** Fact 节点与证据边，REGRAPH 也只重放 ACCEPTED。
- **但存在性 ≠ 已批准**：`document_entity_relation` **无来源列**
  ⇒ **人工维护 / 高置信自动转正（≥0.85）/ 复核 ACCEPT** 三条写入口产出的行
  **逐字相同** ⇒ 盘点只能反推出「复核过」，其余是「来源不可证」桶。
  新增 `knowledge/relation_inventory.py` 给出「来源可证 / 来源不可证」两桶
  ⇒ **不把存在性说成已批准**。
- **第三面**：`ontology-discovery` 的发现提案**结构上不可能产生文档关联**
  （载荷是语义清单，无「文档 × 实体 × 关系类型」三元组）⇒ 不属「关联审核路径」。

**本包落地的最小修改**

| 面 | 改动 | 位置 |
|---|---|---|
| 统一服务端状态检查 | `createRelation` 增守卫：同三元组仍有**未决（PENDING）**候选 ⇒ **409**（此前人工维护入口可绕过复核 ⇒ 未审项对普通查询生效）。**只挡 PENDING、不挡 REJECTED**（拒绝本身不写生效表；且被拒三元组可重新抽取进队 ⇒ 一并挡死会造成死胡同） | `document_service.py::createRelation` + `knowledge/relation_access.py::assertNoPendingCandidate` |
| 清理补漏 | `deleteDocument` **连带清** `document_entity_relation_candidate`（该表无 FK ⇒ 此前删文档后候选成孤儿，复核通过会为**已删文档**写出生效关联） | `document_service.py::deleteDocument` |
| 授权关联查询 | `GET /api/v1/documents/relations` 改为按调用方权限收窄（对象权限 ∩ 文档权限，**过滤先于分页** ⇒ 受限用户既看不到隐藏名称、也看不到隐藏**数量**） | `api/v1/documents.py` + `knowledge/relation_access.py` |
| 关联摘要收窄 | `related_entities` 回填改走统一生效口径 + 可见业务对象码收窄（此前会把**无权看的对象码**回填进 LLM 上下文） | `knowledge/document_search.py` |
| 图投影对账 | 新增**增量**对账与补偿（补缺失边 / **只撤边**保留节点；**禁止**全量清库重建；重放由 PG 推导 ⇒ 迟到事件**不复活**已撤销边） | `knowledge/relation_reconcile.py` + `neo4j_client.deleteBusinessRelation` |
| C3 影响分析 | 新增：对象/字段 → 指标 / KPI / 文档 / 催交清单 / 应用；逐条路径 + 依赖修订集合 + 完整性（**已验证零影响 / 权限裁剪 / 来源未知 / 超时** 四态严格区分）+ 重验凭据 | `knowledge/relation_impact.py` |
| 安全复审修复（2026-12-19） | **H1/H2/M1/M2/M3/M4/M5/L1/L2/L3** 全部最小修复并补回归：实体类型改写**查 `business_object` 注册表**（不写死枚举）；单条读 + 建/改/删写面 + 目标下拉统一按口径收窄（不可见 ⇒ 404/422）；未知密级 fail-closed；授权列表/计数过滤下推 SQL 且计数独立 `count()`；`PendingCandidateConflict` 不被吞（复核 409 且事务回滚）；图补偿同步 Neo4j 调用走 `asyncio.to_thread`；C3 `visitedNodes` 按节点集合去重隐藏项；409 文案去内部 id；导出产物 0600 | `relation_access.py`、`document_search.py`、`relation_inventory.py`、`relation_impact.py`、`relation_reconcile.py`、`document_service.py`、`document_relation_extraction_service.py`、`api/v1/documents.py`、`scripts/p105_relation_report.py` |

**仍未解决（已登记）**

- 🔺 **关系表仍缺 `version_id` / 修订 / `origin` / 有效期 / 撤销原因 / 组织维度**
  ⇒ 「审核后换版不自动作用于新片段」不可判定；「同号异组织」在关系层**不可分辨**
  （与 R-A01-01 同源）。迁移草案见变更档案 design §4.1（责任线 D02/D03）。
- 🔺 **B 的审计零行**与**无撤销 API** 未动（V37 未批准 ⇒ 不代签、不擅自实现）。
- 🔺 **图投影无 outbox** ⇒ 本包只补了「对账 + 增量补偿」，**自动**补偿仍缺。
- 🔺 **催交清单依赖是「登记夹具」**（非 schema 推导）⇒ C3 完整性上限 `PARTIAL`。

## 相关条目

- [[document-center]] — 文档中心管理面（REGRAPH 端点、块级复核、原文打开的 `/source` 直调约束）
- [[document-pipeline]] — 文档管线（候选抽取由 worker 发布链触发；`published_version_id` 指针语义）
- [[wiki-management]] — 企业 Wiki 管理面（第三套复核：冲突处置 + 建议采纳，状态机与本条完全不同）
- [[ontology-discovery]] — 本体发现（关联抽取的白名单词表与规范名映射来源）
- [[data-permission]] — 数据权限（密级闸与 admin 门；`visible_roles` 等可见角色语义）
- [[audit-log-system]] — 审计契约（A 写 `audit_log` 的 APPROVE/REJECT；B 完全不写）
- [[business-domain]] — 业务域（关联抽取的 `entity_type` 词表与业务对象码）
- [[metric-pipeline]] — 指标链路（关联可指向本体指标）
- [变更 SSOT：批 4a 图谱试点](../changes/2026-12-05-batch4a-graph-pilot/summary.md)
