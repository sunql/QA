# 变更：2026-12-03-batch3b-publish-and-retrieval-cutover

- **日期**：2026-12-03
- **作者**：Claude / 7 任务批次（协调员派发，任务 1-6 各配独立审查 + 修复轮，Task 7 A5 切换验证 + 收口）
- **Phase**：文档域 · 发布链与检索切换 v2（批 3b / 批 3 第二阶段）
- **状态**：in-review（终审通过后切 done）
- **关联变更**：[2026-12-02-batch3a-versioned-vector-foundation](../2026-12-02-batch3a-versioned-vector-foundation/summary.md)（v2 集合/index_run/影子写底座，挂账台账本批逐项收敛）
- **迁移版本**：`0190_publish_pointer_and_states.py`、`0191_job_kind_column.py`
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-batch3b-retrieval-cutover.md`（已登记进 MEMORY.md 索引）
- **分支**：`feat/batch3b-retrieval-cutover`（base `697417d5`，本批 7 个提交 `c7b09ca1`…`b35dd2ce`，全部审查收口）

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
| **T7 收口全量（本报告）** | 待填：12 集合后端集成 + 前端 vitest + ruff 净新增 |
| **A5 切换验证（本报告）** | 待填：v2 态两次 run 数字对照基线 |

## 7. 安全审查

未单独触发 security-reviewer 流程（无鉴权面改动；回退端点照 reassign-template 的 admin 形态 `requireAdmin` + ACL 先行）。结论 **LOW（无 CRITICAL/HIGH）**：

- 回退/发布编排全部参数化 SQL；Milvus 表达式沿用既有 int 强转防注入。
- fail-closed：v2 态无 session / 指针 NULL / 过期批次一律空结果（宁空勿错）。
- 临时冒烟账号 DB 直插 + 验证后 DELETE，未触碰任何既有用户。

## 8. 部署验证

**迁移**：dev 库（qa_metadata @5433）`alembic upgrade head` → **0191 (head)**（本批 Task 7 执行；0189→0190→0191 逐级实测）；测试库 qa_metadata_test_sdd 已在 0191。

**容器冒烟（2026-12-03 实测，Task 7）**：待填。

**A5 切换验证（v2 态，Task 7）**：待填。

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
  - **挂账（Task 5）**：worker 894 行顶格（下批瘦身 `_executePipeline`/快照装载迁出）；回退后状态粘性（再前进需更大 run id 新批次——`<=` 前进守卫对更小 run id 恒假）。
  - **挂账（T8）**：① 同步上传现为该目录**建版本行**（`published_version_id` 立设）——「有原件的目录都有版本行」不变量落地，异步换版路径不受影响（换版仍走 PENDING 新版本）；② 同步路径的时序与 Worker 不同（v1 写 → catalog → 版本/parse_run → v2 写），因目录行必须在 v1 写之后建（否则 Milvus 失败留半成品 + 重传撞 content_hash 409 无法重试）——parse_run 落盘失败时 v1 已写（v1 可检索、真链缺失）。
  - **挂账（T8，Medium，版本归属略粗 + sha256 脱钩——带触发条件与人工处置）**：
    - **触发条件**：目录**已存在版本行**（异步上传 / 换版 / 之前的同步上传）⇒ 同步路径复用**最新**一行版本（含异步换版在飞的 PENDING 版本）⇒ 批次的版本归属可能与「版本行描述的原件」不是同一份内容（版本元数据略粗）。
    - **失败安全（代码已实现）**：复用行的 `sha256` 与当前目录内容哈希**都存在且不一致** ⇒ 整链跳过（不落 parse_run / 不写 v2 / 不发布，只 warning）。否则会出现「版本行描述 FILE_A、块却是 FILE_B ⇒ Worker 按活动版本 source_key 读源 ⇒ 后续 REINDEX 读回 FILE_A 而指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**」。⚠️ 不就地改写复用行的 source_key/sha256（会反向污染换版的 PENDING 版本，比现状更糟）。
    - **人工处置**：看到该 warning ⇒ 走**异步换版**（`POST /documents/{id}/versions` + Worker 管线）重跑该文档，别用手动向量化硬顶（换版在飞/失败时手动向量化会持续跳过：v1 照常、v2 不可见）。
    - **并发换版窗口**：目录存在更新的版本行时，指针 CAS 的 `MAX(version.id)` 守卫恒假 ⇒ 批次 VERIFIED 但 `published=False`（指针不前进，失败安全）⇒ 靠「VERIFIED 但 published=False」计数监控位发现。
  - **挂账（T8，A5 语料口径——「自动真链」仅对全新播种成立）**：实测事实（审查员亲测本地 qa_metadata）：**45 篇** `DOC-EVAL-*` 目录、**0 版本行**、**0 `published_index_run_id`**；golden 共 **55 篇**（另 10 篇从未播种）⇒ `run_eval.py --seed-corpus` 对那 45 篇**幂等跳过**（`run_eval.py:523` 按编号跳过已存在目录）⇒ **v2 态是「10 篇可见 + 45 篇不可见」的混合态**（45 篇无版本行无指针 ⇒ fail-closed 丢弃）。**量化（复审员算）**：85 个评测用例中 **66 例只命中那 45 篇**（v2 态不可见）、**15 例只命中可见的 10 篇** ⇒ **v2 态命中率上限 0.185**（门槛 0.933）⇒ 若不先 purge/reseed 直接跑，**v2 态 A5 将远低于门槛**（不是「部分退步」而是大面积不达标，极易被误判为回归）。**Task 7 操作单（批量/脚本化路径）**：`--purge-corpus` → `--seed-corpus` → `--run`。**补链路径不止一条**：手动向量化（`vectorizeDocument`）在源对象齐备时**也能补出真链 + 指针**（复审员探针实测：清成「0 版本行/0 指针」形态后手动向量化 ⇒ VERSION ROWS: PUBLISHED sha256==content_hash / INDEX RUNS: VERIFIED parse_run_id=2 / POINTER: 2；45 篇 MinIO 源对象 45/45 stat 成功）——但批量场景（45 篇）建议走 purge→reseed（脚本化、可重复、不依赖逐篇 ACL 放行）。**回填脚本救不了**（`_resolveCandidate` 要求 `published_version_id` + READY parse_run，二者皆无，且回填只写 WRITTEN 不发布 ⇒ 指针不前进）。**监控位建议**：cutover 期监控「VERIFIED 但 `published=False` 的批次计数」。
  - 既有挂账延续：parseConfigHash 指纹漂移；哨兵 run_no 取号竞态；reset_milvus_collections.py 硬编码进 SSOT 收尾批；pymilvus 3.0.1 ORM 全线 deprecation。
