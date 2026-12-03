# 批 3b：发布与检索切换 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** index_run 状态机扩展（VERIFIED/RETIRED）+ catalog 批次指针 + 候选可见性 + 检索开关直切 v2 + 回退/清理 + REINDEX 语义修正 + 台账七项收尾 + A5 对基线零退步验收。

**Architecture:** 迁移 0190（catalog 加 `published_index_run_id` + index_run CHECK 扩）；发布链 = INDEX WRITTEN → 对账验证 → VERIFIED → CAS 切指针 → 旧批次 RETIRED+清理（保留最近 2）；检索开关 `DOCUMENT_VECTOR_COLLECTION=v1|v2`（registry_v2 先例模式），v2 路径 Milvus 层限密级 + 命中后按指针过滤批次；REINDEX 读 parse_run 只跑 INDEX。

**Tech Stack:** SQLAlchemy 2 async + Alembic + 真实 PG；pymilvus（v2 集合 3a 已建）；pytest；A5 eval 真跑。

**Spec:** `docs/superpowers/specs/2026-12-03-batch3b-publish-and-retrieval-cutover-design.md`
**底座:** 批 3a（`56d8b02a`）——v2 集合三函数/index_run 表/影子写三路径/回填脚本均已就绪。

## Global Constraints

- **A5 红线（用户裁决口径）**：切换后 A5 真跑逐项 ≥ 基线存档 `backend/scripts/eval/results/run-20261201T061314Z.json`（hit@3=0.9877/hit@5=1.0/mrr=0.9839/pageHitRate=1.0/negativeRejectRate=1.0），跑两次对比
- **v1 契约零变化**：开关 v1 态下一切行为与 3a 完全一致（v1 契约测试逐字段仍绿）；开关只增不改
- **T1 纯重构**：零行为变化，既有测试全绿不改断言
- 迁移 0190：**先 `alembic heads` 核实 down_revision**（勿写死）；ORM⇄迁移逐字（CHECK 扩展两处对称——Task 3 顾虑 3 坑）；downgrade 可走
- 发布指针 CAS：切 `published_index_run_id` 同事务比较 `published_version_id`（照批 1 模式）
- 保留最近 2 个 VERIFIED 批次；清理走 `deleteDocumentChunksV2ByRun` + RETIRED
- 编排不进 worker（worker ≤ 882+12=894 行红线）；service 拆分后各文件 ≤800
- 哨兵判据（3a 定）：内联哨兵 = `parse_run_id == 0` 优先；block_ids 哨兵 `""`（归一化已做）
- 真实 PG（`qa_metadata_test_sdd:5433`，DSN/Neo4j 配法见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-4-report.md`）；禁 sqlite
- `camelCase` 函数 / `UPPER_SNAKE_CASE` 常量；不可变数据；显式错误处理；函数 <50 行；ruff 只查改动文件
- 基线红不算：catalog 2（test_create_get_roundtrip/test_list_filter_by_security_level）、ruff B008/document_parser 8 与既有 import 债、alembic check 既有 diff、test_orm_check_constraints 3 红、菜单 2 红、chat 流式 1 红

## 文件结构图

```
backend/
  app/services/document_backfill_service.py    # 新：3a 回填段迁出（T1）
  app/services/document_index_service.py       # 改：瘦身 + 发布/验证/清理编排（T2/T4/T6/T8）
  app/services/document_index_models.py        # 新（T1，可选）：DocumentIndexRun ORM 迁出
  alembic/versions/0190_publish_pointer_and_states.py  # 新（T2/T3）
  app/domain/document_pipeline_models.py       # 改：CHECK 扩（或 T1 迁出后在新模块改）
  app/services/rag_service.py                  # 改：searchDocuments 开关分叉 + v2 路径（T5）
  app/services/document_jobs.py                # 改：REINDEX 语义（T7）
  app/workers/document_worker.py               # 改：发布链调用点（T4）
  app/config.py                                # 改：DOCUMENT_VECTOR_COLLECTION 配置（T5）
  scripts/backfill_document_embeddings_v2.py   # 改：幂等谓词（T8）
  backend/app/tests/...                        # 各任务测试
