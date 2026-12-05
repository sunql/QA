# 批 4a：图谱试点（供应商—合同—条款）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 合同条款的「LLM 抽取 → 人工复核 → 发布入图 → 关系追溯到页和条款」闭环试点，含既有删除语义缺陷修复与本体合同/条款类种子。

**Architecture:** 新表 `contract_clause_candidate`（迁移 0192，候选五态 + evidence_refs 非空 + 四眼 + 锚点字段）；`contract_clause_service`（抽取编排 + 复核）；`contract_graph_service`（发布入图：Clause 节点带 versionId/pageNumber/blockIds 属性 + HAS_CLAUSE 边）；本体种子（Contract/Clause 类，纯数据）；`deleteDocument` 补清 document_entity_relation + Neo4j 孤儿。

**Tech Stack:** FastAPI + SQLAlchemy 2 async + Alembic + 真实 PG；Neo4j（bolt）；LLM service（既有，记录 token）；React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-12-05-batch4a-graph-pilot-design.md`
**缺口分析:** `docs/superpowers/specs/2026-12-05-delivery4-graph-multimodal-gap-analysis.md`

## Global Constraints

- **试点限 CONTRACT 文档类型**：非合同文档不抽取（文档类型判定用 `document_catalog.document_type == 'CONTRACT'`，枚举 `DocumentType.CONTRACT`）
- **抽取不阻塞管线**：LLM 失败/超时/无候选 ⇒ 记 warning，文档管线照常成功（批 0 语义）
- **锚点必须可验证**：LLM 输出的 pageNumber/blockIds 必须存在于抽取输入的块集合（幻觉锚点拒绝 ⇒ 候选落 `NEEDS_EVIDENCE` 或直接丢弃，**不入图**）
- **证据非空**：候选必须有 evidence_refs（引用当时版本的证据）——照 G3/G4 的 `ck_discovery_candidate_evidence_nonempty` 模式
- **四眼**：复核人 ≠ 抽取触发人（G3/G4 的 DiscoveryReview 模式）
- **只有 ACCEPTED 入图**：REJECTED/NEEDS_EVIDENCE 永不入 Neo4j
- **追溯终点在图内**：Clause 节点属性直接含 versionId/pageNumber/blockIds（不靠跨库 join）
- **既有删除语义缺陷先修**：删文档 ⇒ 清 `document_entity_relation` 行 + Neo4j 孤儿（Contract key=document_id / SIGNED 边）
- **真实 PG + Neo4j 测试实例**：`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_sdd`、`TEST_NEO4J_URI=bolt://localhost:7688`；**串行单进程**（同库并发 pytest 会 TRUNCATE 撞车）
- 不可变数据；显式错误处理；函数 < 50 行；文件 ≤ 800；`camelCase` 函数 / `UPPER_SNAKE_CASE` 常量 / ORM 字段 snake_case；ruff 只查改动文件
- i18n 双语（前端）；TS strict / 无 `any` / 不用 `.at()`
- LLM 调用走既有 LLM service 并**记录 token 消耗**（仓库红线）
- 基线红不算：catalog 2、test_orm_check_constraints 2 红、菜单 2 红、chat 流式 1 红、alembic check 既有 diff、ruff 既有 import 债

## 文件结构图

```
backend/
  app/domain/contract_clause_models.py      # 新：ORM（候选五态）
  alembic/versions/0192_contract_clause_candidates.py  # 新
  app/services/contract_clause_service.py  # 新：抽取编排 + 复核
  app/services/contract_graph_service.py   # 新：发布入图（Clause 节点/HAS_CLAUSE）
  app/services/document_service.py         # 改：删除语义（关联表 + Neo4j 孤儿）
  app/workers/document_worker.py           # 改：发布链后触发抽取（幂等守卫）
  app/domain/knowledge_schemas.py          # 改：GRAPH sourceRef 回填（桥接）
  app/api/v1/contract_clauses.py          # 新：复核 API（admin）
  backend/scripts/seed_contract_ontology.py  # 新：本体 Contract/Clause 类种子
  backend/app/tests/...                    # 各任务测试
frontend/src/
  pages/ContractClauseReviewPage.tsx       # 新：候选复核面（缩版 DiscoveryReview）
  api/contractClauses.ts                   # 新
  types/contractClause.ts                  # 新
  tests/ContractClauseReview.test.tsx      # 新
```

---

### Task 1: 删除语义修复（既有缺陷先修）

