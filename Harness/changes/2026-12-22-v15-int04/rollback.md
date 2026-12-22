# INT-04 回退与恢复步骤（rollback）

> 本包**零迁移**、未新增开关、未改前端/共享脚本；回退仅需撤销本包代码与（如已执行的隔离刷新/灰度）
> 恢复应用指针。以下命令均在**隔离环境**执行；未触碰生产。

## 1. 应用级回退（单应用指针 + 缓存）

1. 记录当前状态（管理面要求 DB 级 admin）：
   ```bash
   curl -s -H "Authorization: Bearer <ADMIN>" \
     "$BASE/api/v1/ai-applications/procurement-readonly" | jq '{appKey, status, activeVersionNo, grayVersionNo, revision, grants}'
   ```
2. 若有灰度版本：先撤灰（保留稳定版）：
   ```bash
   curl -s -X POST -H "Authorization: Bearer <ADMIN>" -H "Content-Type: application/json" \
     -d '{"expectedRevision": <revision>}' \
     "$BASE/api/v1/ai-applications/procurement-readonly/gray/withdraw"
   ```
3. 回退单应用活动指针（目标必须为 PUBLISHED 且资源当前可用；失效目标会被拒绝并保持安全版/停用）：
   ```bash
   curl -s -X POST -H "Authorization: Bearer <ADMIN>" -H "Content-Type: application/json" \
     -d '{"targetVersionNo": 1, "expectedRevision": <revision>}' \
     "$BASE/api/v1/ai-applications/procurement-readonly/rollback"
   ```
4. 缓存：`grayVersion` / `withdrawGray` / `publishVersion` / `rollbackApplication` /
   `removeGrant` / 数据集刷新均在服务端调用 `invalidateApplicationCache` /
   `invalidateDatasetCache`；进程内无需手工清理。多副本部署时各进程缓存独立
   （生产多副本传播由 D/OPS-02 核对，**unknown**）。
5. 资源失效（模型停用/知识快照撤销/工具禁用/语义发布撤销）：解析/查询返回
   409 `VERSION_RESOURCES_UNAVAILABLE` 或 `APP_DISABLED`；应用保持停用，不得以放宽校验放行。

## 2. 撤权与回退边界

- 撤销授权（`DELETE /{appKey}/grants/{grantId}`）或移除用户角色后立即生效（403
  `APPLICATION_NOT_AUTHORIZED`）；**回退不会恢复撤权**（已由
  `test_c05_grayV2_restoreV1_productionStable_revocationNotRestored` 与
  `deliverables/recovery-reconciliation.json` 验证 `grantRestored=false`）。
- 运行/会话/证据按运行固定 `versionId/versionNo/manifestDigest`；回退不影响历史运行读取/恢复
  （重验当前权限与资源后仍可用或 403/404）。

## 3. 数据集与恢复对账

- 数据集刷新**只写目标 dataset_key**；如需回到隔离源之前状态，重新刷新源表到目标版本或
  回灌快照（`POST /api/v1/ai-applications/datasets/{datasetKey}/refresh`），记录 runNo 递增，
  历史刷新记录保留在 `audit_outbox`（`entity_type=ai_application_dataset`）。
- 恢复后复跑关键正反例：
  - `test_v15_int_04_apps.py::test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows`
  - `test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`
  - `test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`
  - `test_c03_production_bindsMetricVersion_andSumRatioTruth`
- 恢复前后对账（隔离）：见 `deliverables/recovery-reconciliation.json`
  （采购 v1→v2 灰度→撤灰 v1→回退 v1；撤权 403 → 回退后仍 403；生产 v1 digest/value 不变）。
- 演练复跑（隔离库，串行）示例：
  ```bash
  export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v151a"
  export TEST_NEO4J_URI="bolt://localhost:7688"
  export MILVUS_TEST_DB_NAME="qa_v151a"; export MILVUS_URI="http://127.0.0.1:19531"
  cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
    app/tests/unit/test_v15_int_04_contract.py app/tests/integration/test_v15_int_04_apps.py
  ```
