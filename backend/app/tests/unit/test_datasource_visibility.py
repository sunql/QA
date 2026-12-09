"""P0：L0 数据源可见性服务端强制（单一判定来源 + 列表过滤 + 入口守卫）。

设计文档：``docs/superpowers/specs/2026-12-09-data-table-permission-design.md`` §8。

覆盖三块：

1. **纯函数 ``isDatasourceVisible``** —— 可见性判定的**单一来源**
   （``app.services.datasource_service``）；首页统计也调它 ⇒ 不会出现
   「首页说不可见、查询却能跑」的两套口径。
2. **``assertDatasourceVisible``** —— 不可见 ⇒ ``PermissionDeniedError``（403）。
3. **列表端点**（``GET /api/v1/datasources``）—— 普通用户只看得到可见数据源；
   admin 恒看全部（管理面要能配 ``visible_roles``，否则管理员配不了权限）。

⚠️ 角色码口径（与仓内既有 ``parse_role_codes`` 一致，**不做大小写归一**）：
``visible_roles`` 存逗号串，解析走 ``app.domain.role_codes.parse_role_codes``；
判定为**精确匹配**（``"buyer"`` ≠ ``"Buyer"``）⇒ 与
``app.services.home_dashboard_service.isDatasourceVisible`` 的既有行为逐字等价
（该文件既有单测 ``test_role_match_is_case_sensitive`` 钉住此口径）。

⚠️ stub 模式陷阱（计划陷阱 #9）：``AUTH_MODE=stub`` 下 ``getCurrentUser`` 的 stub 头
**命中 DB 用户**时加载的是 **DB roles**（``app/dependencies.py`` 的
``_loadDbRolesAndOrgs``），不是头里的字符串 ⇒ 列表过滤必须用
``CurrentUser.roles``（已是 DB 加载后的），**不能直接读 ``X-User-Roles`` 头**
⇒ 本文件用真实 ``getCurrentUser`` + 真实 DB 用户覆盖这一条。

本仓 unit/ 作用域统一走真实 PostgreSQL（``app/tests/unit/conftest.py``）。
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import datasource as datasourceApi
from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.exceptions import PermissionDeniedError
from app.domain.models import DataSource, Role, User, UserRole
from app.services.datasource_service import (
    assertDatasourceVisible,
    isDatasourceVisible,
)

# ---------------------------------------------------------------------------
# 1. 纯函数：NULL/空 ⇒ 全员可见
# ---------------------------------------------------------------------------


def test_null_visible_roles_means_visible_to_all() -> None:
    assert isDatasourceVisible(None, ["viewer"], isAdmin=False) is True


def test_empty_visible_roles_means_visible_to_all() -> None:
    assert isDatasourceVisible("", ["viewer"], isAdmin=False) is True


def test_whitespace_only_visible_roles_means_visible_to_everyone() -> None:
    """只有空段 / 空白 ⇒ 解析后为空 ⇒ 全员可见（与 parse_role_codes 同口径）。"""
    assert isDatasourceVisible(" , , ", ["viewer"], isAdmin=False) is True


# ---------------------------------------------------------------------------
# 2. 纯函数：角色码任一相交 ⇒ 可见
# ---------------------------------------------------------------------------


def test_role_match_makes_datasource_visible() -> None:
    assert isDatasourceVisible("buyer,admin", ["buyer"], isAdmin=False) is True


def test_second_role_match_makes_datasource_visible() -> None:
    assert isDatasourceVisible("buyer,admin", ["admin"], isAdmin=False) is True


def test_no_role_match_hides_datasource() -> None:
    assert isDatasourceVisible("buyer", ["viewer"], isAdmin=False) is False


def test_role_match_is_case_sensitive() -> None:
    """角色码大小写敏感（``Buyer`` ≠ ``buyer``）—— 不做隐式归一。"""
    assert isDatasourceVisible("buyer", ["Buyer"], isAdmin=False) is False


# ---------------------------------------------------------------------------
# 3. 纯函数：admin 恒可见
# ---------------------------------------------------------------------------


def test_admin_bypasses_visible_roles() -> None:
    assert isDatasourceVisible("buyer", ["admin"], isAdmin=True) is True


def test_admin_bypasses_even_with_empty_role_codes() -> None:
    assert isDatasourceVisible("buyer", [], isAdmin=True) is True


# ---------------------------------------------------------------------------
# 4. assertDatasourceVisible：不可见 ⇒ PermissionDeniedError（403）
# ---------------------------------------------------------------------------


def _ds(visibleRoles: str | None) -> DataSource:
    return DataSource(
        id=880901,
        name="DS-VIS",
        type="postgresql",
        host="h",
        port=5432,
        database_name="db",
        username="u",
        password_encrypted="x",
        is_active=True,
        is_default=False,
        visible_roles=visibleRoles,
    )


def test_assert_visible_datasource_passes() -> None:
    user = CurrentUser(userId="u1", roles=("buyer",))
    assertDatasourceVisible(_ds("buyer"), user)


def test_assert_null_visible_roles_passes() -> None:
    user = CurrentUser(userId="u1", roles=("buyer",))
    assertDatasourceVisible(_ds(None), user)


def test_assert_admin_passes_on_restricted_datasource() -> None:
    user = CurrentUser(userId="admin-user", roles=("admin",))
    assertDatasourceVisible(_ds("buyer"), user)


def test_assert_invisible_datasource_raises_permission_denied() -> None:
    user = CurrentUser(userId="u1", roles=("viewer",))
    with pytest.raises(PermissionDeniedError):
        assertDatasourceVisible(_ds("buyer"), user)


def test_assert_restricted_datasource_raises_for_user_without_roles() -> None:
    """无任何角色的用户看不到受限数据源（空角色码 ⇒ 与可见角色无交集）。"""
    user = CurrentUser(userId="u1", roles=())
    with pytest.raises(PermissionDeniedError):
        assertDatasourceVisible(_ds("buyer"), user)


# ---------------------------------------------------------------------------
# 5. 列表端点：普通用户只看得到可见数据源；admin 恒看全部
# ---------------------------------------------------------------------------


async def _seedSources(dbSession: AsyncSession) -> None:
    """两个数据源：``DS_VIS_OPEN``（NULL ⇒ 全员可见）/ ``DS_VIS_BUYER``（限 buyer）。"""
    dbSession.add_all([
        DataSource(
            name="DS_VIS_OPEN",
            type="postgresql",
            host="h",
            port=5432,
            database_name="db",
            username="u",
            password_encrypted="x",
            is_active=True,
            is_default=False,
            visible_roles=None,
        ),
        DataSource(
            name="DS_VIS_BUYER",
            type="postgresql",
            host="h",
            port=5432,
            database_name="db",
            username="u",
            password_encrypted="x",
            is_active=True,
            is_default=False,
            visible_roles="buyer",
        ),
    ])
    await dbSession.commit()


async def _seedDbUserWithRole(
    dbSession: AsyncSession, *, username: str, roleCode: str
) -> None:
    """建一个真实 DB 用户并授予角色（用于钉住 stub 模式的「DB roles 优先」口径）。"""
    role = Role(code=roleCode, name=roleCode)
    dbSession.add(role)
    await dbSession.flush()
    user = User(username=username, display_name=username, enabled=True)
    dbSession.add(user)
    await dbSession.flush()
    dbSession.add(UserRole(user_id=user.id, role_id=role.id))
    await dbSession.commit()


def _buildApp(dbSession: AsyncSession, *, user: CurrentUser | None = None) -> FastAPI:
    """搭一个只挂 datasource router 的探针 app（真实路由 + 真实 service）。"""
    testApp = FastAPI()
    testApp.include_router(datasourceApi.router, prefix="/api/v1/datasources")

    async def _overrideDb():
        yield dbSession

    testApp.dependency_overrides[getDb] = _overrideDb
    if user is not None:
        async def _overrideUser() -> CurrentUser:
            return user

        testApp.dependency_overrides[getCurrentUser] = _overrideUser
    return testApp


async def _listNames(app: FastAPI) -> set[str]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/datasources")
    assert resp.status_code == 200, resp.text
    return {item["name"] for item in resp.json()}


@pytest.mark.asyncio
async def test_list_endpoint_filters_by_visible_roles(dbSession: AsyncSession) -> None:
    """普通用户（viewer）看不到限 buyer 的数据源，但看得到全员可见的。"""
    await _seedSources(dbSession)
    app = _buildApp(dbSession, user=CurrentUser(userId="u1", roles=("viewer",)))

    names = await _listNames(app)
    assert "DS_VIS_OPEN" in names
    assert "DS_VIS_BUYER" not in names


@pytest.mark.asyncio
async def test_list_endpoint_admin_sees_all(dbSession: AsyncSession) -> None:
    """admin 恒看全部（管理面要能配 visible_roles，否则管理员配不了权限）。"""
    await _seedSources(dbSession)
    app = _buildApp(dbSession, user=CurrentUser(userId="admin-user", roles=("admin",)))

    names = await _listNames(app)
    assert {"DS_VIS_OPEN", "DS_VIS_BUYER"} <= names


@pytest.mark.asyncio
async def test_list_endpoint_matching_role_sees_restricted_datasource(
    dbSession: AsyncSession,
) -> None:
    """角色命中 ⇒ 受限数据源可见（否则过滤过头，普通业务用户没法用）。"""
    await _seedSources(dbSession)
    app = _buildApp(dbSession, user=CurrentUser(userId="buyer-user", roles=("buyer",)))

    names = await _listNames(app)
    assert {"DS_VIS_OPEN", "DS_VIS_BUYER"} <= names


@pytest.mark.asyncio
async def test_list_endpoint_uses_db_roles_not_stub_header(dbSession: AsyncSession) -> None:
    """stub 模式陷阱 #9：stub 头命中 DB 用户 ⇒ 用 **DB roles**，不是 ``X-User-Roles`` 头。

    这里刻意让头里的角色是 ``admin``（若实现误读头 ⇒ 该用户能看全部），
    而 DB 里只给了 ``viewer``（不命中 ``DS_VIS_BUYER`` 的 ``buyer``）
    ⇒ 正确实现下他看不到 ``DS_VIS_BUYER``。
    """
    await _seedSources(dbSession)
    await _seedDbUserWithRole(dbSession, username="vis-user", roleCode="viewer")

    app = _buildApp(dbSession)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/v1/datasources",
            headers={"X-User-Id": "vis-user", "X-User-Roles": "admin"},
        )

    assert resp.status_code == 200, resp.text
    names = {item["name"] for item in resp.json()}
    assert "DS_VIS_OPEN" in names
    assert "DS_VIS_BUYER" not in names


# ---------------------------------------------------------------------------
# 6. 入口守卫：chat 会话创建对不可见数据源 ⇒ 403
# ---------------------------------------------------------------------------


class _StubDatasourceService:
    """只实现 ``get``（入口守卫只需要它）。"""

    def __init__(self, ds: DataSource) -> None:
        self._ds = ds

    async def get(self, session, datasourceId: int) -> DataSource:  # noqa: ANN001
        return self._ds


def _chatService(ds: DataSource):
    from app.services.chat_service import ChatService

    return ChatService(datasourceService=_StubDatasourceService(ds))


@pytest.mark.asyncio
async def test_chat_pipeline_context_rejects_invisible_datasource() -> None:
    """chat 会话创建（``_buildPipelineContext``）对不可见数据源 ⇒ 403。

    这是 spec §8.2「入口守卫」的核心断言：**显式传 id 的 API 也走得通**
    （B 方案的漏洞）⇒ 必须在服务端按角色拦。
    """
    from app.domain.schemas import ChatRequest

    ds = _ds("buyer")
    service = _chatService(ds)
    dto = ChatRequest(sessionId="s-vis", question="供应商收货数量", datasourceId=ds.id)

    with pytest.raises(PermissionDeniedError):
        await service._buildPipelineContext(  # noqa: SLF001（守卫白盒断言）
            None, dto, needFewShot=False, needSamples=False, needDrift=False,
            user=CurrentUser(userId="u1", roles=("viewer",)),
        )


@pytest.mark.asyncio
async def test_chat_pipeline_context_allows_visible_datasource() -> None:
    """角色命中 ⇒ 放行（可见性守卫不误伤正常业务用户）。"""
    from app.domain.schemas import ChatRequest

    ds = _ds("buyer")
    ds.is_active = True
    service = _chatService(ds)
    dto = ChatRequest(sessionId="s-vis", question="供应商收货数量", datasourceId=ds.id)

    # 不抛 PermissionDeniedError 即通过（后续会因缺 llm 等依赖失败，与本断言无关）。
    with pytest.raises(Exception) as excInfo:
        await service._buildPipelineContext(  # noqa: SLF001
            None, dto, needFewShot=False, needSamples=False, needDrift=False,
            user=CurrentUser(userId="u1", roles=("buyer",)),
        )
    assert not isinstance(excInfo.value, PermissionDeniedError)


@pytest.mark.asyncio
async def test_chat_pipeline_context_admin_bypasses_visibility() -> None:
    """admin 恒可见（管理面要能配 visible_roles，否则管理员配不了权限）。"""
    from app.domain.schemas import ChatRequest

    ds = _ds("buyer")
    service = _chatService(ds)
    dto = ChatRequest(sessionId="s-vis", question="供应商收货数量", datasourceId=ds.id)

    with pytest.raises(Exception) as excInfo:
        await service._buildPipelineContext(  # noqa: SLF001
            None, dto, needFewShot=False, needSamples=False, needDrift=False,
            user=CurrentUser(userId="admin-user", roles=("admin",)),
        )
    assert not isinstance(excInfo.value, PermissionDeniedError)


@pytest.mark.asyncio
async def test_chat_pipeline_context_without_user_skips_visibility() -> None:
    """``user=None``（无 HTTP 身份上下文的内部调用）⇒ 跳过可见性判定（系统域）。"""
    from app.domain.schemas import ChatRequest

    ds = _ds("buyer")
    service = _chatService(ds)
    dto = ChatRequest(sessionId="s-vis", question="供应商收货数量", datasourceId=ds.id)

    with pytest.raises(Exception) as excInfo:
        await service._buildPipelineContext(  # noqa: SLF001
            None, dto, needFewShot=False, needSamples=False, needDrift=False,
        )
    assert not isinstance(excInfo.value, PermissionDeniedError)
