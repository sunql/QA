# B5 · R20 · design（分组编排器最小实现）

## 1. 问题与边界

INT-08.C04 需要 **ABCD / DCBA / BADC 三个执行顺序 × A/B/C/D 四组 = 12 份分组记录**；仓库已有四组环境守卫
（`scripts/ci/b03_experiment_guard.py`）与三轮分析器（`analyze_three_rounds.py`），但没有把 3×4 次运行编排起来、
逐次记录计时/环境指纹/最慢片/退出码并校验 12 份完整性的工具。R20.T03 只补这一最小实现；**不动守卫口径、
CI 配置、分片算法、超时或测试门槛**，也不造 12 行真实记录。

## 2. 候选方案对比

| 方案 | 说明 | 优点 | 缺点 | 结论 |
|---|---|---|---|---|
| A. 纯 shell 循环 + 手工填 CSV | 在 runbook 里写嵌套循环调用 `run_b03_group.sh`，人工聚合 | 无代码 | 无法自动拒绝共享实例/缺组/缺轮/混 SHA；易复制错行；计时与退出码靠人工 | 否 |
| B. 单独 Python 编排器（拆「模型/校验」与「执行/CLI」两模块） | 复用守卫做环境与矩阵校验；标准库实现；可注入执行器供单测 | 拒绝逻辑复用既有守卫；可测；不落凭据；默认命令与 CI 同口径；工具可关闭保留 | 新增 2 个离线脚本 | **采用** |
| C. 直接改 CI workflow 用 matrix 产出 | CI 原生 matrix 跑四组 | 可分片并行 | 改 CI 配置/门槛；本机无 4 套隔离服务；超出授权边界 | 否 |

## 3. 模块划分（符合仓库「小文件 / 函数 <50 行」）

| 文件 | 职责 | 行数 |
|---|---|---|
| `scripts/ci/int08_group_matrix.py` | 常量（四组/三顺序/CSV 列）、`RunSpec`/`ShardRun`、`buildPlan`、CI integration 分片清单与清单指纹、`_buildRow`、`readGroupMatrix`、`validateGroupRows` | ~624 |
| `scripts/ci/int08_group_runner.py` | 环境 JSON 装载、守卫校验、逐组逐片执行（默认 pytest 参数与 `ci.yml` 一致，可 `--command` 模板）、写 `group-matrix.csv`、`plan/run/validate` CLI | ~491 |

复用点：
- `b03_experiment_guard.resolveGroupEnv` + `validateMatrix`：单组开关/隔离、四组互不共享、依赖/镜像指纹一致（只允许批准开关不同）、独立脱敏 `environmentId`；
- `b03_experiment_guard.validateFrozenRounds`：12 份记录汇总为三轮后直接调用，**缺轮 / 混 SHA / 混清单 / 未完成拒绝**；
- `ci_perf_rounds.EXPECTED_SHARD_COUNT`：默认 4 分片口径与分析器一致；记录逐片计时并校验缺片；
- 分片算法与 `ci.yml` 一致：`app/tests/integration` 下 `test_*.py` 排序后按**下标 mod 4** 切分，空分片拒绝。

## 4. 数据契约（`group-matrix.csv` 一行 = 一轮一组的 4 分片汇总）

列：`snapshot_set, order, round, group, position, pgResetMode, wikiBatchEnabled, wikiVectorSyncEnabled,
environmentId, runtimeFingerprint, switchFingerprint, imageDigest, pgIdentity, pgService, milvusIdentity,
milvusService, neo4jIdentity, sha, manifestSha256, shardCount, slowestShard, slowestShardSeconds,
totalSeconds, timerOverheadSeconds, shardSeconds, exitCode, complete, status, notes`

- `round 1=ABCD, 2=DCBA, 3=BADC`；`position` 1..4；
- 环境字段均为守卫 `ResolvedEnv` 的脱敏快照（不含账号/口令/连接串）；
- `shardSeconds` 形如 `0=1.100;1=2.100;2=5.100;3=1.600`，`timerOverheadSeconds = wall - sum(shardSeconds)`；
- `exitCode` 取首个非零分片退出码（全 0 为 0）；`complete` 标记是否所有分片正常结束（超时 124 / 启动失败 127 ⇒ False）；
- `status`：`passed` / `failed`（保留失败结果）/ `incomplete`（不得参与交互计算）。

## 5. 拒绝规则（先拒绝、后执行）

跑前（不启动任何命令）：
1. `--sha` 为空 ⇒ 拒绝；
2. 环境缺组 / 未知组 / 组开关不符 / `WIKI_VECTOR_SYNC_ENABLED!=true` / 共享 PG/Milvus/Neo4j / 依赖或镜像指纹不一致 ⇒ 拒绝（复用守卫）；
3. 输出目录已有非空 `group-matrix.csv` ⇒ 拒绝（不混历史数据、不覆盖证据）；
4. 无 integration 测试文件 / 分片为空 ⇒ 拒绝。

校验 12 份记录（`validate` CLI 与 `run` 结束前共用）：
缺组、缺轮（仅 1/2/3，且顺序必须分别为 ABCD/DCBA/BADC、position 正确）、重复、数量不是 12、
未完成（`complete=False`）、`shardCount != 4`（必须与 CI 4 片口径一致）、缺片/超界分片、最慢片/汇总计时与分片计时不一致、混 SHA、混测试清单、混 `snapshot_set`、
同组三轮环境指纹漂移、四组共享实例/开关不符/依赖指纹不一致、镜像 digest 跨轮不一致 ⇒ 一律 `拒绝：...`，退出码 2。

## 6. 执行器注入与合成 fixture（先失败测试，不造真实 12 行）

- `runGroupMatrix(..., runner=...)` 允许注入 `CommandRunner`：真实运行用默认子进程执行器（`python -m pytest <shard files> -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1`，cwd=backend，QA_PHASE/OPS/SESSION 日志落每组分片目录）；
- 单测用**明确标注为合成**的 fixture（`snapshot_set=synthetic-r20-test` / `sha=candidate-sha-synthetic`，不连接服务）验证 12 行产出、顺序、计时、最慢片、失败保留与全部拒绝分支；
- **真实归档 `group-matrix.csv` 不写 12 行**（缺 4 套隔离实例，T04 待验，仅一行 `pending-待验`）。

## 7. 不变量

- 默认执行器以守卫校验后的**有效开关**覆盖环境（`WIKI_VECTOR_SYNC_ENABLED` 恒 `true`），并先从父进程环境剥离目标变量（PG/Neo4j/Milvus 连接与开关）再注入本组值，避免调度器残留串组；
- 路径全部解析为绝对路径（repoRoot/outDir/workDir/PYTHONPATH/QA_*_LOG），相对 `--out` 也不会把产物写到错误目录；
- 不修改任何既有文件（守卫/分析器/CI/既有归档）；新增工具不接入 `.github/workflows`（关闭态，可留可回退）；
- 凭据只存在调用方环境文件/进程环境，不写入 CSV、报告或归档。
