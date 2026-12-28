"""NAV-07 存量迁移与回滚演练集成测试（真实 PostgreSQL + 完整链路）。

覆盖：dry-run 零写入 / apply / 二次 apply 幂等 / verify / 故障注入 /
rollback→verify / 未知定制 / 缺灰度项与开关差异 / 祖先隐藏 / 并发编辑 /
旧客户端撤权 / 缺失旧投影禁止切换 / 新装 seed 与可选灰度 seed 目标组。
"""

from __future__ import annotations

import json
import os

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.infrastructure import database as dbModule
from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.models.rbac import PermissionGrant
from app.models.system_config import SystemConfig
from app.services import nav_metadata
from app.services.nav_metadata import loadNavConfig
from app.tests._nav_migration_fixture import (
    addLegacyUser,
    cleanMenuDomain,
    favoritePairs,
    grantPairs,
    menuRows,
    relaxMenuConstraints,
    restoreMenuConstraints,
    seedLegacyTree,
)
from scripts.migrate_menu_centers_v1 import (
    applyMigration,
    dryRunMigration,
    missingLegacyProjectionCodes,
    rollbackMigration,
    verifyMigration,
)

pytestmark = pytest.mark.integration

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}


def _url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"]


def _factory():
    return dbModule.getSessionFactory()


def _targetParent(code: str) -> str:
    leaf = loadNavConfig().leaves[code]
    return next(p.group_code for p in leaf.presentations if p.canonical)


async def _menuSnapshot(session: AsyncSession) -> dict:
    rows = sorted(
        (
            {
                "id": r.id, "code": r.code, "parent_id": r.parent_id,
                "label_key": r.label_key, "icon_code": r.icon_code,
                "sort_order": r.sort_order, "path": r.path, "visible": r.visible,
            }
            for r in await menuRows(session)
        ),
        key=lambda r: r["id"],
    )
    return {
        "rows": rows,
        "grants": await grantPairs(session),
        "favorites": await favoritePairs(session),
    }


async def _latestBatch(session: AsyncSession) -> dict | None:
    batchId = (
        await session.execute(
            select(SystemConfig.value).where(SystemConfig.key == "nav07.v1.latest")
        )
    ).scalar_one_or_none()
    if not batchId:
        return None
    raw = (
        await session.execute(
            select(SystemConfig.value).where(
                SystemConfig.key == f"nav07.v1.batch.{batchId}"
            )
        )
    ).scalar_one_or_none()
    return json.loads(raw) if raw else None


@pytest.fixture()
def enableNavCenters(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_NAV_CENTERS", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def test_dry_run_zero_writes_and_lists_plan(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    await addLegacyUser(
        dbSession, "dr-user", grants=("item.chat", "item.home"),
        favorites=("item.chat",),
    )
    before = await _menuSnapshot(dbSession)

    report = await dryRunMigration(_factory(), databaseUrl=_url())

    assert report.ok is True and report.conflicts == []
    assert report.changes["createCenters"] == 7
    assert report.changes["createGroups"] == 34
    assert report.changes["moves"] == 65
    assert report.fingerprints["preMenu"]
    assert await _menuSnapshot(dbSession) == before
    sysRows = (await dbSession.execute(select(SystemConfig))).scalars().all()
    assert sysRows == []


