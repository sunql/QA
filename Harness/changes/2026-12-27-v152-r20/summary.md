# B5 · R20 四组性能与 12 份分组记录 · summary（V1.5.2 第三批补单）

- **日期**：2026-12-27
- **分支 / 提交**：`feat/v152-r20` @ `10321d0d（编排器代码 2528a1ee）`（代码/测试）；基线 `origin/main` = `fe2fe77e0ed325085945ef8c921f41dd30149e36`；归档随后提交；**未 push、未开 PR、未合并、未动生产、未触发远端 CI**
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R20_四组性能与12份分组记录.md`
- **审计对照**：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md` 第 1 节 #5（INT-08.C04 无编排器）
- **迁移 / 开关 / 生产代码**：**无 / 无 / 无**（`alembic heads` = `0233` 单头）
- **归档**：`Harness/changes/2026-12-27-v152-r20/`
- **任务状态**：**DONE_WITH_CONCERNS**（T01/T02/T03/T07 完成；T04/T05/T06 因无 4 套隔离服务与无远端 CI 触发授权待验；不造 12 行、不拼轮）

## 1. 需求

INT-08.C04 要求四组（A/B/C/D）按三个顺序（ABCD、DCBA、BADC）交错执行并保留 **12 份分组记录**；此前仓库只有
四组环境守卫、矩阵模板与 1 轮真实记录，没有产出 12 份记录的编排器。本单补最小分组编排器、复核守卫与矩阵、
在授权范围内补齐证据，并给 R12 冻结候选与 R18 G1 提供交接件（缺项单列待验）。

## 2. 设计评审

| 方案 | 取舍 | 结论 |
|---|---|---|
| 纯 shell 循环 + 人工填表 | 无拒绝逻辑、易错行、无法校验缺组缺轮混 SHA | 否 |
| 独立 Python 编排器（模型/校验 + 执行/CLI 两模块） | 复用守卫矩阵/冻结三轮校验；可注入执行器单测；默认命令与 CI 同口径；不落凭据 | **采用** |
| 改 CI workflow matrix 产出 | 越权改 CI/门槛，本机无 4 套隔离服务 | 否 |

详见 `design.md`。

## 3. 数据模型变更

无数据库/ORM/迁移变更。新增离线 CSV 契约 `group-matrix.csv`（29 列，一行 = 一轮一组 4 分片汇总：
脱敏环境指纹、`slowestShard`、`slowestShardSeconds`、`totalSeconds`、`timerOverheadSeconds`、`shardSeconds`、
`exitCode`、`complete`、`status`），由 `scripts/ci/int08_group_matrix.py` 定义与校验。

## 4. 接口契约变更

无 HTTP API/DTO/状态机变更。新增 CLI（离线工具，未接入 CI）：

- `python3 scripts/ci/int08_group_matrix.py` 无 CLI；`int08_group_runner.py`：
  - `plan --json` → 3 顺序 × 4 组 = 12 运行位；
  - `run --env-file <四组环境 JSON> --out <目录> --sha <候选SHA> [--command 模板] [--python ...] [--snapshot-set ...] [--repo-root ...] [--json]`
    → 预检守卫（缺组/共享实例/开关不符拒绝 exit 2）→ 逐组逐片执行 → 逐行追加 CSV → 末了校验 12 份；
  - `validate --matrix <group-matrix.csv> --json` → 校验缺组/缺轮/混 SHA/共享实例/未完成/缺片；拒绝 exit 2。
- 拒绝统一以 `拒绝：...` 写 stderr，退出码 2；`run` 若结构完整但有失败退出码记录则返回 1（失败保留，不吞）。

## 5. 实现要点

- `scripts/ci/int08_group_matrix.py`（新增，~624 行）：`ORDER_SEQUENCES`（ABCD/DCBA/BADC）、`buildPlan()`、
  `collectIntegrationTests`/`buildShardFiles`（与 `ci.yml` 一致：排序后下标 mod 4、空分片拒绝）、
  `shardManifestSha256`、`_buildRow`、`readGroupMatrix`、`validateGroupRows`。
