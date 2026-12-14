# P0-02.T01 文档版本 / 索引运行 / 发布指针状态机盘点

基线：`a2b13766`（`feat/p002-phase-b`，自 `feat/p009-b3-t03` 拉出）。
路径均相对 `backend/`。

状态常量：

- `DocumentVersion`：`PENDING / PUBLISHED / SUPERSEDED` — `app/domain/document_pipeline_models.py:179-181,219-222`
- `DocumentIndexRun`：`PENDING / WRITING / WRITTEN / VERIFIED / RETIRED / FAILED` — `app/domain/document_index_models.py:31-38,60`；迁移六值 CHECK `alembic/versions/0190_publish_pointer_and_states.py:31,74-77`
- `DocumentCatalog.status`：`ACTIVE / EXPIRED / ARCHIVED` — `app/domain/models.py:2189-2196`
- `DocumentProcessingJob.state`：`QUEUED / LEASED / RUNNING / SUCCEEDED / FAILED` — `document_pipeline_models.py:77-80`（`RUNNING` 无写入者，见 §11）
- Parse run：`PENDING / READY / FAILED` — `document_pipeline_models.py:246-248`
- v1/v2 开关：`DOCUMENT_VECTOR_COLLECTION` 默认 `v1` — `app/config.py:88-90`

## 1. 目录行与两个发布指针

| 转换 | 对象 | 写入者（file:line） | 事务边界 | 触发 | 重试/失败 |
|---|---|---|---|---|---|
| 无 → ACTIVE | document_catalog | `app/api/v1/documents.py:1209-1226` | 调用方 HTTP 会话，`commit` `:1299`（与 intent/job/version 同事务） | `POST /documents/upload-async` | 唯一键冲突 → 回滚/补偿删原件 `:1300-1337` |
| 无 → ACTIVE | document_catalog | `app/services/document_service.py:338-393` | 自身 `commit` `:391`；v1 向量先写 `app/services/rag_service.py:281-287` | `POST /documents/upload` | 重复哈希 Conflict；IntegrityError 回滚 `:371-381` |
| `published_version_id` NULL → id | catalog | `documents.py:1274-1275` | 同上传事务 | ARCHIVE_ONLY 上传（无 job） | 无 |
| `published_version_id` NULL → id | catalog | `app/services/document_sync_index_service.py:156-159,178-179` | 调用方会话，显式 `commit` | 同步上传 / 手动向量化 | sha 不一致返回 None ⇒ 跳过整链 `:145-155` |
| `published_version_id` 旧 → 新 + 目录投影 | catalog 多列 | 投影 SQL `app/workers/document_worker.py:230-247`，由 `:277-290` 执行 | `finishJob` 同事务，`commit` `:349`，lease 守卫 `:163-172` | Worker 成功且 `pipelineResult.publish` 非空 | 版本 CAS 0 行 ⇒ 整段 no-op `:265-272`；lease 失效回滚 `:338-340` |
| `published_index_run_id` NULL/旧 → 新 | catalog | `app/services/document_index_publish_service.py:313-335`；CAS SQL `:82-95` | 发布链**自有会话**；VERIFIED 与指针 CAS 同事务，`commit` `:334` | `verifyAndPublishIndexRun`（gate `document_version_publish_gate.py:108-113` / 同步链 `document_sync_index_service.py:320-322`） | CAS 0 行 ⇒ 仍 VERIFIED 但不发布 `:322-335`；守卫：单调 `<=` + run 版本 = MAX(version.id) |
| `published_index_run_id` 旧 → 更旧 VERIFIED | catalog | `document_index_publish_service.py:449-474`；CAS `:413-421` | 自有会话，`commit` `:474` | `POST /documents/{id}/index-runs/rollback`（`api/v1/document_jobs.py:338-362`） | CAS 0 行 ⇒ Conflict 409 `:470-473`；目标校验 `:488-562` |
| 指针 → NULL | 两个指针 | `document_service.py:525-529`（version）、`:604-614`（index run） | 删除事务，`commit` `:667` | `DELETE /documents/{id}` | 无（RESTRICT 先清指针） |
| ACTIVE → EXPIRED/ARCHIVED | catalog.status | `document_service.py:395-428`（通用 setattr `:405-407`） | 调用方会话 | `PUT /documents/{id}` | **不清向量/图/索引**；无独立「停用」函数 |
| `vectorized_at` NULL → now | catalog | Worker `document_worker.py:196-202`（`:342-344` 执行）；同步 `document_service.py:316/335` | Worker：finishJob 事务；同步：目录 commit | Worker 成功 / 同步导入 | 无独立重试；lease 丢弃陈旧写入 |

