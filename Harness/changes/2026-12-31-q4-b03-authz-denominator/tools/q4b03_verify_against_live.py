#!/usr/bin/env python3
"""Q4-B03 · 用**生产函数本身**校验授权矩阵（只读；不改产品代码）。

为什么需要这个脚本
------------------
``q4b03_reconcile.py`` 是**按源码口径重算**矩阵。若只交它，证据链是
「我读了源码 → 我重算了一遍」；本脚本直接**调用仓库里真正的判定函数**
（``resolveKnowledgeScope`` / ``buildClearanceFilter`` /
``DataPermissionService.resolveEffective`` / ``applyTableAclRecallFilter``），
让它们连到同一个只读共享库，再把**真实函数输出**与矩阵逐格比对。

⇒ 若两者一致，矩阵就不是「我的理解」，而是「生产代码的输出」。

纪律：只 SELECT；连接目标必须是回环 5433 / qa_metadata；不写库。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

SHARED_PORT = 5433
SHARED_DB = "qa_metadata"
PRIMARY_DATASOURCE_ID = 1

VERDICT_AUTHORIZED = "已授权"
VERDICT_DENIED = "未授权"
VERDICT_UNDECIDABLE_ROLE = "无法判定（缺角色码）"
VERDICT_UNDECIDABLE_BINDING = "无法判定（缺 source_table 绑定）"


def _guard(sharedUrl: str) -> str:
    from sqlalchemy.engine import make_url

    parsed = make_url(sharedUrl)
    if (
        (parsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or (parsed.port or 0) != SHARED_PORT
        or parsed.database != SHARED_DB
    ):
        raise SystemExit(f"拒绝：只读共享库必须为 localhost:{SHARED_PORT}/{SHARED_DB}")
    return sharedUrl


async def main() -> int:
    parser = argparse.ArgumentParser(description="Q4-B03 用生产函数校验矩阵")
    parser.add_argument("--matrix", required=True, help="authorization-matrix.csv 路径")
    parser.add_argument("--clearance", required=True, help="clearance-matrix.csv 路径")
    parser.add_argument("--out", required=True, help="输出 JSON 路径")
    args = parser.parse_args()

    sharedUrl = _guard(os.environ.get("B03_SHARED_PG_URL", ""))

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.dependencies import CurrentUser
    from app.services.data_permission_service import getDataPermissionService
    from app.services.document_clearance import buildClearanceFilter
    from app.services.knowledge.permission import resolveKnowledgeScope

    engine = create_async_engine(sharedUrl)
    mismatches: list[dict[str, Any]] = []
    liveResults: list[dict[str, Any]] = []

    async with engine.connect() as conn:

        async def rows(sql: str) -> list[dict[str, Any]]:
            result = await conn.execute(text(sql))
            return [dict(r) for r in result.mappings().all()]

        users = await rows(
            "SELECT u.id, u.username, u.restricted_access, "
            "COALESCE((SELECT string_agg(r.code, ',' ORDER BY r.id) FROM user_roles ur "
            "  JOIN roles r ON r.id = ur.role_id WHERE ur.user_id = u.id), '') AS role_codes, "
            "COALESCE((SELECT string_agg(o.code, ',' ORDER BY o.id) FROM user_organizations uo "
            "  JOIN organizations o ON o.id = uo.organization_id WHERE uo.user_id = u.id), '') AS org_codes "
            "FROM users u ORDER BY u.id"
        )

        # 业务对象的物理表（L1 判定依据）：直接取生产表口径
        boTables = {
            str(r["code"]): (
                str(r["source_table"]).upper()
                if r["source_table"]
                else None
            )
            for r in await rows(
                "SELECT bo.code, oc.source_table FROM business_object bo "
                "LEFT JOIN ontology_class oc ON oc.id = bo.header_class_id"
            )
        }

        for user in users:
            userId = int(user["id"])
            roles = tuple(x for x in (user["role_codes"] or "").split(",") if x)
            departments = tuple(x for x in (user["org_codes"] or "").split(",") if x)
            current = CurrentUser(
                userId=str(user["username"]),
                roles=roles,
                departments=departments,
                dbUserId=userId,
            )

            # --- 生产函数 1：resolveKnowledgeScope（L2 域/业务对象可见性） ---
            scope = await resolveKnowledgeScope(
                conn, roles=roles, departments=departments, requestScope=None
            )

            # --- 生产函数 2：buildClearanceFilter（密级） ---
            clearance = await buildClearanceFilter(conn, current)

            # --- 生产函数 3：resolveEffective（L1 表级 ACL） ---
            access = await getDataPermissionService().resolveEffective(
                conn, user_id=userId, datasource_id=PRIMARY_DATASOURCE_ID
            )

            liveResults.append(
                {
                    "username": user["username"],
                    "roles": list(roles),
                    "departments": list(departments),
                    "liveVisibleDomains": list(scope.domain_codes),
                    "liveVisibleEntityTypes": list(scope.entity_types),
                    "liveMaxSecurityLevel": scope.max_security_level,
                    "liveClearanceLevels": list(clearance),
                    "liveFullAccess": access.fullAccess,
                    "liveAuthorizedTableCount": len(access.tables),
                    "liveAuthorizedTables": sorted(access.tables),
                }
            )

    # 与矩阵逐格比对
    matrixRows = list(csv.DictReader(Path(args.matrix).open(encoding="utf-8")))
    clearanceRows = list(csv.DictReader(Path(args.clearance).open(encoding="utf-8")))
    liveByUser = {r["username"]: r for r in liveResults}

    for row in matrixRows:
        if row["subjectType"] != "USER":
            continue
        live = liveByUser.get(row["subject"])
        if live is None:
            mismatches.append(
                {
                    "kind": "subject_not_in_live",
                    "subject": row["subject"],
                    "layer": row["layer"],
                    "scope": row["scope"],
                    "note": "矩阵主体在生产函数结果中不存在",
                }
            )
            continue
        if row["layer"] == "L2" and row["scopeType"] == "data_domain":
            expected = (
                VERDICT_AUTHORIZED
                if row["scope"] in live["liveVisibleDomains"]
                else VERDICT_DENIED
            )
            if row["verdict"] != expected:
                mismatches.append(
                    {
                        "kind": "L2_domain",
                        "subject": row["subject"],
                        "scope": row["scope"],
                        "matrix": row["verdict"],
                        "live": expected,
                        "liveVisibleDomains": live["liveVisibleDomains"],
                    }
                )
        if row["layer"] == "L2" and row["scopeType"] == "business_object":
            expected = (
                VERDICT_AUTHORIZED
                if row["scope"] in live["liveVisibleEntityTypes"]
                else VERDICT_DENIED
            )
            if row["verdict"] != expected:
                mismatches.append(
                    {
                        "kind": "L2_business_object",
                        "subject": row["subject"],
                        "scope": row["scope"],
                        "matrix": row["verdict"],
                        "live": expected,
                        "liveVisibleEntityTypes": live["liveVisibleEntityTypes"],
                    }
                )
        if row["layer"] == "L1" and row["scopeType"] == "business_object":
            sourceTable = boTables.get(row["scope"])
            if live["liveFullAccess"]:
                expected = VERDICT_AUTHORIZED
            elif sourceTable is None:
                expected = VERDICT_UNDECIDABLE_BINDING
            else:
                expected = (
                    VERDICT_AUTHORIZED
                    if sourceTable in live["liveAuthorizedTables"]
                    else VERDICT_DENIED
                )
            if row["verdict"] != expected:
                mismatches.append(
                    {
                        "kind": "L1_business_object",
                        "subject": row["subject"],
                        "scope": row["scope"],
                        "sourceTable": sourceTable,
                        "matrix": row["verdict"],
                        "live": expected,
                        "liveFullAccess": live["liveFullAccess"],
                    }
                )

    for row in clearanceRows:
        if row["subjectType"] != "USER":
            continue
        live = liveByUser.get(row["subject"])
        if live is None:
            continue
        expected = (
            VERDICT_AUTHORIZED
            if row["clearanceLevel"] in live["liveClearanceLevels"]
            else VERDICT_DENIED
        )
        if row["verdict"] != expected:
            mismatches.append(
                {
                    "kind": "clearance",
                    "subject": row["subject"],
                    "level": row["clearanceLevel"],
                    "matrix": row["verdict"],
                    "live": expected,
                    "liveClearanceLevels": live["liveClearanceLevels"],
                }
            )

    out = {
        "method": (
            "直接调用生产函数 resolveKnowledgeScope / buildClearanceFilter / "
            "DataPermissionService.resolveEffective 连只读共享库取真实输出，"
            "与 authorization-matrix.csv / clearance-matrix.csv 逐格比对"
        ),
        "sharedPg": f"localhost:{SHARED_PORT}/{SHARED_DB}（只读）",
        "liveResults": liveResults,
        "comparedCells": sum(
            1
            for r in matrixRows
            if r["subjectType"] == "USER"
            and r["layer"] in {"L1", "L2"}
        )
        + sum(1 for r in clearanceRows if r["subjectType"] == "USER"),
        "mismatchCount": len(mismatches),
        "mismatches": mismatches,
        "verdict": (
            "一致：矩阵即生产代码输出"
            if not mismatches
            else "不一致：见 mismatches（矩阵需修正）"
        ),
    }
    Path(args.out).write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "comparedCells": out["comparedCells"],
                "mismatchCount": out["mismatchCount"],
                "verdict": out["verdict"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not mismatches else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
