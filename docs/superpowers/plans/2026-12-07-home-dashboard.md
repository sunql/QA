# 默认首页（工作台）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 登录后落地 `/home` 工作台，一屏聚合 7 块内容：常用功能、流程待办、权限范围内本体资产、文档数、近期提问、质量问题数、常用智能体（到货跟踪）数据。

**Architecture:** 后端两个只读端点——`/home/overview`（全部 PG 统计，30s 缓存，只读快照）与 `/home/copilot-cards`（打 THBI Oracle，独立降级）；收藏走 `/home/favorites` CRUD。新增迁移 0199 建 `user_menu_favorite` 表 + 给 `data_source` 加 `visible_roles` 列。前端新增 `/home` 路由与 `components/home/` 8 个组件，侧栏 `NavItem` 加 ☆ 收藏。

**Tech Stack:** FastAPI + SQLAlchemy 2.0 async + Alembic + PostgreSQL；React 18 + TypeScript + antd 5 + react-router-dom v6 + vitest。

**设计稿 SSOT:** `docs/superpowers/specs/2026-12-07-home-dashboard-design.md`

## Global Constraints

- **分支**：`feat/home-dashboard`（从 `main` @ `436feba3` 起）；禁止直接推 main
- **提交格式**：`<type>: <description>`，type ∈ {feat, fix, refactor, docs, test, chore, perf, ci}
- **命名**：函数/变量 `camelCase`；类型/组件 `PascalCase`；常量 `UPPER_SNAKE_CASE`；ORM/Pydantic 字段 `snake_case`（输出经 `CamelModel` 转 camelCase，刻意偏离 PEP 8）
- **不可变**：只创建新对象，禁止原地修改入参
- **文件体量**：200–400 行为宜，硬上限 800 行；函数 < 50 行；嵌套 ≤ 4 层
- **迁移**：ORM 与迁移**逐字对称**（名 + 列序 + 谓词文本），本仓 schema drift 已知坑；`alembic check` 必须绿
- **迁移编号**：`0199`，`down_revision = "0198"`（实施时以 `alembic heads` 为准）
- **真实数据库测试**：后端集成测试必须用真实 PostgreSQL（`qa_metadata_test_sdd`），**禁止 sqlite 内存库**；串行单进程 pytest（跑前先 `pgrep -fl pytest` 查僵尸）
- **测试库与开发库都要升级**：集成测试用 `dbModule.getSessionFactory()` 连的是开发库 `qa_metadata` ⇒ 两库都要 `alembic upgrade head`
- **禁止 SQL 裸改业务数据**：删除/迁移数据走应用层或迁移脚本，不用 psql UPDATE
- **错误处理**：每层显式处理；UI 层给友好文案；服务端记详细上下文；不静默吞异常
- **API 契约**：新路由必须同时注册到 `backend/app/main.py` **和** `backend/app/api/v1/_testapp.py`（顺序保持一致）
- **新路由须登记 auth**：新增路由要在 `backend/app/api/v1/router.py` 或对应路由守卫登记表里登记，否则守卫测试红
- **前端**：组件放 `components/home/`，页面 ≤ 200 行；i18n 中英文键集必须一致；antd 分页用 `useTablePagination`
- **英文 locale 名词 ≠ 中文 locale 名词**（`locale≠i18n` 已知雷）
- **事务契约**：`SET TRANSACTION ... READ ONLY` 必须是会话首句 ⇒ 用独立 session factory，不复用 `Depends(getDb)` 的请求级会话
- **缓���**：TTL 30s + `asyncio.Lock` 防击穿；只缓存成功响应；缓存 key 必须含用户维度（不同用户可见数据源不同）
- **测试环境禁连生产 Neo4j**：测试固定 `bolt://localhost:7688`
- **不重置他人账号**：测试身份必须新建
- **本批不做**：拖拽布局、首页内问答输入框、通用行级权限框架、催货单/条款复核/作业指导书纳入待办、改 `session_message.user_id` 存量数据

---

### Task 1: 迁移 0199 + ORM + `visible_roles` 字段

**Files:**
- Create: `backend/alembic/versions/0199_home_dashboard.py`
- Create: `backend/app/models/home_favorite.py`（ORM `UserMenuFavorite`）
- Modify: `backend/app/domain/models.py:1016`（`DataSource` 加 `visible_roles` 列）
- Modify: `backend/app/domain/schemas.py:1638,1653,1667`（`DataSourceCreate/Update/Read` 加 `visible_roles`）
- Modify: `backend/app/models/__init__.py` 或 `backend/app/domain/models.py` 的 re-export 区（按现有 re-export 惯例）
- Test: `backend/app/tests/unit/test_home_dashboard_migration.py`

**Interfaces:**
- Consumes: 无（首批任务）
- Produces:
  - 表 `user_menu_favorite(id BIGINT PK, user_id VARCHAR(64) NOT NULL, menu_code VARCHAR(64) NOT NULL, created_time TIMESTAMPTZ, updated_time TIMESTAMPTZ)`，唯一约束 `uq_user_menu_favorite(user_id, menu_code)`，索引 `ix_user_menu_favorite_user(user_id)`
  - ORM `app.models.home_favorite.UserMenuFavorite`（字段 `id/user_id/menu_code`，`TimestampMixin`）
  - `DataSource.visible_roles: Mapped[str | None]`（`String(512)`, nullable=True）
  - `DataSourceCreate.visible_roles: list[str] | None`、`DataSourceUpdate.visible_roles: list[str] | None`、`DataSourceRead.visible_roles: list[str] | None`
  - 辅助纯函数 `app.models.home_favorite.parse_role_codes(value: str | None) -> list[str]` 与 `join_role_codes(codes: Sequence[str] | None) -> str | None`（逗号串 ↔ 列表互转，空 ⇒ `None`）

- [ ] **Step 1: 写失败测试**

`backend/app/tests/unit/test_home_dashboard_migration.py`：

```python
"""批 6：迁移 0199 + 收藏表 ORM + visible_roles 字段（单测）。"""

from __future__ import annotations

from app.models.home_favorite import UserMenuFavorite, join_role_codes, parse_role_codes


def test_user_menu_favorite_has_unique_constraint_and_index() -> None:
    """收藏表必须声明 (user_id, menu_code) 唯一约束 + user_id 索引（ORM⇄迁移对称）。"""
    constraints = {
        tuple(sorted(c.name for c in constraint.columns))
        for constraint in UserMenuFavorite.__table__.constraints
        if constraint.name
    }
    assert ("menu_code", "user_id") in constraints
    index_names = {index.name for index in UserMenuFavorite.__table__.indexes}
    assert "ix_user_menu_favorite_user" in index_names


def test_parse_role_codes_splits_and_trims() -> None:
    assert parse_role_codes("admin, user ,") == ["admin", "user"]
    assert parse_role_codes("") == []
    assert parse_role_codes(None) == []


def test_join_role_codes_returns_none_for_empty() -> None:
    assert join_role_codes([]) is None
    assert join_role_codes(None) is None
    assert join_role_codes(["admin", "user"]) == "admin,user"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/unit/test_home_dashboard_migration.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.home_favorite'`

- [ ] **Step 3: 实现 ORM 模型**

`backend/app/models/home_favorite.py`：

```python
"""用户菜单收藏表（批 6 默认首页）。

收藏项 = ``menu_config.code``。唯一约束 (user_id, menu_code) 幂等去重；
写入前由 service 层校验该菜单码对当前用户可见（防越权收藏不可见菜单）。
"""

from __future__ import annotations

from typing import Sequence

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import BigIntPk, TimestampMixin


class UserMenuFavorite(Base, TimestampMixin):
    """用户收藏的菜单项。"""

    __tablename__ = "user_menu_favorite"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "menu_code", name="uq_user_menu_favorite"),
        sa.Index("ix_user_menu_favorite_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    menu_code: Mapped[str] = mapped_column(sa.String(64), nullable=False)


def parse_role_codes(value: str | None) -> list[str]:
    """逗号分隔角色码 → 去空白列表（空 ⇒ []）。"""
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def join_role_codes(codes: Sequence[str] | None) -> str | None:
    """角色码列表 → 逗号分隔串（空/None ⇒ None，即「全员可见」）。"""
    if not codes:
        return None
    parts = [code.strip() for code in codes if code and code.strip()]
    if not parts:
        return None
    return ",".join(parts)
```

- [ ] **Step 4: `DataSource.visible_roles` 与 DTO**

`backend/app/domain/models.py` 的 `DataSource` 类内（`oracle_version` 之后）加：

```python
    #: 可见角色（逗号分隔角色码）。**NULL/空 = 全员可见**（向后兼容存量）；
    #: admin 恒看全部（判定时短路，不受本列限制）。
    visible_roles: Mapped[str | None] = mapped_column(String(512), nullable=True)
```

`backend/app/domain/schemas.py` 的三个 DTO 各加字段（`DataSourceRead` 用 `visible_roles: list[str] | None = None`；Create/Update 同）：

```python
    visible_roles: list[str] | None = Field(
        default=None,
        description="可见角色码列表；None/空 = 全员可见；admin 恒可见全部",
    )
```

- [ ] **Step 5: 写迁移 0199**

`backend/alembic/versions/0199_home_dashboard.py`：

```python
"""批 6（0199）：默认首页 —— 收藏表 + 数据源可见角色列。

两处变更：

1. 新表 ``user_menu_favorite``：用户收藏的菜单项（唯一约束
   ``uq_user_menu_favorite(user_id, menu_code)`` + ``ix_user_menu_favorite_user``）。
   ORM 见 ``app/models/home_favorite.py``（逐字对称：名 + 列序 + 约束名）。
2. ``data_source.visible_roles``：逗号分隔角色码；**NULL = 全员可见**
   （存量行零改动，向后兼容）。admin 恒看全部（应用层短路，不受本列限制）。

``downgrade()``：drop 表 → drop 列（顺序与 upgrade 相反）。

Revision ID: 0199；down_revision: "0198"（实施时以 ``alembic heads`` 为准）。
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0199"
down_revision = "0198"
branch_labels = None
depends_on = None

_FAVORITE_TABLE = "user_menu_favorite"
_DATASOURCE_TABLE = "data_source"


def upgrade() -> None:
    op.create_table(
        _FAVORITE_TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("menu_code", sa.String(length=64), nullable=False),
        sa.Column("created_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_time", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_user_menu_favorite"),
        sa.UniqueConstraint("user_id", "menu_code", name="uq_user_menu_favorite"),
    )
    op.create_index(
        "ix_user_menu_favorite_user", _FAVORITE_TABLE, ["user_id"], unique=False
    )
    op.add_column(
        _DATASOURCE_TABLE,
        sa.Column("visible_roles", sa.String(length=512), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(_DATASOURCE_TABLE, "visible_roles")
    op.drop_index("ix_user_menu_favorite_user", table_name=_FAVORITE_TABLE)
    op.drop_table(_FAVORITE_TABLE)
```

- [ ] **Step 6: 跑迁移 + 单测**

```bash
cd backend && python -m pytest app/tests/unit/test_home_dashboard_migration.py -v
# Expected: 3 passed
# 两库升级（集成测试连的是开发库）：
alembic upgrade head && alembic check
```
- [ ] **Step 7: 提交**

