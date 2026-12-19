# B05 · CI 性能归因与条件优化 —— tasks.md（V1.4）

包号 **B05**（V1.4 · B 线 数据与发布）｜ 任务书 `docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B05_CI性能归因与条件优化_Harness_V1.4.md`
代码提交 `a358cc75` + `2d076d7a`｜ 分支 `feat/v14-b05`（基线 `origin/main` `55a8f2db`）
归档 `Harness/changes/2026-12-17-v14-b05/`

## 0. 本包性质（先说清边界）

B05 是**归因包**，不是采集包、不是切换包。

| 做什么 | 不做什么 |
|---|---|
| 据**已归档的原始产物**自算偏斜、区间、调用总量 | **不重复开发采集**（T01/T02 已合入 #237，本包直接用） |
| 产出最慢三个环节的证据 + 可节约秒数 + 置信边界 | **不替 B03 定版候选**（B03 负责定版） |
| 分片策略**只做离线模拟** | **不直接切分片算法**（现行仍是「排序后下标 mod 4」） |
| 复算旧报表的偏斜差异并说明差异来源 | **不部署生产**、**不代签**、**不 push / 不开 PR** |

## 1. 任务书清单逐条状态

| 任务 | 状态 | 交付 | 守卫 / 证据 |
|---|---|---|---|
| **B05.01** T03 核对 #749 三轮同 SHA、四分片、文件清单、节点、依赖调用量和计时口径；缺轮先查归档，无法获取则列缺口，不默认开三轮新作业 | ✅ 完成 | `evidence/round-skew.csv`、`evidence/call-volume.csv` | 三轮同 SHA `29e189eb`；四分片齐全、缺片 0；调用总量逐轮相同（4697 passed + 32 skipped = 4729）；**采集产物只有第 3 轮**（GitHub 重跑删上一 attempt 的 artifact）⇒ 缺口已列，未开新作业 |
| **B05.02** T03 生成文件/用例/分片/归因四报表；分开 pytest 时间、作业墙钟和排队；追踪 Wiki 批量操作、PG 初始化、Neo4j、Milvus 真实等待与故障注入；核对旧报表偏斜差异 | ✅ 完成 | `evidence/file-times.csv`、`evidence/slow-tests.csv`、`evidence/shards.csv`、`evidence/dependency-attribution.csv`、`evidence/findings.md` | 两种口径分列（`skew_wall_pct` / `skew_pytest_pct`）；三种总量分列；依赖归因含 Milvus flush/load/delete、PG truncate/seed/warmup、Neo4j run |
| **B05.03** T04 仅优化可复现的重复开销；相同清单单变量比较；保留真实持久化、隔离、失败注入和超时保护 | ⚠️ **只交报告，未改代码** | `evidence/dependency-attribution.csv` + 本文件 §3 | 归因已定位到可复现的重复开销（`pg.truncate` 每次清空 151 张表、`Collection.flush` 每次独立 flush）；但**改动落在夹具与被测服务上**（影响隔离语义与真实持久化）⇒ 超出「性能包」边界，转 B03/开发线评估 |
| **B05.04** T05 仅调用总量稳定、连续三轮偏斜均超过 15% 时离线模拟；按文件三轮耗时中位数降序放入最轻分片，路径和分片号稳定打破平局；新文件用同类中位数；保留片内旧顺序和隔离约束；实际切换另评审 | ✅ 完成（**只模拟，不切换**） | `evidence/shard-simulation.csv` | 前置条件：调用总量逐轮相同 ✅、三轮偏斜均 > 15% ✅ ⇒ 允许离线模拟；模拟方案偏斜 0.02% vs 现行 51.79%；**分片算法未改** |
| **B05.05** T06 校验文件并集、重复项、收集节点、跳过、失败退出码、取消上传及回退 | ✅ 完成 | `verification.md` §1（逐条） | 文件并集 480 = 采集产物并集；重复项 0；跳过 32；失败 0；退出码与完成标记语义未改（既有守卫 102 passed） |

## 2. 交付物清单

| 路径 | 说明 |
|---|---|
| `scripts/ci/ci_perf_rounds.py` | **新增**：数据模型 + 装载 + 统计 + 分片方案（指标唯一来源，不写文件） |
| `scripts/ci/ci_perf_report.py` | **新增**：报表写入（CSV + findings.md） |
| `scripts/ci/analyze_three_rounds.py` | **新增**：CLI 薄壳（参数解析 + 编排） |
| `backend/app/tests/unit/test_v14_b05_three_rounds.py` | **新增** 17 例守卫 |
| `backend/app/utils/ci_surface.py` | 改：新增三个 `scripts/ci/` 模块进 CI 相关面（改它 = 改偏斜复算口径） |
| `.github/CODEOWNERS` | 改：新增三个复算模块 + 其守卫用例进授权面 |
| `Harness/changes/2026-12-17-v14-b05/` | 本归档（六件套 + 专项） |

**零改动**（逐项对照 `Harness/rules/开发流程规范.md`）：

- 分片算法（`.github/workflows/ci.yml` 的 `for ((i=shard_index; i<...; i+=SHARD_COUNT))`）—— **未改**
- `SHARD_COUNT=4`、job `timeout-minutes`、fail-fast 策略 —— **未改**
- Milvus flush 配额（`max: 5`）、生产 flush 行为 —— **未改**
- pytest 每用例超时（600s / signal）、业务测试总集、核心检查集合（`.github/ci-core-test-set.json`）、覆盖率门槛 —— **未改**
- `backend/ci_phase_times.py`、`backend/app/utils/qa_perf_ops.py`、`scripts/ci/summarize_integration.py` —— **未改**（采集链是别的包的资产）
- **零迁移**（未新增 alembic 版本）

## 3. 交给下游的动作（不在本包落地）

| # | 动作 | 归属 | 依据 |
|---|---|---|---|
| 1 | `pg.truncate` 每次清空 **151 张表**（含 `RESTART IDENTITY CASCADE`），5066 次调用共 3289.0s（占已测依赖时间 63.2%） | 开发线 / B03 | `evidence/dependency-attribution.csv`；本机实测 151 表 ≈ 339ms/次、38 表 ≈ 127ms、10 表 ≈ 23ms（≈2.2ms/表） |
| 2 | `Collection.flush` 每次调用独立 flush（835 次共 781.4s）；其中 `wiki_page_embeddings` 649 次 / 335.2s | 开发线 | `evidence/dependency-attribution.csv` |
| 3 | 单个用例 `test_wiki_batch_delete_api.py::test_medium_batch_...` 触发 **200 次 flush**（101.0s） | 开发线 | `evidence/slow-tests.csv` rank 1 |
| 4 | 分片算法切换 | **B03 定版** | 本包只交离线模拟对照（`evidence/shard-simulation.csv`） |

## 4. 与 #238 的差异（复算结论，不引用其数字）

#238 报告的偏斜是 **16.1% / 59.1% / 48.1%**。本包据**原始产物自算**得
**16.68% / 58.98% / 48.47%**。差异来源已定位（见 `verification.md` §2）：
#238 的数字是**按整分钟取整后**再算偏斜；本包用**秒级**原值。
两者**方向与量级一致**，不改变任何结论（三轮均 > 15% ⇒ T05 前置条件仍满足）。
