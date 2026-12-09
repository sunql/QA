# 数据源→表级数据权限 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 数据源可见性服务端强制（L0）+ 表级授权（三主体并集）+ 执行层唯一安全边界 + Agent/召回纵深 + 管理端。

**Architecture:** 授权表 `data_permission_grant`（多态主体，与 `PermissionGrant` 同构）+ `data_source.table_acl_enabled` 源级开关；授权解析在 service 层（DB 查三主体并集）；**执行层**（`execute_read_only` 等）用 sqlglot 抽表名比对授权集 ⇒ 唯一安全边界；召回层/Agent 工具层为纵深。

**Tech Stack:** FastAPI + SQLAlchemy async + Alembic + sqlglot（已在依赖）+ 真实 PG + React/TS + vitest。

**Spec:** `docs/superpowers/specs/2026-12-09-data-table-permission-design.md`（475 行，含 2026-12-09 复核修正）

## Global Constraints

- **迁移号 `0201`**（`0200_doc_entity_relation_candidate.py` 已被占用）；实施前以 `alembic heads` 实测为准
- **三主体全支持** USER/ROLE/ORGANIZATION，语义与菜单权限**完全同构**：对同一 (数据源, 表) 取**并集**；ROLE 授 A + USER 授 B ⇒ 成员可见 A∪B（**非覆盖**）
- **`subject_id` 是主体表 PK（int）**，不是 code —— `CurrentUser.roles`/`departments` 是 **code 字符串** ⇒ 授权解析必须自行 join 出 role_id / organization_id（照 `permission_service.computeEffective:160-200` 的写法）
- **默认 fail-closed + 源级开关**：`data_source.table_acl_enabled` 默认 false ⇒ 上线零行为变化；开 ⇒ 无授权行即无表权限
- **admin 旁路**：`roles` 含 `admin` ⇒ 全量（与菜单权限一致）
- **唯一安全边界 = 执行层**；召回层/Agent 工具层是纵深（未命中 ≠ 安全）
- **表名归一必须复用** `buildSchemaTableIndex`（裸名 ∪ owner 限定名、`.upper()`）；仓内曾 4 份重复实现，已收敛
- **SQL 表抽取用 sqlglot**：排除 CTE 名与别名；三段式取后两段；解析失败 ⇒ fail-closed（503）
- **元数据库 ≠ 业务库**：Agent 通用工具打的是元数据库 PG（`agent_runtime_service.py:111` ← `chat_domain.py:330`）；本地 `qa_metadata.public` 有 seed 的 `PORDER`/`BPSUPPLIER`/`PORDERQ` ⇒ 元数据库路径须拒绝非 `schema_cache` 登记表
- **确定性 SQL 全经 `execute_read_only`** ⇒ 一处守卫自动覆盖 69 个调用点，**零逐点改动**
- **系统域显式豁免**：`scopeKind="system"` 才跳过 L0 与表校验；HTTP 一律 `user`；豁免清单常量 + 单测钉住
- **多进程缓存 TTL 60s**（撤销授权延迟 ≤60s，设计接受）
- 真实 PostgreSQL（`TEST_DATABASE_URL` → `qa_metadata_test_sdd`；`PGPW=$(docker exec qa-postgres sh -c 'echo $POSTGRES_PASSWORD')`）；`camelCase` 函数、`UPPER_SNAKE_CASE` 常量；fail-fast；单文件 ≤800 行；禁新增依赖
- **新路由双注册** `app/main.py` **和** `app/tests/_testapp.py`（仓库已知坑）
- 基线红不算：catalog 2 匿名 403、ruff B008、alembic check 3 红、backend CI shard 红

## 文件结构图

```
backend/app/
  domain/models.py                     # + DataPermissionGrant
  domain/enums.py                      # （复用 GrantSubjectType，无新增）
  domain/exceptions.py                 # + TableAccessDenied / TableAclUnavailable
  infrastructure/database.py           # + table_acl_enabled 列
  infrastructure/request_scope.py      # 新：ContextVar 身份载体
  services/data_table_keys.py          # 新：表名归一 + SQL 表抽取（纯函数）
  services/data_permission_service.py  # 新：授权解析（三主体并集 + 缓存）
  services/data_access_guard.py        # 新：执行层守卫
  services/datasource_service.py       # + list 过滤 + isDatasourceVisible
  api/v1/data_permission.py            # 新：管理端 API
  api/v1/datasource.py                 # + table-acl 开关端点
  services/agent_runtime_service.py    # + 身份线程化
  services/agent_tools_nl2sql.py       # + 元数据库表白名单
  services/recall_datasource_filter.py # + 授权表过滤
frontend/src/
  api/dataPermission.ts                # 新
  components/datasource/TableAclPanel.tsx  # 新
  pages/AdminDataPermissionsPage.tsx   # 新（或并入数据源编辑页）
  i18n/{zh-CN,en-US}.ts
```