**Files:**
- Modify: `backend/app/services/document_service.py`
- Test: `backend/app/tests/integration/test_delete_document_relations.py`（新建或追加到既有删除测试文件）

**Interfaces:**
- Consumes: `document_entity_relation` 表（无 FK，0164）、Neo4j 业务实体（Contract key=document_id、SIGNED 边）
- Produces: `deleteDocument` 后 —— `document_entity_relation` 该文档行数 0；Neo4j 该文档的 Contract 节点与相关边 0

- [ ] **Step 1: 写失败测试**——(1) 建文档 + `document_entity_relation` 行 → delete → 关联行 0；(2) 建文档 + Neo4j Contract 节点（key=document_id）+ SIGNED 边 → delete → 节点/边 0（或边删除、节点按键删除）；(3) **不误删他人**：另一文档的同类型节点/行不受影响。
- [ ] **Step 2: RED** → **Step 3: 实现**——`deleteDocument` 在既有删除序内补：(a) `delete(DocumentEntityRelation).where(document_id == ...)`；(b) Neo4j 侧按 document_id 反查删除 Contract 节点与 SIGNED 边（**复用既有 `neo4j_client` 的白名单/批量写路径，不新造客户端**）；Neo4j 失败 ⇒ warning 不阻塞 DB 删除（与既有 MinIO 失败语义一致）。
- [ ] **Step 4: GREEN** + 回归 `pytest app/tests/integration/test_document_catalog_api.py -q`（catalog 2 基线红预期内）
- [ ] **Step 5: Commit** `fix(doc-delete): 删文档清理实体关联行与图谱孤儿（既有缺陷）`

---

### Task 2: 本体 Contract/Clause 类种子

**Files:**
- Create: `backend/scripts/seed_contract_ontology.py`
- Test: `backend/app/tests/integration/test_contract_ontology_seed.py`（新建）

**Interfaces:**
- Consumes: `ontology_class`/`ontology_property` 表；`ontology_service.syncOntologyNodes`（写 Neo4j）
- Produces: 幂等种子 —— Contract 类（文档合同）+ Clause 类（合同条款）+ 属性集（clause_no/clause_type/title/content/amount/effective_date/counterparty/page_number）

- [ ] **Step 1: 写失败测试**——种子跑两次 ⇒ 类/属性数不变（幂等）；Clause 类的必需属性齐全；syncOntologyNodes 后 Neo4j 有对应节点（测试实例）。
- [ ] **Step 2: RED** → **Step 3: 实现**——仿既有本体种子脚本形态（找 `backend/scripts/` 下的本体种子先例照抄：INSERT + `ON CONFLICT DO NOTHING` + 计数校验）；**同步 Neo4j 走既有 service**（不自造写路径）。
- [ ] **Step 4: GREEN**
- [ ] **Step 5: Commit** `feat(ontology): 合同/条款本体类与属性种子（纯数据）`

---

### Task 3: 抽取候选域（迁移 0192 + ORM）

**Files:**
- Create: `backend/app/domain/contract_clause_models.py`、`backend/alembic/versions/0192_contract_clause_candidates.py`
- Test: `backend/app/tests/integration/test_contract_clause_migration.py`（新建）

**Interfaces:**
- Produces: ORM `ContractClauseCandidate`（字段见设计「数据模型」节）；迁移 0192（down_revision 指向**实际 head**，先 `alembic heads` 核实）

- [ ] **Step 1: 写失败测试**——表结构（列/CHECK/FK/索引/JSONB）；state CHECK 五值负例；evidence_refs 非空约束（照 G3/G4 的 `ck_..._evidence_nonempty`）；`UNIQUE(version_id, clause_no, content_hash)` 幂等键负例；round-trip。
- [ ] **Step 2: RED** → **Step 3: 实现**（ORM⇄迁移逐字一致；FK RESTRICT 挂 catalog/version；删除序——新表挂在 document_version 上 ⇒ deleteDocument 级联序要含它）
- [ ] **Step 4: GREEN** + `alembic check` 零新 diff
- [ ] **Step 5: Commit** `feat(contract): 抽取候选表 + 迁移 0192（候选五态/证据非空/四眼）`

---

### Task 4: LLM 条款抽取管线

**Files:**
- Create: `backend/app/services/contract_clause_service.py`（抽取编排）、抽取 prompt（放既有 prompt 模块目录）
- Modify: `backend/app/workers/document_worker.py`（发布链后触发，幂等守卫）
- Test: `backend/app/tests/integration/test_contract_clause_extract.py`（新建）

