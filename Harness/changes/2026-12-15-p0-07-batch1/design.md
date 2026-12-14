# P0-07 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动清单

| 文件 | 改动 | 对应 |
|---|---|---|
| `backend/app/services/pending_delivery_query.py` | 新增 `_cacheIdentity(ctx)`（读取当前 `RequestScope`：user_id/username/roles/orgs；无作用域用 `ctx.actor`/system 兜底）；`_pendingCacheKey` 增加 `identity` 段；`_loadPendingDeliveryData` / `pendingDeliveryHandler` 透传 identity；新增 `clearPendingResultCache()` | X02 / T02 / T04 |
| `backend/app/services/permission_cache_monitor.py` | 默认失效回调 `_clearDataPermissionCache` 同时清理已加载的 `pending_delivery_query` 结果缓存（`sys.modules` 检测，避免 import 环） | T02 / T04 |
| `backend/app/tests/integration/test_p0_07_acceptance.py` | 新增 X01（慢读中途撤权，旧响应晚到不可命中）、X02（跨身份 cache miss / 同身份命中） | X01 / X02 |
| `backend/app/tests/integration/p007_barrier_fixture.py`（新） | 可复用撤权屏障测试夹具（`revokeSubjectGrants` / `assertSensitiveCheckBlocked` / `assertArtifactClaimBlocked`），交 P0-09 消费 | T05/T07 交接 |

无迁移、无数据写入、无接口契约变化。

## 2. X02 设计（为什么必须改 key）

- 业务结果缓存是**进程级**字典；原 key 不含身份 ⇒ 用户 A 在同数据源/同筛选/同日/同
  policyVersion 下预热后，用户 B 请求会直接命中 A 的结果，即使二者行谓词不同（SELF）
  或授权表不同。`policyVersion` 是**数据源级**单调版本（任何授权写都会 bump），
  同一版本下不同用户仍可看到不同行/列。
- 修法：identity 取当前 `RequestScope` 的 `(scope_kind, user_id, username, role_codes,
  organization_ids)`（无 scope 时 `ctx.actor` 兜底），JSON 排序后入 key。这样：
  - 同身份同日同筛选 ⇒ 仍命中（保留性能语义）；
  - 身份/角色/组织/用户名变化 ⇒ key 必然不同（即使版本未变）；
  - 撤权 ⇒ policyVersion 变化，旧 key 亦不可达；且版本通知回调会清空已加载缓存。
- **不拿单调版本代替策略指纹**：单调版本只用于缓存失效；`PermissionDecision.policyVersion`
  仍由 `computePolicyVersion(datasourceId, assets, policies)` 计算（供 P1-03 快照/历史回放）。

## 3. 兼容性 / 边界

- 同进程内 `currentScope()` 为 ContextVar：HTTP 请求由 `getDataAccessScope` 设置；
  工具执行沿用调用方作用域；单测默认 system 作用域（同一身份，缓存行为不变）。
- 已有 `test_pending_delivery_same_day_cache` 同身份重复调用仍命中；不同参数仍重查。
- 缓存失效注册：`permission_cache_monitor._cacheInvalidators` 仍只有
  `_clearDataPermissionCache` 一个回调（幂等），现在同时清两类缓存（模块已加载时）。
- `p007_barrier_fixture.py` 只是测试辅助，不引入生产依赖；P0-09 可复用而不重复实现导出。