---

### Task 1 (P0): L0 数据源可见性服务端强制

**Files:**
- Modify: `backend/app/services/datasource_service.py`（抽 `isDatasourceVisible` 纯函数 + `list` 过滤 + 新增 `assertDatasourceVisible`）
- Modify: `backend/app/services/home_dashboard_service.py:100-132`（改调共享纯函数）
- Modify: `backend/app/api/v1/datasource.py:69`（列表端点传当前用户）
- Test: `backend/app/tests/unit/test_datasource_visibility.py`（新建）

**Interfaces:**
- Produces: `isDatasourceVisible(visibleRoles: str | None, roleCodes: Sequence[str], *, isAdmin: bool) -> bool`（纯函数，NULL/空 ⇒ True）；`assertDatasourceVisible(ds: DataSource, user: CurrentUser) -> None`（不可见 ⇒ `PermissionDeniedError` → 403）

- [ ] **Step 1: 写失败测试**（新建 `test_datasource_visibility.py`）

```python
def test_visible_roles_null_means_visible_to_all() -> None:
    assert isDatasourceVisible(None, ["viewer"], isAdmin=False) is True
    assert isDatasourceVisible("", ["viewer"], isAdmin=False) is True


def test_visible_roles_matches_any_of_user_roles() -> None:
    assert isDatasourceVisible("viewer,analyst", ["analyst"], isAdmin=False) is True
    assert isDatasourceVisible("viewer", ["analyst"], isAdmin=False) is False


def test_admin_bypasses_visible_roles() -> None:
    assert isDatasourceVisible("viewer", [], isAdmin=True) is True
```

- [ ] **Step 2: RED** → **Step 3: 实现**

```python
# datasource_service.py 新增
def isDatasourceVisible(
    visibleRoles: str | None, roleCodes: Sequence[str], *, isAdmin: bool
) -> bool:
    """数据源可见性判定（单一来源）。

    NULL/空 ⇒ 全员可见（向后兼容）；否则用户角色与可见角色**任一相交**即可见；
    admin 恒可见（超管旁路）。
    """
    if isAdmin:
        return True
    if visibleRoles is None or not visibleRoles.strip():
        return True
    allowed = {c.strip().upper() for c in visibleRoles.split(",") if c.strip()}
    return any(r.strip().upper() in allowed for r in roleCodes)
```

- `home_dashboard_service.py:100-132` 的判定改调该纯函数（保持行为逐字等价）。
- `DataSourceService.list` 增加 `roleCodes` / `isAdmin` 参数并过滤；`datasource.py:69` 端点用 `Depends(getCurrentUser)` 传入。
- **注意**：`datasource.py` 的列表端点当前**无用户依赖** ⇒ 补 `getCurrentUser` 后 stub 模式行为不变（stub 有默认 roles）。

- [ ] **Step 4: GREEN + 回归**（`test_datasource_visibility.py` + `home_dashboard` 相关测试）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/datasource_service.py backend/app/services/home_dashboard_service.py \
  backend/app/api/v1/datasource.py backend/app/tests/unit/test_datasource_visibility.py
