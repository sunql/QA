# 批 3a：版本化向量数据底座 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** index_run 表 + chunk↔block 链接 + chunk_id 稳定化 + `document_embeddings_v2` 集合 + 三条写入路径按批次影子写 v2 + 测试隔离加固 + 回填脚本——结束时检索行为零变化（仍走 v1）。

**Architecture:** PG 新表 `document_index_run`（批次，RESTRICT 挂 version/parse_run）；切分改读 DB blocks（chunk 携带 block_ids/parse_run_id/version_id）；chunk_id 稳定口径 `v{versionId}r{runNo}s{seq:04d}`；v2 集合显式主键 `i{indexRunId}s{seq:04d}`；编排收口 `document_index_service.py`（worker 只加调用点）；影子写失败不阻塞 v1。

**Tech Stack:** SQLAlchemy 2 async + Alembic + 真实 PG；pymilvus（HNSW 平移）；pytest；React 无涉（本批纯后端）。

**Spec:** `docs/superpowers/specs/2026-12-02-batch3a-versioned-vector-foundation-design.md`
**缺口分析:** `docs/superpowers/specs/2026-12-02-delivery3-versioned-vector-gap-analysis.md`

## Global Constraints

- **v1 行为零变化**：`document_embeddings` 的写入字段/删除键（document_id）/检索链路/A5 依赖字段（document_id+page_number）全部不动——v1 契约测试必须逐字段仍绿
- **影子写不阻塞**：v2 写失败 ⇒ index_run `FAILED` + warning，v1 照常（批 0 语义）；v2 不承担检索责任
- **编排不进 worker**：`document_index_service.py` 收口，worker 只加调用点（document_worker.py 行数不得超 905 既有轨迹）
- **删除序红线**：`deleteDocument` 级联先删 index_run 再删 parse_run/version（RESTRICT）
- **迁移 0188**，`down_revision = "0186"`——⚠️ 当前 head 可能是 0187（分页字典批），**实现前先 `alembic heads` 核实，down_revision 指向当时实际 head**；ORM⇄迁移逐字一致；downgrade 先子后父
- **集合名进 SSOT**：`milvus_collections.py` 统一登记 document v1/v2 名，硬编码清零
- **drop 过闸门**：document 集合清理必须走 `milvus_isolation` 闸门（曾发生裸 pytest 删空线上向量）
- chunk_id 口径逐字：`f"v{version_id}r{run_no}s{seq:04d}"`；vector_id 逐字：`f"i{index_run_id}s{seq:04d}"`
- `block_ids` 空哨兵 `""`（Milvus 2.4 标量无 NULL）；无 DB blocks 的路径（同步上传/手动向量化）v2 影子写 block_ids=""、parse_run_id=0——在 docstring 声明
- 真实 PG 测试（`qa_metadata_test_sdd:5433` + `TEST_NEO4J_URI=bolt://localhost:7688`，配法见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-4-report.md`）；禁 sqlite
- `camelCase` 函数 / `UPPER_SNAKE_CASE` 常量；不可变数据；显式错误处理；函数 < 50 行；文件 ≤ 800 行；ruff 只查改动文件
- HNSW 参数平移（M=16/efC=200/L2）；embedding dim=1024
- 基线红不算：catalog 2 匿名 403、ruff B008/document_parser 8、alembic check 既有 diff、`test_orm_check_constraints` 3 红、菜单 test 2 红（assert 9==8 既有）

## 文件结构图

```
backend/
  app/infrastructure/milvus_collections.py      # 改：document v1/v2 名进 SSOT
  app/infrastructure/milvus_client.py           # 改：v2 schema + insertDocumentChunksV2/queryDocumentChunksV2/deleteDocumentChunksV2 + 集合名走 SSOT
  app/tests/milvus_isolation.py                 # 改：dropDocumentCollectionsForTest 过闸门
  app/services/chunk_splitter.py                # 改：split_into_versioned_chunks（block_ids 链接 + chunk_id 新口径，旧函数保留给 v1 路径）
  app/domain/document_pipeline_models.py        # 改：DocumentIndexRun ORM
  alembic/versions/0188_document_index_run.py   # 新
  app/services/document_service.py              # 改：deleteDocument 级联序 +index_run
  app/services/document_index_service.py        # 新：编排（v1 照旧 + index_run 状态机 + v2 影子写）
  app/workers/document_worker.py                # 改：INDEX 段改读 DB blocks + 调 service（+≤12 行）
  app/services/document_vectorize_service.py    # 改：手动路径调 service
  app/services/rag_service.py                   # 改：同步上传路径调 service（ingestDocument 内 v1 部分不动）
  app/tests/integration/test_document_index_run.py   # 新：迁移/级联
  app/tests/unit/test_chunk_splitter.py         # 改/新：新口径单测
  app/tests/integration/test_index_service_pipeline.py  # 新：三路径影子写
  backend/scripts/backfill_document_embeddings_v2.py  # 新：回填
