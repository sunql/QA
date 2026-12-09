# 数据权限：数据源 → 表级访问控制 —— 设计

## 0. 文档定位

把现有「菜单权限」的**多态主体 + 三主体合集**语义下沉到**数据**维度：
`用户 → 数据源 → 表`。同时修复两个**已核实的现存缺口**（本设计把修复列为
前置依赖，不作为"已有能力"假设）：

1. **数据源可见性（L0）在服务端没有强制**——`data_source.visible_roles` 目前只被
   前端与首页统计消费，查询入口只校验 `is_active`；
2. **Agent 工具层与确定性 SQL 路径可绕过任何 schema 层过滤**——`execute_sql`
   直接执行任意只读 SQL，且工具层拿不到 user。

> 本文所有结论均基于 2026-12-09 `main @ 42768e95`（alembic 0199）实测，带 `file:line`。

## 1. 现状核实（对原方案的事实修正）

| # | 原方案假设 | 实测结论 | 证据 |
|---|---|---|---|
| 1 | L0 数据源可见性「已有」 | ❌ **服务端未强制**，只在首页统计与前端下拉生效 | `home_dashboard_service.py:100-132`（唯一后端消费）；前端 `VisibleRolesSelect.tsx`；查询入口 `chat_service.py:1033` 只有 `ensureDatasourceActive`（is_active） |
| 2 | schema 注入 = 表清单，`filterSchema(schema_data)` | ❌ schema 文本从**本体类**渲染，签名是 `renderSchemaText(classes: list[Any])` | `semantic_schema_gate.py:100` |
| 3 | 拦截点 = schema 注入 + SQL Guard + 执行（三处） | ⚠️ 不完整：**69 处** `execute_read_only` 是**业务库**统一漏斗；但通用 Agent 工具的 2 处 `session.execute(text(...))` 打的是**元数据库 PG**，不构成业务表越权（详见 §5.4 / §9.1 复核修正） | `business_db_pool.py:476/559/639`；`agent_tools_nl2sql.py:249/275`；`agent_runtime_service.py:111` |
| 4 | `handle_execute_sql` 受 schema 过滤约束 | ❌ 工具层**完全没有 user / datasourceId**，`dispatch_tool_call(session, pinnedReleaseId)` 无身份；`handle_list_tables` 返回全本体表 ⇒ Agent 能看到无权访问的表名 | `agent_tools_nl2sql.py:534-541`、`:101-133` |
| 4b | （复核新增）业务数据只在业务库 | ❌ **元数据库 PG 里存在业务表副本**：`scripts/seed_data_quality_realdata.py` 在 `qa_metadata.public` 建 `PORDER`(19 行)/`BPSUPPLIER`/`PORDERQ` ⇒ 本地 Agent `execute_sql` 可直查业务表，不经业务库路由 | `scripts/seed_data_quality_realdata.py:1-14,102`；实测 `qa_metadata.public.PORDER` |
| 5 | 表名可从 SQL 里直接比对 | ⚠️ 需处理 CTE / 别名 / 三段式 / 引号；**归一必须复用** `buildSchemaTableIndex`（仓内曾 4 份重复实现，已收敛） | `schema_table_index.py`；`recall_datasource_filter.py:31-57` 的口径说明 |
| 6 | 需新增 `GET /datasources/{id}/tables` | ⚠️ 已有 `GET /{id}/schema`(`datasource.py:143`) 与 `/{id}/schemas`(`:221`)，过滤现有响应即可 | — |

**已核实可复用的既有资产**：`PermissionGrant` 多态主体（`models/rbac.py:225-243`）、
`PermissionResourceType` 预留枚举（`domain/enums.py:466-476`）、
`permission_service.py:10-12` 明确写出复用意图、`_composeEffective`（`:65`）、
`buildSchemaTableIndex`、`applyDatasourceRecallFilter` 的三态披露范式
（`recall_datasource_filter.py:98-140`）、ContextVar 身份范式（`api/mcp_auth.py:12-27`）、
`sqlglot>=30`（`pyproject.toml:24`）。

## 2. 目标 / 非目标

**目标**
1. `data_permission_grant`：按 (主体, 数据源, 表) 授权，多态主体 + 合集语义
2. **执行层强制**：该数据源下任何 SELECT 只要引用未授权表 ⇒ 拒绝（唯一安全边界）
3. **L0 补强**：数据源可见性在服务端生效（列表过滤 + 入口守卫）
4. **Agent 工具接入**：`list_tables/describe_table/sample_rows/execute_sql` 全部受控
5. 纵深第二层：召回层按授权表过滤候选本体类（体验层，减少幻觉到禁表）
6. 管理 API + 前端「表权限」Tab；审计与可观测

