# B5 · INT-08 性能、门禁及候选恢复 · verification（V1.5.2）

> 环境：HEAD `31f910ee`（`feat/v152-b5`）；PG `qa-pg-a1` → `127.0.0.1:5434`，库 `qa_metadata_test_v152_b5`（alembic `0232 (head)`）；
> Neo4j `bolt://localhost:7688`；Milvus `http://127.0.0.1:19530`（`milvusdb/milvus:v2.4.6`），隔离逻辑库 `qa_v152_b5`；
> Python 3.12.16 / pymilvus 2.4.15 / SQLAlchemy 2.0.51 / asyncpg 0.31.0。
> pytest 一律经 `python3 /tmp/qa_pytest_lock.py` 串行；本包无页面/UI 任务。
> 独立门禁（`merge-gate / failure-set-diff`）与本包自测（pytest/守卫）分开记录。

## 1. T01 环境快照

见 `evidence/environment.txt`、`evidence/head.txt`、`baseline.md` §1：
- HEAD = `origin/main` = `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`；工作树初始干净。
- 迁移头 `0232 (head)` 单头；`git diff --check` exit 0。
- 开关默认 `full / false / true`；`restore-check` exit 0（`evidence/guard/restore-check-default.json`）。
- 角色：DB `qa_user`（隔离测试库），夹具业务身份 `qa_b03_restore_owner` / 组织 `ORG-B03` / 角色 `B5_RESTORE_ROLE`；不涉及真实业务身份/生产权限。

## 2. T02 基线与 #305 后变化（`baseline-diff.csv`）

命令 / 实测（exit 0）：
- integration 文件 `find … | sort -z` = **550**（分片 0:138 / 1:138 / 2:137 / 3:137）；unit 文件 **708**；
- 核心集合 `.github/ci-core-test-set.json` 51 套件；`pytest --collect-only -q <coreIntegrationTests>` 实收核心节点 **660**（`evidence/core-collect.txt`）；
- 与 `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` 逐项比对：
  - core-node 差集 baseline−now = **0**，now−baseline = **0**；
  - core-suite / core-node 行 shard 与当前取模比较，轮转 **0**；
  - unit-file 集合差集 **0**。
- `958d3513..31f910ee` 仅 3 个既有测试文件修改（`git diff --name-status` 全为 `M`，无 `A/D`）：
  - `test_v15_app_01_designer.py` 6→13（+7，integration shard 1，#306，非核心）
  - `test_v15_ont_07_canvas.py` 6→7（+1，integration shard 0，#307，非核心）
  - `test_v15_app_01_designer_unit.py` 10→13（+3，unit，#306）
  - 合计 +11 节点；**不改变 baseline.csv 行、不轮转分片 ⇒ 本轮无需重算**（未改 baseline.csv/CI 配置）。
- 并行包已知新增 integration 文件（快照 2026-12-27T01:10Z，`git status` 只读）：
  - `v152-d1`：`?? backend/app/tests/integration/test_v15_int_07_permission_matrix.py`（1 个，未提交）；模拟插入排序索引 517 ⇒ 非核心文件 33 个轮转、**core 行 0 轮转** —— 合并前由 B5 统一重算。
  - 其余 `v152-a1/a2/b1/c1/d4`：仅修改既有文件，无新增 integration 文件；#308（open，head `505e7d03`）仅改既有 `test_v15_ont08_modeling.py`（+57 行），#309（open，head `67d03548`）无 backend 测试文件变更。
  - 记录于 `baseline-diff.csv`（scope=sibling-worktree / in-transit-pr）。

## 3. 守卫与协议（C01 / C07 / C08 / C09 协议面）

