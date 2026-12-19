# B05 · 专项三：慢项榜（V1.4）

包号 **B05**｜ 归档 `Harness/changes/2026-12-17-v14-b05/`
数据：`evidence/slow-tests.csv`（慢用例榜）、`evidence/file-times.csv`（逐文件聚合）、
`evidence/shards.csv`（逐分片）

> 数据来源：attempt 3 的采集产物（`qa-perf-integration-50034312600-3-{0,1,2,3}`）。
> 前两轮的采集产物已被 GitHub 删除（`baseline.md` §1.1）⇒ **本榜只代表第 3 轮**。
> 汇总器为 #237 已在 main 的 `scripts/ci/summarize_integration.py`（**本包未改该文件**）。

## 1. 口径

- **自身耗时（`own_total_s`）** = setup + call + teardown，**扣掉**会话级夹具成本
  （非 function 作用域的夹具成本单列 ⇒ 不把「首个触发 session fixture 的用例」
  永久当成慢文件）；
- 榜内**不含参数**的测试名 + `sha256` 指纹（不落测试参数、原文、业务值）；
- 「测试」与「环节」是**两个层次**：本榜是**用例**层；
  环节层归因见 `attribution.md`。

## 2. 慢用例榜（TOP 15，单轮 attempt 3）

| # | 分片 | 自身耗时 | call | setup | 用例 |
|---:|---:|---:|---:|---:|---|
| 1 | 1 | **163.79s** | 162.84 | 0.95 | `test_wiki_batch_delete_api.py::test_medium_batch_with_all_ids_hitting_deletes_and_audits_every_row` |
| 2 | 3 | 63.00s | 62.10 | 0.89 | `test_p0_07_v13_d05_timeline.py::test_d05_04_propagation_timeline_under_threshold` |
| 3 | 3 | 49.89s | 49.04 | 0.84 | `test_p0_02_acceptance.py::test_c04_flush_timeout_without_data_marks_run_failed` |
| 4 | 1 | 35.87s | 34.84 | 1.02 | `test_p0_07_acceptance.py::test_c03_t06_lost_notification_under_5s` |
| 5 | 3 | 34.43s | 17.36 | **13.44** | `test_reconcile_milvus_id_mapping.py::test_backfill_then_reconcile_yields_zero_diff` |
| 6 | 3 | 33.99s | 16.77 | **13.54** | `test_reconcile_milvus_id_mapping.py::test_backfill_writes_external_id_for_rows_missing_it` |
| 7 | 3 | 33.55s | 17.01 | **12.92** | `test_reconcile_milvus_id_mapping.py::test_backfill_is_idempotent` |
| 8 | 3 | 32.56s | 16.39 | **12.57** | `test_reconcile_milvus_id_mapping.py::test_backfill_leaves_no_row_with_empty_external_id` |
| 9 | 2 | 26.96s | 24.82 | 2.13 | `test_p0_02_v13_recovery.py::test_b0104_flush_timeout_without_data_must_not_publish` |
| 10 | 1 | 25.34s | 16.32 | 9.02 | `test_dictionary_migration.py::test_seed_is_insert_if_absent` |
| 11 | 2 | 18.04s | 9.64 | 4.13 | `test_search_type_routed.py::test_search_type_routed_no_filter_merges_3_collections` |
| 12 | 3 | 17.77s | **0.05** | **13.49** | `test_reconcile_milvus_id_mapping.py::test_reconcile_reports_clean_when_both_sides_align` |
| 13 | 2 | 17.61s | 9.11 | 4.63 | `test_search_type_routed.py::test_search_type_routed_class_filter_returns_only` |
| 14 | 3 | 16.99s | **0.04** | **13.10** | `test_reconcile_milvus_id_mapping.py::test_reconcile_errors_when_unified_ids_mismatch` |
| 15 | 2 | 16.99s | 9.11 | 4.00 | `test_search_type_routed.py::test_search_type_routed_property_filter_returns_only` |

### 2.1 榜内两条形态（**处置方式不同**）

| 形态 | 榜内例子 | 特征 | 处置 |
|---|---|---|---|
| **A. 业务本身重** | #1（163.8s，call 162.8s）、#2/#3（63s / 50s，call 占绝对多数） | 慢在 **call** | 改**被测语义或测试设计**；**不是**性能问题（例如 #1 是 200 条批量删除，天然要 200 次 flush） |
| **B. 夹具开销** | #5~#8、#12、#14（setup 12.6~13.5s，call 0.04~17s） | 慢在 **setup** | 属**公共夹具**成本 ⇒ 归 `attribution.md` §2 环节③；**不**改这些用例本身 |

⇒ 形态 A 的头名（#1）**不是**性能缺陷：它的 163.8s 里 **101.0s 是 200 次 Milvus flush**
（`attribution.md` §2 ②）。**单看「最慢用例」会误判**——这正是任务书
「不能以单次最慢用例或配置注释认定限流根因」要防的事。

## 3. 逐文件聚合（慢项榜内，TOP 10）

| 自身耗时合计 | 用例数 | 文件 |
|---:|---:|---|
| 335.02s | 79 | `test_semantic_release_api.py` |
| 304.21s | 24 | `test_wiki_batch_delete_api.py` |
| 220.28s | 65 | `test_wiki_structure_api.py` |
| 206.58s | 43 | `test_wiki_import_api.py` |
| 193.41s | 8 | `test_reconcile_milvus_id_mapping.py` |
| 172.29s | 42 | `test_rbac_api.py` |
| 161.69s | 35 | `test_wiki_suggestion_api.py` |
| 152.28s | 42 | `test_document_source_api.py` |
| 131.40s | 38 | `test_wiki_api.py` |
| 130.81s | 13 | `test_p0_02_v13_real_milvus.py` |

⚠️ **本表只是 top-50 榜内的聚合**，**不是**文件全量耗时（全量见 `evidence/file-times.csv`）。
例如 `test_reconcile_milvus_id_mapping.py` 只有 8 个用例进榜却占 193.41s
⇒ 其 setup 成本（约 13s/例）**普遍存在**于该文件的其余用例上。

## 4. 逐分片（attempt 3）

| 分片 | 文件数 | setup | call | teardown | pytest 合计 | 偏斜贡献 |
|---:|---:|---:|---:|---:|---:|---|
| 0 | 120 | 604.4s (32%) | 1206.0s (65%) | 48.0s | 1869.6s | 该轮**最慢**（3387s 墙钟） |
| 1 | 120 | **1629.1s (41%)** | 2324.3s (58%) | 29.3s | **4005.7s** | 该轮**最慢**（4184s 墙钟） |
| 2 | 120 | 1098.0s (43%) | 1378.5s (55%) | 37.0s | 2527.5s | 中 |
| 3 | 120 | 930.0s (43%) | 1172.1s (54%) | 38.8s | 2155.1s | 中 |

⇒ **四个分片的 setup 占比都在 32~43%** ⇒ setup 重是**普遍现象**，不是某一个分片的特例。
（`attribution.md` §2 环节①：`pg.truncate` 单次 324~831ms，随环境浮动。）

## 5. 本榜未覆盖 / 未测项

- **只代表 attempt 3**（前两轮采集产物已删）；
- **top-50 截断**：榜外用例的耗时只在 `file-times.csv` 全量表里，
  不在 `slow-tests.csv`；
- **未在 CI 上重跑**验证（只做离线复算与本机单变量探针）；
- **未设计**「最慢用例」的削减方案（形态 A 属被测语义，见 `attribution.md` §4 动作 2）。
