# 集成测试耗时汇总（T01 · B03 CI 性能专项）

> 本文件由 `scripts/ci/summarize_integration.py` 从**原始采集产物**重建生成。
> 口径：非 function 作用域夹具成本单列（不进用例自身耗时）；
> 服务启动 / 依赖安装 / 迁移 / pytest 收集 / 未归因分开统计。

## 1. 数据完整性

- attempt **1**：分片 ['0', '1', '2', '3']（4/4），完整 4 个

## 2. 各轮分片耗时与偏斜

> 只统计**跑完且清单有效**的分片（被取消/超时的分片只用于定位，不参与完整三轮比较）。

| 轮(attempt) | 分片耗时 | 均值 | 最慢 | 偏斜率 |
|---|---:|---:|---:|---:|
| 1 | 0=35m03.2s / 1=40m41.1s / 2=37m10.3s / 3=41m00.8s | 38m28.9s | 41m00.8s | 6.6% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 9202.206 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.074 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 24.525 | collection_seconds |
| attempt 1 · 未归因 | 33.264 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 15.995 | 写盘耗时合计（占比 0.70%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py | 224.15 | 1=224.15 |
| 2 | backend/app/tests/integration/test_semantic_release_api.py | 205.10 | 1=205.10 |
| 3 | backend/app/tests/integration/test_milvus_document_fields.py | 162.62 | 1=162.62 |
| 4 | backend/app/tests/integration/test_p0_02_v13_real_milvus.py | 133.45 | 1=133.45 |
| 5 | backend/app/tests/integration/test_wiki_import_api.py | 132.95 | 1=132.95 |
| 6 | backend/app/tests/integration/test_b03_wiki_vector_delete.py | 130.61 | 1=130.61 |
| 7 | backend/app/tests/integration/test_document_worker.py | 117.86 | 1=117.86 |
| 8 | backend/app/tests/integration/test_wiki_suggestion_api.py | 117.72 | 1=117.72 |
| 9 | backend/app/tests/integration/test_document_source_api.py | 116.70 | 1=116.70 |
| 10 | backend/app/tests/integration/test_wiki_api.py | 113.57 | 1=113.57 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | backend/app/tests/integration/test_p0_07_v13_d05_timeline.py :: test_d05_04_propagation_timeline_under_threshold | 1 | 55.87 |
| 2 | backend/app/tests/integration/test_p0_02_acceptance.py :: test_c04_flush_timeout_without_data_marks_run_failed | 1 | 50.46 |
| 3 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_writes_external_id_for_rows_missing_it | 1 | 41.37 |
| 4 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_then_reconcile_yields_zero_diff | 1 | 40.67 |
| 5 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_leaves_no_row_with_empty_external_id | 1 | 40.34 |
| 6 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_is_idempotent | 1 | 39.07 |
| 7 | backend/app/tests/integration/test_p0_07_acceptance.py :: test_c03_t06_lost_notification_under_5s | 1 | 36.21 |
| 8 | backend/app/tests/integration/test_p0_02_v13_recovery.py :: test_b0104_flush_timeout_without_data_must_not_publish | 1 | 27.90 |
| 9 | backend/app/tests/integration/test_b03_wiki_vector_delete.py :: test_mv08_real_milvus_sample_timing | 1 | 21.70 |
| 10 | backend/app/tests/integration/test_milvus_document_fields.py :: TestCorpusScopeExcludesNonCorpus::test_corpus_scope_limits_window | 1 | 20.12 |

## 6. 外部依赖操作耗时

| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |
|---|---|---:|---:|---:|---:|
| postgres | pg.truncate | 5190 | 4628672.0 | 2339.1 | 4534.0 |
| postgres | pg.reset_truncate | 5214 | 4027604.0 | 2216.9 | 4315.7 |
| milvus | Collection.flush | 782 | 861768.1 | 3034.4 | 3841.9 |
| milvus | Collection.load | 1445 | 246769.6 | 822.2 | 8571.7 |
| postgres | pg.registry_warmup | 4808 | 242366.0 | 59.4 | 2034.9 |
| postgres | pg.seed_tool_configs | 4808 | 188918.8 | 49.0 | 1833.4 |
| milvus | Collection.delete | 706 | 154867.5 | 459.0 | 871.7 |
| postgres | pg.seed_business_objects | 4808 | 91479.7 | 24.6 | 947.2 |
| postgres | pg.seed_data_domain | 4808 | 78923.6 | 21.5 | 1796.5 |
| milvus | Collection.create_index | 135 | 68803.8 | 516.3 | 649.8 |
| postgres | pg.seed_document_type_dictionary | 4808 | 39636.8 | 11.7 | 134.2 |
| postgres | pg.dispose | 4842 | 38989.6 | 14.8 | 825.5 |
| postgres | pg.app_build | 4842 | 26642.1 | 4.7 | 1954.8 |
| milvus | Collection.release | 36 | 22910.2 | 1017.4 | 1558.8 |
| postgres | pg.migrate | 4 | 12556.5 | 3630.1 | 3630.1 |
| milvus | Collection.init | 1368 | 7029.3 | 8.3 | 1145.3 |
| milvus | utility.list_collections | 1312 | 6203.3 | 1.8 | 1276.9 |
| milvus | Collection.query | 259 | 3818.3 | 6.3 | 507.2 |
| neo4j | neo4j.run | 1751 | 3537.9 | 4.0 | 107.9 |
| milvus | utility.has_collection | 1326 | 2611.4 | 1.5 | 1208.3 |
| milvus | Collection.insert | 194 | 1026.1 | 16.8 | 70.5 |
| postgres | pg.reset_fallback | 2 | 804.7 | 402.9 | 402.9 |
| postgres | pg.reset_probe | 56 | 773.0 | 24.8 | 26.4 |
| postgres | pg.reset_catalog | 23 | 626.5 | 49.9 | 52.7 |
| postgres | pg.reset_lock | 22 | 494.5 | 21.8 | 405.4 |
| milvus | Collection.search | 69 | 136.6 | 3.4 | 4.0 |
| neo4j | neo4j.seed | 5 | 80.1 | 24.0 | 24.0 |
| neo4j | neo4j.cleanup | 11 | 42.2 | 12.2 | 12.2 |
| milvus | utility.wait_for_loading_complete | 21 | 19.7 | 1.1 | 1.3 |
| milvus | utility.drop_collection | 3 | 12.0 | 7.8 | 7.8 |

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- （无）

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

