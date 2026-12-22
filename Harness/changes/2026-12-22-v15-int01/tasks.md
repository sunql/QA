# INT-01 统一语义查询 C4 下游贯通 · Tasks

## 分步实施（对应任务书 T01–T08 / Δ）

| 任务 | 状态 | 内容与证据 |
|---|---|---|
| T01 建立差异表 / 消费者清单 | 完成（文档化） | `deliverables/consumer-inventory.md`、`deliverables/diff-table.md` |
| Δ / C09 行级等量调整 | 完成 | 统一服务行级摘要缓存键；`test_c04_c09_row_level_digest_survives_equal_total_adjustment` |
| T02 输入输出与旧路径 | 完成 | `UnifiedQueryRequest` / `UnifiedQueryOutcome`；缺组织/状态键 → `UNAVAILABLE` + 原因码；`test_c01_missing_binding_keys_unavailable_never_zero` |
| T03 工作台汇总与实例下钻 | 完成 | `object_instance_service.listInstances` / `object_metric_service.explainMetric` 逐入口接线；`test_c02_truth_d1_d7_and_excluded_rows_both_entries` |
| T04 问答与应用消费同一指标 | **部分完成**：ONT-04 两入口已同口径（A甲 1 行 30、A+B 3 行 140、行键/单位一致）；chat / AI 应用入口**未接线** | `test_c03_supplier_and_scope_expansion_same_rows_and_unit`；未接入口登记阻塞 |
| T05 数据戳与规则缓存失效 | 完成（统一路径） | D1 补收 30 + 跨行等量调整测试；规则缓存 FIX-02 复核见差异表（未改规则缓存） |
| T06 影子对照与逐入口切换 | 完成（隔离环境） | 钉住草稿 → `UNAVAILABLE c4_release_inactive`；ACTIVE 可追溯；开关关闭回退；`test_c05_*` / `test_c08_*` |
| T07 跨模块联验 | 完成（隔离环境，范围限制） | 混合单位不合计、异常行单列、错误不吞没；Oracle/MySQL 实跑与外部调用未覆盖 |
| T08 恢复和交付 | 完成 | `rollback.md` 逐入口关闭步骤；`deliverables/c4-contract.md` + `c4-samples.json` |

## 代码改动清单

| 文件 | 变更 |
|---|---|
| `backend/app/config.py` | 新增 `unifiedSemanticQueryEntries`（`UNIFIED_SEMANTIC_QUERY_ENTRIES`，默认空） |
| `backend/app/services/unified_semantic_query.py` | 上一轮落盘模块：修正 `_unitOf`；补 `metricCode`/`queryHash`；缓存键补 `withLines`/`metricCode`/`releaseId`；显式钉住无效发布 ⇒ `UNAVAILABLE` 拒绝降级 |
| `backend/app/services/object_instance_service.py` | `InstanceQueryParams` 加 `semanticVersion`/`releaseId`；`listInstances` 按 `workbench_drilldown` 走统一服务并映射 |
| `backend/app/services/object_metric_service.py` | `explainMetric` 按 `workbench_summary` 走统一服务；`_today` 动态调用修复 |
| `backend/app/api/v1/object_knowledge.py` | 两入口加可选 `semanticVersion`/`releaseId` 查询参数 |
| `backend/app/schemas/object_knowledge.py` | `InstanceListRead` 加 `semanticVersion`/`semanticReleaseId`/`queryHash`（默认 null） |
| `backend/app/tests/integration/test_v15_int_01_unified_semantic_query.py` | 新增 9 条真实 PG + 完整 API 链路用例（**需重算 CI 基线**） |
| `backend/app/tests/unit/test_v15_int_01_unified_semantic_query.py` | 新增 4 条纯函数/开关单测 |

未改动：`object_instance_query.py`、`pending_delivery_query.py`、`pending_delivery_sql.py`、`baseline.csv`、迁移目录。
