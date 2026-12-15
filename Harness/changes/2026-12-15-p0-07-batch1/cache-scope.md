# P0-07 缓存与版本粒度清单（T02）

> 原则：**单调版本（`permission_policy_version.version`）只负责「缓存是否失效」**；
> **策略指纹（`PermissionDecision.policyVersion`，SHA-256 前 16 hex）负责「这次判定
> 依赖的输入是什么」**（随消息 / 证据落库、供历史回放对比）。两者不可互相替代。

## 1. 缓存 / 状态清单

| 状态/缓存 | 位置 | Key / 维度 | 失效条件 | 退出清理 |
|---|---|---|---|---|
| 表级授权解析缓存 | `data_permission_service.DataPermissionService._cache` | `(user_id, datasource_id)`；entry 绑定 `policyVersion` + TTL `DEFAULT_CACHE_TTL_SECONDS=2.0s` | ① 版本变化（监听/轮询 `applyVersion` → `clearRegisteredCaches`）；② 本进程授权写 `commitGrantWrite` 清本地缓存；③ 监听不健康（`isHealthy=False`）⇒ 每次读权威版本，**不信任未验证缓存**；④ TTL 到期兜底；⑤ 执行边界 `authoritative=True` 完全绕过缓存 | 进程内字典，重启消失；`clearCache()` 供测试/写路径清理 |
| 待到货同日结果缓存 | `pending_delivery_query._PENDING_RESULT_CACHE` | `datasourceId + policyVersion + identity(用户/角色/组织/用户名) + 全部过滤参数 + limit + 当天日期 + 绑定签名` | ① `identity` 变化 ⇒ key 必不同（X02：不跨用户复用）；② `policyVersion` 变化 ⇒ 旧 key 不可达；③ 监听版本变化时经 `_clearDataPermissionCache` 顺带清空（已加载模块时）；④ 跨自然日 key 自动换日；⑤ 无 `session`/拿不到权威版本 ⇒ 不读不写缓存（fail-closed） | 进程内字典，重启消失；`clearPendingResultCache()` / 测试清理 |
| 敏感对象判定指纹（非缓存） | `data_permission_contract.computePolicyVersion` | `contract + datasourceId + allowedAssets + policies` 的 SHA-256 | 不失效（纯函数）；随判定结果写入 P1-03 依赖快照并在回放/交付时与当前指纹比对 | 落库字段（`session_message.policy_fingerprint` 等），无进程缓存 |
| 历史可见性请求级缓存 | `history_visibility.VisibilityCaches`（catalog/assetAccess/legacyAccess/fingerprint） | 单次请求内共享（catalogCache by ds、assetAccess by (user,ds)、fingerprint by (ds, sql)） | 请求结束即丢弃；不跨请求、不跨身份 | 无全局状态 |
| 已生成未领取交付物台账 | `sensitive_access_gate.SensitiveArtifactRegistry` | `artifactKey → artifact(userId, datasourceId, policyVersion, requiredTables/Assets)` | 领取 `claim` 前调用 `assertSensitiveAccessCurrent` 做权威复核（版本 + 授权集/资产）；失败不复用旧记录；撤权 ⇒ `TableAccessDenied` | 进程内；重启丢失（保守：旧交付物不再可领取）；`clear()` 测试用 |
| 权限版本监听状态 | `permission_cache_monitor.PermissionCacheMonitor` | `_knownVersion`、`_healthy`、`_listening` | 断线：立即 `_healthy=False` + `clearRegisteredCaches()`；重连：先订阅再读权威；1s 周期权威核对；`applyVersion` 仅接受更大版本（旧通知不回退） | lifespan `stop()` 取消轮询、断开 LISTEN；不持久化 |

## 2. 失效注册与退出清理

- `permission_cache_monitor._cacheInvalidators` 是唯一注册表；`getPermissionCacheMonitor()`
  首次创建时注册 `_clearDataPermissionCache`（幂等），该回调**同时清空**
  `DataPermissionService._cache` 与已加载的 `pending_delivery_query._PENDING_RESULT_CACHE`。
- `PermissionCacheMonitor.__init__` 不自动启动；应用 lifespan 启动/停止（`main.py`）。
  退出 `stop()` 后 `_healthy=False`；任何后续 `resolveEffective` 都走权威版本读取，不会
  使用未验证缓存。
- 没有持久化缓存、没有跨进程共享内存缓存；跨进程失效只通过 PG `LISTEN/NOTIFY` +
  1s 权威轮询。

## 3. 关键约束复核

- **版本粒度**：统一单调版本 `global` + 按数据源 `datasource:<id>`（取 max）；任一授权
  写入口在**同一事务**内 `bumpPolicyVersion`，提交后通知；回滚不推进版本（C01）。
- **不使用单调版本代替策略指纹**：`PermissionDecision.policyVersion` 仍由
  `computePolicyVersion(datasourceId, assets, policies)` 计算；单调版本只用于缓存
  失效与传播时序。若错误地用单调版本充当指纹，旧消息在版本碰巧相等时会误判“未收窄”。
- **缓存竞争**：读取先取版本（`_currentPolicyVersion`）→ 再读授权 → 写缓存时绑定该
  版本；撤权后版本推进，即使旧响应晚到写入也是旧版本 key，不会命中（X01）。
- **身份维度**：业务结果缓存 key 必须含身份指纹（X02）；仅有 policyVersion + 过滤参数
  在两人共用同一数据源/同日/同筛选时会跨用户复用（本批修复）。
