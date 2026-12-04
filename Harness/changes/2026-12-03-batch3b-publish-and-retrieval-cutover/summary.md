# 变更：2026-12-03-batch3b-publish-and-retrieval-cutover

- **日期**：2026-12-03（Task 7 收口 2026-12-04）
- **作者**：Claude / 7 任务批次（协调员派发，任务 1-6 各配独立审查 + 修复轮，Task 7 A5 切换验证 + 收口）
- **Phase**：文档域 · 发布链与检索切换 v2（批 3b / 批 3 第二阶段）
- **状态**：**in-review**（Task 7 收口完成：A5 v2 态两次真跑**逐项 = 基线**、容器冒烟全链 + 开关两态实证、回归全绿；**分支待合 main** —— 未合并前不得写「已合 main」，合并动作由协调员在终审通过后执行；**产品签核 3 项仍挂账**，见 §9）
- **关联变更**：[2026-12-02-batch3a-versioned-vector-foundation](../2026-12-02-batch3a-versioned-vector-foundation/summary.md)（v2 集合/index_run/影子写底座，挂账台账本批逐项收敛）
- **迁移版本**：`0190_publish_pointer_and_states.py`、`0191_job_kind_column.py`
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-batch3b-retrieval-cutover.md`（已登记进 MEMORY.md 索引）
- **分支**：`feat/batch3b-retrieval-cutover`（base `697417d5`，本批 7 个提交 `c7b09ca1`…`b35dd2ce` + Task 8 同步路径真链化 `e9c4a27e`/`6c02a0e0`/`da3ab035`，全部审查收口）

---

## 1. 需求

**背景（批 3a 底座之上）**：3a 已落地版本化向量集合 `document_embeddings_v2`（chunk↔block
真链 + index_run 两阶段记账），但 v2 只影子写、不承担检索。批 3b 要把检索切到 v2：
批次可验证发布（对账 → VERIFIED → catalog 指针）、检索按指针 fail-closed 过滤、
REINDEX 只跑 INDEX 不重解析、可回退上一 VERIFIED 批次——**红线 = v1 行为零变化
（开关默认 v1）+ A5 对基线零退步**（基线存档 `run-20261201T061314Z.json`）。

**验收标准（用户裁决口径）**：

- 检索开关 `DOCUMENT_VECTOR_COLLECTION=v1|v2`（默认 v1 = 部署日行为逐字节不变）；
  v2 态命中按 `catalog.published_index_run_id` 过滤、宁空勿错（fail-closed）。
- 发布链：对账 → VERIFIED → 同事务 CAS 切指针 → 保留最近 2 批清理；对账不齐保持 WRITTEN 可重入。
- 回退：admin 端点切回上一 VERIFIED 批次；RETIRED（v2 数据已删）不可复活 ⇒ 409。
- REINDEX：不新建 parse_run、只跑 INDEX 段（语义形态见 §5 产品签核挂账）。
- **A5 真跑（v2 态）两次，逐项 ≥ 基线**：hit@3≥0.9877 / hit@5≥1.0 / mrr≥0.9839 /
  pageHitRate≥1.0 / negativeRejectRate≥1.0；不达标 = BLOCKED。

## 2. 设计评审

| # | 决策点 | 候选方案 | 取舍与最终决定 |
|---|---|---|---|
| D1 | 发布指针 CAS 守卫形态 | A. 照批 1 `published_version_id` 等值比较 ／ B. 版本守卫 + 前进守卫双谓词 | **B（实现者偏离，审查独立核实后接受）**。A 在 Worker INDEX 段首发时 `published_version_id` 仍 NULL 恒假 ⇒ **每个目录首个向量批次永远发布不出去**（EXISTS 形态同样救不了，spec 自身矛盾）。终形态（fix 轮 1）：版本守卫对齐 **`MAX(document_version.id)`**（首发✓/换版 B✓/旧 run 晚到拦✓/REINDEX✓）+ 指针随 run id 单调前进（`<=` 幂等空写） |
| D2 | v2 批次过滤在哪层做 | A. Milvus expr 塞 catalog 条件 ／ B. 命中后应用层按指针过滤 | **B**。Milvus expr 无 catalog 维度；命中行 `index_run_id == catalog.published_index_run_id` 精确过滤（批量回查非 N+1） |
| D3 | 指针 NULL / 无 catalog / 过期批次 | A. NULL 降级不过滤 ／ B. fail-closed 宁空勿错 + 运维按覆盖率切开关 | **B(c)+(b) 组合**。候选 WRITTEN 批次（对账未过）不承担检索——与 3a「影子不担检索」语义一致；三个 fail-closed 边界显式 warning（cutover 监控位） |
| D4 | REINDEX 语义 | A. 改既有 `REINDEX` kind 只跑 INDEX ／ B. 新 kind `REINDEX_INDEX` | **B**。批 2a 断言（`REINDEX` 追加 parse_run，审计链依赖）是「零断言改动」红线反推；迁移 0191 加 `job.kind` 列（FULL/INDEX_ONLY，server_default 回填）。**产品签核挂账见 §5** |
| D5 | 回退目标语义 | A. RETIRED 批次在保留窗口内可复活 ／ B. 仅 VERIFIED 可回退、RETIRED=409 | **B（brief 陈旧假设已修订）**。RETIRED 的 v2 数据已按 run 删除，复活只会得到空批次；显式 409 明确报错 |
| D6 | milvus_client 1025 行 | A. 继续塞 ／ B. document 检索段拆出 | **B**。迁 v1+v2 检索段到 `milvus_document_search.py`（453 行），契约名留在 milvus_client（re-export 保 monkeypatch 面）；`refreshDocumentCollection` 留守（模块级 global 解析依赖） |

## 3. 数据模型变更

**迁移 `0190_publish_pointer_and_states.py`**（down_revision=0189 实测单头）：

| 表 | 变更 | 约束 |
|---|---|---|
| `document_index_run` | `state` CHECK 四值→六值（PENDING/WRITING/WRITTEN/FAILED + **VERIFIED/RETIRED**） | `ck_document_index_run_state`；ORM `INDEX_RUN_STATE_CHECK` ⇄ 迁移字符串**逐字对称**（测试抽串钉死） |
| `document_catalog` | 新列 `published_index_run_id BIGINT NULL`（发布批次指针） | `fk_document_catalog_published_index_run` RESTRICT；ORM `use_alter=True`（catalog→index_run→version→catalog 依赖环，照 0176 先例） |

- 0190 downgrade：先摘 FK+删列 → 清 VERIFIED/RETIRED 影子行 → 收 CHECK 回四值（不清行收 CHECK 会炸回滚链）。
- round-trip 含 0189 NULL 分支全程存活；`alembic check` 零 document 域新 diff。
- **删除级联序**：删 index_run 前子查询清指针（`published_index_run_id IN (SELECT id FROM document_index_run WHERE version_id IN ...)`）——子查询而非 entity.id 直比（独立序列坑第三次规避）。
- **迁移 `0191_job_kind_column.py`**：`document_processing_job.kind` String(16) `server_default='FULL'` + CHECK `kind IN ('FULL','INDEX_ONLY')`（`ck_document_job_kind`，ORM 双向对称）；既有红 = procurement 0158 缺口（与本批无关）。

## 4. 接口契约变更

- **检索开关**：`DOCUMENT_VECTOR_COLLECTION=v1|v2`（config `field_validator` 越界 fail-fast；默认 v1）。
- **发布编排**：`verifyAndPublishIndexRun(session_factory, *, indexRunId, catalogId) -> {"state","published","retired"}`（`document_index_publish_service.py`，index_service 尾部模块级真实 import re-export）；Worker INDEX 段 `v2Status==WRITTEN` 后调用；**全守卫绝不抛**（发布链异常不回灌 v1 热路径）。
- **回退**：`rollbackToVerifiedRun(...)` + `POST /api/v1/documents/{catalogId}/index-runs/rollback`（admin；`main.py` 与 `_testapp.py` 双注册）；缺省目标=指针外最近 VERIFIED；指针 CAS `IS NOT DISTINCT FROM :expected`（与发布守卫方向相反，只认当前指针值）。
- **REINDEX_INDEX**：HTTP `DocumentJobCreate.kind` Literal 扩为 `RETRY|REINDEX|REINDEX_INDEX`（DB kind=INDEX_ONLY）；RETRY 不落新行、kind 保留（重试仍 INDEX_ONLY）。
- **v2 检索输出**：`searchDocumentChunksV2` 全 14 标量字段直出；rag 层 v2 输出比 v1 多 `index_run_id` 溯源字段（纯增量），其余键与 v1 契约一致。
- **回填 CLI**：reason 码新增 `skipped_sentinel_run`（语义 = 哨兵行不作幂等凭据、版本照常走真链重嵌入——与「跳过回填」相反）。

## 5. 实现要点

- **T1 拆分（`c7b09ca1`）**：回填段迁 `document_backfill_service.py`（110 行）+ `DocumentIndexRun` 迁 `document_index_models.py`（88 行）；index_service 906→772、pipeline_models 814→770；测试零断言改动（patch 点留守原名原模块）。
- **T2 状态机+指针（`5e31194c`）**：见 §3；顺手 `__getattr__` 白名单收紧（frozenset 显式名单）+ index_service 直连真身 import。
- **T3 发布链（`81eeb02f`+fix `1b39c5f5`）**：`document_index_publish_service.py`（366 行）——对账 3 次退避 ×2.5s 兜 Milvus Bounded 快照窗口 → VERIFIED → 单事务指针 CAS → 保留 2 清理（RETIRED + 逐 run `deleteDocumentChunksV2ByRun`，Milvus 失败只 warning 可补删）；哨兵 run 发布防御 FAILED；对账不齐保持 WRITTEN + error_code 可重入；**fix 轮**：CAS 守卫改 `MAX(version.id)` 子查询救换版指针搁浅（I1）+ 常量块去重 + 两条失败路径补测 + VERIFIED 清 error_code 矛盾账面。
- **T4 检索开关（`cabf112a`）**：`milvus_document_search.py` 拆分（milvus_client 1025→727）；`_securityExpr` v1/v2 共用（密级语义逐字同）；批次过滤批量回查 catalog 指针（非 N+1）；半数丢弃 warning 监控位。
- **T5 REINDEX/回退（`5c703bfa`+fix `59302a6e`）**：`document_reindex_service.py`（190 行）INDEX_ONLY 管线（读最新 READY parse_run 的 DB blocks 互逆映射 → 切分 → embedding → `runIndexForVersion` → 发布链全链一致）；回退 CAS 反向 + 显式目标/404/409 全覆盖；fix 轮：回退往返闭环用例 + 换版静默语义用例（旧版本批次 VERIFIED 但 published=False 指针不动）+ 规格文本修订（RETIRED 不可复活）。
- **T6 台账收尾（`b35dd2ce`）**：① 回填幂等谓词加 `parse_run_id IS NOT NULL`（哨兵 run 不作凭据、照常真链重嵌入）② `deleteDocument` 清 v2 影子（Milvus 侧按 document_id 反查含哨兵 run；失败 warning 不阻塞）③ sweep `sweepStaleIndexRuns` 落 publish_service、`_openIndexRun` 三路径共经（PENDING/WRITING → FAILED + `INDEX_RUN_STALE_SUCCEDDED`，拼写按 brief 逐字勿"修正"）④ `.dockerignore` 实修仓库根加 `backups/`（47G context 之首恶）+ 构建雷实操节入 runbook。
- **T8 同步路径真链化（用户裁决）**：批 3a 的同步路径（`POST /upload` / 手动向量化）走 `runIndexInline` 只产**哨兵 run**（无 DB 块/parse_run ⇒ parse_run_id=0 / block_ids=""）⇒ 发布链防御拒绝 ⇒ catalog 指针永远 NULL ⇒ **v2 态永远检索不到**（A5 语料 55 篇即由此路径入库 ⇒ v2 态必空）。裁决：**同步路径也落真链，不绕开发布链守卫**。实现：① 新模块 `document_sync_index_service.py`（383 行）——`ensureSyncVersion`（版本行；复用**最新**一行 ⇒ 复用那一刻 version_id ≡ MAX(version.id) ⇒ 指针 CAS 版本守卫**放行**（⚠️ 放行 ≠ 归属精确：换版窗口内复用的是那个 PENDING 版本行 ⇒ 批次版本归属变粗；CAS 真正恒假的是「复用之后又新增版本行」⇒ 批次 VERIFIED 但 published=False，指针不前进——失败安全）；无版本行则建 version_no=1 PUBLISHED 并立设 `published_version_id`；**sha256 脱钩守卫**：复用行的 sha256 与当前内容哈希都存在且不一致 ⇒ 整链跳过（不落 parse_run/不发布，只 warning）→ `persistSyncParseRun`（落 parse_run + 块）→ `runSyncIndexChain`（复用 `openShadowRunGuarded`/`shadowWriteV2Guarded`/`verifyAndPublishIndexRun` **零复制**）⇒ VERIFIED + 指针；② Worker `_persistParseRun` **整体提取**为共享件 `document_parse_persistence.persistParseRun`（落块口径同一份实现，Worker 保留同名薄封装保既有测试导入面；worker 894→764）；③ 两条同步路径的 **v1 契约红线逐字不动**（同步「只插不删」、手动「查→删→写」，10 键字段集与旧口径 chunk_id 不变，写入位置仍在 catalog 之前）；④ 哨兵内联路径 `runIndexInline` 及其私有辅助**已删**（死代码），`SENTINEL_PARSE_RUN_ID` 与发布链哨兵防御**保留**（存量哨兵行仍被拒）；⑤ 两个守卫转公开（`_openShadowRunGuarded`→`openShadowRunGuarded`、`_shadowWriteV2Guarded`→`shadowWriteV2Guarded`）。

## 6. 测试

全部数字来自各任务报告实测（每任务独立审查 + 修复轮复验）：

| 层 | 结果 |
|---|---|
| T1 拆分 | 83 passed 零断言改动；drift exit 0（注册链完好）；三种 import 顺序实测全通 |
| T2 0190 | 4/4 新用例（CHECK 六值/round-trip 含 NULL 分支/级联先清指针/FK RESTRICT 负例）；46p/2f（2 条 catalog 既有基线红，worktree 复核同红） |
| T3 发布链 | 44 passed → fix 后 **47 passed**（332s 串行单进程，含真实 Milvus e2e；换版用例 7 在旧守卫下必红） |
| T4 检索开关 | search_cutover 11 + rag_clearance 8（红线零改动）+ publish/milvus 20 + unit 63 全绿 |
| T5 REINDEX/回退 | 三件套 31 passed → fix 后 **35 passed**（回退显式目标/往返闭环/换版静默语义补测） |
| T6 台账 | 指定回归 25 passed + wide 回归 63 passed（507s）；三条新回归真 RED 实证（摘谓词/摘调用/摘删除→红） |
| T8 同步路径真链化 | 新文件 4 例真链验收（**RED 实证**：回退到哨兵实现 ⇒ 4 failed，恢复 ⇒ 4 passed）+ `test_index_service_pipeline` 15（哨兵形态断言改真链，v1 断言零改动）+ `test_rag_service` 单测 **15 passed 零改动** + unit 102 passed + 回归批 A 43 passed（worker/index_run/search_cutover/office，含真实 Milvus v2 e2e）+ 回归批 B **118 passed / 2 failed**（2 条为 `test_document_catalog_api` **既有基线红**——匿名 clearance 环境敏感，stash 复核同红，与本任务无关） |
| **T7 收口全量（本报告）** | 后端 12 集合 **123 passed / 2 failed**（1379.75s = 22:59，串行单进程 + 真实 PG `qa_metadata_test_sdd` + 真实 Milvus）；2 条 = `test_document_catalog_api::{test_create_get_roundtrip, test_list_filter_by_security_level}` **既有基线红**（Task 2/Task 8 同源）；前端 `npx vitest run` **293 files / 2896 tests passed**（本批零前端改动）；ruff（31 改动文件）净新增 **3 条 B008**（`Depends()` 作默认值 = 全仓 869 处既有 FastAPI 惯例，仓内无 ruff 门禁） |
| **T7 修复轮 1（语料口径开关）** | 新增 `test_eval_corpus_scope.py` **19 passed**（expr 构造 + **注入防护** + 默认口径 expr 逐字不变）；`test_milvus_document_fields.py` 追加 **5 例**（**真实 Milvus**：非语料文档不参与检索 / 无口径时行为不变 / 与密级口径正交）—— **并入既有文件而非新建**：integration 的 CI 分片是「排序后下标 mod N」（`ci_shard.py` 的稳定哈希只用于 unit）⇒ 新增 integration 文件会把 380+ 文件整体挪分片（仓内已记录的雷）；`test_run_eval.py` **21 passed**（含新增 6 例：口径透传、默认不变、**门槛与五种退出码语义 0/1/2/3/4 逐一不变**）；向量域 14 集合回归（12 集合 + 上述 2 文件）串行单进程全绿；ruff 改动 6 文件 **净新增 0**（`rag_service.py` 的 8 条与 base commit 逐条相同，仅行号位移） |
| **A5 切换验证（本报告）** | **v2 态两次真跑逐项 = 基线**（零退步）：hit@3 **0.9876543209876543** / hit@5 **1.0** / mrr **0.9839506172839506** / pageHitRate **1.0** / negativeRejectRate **1.0**（基线 `run-20261201T061314Z.json` 五项**完全相等**）；归档 `results/run-20261203T161109Z.json`、`results/run-20261203T161116Z.json`（均 passed=true / corpus=55 / cases=85 / sampleCount=81）。v1 对照三项低于基线（hit@5=0.987654 / mrr=0.974486~0.976680 / negrej=0.75），**四重实证归因为共享 v1 集合的环境污染**（21 篇非语料文档 / 1297 行抢占 top-10），**非批 3b 回归**：① base commit `697417d5` 同集合状态跑出**逐字节相同**的 v1 数字 ② v1 路径代码逐字等价（rag_service v1 体仅差尾部空行；`searchDocumentChunks` 密级 expr 抽成共享 `_securityExpr` 语义同；v1 切分器重构后随机 400 组 **400/400 相同**）③ **语料口径下 v1 精确复现基线五项**（`document_id in [55篇]` 限定检索）④ 基线在本地 `retrieval_eval_run` 表**无对应行**且本机历史行 negrej 恒 0.75 ⇒ 基线为「集合仅含语料」口径 |

## 7. 安全审查

未单独触发 security-reviewer 流程（无鉴权面改动；回退端点照 reassign-template 的 admin 形态 `requireAdmin` + ACL 先行）。结论 **LOW（无 CRITICAL/HIGH）**：

- 回退/发布编排全部参数化 SQL；Milvus 表达式沿用既有 int 强转防注入。
- fail-closed：v2 态无 session / 指针 NULL / 过期批次一律空结果（宁空勿错）。
- 临时冒烟账号 DB 直插 + 验证后 DELETE，未触碰任何既有用户。

## 8. 部署验证

**迁移**：dev 库（qa_metadata @5433）`alembic upgrade head` → **0191 (head)**（本批 Task 7 执行；0189→0190→0191 逐级实测）；测试库 qa_metadata_test_sdd 已在 0191。

**容器冒烟（2026-12-03 实测，Task 7）**：

- **镜像重建**：runbook「构建雷」五步手法（本地 registry 承接 base + 去 `# syntax=` 首行 + `--build-arg RUNTIME_BASE`）⇒ **BUILD_EXIT=0**；`.dockerignore` 已含 `backups/`（47G context 雷已拆）。进镜像 grep **7/7 全命中**：`verifyAndPublishIndexRun`(9 文件) / `searchDocumentChunksV2`(6) / `rollbackToVerifiedRun`(3) / `document_sync_index_service`(4) / `openShadowRunGuarded`(2) / `shadowWriteV2Guarded`(3) / `persistParseRun`(8) + 迁移 0190/0191。
- **真样本上传 → 发布链 → 指针**：临时账号 `smoke_b3b_t7`（DB 直插 users+user_roles(admin)，**验后删**）。⚠️ `scripts/eval/samples/` 6 篇全部已入库（内容哈希唯一索引撞 409）⇒ 新建唯一内容 xlsx。`POST /documents/upload-async`（Idempotency-Key / parseProfile=AUTO / processingMode=INDEX）⇒ `{"id":286,"documentId":"SMOKE-B3B-T7-XLSX","jobId":16,"processingStatus":"QUEUED"}`；Worker 消费 ⇒ job 16 **SUCCEEDED**（stage=INDEX, durationMs=8173），**index_run id=8 state=VERIFIED**（version_id=29 / parse_run_id=14 / expected=written=1），**catalog.published_index_run_id=8**（指针 CAS 前进，Worker 日志实证 `SET published_index_run_id = $1 AND (published_index_run_id IS NULL OR <= $1)` 命中）。
- **开关两态**：v1 态 5 条命中、`chunk-0` 旧口径、无溯源字段；**v2 态命中该文档且 `chunk_id=v29r1s0001` + `index_run_id=8`** + `section_name` 直出。v2 态**只返 1 条** = 其余文档指针 NULL 被 **fail-closed 丢弃**（宁空勿错，正确）；切回 v1 ⇒ 复原 5 条 / 旧口径（**开关默认 v1 的红线成立**）。
- **清理**：`DELETE /documents/286` ⇒ 204 ⇒ DB catalog/index_run 级联清 + v1 清零 + v2 影子清零；临时账号 users/user_roles/user_sessions 全删（**未触碰任何既有用户**）。⚠️ 清理结论需**延迟复查**（当场查得已清零，事后复查见 §9 挂账的 segment 可见性窗口）。