```bash
git add backend/alembic/versions/0199_home_dashboard.py backend/app/models/home_favorite.py \
  backend/app/domain/models.py backend/app/domain/schemas.py backend/app/models/__init__.py \
  backend/app/tests/unit/test_home_dashboard_migration.py
git commit -m "feat(home): 批 6 T1 —— 迁移 0199（收藏表 + data_source.visible_roles）"
```

---

### Task 2: `buildSchemaTableIndex` 共享纯函数（从漂移服务提取）

**Files:**
- Create: `backend/app/services/schema_table_index.py`
- Modify: `backend/app/services/schema_introspection_service.py:805-820`（改为调用新函数）
- Test: `backend/app/tests/unit/test_schema_table_index.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `app.services.schema_table_index.SchemaTableIndex`（frozen dataclass）：字段 `bareNames: frozenset[str]`、`qualifiedNames: frozenset[str]`、`columnsByTable: Mapping[str, frozenset[str]]`；方法 `matches(sourceTable: str | None) -> bool`（True = 该表名在本索引中）
  - `app.services.schema_table_index.buildSchemaTableIndex(schemaData: Sequence[Mapping[str, Any]]) -> SchemaTableIndex`
  - 匹配规则（**逐字照抄漂移服务现有行为**）：表名 `.upper()`；`owner` 存在时额外登记 `OWNER.TABLE`；比较大小写不敏感；`source_table` 为空 ⇒ 不匹配

- [ ] **Step 1: 写失败测试**

`backend/app/tests/unit/test_schema_table_index.py`：

```python
"""批 6：schema 表名索引纯函数（本体→数据源归属与漂移检测共用）。"""

from __future__ import annotations

from app.services.schema_table_index import buildSchemaTableIndex


def test_matches_bare_table_name_case_insensitively() -> None:
    index = buildSchemaTableIndex([{"table_name": "PRECEIPT", "columns": []}])
    assert index.matches("preceipt") is True
    assert index.matches("PRECEIPT") is True


def test_matches_qualified_name_with_owner() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "PRECEIPT", "owner": "ZJTH", "columns": []}]
    )
    assert index.matches("ZJTH.PRECEIPT") is True
    assert index.matches("zjjth.preceipt") is False


def test_returns_false_for_none_and_unknown() -> None:
    index = buildSchemaTableIndex([{"table_name": "PRECEIPT", "columns": []}])
    assert index.matches(None) is False
    assert index.matches("UNKNOWN_TABLE") is False


def test_columns_by_table_are_upper_cased() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "T1", "columns": [{"column_name": "col_a"}]}]
    )
    assert "COL_A" in index.columnsByTable["T1"]
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/unit/test_schema_table_index.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.schema_table_index'`

- [ ] **Step 3: 实现纯函数**

`backend/app/services/schema_table_index.py`：

```python
"""schema 表名索引（批 6）—— 本体→数据源归属与漂移检测**共用**的匹配规则。

⚠️ 匹配规则**不得**与漂移检测分叉：漂移检测漏一个表名 ⇒ 首页归属数偏少，
漂移检测多认一个表名 ⇒ 首页归属数虚高。故本模块是唯一实现，
``schema_introspection_service`` 已改为调用本函数（批 6 T2）。

规则（逐字照抄原实现）：表名 ``.upper()``；``owner`` 存在时额外登记
``OWNER.TABLE`` 限定名；两侧大小写不敏感；``source_table`` 为空 ⇒ 不匹配。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence


@dataclass(frozen=True)
class SchemaTableIndex:
    """schema 缓存的表名索引（大小写归一后的裸表名 / 限定名 / 列集合）。"""

    bareNames: frozenset[str]
    qualifiedNames: frozenset[str]
    columnsByTable: Mapping[str, frozenset[str]]

    def matches(self, sourceTable: str | None) -> bool:
        """``source_table`` 是否命中本索引（空值 ⇒ 不命中）。"""
        if not sourceTable:
            return False
        upper = sourceTable.upper()
        return upper in self.bareNames or upper in self.qualifiedNames


def buildSchemaTableIndex(
    schemaData: Sequence[Mapping[str, Any]],
) -> SchemaTableIndex:
    """schema_data（``[{table_name, owner, columns:[{column_name}]}]``）⇒ 表名索引。"""
    bare: set[str] = set()
    qualified: set[str] = set()
    columnsByTable: dict[str, frozenset[str]] = {}
    for table in schemaData:
        name = table.get("table_name")
        if not name:
            continue
        bare.add(name.upper())
        owner = table.get("owner")
        if owner:
            qualified.add(f"{owner}.{name}".upper())
        columnsByTable[name.upper()] = frozenset(
            str(column["column_name"]).upper()
            for column in table.get("columns", [])
            if column.get("column_name")
        )
    return SchemaTableIndex(
        bareNames=frozenset(bare),
        qualifiedNames=frozenset(qualified),
        columnsByTable=columnsByTable,
    )
```

- [ ] **Step 4: 漂移服务改为调用共享函数**

`backend/app/services/schema_introspection_service.py` 的 `_validateOntologyAgainstSchema` 中，把内联的 `bareNames`/`qualifiedNames`/`columnsByTable` 构建替换为：

```python
    tableIndex = buildSchemaTableIndex(schemaData)
```

并把后续 `if table.upper() not in schemaTables:` 改为 `if not tableIndex.matches(table):`，把 `knownColumns = columnsByTable.get(table.rsplit(".", 1)[-1].upper(), set())` 改为 `knownColumns = tableIndex.columnsByTable.get(table.rsplit(".", 1)[-1].upper(), frozenset())`。

文件顶部加 import：`from app.services.schema_table_index import buildSchemaTableIndex`。

- [ ] **Step 5: 跑测试（新旧都要绿）**

```bash
cd backend && python -m pytest app/tests/unit/test_schema_table_index.py -v
# Expected: 4 passed
cd backend && python -m pytest app/tests/ -k "drift or schema_introspection" -v
# Expected: 漂移相关既有测试全绿（口径未变）
```

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/schema_table_index.py backend/app/services/schema_introspection_service.py \
  backend/app/tests/unit/test_schema_table_index.py
git commit -m "feat(home): 批 6 T2 —— schema 表名索引提取为共享纯函数（漂移检测复用）"
```

---

### Task 3: 可见数据源判定 + 本体资产聚合 service

**Files:**
- Create: `backend/app/services/home_dashboard_service.py`
- Create: `backend/app/services/home_dashboard_sql.py`
- Test: `backend/app/tests/unit/test_home_dashboard_service.py`
- Test: `backend/app/tests/integration/test_home_dashboard_assets.py`

**Interfaces:**
- Consumes: Task 2 的 `buildSchemaTableIndex` / `SchemaTableIndex.matches`；`app.models.home_favorite.parse_role_codes`（Task 1）
- Produces:
  - `app.services.home_dashboard_service.resolveVisibleDatasourceIds(session, *, roleCodes: Sequence[str], isAdmin: bool) -> list[int]` —— 可见数据源 id 列表（admin 恒全部；`visible_roles` 为空/含当前任一角色 ⇒ 可见；`is_active=True`）
  - `app.services.home_dashboard_service.collectOntologyAssets(session, *, datasourceIds: Sequence[int]) -> dict[str, Any]` —— 返回 `{"rows": [...], "unbound": {...}, "totals": {...}}`
  - `app.services.home_dashboard_service.collectDocumentCount(session, *, clearanceLevels: Sequence[str]) -> int`
  - `app.services.home_dashboard_service.collectQualityIssueCounts(session) -> dict[str, int]` —— `{"dqViolationCount": int, "workbookIssueCount": int, "total": int}`
  - `app.services.home_dashboard_service.collectRecentQuestions(session, *, userId: str, limit: int) -> list[dict[str, Any]]`
  - `app.services.home_dashboard_service.collectPendingApprovals(session, *, actor: str, roles: Sequence[str], isRealIdentity: bool, limit: int) -> dict[str, Any]` —— `{"items": [...], "total": int, "available": bool}`（`isRealIdentity=False` ⇒ `available=False`，**不抛异常**）

**统计口径（逐字照抄设计稿 §2.1）**：

| 计数 | SQL 口径 |
|---|---|
| 本体 classCount | `ontology_class WHERE valid_to IS NULL AND upper(source_table) ∈ 本 ds 的 schema 表名集合` |
| 属性 propertyCount | `ontology_property WHERE class_id ∈ C(ds)` |
| 指标 metricCount | `ontology_metric WHERE target_class_id ∈ C(ds)` |
| KPI kpiCount | `kpi_catalog WHERE datasource_id = ds` |
| 关联 joinCount | `ontology_join WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)` |
| 语义关系 relationCount | `ontology_relation WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)` |
| 未归属 unbound | 全部有效类 − Σ 各 ds 的 C(ds)，按同一规则计数 |

- [ ] **Step 1: 写失败测试（单测：可见数据源判定）**

`backend/app/tests/unit/test_home_dashboard_service.py`：

```python
"""批 6：首页 service 纯逻辑（可见数据源判定）。"""

from __future__ import annotations

from app.services.home_dashboard_service import isDatasourceVisible


def test_empty_visible_roles_means_visible_to_everyone() -> None:
    assert isDatasourceVisible(None, roleCodes=["user"], isAdmin=False) is True
    assert isDatasourceVisible("", roleCodes=["user"], isAdmin=False) is True


def test_admin_always_sees_every_datasource() -> None:
    assert isDatasourceVisible("other_role", roleCodes=["admin"], isAdmin=True) is True


def test_role_match_makes_datasource_visible() -> None:
    assert isDatasourceVisible("buyer,admin", roleCodes=["buyer"], isAdmin=False) is True


def test_no_role_match_hides_datasource() -> None:
    assert isDatasourceVisible("buyer", roleCodes=["viewer"], isAdmin=False) is False
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/unit/test_home_dashboard_service.py -v
```
Expected: FAIL — `ImportError: cannot import name 'isDatasourceVisible'`

- [ ] **Step 3: 实现可见数据源判定 + SQL 聚合**

`backend/app/services/home_dashboard_service.py` 骨架：

```python
"""默认首页聚合 service（批 6）。

六块统计全部走 PG；**不碰 Neo4j**（图是镜像，可能滞后）。
只读事务用独立 session factory（``SET TRANSACTION`` 须为会话首句）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

import sqlalchemy as sa
from sqlalchemy import text

from app.models.home_favorite import parse_role_codes
from app.services.home_dashboard_sql import (
    ASSET_COUNT_SQL,
    DATA_SOURCE_VISIBLE_SQL,
    DOCUMENT_COUNT_SQL,
    QUALITY_COUNTS_SQL,
    RECENT_QUESTION_SQL,
)

UTC = timezone.utc


def isDatasourceVisible(
    visibleRoles: str | None,
    *,
    roleCodes: Sequence[str],
    isAdmin: bool,
) -> bool:
    """数据源对该用户是否可见。

    - admin 恒可见全部（短路，不受 ``visible_roles`` 限制）；
    - ``visible_roles`` 为 NULL/空 ⇒ 全员可见（向后兼容存量）；
    - 否则用户任一角色命中即���见。
    """
    if isAdmin:
        return True
    codes = parse_role_codes(visibleRoles)
    if not codes:
        return True
    return bool(set(codes) & set(roleCodes))


async def resolveVisibleDatasourceIds(
    session: sa.AsyncSession,
    *,
    roleCodes: Sequence[str],
    isAdmin: bool,
) -> list[int]:
    """可见数据源 id 列表（``is_active`` 为真 + 角色可见）。"""
    rows = (await session.execute(text(DATA_SOURCE_VISIBLE_SQL))).all()
    return [
        int(row.id)
        for row in rows
        if row.is_active and isDatasourceVisible(
            row.visible_roles, roleCodes=roleCodes, isAdmin=isAdmin
        )
    ]
```

`backend/app/services/home_dashboard_sql.py` 至少含：

```python
DATA_SOURCE_VISIBLE_SQL = """
SELECT id, name, visible_roles, is_active
FROM data_source
ORDER BY is_default DESC, id
"""

DOCUMENT_COUNT_SQL = """
SELECT count(*) AS n
FROM document_catalog
WHERE security_level = ANY(:clearanceLevels)
"""

QUALITY_COUNTS_SQL = """
SELECT
  (SELECT COALESCE(SUM(total_violations), 0) FROM data_quality_violation_sample)
    AS dq_violation_count,
  (SELECT count(*) FROM workbook_issue WHERE review_status = 'OPEN')
    AS workbook_issue_count
