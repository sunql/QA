# B5 · R20 四组性能与 12 份分组记录 · baseline

- **包号**：V1.5.2 · R20（B 线 · 补单，对照 INT-08.C04）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_R12-R18/B线/R20_四组性能与12份分组记录.md`
- **工作区 / 分支**：`.worktrees/v152-r20` / `feat/v152-r20`
- **基线 SHA**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（`origin/main` 同值；未 rebase/merge、未 checkout main；未 push/未开 PR/未合并）
- **日期**：2026-12-27（UTC）
- **零迁移**：未新增/未修改 alembic 迁移；`alembic heads` = `0233 (head)`
- **未触碰**：生产环境、5433 的 `qa_metadata`、Milvus `default` 库、CI workflow / 分片算法 / 门槛、`baseline.csv`、既有守卫与三轮分析器及 `2026-12-27-v152-int-08` 归档
- **同主题旧归档**：`Harness/changes/2026-12-27-v152-int-08/`（V1.5.2 第 1 批 INT-08：守卫/矩阵/1 轮真实记录 + 阻塞登记）、`Harness/changes/2026-12-22-v15-int08/`（V1.5.1 INT-08 运行手册与驱动脚本）

## 1. 本轮实际环境（T01 登记）

| 项 | 实测值 | 来源 |
|---|---|---|
| HEAD | `fe2fe77e0ed325085945ef8c921f41dd30149e36` | `git rev-parse HEAD`（`evidence/baseline-git.txt`） |
| 基线 | 同 HEAD（`origin/main` 未变动） | `git rev-parse origin/main` |
| 工作区 | 仅本包新增/修改（提交见 `summary.md`）；初始干净 | `git status --short` |
| Python / 依赖 | Python 3.12.16；`runtimeFingerprint=f7069bf1e48cb6eb`（守卫计算，本地） | `evidence/environment.txt` |
| 迁移头 | `0233 (head)` | `evidence/alembic-heads.txt` |
| 隔离 PostgreSQL | `qa-pg-a1` → `127.0.0.1:5434`，库 `qa_metadata_test_v152_r20`（本包专用；运行后 `current_database=qa_metadata_test_v152_r20`、`alembic_version=0233`） | `evidence/restore-db-check.txt`、`evidence/docker-ps.txt` |
| 隔离 Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`；禁 `7687`） | `evidence/docker-ps.txt` |
| Milvus | `http://127.0.0.1:19530`（`qa-milvus`，**单实例**；无四套隔离端口） | `evidence/docker-ps.txt` |
| 开关（默认） | `QA_TEST_PG_RESET=full`、`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=true` | `restore-check` exit 0（`evidence/guard/restore-check-default.json`） |
| 四组开关矩阵（批准变量） | A=`full/false`、B=`selective/false`、C=`full/true`、D=`selective/true`；向量同步四组恒 `true` | `scripts/ci/b03_experiment_guard.py::GROUPS` |

## 2. 复用能力与已有证据（只登记，不改口径）

