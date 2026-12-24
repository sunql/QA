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
| 1 | 0=35m46.9s / 1=39m36.8s / 2=37m10.4s / 3=43m18.5s | 38m58.1s | 43m18.5s | 11.1% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 9319.520 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.149 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 24.354 | collection_seconds |
| attempt 1 · 未归因 | 33.024 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 16.047 | 写盘耗时合计（占比 0.68%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | backend/app/tests/integration/test_wiki_batch_delete_api.py | 238.40 | 1=238.40 |
| 2 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py | 199.57 | 1=199.57 |
| 3 | backend/app/tests/integration/test_b03_wiki_vector_delete.py | 144.99 | 1=144.99 |
| 4 | backend/app/tests/integration/test_semantic_release_api.py | 136.96 | 1=136.96 |
| 5 | backend/app/tests/integration/test_p0_02_v13_real_milvus.py | 133.01 | 1=133.01 |
| 6 | backend/app/tests/integration/test_milvus_document_fields.py | 123.76 | 1=123.76 |
| 7 | backend/app/tests/integration/test_documents_clearance.py | 119.54 | 1=119.54 |
| 8 | backend/app/tests/integration/test_document_source_api.py | 116.91 | 1=116.91 |
| 9 | backend/app/tests/integration/test_document_worker.py | 111.20 | 1=111.20 |
| 10 | backend/app/tests/integration/test_wiki_import_api.py | 105.97 | 1=105.97 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | backend/app/tests/integration/test_wiki_batch_delete_api.py :: test_medium_batch_with_all_ids_hitting_deletes_and_audits_every_row | 1 | 163.83 |
| 2 | backend/app/tests/integration/test_p0_07_v13_d05_timeline.py :: test_d05_04_propagation_timeline_under_threshold | 1 | 55.92 |
| 3 | backend/app/tests/integration/test_p0_02_acceptance.py :: test_c04_flush_timeout_without_data_marks_run_failed | 1 | 52.04 |
| 4 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_then_reconcile_yields_zero_diff | 1 | 36.00 |
| 5 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_is_idempotent | 1 | 33.94 |
| 6 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_writes_external_id_for_rows_missing_it | 1 | 33.80 |
| 7 | backend/app/tests/integration/test_p0_07_acceptance.py :: test_c03_t06_lost_notification_under_5s | 1 | 32.60 |
| 8 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_leaves_no_row_with_empty_external_id | 1 | 32.17 |
| 9 | backend/app/tests/integration/test_p0_02_v13_recovery.py :: test_b0104_flush_timeout_without_data_must_not_publish | 1 | 28.38 |
| 10 | backend/app/tests/integration/test_b03_wiki_vector_delete.py :: test_mv08_real_milvus_sample_timing | 1 | 20.66 |

## 6. 外部依赖操作耗时

| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |
|---|---|---:|---:|---:|---:|
| postgres | pg.truncate | 5190 | 4699643.4 | 2350.6 | 3928.6 |
| postgres | pg.reset_truncate | 5214 | 4119001.9 | 2223.5 | 3802.2 |
| milvus | Collection.flush | 988 | 966412.5 | 3041.0 | 3554.0 |
| postgres | pg.registry_warmup | 4808 | 234565.1 | 57.1 | 2053.9 |
| milvus | Collection.delete | 912 | 211915.5 | 459.8 | 510.9 |
| milvus | Collection.load | 1651 | 184265.0 | 823.7 | 3537.7 |
| postgres | pg.seed_tool_configs | 4808 | 183539.2 | 46.9 | 1192.9 |
| postgres | pg.seed_business_objects | 4808 | 92150.0 | 23.6 | 1764.1 |
| postgres | pg.seed_data_domain | 4808 | 73838.5 | 20.3 | 279.8 |
| milvus | Collection.create_index | 135 | 68961.5 | 530.1 | 566.8 |
| postgres | pg.seed_document_type_dictionary | 4808 | 38245.8 | 11.0 | 60.9 |
| postgres | pg.dispose | 4842 | 38244.2 | 14.7 | 870.2 |
| postgres | pg.app_build | 4842 | 26762.4 | 4.9 | 1865.0 |
| milvus | Collection.release | 36 | 18942.6 | 806.1 | 807.1 |
| neo4j | neo4j.run | 1751 | 14989.2 | 40.0 | 466.4 |
| postgres | pg.migrate | 4 | 12306.0 | 3239.1 | 3239.1 |
| milvus | Collection.init | 1574 | 6717.2 | 6.1 | 1540.4 |
| milvus | utility.list_collections | 1518 | 4878.5 | 1.8 | 571.7 |
| milvus | Collection.query | 259 | 3503.0 | 3.1 | 400.2 |
| postgres | pg.reset_fallback | 2 | 2759.6 | 2277.9 | 2277.9 |
| milvus | utility.has_collection | 1532 | 1518.4 | 1.5 | 7.3 |
| milvus | Collection.insert | 194 | 1257.6 | 21.7 | 151.7 |
| postgres | pg.reset_probe | 56 | 789.4 | 24.5 | 26.2 |
| postgres | pg.reset_catalog | 23 | 624.8 | 52.6 | 53.9 |
| postgres | pg.reset_lock | 22 | 495.3 | 22.1 | 406.7 |
| neo4j | neo4j.cleanup | 11 | 217.4 | 107.1 | 107.1 |
| milvus | Collection.search | 69 | 114.2 | 2.7 | 4.3 |
| neo4j | neo4j.seed | 5 | 51.0 | 11.0 | 11.0 |
| milvus | utility.wait_for_loading_complete | 21 | 18.7 | 1.1 | 2.0 |
| milvus | utility.drop_collection | 3 | 12.9 | 8.9 | 8.9 |

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- （无）

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

