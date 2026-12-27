"""migrate_menu_centers_v1 — 存量菜单迁移到七中心/分组树（NAV-07）。

默认只读（``dry-run``）；显式子命令 ``apply`` / ``verify`` / ``rollback``：

- ``dry-run``：读取并列出计划/冲突，不写库（不保存快照、不改 menu_config）。
- ``apply``：单事务 + 咨询锁 + ``SELECT ... FOR UPDATE`` 锁定并复核；创建
  七中心与分组，按 ``code`` 重挂原 ``id``（code/id/授权/收藏不变）；保存可逆
  快照与旧版父链投影（写入现有 ``system_config`` 表，无 alembic 迁移）；写后
  指纹入库。冲突列出并停止写入（零部分提交）。二次 apply 净变化 0。
- ``verify``：按迁移批次比对目标树/旧根保留/定制字段/旧路径/开关/逐用户原始
  授权与有效叶码/收藏，以及旧投影完整性（缺失禁止切换）。
- ``rollback``：以迁移批次 + 写后指纹仅反向恢复本批字段；并发改动列冲突
  不覆盖（逐项保留）；仅删除本批创建且未被并发修改、无子行的中心/分组。

约束复用 ``scripts.kpi_metric_db_guard.assertSafeTarget``（库名白名单）+ DSN
query 目标覆写检查；默认拒绝正式库，绝不连接 5433 ``qa_metadata``。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import getSettings
from app.models.menu_config import MenuConfig
from app.models.system_config import SystemConfig
from app.services import nav_metadata
from scripts import nav_migration_core as core
from scripts.kpi_metric_db_guard import maskDsn
from scripts.nav_migration_core import (
    ADVISORY_LOCK_KEY,
    BATCH_KEY_PREFIX,
    LATEST_BATCH_KEY,
    NAV_VERSION,
    RETIRED_CODES,
    RETIRED_GROUP_CODE,
    MigrationReport,
    buildSnapshot,
    checkReferences,
    computeUserSets,
    currentFlags,
    diffRows,
    favoritesByUser,
    guardTarget,
    hashJson,
    layoutPlan,
    loadFavorites,
    loadGrantGraph,
    loadGrants,
    loadRows,
    mapDiff,
    menuFingerprint,
    planSummary,
    rowDict,
    rowsFromSnapshot,
    structureOf,
    targetGroupOf,
    validateConfig,
)

__all__ = [
    "MigrationReport",
    "applyMigration",
    "dryRunMigration",
    "missingLegacyProjectionCodes",
    "rollbackMigration",
    "verifyMigration",
]

_CONFIG_PATH = Path(__file__).resolve().parents[1] / "app" / "nav" / "nav_config_v1.json"


def missingLegacyProjectionCodes(codes) -> tuple[str, ...]:
    """切换前校验：调用 NAV-02 元数据契约；非空表示禁止切换。"""
    return nav_metadata.missingLegacyProjectionCodes(codes)


def _configHash() -> str:
    import hashlib

    return hashlib.sha256(_CONFIG_PATH.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat()


async def _assertDb(session: AsyncSession, expected: str) -> None:
    await core.assertCurrentDatabase(session, expected)


async def _beginLocked(session: AsyncSession) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
    )


def _baseReport(command: str, config: object, targetDb: str) -> MigrationReport:
    return MigrationReport(
        command=command,
        targetDb=targetDb,
        configVersion=config.config_version,
        configHash=_configHash(),
    )


async def _latestBatchId(sessionFactory: async_sessionmaker[AsyncSession]):
    async with sessionFactory() as session:
        value = (
            await session.execute(
                select(SystemConfig.value).where(SystemConfig.key == LATEST_BATCH_KEY)
            )
        ).scalar_one_or_none()
        return str(value) if value else None


async def _loadBatch(session: AsyncSession, batchId: str | None):
    resolved = batchId
    if resolved is None:
        resolved = (
            await session.execute(
                select(SystemConfig.value).where(SystemConfig.key == LATEST_BATCH_KEY)
            )
        ).scalar_one_or_none()
    if not resolved:
        return None
    raw = (
        await session.execute(
            select(SystemConfig.value).where(
                SystemConfig.key == f"{BATCH_KEY_PREFIX}{resolved}"
            )
        )
    ).scalar_one_or_none()
    return json.loads(raw) if raw is not None else None


async def _storeBatch(session: AsyncSession, batchId: str, payload: dict) -> None:
    key = f"{BATCH_KEY_PREFIX}{batchId}"
    await session.execute(
        pg_insert(SystemConfig)
        .values(
            key=key,
            value=json.dumps(payload, ensure_ascii=False, sort_keys=True),
            description="NAV-07 menu centers migration batch snapshot (do not edit)",
        )
        .on_conflict_do_update(
            index_elements=["key"],
            set_={"value": pg_insert(SystemConfig).excluded.value},
        )
    )
    await session.execute(
        pg_insert(SystemConfig)
        .values(
            key=LATEST_BATCH_KEY,
            value=batchId,
            description="NAV-07 latest migration batch id",
        )
        .on_conflict_do_update(
            index_elements=["key"],
            set_={"value": pg_insert(SystemConfig).excluded.value},
        )
    )


async def _planPhase(session, config, report: MigrationReport, *, lock: bool):
    rows = await loadRows(session, lock=lock)
    plan = layoutPlan(rows, config, currentFlags(getSettings()))
    report.conflicts.extend(plan["conflicts"])
    report.warnings.extend(plan["warnings"])
    report.conflicts.extend(await checkReferences(session, rows))
    report.changes = planSummary(plan)
    return rows, plan


async def dryRunMigration(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    databaseUrl: str | None = None,
    allowProdWrite: bool = False,
) -> MigrationReport:
    """只读演练：计算计划与冲突，不写任何行。"""
    started = time.perf_counter()
    url = databaseUrl or getSettings().databaseUrl
    targetDb = guardTarget(url, allowProdWrite=allowProdWrite)
    config = nav_metadata.loadNavConfig()
    report = _baseReport("dry-run", config, targetDb)
    report.conflicts.extend(validateConfig(config))
    async with sessionFactory() as session:
        await _assertDb(session, targetDb)
        rows = await loadRows(session)
        plan = layoutPlan(rows, config, currentFlags(getSettings()))
        report.conflicts.extend(plan["conflicts"])
        report.warnings.extend(plan["warnings"])
        report.conflicts.extend(await checkReferences(session, rows))
        report.changes = planSummary(plan)
        report.fingerprints = {
            "preMenu": menuFingerprint(rows),
            "grants": hashJson(await loadGrants(session)),
            "favorites": hashJson(await loadFavorites(session)),
        }
        report.counts = {
            "menuRows": len(rows),
            "centers": sum(1 for r in rows.values() if r["code"] in config.centers),
            "groups": sum(1 for r in rows.values() if r["code"] in config.groups),
        }
        await session.rollback()
    report.ok = not report.conflicts
    report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
    return report


async def _insertCreated(session: AsyncSession, config, plan: dict):
    created, codeToId = [], {}
    for row in (await loadRows(session)).values():
        codeToId[row["code"]] = row["id"]
    for code in plan["createCenters"]:
        meta = config.centers[code]
        row = MenuConfig(
            code=code, parent_id=None, label_key=meta.label_key,
            icon_code=meta.icon_code, sort_order=meta.sort_order,
            path=None, visible=True,
        )
        session.add(row)
        await session.flush()
        codeToId[code] = row.id
        created.append(rowDict(row))
    for code in plan["createGroups"]:
        meta = config.groups[code]
        row = MenuConfig(
            code=code, parent_id=codeToId[meta.center_code],
            label_key=meta.label_key, icon_code=None,
            sort_order=meta.sort_order, path=None, visible=True,
        )
        session.add(row)
        await session.flush()
        codeToId[code] = row.id
        created.append(rowDict(row))
    return created, codeToId


async def _applyChanges(session: AsyncSession, plan: dict, codeToId: dict) -> list:
    rows = {row.id: row for row in (await session.execute(select(MenuConfig))).scalars()}
    changes = []
    for move in plan["moves"]:
        rows[move["id"]].parent_id = codeToId[move["after"]["parent_code"]]
        changes.append(
            {
                "code": move["code"], "id": move["id"],
                "before": dict(move["before"]),
                "after": {**move["after"], "parent_id": codeToId[move["after"]["parent_code"]]},
            }
        )
    for downgrade in plan["visibleDowngrades"]:
        rows[downgrade["id"]].visible = False
        changes.append(
            {
                "code": downgrade["code"], "id": downgrade["id"],
                "before": dict(downgrade["before"]),
                "after": dict(downgrade["after"]),
            }
        )
    await session.flush()
    return changes


async def _storeAppliedBatch(
    session: AsyncSession,
    config: Any,
    rows: dict,
    plan: dict,
    report: MigrationReport,
    failPoint: str | None,
):
    snapshot = await buildSnapshot(session, rows, plan)
    created, codeToId = await _insertCreated(session, config, plan)
    changes = await _applyChanges(session, plan, codeToId)
    postRows = await loadRows(session)
    report.fingerprints["postMenu"] = menuFingerprint(postRows)
    batchId = (
        datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + secrets.token_hex(3)
    )
    payload = {
        "batchId": batchId, "createdAt": _now(), "state": "applied",
        "configVersion": config.config_version, "configHash": report.configHash,
        **snapshot, "changes": changes, "createdRows": created,
        "postMenuFingerprint": report.fingerprints["postMenu"],
        "counts": planSummary(plan),
    }
    await _storeBatch(session, batchId, payload)
    if failPoint == "before_commit":
        raise RuntimeError("injected failure before commit")
    await session.commit()
    return batchId, len(rows), len(postRows), len(created), len(changes)


async def applyMigration(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    databaseUrl: str | None = None,
    allowProdWrite: bool = False,
    failPoint: str | None = None,
) -> MigrationReport:
    """执行迁移（单事务；冲突停止写入；二次 apply 净变化 0）。"""
    started = time.perf_counter()
    url = databaseUrl or getSettings().databaseUrl
    targetDb = guardTarget(url, allowProdWrite=allowProdWrite)
    config = nav_metadata.loadNavConfig()
    report = _baseReport("apply", config, targetDb)
    report.conflicts.extend(validateConfig(config))
    async with sessionFactory() as session:
        await _assertDb(session, targetDb)
        await _beginLocked(session)
        rows, plan = await _planPhase(session, config, report, lock=True)
        report.fingerprints = {
            "preMenu": menuFingerprint(rows),
            "grants": hashJson(await loadGrants(session)),
            "favorites": hashJson(await loadFavorites(session)),
        }
        hasChanges = any(
            plan[key] for key in ("moves", "visibleDowngrades", "createCenters", "createGroups")
        )
        if report.conflicts or not hasChanges:
            await session.rollback()
            report.ok = not report.conflicts
            report.counts = {"netChanges": 0, "menuRows": len(rows)}
            if not report.conflicts:
                report.batchId = await _latestBatchId(sessionFactory)
                report.fingerprints["postMenu"] = menuFingerprint(rows)
            report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
            return report
        batchId, beforeN, afterN, createdN, changeN = await _storeAppliedBatch(
            session, config, rows, plan, report, failPoint
        )
        report.batchId = batchId
        report.counts = {
            "menuRowsBefore": beforeN, "menuRowsAfter": afterN,
            "created": createdN, "netChanges": changeN,
        }
        report.ok = True
    report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
    return report

def _postExpectedRows(batch: dict) -> dict[int, dict]:
    expected = rowsFromSnapshot(batch)
    for change in batch.get("changes", []):
        row = expected.get(int(change["id"]))
        if row is None:
            continue
        for fieldName, value in change["after"].items():
            if fieldName != "parent_code":
                row[fieldName] = value
    for created in batch.get("createdRows", []):
        expected[int(created["id"])] = dict(created)
    return expected


def _checkAppliedStructure(batch: dict, rows: dict, config, report: MigrationReport):
    byCode = {row["code"]: row for row in rows.values()}
    for code in config.leaves:
        row = byCode.get(code)
        if row is None:
            continue
        parent = rows.get(row["parent_id"])
        parentCode = parent["code"] if parent else None
        target = targetGroupOf(config, code)
        if parentCode != target:
            report.conflicts.append(
                {"reason": "TARGET_PARENT_MISMATCH", "code": code,
                 "parent": parentCode, "expected": target}
            )
    for code in RETIRED_CODES:
        row = byCode.get(code)
        if row is None:
            continue
        parent = rows.get(row["parent_id"])
        if row["visible"] or parent is None or parent["code"] != RETIRED_GROUP_CODE:
            report.conflicts.append({"reason": "RETIRED_NOT_HIDDEN", "code": code})
    for code in batch.get("counts", {}).get("hiddenAncestorLeaves", []):
        row = byCode.get(code)
        if row is not None and row["visible"]:
            report.conflicts.append(
                {"reason": "HIDDEN_ANCESTOR_NOT_PRESERVED", "code": code}
            )
    missing = missingLegacyProjectionCodes(
        [row["code"] for row in rows.values() if row["path"] is not None]
    )
    report.conflicts.extend(
        {"reason": "MISSING_LEGACY_PROJECTION", "code": code} for code in missing
    )


def _pathDiffs(batch: dict, rows: dict) -> list[dict]:
    expected = {
        row["code"]: row["path"] for row in batch["rows"] if row["path"] is not None
    }
    current = {
        row["code"]: row["path"] for row in rows.values() if row["path"] is not None
    }
    return [
        {"code": code, "expected": path, "actual": current.get(code)}
        for code, path in sorted(expected.items())
        if current.get(code) != path
    ]


async def _collectUserDifferences(
    session: AsyncSession, batch: dict, rows: dict, report: MigrationReport
) -> None:
    structure = structureOf(rows)
    graph = await loadGrantGraph(session)
    applyFlags = dict(batch["flags"])
    granted, effectiveApply = computeUserSets(graph, rows, structure, applyFlags)
    effectiveNow = computeUserSets(
        graph, rows, structure, currentFlags(getSettings())
    )[1]
    report.differences["effectiveDiffs"] = mapDiff(batch["userEffective"], effectiveApply)
    report.differences["grantDiffs"] = mapDiff(batch["userGranted"], granted)
    switchDiff = mapDiff(effectiveApply, effectiveNow)
    if switchDiff:
        report.differences["switchDifferences"] = switchDiff
    favorites = favoritesByUser(await loadFavorites(session))
    report.differences["favoriteDiffs"] = mapDiff(batch["userFavorites"], favorites)
    report.differences["pathDiffs"] = _pathDiffs(batch, rows)


async def _verifyApplied(session, batch, config, rows, report: MigrationReport):
    report.differences["rowDiffs"] = diffRows(_postExpectedRows(batch), rows)
    _checkAppliedStructure(batch, rows, config, report)
    await _collectUserDifferences(session, batch, rows, report)
    if hashJson(await loadGrants(session)) != batch.get("grantsFingerprint"):
        report.differences["authorizationChanged"] = True
    if hashJson(await loadFavorites(session)) != batch.get("favoritesFingerprint"):
        report.differences["favoritesChanged"] = True


async def _verifyRolledBack(session, batch, rows, report: MigrationReport):
    preRows = rowsFromSnapshot(batch)
    diffs = diffRows(preRows, rows)
    allowed = {
        (item.get("code"), item.get("field"))
        for item in batch.get("rollbackConflicts", [])
    }
    unexpected = [d for d in diffs if (d.get("code"), d.get("field")) not in allowed]
    report.differences["rowDiffs"] = unexpected
    report.differences["retainedConcurrentDiffs"] = [
        d for d in diffs if (d.get("code"), d.get("field")) in allowed
    ]
    report.conflicts.extend(
        {"reason": "ROLLBACK_STATE_MISMATCH", **diff} for diff in unexpected
    )
    await _collectUserDifferences(session, batch, rows, report)
    authDiffs = {
        key: report.differences.pop(key)
        for key in ("effectiveDiffs", "grantDiffs", "favoriteDiffs")
        if report.differences.get(key)
    }
    if authDiffs:
        report.differences["concurrentAuthorizationDiffs"] = authDiffs
    missing = missingLegacyProjectionCodes(
        [row["code"] for row in rows.values() if row["path"] is not None]
    )
    report.conflicts.extend(
        {"reason": "MISSING_LEGACY_PROJECTION", "code": code} for code in missing
    )


async def verifyMigration(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    databaseUrl: str | None = None,
    batchId: str | None = None,
    allowProdWrite: bool = False,
) -> MigrationReport:
    started = time.perf_counter()
    url = databaseUrl or getSettings().databaseUrl
    targetDb = guardTarget(url, allowProdWrite=allowProdWrite)
    config = nav_metadata.loadNavConfig()
    report = _baseReport("verify", config, targetDb)
    async with sessionFactory() as session:
        await _assertDb(session, targetDb)
        batch = await _loadBatch(session, batchId)
        if batch is None:
            report.ok = False
            report.conflicts.append({"reason": "NO_BATCH"})
            report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
            return report
        report.batchId = batch["batchId"]
        if batch.get("configHash") != report.configHash or batch.get(
            "configVersion"
        ) != config.config_version:
            report.conflicts.append({"reason": "CONFIG_HASH_MISMATCH"})
        rows = await loadRows(session)
        report.fingerprints = {
            "preMenu": batch.get("preMenuFingerprint"),
            "postMenu": batch.get("postMenuFingerprint"),
            "currentMenu": menuFingerprint(rows),
        }
        state = batch.get("state", "applied")
        report.counts = {"state": state, "menuRows": len(rows)}
        if state == "rolledBack":
            await _verifyRolledBack(session, batch, rows, report)
        else:
            await _verifyApplied(session, batch, config, rows, report)
        failingKeys = (
            "rowDiffs", "effectiveDiffs", "grantDiffs", "favoriteDiffs", "pathDiffs"
        )
        report.ok = not report.conflicts and not any(
            report.differences.get(key) for key in failingKeys
        )
        await session.rollback()
    report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
    return report


async def _restoreExisting(
    session: AsyncSession,
    batch: dict,
    rowsById: dict[int, dict],
    conflicts: list[dict],
) -> int:
    restored = 0
    ormRows = {
        row.id: row for row in (await session.execute(select(MenuConfig))).scalars()
    }
    for change in batch.get("changes", []):
        code = change["code"]
        row = rowsById.get(int(change["id"]))
        if row is None:
            conflicts.append({"code": code, "field": "row", "reason": "ROW_MISSING"})
            continue
        orm = ormRows[row["id"]]
        for fieldName, beforeValue in change["before"].items():
            if fieldName == "parent_code":
                continue
            afterValue = change["after"].get(fieldName)
            if row.get(fieldName) != afterValue:
                conflicts.append(
                    {"code": code, "field": fieldName, "reason": "CONCURRENT_CHANGE",
                     "current": row.get(fieldName), "expectedPost": afterValue}
                )
                continue
            if fieldName == "parent_id" and beforeValue not in rowsById:
                conflicts.append(
                    {"code": code, "field": fieldName,
                     "reason": "PARENT_MISSING", "parent": beforeValue}
                )
                continue
            setattr(orm, fieldName, beforeValue)
            row[fieldName] = beforeValue
            restored += 1
    await session.flush()
    return restored


async def _deleteCreated(
    session: AsyncSession, batch: dict, conflicts: list[dict]
) -> int:
    deleted = 0
    created = sorted(
        batch.get("createdRows", []),
        key=lambda row: (0 if str(row["code"]).startswith("group.") else 1, -row["id"]),
    )
    for expected in created:
        row = (
            await session.execute(
                select(MenuConfig).where(MenuConfig.id == expected["id"])
            )
        ).scalar_one_or_none()
        if row is None:
            continue
        current = rowDict(row)
        if any(current[key] != expected[key] for key in expected):
            conflicts.append(
                {"code": expected["code"], "field": "row",
                 "reason": "CONCURRENT_CHANGE_KEEP_CREATED"}
            )
            continue
        childCount = (
            await session.execute(
                text("SELECT count(*) FROM menu_config WHERE parent_id = :id"),
                {"id": expected["id"]},
            )
        ).scalar_one()
        if childCount:
            conflicts.append(
                {"code": expected["code"], "field": "row",
                 "reason": "HAS_CHILDREN_KEEP_CREATED", "children": int(childCount)}
            )
            continue
        await session.delete(row)
        await session.flush()
        deleted += 1
    return deleted


async def _loadRollbackBatch(session: AsyncSession, batchId: str | None, report):
    batch = await _loadBatch(session, batchId)
    if batch is None:
        report.conflicts.append({"reason": "NO_BATCH"})
        return None
    report.batchId = batch["batchId"]
    if batch.get("state") != "applied":
        report.conflicts.append(
            {"reason": "BATCH_NOT_APPLIED", "state": batch.get("state")}
        )
        return None
    if batch.get("configHash") != report.configHash:
        report.conflicts.append({"reason": "CONFIG_HASH_MISMATCH"})
        return None
    return batch


async def rollbackMigration(
    sessionFactory: async_sessionmaker[AsyncSession],
    *,
    databaseUrl: str | None = None,
    batchId: str | None = None,
    allowProdWrite: bool = False,
    failPoint: str | None = None,
) -> MigrationReport:
    started = time.perf_counter()
    url = databaseUrl or getSettings().databaseUrl
    targetDb = guardTarget(url, allowProdWrite=allowProdWrite)
    report = MigrationReport(
        command="rollback", targetDb=targetDb, configVersion=NAV_VERSION,
        configHash=_configHash(),
    )
    async with sessionFactory() as session:
        await _assertDb(session, targetDb)
        await _beginLocked(session)
        batch = await _loadRollbackBatch(session, batchId, report)
        if batch is None:
            report.ok = False
            report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
            return report
        rows = await loadRows(session, lock=True)
        report.fingerprints = {
            "preMenu": batch.get("preMenuFingerprint"),
            "postMenu": batch.get("postMenuFingerprint"),
            "beforeRollbackMenu": menuFingerprint(rows),
        }
        conflicts: list[dict] = []
        restored = await _restoreExisting(session, batch, rows, conflicts)
        deleted = await _deleteCreated(session, batch, conflicts)
        rowsAfter = await loadRows(session)
        report.fingerprints["afterRollbackMenu"] = menuFingerprint(rowsAfter)
        report.counts = {"restoredColumns": restored, "deletedCreatedRows": deleted}
        batch["state"] = "rolledBack"
        batch["rolledBackAt"] = _now()
        batch["rollbackConflicts"] = conflicts
        batch["rollbackFingerprint"] = report.fingerprints["afterRollbackMenu"]
        await _storeBatch(session, batch["batchId"], batch)
        if failPoint == "before_commit":
            raise RuntimeError("injected failure before commit")
        await session.commit()
        report.conflicts.extend(conflicts)
        report.ok = not conflicts
    report.timingsMs["total"] = round((time.perf_counter() - started) * 1000, 2)
    return report

def _parseArgs(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.migrate_menu_centers_v1",
        description="NAV-07 存量菜单迁移七中心/分组（默认只读；dry-run | apply | verify | rollback）",
    )
    parser.add_argument(
        "--allow-prod-write", action="store_true",
        help="目标是正式库 qa_metadata 时必须显式确认（默认拒绝）",
    )
    parser.add_argument(
        "--batch-id", default=None, help="verify/rollback 指定迁移批次（缺省取最新）"
    )
    sub = parser.add_subparsers(dest="command")
    for name in ("dry-run", "apply", "verify", "rollback"):
        sub.add_parser(name, help=f"执行 {name}")
    args = parser.parse_args(argv)
    args.command = args.command or "dry-run"
    return args


async def _runCli(args: argparse.Namespace) -> int:
    settings = getSettings()
    url = settings.databaseUrl
    dbName = guardTarget(url, allowProdWrite=args.allow_prod_write)
    print(
        f"migrate_menu_centers_v1: targetDb={dbName} dsn={maskDsn(url)} "
        f"mode={args.command}",
        flush=True,
    )
    engine = create_async_engine(url, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        if args.command == "dry-run":
            report = await dryRunMigration(
                factory, databaseUrl=url, allowProdWrite=args.allow_prod_write
            )
        elif args.command == "apply":
            report = await applyMigration(
                factory, databaseUrl=url, allowProdWrite=args.allow_prod_write
            )
        elif args.command == "verify":
            report = await verifyMigration(
                factory, databaseUrl=url, batchId=args.batch_id,
                allowProdWrite=args.allow_prod_write,
            )
        else:
            report = await rollbackMigration(
                factory, databaseUrl=url, batchId=args.batch_id,
                allowProdWrite=args.allow_prod_write,
            )
        print(json.dumps(report.toDict(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if report.ok else 2
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = _parseArgs(argv)
    if args.batch_id and args.command in ("dry-run", "apply"):
        raise SystemExit("--batch-id 仅用于 verify/rollback")
    return asyncio.run(_runCli(args))


if __name__ == "__main__":
    raise SystemExit(main())
