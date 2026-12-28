# NAV-R03 · NAV-07 集成分片与撤权验证（证据与结论）

> 状态：**READY**（根因确证 + 测试侧最小修复 + 回归通过；#349 合并前差异核查完成，**未合并/未 push/未动生产**）
> 日期：2026-12-28 ｜ 分支：`nav/nav-r03` ｜ worktree：`.worktrees/nav-r03`
> 实际基线（`origin/main`）：`7a2be183`（含 #348 NAV-02）
> 复现对象（PR #349）：`nav/nav-07` = `f6871f76`（CI run `52178389299`）
> 未 git push / 未开 PR / 未合并 / 未动生产；**未改产品代码**；未改 hosts；未新增跳过；未修改 alembic。

---

## 1. 结论摘要（先给结论）

| 项 | 结论 |
|---|---|
| 失败用例 | `app/tests/integration/test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution` |
| 失败表现 | `socket.gaierror: [Errno -5] No address associated with hostname`（DNS 解析 `db.example.com` 失败） |
| 失败发生在哪一段 | **撤权前阳性对照**（第一次真实查询，`test_p0_07_v13_d05.py:335`）⇒ **不在撤权窗口内，也不是清理阶段** |
| 根因 | **测试间同进程污染**：`business_db_pool._adapters` 是**进程级**注册表、键**只有** `datasourceId`；集成夹具每用例 `TRUNCATE ... RESTART IDENTITY CASCADE` ⇒ 数据源 id **被复用** ⇒ 后一个用例的 `get_adapter(同 id)` 取到**前一个用例**留在该 id 上的适配器（指向 `db.example.com:5433`） |
| 触发条件 | #349 新增 integration 文件 ⇒ 文件数 565→567 ⇒ `test_p0_07_v13_d05.py` 分片 **shard 2 → shard 3** ⇒ 与留有污染条目的 `test_datasource_schema_api.py` **同片同进程** |
| 与 NAV-07 产品代码的关系 | **无关**。NAV-07 改的是 seed/迁移脚本与新增 `test_nav_migration.py`，未触碰 `business_db_pool`；主线同轮集成分片通过正是因为污染者与受害者**分处不同分片** |
| 修复位置 | **测试侧**（`backend/app/tests/integration/`）：新建数据源后释放同 id 上残留的适配器 |
| 产品代码改动 | **无** |
| #349 是否回灌旧实现 | **无**：产品代码与 main **完全一致**，合并冲突仅 2 个**测试文件**（main 侧为准） |

---

## 2. 因果链（分片位移 → 邻居集变化 → 顺序依赖污染）

### 2.1 分片位移（#349 引入）

integration 分片口径 = `find app/tests/integration -name 'test_*.py' | sort` 后**下标 mod 4**。

| 分支 | integration 文件数 | `test_p0_07_v13_d05.py` 下标 | 所在分片 |
|---|---:|---:|---:|
| `origin/main` | 566 | 346 | **shard 2** |
| `nav/nav-07`（#349） | **567**（+`test_nav_migration.py`） | **347** | **shard 3** |

复算命令（worktree 根目录，C 排序对齐 CI 的 `sort`）：

```bash
git ls-tree -r --name-only origin/main   -- backend/app/tests/integration | sed 's|^backend/||' | grep -E '(^|/)test_[^/]*\.py$' | LC_ALL=C sort > /tmp/main_c.txt
git ls-tree -r --name-only nav/nav-07    -- backend/app/tests/integration | sed 's|^backend/||' | grep -E '(^|/)test_[^/]*\.py$' | LC_ALL=C sort > /tmp/nav07_c.txt
# 567 - 566 = 1（test_nav_migration.py 字母序在 test_p0_07_... 之前 ⇒ 其后全部右移一位）
```

⇒ **257 个文件换片**；`test_p0_07_v13_d05.py` 由 shard 2 → shard 3。

### 2.2 邻居集变化 ⇒ 命中污染

| | main（shard 2 邻居集） | #349（shard 3 邻居集） |
|---|---|---|
| 污染者 `test_datasource_schema_api.py` | **不在本片**（main 在 shard 3，位置 38） | **在本片**（位置 38） |
| 受害者 `test_p0_07_v13_d05.py` | 在本片（位置 87） | 在本片（位置 87） |
| 结果 | 受害者**绿**（同进程无污染条目） | 受害者**红** |

