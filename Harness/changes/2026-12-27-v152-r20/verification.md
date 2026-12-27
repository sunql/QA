# B5 · R20 · verification

> 环境：基线 `fe2fe77e0ed325085945ef8c921f41dd30149e36`（`feat/v152-r20`）；Python 3.12.16；
> PG `127.0.0.1:5434/qa_metadata_test_v152_r20`（独立测试库，**未碰 5433 的 `qa_metadata`**）；
> Neo4j `bolt://localhost:7688`；Milvus `http://127.0.0.1:19530`（单实例，四套未供给）。
> 所有 pytest 经 `~/.qa-tools/qa_pytest_lock.py` 串行锁执行；未 push/未触发远端 CI；未触生产。

## 1. 代码提交与差异

- 代码提交：`10321d0d（编排器代码 2528a1ee）`（分支 `feat/v152-r20`，基线 `fe2fe77e`）；归档随后提交。
- 新增：`scripts/ci/int08_group_matrix.py`、`scripts/ci/int08_group_runner.py`；
- 修改：`backend/app/tests/unit/test_v15_int08_experiment_guard.py`（+7 节点，12 → 19；无新增测试文件）；
- 未改：守卫/三轮分析器/CI workflow/迁移/生产默认开关/旧归档（`evidence/unchanged-check.txt`：`git diff` 为空，workflow 无引用）。

## 2. 起始回归与守卫复核（T02）