Harness/wiki/document-pipeline.md               # 改：批次表 3a 状态
```

---

### Task 1: 测试隔离加固 + 集合名 SSOT（G7 先行）

**Files:**
- Modify: `backend/app/infrastructure/milvus_collections.py`、`backend/app/infrastructure/milvus_client.py:48`
- Modify: `backend/app/tests/milvus_isolation.py`、`backend/app/tests/integration/test_rag_clearance.py:268-271`
- Test: `backend/app/tests/unit/test_milvus_isolation.py`（或既有隔离测试文件追加）

**Interfaces:**
- Produces: `milvus_collections.py` 新常量 `DOCUMENT_EMBEDDINGS_COLLECTION = "document_embeddings"`、`DOCUMENT_EMBEDDINGS_V2_COLLECTION = "document_embeddings_v2"`；`milvus_isolation.dropDocumentCollectionsForTest(client) -> list[str]`（过 `guardIsolatedDatabase` 闸门，drop v1+v2 后可重建）

- [ ] **Step 1: 先读后改**——读 `milvus_collections.py` 既有 SSOT 模式（本体三集合怎么登记）、`milvus_isolation.py` 的 `guardIsolatedDatabase`/`dropOntologyCollectionsForTest` 闸门形态、`test_rag_clearance.py:260-275` 现状。**零迁移**。
- [ ] **Step 2: 写失败测试**——新增/追加用例：`(1)` SSOT 常量存在且值正确；`(2)` `dropDocumentCollectionsForTest` 在非隔离库上 raise（闸门生效——仿本体闸门测试的写法）；`(3)` `test_rag_clearance.py` 的 drop 片段不再直接 `Collection(_DOC).drop()`（源码扫描断言该文件不含 `Collection("document_embeddings").drop()` 直调）。
- [ ] **Step 3: RED** → **Step 4: 实现**（SSOT 两常量；`milvus_client.py:48` 改引 SSOT；`dropDocumentCollectionsForTest` 仿本体 drop 函数：闸门 → drop v1/v2 → `ensureDocumentCollection()` 重建返回 dropped 列表；`test_rag_clearance.py` 改调该函数）→ **Step 5: GREEN**（`pytest app/tests/unit/test_milvus_isolation.py app/tests/integration/test_rag_clearance.py -q`；后两文件需要 Milvus，按环境跑，跑不了如实记录）。
- [ ] **Step 6: Commit** `refactor(vector): document 集合名进 SSOT + drop 过隔离闸门（G7 先行）`

---

### Task 2: 切分器改造（chunk_id 稳定化 + block_ids 链接）

**Files:**
- Modify: `backend/app/services/chunk_splitter.py`
- Test: `backend/app/tests/unit/test_chunk_splitter.py`（不存在则新建；先 grep 既有切分单测位置）

**Interfaces:**
- Consumes: `TextBlock`（现有切分输入；先读其定义——`dataclass` 字段有哪些，block_id 是否已携带）
- Produces: `splitIntoVersionedChunks(blocks, *, versionId, runNo, startSeq=0) -> list[VersionedChunk]`，其中 `VersionedChunk = (chunk_id, text, sequence, block_ids: list[str], metadata: {page_number, section_name, paragraph_no})`；**旧 `split_by_paragraphs` 保留不动**（v1 路径继续用）

- [ ] **Step 1: 写失败测试**——三用例：`(1)` chunk_id 口径逐字（versionId=7 runNo=2 ⇒ 第一个 chunk `v7r2s0001`，序号从 1 起）；`(2)` 连续 blocks 合成一个 chunk 时 block_ids 聚合多块且保序；`(3)` 单 block 超长拆多 chunk 时各 chunk 的 block_ids 含同一 block（跨块 chunk 归属）。用例构造 3-4 个带 block_id 的假 block（字段名以 Task 1 读到的 TextBlock 为准；若 TextBlock 无 block_id 字段，切分器新增**独立输入类型** `SplitSource(block_id, text, page_number, section_name, paragraph_no)`，由 worker 从 DB block 映射——不污染既有 TextBlock）。
- [ ] **Step 2: RED** → **Step 3: 实现**（新函数 + 新输入类型；切分边界逻辑**复用既有段落/长度逻辑**——提取共享 helper 或在新函数内调旧函数的核心循环，禁止复制粘贴漂移；超长按句/段拆分保留父块归属）→ **Step 4: GREEN**（`pytest app/tests/unit/test_chunk_splitter.py -q` + 既有切分测试全绿——v1 语义不变）。
- [ ] **Step 5: Commit** `feat(vector): 切分器新增版本化切分——chunk_id 稳定口径 + block_ids 链接`

---

### Task 3: `document_index_run` 模型 + 迁移 0188 + 级联序

**Files:**
- Modify: `backend/app/domain/document_pipeline_models.py`（ORM `DocumentIndexRun`）、`backend/app/services/document_service.py`（deleteDocument 级联）
- Create: `backend/alembic/versions/0188_document_index_run.py`
- Test: `backend/app/tests/integration/test_document_index_run.py`

**Interfaces:**
- Produces: ORM `DocumentIndexRun`（字段见设计文档 §数据模型）；`document_service` 级联序中 `delete(DocumentIndexRun).where(version_id.in_(...))` 位于 parse_run 删除**之前**
- ⚠️ **先跑 `alembic heads`**——down_revision 指向实际 head（当前可能是 0187，字典批）

- [ ] **Step 1: 写失败测试**——`(1)` 迁移 upgrade 后表存在、CHECK `state IN ('PENDING','WRITING','WRITTEN','FAILED')`、RESTRICT FK ×2（version/parse_run）；`(2)` round-trip（downgrade→upgrade 后种子无关数据可插）；`(3)` deleteDocument 级联：seed 带 index_run 行的文档 → delete → index_run 行消失且不因 RESTRICT 500（仿 `test_workbook_migration.py` 的级联双变体写法：version 绑定 + 直接构造）。
- [ ] **Step 2: RED** → **Step 3: 实现**（ORM 按 `WorkbookIssue` 同款形态：BigIntPk/TimestampMixin/CheckConstraint/FK RESTRICT 命名 `fk_document_index_run_version` 等；迁移含 `sa.Index("uq_document_index_run_no", "version_id", "run_no", unique=True)`；`deleteDocument` 在 delete(DocumentParseRun) **之前**插一行 delete(DocumentIndexRun)——先读 `document_service.py` 现级联块找准插入点）→ **Step 4: GREEN**（`pytest app/tests/integration/test_document_index_run.py app/tests/integration/test_document_migration* -q`；若无后者跑相关迁移测试）+ ORM⇄迁移一致性（`alembic check` 无 system/document_index_run 新 diff）。
- [ ] **Step 5: Commit** `feat(vector): document_index_run 表 + 迁移 0188 + 删除级联序`

---

### Task 4: v2 集合 + milvus_client V2 函数

**Files:**
- Modify: `backend/app/infrastructure/milvus_client.py`
- Test: `backend/app/tests/integration/test_milvus_document_fields.py`（追加 v2 契约）

**Interfaces:**
- Consumes: Task 1 的 `DOCUMENT_EMBEDDINGS_V2_COLLECTION` SSOT
- Produces: `ensureDocumentCollectionV2() -> Collection`（schema 见设计 §v2，HNSW 平移）；`insertDocumentChunksV2(records: list[dict]) -> int`（records 含 vector_id 显式主键——**upsert 语义**：先 delete by vector_id in [...] 再 insert，或 Milvus upsert API，按仓内既有 insert 风格）；`queryDocumentChunksV2(expr, *, outputFields, limit) -> list[dict]`；`deleteDocumentChunksV2ByRun(indexRunId: int) -> None`（expr `index_run_id == {id}`）。检索函数**本批不建**（3b）。

- [ ] **Step 1: 写失败测试**——仿 `test_milvus_document_fields.py` 既有形态（隔离夹具内建集合→写→查回）：`(1)` v2 集合字段清单逐字段断言（含显式主键非 auto_id、dim=1024）；`(2)` 写两条同 vector_id 记录 → 幂等（第二次覆盖不重复，query 回恰 1 条）；`(3)` block_ids 空哨兵 `""` 写入查回不失真；`(4)` deleteByRun 只删该 run 的记录（两个 run 各一条 → 删其一 → 另一存活）。
- [ ] **Step 2: RED** → **Step 3: 实现**（`_documentFieldsV2()` 位置列表语义与 v1 同款——**先读 v1 的 insert 位置契约** `milvus_client.py:385-411`「顺序即契约」并照做；HNSW 索引名/参数平移）→ **Step 4: GREEN**（需要 Milvus；跑法同 Task 1；跑不了如实记录）。
- [ ] **Step 5: Commit** `feat(vector): document_embeddings_v2 集合 schema + 显式主键 upsert/按 run 删除`

---

### Task 5: document_index_service 编排 + Worker INDEX 接线

**Files:**
- Create: `backend/app/services/document_index_service.py`
- Modify: `backend/app/workers/document_worker.py`（INDEX 段，+≤12 行）、`backend/app/tests/integration/test_workinstruction_pipeline.py` 等既有 worker 测试（stub 适配）
- Test: `backend/app/tests/integration/test_index_service_pipeline.py`（新建）

**Interfaces:**
- Consumes: Task 2 `splitIntoVersionedChunks`、Task 3 ORM、Task 4 v2 函数
- Produces: `runIndexForVersion(session_factory, *, jobId, snapshot) -> dict`（返回 `{indexRunId, writtenCount, v2Status}`）；worker INDEX 段改为调它

- [ ] **Step 1: 先读**——`document_worker.py` 的 `_executePipeline` INDEX 段现状（:757-781 附近：内存 blocks 重切→v1 删旧写新）与 `snapshot` 结构（document_id/version/parse_run 从哪取——PARSE 段产物）；`_persistParseRun` 返回什么（run_id 可用性）。
- [ ] **Step 2: 写失败测试**——真实 PG + 打桩 Milvus/embedding（仿 `test_workinstruction_pipeline.py` 的 `_stubExternalWorld`）：upload-async 全管线 ⇒ 断言 `(1)` `document_index_run` 行存在（state=WRITTEN、expected_count==written_count、model_id/chunk_profile 落值）；`(2)` v2 影子写记录带 version_id/index_run_id/parse_run_id/block_ids（打桩捕获 insertDocumentChunksV2 调用参数断言）；`(3)` **v1 行为逐字段不变**（打桩捕获 v1 insert/delete 调用参数与改造前契约一致——chunk_id 仍是旧口径、先删后写顺序不变）；`(4)` v2 写失败（stub 抛错）⇒ index_run FAILED + v1 照常 + worker 任务仍 SUCCEEDED。
- [ ] **Step 3: RED** → **Step 4: 实现**——`document_index_service.runIndexForVersion`：读 DB blocks（按 parse_run_id，order by id）→ 映射 SplitSource → `splitIntoVersionedChunks` → 落 index_run(PENDING→WRITING) → v1 照旧（原 worker 代码块迁入 service，v1 insert/delete 调用**逐字段保持**）→ v2 影子写（try/except 独立，失败 catch + FAILED + warning）→ WRITTEN。worker INDEX 段改为调用（先读 :740-790 全貌，迁移调用点保持行数增量最小）。既有 worker 测试的 stub 若 patch 点迁移（如 `chunk_splitter.split_by_paragraphs`）按需适配。
- [ ] **Step 5: GREEN**——`pytest app/tests/integration/test_index_service_pipeline.py app/tests/integration/test_workinstruction_pipeline.py app/tests/integration/test_office_pipeline.py app/tests/unit/test_document_pipeline_models.py -q`；document_worker.py 行数 `wc -l` ≤ 917（905+12）。
- [ ] **Step 6: Commit** `feat(vector): index_run 编排 + Worker INDEX 影子写 v2（v1 行为零变化）`

---

### Task 6: 手动向量化 + 同步上传路径接线

**Files:**
- Modify: `backend/app/services/document_vectorize_service.py`、`backend/app/services/rag_service.py`（ingestDocument 的切分/写入段）
- Test: `backend/app/tests/integration/test_index_service_pipeline.py`（追加）

**Interfaces:**
- Consumes: Task 5 `runIndexForVersion`（或其同步变体 `runIndexInline`——同步路径无 job/snapshot，签名差异实现时定并在 Interfaces 块报告）
- Produces: 两路径 v2 影子写 block_ids=""、parse_run_id=0（哨兵，docstring 声明）；v1 行为不变

- [ ] **Step 1: 写失败测试**——追加两用例：手动向量化（打桩）⇒ index_run 行 + v2 调用参数（block_ids=""、parse_run_id=0）+ v1 契约不变；同步上传（`POST /documents/upload` 真实链路 + 打桩 Milvus）⇒ 同上。
- [ ] **Step 2: RED** → **Step 3: 实现**（两路径调 service 的内联变体；先读 `document_vectorize_service.py:137-163` 与 `rag_service.py:168-206` 全貌——**注意手动路径是 catalog 级删旧写新，service 变体需兼容无 versionId 场景**：catalog 无 published_version 时 version_id 取 0 哨兵并声明）→ **Step 4: GREEN**（同 Task 5 命令 + `test_document_versions_api.py`——它 monkeypatch 了 insert/delete）。
- [ ] **Step 5: Commit** `feat(vector): 手动向量化/同步上传路径影子写 v2（哨兵溯源）`

---

### Task 7: 回填脚本

**Files:**
- Create: `backend/scripts/backfill_document_embeddings_v2.py`
- Test: `backend/app/tests/integration/test_backfill_v2.py`（或脚本级验证 + 集成夹具用例）

**Interfaces:**
- Consumes: Task 4 v2 函数、Task 5 service；embedding provider 走既有配置（本地 oMLX bge-m3）
- Produces: `python -m scripts.backfill_document_embeddings_v2 [--dry-run] [--catalog-id N]`；退出码 0 全量处理 / 1 有失败 / 2 无候选

- [ ] **Step 1: 写失败测试**——集成夹具（真实 PG + 打桩 embedding/Milvus）：seed 两文档（一个有 parse_run+blocks、一个无）→ 跑 backfill 主函数 → 断言有 blocks 的落 index_run+WRITTEN、无 blocks 的进「待补解析」清单且 exit 0；重复跑幂等（index_run 不重复建——按 version 找已有 WRITTEN run 跳过）。
- [ ] **Step 2: RED** → **Step 3: 实现**（模式仿 `sample_report.py`/`seed_document_type_dictionary.py`：加载 .env、session factory、逐 catalog 处理、fail-fast 计数校验；`--dry-run` 只统计不写）→ **Step 4: GREEN**。
- [ ] **Step 5: Commit** `feat(vector): v2 存量回填脚本——从 blocks 重嵌入（无 blocks 记待补）`

---

### Task 8: 文档 + 端到端验证

**Files:**
- Modify: `Harness/wiki/document-pipeline.md`（批次表 3a 状态 + 新节）、`Harness/changes/2026-12-02-batch3a-versioned-vector-foundation/summary.md`（9 段）
- 验证无代码（发现问题回对应任务修）

- [ ] **Step 1: 全量验证**——`alembic upgrade head && alembic current`（head=0188）；真实 PG：`pytest app/tests/integration/test_document_index_run.py app/tests/integration/test_index_service_pipeline.py app/tests/integration/test_document_catalog_api.py app/tests/integration/test_document_type_dictionary.py -q`（预期仅 catalog 2 基线红）；前端无关（本批零前端改动，跑 `cd frontend && npx vitest run` 一次确认零回归）；ruff 改动文件。
- [ ] **Step 2: 容器冒烟**——重建后端镜像 + `qa-backend:offline` tag + recreate（命令见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-9-report.md` §镜像源坑）；进镜像 grep `runIndexForVersion`/`ensureDocumentCollectionV2`；上传一个真实 xlsx（WORK_INSTRUCTION 或 AUTO）走 async 管线 ⇒ 查 DB `document_index_run` 有 WRITTEN 行 + `written_count`>0；v1 检索仍可用（A5 或直接 searchDocuments 冒烟）。
- [ ] **Step 3: 文档**——wiki 批次表 + summary 9 段（数字从各 task report 核对）+ MEMORY 条目 + 索引行。
- [ ] **Step 4: Commit** `docs(vector): 批 3a 收口——wiki/变更记录/冒烟回填`