**非目标**
行级过滤（`row_filter`）、列级脱敏、按数据域/业务对象授权、
Milvus/文档知识库的权限（文档走 `document_clearance`，两套互不影响）。

## 3. 关键决策

| 决策点 | 结论 | 理由 |
|---|---|---|
| **默认策略** | **源级开关 `data_source.table_acl_enabled`（默认 false）**；开 ⇒ **fail-closed**（无授权行 = 无表权限）；关 ⇒ 完全现行行为 | 原始设想的「无授权行 = 全开」等于没做；而全局 fail-closed 会让存量部署一夜断服。源级开关同时满足灰度与安全 |
| **强制点** | **执行层**（`execute_read_only` + 3 个直连点）为唯一安全边界；召回层过滤仅纵深 | schema 过滤对 Agent/确定性 SQL 无效 |
| **身份传递** | ContextVar `RequestScope`（`scopeKind ∈ user\|system`，含 userId/roles/datasourceId）；HTTP 依赖注入设置、作业入口显式设置 | 69 个调用点不逐个改签名；`mcp_auth.py` 已有同款范式 |
| **系统内部 SQL** | 必须**显式** `scopeKind=system`（仅内部代码可设；HTTP 一律 `user`） | 靠"没有用户就是系统"来推断＝越权后门 |
| **表名归一** | 复用 `buildSchemaTableIndex`（裸名 ∪ owner 限定名，`.upper()`） | 与召回过滤/漂移检测同口径，防分叉 |
| **SQL 表抽取** | `sqlglot`：`exp.Table` 取表、排除 CTE 定义与别名、三段式取后两段归一 | 手写切词必错 |
| **admin** | `roles` 含 `admin` ⇒ 全量旁路（与菜单权限一致） | — |
| **授权主体** | **三主体全支持**（USER / ROLE / ORGANIZATION），语义与菜单权限**完全同构**：三主体对同一 (数据源, 表) 取**并集** ⇒ 用户经任一维度授权即可访问 | `GrantSubjectType`（`domain/enums.py:452-459`）；`permission_service.py:5-8`；三套共享写入助手 `api/v1/rbac_grant.py:19` |
| **未绑定本体类（`source_table IS NULL`）** | 召回保留、执行层不受影响（无物理表），**不得**因权限过滤而误杀 | 现网存在 `source_table` 为 NULL 的类 |

## 4. 威胁模型（明确防什么、不防什么）

**防**：普通用户通过 NL2SQL / Agent / 功能接口读取**未授权表**；用户通过 API 直取
未对其可见的数据源；配置错误导致的"静默全开"。

**不防**：`admin` 角色（设计上旁路）；已授权表的行级数据（非目标）；
应用层之外直连业务库（网络层职责）；LLM 幻觉（幻觉到禁表会被执行层拒绝，
这是纵深第二层要减少的噪音而非安全依赖）。

## 5. 数据模型（迁移 `0201`）

> ⚠️ **迁移号说明（2026-12-09 复核修正）**：仓库已有 `0200_doc_entity_relation_candidate.py`
> （当前 head），本设计改用 **`0201`**。实施前以 `alembic heads` 实测为准。

### 5.1 新表 `data_permission_grant`

```python
class DataPermissionGrant(Base, TimestampMixin):
    """数据权限授予（多态主体，与 PermissionGrant 同构）。

    粒度：主体 → 数据源 → 表。subject_id 为对应主体表 PK（无物理 FK，
    多态引用，service 层校验合法性——与 permission_grant 同惯例）。
    """
    __tablename__ = "data_permission_grant"

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    subject_type: Mapped[str] = mapped_column(String(16), nullable=False)
    subject_id: Mapped[int] = mapped_column(BigIntFk, nullable=False)
    datasource_id: Mapped[int] = mapped_column(
        BigIntFk, ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    # 表名（存**归一后**的大写裸名，见 §6）。NULL = 该数据源全表
    table_name: Mapped[str | None] = mapped_column(String(128), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "subject_type", "subject_id", "datasource_id", "table_name",
            name="uq_data_permission_scope",
        ),
        CheckConstraint(
            "subject_type IN ('USER','ROLE','ORGANIZATION')",
            name="ck_data_permission_subject_type",
        ),
        Index("ix_data_permission_ds", "datasource_id"),
    )
```

