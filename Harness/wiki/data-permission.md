# 数据权限（数据源 → 表级访问控制）

**一句话**：在**执行层**（`execute_read_only`）按 `data_permission_grant`
（主体 → 数据源 → 表）做表级访问控制，源级开关 `data_source.table_acl_enabled`
控制灰度；L0 数据源可见性（`visible_roles`）同时在服务端强制。

- 设计 SSOT：[docs/superpowers/specs/2026-12-09-data-table-permission-design.md](../../docs/superpowers/specs/2026-12-09-data-table-permission-design.md)
- 发版记录：[2026-12-09-data-table-permission](../changes/2026-12-09-data-table-permission/summary.md)
- 迁移：`0201_data_permission_grant` + `0202_agent_schedule_user_id`

## 模型

### 主体三态（USER / ROLE / ORGANIZATION）

`data_permission_grant.subject_type ∈ {USER, ROLE, ORGANIZATION}`，
`subject_id` 是对应主体表的 PK（多态引用，无物理 FK，与 `permission_grant` 同惯例）。
三主体对同一 `(datasource_id, table_name)` 取**并集**：

```
有效授权 = USER(user_id)
         ∪ ROLE(user 的全部 role.id)
         ∪ ORGANIZATION(user 的全部 org.id)
```

⇒ **用户授权不会覆盖角色授权**：ROLE 授了表 A、USER 授了表 B，该用户 A、B 都可达。
UI 必须按主体分组展示授权矩阵，否则管理员会误判「覆盖」关系。

`admin`（DB 里 join 出来的角色码含 `admin`）⇒ `fullAccess=true` 旁路（与菜单权限一致）。
**不信任调用方传入的 `roles` 元组**——授权解析只认 DB 里 join 出来的角色。

### `table_name IS NULL` = 全表

- 一行 `table_name IS NULL` ⇒ 该主体在该数据源上**全表授权**；
- `tables=[]`（set-replace 空清单）⇒ **清空该作用域**，**不是**全表授权；
- PG 普通 UNIQUE 把 NULL 当互不相等 ⇒ 由部分唯一索引
  `uq_data_permission_scope_null`（`WHERE table_name IS NULL`）保证幂等。

表名存**归一后的裸名大写**（`MAIN_DATA.PORDER` / `porder` / `"PORDER"` → `PORDER`），
与 `schema_table_index` 同口径。

### 源级开关（灰度）

`data_source.table_acl_enabled`（0201，默认 **false**）：

- `false` ⇒ 只做 L0，不校验表（**与上线前完全一致**）；
- `true` ⇒ **fail-closed**：无授权行 = 无表权限；引用的表必须 ⊆ 有效授权集。

## 决策

### 为什么执行层是唯一边界

`schema` 注入过滤、召回过滤、Agent 工具过滤都只是**体验层**：它们减少「幻觉到禁表」
的噪音，但不能拦住 Agent / 确定性 SQL / 功能接口。唯一能覆盖全部 69 个
`execute_read_only` 调用点的地方，就是**适配器实现体首行**：

- `_SqlaAdapter.execute_read_only` / `_OracleAdapter.execute_read_only`
  → `_assertTableAccessPreflight` → `assertTablesAllowed`；
- 适配器**自持** `datasourceId`（守卫不信任调用方再传一遍）；
- 拒绝顺序：scope 缺失 ⇒ 503（**绝不推断为 system**）→ system 显式豁免 → user：
  L0 可见性 → 开关关闭 ⇒ 放行 → 开关开启 ⇒ 表 ⊆ 授权集；
- 元数据库读失败 / SQL 方言解析失败 ⇒ `TableAclUnavailable`（**503 fail-closed**）。

### 为什么用三主体并集（与菜单权限同构）

`permission_grant` 已有多态主体 + 合集语义；数据权限沿用同一套主体表，运维只需
理解一套授权模型。并集让「按组织批量授权 + 按角色细化 + 个别用户例外」自然成立，
而 set-replace 的作用域是 `(主体, 数据源)` 三元组 ⇒ 写用户授权不动角色授权。

### 为什么身份用 ContextVar

69 个执行点逐个加参数不现实、也易漏接（漏一个就是越权后门）。
`RequestScope` 由 HTTP 依赖 `getDataAccessScope` 在请求生命周期 set/reset，
作业入口显式 set；默认值是 `None`（fail-closed），不是 system。

## 边界与不做项

明确**不做**：

| 不做项 | 说明 |
|---|---|
| 行级过滤 | `row_filter` 非本期目标；授权粒度到表 |
| 列级脱敏 | 同上，不按列授权/脱敏 |
| 数据域 / 业务对象授权 | 授权维度是数据源 + 表，不是实体/域 |
| 文档知识库权限 | 文档走 `document_clearance`（另一套体系，互不影响） |
| 多进程即时撤销广播 | 进程内 TTL 60s；多进程最坏延迟 60s（设计接受，见下） |

