# Q4-B08 · baseline

> 任务包：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B08_四组性能资源与恢复预检.md`
> 性质：**只读预检**。本包**不改生产代码、不改 `.github/workflows/`、不改 `.github/ci-core-test-set.json`、不执行任何恢复/破坏性操作**。
> 前身：Q4-D01 交接件（`Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/handoff-b05-b08-environments.md` §2「B08：四组性能资源与恢复窗口现状」）。

---

## 1　执行基线

| 项 | 值 |
|---|---|
| 仓库 | `sunql/QA` |
| worktree | `.worktrees/q4-b08` |
| 分支 | `feat/q4-b08-perf-preflight` |
| 基点 | `84167252`（= `docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）`） |
| 抢救提交 | `5520eb97` — `docs(q4-b08): 抢救提交 —— 四组性能资源与恢复预检的证据（缺六件套）` |
| 本包 HEAD（交付时） | 见 `summary.md §8`（六件套归档提交） |
| 采集日期 | 2026-12-31 |
| 本包代码改动 | **无**（仅新增本目录六件套 + 抢救提交里的 1 个只读探针脚本） |
| 抢救产物 | `tools/q4b08_matrix_probe.py`（1 份）+ `evidence/` 13 份（`01`–`13`） |
| 六件套 | 抢救提交时**全缺**；本包按抢救读数补齐，**不重跑、不改写 13 份 evidence** |

> ⚠️ 前一个代理在 2026-12-31 被 429（Token Plan 用量上限）中断，**取证产物已抢救提交**。
> 本包的归档**基于已落盘的 13 份 evidence 的真实读数**；凡记录不完整或自相矛盾之处，
> 一律在 `verification.md §7`（矛盾与差异登记）如实登记为**待验**，**未静默改平**。

## 2　上游基线（已核实，可引用）

| 事实 | 值 | 来源 |
|---|---|---|
| PR #403 | **已合并进 main**，merge commit `79c0e598` | `git log main`（`docs(q4-b01): …` 同批核对） |
| W0 Wave 1 四包 | 已合入 `84167252`（本包基点） | `git log --oneline` |
| CI 参照 run（性能基线参照） | main push `52864739358`，**9/9 success**，总 **60 分 54 秒**；unit 分片 **21–25 分钟**，integration 分片 **38–61 分钟** | D01/B01 包登记；本包只作**窗口估算**参照 |
| 缺口 #8 裁决 | **无冲突**。R20 runner 的 `ISOLATION_ENV_VARS`（`scripts/ci/int08_group_runner.py:41-57`）**含 `QA_TEST_PG_RESET`** ⇒ 子进程环境先**剥离**父进程 ambient 值，再按**组 env 显式设值**（`:196-214`、`:149`）⇒ CI 的 ambient `selective` **不影响**四组口径。**四组设计不变**（A/C `full`、B/D `selective`） | `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/decision-ci-selective-vs-r20.md` §2–§3 |

## 3　四组规格基线（R20 组定义）

来源：`Harness/changes/2026-12-27-v152-r20/group-fingerprints.csv:2-9`；守卫侧同源实现：`scripts/ci/b03_experiment_guard.py:37-42`（`GROUPS`）。

| 组 | `QA_TEST_PG_RESET` | `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `WIKI_VECTOR_SYNC_ENABLED` | 隔离要求（守卫硬约束） |
|---|---|---|---|---|
| A | `full` | false | **必须 true** | `pgService` / `milvusService` / `neo4jIdentity` 互不相同 |
| B | `selective` | false | **必须 true** | 同上 |
| C | `full` | **true** | **必须 true** | 同上 |
| D | `selective` | **true** | **必须 true** | 同上 |

**隔离维度靠独立实例（端口），不是靠 `pgResetMode`**：

- 守卫 `_checkIsolation`（`b03_experiment_guard.py:294-312`）逐字段比对 5 个隔离字段：`pgIdentity` / `pgService` / `milvusIdentity` / `milvusService` / `neo4jIdentity`；任一字段两组相同 ⇒ **exit 2 拒绝**。
- ⇒ **同一 PG 服务上 4 个不同库名 ⇒ 仍被拒**（`pgService` 相同）；**同一 Milvus 端口上 4 个逻辑库 ⇒ 仍被拒**（`milvusService` 相同）；**同一 Neo4j 实例上 4 个逻辑库 ⇒ 仍被拒**（`neo4jIdentity` 只取 `host:port`，不含库名）。
- ⇒ 四组必须占用 **4 个不同 PG 端口 + 4 个不同 Milvus 端口 + 4 个不同 Neo4j 端口**。

## 4　本机资源基线（2026-12-31 只读实测）

### 4.1 现有容器与端口（`docker ps` 只读）

