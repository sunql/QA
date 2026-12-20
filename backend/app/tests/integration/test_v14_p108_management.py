"""P1-08 管理面集成测试：清单校验与版本冻结 / 状态流转 / 并发切换 / 停用退役。

真实 PostgreSQL + 完整 API 链路（AsyncClient + ASGITransport）+ 真实数据库对象。
覆盖：C01 / C02 / C03 / C04 / C12，以及 T02 / T03 / T05 的部分。
"""

from __future__ import annotations

import asyncio
import copy

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationGrayHit,
    AiApplicationVersion,
)
from app.domain.models import AgentToolConfig
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    PROC_APP,
    PROC_HEADERS,
    ROLE_PROC,
    addGrantViaApi,
    createAppViaApi,
    manifestDigestOf,
    publishViaApi,
    seedIdentityWorld,
    setupProcurementApp,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    getSettings.cache_clear()
    async for ac in _pg_support.pgApiClient():
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


def _reverseKeys(value):
    if isinstance(value, dict):
        return {key: _reverseKeys(value[key]) for key in reversed(list(value.keys()))}
    if isinstance(value, list):
        return [_reverseKeys(item) for item in value]
    return value


async def _appRow(dbSession: AsyncSession, appKey: str) -> AiApplication:
    dbSession.expire_all()
    return (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == appKey))
    ).scalars().one()


async def _versionRows(dbSession: AsyncSession, appKey: str) -> list[AiApplicationVersion]:
    dbSession.expire_all()
    app = await _appRow(dbSession, appKey)
    rows = (
        await dbSession.execute(
            select(AiApplicationVersion)
            .where(AiApplicationVersion.application_id == app.id)
            .order_by(AiApplicationVersion.version_no)
        )
    ).scalars().all()
    return list(rows)


# ---------------------------------------------------------------------------
# C01：失效语义版本 / 失效知识引用阻止发布并定位字段；稳定版本不变
# ---------------------------------------------------------------------------


async def test_c01_missingSemanticVersion_blocksPublish_withFieldPath_stableKept(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await createAppViaApi(client, appKey=PROC_APP, name="采购只读问答", organizationScope=None)
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])

    badManifest = copy.deepcopy(world["procManifest"])
    badManifest["semanticRelease"]["items"][0]["releaseId"] = 99999999
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": badManifest, "changeReason": "移除语义版本"},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["valid"] is False
    reasons = {(item["field"], item["reason"]) for item in body["errors"]}
    assert ("semanticRelease.items[0].releaseId", "SEMANTIC_RELEASE_NOT_FOUND") in reasons
    assert all(item["fixEntry"] for item in body["errors"])

    current = await _appRow(dbSession, PROC_APP)
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": current.revision},
    )
    assert published.status_code in (409, 422), published.text
    after = await _appRow(dbSession, PROC_APP)
    assert after.active_version_id == current.active_version_id
    assert after.revision == current.revision
    assert after.active_version_id is not None
    activeVersion = await dbSession.get(AiApplicationVersion, after.active_version_id)
    assert activeVersion.version_no == 1
    # 稳定版本仍可解析
    resolved = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["versionNo"] == 1


async def test_c01_invalidKnowledgeRef_blocksPublish_withFieldPath_stableKept(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await createAppViaApi(client, appKey=PROC_APP, name="采购只读问答", organizationScope=None)
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    await publishViaApi(client, appKey=PROC_APP, manifest=world["procManifest"])

    # 先验证通过，再把唯一引用的知识快照条目置为 REVOKED（模拟失效知识引用）
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": world["procManifest"], "changeReason": "新候选"},
    )
    versionNo = created.json()["versionNo"]
    ok = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert ok.json()["valid"] is True, ok.text

    from app.domain.ai_application_models import AiKnowledgeSnapshot

    snapshotRows = (
        await dbSession.execute(
            select(AiKnowledgeSnapshot).where(
                AiKnowledgeSnapshot.snapshot_id == "ont06-policy-v1"
            )
        )
    ).scalars().all()
    # 让该版本引用一个独立快照：复制 manifest 指向被撤销的条目快照
    for row in snapshotRows:
        row.status = "REVOKED"
    await dbSession.commit()

    # 重新校验（新草稿引用同一快照）→ 校验结果定位知识字段
    revalidate = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert revalidate.status_code == 200, revalidate.text
    body = revalidate.json()
    assert body["valid"] is False
    fields = {(item["field"], item["reason"]) for item in body["errors"]}
    assert ("knowledgeSnapshots.items[0].snapshotId", "KNOWLEDGE_REF_INVALID") in fields

    # 恢复快照后发布前再撤销 → 发布时服务端重验失败（不切流）
    for row in snapshotRows:
        row.status = "VALID"
    await dbSession.commit()
    ok2 = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert ok2.json()["valid"] is True
    for row in snapshotRows:
        row.status = "REVOKED"
    await dbSession.commit()

    current = await _appRow(dbSession, PROC_APP)
    publish = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": current.revision},
    )
    assert publish.status_code == 422, publish.text
    details = publish.json().get("details") or {}
    errorFields = {(e["field"], e["reason"]) for e in details.get("errors", [])}
    assert ("knowledgeSnapshots.items[0].snapshotId", "KNOWLEDGE_REF_INVALID") in errorFields
    after = await _appRow(dbSession, PROC_APP)
    assert after.active_version_id == current.active_version_id
    assert after.revision == current.revision


