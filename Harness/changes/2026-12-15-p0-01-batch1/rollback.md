# P0-01 V1.2 回退方案

## 触发条件

1. 代码回退：回填落库键/视图 fail-closed/调度审计改动导致合法业务回归；
2. 数据/灰度回退：单源灰度异常（把 `data_source.table_acl_asset_mode` 切回 `legacy`）。

## 代码回退

本批无迁移、无数据写入；回退仅涉及 2 个服务/脚本文件 + 测试/文档：

```
backend/scripts/p0_01_asset_key_backfill.py
backend/app/services/data_permission_resolver.py
backend/app/services/data_permission_object_scope.py（新增，可保留）
backend/scripts/p0_01_schedule_identity_audit.py
```

回退后注意：

- 回退 `_applyPlan` 的 database 修复会让迁移后的授权永不命中（保持修复，不建议回退该项）；
- 回退视图 fail-closed 会重新允许「目录标记 VIEW 且无依赖」的视图按普通表授权放行
  （安全风险，仅在导致合法视图全量拒绝且无法快速补依赖时临时回退，并登记风险）。

## 数据与灰度回退

- 资产口径切换：`UPDATE data_source SET table_acl_asset_mode='legacy' WHERE id=<ds>`
  （单源回滚，旧裸名口径立即生效；已有 `test_t08_canary_single_source_then_rollback` 验证）；
- 迁移落库的资产授权/待认领台账保留（不删数据）；歧义资产继续隔离，**禁止回退
  裸表名通配授权**；
- 调度补录：本批未执行 apply；若后续生产补录需回退，按责任人登记回退原 `user_id`
  并复核 `agent_run_log` 告警。

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_01_acceptance.py \
  app/tests/integration/test_p0_01_execution_wiring.py \
  app/tests/integration/test_p0_01_cross_entry_matrix.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/unit/test_p0_01_access_matrix.py \
  app/tests/unit/test_p0_01_object_scope_fixtures.py
```

期望：全部通过（当前 93 passed 的对应子集）。