- `scripts/ci/int08_group_runner.py`（新增，可执行，~491 行）：`loadGroupEnvs`、`resolveGroupMatrix`
  （复用 `b03_experiment_guard.resolveGroupEnv`/`validateMatrix`）、默认执行器（`python -m pytest <shard files>
  -q -p no:randomly -p ci_phase_times --durations=50 --durations-min=1`，cwd=`backend`，写 QA_PHASE/OPS/SESSION 日志）、
  `runGroupMatrix`、CLI。
- 校验复用：`b03_experiment_guard.validateMatrix`（四组隔离/开关/依赖与镜像指纹）+
  `validateFrozenRounds`（缺轮/混 SHA/混清单/未完成拒绝）+ `ci_perf_rounds.EXPECTED_SHARD_COUNT`（4 分片口径；记录 `shardCount` 必须为 4，逐片计时与 `slowestShard`/`totalSeconds` 交叉校验）；
  子进程环境先剥离父进程目标变量再注入本组值；路径统一解析为绝对路径。
- 不修改守卫、三轮分析器、CI 配置/分片/门槛、既有归档；输出目录已有非空 `group-matrix.csv` 拒绝覆盖（不混历史数据）。
- 测试（无新增测试文件）：`backend/app/tests/unit/test_v15_int08_experiment_guard.py` 追加 7 节点（12 → 19）：
  `test_group_runner_plan_is_three_orders_times_four_groups`、
  `test_group_runner_resolves_isolated_matrix_and_rejects_shared_or_missing`、
  `test_group_runner_runs_twelve_records_with_timing_and_slowest_shard`、
  `test_group_runner_validate_rejects_bad_records`、
  `test_group_runner_cli_plan_validate_and_reject_shared`、
  `test_group_runner_default_runner_uses_absolute_paths_and_ci_command`、
  `test_group_runner_build_shard_files_rejects_non_ci_shard_count`。

## 6. 测试

| 项 | 结果 | 证据 |
|---|---|---|
| RED（先写失败测试） | `ModuleNotFoundError: int08_group_runner`，收集失败 exit 2 | `evidence/pytest-red.log` |
| 守卫 + 三轮分析器 + 编排器单测 | **36 passed**（19 + 17），exit 0（经 `qa_pytest_lock.py`） | `evidence/pytest-final-guard-analyzer.log` |
| PG 清理起始回归 | 24 passed / 1 failed（硬编码库名 `qa_metadata_test` 环境差异，未改断言），exit 1 | `evidence/pytest-pg-reset.log` |
| 守卫 CLI 复核 | group 隔离 exit 0；开关不符 exit 2；matrix 隔离 exit 0；共享 exit 2；rounds 缺轮 exit 2 | `evidence/guard/` |
| 合成 fixture 编排 | 12 records / 校验 exit 0；共享实例拒绝 exit 2 且不写文件（`synthetic-r20-fixture-NOT-REAL`） | `evidence/synthetic/` |
| ruff | All checks passed，exit 0 | `evidence/ruff.log` |
| 覆盖率 | 未单独跑全量覆盖率（规则禁止本地全量 `--cov`）；新增脚本由 5 个行为测试覆盖全部拒绝分支与正常编排 | — |

**测试节点变更（交 B5 判定是否重算基线）**：无新增测试文件；既有 unit 文件
`app/tests/unit/test_v15_int08_experiment_guard.py` 节点 12 → 19（+7），unit 按路径哈希分片（文件归属不变）。

## 7. 安全审查

- 未触碰认证/密钥/SQL/外部 API；新增离线脚本只用标准库、无网络调用。
- 环境凭据只来自调用方环境文件/进程环境，**不写入 CSV/报告/错误消息/归档**；CSV 仅存守卫脱敏快照
  （host:port、逻辑库名、指纹；不含账号/口令/连接串）。
- 拒绝路径 fail-closed（共享实例/缺组/缺轮/混 SHA/未完成/缺片/非 4 分片/覆盖历史均 exit 2）；子进程先剥离父进程目标变量再注入有效开关
  （`WIKI_VECTOR_SYNC_ENABLED=true`）；默认命令参数经 `shlex` 模板或列表传递，避免文件名注入；路径绝对化防产物丢失。
- code-review 回执：CRITICAL=0；HIGH=1（shardCount 未对照 CI 4 片口径 + 0 片裸异常）→ 已修复 + 补测；
  MEDIUM=2（相对路径产物丢失、异常路径未统一为拒绝 exit 2）→ 已修复 + 补测；LOW 4 项已处理（环境剥离/快照集一致/汇总计时交叉校验/短行 None/ruff SIM105；默认执行器已补单测）。