> ⚠️ PG 对 `NULL` 的 UNIQUE 语义是"互不相等"⇒ `(X, NULL)` 可重复插入。
> 必须用 **部分唯一索引** 补齐：`UNIQUE (subject_type, subject_id, datasource_id)
> WHERE table_name IS NULL`。否则"全表授权"可以重复 N 行（幂等性丢失）。

### 5.2 `data_source` 加一列

`table_acl_enabled: Boolean NOT NULL DEFAULT false`（ORM 侧 `server_default=sa.false()`）。
`NULLABLE_FIELDS` 机制（`datasource_service.py:172-180`）不受影响。

### 5.3 `data_source.visible_roles` 语义不变

NULL/空 = 全员可见（向后兼容），**但从此在服务端生效**（§8）。

### 5.4 元数据库 ≠ 业务库：两条数据边（**2026-12-09 复核新增**）

**实测事实**（`main @ 9b67f8b0`）：

| 数据边 | 载体 | 内容 |
|---|---|---|
| **元数据库 PG**（`qa_metadata`） | `app/infrastructure/database.py` 的 `getSessionFactory()` | 本体、菜单、权限、**以及本地 seed 的业务表副本** |
| **业务库**（生产 Oracle THBI / 其他） | `app/infrastructure/business_db_pool.py` 的 adapter | 生产真实业务表 |

⚠️ **元数据库 PG 里存在业务表**：`scripts/seed_data_quality_realdata.py` 在
`qa_metadata` 的 `public` schema 建了 Sage X3 风格的 `PORDER`（19 行）/ `BPSUPPLIER` /
`PORDERQ` 并灌数据（用于数据质量真实验证）。这些表在 `data_source` 里有**独立的
Oracle 连接配置** ⇒ **同一份业务语义数据在两个库各有一份，走完全不同的连接路径**。

**对本设计的三条影响**：

1. **§7 的表级守卫挂在业务库 adapter 上 ⇒ 对元数据库里的业务表副本无效**。
   Agent 的 `execute_sql`（`agent_tools_nl2sql.py:275`，走元数据库 session）
   **能直接查到 `PORDER`** —— 生产无此问题（业务表只在 Oracle），但**开发/测试环境
   是真实的越权面**：本地开发者的 Agent 读到 seed 的业务数据，不经任何数据源路由。
2. **决策（建议）**：把本地 seed 的业务表迁到 `business` schema（该脚本已支持
   `business` schema，只是 `:102` 处改用了 `public`），与元数据库 public 隔离；
   同时在 Agent 读工具上加一条**显式拒绝**：目标表不在 `schema_cache` 登记集合内 ⇒
   `is_error` + `{"error":"TABLE_NOT_IN_DATASOURCE"}`。
   ⇒ 元数据库路径只允许查**元数据库自有表**（本体/治理/文档索引），
   业务数据一律走业务库 adapter（那里有 §7.4 的表级守卫 + L0）。
3. **元数据库路径不需要表级权限**（它是平台自有数据），但**需要 §8 的 L0**：
   数据源可见性仍应在入口层强制（用户在会话里选了不可见的数据源 ⇒ 拒绝），
   与"表在哪个库"无关。

**验收项**：新增测试——Agent `execute_sql` 查 `PORDER`（元数据库副本）⇒
`TABLE_NOT_IN_DATASOURCE` 拒绝；查 `menu_config` ⇒ 允许（平台自有表）。
本地 seed 脚本改为 `business` schema 后，`PORDER` 不再出现在元数据库 public。

## 6. 表名归一与 SQL 表抽取（共享纯函数）

### 6.1 归一（`app/services/data_table_keys.py`，新）

```python
def normalizeTableName(raw: str) -> str | None:
    """'MAIN_DATA.PORDER' / 'porder' / '"PORDER"' → 'PORDER'；脏值 → None。"""
    # 去引号、去空白、取最后一段、.upper()

def normalizeGrantSet(grants: Iterable[str | None]) -> tuple[frozenset[str], bool]:
    """授权行 → (表名集合, 是否全表)。None 出现 ⇒ full_access=True。"""
```

必与 `buildSchemaTableIndex` 的 key 形态一致（裸名 ∪ owner 限定名、全大写）——
**单测需交叉断言**：同一份 `schema_data` 经两者产出的 key 集合互相包含。

### 6.2 SQL 表抽取（`extractReferencedTables(sql, dialect) -> frozenset[str]`）