迁移：v1 指针 0176 建列并回填（`:85-111`）；v2 指针 0190 建列**不回填**（`:64-80`）。

## 2. DocumentVersion 生命周期

| 转换 | 写入者 | 事务边界 | 触发 | 重试/失败 |
|---|---|---|---|---|
| 无 → PENDING | `documents.py:1256-1273` | 上传事务 `commit:1299` | upload-async INDEX | 整事务回滚 |
| 无 → PUBLISHED + 指针 | `documents.py:1256-1275` | 同上 | ARCHIVE_ONLY | 无 worker |
| 无 → PUBLISHED | `document_sync_index_service.py:161-180` | 调用方会话，`flush:177`、指针 `:178`、`commit:179` | 同步上传/手动向量化 | `ensureSyncVersion` 可返回 None |
| 无 → PENDING | `api/v1/document_versions.py:464-475` | 与 intent+job 同事务 `commit:501` | `POST /documents/{id}/versions` | 活跃 job 去重 `:399-410`；同字节守卫 `:417-429` |
| PENDING → SUPERSEDED | `document_versions.py:444-452` | 同上 | 登记新变更版本 | 旧 PUBLISHED 不动 |
| PENDING → PUBLISHED | `document_worker.py:211-217`（`:265-272` 执行） | finishJob 同事务 `commit:349`，lease 守卫 | Worker 成功且版本发布到期 | CAS 0 行 no-op |
| PUBLISHED → SUPERSEDED | `document_worker.py:220-227`（`:273-276`） | 同上 | 同上 | 仅新版本 CAS 成功后执行 |
| 行删除 | `document_service.py:661-665` | 删除事务 | DELETE 文档 | RESTRICT 顺序 |

有效时间闸门只决定「是否写 v1 / 是否翻指针」，不改 `effective_at`；`gatedVersionPublish` 对非 PENDING / 未到期返回 None（`document_version_publish_gate.py:48-65`）。

## 3. Parse run（索引链的支撑状态）

| 转换 | 写入者 | 事务边界 | 触发 |
|---|---|---|---|
| 无 → PENDING | `document_parse_persistence.py:146-190`（`:176-185` 插入） | **独立短事务**，块写入前 `commit:185` | Worker `_persistParseRun`（`document_worker.py:432-475,558-573`）/ 同步 `:183-226` |
| PENDING → READY | `document_parse_persistence.py:224-254`（`:253`） | 与块/原件同事务，`commit:254` | 块落库后 |
| PENDING → FAILED | `document_parse_persistence.py:269-311`（仅当重读仍 PENDING `:300-306`） | 独立短事务 `commit:311` | 持久化失败 | 
| READY 保留 | 同上（fuzzy-commit 守卫 `:272-304`） | 独立事务 | 失败事务实际已落地时 |

## 4. DocumentIndexRun 核心状态机

