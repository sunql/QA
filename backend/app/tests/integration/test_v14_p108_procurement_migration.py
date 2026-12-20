"""P1-08 T05 采购迁移集成测试：导出只读清单 / 预览 / 幂等导入 / 写工具屏蔽。

真实 PostgreSQL + 完整 API 链路 + 真实数据库对象。
"""

from __future__ import annotations

import copy

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationVersion,
)
from app.services.ai_application_runtime import clearApplicationResultCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    ADMIN_HEADERS,
    BASE,
    ROLE_PROC,
    seedIdentityWorld,
    seedLegacyProcurementConfig,
)

pytestmark = pytest.mark.asyncio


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
    seeded = await seedIdentityWorld(dbSession)
    await seedLegacyProcurementConfig(dbSession)
    return seeded


async def test_t05_export_readOnlyManifest_blocksWriteTools_andPreview(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    appsBefore = (await dbSession.execute(select(func.count()).select_from(AiApplication))).scalar_one()
    resp = await client.post(f"{BASE}/procurement-migration/export", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    preview = body["preview"]
    readTools = {item["name"]: item["version"] for item in preview["readOnlyTools"]}
    assert readTools == {"pending_delivery_query": 1}
    blocked = {item["name"]: item["reason"] for item in preview["blockedTools"]}
    assert blocked.get("procurement_chase_create") == "WRITE_CATEGORY"
    assert set(preview["blockedCategories"]) == {"RFQ", "CHASE", "APPROVAL", "SEND", "WRITE"}
    assert "actions" not in {s for s in preview["emptySections"]}  # actions 不在此列表
    for section in ("objects", "metrics", "knowledgeSnapshots", "modelConfigs", "evaluationReports"):
        assert section in preview["emptySections"]
    manifest = body["manifest"]
    assert manifest["actions"]["items"] == []
    assert manifest["actions"]["emptyReason"]
    assert manifest["tools"]["items"] == [{"name": "pending_delivery_query", "version": 1}]
    assert manifest["rolePolicy"]["allowedRoles"] == [ROLE_PROC]
    assert manifest["promptTemplates"]["items"][0]["version"] == 2
    assert "旧配置指令" in manifest["promptTemplates"]["items"][0]["content"]
    assert preview["legacyCounts"]["agents"] == 1
    assert preview["legacyCounts"]["profiles"] == 1
    assert preview["legacyCounts"]["scenarios"] == 1

    appsAfter = (await dbSession.execute(select(func.count()).select_from(AiApplication))).scalar_one()
    assert appsAfter == appsBefore

    pv = await client.post(
        f"{BASE}/procurement-migration/preview",
        headers=ADMIN_HEADERS,
        json={"manifest": manifest},
    )
    assert pv.status_code == 200, pv.text
    previewBody = pv.json()
    assert previewBody["validation"]["valid"] is True, previewBody
    assert previewBody["manifestDigest"] == body["manifestDigest"]
    # 预览无写入
    appsAfterPreview = (
        await dbSession.execute(select(func.count()).select_from(AiApplication))
    ).scalar_one()
    assert appsAfterPreview == appsBefore


async def test_t05_import_isIdempotent_noDuplicateVersion(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    exported = await client.post(f"{BASE}/procurement-migration/export", headers=ADMIN_HEADERS)
    manifest = exported.json()["manifest"]

    first = await client.post(
        f"{BASE}/procurement-migration/import",
        headers=ADMIN_HEADERS,
        json={
            "appKey": "procurement-readonly",
            "name": "采购只读问答",
            "manifest": manifest,
            "changeReason": "旧配置导入",
        },
    )
    assert first.status_code == 201, first.text
    firstBody = first.json()
    assert firstBody["created"] is True
    assert firstBody["versionNo"] == 1
    assert firstBody["status"] == "VALIDATED"
    assert firstBody["validation"]["valid"] is True

    second = await client.post(
        f"{BASE}/procurement-migration/import",
        headers=ADMIN_HEADERS,
        json={
            "appKey": "procurement-readonly",
            "name": "采购只读问答",
            "manifest": manifest,
            "changeReason": "重复导入",
        },
    )
    assert second.status_code == 201, second.text
    secondBody = second.json()
    assert secondBody["created"] is False
    assert secondBody["versionNo"] == 1
    assert secondBody["manifestDigest"] == firstBody["manifestDigest"]

    apps = (
        await dbSession.execute(
            select(AiApplication).where(AiApplication.app_key == "procurement-readonly")
        )
    ).scalars().all()
    assert len(apps) == 1
    versions = (
        await dbSession.execute(
            select(AiApplicationVersion).where(
                AiApplicationVersion.application_id == apps[0].id
            )
        )
    ).scalars().all()
    assert len(versions) == 1

    # 预览差异（相对当前 active 无 active 时不显示 diff；导入另一个含变更的清单）
    changed = copy.deepcopy(manifest)
    changed["promptTemplates"]["items"][0]["content"] += "（修订）"
    preview = await client.post(
        f"{BASE}/procurement-migration/preview",
        headers=ADMIN_HEADERS,
        json={"manifest": changed, "appKey": "procurement-readonly"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["manifestDigest"] != firstBody["manifestDigest"]
    assert preview.json()["validation"]["valid"] is True


async def test_t05_writeToolInManifest_isBlockedWithFieldPath_notPublished(
    client: AsyncClient, dbSession: AsyncSession, world
) -> None:
    exported = await client.post(f"{BASE}/procurement-migration/export", headers=ADMIN_HEADERS)
    manifest = copy.deepcopy(exported.json()["manifest"])
    manifest["tools"]["items"].append({"name": "procurement_chase_create", "version": 1})

    preview = await client.post(
        f"{BASE}/procurement-migration/preview",
        headers=ADMIN_HEADERS,
        json={"manifest": manifest, "appKey": "procurement-bad"},
    )
    assert preview.status_code == 200, preview.text
    pbody = preview.json()
    assert pbody["validation"]["valid"] is False
    reasons = {(e["field"], e["reason"]) for e in pbody["validation"]["errors"]}
    assert any(reason in ("TOOL_WRITE_CATEGORY", "TOOL_NOT_READONLY") for _, reason in reasons)
    assert pbody["blockedTools"], pbody

    imported = await client.post(
        f"{BASE}/procurement-migration/import",
        headers=ADMIN_HEADERS,
        json={"appKey": "procurement-bad", "name": "非法写工具清单", "manifest": manifest},
    )
    assert imported.status_code == 201, imported.text
    ibody = imported.json()
    assert ibody["status"] == "DRAFT"
    assert ibody["validation"]["valid"] is False
    publish = await client.post(
        f"{BASE}/procurement-bad/versions/{ibody['versionNo']}/publish",
        headers=ADMIN_HEADERS,
        json={"expectedRevision": 1},
    )
    assert publish.status_code in (409, 422), publish.text
    app = (
        await dbSession.execute(select(AiApplication).where(AiApplication.app_key == "procurement-bad"))
    ).scalars().one()
    assert app.active_version_id is None