- `sqlglot.parse_one(sql, read=dialect)` → `find_all(exp.Table)`；
- **排除** CTE 名（**作用域 + 引号感知**）：只跳过在该位置**确实可见**的 CTE 引用
  —— 非递归 CTE 在自身 body 内不可见（同名引用是真实表）；CTE body 内可见「更早
  定义的别名」（`WITH RECURSIVE` 另含自身），主查询可见全部别名；未引号标识符按
  方言折叠（PG/MySQL→小写、Oracle→大写），带引号保留原样。**无法证明是 CTE 的
  引用一律保留**（宁可误拒不可漏放；空集不得由误排产生 ⇒ 授权绕过）；
- 三段式 `db.schema.table` 取 `schema.table` 两段参与归一（`db` 段不参与，因 Oracle 无跨库）；
- 解析失败（方言不支持）⇒ **fail-closed**：抛 `TableAclUnavailable`（不得放行）；
- 方言映射：`data_source.type` → sqlglot `read`（oracle/mysql/postgres 已有 `nl2sql_dialects.py` 可参考）。

## 7. 执行层强制（唯一安全边界）

### 7.1 身份载体

```python
# app/infrastructure/request_scope.py（新）
@dataclass(frozen=True)
class RequestScope:
    scope_kind: Literal["user", "system"]
    user_id: int | None
    roleCodes: tuple[str, ...]
    datasource_id: int | None

_currentScope: ContextVar[RequestScope | None] = ContextVar("requestScope", default=None)
```

- **HTTP**：FastAPI 依赖（挂在所有需要数据访问的路由族）set；请求结束 reset（照
  `mcp_auth.py` 的 Token set/reset 范式）。
- **作业进程**（`agent-orchestration-worker`、document-worker）：任务开始时用
  run 记录的 `user_id` 显式 set；**无用户的后台任务显式 `scopeKind="system"`**。
- **测试**：fixture 显式 set，禁止默认值放行。

### 7.2 守卫（`app/services/data_access_guard.py`，新）

```python
async def assertTablesAllowed(
    *, session: AsyncSession, datasourceId: int | None, sql: str
) -> None:
    """执行前校验。scope=system ⇒ 直接返回（显式豁免）。
    scope=user ⇒ 读 data_source.table_acl_enabled：
      false ⇒ 仅 L0（§8）不校验表；
      true  ⇒ 取用户在该源的有效授权集（§7.3），引用表 ⊆ 授权集，
               否则 raise TableAccessDenied(table, datasourceId)。
    任一环节读失败 ⇒ raise TableAclUnavailable（fail-closed）。"""
```

### 7.3 授权解析（`DataPermissionService.resolveEffective`）

```
1) roles 含 admin ⇒ has_full_access=True（旁路）
2) 取三主体授权行：
   USER(subject_id=user_id) ∪ ROLE(subject_id ∈ user.roles)
   ∪ ORGANIZATION(subject_id ∈ user.orgs)
3) 任一 table_name IS NULL ⇒ has_full_access=True
4) 否则 allowedTables = normalize(所有 table_name)
```
- 进程内缓存：`(user_id, datasource_id)` → 结果，**TTL 60s**；
  授权变更（§12 写路径）递增 `data_permission_grant` 的版本戳（复用 `system_config`
  或独立 `acl_version` 行）使缓存失效 —— 或最简：TTL 60s + 写后主动清本进程缓存，
  多进程最坏延迟 60s（**设计接受**，见 §18 挂账）。

### 7.4 接入点（4 处，一个实现）

| 位置 | 改法 |
|---|---|
| `business_db_pool.py:559/639` 两个 `execute_read_only` 实现 | 函数体首行 `await assertTablesAllowed(...)`（datasourceId 由 adapter 自身持有） |
| `agent_tools_procurement.py:428/561` | **走 adapter 的 `execute_read_only` ⇒ 已被上一行自动覆盖**，只需确认 `datasourceId` 传递正确（§9.3） |
| `ops_dashboard_service.py:186` | 显式 `scopeKind=system`（内部运维 SQL；查的是**元数据库**，表级权限不适用） |
| `agent_tools_nl2sql.py:249/275` | **不接业务库 adapter ⇒ 不在业务表漏斗上**；其 `session` 是元数据库 PG（§9.2），按 §5.4 单独决策 |

> **69 个 `execute_read_only` 调用点零改动** —— 这正是把守卫放在实现层而非调用点的原因。
>
> ⚠️ **实施清单**：`get_adapter(datasourceId, ds)` 有 9 个调用点
> （`research_hypothesis_adapter.py:696` 定义），守卫从 adapter 自身取 datasourceId ⇒
> **每个调用点必须传对 datasourceId**，否则守卫会查错源的授权集（越权）。
> 实施时逐个核对并用守卫清单测试钉住。

