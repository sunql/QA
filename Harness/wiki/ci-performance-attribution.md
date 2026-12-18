---
created: 2026-12-18
updated: 2026-12-18
sources:
  - scripts/ci/analyze_three_rounds.py
  - scripts/ci/summarize_integration.py
  - backend/ci_phase_times.py
  - backend/app/utils/qa_perf_ops.py
  - backend/app/tests/_pg_support.py
  - backend/app/tests/integration/conftest.py
  - backend/app/infrastructure/milvus_client.py
  - .github/workflows/ci.yml
---

# CI 性能归因（integration 分片耗时）

## 一句话

CI integration 的耗时**主要花在每次测试前清空整库**（`pg.truncate`，占 pytest 时间 31.2%），
而不是少数慢用例；而**分片间的偏斜主要来自运行环境**（同一批文件，最慢分片会逐轮翻转），
**所以换分片算法解决不了问题**。

## 怎么复算（不要引用历史报告的数字）

```bash
python3 scripts/ci/analyze_three_rounds.py \
  --rounds Harness/changes/2026-12-17-v13-three-round-g1/artifacts \
  --out <报告目录> \
  --perf-root <采集产物根目录> \
  --logs-root <CI job 日志根目录>
```

产出：`round-skew.csv`（逐轮偏斜 + 三种总量 + 两个区间）、`call-volume.csv`（调用总量核对）、
`static-vs-observed.csv`（偏离源判定）、`shard-simulation.csv`（离线分片模拟）、
`dependency-attribution.csv`（依赖归因）、`findings.md`（人读结论）。

## 口径（易踩）

| 项 | 说明 |
|---|---|
| **偏斜** | 最慢分片作业墙钟 ÷ 四分片均值 − 1，**三轮分别算** |
| **作业墙钟 vs pytest 时间** | **不可混用**（任务书 B05-C02）：前者含服务启动/依赖安装/迁移/上传，后者是进程内时间；pytest 数据缺失时该列**留空** |
| **分片顺序** | 归档里 job 是 **GitHub 完成顺序**，不是分片顺序 ⇒ 必须按 `shardIndex` 归位 |
| **三种总量** | integration 四片合计 / 全部 job 合计 / makespan —— 口径不同，不可互换 |
| **两个区间** | bootstrap（轮次间差异，n=3 ⇒ 本质是观测范围）；测量噪声（同一测量的固有抖动，job 时间戳 1s 分辨率） |
| **调用总量** | 切分片的**前置门禁**：逐轮不等 ⇒ 不切，只列缺件 |

## 实测基线（候选 `29e189eb` / run `50034312600`）

| 轮 | 偏斜（墙钟） | 偏斜（pytest） | integration 四片合计 | 全部 job 合计 | makespan |
|---:|---:|---:|---:|---:|---:|
| 1 | 16.68% | — | 11611s | 23827s | 4208s |
| 2 | 58.98% | — | 10610s | 17786s | 4217s |
| 3 | 48.47% | 51.76% | 11272s | 21094s | 4186s |

- 调用总量：三轮均 **4697 passed + 32 skipped = 4729**（逐分片明细也逐轮相同）。
- **全部 job 合计极差 34.0%，而 makespan 恒定（±0.7%）** ⇒ 变的是总工作量，不是关键路径。

## 耗时去哪了（attempt 3，四分片合计；pytest 合计 10557.9s）

| 环节 | 次数 | 耗时 | 占 pytest | 位置 |
|---|---:|---:|---:|---|
| `pg.truncate`（**每次清空 151 张表**） | 5066 | **3289.0s** | **31.2%** | `backend/app/tests/_pg_support.py` |
| `Collection.flush` | 835 | **781.4s** | 7.4% | `backend/app/infrastructure/milvus_client.py` |
| PG 种子/预热链（5 个 `pg.seed_*` + `registry_warmup`） | 4698×5 | **579.5s** | 5.5% | `backend/app/tests/integration/conftest.py` |

- **setup 阶段占 pytest 40.6%**（四个分片均在 32~43%）⇒ 属「setup 为主」形态。
- 本机实测：测试**实际只写 11~19 张表**，夹具却每次清空 151 张；
  单次成本 ≈1.8~2.7 ms/表（随表数近似线性）；**锁竞争可放大 45 倍**（280ms → 12625ms）。
- `Collection.flush` 热点：`test_wiki_batch_delete_api.py::test_medium_batch_...` 一个用例触发
  **200 次 flush / 101.0s**（被测服务每次 delete 后独立 flush）。
  **CI 的 flush 配额已生效**（探针「第二次 flush 0.50s」）⇒ **不是限流根因**。

## 偏离源判定（决定该不该切分片）

**偏斜主要是环境，不是文件分布** ⇒ **不建议切分片算法**。三条独立证据：

1. **最慢分片会翻转**：第 1 轮最慢 shard0、最快 shard1；第 2/3 轮最慢变 shard1。
   而**文件分配三轮逐字节相同** ⇒ 同一批文件，第 1 轮 shard1 反而最快。
2. **文件级排名是稳的**：同口径跨轮 Spearman **0.89~0.98** ⇒ 不是「哪些文件慢」在漂。
3. **进度剖面整体降速**：shard1 的进度百分比→已用时间，第 2/3 轮相对第 1 轮**全程** 1.62~1.92 倍。

⇒ 与耗时分布互证：`pg.truncate` 单次成本在 CI 上随环境在 **324ms（shard0）~831ms（shard1）** 间浮动。

**离线模拟**（T05 前置条件全部满足：调用量稳定 / 三轮偏斜均 >15% / 无缺片 / 同 SHA）：
LPT 降序 + 路径与分片号稳定打破平局 + 新文件同类中位数兜底 ⇒ 预测偏斜 **0.02%**（现行 51.79%）。
**但模拟未解释观察到的偏斜** ⇒ **模拟达标 ≠ 真实有效** ⇒ 不切。

## 采集能力（已在 main，勿重复开发）

| 能力 | 文件 | 开关 |
|---|---|---|
| 逐阶段计时（pytest 插件） | `backend/ci_phase_times.py` | `QA_PHASE_LOG` 未设 ⇒ no-op |
| 外部依赖计时（Milvus/Neo4j/PG 夹具） | `backend/app/utils/qa_perf_ops.py` | `QA_OPS_LOG` 未设 ⇒ no-op |
| 单轮汇总（四报表） | `scripts/ci/summarize_integration.py` | `--out` + 产物根目录 |
| **跨轮复算 + 模拟** | `scripts/ci/ci_perf_rounds.py`（指标）<br>`scripts/ci/ci_perf_report.py`（报表）<br>`scripts/ci/analyze_three_rounds.py`（CLI） | `--rounds` + `--out`（`--perf-root`/`--logs-root` 可选） |

⚠️ **GitHub 重跑会删掉上一 attempt 的 artifact** ⇒ 想留三轮**逐用例**数据，
必须在同一次 run 内**先把三轮产物都下载下来**再分析；否则只剩最后一轮。

## 关联

- 归档：`Harness/changes/2026-12-17-v14-b05/`（六件套 + 专项：慢项榜 / 归因 / 离线模拟）
- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/B_数据与发布/B05_CI性能归因与条件优化_Harness_V1.4.md`
- 采集链归档：`Harness/changes/2026-12-16-v13-b03-ci-performance/`
- 上游产物：`Harness/changes/2026-12-17-v13-three-round-g1/`