async def test_apply_reattaches_by_code_preserving_ids_and_references(
    dbSession: AsyncSession, client: object, enableNavCenters: None
) -> None:
    await seedLegacyTree(dbSession)
    await addLegacyUser(
        dbSession, "ap-user", grants=("item.chat", "item.home", "item.wikiConflicts"),
        favorites=("item.chat", "item.home"),
    )
    beforeRows = {r.code: r for r in await menuRows(dbSession)}
    beforeGrants = await grantPairs(dbSession)
    beforeFavorites = await favoritePairs(dbSession)
    hidden = {
        "item.wikiConflicts", "item.wikiSuggestions", "item.wikiCoverage",
        "item.procurementRfq", "item.procurementBindings",
        "item.procurementKnowledge", "item.changePassword",
    }

    report = await applyMigration(_factory(), databaseUrl=_url())
    assert report.ok is True and report.conflicts == []
    assert report.batchId
    assert report.counts["created"] == 41
    assert report.counts["menuRowsBefore"] == 77
    assert report.counts["menuRowsAfter"] == 118

    rows = {r.code: r for r in await menuRows(dbSession)}
    assert sum(1 for c in rows if c.startswith("center.")) == 7
    assert sum(1 for c in rows if c.startswith("group.")) == 34
    for code, old in beforeRows.items():
        row = rows[code]
        assert row.id == old.id, f"{code} id 变更"
        assert row.label_key == old.label_key
        assert row.path == old.path
        assert row.sort_order == old.sort_order
        assert row.visible == old.visible
        if old.path is not None:
            parentCode = rows[{
                r.id: r.code for r in rows.values()
            }[row.parent_id]].code
            assert parentCode == _targetParent(code)
        else:
            assert row.parent_id == old.parent_id
    assert sum(1 for c in hidden if not rows[c].visible) == len(hidden)
    # 隐藏项与授权/收藏引用全部保留
    assert await grantPairs(dbSession) == beforeGrants
    assert await favoritePairs(dbSession) == beforeFavorites
    assert {
        r.menu_code for r in (
            await dbSession.execute(select(PermissionGrant))
        ).scalars().all()
    } >= {"item.chat", "item.home", "item.wikiConflicts"}

    # 新接口七中心与 warnings（旧根保留 → OUTSIDE_CENTER 预期告警）
    resp = await client.get("/api/v1/menu-config/navigation", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["centers"]) == 7
    assert {w["reason"] for w in body["warnings"]} <= {"OUTSIDE_CENTER"}
    # 旧客户端接口仍为两层旧分区投影
    oldResp = await client.get("/api/v1/menu-config", headers=ADMIN_HEADERS)
    assert oldResp.status_code == 200, oldResp.text
    assert len(oldResp.json()["sections"]) == 12
    assert all(
        child["path"]
        for section in oldResp.json()["sections"]
        for child in section["children"]
    )