| 容器 | 宿主端口 | 角色 | 对四组的可用性 |
|---|---|---|---|
| `qa-postgres` | **5433** | 共享栈 PG（`qa_metadata`） | **不可用**（共享；且属禁写面） |
| `qa-pg-a1` | **5434** | 本包专用测试 PG 实例 | 仅 1 套 ⇒ 覆盖不到 4 组 |
| `qa-milvus` | **19530**（+9091 metrics） | 共享栈 Milvus | **不可用**（守卫默认拒绝 19530，见 §4.4） |
| `qa-neo4j` | 7687 / 7474 | 共享栈 Neo4j | **不可用**（守卫显式拒绝默认端口 7687） |
| `qa-neo4j-test` | **7688** / 7475 | 测试实例 Neo4j | 仅 1 套 |
| `qa-mysql-demo` | 3306 | demo MySQL | 与四组无关 |
| `qa-objects` | 9000/9001 | MinIO | 与四组无关 |
| `qa-backend` / `qa-frontend` / `qa-agent-orchestration-worker` / `qa-document-worker` / `qa-parse-engine` | 8000 / 5173 / — | 共享应用栈 | 与四组无关 |

### 4.2 四组目标端口：**一个都不存在**

| 需求 | 目标端口（沿用 R20 `isolated-synthetic` 快照集） | 本机实测 |
|---|---|---|
| PG ×4 | 5437 / 5438 / 5439 / 5440 | **全部无监听**（`lsof -iTCP -sTCP:LISTEN` 无 5437–5440） |
| Milvus ×4 | 19601 / 19602 / 19603 / 19604 | **全部无监听** |
| Neo4j ×4 | 17688 / 17689 / 17690 / 17691 | **全部无监听** |

### 4.3 数据面现状（只读 SELECT / 只读 API）

| 面 | 实测 | 含义 |
|---|---|---|
| PG 5434 库清单 | 存在大量 `qa_metadata_test*` 库（`qa_metadata_test`、`_a01`、`_b03`、`_v152_r20`、`_q4b08` …），**四组目标库 `qa_metadata_test_q4b08_a/_b/_c/_d` 不存在** | 库可在同一实例上建，**但同实例 ⇒ `pgService` 相同 ⇒ 被守卫拒** |
| 本包专用库 `qa_metadata_test_q4b08` | `alembic_version` = **`0235`**（head） | 迁移基线已到位（口径：`backend/.env` 的 `DATABASE_URL` 指向 5434） |
| Milvus 19530 逻辑库 | `['default', 'qa_d01', 'qa_b02_test', 'qa_test', 'qa_ci']` | **无** `qa_v152_r20_a..d` / `qa_q4b08_*` |
| Neo4j 7688 逻辑库 | 仅 `neo4j`（default）+ `system` | 四组需 **4 个独立实例**，不能靠逻辑库拆分 |

### 4.4 守卫对本机现有资源的判定（可复核）

| 目标 | 守卫判定 | 证据 |
|---|---|---|
| 四组共用 5434 + 19530 + 7688 | **exit 2**：`拒绝：不同组共用 PG 服务（pgService）：A,B,C,D` | `evidence/03-matrix-probe-scenarios.json` S1；`evidence/13-run-negative-shared.log` |
| Milvus 同端口仅换逻辑库 | **exit 2**：`不同组共用 Milvus 服务（milvusService）` | `evidence/09-isolation-granularity.json` E1 |
| Neo4j 同端口（仅换库） | **exit 2**：`不同组共用 Neo4j 服务（neo4jIdentity）` | 同上 E2 |
| PG 同端口仅换库名 | **exit 2**：`不同组共用 PG 服务（pgService）` | 同上 E3 |
| 守卫允许的 Milvus 端口（非 CI） | 默认仅 **`{19531}`**；`CI=true` 时 `{19530, 19531}`；`B03_ALLOWED_MILVUS_PORTS` 可显式放行任意端口 | `b03_experiment_guard.py:153-166` |
| 本包 `.env` 口径解析 A 组 | **exit 2**：`缺少 TEST_DATABASE_URL`（`.env` 只有 `DATABASE_URL`） | `evidence/04-guard-restore-check.log`；`evidence/03` S6 |
| Milvus 19530 且未设白名单/`CI=true` | **exit 2**：`拒绝非独占 Milvus 端口：19530（允许 [19531]）` | `evidence/03` S8 |

### 4.5 运行器接线事实（决定"正式跑"怎么给资源）