| # | 命令（摘要） | 预期 | 实际 | 退出码 | 证据 |
|---|---|---|---|---|---|
| V-01 | `pytest -vv -p no:randomly app/tests/unit/test_v15_int08_experiment_guard.py app/tests/unit/test_v14_b05_three_rounds.py`（经 pytest 锁，独立测试库） | 全部通过 | **36 passed**（守卫/编排器 19 + 分析器 17；1 warning pkg_resources） | 0 | `evidence/pytest-final-guard-analyzer.log` |
| V-02 | `b03_experiment_guard.py group --group A --json`（隔离合成环境 A：PG 5437/Neo 17688/Milvus 19601） | 接受 | JSON 快照（`environmentId=A-ef5eccc0dbcc`） | 0 | `evidence/guard/group-a-isolated.json` |
| V-03 | `b03_experiment_guard.py group --group A --json`（A 组开关设成 `WIKI_BATCH_VECTOR_DELETE_ENABLED=true`） | 拒绝 | `拒绝：组 A 要求 WIKI_BATCH_VECTOR_DELETE_ENABLED=false，实得 true` | 2 | `evidence/guard/group-shared-mismatch.err` |
| V-04 | `b03_experiment_guard.py matrix --groups-dir evidence/guard/groups`（4 组隔离合成快照） | 接受 | ok=true，4 独立环境标识，runtimeFingerprint 一致 | 0 | `evidence/guard/matrix-isolated.out` |
| V-05 | `b03_experiment_guard.py matrix --groups-dir evidence/guard/groups-shared`（4 组共用本机单实例真实快照） | 拒绝 | `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D` | 2 | `evidence/guard/matrix-shared.err` |
| V-06 | `b03_experiment_guard.py rounds --manifest Harness/changes/2026-12-27-v152-int-08/rounds.json --json` | 拒绝缺轮 | `拒绝：第 2 轮未完成（complete=False/取消/超时），拒绝拼轮` | 2 | `evidence/guard/rounds-missing.err` |
| V-07 | `pytest -q -p no:randomly app/tests/integration/test_b03_pg_reset.py`（独立测试库） | 全部通过 | **24 passed / 1 failed**：`test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 硬编码断言库名 `qa_metadata_test`（本库 `qa_metadata_test_v152_r20`） | 1 | `evidence/pytest-pg-reset.log`（与 INT-08 B6 同因；**未改断言/未换库掩盖**） |
| V-08 | `ruff check --config backend/pyproject.toml scripts/ci/int08_group_matrix.py scripts/ci/int08_group_runner.py backend/app/tests/unit/test_v15_int08_experiment_guard.py` | 通过 | All checks passed | 0 | `evidence/ruff.log` |

复核结论：4 组定义（A/B/C/D 批准开关）、指纹字段（`runtimeFingerprint`/`switchFingerprint`/`imageDigest`/`environmentId`/隔离身份）
与既有 12 个守卫单测口径一致；未修改守卫。3 种顺序 ABCD/DCBA/BADC 由编排器 `ORDER_SEQUENCES` 定义并被单测固定。

## 3. 分组编排器（T03，先失败测试）

| # | 步骤 | 预期 | 实际 | 退出码 | 证据 |
|---|---|---|---|---|---|
| V-09 | RED：新增编排器测试后运行守卫测试文件 | 因缺少编排器失败 | `ModuleNotFoundError: No module named 'int08_group_runner'`（收集失败） | 2 | `evidence/pytest-red.log` |
| V-10 | GREEN：实现两模块后运行守卫测试文件 | 新节点通过 | 首次 GREEN **17 passed**（原 12 + 新 5）；审查修复后 **19 passed**（原 12 + 新 7） | 0 | `evidence/pytest-green3.log`、`evidence/pytest-final-guard-analyzer.log` |
| V-11 | 合成 fixture 编排（`tests` 内 fake runner；归档另留标注合成的运行） | 产出 12 行、顺序 ABCD/DCBA/BADC、每行 4 分片计时/最慢片/环境指纹/退出码 | 12 records；`slowestShard=2`、`slowestShardSeconds=5.1/5.2/5.3`、`totalSeconds=9.9/10.3/10.7`；`validate` ok | 0 | `evidence/synthetic/out/group-matrix.csv`、`evidence/synthetic/report.json`、`evidence/synthetic/validate-valid.json` |
| V-12 | 合成 fixture 缺组/缺轮/混 SHA/共享 PG/Milvus/Neo4j/未完成/重复/环境漂移/缺片/混清单/非 4 分片/混分片数/0 分片/混 `snapshot_set`/篡改汇总计时 | 全部拒绝 | 17 个变异分支逐一抛 `GroupRunnerError`（见 `test_group_runner_validate_rejects_bad_records`；36 passed 日志） | 0（测试通过） | `evidence/pytest-final-guard-analyzer.log` |
| V-13 | 合成 fixture 共享实例拒绝（预检） | 拒绝且不启动任何命令/不写文件 | `拒绝：不同组共用 PG 库（pgIdentity）：A,B,C,D`；CLI `run` exit 2 且无 `group-matrix.csv` | 2 | 单测 `test_group_runner_cli_plan_validate_and_reject_shared`；`evidence/synthetic/` |
| V-14 | 同一输出目录重复 `run` | 拒绝覆盖 | `拒绝：输出目录已存在分组记录 …（不混历史数据，拒绝覆盖）` | 2（单测） | 单测 `test_group_runner_runs_twelve_records_with_timing_and_slowest_shard` |
| V-15 | CLI `plan --json` | 12 个运行位 | count=12，orders ABCD/DCBA/BADC | 0 | `evidence/synthetic/plan.json` |
| V-16 | CLI `validate --matrix evidence/synthetic/out/group-matrix.csv --json` | ok | ok=true，records=12 | 0 | `evidence/synthetic/validate-valid.json` |
| V-16b | 默认执行器路径/参数与异常分支（单测，monkeypatch `subprocess.run`） | 绝对路径产物 + CI 参数；超时 124 / 启动失败 127；父进程目标变量剥离；坏模板拒绝 | cwd 与 `QA_PHASE_LOG`/`PYTHONPATH` 均为绝对路径；`MILVUS_DB_NAME` 不串入；`{unknown}` 模板抛 `GroupRunnerError` | 0（测试通过） | `test_group_runner_default_runner_uses_absolute_paths_and_ci_command`（36 passed 日志） |
| V-16c | 非 UTF-8 矩阵文件 `validate` | 拒绝而非 traceback | `拒绝：无法读取分组矩阵（UnicodeDecodeError）`，exit 2 | 2 | 单测 `test_group_runner_cli_plan_validate_and_reject_shared` |

> ⚠️ `evidence/synthetic/*` 的 `snapshot_set` 为 `synthetic-r20-fixture-NOT-REAL`、`sha` 为 `synthetic-not-a-candidate`，
> 只证明编排/校验逻辑，**不是**四组实机记录，不得作为 C04 证据。

## 4. 四组实机执行（T04）——待验

- 预期：4 套隔离 PG/Milvus/Neo4j（或远程 runner）按 ABCD、DCBA、BADC 各跑一遍，产出 12 份分组记录。
- 实际：**未执行**。`docker ps` 仅 1 套 PG（5434 `qa-pg-a1`）、1 套可用 Milvus（19530）、1 套 Neo4j（7688）；
  `matrix` 共享快照被守卫拒绝 exit 2。**未伪造 12 行**：归档 `group-matrix.csv` 仅一行 `pending-待验`。
- 证据：`evidence/docker-ps.txt`、`evidence/guard/matrix-shared.err`、`group-fingerprints.csv`（标注 shared-local REJECT / isolated-synthetic 协议 ACCEPT）。
- 责任人：环境方 + D 线 + B5。复跑条件：4 套隔离服务/远程 runner 到位；命令见 `summary.md` §6。

## 5. 冻结三轮（T05）——待验

- 预期：冻结 SHA/镜像/依赖/配置后，发布负责人连续触发 3 轮完整 CI，每轮填 `rounds.json`，`b03_experiment_guard.py rounds` exit 0；独立门禁单列，失败/跳过/取消分开记录。
- 实际：**未执行**（不 push、不触发远端 CI、候选未冻结）。`rounds.json` 三轮均 `complete=false/status=missing`；
  守卫校验拒绝（`evidence/guard/rounds-pending-reject.err`）；不拼历史轮次（int-08 的 `31f910ee` 轮不是同 SHA）。
- 责任人：发布负责人（D1/D4）+ CI。复跑条件见 `summary.md` §6。

## 6. 交互与计时（T06）——待验

- 预期：基于 12 份记录本身计算单项开销/四组交互/最慢片，并与 `main` 分片耗时对照。
- 实际：**待验**（缺 12 份记录）。**不据单组或小样外推**；未计算交互结论。
  记录列已包含 `slowestShard`/`slowestShardSeconds`/`totalSeconds`/`timerOverheadSeconds`/`shardSeconds`，可供 C04 完成后直接汇总。
  既有参考（不同 SHA，仅对照不拼轮）：INT-08 归档记录 main@`31f910ee` 分片 `3243/3528/4765/3870s`（最慢 s2）。
- 责任人：B5（C04 后）。

## 7. 回退与恢复（T07）

| # | 检查 | 预期 | 实际 | 证据 |
|---|---|---|---|---|
| V-17 | `restore-check --json`（干净 env） | ok / exit 0 | `full/false/true`，ok=true，exit 0 | `evidence/guard/restore-check-default.json` |
| V-18 | `QA_TEST_PG_RESET=selective restore-check --json` | 拒绝 | ok=false，exit 2 | `evidence/guard/restore-check-selective.json` |
| V-19 | 既有守卫/三轮分析器/INT-08 归档相对基线是否有改动 | 无改动 | `git diff --stat fe2fe77e -- ...` 为空，exit 0 | `evidence/unchanged-check.txt` |
| V-20 | 新增工具是否接入 CI | 否（关闭态） | `.github` 无引用 | `evidence/unchanged-check.txt` |
| V-21 | 测试库可查、迁移头一致 | 可查 + 0233 | `qa_metadata_test_v152_r20|0233` | `evidence/restore-db-check.txt` |
| V-22 | 服务/快照是否被新建/销毁/改写 | 无 | 未起停容器；`docker ps` 既有容器状态未变（Up 3 days 等） | `evidence/docker-ps.txt` |

未执行：四组隔离实例恢复/快照对账（四组实例未供给，随 C04 待验）；详见 `restore.md`。

## 8. 验收矩阵（R20.C01–C09）

| 编号 | 结论 | 证据（本条） | 待验/责任人/复跑条件 |
|---|---|---|---|
| R20.C01 | **通过** | `baseline.md`、`evidence/baseline-git.txt`、`evidence/environment.txt`、`evidence/alembic-heads.txt` | 无 |
| R20.C02 | **通过** | V-01..V-06、V-08；守卫/分析器未改（V-19）；3 顺序由编排器单测固定（原 12 守卫单测全过 + 新 7 编排器单测） | 无（真实四组另见 C04） |
| R20.C03 | **通过** | V-09..V-16；缺组/缺轮/混 SHA/共享实例/未完成/缺片拒绝；不覆盖历史；归档未造 12 行 | 无 |
| R20.C04 | **待验（外部阻塞）** | `group-matrix.csv`（pending-待验）、`group-fingerprints.csv`（shared REJECT/isolated-synthetic 协议）、`evidence/docker-ps.txt` | 环境方 + D 线 + B5：4 套隔离服务或远程 runner 到位后按 `summary.md` §6 跑 `run` + `validate` |
| R20.C05 | **待验（外部阻塞）** | `rounds.json`（3 轮 missing）、`evidence/guard/rounds-pending-reject.err`（exit 2）、`evidence/guard/rounds-missing.err` | 发布负责人（D1/D4）+ CI：冻结候选后触发 3 轮完整 CI，每轮填 `rounds.json` 并校验；独立门禁单列 |
| R20.C06 | **待验** | 记录列含分片计时/最慢片/开销（V-11）；未据单组/小样外推 | B5：C04 12 份齐备后基于记录本身汇总 |
| R20.C07 | **通过（授权范围）** | V-17..V-22、`restore.md`、`rollback.md`；工具关闭态可 `git revert` | 四组实例恢复对账随 C04 待验 |
| R20.C08 | **部分通过 / 待验** | 交接件齐备（六件套+`group-matrix.csv`+`rounds.json`+`group-fingerprints.csv`+`restore.md`+`evidence/`）；缺 12 份与三轮结果 | B5 已在归档提供定位与复跑命令；发布负责人按 C04/C05 补齐后交 R12/R18 |
| R20.C09 | **通过** | 未实测项集中列于 `summary.md` §5 并指定责任人/复跑条件；未造 12 行、未拼轮、未代签 | 无 |