async def test_second_apply_is_idempotent_zero_net_change(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    first = await applyMigration(_factory(), databaseUrl=_url())
    assert first.ok and first.batchId
    rowsAfterFirst = await _menuSnapshot(dbSession)
    batchesBefore = (
        await dbSession.execute(
            select(SystemConfig.key).where(SystemConfig.key.like("nav07.v1.batch.%"))
        )
    ).scalars().all()

    second = await applyMigration(_factory(), databaseUrl=_url())

    assert second.ok is True
    assert second.counts["netChanges"] == 0
    assert second.batchId == first.batchId
    assert await _menuSnapshot(dbSession) == rowsAfterFirst
    batchesAfter = (
        await dbSession.execute(
            select(SystemConfig.key).where(SystemConfig.key.like("nav07.v1.batch.%"))
        )
    ).scalars().all()
    assert batchesAfter == batchesBefore


async def test_verify_after_apply_clean_and_per_user_snapshot(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    await addLegacyUser(
        dbSession, "vf-user", grants=("item.chat", "item.dataQuality", "item.wikiConflicts"),
        favorites=("item.dataQuality",),
    )
    applied = await applyMigration(_factory(), databaseUrl=_url())
    assert applied.ok

    report = await verifyMigration(_factory(), databaseUrl=_url())

    assert report.ok is True, json.dumps(report.differences, ensure_ascii=False)
    assert report.conflicts == []
    assert report.counts["state"] == "applied"
    for key in ("rowDiffs", "effectiveDiffs", "grantDiffs", "favoriteDiffs", "pathDiffs"):
        assert report.differences.get(key) == [], key


async def test_fault_injection_before_commit_leaves_zero_partial_state(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    before = await _menuSnapshot(dbSession)
    beforeRows = await menuRows(dbSession)

    with pytest.raises(RuntimeError, match="injected failure"):
        await applyMigration(
            _factory(), databaseUrl=_url(), failPoint="before_commit"
        )

    assert await _menuSnapshot(dbSession) == before
    assert len(await menuRows(dbSession)) == len(beforeRows)
    assert not any(c.startswith("center.") for c in await _codes(dbSession))
    assert (await dbSession.execute(select(SystemConfig))).scalars().all() == []


async def _codes(session: AsyncSession) -> list[str]:
    session.expire_all()
    return [r.code for r in await menuRows(session)]


async def test_rollback_restores_pre_snapshot_and_verify(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    await addLegacyUser(
        dbSession, "rb-user", grants=("item.chat",), favorites=("item.chat",)
    )
    before = await _menuSnapshot(dbSession)
    applied = await applyMigration(_factory(), databaseUrl=_url())
    assert applied.ok

    rolled = await rollbackMigration(_factory(), databaseUrl=_url())

    assert rolled.ok is True and rolled.conflicts == []
    assert rolled.counts["deletedCreatedRows"] == 41
    assert rolled.fingerprints["afterRollbackMenu"] == rolled.fingerprints["preMenu"]
    assert await _menuSnapshot(dbSession) == before
    assert not any(c.startswith("center.") for c in await _codes(dbSession))

    verify = await verifyMigration(_factory(), databaseUrl=_url())
    assert verify.ok is True, verify.conflicts
    assert verify.counts["state"] == "rolledBack"
    assert verify.differences["rowDiffs"] == []
    batch = await _latestBatch(dbSession)
    assert batch["state"] == "rolledBack"


async def test_unknown_custom_item_stops_write_without_partial_commit(
    dbSession: AsyncSession, client: object
) -> None:
    ids = await seedLegacyTree(dbSession)
    dbSession.add(
        MenuConfig(
            code="item.aiapplication", parent_id=ids["section.bizConfig"],
            label_key="应用设计器", icon_code="cluster", sort_order=390,
            path="/admin/ai-applications", visible=True,
        )
    )
    await dbSession.commit()
    before = await _menuSnapshot(dbSession)

    dry = await dryRunMigration(_factory(), databaseUrl=_url())
    assert dry.ok is False
    assert any(c["reason"] == "UNKNOWN_CUSTOM" and c["code"] == "item.aiapplication"
               for c in dry.conflicts)
    applied = await applyMigration(_factory(), databaseUrl=_url())

    assert applied.ok is False
    assert any(c["reason"] == "UNKNOWN_CUSTOM" for c in applied.conflicts)
    assert await _menuSnapshot(dbSession) == before
    assert (await dbSession.execute(select(SystemConfig))).scalars().all() == []


async def test_missing_optional_gray_leaves_migrate_cleanly(
    dbSession: AsyncSession, client: object
) -> None:
    """缺灰度项（DB 无 item.aiApplications / 编排两项）仍可迁移。"""
    await seedLegacyTree(dbSession, includeOptional=False)
    assert "item.aiApplications" not in await _codes(dbSession)

    report = await applyMigration(_factory(), databaseUrl=_url())

    assert report.ok is True and report.conflicts == []
    verify = await verifyMigration(_factory(), databaseUrl=_url())
    assert verify.ok is True


async def test_flag_switch_effects_are_reported_separately(
    dbSession: AsyncSession, client: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedLegacyTree(dbSession, includeOptional=True)
    await addLegacyUser(
        dbSession, "flag-user", grants=("item.aiApplications", "item.agentOrchestration")
    )
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "false")
    monkeypatch.setenv("ENABLE_AGENT_ORCHESTRATION", "false")
    getSettings.cache_clear()
    try:
        applied = await applyMigration(_factory(), databaseUrl=_url())
        assert applied.ok
        assert "item.aiApplications" in applied.changes["flagDisabledLeaves"]
        assert "item.agentOrchestration" in applied.changes["flagDisabledLeaves"]
        verifyOff = await verifyMigration(_factory(), databaseUrl=_url())
        assert verifyOff.ok is True
        assert not verifyOff.differences.get("switchDifferences")

        monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
        getSettings.cache_clear()
        verifySwitch = await verifyMigration(_factory(), databaseUrl=_url())
        assert verifySwitch.ok is True
        switchDiff = verifySwitch.differences.get("switchDifferences") or []
        assert switchDiff, "开启开关应单列预期变化"
        assert any("item.aiApplications" in d["added"] for d in switchDiff)
        assert verifySwitch.differences.get("grantDiffs") == []
    finally:
        monkeypatch.delenv("ENABLE_AI_APPLICATIONS", raising=False)
        monkeypatch.delenv("ENABLE_AGENT_ORCHESTRATION", raising=False)
        getSettings.cache_clear()


async def test_hidden_ancestor_items_keep_equivalent_hidden(
    dbSession: AsyncSession, client: object
) -> None:
    """旧 13 类：隐藏 section.analytics 下 4 项（含退役 3 + Feature 规则）等效隐藏。"""
    await seedLegacyTree(
        dbSession, includeAnalytics=True, analyticsVisible=False,
        includeRetired=True, retiredVisible=True,
        featureRulesUnderAnalytics=True, includeOptional=False,
    )
    await addLegacyUser(dbSession, "ha-user", grants=("item.chat", "item.adminFeatureRules"))
    from app.dependencies import CurrentUser
    from app.services.menu_visibility import loadMenuStructure, resolveMenuAccess

    structureBefore = await loadMenuStructure(dbSession)
    accessBefore = await resolveMenuAccess(
        dbSession,
        user=CurrentUser(userId="ha-user", roles=("user",), dbUserId=None),
        structure=structureBefore,
    )
    effectiveBefore = set(accessBefore.codes)
    assert "item.adminFeatureRules" not in effectiveBefore

    report = await applyMigration(_factory(), databaseUrl=_url())
    assert report.ok is True, report.conflicts
    assert any(w["reason"] == "HIDDEN_ANCESTOR_PRESERVED" for w in report.warnings)
    rows = {r.code: r for r in await menuRows(dbSession)}
    byId = {row.id: row.code for row in rows.values()}
    for code in (
        "item.supplier360", "item.supplierRisk", "item.reports", "item.adminFeatureRules"
    ):
        assert rows[code].visible is False
    assert byId[rows["item.adminFeatureRules"].parent_id] == _targetParent(
        "item.adminFeatureRules"
    )
    for code in ("item.supplier360", "item.supplierRisk", "item.reports"):
        assert byId[rows[code].parent_id] == "group.app.retired"

    verify = await verifyMigration(_factory(), databaseUrl=_url())
    assert verify.ok is True, verify.differences

    rolled = await rollbackMigration(_factory(), databaseUrl=_url())
    assert rolled.ok is True
    restored = {r.code: r for r in await menuRows(dbSession)}
    for code in (
        "item.supplier360", "item.supplierRisk", "item.reports", "item.adminFeatureRules"
    ):
        assert restored[code].visible is True
    assert restored["item.adminFeatureRules"].parent_id == restored["section.analytics"].id
    verifyRolled = await verifyMigration(_factory(), databaseUrl=_url())
    assert verifyRolled.ok is True


async def test_retired_visible_without_hidden_ancestor_stops_write(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(
        dbSession, includeAnalytics=True, analyticsVisible=True,
        includeRetired=True, retiredVisible=True,
    )
    report = await applyMigration(_factory(), databaseUrl=_url())
    assert report.ok is False
    assert any(c["reason"] == "RETIRED_VISIBLE" for c in report.conflicts)
    assert not any(c.startswith("center.") for c in await _codes(dbSession))


async def test_rollback_preserves_concurrent_edits_without_overwriting(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    applied = await applyMigration(_factory(), databaseUrl=_url())
    assert applied.ok
    rows = {r.code: r for r in await menuRows(dbSession)}

    # 并发：叶子被管理员挪到别的分组；创建的分组文案被改
    concurrentTarget = rows["group.ops.monitor"]
    rows["item.chat"].parent_id = concurrentTarget.id
    rows["group.qa.entry"].label_key = "管理员改过的分组"
    await dbSession.commit()

    rolled = await rollbackMigration(_factory(), databaseUrl=_url())

    assert rolled.ok is False
    conflicts = {(c["code"], c["field"]) for c in rolled.conflicts}
    assert ("item.chat", "parent_id") in conflicts
    assert ("group.qa.entry", "row") in conflicts
    after = {r.code: r for r in await menuRows(dbSession)}
    assert after["item.chat"].parent_id == concurrentTarget.id
    assert after["group.qa.entry"].label_key == "管理员改过的分组"
    # 其他叶子被正常回滚到旧分区
    assert after["item.documents"].parent_id == after["section.enterpriseWiki"].id

    verify = await verifyMigration(_factory(), databaseUrl=_url())
    assert verify.ok is True, verify.conflicts
    assert verify.differences["retainedConcurrentDiffs"]


async def test_old_client_revoke_grant_after_apply_not_restored(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    userId = await addLegacyUser(
        dbSession, "revoke-user", grants=("item.chat", "item.home"),
        favorites=("item.chat",),
    )
    applied = await applyMigration(_factory(), databaseUrl=_url())
    assert applied.ok
    headers = {"X-User-Id": "revoke-user"}

    async def _oldLeaves() -> set[str]:
        resp = await client.get("/api/v1/menu-config", headers=headers)
        assert resp.status_code == 200, resp.text
        return {
            child["code"]
            for section in resp.json()["sections"]
            for child in section["children"]
        }

    assert await _oldLeaves() == {"item.chat", "item.home"}
    grant = (
        await dbSession.execute(
            select(PermissionGrant).where(
                PermissionGrant.subject_type == "USER",
                PermissionGrant.subject_id == userId,
                PermissionGrant.menu_code == "item.home",
            )
        )
    ).scalar_one()
    await dbSession.delete(grant)
    await dbSession.commit()
    assert await _oldLeaves() == {"item.chat"}

    rolled = await rollbackMigration(_factory(), databaseUrl=_url())
    assert rolled.ok is True
    # 回滚不恢复已撤权的授权，旧接口仍只返回 item.chat
    assert await _oldLeaves() == {"item.chat"}
    verify = await verifyMigration(_factory(), databaseUrl=_url())
    assert verify.ok is True
    assert verify.differences.get("concurrentAuthorizationDiffs")


async def test_missing_legacy_projection_blocks_switch_and_apply(
    dbSession: AsyncSession, client: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seedLegacyTree(dbSession)
    assert missingLegacyProjectionCodes(["item.notInConfig"]) == ("item.notInConfig",)
    assert missingLegacyProjectionCodes(["item.chat"]) == ()

    monkeypatch.setattr(
        nav_metadata, "missingLegacyProjectionCodes", lambda _codes: ("item.chat",)
    )
    before = await _menuSnapshot(dbSession)
    dry = await dryRunMigration(_factory(), databaseUrl=_url())
    applied = await applyMigration(_factory(), databaseUrl=_url())

    assert dry.ok is False and applied.ok is False
    assert any(c["reason"] == "MISSING_LEGACY_PROJECTION" for c in applied.conflicts)
    assert await _menuSnapshot(dbSession) == before


async def test_structural_duplicate_and_dangling_reference_conflicts(
    dbSession: AsyncSession, client: object
) -> None:
    await seedLegacyTree(dbSession)
    await relaxMenuConstraints(dbSession)
    try:
        ids = {r.code: r.id for r in await menuRows(dbSession)}
        dbSession.add(
            MenuConfig(
                code="item.chat", parent_id=ids["section.aiAgent"],
                label_key="dup", sort_order=1, path="/chat-dup", visible=True,
            )
        )
        dbSession.add(
            UserMenuFavorite(user_id="ghost", menu_code="item.ghostFavorite")
        )
        await dbSession.commit()
        report = await dryRunMigration(_factory(), databaseUrl=_url())
        reasons = {c["reason"] for c in report.conflicts}
        assert "STRUCTURE_DUPLICATE_CODE" in reasons
        assert "FAVORITE_DANGLING" in reasons
        applied = await applyMigration(_factory(), databaseUrl=_url())
        assert applied.ok is False
        assert not any(c.startswith("center.") for c in await _codes(dbSession))
    finally:
        await restoreMenuConstraints(dbSession)


async def test_new_install_seed_and_optional_seeds_target_groups(
    dbSession: AsyncSession, client: object
) -> None:
    from scripts.seed_agent_orchestration_menu import seed_agent_orchestration_menu
    from scripts.seed_ai_applications_menu import seed_ai_applications_menu
    from scripts.seed_menu_config import seed_menu_config

    await cleanMenuDomain(dbSession)
    factory = _factory()
    total = await seed_menu_config(factory)
    assert total == 106
    rows = {r.code: r for r in await menuRows(dbSession)}
    assert len([c for c in rows if c.startswith("center.")]) == 7
    assert len([c for c in rows if c.startswith("group.")]) == 34
    assert await seed_ai_applications_menu(factory) == 1
    assert await seed_agent_orchestration_menu(factory) == 2
    rows = {r.code: r for r in await menuRows(dbSession)}
    assert rows["item.aiApplications"].parent_id == rows["group.app.design"].id
    assert rows["item.agentOrchestration"].parent_id == rows["group.app.agents"].id
    # 重复执行不覆盖管理员编辑
    rows["item.aiApplications"].label_key = "管理员改过"
    await dbSession.commit()
    assert await seed_ai_applications_menu(factory) == 0
    assert await seed_agent_orchestration_menu(factory) == 0
    refreshed = {r.code: r for r in await menuRows(dbSession)}
    assert refreshed["item.aiApplications"].label_key == "管理员改过"

    await cleanMenuDomain(dbSession)
    with pytest.raises(RuntimeError, match="group.app.agents"):
        await seed_agent_orchestration_menu(factory)
    with pytest.raises(RuntimeError, match="group.app.design"):
        await seed_ai_applications_menu(factory)
