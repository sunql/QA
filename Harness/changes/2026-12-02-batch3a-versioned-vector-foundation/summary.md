# 变更：2026-12-02-batch3a-versioned-vector-foundation

- **日期**：2026-12-02
- **作者**：Claude / 8 任务批次（协调员派发，任务 1-7 各配独立审查 + 修复轮，Task 8 端到端收口）
- **Phase**：文档域 · 检索底座（批 3a / 批 3 第一阶段）
- **状态**：in-review（终审通过后切 done）
- **关联变更**：[2026-11-29-document-pipeline-batch0](../2026-11-29-document-pipeline-batch0/summary.md)（index_run/影子写沿用批 0 两阶段 commit 语义）；后继：批 3b（检索切换 v2 + 双读迁移）
- **迁移版本**：`0188_document_index_run.py`、`0189_document_index_run_sentinel_nullable.py`（均 ≤ 32 字符）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-batch3a-versioned-vector.md`（已登记进 MEMORY.md 索引）
- **分支**：`feat/batch3a-versioned-vector`（base `d11728ea`，本批 11 个提交 `fd677082`…`aa2b9e65`，全部审查收口）

---

## 1. 需求

**背景（G1-G8 交付缺口分析，`ee090609`）**：文档管线现役 v1 向量链有三处结构性断点——
① Milvus `document_embeddings` 用 auto_id + `chunk-0` 序号口径，换解析版本重索引后 chunk_id
复用 ⇒ 历史证据引用（A5 出处、前端定位）串号；② 切分产物与落库 `document_block` 之间无链接
（G2 证据链断链）；③ 集合名散落硬编码、测试可裸 drop 集合（G7 隔离缺失，曾出现测试间互删）。
这些是批 3「检索切 v2 + 换版重索引」的前置，本批只铺底座：**v1 行为零变化，v2 全程影子写**。

**验收标准（用户视角、可测量）**：

- 三条写入路径（Worker 换版重索引 / 手动向量化+同步上传 / 存量回填）全部落 `document_index_run`
  行 + v2 影子写，且带 chunk↔block 真链（`block_ids` 为 DB 块 id）。
- v1 契约逐字段不变（`chunk-0` 口径、位置列表、先删后写序、影子失败不阻塞 ⇒ worker 任务仍
  SUCCEEDED）；A5 回归零变化。
- 集合 drop 必须过隔离闸门；SSOT 字面量全仓仅一处。
- 存量回填幂等 + dry-run 统计，无 DB blocks 的历史文档记「待补」而非失败。

## 2. 设计评审

| # | 决策点 | 候选方案 | 取舍与最终决定 |
|---|---|---|---|
| D1 | 版本化切分在哪层实现 | A. 改造 v1 `splitIntoTextChunks` ／ B. 新增 `splitIntoVersionedChunks` 共享边界逻辑 | **B**。v1 是红线（契约测试逐字段钉死），边界逻辑提取为 `_accumulateSegments` 共享、v1 薄壳产出逐字等价（10 输入×3 配置 30/30 逐字节实证） |
| D2 | 哨兵溯源形态 | A. 派单口径 `version_id=0` / `parse_run_id=0` ／ B. 两列放宽 NULL | **B（Task 6 审查接受的 schema 偏离）**。A 实测撞 RESTRICT FK NOT NULL（FK 无法指向不存在的 id=0 行）；造哨兵行（catalog 0→version 0→parse_run 0）会向所有目录列表/计数注入幽灵文档。DB=NULL + Milvus=0 双形态，UNIQUE 对 NULL 天然放行 ⇒ 幂等重跑不撞约束 |
| D3 | Worker INDEX 的 v2 切分输入 | A. 复用 worker 内存 blocks（chunks/embeddings 作入参）／ B. 读 DB blocks 重切 | **B（审查裁决成立且必要——G2 真实现）**。A 的 block_ids 只能是哨兵空串（内存块无 DB id），证据链仍然断的；B 走 `SplitSource` 从 DB 块映射，block_ids 真链。v1 切分+embedding 留 worker 原位（红线 A+租约复检语义），v2 复用 v1 向量 + 对齐守卫（数量/逐片文本 zip strict）防错位 |
| D4 | 前置段（开 run + 切分）异常如何处理 | A. 吞异常跳过 v2 ／ B. 原样上抛 | **A+B 折中（fix 轮 de40f719）**。Worker INDEX：异常不吞（BaseException 也隔离）、两形态无悬挂（run 标 FAILED 或不落）、重抛语义保留——v1 热路径零注入；回填：前置段不降级（无 v1 热路径，失败要响） |
| D5 | 回填的 embedding 来源 | A. 重嵌入（逐片重新调用 provider）／ B. 从 v1 向量拷贝 | **A（用户确认：从 blocks 重嵌入）**。存量 v1 记录与 DB blocks 的对应关系不可靠（chunk↔block 断链正是本批要修的），拷贝会把错位固化进 v2 |
| D6 | 8 任务切分 | A. 一批到底 ／ B. 隔离闸门（G7）先行 + 每任务独立审查 | **B**。G7 先行保证后续任务在真实 PG+Milvus 测试上互不踩；8 任务全过「Spec PASS / Quality APPROVED」+ 修复轮复验（progress.md 逐条留痕） |

## 3. 数据模型变更

**迁移 `0188_document_index_run.py`**（`down_revision="0187"`，alembic heads 实测单头）+ **`0189_document_index_run_sentinel_nullable.py`**：

| 表 | 列 | 约束 / 索引 |
|---|---|---|
| `document_index_run` | `id`(BigIntPk) / `version_id`(BigInt, RESTRICT FK→document_version, **0189 起可空**) / `parse_run_id`(BigInt, RESTRICT FK→document_parse_run, **0189 起可空**) / `run_no`(Int) / `model_id`(String128) / `chunk_profile`(String128) / `expected_count`(Int, default 0) / `written_count`(Int, default 0) / `state`(String16, default PENDING) / `error_code`(String64, 可空) / `created_time` / `updated_time`(server_default now()) | `ck_document_index_run_state`（CHECK：PENDING/WRITING/WRITTEN/FAILED）、`uq_document_index_run_no(version_id, run_no)` 唯一 |

- `state` 状态机两阶段 commit（PENDING→WRITING→WRITTEN/FAILED），沿用批 0 `parse_run` 惯例（server_default 照 0175）。
- 0189 downgrade 先清 NULL 溯源行（影子行可重建）再收回 NOT NULL；FK 仍 RESTRICT（`test_migration_fks_are_restrict` 不变）。
- 删除级联序（Task 3）：`deleteDocument` 级联 index_run 在 block/parse_run/version **之前**（RESTRICT 不 500）；version 直删走子查询避独立序列坑（批 1/批 2a 两次同款坑）。
- ORM `app/domain/document_pipeline_models.py` 与迁移双向一致（12 列逐字；alembic check 零新 diff，仅 procurement_chase_* / entity_mapping / feature_definition / reconciliation_journal 既有基线）。

## 4. 接口契约变更

**无新增/修改 API 端点**（本批全部是内部底座）。契约面变化：

- **v1 Milvus 契约逐字段不变**（红线）：`insertDocumentChunks` 位置列表、「顺序即契约」、`chunk-0` chunk_id 口径、先删后写序——契约测试 `test_milvus_document_fields` 全绿；冒烟实证 v1 集合新写记录仍是 `chunk-0/1`。
- **新增 v2 契约**（`milvus_client.py`）：`insertDocumentChunksV2`（显式主键 `vector_id` 位置列表幂等 upsert）、`queryDocumentChunksV2`、`deleteDocumentChunksV2ByRun`（表达式强制带 `index_run_id ==` 过滤）；`ensureDocumentCollectionV2`。15 字段 schema 见 `milvus_collections.py` SSOT；A5 字段红线 `document_id`+`page_number` 就位。
- **切分器契约**：`splitIntoVersionedChunks(sources, versionId=, runNo=, chunkSize=, overlap=)` → `VersionedChunk`（frozen，`chunk_id`/`text`/`sequence`(1 起)/`block_ids`(tuple)/页码/段号）；`block_id=""` 哨兵照常聚合透传。v1 `splitIntoTextChunks` 签名与产出不变。
- **新增 CLI**：`python -m scripts.backfill_document_embeddings_v2 [--dry-run] [--catalog-id N]`，退出码 0=全绿（含 pending 非空，只记待补清单）/1=有 FAILED/2=无候选（scanned==0）（幂等重跑安全）。

## 5. 实现要点

- **SSOT/闸门（Task 1，`fd677082`）**：`app/infrastructure/milvus_collections.py`（两个集合名常量）+ `app/tests/milvus_db_isolation.py`（`dropDocumentCollectionsForTest`，无 client 参数照本体函数形态）+ 双层扫描守卫（`test_milvus_db_isolation.py`）封测试直调裸 drop。
- **切分器（Task 2，`8ff35aa4`+`422ded87`）**：`_accumulateSegments` 从 v1 循环提取（v1 薄壳逐字等价）；`SplitSource`/`VersionedChunk` frozen dataclass；空串 block_id 哨兵契约化。
- **index_run（Task 3，`92d63211`）**：ORM + 0188 + deleteDocument 级联序（`document_service.py`）。
- **v2 函数（Task 4，`4f477db4`）**：v2 schema/HNSW 索引零复制平移 v1 形态；module 级 autouse 夹具（ensure+必要时重建，不依赖文件执行顺序——Task 1 审查转来的硬约束）。
- **编排（Task 5，`3327d35f`+`de40f719`）**：`app/services/document_index_service.py` `runIndexForVersion`（worker 只加调用点，882 行 ≤ 917 基线）；v2 复用 v1 向量 + `_assertChunksAligned` 守卫；两阶段 PENDING→WRITING；ARCHIVE_ONLY 预烧序号结构性消除 run_no 巧合。
- **内联路径（Task 6，`4f088e9a`+`a75ec2a9`）**：`runIndexInline`（writeV1 闭包回传）；0189 哨兵可空；外层记账兜底守卫补测（patch 点变异实证）。
- **回填（Task 7，`a5f1ed11`+`aa2b9e65`）**：`runBackfillV2` 进 service（零复制复用 `_splitVersionedChunks/_openIndexRun/_shadowWriteV2`）；`scripts/backfill_document_embeddings_v2.py` CLI；测试桩按索引区分向量（sha256 按文本派生 + 逐位断言——reversed(embeddings) 用例可红，封死 text↔vector 错序盲区）；`ai_context_enabled=False` 候选谓词。

## 6. 测试

全部数字来自各任务报告实测（TDD 先 RED 后 GREEN，每任务独立审查 + 修复轮复验）：

| 层 | 结果 |
|---|---|
| 隔离闸门 + SSOT（Task 1） | 单测 16 passed（含 5 新）+ 集成 `test_rag_clearance` 8 passed（真实 PG+Milvus 354s）；闸门真生效实证（patch `milvusDbName=""` 走真闸门分支可红） |
| 切分器（Task 2） | 26/26 切分（fix 后）+ 15/15 rag_service；v1 等价性 30/30 逐字节（10 输入×3 配置）；哨兵用例变异可红 |
| index_run（Task 3，真实 PG） | 5 passed（round-trip/约束名/confdeltype/级联双变体）；catalog 42p/2f（2 条既有基线红）；`alembic check` 零新 diff；0188 单头 |
| v2 函数（Task 4，真实 Milvus） | 11/11 契约测试连跑 3 次全绿；位置列表 15/15 逐位人工比对；module autouse 夹具达标 |
| 编排 + Worker（Task 5） | 50 passed + worker 24 + milvus 契约 11；15 字段 roundtrip 封死 4 对同类型错位盲区；影子失败 job 仍 SUCCEEDED；worker 882 行；fix 后 51 passed |
| 内联路径（Task 6） | 60 passed + 回归 77 + 0189 round-trip；fix 轮外层守卫补测 12 passed（patch 点变异实证） |
| 回填（Task 7） | 6 passed → fix 后 19 passed（按索引区分向量 + 逐位断言；谓词/三码矩阵）；回归 75 |
| **Task 8 全量复验（本报告）** | 迁移：dev 库 `upgrade head` → **0189**，`alembic current`=0189(head)；测试库（qa_metadata_test_sdd，显式 DATABASE_URL）`alembic check` 仅既有基线 diff（无 document_index_run 条目）。pytest 五文件 **70 passed / 2 failed（catalog 2 条既有基线红，与预期一致）**。前端 `npx vitest run` **293 文件 / 2896 用例全绿**（零前端改动）。ruff 改动 23 文件：HEAD 45 vs main 基线 46（同分布，I001 反而 -1）⇒ **净新增 0**。 |
| A5 回归（Task 8 补跑） | `test_rag_clearance` 8 passed（真实 PG+Milvus） |

## 7. 安全审查

未单独触发 security-reviewer 流程（无鉴权/SQL 面/密钥改动；Milvus 表达式拼接已防注入）。结论 **LOW（无 CRITICAL/HIGH）**：

- `deleteDocumentChunksV2ByRun` 表达式强制带 `index_run_id == {int(indexRunId)}`（int 强转防注入，docstring 钉死「无过滤会清空整个 v2 集合」）。
- 集合名 SSOT 消除字符串漂移；`.dockerignore` 覆盖 backend/.env（既有）。
- 测试隔离闸门防测试互删/误删生产集合（G7 本身就是安全加固）。
- 备案（LOW，转 3b）：哨兵 run_no 取号无锁竞态窗口；`deleteDocumentChunksV2ByRun` 无生产调用点（见挂账）。

## 8. 部署验证

**迁移**（本地 dev 库 qa_metadata @5433）：`alembic upgrade head` → 0189；`alembic current` = `0189 (head)`；测试库（qa_metadata_test_sdd，显式 DATABASE_URL）`alembic check` 仅既有基线。

**容器冒烟**（2026-12-02 实测，qa-system-backend:latest 重建 + `qa-backend:offline` tag + recreate backend/document-worker）：

- 构建坑：`build_backend_images.sh --skip-base` 的 buildx 卡死在 `FROM qa-system-backend-base:2026-11` 远端元数据解析（镜像源 fail-over 黑洞，与批 2b-ii 时点同款）；处理：本地 registry（registry:2 @5001）push 基础镜像 + `--build-arg RUNTIME_BASE=localhost:5001/...` + 临时副本去掉 `# syntax=docker/dockerfile:1.7` 首行（用完即删）⇒ BUILD_EXIT=0。经典 builder 不可用：47G context（backups/ 42G 未在 .dockerignore）全量发送挂死。
- 镜像自检 grep：`runIndexForVersion` / `ensureDocumentCollectionV2` / `runBackfillV2` / 0189 迁移 / backfill 脚本全部命中。
- 上传冒烟（红线合规：临时账号 `smoke_b3a` DB 直插 bcrypt+admin，验证后 DELETE，未触碰任何既有用户；样本 `backend/scripts/eval/samples/33debbea-*.xlsx` 微调副本防内容去重 409；Idempotency-Key 带时间戳）：
  `upload-async` 202（DOC-9A330D22057D, jobId=14, parseProfile=AUTO）⇒ worker 领取 ⇒ 解析 51 blocks → 42 chunks → **`document_index_run` id=1 WRITTEN 42/42**；v1 集合 42 条（`chunk-0` 旧口径）；v2 集合 42 条（`v27r1s0001`、`block_ids=b_1_0001` 真块 id、`vector_id=i1s0001`）⇒ **chunk↔block 真链实证**；`POST /documents/search` v1 检索可用（job SUCCEEDED）。
  删除文档 204 ⇒ catalog/index_run DB 级联清 + v1 Milvus 清（**v2 残留 42 条影子**——`deleteDocumentChunksV2ByRun` 零生产调用点，见挂账）。