| 转换 | 写入者 | 事务边界 | 触发 | 重试/失败 |
|---|---|---|---|---|
| 无 → PENDING | `document_index_service.py:555-565` | **自有会话**，`flush` 取 id 后 `commit:565` | 共享核 `splitAndOpenIndexRun`（`:155-176`）：worker / 同步 `openShadowRunGuarded` / 回填 | `run_no` 读后插（`:310-351`）；唯一冲突：worker/同步按 SKIPPED（`:291-307`），回填抛出 |
| PENDING → WRITING | `document_index_service.py`（`_openIndexRun` 第二段） | 第二个自有事务 | 同上 | **P0-02 T03 已改条件更新**（`WHERE state='PENDING'`）；0 行 ⇒ 批次已被终结 ⇒ 中止（不再盲目写回 WRITING） |
| PENDING/WRITING → FAILED（`INDEX_RUN_STALE_SUCCEDDED`） | `document_index_publish_service.py:594-626` | 自有会话，select+update+commit `:620`；异常吞掉 | 每次 `_openIndexRun` 前（`document_index_service.py:549-552`） | best-effort；不扫 NULL 版本/跨版本孤儿 |
| 任意 → FAILED（`INDEX_V2_PREP_FAILED`） | `:164-176` → `markIndexRunFailed`（`document_index_service.py:602-632`） | 自有会话 `commit:625`，异常吞 | 哨兵 run 进发布链 | 终态，无重试 |
| WRITING → FAILED（`INDEX_V1_WRITE_FAILED`） | `document_index_service.py:97-105` | 自有会话 | v1 Milvus 写失败 | 抛给 worker ⇒ 作业退避重试 |
| WRITING → FAILED（v2 各失败码） | 守卫 `:449-477,518-527`；统一 `:426-446` | 各自 `markIndexRunFailed` 自有会话 | v2 影子写 | 不影响 v1/作业 |
| WRITING → WRITTEN | `document_index_service.py:584-599`（`:597-598`） | 自有事务 `commit:599` | v2 写入条数 == 记录数 | **无状态 CAS**，无条件覆盖 |
| WRITTEN → VERIFIED（可带指针 CAS） | `document_index_publish_service.py:313-335` | **同一自有事务**（VERIFIED + CAS），`commit:334`；retire 之后独立事务 | 对账通过后的发布链 | CAS 0 行仍 VERIFIED 不发布；函数绝不向调用方抛 `:127-142` |
| VERIFIED → VERIFIED（幂等重发） | 同上 | 同上 | 重复发布 | CAS `<=` 幂等空写 |
| VERIFIED → RETIRED | `document_index_publish_service.py:338-402` | 自有会话 `commit:391`，Milvus 删除在 commit 之后 | 每次发布后保留最近 2 批 | 删除失败仅 warning，无重试作业 |
| WRITTEN 保持（对账失败） | `document_index_publish_service.py:267-293` | 自有会话 `commit:286-287` | 对账不齐/异常 | 计数不齐重试 3 次×2.5s；**查询异常立即返回不重试** | 
| PENDING/WRITING/RETIRED/FAILED → 不变 | `:177-184` | 不写 | 对这些状态发布 | 返回当前状态 |

## 5. 发布 / 生效闸门 / 到期晋升

| 转换 | 写入者 | 事务边界 | 触发 |
|---|---|---|---|
| 到期判定 | 纯函数 `document_version_publish_gate.py:30-45`；编排 `:68-128` | 无 DB 会话（内部调 index/publish） | Worker 全链路 `document_worker.py:636-644`；INDEX_ONLY `document_reindex_service.py:116-124` |
| 延后发布：run → VERIFIED，指针不动 | `document_version_publish_gate.py:107-113`（`deferPointer=True`；跳过 CAS `document_index_publish_service.py:322-333`） | 仅 run 状态事务 | PENDING 版本且 `effective_at > today` |
| 延后版本保持 PENDING | `gatedVersionPublish` 返回 None（`:48-65`）⇒ finishJob 跳过版本发布 | finishJob 事务 | Worker 完成未到期版本 |
| 晋升扫描 → 新建 INDEX_ONLY 作业 | `document_version_promotion_service.py:73-89`（候选 SQL `:49-70`，插入 `:174-184`） | 自有会话，逐个候选 `commit:184` | **Worker 空闲循环** `document_worker.py:689-691`，≥60s 节流（`:206-215`）；非 cron |
| 晋升作业重跑：新 run → VERIFIED → 指针 CAS | `document_reindex_service.py:65-139`（`:116-124`） | 同普通发布链；finishJob 再切版本指针 | Worker 领 `INDEX_ONLY` |
| 晋升作业完成：版本 PUBLISHED | `document_worker.py:250-290`，finishJob `:325-350` | finishJob 同事务 `commit:349` | INDEX_ONLY 且 publish 非空 |

