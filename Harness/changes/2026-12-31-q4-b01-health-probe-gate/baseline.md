# Q4-B01 · baseline

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B01_健康探测复测与合并门禁.md`
> 来源历史号：**B03-F1**（在途复验）、**NAV-R02**（仅补验收证据）
> 性质：**在途复验**。本包**不改生产代码、不改 `.github/workflows/`、不改 `.github/ci-core-test-set.json`**，只产出证据。

## 1. 执行基线

| 项 | 值 |
|---|---|
| 仓库 | `sunql/QA` |
| worktree | `.worktrees/q4-b01` |
| 分支 | `feat/q4-b01-health-probe-gate` |
| 基点 / HEAD | `d9d1ffcdb18101d5ddc3e895636043ad7af8c738`（= `origin/main`，`docs(b01-f1): 闭合缺口 #19 —— 5433 已应用 0235 并复核`） |
| `git status --short` | 空（干净） |
| 候选主线提交 | `79c0e598b98a8504461632bb3785b4c779bdccd5`（merge commit，PR #403 合入 main） |
| 采集日期 | 2026-12-31 |
| 本包代码改动 | **无**（仅新增本目录六件套） |

## 2. 复验对象（#403 的成果，已合入 main）

| 事实 | 值 | 来源 |
|---|---|---|
| PR #403 状态 | **MERGED**，head `dba1b06a9a221f6fe771768c50ad8a3cad2c5d5a`，merge commit `79c0e598` | `gh pr view 403 --json state,mergedAt,mergeCommit` |
| #403 的 CI 改动 | `.github/workflows/ci.yml`：`backend-unit` 与 `backend-integration` 两个 job 各加 `QA_TEST_PG_RESET: selective` | `git diff b8979ad2 79c0e598 -- .github/workflows/ci.yml` |
| #403 的测试改动 | 仅 `backend/app/tests/integration/test_b01_publish_responsibility_regression.py`（**改**，非**增**） | `git diff --stat b8979ad2 79c0e598 -- backend/app/tests` |
| #403 的迁移 | 新增 `backend/alembic/versions/0235_business_object_release_publication.py` | 同上 |

## 3. 修复前基线（红的那一轮）

| 项 | 值 |
|---|---|
| CI run | `52700568955`（event=push, head=`b8979ad2f3b82556d70efbb0046a8f5c5440e0f0`，created 2026-12-30T07:09:44Z） |
| 结论 | **failure**（9 个 CI job 中 `Backend / integration shard 3` = failure，其余 8 个 success） |
| 失败 job | `Backend / integration shard 3`（job id `163098699080`） |
| 失败用例 | `app/tests/integration/test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming` |
| 原始失败行 | `FAILED app/tests/integration/test_v15_ops_02_health_api.py::test_backlog_and_expired_lease_are_located_without_reclaiming - AssertionError: assert '积压' in (('探测超时'))` |
| 断言位置 | `app/tests/integration/test_v15_ops_02_health_api.py:413`（`assert "积压" in (queue["detail"] or "")`） |
| 伴随现象 | `probe postgresql timed out after 5.0s` 等 **9 条**（postgresql / llm / external_datasource / embedding / document_queue / index_latency / background_task / backup / migration），来源 `app/services/ops_health/probes.py:88` |
| 该 job 用例统计 | `1 failed, 1372 passed, 9 skipped, 44 warnings in 4802.00s (1:20:01)` |
| 该 job 墙钟 | 2026-12-30T07:09:51Z → 08:33:00Z |

## 4. 修复后基线（本轮复验对象，绿的那一轮）