git commit -m "feat(perm): L0 数据源可见性服务端强制 —— isDatasourceVisible 单一来源 + 列表过滤"
```

---

### Task 2 (P1): 模型 + 迁移 0201 + 归一/抽取纯函数

**Files:**
- Modify: `backend/app/domain/models.py`（`DataPermissionGrant` + `DataSource.table_acl_enabled`）
- Create: `backend/alembic/versions/0201_data_permission_grant.py`
- Create: `backend/app/services/data_table_keys.py`
- Test: `backend/app/tests/unit/test_data_table_keys.py`（新建）、`backend/app/tests/integration/test_data_permission_migration.py`（新建）

**Interfaces:**
- Produces:
  - ORM `DataPermissionGrant`（字段见 spec §5.1；**部分唯一索引**补 `table_name IS NULL`）
  - `normalizeTableName(raw: str) -> str | None`
  - `normalizeGrantSet(names: Iterable[str | None]) -> tuple[frozenset[str], bool]`（bool = 是否全表）
  - `extractReferencedTables(sql: str, dialect: str) -> frozenset[str]`（sqlglot；CTE/别名排除；解析失败抛 `TableAclUnavailable`）

- [ ] **Step 1: 写失败测试**

```python
def test_normalize_table_name_handles_owner_and_quotes() -> None:
    assert normalizeTableName('MAIN_DATA.PORDER') == 'PORDER'
    assert normalizeTableName('"POrder"') == 'PORDER'
    assert normalizeTableName('  porder ') == 'PORDER'
    assert normalizeTableName('') is None


def test_extract_referenced_tables_excludes_cte_and_alias() -> None:
    sql = "WITH x AS (SELECT * FROM PORDER) SELECT * FROM x JOIN BPSUPPLIER s ON s.id = x.sid"
    assert extractReferencedTables(sql, 'oracle') == frozenset({'PORDER', 'BPSUPPLIER'})


def test_extract_referenced_tables_parses_three_part() -> None:
    assert extractReferencedTables('SELECT * FROM db.main.PORDER', 'postgres') == frozenset({'PORDER'})
```

- [ ] **Step 2: RED** → **Step 3: 实现**

- `data_table_keys.py`：归一复用 `schema_table_index.buildSchemaTableIndex` 的 key 形态（**不得自造一套**）；
- 抽取用 `sqlglot.parse_one(sql, read=dialect)` → `find_all(exp.Table)`；CTE 别名从 `exp.CTE` 收集后排除；三段式取 `schema.table`；
- `DataPermissionGrant` ORM 照 `PermissionGrant` 形状（`subject_id: BigIntFk` 无物理 FK 多态引用）+ 部分唯一索引 `uq_data_permission_scope_null`（`WHERE table_name IS NULL`）；
- `DataSource.table_acl_enabled: Boolean NOT NULL DEFAULT false`；
- 迁移 `0201`：建表 + 加列 + 两个唯一索引；downgrade 对称。

- [ ] **Step 4: GREEN + round-trip**（`alembic downgrade 0200 → upgrade head`，`alembic check` 无新 drift）
- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/models.py backend/alembic/versions/0201_data_permission_grant.py \
  backend/app/services/data_table_keys.py backend/app/tests/unit/test_data_table_keys.py \
  backend/app/tests/integration/test_data_permission_migration.py
git commit -m "feat(perm): 迁移 0201 —— data_permission_grant + table_acl_enabled + 表名归一/抽取纯函数"
```

---

### Task 3 (P2): 身份载体 + 授权解析 + 执行层守卫

**Files:**
- Create: `backend/app/infrastructure/request_scope.py`
- Create: `backend/app/services/data_permission_service.py`
- Create: `backend/app/services/data_access_guard.py`
- Modify: `backend/app/domain/exceptions.py`（+ `TableAccessDenied` / `TableAclUnavailable`）
- Modify: `backend/app/infrastructure/business_db_pool.py`（`execute_read_only` 两个实现体首行加守卫）
- Test: `backend/app/tests/unit/test_data_permission_service.py`、`backend/app/tests/integration/test_data_access_guard.py`（新建）

**Interfaces:**
- Produces:
  - `RequestScope(scope_kind: Literal["user","system"], user_id: int|None, role_codes: tuple[str,...], datasource_id: int|None)` + `currentScope()` / `setScope()` / `resetScope()`
  - `DataPermissionService.resolveEffective(session, *, user_id, datasource_id) -> EffectiveTableAccess(fullAccess: bool, tables: frozenset[str])`
  - `assertTablesAllowed(*, session, datasourceId: int|None, sql: str) -> None`

- [ ] **Step 1: 写失败测试**

```python
async def test_resolve_effective_unions_three_subjects(dbSession) -> None:
    # USER 授 T1；ROLE 授 T2；ORG 授 T3 ⇒ 用户可见 {T1,T2,T3}
    ...


async def test_guard_denies_unauthorized_table(dbSession) -> None:
    with pytest.raises(TableAccessDenied):
        await assertTablesAllowed(session=dbSession, datasourceId=ds.id, sql="SELECT * FROM PORDER")
```