## 8. 部署验证

- 本包无部署/生产写入；未起停容器、未触生产与 5433 `qa_metadata`、未触 Milvus `default`。
- 恢复默认开关核对：`restore-check` 默认 exit 0，`selective` exit 2（`evidence/guard/restore-check-*`）。
- 测试库 `qa_metadata_test_v152_r20` 运行后可查、迁移头 0233（`evidence/restore-db-check.txt`）。
- 既有容器/快照未改写（`evidence/docker-ps.txt`）；无新增真实数据行（编排器未执行真实四组）。

## 9. 关联

- 任务书：`docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R20_四组性能与12份分组记录.md`
- 审计对照：`docs/1220/QA_Harness_V1.5.2_R12-R18/00_补充_代码审计未闭环项.md`
- 前置归档：`Harness/changes/2026-12-27-v152-int-08/`（INT-08 守卫/矩阵/阻塞记录）、`Harness/changes/2026-12-22-v15-int08/`（runbook/tools）
- 守卫/分析器：`scripts/ci/b03_experiment_guard.py`、`scripts/ci/analyze_three_rounds.py`、`scripts/ci/ci_perf_rounds.py`
- 规则：`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`
- 下游：R12（CI 独立门禁与基线核验）冻结候选、R18 G1（三条业务路径联合验收与冻结建议）

## 10. 验收矩阵结果（C01–C09）

| 编号 | 结论 | 说明 / 证据 |
|---|---|---|
| R20.C01 | **通过** | 基线 SHA/环境/复用证据/差异清单见 `baseline.md`、`evidence/baseline-git.txt`、`evidence/environment.txt` |
| R20.C02 | **通过** | 守卫/矩阵只复用未改口径；原 12 单测 + 分析器 17 通过；共享 exit 2 / 隔离 exit 0；3 顺序由编排器单测固定 |
| R20.C03 | **通过** | 编排器两模块（先 RED 后 GREEN）；缺组/缺轮/混 SHA/共享实例/未完成/缺片拒绝；不混历史、不造 12 行 |
| R20.C04 | **待验** | 12 份实机记录未产出（缺 4 套隔离实例，守卫拒共享）；`group-matrix.csv` 仅 `pending-待验`；合成 fixture 仅证逻辑 |
| R20.C05 | **待验** | 冻结候选三轮未执行（无 push/CI 触发授权，候选未冻结）；`rounds.json` 三轮 missing，守卫拒绝 exit 2；不拼历史轮 |
| R20.C06 | **待验** | 交互与计时须来自 12 份记录；未据单组/小样外推；记录列已含最慢片/分片计时/开销供后续汇总 |
| R20.C07 | **通过（授权范围）** | 默认开关恢复 exit 0；既有守卫/分析器/旧证据未改（diff 空）；无服务/快照改写；工具关闭态可 `git revert`；四组实例恢复随 C04 待验 |
| R20.C08 | **部分通过 / 待验** | 交接件与待验清单可复核（本归档）；12 份分组记录与三轮 CI 结果随 C04/C05 待验 |
| R20.C09 | **通过** | 未实测项单列责任人/复跑条件（§11）；未造 12 行、未拼轮、未代签 G1–G5 |

## 11. 遗留阻塞、责任人与复跑条件