## 8. L0 数据源可见性服务端强制（专题解决方案）

### 8.1 现状
`visible_roles` 只在首页统计与前端生效；`GET /datasources`（`datasource.py:69`）全量返回；
查询入口只查 `is_active`（`chat_service.py:1033`、`research.py:367` 等）。

### 8.2 方案（三层，按成本从低到高）

1. **列表过滤**：`GET /datasources` 按当前用户 roles 过滤（`NULL`/空 = 全员可见；
   `admin` 恒可见）。前端不再承担过滤职责，但保留现有展示逻辑（防御性）。
2. **入口守卫**：新增 `assertDatasourceVisible(user, ds)`（复用 `home_dashboard_service`
   的判定规则，抽成共享纯函数 `isDatasourceVisible(visibleRoles, roleCodes, isAdmin)`），
   在**所有** `datasourceId` 入口调用。已枚举入口：
   - `chat_service.py:1033`（会话创建，已有 `ensureDatasourceActive` 处只加一行）
   - `research.py:367`（研究会话）
   - `procurement_analytics.py:187`、`procurement_bindings.py`、`data_quality.py`、
     `local_import.py`（实施时逐个枚举，用守卫清单测试钉住）
   - Agent run 入口（编排创建时记录 datasourceId，工具守卫同样校验）
3. **执行层兜底**：`assertTablesAllowed` 内先做 L0（`table_acl_enabled=false` 时也做），
   使任何新入口漏接时仍被拦（纵深第三层）。

**系统域例外（显式）**：`scopeKind="system"` 的调用点**同时跳过 L0 与表校验**——
这包括 schema 内省、漂移检测、ops dashboard、无用户的定时作业。豁免只能由内部代码
显式设置（§7.1），HTTP 请求一律 `user`；豁免清单以常量集中声明并由单测钉住，
新增系统调用点必须显式加入清单（否则守卫 fail-closed）。

> **判定规则单一来源**：`isDatasourceVisible()` 纯函数，首页统计改调它，
> 避免"首页说不可见、查询却能跑"的两套口径。

### 8.3 错误码
`DATASOURCE_ACCESS_DENIED` → 403（`PermissionDeniedError` 既有链路）。

## 9. Agent 工具层改造（专题）

### 9.1 现状问题（**2026-12-09 复核修正**）

> ⚠️ **原判修正**：上一版把 `agent_tools_nl2sql.py` 的 `handle_execute_sql` 列为
> "直连业务库、绕过漏斗"——**实测不成立**。该 handler 的 `session` 是
> **元数据库 PG**（`agent_runtime_service.py:111` 的 `run(session,…)` ←
> `chat_domain.py:330` 传入的元数据库 session），该文件只 import
> `_assert_read_only`（`:29`）、**不接业务库 adapter** ⇒ 它根本打不到
> Oracle 业务库，不构成业务表越权路径。

**修正后的问题清单**：

| 路径 | 打哪个库 | 是否需要改 |
|---|---|---|
| `agent_tools_nl2sql.py`（通用 NL2SQL 工具：`list_tables`/`describe_table`/`sample_rows`/`execute_sql`/`list_joins`） | **元数据库 PG** | 见 §5.4（元数据库边界），**不属业务表漏斗** |
| `agent_tools_procurement.py:428/561`（采购 Agent 工具） | **业务库 adapter**（`:314-323` `_adapterFor(dsId, ds)` → `procurement_datasource.adapterFor`） | ✅ 已被 §7.4 漏斗自动覆盖，只需核对 datasourceId |
| `dispatch_tool_call(tool_call, *, session, pinnedReleaseId)` | — | **无身份**（`:534-541`）⇒ 需线程化（§9.2） |

仍然成立的问题：
- `dispatch_tool_call` 无 user / 无 datasourceId ⇒ 工具层无法做「按用户授权」的输出过滤；
- `handle_list_tables` 返回**全本体表**（`:101-133`）⇒ Agent 能看到用户无权访问的表名；
- `_dispatchSingleTool`（`agent_runtime_service.py:683`）签名同样无身份。

### 9.2 方案

1. **显式线程身份**（不走隐式推断）：`_dispatchSingleTool(..., userId, roles, datasourceId)` →
   `dispatch_tool_call(..., userId, roles, datasourceId)` → handlers。
   调用链只有一条（`agent_runtime_service.py:734`），改造面小；Agent run 记录本身有
   `user_id`（`:782`）；`datasourceId` 从 run 记录取。
