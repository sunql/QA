---
created: 2026-12-17
updated: 2026-12-17
sources:
  - backend/app/api/v1/auth.py
  - backend/app/api/v1/users.py
  - backend/app/api/v1/roles.py
  - backend/app/api/v1/organizations.py
  - backend/app/api/v1/rbac_grant.py
  - backend/app/api/v1/data_permission.py
  - backend/app/api/v1/session_guard.py
  - backend/app/api/v1/menu_config.py
  - backend/app/dependencies.py
  - backend/app/services/auth_service.py
  - backend/app/services/jwt_codec.py
  - backend/app/services/identity_service.py
  - backend/app/services/permission_service.py
  - backend/app/services/menu_visibility.py
  - backend/app/services/menu_config_service.py
  - backend/app/services/session_ownership_service.py
  - backend/app/services/datasource_service.py
  - backend/app/services/data_permission_service.py
  - backend/app/services/acl_service.py
  - backend/scripts/seed_rbac.py
  - backend/app/models/rbac.py
  - backend/app/models/menu_config.py
  - backend/app/main.py
  - backend/app/tests/_testapp.py
  - backend/app/tests/integration/test_route_auth_guard.py
  - frontend/src/pages/LoginPage.tsx
  - frontend/src/pages/ProfilePage.tsx
  - frontend/src/pages/ChangePasswordPage.tsx
  - frontend/src/pages/AdminUsersPage.tsx
  - frontend/src/pages/AdminRolesPage.tsx
  - frontend/src/pages/AdminOrganizationsPage.tsx
  - frontend/src/api/client.ts
tags: [业务域, 身份, 权限, RBAC]
---

# 身份与权限（用户 / 角色 / 组织 / 菜单授权 / 表级数据权限）

> 「谁是谁、他能看到什么菜单、他能查哪些业务表」的全貌；边界是**身份与授权**，
> 不含语义/指标口径与运行时数据本身。表级数据权限的**执行层**细节见
> [[data-permission]]，本条目讲**身份与授权面**。

## 功能清单

| 前端页面 / 路由 | 后端端点 | 关键表 | 说明 |
|---|---|---|---|
| `/login`（`LoginPage`） | `POST /api/v1/auth/login` | `users` + `user_sessions` | 登录；失败统一 401（防枚举）+ 等长延迟 |
| `/login` | `GET /api/v1/auth/password-policy` | — | **公开**端点；前端即时校验密码强度 |
| 登录后顶栏 | `GET /api/v1/auth/me` | `users` + `user_roles` + `user_organizations` | 当前身份 |
| 顶栏 | `POST /api/v1/auth/logout` | `user_sessions` | 吊销当前 jti |
| `/change-password`（`ChangePasswordPage`） | `PUT /api/v1/auth/me/password` | `users` + `user_sessions` | 自改密码；成功后吊销全部 session |
| `/profile`（`ProfilePage`） | `GET /api/v1/users/me` | `users` | 个人中心（用户名/显示名/邮箱/角色/组织/租户/上次登录） |
| `/admin/users`（`AdminUsersPage`） | `GET/POST/PUT/PATCH/DELETE /api/v1/users` | `users` + `user_roles` + `user_organizations` | 用户 CRUD（全 admin-only） |
| 同上 | `PUT /api/v1/users/{id}/roles` \| `/organizations` | `user_roles` / `user_organizations` | **set-replace** |
| 同上 | `PUT/GET /api/v1/users/{id}/permissions` | `permission_grant` | 用户维度菜单授权 set-replace / 有效权限（合集 + 逐来源拆分） |
| 同上 | `PUT /api/v1/users/{id}/password` | `users` + `user_sessions` | admin 重置密码（吊销该用户全部 session） |
| `/admin/roles`（`AdminRolesPage`） | `GET/POST/PUT/DELETE /api/v1/roles` | `roles` | 角色 CRUD；`code='admin'` 内置不可创建/不可删 |
| 同上 | `PUT/GET /api/v1/roles/{id}/permissions` | `permission_grant` | 角色维度菜单授权 |
| `/admin/organizations`（`AdminOrganizationsPage`） | `GET/POST/PUT/DELETE /api/v1/organizations` | `organizations` | 组织 CRUD + 树形层级（`parent_id`） |
| 同上 | `GET /api/v1/organizations/tree` | `organizations` | 嵌套树（多根，按 `sort_order`） |
| 同上 | `PUT/GET /api/v1/organizations/{id}/permissions` | `permission_grant` | 组织维度菜单授权 |
| （表级数据权限管理面） | `PUT /api/v1/data-permissions/{users\|roles\|organizations}/{subjectId}` | `data_permission_grant` | 表级授权 set-replace（admin-only） |
| 同上 | `GET /api/v1/data-permissions?datasourceId=` | `data_permission_grant` | 授权矩阵视图（admin-only） |
| 同上 | `GET /api/v1/data-permissions/effective?datasourceId=` | `data_permission_grant` | **当前登录用户**的有效授权集（任何登录用户） |
| 同上 | `GET /api/v1/data-permissions/feature-access?datasourceId=` | `data_permission_grant` | 确定性功能可用性清单（返回自己） |
| （侧边栏） | `GET /api/v1/menu-config` | `menu_config` + `permission_grant` | 当前调用方可见菜单（按合集过滤） |

