# D05 · P0-07 缓存恢复专项（cache-recovery.md）→ D07

> 专项交付物之一（任务书 §6：timeline.csv、cache-recovery.md → D07）。
> 口径：生产者为 **D05 · P0-07**；消费者 **D07 · P0-09 跨线联合验收 G1**。
> 本文件只描述**本轮实测**（隔离库 + 同机双进程）；生产数字 = **unknown**。

---

## 1. 缓存与状态清单（本轮复核）

| 状态 / 缓存 | 位置 | Key 维度 | 失效条件 | 失效后行为 |
|---|---|---|---|---|
| 表级授权解析缓存 | `data_permission_service.DataPermissionService._cache` | `(user_id, datasource_id)`；条目绑定 `policyVersion` + TTL 2.0s | ① 版本变化（LISTEN 通知 / 1s 权威核对 → `clearRegisteredCaches`）② 本进程授权写（`commitGrantWrite`）③ 监听不健康 ④ TTL 到期 | 监听不健康时**每次读权威版本**，不信任未验证缓存 |
| 待到货业务结果缓存 | `pending_delivery_query._PENDING_RESULT_CACHE` | `ds + policyVersion + identity(user/roles/orgs/username) + 全部过滤参数 + limit + 当天日期 + 绑定签名` | ① 身份变化（key 必不同，X02）② `policyVersion` 变化 ③ 监听版本变化时经默认失效回调顺带清空 ④ 跨自然日 | 版本或身份变化 ⇒ cache miss ⇒ 按当前授权重查 |
| 权限版本监听状态 | `permission_cache_monitor.PermissionCacheMonitor` | `_knownVersion` / `_healthy` / `_listening` | 断线 ⇒ 立即 `_healthy=False` + 清空已注册缓存；重连 ⇒ **先订阅再同步** | `_healthy=False` ⇒ 调用方改走权威读 |
| 已生成未领取交付物台账 | `sensitive_access_gate.SensitiveArtifactRegistry` | `artifactKey → (userId, datasourceId, policyVersion, requiredTables/Assets)` | 领取前 `assertSensitiveAccessCurrent` 权威复核 | 复核失败 ⇒ `TableAccessDenied`，**不**标记已领取 |

**两个版本别混用**（沿用 V1.2 结论，本轮复核未变）：

- **单调版本** `permission_policy_version.version` ⇒ 只回答「缓存里的值是否过期」；
- **策略指纹** `data_permission_contract.computePolicyVersion` ⇒ 回答「这次判定依赖的输入是什么」
  （随消息 / 证据落库，供历史回放比对）。

## 2. 撤权后的失效链（本轮实测）

```
A 事务内 bumpPolicyVersion（+1）+ 事务性 pg_notify
   └─ 提交 ⇒ 广播（回滚 ⇒ 不推进、不广播）
        ├─ B 的 LISTEN 回调 → applyVersion(更大才接受) → clearRegisteredCaches
        └─ B 的 1s 周期权威核对（兜住丢通知 / 掉线）→ applyVersion → clearRegisteredCaches
             └─ 缓存 miss ⇒ 按当前授权重读 ⇒ 撤权生效
```

实测传播时延（提交回执 → 首次稳定拒绝，3 场景 × 30 样本，阈值 ≤5000ms）：

| 场景 | max | P95 | mean | 超时 | 异常 |
|---|---:|---:|---:|---:|---:|
| LISTEN 在线 | 341.08 ms | 319.62 ms | 317.40 ms | 0 | 0 |
| 丢通知（无 LISTEN，1s 巡检） | 1028.25 ms | 1027.48 ms | 978.80 ms | 0 | 0 |
| 撤权前断 LISTEN（掉线即不健康） | 350.93 ms | 336.68 ms | 329.68 ms | 0 | 0 |

逐样本：`timeline.csv`（90 行，含 `requestId` / A-PID / B-PID / 版本 / 时延 / 异常标记）。

## 3. 四类「恢复」场景的实测结论

