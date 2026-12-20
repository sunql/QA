"""P1-04 · V1.4「运行态语义编译」C4 契约真实 PG 全链路验收。

真实 PostgreSQL（``qa_metadata_test_v14p104``）+ 完整 API 链路（AsyncClient +
ASGITransport）+ 真实数据库对象（``semantic_release`` / ``data_source`` /
``schema_cache`` / ``data_permission_asset_grant`` / ``multi_step_*``）。

覆盖验收矩阵：
- C01 合法语义输入 → 经 **ON-03 发布流程**（createDraftFromManifest →
  validate → activate）的 ACTIVE 快照编译，输出契约字段齐全
- C02 非法关联 → API 422 + 稳定原因码（不返回猜测结果 / 计划）
- C03 越权（对象 / 组织 / 无权列）→ API 403 + 稳定原因码，不泄露受限列与值；
  脱敏列以语义属性名回填（``maskedProperties``）
- C05 未发布 / 已失效（非 ACTIVE）语义版本 → 409/404，不进入运行态编译
- C06 PostgreSQL 实测：确定性 KPI SQL 在真实 PG 上执行成功（Oracle/MySQL 见单测）
- C07 多步计划落库 + 步骤号 / 执行号对齐
- C08 直接 API 绕过浏览器：伪造角色 / 组织 / 数据源被拒（服务端确定身份与来源）

⚠️ 新增 integration 测试文件 ⇒ 合并后需重算 CI 基线（见归档 summary.md）。
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    DataPermissionAssetGrant,
    DataSource,
    Organization,
    Role,
    SchemaCache,
    User,
    UserOrganization,
    UserRole,
)
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services import multi_step_persistence as persistence
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.execution_context import (
    ENTRY_CHAT_SYNC,
    currentExecutionContext,
    executionScope,
    newExecutionContext,
    stepExecutionScope,
)
from app.services.kpi_sql_compiler import compileMetricSql
from app.services.multi_step_persist_hooks import stepDependencyId
from app.services.semantic_registry_service import semanticRegistry
from app.services.semantic_release_service import semanticReleaseService
from app.services.step_query_planner import StepQueryPlanner
from app.tests._testapp import buildTestApp
from app.tests._v14_p104_support import (
    DATASOURCE_NAME,
    OBJECT_CODE,
    sampleControlledManifest,
)

pytestmark = pytest.mark.asyncio

_OWNER = "THBI"
_TABLE = "DWD_PURCHASE_ORDER_DTL"
_PASSWORD_SENTINEL = "p104-password-sentinel"


@pytest.fixture()
async def session(dbSession: AsyncSession) -> AsyncIterator[AsyncSession]:
    yield dbSession


@contextlib.asynccontextmanager
async def _p104Client(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("ENABLE_SEMANTIC_QUERY", "true")
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client
    finally:
        getSettings.cache_clear()


async def _seedDatasource(session: AsyncSession) -> DataSource:
    ds = DataSource(
        name=DATASOURCE_NAME,
        type=DataSourceType.ORACLE,
        host="unused.invalid",
        port=1521,
        database_name="THBI",
        username="THBI",
        password_encrypted=_PASSWORD_SENTINEL,
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
        visible_roles=None,
    )
    session.add(ds)
    await session.flush()
    session.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name="THBI",
            schema_data=[
                {
                    "table_name": _TABLE,
                    "owner": _OWNER,
                    "columns": [
                        {"column_name": name}
                        for name in (
                            "ORG_CODE",
                            "PO_NO",
                            "PO_LINE",
                            "ORDER_DATE",
                            "EXP_RCV_DATE",
                            "SUPPLIER_CODE",
                            "PO_QTY",
                            "OPEN_QTY",
                            "LINE_STATUS",
                            "ORDER_AMT",
                            "REGION",
                        )
                    ],
                },
                {
                    "table_name": "DWD_OTHER",
                    "owner": _OWNER,
                    "columns": [{"column_name": "OTHER_ID"}],
                },
            ],
            schema_version="p104-v1",
        )
    )
    await session.commit()
    await session.refresh(ds)
    return ds


async def _ensureRole(session: AsyncSession, code: str) -> Role:
    role = (
        await session.execute(select(Role).where(Role.code == code))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code=code, name=code)
        session.add(role)
        await session.commit()
        await session.refresh(role)
    return role


async def _ensureOrg(session: AsyncSession, code: str) -> Organization:
    org = (
        await session.execute(select(Organization).where(Organization.code == code))
    ).scalar_one_or_none()
    if org is None:
        org = Organization(code=code, name=code)
        session.add(org)
        await session.commit()
        await session.refresh(org)
    return org


async def _mkUser(
    session: AsyncSession,
    username: str,
    *,
    roleCode: str,
    orgCode: str,
) -> User:
    role = await _ensureRole(session, roleCode)
    org = await _ensureOrg(session, orgCode)
    user = User(username=username, display_name=username, enabled=True)
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user


async def _grantAsset(
    session: AsyncSession,
    ds: DataSource,
    user: User,
    *,
    allowedColumns: list[str] | None = None,
    maskedColumns: list[dict[str, Any]] | None = None,
) -> None:
    assetKey = canonicalAssetKey(
        AssetKey(
            datasourceId=ds.id,
            database="THBI",
            owner=_OWNER,
            objectType="UNKNOWN",
            name=_TABLE,
        )
    )
    session.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=user.id,
            datasource_id=ds.id,
            asset_key=assetKey,
            object_type="UNKNOWN",
            owner_name=_OWNER,
            object_name=_TABLE,
            allowed_columns=allowedColumns,
            masked_columns=maskedColumns,
        )
    )
    await session.commit()


async def _publishRelease(
    session: AsyncSession,
    *,
    version: str,
    activate: bool = True,
    manifest: dict[str, Any] | None = None,
) -> SemanticRelease:
    """走 ONT-03 真实发布流程（草稿 → 校验 → 激活）。"""
    operation = await semanticReleaseService.createDraftFromManifest(
        session,
        version=version,
        manifest=manifest if manifest is not None else sampleControlledManifest(),
        actor="p104-admin",
    )
    release = operation.release
    await semanticReleaseService.markValidated(
        session, release.id, actor="p104-admin"
    )
    if activate:
        released = await semanticReleaseService.activate(
            session, release.id, actor="p104-admin"
        )
        release = released.release
    await session.refresh(release)
    return release


def _planBody(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "objectCode": OBJECT_CODE,
        "conditions": [
            {"property": "line_status", "operator": "EQ", "value": "OPEN"}
        ],
        "dimensions": ["supplier_code"],
        "metrics": ["overdue_open_qty"],
        "grain": {"timeUnit": "MONTH", "timeProperty": "order_date"},
        "timeWindow": {"dateFrom": "2026-01-01", "dateTo": "2026-04-01"},
        "pagination": {"limit": 10, "offset": 0},
        "orgCodes": ["A"],
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# C01：合法输入经发布快照编译
# ---------------------------------------------------------------------------


async def test_c01_valid_request_compiles_from_published_release(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _seedDatasource(session)
    admin = await _mkUser(session, "p104-admin-c01", roleCode="admin", orgCode="A")
    release = await _publishRelease(session, version="2026.12.20-1")
    assert release.status == "ACTIVE"
    assert release.manifest_hash

    async with _p104Client(monkeypatch) as client:
        response = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(
                orgCodes=["A", "A"],
                instanceRef={"orgCode": "A", "key": {"po_no": "PO01", "po_line": "10"}},
            ),
            headers={"X-User-Id": admin.username},
        )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["contractVersion"] == "p1-04/c4/v1"
    assert body["objectCode"] == OBJECT_CODE
    assert body["headerClassName"] == "PurchaseOrderLine"
    # 语义版本标识（来自 ONT-03 发布行）
    assert body["semanticVersion"] == "2026.12.20-1"
    assert body["semanticReleaseId"] == release.id
    assert body["semanticManifestHash"] == release.manifest_hash
    assert body["semanticSchemaVersion"] == release.schema_version
    assert body["semanticReleaseStatus"] == "ACTIVE"
    # 服务端确定的来源
    assert body["source"] == {
        "sourceKey": f"{DATASOURCE_NAME}:THBI.{_TABLE}",
        "datasourceName": DATASOURCE_NAME,
        "bindingRole": "BASE",
    }
    # 查询语义契约字段齐全
    assert body["dimensions"] == ["supplier_code"]
    assert body["metrics"][0]["metricName"] == "overdue_open_qty"
    assert body["metrics"][0]["unit"] == "件"
    assert body["unit"] == "件"
    assert body["grain"] == {"timeUnit": "MONTH", "timeProperty": "order_date"}
    assert body["timeWindow"] == {
        "property": "order_date",
        "dateFrom": "2026-01-01",
        "dateTo": "2026-04-01",
        "boundary": "LEFT_CLOSED_RIGHT_OPEN",
    }
    assert body["filters"] == [
        {"property": "line_status", "operator": "EQ", "value": "OPEN", "values": []}
    ]
    assert body["effectiveOrgCodes"] == ["A"]
    assert body["pagination"]["limit"] == 10
    assert body["pagination"]["nextOffset"] == 10
    assert body["pagination"]["orderBy"] == [
        "supplier_code",
        "org_code",
        "po_no",
        "po_line",
    ]
    assert body["instanceKeyContract"]["orgProperty"] == "org_code"
    assert body["instanceKeyContract"]["keyProperties"] == [
        "org_code",
        "po_no",
        "po_line",
    ]
    assert body["instanceRef"]["rowKey"] == (
        f"{body['source']['sourceKey']}|org=A|po_no=PO01|po_line=10"
    )
    assert len(body["queryHash"]) == 64
    assert body["rows"] == []
    assert body["total"] is None
    # 不泄露 SQL / 凭据 / 主机
    raw = response.text
    assert "SELECT " not in raw
    assert _PASSWORD_SENTINEL not in raw
    assert "unused.invalid" not in raw
    _ = ds


# ---------------------------------------------------------------------------
# C02：非法关联 → 稳定原因码
# ---------------------------------------------------------------------------


async def test_c02_illegal_association_and_arbitrary_sql_rejected(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedDatasource(session)
    admin = await _mkUser(session, "p104-admin-c02", roleCode="admin", orgCode="A")
    await _publishRelease(session, version="2026.12.20-c02")
    headers = {"X-User-Id": admin.username}

    cases = [
        ({"objectCode": "NO_SUCH_OBJECT"}, "c4_object_not_found"),
        ({"metrics": ["unrelated_metric"]}, "c4_metric_class_mismatch"),
        ({"metrics": ["no_such_metric"]}, "c4_metric_not_found"),
        ({"dimensions": ["no_such_prop"]}, "c4_property_not_in_class"),
        (
            {"conditions": [{"property": "line_status", "operator": "EQ", "value": "BAD"}]},
            "c4_condition_value_invalid",
        ),
        ({"timeWindow": {"dateFrom": "2026-04-01", "dateTo": "2026-04-01"}}, "c4_time_window_invalid"),
        ({"grain": {"timeUnit": "FORTNIGHT"}}, "c4_grain_unsupported"),
        ({"pagination": {"limit": 201, "offset": 0}}, "c4_pagination_invalid"),
    ]
    async with _p104Client(monkeypatch) as client:
        for overrides, code in cases:
            response = await client.post(
                "/api/v1/semantic/query/plan",
                json=_planBody(**overrides),
                headers=headers,
            )
            assert response.status_code == 422, (overrides, response.text)
            payload = response.json()
            assert payload["details"]["code"] == code, (overrides, payload)
            assert "queryHash" not in response.text
            assert "rows" not in payload

        # 拒绝任意 SQL / 数据源覆盖字段（DTO extra=forbid）
        for forbidden in (
            {"sql": "SELECT * FROM SECRET"},
            {"rawSql": "DELETE FROM X"},
            {"datasourceId": 1},
        ):
            response = await client.post(
                "/api/v1/semantic/query/plan",
                json=_planBody(**forbidden),
                headers=headers,
            )
            assert response.status_code == 422, (forbidden, response.text)


# ---------------------------------------------------------------------------
# C03：越权对象 / 组织 / 无权列；脱敏列回填
# ---------------------------------------------------------------------------


async def test_c03_unauthorized_object_org_and_column_fail_closed(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    ds = await _seedDatasource(session)
    await _mkUser(session, "p104-admin-c03", roleCode="admin", orgCode="A")
    await _publishRelease(session, version="2026.12.20-c03")

    allowed = [
        "ORG_CODE",
        "PO_NO",
        "PO_LINE",
        "ORDER_DATE",
        "EXP_RCV_DATE",
        "SUPPLIER_CODE",
        "PO_QTY",
        "OPEN_QTY",
        "LINE_STATUS",
        "REGION",
    ]
    userA = await _mkUser(session, "p104-user-a", roleCode="user", orgCode="A")
    await _grantAsset(session, ds, userA, allowedColumns=allowed)
    userNoGrant = await _mkUser(
        session, "p104-user-nogrant", roleCode="user", orgCode="A"
    )
    userMasked = await _mkUser(
        session, "p104-user-masked", roleCode="user", orgCode="A"
    )
    await _grantAsset(
        session,
        ds,
        userMasked,
        allowedColumns=None,
        maskedColumns=[{"column": "ORDER_AMT", "kind": "FULL"}],
    )

    async with _p104Client(monkeypatch) as client:
        # 有权对象 + 本组织 ⇒ 200
        allowedResp = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(orgCodes=["A"]),
            headers={"X-User-Id": userA.username},
        )
        assert allowedResp.status_code == 200, allowedResp.text
        assert allowedResp.json()["effectiveOrgCodes"] == ["A"]

        # 组织越权 ⇒ 403，不返回计划字段
        orgDenied = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(orgCodes=["B"]),
            headers={"X-User-Id": userA.username},
        )
        assert orgDenied.status_code == 403, orgDenied.text
        assert orgDenied.json()["details"]["code"] == "c4_org_forbidden"
        assert "queryHash" not in orgDenied.text
        assert "filters" not in orgDenied.json()

        # 对象越权（无头表授权）⇒ 403
        objectDenied = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(orgCodes=["A"]),
            headers={"X-User-Id": userNoGrant.username},
        )
        assert objectDenied.status_code == 403, objectDenied.text
        assert objectDenied.json()["details"]["code"] == "c4_object_forbidden"
        assert "queryHash" not in objectDenied.text

        # 无权列（ORDER_AMT 不在允许列）⇒ 403，不回显列名 / 值
        columnDenied = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(dimensions=["amount"], orgCodes=["A"]),
            headers={"X-User-Id": userA.username},
        )
        assert columnDenied.status_code == 403, columnDenied.text
        assert columnDenied.json()["details"]["code"] == "c4_column_forbidden"
        assert "ORDER_AMT" not in columnDenied.text
        assert "amount" not in columnDenied.text

        # 脱敏列：允许查询但以语义属性名回填 maskedProperties（不返回裸值）
        maskedResp = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(dimensions=["amount"], orgCodes=["A"]),
            headers={"X-User-Id": userMasked.username},
        )
        assert maskedResp.status_code == 200, maskedResp.text
        maskedBody = maskedResp.json()
        assert maskedBody["maskedProperties"] == ["amount"]
        assert maskedBody["rows"] == []
    _ = userNoGrant


# ---------------------------------------------------------------------------
# C05：未发布 / 已失效语义版本不进入运行态编译
# ---------------------------------------------------------------------------


async def test_c05_unpublished_and_inactive_releases_refused(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedDatasource(session)
    admin = await _mkUser(session, "p104-admin-c05", roleCode="admin", orgCode="A")
    headers = {"X-User-Id": admin.username}

    # 直接落一条 DRAFT（未发布 ⇒ 不入运行态）
    draft = (
        await semanticReleaseService.createDraftFromManifest(
            session,
            version="2026.12.20-draft",
            manifest=sampleControlledManifest(),
            actor="p104-admin",
        )
    ).release

    async with _p104Client(monkeypatch) as client:
        # 无 ACTIVE ⇒ 409 c4_release_unavailable
        noActive = await client.post(
            "/api/v1/semantic/query/plan", json=_planBody(), headers=headers
        )
        assert noActive.status_code == 409, noActive.text
        assert noActive.json()["details"]["code"] == "c4_release_unavailable"

        # 钉住 DRAFT ⇒ 409 c4_release_inactive
        draftPin = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(releaseId=draft.id),
            headers=headers,
        )
        assert draftPin.status_code == 409, draftPin.text
        assert draftPin.json()["details"]["code"] == "c4_release_inactive"

        # 钉住不存在的发布 ⇒ 404
        missing = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(releaseId=999_999),
            headers=headers,
        )
        assert missing.status_code == 404, missing.text
        assert missing.json()["details"]["code"] == "c4_release_not_found"

        # 激活 v1 ⇒ 默认查询进入 v1
        v1 = await _publishRelease(session, version="2026.12.20-v1")
        activeResp = await client.post(
            "/api/v1/semantic/query/plan", json=_planBody(), headers=headers
        )
        assert activeResp.status_code == 200, activeResp.text
        assert activeResp.json()["semanticVersion"] == "2026.12.20-v1"
        assert activeResp.json()["semanticReleaseId"] == v1.id

        # 归档 v1（已失效）⇒ 默认查询 409；钉住归档版 ⇒ 409 inactive
        await semanticReleaseService.archive(session, v1.id, actor="p104-admin")
        semanticRegistry.invalidate()
        archivedDefault = await client.post(
            "/api/v1/semantic/query/plan", json=_planBody(), headers=headers
        )
        assert archivedDefault.status_code == 409
        assert archivedDefault.json()["details"]["code"] == "c4_release_unavailable"
        archivedPin = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(releaseId=v1.id),
            headers=headers,
        )
        assert archivedPin.status_code == 409
        assert archivedPin.json()["details"]["code"] == "c4_release_inactive"

        # 激活 v2：releaseId 与 semanticVersion 指向不同发布 ⇒ 409 mismatch
        await _publishRelease(session, version="2026.12.20-v2")
        mismatch = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(releaseId=v1.id, semanticVersion="2026.12.20-v2"),
            headers=headers,
        )
        assert mismatch.status_code == 409, mismatch.text
        assert mismatch.json()["details"]["code"] == "c4_release_version_mismatch"


# ---------------------------------------------------------------------------
# C06：PostgreSQL 实测（真实 PG 执行确定性 KPI SQL）
# ---------------------------------------------------------------------------


async def test_c06_postgresql_real_execution_of_compiled_kpi_sql(
    session: AsyncSession,
) -> None:
    from app.domain.models import OntologyClass, OntologyMetric, OntologyMetricSource

    await session.execute(
        text('CREATE TEMP TABLE "c4_pg_probe" ("OPEN_QTY" numeric)')
    )
    await session.execute(
        text('INSERT INTO "c4_pg_probe" ("OPEN_QTY") VALUES (10), (20)')
    )
    metric = OntologyMetric(
        id=1,
        metric_name="overdue_open_qty",
        formula="SUM(OPEN_QTY)",
        metric_type="MEASURE",
        numerator_measure={
            "agg": "SUM",
            "expr": "OPEN_QTY",
            "filter": None,
            "class_id": 10,
        },
        target_class_id=10,
        execution_source="COMPILED",
    )
    classes = [
        OntologyClass(id=10, class_name="PurchaseOrderLine", source_table="c4_pg_probe")
    ]
    sources = [OntologyMetricSource(metric_id=1, class_id=10, role="BASE")]
    compiled = compileMetricSql(
        metric,
        sources=sources,
        classes=classes,
        joins=[],
        datasourceType="postgresql",
    )
    assert compiled.ok and compiled.sql == 'SELECT SUM("OPEN_QTY") AS value FROM "c4_pg_probe"'
    compiledAgain = compileMetricSql(
        metric,
        sources=sources,
        classes=classes,
        joins=[],
        datasourceType="postgresql",
    )
    assert compiledAgain.sql == compiled.sql

    result = await session.execute(text(compiled.sql))
    value = result.scalar_one()
    assert Decimal(str(value)) == Decimal("30")


# ---------------------------------------------------------------------------
# C07：多步计划落库 + 步骤号 / 执行号对齐
# ---------------------------------------------------------------------------


async def test_c07_multistep_persisted_steps_align_with_execution_context(
    session: AsyncSession,
) -> None:
    plan = StepQueryPlanner().rule_based_split(
        "第一步统计逾期未交数量，第二步按供应商汇总"
    )
    assert plan is not None
    subQuestions = [
        step.description or step.sub_question for step in plan.data_steps
    ]
    run = await persistence.createRun(
        session,
        sessionId="p104-multistep",
        question="第一步统计逾期未交数量，第二步按供应商汇总",
        modelId=None,
        totalSteps=len(plan.steps),
    )
    steps = await persistence.createSteps(
        session, runId=run.id, subQuestions=subQuestions
    )
    await session.commit()

    assert run.total_steps == 3  # 2 数据步 + 1 汇总步
    assert [step.step_index for step in steps] == [0, 1]

    ctx = newExecutionContext(
        entry=ENTRY_CHAT_SYNC, sessionId="p104-multistep", executionId=run.id
    )
    stepIds: list[str] = []
    with executionScope(ctx):
        for step in steps:
            depStepId = stepDependencyId(str(run.id), step, step.step_index)
            assert depStepId == str(step.id)
            with stepExecutionScope(depStepId):
                current = currentExecutionContext()
                assert current is not None
                assert current.executionId == run.id
                assert current.stepId == depStepId
            stepIds.append(depStepId)

    assert len(set(stepIds)) == len(subQuestions)
    rows = (
        await session.execute(
            select(type(steps[0]).step_index, type(steps[0]).id)
            .where(type(steps[0]).run_id == run.id)
            .order_by(type(steps[0]).step_index)
        )
    ).all()
    assert [(idx, str(sid)) for idx, sid in rows] == [
        (step.step_index, str(step.id)) for step in steps
    ]


# ---------------------------------------------------------------------------
# C08：直接 API 绕过浏览器（伪造角色 / 组织 / 数据源）
# ---------------------------------------------------------------------------


async def test_c08_forged_headers_and_datasource_override_rejected(
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ds = await _seedDatasource(session)
    await _mkUser(session, "p104-admin-c08", roleCode="admin", orgCode="A")
    await _publishRelease(session, version="2026.12.20-c08")
    userA = await _mkUser(session, "p104-user-c08", roleCode="user", orgCode="A")
    await _grantAsset(session, ds, userA)

    forgedHeaders = {
        "X-User-Id": userA.username,
        # 伪造提升角色 / 切换组织（stub 路径命中 DB 用户 ⇒ 以 DB 角色/组织为准）
        "X-User-Roles": "admin",
        "X-User-Departments": "B",
    }
    async with _p104Client(monkeypatch) as client:
        # 服务端用 DB 里的组织 A（忽略伪造的 B）：请求 A 成功
        ownOrg = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(orgCodes=["A"]),
            headers=forgedHeaders,
        )
        assert ownOrg.status_code == 200, ownOrg.text
        assert ownOrg.json()["effectiveOrgCodes"] == ["A"]

        # 伪造 B 组织查询 ⇒ 仍按 DB 组织 A 拒绝
        otherOrg = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(orgCodes=["B"]),
            headers=forgedHeaders,
        )
        assert otherOrg.status_code == 403, otherOrg.text
        assert otherOrg.json()["details"]["code"] == "c4_org_forbidden"

        # 请求体里塞角色 / 数据源 ⇒ 边界 422 拒绝（不静默丢弃）
        for forbidden in (
            {"roles": ["admin"]},
            {"userId": 1},
            {"datasourceId": ds.id},
        ):
            response = await client.post(
                "/api/v1/semantic/query/plan",
                json=_planBody(**forbidden),
                headers=forgedHeaders,
            )
            assert response.status_code == 422, (forbidden, response.text)

        # 覆盖来源 ⇒ 422 c4_source_not_allowed（服务端来源不可被前端替换）
        sourceOverride = await client.post(
            "/api/v1/semantic/query/plan",
            json=_planBody(source="EVIL_DS:THBI.SECRET"),
            headers=forgedHeaders,
        )
        assert sourceOverride.status_code == 422, sourceOverride.text
        assert sourceOverride.json()["details"]["code"] == "c4_source_not_allowed"

        assert _PASSWORD_SENTINEL not in sourceOverride.text
        assert "unused.invalid" not in sourceOverride.text


# ---------------------------------------------------------------------------
# 回退：关开关 ⇒ 整体 404，既有发布管理不受影响（只读编译无状态可回滚）
# ---------------------------------------------------------------------------


async def test_rollback_switch_off_hides_c4_routes_and_keeps_release_api(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ENABLE_SEMANTIC_QUERY", "false")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    app = buildTestApp(dbModule.getSessionFactory())
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            c4 = await client.post(
                "/api/v1/semantic/query/plan", json=_planBody()
            )
            assert c4.status_code == 404, c4.text
            releases = await client.get("/api/v1/semantic/releases")
            assert releases.status_code == 200, releases.text
    finally:
        getSettings.cache_clear()
    _ = session