## 业务逻辑

### 身份解析三条路径（`backend/app/dependencies.py:126-193`）

`getCurrentUser` 按优先级：

1. **Bearer JWT**（`Authorization: Bearer <token>`）⇒ `authenticateBearer`
   （`dependencies.py:196-275`）：验签 + `exp` + `iss`/`aud` → 查 `user_sessions`
   验证 jti 未吊销且未过期 → 查 `users` 确认存在且 `enabled` → 加载 roles/orgs。
   **fail-closed**：session 行查不到 ⇒ 401（`AUTH_EXPIRED` / `MSG_TOKEN_REVOKED`）。
2. **Stub 头**（`X-User-Id` / `X-User-Roles` / `X-User-Departments`）：
   `AUTH_MODE=real` 且 `ALLOW_STUB_WHEN_REAL=0` ⇒ **直接 403**（`MSG_AUTH_REQUIRED`）；
   `AUTH_STUB_ENABLED=0` ⇒ 403。命中 DB 用户 ⇒ roles/departments **以 DB 为准**
   （不信请求头里的角色）；查无此人 ⇒ 回落到头里的角色。
3. **`anonymous` 兜底**：仅 stub 模式。

⚠️ **`dbUserId` 与 `jti` 是两件事**（`dependencies.py:110-123`）：stub 路径下
`dbUserId` 只说明「请求头里的用户名命中了某个 DB 账号」⇒ **任意客户端都能冒充**
（发 `X-User-Id: lead` 即可）⇒ 只看 `dbUserId` 等于没校验。
`jti` **只在 Bearer 路径填** ⇒ `jti is not None` ⟺ 服务端验过签、查过 session。
⇒ **治理写面（审批决策 / 取消实例）必须用 `isRealIdentity`**，不是 `dbUserId`。

⚠️ **`dbUserId` 是 int（users.id），不是 `userId` 字符串**。ACL / 审计都用
`dbUserId`（字符串可伪造且无法与 `data_permission_grant` 比对）。

### ⚠️ JWT 过期是**正常 401**，不是故障

- TTL = `JWT_TTL_SECONDS`，**默认 86400 秒 = 24 小时**；**没有 refresh 端点**
  （`auth.py` 只有 `/login` `/me` `/logout` `/me/password` `/password-policy`）
  ⇒ 到期只能重新登录。
- 生产日志 `WARNING: JWT 已过期: Signature has expired` + 401 是**设计内行为**。
- 与两种真故障**互斥**：改 `SECRET_KEY` ⇒ `Signature verification failed`
  （`AUTH_INVALID`）；会话被吊销 ⇒ `MSG_TOKEN_REVOKED`（文案不同）。
- ⚠️ **401 清理登录态只有一条链路**：`frontend/src/api/client.ts` 的响应拦截器。
  不走 `httpClient` 的独立 axios 实例（`api/datasource.ts`、`api/localImport.ts`）
  与 SSE（`api/chat.ts`）收到 401 时**内存态与持久层都不清** ⇒ 用户卡在报错态，
  直到刷新页面触发 `/auth/me` 401 才被清。