# ---------------------------------------------------------------------------
# C02：键顺序规范化 / 改工具版本校验失效、旧评分不可放行
# ---------------------------------------------------------------------------


async def test_c02_keyOrderStableDigest_andToolVersionChangeInvalidates(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await createAppViaApi(client, appKey=PROC_APP, name="采购只读问答", organizationScope=None)
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)

    original = world["procManifest"]
    reordered = _reverseKeys(copy.deepcopy(original))
    assert manifestDigestOf(original) == manifestDigestOf(reordered)

    v1 = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": original, "changeReason": "v1"},
    )
    assert v1.status_code == 201, v1.text
    assert v1.json()["manifestDigest"] == manifestDigestOf(reordered)

    v2 = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": reordered, "changeReason": "键顺序调整"},
    )
    assert v2.status_code == 201, v2.text
    assert v2.json()["manifestDigest"] == v1.json()["manifestDigest"]
    valid = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v2.json()['versionNo']}/validate", headers=ADMIN_HEADERS
    )
    assert valid.json()["valid"] is True, valid.text

    # 工具配置升级到 v2（真实 DB 行）+ 清单引用工具版本改为 2
    tool = (
        await dbSession.execute(
            select(AgentToolConfig).where(AgentToolConfig.name == "pending_delivery_query")
        )
    ).scalars().one()
    tool.version = 2
    await dbSession.commit()

    changed = copy.deepcopy(reordered)
    changed["tools"]["items"][0]["version"] = 2
    assert manifestDigestOf(changed) != v1.json()["manifestDigest"]
    edited = await client.put(
        f"{BASE}/{PROC_APP}/versions/{v1.json()['versionNo']}",
        headers=ADMIN_HEADERS,
        json={"manifest": changed, "changeReason": "升级工具版本", "expectedRevision": v1.json()["revision"]},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["validationStatus"] == "UNVALIDATED"
    assert edited.json()["status"] == "DRAFT"
    invalid = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v1.json()['versionNo']}/validate", headers=ADMIN_HEADERS
    )
    assert invalid.status_code == 200, invalid.text
    body = invalid.json()
    assert body["valid"] is False
    fields = {(item["field"], item["reason"]) for item in body["errors"]}
    assert ("evaluationReports.items[0].reportId", "EVAL_REPORT_CANDIDATE_MISMATCH") in fields
    # 校验失效（INVALID）版本不能被发布（旧评分不可放行）
    app = await _appRow(dbSession, PROC_APP)
    publish = await client.post(
        f"{BASE}/{PROC_APP}/versions/{v1.json()['versionNo']}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert publish.status_code in (409, 422), publish.text
    assert (await _appRow(dbSession, PROC_APP)).active_version_id is None


# ---------------------------------------------------------------------------
# C03：灰度命中 / 普通用户稳定版 / 撤灰只走稳定版
# ---------------------------------------------------------------------------


async def test_c03_grayAudience_hitsCandidate_normalHitsStable_withdrawOnlyStable(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    # 候选只改 prompt 内容，并登记对应当前候选摘要的新报告行
    v2 = copy.deepcopy(world["procManifest"])
    v2["promptTemplates"]["items"][0]["content"] += "（灰度候选）"
    # 报告摘要须匹配候选内容：登记新的报告行
    from app.domain.ai_application_models import AiApplicationEvalReport
    from app.services.ai_application_manifest import candidateDigest

    newDigest = candidateDigest(v2)
    dbSession.add(
        AiApplicationEvalReport(
            report_id="EVAL-P108-PROC-V2",
            candidate_digest=newDigest,
            status="RECORDED",
            sample_count=10,
            approved_count=0,
            note="灰度候选夹具",
            created_by="p108-admin",
        )
    )
    await dbSession.commit()
    v2["evaluationReports"]["items"][0]["reportId"] = "EVAL-P108-PROC-V2"
    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": v2, "changeReason": "灰度候选"},
    )
    assert created.status_code == 201, created.text
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text

    app = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)
    gray = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/gray",
        headers=ADMIN_HEADERS,
        json={"audience": {"userIds": ["p108-proc"]}, "expectedRevision": app.json()["revision"]},
    )
    assert gray.status_code == 200, gray.text
    assert gray.json()["grayVersionNo"] == versionNo

    grayResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert grayResolve.status_code == 200, grayResolve.text
    assert grayResolve.json()["hitType"] == "GRAY"
    assert grayResolve.json()["versionNo"] == versionNo

    stableResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers={"X-User-Id": "p108-proc-ab"})
    assert stableResolve.status_code == 200, stableResolve.text
    assert stableResolve.json()["hitType"] == "STABLE"
    assert stableResolve.json()["versionNo"] == 1

    hits = (
        await dbSession.execute(
            select(func.count()).select_from(AiApplicationGrayHit)
        )
    ).scalar_one()
    assert int(hits) >= 1

    withdraw = await client.post(
        f"{BASE}/{PROC_APP}/gray/withdraw",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": gray.json()["revision"]},
    )
    assert withdraw.status_code == 200, withdraw.text
    assert withdraw.json()["grayVersionNo"] is None
    afterResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert afterResolve.status_code == 200, afterResolve.text
    assert afterResolve.json()["hitType"] == "STABLE"
    assert afterResolve.json()["versionNo"] == 1