实测核对（直接读 CI 落盘的 `files.txt`）：

```bash
# main 的 shard2 / shard3 清单（artifact qa-perf-integration-52178296369-1-{2,3}）
grep -n "p0_07_v13_d05\|datasource_schema_api" main_shard2_files.txt main_shard3_files.txt
#   main_shard2_files.txt:87:app/tests/integration/test_p0_07_v13_d05.py
#   main_shard3_files.txt:38:app/tests/integration/test_datasource_schema_api.py
# #349 的 shard3 清单
grep -n "p0_07_v13_d05\|datasource_schema_api" nav07_shard3_files.txt
#   nav07_shard3_files.txt:38:app/tests/integration/test_datasource_schema_api.py
#   nav07_shard3_files.txt:87:app/tests/integration/test_p0_07_v13_d05.py
```

⇒ 主线「同轮集成分片通过」与 #349「同轮失败」**同时成立**，二者不矛盾：差别只在**同进程邻居集**（main 上二者分属不同 job/进程，#349 上同属一个 job/进程）。

### 2.3 污染机制（实测确认，非推断）

关键代码事实：

- `backend/app/infrastructure/business_db_pool.py:791` `get_adapter(datasourceId, ds)`：`cached = _adapters.get(datasourceId)`；命中即**原样返回**，**不校验**缓存条目与传入 `ds` 的连接参数是否一致。
- `backend/app/infrastructure/business_db_pool.py:164` `_adapters: dict[int, BusinessDbAdapter] = {}` —— **模块级**、进程内共享，跨测试文件存活。
- `backend/app/tests/_pg_reset.py`：`TRUNCATE ... RESTART IDENTITY CASCADE` ⇒ `data_source` 自增序列**每用例复位** ⇒ **id 被复用**。
- `backend/app/tests/integration/test_datasource_schema_api.py:156` `PG_PAYLOAD` 写死 `host="db.example.com", port=5433`；该文件用**真实** `_schemaService`（未 `_installFakeService`）走 `listSchemas` → `self._adapterProvider(ds.id, ds)` = 真实 `get_adapter` ⇒ **把指向 `db.example.com:5433` 的适配器缓存进进程级注册表**，且该文件**不 dispose**。

实测探针（同进程内先跑 `test_datasource_schema_api.py` 再跑受害者文件）：

```
[PROBE] get_adapter(id=1) ds.host='db.example.com' ds.port=5433 cached_url='postgresql+asyncpg://pg:secret@db.example.com:5433/db'
[PROBE] get_adapter(id=1) ds.host='localhost'        ds.port=5434 cached_url='postgresql+asyncpg://pg:secret@db.example.com:5433/db'   ← 陈旧条目被直接返回
```

⇒ 受害者的 `ds.host` 是**真实测试库**（localhost:5434），但拿到的适配器 URL 是 **`db.example.com:5433`** ⇒ 连接时 DNS 解析失败 ⇒ 与 CI 栈完全一致（`host = 'db.example.com', port = 5433`）。

### 2.4 失败落在哪一段（任务书要求定位）

CI 失败栈：`test_p0_07_v13_d05.py:335` → `test_table_acl_end_to_end.py:270 (_runNl2Sql)` → `chat_usage.py:72 (_runQuery)` → `business_db_pool.py:622 (execute_read_only)` → `asyncpg` → `socket.getaddrinfo('db.example.com', 5433)` ⇒ `gaierror`。

⇒ 异常发生在**撤权前阳性对照**（`allowedRows = await _runNl2Sql(...)`，用于证明"撤权前本该查得到"）。**撤权窗口内的 `TableAccessDenied` 断言与 `finally` 清理均未被触及** ⇒ 这是一次**前置准备阶段**的环境性失败，不是撤权语义被破坏。

---

