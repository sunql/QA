# P0-01 统一数据权限 — 设计

## 1. 接口与调用者

### 新增模块

| 模块 | 职责 |
|---|---|
| `app/services/data_asset_key.py` | 结构化资产键（datasource / database / owner / objectType / name）；规范串 `v1:类型:库:owner:对象名`（百分号编码）；引用侧按方言折叠，加引号原样保留。**纯函数，不 import `app.*`**（除本模块自身）。 |
| `app/services/data_asset_catalog.py` | `schema_cache` → 资产目录；按 owner 消歧；空目录 ⇒ 无权威目录；视图依赖展开。 |
| `app/services/data_permission_contract.py` | **冻结契约**：`AccessRequest` / `PermissionDecision` / `RowPredicate` / `ColumnMask` / `SubjectRef` / `computePolicyVersion`。 |
| `app/services/data_permission_asset_service.py` | 结构化授权读面（三主体并集，口径与旧读面一致）+ 行谓词/允许列/脱敏解析（列名白名单，拒绝自由 SQL）。 |
| `app/services/data_permission_resolver.py` | SQL 引用 → 资产键 → 有效授权 → 判定；计划源≠执行源拒绝；歧义引用拒绝；视图递归展开基表。 |
| `app/services/data_query_rewrite.py` | （T06）行谓词注入、`*` / `t.*` 按允许列展开、WHERE/ORDER/GROUP/HAVING/JOIN ON 列检查、结果层脱敏列计算。**已接入执行漏斗**。 |
| `app/infrastructure/request_scope.py`（改） | 扩展 `role_ids` / `organization_ids` / `application` / `username` / `trace_id`。 |
| `app/services/data_access_guard.py`（改） | 按 `data_source.table_acl_asset_mode` 二选一：`legacy`（默认，存量行为不变）/ `asset`（结构化口径）；返回 `AuthorizedQuery`（最终 SQL + 脱敏列）。 |
| `app/dependencies.py`（改） | HTTP 依赖服务端填充主体主键、入口面、用户名、trace。 |

### 调用者

- `business_db_pool` 两个 `execute_read_only` 实现体首行调用 `assertTablesAllowed`，执行其返回的
  `AuthorizedQuery.sql`，并对结果行应用 `maskedColumns`（T06 接线）。
- `agent_scheduler_service.runSchedule` / `agent_orchestration_runner._installRunScope` 设置
  `RequestScope`（`user_id` + `role_codes` + **`username`** + `application`）。
- 迁移 CLI：`scripts/p0_01_asset_key_backfill.py`、`scripts/p0_01_schedule_identity_audit.py`。

## 2. 数据变更（迁移 0206）

纯新增，可逆：

1. `data_source.table_acl_asset_mode VARCHAR(16) NOT NULL DEFAULT 'legacy'`
   —— 按源灰度开关；`legacy` = 存量裸名口径，`asset` = 结构化口径。
2. `data_permission_asset_grant`：主体 × 数据源 × 资产键；`asset_key IS NULL` = 全表授权；
   行/列/脱敏策略随授权落库；两个部分唯一索引（NULL / 非 NULL）。
3. `data_permission_asset_claim`：待认领台账（`zero_match` / `multi_match` / `pending`），
   **不写授权表 ⇒ 新口径下不放行**（歧义不扩权）。

旧表 `data_permission_grant` **不动**。数据回填不在迁移里，由可重跑 CLI 完成（默认 dry-run）。

## 3. 兼容策略

- **默认零回归**：`table_acl_asset_mode` 默认 `legacy`，`data_access_guard` 走旧裸名口径，存量行为逐字不变。
- **迁移期并存**：asset 授权表与 legacy 授权表并存；按源切换口径。
- **回滚**：把被灰度源的 `table_acl_asset_mode` 改回 `legacy` 即恢复；授权数据无需回滚（旧表仍在）。
- **失败闭锁**：目录缺失 / 元数据库读失败 / SQL 解析失败 ⇒ `TableAclUnavailable`（503），不静默放行。
- **不回落管理员**：主体不可解析（`userId IS NULL`）⇒ 按无授权处理；admin 旁路只在角色 code 确为 admin 时生效。

## 4. 上线顺序（与 T08 一致）

1. 迁移 0206（纯结构，可先于代码部署，幂等 ADD COLUMN）。
2. 在测试源跑 `p0_01_asset_key_backfill.py dry-run` → `shadow`，逐项解释新旧差异。
3. `apply` 写入唯一匹配授权，零/多匹配落待认领（不放行）。
4. 只把**一个测试数据源**切到 `asset`，确认其它源（`legacy`）行为不变。
5. 存量调度执行身份核对（`p0_01_schedule_identity_audit.py`）；**未确认身份数必须为 0** 才放行启用任务。
6. 逐步扩大灰度；任何异常按 `rollback.md` 切回 `legacy`。