2. **`list_tables` / `describe_table` / `sample_rows` / `list_joins`**：
   返回前按授权表集过滤（授权 = 该用户 × 该 run 的数据源）。未授权表不出现在候选里
   （体验层），执行层守卫兜底（边界）。**注：这些工具读的是元数据库的本体类，
   授权判定需要经 §5.4 的「本体类 → 物理表」映射后再比对**。
3. **`agent_tools_procurement.py`**：不改执行路径（走 adapter ⇒ 已被 §7.4 覆盖），
   只核对 datasourceId 传递正确；工具返回的表清单同样按授权过滤。
4. **工具调用失败语义**：授权拒绝返回 `is_error=True` +
   `{"error":"TABLE_ACCESS_DENIED","tables":[...]}`，LLM 可据此改写查询（不会 500）。

### 9.3 实施清单（Agent 层）

| 项 | 动作 |
|---|---|
| `_dispatchSingleTool` 签名 | 加 `userId` / `roles` / `datasourceId`（来源：Agent run 记录） |
| `dispatch_tool_call` 签名 | 同上；下传 handlers |
| 4 个读工具 handler | 返回前按授权过滤表清单 |
| `agent_tools_procurement.py` | 核对 `_adapterFor(dsId, ds)` 的 dsId 与 run 记录一致（9 个 `get_adapter` 调用点逐一核） |
| 豁免清单常量 | 新增系统调用点须显式加入（§7.1） |

## 10. 确定性 SQL 路径（自动覆盖 + 例外清单）

已核实：所有确定性 SQL 服务都经 `execute_read_only` ⇒ **§7.4 一处守卫自动覆盖**：

`delivery_tracking_sql.py`、`kpi_sql_compiler.py`、`pending_delivery_query.py:573/578`、
`procurement_chase_lookup.py:119`、`agent_tools_procurement.py:428/561`、
`ontology_join_health_service.py:173`、`feature_compute_service.py:87`、
`procurement_analytics.py:164/269/274`、`research_sql_runner.py:95`。

**但需产品决策**：受限用户打开"到货跟踪 Copilot"时，SQL 引用的表未授权 ⇒ 执行层 403。
推荐：**执行层 403（fail-closed）+ 功能入口按授权隐藏**（前端按
`GET /data-permissions/effective` 判断该功能所需表是否可达，不可达则不显示入口）。
单纯 403 而不藏入口会造成"功能在但一点就报错"的体验事故。

## 11. 召回层纵深第二层（体验层，非边界）

在 `recall_datasource_filter.applyDatasourceRecallFilter`（`:98`）之后追加同级谓词：

```python
def filterClassesByAuthorizedTables(
    classes: list[Any], allowedTables: frozenset[str], *, fullAccess: bool
) -> tuple[list[Any], list[str]]:
    """保留 source_table 为空或 ∈ allowedTables 的类；返回 (保留类, 被滤表名)。"""
```

- 接入 4 个既有召回入口：`chat_recall.py:314`、`chat_service.py:1037`、
  `chat_multistep.py:536`、`research_agent_execution.py:46`；
- **披露**：`recallInfo` 增加 `tableAclFiltered` / `tableAclSkipped`（`no_datasource` /
  `acl_disabled` / `acl_unavailable`），沿用三态披露范式，杜绝静默丢召回；
- 该层**未命中不得视为安全**（§7 才是边界），文档与注释必须写明。

## 12. API 设计

```
GET    /api/v1/data-permissions?datasourceId=&subjectType=&subjectId=   admin
POST   /api/v1/data-permissions                                          admin  body {subjectType, subjectId, datasourceId, tableName?}
DELETE /api/v1/data-permissions/{id}                                     admin
GET    /api/v1/data-permissions/effective?datasourceId=                  any   → 当前用户 {fullAccess, tables[]}
PATCH  /api/v1/datasources/{id}/table-acl                                admin  body {enabled:bool}（开关）
```

- **主体维度三套写入**（与菜单权限同构）：沿用 `api/v1/rbac_grant.py:19` 的共享助手范式，
  提供 `PUT /data-permissions/users/{id}`、`/roles/{id}`、`/organizations/{id}`
  （**set-replace** 语义：整组替换该主体在该数据源下的授权表集合）
  + `GET /data-permissions`（按 subjectType/subjectId 查询，admin）
  + `DELETE /data-permissions/{id}`（单条撤销，admin）
  + `GET /data-permissions/effective?datasourceId=`（当前用户的并集结果，any）；