| 项 | 值 |
|---|---|
| **main push CI run** | `52864739358`（event=push, head=`79c0e598`，created 2026-12-30T23:46:24Z，completed 2026-12-31T00:47:26Z） |
| run 结论 | **success** |
| 9 个 CI job | 全部 success（Frontend 17m09s；unit 0/1/2/3 = 22m48s / 21m46s / 24m07s / 24m36s；integration 0/1/2/3 = 45m18s / 1h00m54s / 38m51s / 48m11s） |
| 附带的闸门 job | `merge-gate / failure-set-diff`（job id `163684396306`，`workflow_name=CI`，由 `merge-gate.yml` 的 `workflow_run` 触发后被 GitHub 挂到触发它的那轮 CI run 的 job 列表，见 `.github/workflows/merge-gate.yml:49` 的注释）= **failure**（exit 5） |
| 独立 merge-gate workflow run | `52873339164`（job `163683985523`，`failure-set-diff`）= **failure**（exit 5，同一报告） |
| **`Backend / integration shard 3`** | job id `163654943779`，**success**，墙钟 2026-12-30T23:46:30Z → 2026-12-31T00:34:41Z |
| shard 3 用例统计 | `1373 passed, 9 skipped, 44 warnings in 2697.59s (0:44:57)` |
| shard 3 内 `timed out after` 行数 | **0**（基线那一轮是 9） |
| **PR #403 的 CI run** | `52788060042`（event=pull_request, head=`dba1b06a`，**attempt 2**）= **success**；`Backend / integration shard 3`（job `163438943864`）= success，`Shard 3: 143 test files` → `1373 passed, 9 skipped, 45 warnings in 3794.97s (1:03:14)` |

## 5. 分片口径基线（CI 相关面）

| 项 | 值 |
|---|---|
| **integration 分片算法** | **下标 mod 4**（不是路径哈希）—— `.github/workflows/ci.yml:544`：`for ((i=shard_index; i<${#all_test_files[@]}; i+=SHARD_COUNT))`，清单来自 `find app/tests/integration -name 'test_*.py' -print0 \| sort -z` |
| **unit 分片算法** | **路径稳定哈希** —— `backend/app/utils/ci_shard.py::assignShard`（sha256，4 分片），CI 走 `python -m app.utils.ci_shard --root app/tests/unit --shards 4 --shard N --nul` |
| integration 文件总数 | 574（`b8979ad2` / `79c0e598` / `d9d1ffcd` **三者相同** ⇒ #403 没有新增/改名/删除任何 integration 测试文件 ⇒ **无轮转**） |
| unit 文件总数 | 715（同样三者相同） |
| 本地复算（HEAD `d9d1ffcd`） | shard0=144、shard1=144、shard2=143、shard3=143 —— **与 CI 日志的 `Shard N: ... test files` 逐字一致** |
| `test_v15_ops_02_health_api.py` | 排序后第 **548** 项（0-based 下标 **547**）⇒ `547 mod 4 = 3` ⇒ **integration shard 3**（在 `b8979ad2` 处同为第 548 项 ⇒ 红与绿两轮该用例都在 shard 3） |

## 6. CI 基线表（P0-06）现状

| 项 | 值 |
|---|---|
| 文件 | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` |
| 结构 | 1445 行 = `job` 9 + `core-suite` 51 + `core-node` 676 + `unit-file` 709 |
| 生成器 | `Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py`（integration 用 `integrations.index(path) % 4`，unit 用 `assignShard`） |
| 记录的 integration 分片**可复现于** commit `f2e45d72`（当时 567 个 integration 文件）⇒ **该表的口径基点是 `f2e45d72`** |
| 当前 HEAD（574 个文件）下的偏差 | `core-suite` **46/51 不一致**、`core-node` **630/676 不一致**、`unit-file` 缺 **6** 个文件（见 `verification.md` §5） |
| 判据文件 | `.github/ci-core-test-set.json`（v1，51 个核心集成套件）—— **本包不得改**（按批次末由基线包统一入集） |

## 7. 环境基线

| 项 | 值 |
|---|---|
| 本包专用 PG | `postgresql+asyncpg://…@localhost:5434/qa_metadata_test_q4b01`（容器 `qa-pg-a1` 发布的 5434） |
| 一次性隔离 PG | `localhost:5435/qa_metadata_test`（本包自起容器 `q4b01-pg-iso`，`postgres:16-alpine`，**用完即删**；只为复现 CI 的「规范库名 `qa_metadata_test`」口径） |
| Neo4j | `bolt://…@localhost:7688`（容器 `qa-neo4j-test`，隔离测试实例） |
| Milvus / MinIO | `http://localhost:19530`（`MILVUS_TEST_DB_NAME=qa_ci`）/ `127.0.0.1:9000` |
| **禁写** | `localhost:5433`（dev/prod 同库）。本包**全程未连 5433**，也未对它做任何写操作 |
| 本地解释器 | `backend/.venv/bin/python`（Python 3.12；CI 为 3.13）—— **未用 `uv run`**（避免重装依赖） |