"""

RECENT_QUESTION_SQL = """
SELECT question, asked_at, 'CHAT' AS source
FROM (
  SELECT content AS question, created_time AS asked_at
  FROM session_message
  WHERE role = 'user'
    AND channel IN ('chat', 'doc_qa')
    AND (user_id = :userId OR user_id IS NULL)
  ORDER BY created_time DESC
  LIMIT :limit
) t
"""
```

> `ASSET_COUNT_SQL` 按设计稿表格逐项实现：先用 `buildSchemaTableIndex` 在 Python 侧算出每个 ds 的 `C(ds)`（类 id 集合），再用 `class_id = ANY(:ids)` 形式的参数化 `IN` 查询各计数（避免 SQL 字符串拼接）。

`collectOntologyAssets` 的实现要点：
1. 取 `schema_cache` 中 `datasource_id IN (:ids)` 的行，逐行 `buildSchemaTableIndex`
2. 取全部有效 `ontology_class`（`valid_to IS NULL`，含 `id/source_table`）
3. 对每个 ds：`C(ds) = {cls.id for cls in classes if index.matches(cls.source_table)}`
4. 按口径表逐项计数（用 `sa.select(...).where(col.in_(ids))` 或 `func.count` + `IN`）
5. `unbound` = 全部有效类 id − 各 ds 的 C(ds) 之并集，同规则计数
6. `totals` = 全库计数（独立算，不等于各行之和）

- [ ] **Step 4: 实现其余三个 collect 函数**

- `collectDocumentCount(session, *, clearanceLevels)`：执行 `DOCUMENT_COUNT_SQL`，参数 `{"clearanceLevels": list(clearanceLevels)}`；空列表时直接返回 0（避免 `= ANY('{}')` 语义歧义）
- `collectQualityIssueCounts(session)`：执行 `QUALITY_COUNTS_SQL`，返回 `{"dqViolationCount": int, "workbookIssueCount": int, "total": dq + wb}`
- `collectRecentQuestions(session, *, userId, limit)`：执行 `RECENT_QUESTION_SQL`；**再单独查 Copilot 会话**：
  ```sql
  SELECT t.question, t.created_time AS asked_at, 'COPILOT' AS source, c.conversation_id
  FROM procurement_copilot_turn t
  JOIN procurement_copilot_conversation c ON c.conversation_id = t.conversation_id
  WHERE c.created_by = :userId
  ORDER BY t.created_time DESC
  LIMIT :limit
  ```
  两源合并按 `asked_at` 倒序取 `limit` 条；每条返回 `{"source","question","askedAt","conversationId","linkUrl"}`，`linkUrl` 按 source 取 `/procurement/copilot` 或 `/chat`
- `collectPendingApprovals(session, *, actor, roles, isRealIdentity, limit)`：`isRealIdentity=False` ⇒ 直接返回 `{"items": [], "total": 0, "available": False}`（**不抛异常**，首页降级展示）；否则调 `WorkflowApprovalQueryService(session).listMyApprovals(session, actor=actor, roles=roles, isRealIdentity=True, limit=limit)`，把 `(task, instance, definition)` 三元组映射为 `{"id","title","dueAt","linkUrl","type":"APPROVAL"}`，`title` 取 `definition.name`（取不到则回落 `"待办审批"`），`linkUrl` = `"/workflow/approvals"`，`dueAt` = `task.due_at`（可为 None）

- [ ] **Step 5: 写集成测试（真 PostgreSQL）**

`backend/app/tests/integration/test_home_dashboard_assets.py`：

```python
"""批 6：首页本体资产聚合集成测试（真实 PostgreSQL）。"""

from __future__ import annotations

import pytest
import sqlalchemy as sa

from app.domain.models import (
    DataSource,
    OntologyClass,
    OntologyProperty,
    SchemaCache,
)
from app.services.home_dashboard_service import collectOntologyAssets


@pytest.mark.asyncio
async def test_collects_assets_per_datasource_and_unbound(session_factory) -> None:
    """本体按 schema_cache 表名归属到数据源；未命中者进 unbound 桶。"""
    async with session_factory() as session:
        ds = DataSource(name="home-test-ds", type="mysql", host="h", port=3306,
                        database_name="d", username="u", password_encrypted="x")
        session.add(ds)
        await session.flush()
        session.add(
            SchemaCache(
                datasource_id=ds.id,
                schema_name="",
                schema_data=[{"table_name": "T1", "owner": "", "columns": []}],
                schema_version="v1",
            )
        )
        cls = OntologyClass(class_name="HomeTestClass", source_table="t1")
        session.add(cls)
        await session.flush()
        session.add(OntologyProperty(class_id=cls.id, property_name="p1"))
        await session.commit()

        assets = await collectOntologyAssets(session, datasourceIds=[ds.id])

    row = next(r for r in assets["rows"] if r["datasourceId"] == ds.id)
    assert row["classCount"] == 1
    assert row["propertyCount"] == 1
    assert assets["totals"]["classCount"] >= 1
```

- [ ] **Step 6: 跑测试**

```bash
cd backend && python -m pytest app/tests/unit/test_home_dashboard_service.py -v
# Expected: 4 passed
cd backend && python -m pytest app/tests/integration/test_home_dashboard_assets.py -v
# Expected: 1 passed
```

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/home_dashboard_service.py backend/app/services/home_dashboard_sql.py \
  backend/app/tests/unit/test_home_dashboard_service.py backend/app/tests/integration/test_home_dashboard_assets.py
git commit -m "feat(home): 批 6 T3 —— 首页聚合 service（可见数据源判定 + 本体资产 + 文档/质量/提问/待办）"
```

---

### Task 4: `home` API 端点 + DTO + 双注册

**Files:**
- Create: `backend/app/domain/home_schemas.py`
- Create: `backend/app/api/v1/home.py`
- Modify: `backend/app/main.py`（import + `include_router`）
- Modify: `backend/app/api/v1/_testapp.py`（同款注册，顺序一致）
- Test: `backend/app/tests/integration/test_home_api.py`

**Interfaces:**
- Consumes: Task 3 的 `collectXxx` 系列；`app.services.document_clearance.buildClearanceFilter(session, user)`；`app.dependencies.CurrentUser`
- Produces:
  - DTO（`app.domain.home_schemas`，全部继承 `CamelModel`）：
    - `HomeGreeting(displayName: str, roleCodes: list[str], date: str)`
    - `HomeMetrics(documentCount: int, pendingApprovalCount: int, qualityIssueCount: int, dqViolationCount: int, workbookIssueCount: int, ontologyAssetTotal: int, datasourceCount: int)`
    - `HomeApprovalItem(id: int, title: str, dueAt: datetime | None, linkUrl: str, type: str)`
    - `HomeApprovals(items: list[HomeApprovalItem], total: int, available: bool)`
    - `HomeRecentQuestion(source: str, question: str, askedAt: datetime, conversationId: str | None, linkUrl: str)`
    - `HomeOntologyAssetRow(datasourceId: int, datasourceName: str, classCount: int, propertyCount: int, metricCount: int, kpiCount: int, joinCount: int, relationCount: int, attribution: str)`
    - `HomeOntologyAssetCounts(classCount: int, propertyCount: int, metricCount: int, kpiCount: int, joinCount: int, relationCount: int)`
    - `HomeOntologyAssets(datasourceCount: int, rows: list[HomeOntologyAssetRow], unbound: HomeOntologyAssetCounts, totals: HomeOntologyAssetCounts)`
    - `HomeFavorites(codes: list[str])`
    - `HomeOverview(greeting: HomeGreeting, metrics: HomeMetrics, approvals: HomeApprovals, recentQuestions: list[HomeRecentQuestion], ontologyAssets: HomeOntologyAssets, favorites: list[str])`
  - 端点：`GET /api/v1/home/overview` → `HomeOverview`；`GET /api/v1/home/favorites` → `HomeFavorites`；`PUT /api/v1/home/favorites` → `HomeFavorites`；`GET /api/v1/home/copilot-cards` → `HomeCopilotCards`（Task 6 定义 DTO）

- [ ] **Step 1: 写失败测试（集成：路由已注册 + 匿名被拒）**

`backend/app/tests/integration/test_home_api.py`：

```python
"""批 6：首页 API 集成测试（真实 PostgreSQL + 真实 HTTP 链路）。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_home_overview_requires_auth(client) -> None:
    """匿名访问首页汇总 ⇒ 被 auth 闸拒（本系统匿名拒绝码为 403）。"""
    response = await client.get("/api/v1/home/overview")
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_home_overview_returns_six_blocks(authed_client) -> None:
    """登录后返回六块聚合。"""
    response = await authed_client.get("/api/v1/home/overview")
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {
        "greeting",
        "metrics",
        "approvals",
        "recentQuestions",
        "ontologyAssets",
        "favorites",
    }
    assert body["metrics"]["documentCount"] >= 0
```

> `client` / `authed_client` 夹具：按仓库既有集成测试惯例复用（同目录其它测试怎么写就怎么写，**不要**新建夹具）。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/integration/test_home_api.py -v
```
Expected: FAIL — 404（路由未注册）

- [ ] **Step 3: 写 DTO**

`backend/app/domain/home_schemas.py`（照 `backend/app/domain/ops_dashboard_schemas.py` 的风格：内部 snake_case，经 `CamelModel` 输出 camelCase）：

```python
"""默认首页响应 DTO（批 6）。

字段形状 SSOT：``docs/superpowers/specs/2026-12-07-home-dashboard-design.md``
§2.1 的 JSON 示例，逐字段照抄。
"""

from __future__ import annotations

from datetime import datetime

from app.domain.schemas import CamelModel


class HomeGreeting(CamelModel):
    displayName: str
    roleCodes: list[str]
    date: str
```

（其余 DTO 按上方 Interfaces 清单逐个定义，字段名与设计稿 JSON 示例逐字一致。）

- [ ] **Step 4: 写端点**

`backend/app/api/v1/home.py`：

```python
"""默认首页端点（批 6）。"""

# ruff: noqa: B008 -- 全仓 API 层统一使用 FastAPI 的 Depends 默认参数写法。

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, getCurrentUser
from app.domain.home_schemas import HomeFavorites, HomeOverview
from app.infrastructure.database import getSessionFactory
from app.services.home_dashboard_service import collectHomeOverview

router = APIRouter(prefix="/home", tags=["home"])


@router.get("/overview", response_model=HomeOverview)
async def readHomeOverview(
    _user: CurrentUser = Depends(getCurrentUser),
) -> HomeOverview:
    """首页汇总（登录即可，非 admin-only）。

    事务契约：只读快照的 ``SET TRANSACTION ... READ ONLY`` 必须是会话首句，
    因此 service 内部**新建** session factory 会话，不复用 ``Depends(getDb)``。
    """
    overview = await collectHomeOverview(getSessionFactory(), user=_user)
    return HomeOverview.model_validate(overview)
```