---

## 验证清单

- [ ] 迁移 0188 round-trip；`alembic check` 无新 diff；head 指向核实
- [ ] 隔离闸门：document 集合 drop 必须过闸；SSOT 无硬编码残留（grep `"document_embeddings"` 字面量仅 SSOT 一处）
- [ ] chunk_id 新口径逐字；block_ids 聚合正确（单测）
- [ ] 三条写入路径：index_run 落行 + v2 影子写带溯源 + **v1 契约逐字段不变**
- [ ] 影子写失败不阻塞 v1；worker 任务仍 SUCCEEDED
- [ ] deleteDocument 级联序含 index_run（RESTRICT 不 500）
- [ ] 回填幂等 + dry-run + 待补解析清单
- [ ] A5 回归零变化；前端全量零回归（本批无前端改动）
- [ ] document_worker.py ≤917 行；ruff 净新增 0

## 关键陷阱（写给实现者）

1. **v1 契约是红线**：`insertDocumentChunks` 的「顺序即契约」位置列表、chunk_id 旧口径、先删后写顺序——全部不动。v1 契约测试（test_milvus_document_fields）改造后必须逐字段仍绿。
2. **milvus_client insert 是位置列表**——v2 的 `_documentFieldsV2()` 加字段后 insert 调用必须同步位置，漏一位全错（v1 的 :385-411 先例）。
3. **alembic heads 先核实**：0188 的 down_revision 指向实际 head（勿写死 0186/0187）。
4. **deleteDocument 级联序**：index_run 在 parse_run 之前删（RESTRICT FK）——批 2a/2b-iii-b 两次踩过同款坑。
5. **worker 行数**：编排逻辑全部进 service，worker 只加调用点（905 基线 +12 容忍）。
6. **TextBlock 可能无 block_id**：切分器新输入类型 `SplitSource`，worker 从 DB block 映射；别改既有 TextBlock 结构（v1 路径共用它）。
7. **同步/手动路径无 DB blocks**：v2 影子写用哨兵（block_ids=""、parse_run_id=0、version_id 无则 0）并在 docstring 声明——3b 的 REINDEX 语义修正会统一。
8. **打桩点迁移**：~15 处测试 monkeypatch `insertDocumentChunks/deleteDocumentChunks`——v2 是新函数名，旧 patch 点不需要动；但 worker 内联代码迁进 service 后，patch `app.services.document_index_service.insertDocumentChunks` 可能需要新 patch 点——每个被迁移的测试跑红时按其原语义适配，**不许为绿改断言**。
9. **A5 字段红线**：v2 记录必须带 `document_id`+`page_number`（3b 切换后 A5 依赖）；本批虽不切检索，字段清单里就位。
10. **真实 PG + Milvus 测试环境**：DSN/Neo4j 配法见 `.superpowers/sdd/2026-12-02-pagination-and-document-type-dictionary/task-4-report.md`；Milvus 测试库 `qa_test` 由 conftest 钉住——**不许**在测试里 drop 非隔离闸门保护的集合。