**A5 切换验证（v2 态，Task 7）**：

- **操作纪律（必按序）**：`--purge-corpus` → `{"purged": 45, "minioSourceRetained": true}`（MinIO 源对象按红线保留）→ `--seed-corpus` ⇒ **55 篇全齐**（golden 全 55 篇、corpus 文件无缺失，brief 预警的「缺 golden 041-050」未发生）→ 真链补齐实测 **55 版本行 / 55 个 index_run VERIFIED / 55 个非空 published_index_run_id** ⇒ **v2 态语料可见率 100%**（对照：不 purge/reseed 的上限仅 0.185）。
- **两次 v2 态真跑**（`DOCUMENT_VECTOR_COLLECTION=v2`）：

  | 指标 | 基线 `run-20261201T061314Z.json` | v2 第 1 次 | v2 第 2 次 | 判定 |
  |---|---|---|---|---|
  | hit@3 | 0.9876543209876543 | 0.9876543209876543 | 0.9876543209876543 | ✅ 相等 |
  | hit@5 | 1.0 | 1.0 | 1.0 | ✅ 相等 |
  | mrr | 0.9839506172839506 | 0.9839506172839506 | 0.9839506172839506 | ✅ 相等 |
  | pageHitRate | 1.0 | 1.0 | 1.0 | ✅ 相等 |
  | negativeRejectRate | 1.0 | 1.0 | 1.0 | ✅ 相等 |

  归档：`backend/scripts/eval/results/run-20261203T161109Z.json`（第 1 次）、`run-20261203T161116Z.json`（第 2 次）；均 passed=true / corpus=55 / cases=85 / sampleCount=81。⇒ **零退步，切换验收通过**。
