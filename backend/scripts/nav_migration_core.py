"""NAV-07 迁移核心（纯计算 / 快照 / 校验），供 migrate_menu_centers_v1 使用。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.home_favorite import UserMenuFavorite
from app.models.menu_config import MenuConfig
from app.models.rbac import (
    ADMIN_ROLE_CODE,
    PermissionGrant,
    Role,
    User,
    UserOrganization,
    UserRole,
)
from app.services import nav_metadata
from app.services.menu_structure import MenuRowData, analyzeMenuStructure
from app.services.nav_metadata import FLAG_SETTING_ATTRS
from scripts.db_snapshot_guard import assertNoTargetOverride
from scripts.kpi_metric_db_guard import assertSafeTarget

NAV_VERSION = "nav-config-v1"
RETIRED_CODES: tuple[str, ...] = ("item.reports", "item.supplier360", "item.supplierRisk")
RETIRED_GROUP_CODE = "group.app.retired"
BATCH_KEY_PREFIX = "nav07.v1.batch."
LATEST_BATCH_KEY = "nav07.v1.latest"
ADVISORY_LOCK_KEY = 707_070_001
FAVORITE_STORED_SENTINEL = "__cleared__"


@dataclass
class MigrationReport:
    command: str
    ok: bool = True
    targetDb: str = ""
    configVersion: str = ""
    configHash: str = ""
    batchId: str | None = None
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    changes: dict[str, Any] = field(default_factory=lambda: {"counts": {}})
    fingerprints: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, Any] = field(default_factory=dict)
    differences: dict[str, Any] = field(default_factory=dict)
    timingsMs: dict[str, float] = field(default_factory=dict)

    def toDict(self) -> dict[str, Any]:
        from dataclasses import asdict

        return asdict(self)


@dataclass(frozen=True)
class GrantGraph:
    users: tuple[tuple[int, str, tuple[int, ...], tuple[int, ...], tuple[str, ...]], ...]
    direct: dict[int, frozenset[str]]
    roleGrants: dict[int, frozenset[str]]
    orgGrants: dict[int, frozenset[str]]


def guardTarget(url: str, *, allowProdWrite: bool = False) -> str:
    assertNoTargetOverride(url)
    return assertSafeTarget(url, allowProdWrite=allowProdWrite)


async def assertCurrentDatabase(session: AsyncSession, expected: str) -> None:
    actual = (await session.execute(text("SELECT current_database()"))).scalar_one()
    if actual != expected:
        raise SystemExit(
            f"拒绝执行：实际连接库 {actual!r} 与守卫解析库名 {expected!r} 不一致"
        )


def hashJson(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def anonUser(token: str) -> str:
    return "u-" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def rowDict(row: MenuConfig) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "parent_id": row.parent_id,
        "label_key": row.label_key,
        "icon_code": row.icon_code,
        "sort_order": row.sort_order,
        "path": row.path,
        "permission_code": row.permission_code,
        "roles": row.roles,
        "visible": bool(row.visible),
    }


def menuFingerprint(rows: dict[int, dict[str, Any]]) -> str:
    return hashJson([rows[rowId] for rowId in sorted(rows)])


def structureOf(rows: dict[int, dict[str, Any]]):
    return analyzeMenuStructure(
        MenuRowData(
            id=row["id"],
            code=row["code"],
            parent_id=row["parent_id"],
            label_key=row["label_key"],
            icon_code=row["icon_code"],
            sort_order=row["sort_order"],
            path=row["path"],
            permission_code=row["permission_code"],
            roles=row["roles"],
            visible=row["visible"],
        )
        for row in rows.values()
    )


async def loadRows(
    session: AsyncSession, *, lock: bool = False
) -> dict[int, dict[str, Any]]:
    stmt = select(MenuConfig).order_by(MenuConfig.id)
    if lock:
        stmt = stmt.with_for_update()
    return {row.id: rowDict(row) for row in (await session.execute(stmt)).scalars()}


async def loadGrants(session: AsyncSession) -> list[tuple[str, int, str]]:
    rows = (
        await session.execute(
            select(
                PermissionGrant.subject_type,
                PermissionGrant.subject_id,
                PermissionGrant.menu_code,
            ).order_by(
                PermissionGrant.subject_type,
                PermissionGrant.subject_id,
                PermissionGrant.menu_code,
            )
        )
    ).all()
    return [(str(row[0]), int(row[1]), str(row[2])) for row in rows]


async def loadFavorites(session: AsyncSession) -> list[tuple[str, str]]:
    rows = (
        await session.execute(
            select(UserMenuFavorite.user_id, UserMenuFavorite.menu_code).order_by(
                UserMenuFavorite.id
            )
        )
    ).all()
    return [(str(row[0]), str(row[1])) for row in rows]


async def _userIndexes(session: AsyncSession, userIds: set[int]):
    roles = (
        await session.execute(
            select(UserRole.user_id, Role.id, Role.code).join(
                Role, Role.id == UserRole.role_id
            )
        )
    ).all()
    orgs = (
        await session.execute(
            select(UserOrganization.user_id, UserOrganization.organization_id)
        )
    ).all()
    roleIds: dict[int, list[int]] = {}
    roleCodes: dict[int, list[str]] = {}
    for uid, rid, code in roles:
        if int(uid) in userIds:
            roleIds.setdefault(int(uid), []).append(int(rid))
            roleCodes.setdefault(int(uid), []).append(str(code))
    orgIds: dict[int, list[int]] = {}
    for uid, oid in orgs:
        if int(uid) in userIds:
            orgIds.setdefault(int(uid), []).append(int(oid))
    return roleIds, roleCodes, orgIds


async def _groupGrants(session: AsyncSession):
    direct: dict[int, set[str]] = {}
    roleGrants: dict[int, set[str]] = {}
    orgGrants: dict[int, set[str]] = {}
    for subjectType, subjectId, code in await loadGrants(session):
        target = {"USER": direct, "ROLE": roleGrants, "ORGANIZATION": orgGrants}.get(
            subjectType
        )
        if target is not None:
            target.setdefault(subjectId, set()).add(code)
    return direct, roleGrants, orgGrants


async def loadGrantGraph(session: AsyncSession) -> GrantGraph:
    users = (await session.execute(select(User.id, User.username).order_by(User.id))).all()
    userIds = {int(uid) for uid, _ in users}
    roleIds, roleCodes, orgIds = await _userIndexes(session, userIds)
    direct, roleGrants, orgGrants = await _groupGrants(session)
    userTuples = tuple(
        (
            int(uid),
            str(username),
            tuple(sorted(roleIds.get(int(uid), []))),
            tuple(sorted(orgIds.get(int(uid), []))),
            tuple(sorted(set(roleCodes.get(int(uid), [])))),
        )
        for uid, username in users
    )
    return GrantGraph(
        users=userTuples,
        direct={k: frozenset(v) for k, v in direct.items()},
        roleGrants={k: frozenset(v) for k, v in roleGrants.items()},
        orgGrants={k: frozenset(v) for k, v in orgGrants.items()},
    )

def flagSettings(flags: dict[str, bool]) -> SimpleNamespace:
    return SimpleNamespace(
        **{attr: bool(flags.get(name, False)) for name, attr in FLAG_SETTING_ATTRS.items()}
    )


def currentFlags(settings: Any) -> dict[str, bool]:
    flags = {
        name: bool(getattr(settings, attr, False))
        for name, attr in FLAG_SETTING_ATTRS.items()
    }
    flags["ENABLE_NAV_CENTERS"] = bool(getattr(settings, "enableNavCenters", False))
    return flags


def computeUserSets(
    graph: GrantGraph,
    rows: dict[int, dict[str, Any]],
    structure: Any,
    flags: dict[str, bool],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    config = nav_metadata.loadNavConfig()
    settingsObj = flagSettings(flags)
    leaves = {row["code"]: row for row in rows.values() if row["path"] is not None}
    allLeaf = frozenset(leaves)
    visibleAllowed = frozenset(
        code for code, row in leaves.items() if structure.is_visible_chain(row["id"])
    )
    flagAllowed = frozenset(
        code
        for code in allLeaf
        if nav_metadata.flagPolicy(
            config.leaves[code].flag if code in config.leaves else None, settingsObj
        )
        == "allowed"
    )
    effectiveAllowed = visibleAllowed & flagAllowed
    grantedOut: dict[str, list[str]] = {}
    effectiveOut: dict[str, list[str]] = {}
    for userId, username, roleIds, orgIds, roleCodes in graph.users:
        if ADMIN_ROLE_CODE in roleCodes:
            granted = allLeaf
        else:
            codes = set(graph.direct.get(userId, frozenset()))
            for rid in roleIds:
                codes |= graph.roleGrants.get(rid, frozenset())
            for oid in orgIds:
                codes |= graph.orgGrants.get(oid, frozenset())
            granted = frozenset(codes) & allLeaf
        key = anonUser(f"{userId}:{username}")
        grantedOut[key] = sorted(granted)
        effectiveOut[key] = sorted(granted & effectiveAllowed)
    return grantedOut, effectiveOut


def favoritesByUser(favorites: list[tuple[str, str]]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for userId, code in favorites:
        grouped.setdefault(anonUser(userId), []).append(code)
    return {key: sorted(codes) for key, codes in grouped.items()}


def targetGroupOf(config: Any, code: str) -> str:
    leaf = config.leaves[code]
    return str(next(p.group_code for p in leaf.presentations if p.canonical))


def validateConfig(config: Any) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    if config.config_version != NAV_VERSION:
        conflicts.append(
            {"reason": "CONFIG_VERSION", "configVersion": config.config_version}
        )
    for code, leaf in config.leaves.items():
        if leaf.flag is not None and leaf.flag not in FLAG_SETTING_ATTRS:
            conflicts.append({"reason": "UNKNOWN_FLAG", "code": code, "flag": leaf.flag})
        canon = [p for p in leaf.presentations if p.canonical]
        if len(canon) != 1 or not canon[0].group_code:
            conflicts.append({"reason": "LEAF_MAPPING", "code": code})
        elif canon[0].group_code not in config.groups:
            conflicts.append({"reason": "MISSING_TARGET_GROUP", "code": code})
    for code, group in config.groups.items():
        if group.center_code not in config.centers:
            conflicts.append({"reason": "MISSING_TARGET_CENTER", "code": code})
    return conflicts


def _shapeConflicts(
    rows: dict[int, dict[str, Any]], config: Any, structure: Any
) -> list[dict[str, Any]]:
    conflicts = [
        {"reason": f"STRUCTURE_{w.reason}", "code": w.code} for w in structure.warnings
    ]
    legacyCodes = set(config.legacy_sections)
    known = (
        set(config.leaves)
        | set(config.groups)
        | set(config.centers)
        | legacyCodes
        | set(RETIRED_CODES)
    )
    for row in rows.values():
        code = row["code"]
        if code not in known:
            conflicts.append({"reason": "UNKNOWN_CUSTOM", "code": code, "id": row["id"]})
        elif code in config.centers:
            if row["path"] is not None or row["parent_id"] is not None:
                conflicts.append({"reason": "CENTER_SHAPE", "code": code})
        elif code in config.groups:
            parent = rows.get(row["parent_id"])
            expected = config.groups[code].center_code
            if row["path"] is not None or parent is None or parent["code"] != expected:
                conflicts.append({"reason": "GROUP_SHAPE", "code": code})
        elif code in RETIRED_CODES:
            if row["path"] is None:
                conflicts.append({"reason": "RETIRED_SHAPE", "code": code})
            if row["visible"] and structure.is_visible_chain(row["id"]):
                conflicts.append({"reason": "RETIRED_VISIBLE", "code": code})
        elif code in legacyCodes and row["path"] is not None:
            conflicts.append({"reason": "LEGACY_SECTION_SHAPE", "code": code})
        elif code in config.leaves and row["path"] is None:
            conflicts.append({"reason": "LEAF_SHAPE", "code": code})
    missing = nav_metadata.missingLegacyProjectionCodes(
        row["code"] for row in rows.values() if row["path"] is not None
    )
    conflicts.extend(
        {"reason": "MISSING_LEGACY_PROJECTION", "code": code} for code in missing
    )
    return conflicts


def _targetAncestorsVisible(
    target: str, config: Any, byCode: dict[str, dict[str, Any]]
) -> bool:
    group = byCode.get(target)
    center = byCode.get(config.groups[target].center_code)
    return not (group and not group["visible"]) and not (center and not center["visible"])


def _rowPlan(
    row: dict[str, Any],
    rows: dict[int, dict[str, Any]],
    config: Any,
    structure: Any,
    byCode: dict[str, dict[str, Any]],
    conflicts: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool]:
    code, path = row["code"], row["path"]
    if path is None:
        return None, None, False
    if code in config.leaves:
        target = targetGroupOf(config, code)
    elif code in RETIRED_CODES:
        target = RETIRED_GROUP_CODE
    else:
        return None, None, False
    prefix = "RETIRED_PARENT_CONFLICT" if code in RETIRED_CODES else "LEAF_PARENT_CONFLICT"
    parent = rows.get(row["parent_id"])
    parentCode = parent["code"] if parent else None
    move = None
    if parentCode != target:
        legacyCodes = set(config.legacy_sections)
        if parentCode not in legacyCodes and parentCode not in config.groups:
            conflicts.append({"reason": prefix, "code": code, "parent": parentCode})
            return None, None, False
        move = {
            "code": code, "id": row["id"],
            "before": {"parent_id": row["parent_id"], "parent_code": parentCode},
            "after": {"parent_id": None, "parent_code": target},
        }
    preVisible = structure.is_visible_chain(row["id"])
    targetVisible = _targetAncestorsVisible(target, config, byCode)
    downgrade = None
    if not preVisible and row["visible"] and targetVisible:
        downgrade = {
            "code": code, "id": row["id"],
            "before": {"visible": True}, "after": {"visible": False},
        }
    return move, downgrade, downgrade is not None


def _buildPlan(
    rows: dict[int, dict[str, Any]],
    config: Any,
    structure: Any,
    conflicts: list[dict[str, Any]],
    flags: dict[str, bool],
) -> dict[str, Any]:
    byCode = {row["code"]: row for row in rows.values()}
    moves: list[dict[str, Any]] = []
    downgrades: list[dict[str, Any]] = []
    hiddenAncestorLeaves: list[str] = []
    for row in rows.values():
        move, downgrade, preserved = _rowPlan(
            row, rows, config, structure, byCode, conflicts
        )
        if move is not None:
            moves.append(move)
        if downgrade is not None:
            downgrades.append(downgrade)
        if preserved:
            hiddenAncestorLeaves.append(row["code"])
    flagLeaves = sorted(
        code
        for code, leaf in config.leaves.items()
        if leaf.flag is not None and code in byCode
    )
    return {
        "createCenters": [c for c in sorted(config.centers) if c not in byCode],
        "createGroups": [g for g in sorted(config.groups) if g not in byCode],
        "moves": moves,
        "visibleDowngrades": downgrades,
        "hiddenAncestorLeaves": hiddenAncestorLeaves,
        "flagLeaves": flagLeaves,
        "flagDisabledLeaves": sorted(
            code for code in flagLeaves if not flags.get(config.leaves[code].flag, False)
        ),
        "flags": flags,
    }

def layoutPlan(
    rows: dict[int, dict[str, Any]], config: Any, flags: dict[str, bool]
) -> dict[str, Any]:
    structure = structureOf(rows)
    conflicts = _shapeConflicts(rows, config, structure)
    plan = _buildPlan(rows, config, structure, conflicts, flags)
    plan.update({"conflicts": conflicts, "structure": structure, "warnings": []})
    if plan["hiddenAncestorLeaves"]:
        plan["warnings"].append(
            {
                "reason": "HIDDEN_ANCESTOR_PRESERVED",
                "codes": sorted(plan["hiddenAncestorLeaves"]),
            }
        )
    return plan


async def checkReferences(
    session: AsyncSession, rows: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    codes = {row["code"] for row in rows.values()}
    for subjectType, subjectId, code in await loadGrants(session):
        if code not in codes:
            conflicts.append(
                {"reason": "GRANT_DANGLING", "subjectType": subjectType,
                 "subjectId": subjectId, "code": code}
            )
    for userId, code in await loadFavorites(session):
        if code != FAVORITE_STORED_SENTINEL and code not in codes:
            conflicts.append(
                {"reason": "FAVORITE_DANGLING", "user": anonUser(userId), "code": code}
            )
    return conflicts


def planSummary(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "createCenters": len(plan["createCenters"]),
        "createGroups": len(plan["createGroups"]),
        "moves": len(plan["moves"]),
        "visibleDowngrades": len(plan["visibleDowngrades"]),
        "hiddenAncestorLeaves": list(plan["hiddenAncestorLeaves"]),
        "flagLeaves": list(plan["flagLeaves"]),
        "flagDisabledLeaves": list(plan["flagDisabledLeaves"]),
    }


async def buildSnapshot(
    session: AsyncSession,
    rows: dict[int, dict[str, Any]],
    plan: dict[str, Any],
) -> dict[str, Any]:
    graph = await loadGrantGraph(session)
    granted, effective = computeUserSets(graph, rows, plan["structure"], plan["flags"])
    favorites = await loadFavorites(session)
    grants = await loadGrants(session)
    return {
        "rows": [rows[rowId] for rowId in sorted(rows)],
        "legacyProjection": nav_metadata.readLegacyProjection(),
        "userEffective": effective,
        "userGranted": granted,
        "userFavorites": favoritesByUser(favorites),
        "flags": plan["flags"],
        "grantsFingerprint": hashJson(grants),
        "favoritesFingerprint": hashJson(favorites),
        "preMenuFingerprint": menuFingerprint(rows),
    }


def rowsFromSnapshot(snapshot: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(row["id"]): row for row in snapshot["rows"]}


def diffRows(
    expected: dict[int, dict[str, Any]],
    current: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    currentByCode = {row["code"]: row for row in current.values()}
    for old in expected.values():
        new = current.get(int(old["id"]))
        if new is None:
            diffs.append({"code": old["code"], "field": "row",
                          "expected": "present", "actual": "missing"})
            continue
        for key, oldValue in old.items():
            if new.get(key) != oldValue:
                diffs.append({"code": old["code"], "field": key,
                              "expected": oldValue, "actual": new.get(key)})
    expectedCodes = {row["code"] for row in expected.values()}
    for code in currentByCode:
        if code not in expectedCodes:
            diffs.append({"code": code, "field": "row",
                          "expected": "absent", "actual": "present"})
    return diffs


def mapDiff(
    expected: dict[str, list[str]], actual: dict[str, list[str]]
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for key in sorted(set(expected) | set(actual)):
        old, new = expected.get(key, []), actual.get(key, [])
        if old != new:
            diffs.append(
                {"user": key, "removed": sorted(set(old) - set(new)),
                 "added": sorted(set(new) - set(old))}
            )
    return diffs
