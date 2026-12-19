# B05 · CI 性能归因与条件优化 —— baseline.md（V1.4）

包号 **B05**｜ 分支 `feat/v14-b05`｜ 基线 `origin/main` `55a8f2db`｜ 归档 `Harness/changes/2026-12-17-v14-b05/`

## 1. 复算对象（候选与产物）

| 项 | 值 | 来源 |
|---|---|---|
| 候选 SHA | `29e189eb5337351f24e34d370f55b01c24f9e0bd` | run `50034312600` 的 `head_sha` |
| run | `50034312600` | Actions |
| 轮次 | attempt 1 / 2 / 3（同一 run 的三次 attempt） | `Harness/changes/2026-12-17-v13-three-round-g1/artifacts/` |
| job 级产物 | `round{1,2,3}_jobs.json`（各 9~10 个 job） | 同上 |
| 失败集合 | `attempt{1,2,3}_fails.txt` / `round{1,2,3}_fails.txt` —— **均 0 行** | 同上 |
| 采集产物 | `qa-perf-integration-50034312600-3-{0,1,2,3}` | Actions artifact（**只有 attempt 3 留存**） |
| CI 日志 | 三轮 integration shard 的 job 日志（`gh api .../attempts/{n}/logs`） | Actions |

### 1.1 归档产物的形态不齐（**必须先说清**）

| 产物 | attempt 1 | attempt 2 | attempt 3 |
|---|---|---|---|
| job 级（起止时刻 + 结论） | ✅ | ✅ | ✅ |
| **逐用例**采集（`phases.jsonl` / `operations.jsonl` / `session.json`） | ❌ **已删** | ❌ **已删** | ✅ |

**原因**（实测确认）：GitHub 的 artifact 按
`qa-perf-integration-<run_id>-<attempt>-<shard>` 命名，**重跑会删掉上一 attempt 的 artifact**。
run `50034312600` 的 artifact 列表只剩 4 个 `-3-` 前缀的产物；
`/attempts/1/artifacts` 与 `/attempts/2/artifacts` 端点均 404。

⇒ **跨轮只能用 job 级墙钟复算**；逐用例归因只有第 3 轮可用。
本包**没有**为此新开三轮 CI 作业（任务书 B05.01 明写「无法获取则列缺口，不默认开三轮新作业」）。

## 2. 复算口径（**自算，不引用 #238**）

| 口径 | 定义 | 本包位置 |
|---|---|---|
| **偏斜** | 最慢分片作业墙钟 ÷ 四分片墙钟均值 − 1，**三轮分别算** | `evidence/round-skew.csv` |
| **作业墙钟** | job `startedAt` → `completedAt`（含服务启动 / 依赖安装 / 迁移 / 产物上传） | `shard_walls_s` |
| **pytest 时间** | `session.json.total_seconds`（进程内，**不含**上述开销） | `pytest_total_s` |
| **两者关系** | `wall ≈ pytest + 166~190s` 的固定开销（12 个 shard-round 全部落在该区间） | 本文件 §3.2 |
| **三个总量** | integration 四片合计 / 全部 job 合计 / makespan —— 口径不同，**不可互换** | `round-skew.csv` 三列分列 |
| **区间** | ① bootstrap（轮次为样本单位，n=3 ⇒ 区间本质是观测范围）② 测量噪声（job 时间戳 1s 分辨率 ⇒ 固有抖动） | `round-skew.csv` |

## 3. 与 #238（PR #238 / V1.3 D07 归档）的差异说明

#238 报告的偏斜：**+16.1% / +59.1% / +48.1%**。

### 3.1 差异来源（已定位）

#238 的数字**不是**用秒级原值算的，而是**先把每个分片墙钟按整分钟取整**再算偏斜。
穷举 9 种「取整方式 × 均值公式」组合，只有「**四舍五入到整分钟**」能同时复现第 1、2 轮：

| 轮 | 秒级原值（本包） | 取整到整分钟后 | #238 报告 |
|---|---:|---:|---:|
| 1 | **16.68%** | 16.1% | 16.1% |
| 2 | **58.98%** | 59.1% | 59.1% |
| 3 | **48.47%** | 48.9% | 48.1% |

⇒ 第 3 轮**两种口径都对不上**（48.47% / 48.9% vs 报告 48.1%）。
再看 #238 归档 `summary.md` 的表格**自身也不自洽**：

- 表内 round3 写「均值 47.2 分 / 最慢 70 分」⇒ 自洽偏斜应为 **48.31%**，但表内写的是 **48.1%**（差 0.21pp）
- 表内 round1 写「均值 48.2 分 / 最慢 56 分」⇒ 自洽偏斜应为 **16.18%**，表内写 **16.1%**（差 0.08pp）

### 3.2 结论

差异**只在 0.1~0.9 个百分点量级**，属取整/抄写误差，**不改变任何决策**：

- 三轮偏斜 **均 > 15%** ⇒ T05「连续三轮偏斜均超过 15%」的前置条件**仍然满足**；
- 三轮调用总量**逐轮相同** ⇒ T05「调用总量稳定」的前置条件**仍然满足**；
- #238「shard 1 连续两轮垫底 ⇒ 结构性偏重」的**归因**不成立（见 `attribution.md` §3）。

**本包以秒级原值为准**（`evidence/round-skew.csv`），#238 的数字作为对照记录在 `verification.md` §2。

## 4. 采集能力已在 main（**本包未重复开发**）

| 能力 | 位置 | 状态 |
|---|---|---|
| 逐阶段计时（pytest 插件） | `backend/ci_phase_times.py`（`QA_PHASE_LOG` 未设 ⇒ no-op） | 已在 main（#237） |
| 外部依赖计时（Milvus / Neo4j / PG 夹具） | `backend/app/utils/qa_perf_ops.py` | 已在 main（#237） |
| 单轮汇总器（四报表） | `scripts/ci/summarize_integration.py` | 已在 main（#237） |

本包**只新增跨轮复算 + 离线模拟**（`scripts/ci/analyze_three_rounds.py`），
**未改动上述三个文件**（`git diff 55a8f2db..HEAD -- backend/ci_phase_times.py backend/app/utils/qa_perf_ops.py scripts/ci/summarize_integration.py` 为空）。

## 5. 协作边界

| 事项 | 归属 | 本包角色 |
|---|---|---|
| 性能脚本 + 分片策略 | **B05 独占** | 本包改动 `scripts/ci/analyze_three_rounds.py`（新） |
| 候选定版（哪个 SHA 可发布） | **B03** | 本包只交归因与离线模拟**对照**，不定版 |
| 采集链路（`ci_phase_times` / `qa_perf_ops` / `summarize_integration`） | 已在 main | 本包**只读复用**，未改 |
| 分片算法切换 | 需独立评审 | 本包**只做离线模拟**，未改 `ci.yml` |
| 生产部署 / 业务签核 | 负责人 | 本包**未部署、未代签、未 push、未开 PR** |
