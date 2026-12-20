"""L0 入口守卫扩面（Task 9a，设计 §8.2 第 2 层）。

Task 1 只接了 chat 系入口（#1-#4）；本文件覆盖延后的 8 个入口：

| # | 入口 | 端点 / 路径 |
|---|---|---|
| 5 | chat L1 KPI | ``L1L4PreambleMixin._runL1AndL4Preamble``（按 ``kpi.datasource_id``） |
| 6 | research 建会话 | ``POST /api/v1/research/sessions`` |
| 7 | research 默认源 | ``POST /api/v1/research/sessions``（不带 datasourceId） |
| 8 | local_import | ``POST /api/v1/datasources/{id}/import-preview`` / ``/import`` |
| 9 | procurement_analytics | ``GET .../pending-delivery/sites`` / ``.../lines`` |
| 10 | data_quality | ``GET /data-quality/rules?datasourceId=`` / ``POST /scores/compute`` |
| 11 | data_quality_generate | ``POST /data-quality/rules/generate/preview`` |
| 14 | ontology_discovery | ``POST /sources`` / ``POST /snapshots`` |

⚠️ 真实 PostgreSQL + 完整 API 链路（integration conftest 强制）。每个接入点至少
两例：不可见用户 ⇒ 403 ``DATASOURCE_ACCESS_DENIED``；可见/admin ⇒ 放行。

⚠️ ``ontology_discovery`` 的两个写端点本身有 ``requireAdmin`` 外闸；本文件在探针
app 上**只替换该外闸**（返回 viewer 身份）以测内层 L0 守卫，路由/端点/依赖链其余
部分保持真实。
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import ontology_discovery, procurement_analytics
from app.dependencies import CurrentUser, requireAdmin
from app.domain.discovery_models import DiscoverySource
from app.domain.exceptions import PermissionDeniedError
from app.domain.models import DataSource, KpiCatalog, OntologyClass, Role, User, UserRole
from app.domain.schemas import ChatRequest, ImportExecuteResponse, ImportPreviewResponse
from app.services.chat_stream_output import L1L4PreambleMixin
from app.services.kpi_semantic_match_service import KpiMatchResult, KpiMatchRoute
from app.services.ontology_binding_resolver import THBI_DATASOURCE_ID
from app.tests.integration.test_ontology_binding_resolver_api import (
    _seedClassWithBinding,
    _seedThbiDataSource,
)

_DENIED = "DATASOURCE_ACCESS_DENIED"
_VIEWER_HEADERS = {"X-User-Id": "l0-viewer-unregistered", "X-User-Roles": "viewer"}
_ADMIN_HEADERS = {"X-User-Id": "l0-admin-unregistered", "X-User-Roles": "admin"}

_ORDER_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    "ORG_CODE": "ORG_CODE",
    "ORDER_STATUS": "ORDER_STATUS",
    # V1.4 缺口修复线 2（UNIT_GROUPING）：单位属性。
    # 「不同单位不直接加总」是采购域硬口径 ⇒ 订单行绑定必须能给出逐行单位，
    # 否则汇总口径不可判定（fail-closed，422 BINDING_MISSING_UNIT）。
    # 生产本体同样需补录该属性（已登记为发版前事项）。
    "UNIT": "UNIT",
}
_RECEIPT_COLUMNS = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
}
_FACILITY_COLUMNS = {"FCY_0": "FCY_0", "FCYNAM_0": "FCYNAM_0"}


async def _seedDatasource(
    db: AsyncSession,
    *,
    name: str,
    visibleRoles: str | None = None,
    isDefault: bool = False,
) -> DataSource:
    ds = DataSource(
        name=name,
        type="postgresql",
        host="h",
        port=5432,
        database_name="db",
        username="u",
        password_encrypted="x",
        is_active=True,
        is_default=isDefault,
        visible_roles=visibleRoles,
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return ds


async def _seedUserWithRole(db: AsyncSession, *, username: str, roleCode: str) -> User:
    role = Role(code=roleCode, name=roleCode)
    db.add(role)
    await db.flush()
    user = User(username=username, display_name=username, enabled=True)
    db.add(user)
    await db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    await db.commit()
    await db.refresh(user)
    return user


def _userHeaders(user: User) -> dict[str, str]:
    return {"X-User-Id": user.username}


def _assertDenied(resp) -> None:
    assert resp.status_code == 403, resp.text
    assert resp.json()["details"]["code"] == _DENIED


# ---------------------------------------------------------------------------
# #6 / #7 research：建会话守卫 + 默认源按用户角色过滤
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_research_create_invisible_datasource_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="RES-RESTRICTED", visibleRoles="buyer")
    viewer = await _seedUserWithRole(dbSession, username="res-viewer", roleCode="viewer")

    resp = await client.post(
        "/api/v1/research/sessions",
        headers=_userHeaders(viewer),
        json={"question": "看看订单", "datasourceId": ds.id},
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_research_create_visible_and_admin_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="RES-RESTRICTED", visibleRoles="buyer")
    buyer = await _seedUserWithRole(dbSession, username="res-buyer", roleCode="buyer")
    admin = await _seedUserWithRole(dbSession, username="res-admin", roleCode="admin")

    for user in (buyer, admin):
        resp = await client.post(
            "/api/v1/research/sessions",
            headers=_userHeaders(user),
            json={"question": "看看订单", "datasourceId": ds.id},
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["datasourceId"] == ds.id


@pytest.mark.asyncio
async def test_research_default_source_skips_invisible(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """默认源对当前用户不可见 ⇒ 不出现在「挑默认源」结果里，落到下一个可见源。"""
    visible = await _seedDatasource(dbSession, name="RES-OPEN")
    await _seedDatasource(
        dbSession, name="RES-DEFAULT-HIDDEN", visibleRoles="buyer", isDefault=True
    )
    viewer = await _seedUserWithRole(dbSession, username="res-default-viewer", roleCode="viewer")

    resp = await client.post(
        "/api/v1/research/sessions",
        headers=_userHeaders(viewer),
        json={"question": "默认源是谁"},
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["datasourceId"] == visible.id


@pytest.mark.asyncio
async def test_research_default_source_all_invisible_is_422(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDatasource(
        dbSession, name="RES-ONLY-HIDDEN", visibleRoles="buyer", isDefault=True
    )
    viewer = await _seedUserWithRole(dbSession, username="res-none-viewer", roleCode="viewer")

    resp = await client.post(
        "/api/v1/research/sessions",
        headers=_userHeaders(viewer),
        json={"question": "默认源是谁"},
    )

    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# #8 local_import：预览（补身份依赖）+ 执行
# ---------------------------------------------------------------------------


class _NoOpImportService:
    async def build_preview(self, session, datasourceId, *args, **kwargs):  # noqa: ANN001
        return ImportPreviewResponse(datasource_id=datasourceId)

    async def execute_import(self, session, datasourceId, *args, **kwargs):  # noqa: ANN001
        return ImportExecuteResponse()


def _installNoOpImportService(client: AsyncClient) -> None:
    client._transport.app.state.localImportService = _NoOpImportService()


@pytest.mark.asyncio
async def test_local_import_preview_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="IMP-RESTRICTED", visibleRoles="buyer")

    resp = await client.post(
        f"/api/v1/datasources/{ds.id}/import-preview", headers=_VIEWER_HEADERS, json={}
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_local_import_preview_visible_and_admin_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="IMP-RESTRICTED", visibleRoles="buyer")
    _installNoOpImportService(client)

    for headers in (_ADMIN_HEADERS, {"X-User-Id": "imp-buyer", "X-User-Roles": "buyer"}):
        resp = await client.post(
            f"/api/v1/datasources/{ds.id}/import-preview", headers=headers, json={}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["datasourceId"] == ds.id


@pytest.mark.asyncio
async def test_local_import_execute_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="IMP-RESTRICTED", visibleRoles="buyer")

    resp = await client.post(
        f"/api/v1/datasources/{ds.id}/import",
        headers=_VIEWER_HEADERS,
        json={"confirmedClasses": [], "confirmedJoins": [], "syncEmbeddings": False},
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_local_import_execute_admin_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="IMP-RESTRICTED", visibleRoles="buyer")
    _installNoOpImportService(client)

    resp = await client.post(
        f"/api/v1/datasources/{ds.id}/import",
        headers=_ADMIN_HEADERS,
        json={"confirmedClasses": [], "confirmedJoins": [], "syncEmbeddings": False},
    )

    assert resp.status_code == 200, resp.text


# ---------------------------------------------------------------------------
# #9 procurement_analytics：sites / lines 两端点
# ---------------------------------------------------------------------------


async def _seedProcurementBindings(dbSession: AsyncSession) -> None:
    await _seedThbiDataSource(dbSession)
    await _seedClassWithBinding(
        dbSession,
        className="DWD_PURCHASE_ORDER_DTL",
        propertyColumns=_ORDER_COLUMNS,
        sourceTable="DWD_PURCHASE_ORDER_DTL",
    )
    await _seedClassWithBinding(
        dbSession,
        className="DWD_GOODS_RECEIPT_DTL",
        propertyColumns=_RECEIPT_COLUMNS,
        sourceTable="DWD_GOODS_RECEIPT_DTL",
    )
    await _seedClassWithBinding(
        dbSession,
        className="DIM_FACILITY",
        propertyColumns=_FACILITY_COLUMNS,
        sourceTable="DIM_FACILITY",
    )


async def _restrictThbiDatasource(dbSession: AsyncSession) -> None:
    thbi = await dbSession.get(DataSource, THBI_DATASOURCE_ID)
    assert thbi is not None
    thbi.visible_roles = "buyer"
    await dbSession.commit()


async def _fakeLoadDatasource(session, datasourceId):  # noqa: ANN001
    return SimpleNamespace(
        id=datasourceId, name="THBI", is_active=True, visible_roles=None
    )


class _SitesAdapter:
    async def execute_read_only(self, sql: str):  # noqa: ANN001
        return [{"FCY_0": "T0", "FCYNAM_0": "泰鸿万立"}]


class _LinesAdapter:
    async def execute_read_only(self, sql: str):  # noqa: ANN001
        if "TOTAL_ROWS" in sql:
            return [{"TOTAL_ROWS": 0}]
        return []


@pytest.mark.asyncio
async def test_procurement_sites_and_lines_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedProcurementBindings(dbSession)
    await _restrictThbiDatasource(dbSession)

    sites = await client.get(
        "/api/v1/procurement/pending-delivery/sites", headers=_VIEWER_HEADERS
    )
    lines = await client.get(
        "/api/v1/procurement/pending-delivery/lines", headers=_VIEWER_HEADERS
    )

    _assertDenied(sites)
    _assertDenied(lines)


@pytest.mark.asyncio
async def test_procurement_sites_and_lines_admin_pass(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedProcurementBindings(dbSession)
    monkeypatch.setattr(
        procurement_analytics, "_loadActiveDatasource", _fakeLoadDatasource
    )

    monkeypatch.setattr(
        procurement_analytics, "_adapterFor", lambda dsId, ds: _SitesAdapter()
    )
    sites = await client.get(
        "/api/v1/procurement/pending-delivery/sites", headers=_ADMIN_HEADERS
    )
    assert sites.status_code == 200, sites.text

    monkeypatch.setattr(
        procurement_analytics, "_adapterFor", lambda dsId, ds: _LinesAdapter()
    )
    lines = await client.get(
        "/api/v1/procurement/pending-delivery/lines", headers=_ADMIN_HEADERS
    )
    assert lines.status_code == 200, lines.text


# ---------------------------------------------------------------------------
# #10 data_quality：规则列表 scope 过滤 / 评分计算
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_data_quality_rules_invisible_scope_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQ-RESTRICTED", visibleRoles="buyer")

    resp = await client.get(
        "/api/v1/data-quality/rules",
        headers=_VIEWER_HEADERS,
        params={"datasourceId": ds.id},
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_data_quality_rules_visible_scope_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQ-RESTRICTED", visibleRoles="buyer")

    resp = await client.get(
        "/api/v1/data-quality/rules",
        headers=_ADMIN_HEADERS,
        params={"datasourceId": ds.id},
    )

    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_data_quality_compute_invisible_scope_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQ-RESTRICTED", visibleRoles="buyer")

    resp = await client.post(
        "/api/v1/data-quality/scores/compute",
        headers=_VIEWER_HEADERS,
        json={"datasourceId": ds.id},
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_data_quality_compute_visible_scope_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQ-RESTRICTED", visibleRoles="buyer")

    resp = await client.post(
        "/api/v1/data-quality/scores/compute",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id},
    )

    assert resp.status_code == 200, resp.text


# ---------------------------------------------------------------------------
# #11 data_quality_generate：规则生成预览
# ---------------------------------------------------------------------------


async def _seedOntologyClass(db: AsyncSession, name: str) -> int:
    cls = OntologyClass(class_name=name, source_table="NOPE", object_type="Transaction")
    db.add(cls)
    await db.commit()
    await db.refresh(cls)
    return cls.id


@pytest.mark.asyncio
async def test_data_quality_generate_preview_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQG-RESTRICTED", visibleRoles="buyer")
    classId = await _seedOntologyClass(dbSession, "L0_DQG_CLASS")

    resp = await client.post(
        "/api/v1/data-quality/rules/generate/preview",
        headers=_VIEWER_HEADERS,
        json={"classId": classId, "datasourceId": ds.id},
    )

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_data_quality_generate_preview_admin_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DQG-RESTRICTED", visibleRoles="buyer")
    classId = await _seedOntologyClass(dbSession, "L0_DQG_CLASS")

    resp = await client.post(
        "/api/v1/data-quality/rules/generate/preview",
        headers=_ADMIN_HEADERS,
        json={"classId": classId, "datasourceId": ds.id},
    )

    assert resp.status_code == 200, resp.text
    assert all(b["reason"] == "数据源 schema 未缓存" for b in resp.json()["blocked"])


# ---------------------------------------------------------------------------
# #5 chat L1 KPI：按 kpi.datasource_id 判定（不是 dto.datasourceId）
# ---------------------------------------------------------------------------


class _KpiPreamble(L1L4PreambleMixin):
    def __init__(self, kpi: KpiCatalog) -> None:
        self._kpiMatcher = None  # 直接覆写 _routeKpi，不走匹配服务
        self._kpi = kpi

    async def _routeKpi(self, question, session):  # noqa: ANN001
        return KpiMatchRoute(
            kind="hit",
            matches=(
                KpiMatchResult(
                    code=self._kpi.kpi_code,
                    kpi_name=self._kpi.kpi_name or self._kpi.kpi_code,
                    confidence=0.95,
                    method="containment",
                ),
            ),
        )

    async def _resolveKpiCatalog(self, code, session):  # noqa: ANN001
        return self._kpi

    async def _planKpiTier(self, question, kpi, session):  # noqa: ANN001
        return SimpleNamespace(tier="C", reason="execution_source_none")

    async def _handleNl2SqlAgent(self, session, dto, user):  # noqa: ANN001
        return None


async def _seedKpi(db: AsyncSession, *, datasourceId: int | None) -> KpiCatalog:
    kpi = KpiCatalog(
        kpi_code="L0_KPI_SCOPE",
        kpi_name="L0 守卫指标",
        business_definition="测试入口守卫",
        status="PUBLISHED",
        datasource_id=datasourceId,
    )
    db.add(kpi)
    await db.commit()
    await db.refresh(kpi)
    return kpi


@pytest.mark.asyncio
async def test_chat_l1_kpi_invisible_bound_datasource_403(
    dbSession: AsyncSession,
) -> None:
    """KPI 绑定不可见数据源 ⇒ 403；且不受 dto.datasourceId（可见源）影响。"""
    restricted = await _seedDatasource(
        dbSession, name="KPI-RESTRICTED", visibleRoles="buyer"
    )
    visible = await _seedDatasource(dbSession, name="KPI-OPEN")
    kpi = await _seedKpi(dbSession, datasourceId=restricted.id)
    viewer = CurrentUser(userId="kpi-viewer", roles=("viewer",))
    dto = ChatRequest(question="这个指标多少", sessionId="l0-kpi", datasourceId=visible.id)

    with pytest.raises(PermissionDeniedError) as exc:
        await _KpiPreamble(kpi)._runL1AndL4Preamble(dto, dbSession, viewer)

    assert exc.value.details["code"] == _DENIED


@pytest.mark.asyncio
async def test_chat_l1_kpi_visible_and_admin_pass(dbSession: AsyncSession) -> None:
    restricted = await _seedDatasource(
        dbSession, name="KPI-RESTRICTED", visibleRoles="buyer"
    )
    kpi = await _seedKpi(dbSession, datasourceId=restricted.id)
    buyer = CurrentUser(userId="kpi-buyer", roles=("buyer",))
    admin = CurrentUser(userId="kpi-admin", roles=("admin",))

    for user in (buyer, admin):
        dto = ChatRequest(question="这个指标多少", sessionId="l0-kpi", datasourceId=restricted.id)
        preamble = await _KpiPreamble(kpi)._runL1AndL4Preamble(dto, dbSession, user)
        assert preamble is not None
        assert preamble.routing_layer == "L1"


@pytest.mark.asyncio
async def test_chat_l1_kpi_null_datasource_skips_guard(dbSession: AsyncSession) -> None:
    """KPI 未绑定数据源 ⇒ 无执行面 ⇒ 跳过守卫（不因 dto 源不可见而误伤）。"""
    visible = await _seedDatasource(dbSession, name="KPI-OPEN")
    kpi = await _seedKpi(dbSession, datasourceId=None)
    viewer = CurrentUser(userId="kpi-viewer", roles=("viewer",))
    dto = ChatRequest(question="这个指标多少", sessionId="l0-kpi", datasourceId=visible.id)

    preamble = await _KpiPreamble(kpi)._runL1AndL4Preamble(dto, dbSession, viewer)

    assert preamble is not None


# ---------------------------------------------------------------------------
# #14 ontology_discovery：发现源登记 / 快照采集（外闸替换为 viewer 以测内层）
# ---------------------------------------------------------------------------


async def _seedDiscoverySource(db: AsyncSession, *, datasourceId: int) -> DiscoverySource:
    source = DiscoverySource(
        name="L0-DISC-SRC", datasource_id=datasourceId, owner="张业务"
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)
    return source


def _asViewer(client: AsyncClient) -> None:
    client._transport.app.dependency_overrides[requireAdmin] = lambda: CurrentUser(
        userId="disc-viewer", roles=("viewer",)
    )


def _restoreAdmin(client: AsyncClient) -> None:
    client._transport.app.dependency_overrides.pop(requireAdmin, None)


@pytest.mark.asyncio
async def test_ontology_discovery_register_source_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DISC-RESTRICTED", visibleRoles="buyer")
    _asViewer(client)
    try:
        resp = await client.post(
            "/api/v1/ontology-discovery/sources",
            headers=_VIEWER_HEADERS,
            json={"name": "L0-DISC-NEW", "datasourceId": ds.id, "owner": "张业务"},
        )
    finally:
        _restoreAdmin(client)

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_ontology_discovery_register_source_admin_pass(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DISC-RESTRICTED", visibleRoles="buyer")

    resp = await client.post(
        "/api/v1/ontology-discovery/sources",
        headers=_ADMIN_HEADERS,
        json={"name": "L0-DISC-NEW", "datasourceId": ds.id, "owner": "张业务"},
    )

    assert resp.status_code == 201, resp.text


@pytest.mark.asyncio
async def test_ontology_discovery_capture_snapshot_invisible_403(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    ds = await _seedDatasource(dbSession, name="DISC-RESTRICTED", visibleRoles="buyer")
    source = await _seedDiscoverySource(dbSession, datasourceId=ds.id)
    _asViewer(client)
    try:
        resp = await client.post(
            "/api/v1/ontology-discovery/snapshots",
            headers=_VIEWER_HEADERS,
            params={"sourceId": source.id},
        )
    finally:
        _restoreAdmin(client)

    _assertDenied(resp)


@pytest.mark.asyncio
async def test_ontology_discovery_capture_snapshot_admin_pass(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _seedDatasource(dbSession, name="DISC-RESTRICTED", visibleRoles="buyer")
    source = await _seedDiscoverySource(dbSession, datasourceId=ds.id)

    async def _fakeCapture(session, *, sourceId, createdBy=None, connectOverride=None):  # noqa: ANN001
        return SimpleNamespace(
            snapshotId=501,
            sourceId=sourceId,
            schemaHash="hash",
            tableCount=0,
            columnCount=0,
            capturedAt=datetime.now(UTC),
            reused=False,
        )

    monkeypatch.setattr(ontology_discovery._service, "captureSnapshot", _fakeCapture)

    resp = await client.post(
        "/api/v1/ontology-discovery/snapshots",
        headers=_ADMIN_HEADERS,
        params={"sourceId": source.id},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["snapshotId"] == 501


# ---------------------------------------------------------------------------
# 回归：user=None（系统域内部调用）不触发守卫
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_internal_user_none_path_skips_guard(dbSession: AsyncSession) -> None:
    restricted = await _seedDatasource(
        dbSession, name="KPI-RESTRICTED", visibleRoles="buyer"
    )
    kpi = await _seedKpi(dbSession, datasourceId=restricted.id)
    dto = ChatRequest(question="这个指标多少", sessionId="l0-kpi", datasourceId=restricted.id)

    preamble = await _KpiPreamble(kpi)._runL1AndL4Preamble(dto, dbSession, None)

    assert preamble is not None