- ⚠️ **前端持久层键名是 `qa-system-auth`**（zustand persist），**从来不是
  `localStorage["token"]`** ⇒ `client.ts` 里那行 `localStorage.removeItem("token")`
  删的是不存在的键 = 死代码。

### 强制改密守卫（`mustChangePasswordGuard`）

`dependencies.py:587-614`：用户 `must_change_password=True` 时**只允许**访问白名单
路径，其余业务端点一律 403（detail `{"code": "MUST_CHANGE_PASSWORD"}`）。

- 白名单：`/api/v1/auth/me`、`/api/v1/auth/change-password`、`/api/v1/auth/logout`
  （`dependencies.py:581-585`）。
- 实现方式是**在 include_router 层挂依赖**（`main.py` 大量 `dependencies=[Depends(mustChangePasswordGuard), ...]`），
  而 **auth router 本身不挂**（`main.py:948-949` 注释：「auth.router 和 authRouter.router
  不加 guard：白名单路径需无条件放行」）。
- ⚠️ **待核（实现≠直觉）**：白名单里写的是 `/api/v1/auth/change-password`，
  而实际改密端点是 `PUT /api/v1/auth/me/password`（`auth.py:60`）⇒ **路径对不上**。
  由于 auth router 根本不挂这个守卫，当前不构成实际问题；但若将来给 auth router
  挂了守卫，`/auth/me/password` 会被误拦（应查 `backend/app/dependencies.py:581-585`
  与 `backend/app/api/v1/auth.py:60` 的路径一致性）。
- 前端分流：`LoginPage.tsx:35-38` 读 `mustChangePassword` ⇒ 跳 `/change-password`；
  守卫的 403 code 让业务层可弹改密框而不是通用权限提示（`PermissionDenied` 类注释）。

### 三个 admin 守卫的差异（别混用）

| 依赖 | 位置 | 行为 |
|---|---|---|
| `getAdminOnlyActor` | `dependencies.py:543-563` | 非 admin ⇒ **裸 HTTPException 403**，detail = 纯文本「仅 admin 可访问审计 API」 |
| `requireAdmin` | `dependencies.py:566-578` | 非 admin ⇒ `PermissionDenied` 403，detail = **结构化** `{"code": "PERMISSION_DENIED", "message": "需要 admin 角色"}` |
| `AuthenticationFailed` | `dependencies.py:38-50` | 401，detail = `{"code": ..., "message": ...}` |

⇒ **401 vs 403 是有意的区分**（`dependencies.py:39-43`）：401 = 身份无法确认
（重新登录即可解决）；403 = 身份确认但权限不足。

### 用户 CRUD 的「唯一 admin」四道锁

`backend/app/services/identity_service.py`：

- 停用唯一 admin ⇒ **409**（`identity_service.py:162`）；
- 删除最后一个 admin 用户 ⇒ **409**（`identity_service.py:195`）；
- 移除唯一 admin 的 admin 角色 ⇒ **409**（`identity_service.py:241`）；
- 删除 `code='admin'` 角色 ⇒ **409**（`identity_service.py:358-359`）；
- 创建 `code='admin'` 角色 ⇒ 拒绝（`identity_service.py:307`）。

⇒ 系统始终保留一个超管入口。**删菜单行是事故，删 admin 是 409**——两者性质不同。

### 种子 admin 账号（`backend/scripts/seed_rbac.py`）

`seedRbacBaseline` **幂等 upsert** admin 角色 + admin 用户 + 绑定（返回 3）：

- admin 密码 = `SEED_ADMIN_PASSWORD` env 或 `"Admin@123"`，bcrypt cost=12；
- **`must_change_password=True`** ⇒ 首次登录强制改密；
- ⚠️ **`password_hash` 与 `must_change_password` 不在 `on_conflict_do_update` 的 set 里**
  （`seed_rbac.py:72-95`）⇒ 运维跑过 `seed_user_passwords.py` 再跑 `seed_rbac.py`
  **不会**把 admin 的 hash 退回成 `"Admin@123"`。
