# P0-07 权限撤销与缓存 — 设计

## 1. 机制总览

```
授权写事务（A 进程）
  ├── set-replace / delete / 开关 / 角色成员 / 组织调动 / 用户停用 ...
  ├── bumpPolicyVersion(session)        ← 同一事务，INSERT..ON CONFLICT..RETURNING
  └── pg_notify('permission_policy_version', {version,datasources,reason})
        │  提交才投递；回滚 ⇒ 版本不推进、通知不广播（C01）
        ▼
监听进程（B）
  ├── 独立 asyncpg 连接 LISTEN（不占 SQLAlchemy 池）
  ├── applyVersion(v)：只接受 v > known（旧/重复通知忽略，C04）
  ├── 1s 周期权威核对：兜住丢通知/掉线（C03）
  ├── 掉线 ⇒ 立即 healthy=False + 清缓存（不信任未验证缓存）
  └── 重连 ⇒ 先订阅、再读权威版本
        ▼
缓存
  ├── data_permission_service：条目绑定 policyVersion；版本变即失效
  ├── monitor 不健康 ⇒ 每次读权威版本（T08 无缓存回退）
  └── 有待货业务结果缓存 key 追加 policyVersion（历史版本不可重用）
```

## 2. 接口与调用者

### 新增模块

| 模块 | 职责 | 调用者 |
|---|---|---|
| `app/services/policy_version_service.py` | `bumpPolicyVersion` / `readVersion` / `notifyPolicyVersion`（全事务内） | 授权写面、身份写面、数据源写面、回填脚本、监听器 |
| `app/services/permission_cache_monitor.py` | LISTEN + 1s 权威核对 + 健康状态 + 缓存失效回调 | `main.py` lifespan；`data_permission_service` |
| `app/services/sensitive_access_gate.py` | 敏感操作前权威复核；会话导出复核；已生成交付物领取闸 | 导出 API、调度启动、流式查询、P0-08 历史回放 |
| `alembic/versions/0207_permission_policy_version.py` | 版本表 + `global=0` 种子 | 部署 |

### 修改

| 文件 | 变更 |
|---|---|
| `data_permission_service.py` | `_CacheEntry` 绑定 `policyVersion`；新增 `authoritative=True`；TTL 60→2；权威读失败 ⇒ 503 |
| `data_access_guard.py` | legacy 执行边界改为 `authoritative=True`（**执行不享 5s 宽限**） |
| `data_permission_grant_service.py` | 三条写路径事务内 `bumpPolicyVersion`（set-replace / delete / 开关） |
| `identity_service.py` | 角色/组织 set-replace、用户停用/限制、删除用户推进版本 |
| `datasource_service.py` | `visible_roles` / `table_acl_asset_mode` / `is_active` 变更推进版本 |
| `pending_delivery_query.py` | 业务结果缓存 key 追加 `policyVersion` |
| `api/v1/session.py` | 导出前 `revalidateSessionDataAccess`（会话涉及的数据源逐个复核） |
| `agent_scheduler_service.py` | 调度启动前 `assertAuthorityAvailable()`（失败记 error 日志） |
| `chat_stream_query.py` | 流式查询发送受保护数据前做权威复核 |
| `main.py` | lifespan 启动监听器、关闭时停止（失败降级不阻塞启动） |
| `scripts/p0_01_asset_key_backfill.py` | 批量回填 apply 推进版本 |

## 3. T02 版本粒度：写入口 → 负责人 → 失效范围

本批采用**统一单调版本**（`scope_key='global'`），并冗余写按源版本行
（`datasource:<id>`，为分域优化预留；读侧取 max）。**任何变更都递增 global**，
因此失效范围 = 全进程缓存（正确优先；分域优化另行评审）。

| 写入口 | 位置 | 负责人 | 失效范围 |
|---|---|---|---|
| 表级授权 set-replace（USER/ROLE/ORG） | `data_permission_grant_service.replaceSubjectTableGrants` | 平台后端 | global + 该源 |
| 单条授权删除 | `data_permission_grant_service.deleteGrant` | 平台后端 | global + 该源 |
| 表级 ACL 开关 | `data_permission_grant_service.setTableAclEnabled` | 平台后端 | global + 该源 |
| 角色成员 set-replace | `identity_service.set_user_roles` | 平台后端 | global |
| 组织调动 set-replace | `identity_service.set_user_organizations` | 平台后端 | global |
| 用户停用 / 限制访问 | `identity_service.update_user` | 平台后端 | global |
| 用户删除 | `identity_service.delete_user` | 平台后端 | global |
| 数据源可见性 / 判权口径 / 启停 | `datasource_service.updateDatasource` | 平台后端 | global + 该源 |
| 批量资产回填 | `scripts/p0_01_asset_key_backfill.py::_applyPlan` | 数据治理 | global + 涉及源 |

**不新增第二套版本表**：与 P0-01 的契约版本（`CONTRACT_VERSION`）和指纹
（`computePolicyVersion`）共用结构；单调计数器只回答「顺序」。

## 4. 数据变更（迁移 0207）

```sql
permission_policy_version(
  scope_key VARCHAR(64) PRIMARY KEY,
  version BIGINT NOT NULL DEFAULT 0,
  updated_time TIMESTAMPTZ NOT NULL DEFAULT now()
)
INSERT global=0 ON CONFLICT DO NOTHING
```

- 纯新增、可逆：`downgrade` 删表；实测 `downgrade 0206 → upgrade head` 均 exit 0。
- 测试夹具 TRUNCATE 全表 ⇒ 种子丢失；运行时代码把「无行」视为 0，
  递增时 `INSERT .. ON CONFLICT` 自愈；`readVersion` 不假设行存在。

## 5. 兼容与上线顺序

1. 先应用迁移 0207（纯新增，可先于代码；种子幂等）。
2. 再发布后端代码：监听器启动；执行边界改权威读（更严格，不是放宽）。
3. 观察 `PERMISSION_VERSION_BUMP` / `PERMISSION_VERSION_APPLIED` 日志与
   `/health`；普通缓存失效延迟应 ≤ 5s。
4. 若监听器起不来：自动降级为「每次读权威版本」（正确性不降，延迟略增）。
5. 回滚见 `rollback.md`。

## 6. 影响边界

- **不放宽任何现有保护**：执行边界从「缓存 + 60s」改为「每次权威读」；
  `table_acl_enabled=false` / `system` 作用域行为不变。
- 不改 P0-01 契约语义、不改 P0-08 会话归属语义；只扩展版本与失效机制。
- 资产口径（`table_acl_asset_mode=asset`）执行期本就读授权表（无缓存）；
  敏感复核在该口径下按资产键复核。
- 已发送的流式内容不可撤回：边界是「发送前复核」；导出/文件下载每次重新复核。
- 生产回填、push、合并、发版不在本包范围。