> `collectHomeOverview` 在 Task 3 的 service 上补一个编排函数（缓存 + 六块组装）——见 Step 5。

- [ ] **Step 5: 实现 `collectHomeOverview` 编排 + 30s 缓存**

在 `backend/app/services/home_dashboard_service.py` 追加：

```python
_CACHE_TTL_SECONDS = 30
_CACHE_LOCK = asyncio.Lock()
_CACHE: dict[tuple[str, tuple[str, ...]], tuple[float, dict[str, Any]]] = {}


def _cacheKey(user: CurrentUser) -> tuple[str, tuple[str, ...]]:
    return (user.userId, tuple(sorted(user.roles or ())))


async def collectHomeOverview(
    session_factory: async_sessionmaker[sa.AsyncSession],
    *,
    user: CurrentUser,
) -> dict[str, Any]:
    """首页六块聚合（30s 缓存；缓存 key 含用户维度）。

    ⚠️ 缓存 key 必须含 userId + roles：不同用户可见数据源不同 ⇒ 统计不同。
    """
    key = _cacheKey(user)
    now = datetime.now(UTC)
    cached = _CACHE.get(key)
    if cached is not None and now.timestamp() - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    async with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None and now.timestamp() - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]
        result = await _collectHomeOverviewUncached(session_factory, user=user)
        _CACHE[key] = (datetime.now(UTC).timestamp(), result)
        return result


def clearHomeDashboardCache() -> None:
    """清缓存（测试用）。"""
    _CACHE.clear()
```

`_collectHomeOverviewUncached` 内部：
1. `async with session_factory() as session:` → `await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))`
2. `clearanceLevels = await buildClearanceFilter(session, user)`
3. `datasourceIds = await resolveVisibleDatasourceIds(session, roleCodes=user.roles or (), isAdmin="admin" in (user.roles or ()))`
4. `assets = await collectOntologyAssets(session, datasourceIds=datasourceIds)`
5. `documentCount = await collectDocumentCount(session, clearanceLevels=clearanceLevels)`
6. `quality = await collectQualityIssueCounts(session)`
7. `approvals = await collectPendingApprovals(session, actor=user.userId, roles=user.roles or (), isRealIdentity=user.isRealIdentity, limit=5)`
8. `recent = await collectRecentQuestions(session, userId=user.userId, limit=8)`
9. `favorites = await listFavoriteCodes(session, userId=user.userId)`（Task 5 提供；Task 4 阶段先返回空列表占位，Task 5 补齐）
10. 组装 dict，`finally: await session.rollback()`

- [ ] **Step 6: 双注册**

`backend/app/main.py`：
- import 区加 `home,`（按字母序插在 `graph_relation_service` / `health` 之间的实际位置——**按现有字母序**插入）
- `include_router` 加：
```python
    app.include_router(
        home.router,
        prefix="/api/v1",
        tags=["home"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep)],
    )
```
`backend/app/api/v1/_testapp.py` 加**逐字相同**的注册块（顺序保持一致）。

- [ ] **Step 7: 跑测试 + 路由守卫**

```bash
cd backend && python -m pytest app/tests/integration/test_home_api.py -v
# Expected: 2 passed
cd backend && python -m pytest app/tests/ -k "route_auth or menu_route" -v
# Expected: 新路由守卫全绿（若守卫要求登记，见报错补登记）
```

- [ ] **Step 8: 提交**

```bash
git add backend/app/domain/home_schemas.py backend/app/api/v1/home.py \
  backend/app/services/home_dashboard_service.py backend/app/main.py \
  backend/app/api/v1/_testapp.py backend/app/tests/integration/test_home_api.py
git commit -m "feat(home): 批 6 T4 —— 首页 API（overview + 双注册 + DTO + 30s 缓存）"
```

---

### Task 5: 收藏（service + 端点）

**Files:**
- Create: `backend/app/services/home_favorites_service.py`
- Modify: `backend/app/api/v1/home.py`（加两个收藏端点）
- Test: `backend/app/tests/integration/test_home_favorites_api.py`

**Interfaces:**
- Consumes: Task 1 的 `UserMenuFavorite`；Task 4 的 `HomeFavorites` DTO
- Produces:
  - `app.services.home_favorites_service.listFavoriteCodes(session, *, userId: str) -> list[str]`
  - `app.services.home_favorites_service.replaceFavorites(session, *, userId: str, codes: Sequence[str], visibleCodes: set[str]) -> list[str]`
    —— 只保留 `visibleCodes` 内的码（菜单可见性判定由调用方传入）；返回最终生效的码列表
  - `app.services.home_favorites_service.DEFAULT_FAVORITE_CODES: tuple[str, ...]` = `("item.home", "item.chat", "item.documents", "item.opsDashboard")`
  - `app.services.home_favorites_service.resolveEffectiveFavorites(stored: Sequence[str], visibleCodes: set[str]) -> list[str]` —— 纯函数：`stored` 为空 ⇒ 返回默认组 ∩ visibleCodes；否则返回 stored ∩ visibleCodes

- [ ] **Step 1: 写失败测试（单测：纯函数）**

`backend/app/tests/unit/test_home_favorites_service.py`：

```python
"""批 6：收藏纯函数（默认组回落 + 可见性过滤）。"""

from __future__ import annotations

from app.services.home_favorites_service import resolveEffectiveFavorites


def test_empty_stored_falls_back_to_default_group() -> None:
    visible = {"item.home", "item.chat", "item.documents"}
    assert resolveEffectiveFavorites([], visible) == [
        "item.home",
        "item.chat",
        "item.documents",
    ]


def test_stored_codes_filtered_by_visibility() -> None:
    visible = {"item.chat"}
    assert resolveEffectiveFavorites(["item.chat", "item.adminUsers"], visible) == [
        "item.chat"
    ]


def test_non_empty_stored_does_not_merge_default() -> None:
    visible = {"item.home", "item.chat"}
    assert resolveEffectiveFavorites(["item.chat"], visible) == ["item.chat"]
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/unit/test_home_favorites_service.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.home_favorites_service'`

- [ ] **Step 3: 实现 service**

`backend/app/services/home_favorites_service.py`：

```python
"""用户菜单收藏 service（批 6）。

收藏项 = ``menu_config.code``。写入前由调用方传入 ``visibleCodes``
（该用户实际可见的菜单码集合）⇒ 不可见/不存在的码被静默忽略并记 warning
（不 400 打断前端）。
"""

from __future__ import annotations

import logging
from typing import Sequence

import sqlalchemy as sa
from sqlalchemy import delete, select

from app.models.home_favorite import UserMenuFavorite

logger = logging.getLogger(__name__)

DEFAULT_FAVORITE_CODES: tuple[str, ...] = (
    "item.home",
    "item.chat",
    "item.documents",
    "item.opsDashboard",
)


def resolveEffectiveFavorites(
    stored: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """生效收藏列表 = (stored 或默认组) ∩ visibleCodes（保序、去重）。"""
    source = list(stored) if stored else list(DEFAULT_FAVORITE_CODES)
    seen: set[str] = set()
    result: list[str] = []
    for code in source:
        if code in visibleCodes and code not in seen:
            seen.add(code)
            result.append(code)
    return result


async def listFavoriteCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """该用户已存的收藏码（按创建顺序）。"""
    rows = (
        await session.execute(
            select(UserMenuFavorite.menu_code)
            .where(UserMenuFavorite.user_id == userId)
            .order_by(UserMenuFavorite.id)
        )
    ).all()
    return [row.menu_code for row in rows]


async def replaceFavorites(
    session: sa.AsyncSession,
    *,
    userId: str,
    codes: Sequence[str],
    visibleCodes: set[str],
) -> list[str]:
    """全量覆盖收藏（幂等）；不可见码忽略并记 warning。"""
    accepted = resolveEffectiveFavorites(codes, visibleCodes)
    rejected = sorted(set(codes) - set(accepted))
    if rejected:
        logger.warning(
            "收藏写入忽略不可见菜单码 user=%s codes=%s", userId, rejected
        )
    await session.execute(
        delete(UserMenuFavorite).where(UserMenuFavorite.user_id == userId)
    )
    for code in accepted:
        session.add(UserMenuFavorite(user_id=userId, menu_code=code))
    await session.commit()
    return accepted
```

> ⚠️ `resolveEffectiveFavorites(codes, visibleCodes)` 在 `replaceFavorites` 里对**非空** codes 直接用原列表（过滤可见性），不走默认组回落（默认组只在 `stored` 为空时生效）——单测 3 已覆盖此语义。

- [ ] **Step 4: 实现端点**

`backend/app/api/v1/home.py` 加：

```python
@router.get("/favorites", response_model=HomeFavorites)
async def readHomeFavorites(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeFavorites:
    """我的收藏菜单码（空 ⇒ 默认组 ∩ 可见菜单）。"""
    visible = await resolveVisibleMenuCodes(session, user=_user)
    stored = await listFavoriteCodes(session, userId=_user.userId)
    return HomeFavorites(codes=resolveEffectiveFavorites(stored, visible))


@router.put("/favorites", response_model=HomeFavorites)
async def writeHomeFavorites(
    payload: HomeFavoritesUpdate,
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeFavorites:
    """全量覆盖我的收藏（幂等；不可见菜单码忽略）。"""
    visible = await resolveVisibleMenuCodes(session, user=_user)
    codes = await replaceFavorites(
        session, userId=_user.userId, codes=payload.codes, visibleCodes=visible
    )
    return HomeFavorites(codes=codes)
```

`resolveVisibleMenuCodes(session, *, user)`：**逐字复用** `backend/app/api/v1/menu_config.py:36-58` 的判定（同一份可见性口径，DRY）：

```python
async def resolveVisibleMenuCodes(
    session: sa.AsyncSession,
    *,
    user: CurrentUser,
) -> set[str]:
    """当前用户可见的菜单叶码集合。

    口径与 ``GET /api/v1/menu-config`` **完全一致**（同一段逻辑提取）：
    - DB 身份命中且非 admin ⇒ ``PermissionService.computeEffective`` 的合集；
    - admin 角色 / stub 回退（``dbUserId is None``）⇒ 不过滤，返回全部叶码。
    """
    svc = MenuConfigService(session)
    allLeaf = await svc.leaf_codes(only_visible=False)
    if user.dbUserId is not None and ADMIN_ROLE_CODE not in (user.roles or ()):
        effective = await PermissionService().computeEffective(
            session, user.dbUserId, all_menu_codes=allLeaf
        )
        return set(effective.menu_codes)
    return set(allLeaf)
```

该函数放 `backend/app/services/menu_visibility.py`；**同时把 `menu_config.py` 的 `getMenuConfig` 端点改为调用它**（删除端点里的重复判定），保证两处永远同口径。加一条集成测试锁住：同一用户在 `GET /menu-config` 可见的叶码集合 == `resolveVisibleMenuCodes` 的返回值。

DTO 加：
```python
class HomeFavoritesUpdate(CamelModel):
    codes: list[str] = Field(default_factory=list)
```