- [ ] **Step 2: RED** → **Step 3: 实现**

- `request_scope.py`：照 `api/mcp_auth.py:12-27` 的 ContextVar set/reset 范式；
- `data_permission_service.py`：**自行 join** 出 role_id / organization_id（照 `permission_service.computeEffective:160-200`），再按 `subject_type` 查 `data_permission_grant`；`table_name IS NULL` ⇒ fullAccess；TTL 60s 进程内缓存；
- `data_access_guard.py`：
  - `scope_kind == "system"` ⇒ 直接返回（显式豁免）；
  - `scope_kind == "user"` ⇒ 先 L0（`assertDatasourceVisible`），再 `table_acl_enabled` 为真时比对授权集；
  - **scope 缺失（None）⇒ fail-closed**（抛 `TableAclUnavailable`），**不得**推断为 system；
  - 任一 DB 读取失败 ⇒ `TableAclUnavailable`（503），不放行；
- `business_db_pool.py:559/639` 两个 `execute_read_only` 实现体首行调守卫（datasourceId 取 adapter 自持的 ds.id）。

- [ ] **Step 4: GREEN + 回归**（`test_data_access_guard.py` + `test_rag_service.py` 等既有 SQL 路径测试）
- [ ] **Step 5: Commit**

```bash
git add backend/app/infrastructure/request_scope.py backend/app/services/data_permission_service.py \
  backend/app/services/data_access_guard.py backend/app/domain/exceptions.py \
  backend/app/infrastructure/business_db_pool.py backend/app/tests/
git commit -m "feat(perm): 执行层唯一边界 —— RequestScope 身份 + 三主体授权并集 + 表名白名单守卫"
```

---

### Task 4 (P3): Agent 工具层身份贯通 + 元数据库边界

**Files:**
- Modify: `backend/app/services/agent_runtime_service.py`（`_dispatchSingleTool:683` 加 `userId/roles/datasourceId`；`:734` 调用处透传）
- Modify: `backend/app/services/agent_tools_nl2sql.py`（`dispatch_tool_call:534` 加身份参数；4 个读工具按授权过滤；`execute_sql:275`/`sample_rows:249` 走**元数据库表白名单**）
- Test: `backend/app/tests/integration/test_agent_tool_acl.py`（新建）

**Interfaces:**
- Consumes: Task 3 `RequestScope` / `DataPermissionService.resolveEffective`；Task 2 `normalizeTableName`
- Produces: `dispatch_tool_call(tool_call, *, session, pinnedReleaseId, userId, roles, datasourceId)`；元数据库表白名单函数 `assertMetadataTableAllowed(sql)`

- [ ] **Step 1: 写失败测试**

```python
async def test_agent_list_tables_excludes_unauthorized(dbSession) -> None:
    # 受限用户 ⇒ 工具返回的表清单不含未授权表
    ...


async def test_agent_execute_sql_rejects_business_table_in_metadata_db(dbSession) -> None:
    # PORDER 是元数据库里的 seed 业务表 ⇒ 拒绝（TABLE_NOT_IN_DATASOURCE）
    ...
```

- [ ] **Step 2: RED** → **Step 3: 实现**

- `_dispatchSingleTool` 加参数；身份来源 = Agent run 记录的 `user_id`（`agent_runtime_service.py:782` 有 `user_id`）+ `datasourceId`；
- `list_tables`/`describe_table`/`sample_rows`/`list_joins` 返回前按授权过滤（经「本体类 → 物理表」映射）；
- **元数据库路径**：`execute_sql`/`sample_rows` 目标表须在元数据库**自有表**白名单（`schema_cache` 登记集合之外 ⇒ `is_error` + `{"error":"TABLE_NOT_IN_DATASOURCE"}`）；
- `agent_tools_procurement.py` 走 adapter ⇒ 已被 Task 3 守卫覆盖，只核对 datasourceId。

- [ ] **Step 4: GREEN + 回归**（`test_agent_tool_acl.py` + Agent 既有测试）
- [ ] **Step 5: Commit**