- 绑定 `user_roles` 用 `ON CONFLICT DO UPDATE` **空 set**（幂等但**不吞行**——
  seed-upsert 约定不允许 `DO NOTHING`）。
- lifespan 每次启动调用 ⇒ 保证至少有可用超管入口。

### 角色 / 组织的 set-replace 语义

三个主体的授权写入都是 **set-replace**（整组替换，不是增量追加）：

- `PUT /users/{id}/roles` / `PUT /users/{id}/organizations`
  ⇒ 传什么就是什么，**不传字段不动，传空数组 = 清空**。
- `PUT .../permissions`（菜单）⇒ 共享同一 helper
  `replaceSubjectMenuGrants`（`backend/app/api/v1/rbac_grant.py:19-42`）：
  先取**全部叶子菜单 code**（`only_visible=False`）作为合法集校验入参，
  未知 code ⇒ `ValueError` ⇒ 统一转 **422 ValidationError**（fail fast）。

### 菜单授权的三主体并集（`permission_grant`）

`permission_grant.subject_type ∈ {USER, ROLE, ORGANIZATION}`；`subject_id` 是对应
主体表的 PK（**多态引用，无物理 FK**，service 层校验引用合法性）；`menu_code`
FK → `menu_config.code`，**ON DELETE CASCADE**（`backend/app/models/rbac.py:225-255`）。

有效权限 = 用户直接授权 ∪ 角色授权 ∪ 组织授权（`permission_service.py:65-129`）。

⚠️ **`admin` 角色是超管旁路**：`is_superuser = any(code == 'admin')`
（`permission_service.py:86`）⇒ 直接拿到全部 grantable 菜单，
**不信任调用方传入的 `roles` 元组**——授权解析只认 DB 里 join 出来的角色。

`GET /users/{id}/permissions` 返回**合集 + 逐来源拆分**（`direct_grants` /
`role_grants` / `organization_grants`），供 UI 解释「这个菜单是哪来的」。

### 菜单可见性：唯一判定落点（`backend/app/services/menu_visibility.py`）

`resolveVisibleMenuCodes` 是**唯一判定落点**，`GET /api/v1/menu-config` 与首页收藏
`/api/v1/home/favorites` **共用同一份口径** ⇒ 授权变更后两侧不会漂移。

- DB 身份命中且**非 admin** ⇒ 有效菜单合集 ∩ 可见叶码；
- **admin 角色或 stub 回退（`dbUserId is None`）⇒ 不过滤**，返回全部可见叶码
  （与 Phase D 前行为一致，保持 dev/test 打开即用）。

⚠️ **「可见」= 自身 `visible=True` 且所有祖先都 `visible=True`**
（`menu_config_service.py:137-162`）。只过滤叶子行自身的 `visible` ⇒ 一个被隐藏的
一级类下面的叶子仍被算作「可见」⇒ 首页能收藏一个**看不见**的菜单（2026-12-16 基线
对齐时暴露的缺陷）。

⚠️ **授权的候选宇宙 = 全部叶码（含不可见项）**——不可见项的授权不参与展示，
但也不该让 `computeEffective` 报「未知菜单码」。

### 表级数据权限：三主体并集 + 源级开关

`backend/app/api/v1/data_permission.py`：

- **写路径**（三个 PUT / DELETE）⇒ **admin**（与菜单权限管理面同口径）；
- **`GET /effective`** ⇒ **任何登录用户**，返回**自己**的有效授权集
  （USER ∪ ROLE ∪ ORGANIZATION 三主体并集，与执行层守卫同口径）；
- **`GET /feature-access`** ⇒ 任何登录用户，返回**自己**的确定性功能可用性清单。

实现≠直觉的几处：

- **身份不可解析 ⇒ 返回空集（不放行）**（`data_permission.py:182-184`）。
- **数据源未启用表级权限开关 ⇒ 不过滤**（`full_access=true`）——与上线前完全一致。
  开关 = `data_source.table_acl_enabled`（默认 false）。
- **三主体是并集**：用户授权**不会覆盖**角色授权 ⇒ UI 必须按主体分组展示授权矩阵，
  否则管理员会误判「覆盖」关系。