| # | 阻塞/待验 | 影响 | 责任人 | 复跑条件 / 命令 |
|---|---|---|---|---|
| B1 | 无 4 套隔离 PG/Milvus/Neo4j（本机仅 1 套 5434/19530/7688）或远程 runner | C04（12 份记录）、C06、C08 | 环境方 + D 线 + B5 | 四套独立端口/库名就绪，开关矩阵 A(full,false)/B(selective,false)/C(full,true)/D(selective,true)、向量同步恒 true；执行下方命令并保留 12 份记录 |
| B2 | 冻结候选三轮完整 CI 无权限/未冻结（不 push、不触发远端 CI） | C05、C06、C08 | 发布负责人（D1/D4）+ CI | 固定 SHA/镜像 digest/`uv.lock`/配置后连续触发 3 轮同版完整 CI；每轮填 `rounds.json` 并 `b03_experiment_guard.py rounds --manifest` exit 0；独立门禁结果单列，失败/跳过/取消分别记录 |
| B3 | 四组实例恢复/快照对账演练 | C07 扩展 | 环境方 + B5 | 四组实例到位后恢复快照、核对四组 `matrix` 与 `restore-check` |
| B4 | 本包改动接收回执（R12/R18） | T08 联验闭环 | R12/R18 负责人 | 本分支归档交付后回执；协作方未就绪时独立验证已完成 |
| B5 | `baseline.csv` 是否因 7 个新增 unit 节点重算 | CI 基线 | B5 | 无新增测试文件；unit 路径哈希分片不变；由 B5 在合并批次统一判定/重算 |
| B6 | PG 清理起始回归 1 条环境差异（硬编码库名） | 本地 V-07 | 既有测试（非本包修改） | 在 CI 同名库 `qa_metadata_test` 或单独处理；本包不改断言/不换库 |

### 四组实跑复跑命令（B1 解除后）

```bash
# 1) 准备四组隔离环境 JSON（示例：A 组；B/C/D 换端口/库名与批准开关；不要写入仓库）
cat > /tmp/b03-r20-envs.json <<'JSON'
{"A": {"TEST_DATABASE_URL": "postgresql+asyncpg://qa_user:<pw>@127.0.0.1:5437/qa_metadata_test_v152_r20_a",
       "TEST_NEO4J_URI": "bolt://localhost:17688", "MILVUS_URI": "http://127.0.0.1:19601",
       "MILVUS_TEST_DB_NAME": "qa_v152_r20_a", "QA_TEST_PG_RESET": "full",
       "WIKI_BATCH_VECTOR_DELETE_ENABLED": "false", "WIKI_VECTOR_SYNC_ENABLED": "true",
       "B03_ALLOWED_MILVUS_PORTS": "19601,19602,19603,19604"}}
JSON
# 补齐 B/C/D（B: selective/false；C: full/true；D: selective/true；各自独立 PG/Milvus/Neo4j）

# 2) 跑 3 顺序 × 4 组 = 12 份（逐行写 group-matrix.csv；已存在非空文件会拒绝）
python3 scripts/ci/int08_group_runner.py run \
  --env-file /tmp/b03-r20-envs.json --out /tmp/b03-r20/groups \
  --sha <冻结候选SHA> --repo-root "$PWD" --json

# 3) 校验 12 份（缺组/缺轮/混 SHA/共享实例/未完成/缺片 ⇒ exit 2）
python3 scripts/ci/int08_group_runner.py validate \
  --matrix /tmp/b03-r20/groups/group-matrix.csv --json
```

### 冻结三轮复跑命令（B2 解除后）

```bash
# 每轮 CI 完成后由发布负责人填写 rounds.json 的 round 1/2/3（同 SHA/依赖/清单/开关/镜像；
# 记录独立门禁结论，失败/跳过/取消分列），然后：
python3 scripts/ci/b03_experiment_guard.py rounds \
  --manifest Harness/changes/<候选归档>/rounds.json --json   # 期望 exit 0
```

## 12. 交接（R12 冻结候选 / R18 G1）

| 接收方 | 交付物 | 路径 |
|---|---|---|
| R12 冻结候选 | 基线/差异清单、测试与退出码、守卫与矩阵复核证据、三轮待验状态 | 本归档 `baseline.md`、`verification.md`、`rounds.json`、`evidence/` |
| R18 G1 | 12 份分组记录（**待验**，当前仅 pending 占位）、环境指纹（shared REJECT / isolated-synthetic 协议）、待验清单与复跑命令 | `group-matrix.csv`、`group-fingerprints.csv`、`summary.md` §11 |
| 下游定位原始记录 | 真实记录产出目录（待 B1）：`/tmp/b03-r20/groups/group-matrix.csv` + `round{1..3}/<group>/shard-*.log`（日志含脱敏环境）；本归档 `evidence/` 为同 SHA 复核证据 | `restore.md`、`verification.md` |

> 本包未 push、未开 PR、未合并、未触碰生产、未触发远端 CI；不代签 G1–G5。缺项（12 份实机记录、冻结三轮）不得视为通过。
