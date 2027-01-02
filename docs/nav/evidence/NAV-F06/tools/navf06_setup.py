#!/usr/bin/env python3
"""NAV-F06 · 隔离库合成身份准备（仅写专用库 5434/qa_metadata_test_navf06）。

约束：
- DSN 必须含 `qa_metadata_test_navf06`；不触碰 5433 与其它测试库。
- 口令只从环境变量 NAVF06_PASSWORD 读取（由临时口令文件注入，不落盘/不进证据）。
- 身份授码集合沿用 C04 口径（业务/技术/双视角），并增补 po_chase / po_design /
  hidden_grant / revoke 四类核验身份。

用法：
  NAVF06_PASSWORD="$(cat /tmp/navf06_pw)" NAVF06_PG_PASSWORD=... \
    python3 -I navf06_setup.py
"""
from __future__ import annotations

import asyncio
import os
import sys

import asyncpg
import bcrypt

DSN = os.environ.get(
    "NAVF06_DSN",
    "postgresql://qa_user:"
    + os.environ.get("NAVF06_PG_PASSWORD", "")
    + "@localhost:5434/qa_metadata_test_navf06",
)
PASSWORD = os.environ.get("NAVF06_PASSWORD")
ROUNDS = 12

BUSINESS_ONLY = [
    "item.dataDomains",
    "item.businessObjects",
    "item.kpiCatalog",
    "item.objectWorkbench",
]
TECHNICAL_ONLY = [
    "item.localImport",
    "item.discoveryReview",
    "item.semanticRelease",
    "item.features",
    "item.entityMapping",
    "item.lineage",
    "item.dataQuality",
]
DATA_DUAL = ["item.home"] + BUSINESS_ONLY + TECHNICAL_ONLY + [
    "item.ontology",
    "item.ontologyProperties",
]
PO_CHASE = ["item.procurementChase"]
PO_DESIGN = ["item.aiApplications"]
REVOKE_START = ["item.chat", "item.businessObjects", "item.kpiCatalog"]
# 存量 17 有效隐藏（含设计基线 7 中存量可见的 procurementBindings） + 3 退役墓碑
HIDDEN_GRANT = [
    "item.changePassword",
    "item.dataQualityGenerate",
    "item.dataQualityReport",
    "item.dataQualityRuleParams",
    "item.kpiGovernance",
    "item.opsDashboard",
    "item.procurementBindings",
    "item.procurementKnowledge",
    "item.procurementRfq",
    "item.researchCompare",
    "item.researchSession",
    "item.retrievalEval",
    "item.wikiConflicts",
    "item.wikiCoverage",
    "item.wikiGraph",
    "item.wikiImport",
    "item.wikiPages",
    "item.wikiSuggestions",
    "item.supplier360",
    "item.supplierRisk",
    "item.reports",
]


def _assert_dedicated() -> None:
    if "qa_metadata_test_navf06" not in DSN:
        raise SystemExit("拒绝执行：DSN 未指向专用库 qa_metadata_test_navf06")


async def upsert_user(conn: asyncpg.Connection, username: str, display: str, role: str, grants: list[str]) -> dict:
    pwdHash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=ROUNDS)).decode()
    await conn.execute(
        """
        insert into users (username, display_name, enabled, password_hash,
                           must_change_password, restricted_access)
        values ($1, $2, true, $3, false, false)
        on conflict (username) do update
           set password_hash = excluded.password_hash,
               enabled = true,
               must_change_password = false,
               restricted_access = false
        """,
        username,
        display,
        pwdHash,
    )
    userId = await conn.fetchval("select id from users where username=$1", username)
    roleId = await conn.fetchval("select id from roles where code=$1", role)
    if roleId is None:
        raise SystemExit(f"角色码不存在：{role}")
    await conn.execute("delete from user_roles where user_id=$1", userId)
    await conn.execute(
        "insert into user_roles (user_id, role_id) values ($1, $2) on conflict do nothing",
        userId,
        roleId,
    )
    await conn.execute(
        "delete from permission_grant where subject_type='USER' and subject_id=$1", userId
    )
    for code in grants:
        await conn.execute(
            "insert into permission_grant (subject_type, subject_id, menu_code) values ('USER', $1, $2) on conflict do nothing",
            userId,
            code,
        )
    return {"username": username, "id": userId, "role": role, "grants": len(grants)}


async def main() -> int:
    _assert_dedicated()
    if not PASSWORD:
        raise SystemExit("缺少环境变量 NAVF06_PASSWORD")

    identities = [
        ("navf06_admin", "NAV-F06 合成全权", "admin", []),
        ("navf06_biz", "NAV-F06 合成业务视角", "user", BUSINESS_ONLY),
        ("navf06_tech", "NAV-F06 合成技术视角", "user", TECHNICAL_ONLY),
        ("navf06_dual", "NAV-F06 合成双视角", "user", DATA_DUAL),
        ("navf06_none", "NAV-F06 合成无授权", "user", []),
        ("navf06_po_chase", "NAV-F06 合成仅催货", "user", PO_CHASE),
        ("navf06_po_design", "NAV-F06 合成仅设计", "user", PO_DESIGN),
        ("navf06_hidden_grant", "NAV-F06 合成隐藏授权", "user", HIDDEN_GRANT),
        ("navf06_revoke", "NAV-F06 合成撤权刷新", "user", REVOKE_START),
    ]
    conn = await asyncpg.connect(DSN)
    try:
        out = []
        for username, display, role, grants in identities:
            out.append(await upsert_user(conn, username, display, role, grants))
        menu = await conn.fetchval("select count(*) from menu_config")
        hidden = await conn.fetchval("select count(*) from menu_config where visible=false")
        ver = await conn.fetchval("select version_num from alembic_version limit 1")
        print(f"ok dedicated=qa_metadata_test_navf06 alembic={ver} menu={menu} hidden={hidden}")
        for row in out:
            print(f"  {row['username']} id={row['id']} role={row['role']} directGrants={row['grants']}")
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
