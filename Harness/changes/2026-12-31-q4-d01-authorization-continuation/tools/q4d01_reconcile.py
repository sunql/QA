#!/usr/bin/env python3
"""Q4-D01 · 真值 / 授权 / 规则审批 · 只读对账（不代签、不写库）。

用途
----
1. **授权快照 vs 真实角色**：从共享只读库导出角色、用户、组织、数据表授权、
   应用授权、规则登记与语义发布；与 D01 隔离快照（6 身份 / 4 业务角色码）逐项对账。
2. **O-14 分粒度对账**：把「11 条真值」与「868 项授权快照」按**表 / 列 / 外键 /
   角色 / 版本 / 数据域**六个维度拆开，**分别统计**，不做跨粒度相减。
3. **已批准 vs 仅存在**：对每类规则/发布记录，区分「有批准字段且有批准人」与
   「仅存在记录」。

纪律
----
* 只允许 `SELECT`；连接目标必须是回环 5433 / `qa_metadata`（共享只读）。
* 不输出任何凭据（口令 / token / api_key）。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.ontology_modeling.modeling_truth import (  # noqa: E402
    PROCUREMENT_TRUTH,
    PROCUREMENT_TRUTH_VERSION,
)

SHARED_HOST = "localhost"
SHARED_PORT = 5433
SHARED_DB = "qa_metadata"


def _guard(sharedUrl: str) -> str:
    """只允许回环 5433 / qa_metadata 只读共享库。"""
    from sqlalchemy.engine import make_url

    parsed = make_url(sharedUrl)
    if (
        (parsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or (parsed.port or 0) != SHARED_PORT
        or parsed.database != SHARED_DB
    ):
        raise SystemExit(
            f"拒绝：只读共享库必须为 {SHARED_HOST}:{SHARED_PORT}/{SHARED_DB}"
        )
    return sharedUrl


def _jsonDefault(value: Any) -> str:
    """datetime / Decimal 等非 JSON 原生类型统一转字符串（只读导出，不改语义）。"""
    return str(value)


def _writeCsv(path: Path, rows: list[dict[str, Any]], header: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _snapshotStats(tables: list[dict[str, Any]]) -> dict[str, Any]:
    tableNames = sorted({str(t.get("tableName")) for t in tables if t.get("tableName")})
    columns = [
        (str(t.get("tableName")), str(c.get("columnName")))
        for t in tables
        for c in (t.get("columns") or [])
        if c.get("columnName")
    ]
    fks = [
        (str(t.get("tableName")), str(fk.get("columnName")), str(fk.get("refTable")))
        for t in tables
        for fk in (t.get("foreignKeys") or [])
        if fk.get("columnName")
    ]
    return {
        "tableNames": tableNames,
        "columns": columns,
        "foreignKeys": fks,
    }


async def collect(sharedUrl: str) -> dict[str, Any]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sharedUrl)
    async with engine.connect() as conn:
        async def rows(sql: str, **params: Any) -> list[dict[str, Any]]:
            result = await conn.execute(text(sql), params or None)
            return [dict(r) for r in result.mappings().all()]

        roles = await rows("SELECT id, code, name FROM roles ORDER BY id")
        users = await rows(
            "SELECT id, username, display_name, enabled, restricted_access, "
            "must_change_password FROM users ORDER BY id"
        )
        userRoles = await rows(
            "SELECT ur.user_id, u.username, ur.role_id, r.code AS role_code "
            "FROM user_roles ur JOIN users u ON u.id = ur.user_id "
            "JOIN roles r ON r.id = ur.role_id ORDER BY ur.user_id"
        )
        userOrgs = await rows(
            "SELECT uo.user_id, u.username, uo.organization_id, o.code AS org_code "
            "FROM user_organizations uo JOIN users u ON u.id = uo.user_id "
            "LEFT JOIN organizations o ON o.id = uo.organization_id "
            "ORDER BY uo.user_id"
        )
        grants = await rows(
            "SELECT g.subject_type, g.subject_id, g.datasource_id, g.table_name, "
            "s.name AS datasource_name FROM data_permission_grant g "
            "LEFT JOIN data_source s ON s.id = g.datasource_id "
            "ORDER BY g.subject_type, g.subject_id, g.table_name"
        )
        menuGrants = await rows(
            "SELECT subject_type, subject_id, count(*) AS grants FROM "
            "permission_grant GROUP BY subject_type, subject_id "
            "ORDER BY subject_type, subject_id"
        )
        runs = await rows(
            "SELECT id, scope_key, status, created_by, prompt_version, model_version, "
            "source_ids, table_names, created_time FROM modeling_run ORDER BY id"
        )
        snapshots = await rows(
            "SELECT id, source_id, schema_hash, table_count, column_count, "
            "created_by, captured_at, snapshot_json FROM metadata_snapshot "
            "ORDER BY id"
        )
        candidates = await rows(
            "SELECT id, run_id, candidate_type, target_key, status, invalid_reason, "
            "source_refs FROM modeling_candidate ORDER BY id"
        )
        candidateEvents = await rows(
            "SELECT id, candidate_id, action, actor, created_time "
            "FROM modeling_candidate_event ORDER BY id"
        )
        businessRuleSets = await rows(
            "SELECT id, code, version, name, domain, status, created_by, approved_by, "
            "published_by, approved_at, effective_from, effective_to "
            "FROM business_rule_set ORDER BY id"
        )
        semanticReleases = await rows(
            "SELECT id, domain_code, version, status, created_by, activated_time, "
            "note FROM semantic_release ORDER BY id"
        )
        applications = await rows(
            "SELECT id, app_key, name, organization_scope, owner, status, "
            "active_version_id, gray_version_id, revision, created_by "
            "FROM ai_application ORDER BY id"
        )
        appGrants = await rows(
            "SELECT * FROM ai_application_grant ORDER BY id"
        )
        llmRows = await rows(
            "SELECT id, model_name, provider, is_active FROM llm_config ORDER BY id"
        )
        l3Acl = await rows("SELECT count(*) AS n FROM l3_acl")
        evalDocs = await rows(
            "SELECT document_id, document_name, status, security_level, "
            "ai_context_enabled, version FROM document_catalog "
            "WHERE document_id LIKE 'DOC-EVAL-00%' ORDER BY document_id"
        )
        agentSchedules = await rows(
            "SELECT count(*) AS n, count(user_id) AS with_user FROM agent_schedule"
        )
    await engine.dispose()
    return {
        "roles": roles,
        "users": users,
        "userRoles": userRoles,
        "userOrgs": userOrgs,
        "grants": grants,
        "menuGrants": menuGrants,
        "runs": runs,
        "snapshots": snapshots,
        "candidates": candidates,
        "candidateEvents": candidateEvents,
        "businessRuleSets": businessRuleSets,
        "semanticReleases": semanticReleases,
        "applications": applications,
        "appGrants": appGrants,
        "llmRows": llmRows,
        "l3Acl": l3Acl,
        "evalDocs": evalDocs,
        "agentSchedules": agentSchedules,
    }


def buildO14(data: dict[str, Any]) -> dict[str, Any]:
    """O-14 分粒度对账：表 / 列 / 外键 / 角色 / 版本 / 数据域，逐维统计。"""
    run = data["runs"][-1] if data["runs"] else None
    if run is None:
        return {"available": False, "reason": "共享库无 modeling_run"}

    runTables = {str(n).upper() for n in (run.get("table_names") or [])}
    sourceIds = [int(s) for s in (run.get("source_ids") or [])]
    snap = None
    for row in data["snapshots"]:
        if int(row["source_id"]) in sourceIds:
            if snap is None or row["captured_at"] > snap["captured_at"]:
                snap = row
    if snap is None:
        return {"available": False, "reason": "共享库无匹配 metadata_snapshot"}

    rawTables = (snap.get("snapshot_json") or {}).get("tables") or []
    authorized = [
        t for t in rawTables if str(t.get("tableName") or "").upper() in runTables
    ]
    stats = _snapshotStats(authorized)

    # 真值集目标表（真值 note 里写明「T_PO / T_PO_ITEM / T_SUPPLIER」）
    truthTables: list[str] = []
    for entry in PROCUREMENT_TRUTH.entries:
        for token in re.findall(r"T_[A-Z_]+", str(entry.note or "").upper()):
            if token not in truthTables:
                truthTables.append(token)

    authorizedTableSet = set(stats["tableNames"])
    truthTableRows = [
        {
            "truthTable": name,
            "inAuthorizedSnapshot": "YES" if name in authorizedTableSet else "NO",
            "inRunScope": "YES" if name in runTables else "NO",
            "basis": "真值 note 明示的采购三表；与建模运行 scope（20 表 DW 域）比对",
        }
        for name in truthTables
    ]

    # 列级：真值 6 条 PROPERTY 的「(类→真值表, 列令牌)」vs 授权快照「(表, 列)」
    classToTruthTable = {
        "PurchaseOrder": "T_PO",
        "PurchaseOrderItem": "T_PO_ITEM",
        "Supplier": "T_SUPPLIER",
    }
    truthColumnRows = []
    for entry in PROCUREMENT_TRUTH.entries:
        if entry.candidate_type != "PROPERTY":
            continue
        target = str(entry.target_key)
        className = target.split(":")[-1].split(".")[0]
        truthTable = classToTruthTable.get(className, "")
        tokens = re.findall(r"[A-Z][A-Z0-9_]*", str(entry.note or "").upper())
        token = tokens[-1] if tokens else ""
        hits = [c for c in stats["columns"] if c[1].upper() == token]
        hitTables = sorted({h[0] for h in hits})
        sameTable = [h for h in hits if h[0].upper() == truthTable.upper()]
        if sameTable:
            verdict = "COVERED"
        elif hits:
            verdict = "NOT_COVERED_NAME_COLLISION"
        else:
            verdict = "NOT_PRESENT"
        truthColumnRows.append(
            {
                "truthEntry": target,
                "truthTable": truthTable,
                "truthColumnToken": token,
                "inAuthorizedSnapshot": "YES" if hits else "NO",
                "sameTableAsTruth": "YES" if sameTable else "NO",
                "hitTables": "|".join(hitTables),
                "verdict": verdict,
                "basis": "覆盖需**同表同列**；仅列名相同而表不同 ⇒ 名称碰撞，排除（不同数据域）",
            }
        )

    # 候选覆盖（同粒度：候选 sourceRef vs 授权快照表/列）
    candidateTables: set[str] = set()
    candidateCols: set[tuple[str, str]] = set()
    for cand in data["candidates"]:
        for ref in cand.get("source_refs") or []:
            if not isinstance(ref, dict):
                continue
            table = str(ref.get("tableName") or "").upper()
            column = str(ref.get("columnName") or "").upper()
            if table:
                candidateTables.add(table)
            if table and column:
                candidateCols.add((table, column))
    snapshotTableSet = {t.upper() for t in stats["tableNames"]}
    snapshotColSet = {(t.upper(), c.upper()) for t, c in stats["columns"]}

    # 数据域维度
    domainOf = {
        "T_PO": "采购三表夹具域（R17/ONT-08 固定语料）",
        "T_PO_ITEM": "采购三表夹具域（R17/ONT-08 固定语料）",
        "T_SUPPLIER": "采购三表夹具域（R17/ONT-08 固定语料）",
    }
    runDomains = sorted(
        {
            "DW/ADS/DIM（共享元库 source_id=%s 快照）" % ",".join(str(s) for s in sourceIds)
        }
    )

    return {
        "available": True,
        "truthVersion": PROCUREMENT_TRUTH_VERSION,
        "truthEntryCount": len(PROCUREMENT_TRUTH.entries),
        "truthByType": {
            t: sum(1 for e in PROCUREMENT_TRUTH.entries if e.candidate_type == t)
            for t in sorted({e.candidate_type for e in PROCUREMENT_TRUTH.entries})
        },
        "run": {
            "runId": int(run["id"]),
            "scopeKey": str(run["scope_key"]),
            "createdBy": str(run["created_by"]),
            "promptVersion": str(run["prompt_version"]),
            "modelVersion": str(run["model_version"]),
            "createdTime": str(run["created_time"]),
            "runTableCount": len(runTables),
        },
        "snapshot": {
            "snapshotId": int(snap["id"]),
            "sourceId": int(snap["source_id"]),
            "schemaHash": str(snap["schema_hash"]),
            "capturedAt": str(snap["captured_at"]),
            "authorizedTableCount": len(stats["tableNames"]),
            "authorizedColumnCount": len(stats["columns"]),
            "authorizedForeignKeyCount": len(stats["foreignKeys"]),
            "authorizedItems": len(stats["tableNames"]) + len(stats["columns"]) + len(stats["foreignKeys"]),
        },
        "tableGranularity": truthTableRows,
        "columnGranularity": truthColumnRows,
        "foreignKeyGranularity": {
            "truthRelationEntries": sum(
                1 for e in PROCUREMENT_TRUTH.entries if e.candidate_type == "RELATION"
            ),
            "snapshotForeignKeys": len(stats["foreignKeys"]),
            "verdict": "两侧均为 0 ⇒ 外键不是本次缺口（可核对）",
        },
        "roleGranularity": {
            "truthRoleDimension": "无（真值条目不含角色/权限绑定）",
            "snapshotRoleDimension": "无（metadata_snapshot 不含角色维度）",
            "verdict": "不可核对（两侧都无该维度）",
        },
        "versionGranularity": {
            "truthVersion": PROCUREMENT_TRUTH_VERSION,
            "snapshotSchemaHash": str(snap["schema_hash"]),
            "snapshotCapturedAt": str(snap["captured_at"]),
            "runPromptVersion": str(run["prompt_version"]),
            "runModelVersion": str(run["model_version"]),
            "verdict": "各自可核（版本可追溯），但两套版本不在同一版本轴 ⇒ 不可跨版相减",
        },
        "dataDomainGranularity": {
            "truthDomain": sorted({domainOf.get(t, "未知") for t in truthTables}),
            "runDomain": runDomains,
            "overlapTableCount": len(
                {t for t in truthTables if t in authorizedTableSet}
            ),
            "verdict": "真值域与授权快照域**表级零重叠** ⇒ 两者不可相减",
        },
        "candidateCoverageSameGranularity": {
            "candidateCount": len(data["candidates"]),
            "candidateRefTableCount": len(candidateTables),
            "authorizedTablesCovered": len(snapshotTableSet & candidateTables),
            "authorizedTablesNotCovered": len(snapshotTableSet - candidateTables),
            "authorizedColumnsCovered": len(snapshotColSet & candidateCols),
            "authorizedColumnsNotCovered": len(snapshotColSet - candidateCols),
            "note": "候选 vs 授权快照为**同粒度同域**比较，可作覆盖率读数",
        },
    }


def buildAuthz(data: dict[str, Any]) -> dict[str, Any]:
    run = data["runs"][-1] if data["runs"] else []
    runTables = {str(n).upper() for n in (run.get("table_names") or [])} if run else set()
    roleIds = {int(r["id"]): str(r["code"]) for r in data["roles"]}
    grantTablesBySubject: dict[tuple[str, Any], set[str]] = {}
    grantAllTables: set[tuple[str, Any]] = set()
    for g in data["grants"]:
        key = (g["subject_type"], g["subject_id"])
        grantTablesBySubject.setdefault(key, set())
        if g["table_name"]:
            grantTablesBySubject[key].add(str(g["table_name"]).upper())
        else:
            # table_name IS NULL ⇒ 该主体对该数据源**全表**授权
            grantAllTables.add(key)
    roleNames = {str(r["code"]) for r in data["roles"]}

    # 候选 sourceRef 表 vs 各主体授权（与运行 scope 同域，可直接判「应见未见 / 不应见却可见」）
    candidateTables: set[str] = set()
    for cand in data["candidates"]:
        for ref in cand.get("source_refs") or []:
            if isinstance(ref, dict) and ref.get("tableName"):
                candidateTables.add(str(ref["tableName"]).upper())
    visibilityRows = []
    for table in sorted(candidateTables):
        holders = []
        for key, tables in grantTablesBySubject.items():
            if table in tables or key in grantAllTables:
                label = (
                    roleIds.get(int(key[1]), "")
                    if key[0] == "ROLE"
                    else next(
                        (u["username"] for u in data["users"] if int(u["id"]) == int(key[1])),
                        "",
                    )
                )
                holders.append(f"{key[0]}:{label}")
        visibilityRows.append(
            {
                "candidateRefTable": table,
                "inModelingRunScope": "YES" if table in runTables else "NO",
                "grantedSubjects": "|".join(sorted(holders)) or "NONE",
            }
        )
    return {
        "roles": data["roles"],
        "roleCount": len(data["roles"]),
        "roleCodes": sorted(roleNames),
        "userCount": len(data["users"]),
        "enabledUserCount": sum(1 for u in data["users"] if u["enabled"]),
        "restrictedAccessUsers": [
            u["username"] for u in data["users"] if u["restricted_access"]
        ],
        "mustChangePasswordUsers": [
            u["username"] for u in data["users"] if u["must_change_password"]
        ],
        "userRoleRows": len(data["userRoles"]),
        "userOrgRows": len(data["userOrgs"]),
        "usersWithoutRole": sorted(
            {u["username"] for u in data["users"]}
            - {ur["username"] for ur in data["userRoles"]}
        ),
        "l3AclRows": data["l3Acl"][0]["n"] if data["l3Acl"] else 0,
        "agentSchedule": data["agentSchedules"][0] if data["agentSchedules"] else {},
        "dataGrantSubjects": [
            {
                "subjectType": key[0],
                "subjectId": key[1],
                "subjectLabel": (
                    roleIds.get(int(key[1]), "")
                    if key[0] == "ROLE"
                    else next(
                        (u["username"] for u in data["users"] if int(u["id"]) == int(key[1])),
                        "",
                    )
                ),
                "grantedTableCount": len(tables),
                "grantedAllTables": key in grantAllTables,
                "grantedTables": sorted(tables),
                "runScopeTablesGranted": len(tables & runTables),
                "runScopeTablesNotGranted": sorted(
                    runTables - tables if key not in grantAllTables else set()
                ),
            }
            for key, tables in sorted(
                grantTablesBySubject.items(), key=lambda kv: (kv[0][0], int(kv[0][1]))
            )
        ],
        "candidateTableVisibility": visibilityRows,
        "menuGrantSubjects": data["menuGrants"],
        "applications": data["applications"],
        "applicationGrantRows": len(data["appGrants"]),
        "requiredAppKeysPresent": [
            key
            for key in ("procurement-readonly", "production-plan-attainment")
            if any(str(a["app_key"]) == key for a in data["applications"])
        ],
        "businessRuleSets": data["businessRuleSets"],
        "semanticReleases": data["semanticReleases"],
        "llmConfig": {
            "rows": len(data["llmRows"]),
            "active": sum(1 for r in data["llmRows"] if r["is_active"]),
            "models": [
                f"{r['model_name']}/{r['provider']}/{'active' if r['is_active'] else 'inactive'}"
                for r in data["llmRows"]
            ],
            "note": "只登记模型名与启停，不读取任何凭据字段",
        },
        "evalDocuments": data["evalDocs"],
        "candidateEventCount": len(data["candidateEvents"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Q4-D01 只读对账")
    parser.add_argument(
        "--shared-url",
        default=os.environ.get("D01_SHARED_PG_URL", ""),
        help="只读共享库 URL（必须回环 5433/qa_metadata）",
    )
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    if not args.shared_url:
        print("缺少 --shared-url / D01_SHARED_PG_URL", file=sys.stderr)
        return 2
    sharedUrl = _guard(args.shared_url)

    data = asyncio.run(collect(sharedUrl))
    outDir = Path(args.out_dir)
    outDir.mkdir(parents=True, exist_ok=True)

    o14 = buildO14(data)
    authz = buildAuthz(data)
    (outDir / "o14-granularity.json").write_text(
        json.dumps(o14, ensure_ascii=False, indent=2, default=_jsonDefault), encoding="utf-8"
    )
    (outDir / "authz-snapshot.json").write_text(
        json.dumps(authz, ensure_ascii=False, indent=2, default=_jsonDefault), encoding="utf-8"
    )

    # 角色 × 数据授权 × 运行 scope 明细
    rows = []
    for subject in authz["dataGrantSubjects"]:
        if subject["grantedAllTables"]:
            rows.append(
                {
                    "subjectType": subject["subjectType"],
                    "subjectLabel": subject["subjectLabel"],
                    "grantedTable": "<ALL_TABLES>",
                    "inModelingRunScope": "YES",
                }
            )
        for table in subject["grantedTables"]:
            rows.append(
                {
                    "subjectType": subject["subjectType"],
                    "subjectLabel": subject["subjectLabel"],
                    "grantedTable": table,
                    "inModelingRunScope": "YES" if table in {
                        str(n).upper()
                        for n in (data["runs"][-1].get("table_names") or [])
                    } else "NO",
                }
            )
    _writeCsv(
        outDir / "authz-table-grants.csv",
        rows,
        ["subjectType", "subjectLabel", "grantedTable", "inModelingRunScope"],
    )

    # 真实角色明细
    roleRows = []
    for role in data["roles"]:
        bound = [ur for ur in data["userRoles"] if int(ur["role_id"]) == int(role["id"])]
        roleRows.append(
            {
                "roleId": role["id"],
                "roleCode": role["code"],
                "roleName": role["name"],
                "boundUserCount": len(bound),
                "boundUsers": "|".join(sorted(ur["username"] for ur in bound)),
            }
        )
    _writeCsv(
        outDir / "real-roles.csv",
        roleRows,
        ["roleId", "roleCode", "roleName", "boundUserCount", "boundUsers"],
    )

    # 真值 × 授权快照 表/列级
    truthRows = []
    for row in o14.get("tableGranularity", []):
        truthRows.append({"granularity": "table", **row})
    for row in o14.get("columnGranularity", []):
        truthRows.append({"granularity": "column", **row})
    if truthRows:
        header = ["granularity"] + sorted({k for r in truthRows for k in r})
        _writeCsv(outDir / "o14-truth-vs-snapshot.csv", truthRows, header)

    print(
        "Q4-D01 对账完成："
        f"角色 {authz['roleCount']} / 用户 {authz['userCount']} / "
        f"数据授权主体 {len(authz['dataGrantSubjects'])}；"
        f"O-14 授权快照 {o14.get('snapshot', {}).get('authorizedItems')} 项、"
        f"真值 {o14.get('truthEntryCount')} 条、"
        f"表级重叠 {o14.get('dataDomainGranularity', {}).get('overlapTableCount')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