- **`table_name IS NULL` = 全表授权**；`tables=[]`（set-replace 空清单）= **清空该作用域**，
  **不是**全表授权。PG 普通 UNIQUE 把 NULL 当互不相等 ⇒ 由部分唯一索引
  `uq_data_permission_scope_null` 保证幂等。
- **`GET /feature-access` 与 `GET /effective` 共用同一份 `resolveEffective`**
  ⇒ 口径不漂移。

### 数据源可见性（L0）与 `visible_roles`

`isDatasourceVisible`（`backend/app/services/datasource_service.py:71-96`）是
**L0 可见性判定的单一来源**（首页统计也调它 ⇒ 不会出现「首页说不可见、查询却能跑」
的两套口径）：

- `isAdmin` ⇒ **恒可见**（超管旁路，与菜单权限一致）；
- `visible_roles` 为 NULL/空/仅空白 ⇒ **全员可见**（向后兼容存量行）；
- 否则用户角色码与可见角色码**任一相交** ⇒ 可见。

⚠️ **角色码大小写敏感**（`"buyer" ≠ `"Buyer"`）——`parse_role_codes` 只去空白、
不做大小写归一 ⇒ 判定口径与解析口径必须一致（单测
`test_home_dashboard_service.py::test_role_match_is_case_sensitive` 钉住）。

⚠️ **数据源更新的「显式 null 豁免集」只有两个字段**：
`NULLABLE_FIELDS = ("description", "visible_roles")`
（`datasource_service.py:256-268`）。`visible_roles` 清空必须写回 **NULL**
（= 全员可见），否则前端「恢复全员可见」永远生效不了（DTO 是 `list[str]`、
列是逗号串 ⇒ 还要 `join_role_codes` 转换，否则 flush 时 asyncpg DataError ⇒ 500）。
其余字段的 `None` 视为「不修改」。

### ⚠️ 会话归属：混合归属列表预览泄露（已修）

`backend/app/api/v1/session_guard.py` + `session_history_service.py`：

**真实缺陷（RED 实证）**：混合归属会话（同一 sessionId 有多个归属者）的
`lastQuestion` / `lastAnswerPreview` 按 `MAX(id)` **跨 owner** 取消息 ⇒ 汇总列表
按 viewer 过滤了会话，预览却没过滤 ⇒ 泄露另一归属者的内容。

修法：**非 admin 在 `max(id)` 子查询内**加
`SessionMessage.user_id == viewerUserId`（`session_history_service.py:181-188`、
`259-266`）。

⚠️ **必须过滤在 max(id) 子查询内部**：先取他人 max id 再在外层过滤会得 **null**
⇒ 预览消失（另一种 bug）。这是「过滤位置决定结果」的典型。

其他归属语义（`session_guard.py:93-169`）：

- **admin 放行**，但只要不是「本人独占」（含历史无主、混合归属）⇒ 以
  `SESSION_ACCESS` 写审计；**无主会话**写不进审计 ⇒ 503 fail-closed。
- **公共示例副本按操作区分**：读（含导出）放行；**写/删除/续问一律拒绝**
  ⇒ 想接着问必须先 `POST /sessions/{sessionId}/fork`。
- **有记录但归属者为空**（历史无主）⇒ **拒绝**，不再自动认领给当前访问者。
- **完全没有任何记录**（全新会话）⇒ 读路径放行；写路径先原子认领，
  认领到的归属者不是自己 ⇒ 拒绝。
- 拒绝统一在加载正文/继承上下文/调模型/生成文件/删除台账**之前**发生；
  detail 是中性文案，不回显归属者/标题/费用/附件地址。

### ⚠️ 新路由必须登记 auth 依赖（机器强制）

`backend/app/tests/integration/test_route_auth_guard.py` 断言「全应用未鉴权路由
集合 ⊆ 白名单」。

背景：2026-09-30 发现 **46 条非公开路由在 `AUTH_MODE=real` 下匿名可达**
（含 15 条写/删）。根因不是「规则缺失」而是「规则无强制」。

两个必须注意的守卫细节：

- **展开失效守卫**：`MIN_ENUMERATED_ROUTES = 300`——FastAPI ≥0.141 的
  `include_router()` 结果被包成 `_IncludedRouter` 包装层，`app.routes` 不再是
  flat 的 `APIRoute` 列表 ⇒ 直接 isinstance 过滤只能枚举到 app 上直接声明的少数路由
  ⇒ 鉴权守卫会「空集通过」。修法是用公开的 `iter_route_contexts()` 展平
  （0.136 / 0.141 双兼容）。
- **公开白名单只有 5 条**：`GET /api/v1/health`、`POST /api/v1/auth/login`、
  `GET /api/v1/auth/password-policy`、
  `GET /api/v1/data-quality/reports/share/{token}`、`GET /api/v1/branding`。
  ⚠️ **`GET /api/v1/branding` 是公开的**（登录页未登录时也要显示品牌名），
  只返回 4 个短字符串（产品命名），不含租户/用户/业务数据；**写入口仍是
  admin-only 的 `PUT /api/v1/admin/system-config/{key}`**。

⇒ **新增路由的默认姿势**：
`app.include_router(x.router, prefix=..., dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])`
——**且必须同时改 `backend/app/main.py` 和 `backend/app/tests/_testapp.py`**（两处
手工装配，改一处集成测试仍全绿 ⇒ 漂移在测试里结构性不可见）。

### ⚠️ 同一个 router 只能 include 一次（V1.4 D09 实测缺陷）

2026-12-19（V1.4 D09 · FIX-01）实测：`backend/app/main.py` 曾把**同一个**
`app.api.v1.auth.router` 注册**两次** —— 一次带
`dependencies=[Depends(rateLimitDep)]`，一次**不带任何依赖**。

- **后果**：路由表里 5 条 auth 路径各出现 2 次；OpenAPI 触发 **5 条**
  `UserWarning: Duplicate Operation ID`；**被遮蔽的那一份不带 `rateLimitDep`**
  ⇒ 一旦先注册的那份被挪位/删除，它会**静默接管**，登录等公开端点的限流凭空消失。
- ⚠️ **当前不是活跃的限流绕过**：Starlette 按注册顺序匹配，先注册的那份命中
  ⇒ 实测限流仍生效（429 正常）。这是**待引爆的静默降级**，不是正在被利用的漏洞。
- **修法与口径**：认证路由**唯一注册**，且**必须带 `rateLimitDep`**
  （**不得**带 `mustChangePasswordGuard` —— 否则待改密用户无法 `/auth/logout`
  与 `/auth/me/password`）。
- **怎么判定「注册了两次」**：
  - ❌ **不能只看 OpenAPI** —— 重复路径被合并成一条（path 数前后都是 353），
    只能看到 operation id 撞了，看不出依赖差异；
  - ❌ **不能只看 HTTP 次数** —— 只反映**被匹配到**的那条，看不出被遮蔽的那条
    丢了什么依赖；
  - ✅ **查路由表枚举**：按 **(方法, 规范路径, 依赖名)** 计数，同一
    (method, path) 出现 >1 次即重复注册。
    工具：`backend/scripts/route_inventory.py`（独立进程；退出码 1 = 有重复）。
- **机器强制**：`backend/app/tests/unit/test_v14_d09_route_dedup.py`（AST 源码级
  + 真实 app 路由表）与 `backend/app/tests/integration/test_app_wiring.py`。
- ⚠️ FastAPI ≥0.141 的坑：`include_router(dependencies=...)` 的声明放进
  `_IncludedRouter.include_context.dependencies`，**不并入**原始 `route.dependant`
  ⇒ 读原始 route 会把 `rateLimitDep` / `mustChangePasswordGuard` **全判成不存在**
  （假绿）。必须读**生效**的 `RouteContext.dependant`。

## 架构与数据流

```
请求
  ↓
