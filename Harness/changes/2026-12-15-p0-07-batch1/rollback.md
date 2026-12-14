# P0-07 V1.2 回退方案

## 触发条件

1. 业务结果缓存身份隔离改动导致同身份缓存异常（如意外 miss 导致查询放大）；
2. 版本监听/缓存机制异常（沿用 phase-a 回退：停用可疑缓存并走权威复核，权威不可用时拒绝敏感操作，**不恢复 60 秒窗口**）。

## 代码回退

本批无迁移、无数据写入；回退文件：

```
backend/app/services/pending_delivery_query.py
backend/app/services/permission_cache_monitor.py
backend/app/tests/integration/test_p0_07_acceptance.py
backend/app/tests/integration/p007_barrier_fixture.py（新增，可保留）
```

⚠️ 回退 `pending_delivery_query.py` 的 identity 段会**重新引入 X02 跨用户结果缓存泄露**；
仅作为紧急性能故障的临时措施，并应立即登记安全风险，不要长期保留。

## 数据/缓存回退

- 所有缓存均为进程内状态：重启进程即可清空（`DataPermissionService._cache`、
  `_PENDING_RESULT_CACHE`、`SensitiveArtifactRegistry`、monitor 版本状态）。
- 不涉及数据库回滚；版本表 `permission_policy_version` 保留（单调不回退）。
- 若监听不健康：`resolveEffective` 自动走权威读；敏感操作在权威不可用时 503 拒绝。

## 回退后复验

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_table_acl_end_to_end.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/unit/test_pending_delivery_contract.py
```

期望：全部通过（当前 64/16 组合全绿）；回退 X02 改动后 `test_x02_...` 预期失败（已知风险）。