- **修复轮 1：语料口径开关 `--corpus-only` 实测**（同环境、同语料；v1 态此前受环境污染）：

  | 口径 | hit@3 | hit@5 | mrr | pageHitRate | negrej | 逐项 vs 基线 |
  |---|---|---|---|---|---|---|
  | v1 + `--corpus-only` | 0.987654 | 1.0 | 0.983951 | 1.0 | 1.0 | ✅ **逐项相等** |
  | v2 + `--corpus-only` | 0.987654 | 1.0 | 0.983951 | 1.0 | 1.0 | ✅ **逐项相等** |
  | v1 无口径（环境污染对照） | 0.987654 | 0.987654 | 0.976680 | 1.0 | 0.75 | ❌ 三项低于基线 |

  归档：`run-20261203T230907Z.json`（v1+口径）、`run-20261203T230918Z.json`（v2+口径），两者 `corpusOnly=true`。⇒ **口径开关让 v1 与 v2 都精确复现基线**；口径只改检索范围，**不改指标定义 / 不改 `thresholds.json` / 不改退出码语义**（0/1/2/3/4），开关**默认关闭** ⇒ 生产检索路径逐字不变。
- **终审修复轮：I-1 provenance 闭合 + 干净树重跑**：230907Z/230918Z 两档是**脏树**跑的（gitSha=95b86941 不含 corpusOnly 功能代码）⇒ 归档新增 **`gitDirty`**（`git status --porcelain` 非空即 true，取证失败 fail-closed 按脏）与 **`vectorCollection`**（`DOCUMENT_VECTOR_COLLECTION` 现值）两字段（`run_eval.py`）。干净树（HEAD=581979cc）重跑两次验收：

  | 口径 | gitDirty | vectorCollection | hit@3 | hit@5 | mrr | page | negrej | vs 基线 |
  |---|---|---|---|---|---|---|---|---|
  | `run-20261204T011829Z.json`（v1+口径） | **false** | v1 | 0.987654 | 1.0 | 0.983951 | 1.0 | 1.0 | ✅ 逐项相等 |
  | `run-20261204T011846Z.json`（v2+口径） | **false** | v2 | 0.987654 | 1.0 | 0.983951 | 1.0 | 1.0 | ✅ 逐项相等 |

  旧档不删（保留作「脏树档」反面教材）；**跨环境对差先比 `gitDirty` / `vectorCollection` / `corpusOnly` 三项**。