也**不防**：应用层之外直连业务库（网络层职责）、`admin` 旁路、LLM 幻觉本身
（幻觉到禁表会被执行层拒绝，召回过滤只是减少噪音）。

## 误用禁止项

1. **不要在业务代码里绕过 `execute_read_only`。**
   任何直接 `session.execute(text(...))` 打业务库的路径都不经守卫；
   业务 SQL 一律走 `BusinessDbAdapter.execute_read_only`。
2. **不要用 `user=None` / 缺省 scope 绕过判定。**
   守卫的默认语义是「没有身份 ⇒ 503 fail-closed」；`scope_kind="system"`
   只能由内部代码**显式**设置，HTTP 请求一律 `user`。新增系统调用点必须进
   豁免清单并被单测钉住。
3. **不要把 `roles` 元组当授权依据。**
   `assertTablesAllowed` 的 `role_codes` 只用于 L0 `visible_roles` 与日志；
   表级授权始终由 `resolveEffective` **从 DB 重新 join** 角色/组织。
   信任调用方传入的角色元组等于信任一份可伪造的输入。
4. **不要在 Agent 元数据库路径上做业务查询。**
   `dispatch_tool_call` 的元数据库边界只允许平台自有表，且**拒绝含凭据的表**
   （`users` / `data_source` / `llm_config` / `embedding_provider` / …）和
   含用户内容/授权配置的表（`session_message` / `audit_log` /
   `data_permission_grant`）。业务数据一律走业务库 adapter（那里才有执行层守卫）。
   注意：该边界只约束 **API 面**；生产活路径 `execute_sql` 已被
   `_dispatchSingleTool` 改走业务 adapter，边界由执行层守卫承担。

## 已知限制

- **调度作业需要 `agent_schedule.user_id`（0202）。**
  身份不可还原（NULL / 用户被删 / 未启用）⇒ **跳过本次执行并落失败痕迹**，
  不回落 system；编排 runner 遇到同样情况 ⇒ **暂停**（`IDENTITY_UNRESTORABLE`），
  等操作员以合法身份恢复。存量调度在 0202 回填时解析不到启用用户 ⇒ 首次执行被跳过。
- **归一化抹掉 schema / owner。**
  授权与 SQL 抽取都取裸表名；同名表跨 schema 时无法区分（Oracle 场景可接受，
  多 schema 同名表需另行设计）。
- **`scope.datasource_id` 未贯通 ⇒ 执行层「作用域/执行源一致性」交叉校验当前是惰性的。**
  HTTP 依赖固定 `datasource_id=None`，适配器自持 id；守卫里的一致性分支已实现，
  但没有入口填充 `scope.datasource_id`（follow-up）。
- **多进程撤销延迟 ≤ 60s。**
  写路径 `commitGrantWrite` 会 `clearCache()`（单进程**立即**生效）；
  多进程不广播，最坏 60s 后 TTL 过期生效。敏感即时撤销需 Redis pub/sub（挂账）。
- **召回层过滤 fail-open。**
  `applyTableAclRecallFilter` 三态披露（`no_datasource` / `acl_disabled` /
  `acl_unavailable`）；它**不是**安全边界——取不到授权集时跳过过滤但必须披露，
  越权执行仍由执行层拒绝。⚠️ 名称本身是信息：此时无权对象的 `source_table`
  **可能**进候选类（V1.4 D01 已固化「必须披露」+「执行层仍拒绝」两条断言；
  口径改动属 D03 / D04）。
- **三主体并集只留结果、不留来源（V1.4 D01 已补）。**
  `EffectiveAssetAccess.grantSources` 记录「哪个资产键由哪些主体类型兑现」
  （`USER` / `ROLE` / `ORGANIZATION` 的并集）；**只记真正生效的来源**
  （行谓词绑不上的授权行被 fail-closed 跳过 ⇒ 不记）。admin 旁路**不**进来源
  （它不来自任何授权行）。
- **组织授权对全体成员生效。**
  `ORGANIZATION` 主体授权对该组织的**全体**成员生效 ⇒ 组织内**无法**再按角色
  区分 ⇒ 测「完全无授权」对照时，该主体**不能**放进有授权的组织。
- **角色码全局唯一。**
  `roles.code` 全局唯一 + 角色授权按 `role_id` 生效 ⇒ 同一个角色码被两个组织
  共用时，**一个组织的授权会落到另一个组织的成员身上** ⇒ 跨组织隔离的夹具必须
  角色码按组织分叉。

## 相关条目

- [[data-model]]（`data_source` / `data_permission_grant` 表结构）
- [[architecture]]（后端分层与执行漏斗）
- [[agent-runtime]]（Agent 工具层身份贯通）
- [[nl2sql-engine]]（NL2SQL 执行链）
- [[operations-runbook]]（发版 / 回滚）
