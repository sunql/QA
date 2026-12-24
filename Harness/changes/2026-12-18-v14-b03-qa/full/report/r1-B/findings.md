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
| 1 | 0=19m00.3s / 1=29m08.0s / 2=21m29.8s / 3=28m26.4s | 24m31.1s | 29m08.0s | 18.8% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 5855.352 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.066 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 20.859 | collection_seconds |
| attempt 1 · 未归因 | 29.205 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 13.681 | 写盘耗时合计（占比 0.95%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | backend/app/tests/integration/test_b03_wiki_vector_delete.py | 419.16 | 1=419.16 |
| 2 | backend/app/tests/integration/test_wiki_batch_delete_api.py | 233.00 | 1=233.00 |
| 3 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py | 189.83 | 1=189.83 |
| 4 | backend/app/tests/integration/test_p0_02_v13_real_milvus.py | 121.72 | 1=121.72 |
| 5 | backend/app/tests/integration/test_milvus_document_fields.py | 119.49 | 1=119.49 |
| 6 | backend/app/tests/integration/test_documents_clearance.py | 102.15 | 1=102.15 |
| 7 | backend/app/tests/integration/test_semantic_release_api.py | 94.75 | 1=94.75 |
| 8 | backend/app/tests/integration/test_wiki_structure_api.py | 91.36 | 1=91.36 |
| 9 | backend/app/tests/integration/test_wiki_import_api.py | 88.81 | 1=88.81 |
| 10 | backend/app/tests/integration/test_wiki_api.py | 76.72 | 1=76.72 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | backend/app/tests/integration/test_b03_wiki_vector_delete.py :: test_mv08_real_milvus_sample_timing | 1 | 316.04 |
| 2 | backend/app/tests/integration/test_wiki_batch_delete_api.py :: test_medium_batch_with_all_ids_hitting_deletes_and_audits_every_row | 1 | 163.25 |
| 3 | backend/app/tests/integration/test_p0_07_v13_d05_timeline.py :: test_d05_04_propagation_timeline_under_threshold | 1 | 57.09 |
| 4 | backend/app/tests/integration/test_p0_02_acceptance.py :: test_c04_flush_timeout_without_data_marks_run_failed | 1 | 49.99 |
| 5 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_is_idempotent | 1 | 33.83 |
| 6 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_writes_external_id_for_rows_missing_it | 1 | 33.11 |
| 7 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_then_reconcile_yields_zero_diff | 1 | 33.00 |
| 8 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_leaves_no_row_with_empty_external_id | 1 | 33.00 |
| 9 | backend/app/tests/integration/test_p0_02_v13_recovery.py :: test_b0104_flush_timeout_without_data_must_not_publish | 1 | 26.50 |
| 10 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_reconcile_reports_clean_when_both_sides_align | 1 | 16.97 |

## 6. 外部依赖操作耗时

| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |
|---|---|---:|---:|---:|---:|
| postgres | pg.truncate | 5190 | 1284109.0 | 316.8 | 1805.5 |
| milvus | Collection.flush | 988 | 952053.7 | 3032.8 | 3525.2 |
| postgres | pg.reset_truncate | 5214 | 509949.5 | 160.6 | 442.8 |
| milvus | Collection.load | 1651 | 490512.4 | 820.3 | 300514.8 |
| postgres | pg.reset_catalog | 5207 | 251223.2 | 53.0 | 1622.7 |
| postgres | pg.reset_probe | 15608 | 243437.9 | 24.8 | 47.3 |
| milvus | Collection.delete | 912 | 208503.0 | 414.4 | 502.2 |
| postgres | pg.registry_warmup | 4808 | 192371.8 | 44.5 | 1606.1 |
| postgres | pg.seed_tool_configs | 4808 | 154402.7 | 37.3 | 1682.3 |
| postgres | pg.seed_business_objects | 4808 | 71963.2 | 17.0 | 1931.1 |
| milvus | Collection.create_index | 135 | 68464.9 | 513.1 | 515.7 |
| postgres | pg.seed_data_domain | 4808 | 61664.3 | 15.4 | 1152.3 |
| postgres | pg.dispose | 4842 | 38194.3 | 14.1 | 485.4 |
| postgres | pg.seed_document_type_dictionary | 4808 | 33576.9 | 8.8 | 164.9 |
| postgres | pg.reset_lock | 5206 | 20045.0 | 4.3 | 404.9 |
| milvus | Collection.release | 36 | 18774.2 | 808.0 | 810.1 |
| postgres | pg.app_build | 4842 | 16877.5 | 4.0 | 1326.7 |
| postgres | pg.migrate | 4 | 10205.9 | 2597.5 | 2597.5 |
| milvus | utility.list_collections | 1518 | 5284.9 | 1.6 | 539.0 |
| milvus | Collection.query | 259 | 3552.5 | 4.1 | 400.5 |
| milvus | Collection.init | 1574 | 3405.5 | 5.5 | 12.3 |
| neo4j | neo4j.run | 1751 | 3190.8 | 3.1 | 77.1 |
| milvus | utility.has_collection | 1532 | 1411.2 | 1.4 | 5.8 |
| postgres | pg.reset_fallback | 3 | 921.7 | 468.7 | 468.7 |
| milvus | Collection.insert | 194 | 499.3 | 3.5 | 23.6 |
| milvus | Collection.search | 69 | 106.0 | 2.1 | 2.6 |
| neo4j | neo4j.seed | 5 | 57.3 | 20.7 | 20.7 |
| neo4j | neo4j.cleanup | 11 | 47.5 | 16.4 | 16.4 |
| milvus | utility.wait_for_loading_complete | 21 | 17.8 | 1.2 | 1.6 |
| milvus | utility.drop_collection | 3 | 4.6 | 1.8 | 1.8 |

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- （无）

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