- **v1 对照（切换前行为基线）**：hit@3=0.987654 / pageHitRate=1.0 与基线一致；**hit@5=0.987654**（−1 例）/ **mrr=0.974486~0.976680** / **negativeRejectRate=0.75**（1 例负样本 top score 越过 0.5 阈值）低于基线。**四重实证归因为环境污染、非代码回归**（详见 §6 表 + task-7-report §5）：base commit 同集合状态**逐字节相同**的 v1 数字 / v1 路径代码**逐字等价**（rag_service v1 体仅差尾部空行、密级 expr 抽成共享 `_securityExpr` 语义同、v1 切分器重构后 400/400 相同）/ **语料口径下 v1 精确复现基线五项**（限定 `document_id in [55 篇]`）/ 基线在本地 `retrieval_eval_run` 表**无对应行**且本机历史行 negrej 恒 0.75 ⇒ 基线为「集合仅含语料」口径。**共享 v1 集合混有 21 篇非语料文档 / 1297 行**（`SAMPLE-EVAL-*`、`DOC-784B23A7F7A5` 等）抢占 top-10：负样本 n-003 的 top1 被 `DOC-784B23A7F7A5`（采购与供应商控制程序.pdf，0.5147）占据；提高 HNSW `ef`（64→256→1024）结果不变 ⇒ 非近似误差，是集合内容差异。**v2 态天然免疫**（指针 fail-closed 丢弃指针 NULL 的非语料文档）。