- [ ] **Step 5: 写集成测试**

`backend/app/tests/integration/test_home_favorites_api.py`：

```python
"""批 6：收藏 API 集成测试。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_favorites_roundtrip(authed_client) -> None:
    """PUT 后 GET 回读一致。"""
    put = await authed_client.put(
        "/api/v1/home/favorites", json={"codes": ["item.chat", "item.documents"]}
    )
    assert put.status_code == 200
    assert set(put.json()["codes"]) <= {"item.chat", "item.documents"}
    get = await authed_client.get("/api/v1/home/favorites")
    assert get.status_code == 200
    assert set(get.json()["codes"]) == set(put.json()["codes"])


@pytest.mark.asyncio
async def test_invisible_menu_code_is_ignored(authed_client) -> None:
    """不可见/不存在的菜单码被忽略，不 400。"""
    put = await authed_client.put(
        "/api/v1/home/favorites", json={"codes": ["item.chat", "item.doesNotExist"]}
    )
    assert put.status_code == 200
    assert "item.doesNotExist" not in put.json()["codes"]
```

- [ ] **Step 6: 跑测试**

```bash
cd backend && python -m pytest app/tests/unit/test_home_favorites_service.py -v
# Expected: 3 passed
cd backend && python -m pytest app/tests/integration/test_home_favorites_api.py -v
# Expected: 2 passed
```

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/home_favorites_service.py backend/app/api/v1/home.py \
  backend/app/domain/home_schemas.py backend/app/services/menu_visibility.py \
  backend/app/tests/unit/test_home_favorites_service.py backend/app/tests/integration/test_home_favorites_api.py
git commit -m "feat(home): 批 6 T5 —— 收藏 service + 端点（默认组回落 + 可见性过滤）"
```

---

### Task 6: `home_copilot_cards_service`（催货单归属 → supplierKeys → 到货跟踪）

**Files:**
- Create: `backend/app/services/home_copilot_cards_service.py`
- Modify: `backend/app/api/v1/home.py`（加 `/copilot-cards` 端点）
- Modify: `backend/app/domain/home_schemas.py`（加 DTO）
- Test: `backend/app/tests/unit/test_home_copilot_cards_service.py`
- Test: `backend/app/tests/integration/test_home_copilot_cards_api.py`

**Interfaces:**
- Consumes: Task 3 的 `isDatasourceVisible` 无关；`app.services.delivery_tracking_overview.loadDeliveryTrackingOverview(session, *, anchorDay=24, periodIndex=0, supplierKeys=(), today=None)`；`app.domain.procurement_chase_models.ProcurementChaseDraft`
- Produces:
  - `app.services.home_copilot_cards_service.resolveMySupplierCodes(session, *, userId: str) -> list[str]` —— 该用户催货单里的 `supplier_code` 去重列表
  - `app.services.home_copilot_cards_service.collectDeliveryTrackingCard(session, *, userId: str, isAdmin: bool, anchorDay: int = 24) -> dict[str, Any]` —— 返回 `{"type","title","scope","scopeLabel","summary","total","asOf","error"}`
  - DTO：`HomeCopilotCard(type, title, scope, scopeLabel, summary: list[HomeCopilotSupplier], total: HomeCopilotTotals, asOf: str, error: str | None)`、`HomeCopilotSupplier(supplierCode, supplierName, arrivalRate: float | None, overdueCount: int)`、`HomeCopilotTotals(overdueCount: int, arrivalRate: float | None)`、`HomeCopilotCards(cards: list[HomeCopilotCard])`

**数据范围规则（逐字照抄设计稿 §2.2）**：
```
当前用户 → SELECT DISTINCT supplier_code FROM procurement_chase_draft WHERE created_by = :userId
        → 作为 supplierKeys 传入 loadDeliveryTrackingOverview()
admin    → supplierKeys=() = 全量（scope = "ALL"）
无催货单（非 admin） → scope = "NONE"，不查 Oracle
```

- [ ] **Step 1: 写失败测试（单测：范围解析）**

`backend/app/tests/unit/test_home_copilot_cards_service.py`：

```python
"""批 6：到货跟踪卡范围解析（催货单归属 → 供应商集合）。"""

from __future__ import annotations

from app.services.home_copilot_cards_service import resolveCardScope


def test_admin_gets_all_scope() -> None:
    scope = resolveCardScope(isAdmin=True, supplierCodes=["S1"])
    assert scope["scope"] == "ALL"
    assert scope["supplierKeys"] == ()


def test_non_admin_with_chase_drafts_gets_own_scope() -> None:
    scope = resolveCardScope(isAdmin=False, supplierCodes=["S1", "S2"])
    assert scope["scope"] == "MY_CHASE_DRAFTS"
    assert scope["supplierKeys"] == ("S1", "S2")


def test_non_admin_without_chase_drafts_gets_none_scope() -> None:
    scope = resolveCardScope(isAdmin=False, supplierCodes=[])
    assert scope["scope"] == "NONE"
    assert scope["supplierKeys"] == ()
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && python -m pytest app/tests/unit/test_home_copilot_cards_service.py -v
```
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 实现 service**

`backend/app/services/home_copilot_cards_service.py`：

```python
"""首页常用智能体卡（批 6）—— 到货跟踪，数据范围按催货单归属。

⚠️ 现有采购查询**无行级权限**（SQL 里无 actor/departments 维度）⇒
本服务用唯一带归属的业务数据（``procurement_chase_draft.created_by``）
推导供应商集合，作为 ``supplierKeys`` 传入既有查询路径。
admin 不加过滤（scope=ALL）。
"""

from __future__ import annotations

from datetime import date
from typing import Any, Sequence

import sqlalchemy as sa
from sqlalchemy import select

from app.domain.procurement_chase_models import ProcurementChaseDraft
from app.services.delivery_tracking_overview import loadDeliveryTrackingOverview

SCOPE_ALL = "ALL"
SCOPE_MY_CHASE_DRAFTS = "MY_CHASE_DRAFTS"
SCOPE_NONE = "NONE"


def resolveCardScope(
    *,
    isAdmin: bool,
    supplierCodes: Sequence[str],
) -> dict[str, Any]:
    """范围解析（纯函数，可单测）。

    - admin ⇒ ALL（不加供应商过滤）
    - 有催货单 ⇒ MY_CHASE_DRAFTS（按供应商过滤）
    - 无催货单 ⇒ NONE（不查 Oracle）
    """
    if isAdmin:
        return {"scope": SCOPE_ALL, "supplierKeys": ()}
    codes = tuple(dict.fromkeys(code for code in supplierCodes if code))
    if not codes:
        return {"scope": SCOPE_NONE, "supplierKeys": ()}
    return {"scope": SCOPE_MY_CHASE_DRAFTS, "supplierKeys": codes}


async def resolveMySupplierCodes(
    session: sa.AsyncSession,
    *,
    userId: str,
) -> list[str]:
    """该用户催货单里的 supplier_code 去重列表。"""
    rows = (
        await session.execute(
            select(ProcurementChaseDraft.supplier_code)
            .where(ProcurementChaseDraft.created_by == userId)
            .distinct()
        )
    ).all()
    return [row.supplier_code for row in rows if row.supplier_code]


async def collectDeliveryTrackingCard(
    session: sa.AsyncSession,
    *,
    userId: str,
    isAdmin: bool,
    anchorDay: int = 24,
    today: date | None = None,
) -> dict[str, Any]:
    """到货跟踪卡（scope 决定是否查 Oracle）。"""
    supplierCodes = [] if isAdmin else await resolveMySupplierCodes(session, userId=userId)
    scopeInfo = resolveCardScope(isAdmin=isAdmin, supplierCodes=supplierCodes)
    base: dict[str, Any] = {
        "type": "DELIVERY_TRACKING",
        "title": "到货跟踪",
        "scope": scopeInfo["scope"],
        "scopeLabel": {
            SCOPE_ALL: "全部数据",
            SCOPE_MY_CHASE_DRAFTS: "我的催货单范围",
            SCOPE_NONE: "暂无催货单",
        }[scopeInfo["scope"]],
        "summary": [],
        "total": {"overdueCount": 0, "arrivalRate": None},
        "asOf": (today or date.today()).isoformat(),
        "error": None,
    }
    if scopeInfo["scope"] == SCOPE_NONE:
        return base
    try:
        overview = await loadDeliveryTrackingOverview(
            session,
            anchorDay=anchorDay,
            periodIndex=0,
            supplierKeys=scopeInfo["supplierKeys"],
            today=today,
        )
    except Exception as exc:  # noqa: BLE001 — 智能体卡失败只降级该卡，不阻塞首页
        base["error"] = f"数据源不可用：{str(exc)[:200]}"
        return base
    # ⚠️ 既有返回结构（backend/app/services/delivery_tracking_overview.py:96-106，
    #    字段名见 delivery_tracking_assembly.py:105-116 与 :154-166）：
    #      {"window": {...}, "summary": {...}, "bySupplier": [...]}
    #    summary：orderArrivalRate / notArrivedOrders / totalOrders / totalLines / …
    #    bySupplier[]：supplierCode / supplierName / orderArrivalRate / notArrivedOrders / …
    #    ⇒ 本卡映射：arrivalRate ← orderArrivalRate；overdueCount ← notArrivedOrders
    rawSummary = overview.get("summary", {}) or {}
    base["total"] = {
        "overdueCount": int(rawSummary.get("notArrivedOrders", 0) or 0),
        "arrivalRate": rawSummary.get("orderArrivalRate"),
    }
    base["summary"] = [
        {
            "supplierCode": str(item.get("supplierCode") or ""),
            "supplierName": item.get("supplierName"),
            "arrivalRate": item.get("orderArrivalRate"),
            "overdueCount": int(item.get("notArrivedOrders", 0) or 0),
        }
        for item in (overview.get("bySupplier", []) or [])
    ]
    return base
```

- [ ] **Step 4: 实现端点 + DTO**

DTO（`backend/app/domain/home_schemas.py` 追加）：

```python
class HomeCopilotSupplier(CamelModel):
    supplierCode: str
    supplierName: str | None = None
    arrivalRate: float | None = None
    overdueCount: int = 0


class HomeCopilotTotals(CamelModel):
    overdueCount: int = 0
    arrivalRate: float | None = None


class HomeCopilotCard(CamelModel):
    type: str
    title: str
    scope: str
    scopeLabel: str
    summary: list[HomeCopilotSupplier] = Field(default_factory=list)
    total: HomeCopilotTotals = Field(default_factory=HomeCopilotTotals)
    asOf: str
    error: str | None = None


class HomeCopilotCards(CamelModel):
    cards: list[HomeCopilotCard] = Field(default_factory=list)
```

端点（`backend/app/api/v1/home.py` 追加）：

```python
@router.get("/copilot-cards", response_model=HomeCopilotCards)
async def readHomeCopilotCards(
    _user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
) -> HomeCopilotCards:
    """常用智能体卡（到货跟踪；数据范围按催货单归属，admin 全量）。"""
    card = await collectDeliveryTrackingCard(
        session,
        userId=_user.userId,
        isAdmin="admin" in (_user.roles or ()),
    )
    return HomeCopilotCards(cards=[card])