| 命令 | 退出码 | 结果 / 证据 |
|---|---:|---|
| `pytest -q app/tests/unit/test_v15_int08_experiment_guard.py app/tests/unit/test_v14_b05_three_rounds.py` | 0 | **29 passed**（12 守卫 + 17 B05 分析器），64.49s，`evidence/pytest/unit-guard-b05.log` |
| `group --group A..D --json`（共享本机库/服务，按组开关） | 0/0/0/0 | 4 个独立 `environmentId`：`A-86a99d99a1d7` / `B-f55428183a7d` / `C-8c213a4a26fe` / `D-a64ae3c12968`；`evidence/group-snapshots/A..D.json`（脱敏） |
| `matrix --groups-dir evidence/group-snapshots --json`（共享资源） | **2** | `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D`（`evidence/guard/matrix-shared.err`）→ **C01 负例** |
| `matrix --groups-dir evidence/group-snapshots-isolated --json`（四组独立端口/库名合成） | 0 | `ok: true`，4 个独立标识（`A-d4005505ea1a` 等），`runtimeFingerprint` 一致 `f7069bf1e48cb6eb`，仅批准开关不同（`evidence/guard/matrix-isolated.out`；`group-matrix.csv`）→ **C09 协议正例** |
| `restore-check --json`（干净 env） | 0 | `{QA_TEST_PG_RESET: full, WIKI_BATCH_VECTOR_DELETE_ENABLED: false, WIKI_VECTOR_SYNC_ENABLED: true}`（`evidence/guard/restore-check-default.json`） |
| `QA_TEST_PG_RESET=selective restore-check --json` | **2** | `ok:false`「必须恢复 full」（`evidence/guard/restore-check-selective.json`） |
| `group` 负例（向量同步关 / 非测试库 / Neo4j 7687 / Milvus default） | 均 **2** | `evidence/guard/reject-*.err`（拒绝原因原文）→ **C07** |
| `rounds --manifest rounds.json`（实际：1 轮 + 缺轮） | **2** | `拒绝：第 2 轮未完成（complete=False/取消/超时），拒绝拼轮`（`evidence/guard/rounds-actual-reject.err`）→ **C05/C09 缺轮拒绝** |
| `rounds` 拼接样例（混入 #934 `05bd638d`） | **2** | `拒绝：冻结三轮混入不同 SHA：[31f910ee…, 05bd638d…, 31f910ee…]`（`evidence/guard/rounds-spliced.err`） |
| `rounds` 合成同版三轮（protocol-only，**非外部证据**） | 0 | `ok:true`（`evidence/guard/rounds-synthetic-protocol-only.json`） |

## 4. #934 / #963 / #964 与独立门禁核对（`evidence/remote-runs.csv`）

| 运行 | 触发 | 工作流结论 | 关键 job / 结束标记 | 独立门禁 | 结论 |
|---|---|---|---|---|---|
| run 51478835728（#934） | main push `05bd638d` | **failure** | integration shard 0 `failure`；`INTEGRATION_SHARD_DONE shard=0 status=1`；1 failed / 1312 passed / 16 skipped / 3897.57s；FAILED `test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`（9.27s，`AssertionError: {'state': 'VERIFIED', 'published': True, ...}`） | check-run 159125366584 **failure**，exit 1 `NEW_FAILURES`（基线 run 51377385311 失败 0，净新增 1；核心集合检查 OK） | 旧失败原件保留；根因见 §6 |
| run 51889771764（#963） | PR `f0b33a5d` | success | integration shard 0 success；`INTEGRATION_SHARD_DONE shard=0 status=0`；1339 passed / 16 skipped / 3311.13s；同用例 8.68s | gate 51896741407 success（exit 0，core 0） | 后续通过证据；不同 SHA，不拼轮 |
| run 51890508331（#964） | PR `8ce1021c` | success | integration shard 0 success；`INTEGRATION_SHARD_DONE shard=0 status=0`；1340 passed / 16 skipped / 3465.19s；同用例 8.73s | gate 51899972790 success（exit 0，core 0） | 后续通过证据；不同 SHA，不拼轮 |
| run 51965449760 | main push `31f910ee` | **success** | 8 分片均 `…_SHARD_DONE shard=N status=0`；unit 2767/3015/2887/3195，integration 1340/1318/1473/1256，frontend 3382；跳过合计 59；分片耗时 3243.18 / 3528.14 / **4764.57**（最慢 shard 2）/ 3870.34 s | gate 51975356792 success（exit 0，core 0，`净新增 0 ⇒ 可合并`） | 唯一完整同版一轮（非冻结三轮） |
| run 51965417927 | main push `cee36030` | **cancelled** | concurrency 取消，完成标记缺失 | gate 51965472759 **failure** exit 3 `STALE_RUN`（cancelled job 不可用） | 工作流 cancelled vs 门禁 failure = fail-closed |
| run 51969444742 | PR #309 `67d03548` | success | 全部作业 success | gate 51978961791 success（exit 0） | 在途 PR 门禁绿 |
| run 51971675504 | PR #308 旧 head `c8bfceac` | **cancelled** | 部分分片 cancelled，完成标记缺失 | gate 51979302554 **failure** exit 3 `STALE_RUN` | cancelled 不可作基线/轮次 |