**Interfaces:**
- Consumes: 已发布文档（`published_index_run_id` 非空）+ 该版本的 blocks（经 `document_block` 读）
- Produces: `extractContractClauses(session_factory, *, catalogId) -> dict`（`{extracted, rejected, skipped}`）；候选落表（CANDIDATE/NEEDS_EVIDENCE）

- [ ] **Step 1: 写失败测试**——(1) 非 CONTRACT 文档 ⇒ 不抽取；(2) 同版本重跑 ⇒ 幂等（候选数不变）；(3) **锚点幻觉**：LLM 返回不在输入块集合的 blockIds ⇒ 拒绝（不入表/标 NEEDS_EVIDENCE）；(4) LLM 抛错 ⇒ 管线不失败（记 warning）；(5) 抽取成功 ⇒ 候选含 pageNumber/blockIds/versionId/evidence_refs/llm_model。
- [ ] **Step 2: RED** → **Step 3: 实现**——prompt 要求模型按输入块编号引用；**后端校验锚点存在性**（blockIds ⊆ 输入块集合 ∧ pageNumber 有效）；token 记录走既有 LLM service。
- [ ] **Step 4: GREEN**
- [ ] **Step 5: Commit** `feat(contract): LLM 条款抽取管线（锚点校验/幂等/失败不阻塞）`

---

### Task 5: 复核 API + 发布入图

**Files:**
- Create: `backend/app/services/contract_graph_service.py`、`backend/app/api/v1/contract_clauses.py`
- Modify: `backend/app/main.py` + `backend/app/tests/_testapp.py`（**双注册**）
- Test: `backend/app/tests/integration/test_contract_clause_review.py`（新建）

**Interfaces:**
- Consumes: 候选表；Neo4j 白名单写路径（`neo4j_client` 的 BusinessEntity label + 关系类型先例）
- Produces: `GET /api/v1/contract-clauses`（候选列表，admin）；`POST /api/v1/contract-clauses/{id}/review`（确认/拒绝，四眼）；发布入图 —— Clause 节点（key=`{document_id}:{clause_no or seq}`，属性 documentId/versionId/pageNumber/blockIds/clauseType/amount/date/counterparty）+ `Contract—[HAS_CLAUSE]→Clause`

- [ ] **Step 1: 写失败测试**——(1) 候选列表（admin 可见、非 admin 403）；(2) 确认候选 ⇒ ACCEPTED + **入图**（Neo4j 有 Clause 节点且属性含 versionId/pageNumber/blockIds + HAS_CLAUSE 边）；(3) 拒绝候选 ⇒ REJECTED + **不入图**；(4) 四眼：复核人 = 抽取触发人 ⇒ 拒绝；(5) 幂等发布：重复确认 ⇒ 节点不重复。
- [ ] **Step 2: RED** → **Step 3: 实现**（双注册；admin 守卫 `getAdminOnlyActor`；入图复用既有白名单写路径；关系类型 `HAS_CLAUSE` 需加入 `BUSINESS_RELATION_TYPES` 白名单）
- [ ] **Step 4: GREEN**
- [ ] **Step 5: Commit** `feat(contract): 候选复核 API + 发布入图（Clause 节点带锚点）`

---

### Task 6: 引用锚点↔图谱桥接 + 删除补全

**Files:**
- Modify: `backend/app/domain/knowledge_schemas.py`（GRAPH sourceRef 回填）、`backend/app/services/document_service.py`（删文档清 Clause 节点）
- Test: `backend/app/tests/integration/test_graph_evidence_bridge.py`（新建）

**Interfaces:**
- Produces: GRAPH 通道证据的 `sourceRef` 带 object/recordKey（指向 Clause 节点键）；删文档 ⇒ Clause 节点/关系零残留

- [ ] **Step 1: 写失败测试**——(1) 图谱事实被检索命中时，证据 sourceRef 带图侧键；(2) 删文档 ⇒ Clause 节点 + HAS_CLAUSE 边 0 残留；(3) 多文档共指场景（本批事实节点文档私有，简化：仅本节点清）。
- [ ] **Step 2: RED** → **Step 3: 实现**
- [ ] **Step 4: GREEN**
- [ ] **Step 5: Commit** `feat(graph): 证据 sourceRef 图侧回填 + 删文档清条款节点`

---

### Task 7: 前端候选复核面