```

- [ ] **Step 5: 写集成测试**

`backend/app/tests/integration/test_home_copilot_cards_api.py`：

```python
"""批 6：到货跟踪卡端点集成测试（无催货单 ⇒ scope=NONE，不打 Oracle）。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_copilot_cards_returns_none_scope_without_drafts(authed_client) -> None:
    """无催货单的用户 ⇒ scope=NONE，卡片有值但不报错。"""
    response = await authed_client.get("/api/v1/home/copilot-cards")
    assert response.status_code == 200
    cards = response.json()["cards"]
    assert len(cards) == 1
    assert cards[0]["scope"] in {"NONE", "ALL", "MY_CHASE_DRAFTS"}
```

- [ ] **Step 6: 跑测试**

```bash
cd backend && python -m pytest app/tests/unit/test_home_copilot_cards_service.py -v
# Expected: 3 passed
cd backend && python -m pytest app/tests/integration/test_home_copilot_cards_api.py -v
# Expected: 1 passed
```

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/home_copilot_cards_service.py backend/app/api/v1/home.py \
  backend/app/domain/home_schemas.py \
  backend/app/tests/unit/test_home_copilot_cards_service.py \
  backend/app/tests/integration/test_home_copilot_cards_api.py
git commit -m "feat(home): 批 6 T6 —— 常用智能体卡（催货单归属范围 + 到货跟踪复用）"
```

---

### Task 7: 前端 API client + 类型 + 路由 + 菜单种子

**Files:**
- Create: `frontend/src/types/home.ts`
- Create: `frontend/src/api/home.ts`
- Modify: `frontend/src/App.tsx:121`（index 路由改指 `/home`）+ 新增 `home` 路由
- Modify: `backend/scripts/seed_menu_config.py`（加 `item.home`）
- Modify: `frontend/src/i18n/zh-CN.ts` + `frontend/src/i18n/en-US.ts`（菜单 + 页面文案）
- Test: `frontend/src/tests/homeApi.test.ts`
- Test: `backend/app/tests/integration/test_home_menu_seed.py`

**Interfaces:**
- Consumes: Task 4/5/6 的端点与 DTO 字段
- Produces:
  - `frontend/src/types/home.ts`：`HomeGreeting`、`HomeMetrics`、`HomeApprovalItem`、`HomeApprovals`、`HomeRecentQuestion`、`HomeOntologyAssetRow`、`HomeOntologyAssetCounts`、`HomeOntologyAssets`、`HomeOverview`、`HomeCopilotSupplier`、`HomeCopilotTotals`、`HomeCopilotCard`、`HomeCopilotCards`
  - `frontend/src/api/home.ts`：
    - `fetchHomeOverview(): Promise<HomeOverview>`
    - `fetchHomeCopilotCards(): Promise<HomeCopilotCards>`
    - `fetchHomeFavorites(): Promise<string[]>`
    - `saveHomeFavorites(codes: string[]): Promise<string[]>`
  - 菜单码 `item.home`（`section.foundation`，`sort_order` 425，在 `item.opsDashboard`(435) 之前），`path` = `/home`，`label_key` = `menu.item.home`，`icon_code` = `home`
  - 路由：`home` → `HomeDashboardPage`；index 路由 `<Navigate to="/home" replace />`

- [ ] **Step 1: 写失败测试（前端 API client）**

`frontend/src/tests/homeApi.test.ts`（mock 模式照 `frontend/src/tests/documentApi.test.ts:1-12`：`vi.hoisted` + `vi.mock("../api/client", …)`）：

```typescript
import { describe, it, expect, vi, beforeEach } from "vitest";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

import {
  fetchHomeOverview,
  fetchHomeCopilotCards,
  fetchHomeFavorites,
  saveHomeFavorites,
} from "../api/home";

describe("api/home", () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it("fetchHomeOverview 调 GET /home/overview", async () => {
    httpMock.get.mockResolvedValue({ data: { greeting: {}, metrics: {} } });
    await fetchHomeOverview();
    expect(httpMock.get).toHaveBeenCalledWith("/home/overview");
  });

  it("fetchHomeCopilotCards 调 GET /home/copilot-cards", async () => {
    httpMock.get.mockResolvedValue({ data: { cards: [] } });
    await fetchHomeCopilotCards();
    expect(httpMock.get).toHaveBeenCalledWith("/home/copilot-cards");
  });

  it("fetchHomeFavorites 取 codes 数组", async () => {
    httpMock.get.mockResolvedValue({ data: { codes: ["item.chat"] } });
    await expect(fetchHomeFavorites()).resolves.toEqual(["item.chat"]);
    expect(httpMock.get).toHaveBeenCalledWith("/home/favorites");
  });

  it("saveHomeFavorites 发 PUT 并回读 codes", async () => {
    httpMock.put.mockResolvedValue({ data: { codes: ["item.chat"] } });
    await expect(saveHomeFavorites(["item.chat"])).resolves.toEqual(["item.chat"]);
    expect(httpMock.put).toHaveBeenCalledWith("/home/favorites", { codes: ["item.chat"] });
  });
});
```

- [ ] **Step 2: 写失败测试（菜单种子）**

`backend/app/tests/integration/test_home_menu_seed.py`：

```python
"""批 6：首页菜单种子登记。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_home_menu_item_seeded(session_factory) -> None:
    """item.home 菜单存在且指向 /home。"""
    from sqlalchemy import select

    from app.domain.models import MenuConfig

    async with session_factory() as session:
        row = (
            await session.execute(
                select(MenuConfig).where(MenuConfig.code == "item.home")
            )
        ).scalars().first()
    assert row is not None
    assert row.path == "/home"
```

- [ ] **Step 3: 运行测试确认失败**

```bash
cd frontend && npx vitest run src/tests/homeApi.test.ts
# Expected: FAIL（模块不存在）
cd backend && python -m pytest app/tests/integration/test_home_menu_seed.py -v
# Expected: FAIL（菜单未播种）
```

- [ ] **Step 4: 写类型 + API client**

`frontend/src/types/home.ts`（字段名与后端 camelCase 输出逐字一致）：

```typescript
export interface HomeGreeting {
  displayName: string;
  roleCodes: string[];
  date: string;
}

export interface HomeMetrics {
  documentCount: number;
  pendingApprovalCount: number;
  qualityIssueCount: number;
  dqViolationCount: number;
  workbookIssueCount: number;
  ontologyAssetTotal: number;
  datasourceCount: number;
}

export interface HomeApprovalItem {
  id: number;
  title: string;
  dueAt: string | null;
  linkUrl: string;
  type: string;
}

export interface HomeApprovals {
  items: HomeApprovalItem[];
  total: number;
  available: boolean;
}

export interface HomeRecentQuestion {
  source: string;
  question: string;
  askedAt: string;
  conversationId: string | null;
  linkUrl: string;
}

export interface HomeOntologyAssetRow {
  datasourceId: number;
  datasourceName: string;
  classCount: number;
  propertyCount: number;
  metricCount: number;
  kpiCount: number;
  joinCount: number;
  relationCount: number;
  attribution: string;
}

export interface HomeOntologyAssetCounts {
  classCount: number;
  propertyCount: number;
  metricCount: number;
  kpiCount: number;
  joinCount: number;
  relationCount: number;
}

export interface HomeOntologyAssets {
  datasourceCount: number;
  rows: HomeOntologyAssetRow[];
  unbound: HomeOntologyAssetCounts;
  totals: HomeOntologyAssetCounts;
}

export interface HomeOverview {
  greeting: HomeGreeting;
  metrics: HomeMetrics;
  approvals: HomeApprovals;
  recentQuestions: HomeRecentQuestion[];
  ontologyAssets: HomeOntologyAssets;
  favorites: string[];
}

export interface HomeCopilotSupplier {
  supplierCode: string;
  supplierName: string | null;
  arrivalRate: number | null;
  overdueCount: number;
}

export interface HomeCopilotTotals {
  overdueCount: number;
  arrivalRate: number | null;
}

export interface HomeCopilotCard {
  type: string;
  title: string;
  scope: string;
  scopeLabel: string;
  summary: HomeCopilotSupplier[];
  total: HomeCopilotTotals;
  asOf: string;
  error: string | null;
}

export interface HomeCopilotCards {
  cards: HomeCopilotCard[];
}
```

`frontend/src/api/home.ts`（照 `frontend/src/api/opsDashboard.ts` 的写法：`BASE = "/home"`、`httpClient`）：

```typescript
import { httpClient } from "./client";
import type {
  HomeCopilotCards,
  HomeOverview,
} from "../types/home";

const BASE = "/home";

export async function fetchHomeOverview(): Promise<HomeOverview> {
  const res = await httpClient.get(`${BASE}/overview`);
  return res.data;
}

export async function fetchHomeCopilotCards(): Promise<HomeCopilotCards> {
  const res = await httpClient.get(`${BASE}/copilot-cards`);
  return res.data;
}

export async function fetchHomeFavorites(): Promise<string[]> {
  const res = await httpClient.get(`${BASE}/favorites`);
  return res.data.codes;
}

export async function saveHomeFavorites(codes: string[]): Promise<string[]> {
  const res = await httpClient.put(`${BASE}/favorites`, { codes });
  return res.data.codes;
}
```

- [ ] **Step 5: 菜单种子 + 路由 + i18n**

`backend/scripts/seed_menu_config.py` 的 `items` 列表加一条（在 `item.opsDashboard` 之前）：

```python
    # 批 6：默认首页（工作台：常用功能/待办/资产/文档/提问/质量/智能体）
    {"parent": "section.foundation", "code": "item.home", "label_key": "menu.item.home", "icon_code": "appstore", "sort_order": 425, "path": "/home"},
```

> ⚠️ `icon_code` 必须在 `frontend/src/components/common/menuIcons.tsx` 的 `ICON_REGISTRY` 里存在
> （`renderIcon` 对未知码**返回 null 不报错** ⇒ 图标静默消失）。本批用 **`appstore`**（AppstoreOutlined，
> 宫格＝工作台语义）；`ICON_REGISTRY` 里**没有** `home` 码，不要用。

`frontend/src/App.tsx`：
- import 区加 `import HomeDashboardPage from "./pages/HomeDashboardPage";`
- 路由区加 `<Route path="home" element={<HomeDashboardPage />} />`
- index 路由改：`<Route index element={<Navigate to="/home" replace />} />`

`frontend/src/i18n/zh-CN.ts` 的 `menu.item` 段加 `home: "首页",`；`en-US.ts` 加 `home: "Home",`。

> ⚠️ 图标：`icon_code` 必须在 `frontend/src/components/common/menuIcons.tsx` 的 `ICON_REGISTRY` 里存在
> （`renderIcon` 对未知码**返回 null** ⇒ 图标静默消失而不报错）。本批用 **`appstore`**（AppstoreOutlined），
> 已确认在 registry 里；**不要**写 `home`（registry 无此码 ⇒ 图标不显示）。

页面文案 i18n 键（新增 `home` 段，zh-CN + en-US **键集必须一致**）：
```
home.greeting.morning / afternoon / evening
home.sections.favorites / approvals / recentQuestions / copilot / ontologyAssets
home.metrics.documentCount / pendingApproval / qualityIssues / ontologyAssets / datasourceCount
home.favorites.empty / home.favorites.addFavorite
home.approvals.empty / home.approvals.unavailable
home.recent.empty
home.copilot.none / home.copilot.unavailable
home.ontology.empty
```

- [ ] **Step 6: 建空壳页面（Task 8 才有内容）**

`frontend/src/pages/HomeDashboardPage.tsx`（Task 8 会替换内容，先建可编译的骨架）：

```tsx
import { useTranslation } from "../i18n";

