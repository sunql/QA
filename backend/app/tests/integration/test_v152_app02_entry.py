"""APP-02 · 已发布应用入口与智能问答贯通（V1.5.2 第二批 · R6–R9）。

真实 PostgreSQL + 完整 API 链路（客户端 → 路由 → 服务 → 数据库）。

覆盖：
- R6：普通用户目录 ``GET /api/v1/me/ai-applications``（授权 / 分页 / 灰度 / 停用 /
  单应用异常隔离 / 无授权空列表 / 管理面权限不变 / 查询次数不随卡片重复加载身份）；
- R9：本人 + 当前应用范围内的会话与运行分页索引、跨用户 / 跨应用拒绝、
  撤权后全路径拒绝、恢复不新增运行、原版本快照不回退、版本退役显式失效；
- 既有 resolve / sessions / query / runs / evidence 复用（未重建查询或授权判定）。
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrant,
    AiApplicationRun,
    AiApplicationVersion,
)
from app.services.ai_application_manifest import manifestDigest
from app.services.ai_application_runtime import clearApplicationResultCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    DUAL_HEADERS,
    NONE_HEADERS,
    PROC_APP,
    PROC_HEADERS,
    PROD_APP,
    PROD_HEADERS,
    ROLE_PROC,
    addGrantViaApi,
    buildProcurementManifest,
    createAppViaApi,
    publishViaApi,
    seedIdentityWorld,
    setupProcurementApp,
    setupProductionApp,
)

pytestmark = pytest.mark.asyncio

ME_BASE = "/api/v1/me/ai-applications"
SECOND_APP = "procurement-second"
BROKEN_APP = "procurement-broken-resource"


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    clearApplicationResultCache()
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


async def _createSecondProcurementApp(
    client: AsyncClient, world: dict[str, Any]
) -> dict[str, Any]:
    manifest = buildProcurementManifest(
        releaseItem=world["releaseItem"],
        snapshotDigest=world["procSnapshotDigest"],
        modelId=world["modelId"],
        reportId=None,
        appKey=SECOND_APP,
    )
    await createAppViaApi(
        client,
        appKey=SECOND_APP,
        name="采购只读问答（第二）",
        organizationScope=None,
    )
    await addGrantViaApi(client, SECOND_APP, "ROLE", ROLE_PROC)
    return await publishViaApi(client, appKey=SECOND_APP, manifest=manifest)


async def _insertBrokenApp(dbSession: AsyncSession) -> None:
    """插一个发布后资源失效的应用（引用不存在的知识快照）。"""
    app = AiApplication(
        app_key=BROKEN_APP,
        name="资源失效应用",
        description="不应出现在普通用户目录",
        organization_scope=None,
        owner="p108-admin",
        status="ACTIVE",
        revision=1,
        created_by="p108-admin",
    )
    dbSession.add(app)
    await dbSession.flush()
    manifest = {
        "schemaVersion": "v1",
        "appKey": BROKEN_APP,
        "knowledgeSnapshots": {
            "items": [{"snapshotId": "missing-snapshot"}],
            "emptyReason": None,
        },
        "rolePolicy": {"allowedRoles": [ROLE_PROC], "deniedRoles": []},
        "evaluationReports": {"items": [], "emptyReason": "无"},
        "actions": {"items": [], "emptyReason": "只读"},
        "query": {"kind": "OVERDUE_OPEN_LINES", "dataset": "procurement_demo_v1"},
    }
    version = AiApplicationVersion(
        application_id=app.id,
        version_no=1,
        status="PUBLISHED",
        manifest=manifest,
        manifest_digest=manifestDigest(manifest),
        validation_status="VALID",
        validated_digest=manifestDigest(manifest),
    )
    dbSession.add(version)
    await dbSession.flush()
    app.active_version_id = version.id
    dbSession.add(
        AiApplicationGrant(
            application_id=app.id,
            subject_type="ROLE",
            subject_key=ROLE_PROC,
            permission="READ",
        )
    )
    await dbSession.commit()


async def _queryApp(
    client: AsyncClient,
    appKey: str,
    headers: dict[str, str],
    *,
    question: str = "哪些订单逾期未交？",
    sessionId: str | None = None,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"question": question, "filters": filters or {}}
    if sessionId is not None:
        payload["sessionId"] = sessionId
    resp = await client.post(
        f"{BASE}/{appKey}/query", headers=headers, json=payload
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# R6 普通用户目录
# ---------------------------------------------------------------------------


async def test_r6_directory_authorization_pagination_and_admin_unchanged(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    proc = await client.get(ME_BASE, headers=PROC_HEADERS)
    assert proc.status_code == 200, proc.text
    body = proc.json()
    assert body["total"] == 1 and len(body["items"]) == 1
    item = body["items"][0]
    assert item["appKey"] == PROC_APP
    assert item["appName"] == "采购只读问答"
    assert item["versionNo"] == 1
    # 最小返回：不得暴露提示词 / 授权名单 / 完整清单 / 凭据
    assert set(item) == {"appKey", "appName", "versionNo", "description"}

    prod = await client.get(ME_BASE, headers=PROD_HEADERS)
    assert prod.status_code == 200, prod.text
    assert [row["appKey"] for row in prod.json()["items"]] == [PROD_APP]
    assert prod.json()["total"] == 1

    # 无权用户：空列表、total=0（不泄露其他应用数量或清单）
    none = await client.get(ME_BASE, headers=NONE_HEADERS)
    assert none.status_code == 200, none.text
    assert none.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}

    # 管理 GET 权限不放宽
    deniedAdmin = await client.get(BASE, headers=PROC_HEADERS)
    assert deniedAdmin.status_code == 403, deniedAdmin.text

    # 第二授权应用 → 分页与 total 只基于获准结果
    await _createSecondProcurementApp(client, world)
    page1 = await client.get(f"{ME_BASE}?limit=1&offset=0", headers=PROC_HEADERS)
    assert page1.status_code == 200, page1.text
    assert page1.json()["total"] == 2
    assert len(page1.json()["items"]) == 1
    page2 = await client.get(f"{ME_BASE}?limit=1&offset=1", headers=PROC_HEADERS)
    assert page2.json()["total"] == 2
    assert len(page2.json()["items"]) == 1
    assert page1.json()["items"][0]["appKey"] != page2.json()["items"][0]["appKey"]
    beyond = await client.get(f"{ME_BASE}?limit=1&offset=5", headers=PROC_HEADERS)
    assert beyond.json()["items"] == [] and beyond.json()["total"] == 2
    stillNone = await client.get(ME_BASE, headers=NONE_HEADERS)
    assert stillNone.json()["total"] == 0 and stillNone.json()["items"] == []


async def test_r6_directory_gray_disabled_and_single_app_isolation(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()

    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（v2 灰度）"
    v2["evaluationReports"] = {
        "items": [],
        "emptyReason": "灰度候选（隔离测试未绑定正式评测报告）",
    }
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": v2, "changeReason": "灰度候选 v2"},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    gray = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/gray",
        headers=ADMIN_HEADERS,
        json={
            "audience": {"roles": [], "userIds": ["p108-proc"], "organizations": []},
            "expectedRevision": detail["revision"],
        },
    )
    assert gray.status_code == 200, gray.text

    # 灰度受众命中 v2；非受众（双授权用户）仍看稳定 v1
    proc = (await client.get(ME_BASE, headers=PROC_HEADERS)).json()
    assert proc["items"][0]["versionNo"] == 2
    dual = (await client.get(ME_BASE, headers=DUAL_HEADERS)).json()
    assert dual["items"][0]["versionNo"] == 1

    # 撤灰 → 目录回稳定 v1
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    withdrawn = await client.post(
        f"{BASE}/{PROC_APP}/gray/withdraw",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    procAfter = (await client.get(ME_BASE, headers=PROC_HEADERS)).json()
    assert procAfter["items"][0]["versionNo"] == 1

    # 单应用异常隔离：资源失效应用被跳过，其余应用照常返回
    await _insertBrokenApp(dbSession)
    procWithBroken = await client.get(ME_BASE, headers=PROC_HEADERS)
    assert procWithBroken.status_code == 200, procWithBroken.text
    assert [row["appKey"] for row in procWithBroken.json()["items"]] == [PROC_APP]
    assert procWithBroken.json()["total"] == 1

    # 停用应用不出现在目录
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    disabled = await client.post(
        f"{BASE}/{PROC_APP}/disable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"], "reason": "停用演练"},
    )
    assert disabled.status_code == 200, disabled.text
    afterDisable = await client.get(ME_BASE, headers=PROC_HEADERS)
    assert afterDisable.status_code == 200, afterDisable.text
    assert afterDisable.json()["items"] == [] and afterDisable.json()["total"] == 0


async def test_r6_directory_query_count_no_per_card_identity_reload(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    engine = dbSession.get_bind()
    statements: list[str] = []

    def _capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.lower())

    async def _countsFor(owner_headers: dict[str, str]) -> dict[str, int]:
        statements.clear()
        event.listen(engine, "before_cursor_execute", _capture)
        try:
            resp = await client.get(ME_BASE, headers=owner_headers)
        finally:
            event.remove(engine, "before_cursor_execute", _capture)
        assert resp.status_code == 200, resp.text
        return {
            "users": sum("from users" in sql for sql in statements),
            "user_roles": sum("from user_roles" in sql for sql in statements),
            "user_organizations": sum(
                "from user_organizations" in sql for sql in statements
            ),
            "ai_application": sum(
                "from ai_application " in sql or "from ai_application\n" in sql
                for sql in statements
            ),
            "ai_application_grant": sum(
                "from ai_application_grant" in sql for sql in statements
            ),
            "ai_application_version": sum(
                "from ai_application_version" in sql for sql in statements
            ),
        }

    oneApp = await _countsFor(PROC_HEADERS)
    await _createSecondProcurementApp(client, world)
    twoApps = await _countsFor(PROC_HEADERS)
    assert twoApps["ai_application"] == oneApp["ai_application"] == 1
    assert twoApps["ai_application_grant"] == oneApp["ai_application_grant"] == 1
    # 身份与版本批量加载不随获准卡片数增长（逐卡重复加载会翻倍）
    for key in ("users", "user_roles", "user_organizations", "ai_application_version"):
        assert twoApps[key] == oneApp[key], (key, oneApp, twoApps)
    # 身份表查询次数有界（鉴权中间件 + resolveIdentity 各一次，不按卡片重复）
    assert twoApps["users"] <= 4
    assert twoApps["user_roles"] <= 4
    assert twoApps["user_organizations"] <= 4


# ---------------------------------------------------------------------------
# R9 会话 / 运行索引与恢复重验
# ---------------------------------------------------------------------------


async def test_r9_session_index_ownership_cross_app_revocation_and_no_new_run(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    await setupProductionApp(client, world)

    sessionResp = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert sessionResp.status_code == 201, sessionResp.text
    procSession = sessionResp.json()["sessionId"]
    run = await _queryApp(client, PROC_APP, PROC_HEADERS, sessionId=procSession)
    runId = run["runId"]

    prodSession = (
        await client.post(f"{BASE}/{PROD_APP}/sessions", headers=PROD_HEADERS)
    ).json()["sessionId"]
    prodRun = await _queryApp(
        client,
        PROD_APP,
        PROD_HEADERS,
        question="生产达成率",
        sessionId=prodSession,
        filters={"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
    )

    # 本人会话索引：最小字段 + 只返回本人
    listed = await client.get(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 1 and len(body["items"]) == 1
    assert set(body["items"][0]) == {
        "sessionId",
        "appKey",
        "versionNo",
        "hitType",
        "status",
        "createdTime",
    }
    assert body["items"][0]["sessionId"] == procSession
    assert body["items"][0]["versionNo"] == 1

    # 同为 ROLE_PROC 的其他用户（proc-ab）看不到别人的会话
    otherList = await client.get(
        f"{BASE}/{PROC_APP}/sessions", headers={"X-User-Id": "p108-proc-ab"}
    )
    assert otherList.status_code == 200, otherList.text
    assert otherList.json()["total"] == 0 and otherList.json()["items"] == []

    # 无权用户列表直接拒绝（403）
    noneList = await client.get(f"{BASE}/{PROC_APP}/sessions", headers=NONE_HEADERS)
    assert noneList.status_code == 403, noneList.text

    # 跨应用（proc 访问生产应用的会话索引）拒绝
    crossAppList = await client.get(f"{BASE}/{PROD_APP}/sessions", headers=PROC_HEADERS)
    assert crossAppList.status_code == 403, crossAppList.text

    # 本人会话内的运行索引（含问题原文）
    runs = await client.get(
        f"{BASE}/{PROC_APP}/sessions/{procSession}/runs", headers=PROC_HEADERS
    )
    assert runs.status_code == 200, runs.text
    runBody = runs.json()
    assert runBody["total"] == 1
    item = runBody["items"][0]
    assert item["runId"] == runId
    assert item["executionId"] == run["executionId"]
    assert item["versionNo"] == 1
    # 索引只返回必要标识与时间（问题原文在 RunRead 详情里）
    assert set(item) == {
        "runId",
        "executionId",
        "versionNo",
        "status",
        "createdTime",
        "finishedTime",
    }

    # 跨用户 / 跨应用访问会话与运行索引拒绝（不泄露存在性）
    for headers in ({"X-User-Id": "p108-proc-ab"}, NONE_HEADERS, PROD_HEADERS):
        deniedRuns = await client.get(
            f"{BASE}/{PROC_APP}/sessions/{procSession}/runs", headers=headers
        )
        assert deniedRuns.status_code in (403, 404), deniedRuns.text
        deniedSession = await client.get(
            f"{BASE}/{PROC_APP}/sessions/{procSession}", headers=headers
        )
        assert deniedSession.status_code in (403, 404), deniedSession.text
    crossAppSession = await client.get(
        f"{BASE}/{PROC_APP}/sessions/{prodSession}", headers=PROC_HEADERS
    )
    assert crossAppSession.status_code == 404, crossAppSession.text

    # 恢复路径不新增运行：GET session / runs / run / resume / evidence 全是读
    runCountBefore = (
        await dbSession.execute(select(func.count()).select_from(AiApplicationRun))
    ).scalar_one()
    for method, url in (
        ("GET", f"{BASE}/{PROC_APP}/sessions/{procSession}"),
        ("GET", f"{BASE}/{PROC_APP}/sessions/{procSession}/runs"),
        ("GET", f"{BASE}/{PROC_APP}/runs/{runId}"),
        ("POST", f"{BASE}/{PROC_APP}/runs/{runId}/resume"),
        ("GET", f"{BASE}/{PROC_APP}/runs/{runId}/evidence"),
    ):
        resp = await client.request(method, url, headers=PROC_HEADERS)
        assert resp.status_code == 200, (method, url, resp.text)
    runDetail = await client.get(f"{BASE}/{PROC_APP}/runs/{runId}", headers=PROC_HEADERS)
    assert runDetail.json()["question"] == "哪些订单逾期未交？"
    runCountAfter = (
        await dbSession.execute(select(func.count()).select_from(AiApplicationRun))
    ).scalar_one()
    assert runCountAfter == runCountBefore

    # 撤权（移除 ROLE_PROC）：目录为空，且所有读取 / 恢复路径重验后拒绝
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    grantId = next(
        grant["id"] for grant in detail["grants"] if grant["subjectKey"] == ROLE_PROC
    )
    removed = await client.delete(
        f"{BASE}/{PROC_APP}/grants/{grantId}", headers=ADMIN_HEADERS
    )
    assert removed.status_code == 200, removed.text
    assert (await client.get(ME_BASE, headers=PROC_HEADERS)).json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }
    for method, url in (
        ("GET", f"{BASE}/{PROC_APP}/sessions"),
        ("GET", f"{BASE}/{PROC_APP}/sessions/{procSession}"),
        ("GET", f"{BASE}/{PROC_APP}/sessions/{procSession}/runs"),
        ("GET", f"{BASE}/{PROC_APP}/runs/{runId}"),
        ("POST", f"{BASE}/{PROC_APP}/runs/{runId}/resume"),
        ("GET", f"{BASE}/{PROC_APP}/runs/{runId}/evidence"),
    ):
        resp = await client.request(method, url, headers=PROC_HEADERS)
        assert resp.status_code in (403, 404), (method, url, resp.status_code, resp.text)

    # 生产应用不受影响（同权隔离）
    stillProd = await client.get(ME_BASE, headers=PROD_HEADERS)
    assert stillProd.status_code == 200
    assert [row["appKey"] for row in stillProd.json()["items"]] == [PROD_APP]
    assert prodRun["versionNo"] == 1


async def test_r9_gray_withdraw_version_pinning_and_retired_version(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()

    def _v2Manifest() -> dict[str, Any]:
        manifest = copy.deepcopy(world["procManifest"])
        manifest["promptTemplates"]["items"][0]["content"] += "（v2 灰度）"
        manifest["evaluationReports"] = {
            "items": [],
            "emptyReason": "灰度候选（隔离测试未绑定正式评测报告）",
        }
        return manifest

    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": _v2Manifest(), "changeReason": "灰度候选 v2"},
    )
    assert created.status_code == 201, created.text
    v2No = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v2No}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    gray = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v2No}/gray",
        headers=ADMIN_HEADERS,
        json={
            "audience": {"roles": [], "userIds": ["p108-proc"], "organizations": []},
            "expectedRevision": detail["revision"],
        },
    )
    assert gray.status_code == 200, gray.text

    # 灰度受众新会话命中 v2；非受众命中稳定 v1
    grayResolve = (await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)).json()
    assert grayResolve["versionNo"] == v2No and grayResolve["hitType"] == "GRAY"
    graySession = (
        await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    ).json()
    assert graySession["versionNo"] == v2No and graySession["hitType"] == "GRAY"
    grayRun = await _queryApp(
        client, PROC_APP, PROC_HEADERS, sessionId=graySession["sessionId"]
    )
    assert grayRun["versionNo"] == v2No
    assert grayRun["manifestDigest"] == grayResolve["manifestDigest"]

    dualResolve = (await client.get(f"{BASE}/{PROC_APP}/resolve", headers=DUAL_HEADERS)).json()
    assert dualResolve["versionNo"] == 1 and dualResolve["hitType"] == "STABLE"

    # 撤灰：新解析只走稳定 v1；旧灰度会话按原版本快照重验读取（不静默迁移）
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    withdrawn = await client.post(
        f"{BASE}/{PROC_APP}/gray/withdraw",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert withdrawn.status_code == 200, withdrawn.text
    procResolve = (await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)).json()
    assert procResolve["versionNo"] == 1 and procResolve["hitType"] == "STABLE"
    newSession = (
        await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    ).json()
    assert newSession["versionNo"] == 1
    oldSession = await client.get(
        f"{BASE}/{PROC_APP}/sessions/{graySession['sessionId']}", headers=PROC_HEADERS
    )
    assert oldSession.status_code == 200, oldSession.text
    assert oldSession.json()["versionNo"] == v2No
    oldRun = await client.get(f"{BASE}/{PROC_APP}/runs/{grayRun['runId']}", headers=PROC_HEADERS)
    assert oldRun.status_code == 200, oldRun.text
    assert oldRun.json()["versionNo"] == v2No
    assert oldRun.json()["question"] == "哪些订单逾期未交？"

    # 发布 v3 后：新解析为 v3；旧会话查询沿用其原版本快照（不混版）
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": _v2Manifest(), "changeReason": "稳定 v3"},
    )
    assert created.status_code == 201, created.text
    v3No = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v3No}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v3No}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"]},
    )
    assert published.status_code == 200, published.text
    v3Resolve = (await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)).json()
    assert v3Resolve["versionNo"] == v3No
    pinned = await _queryApp(
        client, PROC_APP, PROC_HEADERS, sessionId=newSession["sessionId"]
    )
    assert pinned["versionNo"] == 1
    fresh = await _queryApp(client, PROC_APP, PROC_HEADERS)
    assert fresh["versionNo"] == v3No
    assert fresh["manifestDigest"] == v3Resolve["manifestDigest"]
    assert pinned["manifestDigest"] != fresh["manifestDigest"]

    # 退役旧版本 v1：旧会话与旧运行明确失效（建议新建，不静默迁移）
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    retired = await client.post(
        f"{BASE}/{PROC_APP}/versions/1/retire",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": detail["revision"], "reason": "重演旧版退役"},
    )
    assert retired.status_code == 200, retired.text
    staleSession = await client.get(
        f"{BASE}/{PROC_APP}/sessions/{newSession['sessionId']}", headers=PROC_HEADERS
    )
    assert staleSession.status_code == 409, staleSession.text
    assert staleSession.json()["details"]["code"] == "VERSION_RETIRED"
    staleRun = await client.get(
        f"{BASE}/{PROC_APP}/runs/{pinned['runId']}", headers=PROC_HEADERS
    )
    assert staleRun.status_code == 409, staleRun.text
    assert staleRun.json()["details"]["code"] == "VERSION_RETIRED"


async def test_r9_session_and_run_index_pagination(
    client: AsyncClient, world
) -> None:
    await setupProcurementApp(client, world)
    sessionIds: list[str] = []
    runIds: list[str] = []
    for index in range(2):
        created = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
        assert created.status_code == 201, created.text
        sessionId = created.json()["sessionId"]
        sessionIds.append(sessionId)
        run = await _queryApp(
            client,
            PROC_APP,
            PROC_HEADERS,
            question=f"第{index + 1}问",
            sessionId=sessionId,
        )
        runIds.append(run["runId"])

    firstPage = await client.get(
        f"{BASE}/{PROC_APP}/sessions?limit=1&offset=0", headers=PROC_HEADERS
    )
    secondPage = await client.get(
        f"{BASE}/{PROC_APP}/sessions?limit=1&offset=1", headers=PROC_HEADERS
    )
    assert firstPage.status_code == 200, firstPage.text
    assert firstPage.json()["total"] == 2 and len(firstPage.json()["items"]) == 1
    assert secondPage.status_code == 200, secondPage.text
    assert secondPage.json()["total"] == 2 and len(secondPage.json()["items"]) == 1
    assert firstPage.json()["items"][0]["sessionId"] != secondPage.json()["items"][0]["sessionId"]
    assert {
        firstPage.json()["items"][0]["sessionId"],
        secondPage.json()["items"][0]["sessionId"],
    } == set(sessionIds)

    runs = await client.get(
        f"{BASE}/{PROC_APP}/sessions/{sessionIds[0]}/runs?limit=1&offset=0",
        headers=PROC_HEADERS,
    )
    assert runs.status_code == 200, runs.text
    assert runs.json()["total"] == 1
    assert runs.json()["items"][0]["runId"] == runIds[0]
    beyond = await client.get(
        f"{BASE}/{PROC_APP}/sessions?limit=1&offset=9", headers=PROC_HEADERS
    )
    assert beyond.json()["items"] == [] and beyond.json()["total"] == 2