Harness/wiki/document-pipeline.md               # T10 收口
```

---

### Task 1: 纯重构拆分（台账 SSOT 第一项）

**Files:**
- Create: `backend/app/services/document_backfill_service.py`（3a 回填段整体迁出：`runBackfillV2`/`_openBackfillRun`→`_splitAndOpenIndexRun` 委托/`_embedBackfillChunks`/相关常量；公开入口签名不变）
- Modify: `backend/app/services/document_index_service.py`（瘦身；私有件若被跨模块复用则提升为模块级公开函数并标注共享）
- Modify: `backend/app/domain/document_pipeline_models.py` → Create: `backend/app/domain/document_index_models.py`（DocumentIndexRun ORM 迁出；原位 re-export 保 import 兼容——照 `app/models/dictionary_models.py` 的模块级 re-export 先例，**import 模块不取类名**避免 partially initialized）
- Test: 既有全量（零改动）

**Interfaces:**
- Produces: `document_backfill_service.runBackfillV2(...)`（签名与 3a 一致）；`document_index_models.DocumentIndexRun`（`document_pipeline_models.DocumentIndexRun` 仍可 import）
- ⚠️ **共享件归属**：`_splitAndOpenIndexRun`/`_openIndexRun`/`_shadowWriteV2`/`_completeIndexRun`/`_markIndexRunFailed`/`buildV1ChunkRecords` 是 Worker/内联/回填三路径共享核——留在 `document_index_service.py`（不随回填迁出）；跨模块复用改公开命名。拆分边界以「回填独有 vs 三路径共享」划线，实现者在报告写明每件归属。

- [ ] **Step 1**: 先读 `document_index_service.py` 现状（906 行），按「回填独有/三路径共享」两清单划线
- [ ] **Step 2**: 迁移回填段 → `document_backfill_service.py`（import 共享件）；DocumentIndexRun → `document_index_models.py` + re-export
- [ ] **Step 3**: 全量回归（零断言改动）：`pytest app/tests/integration/test_backfill_v2.py app/tests/integration/test_index_service_pipeline.py app/tests/integration/test_document_index_run.py app/tests/integration/test_document_worker.py -q` + `wc -l` 两文件 ≤800 + ruff
- [ ] **Step 4**: Commit `refactor(vector): 回填段迁 document_backfill_service + DocumentIndexRun 迁独立模块（3b 第一项）`

---

### Task 2: 状态机扩展 + catalog 批次指针（迁移 0190）

**Files:**
- Modify: `backend/app/domain/document_index_models.py`（CHECK 扩 VERIFIED/RETIRED）
- Modify: `backend/app/domain/models.py`（DocumentCatalog 加 `published_index_run_id`）
- Create: `backend/alembic/versions/0190_publish_pointer_and_states.py`
- Modify: `backend/app/services/document_service.py`（deleteDocument 级联：catalog 删除时其 index_run 行删除序已含——确认 RESTRICT FK 新列不阻断 catalog 删除：**catalog→index_run 是 catalog 经 version 关联，删除序先 index_run 已覆盖；published_index_run_id FK 在 catalog 上指向 index_run ⇒ 删 index_run 前须先清 catalog 指针**——加指针清空步骤，照 published_version_id 先清先例）
- Test: `backend/app/tests/integration/test_publish_pointer_migration.py`（新建）

**Interfaces:**
- Produces: `DocumentCatalog.published_index_run_id`（可空）；index_run state 六值 CHECK；`0190` down_revision 指向实际 head

- [ ] **Step 1**: 写失败测试——`(1)` 迁移后 catalog 新列存在 + FK RESTRICT（confdeltype）+ index_run CHECK 六值负例（`VERIFIED`/`RETIRED` 可插、七值拒绝）；`(2)` round-trip 含 0189 哨兵 NULL 行分支（终审 M6：NULL 行被清、真行保留——**0190 的 downgrade 不动 0189 语义，round-trip 到 0189 再回 head**）；`(3)` deleteDocument 在有指针的 catalog 上不 500（先清指针再删——终审 M2 相关级联序）。
- [ ] **Step 2**: RED → **Step 3**: 实现（先 `alembic heads` 核实 down_revision；ORM CHECK 常量与迁移字符串逐字对称）→ **Step 4**: GREEN（`pytest app/tests/integration/test_publish_pointer_migration.py app/tests/integration/test_document_index_run.py app/tests/integration/test_document_catalog_api.py -q`，预期 catalog 2 基线红）+ `alembic check` 零新 diff。
- [ ] **Step 5**: Commit `feat(vector): index_run 状态机 VERIFIED/RETIRED + catalog 发布批次指针（0190）`

---

### Task 3: 发布链（对账验证 → VERIFIED → 指针切换 → 清理）

**Files:**
- Modify: `backend/app/services/document_index_service.py`（发布编排：`verifyAndPublishIndexRun`）、`backend/app/workers/document_worker.py`（INDEX 成功后调用点）
- Test: `backend/app/tests/integration/test_index_publish_chain.py`（新建）

**Interfaces:**
- Consumes: Task 2 状态机/指针；3a `queryDocumentChunksV2`/`deleteDocumentChunksV2ByRun`
- Produces: `verifyAndPublishIndexRun(session_factory, *, indexRunId, catalogId) -> dict`（`{state, published, retired: [...]}`）；worker INDEX 段 WRITTEN 后调用

- [ ] **Step 1**: 写失败测试（真实 PG + 打桩 Milvus 对账）——`(1)` INDEX WRITTEN → 对账通过（queryDocumentChunksV2 计数==expected_count）→ VERIFIED + 指针切换（DB 断言 published_index_run_id）；`(2)` 对账失败（计数不齐）→ 保持 WRITTEN + 指针不动；`(3)` 保留最近 2：第三批 VERIFIED ⇒ 最旧批次 RETIRED + v2 记录被清（deleteByRun 打桩断言）+ 指针指向新批；`(4)` CAS：并发/乱序发布比较 published_version_id，旧任务晚到不覆盖新指针；`(5)` 全链在真实 Milvus 上的对账用 flush 后 `refreshCollection`（3a 前车之鉴）。
- [ ] **Step 2**: RED → **Step 3**: 实现（worker 只加调用点 ≤894 行红线）→ **Step 4**: GREEN + 回归（`test_index_service_pipeline.py` 等）。
- [ ] **Step 5**: Commit `feat(vector): 发布链——对账验证→VERIFIED→指针 CAS 切换→旧批次清理（保留 2）`

---

### Task 4: 检索开关 + v2 路径（T5 核心）

**Files:**
- Modify: `backend/app/config.py`（`documentVectorCollection: str = "v1"`）、`backend/app/services/rag_service.py`（searchDocuments 分叉）、`backend/app/infrastructure/milvus_client.py`（`searchDocumentChunksV2`——**本批唯一新增检索函数**；milvus_client 1022 行已挂账 3b 先拆再进 ⇒ **先拆 document 检索段到 `milvus_document_search.py`** 或接受增量挂账，实现者按文件现状定并在报告写明）
- Test: `backend/app/tests/integration/test_search_cutover.py`（新建）

**Interfaces:**
- Consumes: Task 3 指针；3a `ensureDocumentCollectionV2`
- Produces: `searchDocumentChunksV2(queryEmbedding, *, securityLevel/clearanceLevels, topK) -> list[dict]`（HNSW 检索参数平移；返回字段含 vector_id/version_id/index_run_id/block_ids/chunk_id 新口径 + A5 字段 document_id/page_number 直出）；`searchDocuments` 开关分叉；命中后按 `published_index_run_id` 过滤批次（设计推荐口径 b）+ document_type 过滤沿用

- [ ] **Step 1**: 写失败测试——`(1)` 开关 v1 态行为逐字段与现状一致（回归守卫）；`(2)` v2 态：真实 Milvus 写两批次（旧 WRITTEN/新 VERIFIED，catalog 指针指新）→ 检索只回新批次内容（过期批次命中被丢）；`(3)` 批次过滤后不足 top_k 半数 ⇒ warning（监控位）；`(4)` A5 字段直出断言（document_id/page_number）；`(5)` 密级过滤平移（clearanceLevels expr 与 v1 同语义）。
- [ ] **Step 2**: RED → **Step 3**: 实现 → **Step 4**: GREEN（`pytest app/tests/integration/test_search_cutover.py app/tests/unit/test_knowledge_document_search.py app/tests/integration/test_rag_clearance.py -q`——v1 态回归是红线）。
- [ ] **Step 5**: Commit `feat(vector): 检索开关 v1|v2 + v2 路径（批次过滤/密级平移/A5 字段直出）`

---

### Task 5: REINDEX 语义修正 + 回退接口

**Files:**
- Modify: `backend/app/services/document_jobs.py`（REINDEX 只跑 INDEX）、`backend/app/services/document_index_service.py`（回退编排 `rollbackToVerifiedRun`）、`backend/app/api/v1/documents.py`（回退端点或 jobs kind 扩——实现时定）
- Test: `backend/app/tests/integration/test_reindex_and_rollback.py`（新建）

**Interfaces:**
- Consumes: Task 3 发布链；Task 4 检索开关
- Produces: REINDEX job = 读目标 parse_run 的 DB blocks → 只跑 INDEX（不新建 parse_run/不重新解析）；回退 = 指针切回上一 VERIFIED 批次（RETIRED 且数据在窗口内的可复活——复活即把 RETIRED 行改回 VERIFIED + 指针指向）

- [ ] **Step 1**: 写失败测试——`(1)` REINDEX：seed 有 READY parse_run 的文档 → 触发 REINDEX → **无新 parse_run**（计数断言）+ index_run 新 WRITTEN→VERIFIED + v1/v2 一致；`(2)` 回退：两批次场景 → 回退到上一 VERIFIED → 指针切换 + 检索（开关 v2 态）返回旧批次内容；`(3)` RETIRED 批次复活语义。
- [ ] **Step 2**: RED → **Step 3**: 实现 → **Step 4**: GREEN + 回归（`test_document_versions_api.py`——REINDEX 既有测试路径适配，不许为绿改断言）。
- [ ] **Step 5**: Commit `feat(vector): REINDEX 只跑 INDEX + 回退到上一 VERIFIED 批次`

---

### Task 6: 台账收尾（七项）

**Files:**
- Modify: `backend/scripts/backfill_document_embeddings_v2.py`（幂等谓词加 `parse_run_id IS NOT NULL`——内联哨兵 run 不算已回填；I3 落地）、`backend/app/services/document_service.py`（deleteDocument 清 v2 影子：按 catalog 全部 index_run 走 deleteByRun）、`backend/app/services/document_index_service.py`（sweep：重开 run 时同版本 PENDING/WRITING 旧行标 FAILED）、`docker/.dockerignore` + `Harness/wiki/operations-runbook.md`（构建雷：backups/ 47G + buildx 镜像源手法）
- Test: 各一条回归

**Interfaces:**
- Produces: 回填跳过哨兵 run 且给独立 reason 码 `skipped_sentinel_run`；删除后 v2 零残留；无悬挂非终态行

- [ ] **Step 1**: 写失败测试——`(1)` 回填：内联哨兵 run 存在 ⇒ 不跳过、正常回填真链；`(2)` 删除：带 v2 影子的文档删除 ⇒ v2 零残留（queryDocumentChunksV2 断言）；`(3)` sweep：seed 悬挂 WRITING 行 → 新 run 开启 ⇒ 旧行 FAILED。
- [ ] **Step 2**: RED → **Step 3**: 实现（runbook 与 .dockerignore 是文档/配置改动）→ **Step 4**: GREEN。
- [ ] **Step 5**: Commit `chore(vector): 台账收尾——回填谓词/删除清 v2/sweep/构建雷入 runbook`

---

### Task 7: A5 切换验证 + 收口

**Files:**
- 验证无代码；Modify: `Harness/wiki/document-pipeline.md`、`Harness/changes/2026-12-03-batch3b-publish-and-retrieval-cutover/summary.md`、MEMORY
- ⚠️ A5 真跑的开关操作与判定由**协调员（我）**执行（涉及 dev 栈配置切换），实现者只做准备与文档

- [ ] **Step 1**: 后端全量相关 + 前端零回归 + ruff（同前批收口命令形态）
- [ ] **Step 2**: 容器冒烟（真实样本：upload → 发布链 → 检索命中 v2 内容 → REINDEX → 回退 → 再检索；开关 v1↔v2 两态各验一次）
- [ ] **Step 3**: A5 真跑（协调员）：开关 v2 态 `--seed-corpus --run` 两次；逐项对比基线零退步（hit@3≥0.9877 等）；不达标 ⇒ BLOCKED 回修
- [ ] **Step 4**: 文档收口（wiki 批次表 3b 行 + summary 9 段含 A5 实测数字 + MEMORY 更新 `qa-system-batch3a-versioned-vector.md` 或新建 3b 条目）
- [ ] **Step 5**: Commit `docs(vector): 批 3b 收口——A5 切换验证回填`

---

## 验证清单

- [ ] T1 拆分：零断言改动全绿；两文件 ≤800
- [ ] 0190 round-trip（含 0189 NULL 分支）+ CHECK 六值 + FK RESTRICT + 级联序（先清指针）
- [ ] 发布链：对账→VERIFIED→CAS 切指针→保留 2 清理；对账失败保持 WRITTEN
- [ ] 检索开关：v1 态逐字段回归守卫；v2 态批次过滤/密级平移/A5 字段直出/半数 warning
- [ ] 回退：指针切回上一 VERIFIED；RETIRED 复活
- [ ] REINDEX：无新 parse_run + 只跑 INDEX
- [ ] 台账：回填谓词/删除清 v2/sweep/构建雷 runbook
- [ ] **A5 真跑两次逐项 ≥ 基线**（hit@3≥0.9877）
- [ ] 容器冒烟全链 + 开关两态
- [ ] ruff 净新增 0；worker ≤894 行

## 关键陷阱（写给实现者）

1. **0190 的 CHECK 两处对称**（ORM 常量 ↔ 迁移字符串）——Task 3 顾虑 3 点名的坑。
2. **catalog 删除级联**：published_index_run_id FK 在 catalog 上 ⇒ 删 index_run 前先清指针（照 published_version_id 先清先例）；删 catalog 时其 index_run 已在级联序中（3a 已排）。
3. **批次过滤口径**：Milvus expr 无 catalog 维度 ⇒ 命中后按指针过滤（设计推荐 b）；不要试图在 expr 里塞 catalog 条件。
4. **flush 快照窗口**：对账/roundtrip 前 `refreshCollection` 阻塞版（3a 前车之鉴）。
5. **REINDEX 不新建 parse_run**：读既有 READY run 的 blocks；job 表无 kind 列——语义扩展方式实现者定但须报告 Interfaces。
6. **v1 态回归是红线**：开关默认 v1 ⇒ 现有全部检索测试零改动仍绿；v2 态新用例单独钉。
7. **A5 基线对差口径**：对比对象是 `run-20261201T061314Z.json`（不是 thresholds.json 门槛）。
8. **真链/哨兵混合数据**：批次过滤对哨兵 run（parse_run_id=0/内联）同样生效——按 index_run 维度过滤天然覆盖。
9. **milvus_client.py 1022 行**：新增检索函数前先决策拆分（T4 内定案并报告）。
10. **worker 行数**：≤894（882+12）。