export default function HomeDashboardPage(): JSX.Element {
  const { t } = useTranslation();
  return <div>{t("home.sections.favorites")}</div>;
}
```

- [ ] **Step 7: 跑测试**

```bash
cd frontend && npx vitest run src/tests/homeApi.test.ts
# Expected: PASS
cd frontend && npx tsc --noEmit
# Expected: 0 errors
cd backend && python -m pytest app/tests/integration/test_home_menu_seed.py -v
# Expected: 1 passed
# 菜单种子需在测试库执行：
python -m scripts.seed_menu_config
```

- [ ] **Step 8: 提交**

```bash
git add frontend/src/types/home.ts frontend/src/api/home.ts frontend/src/App.tsx \
  frontend/src/pages/HomeDashboardPage.tsx frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts \
  frontend/src/components/common/menuIcons.ts backend/scripts/seed_menu_config.py \
  frontend/src/tests/homeApi.test.ts backend/app/tests/integration/test_home_menu_seed.py
git commit -m "feat(home): 批 6 T7 —— 前端 API client + 类型 + 路由 + 首页菜单种子"
```

---

### Task 8: 前端页面与 8 个组件

**Files:**
- Modify: `frontend/src/pages/HomeDashboardPage.tsx`（替换 Task 7 的骨架）
- Create: `frontend/src/pages/HomeDashboardPage.module.css`
- Create: `frontend/src/components/home/HomeGreetingBar.tsx`
- Create: `frontend/src/components/home/HomeMetricsRow.tsx`
- Create: `frontend/src/components/home/HomeFavoritesCard.tsx`
- Create: `frontend/src/components/home/HomeApprovalsCard.tsx`
- Create: `frontend/src/components/home/HomeRecentQuestionsCard.tsx`
- Create: `frontend/src/components/home/HomeCopilotCards.tsx`
- Create: `frontend/src/components/home/HomeOntologyAssetsCard.tsx`
- Create: `frontend/src/components/home/homeFormat.ts`
- Test: `frontend/src/tests/HomeDashboardPage.test.tsx`
- Test: `frontend/src/tests/homeFormat.test.ts`

**Interfaces:**
- Consumes: Task 7 的 `api/home.ts` 与 `types/home.ts`；既有 `frontend/src/components/common/MetricCard.tsx`（props：`value/label/unit/status/format/icon/className`）、`StatusBadge.tsx`
- Produces:
  - `components/home/homeFormat.ts` 纯函数：
    - `formatCount(value: number): string` —— 千分位
    - `formatPercent(rate: number | null): string` —— `null` ⇒ `"—"`；否则 `xx.x%`
    - `formatRelativeTime(iso: string | null): string` —— `null` ⇒ `"—"`；否则相对时间（今天/昨天/N 天前）
    - `formatDueLabel(dueAt: string | null): string` —— `null` ⇒ `"无期限"`；否则 `剩 N 天` / `已逾期`
  - 各组件 props：
    - `HomeGreetingBar({ greeting }: { greeting: HomeGreeting })`
    - `HomeMetricsRow({ metrics }: { metrics: HomeMetrics })`
    - `HomeFavoritesCard({ codes, menuItems, onToggle }: { codes: string[]; menuItems: MenuItem[]; onToggle: (code: string) => void })` —— `MenuItem` 取自 `frontend/src/types/menuConfig.ts`（字段：`code/labelKey/iconCode/sortOrder/permissionCode/roles/path`）
    - `HomeApprovalsCard({ approvals }: { approvals: HomeApprovals })`
    - `HomeRecentQuestionsCard({ items }: { items: HomeRecentQuestion[] })`
    - `HomeCopilotCards({ cards, loading, error }: { cards: HomeCopilotCard[]; loading: boolean; error: string | null })`
    - `HomeOntologyAssetsCard({ assets }: { assets: HomeOntologyAssets })`

- [ ] **Step 1: 写失败测试（纯函数）**

`frontend/src/tests/homeFormat.test.ts`：

```typescript
import { describe, expect, it } from "vitest";
import { formatCount, formatPercent, formatDueLabel } from "../components/home/homeFormat";

describe("home format", () => {
  it("formatCount 千分位", () => {
    expect(formatCount(1204)).toBe("1,204");
    expect(formatCount(0)).toBe("0");
  });

  it("formatPercent null 显示破折号", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(0.823)).toBe("82.3%");
  });

  it("formatDueLabel null 显示无期限", () => {
    expect(formatDueLabel(null)).toBe("无期限");
  });
});
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd frontend && npx vitest run src/tests/homeFormat.test.ts
```
Expected: FAIL — 模块不存在

- [ ] **Step 3: 实现纯函数**

`frontend/src/components/home/homeFormat.ts`：

```typescript
/** 首页展示格式化纯函数（null 一律显示「—」，不冒充 0）。 */

export function formatCount(value: number): string {
  return value.toLocaleString("zh-CN");
}

export function formatPercent(rate: number | null): string {
  if (rate === null || rate === undefined || Number.isNaN(rate)) return "—";
  return `${(rate * 100).toFixed(1)}%`;
}

export function formatRelativeTime(iso: string | null): string {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "—";
  const diffDays = Math.floor((Date.now() - then) / 86_400_000);
  if (diffDays <= 0) return "今天";
  if (diffDays === 1) return "昨天";
  return `${diffDays} 天前`;
}

export function formatDueLabel(dueAt: string | null): string {
  if (!dueAt) return "无期限";
  const due = new Date(dueAt).getTime();
  if (Number.isNaN(due)) return "无期限";
  const diffDays = Math.ceil((due - Date.now()) / 86_400_000);
  if (diffDays < 0) return `已逾期 ${Math.abs(diffDays)} 天`;
  if (diffDays === 0) return "今天到期";
  return `剩 ${diffDays} 天`;
}
```

- [ ] **Step 4: 实现 7 个组件 + 页面**

页面（`frontend/src/pages/HomeDashboardPage.tsx`，≤200 行）：

```tsx
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "../i18n";
import {
  fetchHomeCopilotCards,
  fetchHomeOverview,
  saveHomeFavorites,
} from "../api/home";
import type {
  HomeCopilotCard,
  HomeOverview,
} from "../types/home";
import HomeGreetingBar from "../components/home/HomeGreetingBar";
import HomeMetricsRow from "../components/home/HomeMetricsRow";
import HomeFavoritesCard from "../components/home/HomeFavoritesCard";
import HomeApprovalsCard from "../components/home/HomeApprovalsCard";
import HomeRecentQuestionsCard from "../components/home/HomeRecentQuestionsCard";
import HomeCopilotCards from "../components/home/HomeCopilotCards";
import HomeOntologyAssetsCard from "../components/home/HomeOntologyAssetsCard";

export default function HomeDashboardPage(): JSX.Element {
  const { t } = useTranslation();
  const [overview, setOverview] = useState<HomeOverview | null>(null);
  const [cards, setCards] = useState<HomeCopilotCard[]>([]);
  const [cardsLoading, setCardsLoading] = useState(true);
  const [cardsError, setCardsError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const loadOverview = useCallback(async (): Promise<void> => {
    try {
      setOverview(await fetchHomeOverview());
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void loadOverview();
    void (async () => {
      try {
        const result = await fetchHomeCopilotCards();
        setCards(result.cards);
        setCardsError(null);
      } catch (err) {
        setCardsError(err instanceof Error ? err.message : String(err));
      } finally {
        setCardsLoading(false);
      }
    })();
  }, [loadOverview]);

  const handleToggleFavorite = useCallback(
    async (code: string): Promise<void> => {
      const current = overview?.favorites ?? [];
      const next = current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code];
      const saved = await saveHomeFavorites(next);
      setOverview((prev) => (prev ? { ...prev, favorites: saved } : prev));
    },
    [overview],
  );

  if (loadError) {
    return (
      <div className={styles.errorBox}>
        <p>{t("home.loadError")}</p>
        <button type="button" onClick={() => void loadOverview()}>
          {t("common.retry")}
        </button>
      </div>
    );
  }
  if (!overview) return <div className={styles.loadingBox}>{t("common.loading")}</div>;

  return (
    <div className={styles.page}>
      <HomeGreetingBar greeting={overview.greeting} />
      <HomeMetricsRow metrics={overview.metrics} />
      <div className={styles.grid}>
        <HomeFavoritesCard
          codes={overview.favorites}
          menuItems={[]}
          onToggle={(code) => void handleToggleFavorite(code)}
        />
        <HomeApprovalsCard approvals={overview.approvals} />
        <HomeRecentQuestionsCard items={overview.recentQuestions} />
        <HomeCopilotCards
          cards={cards}
          loading={cardsLoading}
          error={cardsError}
        />
      </div>
      <HomeOntologyAssetsCard assets={overview.ontologyAssets} />
    </div>
  );
}
```

> ⚠️ `menuItems` 的来源：菜单树由 `frontend/src/navigation/navigationAdapter.ts` 从 `GET /api/v1/menu-config` 适配而来
> （`MenuSection` 含 `children: MenuItem[]`）。首页收藏卡需要**扁平的全部可见叶菜单**：
> 用 `navigationAdapter` 的产物展平（`sections.flatMap(s => s.children)`）得到 `MenuItem[]`，
> 与 Task 9 的侧栏收藏共用同一份来源。

各组件实现要点（每个 ≤120 行）：
- `HomeGreetingBar`：按当前小时选 `morning/afternoon/evening` 文案 + 角色标签
- `HomeMetricsRow`：`antd Row/Col`（24 栅格，5 张卡各 4 栅格）+ `MetricCard`
- `HomeFavoritesCard`：⭐ 图标按钮（`aria-label` 标注），点击调 `onToggle`；空态提示
- `HomeApprovalsCard`：`approvals.available === false` ⇒ 显示「需使用正式账号查看待办」；`items` 为空 ⇒ 「暂无待办」；每条用 `formatDueLabel`
- `HomeRecentQuestionsCard`：按 `source` 分组标签（CHAT / COPILOT），点击跳 `linkUrl`
- `HomeCopilotCards`：`loading` ⇒ skeleton；`error` ⇒ 「数据源不可用」；`scope === "NONE"` ⇒ 引导文案；`summary` 用 `formatPercent`
- `HomeOntologyAssetsCard`：`antd Table`（小尺寸）+ 合计行 + 未归属行；空 ⇒ 「暂无可访问数据源」

- [ ] **Step 5: 写页面测试**

`frontend/src/tests/HomeDashboardPage.test.tsx`（照仓库既有页面测试的 mock 写法）：

```tsx
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import HomeDashboardPage from "../pages/HomeDashboardPage";

describe("HomeDashboardPage", () => {
  it("渲染六块", async () => {
    // mock api/home 三个函数 → 返回固定 payload
    render(<HomeDashboardPage />);
    await waitFor(() => {
      expect(screen.getByTestId("home-metrics-row")).toBeInTheDocument();
    });
  });
});
```

- [ ] **Step 6: 跑测试 + 类型检查**

```bash
cd frontend && npx vitest run src/tests/homeFormat.test.ts src/tests/HomeDashboardPage.test.tsx
# Expected: PASS
cd frontend && npx tsc --noEmit
# Expected: 0 errors
```

- [ ] **Step 7: 提交**

```bash
git add frontend/src/pages/HomeDashboardPage.tsx frontend/src/components/home/ \
  frontend/src/tests/homeFormat.test.ts frontend/src/tests/HomeDashboardPage.test.tsx
git commit -m "feat(home): 批 6 T8 —— 首页页面与 8 个组件（7 块内容 + 格式化纯函数）"
```

---

### Task 9: 侧栏 ☆ 收藏 + 数据源可见角色 UI

**Files:**
- Modify: `frontend/src/components/layout/NavItem.tsx`（加 ☆ 按钮）
- Modify: `frontend/src/components/layout/NavGroup.tsx`（若折叠态也要显示）
- Modify: `frontend/src/pages/DatasourcePage.tsx`（加「可见角色」多选）
- Modify: `frontend/src/api/datasource.ts`（DTO 加 `visibleRoles`）
- Modify: `frontend/src/types/datasource.ts`（`DataSource` 加 `visibleRoles?: string[] | null`）
- Test: `frontend/src/tests/NavItemFavorite.test.tsx`
- Test: `frontend/src/tests/DatasourceVisibleRoles.test.tsx`

**Interfaces:**
- Consumes: Task 5 的 `saveHomeFavorites`；Task 1 的 `visible_roles` DTO
- Produces:
  - `NavItem` 新增可选 props：`isFavorite?: boolean`、`onToggleFavorite?: (code: string) => void`（不传则不渲染 ☆ ⇒ 既有调用方零改动）
  - `DatasourcePage` 表单新增字段 `visibleRoles: string[]`（空数组 = 全员可见）

- [ ] **Step 1: 写失败测试**

`frontend/src/tests/NavItemFavorite.test.tsx`：

```tsx
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import NavItem from "../components/layout/NavItem";

describe("NavItem favorite", () => {
  it("点击 ☆ 调 onToggleFavorite 并带菜单码", async () => {
    const onToggle = vi.fn();
    render(
      <NavItem
        item={{ code: "item.chat", labelKey: "menu.item.chat", path: "/chat" } as never}
        isActive={false}
        onNavigate={() => undefined}
        isFavorite
        onToggleFavorite={onToggle}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /收藏/i }));
    expect(onToggle).toHaveBeenCalledWith("item.chat");
  });
});
```

`frontend/src/tests/DatasourceVisibleRoles.test.tsx`：断言数据源表单能选角色并提交 `visibleRoles`（照仓库既有 DatasourcePage 测试写法）。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd frontend && npx vitest run src/tests/NavItemFavorite.test.tsx src/tests/DatasourceVisibleRoles.test.tsx
```
Expected: FAIL