| 场景 | 注入方式 | 实测结论 |
|---|---|---|
| **断开监听** | `monitor.dropListener()` | 立即 `_healthy=False` + 清空已注册缓存；此后每次读权威版本 ⇒ 撤权后**立即**拒绝，无 5s/60s 宽限 |
| **乱序（旧序号）通知** | 经真实 PG `NOTIFY` 注入 `version = 已知版本 - 1` | 监听端**不回退**、不覆盖新值（`applyVersion` 只接受更大版本）；撤权状态保持 |
| **旧值慢读回填** | 读取挂起 → 窗口内撤权 → 旧许可晚到 | 旧许可**确实**被写回缓存，但条目挂在**旧版本**下（版本先于数据读取）⇒ 后续读取按新版本 miss ⇒ **旧值不能重新成为有效决定** |
| **无缓存恢复** | 丢弃监听器单例 + 清缓存 | 每次读权威 ⇒ 撤权立即生效 |
| **权威源不可用** | `readVersion` 抛错 | 敏感复核抛 `TableAclUnavailable`（**503 受控拒绝**）⇒ **不使用过期允许值** |

## 4. 「窗口内撤权」的实际行为结论（本轮核心问题）

> 问题：撤权发生在**生成之后、交付之前**时，旧字节 / 旧结果是否仍被交付？

| 交付形态 | 窗口内撤权后的实际行为 | 证据 |
|---|---|---|
| PDF 导出（生成后 → 交付前） | **不交付**。HTTP **403** `TABLE_ACCESS_DENIED`；响应体**不含** `%PDF`（旧字节 0 字节） | `test_d05_03d_export_in_window_revocation_blocks_byte_delivery` |
| 业务查询执行 | **不执行**。`TableAccessDenied`（403），SQL 未落业务库 | `test_d05_03a_…` |
| 流式分段（第二段起） | **不放行**。第二段的入口复核抛 `TableAccessDenied` | `test_d05_03b_…` |
| 证据 / 交付物下载（领取） | **领取失败**，且 `consumed=False`（不能被后续请求捡走） | `test_d05_03c_…` |
| Agent / 多步每一步 | 步骤 `status=error`（`TableAccessDenied`） | `test_d05_03e_…` |
| 缓存 | 版本推进 ⇒ 缓存立即失效；旧值回填也**不可能**被登记到新版本下 | `test_d05_02_…` |
| 跨进程可见性 | **可见**：PG `NOTIFY` + 1s 权威核对 ⇒ 最慢 1028.25 ms（≤5000ms 阈值） | `timeline.csv` |

**已发送的内容不可撤回**（既有设计边界，本轮未改）：若某帧数据在撤权**之前**就已
发给客户端，则无法追回；本包保证的是「撤权之后的后续交付」一律被拒。

## 5. 交 D07 的清单

| 项 | 内容 | 位置 |
|---|---|---|
| 逐样本时延 | 3 场景 × 30 样本，含请求编号与双 PID | `timeline.csv` |
| 时延汇总 | max / P95 / mean / 超时 / 异常 | `evidence/propagation-summary.json` |
| 缓存与失效清单 | 4 类缓存的 key 维度与失效条件 | 本文件 §1 |
| 失效链与四类恢复结论 | 断监听 / 乱序通知 / 慢读回填 / 无缓存 / 权威不可用 | 本文件 §2–§3 |
| 窗口内撤权结论 | 旧字节 0 交付、旧结果不放行、缓存失效、跨进程可见 | 本文件 §4 |
| 回退演练 | 停用决策缓存 ⇒ 权威复核；不确定 ⇒ 拒绝 | `rollback.md` §1（`test_d05_05_…`） |

**D07 侧建议核对项**：① 用同一候选 SHA 重跑 `test_p0_07_v13_d05.py`（9 条）；
② PDF 跨线联验时复用 `p007_barrier_fixture.py` 的 `revokeSubjectGrants` /
`assertArtifactClaimBlocked`，不要另建夹具；③ 生产观测项按 **unknown** 记，
不要用本文件的同机数字代填。

## 6. 生产观测（本轮 = unknown）

| 指标 | 本轮值 | 生产值 |
|---|---|---|
| 传播时延 max / P95 / mean | 341.08 / 319.62 / 317.40 ms（LISTEN 在线） | **unknown** |
| 丢通知时延 max | 1028.25 ms | **unknown** |
| 监听健康率 | 未采集（本轮为测试库、测试进程） | **unknown** |
| 多副本扇出 / 容器编排下的失效传播 | 未测（本机单实例） | **unknown** |

未部署生产 ⇒ 生产数字**不写 0**，按 unknown 单列。
