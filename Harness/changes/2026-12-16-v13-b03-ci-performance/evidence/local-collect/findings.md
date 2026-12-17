# 集成测试耗时汇总（T01 · B03 CI 性能专项）

> 本文件由 `scripts/ci/summarize_integration.py` 从**原始采集产物**重建生成。
> 口径：非 function 作用域夹具成本单列（不进用例自身耗时）；
> 服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因分开统计。

## 1. 数据完整性

- attempt **1**：分片 ['0']（1/4），完整 1 个，**缺片 ['1', '2', '3']**

## 2. 各轮分片耗时与偏斜

> 只统计**跑完且清单有效**的分片（被取消/超时的分片只用于定位，不参与完整三轮比较）。

| 轮(attempt) | 分片耗时 | 均值 | 最慢 | 偏斜率 |
|---|---:|---:|---:|---:|
| 1 | 0=0m06.6s | 0m06.6s | 0m06.6s | 0.0% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 6.552 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.000 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 0.049 | collection_seconds |
| attempt 1 · 未归因 | 0.075 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 0.120 | 写盘耗时合计（占比 1.81%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | backend/app/tests/integration/test_graph_relations_integration.py | 6.55 | 1=6.55 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_seed_creates_nodes_and_edges | 1 | 2.25 |
| 2 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_signed_edges_require_pg_relation | 1 | 0.73 |
| 3 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_seed_idempotent | 1 | 0.73 |
| 4 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_snapshot_schema_contract | 1 | 0.72 |
| 5 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_node_dedup_across_source_systems | 1 | 0.71 |
| 6 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_business_graph_isolated_from_ontology | 1 | 0.71 |
| 7 | backend/app/tests/integration/test_graph_relations_integration.py :: TestSeedGraphRelationsEndToEnd::test_multi_hop_supply_chain | 1 | 0.70 |

## 6. 外部依赖操作耗时

| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |
|---|---|---:|---:|---:|---:|
| postgres | pg.truncate | 7 | 2909.4 | 424.1 | 424.1 |
| postgres | pg.migrate | 1 | 501.6 | 501.6 | 501.6 |
| postgres | pg.seed_tool_configs | 7 | 414.2 | 127.4 | 127.4 |
| postgres | pg.registry_warmup | 7 | 380.6 | 59.9 | 59.9 |
| neo4j | neo4j.run | 698 | 319.3 | 0.7 | 12.3 |
| postgres | pg.seed_business_objects | 7 | 145.8 | 22.7 | 22.7 |
| postgres | pg.seed_data_domain | 7 | 122.3 | 19.4 | 19.4 |
| postgres | pg.app_build | 7 | 112.2 | 80.5 | 80.5 |
| postgres | pg.seed_document_type_dictionary | 7 | 60.2 | 9.5 | 9.5 |
| postgres | pg.dispose | 7 | 37.7 | 5.8 | 5.8 |

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- （无）

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