## 9. 关联

- 设计稿：`docs/superpowers/specs/2026-12-03-batch3b-publish-and-retrieval-cutover-design.md`（用户裁决：开关直切 / 保留最近 2 批 / A5 对基线零退步）；计划：`docs/superpowers/plans/2026-12-03-batch3b-publish-and-retrieval-cutover.md`
- wiki：`Harness/wiki/document-pipeline.md`（批次表 3b 行 + 「发布与检索切换（批 3b）」节）；构建雷实操：`Harness/wiki/operations-runbook.md`「构建雷」节
- SDD 台账：`.superpowers/sdd/2026-12-03-batch3b-publish-and-retrieval-cutover/`（progress.md 逐任务留痕 + 8 份 review diff）
- MEMORY：`qa-system-batch3b-retrieval-cutover.md`（MEMORY.md 已加索引行）
- **挂账台账（收口 SSOT）**：
  - **产品签核①：REINDEX 主路径语义**——`REINDEX` 仍为完整管线（批 2a 审计链断言未动），INDEX-only 是新 kind `REINDEX_INDEX`；UI 是否采纳新 kind 或授权改批 2a 断言，待产品拍板（附：REINDEX_INDEX 恒取当前活动版本，换版后对旧版本触发不可达——per-version 触发面待需求）。
  - **产品签核②（运维时序）：回填 ≠ 发布**——`runBackfillV2` 只写 WRITTEN 不调发布链 ⇒ 存量目录 v2 覆盖率在「回填后、再索引前」为 0；切 v2 前运维须显式重发布或等下次 INDEX（Task 3 CAS 用例 4/Task 5 用例 2 钉死语义）。
  - **挂账（Low，T2）×3**：0190 docstring「NULL 行不动」措辞与实况偏差窗口；对称性测试正则首匹配脆弱（按赋值行抽串更稳）；document_service 经兼容层取类顺手直连。
  - **挂账（Low，T4）×4**：milvus_document_search docstring「15 字段」实为 14（笔误）；小比例丢弃无逐条日志（index_run_id 溯源可回查）；stub 旧批 newRunId-1 捏造（e2e 全真覆盖）；v2 态 session=None 从原样返回收紧为空结果（fail-closed 刻意）。
  - **挂账（Medium，T6）×2（接受，安全侧）**：sweep 与 `_completeIndexRun` 低概率终态互盖（error_code 可能残留）；v2 反查 16384 单文档上限（run 级删除多删无 harm）。
  - **挂账（Task 5）**：worker 764 行（Task 8 拆分后，原「894 顶格」已消解——终审 M-3 订正）；回退后状态粘性（再前进需更大 run id 新批次——`<=` 前进守卫对更小 run id 恒假）。
  - **挂账（T8）**：① 同步上传现为该目录**建版本行**（`published_version_id` 立设）——「有原件的目录都有版本行」不变量落地，异步换版路径不受影响（换版仍走 PENDING 新版本）；② 同步路径的时序与 Worker 不同（v1 写 → catalog → 版本/parse_run → v2 写），因目录行必须在 v1 写之后建（否则 Milvus 失败留半成品 + 重传撞 content_hash 409 无法重试）——parse_run 落盘失败时 v1 已写（v1 可检索、真链缺失）。
  - **挂账（T8，Medium，版本归属略粗 + sha256 脱钩——带触发条件与人工处置）**：
    - **触发条件**：目录**已存在版本行**（异步上传 / 换版 / 之前的同步上传）⇒ 同步路径复用**最新**一行版本（含异步换版在飞的 PENDING 版本）⇒ 批次的版本归属可能与「版本行描述的原件」不是同一份内容（版本元数据略粗）。
    - **失败安全（代码已实现）**：复用行的 `sha256` 与当前目录内容哈希**都存在且不一致** ⇒ 整链跳过（不落 parse_run / 不写 v2 / 不发布，只 warning）。否则会出现「版本行描述 FILE_A、块却是 FILE_B ⇒ Worker 按活动版本 source_key 读源 ⇒ 后续 REINDEX 读回 FILE_A 而指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**」。⚠️ 不就地改写复用行的 source_key/sha256（会反向污染换版的 PENDING 版本，比现状更糟）。
    - **人工处置**：看到该 warning ⇒ 走**异步换版**（`POST /documents/{id}/versions` + Worker 管线）重跑该文档，别用手动向量化硬顶（换版在飞/失败时手动向量化会持续跳过：v1 照常、v2 不可见）。
    - **并发换版窗口**：目录存在更新的版本行时，指针 CAS 的 `MAX(version.id)` 守卫恒假 ⇒ 批次 VERIFIED 但 `published=False`（指针不前进，失败安全）⇒ 靠「VERIFIED 但 published=False」计数监控位发现。
  - **挂账（T8，A5 语料口径——「自动真链」仅对全新播种成立）**：实测事实（审查员亲测本地 qa_metadata）：**45 篇** `DOC-EVAL-*` 目录、**0 版本行**、**0 `published_index_run_id`**；golden 共 **55 篇**（另 10 篇从未播种）⇒ `run_eval.py --seed-corpus` 对那 45 篇**幂等跳过**（`run_eval.py:523` 按编号跳过已存在目录）⇒ **v2 态是「10 篇可见 + 45 篇不可见」的混合态**（45 篇无版本行无指针 ⇒ fail-closed 丢弃）。**量化（复审员算）**：85 个评测用例中 **66 例只命中那 45 篇**（v2 态不可见）、**15 例只命中可见的 10 篇** ⇒ **v2 态命中率上限 0.185**（门槛 0.933）⇒ 若不先 purge/reseed 直接跑，**v2 态 A5 将远低于门槛**（不是「部分退步」而是大面积不达标，极易被误判为回归）。**Task 7 操作单（批量/脚本化路径）**：`--purge-corpus` → `--seed-corpus` → `--run`。**补链路径不止一条**：手动向量化（`vectorizeDocument`）在源对象齐备时**也能补出真链 + 指针**（复审员探针实测：清成「0 版本行/0 指针」形态后手动向量化 ⇒ VERSION ROWS: PUBLISHED sha256==content_hash / INDEX RUNS: VERIFIED parse_run_id=2 / POINTER: 2；45 篇 MinIO 源对象 45/45 stat 成功）——但批量场景（45 篇）建议走 purge→reseed（脚本化、可重复、不依赖逐篇 ACL 放行）。**回填脚本救不了**（`_resolveCandidate` 要求 `published_version_id` + READY parse_run，二者皆无，且回填只写 WRITTEN 不发布 ⇒ 指针不前进）。**监控位建议**：cutover 期监控「VERIFIED 但 `published=False` 的批次计数」。
  - **挂账（Task 7，A5 语料口径实测闭环 —— 上条「10 篇可见 + 45 篇不可见」的混合态已消除）**：按操作单 `--purge-corpus`（清 45 篇，MinIO 源对象保留）→ `--seed-corpus`（**55 篇全齐**，golden 全 55 篇、corpus 文件无缺失）⇒ 真链补齐实测 **55 版本行 / 55 个 index_run state=VERIFIED / 55 个非空 `published_index_run_id`** ⇒ **v2 态语料可见率 100%**（对照混合态上限 0.185）。**v2 态两次真跑逐项 = 基线**（见 §8 表）⇒ **切换验收通过**。⚠️ 该结论**依赖 purge→reseed 前置**：存量目录不 purge 直接跑仍是 0.185 上限。
  - **挂账（Task 7 修复轮 1 已闭合，A5 基线的环境前提 + 语料口径开关）**：基线存档 `run-20261201T061314Z.json` 的五项是「**集合内仅含 55 篇语料**」口径下的数；共享 dev 环境的 v1 集合混有 **21 篇非语料文档 / 1297 行**（`SAMPLE-EVAL-*`、`DOC-784B23A7F7A5`、`DOC-WIKI-*` 等历史文档）⇒ **共享集合口径的 run 与基线不可逐字比较**（本批 v1 对照 hit@5=0.987654 / negrej=0.75）。**已实施闭合**：① `run_eval --corpus-only` 开关把检索范围**在 Milvus 侧**限定在 golden 语料集合内（`document_id in [...]`，**不是命中后过滤**——后者非语料文档已占满 top-K，语料文档被挤出窗口 ⇒ 指标依旧漂移）⇒ **v1 与 v2 都精确复现基线五项**（实测 hit3=0.9877 / hit5=1.0 / mrr=0.9839 / page=1.0 / negrej=1.0）；② 每次归档新增 **`corpusOnly`** 标记 ⇒ **跨环境对差先比这一项**（口径不同的两次 run 不可直接比较）；③ 口径只改检索范围，**不改指标定义、不改 `thresholds.json`、不改退出码语义**（0/1/2/3/4）；④ 默认**关闭** ⇒ 生产检索路径逐字不变（`document_ids` 缺省 ⇒ expr 与现状一致）。实现：`milvus_document_search._documentIdsExpr`（白名单校验防 Milvus expr 注入）+ `_combineExprs`（与密级 expr 正交）+ `rag_service.searchDocuments(document_ids=)` 透传 + `run_eval --corpus-only`。**仅评估侧使用，生产检索不传**。
  - **挂账（Task 7，Medium，v2/v1 影子删除的 segment 可见性窗口）**：`deleteDocumentChunksV2ByRun`（按 `index_run_id` 删）对「**已写入但 segment 未 sealed**」的行，在随后的**批量 insert** 之后可能**重现**（受控复现：删后 0 行 → 批量 insert 50 行 → 原行重现；同款语义下 v1 侧 `deleteDocumentChunks` 也会漏删 ⇒ purge→reseed 后 19 篇语料出现同 `(document_id, chunk_id)` 重复行，已按「同 (doc,chunk_id) 保留 id 最大者」去重 23 行、只删重复保留全部唯一行）。**同批的 `_deleteV2ShadowChunks`（按 document_id 反查 run）实测可靠**（insert→删→等 5/15/30s 恒 0 行）⇒ 建议 v2 影子清理优先走 document_id 口径，或删除前 flush + 复查。**运维纪律**：删除后**延迟复查**，不靠「删完即查」下结论（本批冒烟即出现「当场查得已清零、事后复查重现」）。
  - **产品签核③：v1 集合下线时机（批 3c 前置）**：v2 态两次真跑已证明与基线零退步且**天然免疫**非语料文档污染（指针 fail-closed）⇒ v1 双写维持至 v2 观察期结束的既定排期可维持；**但「v1 态在共享集合下指标低于基线」的环境事实需产品知晓**（不影响 v1 用户可见行为——v1 集合内容与用户上传一致，只是混有历史文档）。
  - **挂账（Task 7 修复轮 1，Low，DB 行缺口径标记）**：`corpusOnly` 目前只落在**归档 JSON**（`scripts/eval/results/run-*.json`）⇒ 跨环境对差看归档即可判定口径；但 `retrieval_eval_run` **DB 行**没有对应列 ⇒ 只读页（`/api/v1/retrieval-evals`）展示的历史行**看不出当时口径**（既有 13 行均为「全集合口径」）。补列需迁移（`0192`）+ ORM + 只读 API + 前端类型 ⇒ 超出本批「零前端改动」边界 ⇒ **留待后续批**：届时给 `retrieval_eval_run` 加 `corpus_only` 布尔列（存量回填 false），只读页在两次 run 口径不一致时给出提示。**本批口径入档靠归档 JSON 的 `corpusOnly` 字段**（已在 §8 表列出）。
  - 既有挂账延续：parseConfigHash 指纹漂移；哨兵 run_no 取号竞态；reset_milvus_collections.py 硬编码进 SSOT 收尾批；pymilvus 3.0.1 ORM 全线 deprecation。