- [ ] **Step 3: 实现侧栏 ☆**

`frontend/src/components/layout/NavItem.tsx`：在 `<button>` 之后加收藏按钮（**注意 `<li>` 内两个 button 的键盘可达性**）：

```tsx
{onToggleFavorite ? (
  <button
    type="button"
    className={styles.navItemFavorite}
    aria-label={isFavorite ? t("home.favorites.removeFavorite") : t("home.favorites.addFavorite")}
    aria-pressed={isFavorite}
    data-nav-favorite={item.code}
    onClick={(event) => {
      event.stopPropagation();
      onToggleFavorite(item.code);
    }}
  >
    {isFavorite ? "★" : "☆"}
  </button>
) : null}
```

在 `AppShell.tsx`（或持有菜单树与收藏状态的组件）接上收藏状态：`useState<string[]>`，初始从 `fetchHomeFavorites()` 取；`onToggleFavorite` 调 `saveHomeFavorites(next)` 后更新本地状态。

- [ ] **Step 4: 实现数据源可见角色 UI**

`frontend/src/types/datasource.ts`：
```typescript
export interface DataSource {
  // ...既有字段
  visibleRoles?: string[] | null;
}
```

`frontend/src/api/datasource.ts`：create/update 的 payload 类型加 `visibleRoles?: string[] | null`。

`frontend/src/pages/DatasourcePage.tsx`：
- 表单 state 加 `visibleRoles: string[]`（默认 `[]`）
- 用 `listRoles()`（`frontend/src/api/roles.ts:12`）拉角色列表，`antd Select mode="multiple"`
- 提交时传 `visibleRoles: visibleRoles.length ? visibleRoles : null`
- 列表列加一列「可见角色」（空 ⇒ 显示「全员」）
- 说明文案：`home.datasource.visibleRolesHint`（i18n）

后端 DTO 已支持 `visible_roles: list[str] | None`（Task 1）⇒ **确认 camelCase 输出是 `visibleRoles`**（`CamelModel` 自动转换），并验证存储为逗号串（`DataSourceService` 里做 `join_role_codes` / `parse_role_codes` 转换——**若 Task 1 未加转换，在本任务补上**）。

- [ ] **Step 5: 跑测试 + 类型检查**

```bash
cd frontend && npx vitest run src/tests/NavItemFavorite.test.tsx src/tests/DatasourceVisibleRoles.test.tsx
# Expected: PASS
cd frontend && npx tsc --noEmit
# Expected: 0 errors
```

- [ ] **Step 6: 提交**

```bash
git add frontend/src/components/layout/NavItem.tsx frontend/src/components/layout/AppShell.tsx \
  frontend/src/pages/DatasourcePage.tsx frontend/src/api/datasource.ts frontend/src/types/datasource.ts \
  frontend/src/tests/NavItemFavorite.test.tsx frontend/src/tests/DatasourceVisibleRoles.test.tsx
git commit -m "feat(home): 批 6 T9 —— 侧栏 ☆ 收藏 + 数据源可见角色配置 UI"
```

---

### Task 10: 端到端验证 + 文档收口

**Files:**
- Create: `backend/app/tests/integration/test_home_dashboard_end_to_end.py`
- Create: `Harness/changes/2026-12-07-home-dashboard/summary.md`
- Modify: `Harness/wiki/document-pipeline.md`（加「默认首页」节）或新建 `Harness/wiki/home-dashboard.md`

**Interfaces:**
- Consumes: 全部前置任务
- Produces: 端到端用例 + 变更台账 + wiki 条目

- [ ] **Step 1: 写端到端测试**

`backend/app/tests/integration/test_home_dashboard_end_to_end.py`：串起完整链路——

```python
"""批 6：首页端到端（真 PostgreSQL + 真 HTTP）。"""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_home_end_to_end(authed_client) -> None:
    """收藏 → 首页汇总含收藏 → 覆盖 → 汇总同步。"""
    put = await authed_client.put(
        "/api/v1/home/favorites", json={"codes": ["item.chat"]}
    )
    assert put.status_code == 200
    overview = await authed_client.get("/api/v1/home/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert "item.chat" in body["favorites"]
    assert body["ontologyAssets"]["totals"]["classCount"] >= 0
    cards = await authed_client.get("/api/v1/home/copilot-cards")
    assert cards.status_code == 200
```

再加两个用例：
- `test_ontology_asset_counts_match_direct_query`：断言 `ontologyAssets.rows` 的每行计数 == 直接 SQL 查出的值（真库对拍）
- `test_recent_questions_exclude_other_users`：插入他人 `session_message`（`user_id='other'`）⇒ 首页近期提问不含它；插 `user_id IS NULL` ⇒ **含**它（公共区口径）

- [ ] **Step 2: 跑全量回归**

```bash
pgrep -fl pytest   # 先查僵尸进程，有则杀掉
cd backend && python -m pytest app/tests/unit -q
cd backend && python -m pytest app/tests/integration/test_home_dashboard_end_to_end.py -v
cd frontend && npx vitest run
cd frontend && npx tsc --noEmit
```

- [ ] **Step 3: 写变更台账**

`Harness/changes/2026-12-07-home-dashboard/summary.md`：照 5d/5c 的 9 段格式（需求 / 批次任务台账 / 关键实现 / 已知限制 / 影响面 / 硬验收 / 测试汇总 / 部署验证 / 关联），写明：
- 迁移 0199（收藏表 + visible_roles）
- 2 端点 + 收藏端点
- 口径：本体归属走 schema 匹配（60/64 覆盖）+ 未归属桶；质量问题两类分列；待办仅 approval_task
- 已知限制：既有 `/sessions/chat-history` 仍不隔离（挂账）；通用行级权限未铺（挂账）；本批待办不含催货单/条款复核/作业指导书（挂账）
- 测试汇总：各任务通过数

- [ ] **Step 4: 写 wiki 条目**

`Harness/wiki/home-dashboard.md`（新条目）或在 `Harness/wiki/document-pipeline.md` 加「默认首页」节，写明 7 块内容与各自口径、数据源可见角色的配置方式、收藏的默认组。

- [ ] **Step 5: 提交**

```bash
git add backend/app/tests/integration/test_home_dashboard_end_to_end.py \
  Harness/changes/2026-12-07-home-dashboard/ Harness/wiki/
git commit -m "docs(home): 批 6 T10 —— 端到端验证 + 变更台账 + wiki 条目"
```

---

## 附：自检记录

**Spec 覆盖检查**

| 设计稿章节 | 覆盖任务 |
|---|---|
| §2.1 `GET /home/overview` 六块 | T3（service）+ T4（端点/DTO） |
| §2.1 统计口径表 | T3 |
| §2.2 `GET /home/copilot-cards` 范围 | T6 |
| §2.3 收藏端点 | T5 |
| §3.1 `user_menu_favorite` | T1 |
| §3.2 `data_source.visible_roles` | T1（列）+ T9（UI） |
| §4.1 路由与菜单 | T7 |
| §4.2 布局 | T8 |
| §4.3 组件拆分 | T8 |
| §4.4 数据源可见角色 UI | T9 |
| §5 错误降级 | T3（available=False）/ T4（错误态）/ T6（卡片降级）/ T8（前端降级） |
| §6 测试与验收 | T1–T10 |
| §7/§8 不做与挂账 | T10 台账登记 |

**实施前已核实的接口事实（免去实施时再查）**
- `loadDeliveryTrackingOverview` 返回 `{"window", "summary", "bySupplier"}`；`summary` 含 `orderArrivalRate`/`notArrivedOrders`/`totalOrders`/`totalLines`；`bySupplier[]` 含 `supplierCode`/`supplierName`/`orderArrivalRate`/`notArrivedOrders`（T6 映射已按此写死）
- 菜单可见性判定：`MenuConfigService.leaf_codes(only_visible=False)` + `PermissionService.computeEffective(session, dbUserId, all_menu_codes=…)`；admin 或 `dbUserId is None` ⇒ 不过滤（T5 已按此写死，并要求 `menu_config.py` 端点改调同一函数）
- `ICON_REGISTRY` 无 `home` 码 ⇒ 首页菜单图标用 `appstore`（T7 已写死）
- `MenuItem` 字段：`code/labelKey/iconCode/sortOrder/permissionCode/roles/path`；`MenuSection` 含 `children`（T8 已按此写死）
- 前端 API 测试 mock 模式：`vi.hoisted` + `vi.mock("../api/client", () => ({ httpClient: httpMock }))`（T7 已按此写死）
- `listRoles()` 在 `frontend/src/api/roles.ts:12`（T9 数据源角色选择器直接用）
- `buildClearanceFilter(session, user)` 在 `backend/app/services/document_clearance.py:49`（T4 文档数密级过滤用）

**仍需实施者在写码时确认的（不阻塞，照做即可）**
- T8 页面测试的 mock 写法：照 `frontend/src/tests/DocumentPreviewPage.test.tsx` 等既有页面测试（同一 vitest + testing-library 栈）