- **并集语义的后果（必须写进 UI 与文档）**：ROLE 授了表 A、USER 授了表 B ⇒
  该角色成员**同时**可见 A 与 B（**不是**「用户授权覆盖角色」）⇒ 授权矩阵**按主体分组展示**，
  否则管理员会误判覆盖关系；
- 写路径：主体合法性校验（`USER`/`ROLE`/`ORGANIZATION` 存在）、表名归一后存储，
  若 `table_acl_enabled=true` 且 `tableName` 不在该源 `schema_cache` ⇒ 400（防拼写错）；
- 审计：`AuditService` 记录 ACTION=GRANT/REVOKE（与 `permission_grant_updated` 同构）；
- 授权表候选：复用 `GET /datasources/{id}/schema` 的 `schema_cache` 响应（不新开端点）；
- 路由**双注册** `main.py` **和** `tests/_testapp.py`（仓库已知坑）。

## 13. 前端

| 改动 | 说明 |
|---|---|
| 数据源编辑页 | 新增「表权限」Tab：开关 + 授权矩阵（**按主体分组**：角色 / 用户 / 组织三组，各自表多选，候选来自 `/schema`）；
| 授权矩阵展示 | **并集语义提示**：同一人经多主体授权时取并集，UI 需标明「角色授权 + 用户例外 = 并集」，避免误以为用户授权覆盖角色 |
| 数据源下拉 | 由服务端过滤（§8.1），前端不再自行过滤（保留防御性显示） |
| 功能入口 | 按 `/data-permissions/effective` 隐藏不可达功能（§10 产品决策） |
| 类型 | `types/dataPermission.ts` |

## 14. 审计与可观测

- 授权变更：审计行（who/what/when/前后快照）；
- 拒绝事件：结构化日志 `event=TABLE_ACCESS_DENIED user= ds= tables=` + 计数器
  （home dashboard 可加"权限拒绝 TopN"块，非本批必须）；
- 召回披露：§11 两个字段；
- 守卫豁免：`scopeKind=system` 的调用点清单（代码内常量 + 单测钉住，防随意扩散）。

## 15. 错误处理矩阵

| 场景 | 行为 |
|---|---|
| 表未授权 | 403 `TABLE_ACCESS_DENIED`（含表名列表，便于排障；不含 SQL 原文） |
| 数据源不可见 | 403 `DATASOURCE_ACCESS_DENIED` |
| 元数据库不可用（读授权失败） | **503 `TABLE_ACL_UNAVAILABLE`**（fail-closed；不静默放行） |
| SQL 方言解析失败 | 503 `TABLE_ACL_UNAVAILABLE`（fail-closed） |
| 源 `table_acl_enabled=false` | 不校验表（仅 L0），行为与上线前一致 |
| admin | 旁路 |
| Agent 工具被拒 | `is_error=True` + 错误体（不中断 run，LLM 可改写） |

## 16. 测试策略与验收

**单测**：归一函数（裸名/限定名/引号/脏值）、SQL 抽取（CTE/别名/三段式/UNION/子查询）、
授权合集解析（三主体并集、admin 旁路、NULL 全表、空集）、`isDatasourceVisible` 纯函数。

**集成（真实 PostgreSQL 元数据库 + 业务连接伪替身）**：
> 口径说明：元数据库必须是真实 PostgreSQL（仓库硬规则）；业务库是生产 Oracle，
> 本地不可达 ⇒ 业务侧用适配器替身（记录收到的 SQL 并返回固定行），
> 这样"守卫拦在哪一步、是否放行"可被断言，而无需真实 Oracle。
1. `table_acl_enabled=true` + 只授权 `PORDER` ⇒ NL2SQL 查 `BPSUPPLIER` ⇒ 403；
2. 同源未开开关 ⇒ 同上查询通过（向后兼容）；
3. Agent `execute_sql` 查禁表 ⇒ `tool is_error`；`list_tables` 不含禁表；
4. 确定性路径（到货跟踪）引用禁表 ⇒ 403 且错误体含表名；
5. 三主体授权并集：仅 ROLE 授权即可查询；
6. L0：未授权数据源 ⇒ 列表不含 + 会话创建 403；
7. 元数据库断开 ⇒ 503（fail-closed）且不放过；
8. 缓存失效：撤销授权后 ≤60s 生效（多进程语义钉住）；
9. **元数据库边界（§5.4）**：Agent `execute_sql` 查 `PORDER`（元数据库副本）⇒
   `TABLE_NOT_IN_DATASOURCE` 拒绝；查 `menu_config` ⇒ 允许（平台自有表）；
