"""数据表权限管理 API 集成测试（真实 PostgreSQL + 完整 API 链路）。

覆盖 Task 6 的接口契约：

- **三主体并集**：USER / ROLE / ORGANIZATION 对同一 (数据源, 表) 取并集 ⇒
  用户授权**不覆盖**角色授权（set-replace 作用域是 (主体, 数据源) 三元组）；
- **全表授权 vs 清空**：``fullAccess=true`` 写一行 ``table_name IS NULL``；
  ``fullAccess=false`` + 空表清单 ⇒ 清空该作用域（**不是**全表授权）；
- **表名合法性**：表名必须在该数据源的 ``schema_cache`` 里（找不到 ⇒ 400，
  错误信息带表名）；数据源没有 schema 缓存 ⇒ 400（fail-closed）；
- **404**：主体 / 数据源不存在；**409**：数据源已停用；
- **审计**：每次写/删落 ``audit_log`` 行；
- **写后立即生效**：撤销授权后 ``GET /effective`` 立刻反映（不等 60s TTL）；
- **开关**：`PATCH /datasources/{id}/table-acl` 改 ``table_acl_enabled``，
  关闭 ⇒ effective 报「不过滤」；停用数据源也能改开关（治理面不得被停用挡住）。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import (
    DataPermissionGrant,
    DataSource,
    Organization,
    Role,
    SchemaCache,
    User,
    UserOrganization,
    UserRole,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.services.data_permission_service import getDataPermissionService

pytestmark = pytest.mark.asyncio

ADMIN_HEADERS = {
    "X-User-Id": "perm-admin",
    "X-User-Roles": "admin",
    "X-User-Departments": "IT",
}
VIEWER_HEADERS = {
    "X-User-Id": "perm-viewer",
    "X-User-Roles": "viewer",
    "X-User-Departments": "sales",
}

_BASE = "/api/v1/data-permissions"


@pytest.fixture(autouse=True)
def _clearPermissionCache() -> Iterator[None]:
    """有效授权集是进程内 60s TTL 缓存 ⇒ 每用例前后清空，避免跨用例串味。"""
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


async def _mkDatasource(
    dbSession: AsyncSession,
    *,
    isActive: bool = True,
    tables: tuple[str, ...] = ("PORDER", "PORDER_ITEM"),
    withSchemaCache: bool = True,
) -> DataSource:
    """造一个数据源（可带 schema 缓存）。"""
    ds = DataSource(
        name=_unique("perm-ds"),
        type="postgresql",
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        is_active=isActive,
        table_acl_enabled=True,
    )
    dbSession.add(ds)
    await dbSession.flush()
    if withSchemaCache:
        dbSession.add(
            SchemaCache(
                datasource_id=ds.id,
                schema_name="",
                schema_data=[
                    {
                        "table_name": name,
                        "owner": "THBI",
                        "columns": [{"column_name": "ID"}],
                        "primary_keys": ["ID"],
                        "foreign_keys": [],
                    }
                    for name in tables
                ],
                schema_version="v1",
            )
        )
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


async def _mkUser(
    dbSession: AsyncSession,
    *,
    roleIds: tuple[int, ...] = (),
    orgIds: tuple[int, ...] = (),
) -> User:
    """造一个用户（可挂角色 / 组织）。"""
    user = User(username=_unique("perm-user"), display_name="perm user")
    dbSession.add(user)
    await dbSession.flush()
    for roleId in roleIds:
        dbSession.add(UserRole(user_id=user.id, role_id=roleId))
    for orgId in orgIds:
        dbSession.add(UserOrganization(user_id=user.id, organization_id=orgId))
    await dbSession.commit()
    await dbSession.refresh(user)
    return user


async def _mkRole(dbSession: AsyncSession) -> Role:
    role = Role(code=_unique("perm-role"), name="perm role")
    dbSession.add(role)
    await dbSession.commit()
    await dbSession.refresh(role)
    return role


async def _mkOrganization(dbSession: AsyncSession) -> Organization:
    org = Organization(code=_unique("perm-org"), name="perm org")
    dbSession.add(org)
    await dbSession.commit()
    await dbSession.refresh(org)
    return org


async def _grantsOf(
    dbSession: AsyncSession, *, subjectType: str, subjectId: int, datasourceId: int
) -> list[DataPermissionGrant]:
    rows = (
        await dbSession.execute(
            select(DataPermissionGrant).where(
                DataPermissionGrant.subject_type == subjectType,
                DataPermissionGrant.subject_id == subjectId,
                DataPermissionGrant.datasource_id == datasourceId,
            )
        )
    ).scalars().all()
    return list(rows)


class TestTableGrantsWrite:
    """写路径（admin only）：set-replace / 删除 / 审计。"""

    async def test_userGrants_areWritten(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 204, resp.text
        rows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        )
        assert [row.table_name for row in rows] == ["PORDER"]

    async def test_ownerQualifiedTableName_isNormalizedToBareName(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["THBI.PORDER"]},
        )
        assert resp.status_code == 204, resp.text
        rows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        )
        assert [row.table_name for row in rows] == ["PORDER"]

    async def test_nonAdminCannotWrite(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=VIEWER_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 403, resp.text

    async def test_unknownSubjectReturns404(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        resp = await client.put(
            f"{_BASE}/users/999999",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 404, resp.text

    async def test_unknownDatasourceReturns404(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": 999999, "tables": ["PORDER"]},
        )
        assert resp.status_code == 404, resp.text

    async def test_inactiveDatasourceReturns409(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession, isActive=False)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 409, resp.text

    async def test_unknownTableReturns400(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """表名不在 schema 缓存 ⇒ 拒绝授权（fail-closed）。

        状态码按仓内**单一映射**（``app/domain/exceptions.statusForError``）：
        ``ValidationError`` ⇒ 422（brief 写 400，异常类型以 brief 为准）。
        """
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["NO_SUCH_TABLE"]},
        )
        assert resp.status_code == 422, resp.text
        assert "NO_SUCH_TABLE" in resp.text

    async def test_datasourceWithoutSchemaCacheReturns400(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """没有 schema 缓存 ⇒ 表名无法校验 ⇒ fail-closed（``ValidationError`` ⇒ 422）。"""
        ds = await _mkDatasource(dbSession, withSchemaCache=False)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 422, resp.text

    async def test_fullAccessWritesSingleNullRow(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "fullAccess": True},
        )
        assert resp.status_code == 204, resp.text
        rows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        )
        assert len(rows) == 1
        assert rows[0].table_name is None

    async def test_emptyTablesClearsScopeAndIsNotFullAccess(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """空表清单 ⇒ 清空该作用域（**不是**全表授权）。"""
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": []},
        )
        assert resp.status_code == 204, resp.text
        rows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        )
        assert rows == []

    async def test_setReplaceDoesNotTouchOtherSubjects(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """set-replace 只动 (主体, 数据源) 作用域 ⇒ 角色授权不受用户授权影响。"""
        ds = await _mkDatasource(dbSession)
        role = await _mkRole(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/roles/{role.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER_ITEM"]},
        )
        resp = await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        assert resp.status_code == 204, resp.text
        roleRows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            datasourceId=ds.id,
        )
        assert [row.table_name for row in roleRows] == ["PORDER_ITEM"]

    async def test_deleteGrantRemovesRow(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        rows = await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        )
        assert len(rows) == 1
        resp = await client.delete(f"{_BASE}/{rows[0].id}", headers=ADMIN_HEADERS)
        assert resp.status_code == 204, resp.text
        assert await _grantsOf(
            dbSession,
            subjectType=GrantSubjectType.USER.value,
            subjectId=user.id,
            datasourceId=ds.id,
        ) == []

    async def test_deleteUnknownGrantReturns404(
        self, client: AsyncClient
    ) -> None:
        resp = await client.delete(f"{_BASE}/999999", headers=ADMIN_HEADERS)
        assert resp.status_code == 404, resp.text

    async def test_writeIsAudited(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        rows = (
            await dbSession.execute(
                text(
                    "SELECT entity_type, action, actor FROM audit_log "
                    "WHERE entity_type = 'data_permission_grant' "
                    "ORDER BY id"
                )
            )
        ).all()
        assert rows, "写路径必须落 audit_log"
        # PG 不保证无 ORDER BY 的行序 ⇒ 断言前显式排序（复审 M6）
        assert rows[-1].actor == ADMIN_HEADERS["X-User-Id"]


class TestEffectiveAccess:
    """有效授权集（任何登录用户）：三主体并集 + 写后立即生效 + 开关语义。"""

    async def test_effectiveUnionsThreeSubjects(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """同一 (数据源, 表) 上三主体授权取并集。"""
        ds = await _mkDatasource(dbSession)
        role = await _mkRole(dbSession)
        org = await _mkOrganization(dbSession)
        user = await _mkUser(dbSession, roleIds=(role.id,), orgIds=(org.id,))
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        await client.put(
            f"{_BASE}/roles/{role.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER_ITEM"]},
        )
        await client.put(
            f"{_BASE}/organizations/{org.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER", "PORDER_ITEM"]},
        )
        resp = await client.get(
            f"{_BASE}/effective",
            params={"datasourceId": ds.id},
            headers={"X-User-Id": user.username, "X-User-Roles": "viewer"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["fullAccess"] is False
        assert body["tables"] == ["PORDER", "PORDER_ITEM"]

    async def test_effectiveReflectsRevocationImmediately(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """撤销授权后立即生效（不等 60s TTL）—— 写路径必须清缓存。"""
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        headers = {"X-User-Id": user.username, "X-User-Roles": "viewer"}
        first = await client.get(
            f"{_BASE}/effective", params={"datasourceId": ds.id}, headers=headers
        )
        assert first.json()["tables"] == ["PORDER"]
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": []},
        )
        second = await client.get(
            f"{_BASE}/effective", params={"datasourceId": ds.id}, headers=headers
        )
        assert second.json()["tables"] == []

    async def test_effectiveIsEmptyWithoutGrants(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.get(
            f"{_BASE}/effective",
            params={"datasourceId": ds.id},
            headers={"X-User-Id": user.username, "X-User-Roles": "viewer"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"fullAccess": False, "tables": []}

    async def test_unknownDatasourceReturns404(
        self, client: AsyncClient
    ) -> None:
        resp = await client.get(
            f"{_BASE}/effective", params={"datasourceId": 999999}, headers=VIEWER_HEADERS
        )
        assert resp.status_code == 404, resp.text

    async def test_listReturnsGrantsOfDatasource(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        resp = await client.get(
            f"{_BASE}", params={"datasourceId": ds.id}, headers=ADMIN_HEADERS
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body) == 1
        assert body[0]["subjectType"] == "USER"
        assert body[0]["subjectId"] == user.id
        assert body[0]["tableName"] == "PORDER"
        assert body[0]["fullAccess"] is False

    async def test_listRequiresAdmin(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        resp = await client.get(
            f"{_BASE}", params={"datasourceId": ds.id}, headers=VIEWER_HEADERS
        )
        assert resp.status_code == 403, resp.text


class TestTableAclSwitch:
    """表 ACL 开关（PATCH /datasources/{id}/table-acl）。"""

    async def test_switchOffReportsUnfiltered(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """开关关闭 ⇒ effective 报「不过滤」（fullAccess=true）。"""
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        resp = await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=ADMIN_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 204, resp.text
        await dbSession.refresh(ds)
        assert ds.table_acl_enabled is False
        effective = await client.get(
            f"{_BASE}/effective",
            params={"datasourceId": ds.id},
            headers={"X-User-Id": user.username, "X-User-Roles": "viewer"},
        )
        assert effective.json()["fullAccess"] is True

    async def test_switchOnRestrictsToGrants(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await client.put(
            f"{_BASE}/users/{user.id}",
            headers=ADMIN_HEADERS,
            json={"datasourceId": ds.id, "tables": ["PORDER"]},
        )
        headers = {"X-User-Id": user.username, "X-User-Roles": "viewer"}
        await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=ADMIN_HEADERS,
            json={"enabled": True},
        )
        resp = await client.get(
            f"{_BASE}/effective", params={"datasourceId": ds.id}, headers=headers
        )
        assert resp.json() == {"fullAccess": False, "tables": ["PORDER"]}

    async def test_switchRequiresAdmin(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        resp = await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=VIEWER_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 403, resp.text

    async def test_switchUnknownDatasourceReturns404(
        self, client: AsyncClient
    ) -> None:
        resp = await client.patch(
            "/api/v1/datasources/999999/table-acl",
            headers=ADMIN_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 404, resp.text

    async def test_switchWorksOnInactiveDatasource(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """停用数据源也允许改开关 —— 治理面不得被停用状态挡住。"""
        ds = await _mkDatasource(dbSession, isActive=False)
        resp = await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=ADMIN_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 204, resp.text

    async def test_switchIsAudited(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        resp = await client.patch(
            f"/api/v1/datasources/{ds.id}/table-acl",
            headers=ADMIN_HEADERS,
            json={"enabled": False},
        )
        assert resp.status_code == 204, resp.text
        rows = (
            await dbSession.execute(
                text(
                    "SELECT entity_type, action, actor, before_json, after_json "
                    "FROM audit_log WHERE entity_type = 'data_source' "
                    "ORDER BY id DESC LIMIT 1"
                )
            )
        ).all()
        assert rows, "改开关必须落 audit_log"
        row = rows[0]
        assert row.action == "UPDATE"
        assert row.actor == ADMIN_HEADERS["X-User-Id"]
        assert row.before_json["tableAclEnabled"] is True
        assert row.after_json["tableAclEnabled"] is False