- **回填真实冒烟**：`--dry-run` ⇒ `[DRY-RUN] scanned=74 processed=0 writtenChunks=0 skippedWritten=1 wouldBackfill=11 pending=62 failed=0`（11 候选与 DB 直查逐条一致；62 pending 全是 no_published_version）；对冒烟文档 284 实跑 ⇒ `skippedWritten=1`（`_hasWrittenRun` 幂等）；对最小候选 catalog 272（3 blocks）实跑 ⇒ **run 2 WRITTEN 15/15**，v2 `v19r1s0001`/`b_1_0001`/`index_run_id=2` 全对。

冒烟产物处置：文档 284 已删；账号已删；临时文件/registry 容器已清。**catalog 272 的 run 2 + v2 记录为真实数据保留**（DOC-E1B9CCB8AADC 是既有语料，回填结果正确可留）。

## 9. 关联

- 设计稿：`docs/superpowers/specs/2026-12-02-batch3a-versioned-vector-foundation-design.md`；缺口分析：`docs/analysis/`（G1-G8，commit `ee090609`）；计划：`docs/superpowers/plans/2026-12-02-batch3a-versioned-vector-foundation.md`
- wiki：`Harness/wiki/document-pipeline.md`（批次表 3a 行 + 「版本化向量底座（批 3a）」节）
- rules：`Harness/rules/变更记录强制规范.md`（本档 9 段依据）、`Harness/rules/测试规范.md`（真实 PG+Milvus 测试环境）
- MEMORY：`qa-system-batch3a-versioned-vector.md`（MEMORY.md 已加索引行）
- 挂账台账（3b，SSOT）：`document_index_service.py` 843 行 → 3b **第一项**迁 `document_backfill_service.py`；哨兵 run_no 竞态；NULL 哨兵行残留 + 哨兵 v2 记录删后不可重建；悬挂 PENDING/WRITING sweep；**deleteDocument 不清 v2 影子记录（Task 8 冒烟新发现，与 sweep 一并接线）**；parseConfigHash 指纹漂移；milvus_client.py 1022 行先拆再进；`_hasWrittenRun` 不排哨兵 run；reset_milvus_collections.py 硬编码进 SSOT 收尾批
