# 集成测试耗时汇总（T01 · B03 CI 性能专项）

> 本文件由 `scripts/ci/summarize_integration.py` 从**原始采集产物**重建生成。
> 口径：非 function 作用域夹具成本单列（不进用例自身耗时）；
> 服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因分开统计。

## 1. 数据完整性

- attempt **1**：分片 ['0', '1']（2/4），完整 1 个，**缺片 ['2', '3']**

## 2. 各轮分片耗时与偏斜

> 只统计**跑完且清单有效**的分片（被取消/超时的分片只用于定位，不参与完整三轮比较）。

| 轮(attempt) | 分片耗时 | 均值 | 最慢 | 偏斜率 |
|---|---:|---:|---:|---:|
| 1 | 0=0m00.3s | 0m00.3s | 0m00.3s | 0.0% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 0.001 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.000 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 0.215 | collection_seconds |
| attempt 1 · 未归因 | 0.253 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 0.001 | 写盘耗时合计（占比 0.20%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | test_outcomes.py | 0.00 | 1=0.00 |
| 2 | test_hang.py | 0.00 | 1=0.00 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | test_outcomes.py :: test_pass | 1 | 0.00 |
| 2 | test_hang.py :: test_hang | 1 | 0.00 |
| 3 | test_outcomes.py :: test_fail | 1 | 0.00 |
| 4 | test_outcomes.py :: test_skip | 1 | 0.00 |
| 5 | test_outcomes.py :: test_setup_fail | 1 | 0.00 |

## 6. 外部依赖操作耗时

- （无操作采集数据）

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- attempt 1 / shard 1：缺 session.json：该分片被取消/超时，产物只用于定位

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