```bash
git add backend/app/services/agent_runtime_service.py backend/app/services/agent_tools_nl2sql.py \
  backend/app/tests/integration/test_agent_tool_acl.py
git commit -m "feat(perm): Agent 工具层身份贯通 + 元数据库表白名单（拒绝 seed 业务表副本）"
```

---

### Task 5 (P1b): seed 业务表迁 `business` schema

**Files:**
- Modify: `backend/scripts/seed_data_quality_realdata.py`（`:102` 改用 `business` schema）
- Modify: `backend/app/services/agent_tools_nl2sql.py`（若表名解析需按 schema 过滤）
- Test: `backend/app/tests/integration/test_metadata_business_isolation.py`（新建）

**Interfaces:**
- Produces: 元数据库 `public` schema 不再含 `PORDER`/`BPSUPPLIER`/`PORDERQ`；业务表在 `business` schema；数据质量脚本仍可跑（它自己按 schema 名引用）

- [ ] **Step 1: 写失败测试**（断言元数据库 public 无 PORDER；`business` schema 有；Agent `execute_sql` 查 PORDER 被拒）
- [ ] **Step 2: RED** → **Step 3: 实现**（脚本改 schema；必要时同步脚本内的 SQL 引用；**本地已有数据需一次性迁移说明**写进脚本 docstring）
- [ ] **Step 4: GREEN** → **Step 5: Commit** `feat(perm): 本地 seed 业务表迁 business schema，与元数据库 public 隔离`

---

### Task 6 (P5): 管理 API + 审计 + 前端

**Files:**
- Create: `backend/app/api/v1/data_permission.py`
- Modify: `backend/app/api/v1/datasource.py`（+ `PATCH /{id}/table-acl`）
- Modify: `backend/app/main.py`、`backend/app/tests/_testapp.py`（双注册）
- Create: `frontend/src/api/dataPermission.ts`、`frontend/src/components/datasource/TableAclPanel.tsx`
- Modify: `frontend/src/pages/`（数据源编辑页加「表权限」Tab）、`frontend/src/i18n/{zh-CN,en-US}.ts`
- Test: `backend/app/tests/integration/test_data_permission_api.py`、`frontend/src/tests/DataPermission.test.tsx`（新建）

**Interfaces:**
- Produces API:
  - `PUT /api/v1/data-permissions/users/{id}` body `{datasourceId, tables[]}`（set-replace）
  - `PUT /api/v1/data-permissions/roles/{id}`、`/organizations/{id}` 同构
  - `GET /api/v1/data-permissions?datasourceId=`（admin）
  - `DELETE /api/v1/data-permissions/{id}`（admin）
  - `GET /api/v1/data-permissions/effective?datasourceId=`（any ⇒ `{fullAccess, tables[]}`）
  - `PATCH /api/v1/datasources/{id}/table-acl` body `{enabled}`（admin）

- [ ] **Step 1: 写失败测试**（后端：三主体 set-replace / effective 并集 / 404 / 表名不在 schema_cache ⇒ 400 / 审计行；前端：5 用例）
- [ ] **Step 2: RED** → **Step 3: 实现**
  - 写路径复用 `api/v1/rbac_grant.py:19` 的共享助手范式（主体合法性校验 + 表名归一 + schema_cache 校验 + 审计）；
  - 前端「表权限」Tab：**按主体分组**（角色/用户/组织三组），并集语义提示文案；
- [ ] **Step 4: GREEN + 回归** → **Step 5: Commit** `feat(perm): 表权限管理 API + 前端授权矩阵（按主体分组）`

---

### Task 7 (P4): 召回层纵深 + 披露

**Files:**
- Modify: `backend/app/services/recall_datasource_filter.py`（+ `filterClassesByAuthorizedTables`）
- Modify: `backend/app/services/chat_recall.py:314`、`chat_service.py:1037`、`chat_multistep.py:536`、`research_agent_execution.py:46`（接入）
- Test: `backend/app/tests/unit/test_recall_table_acl.py`（新建）

**Interfaces:**
- Produces: `filterClassesByAuthorizedTables(classes, allowedTables, *, fullAccess) -> tuple[list[Any], list[str]]`；`recallInfo` 增 `tableAclFiltered` / `tableAclSkipped`（`no_datasource`/`acl_disabled`/`acl_unavailable`）

