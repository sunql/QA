# OPS-02 阈值契约与签署单（thresholds）

- **契约版本**：`ops-health-state/v1`
- **包**：D4 · OPS-02 监控可信度与告警恢复（V1.5.2 · D 线 · 第 1 批）
- **机器可读源**：`backend/app/services/ops_health/catalog.py`（`PROBE_CATALOG.threshold` / `ADVISORY_SOURCE`）
- **接口**：`GET /api/v1/ops-health/probes`（admin-only，返回同源）
- **守卫**：
  - `backend/app/tests/unit/test_v15_ops_02_health.py::test_threshold_source_is_not_presented_as_confirmed`
  - `backend/app/tests/unit/test_v15_ops_02_health.py::test_advisory_threshold_values_match_thresholds_deliverable`
  - `backend/app/tests/integration/test_v15_ops_02_health_api.py::test_probe_catalog_exposes_threshold_source`
- **口径**：**全部仍为「建议值（待确认）」**，未获 B5 性能实测与运维签署。**不得**写入 SLA 或写成「已确认」。
- **交接对象**：B5（提供四组性能实测与冻结基线）、平台运维（逐项签署）、发布负责人（汇总，不代签）。

## 1. 逐项阈值（建议值）

| 探针 | 指标 | 建议阈值 | 单位 | 来源 | B5 实测引用 | 运维签署 |
|---|---|---:|---|---|---|---|
| `postgresql` | 连通性（SELECT 1） | — | — | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `milvus` | 连通性（checkHealth） | — | — | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `minio` | 桶存在性 | — | — | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `neo4j` | 连通性（可选） | — | — | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `external_datasource` | 配置计数（不连业务库） | — | — | 建议值（待确认） | 不适用（配置） | ⬜ 未签署 |
| `llm` | 配置计数（不发起调用） | — | — | 建议值（待确认） | 不适用（配置） | ⬜ 未签署 |
| `embedding` | 连通性（GET /models） | — | — | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `document_queue` | 最老 QUEUED 任务等待时长 | 900 | 秒 | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `index_latency` | 索引写入延迟 p95（近 24h） | 60000 | 毫秒 | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `background_task` | 过期租约数量 | 0 | 个 | 建议值（待确认） | 待 B5 | ⬜ 未签署 |
| `backup` | 距上次成功备份时长 | 86400 | 秒 | 建议值（待确认） | 不适用（运维计划） | ⬜ 未签署 |
| `migration` | 迁移版本一致性 | — | — | 建议值（待确认） | 不适用 | ⬜ 未签署 |
| `service_version` | 构建版本可读性 | — | — | 建议值（待确认） | 不适用 | ⬜ 未签署 |

> 与 2026-12-23 归档（`Harness/changes/2026-12-23-v15-ops02/deliverables/threshold-sources.md`）相比：**数值与来源均未变**（全未签署）；本版新增数值守卫测试，防止在签署前静默漂移。

## 2. 签署单（待签）

| 探针 | 建议阈值 | B5 性能样本/运行号 | B5 复核结论 | 运维签署值 | 签署人 | 签署日期 | 回填位置 |
|---|---|---|---|---|---|---|---|
| `document_queue` | 900 秒 | 待填 | 待填 | 待签 | — | — | `catalog.py` `threshold` + `thresholdSource` |
| `index_latency` | 60000 毫秒 | 待填 | 待填 | 待签 | — | — | 同上 |
| `background_task` | 0 个 | 待填 | 待填 | 待签 | — | — | 同上 |
| `backup` | 86400 秒 | 待填 | 待填 | 待签 | — | — | 同上 |

**签署后必须同步**：
1. 回填 `catalog.py` 的 `threshold` 与 `thresholdSource`；
2. 同步更新本文件与 `test_threshold_source_is_not_presented_as_confirmed` / `test_advisory_threshold_values_match_thresholds_deliverable` 守卫；
3. 复跑 `test_v15_ops_02_health.py` 与 `test_v15_ops_02_health_api.py`，并在 `verification.md` 记录签署运行号。

## 3. 当前可用范围（如实标注）

- 本表可用于**内部排障参考**与**看板展示**（页面标注「建议值（待确认）」）。
- **不可**用于：对外 SLA 承诺、正式发布门槛、生产告警启用签署。
- 缺 B5 实测与运维签署 ⇒ 本项**保持待验**，不以建议值替代签署。