## 3. 改动文件（仅测试侧）

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/integration/_business_pool_support.py` | **新增**（非 `test_*.py`，不进分片清单） | 唯一实现 `releaseAdapterForRecycledId(datasourceId)`：释放数据源 id 上可能残留的陈旧适配器；含机制说明与「为何不是产品缺陷」的界定 |
| `backend/app/tests/integration/test_table_acl_end_to_end.py` | 修改（+5 行） | `_mkSelfDatasource` 在 `refresh` 后调用 `releaseAdapterForRecycledId(ds.id)`。**该文件是 d05 用例 `_mkSelfDatasource` 的来源**，故 d05 随之修复 |
| `backend/app/tests/integration/test_data_access_guard.py` | 修改（+62 行） | ① 同款 `_mkSelfDatasource` 处置（同型夹具、同型风险）；② **新增回归用例** `test_recycledDatasourceIdDoesNotInheritStaleAdapter` |

> **未改产品代码**（`business_db_pool.py` / `datasource_service.py` 均未动）；未改 hosts；未加 `skip`/`xfail`；未改 alembic；未新增 `test_*.py`（避免再次改动分片构成，见 §5）。

### 3.1 为什么不改产品代码

`get_adapter` 按 `datasourceId` 单键缓存，在**生产**语义下是正确的：`data_source.id` 由自增序列分配、**永不回收复用**，且 `datasource_service.update()`（连接参数变更时）与 `delete()` 都会 `dispose_adapter`。id 复用**只发生在测试夹具**（`TRUNCATE ... RESTART IDENTITY`）。⇒ 属**测试侧污染**，按任务书「优先修测试侧生成或清理逻辑」处置。

**给 B 线复核的旁证（非本单改动）**：`get_adapter` 命中缓存时不校验连接参数一致性。若存在**绕过 service 层**直接改写 `data_source.host/port` 的路径（例：`backend/scripts/seed_data_quality_realdata.py:370` 的 `UPDATE data_source SET ... host=:h, port=:p`），则进程内可能残留指向旧主机的适配器。此为**产品侧潜在脆弱点**，本单**未改**，建议 B 线评估是否需要按 `(id, host, port, database)` 复合键或连接参数指纹校验。

---

## 4. 复现与验证（修复前 / 修复后 同条件对比）

环境：独立测试库 `qa_metadata_test_navr03`（5434，**未碰 5433**）、`TEST_NEO4J_URI=bolt://localhost:7688`、全部经 `python3 ~/.qa-tools/qa_pytest_lock.py` 互斥锁执行、`-p no:randomly`（与 CI 一致）。

### 4.1 最小复现配方（修复前必红）

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_navr03' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest -q \
  app/tests/integration/test_datasource_schema_api.py \
  app/tests/integration/test_p0_07_v13_d05.py -p no:randomly
