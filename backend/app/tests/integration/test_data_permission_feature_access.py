"""确定性功能可用性 API（`GET /data-permissions/feature-access`）集成测试。

真实 PostgreSQL + 完整 API 链路。覆盖 spec §10/§13：

- ``fullAccess`` ⇒ 全 allowed；
- 部分授权 ⇒ ``missingTables`` 精确到缺的表（表名经 ``normalizeTableName`` 归一）；
- 本体类**未绑定 / 不存在** ⇒ 不构成表级限制 ⇒ allowed（功能自身会 fail-closed）；
- 数据源开关关闭 ⇒ 全 allowed（与上线前一致）；
- 数据源不存在 ⇒ 404；
- 与 ``GET /effective`` 口径一致（同一份 ``resolveEffective``）；
- 身份不可解析 ⇒ 空授权集（fail-closed）。
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource, OntologyClass, SchemaCache, User
from app.infrastructure.security.crypto import encryptApiKey
from app.services.data_permission_service import getDataPermissionService

pytestmark = pytest.mark.asyncio

ADMIN_HEADERS = {
    "X-User-Id": "perm-feature-admin",
    "X-User-Roles": "admin",
    "X-User-Departments": "IT",
}
_BASE = "/api/v1/data-permissions"
_ORDER = "DWD_PURCHASE_ORDER_DTL"
_RECEIPT = "DWD_GOODS_RECEIPT_DTL"


@pytest.fixture(autouse=True)
def _clearPermissionCache() -> Iterator[None]:
    """有效授权集是进程内 60s TTL 缓存 ⇒ 每用例前后清空，避免跨用例串味。"""
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


async def _mkDatasource(
    dbSession: AsyncSession, *, tableAclEnabled: bool = True
) -> DataSource:
    ds = DataSource(
        name=_unique("feature-ds"),
        type="postgresql",
        host="localhost",
        port=5432,
        database_name="qa_metadata_test",
        username="tester",
        password_encrypted=encryptApiKey("secret"),
        is_active=True,
        table_acl_enabled=tableAclEnabled,
    )
    dbSession.add(ds)
    await dbSession.flush()
    dbSession.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name="",
            schema_data=[
                {
                    "table_name": tableName,
                    "owner": "THBI",
                    "columns": [{"column_name": "ID"}],
                    "primary_keys": ["ID"],
                    "foreign_keys": [],
                }
                for tableName in (_ORDER, _RECEIPT)
            ],
            schema_version="v1",
        )
    )
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


async def _mkUser(dbSession: AsyncSession) -> User:
    user = User(username=_unique("feature-user"), display_name="feature user")
    dbSession.add(user)
    await dbSession.commit()
    await dbSession.refresh(user)
    return user


async def _mkOntologyClass(
    dbSession: AsyncSession, *, className: str, sourceTable: str | None
) -> None:
    dbSession.add(
        OntologyClass(
            class_name=className,
            source_table=sourceTable,
            version=1,
        )
    )
    await dbSession.commit()


async def _grantTables(
    client: AsyncClient,
    *,
    userId: int,
    datasourceId: int,
    fullAccess: bool = False,
    tables: tuple[str, ...] = (),
) -> None:
    resp = await client.put(
        f"{_BASE}/users/{userId}",
        headers=ADMIN_HEADERS,
        json={
            "datasourceId": datasourceId,
            "fullAccess": fullAccess,
            "tables": list(tables),
        },
    )
    assert resp.status_code == 204, resp.text


async def _featureAccess(
    client: AsyncClient, *, datasourceId: int, username: str
) -> dict[str, dict[str, object]]:
    resp = await client.get(
        f"{_BASE}/feature-access",
        params={"datasourceId": datasourceId},
        headers={"X-User-Id": username, "X-User-Roles": "viewer"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return {item["code"]: item for item in body["features"]}


class TestFeatureAccess:
    async def test_fullAccess_allAllowed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=f"THBI.{_ORDER}")
        await _mkOntologyClass(
            dbSession, className=_RECEIPT, sourceTable=f"THBI.{_RECEIPT}"
        )
        await _grantTables(
            client, userId=user.id, datasourceId=ds.id, fullAccess=True
        )
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert set(features) == {"delivery_tracking", "pending_delivery", "procurement_chase"}
        assert all(item["allowed"] is True for item in features.values())
        assert all(item["missingTables"] == [] for item in features.values())

    async def test_partialGrant_reportsMissingTables(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=f"THBI.{_ORDER}")
        await _mkOntologyClass(
            dbSession, className=_RECEIPT, sourceTable=f"THBI.{_RECEIPT}"
        )
        # 只授权订单明细表（owner 限定形态也要归一到裸名）。
        await _grantTables(
            client,
            userId=user.id,
            datasourceId=ds.id,
            tables=(f"THBI.{_ORDER}",),
        )
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        for code in ("delivery_tracking", "pending_delivery", "procurement_chase"):
            assert features[code]["allowed"] is False
            assert features[code]["missingTables"] == [_RECEIPT]

    async def test_allRequiredTablesGranted_allAllowed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=_ORDER)
        await _mkOntologyClass(dbSession, className=_RECEIPT, sourceTable=_RECEIPT)
        await _grantTables(
            client,
            userId=user.id,
            datasourceId=ds.id,
            tables=(_ORDER, _RECEIPT),
        )
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert all(item["allowed"] is True for item in features.values())

    async def test_unboundClass_doesNotRestrict(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """本体类不存在 ⇒ 无表级限制 ⇒ allowed（即使零授权）。"""
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert all(item["allowed"] is True for item in features.values())
        assert all(item["missingTables"] == [] for item in features.values())

    async def test_nullSourceTable_doesNotRestrict(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=None)
        await _mkOntologyClass(dbSession, className=_RECEIPT, sourceTable=None)
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert all(item["allowed"] is True for item in features.values())

    async def test_switchOff_allAllowed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        ds = await _mkDatasource(dbSession, tableAclEnabled=False)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=_ORDER)
        await _mkOntologyClass(dbSession, className=_RECEIPT, sourceTable=_RECEIPT)
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert all(item["allowed"] is True for item in features.values())

    async def test_unknownDatasource_returns404(self, client: AsyncClient) -> None:
        resp = await client.get(
            f"{_BASE}/feature-access",
            params={"datasourceId": 999999},
            headers={"X-User-Id": "someone", "X-User-Roles": "viewer"},
        )
        assert resp.status_code == 404, resp.text

    async def test_unresolvableIdentity_isFailClosed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """身份不可解析（dbUserId=None）⇒ 空授权集 ⇒ 必需表全缺。"""
        ds = await _mkDatasource(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=_ORDER)
        await _mkOntologyClass(dbSession, className=_RECEIPT, sourceTable=_RECEIPT)
        features = await _featureAccess(
            client, datasourceId=ds.id, username=_unique("ghost")
        )
        for code in ("delivery_tracking", "pending_delivery", "procurement_chase"):
            assert features[code]["allowed"] is False
            # missingTables 按归一后裸名排序（GOODS < PURCHASE）。
            assert features[code]["missingTables"] == [_RECEIPT, _ORDER]

    async def test_matchesEffectiveEndpoint(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """与 ``GET /effective`` 同一份解析：授权集与功能可用性不矛盾。"""
        ds = await _mkDatasource(dbSession)
        user = await _mkUser(dbSession)
        await _mkOntologyClass(dbSession, className=_ORDER, sourceTable=_ORDER)
        await _mkOntologyClass(dbSession, className=_RECEIPT, sourceTable=_RECEIPT)
        await _grantTables(
            client,
            userId=user.id,
            datasourceId=ds.id,
            tables=(_ORDER,),
        )
        headers = {"X-User-Id": user.username, "X-User-Roles": "viewer"}
        effective = await client.get(
            f"{_BASE}/effective", params={"datasourceId": ds.id}, headers=headers
        )
        assert effective.status_code == 200, effective.text
        effectiveBody = effective.json()
        assert effectiveBody == {"fullAccess": False, "tables": [_ORDER]}
        features = await _featureAccess(client, datasourceId=ds.id, username=user.username)
        assert features["delivery_tracking"]["missingTables"] == [_RECEIPT]