注意：晋升**不**翻延后 run 的指针；它从同一 READY parse run **新建**一个 run 并发布，旧延后 run 留在保留窗口。

## 6. Worker 作业状态机与重试入口

| 转换 | 写入者 | 事务边界 | 触发 | 重试/失败 |
|---|---|---|---|---|
| 无 → QUEUED | `documents.py:1241-1250`、`document_versions.py:479-486`、`api/v1/document_jobs.py:209-220`、`document_version_promotion_service.py:174-184` | 各创建者提交调用方会话 | HTTP 上传/换版/作业、Worker 空闲晋升 | 唯一活跃作业约束 → 去重/409 |
| QUEUED → LEASED | `document_worker.py:85-127` | 领取事务，`runOnce` 立即 commit `:685-688` | Worker 循环 | 也回收过期 LEASED |
| LEASED → SUCCEEDED | `document_worker.py:163-172`（`:326-350`） | finishJob 同事务 `commit:349` | 执行成功 | lease token 不匹配 ⇒ 回滚丢弃产物 |
| LEASED → QUEUED/FAILED | `document_worker.py:174-194`（MAX_ATTEMPTS=3，基数 60s `:70-74`） | finishJob `commit:367` | 执行异常（非 JobLeaseLost） | 退避 `60×2^(attempt+1)`；≥3 次终态 FAILED |
| FAILED → QUEUED（手工 RETRY） | `api/v1/document_jobs.py:131-194` | 调用方会话 `commit:193` | `POST /documents/{id}/jobs` kind=RETRY | 无 FAILED 行 404；活跃作业 409 |
| 晋升被 FAILED 阻断（只读判定） | `document_version_promotion_service.py:118-148` | 自有读会话 | 自动晋升扫描 | 最新作业 FAILED ⇒ 停止自动晋升 |

## 7. 回退约束

| 转换 | 写入者 | 事务边界 | 触发 | 失败 |
|---|---|---|---|---|
| 指针 当前 → 目标 VERIFIED | `document_index_publish_service.py:424-485`；缺省目标 `:504-526`；显式 `:528-562` | 自有会话，一次事务 `commit:474` | `POST /documents/{id}/index-runs/rollback`（admin+ACL） | CAS 0 行 ⇒ 409 |
| 目标校验 | 只读 `:488-562` | 同回退事务 | 同上 | 非本目录 404；PENDING 版本 409；RETIRED/非 VERIFIED 409 |

回退**只动 v2 指针**，不改版本状态 / `published_version_id`。

## 8. 停用与删除的可见性收回

| 操作 | 写入者 | 派生数据清理 | 备注 |
|---|---|---|---|
| 状态改 EXPIRED/ARCHIVED | `document_service.py:395-428` | **无** | RAG v1/v2 检索不过滤 catalog.status（`rag_service.py:488-490,591-600`）；仅知识检索后置过滤 |
| `ai_context_enabled=false` | 同上通用更新 | 无 | 仅部分路径过滤（`knowledge/document_search.py:202-207`、`history_visibility.py`） |
| 硬删除 | `document_service.py:430-667` | v1 向量 `:451-453`；v2 按 run `:86-122,456`；Neo4j `:469,125-181`；MinIO 解析原件 `:481-494` | **先收可见性**再清指针/行（`:518-667`）；跨存储非原子，失败降级 warning |