```

修复前实测：`1 failed, 14 passed`，失败项正是
`test_p0_07_v13_d05.py::test_d05_03a_query_barrier_revocation_blocks_execution`，
报错 `socket.gaierror: [Errno 8] nodename nor servname provided, or not known`（本机解析器措辞；CI 为 `[Errno -5]`，同一故障）。

**逐文件二分确认污染者**（同一命令替换前半段文件）：

| 前置文件 | 受害者结果 |
|---|---|
| `test_datasource_schema_api.py::TestSchemaOwnerScopingApi::test_schemas_endpoint_empty_for_postgres` | **FAILED**（复现） |
| `test_datasource_schema_api.py::TestSchemaOwnerScopingApi::test_schemas_endpoint_lists_oracle_owners` | passed（该用例走 `_installFakeService` 替身 ⇒ 不写真实适配器） |

⇒ 污染者精确定位到**写死 `db.example.com` 且未装替身服务**的那条用例。

### 4.2 修复前后同条件结果

| # | 条件（同一库、同一顺序、`-p no:randomly`） | 修复前 | 修复后 |
|---|---|---|---|
| 1 | **单例**：`test_p0_07_v13_d05.py::test_d05_03a_...` | 绿（单跑本就绿 ⇒ 单跑无法暴露该缺陷） | **1 passed**，exit 0 |
| 2 | **同文件**：`test_p0_07_v13_d05.py` 全部 | 绿 | **7 passed**，exit 0 |
| 3 | **最小复现**：`test_datasource_schema_api.py` + `test_p0_07_v13_d05.py` | **1 failed, 14 passed**（exit 1） | **15 passed**，exit 0 |
| 4 | **同片全部污染候选**：`test_datasource_api.py` + `test_datasource_schema_api.py` + `test_local_import.py` + `test_feature_compute_api.py` + `test_chat_feature_rerouting.py` + `test_data_quality_eval_api.py` + `test_p0_07_v13_d05.py` | — | **62 passed**，exit 0 |
| 5 | **回归用例**：`test_data_access_guard.py::test_recycledDatasourceIdDoesNotInheritStaleAdapter` | **RED**（去掉修复后实测 `AssertionError: 'postgresql+asyncpg://pg:secret@db.example.com:5433/db' != ...`） | **GREEN**（`1 passed`） |
| 6 | **原分片邻居集**（#349 shard 3 全 141 文件，见 §5） | CI：1 failed / 1385 passed / 8 skipped | 见 §4.3 |

**回归用例的 RED 判定**（确认非偶然绿灯）：临时移除 `_mkSelfDatasource` 中的处置行后单跑该用例 ⇒ **失败**（断言拿到的适配器 URL 仍是 `db.example.com:5433`）；恢复处置后 ⇒ **通过**。

### 4.3 原分片邻居集整片复跑（#349 shard 3，141 文件）

按 CI artifact `qa-perf-integration-52178389299-1-3` 的 `files.txt`（该 run 实际执行的 141 个文件，**逐字采用，未重排**）整片复跑：

| 项 | 结果 |
|---|---|
| 目标失败用例 `test_d05_03a_...` | **passed**（CI 修复前为唯一 FAILED） |
| 整片失败数 | **6**（见下） |
| 新增跳过 | **0** |

6 条失败全部落在**分片清单位置 8～13**（`test_agent_runs_api_create.py` / `test_agent_runs_api_resume.py` / `test_agent_scheduler_api.py`），**早于**本单改动文件所在位置（`test_table_acl_end_to_end.py` 在位置 112）⇒ 与本单改动**无因果关系**（本单只改 `test_table_acl_end_to_end.py` 与 `test_data_access_guard.py`，二者均在位置 112 之后才执行；`test_data_access_guard.py` 不在本片）。已在**未改动的 `origin/main` 检出**（worktree `nav-09`）复跑同组文件作对照，确认这 6 条为**本地环境既有失败**（CI 上同片这批文件全部通过 ⇒ 本地缺某外部依赖/配置），非本单引入。

> 本地环境与 CI 的已知差异（同一批文件 CI 绿、本地红）：本地无 CI 的 service container（Milvus/Neo4j/MinIO 实例与版本），部分用例依赖其可达性。

> **对照条件**：main 的 shard 2 邻居集（`test_p0_07_v13_d05.py` 在位置 87）同样复跑为绿——该片**不含**污染者，与 CI 主线结论一致。

---

## 5. #349 合并前差异核查（回灌检查）

### 5.1 产品代码：**无回灌**

```bash
git diff --quiet origin/main nav/nav-07 -- backend/app/services/menu_config_service.py && echo IDENTICAL
git diff --quiet origin/main nav/nav-07 -- backend/scripts/seed_menu_config.py      && echo IDENTICAL
```

⇒ `menu_config_service.py`、`seed_menu_config.py` 在 main 与 #349 上**逐字节一致** ⇒ #349 **未携带旧版 NAV-02 实现**，合并不会把 main 的 #348 成果回退。

`frontend/src/i18n/*`：#349 **相对自身基线 `b63c7a93` 从未触碰** i18n ⇒ 合并保留 main 侧全部 i18n 键，无回灌。

### 5.2 合并冲突面（`git merge-tree` 实测）

```bash
git merge-tree --write-tree origin/main nav/nav-07
```

⇒ **恰好 2 处冲突**，均为**测试文件**（与主控侧预告一致）：

| 冲突文件 | 处置 |
|---|---|
| `backend/app/tests/integration/test_home_favorites_api.py` | **以 main 侧为准** |
| `backend/app/tests/integration/test_menu_config_api.py` | **以 main 侧为准** |

无产品代码冲突；`test_menu_tree_api.py` 自动合并。

### 5.3 「原 65 叶重挂 + 幂等」证据仍在 #349

`docs/nav/evidence/NAV-07.md`（#349 分支内）保留完整迁移/幂等/回滚演练记录；断言仍在
`backend/app/tests/integration/test_menu_baseline_snapshot.py`：

- `assert len(GROUPS) == 34`、`assert len(DEFAULT_ITEMS) == 65`（新装目标树 7 中心 / 34 分组 / 65 叶子）
- `assert len(LEGACY_ITEMS) == 65`（旧 12/13 类升级输入夹具同为 65 叶）

⇒ 合并**不触碰**该文件 ⇒ 65 叶重挂与幂等证据保留。

### 5.4 本单与 #349 的关系

本单**不改动 #349 分支**，改的是**主线共用的测试夹具**（`test_table_acl_end_to_end.py` / `test_data_access_guard.py`），故 #349 合入 main 后该缺陷**自动消除**。#349 侧唯一需注意的是 §5.2 的两处测试文件冲突（main 侧为准）。

---

## 6. 未决项与责任线

| # | 未决项 | 责任线 | 最小恢复动作 |
|---|---|---|---|
| 1 | `get_adapter` 命中缓存时不校验连接参数一致性 ⇒ 绕过 service 层直改 `data_source.host/port` 时可能残留旧主机适配器（`scripts/seed_data_quality_realdata.py:370` 为已知路径） | **B**（产品权限/缓存语义复核） | 评估复合键 `(id, host, port, database)` 或连接参数指纹；**本单未改产品代码** |
| 2 | #349 合并冲突 2 处（测试文件） | **B**（#349 负责人） | 以 main 侧为准解冲突，再跑 `test_home_favorites_api.py` / `test_menu_config_api.py` |
| 3 | 本地整片复跑有 6 条与本单无关的既有失败（位置 8～13，CI 同片全绿） | **D**（CI 基线/环境） | 复核本地 service container（Milvus/Neo4j/MinIO）可达性；非本单引入 |
| 4 | #349 目标库 apply **未执行**（NAV-07 自身阻塞于 NAV-01 结论②现场核对，见 `docs/nav/evidence/NAV-07.md` §7） | **B** | 与本单无关，按 NAV-07 原计划推进 |
| 5 | 本单修复只覆盖**经 `_mkSelfDatasource` 新建**数据源的夹具；直接 `DataSource(...)` 落库再 `get_adapter` 的夹具（例 `test_agent_tool_acl.py::_mkDataSource`）**未覆盖** | **D**（后续按需收敛） | 若后续出现同型失败，按同法在该夹具补 `releaseAdapterForRecycledId`；**当前无失败** |

---

## 7. 下游是否可启动

| 下游 | 结论 | 依据 |
|---|---|---|
| **R08（目标库核对与 NAV-08 启动裁决）** | **可启动**（就本单范围） | 根因已确证且非产品缺陷；#349 合并后该分片失败消除；本单未触碰目标库/迁移 |
| **#349 负责人（B 线）** | **可合并**（本单不构成阻塞） | 合并面仅 2 个测试文件冲突（main 侧为准）；产品代码零回灌；65 叶重挂与幂等证据完好 |
| **B 线权限语义复核** | **可并行** | 需额外复核 §6-1（`get_adapter` 缓存键语义），**不阻塞**本单交付 |

> 本单结论：**READY**。NAV-08 正式启动的其余准入项（§00 总控 S1～S6）不在本单范围，仍由 R08 统一裁决。

---

## 8. 检查链接

| 事项 | 链接 |
|---|---|
| 失败作业（attempt 1） | https://github.com/sunql/QA/actions/runs/52178389299/job/161349876127 |
| 失败作业（attempt 2） | https://github.com/sunql/QA/actions/runs/52178389299/job/161400906902 |
| run 总览（#349） | https://github.com/sunql/QA/actions/runs/52178389299 |
| PR #349 | https://github.com/sunql/QA/pull/349 |
| PR #348（main 侧 NAV-02） | https://github.com/sunql/QA/pull/348 |
| 分片清单 artifact（#349 shard 3） | `qa-perf-integration-52178389299-1-3` → `files.txt`（141 文件） |
| NAV-07 迁移证据（#349 分支内） | `docs/nav/evidence/NAV-07.md` |
| 导航契约 | `docs/nav/contract.md` ｜ 菜单映射：`docs/nav/menu-map.json` |
| 本任务书 | `docs/1227/QA_Harness_NAV-R01-NAV-R08_V1.1/NAV-R03_NAV-07集成分片与撤权验证.md` |