| 事实 | 值 | 来源 |
|---|---|---|
| 四组环境入口 | `int08_group_runner.py run --env-file <JSON>`，JSON 形如 `{"A": {...}, "B": {...}, "C": {...}, "D": {...}}` | `int08_group_runner.py:78-110`（`loadGroupEnvs`）、`:431-442` |
| ambient 剥离清单 | `ISOLATION_ENV_VARS`（`:41-57`）含 `TEST_DATABASE_URL` / `DATABASE_URL` / `TEST_NEO4J_URI` / `MILVUS_URI` / `MILVUS_TEST_DB_NAME` / `QA_TEST_PG_RESET` / `WIKI_BATCH_VECTOR_DELETE_ENABLED` / `WIKI_VECTOR_SYNC_ENABLED` / `B03_IMAGE_DIGEST` / `B03_ALLOWED_MILVUS_PORTS` / `B03_ALLOW_REMOTE_SERVICES` / `QA_TEST_DB_ALLOW_REMOTE` | 同上 |
| ⇒ 推论 | **`B03_ALLOWED_MILVUS_PORTS`、`B03_IMAGE_DIGEST`、`QA_TEST_DB_ALLOW_REMOTE` 必须写进 `--env-file` 的每个组 env 内**；写在 shell ambient 里会被剥离 | 同上（`_prepareSubprocessEnv` `:196-214`） |
| 默认执行命令 | `pytest <integration 分片文件> -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1` | `int08_group_runner.py:181-192`；分片清单 = integration 测试文件排序后下标 mod 4（`int08_group_matrix.py:190-207`） |
| 执行并发 | **片与片串行、组与组串行**（`for shard in sorted(shards)`，`int08_group_runner.py:301-306`） | 同上 |
| 单片超时 | 默认 **5400 s = 90 min**（`int08_group_matrix.py:46`） | 同上 |
| 测试库约束 | `TEST_DATABASE_URL` 必须匹配 `qa_metadata_test*` 且主机回环（否则需 `QA_TEST_DB_ALLOW_REMOTE=1`）；显式给出 `TEST_DATABASE_URL` 时 `DATABASE_URL` 会被对齐到它 | `backend/app/tests/conftest.py:38-45`；`backend/app/tests/_pg_support.py:40-73` |

## 5　恢复资源基线（只读盘点）

| 资源 | 实测 | 缺口 |
|---|---|---|
| PG 备份（共享栈 5433 `qa_metadata`） | `backups/pg/` 4 份 dump，各约 **19 MB**：`qa_metadata_2026-12-29_1622` / `_1804` / `qa_metadata_2026-12-30_1236` / `qa_metadata_pre0235_2026-12-31_0849` | 备份/调度入口存在（`scripts/backup_pg.sh`、`scripts/install_pg_backup_cron.sh`），但**产物落在共享栈目录**，**非本包专用** |
| PG 备份（测试实例 5434 `qa-pg-a1`） | 仅 1 份 `qa_metadata_test_20261014_2322.dump`（2026-10-14） | **无 `qa_metadata_test_q4b08_*` 的备份**；四组库尚未建，无可备份对象 |
| Neo4j 备份 | `qa-neo4j`（7687 共享）目录 3 份 dump（约 20–21 MB，2026-09-30 ×2 / 2026-10-14 ×1）+ `backup.log` | **测试实例 `qa-neo4j-test`（7688）无备份目录**；备份脚本默认目标是共享容器 `qa-neo4j` |
| Milvus 备份 | `backups/milvus/` 3 份卷归档（2026-12-21）：data 263 MB / etcd 9.1 MB / minio 143 KB | **仅共享栈卷**（`qa-system_milvus_*`）；四组实例无卷备份 |
| 卷体量（只读 `du`） | `qa-system_pg_data` 3.0 G、`qa-system_neo4j_data` 821.2 M、`milvus_data` 434.3 M、`milvus_etcd` 125.2 M、`milvus_minio` 126.1 M | — |

来源：`evidence/06-backup-coverage.log`（目录清单 + 卷体量）、`evidence/08-recovery-duration.log`（dump 体量）。

## 6　恢复/回退授权基线

| 项 | 值 | 来源 |
|---|---|---|
| 恢复演练授权人 | **发布负责人（待签）** | `Harness/changes/2026-12-27-v152-r18/恢复对账.md §1`（状态：未执行/待验） |
| 恢复窗口（起止 UTC） | **待填**（无任何窗口登记） | 同上 |
| 批准记录 | **待附**（无工单号） | 同上 |
| 本轮审批清单 | `B5/B08-QUOTA` = **硬阻断 / 未分配**；`B5/B08-RESTORE` = **硬阻断 / 未授权**；`B5/B08-KEYS` = **待补 / 未复核** | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/approval-checklist.csv:20-22` |
| 12 键唯一性 | 本包已复核（`evidence/11`）：12 个 `(round, group)` 键唯一、每轮 4 组各 1 次 ⇒ **键唯一性通过**（B08-KEYS 的"键"部分可结） | `evidence/11-plan-keys-and-fixture-precondition.log` |

## 7　口径声明（三层区分，全包统一）

| 层 | 含义 | 本包用法 |
|---|---|---|
| **已验证可用** | 本轮有真实读数支撑 | 只用于 §4 的本机实测与 evidence 读数 |
| **计划可用** | 有设计/脚本支持，但**无真实实例** | 四组目标形态（`evidence/03` S4 / `evidence/09` E5 为**协议正例**，**不是真实四组运行**） |
| **待验** | 缺证或未授权 | 恢复演练、恢复窗口、镜像 digest、四组真实运行记录 |

> 「端口通」≠「获准可用」；「合成快照 ACCEPT」≠「真实四组可跑」；「计划可用」≠「已验证可用」。