## 9. 入口汇总

| 入口 | 路径 | 主要写入 |
|---|---|---|
| 同步上传 | `POST /documents/upload` → `rag_service.py:143-378` | v1 向量、目录、PUBLISHED 版本+指针、parse/index、发布链 |
| 异步上传 INDEX | `POST /documents/upload-async` | 目录+作业+PENDING 版本（单事务） |
| 异步 ARCHIVE_ONLY | 同上 | 目录+PUBLISHED 版本+指针，无作业 |
| 新版本 | `POST /documents/{id}/versions` | 旧 PENDING 置 SUPERSEDED；新 PENDING+QUEUED |
| 手动向量化 | `POST /documents/{id}/vectorize` → `document_vectorize_service.py:145-209` | v1 重写、同步链、发布链 |
| Worker 全链路 | `document_worker.py:478-668` | parse/READY、v1、index run、发布链、finishJob |
| Worker INDEX_ONLY | `document_reindex_service.py:65-139` | 新 run + 发布链 + finishJob |
| 空闲晋升 | `document_worker.py:689-691` → `document_version_promotion_service.py:73-89` | 到期 PENDING 版本 ⇒ INDEX_ONLY 作业 |
| 重试/重建 | `POST /documents/{id}/jobs` | RETRY 重置 FAILED；REINDEX 入队 |
| 回退 | `POST /documents/{id}/index-runs/rollback` | v2 指针 CAS |
| 删除 | `DELETE /documents/{id}` | 各存储、指针、run、版本、目录 |
| 回填 CLI | `scripts/backfill_document_embeddings_v2.py` | 只到 WRITTEN，**不发布** |

## 10. 失败码

| 码 | 写入者 | 含义 |
|---|---|---|
| `INDEX_V1_WRITE_FAILED` | `document_index_service.py:45,101-104` | v1 写失败；run 终态 FAILED，作业重试 |
| `INDEX_V2_PREP_FAILED` | `:51,576-580` | 行已落库后拆分/开 run 异常 |
| `INDEX_V2_SHADOW_WRITE_FAILED` | `:43,520-521` | v2 写入异常 |
| `INDEX_V2_RECONCILE_MISMATCH` | `:49,523-524` | 写时条数不符 |
| `INDEX_V2_CHUNK_MISALIGNED` | `:47,460-466` | v1/v2 片段错配 |
| `INDEX_V2_RECORD_BUILD_FAILED` | `:53,469-476` | 记录构建失败 |
| `INDEX_V2_EMBED_FAILED` | `document_backfill_service.py:30,94-105` | 回填 embedding 失败 |
| `INDEX_V2_PUBLISH_RECONCILE_MISMATCH` | `document_index_publish_service.py:53,249-254` | 发布对账 3 次仍不齐 |
| `INDEX_V2_PUBLISH_RECONCILE_ERROR` | `:55,237-243` | 对账查询异常（立即返回，不重试） |
| `INDEX_V2_PUBLISH_SENTINEL_REJECTED` | `:57,164-176` | 哨兵 run 拒绝发布 |
| `INDEX_RUN_STALE_SUCCEDDED` | `:570-573,612-618` | 旧非终态 run 被新 run 接替（拼写按 brief 逐字） |
| `DOCUMENT_PIPELINE_FAILED` | `document_worker.py:76,717-720` | 作业级通用失败 |
| `PARSE_PERSIST_FAILED` | `document_parse_persistence.py:38,308-310` | 解析持久化失败 |

## 11. 不变式与已知缺口（P0-02 关注点）

