"""V1.4 接线消费线 · ONT-04.T04 指标解释 ← C4（P1-04）真实 PG 全链路。

覆盖接线点 **W1**：

- **V1（开关关 = 旧行为）**：`ENABLE_SEMANTIC_QUERY=false`（默认）⇒ 指标解释
  **完全不调用 C4**，``c4.available=false`` / ``reason="C4_NOT_DELIVERED"`` /
  ``semanticVersion=null`` / ``source="LEGACY_PENDING_DELIVERY_QUERY"``
  与接线前逐字段一致（既有断言不改）。
- **V2（开关开 + C4 可用 = 消费）**：ACTIVE 语义发布存在 ⇒ 消费 C4 的
  语义版本 / 单位 / 粒度 / 受控过滤 / 时间窗 / 生效组织 / 脱敏列 / queryHash。
- **V3（开关开 + C4 不可用 = 诚实降级）**：无可用发布 ⇒ ``c4.available=false``
  + C4 稳定原因码，``semanticVersion`` 仍为 ``null``（**不写 0、不编造版本**）。
- **V4（边界不放宽）**：请求越权组织 ⇒ C4 拒绝（``c4_org_forbidden``），
  响应不泄露越权组织的任何数据。

⚠️ 新增 integration 测试文件 ⇒ 合并后**需重算 CI 基线**。
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.infrastructure import business_db_pool as pool
from app.infrastructure import database as dbModule
from app.services import object_instance_service, object_knowledge_service
from app.services.data_permission_service import getDataPermissionService
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.tests._testapp import buildTestApp
from app.tests.integration._v14_ont04_support import (
    BASE_PATH,
    FIXED_TODAY,
    KPI_CODE,
    OBJECT_CODE,
    Ont04World,
    cleanupBusinessSchema,
    seedOnt04World,
)
from app.tests.integration._v14_wiring_support import (
    datasourceNameOf,
    ensureUserOrganization,
    publishOnt04Release,
    userByName,
)

pytestmark = pytest.mark.asyncio

METRIC_PATH = f"{BASE_PATH}/{OBJECT_CODE}/metrics/{KPI_CODE}"


def _clearCaches() -> None:
    object_instance_service.clearObjectInstanceCache()
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()


@pytest.fixture(autouse=True)
async def _wiringIsolation(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    """固定时钟 + 清缓存 + 真实 PG 池重置；每用例销毁 thbi 替身 schema。"""
    monkeypatch.setattr(object_instance_service, "_today", lambda: FIXED_TODAY)
    monkeypatch.setattr(object_knowledge_service, "_today", lambda: FIXED_TODAY)
    _clearCaches()
    await pool.reset_pool()
    yield
    _clearCaches()
    getSettings.cache_clear()
    await cleanupBusinessSchema(dbSession)
    await pool.reset_pool()


@contextlib.asynccontextmanager
async def _client(
    monkeypatch: pytest.MonkeyPatch, *, semanticQuery: bool
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("ENABLE_OBJECT_KNOWLEDGE", "true")
    if semanticQuery:
        monkeypatch.setenv("ENABLE_SEMANTIC_QUERY", "true")
    else:
        monkeypatch.delenv("ENABLE_SEMANTIC_QUERY", raising=False)
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as ac:
            yield ac
    finally:
        getSettings.cache_clear()


@pytest.fixture()
async def world(dbSession: AsyncSession) -> Ont04World:
    return await seedOnt04World(dbSession)


async def _withOrgA(dbSession: AsyncSession, world: Ont04World) -> None:
    user = await userByName(dbSession, "ont04-user-a")
    await ensureUserOrganization(
        dbSession, userId=int(user.id), orgCode="A"
    )


async def test_v1_switch_off_keeps_legacy_degradation(
    dbSession: AsyncSession,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关关 ⇒ 响应与接线前逐字段一致（不调用 C4、不出现语义版本）。"""
    async with _client(monkeypatch, semanticQuery=False) as client:
        response = await client.get(
            METRIC_PATH, headers=world.userAHeaders
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["c4"]["available"] is False
    assert body["c4"]["reason"] == "C4_NOT_DELIVERED"
    assert body["c4"]["contractVersion"] is None
    assert body["c4"]["semanticReleaseId"] is None
    assert body["semanticVersion"] is None
    assert body["source"] == "LEGACY_PENDING_DELIVERY_QUERY"
    assert body["state"] == "READY"
    assert body["summary"] is not None
    assert body["warnings"] == [
        "C4（P1-04 受控查询）尚未交付：semanticVersion 未知，以下为 legacy 只读口径汇总"
    ]


async def test_v2_switch_on_consumes_c4_semantic_layer(
    dbSession: AsyncSession,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开 + ACTIVE 发布 ⇒ 消费 C4 的语义版本 / 单位 / 过滤 / 时间窗 / 组织。"""
    await _withOrgA(dbSession, world)
    datasourceName = await datasourceNameOf(dbSession, world.datasourceId)
    release = await publishOnt04Release(
        dbSession, version="2026.12.20-w1", datasourceName=datasourceName
    )
    assert release.status == "ACTIVE"

    async with _client(monkeypatch, semanticQuery=True) as client:
        response = await client.get(
            METRIC_PATH,
            headers=world.userAHeaders,
            params={"supplierKeys": "JIA"},
        )
    assert response.status_code == 200, response.text
    body = response.json()

    # —— 语义版本：来自 ONT-03 发布行（不新建版本体系）——
    assert body["c4"]["available"] is True
    assert body["c4"]["reason"] is None
    assert body["c4"]["contractVersion"] == "p1-04/c4/v1"
    assert body["c4"]["semanticReleaseId"] == release.id
    assert body["c4"]["semanticManifestHash"] == release.manifest_hash
    assert body["c4"]["semanticReleaseStatus"] == "ACTIVE"
    assert body["semanticVersion"] == "2026.12.20-w1"

    # —— 单位 / 粒度 / 过滤 / 时间窗 / 生效组织 / 脱敏列 ——
    assert body["c4"]["unit"] == "件"
    assert body["metric"]["unit"] == "件"
    assert body["c4"]["grain"] == {"timeUnit": "NONE", "timeProperty": None}
    assert body["c4"]["filters"] == [
        {
            "property": "supplier_code",
            "operator": "IN",
            "value": None,
            "values": ["JIA"],
        }
    ]
    assert body["c4"]["timeWindow"]["property"] == "expected_date"
    assert body["c4"]["timeWindow"]["boundary"] == "LEFT_CLOSED_RIGHT_OPEN"
    assert body["c4"]["effectiveOrgCodes"] == ["A"]
    assert body["c4"]["source"]["datasourceName"] == datasourceName
    assert body["c4"]["source"]["bindingRole"] == "BASE"
    assert body["c4"]["queryHash"]
    assert body["c4"]["instanceKeyContract"]["orgProperty"] == "org_code"
    assert body["c4"]["unmappedLegacyFilters"] == []

    # —— legacy 汇总层仍在（采购域业务语义，C4 不表达）——
    assert body["source"] == "LEGACY_PENDING_DELIVERY_QUERY"
    assert body["state"] == "READY"
    assert body["summary"] is not None
    assert body["summary"]["openLines"] >= 1


async def test_v3_switch_on_without_release_degrades_honestly(
    dbSession: AsyncSession,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开关开但无可用发布 ⇒ 诚实降级（C4 稳定原因码，版本仍为 null）。"""
    await _withOrgA(dbSession, world)
    async with _client(monkeypatch, semanticQuery=True) as client:
        response = await client.get(METRIC_PATH, headers=world.userAHeaders)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["c4"]["available"] is False
    assert body["c4"]["reason"] == "c4_release_unavailable"
    assert body["semanticVersion"] is None
    assert body["c4"]["semanticReleaseId"] is None
    assert body["state"] == "READY"
    assert any("c4_release_unavailable" in w for w in body["warnings"])


async def test_v4_out_of_scope_org_is_refused(
    dbSession: AsyncSession,
    world: Ont04World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """请求越权组织 ⇒ C4 拒绝（fail-closed），不泄露越权组织的任何数据。"""
    await _withOrgA(dbSession, world)
    datasourceName = await datasourceNameOf(dbSession, world.datasourceId)
    await publishOnt04Release(
        dbSession, version="2026.12.20-w1b", datasourceName=datasourceName
    )
    async with _client(monkeypatch, semanticQuery=True) as client:
        response = await client.get(
            METRIC_PATH,
            headers=world.userAHeaders,
            params={"orgCodes": "B"},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["c4"]["available"] is False
    assert body["c4"]["reason"] == "c4_org_forbidden"
    assert body["semanticVersion"] is None
    # 越权组织的数据不得出现在汇总里
    assert body["summary"] is None or body["summary"]["openLines"] == 0