## 5. 影响边界

- 执行层安全边界仍是 `assertTablesAllowed` 一处；本包没有新增绕过入口。
- `legacy` 口径 / `table_acl_enabled=false` / `system` 作用域下新代码**不解析、不改写** ⇒ 对存量零影响。
- `asset` 口径只影响被显式切换的数据源。
- 行/列/脱敏策略的**执行层落地**（T06）已接入：守卫返回最终 SQL，适配器执行并脱敏结果。

## 6. 与 P0-07 的交接（策略版本与缓存接口）

> 任务书要求「与 P0-07 共用策略版本及缓存接口」。本节是 **P0-07 的输入**。

### 6.1 版本号在哪

- 结果字段：`PermissionDecision.policyVersion`（`app/services/data_permission_contract.py:186`）。
- 计算函数：`computePolicyVersion(...)`（同文件 `:194`）。
- 契约版本：`CONTRACT_VERSION = "p0-01/v1"`（同文件 `:49`）；**形状变更必须升版**，P0-07 的缓存键须含此值。
- 计算时机：`data_permission_resolver.resolveAssetDecision` 的两条出口
  —— 全表授权 `:139`、正常放行 `:210`。
- 计算口径：`SHA-256(JSON{contract, datasourceId, sorted(assets), sorted(policyFingerprints)})[:16]`。
  `policyFingerprints` 来自 `_policyFingerprints`（行谓词/允许列/脱敏规则），见 `data_permission_resolver.py`。
- **版本只依赖判定输入**（数据源 + 资产 + 策略），不含时间戳 ⇒ 同一批数据在同一进程内稳定。
- **T06 执行层接线未改变版本口径**：行/列/脱敏策略在 `_policyFingerprints` 中已纳入；
  本批只是把它们真正施加到 SQL/结果上，`CONTRACT_VERSION` 无需升版（决策形状未变）。
  另修正 `PermissionDecision.maskedColumns` 的**取值形状**：统一下发列名 `frozenset[str]`
  （与契约注解一致），P0-07 缓存键若使用该字段需按列名集合处理。

### 6.2 原子递增点（当前**未实现**）

- 当前**没有**持久化版本计数器，也没有原子递增；版本是纯函数重算。
- 授权写入路径（`data_permission_grant_service` 的增删改、资产授权 API、回填 CLI `apply`、
  待认领认领动作）**都不会**递增版本或广播失效。
- P0-07 需要新增：按 `datasource_id` 的版本行（如 `data_permission_policy_version`），
  在**每个** grant 写入事务内 `UPDATE ... SET version = version + 1 RETURNING version`（原子）；
  或等价的事务内失效事件。**不要**用「读时重算 + 缓存」替代递增，否则无法保证撤销及时。

### 6.3 失效范围

- 版本键应至少含 `datasourceId`：版本计算已含 `datasourceId` + 资产 + 策略 ⇒ **跨源相互独立**。
- 撤销/新增一条授权只应失效该数据源（可再细到资产键，但契约当前按源聚合）。
- 角色/组织成员变更（`user_roles` / `user_organizations`）也改变有效授权 ⇒ 属于失效触发源；
  当前未纳入版本计算（版本只覆盖资产与策略），P0-07 需一并考虑。

### 6.4 通知契约（当前**未实现**）

- `AccessRequest.expectedPolicyVersion` 字段已存在（`contract.py:125`），但**全仓无任何读取/比较**
  （`grep expectedPolicyVersion` 只命中定义）。P0-07 必须实现：
  调用方携带自己认为的版本；不匹配 ⇒ 刷新缓存或重取判定（返回可重试信号），
  不得用旧版本的结果继续执行。
- 跨进程传播、PG `LISTEN/NOTIFY`、撤销广播：**均未实现**。
  本包只保证「同一进程、同一批数据 ⇒ 同一版本」。

### 6.5 P0-07 还必须知道的现状

- **定时任务 / 编排 run 作用域**已补 `username`（`agent_scheduler_service.runSchedule`、
  `agent_orchestration_runner._installRunScope`），`source=SELF` 行谓词按发起人用户名绑定。
  仍不带 `role_ids` / `organization_ids`：结构化读面按 `user_id` 从 DB 重新 join 角色/组织，
  角色/组织授权仍生效；若未来改为信任作用域字段，需一并补齐。缺 `username` 时授权行
  fail-closed（拒绝该资产），不会退化成全表读。
- **策略生效范围**：行谓词/允许列/脱敏在 `asset` 口径的 `execute_read_only` 内生效；
  `PermissionDecision.policyVersion` 已把这些策略纳入指纹。
- **跨进程缓存**不存在；P0-07 引入缓存时必须把 `CONTRACT_VERSION` + `policyVersion` 一起做键。