- [ ] **Step 1: 写失败测试**（过滤正确 + 三态披露 + 未命中不被当作安全边界）
- [ ] **Step 2: RED** → **Step 3: 实现**（4 个召回入口接入；注释写明「本层非安全边界」）
- [ ] **Step 4: GREEN + A5 回归**（`--run` 不退步，hit@3 ≥ 0.933）
- [ ] **Step 5: Commit** `feat(perm): 召回层按授权表过滤（纵深第二层）+ 三态披露`

---

### Task 8 (P6): 集成验收 + 灰度演练 + 文档

**Files:**
- Create: `backend/app/tests/integration/test_table_acl_end_to_end.py`
- Modify: `Harness/wiki/`（新增数据权限页或并入 `data-model.md`）、`Harness/changes/`（发版记录）

- [ ] **Step 1: 端到端验收测试**（真实 PG + 业务库替身；口径见 spec §16）
  1. `table_acl_enabled=true` + 只授权 PORDER ⇒ NL2SQL 查 BPSUPPLIER ⇒ 403；
  2. 同源未开开关 ⇒ 同查询通过；
  3. Agent `execute_sql` 查禁表 ⇒ `is_error`；`list_tables` 不含禁表；
  4. 确定性路径（到货跟踪）引用禁表 ⇒ 403 含表名；
  5. 三主体并集；
  6. L0：不可见数据源 ⇒ 列表不含 + 会话创建 403；
  7. 元数据库断开 ⇒ 503 不放过；
  8. 撤销授权 ≤60s 生效。
- [ ] **Step 2: 灰度演练**（单源开开关 + 内部账号验证 + 关开关回退）
- [ ] **Step 3: 文档**（wiki 数据权限页：模型/决策/边界/误用禁止项；`Harness/changes/` 发版记录）
- [ ] **Step 4: Commit** `docs(perm): 数据权限 wiki + 发版记录 + 端到端验收`

---

## 验证清单

- [ ] 后端全量相关套件 + 新增单测/集成（真实 PG）
- [ ] `alembic downgrade 0200 → upgrade head` round-trip + `alembic check` 无新 drift
- [ ] A5 `--run` 不退步（hit@3 ≥ 0.933）
- [ ] 前端全量 + tsc
- [ ] ruff 只查改动文件
- [ ] 端到端 8 项验收全绿
- [ ] wiki + 发版记录

## 明确不做

行级过滤（`row_filter`）、列级脱敏、按数据域授权、文档知识库权限（走 `document_clearance`）、
多进程即时撤销广播（TTL 60s 接受）、`GET /datasources/{id}/tables` 新端点（复用 `/schema`）。

## 关键陷阱（写给实现者）

1. **`subject_id` 是 PK 不是 code** —— `CurrentUser.roles` 是 code 字符串，授权解析必须自行 join
   `UserRole→Role.id` / `UserOrganization→Organization.id`（照 `permission_service.py:160-200`）。
2. **scope 缺失 ⇒ fail-closed**，不得推断为 system（否则忘设 scope 的新入口直接放行）。
3. **`execute_read_only` 有 3 个实现**（`business_db_pool.py:476` 是 Protocol、`:559/:639` 是实现）——
   只改两个实现体；守卫从 adapter 自持的 ds.id 取 datasourceId。
4. **`get_adapter` 9 个调用点**必须传对 datasourceId（传错 ⇒ 查错源授权集 ⇒ 越权）。
5. **表名归一不得自造** —— 必须与 `buildSchemaTableIndex` 同口径（仓内曾 4 份重复实现）。
6. **CTE 别名不是表** —— `WITH x AS (...) SELECT * FROM x` 只应抽到真实表。
7. **`table_name IS NULL` 在 UNIQUE 里不互斥** ⇒ 必须部分唯一索引补。
8. **`documents.py` / `chat_service.py` 已是 800+ 行** —— 新逻辑放独立模块，不加重这些文件。
9. **stub 模式**：`AUTH_MODE=stub` 下 `getCurrentUser` 默认 roles ⇒ L0 列表过滤在 stub 下要用真实 DB roles
   （stub 头命中 DB 用户时加载 DB roles，`:185`），别只看头里的角色串。
10. **菜单权限的既有洞**：`visible_roles` 是**逗号串**，解析用 `parse_role_codes`（`domain/role_codes.py`），
    新代码不要自己 split。
