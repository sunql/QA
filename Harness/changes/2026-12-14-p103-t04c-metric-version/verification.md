# P1-03.T04 第三批（数字 ↔ 指标版本）验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（`alembic_version` = `0211`），`TEST_NEO4J_URI=bolt://localhost:7688`。
无新增迁移。

## 1. 新增 / 变更用例

| 套件 | 结果 | 覆盖 |
|---|---|---|
| `app/tests/unit/test_evidence_metric_result.py` | 20 passed | 九字段契约补 `metric_version` / `metric_revision`（默认 None）；新增 `test_build_metric_result_payload_carries_metric_version`；**batch-1 修复**：两个单测桩接受 `executionId`，新增 `test_persist_best_effort_forwards_execution_id` |
| `app/tests/unit/test_kpi_execution_service.py` | 22 passed | 证据调度参数断言补两键；新增 `test_success_forwards_metric_version_to_evidence` |
| `app/tests/integration/test_evidence_metric_result.py` | passed | L1 落库 payload 的 `metric_version` / `metric_revision` == `kpi.version` / `kpi.revision_count` |

## 2. 开发期发现并修掉的一处回归（在 T04 分支 `ea6cccbf`）

batch-1 的 `executionId` 关键字打坏了 `test_evidence_metric_result.py` 里两个
**单测桩**（`fakePersist(*)` / `fakeSqlPersist(*)` 不接受新 kwarg）。batch-1
当时只跑了集成套件（`test_evidence_metric_result.py` 的**集成**文件），没跑这个
**单元**文件 ⇒ 漏了。

- **修法**：两个桩补 `executionId=None`；补 `test_persist_best_effort_forwards_execution_id`
  断言「`executionId` 必须原样转发」。
- 本分支 rebase 在 `ea6cccbf` 之上。

## 3. 回归

```
pytest app/tests/unit/test_evidence_metric_result.py \
       app/tests/unit/test_kpi_execution_service.py \
       app/tests/integration/test_evidence_metric_result.py \
       app/tests/integration/test_kpi_tier_a_chat_api.py \
       app/tests/unit/test_evidence_record_service.py
→ 78 passed
```

## 4. 静态检查

```
ruff check（evidence_record_service / kpi_execution_service / chat_service / 3 个测试文件）→ 新增 0 条告警
```

## 5. 边界

- **无迁移**：`metric_version` / `metric_revision` 落在既有 `evidence.payload` JSONB。
- **旧调用不传 ⇒ None**（不猜、不回填）。
- **只做「指标版本」**：「本体和工具记录发布号或调用版本」仍待做；
  「制度判断 ↔ 条款与生效期」属 T05。
