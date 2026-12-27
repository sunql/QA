"""V1.5.2 · D2 INT-05 撤销与恢复演练（真实 PG + 完整 API 链路）。

覆盖 C04 / C06 / C08：
- 撤授权 → 停用客户端甲 → 启用但不复活 → 恢复授权；
- 终止旧会话（旧 Bearer 401）→ 乙与内网/Wiki 独立；
- 关闭端口（开放面 503 / MCP 开放面工具隐藏，内部入口 200）与恢复；
- 审计保留（ALLOW/DENY 原因码）、无明文秘密、零外部调用、零业务写入；
- 应用版本回退后开放面跟随当前发布版本；目标工具停用 ⇒ 503 依赖不可用。

真实对象：``ai_application*`` · ``users`` / ``user_sessions`` · ``audit_outbox`` ·
``ai_application_run`` · ``agent_tool_config`` · 隔离源表 ``v15_int04_src.*``
（与 A1 同快照）；**不 mock 业务服务**、**无 sqlite**。
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationRun, AiApplicationVersion
from app.domain.models import AgentToolConfig
from app.services.ai_application_runtime import clearApplicationResultCache
from app.tests import _pg_support
from app.tests.integration._v14_p110_support import revokeAllSessions
from app.tests.integration._v152_int_05_support import (
    BASE,
    DELEGATION_EVENT,
    PROC_APP,
    PROC_QUESTION,
    PROD_APP,
    PROD_INTERNAL_FILTERS,
    PROD_OPEN_FILTERS,
    PROD_QUESTION,
    ROLE_PROC,
    adminApp,
    adminPost,
    assertMcpCode,
    auditRows,
    errorCodeOf,
    factTuples,
    grantIdOf,
    internalEvidence,
    internalQuery,
    internalRun,
    loginToken,
    mcpAppEvidence,
    mcpAppQuery,
    mcpListTools,
    mcpToolCall,
    portSwitch,
    restOpenEvidence,
    restOpenQuery,
    seedAdminBearer,
    seedSourceWorld,
    tableCounts,
    useFakeLlm,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    """真实 PG + 完整 API 链路；在构建 app 前打开 AI 应用面（路由挂载依赖它）。"""
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    if not getSettings().jwtSecret:
        monkeypatch.setenv("JWT_SECRET", "x" * 32)
    getSettings.cache_clear()
    clearApplicationResultCache()
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    getSettings.cache_clear()


# ---------------------------------------------------------------------------
# C04 / C06 / C08：撤权、停用、终止会话、关端口与恢复
# ---------------------------------------------------------------------------


async def _phase_restore_grant(
    client: AsyncClient,
    adminToken: str,
    procToken: str,
) -> None:
    detail = await adminApp(client, adminToken, PROC_APP)
    added = await adminPost(
        client,
        adminToken,
        f"{PROC_APP}/grants",
        {"subjectType": "ROLE", "subjectKey": ROLE_PROC, "permission": "READ"},
    )
    assert added.status_code == 201, added.text
    assert added.json()["revision"] > detail["revision"]


async def _phase_revoke_and_disable(
    client: AsyncClient,
    dbSession: AsyncSession,
    *,
    procToken: str,
    prodToken: str,
    adminToken: str,
    baselineRunId: str,
) -> None:
    detail = await adminApp(client, adminToken, PROC_APP)
    grantId = grantIdOf(detail, ROLE_PROC)
    removed = await client.delete(
        f"{BASE}/{PROC_APP}/grants/{grantId}",
        headers={"Authorization": f"Bearer {adminToken}"},
    )
    assert removed.status_code == 200, removed.text

    revoked = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert revoked.status_code == 403 and errorCodeOf(revoked) == "APPLICATION_NOT_AUTHORIZED"
    oldEvidence = await restOpenEvidence(
        client, appId=PROC_APP, token=procToken, runId=baselineRunId
    )
    assert oldEvidence.status_code == 403, oldEvidence.text
    assert errorCodeOf(oldEvidence) == "APPLICATION_NOT_AUTHORIZED"
    assert "items" not in oldEvidence.text
    assertMcpCode(
        await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION), "APPLICATION_NOT_AUTHORIZED"
    )

    # 客户端乙（生产）与内部/维基不受影响
    prodOk = await restOpenQuery(
        client, appId=PROD_APP, token=prodToken, question=PROD_QUESTION,
        filters=PROD_OPEN_FILTERS,
    )
    assert prodOk.status_code == 200 and factTuples(prodOk.json()) == [
        ("aggregate:line1,line2", "PRODUCTION_PLAN_ATTAINMENT", "73.33", "%")
    ]
    internalProd = await internalQuery(
        client, token=prodToken, appKey=PROD_APP, question=PROD_QUESTION,
        filters=PROD_INTERNAL_FILTERS,
    )
    assert internalProd.status_code == 200, internalProd.text
    wiki = await mcpToolCall(procToken, "wiki_status", {})
    assert wiki["isError"] is not True

    # 停用应用 A（管理面真实动作）⇒ APP_DISABLED；再启用但授权不复活
    detailAfterGrant = await adminApp(client, adminToken, PROC_APP)
    disabled = await adminPost(
        client,
        adminToken,
        f"{PROC_APP}/disable",
        {"expectedRevision": detailAfterGrant["revision"], "reason": "D2 撤单演练"},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "DISABLED"
    blocked = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert blocked.status_code == 403 and errorCodeOf(blocked) == "APP_DISABLED"
    assertMcpCode(
        await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION), "APP_DISABLED"
    )
    stillProd = await restOpenQuery(
        client, appId=PROD_APP, token=prodToken, question=PROD_QUESTION,
        filters=PROD_OPEN_FILTERS,
    )
    assert stillProd.status_code == 200
    enabled = await adminPost(
        client,
        adminToken,
        f"{PROC_APP}/enable",
        {"expectedRevision": disabled.json()["revision"]},
    )
    assert enabled.status_code == 200, enabled.text
    notRevived = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert notRevived.status_code == 403
    assert errorCodeOf(notRevived) == "APPLICATION_NOT_AUTHORIZED"


async def _phase_session_and_port(
    client: AsyncClient,
    dbSession: AsyncSession,
    world: dict[str, Any],
    *,
    procToken: str,
    prodToken: str,
) -> str:
    procUserId = world["users"]["p108-proc"].id
    await revokeAllSessions(dbSession, userId=procUserId)
    oldRest = await restOpenQuery(
        client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
    )
    assert oldRest.status_code == 401, oldRest.text
    oldMcp = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
    assert oldMcp["initStatus"] == 401
    prodStill = await restOpenQuery(
        client, appId=PROD_APP, token=prodToken, question=PROD_QUESTION,
        filters=PROD_OPEN_FILTERS,
    )
    assert prodStill.status_code == 200

    newToken = await loginToken(dbSession, "p108-proc")
    restored = await restOpenQuery(
        client, appId=PROC_APP, token=newToken, question=PROC_QUESTION
    )
    assert restored.status_code == 200, restored.text

    # 关闭端口：开放面 503/不可见；内部入口独立保持 200
    with portSwitch(False):
        offProc = await restOpenQuery(
            client, appId=PROC_APP, token=newToken, question=PROC_QUESTION
        )
        offProd = await restOpenQuery(
            client, appId=PROD_APP, token=prodToken, question=PROD_QUESTION,
            filters=PROD_OPEN_FILTERS,
        )
        _, names = await mcpListTools(newToken)
        assert offProc.status_code == 503 and errorCodeOf(offProc) == "DOMAIN_PORT_UNBOUND"
        assert offProd.status_code == 503
        assert "app_query" not in names
        internalProc = await internalQuery(
            client, token=newToken, appKey=PROC_APP, question=PROC_QUESTION
        )
        internalProd = await internalQuery(
            client, token=prodToken, appKey=PROD_APP, question=PROD_QUESTION,
            filters=PROD_INTERNAL_FILTERS,
        )
        assert internalProc.status_code == 200 and internalProd.status_code == 200

    # 恢复端口：重跑正例与反例
    backRest = await restOpenQuery(
        client, appId=PROC_APP, token=newToken, question=PROC_QUESTION
    )
    backMcp = await mcpAppQuery(newToken, PROC_APP, PROC_QUESTION)
    assert backRest.status_code == 200, backRest.text
    assert backMcp["isError"] is not True
    assert factTuples(backRest.json()) == factTuples(backMcp["parsed"])
    backProd = await restOpenQuery(
        client, appId=PROD_APP, token=prodToken, question=PROD_QUESTION,
        filters=PROD_OPEN_FILTERS,
    )
    assert backProd.status_code == 200
    return newToken


async def test_v152_c04_c06_c08_revocationDrill_clientA_off_and_restore(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")
    prodToken = await loginToken(dbSession, "p108-prod")
    adminToken = await seedAdminBearer(dbSession)

    with portSwitch(True):
        baseline = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        assert baseline.status_code == 200, baseline.text
        baselineRunId = baseline.json()["runId"]
        baselineEvidence = await restOpenEvidence(
            client, appId=PROC_APP, token=procToken, runId=baselineRunId
        )
        assert baselineEvidence.status_code == 200
        auditBefore = len(await auditRows(dbSession))
        countsBefore = await tableCounts(dbSession)

        await _phase_revoke_and_disable(
            client,
            dbSession,
            procToken=procToken,
            prodToken=prodToken,
            adminToken=adminToken,
            baselineRunId=baselineRunId,
        )
        await _phase_restore_grant(client, adminToken, procToken)
        await _phase_session_and_port(
            client, dbSession, world, procToken=procToken, prodToken=prodToken
        )

    # 审计与副作用：撤权记录保留、无明文秘密、零外发、零业务写入
    rows = await auditRows(dbSession)
    assert len(rows) > auditBefore
    denyReasons = {
        row.payload.get("reasonCode")
        for row in rows
        if row.event_type == DELEGATION_EVENT and row.payload.get("decision") == "DENY"
    }
    assert {"APPLICATION_NOT_AUTHORIZED", "APP_DISABLED"} <= denyReasons
    blob = json.dumps([row.payload for row in rows], ensure_ascii=False)
    assert procToken not in blob and "Bearer " not in blob
    assert not [row for row in rows if row.event_type.startswith("external_tool_")]
    assert await tableCounts(dbSession) == countsBefore
    runs = (await dbSession.execute(select(AiApplicationRun))).scalars().all()
    assert runs and all(run.result.get("writeToolCalls") == 0 for run in runs)
    assert all(run.result.get("toolCalls") == [] for run in runs)


# ---------------------------------------------------------------------------
# C08：应用版本回退（开放面跟随当前发布版本，旧版不被解析）
# ---------------------------------------------------------------------------


async def test_v152_c08_appVersionRollback_realPort_oldVersionNotResolved(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")

    from app.domain.ai_application_models import AiApplication

    app = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == PROC_APP))
    ).scalars().one()
    version1 = await dbSession.get(AiApplicationVersion, app.active_version_id)
    assert version1 is not None
    version2 = AiApplicationVersion(
        application_id=app.id,
        version_no=2,
        status="PUBLISHED",
        manifest=version1.manifest,
        manifest_digest=version1.manifest_digest,
        validation_status="VALID",
        validated_digest=version1.manifest_digest,
        published_by="p108-admin",
        revision=1,
    )
    dbSession.add(version2)
    await dbSession.flush()
    app.active_version_id = version2.id
    await dbSession.commit()

    with portSwitch(True):
        atV2 = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        mcpV2 = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
        assert atV2.status_code == 200 and atV2.json()["appVersion"] == "2"
        assert mcpV2["parsed"]["appVersion"] == "2"

        app.active_version_id = version1.id
        version2.status = "RETIRED"
        await dbSession.commit()

        atV1 = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        mcpV1 = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
        assert atV1.status_code == 200 and atV1.json()["appVersion"] == "1"
        assert mcpV1["parsed"]["appVersion"] == "1"
        assert factTuples(atV1.json()) == factTuples(mcpV1["parsed"])

        # 停用清单引用的只读目标工具 ⇒ 503 依赖不可用（不是未绑定 503）
        tool = (
            await dbSession.execute(
                select(AgentToolConfig).where(AgentToolConfig.name == "pending_delivery_query")
            )
        ).scalars().one()
        tool.enabled = False
        await dbSession.commit()
        try:
            toolOff = await restOpenQuery(
                client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
            )
            mcpToolOff = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
        finally:
            tool.enabled = True
            await dbSession.commit()
        assert toolOff.status_code == 503, toolOff.text
        assert errorCodeOf(toolOff) == "VERSION_RESOURCES_UNAVAILABLE"
        assertMcpCode(mcpToolOff, "VERSION_RESOURCES_UNAVAILABLE")
        after = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        assert after.status_code == 200 and after.json()["appVersion"] == "1"


# ---------------------------------------------------------------------------
# R10：灰度发布 / 撤灰（开放面按受众命中，撤灰后回到稳定版）
# ---------------------------------------------------------------------------


async def _createGrayVersion(
    client: AsyncClient,
    adminToken: str,
    appKey: str,
    *,
    audience: dict[str, Any],
) -> int:
    detail = await adminApp(client, adminToken, appKey)
    activeNo = detail["activeVersionNo"]
    baseVersion = next(
        version for version in detail["versions"] if version["versionNo"] == activeNo
    )
    manifest = copy.deepcopy(baseVersion["manifest"])
    manifest["promptTemplates"]["items"][0]["content"] += "（D2 灰度 v2）"
    auth = {"Authorization": f"Bearer {adminToken}"}
    created = await client.post(
        f"{BASE}/{appKey}/versions",
        headers=auth,
        json={"manifest": manifest, "changeReason": "D2 灰度候选 v2"},
    )
    assert created.status_code == 201, created.text
    versionNo = int(created.json()["versionNo"])
    assert versionNo == activeNo + 1
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=auth
    )
    assert validated.status_code == 200 and validated.json()["valid"] is True, validated.text
    detail = await adminApp(client, adminToken, appKey)
    gray = await adminPost(
        client,
        adminToken,
        f"{appKey}/versions/{versionNo}/gray",
        {"audience": audience, "expectedRevision": detail["revision"]},
    )
    assert gray.status_code == 200, gray.text
    return versionNo


async def test_v152_r10_grayPublishWithdraw_openApiAudienceAndStable(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")
    abToken = await loginToken(dbSession, "p108-proc-ab")
    adminToken = await seedAdminBearer(dbSession)

    with portSwitch(True):
        baseProc = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        baseAb = await restOpenQuery(
            client, appId=PROC_APP, token=abToken, question=PROC_QUESTION
        )
        assert baseProc.json()["appVersion"] == "1"
        assert baseAb.json()["appVersion"] == "1"
        assert len(factTuples(baseAb.json())) == 3  # A+B 3 行 140 件

        grayNo = await _createGrayVersion(
            client,
            adminToken,
            PROC_APP,
            audience={"roles": [], "userIds": ["p108-proc"], "organizations": []},
        )
        assert grayNo == 2
        grayProc = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        grayMcp = await mcpAppQuery(procToken, PROC_APP, PROC_QUESTION)
        assert grayProc.json()["appVersion"] == "2"
        assert grayMcp["parsed"]["appVersion"] == "2"
        assert factTuples(grayProc.json()) == factTuples(baseProc.json())
        assert factTuples(grayMcp["parsed"]) == factTuples(baseProc.json())
        # 非受众（同角色另一用户）仍走稳定版 v1
        stableAb = await restOpenQuery(
            client, appId=PROC_APP, token=abToken, question=PROC_QUESTION
        )
        assert stableAb.json()["appVersion"] == "1"
        internalGray = await internalQuery(
            client, token=procToken, appKey=PROC_APP, question=PROC_QUESTION
        )
        internalAb = await internalQuery(
            client, token=abToken, appKey=PROC_APP, question=PROC_QUESTION
        )
        assert internalGray.json()["versionNo"] == 2
        assert internalAb.json()["versionNo"] == 1

        # 撤灰：新请求回到稳定版 v1；旧灰度运行按钉住版本仍可重验（非 RETIRED）
        detail = await adminApp(client, adminToken, PROC_APP)
        withdrawn = await adminPost(
            client,
            adminToken,
            f"{PROC_APP}/gray/withdraw",
            {"expectedRevision": detail["revision"]},
        )
        assert withdrawn.status_code == 200, withdrawn.text
        afterProc = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        afterAb = await restOpenQuery(
            client, appId=PROC_APP, token=abToken, question=PROC_QUESTION
        )
        assert afterProc.json()["appVersion"] == "1"
        assert afterAb.json()["appVersion"] == "1"
        assert factTuples(afterProc.json()) == factTuples(baseProc.json())
        grayEvidence = await restOpenEvidence(
            client, appId=PROC_APP, token=procToken, runId=grayProc.json()["runId"]
        )
        assert grayEvidence.status_code == 200, grayEvidence.text


# ---------------------------------------------------------------------------
# R5：跨用户会话 / 运行 / 证据不泄露（同应用、同角色、不同主体）
# ---------------------------------------------------------------------------


async def test_v152_r5_crossUserSameApp_runSessionEvidenceRejected(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedSourceWorld(client, dbSession)
    useFakeLlm(monkeypatch)
    procToken = await loginToken(dbSession, "p108-proc")
    abToken = await loginToken(dbSession, "p108-proc-ab")
    authAb = {"Authorization": f"Bearer {abToken}"}

    with portSwitch(True):
        procRun = await restOpenQuery(
            client, appId=PROC_APP, token=procToken, question=PROC_QUESTION
        )
        assert procRun.status_code == 200, procRun.text
        procRunId = procRun.json()["runId"]
        procRunRow = await internalRun(
            client, token=procToken, appKey=PROC_APP, runId=procRunId
        )
        assert procRunRow.status_code == 200, procRunRow.text
        procSessionId = procRunRow.json()["sessionId"]

        # 同角色另一用户（A+B 授权）可正常查询本应用（3 行 140 件），
        # 但不得读取 proc 的运行/会话/证据（与不存在同形 ⇒ 不泄露存在性）。
        abQuery = await restOpenQuery(
            client, appId=PROC_APP, token=abToken, question=PROC_QUESTION
        )
        assert abQuery.status_code == 200 and len(factTuples(abQuery.json())) == 3

        foreignEvidence = await restOpenEvidence(
            client, appId=PROC_APP, token=abToken, runId=procRunId
        )
        missingEvidence = await restOpenEvidence(
            client, appId=PROC_APP, token=abToken, runId="no-such-run-id"
        )
        assert foreignEvidence.status_code == 404
        assert missingEvidence.status_code == 404
        assert errorCodeOf(foreignEvidence) == errorCodeOf(missingEvidence) == "RESOURCE_NOT_VISIBLE"
        assert foreignEvidence.json()["error"] == missingEvidence.json()["error"]

        mcpForeign = await mcpAppEvidence(abToken, PROC_APP, procRunId)
        mcpMissing = await mcpAppEvidence(abToken, PROC_APP, "no-such-run-id")
        assertMcpCode(mcpForeign, "RESOURCE_NOT_VISIBLE")
        assert mcpForeign["text"] == mcpMissing["text"]

        # 用他人 session_handle 发起开放面查询 ⇒ 404（不占用他人会话）
        foreignSession = await restOpenQuery(
            client,
            appId=PROC_APP,
            token=abToken,
            question=PROC_QUESTION,
            extra={"sessionHandle": procSessionId},
        )
        assert foreignSession.status_code == 404, foreignSession.text
        assert errorCodeOf(foreignSession) == "RESOURCE_NOT_VISIBLE"
        mcpForeignSession = await mcpToolCall(
            abToken,
            "app_query",
            {
                "app_id": PROC_APP,
                "question": PROC_QUESTION,
                "session_handle": procSessionId,
            },
        )
        assertMcpCode(mcpForeignSession, "RESOURCE_NOT_VISIBLE")

        # 内部入口同样按运行/会话归属拒绝
        internalForeignRun = await internalRun(
            client, token=abToken, appKey=PROC_APP, runId=procRunId
        )
        internalForeignRunEvidence = await internalEvidence(
            client, token=abToken, appKey=PROC_APP, runId=procRunId
        )
        internalForeignSession = await client.get(
            f"{BASE}/{PROC_APP}/sessions/{procSessionId}", headers=authAb
        )
        assert internalForeignRun.status_code == 404
        assert internalForeignRunEvidence.status_code == 404
        assert internalForeignSession.status_code == 404

        # 本人取证不受影响（不误伤）
        ownEvidence = await restOpenEvidence(
            client, appId=PROC_APP, token=procToken, runId=procRunId
        )
        assert ownEvidence.status_code == 200, ownEvidence.text