1. **两个发布指针、非一次原子切换**：`published_index_run_id` 在发布链内翻（`document_index_publish_service.py:313-334`），`published_version_id` 在 `finishJob` 后翻（`document_worker.py:343-349`）。代码依赖此顺序（原因见 `:71-81`）。
2. **延后发布留下「VERIFIED 但无指针」的 run**，没有任何后台任务提升同一 run；晋升会新建 run（`document_version_promotion_service.py:73-89`）。
3. **晋升依赖 Worker 空闲**（`document_worker.py:689-691`，≥60s 节流）；最新作业 FAILED 时自动晋升永久阻断，除非手工 RETRY/REINDEX。
4. **没有后台发布器/全局清扫器**：`verifyAndPublishIndexRun` 只在 worker gate / 同步链被调用；`sweepStaleIndexRuns` 只在同版本新 run 开启前扫（`document_index_service.py:549-552`），不扫 NULL 版本/跨版本孤儿。
5. **回填止步 WRITTEN**（`document_backfill_service.py:33-79` 不调发布链）⇒ 只回填过的文档在 v2 模式下不可见（v2 检索按指针 fail-closed）。
6. ~~**对账重试只覆盖计数不齐**~~ → **P0-02 T07 已关闭**：Milvus 查询异常也走退避重试（同 3 次 × 2.5 s）。**残留**：对账失败保持 run `WRITTEN` 带 `error_code`，仍**无人自动再发布**（无后台重发，见 §11-4）。
7. ~~**index_run 终态写入缺 CAS**~~ → **P0-02 T03 已关闭**：`_completeIndexRun` / `markIndexRunFailed` / `_openIndexRun` 的 PENDING→WRITING 全部改条件更新；清扫的 UPDATE 加状态守卫 + 年龄门槛（不杀并发活写者）；退役的 UPDATE 加状态守卫 + 在 UPDATE 时刻排除指针。
8. **`run_no` 读后插竞态**：唯一约束兜底，worker/同步按 SKIPPED，回填抛错。
9. **退役有指针竞态窗口** → **P0-02 T03 已部分关闭**：退役 UPDATE 加状态守卫（只退役 VERIFIED）+ 在 UPDATE 时刻用子查询排除「此刻的指针」；**残留**：Milvus 删除失败仍无重试（只能按 run 手工补删）。
10. **回退只动 v2 指针**，不同步版本指针/目录投影/版本状态 ⇒ 可产生「v2 指向旧版本、版本指针指向新版本」的不一致。
11. **同步/手动向量化绕过生效时间闸门**（gate docstring `:5-11` 自述）：复用的 PENDING（未来生效）版本可被发布并提前切版本指针。
12. **同步路径不刷新目录投影**（`ensureSyncVersion` 只写指针）。
13. ~~**停用（EXPIRED/ARCHIVED）不收回可见性**~~ → **P0-02 T06 已关闭**：RAG v1/v2 命中后按 `catalog.status` + `ai_context_enabled` 复核（`rag_service._filterHitsByCatalogVisibility`）⇒ 停用/归档/关闭 AI 上下文的文档不再可检索。**残留**：停用**不**清向量/图/指针（只收回可见性），重新启用后需重索引才有新指针。
14. **删除跨存储非原子**：先删派生数据再删 DB；失败降级 warning，可能残留向量/图；DB 失败则向量已删且无补偿重建。MinIO 源对象按内容寻址共享，刻意不删。
15. **v1 无版本维度**：v1 是「按 document_id 删后重插」；v2 检索以指针为权威，NULL/未知 fail-closed。默认仍是 v1。
16. **哨兵 run 仅防御**：当前生产路径不再产生 `parse_run_id=0/NULL` run；旧行进发布链会被置 FAILED。
17. **`RUNNING` 作业状态无生产者**：领取写 LEASED，阶段推进只写 stage。
18. **`published_version_id` 写入未集中**：异步 ARCHIVE_ONLY、同步链、Worker 投影、迁移回填、删除各写一处，无统一 CAS 漏斗。
