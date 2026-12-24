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
| 1 | 0=18m56.3s / 1=24m26.6s / 2=21m55.6s / 3=26m24.3s | 22m55.7s | 26m24.3s | 15.2% |

## 3. 归因与未归因时间

| 项目 | 秒 | 说明 |
|---|---:|---|
| attempt 1 · pytest 阶段合计 | 5475.016 | setup+call+teardown |
| attempt 1 · session fixture 成本 | 0.052 | 非 function 作用域夹具（不进用例自身耗时） |
| attempt 1 · pytest 收集 | 19.974 | collection_seconds |
| attempt 1 · 未归因 | 27.728 | 会话总耗时 − 阶段合计 |
| attempt 1 · **采集自身开销** | 13.618 | 写盘耗时合计（占比 1.00%；目标 ≤3%） |

## 4. 慢文件榜（跨轮中位数）

| # | 文件 | 中位自身耗时(s) | 各轮 |
|---:|---|---:|---|
| 1 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py | 201.88 | 1=201.88 |
| 2 | backend/app/tests/integration/test_milvus_document_fields.py | 134.62 | 1=134.62 |
| 3 | backend/app/tests/integration/test_p0_02_v13_real_milvus.py | 124.35 | 1=124.35 |
| 4 | backend/app/tests/integration/test_b03_wiki_vector_delete.py | 121.05 | 1=121.05 |
| 5 | backend/app/tests/integration/test_documents_clearance.py | 103.70 | 1=103.70 |
| 6 | backend/app/tests/integration/test_semantic_release_api.py | 97.70 | 1=97.70 |
| 7 | backend/app/tests/integration/test_wiki_import_api.py | 92.35 | 1=92.35 |
| 8 | backend/app/tests/integration/test_wiki_structure_api.py | 91.08 | 1=91.08 |
| 9 | backend/app/tests/integration/test_rag_clearance.py | 77.91 | 1=77.91 |
| 10 | backend/app/tests/integration/test_wiki_api.py | 77.82 | 1=77.82 |

> 排序键是**扣掉 session fixture 成本后的自身耗时**；session/module/class 级夹具的成本单列在 `file-times.csv` 的 `session_fixture_s` ⇒ 不会把「首个触发 session fixture 的用例」永久当成慢文件。

## 5. 慢用例榜（按用例自身耗时，前 10）

| # | 用例 | 轮 | 自身耗时(s) |
|---:|---|---|---:|
| 1 | backend/app/tests/integration/test_p0_07_v13_d05_timeline.py :: test_d05_04_propagation_timeline_under_threshold | 1 | 54.30 |
| 2 | backend/app/tests/integration/test_p0_02_acceptance.py :: test_c04_flush_timeout_without_data_marks_run_failed | 1 | 49.98 |
| 3 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_leaves_no_row_with_empty_external_id | 1 | 37.64 |
| 4 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_writes_external_id_for_rows_missing_it | 1 | 36.30 |
| 5 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_is_idempotent | 1 | 35.20 |
| 6 | backend/app/tests/integration/test_reconcile_milvus_id_mapping.py :: test_backfill_then_reconcile_yields_zero_diff | 1 | 34.80 |
| 7 | backend/app/tests/integration/test_p0_07_acceptance.py :: test_c03_t06_lost_notification_under_5s | 1 | 31.65 |
| 8 | backend/app/tests/integration/test_p0_02_v13_recovery.py :: test_b0104_flush_timeout_without_data_must_not_publish | 1 | 26.08 |
| 9 | backend/app/tests/integration/test_milvus_document_fields.py :: TestCorpusScopeOrthogonalToSecurity::test_scope_and_security_both_apply | 1 | 19.94 |
| 10 | backend/app/tests/integration/test_b03_wiki_vector_delete.py :: test_mv08_real_milvus_sample_timing | 1 | 19.29 |

## 6. 外部依赖操作耗时

| 服务 | 操作 | 次数 | 合计(ms) | P95(ms) | 最大(ms) |
|---|---|---:|---:|---:|---:|
| postgres | pg.truncate | 5190 | 1290332.7 | 313.0 | 2110.2 |
| milvus | Collection.flush | 782 | 854019.9 | 3037.3 | 3553.5 |
| postgres | pg.reset_truncate | 5214 | 510037.9 | 156.1 | 460.8 |
| postgres | pg.reset_catalog | 5207 | 255188.0 | 54.0 | 1941.1 |
| postgres | pg.reset_probe | 15608 | 245417.4 | 24.9 | 54.9 |
| milvus | Collection.load | 1445 | 218312.3 | 826.6 | 6588.8 |
| postgres | pg.registry_warmup | 4808 | 196677.2 | 44.5 | 1886.7 |
| postgres | pg.seed_tool_configs | 4808 | 156610.1 | 37.5 | 1669.3 |
| milvus | Collection.delete | 706 | 146942.8 | 428.0 | 512.2 |
| postgres | pg.seed_business_objects | 4808 | 73827.2 | 16.9 | 1901.8 |
| milvus | Collection.create_index | 135 | 68486.0 | 513.0 | 517.6 |
| postgres | pg.seed_data_domain | 4808 | 60058.2 | 15.2 | 66.2 |
| postgres | pg.dispose | 4842 | 38117.4 | 14.2 | 485.3 |
| postgres | pg.seed_document_type_dictionary | 4808 | 37792.2 | 8.9 | 1868.7 |
| milvus | Collection.release | 36 | 20360.3 | 806.6 | 1007.6 |
| postgres | pg.reset_lock | 5206 | 20233.0 | 4.4 | 405.0 |
| postgres | pg.app_build | 4842 | 16769.0 | 3.6 | 1718.8 |
| postgres | pg.migrate | 4 | 10141.4 | 2591.9 | 2591.9 |
| milvus | utility.list_collections | 1312 | 4575.3 | 1.5 | 856.5 |
| milvus | Collection.query | 259 | 4137.0 | 7.5 | 455.4 |
| milvus | Collection.init | 1368 | 3040.3 | 5.7 | 10.8 |
| neo4j | neo4j.run | 1751 | 2681.1 | 2.5 | 70.5 |
| milvus | utility.has_collection | 1326 | 1216.9 | 1.3 | 4.9 |
| postgres | pg.reset_fallback | 3 | 764.0 | 386.7 | 386.7 |
| milvus | Collection.insert | 194 | 497.1 | 3.7 | 19.2 |
| milvus | Collection.search | 69 | 114.1 | 2.7 | 5.3 |
| neo4j | neo4j.seed | 5 | 44.3 | 9.7 | 9.7 |
| neo4j | neo4j.cleanup | 11 | 29.1 | 8.5 | 8.5 |
| milvus | utility.wait_for_loading_complete | 21 | 17.4 | 1.0 | 1.0 |
| milvus | utility.drop_collection | 3 | 5.2 | 2.2 | 2.2 |

> `rpc_count` 恒为 `unknown`（SDK 内部重试不可观测）；一次客户端调用 ≠ 一次 RPC。`Collection.flush` 与 `MilvusClient.flush` 是两个操作名。

## 7. 问题清单（数据质量）

- （无）

## 8. 未测项与决定

- 未测项：以报告生成时的实际数据为准（见第 1 节「数据完整性」）。
- 本报告**只做采集与归因**，不含任何优化项（优化另提 PR）。
- 分片算法未改动（仍是「排序后下标 mod 4」），限额/超时/覆盖门槛均未改动。

