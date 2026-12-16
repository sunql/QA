# B01 · P0-02 真实向量发布与恢复 — V1.3 验证记录

环境别名：PG `localhost:5433/qa_metadata_test_v13b01` + Milvus `localhost:19530`
逻辑库 **`qa_v13b01`** + Neo4j `bolt://localhost:7688`；
**同库串行**（integration 每例 TRUNCATE；本机同时有别的线在跑 pytest ⇒
本包的测试批次**串行**执行，避免与别的会话争用同一测试库）。

⚠️ **向量为确定性合成向量**（本地 embedding 服务未运行）⇒ 证的是**机械口径**，
不证语义召回质量（见 §6）。

## 1. 基线与最终结果

| 阶段 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 改动前基线 | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_acceptance.py app/tests/integration/test_p0_02_batch1_recheck.py` | **16 passed** in 71.50s | **0** |
| 本批新增（B01.01–B01.03） | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_v13_real_milvus.py` | **13 passed** in 139.97s | **0** |
| 本批新增（B01.04–B01.05） | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_v13_recovery.py` | **9 passed** in 88.90s | **0** |
| **全量合跑（最终，CSV LF 修复后）** | `uv run pytest -q -p no:randomly app/tests/integration/test_p0_02_acceptance.py app/tests/integration/test_p0_02_batch1_recheck.py app/tests/integration/test_p0_02_v13_real_milvus.py app/tests/integration/test_p0_02_v13_recovery.py` | **38 passed, 452 warnings in 277.22s (0:04:37)** | **0** |
| 静态检查 | `uv run ruff check <三个新文件>` | **All checks passed!** | 0 |
| 空白检查 | `git diff --check` | 无输出 | 0 |

代码提交 SHA：`2898c57c` + `fae8fb1c`（后者：证据 CSV 改 LF 行尾；分支 `feat/v13-b01-p0-02`，基线 `12699c55` = origin/main）。
上述「全量合跑（最终，CSV LF 修复后）」即为当前代码状态（工作树 `fae8fb1c`）下的实测复跑；
证据 CSV 由该次运行的 `P002_V13_EVIDENCE_DIR=/tmp/v13b01-evidence` 落盘后同步入档
（`document_id` 每条用例带 `uuid4` 后缀 ⇒ 每次运行会变，`topk.csv` 的 `DOC-V13B01-T04-d15395a1`
即本次运行值）。

> ✅ V1.2 批次 `verification.md §5` 登记的「本地不稳定项」
> `test_c04_flush_timeout_without_data_marks_run_failed`（当时单跑挂住 10 分钟）
> **在本环境未复现**（本轮通过，基线与全量均绿）⇒ 不再列为不稳定项。

## 2. 逐项验收矩阵（真实集合）

| 编号 | 节点 | 实测 |
|---|---|---|
| **B01.01** 两版同名文件发布取证 | `test_b0101_two_versions_publish_on_real_collection` | ✅ 版本 A 发布 ⇒ 指针 = runA；登记版本 B 后版本 B 发布 ⇒ 指针前进 = runB；真实检索 top1 = B 版片段（`chunk_id=v{versionB}r1s0001`、`index_run_id=runB`、`version_id=versionB`）；归属对账：集合内该 run 3 行，归属全部落在本 run 上 |
| **B01.01** 两版共存 | `test_b0101_real_collection_holds_both_versions` | ✅ 集合内 **6 行**（两版各 3）同时存在（只增不清）⇒ 可见性由**指针**决定而非集合决定；读取路径只交付指针批次 |
| **B01.02** 错文档 | `test_b0102_foreign_document_candidate_is_not_published` | ✅ `published=False`、状态 `WRITTEN`、`error_code=INDEX_V2_PUBLISH_CHUNK_MISMATCH`、指针不动 |
| **B01.02** 错版本 | `test_b0102_wrong_version_candidate_is_not_published` | ✅ 同上（`INDEX_V2_PUBLISH_CHUNK_MISMATCH`） |
| **B01.02** 缺归属（`version_id=0`） | `test_b0102_legacy_row_without_version_is_not_published` | ✅ 同上（`INDEX_V2_PUBLISH_CHUNK_MISMATCH`） |
| **B01.02** 重复块（chunk_id 重复） | `test_b0102_duplicate_chunk_row_blocks_publish` | ✅ 同上（`INDEX_V2_PUBLISH_CHUNK_MISMATCH`） |
| **B01.02** 多出一行 | `test_b0102_surplus_row_blocks_publish` | ✅ `error_code=INDEX_V2_PUBLISH_SURPLUS_ROWS`（与「少写」分开报码） |
| **B01.02** 两候选并发 | `test_b0102_two_candidates_concurrent_pointer_commits_once` | ✅ 指针**单调前进**到较大 run id（并发下唯一赢家），交付面只有指针批次 |
| **B01.02** 旧运行迟到 | `test_b0102_late_old_run_does_not_overwrite_pointer` | ✅ 旧批次 `VERIFIED` 但 `published=False` ⇒ 指针未回滚 |
| **B01.02** 半写中断 | `test_b0102_half_written_candidate_is_not_delivered` | ✅ 候选片段**确在真实集合**（3 行）⇒ 交付面**零命中**；旧版仍可读；指针不动 |
| **B01.03** 四态 | `test_b0103_four_states_through_real_read_path` | ✅ 旧版可查 → 候选零交付（指针仍旧）→ 新版可查（指针前进）→ 回滚后旧版复现可查、新版批次零交付 |
| **B01.03** 旧版高相似 | `test_b0103_old_version_high_similarity_does_not_override` | ✅ 查询串逐字等于旧版片段正文 ⇒ 真实检索 **top1 = 旧版片段（距离 0）** ⇒ 交付面仍**只有指针批次**（旧版零交付） |
| **B01.03** 失权 / 禁用 | `test_b0103_revoked_or_disabled_catalog_is_not_delivered` | ✅ `EXPIRED` / `ARCHIVED` / `ai_context_enabled=false` ⇒ 交付 0 条；恢复 `ACTIVE` + AI 上下文 ⇒ 复现可查 |
| **B01.04** flush 超时已落库 | `test_b0104_flush_timeout_with_landed_data_is_not_duplicated` | ✅ 只写 1 次；集合行数 3（**未增**）；批次 `WRITTEN` / `written_count=3` / `error_code=NULL` ⇒ 复查确认后按已写入记账；随后正常发布 |
| **B01.04** flush 超时未落库 | `test_b0104_flush_timeout_without_data_must_not_publish` | ✅ 集合行数 0；批次 `FAILED` + `INDEX_V2_FLUSH_UNKNOWN`；发布被拒（`published=False`、状态 `FAILED`）⇒ **超时未证实可查不得发布** |
| **B01.04** 有界重试 | `test_b0104_reconcile_retries_are_bounded` | ✅ 前两次查询异常 ⇒ 退避后第 3 次成功 ⇒ `VERIFIED` + `published=True`（`RECONCILE_ATTEMPTS=3` 上限） |
| **B01.04** 进程重启 | `test_b0104_process_restart_replay_is_idempotent` | ✅ **新会话工厂**（模拟重启）重放 ⇒ 指针不动、集合行数 3 → 3（幂等） |
| **B01.04** 乱序重发 | `test_b0104_out_of_order_resend_does_not_roll_pointer_back` | ✅ 先发新版后发旧版 ⇒ 旧批次 `VERIFIED` 但 `published=False` ⇒ 指针不回滚 |
| **B01.04** 模型 / 维度变化 | `test_b0104_model_or_dimension_change_isolates_old_batch` | ✅ 同模型同维度时可查；模型换版 ⇒ 旧批次**零交付**；维度 1024 → 512 ⇒ 旧批次**零交付**（**隔离重建**） |
| **B01.05** 反向切回 | `test_b0105_rollback_restores_old_pointer_and_real_query` | ✅ `rolledBack=True`、`fromIndexRunId=runB` → `toIndexRunId=runA`；PG 实读指针 = runA；真实业务查询回到旧内容；新版批次零交付 |
| **B01.05** 非法回退目标 | `test_b0105_rollback_rejects_invalid_targets` | ✅ 目标不存在 ⇒ `NotFoundError`；非 VERIFIED（WRITTEN）⇒ `ConflictError`；RETIRED ⇒ `ConflictError`；**指针不动**（不静默降级） |
| **B01.05** 清理记录 | `test_b0105_isolated_collection_cleanup_record` | ✅ 隔离库 `qa_v13b01` 的 `document_embeddings_v2` 删除后残留行 3 → **0**；记录落 `collection-cleanup.csv` |

## 3. 实测读数（`topk.csv`）

请求 topK = 10，集合内实际 6 行 ⇒ **实际命中 6 条**（Milvus 返回
`min(topK, 可用行数)`）：

| rank | chunk_id | index_run_id | version_id | distance | 交付 |
|---|---|---|---|---|---|
| 1 | `v2r1s0001` | 2（新批次） | 2 | 0.0 | 是 |
| 2 | `v1r1s0001` | 1（旧批次） | 1 | 0.162883 | **否**（批次 ≠ 指针 ⇒ fail-closed） |
| 3 | `v2r1s0002` | 2 | 2 | 0.367007 | 是 |
| 4 | `v2r1s0003` | 2 | 2 | 0.375 | 是 |
| 5 | `v1r1s0002` | 1 | 1 | 0.489481 | **否** |
| 6 | `v1r1s0003` | 1 | 1 | 0.5 | **否** |

模型 `bge-m3:latest` / 维度 `1024` / PG 指针 = 2（= 新批次 run id）。
⇒ **旧版片段在检索窗口里占位（rank 2/5/6）但零交付** —— 这正是
「旧版高相似不得覆盖有效版」的机械证据。

## 4. 缺陷判定（本包**未改生产代码**的原因）

| 步骤 | 结论 |
|---|---|
| 在真实集合上跑既有语义 | 22 条新用例**全部通过** ⇒ **未确认任何生产缺陷** |
| 按任务书「确认缺陷后才最小改动，且先写失败测试」 | 无缺陷 ⇒ **不产生生产改动** ⇒ 生产代码零 diff |
| 既有套件回归 | 16 条既有用例逐字未动，基线与全量均绿 |

## 5. 本轮暴露的**测试基础设施**问题（非产品缺陷，已在测试件内处理）

| 问题 | 现象 | 处理 |
|---|---|---|
| **PG 身份序列重排 + Milvus 行跨例存活** | integration 每例 TRUNCATE 含 `RESTART IDENTITY` ⇒ `document_index_run.id` 每例从 1 重排 ⇒ 上一例的 `index_run_id == 1` 的行被本例对账查询（`index_run_id == N`）命中 ⇒ 条数 / 归属对账被污染（首次跑出 `SURPLUS_ROWS` 假失败 + 一例「污染候选被放行」假绿） | 每例 drop + 重建 `document_embeddings_v2`（测试隔离库内；`default` 库被 `guardIsolatedDatabase` 拦死） |
| **长会话 + `expire_on_commit=False`** ⇒ 身份映射里的 `document_catalog` 行是**发布前**的旧值 ⇒ 读路径按陈旧指针过滤 | 读路径偶发零交付 | 读前 `await dbSession.refresh(catalog)`（与既有 `_p002_support.readChain` 同款）。**生产每请求新会话 ⇒ 不存在此问题** |
| Milvus delete **不立即可见**（三段异步管道） | 上一例的行在下一次 query 仍可见 ⇒ 残留堆积 | 同上（每例重建集合）⇒ 不依赖 delete 的即时可见性 |
| 证据 CSV 默认 **CRLF** 行尾 | `csv.writer` 默认 `lineterminator="\r\n"` ⇒ 证据文件落盘后 `git diff --check` 报每个行尾 trailing whitespace | `writeEvidenceCsv` 显式 `lineterminator="\n"`（`fae8fb1c`）；按最终复跑重生成并同步入档（`collection-cleanup.csv` / `topk.csv` 均为 LF-only，`git diff --check` exit 0） |

## 6. 未执行 / 待核（不伪造）

| 项 | 原因 | 复跑条件 / 命令 |
|---|---|---|
| **真实语义模型（bge-m3）下的召回质量** | 本地 embedding 服务（ollama `:11434`）**未运行** ⇒ 用确定性合成向量（哈希向量器） | 起 ollama ⇒ 把 `_p002_v13_support.syntheticEmbedding` 换成真实 embedding 服务 ⇒ 重跑两个新文件 |
| **生产 Milvus（`default` 库）上的可见性取证** | `guardIsolatedDatabase` **物理禁止**在默认库做破坏性清理；生产灰度未授权 | 门控 Phase 5 获授权后按发版 runbook |
| 旧库 0205 → 实际头的连续迁移与恢复演练 | 属 B03（P0-06）范围，本包无迁移 | 见 B03 任务书 |
| `sweepStaleIndexRuns` 的实际接线取证 | 不在本包清单（B01.01–B01.05）内 | 见 `document_index_run_open.py::_openIndexRun`；T03 交接 |
| CI 全量门禁 / 覆盖率 | 本包**未 push** | 合并后由 CI 跑 |
| 生产灰度 / 切 `DOCUMENT_VECTOR_COLLECTION=v2` | 未获发布授权 | 禁止在本包执行 |

## 7. 复跑命令（全量）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13b01"
export DATABASE_URL="$TEST_DATABASE_URL"
export MILVUS_URI="http://localhost:19530"
export MILVUS_TEST_DB_NAME="qa_v13b01"
export TEST_NEO4J_URI="bolt://localhost:7688"
export EMBEDDING_MODEL="bge-m3:latest"
export EMBEDDING_DIMENSION="1024"
export P002_V13_EVIDENCE_DIR=/tmp/v13b01-evidence
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_02_acceptance.py \
  app/tests/integration/test_p0_02_batch1_recheck.py \
  app/tests/integration/test_p0_02_v13_real_milvus.py \
  app/tests/integration/test_p0_02_v13_recovery.py
```
