# INT-04 回退与恢复（rollback）· V1.5.2 第 1 批

> 本包**零迁移、零新开关、未改前端/共享路由**；回退仅需撤销本包代码差异，并按应用操作
> 撤灰/恢复单应用指针/失效缓存。以下命令均在**隔离环境**执行；未触碰生产。

## 1. 代码回退（本包差异）

本包改动仅 4 个文件：
- 新增 `backend/app/services/ai_application_result_adapter.py`
- 修改 `backend/app/services/ai_application_runtime.py`
- 修改 `backend/app/tests/unit/test_v15_int_04_contract.py`
- 修改 `backend/app/tests/integration/test_v15_int_04_apps.py`

回退方式（二选一）：
```bash
# A. 回退本包提交（保留历史）
git revert <本包提交号>
# B. 只撤代码差异（保留归档证据）
git checkout origin/main -- \
  backend/app/services/ai_application_runtime.py \
  backend/app/tests/unit/test_v15_int_04_contract.py \
  backend/app/tests/integration/test_v15_int_04_apps.py
rm -f backend/app/services/ai_application_result_adapter.py
```
回退后：已有运行结果 JSONB 原样保留（只是不再读出 `runContract`）；旧运行/新运行均回到
契约前的 `result` 形状；无数据库回滚/无迁移降级。重启后端进程即可（进程内结果缓存为内存
字典，重启即清空）。

## 2. 应用级回退（采购/生产独立）

1. 记录当前状态（管理面要求 DB 级 admin）：
   ```bash
   curl -s -H "Authorization: Bearer <ADMIN>" \
     "$BASE/api/v1/ai-applications/procurement-readonly" \
     | jq '{appKey,status,activeVersionNo,grayVersionNo,revision,grants}'
   ```
2. 有灰度版本先撤灰（只保留稳定版，缓存按应用失效）：
   ```bash
   curl -s -X POST -H "Authorization: Bearer <ADMIN>" -H "Content-Type: application/json" \
     -d '{"expectedRevision": <revision>}' \
     "$BASE/api/v1/ai-applications/procurement-readonly/gray/withdraw"
   ```
3. 恢复单应用指针到安全版本（目标需为 PUBLISHED 且资源当前可用；失效目标被拒绝并保持
   当前安全版/停用）：
   ```bash
   curl -s -X POST -H "Authorization: Bearer <ADMIN>" -H "Content-Type: application/json" \
     -d '{"targetVersionNo": 1, "expectedRevision": <revision>}' \
     "$BASE/api/v1/ai-applications/procurement-readonly/rollback"
   ```
4. 缓存失效：`grayVersion` / `withdrawGray` / `publishVersion` / `rollbackApplication` /
   `removeGrant` 调 `invalidateApplicationCache(appKey)`；数据集刷新调
   `invalidateDatasetCache(datasetKey)`（只清引用该数据集的缓存，不触碰另一应用）。
   多副本部署的跨进程缓存传播由 D/OPS-02 核对（**unknown**）。
5. 资源失效（模型停用 / 知识快照撤销 / 工具禁用 / 语义发布撤销）：解析/查询返回
   409 `VERSION_RESOURCES_UNAVAILABLE` 或 409 `APP_DISABLED`；应用保持停用，不得放宽校验放行。
6. **故障应用处置（T08）**：若无法回退或资源失效，停用故障应用并失效其缓存，另一应用保持
   独立：
   ```bash
   curl -s -X POST -H "Authorization: Bearer <ADMIN>" -H "Content-Type: application/json" \
     -d '{"expectedRevision": <revision>, "reason": "incident"}' \
     "$BASE/api/v1/ai-applications/<appKey>/disable"
   ```
   停用后该应用解析/查询返回 409 `APP_DISABLED`，缓存不命中旧结果。

## 3. 撤权与回退边界

- 撤销授权（`DELETE /{appKey}/grants/{grantId}`）或移除用户角色后立即 403
  `APPLICATION_NOT_AUTHORIZED`；回退**不会**恢复已撤销授权（探针 `recovery-reconciliation.json`
  与 `test_c05_...` 均验证 `grantRestored=false`）。
- 运行/会话/证据按运行固定 `versionId/versionNo/manifestDigest`；回退不影响历史运行读取，
  读取时仍重验当前权限与资源，失权即 403/404，不泄露旧值。

## 4. 数据集与源刷新恢复

- 刷新只写目标 `dataset_key`（全量快照）；恢复旧数据 = 把隔离源恢复到目标版本后重新
  `POST /api/v1/ai-applications/datasets/{datasetKey}/refresh`（runNo 递增，历史记录保留在
  `audit_outbox`，`entity_type=ai_application_dataset`）。
- 恢复后复跑关键正反例：
  - `test_v15_int_04_apps.py::test_v152_runContract_success_unauthorized_noData_traceable`
  - `test_v15_int_04_apps.py::test_v152_degradation_staticAndUnavailable_distinguishable_legacyUnknown`
  - `test_v15_int_04_apps.py::test_v152_c09_equalTotalRowChange_refreshInvalidatesCache_rowDigestChanges`
  - `test_v15_int_04_apps.py::test_c09_datasetRefresh_isolatedSource_tracksTargetOnly_notStaticRows`
  - `test_v15_int_04_apps.py::test_c05_grayV2_restoreV1_productionStable_revocationNotRestored`
  - `test_v15_int_04_apps.py::test_c02_followUpSupplier_narrows60To30_zeroWriteToolCalls`
  - `test_v15_int_04_apps.py::test_c03_production_bindsMetricVersion_andSumRatioTruth`

## 5. 复跑命令（隔离库，串行，带锁）

```bash
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_a1;" -c "CREATE DATABASE qa_metadata_test_v152_a1 OWNER qa_user;"'
cd backend
export APP_ENV=test \
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_a1' \
  TEST_NEO4J_URI='bolt://localhost:7688' \
  MILVUS_TEST_DB_NAME='qa_v152_a1' MILVUS_URI='http://127.0.0.1:19531'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v15_int_04_apps.py
```

## 6. 越权/泄露/业务写入的立即处置

- 任何越权、泄露或业务写入立即停止受影响路径（停用对应应用/撤回授权/移除灰度），保留审计
  `audit_outbox` 与操作历史，不复用已失效缓存；候选模型/知识快照/语义发布撤销后解析即
  409，不允许回退到未授权旧缓存。
- 不可用依赖（真实业务源、真实受限身份、外部模型）保持待验，不修改测试门槛。
