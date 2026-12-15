# P0-07 交付时间线与故障样本（T05/T07/T08）

环境：真实 PG（`qa_metadata_test` @ localhost:5433）+ 独立进程 worker；全部时间以
`CLOCK_MONOTONIC` 计。复跑入口：`app/tests/integration/test_p0_07_acceptance.py`。

## 1. 敏感操作复核屏障（T05/T07）

| 入口 / 交付点 | 复核调用（服务端权威） | 撤权后行为 | 证据节点 |
|---|---|---|---|
| 业务查询执行前 | `data_access_guard.assertTablesAllowed` → `authoritative=True` 读授权行（不经 2s 缓存） | 403 `TABLE_ACCESS_DENIED`，底层查询调用 0 | `test_t05_t07_long_task_barriers_stop_after_revocation` |
| 流式后续帧 / 多步下一步 | `chat_stream_query` 每轮发送前复核 + `assertAuthorityAvailable` | 已发帧不可撤回，后续帧/第二步拒绝 | 同上（第二工具调用=0） |
| 调度触发 | `AgentSchedulerService.runSchedule` 启动前 `assertAuthorityAvailable` + 用户作用域 | 无身份/失权 ⇒ 跳过 + error 日志 | `test_agent_scheduler_identity.py`、`test_c05_...` |
| 导出 PDF 生成后交付前 | `SensitiveArtifactRegistry.claim` → `assertSensitiveAccessCurrent`（版本 + 授权集/资产） | `TableAccessDenied`；**无字节交付** | `test_c06_export_download_fails_after_revocation`、`test_t05_t07_...` |
| 历史引用 / 历史回放前 | `revalidateSessionDataAccess` / `isolateUnverifiableHistory` | 403 或该条回答隔离 | `test_p0_08_c05.py`、`test_p0_09_t01_asset_key_gate.py` |
| 待到货结果缓存读取 | key 含 `policyVersion + identity`（X02 已修） | 版本或身份变化 ⇒ cache miss ⇒ 重新按当前授权查询 | `test_x02_same_filter_different_identity_never_reuses_cache` |

### 交付时间线（实测）

1. **撤权前**：初次查询交付数 = 1（唯一一次允许交付）。
2. **撤权提交**：A 事务提交回执时刻记为 T0（版本 +1，`pg_notify` 提交后广播）。
3. **撤权后**：
   - 查询交付前复核 ⇒ `TableAccessDenied`；
   - Agent 第二步 ⇒ 调用数 0；
   - 已生成未领取 artifact `claim` ⇒ `TableAccessDenied`；
   - 历史回放复核 ⇒ `TableAccessDenied`；
   - 即使全新 service 实例（空缓存）也不恢复旧授权（不重用历史允许）。
4. **重新授权**：下一次请求按当前版本重算通过（不是永久锁死）。

## 2. 传播延迟（T06，每组 30 样本，判据 ≤ 5000ms）

| 场景 | 样本 | 超时 | 错误 | max | P95 | mean | 证据 |
|---|---:|---:|---:|---:|---:|---:|---|
| 正常（LISTEN 在线） | 30 | 0 | 0 | 320.52 ms | 320.23 ms | 315.16 ms | `propagation.csv`、`evidence/propagation-summary.json` |
| 丢通知（无 LISTEN，1s 巡检） | 30 | 0 | 0 | 1037.60 ms | 1034.29 ms | 976.84 ms | 同上 |
| 重连（撤权前断 LISTEN，立即不健康） | 30 | 0 | 0 | 402.96 ms | 337.83 ms | 331.86 ms | 同上 |

口径：起点 = A 撤权事务提交成功回执单调时钟；B 每 100ms 调 `resolveEffective`，连续 3 次
稳定拒绝才记完成；A/B 为不同 PID 子进程（`Worker`），共享同一权威 PG。错误拒绝不计成功
传播；缺样本/超时标记为待复验（本次 0）。

## 3. 故障样本与无缓存回退（T08）

| 场景 | 触发 | 观测 | 结果 |
|---|---|---|---|
| 监听不健康 | `resetPermissionCacheMonitor()` / 监听关闭 | `resolveEffective` 每次读权威版本 → 授权行 | 撤权后立即拒绝；`DEFAULT_CACHE_TTL_SECONDS=2.0 (<5s)`；无 60s 窗口 |
| 权威库不可用 | monkeypatch `readVersion` 抛错 | 敏感复核 `assertSensitiveAccessCurrent` | 抛 `TableAclUnavailable`（受控 503），不使用过期允许值（C05） |
| 旧序号通知 | `applyVersion(99)` after 100 / 旧 NOTIFY | 版本不回退、授权不丢失 | `test_c04_stale_notification_never_regresses` |
| 读取中途撤权旧响应晚到 | 慢 `_loadEffective` 进行中撤权后释放旧结果 | 旧结果写缓存时携带旧版本；后续读取按新版本 miss 并重载 | 旧许可不可用（X01） |
| 同日同筛选身份变更 | 用户 A 预热结果缓存 → 用户 B 同参数请求 | key 含身份指纹 ⇒ miss，重新查询；同身份重复请求命中 | 无跨用户复用（X02） |
| 回滚 | A 事务内 bump 后 rollback | 版本保持原值，B 仍按原有效权限服务 | C01 |

## 4. 交 P0-09 的可复用撤权屏障夹具

`backend/app/tests/integration/p007_barrier_fixture.py`（测试辅助，不重复实现会话导出）：

- `revokeSubjectGrants(session, subjectType, subjectId, datasourceId)` —— 正式写路径撤权
  （提交、版本递增、缓存清理）；
- `assertSensitiveCheckBlocked(datasourceId, userId, requiredTables, requiredAssets)` ——
  撤权后敏感复核必须 `TableAccessDenied`；
- `assertArtifactClaimBlocked(session, artifactKey, userId, datasourceId, requiredTables, requiredAssets)`
  —— 已生成未领取交付物（如 PDF）撤权后领取必须失败。

P0-09 的 J05/X02/X03 类用例直接调用上述函数即可，不要复制导出实现或另建夹具。