**结论**：独立门禁与工作流结论差异的两类来源已定位——(a) `cancelled` 的 run（缺完成标记/被新 commit 取代）被门禁按 `STALE_RUN` fail-closed；(b) 工作流红但核心集合以外失败（#934）时门禁按 `NEW_FAILURES` 红。两者均符合设计，不把工作流绿当门禁绿，不拼历史轮次。

## 5. 本包自测（真实 PG / 真实 Milvus 隔离集合）

环境：`APP_ENV=test`；`TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_b5`；
`TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_URI=http://127.0.0.1:19530`；`MILVUS_TEST_DB_NAME=qa_v152_b5`；
`WIKI_VECTOR_SYNC_ENABLED=true`；`QA_TEST_PG_RESET` 未显式导出（默认 `full`）；Wiki 测试加 `CI=true`（仅端口白名单允许 19530，见 baseline §1）。全部经 `python3 /tmp/qa_pytest_lock.py` 串行。

| 套件 | 命令摘要 | 退出码 | 结果 / 关键输出 | 证据 |
|---|---|---:|---|---|
| 守卫 + B05 分析器单测 | `pytest -q app/tests/unit/test_v15_int08_experiment_guard.py app/tests/unit/test_v14_b05_three_rounds.py` | 0 | **29 passed**（12 守卫 + 17 B05），64.49s，无 skip | `evidence/pytest/unit-guard-b05.log` |
| PG 清理全文件（真实 PG） | `pytest -q app/tests/integration/test_b03_pg_reset.py` | 1 | **24 passed, 1 failed**，66.01s。失败为既有用例 `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 在 setup 断言 `current_database() == "qa_metadata_test"`（硬编码 CI 库名；本包按规则用 `qa_metadata_test_v152_b5`）——**与本次改动无关、非跳过/未改断言**；CI 同名库下该文件属通过的 integration shard 1（run 51965449760 shard 1：1318 passed） | `evidence/pytest/pg-reset-full.log` |
| PG 稀疏小样（真实 PG，5 轮交替） | `backend/.venv/bin/python Harness/changes/2026-12-22-v15-int08/tools/measure_pg_reset.py` | 0 | **full 中位 407.29ms / 185 表** vs **selective 中位 86.37ms / 11 表（−78.8%）**；selective 样例行 probe 47.68ms / lock 3.57ms / truncate 23.76ms（direct 1 + closure 10）。微基准，**非全分片累计** | `evidence/pg-reset-samples-0232.json` |
| Wiki 真实 Milvus 选定集 | `pytest -q -s app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_* / ::test_mv02_actual_hit_chunking_and_flush_counts[200] / ::test_mv04_* / ::test_int08_cross_domain_same_name_only_target_removed / ::test_mv08_real_milvus_sample_timing` | 0 | **7 passed**，63.87s，无 skip。`MV02_COUNTS n=200 mode=batch-real delete=1 flush=1 elapsed_sec=2.270`（refresh 后目标残留 0）；`MV08_SAMPLE batchFlag=False 14.928s → True 2.390s`（−84.0%）；跨域同名 8.95s call、MV04 9.16s call 通过；MV01 空命中/全缺失通过 | `evidence/pytest/wiki-real-milvus.log` |
| P0-02 真实 Milvus 全文件（隔离集合） | `pytest -q app/tests/integration/test_p0_02_v13_real_milvus.py` | 0 | **13 passed**，138.84s，无 skip；`test_b0102_legacy_row_without_version_is_not_published` call **11.30s**（含新增 refresh 屏障约 2-3s；旧版仍有效/指针不动断言保持） | `evidence/pytest/p0-02-real-milvus-full.log` |
| P0-02 旧行负例重复回放 | 同节点循环 5 次 `pytest -q` | 0（5/5） | **5/5 passed**：17.43 / 16.92 / 15.86 / 15.32 / 16.38s（EXIT=0 各次）；call ~11.46–11.88s | `evidence/pytest/p0-02-legacy-repeat.log` |
| 静态检查 | `ruff check` / `git diff --check` / `alembic heads` | 0 | ruff `All checks passed!`；diff-check 无输出；head `0232 (head)` | `evidence/ruff.log`、`evidence/git-diff-check.txt`、`evidence/alembic-heads.txt` |

> 本地选定套件 **skip=0**；远程 main `31f910ee` run 51965449760 skipped=59（unit 4 + integration 55，原样保留）。
> 后端仓库级覆盖率报告未在 CI 生成（pytest 未带 `--cov`）；frontend job 有 80% gate；覆盖率证据待 B3（不降低门槛）。

## 6. Milvus 旧行负例根因与最小修复（T03 / Δ）

- **差异确认**：#934（run 51478835728，main push `05bd638d`）失败断言 `AssertionError: {'state': 'VERIFIED', 'published': True, 'retired': [], 'deferred': False}`；#963/#964 同用例后续通过（8.68s/8.73s）；本地隔离集合单跑 13 passed + 重复 5/5 passed。
- **根因（上游可见性窗口 + 用例前置缺失）**：该用例先 `_writeRun` 写版本 B 的 3 行，再用**同一 `vector_id`** 经 `insertDocumentChunksV2`（delete+insert+flush）重写为「第 1 行 `version_id=0`」。v2 collection 默认 **Bounded** 一致性，`_reconcileForPublish` 的 `queryDocumentChunksV2` 可能命中重写前的快照（3 行仍为版本 B ⇒ 条数/chunk_id 集合/归属全部「匹配」⇒ 误判 `VERIFIED` 并发布）。仓库既有实测：`consistency_level="Strong"`/`flush()` 不保证 delete 后即时可见，`refreshCollection`（release+load+wait）是已证明机制（`test_milvus_refresh_collection.py`、`milvus_client.py` 注释）。
- **复现证据**：`evidence/milvus-visibility-probe.txt`（独立逻辑库探针 8 轮；本地空闲实例 0/8 复现，说明需 CI 负载/时序；CI 失败原件保留）。
- **最小修复（仅测试文件）**：`backend/app/tests/integration/test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published`：
  1. 写入后调用 `refreshCollection(ensureDocumentCollectionV2(), waitForLoad=True)`；
  2. 新增显式前置断言：`visibleVersions == [0, versionB, versionB]`（缺归属行必须在发布对账前可见；若命中旧快照即失败——**暴露差异的断言**）；
  3. 原有 `_assertBlocked` 断言（`published=False`、状态 `WRITTEN`、错误码 `INDEX_V2_PUBLISH_CHUNK_MISMATCH`、旧版本指针不变）**一字未放宽**。
- **未改生产语义**：生产写路径每次新 `index_run_id`（旧快照条数为 0 ⇒ 走既有 3 次退避重查），不会命中同 `vector_id` 覆盖后的「匹配旧快照」；Milvus Bounded 可见性窗口登记为上游待观测风险（复现+消费端契约测试已交）。
- **基线影响**：仅既有文件内 +24 行，未增删文件/节点，分片不变（shard 0），无需重算 `baseline.csv`。

## 7. 默认恢复后复跑 / 恢复演练（C06 / C08）

- `restore-check`：默认 exit 0（`full/false/true`）；`selective` exit 2（`evidence/guard/restore-check-*.json`）。
- 独立恢复库 `qa_metadata_test_v152_b5_restore`（源 `qa_metadata_test_v152_b5`，0232 head；先 full 清理 + `seed_restore_fixture.py` + `seed_auth_revocation_fixture.sql`）：
  - 执行前：`evidence/restore/before-source.txt`（活动授权 4 类各 1 行；撤权审计 `990501/990502` 两条；撤销行不存在）；
  - 恢复后：`./scripts/verify_backup_restore.sh …` **exit 0 / 57/57 PASS**（含迁移头 0232、内容校验和、发布指针逐行、会话归属、证据链、**向量可检索性 PASS**）；`tools/restore_auth_reconcile.sh` ⇒ `AUTH_RECONCILE_OK`（活动授权逐行一致、撤权审计逐行一致、撤销授权两库均 0 行、10 张表索引缺失 0）；
  - 拒绝时（负例注入）：恢复库重新授予已撤销 `b5.asset.revoked` ⇒ `AUTH_RECONCILE_FAIL` **exit 1**（`R-01 FAIL src=00 tgt=10`，`A-05` 不一致）；
  - 重恢复：`verify_backup_restore.sh` 再次 exit 0 / 57/57 PASS；授权对账再次 `AUTH_RECONCILE_OK`；临时恢复库已 `DROP DATABASE … WITH (FORCE)`。
- 默认恢复后关键正反例（§5 表）：PG 清理 24 passed（+1 环境名差异）、Wiki 真实向量 7 passed、P0-02 13 passed + 旧行 5/5；未触碰生产、无新增业务副作用。
- 详情与限制见 `restore.md`。

## 8. 验收矩阵（INT-08.C01–C09）

| 编号 | 处置 | 结论 | 证据 / 说明 |
|---|---|---|---|
| INT-08.C01 | 复 | **通过**（本地守卫复核） | 共享 A–D 快照 `matrix` exit 2 `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D`；4 个独立 `environmentId`；合成隔离 `matrix` exit 0；12 守卫单测 passed；`evidence/guard/`、`evidence/group-snapshots/` |
| INT-08.C02 | 验 | **部分通过**（全分片阻塞） | PG 实库 24 passed/1 环境名差异；小样 full 407.29ms/185表 vs selective 86.37ms/11表（−78.8%）；全分片累计降幅/最慢片中位数待 B1（main31f 分片耗时 3243/3528/4765/3870s 仅参考） |
| INT-08.C03 | 联 | **通过**（隔离集合真实 Milvus） | 200 页 1 delete + 1 flush（2.270s，残留 0）；空命中/全缺失 passed；跨域同名 passed；MV08 14.928s→2.390s；A/C 全分片对照待 B1 |
| INT-08.C04 | 验 | **阻塞/待验** | 无四组独立 PG/Milvus/Neo4j（本机单实例，守卫拒共享）；12 份分组记录未产出；已交旧归档 runbook/脚本与 `group-matrix.csv` |
| INT-08.C05 | 验 | **阻塞/待验** | 仅 1 轮真实完整 CI（main@31f910ee run 51965449760；gate 51975356792 success）；轮 2/3 缺；`rounds` 拒缺轮/混 SHA（exit 2）；无法 push/触发远程 CI；覆盖率/计时开销待同轮 |
| INT-08.C06 | 验 | **通过**（隔离恢复库 0232 演练） | 57/57 PASS；授权/撤权对账 OK；负例注入 exit 1；重恢复 OK；`restore.md`、`evidence/restore/`；生产窗口/签署待 B4 |
| INT-08.C07 | 复 | **通过** | 守卫拒绝向量同步关/非测试库/Neo4j 7687/Milvus default（均 exit 2）；`restore-check` selective exit 2；依赖缺失全登记待验、不扩权、不写 0 |
| INT-08.C08 | 验 | **部分通过** | `restore-check` 默认 exit 0 / selective exit 2；默认恢复后 PG/Wiki/P0-02 重跑（§5/§7）；撤权审计保留；全量恢复复跑待 C04/C05 |
| INT-08.C09 | 验 | **部分通过（协议）/真实四组阻塞** | 四组指纹 `f7069bf1e48cb6eb` 一致、仅批准开关不同、独立标识；冻结三轮缺轮/混版拒绝；真实四组与同版三轮待 B1/B2 |

**汇总**：可合并=**是**（测试可见性前置 + 证据；零生产/迁移/CI 配置变更）；可联调=**是**；可验收=**否**（C04/C05/C02 全分片/C08 全量阻塞，不代签 G1/G5）；可启用=**否**（默认保持 `full`/`false`/向量同步 `true`）。

## 9. 阻塞与未测清单

| 项 | 状态 | 原因 / 复跑条件 |
|---|---|---|
| 四组 ABCD/DCBA/BADC 12 份记录（C04） | ⛔ 未跑 | 本机仅单 PG/Milvus/Neo4j；需 4 套隔离服务 + 4 分片运行；按旧归档 `runbook.md` §4 |
| 冻结候选同 SHA 三轮完整 CI（C05） | ⛔ 未跑 | 不 push/不触发远程 CI；候选/镜像/依赖未冻结；`rounds.json` 仅 1 轮真实 + 缺轮拒绝 |
| 交互影响 / 计时开销 ≤3% | ⛔ 未测 | 需四组交错与冻结三轮；本轮未测 |
| 仓库覆盖率 ≥80% | ⛔ 待验 | 后端 CI 未产覆盖率报告；frontend job 有 gate |
| 生产真实备份窗口/授权样本 | 待签 | 未触碰生产；D1/发布负责人另签 |
| 接收方回执（D1/D4/发布负责人） | 待收 | 归档推送后回执 |
| 生产侧数字 | unknown | 不写 0 |
| `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 本地失败 | 环境约束 | 硬编码库名 `qa_metadata_test`；CI 同名库下通过（shard 1）；不跳过/不改断言 |
