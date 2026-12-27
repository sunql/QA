"""APP-01 · V1.5.1 A 线 · 低代码应用设计器集成测试（发布 / 权限 / 回退侧）。

真实 PostgreSQL + 完整 API 链路（AsyncClient + ASGITransport）+ 真实数据库对象。

覆盖：
- C05 双管理员同修订并发发布（只成功一次，冲突方收到刷新提示）
- C06 用现有资源配置第三个隔离只读样例（试运行 / 停用 / 恢复；无规则分支）
- C07 权限不足（拒绝，不扩权）
- C08 关闭向导入口（保留原管理页和已存草稿）
- C09 两名维护者基于同一修订号发布不同配置（只允许一次生效，无重复发布记录）

配置侧场景见 ``test_v15_app_01_designer.py``。
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import AiApplicationVersion
from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_CODE
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    PROC_APP,
    PROC_HEADERS,
    ROLE_PROC,
    ROLE_PROD,
    addGrantViaApi,
    createAppViaApi,
    seedIdentityWorld,
)
from app.tests.integration._v15_app01_support import (
    ADMIN2_HEADERS,
    ADMIN_HEADERS,
    BASE,
    DESIGNER,
    ISO2_APP,
    ISO_APP,
    NONE_HEADERS,
    RULE_BASE,
    appRow,
    procSelections,
    prodSelections,
    publishAuditCount,
    publishedCount,
    publishRealProcurementRule,
    ruleSelections,
    seedSecondAdmin,
    versionRows,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    monkeypatch.setenv("ENABLE_AI_APP_DESIGNER", "true")
    getSettings.cache_clear()
    async for ac in _pg_support.pgApiClient():
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def world(client: AsyncClient, dbSession: AsyncSession):
    return await seedIdentityWorld(dbSession)


async def _saveDraft(
    client: AsyncClient, appKey: str, selections: dict
) -> int:
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": appKey, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    versionNo = saved.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    return versionNo


# ---------------------------------------------------------------------------
# C05：双管理员同修订并发发布 ⇒ 只成功一次，冲突方收到刷新提示
# ---------------------------------------------------------------------------


async def test_c05_concurrent_publish_only_one_succeeds(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await seedSecondAdmin(dbSession)
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    versionNo = await _saveDraft(client, PROC_APP, procSelections(world))

    app = await appRow(dbSession, PROC_APP)
    revision = app.revision

    first, second = await asyncio.gather(
        client.post(
            f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
            headers=ADMIN_HEADERS,
            json={"expectedRevision": revision},
        ),
        client.post(
            f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
            headers=ADMIN2_HEADERS,
            json={"expectedRevision": revision},
        ),
    )
    codes = sorted([first.status_code, second.status_code])
    assert codes == [200, 409], (first.text, second.text)

    conflict = first if first.status_code == 409 else second
    assert conflict.json()["details"]["code"] == "REVISION_CONFLICT"
    assert conflict.json()["details"]["currentRevision"] == revision + 1

    assert await publishedCount(dbSession, PROC_APP) == 1
    assert await publishAuditCount(client, PROC_APP) == 1
    after = await appRow(dbSession, PROC_APP)
    assert after.revision == revision + 1


# ---------------------------------------------------------------------------
# C06：第三个隔离只读样例（用现有资源）⇒ 试运行 / 停用 / 恢复
# ---------------------------------------------------------------------------


async def test_c06_third_isolated_readonly_sample_runs_disables_restores(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await createAppViaApi(
        client, appKey=ISO_APP, name="APP-01 隔离只读样例", organizationScope=None
    )
    await addGrantViaApi(client, ISO_APP, "ROLE", ROLE_PROC)
    selections = procSelections(world)
    selections["promptTemplateId"] = "app01-iso"
    versionNo = await _saveDraft(client, ISO_APP, selections)
    app = await appRow(dbSession, ISO_APP)
    published = await client.post(
        f"{BASE}/{ISO_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 200, published.text

    # 试运行（运行面只读查询；A 组织口径 ⇒ D1/D2/D4/D6）
    run = await client.post(
        f"{BASE}/{ISO_APP}/query",
        headers={"X-User-Id": "p108-proc"},
        json={"question": "A 组织当前逾期未交行", "filters": {"organizationCodes": ["A"]}},
    )
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["status"] == "SUCCEEDED", body
    result = body["result"]
    assert result["kind"] == "OVERDUE_OPEN_LINES"
    assert result["status"] != "ERROR"
    assert result["overdueQty"] == 60, result

    # 停用
    app = await appRow(dbSession, ISO_APP)
    disabled = await client.post(
        f"{BASE}/{ISO_APP}/disable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision, "reason": "APP-01 停用演练"},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["status"] == "DISABLED"

    # 恢复
    app = await appRow(dbSession, ISO_APP)
    enabled = await client.post(
        f"{BASE}/{ISO_APP}/enable",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["status"] == "ACTIVE"


async def test_c06_production_sample_without_rules_is_readonly(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """无规则分支：生产比例口径样例（规则选择器未就绪 ⇒ 不引用规则）。"""
    await createAppViaApi(
        client, appKey=ISO2_APP, name="APP-01 生产比例样例", organizationScope="PLANT"
    )
    await addGrantViaApi(client, ISO2_APP, "ROLE", ROLE_PROD)
    versionNo = await _saveDraft(client, ISO2_APP, prodSelections(world))
    app = await appRow(dbSession, ISO2_APP)
    published = await client.post(
        f"{BASE}/{ISO2_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 200, published.text

    run = await client.post(
        f"{BASE}/{ISO2_APP}/query",
        headers={"X-User-Id": "p108-prod"},
        json={
            "question": "本期计划达成率",
            "parameters": {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"},
        },
    )
    assert run.status_code == 200, run.text
    result = run.json()["result"]
    assert result["kind"] == "RATIO_AGGREGATE"
    assert result["value"] == 73.33, result


# ---------------------------------------------------------------------------
# C07：权限不足 ⇒ 拒绝，不扩权
# ---------------------------------------------------------------------------


async def test_c07_designer_rejects_non_admin(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    catalog = await client.get(f"{DESIGNER}/catalog", headers=NONE_HEADERS)
    assert catalog.status_code == 403, catalog.text

    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=NONE_HEADERS,
        json={"appKey": PROC_APP, "selections": procSelections(world)},
    )
    assert preview.status_code == 403, preview.text

    draft = await client.post(
        f"{DESIGNER}/drafts",
        headers=NONE_HEADERS,
        json={"appKey": PROC_APP, "selections": procSelections(world)},
    )
    assert draft.status_code == 403, draft.text
    assert await versionRows(dbSession, PROC_APP) == []


# ---------------------------------------------------------------------------
# C08：关闭向导入口 ⇒ 原管理页与已存草稿保留
# ---------------------------------------------------------------------------


async def test_c08_disabling_designer_keeps_management_page_and_drafts(
    client: AsyncClient,
    dbSession: AsyncSession,
    world,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": procSelections(world)},
    )
    assert saved.status_code == 201, saved.text

    # 关闭向导入口
    monkeypatch.setenv("ENABLE_AI_APP_DESIGNER", "false")
    getSettings.cache_clear()

    catalog = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert catalog.status_code == 404, catalog.text
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": procSelections(world)},
    )
    assert preview.status_code == 404, preview.text

    # 原管理页仍可用
    listed = await client.get(f"{BASE}", headers=ADMIN_HEADERS)
    assert listed.status_code == 200, listed.text
    detail = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN_HEADERS)
    assert detail.status_code == 200, detail.text
    # 已存草稿仍在
    rows = await versionRows(dbSession, PROC_APP)
    assert len(rows) == 1
    assert rows[0].status == "DRAFT"


# ---------------------------------------------------------------------------
# C09：两名维护者基于同一修订号发布不同配置 ⇒ 只允许一次生效
# ---------------------------------------------------------------------------


async def test_c09_same_revision_two_maintainers_only_one_takes_effect(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    await seedSecondAdmin(dbSession)
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    app = await appRow(dbSession, PROC_APP)
    revision = app.revision

    # 两名维护者基于同一修订号产出**不同配置**
    configA = procSelections(world)
    configA["promptTemplateId"] = "app01-a"
    configB = procSelections(world)
    configB["promptTemplateId"] = "app01-b"

    draftA = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": configA},
    )
    draftB = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN2_HEADERS,
        json={"appKey": PROC_APP, "selections": configB},
    )
    assert draftA.status_code == 201, draftA.text
    assert draftB.status_code == 201, draftB.text
    versionA = draftA.json()["versionNo"]
    versionB = draftB.json()["versionNo"]
    assert versionA != versionB

    for versionNo in (versionA, versionB):
        validated = await client.post(
            f"{BASE}/{PROC_APP}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
        )
        assert validated.json()["valid"] is True, validated.json()

    first, second = await asyncio.gather(
        client.post(
            f"{BASE}/{PROC_APP}/versions/{versionA}/publish",
            headers=ADMIN_HEADERS,
            json={"expectedRevision": revision},
        ),
        client.post(
            f"{BASE}/{PROC_APP}/versions/{versionB}/publish",
            headers=ADMIN2_HEADERS,
            json={"expectedRevision": revision},
        ),
    )
    codes = sorted([first.status_code, second.status_code])
    assert codes == [200, 409], (first.text, second.text)

    # 只允许一次生效：仅一个版本 PUBLISHED，冲突方可重载且无重复发布记录
    assert await publishedCount(dbSession, PROC_APP) == 1
    assert await publishAuditCount(client, PROC_APP) == 1
    after = await appRow(dbSession, PROC_APP)
    winner = versionA if first.status_code == 200 else versionB
    active = (
        await dbSession.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == after.id,
                AiApplicationVersion.id == after.active_version_id,
            )
        )
    ).scalars().one()
    assert active.version_no == winner

    # 冲突方可重载（拿到最新修订号）
    reloaded = await client.get(f"{BASE}/{PROC_APP}", headers=ADMIN2_HEADERS)
    assert reloaded.status_code == 200, reloaded.text
    assert reloaded.json()["revision"] == after.revision


# ---------------------------------------------------------------------------
# Δ（V1.5.2 A4）· 退役 / 过期规则 ⇒ 旧审批不得直接发布
# ---------------------------------------------------------------------------


async def _retireProcurementRule(client: AsyncClient) -> dict:
    """下线当前已发布规则（B 线真实链路）。"""
    resp = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def _publishVersion(
    client: AsyncClient,
    dbSession: AsyncSession,
    appKey: str,
    versionNo: int,
    *,
    headers: dict | None = None,
):
    """按**期望修订号**发布一个版本（返回响应，不做状态码断言）。"""
    app = await appRow(dbSession, appKey)
    return await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/publish",
        headers=headers or ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )


async def _preview(client: AsyncClient, appKey: str, selections: dict):
    """设计器预检（不写库）；返回响应，不做状态码断言。"""
    return await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": appKey, "selections": selections},
    )


async def _saveValidatedDraft(client: AsyncClient, appKey: str, selections: dict) -> int:
    """存一份草稿并**校验通过** ⇒ 返回版本号。"""
    saved = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": appKey, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    versionNo = saved.json()["versionNo"]
    validated = await client.post(
        f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=ADMIN_HEADERS
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["valid"] is True, validated.json()
    return versionNo


async def _catalogRule(client: AsyncClient, code: str, version: int) -> dict:
    """目录里的某条规则项。"""
    resp = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    return next(
        row
        for row in resp.json()["rules"]
        if row["code"] == code and row["version"] == version
    )


async def test_delta_retired_rule_blocks_publish_of_validated_draft(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """规则**退役**后，此前已校验通过的草稿**不得**直接发布（须改选当前已发布版）。

    步骤：真实发布规则 → 选规则存草稿并校验通过 → 下线规则 → 发布被拦下。
    """
    await seedSecondAdmin(dbSession)
    rule = await publishRealProcurementRule(client)
    assert rule["status"] == "PUBLISHED"

    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    selections = ruleSelections(world)
    versionNo = await _saveValidatedDraft(client, PROC_APP, selections)

    # 规则下线（退役）
    retired = await _retireProcurementRule(client)
    assert retired["status"] == "ARCHIVED", retired

    # 发布 ⇒ 422（规则已退役 ⇒ 旧审批不得直接发布）
    published = await _publishVersion(client, dbSession, PROC_APP, versionNo)
    assert published.status_code == 422, published.text
    reasons = {item["reason"] for item in published.json()["details"]["errors"]}
    assert "RULE_RETIRED" in reasons, published.json()
    assert await publishedCount(dbSession, PROC_APP) == 0

    # 预检同样定位到该失效项（不静默回退成「无规则」）
    preview = await _preview(client, PROC_APP, selections)
    assert preview.status_code == 422, preview.text
    errors = preview.json()["details"]["errors"]
    assert any(item["reason"] == "RULE_RETIRED" for item in errors), errors
    assert any(item["field"].startswith("rules") for item in errors), errors

    # 目录里该规则标成「已退役 / 不可选」所需的状态标记
    item = await _catalogRule(client, PROCUREMENT_RULE_CODE, 1)
    assert item["status"] == "ARCHIVED"
    assert item["retired"] is True

    # 权限边界：非管理员在**收紧后的**路径上一律 403（不得看到目录、不得发布）
    deniedCatalog = await client.get(f"{DESIGNER}/catalog", headers=NONE_HEADERS)
    assert deniedCatalog.status_code == 403, deniedCatalog.text
    deniedPublish = await _publishVersion(
        client, dbSession, PROC_APP, versionNo, headers=NONE_HEADERS
    )
    assert deniedPublish.status_code == 403, deniedPublish.text
    assert await publishedCount(dbSession, PROC_APP) == 0


async def test_delta_expired_rule_is_flagged_and_blocked(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """规则**已过有效期** ⇒ 目录标「已过期」，且预检 / 发布都拦下。"""
    await seedSecondAdmin(dbSession)
    today = date.today()
    rule = await publishRealProcurementRule(
        client,
        effectiveFrom=today - timedelta(days=30),
        effectiveTo=today - timedelta(days=10),
    )
    assert rule["status"] == "PUBLISHED"
    assert rule["effectiveTo"] == str(today - timedelta(days=10)), rule

    catalog = await client.get(f"{DESIGNER}/catalog", headers=ADMIN_HEADERS)
    assert catalog.status_code == 200, catalog.text
    item = next(
        row
        for row in catalog.json()["rules"]
        if row["code"] == PROCUREMENT_RULE_CODE and row["version"] == 1
    )
    assert item["expired"] is True, item
    assert item["retired"] is False, item

    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    preview = await client.post(
        f"{DESIGNER}/preview",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": ruleSelections(world)},
    )
    assert preview.status_code == 422, preview.text
    errors = preview.json()["details"]["errors"]
    assert any(item["reason"] == "RULE_EXPIRED" for item in errors), errors


async def test_delta_retired_rule_makes_published_app_unavailable_at_runtime(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """规则退役 ⇒ **已发布**的应用在运行面也不可用（撤权立即生效，不静默按无规则继续跑）。

    与既有「工具停用 ⇒ 应用资源不可用」同一档（``VERSION_RESOURCES_UNAVAILABLE``）
    ⇒ 行为一致，且**不把未知状态当作成功**。
    """
    await seedSecondAdmin(dbSession)
    await publishRealProcurementRule(client)
    await createAppViaApi(
        client, appKey=PROC_APP, name="采购只读问答", organizationScope=None
    )
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    versionNo = await _saveDraft(client, PROC_APP, ruleSelections(world))
    app = await appRow(dbSession, PROC_APP)
    published = await client.post(
        f"{BASE}/{PROC_APP}/versions/{versionNo}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": app.revision},
    )
    assert published.status_code == 200, published.text

    ok = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert ok.status_code == 200, ok.text

    retired = await client.post(
        f"{RULE_BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN_HEADERS
    )
    assert retired.status_code == 200, retired.text

    resolve = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert resolve.status_code == 409, resolve.text
    details = resolve.json()["details"]
    assert details["code"] == "VERSION_RESOURCES_UNAVAILABLE", details
    assert "RULE_RETIRED" in {item["reason"] for item in details["errors"]}, details


async def _newAppWithOwnerScope(client: AsyncClient, appKey: str) -> None:
    """① 新建应用（负责人 + 组织范围）。"""
    await createAppViaApi(
        client,
        appKey=appKey,
        name="采购只读问答",
        organizationScope="A",
        owner="p108-proc",
    )


def _pendingModelIssues(preview: dict) -> list:
    """预检结果里的「待维护」问题（还没填 ⇒ 不阻断向导推进）。"""
    return [
        item
        for item in preview["validation"]["errors"]
        if item["severity"] == "INCOMPLETE"
    ]


async def test_delta_t05_walkthrough_new_app_with_rule_then_rule_retired(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    """T05 走查（**完整 API 链路**级）：新建 → 负责人与范围 → 暂缺模型点下一步 →
    补齐资源 + 选规则 → 试运行 → 发布 → **停用规则重试**。

    ⚠️ 浏览器真机走查**待验**（本包不部署、不触碰生产）⇒ 这里用同一条 API 链路
    复现任务书 §3 的操作顺序，作为可复跑的命令级证据。
    """
    await seedSecondAdmin(dbSession)
    await publishRealProcurementRule(client)

    # ① 新建应用（负责人 + 组织范围）
    await _newAppWithOwnerScope(client, PROC_APP)
    app = await appRow(dbSession, PROC_APP)
    assert app.owner == "p108-proc"
    assert app.organization_scope == "A"

    # ② 暂缺模型点下一步 ⇒ **不炸**（是「待维护」，不是硬错误）
    draft = procSelections(world)
    draft.pop("modelConfigId")
    draft["step"] = "MODEL_PROMPT"
    preview = await _preview(client, PROC_APP, draft)
    assert preview.status_code == 200, preview.text
    pending = _pendingModelIssues(preview.json())
    assert any(item["field"] == "modelConfigs.modelConfigId" for item in pending), pending

    # ③ 补齐资源 + 选规则 ⇒ 校验通过 → 发布 → 试运行（resolve）
    full = ruleSelections(world)
    versionNo = await _saveValidatedDraft(client, PROC_APP, full)
    await addGrantViaApi(client, PROC_APP, "ROLE", ROLE_PROC)
    published = await _publishVersion(client, dbSession, PROC_APP, versionNo)
    assert published.status_code == 200, published.text
    resolved = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert resolved.status_code == 200, resolved.text

    # ④ 停用规则 ⇒ 重试（重新保存仍引用该规则的草稿）被拦（422），运行面同步不可用
    retired = await _retireProcurementRule(client)
    assert retired["status"] == "ARCHIVED", retired
    retry = await client.post(
        f"{DESIGNER}/drafts",
        headers=ADMIN_HEADERS,
        json={"appKey": PROC_APP, "selections": full},
    )
    assert retry.status_code == 422, retry.text
    assert "RULE_RETIRED" in {
        item["reason"] for item in retry.json()["details"]["errors"]
    }, retry.text
    blocked = await client.get(f"{BASE}/{PROC_APP}/resolve", headers=PROC_HEADERS)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["details"]["code"] == "VERSION_RESOURCES_UNAVAILABLE"