**Files:**
- Create: `frontend/src/api/contractClauses.ts`、`frontend/src/types/contractClause.ts`、`frontend/src/pages/ContractClauseReviewPage.tsx`
- Modify: `frontend/src/App.tsx`（路由）、i18n 双语、菜单 seed（挂 `section.foundation`）
- Test: `frontend/src/tests/ContractClauseReview.test.tsx`（新建）

**Interfaces:**
- Produces: 路由 `/contract-clauses`；列表（条款/页码/置信/状态）+ 详情（锚点跳原文）+ 确认/拒绝按钮（admin 可见）；**锚点跳原文直调 `/source?versionId=`**（3b 尾项教训：`/preview` 的 302 丢 query）

- [ ] **Step 1: 写失败测试**——渲染候选行（含页码与状态）/非 admin 无操作按钮/点击锚点跳带 versionId 的 URL/确认后状态更新。
- [ ] **Step 2: RED** → **Step 3: 实现**（照 DiscoveryReviewPage 模式缩版；i18n 双语）
- [ ] **Step 4: GREEN** + 前端全量 `npx vitest run` + `npx tsc --noEmit`
- [ ] **Step 5: Commit** `feat(contract-ui): 合同条款候选复核面`

---

### Task 8: 端到端验证 + 收口

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、`Harness/changes/2026-12-05-batch4a-graph-pilot/summary.md`、MEMORY

- [ ] **Step 1**: 后端相关回归（串行单进程）+ 前端全量 + ruff
- [ ] **Step 2**: 容器冒烟（重建后端+前端镜像 + `qa-backend:offline` tag + recreate）：上传**真实合同文档**（samples/ 或构造）→ 发布链 → 抽取候选 → 人工确认 → **从图谱关系追溯到页和条款**（图内属性直达）→ 删文档 ⇒ 节点/边/关联行零残留
- [ ] **Step 3**: A5 回归（不得因新增图谱链路退步）
- [ ] **Step 4**: 文档收口（wiki 交付 4 节 + summary 9 段 + MEMORY）
- [ ] **Step 5**: Commit `docs(graph): 批 4a 收口——图谱试点验证回填`

---

## 验证清单

- [ ] 删除语义修复：关联行 + Neo4j 孤儿零残留，不误删他人
- [ ] 本体种子幂等；Clause 属性齐全；Neo4j 节点生成
- [ ] 候选表：五态 CHECK + 证据非空 + 幂等唯一键 + round-trip
- [ ] 抽取：非 CONTRACT 跳过 / 幂等 / **锚点幻觉拒绝** / LLM 失败不阻塞 / token 记录
- [ ] 复核：admin 守卫 / 四眼 / ACCEPTED 入图 / REJECTED 不入图 / 发布幂等
- [ ] 桥接：sourceRef 带图侧键；删文档清 Clause 节点
- [ ] 前端：列表/详情/确认/拒绝/锚点跳原文（直调 /source?versionId=）
- [ ] **端到端：从关系追溯到页和条款**（设计稿 §7 验收口径）
- [ ] A5 不退步；前端全量绿；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **锚点幻觉**：LLM 输出的 blockIds 必须 ⊆ 输入块集合，否则拒绝——不验证则图内页码是假的（设计稿「可追溯」的根基）。
2. **只在 ACCEPTED 入图**：REJECTED/NEEDS_EVIDENCE 入图 = 图里出现未确认事实（设计稿「合规确认后发布」）。
3. **四眼**：复核人 ≠ 抽取触发人，否则「可复核」是摆设。
4. **证据非空 CHECK**：照 G3/G4 的既有约束形态（`ck_..._evidence_nonempty`）。
5. **Neo4j 写路径复用**：白名单 label/关系类型 + 批量 MERGE 路径已在 `neo4j_client`/`graph_relation_service`——不新造客户端、不绕过白名单（`HAS_CLAUSE` 需加白名单）。
6. **抽取失败不阻塞**：管线成功与图谱抽取是两件事（批 0 语义：影子失败不毁主流程）。
7. **删除序**：新候选表挂 version（RESTRICT）⇒ deleteDocument 级联序要含它（先候选后 version）。
8. **端到端验收要在真实栈做**：图内属性直达追溯，不靠跨库 join 拼出来。
9. **同库并发 pytest 会 TRUNCATE 撞车**——串行单进程。
10. **LLM 成本**：抽取每份合同一次调用 ⇒ 试点小集 + 幂等守卫，勿全量跑。