10. **Agent 工具层身份贯通（§9）**：`list_tables` 对受限用户不返回未授权表；
    `agent_tools_procurement` 的 adapter datasourceId 与 run 记录一致（否则守卫查错源）。

**回归**：A5 基准（`--run`）不退步（权限全开形态下与基线一致）；现有 NL2SQL/Agent/Copilot
测试套件全绿。

## 17. 迁移与灰度

- 迁移 `0201`：新表 + `table_acl_enabled` 列，**默认 false** ⇒ 上线零行为变化；
- 灰度顺序：① 上线（零影响）→ ② L0 强制（可见性收紧，需先核对存量 `visible_roles`）
  → ③ 单个数据源开 `table_acl_enabled` 并配置授权（先内部账号验证）→ ④ 逐个源推开；
- 回滚：关开关（立即生效，无需发版）；L0 若需回滚 ⇒ 按角色放宽 `visible_roles`。

## 18. 风险与挂账

| 风险 | 处置 |
|---|---|
| 多进程缓存 60s 延迟 | 接受（撤销授权延迟 ≤60s）；敏感撤销要求即时 ⇒ 提级为"写后广播"（Redis pub/sub），挂账 |
| 系统 SQL 漏标 `system` | 豁免清单常量 + 单测；新调用点若走 `session.execute` 而缺 scope ⇒ 守卫 **fail-closed**（不支持隐式放行） |
| 确定性功能对受限用户 403 的体验 | §10 产品决策：入口隐藏；视为验收项 |
| 本体类 `source_table` 为空 | 召回保留；执行层无表可查 ⇒ 不受影响；不误杀 |
| 授权配置工作量（表多） | 提供"按 schema 批量授权"为后续项；首期支持多选表 |
| **元数据库里的业务表副本**（§5.4） | 本地/测试环境 Agent 可直查 seed 的 `PORDER` 等，不经业务库路由 ⇒ 表级守卫覆盖不到。处置：seed 迁 `business` schema + Agent 读工具显式拒绝非 `schema_cache` 登记表；生产无此问题（业务表只在 Oracle） |
| 通用 Agent 工具读元数据库本体表 | 这些是**平台自有**数据，不适用业务表级权限；但需 §8 的 L0（数据源可见性）在入口层强制 |
| `get_adapter` 传错 datasourceId（9 处） | 守卫会查错源的授权集 ⇒ 越权。实施清单 + 守卫清单测试钉住 |
| 方言覆盖 | sqlglot 支持 oracle/mysql/pg；解析失败 fail-closed 并暴露 503 |

## 19. 实施顺序与工作量

| 阶段 | 内容 | 估时 |
|---|---|---|
| **P0** | L0 服务端强制：`isDatasourceVisible` 抽函数 + 列表过滤 + 入口守卫枚举与测试 | 1-1.5 天 |
| **P1** | 迁移 0201 + 模型 + 归一/抽取纯函数 + 单测 | 1.5 天 |
| **P1b** | 元数据库边界（§5.4）：seed 迁 `business` schema + Agent 读工具拒绝非登记表 | 0.5 天 |
| **P2** | `RequestScope` ContextVar + `assertTablesAllowed` + 接入 4 处执行点 | 2 天 |
| **P3** | Agent 工具层身份线程化 + 4 handler 过滤 + 直连点收编 | 1.5 天 |
| **P4** | 召回层纵深 + 披露字段 + 4 入口接入 | 1 天 |
| **P5** | 管理 API + 审计 + 前端「表权限」Tab | 2-2.5 天 |
| **P6** | 集成验收（§16）+ 灰度演练 | 1.5-2 天 |

合计约 **10.5-12 天**（含测试），比原方案 5-8 天上浮，主要成本在 L0 补强、
身份载体与 Agent 层——这三块是"能不能真防住"的关键。

> 实施顺序建议 P0 → P1 → P2 → P3 并行 P5 → P4 → P6：P0/P2 完成即有真实安全收益，
> P4 是体验优化，可最后。

## 关联

- 现有权限体系：`app/services/permission_service.py`、`app/models/rbac.py`、
  `app/domain/enums.py`（`PermissionResourceType`）
- 召回过滤先例：`Harness/changes/2026-11-19-recall-datasource-filter-anchor/`
- SQL Guard：`app/infrastructure/business_db_pool.py:174`
- ContextVar 范式：`app/api/mcp_auth.py:12-27`