getCurrentUser（dependencies.py:126）
  ├─ Bearer? → authenticateBearer
  │    ├─ decode_jwt（验签/exp/iss/aud）
  │    ├─ 查 user_sessions（jti 命中 + revoked_at IS NULL + expires_at > now）★ fail-closed
  │    ├─ 查 users（存在 + enabled）
  │    └─ _loadDbRolesAndOrgs（★ 从 DB join 取角色/组织，不信请求头）
  ├─ real 模式且不许 stub → 403
  ├─ stub 未启用 → 403
  └─ stub 头解析 → _resolveDbUser → _loadDbRolesAndOrgs
  ↓
CurrentUser{userId, roles, departments, dbUserId(int), jti, tokenExp}
  ├─ isRealIdentity = dbUserId is not None AND jti is not None
  ↓
mustChangePasswordGuard（router 层挂）→ 403 MUST_CHANGE_PASSWORD
  ↓
getDataAccessScope（router 层挂）→ 写 RequestScope
  ├─ scope_kind 恒为 "user"（HTTP 请求绝不自动豁免为 system）
  ├─ user_id = dbUserId（int，主体表 PK）
  ├─ role_ids / organization_ids = 主体表主键（★ 不是 code ⇒ 用 code 会命中别人的授权）
  ├─ application = 路径前缀推导（_applicationFromPath）
  └─ resetScope(token) 在 finally
  ↓