# ---------------------------------------------------------------------------
# C04：同一修订并发发布仅一次成功、另一次冲突、无孤立活动版本
# ---------------------------------------------------------------------------


async def test_c04_concurrentPublish_sameRevision_onlyOneSucceeds_noOrphanVersion(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    baseRevision = detail["revision"]

    created = await client.post(
        f"{BASE}/{PROC_APP}/versions",
        headers=ADMIN_HEADERS,
        json={"manifest": world["procManifest"], "changeReason": "并发候选"},
    )
    versionNo = created.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.json()["valid"] is True, validated.text

    async def publish() -> tuple[int, dict]:
        resp = await client.post(
            f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
            headers=ADMIN_HEADERS,
            json={"expectedRevision": baseRevision},
        )
        return resp.status_code, resp.json()

    results = await asyncio.gather(publish(), publish())
    codes = sorted(code for code, _ in results)
    assert codes == [200, 409], results
    conflict = next(body for code, body in results if code == 409)
    assert conflict["details"]["code"] == "REVISION_CONFLICT"
    assert conflict["details"]["currentRevision"] == baseRevision + 1

    app = await _appRow(dbSession, PROC_APP)
    assert app.revision == baseRevision + 1
    versions = await _versionRows(dbSession, PROC_APP)
    active = await dbSession.get(AiApplicationVersion, app.active_version_id)
    assert active.version_no == versionNo
    assert active.status == "PUBLISHED"
    assert not [row for row in versions if row.status == "GRAY"]
    publishedRows = [row for row in versions if row.version_no == versionNo]
    assert len(publishedRows) == 1


# ---------------------------------------------------------------------------
# T03：管理面 DB 级 admin 校验（前端角色头无效）+ 差异 + 历史
# ---------------------------------------------------------------------------


async def test_t03_managementRequiresDbAdmin_frontendRolesIgnored_andHistoryDiff(
    client: AsyncClient, world
) -> None:
    spoof = {"X-User-Id": "p108-proc", "X-User-Roles": "admin", "X-User-Departments": "IT"}
    denied = await client.post(
        BASE,
        headers=spoof,
        json={"appKey": "spoof-app", "name": "伪造", "organizationScope": None},
    )
    assert denied.status_code == 403, denied.text

    await setupProcurementApp(client, world)
    diff = await client.get(
        f"{BASE}/{PROC_APP}/diff",
        headers=ADMIN_HEADERS,
        params={"fromVersionNo": 1, "toVersionNo": 1},
    )
    assert diff.status_code == 200, diff.text
    assert diff.json()["changes"] == []
    history = await client.get(f"{BASE}/{PROC_APP}/history", headers=ADMIN_HEADERS)
    assert history.status_code == 200, history.text
    actions = [row["action"] for row in history.json()]
    assert "created" in actions
    assert "grant_added" in actions
    assert "version_created" in actions
    assert "version_validated" in actions
    assert "published" in actions
    assert history.json()[0]["action"] == "published"


# ---------------------------------------------------------------------------
# C12：停用 / 退役后重开旧链接与重放发布请求；不启动新运行、不重复发布、审计可查
# ---------------------------------------------------------------------------


async def test_c12_disableRetire_oldLinksRejected_replayPublishNoDuplicate_audit(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await setupProcurementApp(client, world)
    sessionResp = await client.post(f"{BASE}/{PROC_APP}/sessions", headers=PROC_HEADERS)
    assert sessionResp.status_code == 201, sessionResp.text
    sessionId = sessionResp.json()["sessionId"]
    query = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_HEADERS,
        json={"question": "哪些订单逾期？", "sessionId": sessionId},
    )
    assert query.status_code == 200, query.text
    runId = query.json()["runId"]

    detail = (await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)).json()
    rev = detail["revision"]
    disabled = await client.post(
        f"{BASE}/{PROC_APP}/disable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": rev, "reason": "维护停用"},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "DISABLED"
    rev = disabled.json()["revision"]

    # 停用后：新运行/旧会话/运行读取/恢复全部拒绝
    resolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert resolve.status_code == 409, resolve.text
    assert resolve.json()["details"]["code"] == "APP_DISABLED"
    newQuery = await client.post(
        f"{BASE}/{PROC_APP}/query", headers=PROC_HEADERS, json={"question": "再问一次"}
    )
    assert newQuery.status_code == 409, newQuery.text
    for path, method in (
        (f"{BASE}/{PROC_APP}/sessions/{sessionId}", "GET"),
        (f"{BASE}/{PROC_APP}/sessions/{sessionId}/resume", "POST"),
        (f"{BASE}/{PROC_APP}/runs/{runId}", "GET"),
        (f"{BASE}/{PROC_APP}/runs/{runId}/resume", "POST"),
    ):
        resp = await client.request(method, path, headers=PROC_HEADERS)
        assert resp.status_code == 409, (path, resp.status_code, resp.text)
        assert resp.json()["details"]["code"] == "APP_DISABLED"

    versionCountBefore = len(await _versionRows(dbSession, PROC_APP))
    replayPublish = await client.post(
        f"{BASE}/{PROC_APP}/versions/1/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": rev - 1},
    )
    assert replayPublish.status_code == 409, replayPublish.text
    assert len(await _versionRows(dbSession, PROC_APP)) == versionCountBefore

    enabled = await client.post(
        f"{BASE}/{PROC_APP}/enable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": rev},
    )
    assert enabled.status_code == 200, enabled.text
    rev = enabled.json()["revision"]
    okResolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert okResolve.status_code == 200, okResolve.text

    retired = await client.post(
        f"{BASE}/{PROC_APP}/retire",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": rev, "reason": "下线"},
    )
    assert retired.status_code == 200, retired.text
    assert retired.json()["status"] == "RETIRED"

    # 退役后重开旧链接/重放发布请求：拒绝且无重复版本
    reopen = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert reopen.status_code == 409, reopen.text
    assert reopen.json()["details"]["code"] == "APP_RETIRED"
    oldRun = await client.post(f"{BASE}/{PROC_APP}/runs/{runId}/resume", headers=PROC_HEADERS)
    assert oldRun.status_code == 409, oldRun.text
    assert oldRun.json()["details"]["code"] == "APP_RETIRED"
    replayRetire = await client.post(
        f"{BASE}/{PROC_APP}/retire",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": retired.json()["revision"] - 1, "reason": "重放"},
    )
    assert replayRetire.status_code == 409, replayRetire.text
    assert len(await _versionRows(dbSession, PROC_APP)) == versionCountBefore

    history = await client.get(f"{BASE}/{PROC_APP}/history", headers=ADMIN_HEADERS)
    actions = [row["action"] for row in history.json()]
    assert "disabled" in actions and "enabled" in actions and "retired" in actions