| 能力 | 位置 | 既有证据 | 本轮处置 |
|---|---|---|---|
| 四组环境守卫（缺组/共享实例拒绝、独立脱敏标识、开关矩阵、冻结三轮同版校验、restore-check） | `scripts/ci/b03_experiment_guard.py`（V1.5 已合入 main） | `backend/app/tests/unit/test_v15_int08_experiment_guard.py`（原 12 节点）；`2026-12-27-v152-int-08/evidence/guard/*` | **复用**；未改一行；本轮在同一 SHA 重跑单测 + CLI（`evidence/guard/`） |
| 三轮 CI 分析器（偏斜/调用总量/分片模拟） | `scripts/ci/analyze_three_rounds.py` + `ci_perf_rounds.py` + `ci_perf_report.py` | `backend/app/tests/unit/test_v14_b05_three_rounds.py`（17 节点） | **复用**；未改一行；重跑 17 节点 + 复用 `EXPECTED_SHARD_COUNT` 口径 |
| 四组矩阵模板/阻断记录 | `Harness/changes/2026-12-27-v152-int-08/group-matrix.csv` / `summary.md` §4 | 共享实例 REJECT exit 2；隔离仅合成协议；C04/C05 阻塞 | **只引用**；不覆盖旧证据 |
| 单组驱动/运行手册 | `Harness/changes/2026-12-22-v15-int08/runbook.md`、`tools/run_b03_group.sh` | 旧归档 | **只引用**，作为 `--command` 自定义模板来源 |
| CI 基线 | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`（第 15 次重算） | 本次无新增测试文件 | **只比对、不修改** |

## 3. 实际差异清单（本轮）

| 路径 | 类型 | 差异 | 是否影响既有门禁 |
|---|---|---|---|
| `scripts/ci/int08_group_matrix.py` | 新增 | 3 顺序×4 组计划、CI 分片清单/指纹、分组记录行构建与读取、12 份记录校验（复用守卫） | 否（离线脚本，未接 CI） |
| `scripts/ci/int08_group_runner.py` | 新增（可执行） | 四组环境装载/守卫校验、逐组逐片调用现有 pytest/CI 分片命令、写 `group-matrix.csv`、`plan/run/validate` CLI | 否（离线脚本，关闭态） |
| `backend/app/tests/unit/test_v15_int08_experiment_guard.py` | 修改 | 追加 7 个编排器测试节点（12 → 19）；无新增测试文件 | 需 B5 判定节点计数是否重算；unit 按路径哈希分片，文件归属不变 |

- 未修改：`b03_experiment_guard.py`、`analyze_three_rounds.py`、`ci_perf_rounds.py`、`ci_perf_report.py`、`.github/workflows/*`、`_pg_reset.py`、任何生产代码/迁移/开关默认值（`evidence/unchanged-check.txt`）。

## 4. 初始状态与处置（R20.Δ 分类）

| 编号 | 分类 | 初始状态 | 缺口/依据 | 解锁人 |
|---|---|---|---|---|
| R20.C01 | 复用 + 缺证 | 已满足（本轮基线登记） | 需记录本轮实际 SHA/环境/差异清单 | B5（已做） |
| R20.C02 | 复用 | 已满足（12 单测 + CLI 正反例） | 在本轮 SHA 重跑守卫/矩阵并复核 3 顺序与指纹字段 | B5（已做） |
| R20.C03 | 缺实现 | 仓库无编排器 | 需补最小编排器（先失败测试）并覆盖缺组/缺轮/混 SHA/共享实例拒绝 | B5（已做） |
| R20.C04 | 外部阻塞 | 未执行 | 本机仅 1 套 PG/Milvus/Neo4j，守卫拒共享；需 4 套隔离实例或远程 runner | 环境方 + D 线 + B5 |
| R20.C05 | 外部阻塞 | 未执行 | 不 push/不触发远端 CI；冻结候选/镜像/依赖未固定；需发布负责人触发三轮完整 CI | 发布负责人（D1/D4）+ CI |
| R20.C06 | 外部阻塞（取决于 C04） | 未执行 | 交互/计时结论必须来自 12 份记录本身；不据单组或小样外推 | B5 + 环境方（C04 后） |
| R20.C07 | 复用 + 复验 | 本包范围已满足 | 回退新增脚本、确认既有守卫/分析器/旧证据不变、恢复默认开关 | B5（已做） |
| R20.C08 | 部分阻塞 | 交接件可复核；12 份/三轮缺 | 交 R12 冻结候选与 R18 G1；缺项单列待验清单 | B5（已交）/发布负责人 |
| R20.C09 | 复用 + 缺证 | 未验处置可登记 | 未实测项单列责任人/复跑条件；不造 12 行、不拼轮、不代签 | B5（已做） |

## 5. 第一处与预期不符的位置（如实记录）

- 运行任务书 §5 起始回归时，`app/tests/integration/test_b03_pg_reset.py::test_pg01_actualDatabaseMismatchAbortsBeforeCleanup` 失败（`evidence/pytest-pg-reset.log`）：该用例硬编码断言 `current_database() == 'qa_metadata_test'`，而本包隔离库为 `qa_metadata_test_v152_r20`。与 `2026-12-27-v152-int-08/summary.md` §4 B6 记录同因；**本包不改断言、不换库名掩盖**，单列环境差异（24 passed / 1 failed）。