端点内 admin 守卫（getAdminOnlyActor / requireAdmin）
  ↓
service 层 ACL（assertCanModify：owner ∈ departments，或 admin）
  ↓
数据层：permission_grant（菜单三主体并集）/ data_permission_grant（表三主体并集）
```

## 接口契约

| 端点 | 鉴权 | 幂等 / 错误码 |
|---|---|---|
| `POST /api/v1/auth/login` | **公开** | 失败统一 **401**（用户不存在/禁用/密码错都同一文案，防枚举）+ 等长延迟；成功写 `user_sessions` 并返回 `mustChangePassword` |
| `GET /api/v1/auth/password-policy` | **公开** | `minLength` 引用 `password_policy.MIN_LENGTH`（不硬编码） |
| `GET /api/v1/auth/me` | `getCurrentUser` | `dbUserId is None` ⇒ 401 |
| `POST /api/v1/auth/logout` | `getCurrentUser` | 204 |
| `PUT /api/v1/auth/me/password` | `getCurrentUser` | 204；旧密码错 ⇒ 401；弱密码 ⇒ 422；成功后**吊销全部 session** |
| `GET/POST/PATCH/PUT/DELETE /api/v1/users` | `getAdminOnlyActor` | 用户名冲突 409；唯一 admin 停用/删除/移除角色 ⇒ 409 |
| `PUT /api/v1/users/{id}/roles` \| `/organizations` | `getAdminOnlyActor` | 204，**set-replace** |
| `PUT /api/v1/users/{id}/permissions` | `getAdminOnlyActor` | 204；未知菜单 code ⇒ **422** |
| `GET /api/v1/users/{id}/permissions` | `getAdminOnlyActor` | 合集 + 逐来源拆分 |
| `PUT /api/v1/users/{id}/password` | `getAdminOnlyActor` | 204；自动吊销该用户全部未过期 session；`force_change_on_next_login` 控制下次登录是否强制改密 |
| `GET/POST/PUT/DELETE /api/v1/roles` | `getAdminOnlyActor` | `code='admin'` 创建 ⇒ 拒绝；code 冲突 ⇒ 409；删除 admin ⇒ 409；**code 不可变** |
| `GET/POST/PUT/DELETE /api/v1/organizations` | `getAdminOnlyActor` | code 冲突 ⇒ 409；**含下级 ⇒ 409**；**循环依赖检测**（self-parent / 改成自己的子孙 ⇒ 422） |
| `PUT/GET /api/v1/data-permissions/{users\|roles\|organizations}/{subjectId}` | `requireAdmin` | 204，**set-replace**（作用域 = 主体 + 数据源；动用户授权不动角色授权） |
| `GET /api/v1/data-permissions?datasourceId=` | `requireAdmin` | 数据源不存在 ⇒ 404 |
| `GET /api/v1/data-permissions/effective?datasourceId=` | `getCurrentUser` | 身份不可解析 ⇒ **空集**（不放行）；开关关 ⇒ `fullAccess=true` |
| `GET /api/v1/data-permissions/feature-access?datasourceId=` | `getCurrentUser` | 开关关 ⇒ 全 allowed；物理表由后端本体绑定解析（前端硬编码必漂移） |
| `GET /api/v1/menu-config` | `getCurrentUser` | 按合集过滤；admin/stub 不过滤 |

**路由注册顺序**：`GET /users/me` 必须注册在 `GET /users/{user_id}` 之前
（`users.py:116-117` 注释；个人中心页依赖它）。

## 规则与约束

1. **写面 admin，读面登录即可**。`GET /effective` / `GET /feature-access`
   刻意开放给任何登录用户（返回**自己**的，不返回别人的）。
2. **所有授权写入是 set-replace**，不是增量。
3. **授权解析只信 DB join 出来的角色/组织**，不信请求头、不信调用方传入的元组。
4. **主体 id 一律用 PK**（`data_permission_grant.subject_id`、
   `RequestScope.role_ids/organization_ids`）⇒ 用 code 会命中别人的授权（越权）。
5. **`getDataAccessScope` 必须是 async generator**：同步生成器依赖由 FastAPI 丢进
   线程池，`setScope` 在线程 A 建 Token、`resetScope` 在事件循环 Context B 执行
   ⇒ `Token was created in a different Context`（实测）。
6. **`scope_kind` 恒为 `user`**：HTTP 请求绝不自动豁免为 `system`；未认证 /
   stub 匿名用户的 `dbUserId` 可能为 None ⇒ 作用域**不因此降级为 system**，
   守卫在 `table_acl_enabled=true` 时 fail-closed（503）。
7. **`_loadSubjectIds` 读失败不抛异常**：作用域补充信息缺失不应让整个请求 500；
   缺主体 ⇒ 资产口径下少授权 ⇒ 拒绝。
8. **守卫必须被守卫**：菜单删除守卫有自证用例（`test_guard_detects_synthetic_raw_sql_delete`），
   防止「恒返回 [] 的实现让全树断言永远静默通过」。
9. **禁止在 JWT 里放角色**——角色每次从 DB join 取（`getCurrentUser` 的 DB 富化）。
10. ⚠️ **已知缺口（需核）**：401 清理登录态只覆盖 `httpClient` 一条链路；
    独立 axios 实例与 SSE 链路收到 401 时不清登录态（应查
    `frontend/src/api/client.ts` 的响应拦截器与 `frontend/src/api/datasource.ts`、
    `frontend/src/api/localImport.ts`、`frontend/src/api/chat.ts` 的独立实例）。
    已登记 `Harness/changes/2026-11-18-fix-auth-401-persist-cleanup/tech-debt.md` TD-1。
11. ⚠️ **已知缺口（需核）**：仓库 RBAC 只有 `admin` 一个角色，**没有独立的治理角色**
    （T05「治理授权与普通管理员分开」待决）；`createPublicExample` 无生产 HTTP 入口
    （仅服务层 + 测试）。应查 `Harness/changes/2026-12-15-t05-governance-role-decision/`。
12. ⚠️ **数据源 `visible_roles` 与角色码大小写敏感**——写入时不做归一，
    判定与解析必须同源，否则「首页不可见、查询能跑」。

## 相关条目

- [[data-permission]] — **表级 ACL 的执行层 SSOT**（L0 可见性 / 表级守卫 / fail-closed）
- [[audit-log-system]] — 授权变更与身份动作的留痕面
- [[operations-runbook]] — 账号锁定 / 密码重置 / admin 恢复的运行手册
- [[admin-console-observability]] — 菜单管理、系统配置与可观测面（兄弟条目）
- [[architecture]] — 分层架构与请求生命周期
- [[api-reference]] — 端点清单与鉴权依赖登记
- [[config-reference]] — `AUTH_MODE` / `AUTH_STUB_ENABLED` / `ALLOW_STUB_WHEN_REAL` / `JWT_TTL_SECONDS`
- [[data-model]] — `users` / `roles` / `organizations` / `permission_grant` / `user_sessions` 表结构
- [[home-dashboard]] — 菜单可见性与收藏共用同一判定落点
- [[semantic-release]] — 兄弟条目（治理写面的另一个 admin-only 域）
- [变更 SSOT：RBAC 身份](../changes/feat-rbac-identity/summary.md)
- [变更 SSOT：路由鉴权守卫](../changes/2026-09-30-security-route-auth/summary.md)
- [变更 SSOT：表级数据权限](../changes/2026-12-09-data-table-permission/summary.md)
