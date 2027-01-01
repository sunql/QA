#!/usr/bin/env python3
"""Q4-C04 · 环境快照（只读）：0235 / 表数 / 菜单 / 5 域 / 发布数据 / 5433 只读对照。

- 5434 `qa_metadata_test_q4c04`：本包专用库（可写，本脚本只读）。
- 5433 `qa_metadata`：dev/prod 同库（**只读 SELECT**；不写）。
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

EVID = Path(
    os.environ.get(
        "Q4C04_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)

DEDICATED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C04_PG_PASSWORD", "") + "@localhost:5434/qa_metadata_test_q4c04"
SHARED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C04_PG_PASSWORD", "") + "@localhost:5433/qa_metadata"


async def snapshot(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        q = lambda sql: conn.fetchval(sql)  # noqa: E731
        menu_hidden = await conn.fetch("select code from menu_config where visible=false order by code")
        releases = await conn.fetch("select id, version, status, domain_code from semantic_release order by id")
        bo_rows = await conn.fetch(
            "select code, name, published_release_id from business_object order by code"
        )
        pub_exists = await q("select to_regclass('public.business_object_release_publication') is not null")
        rel_rows = await q("select count(*) from business_object_release_publication") if pub_exists else 0
        return {
            "database": await q("select current_database()"),
            "alembicVersion": await q("select version_num from alembic_version"),
            "publicTables": await q("select count(*) from information_schema.tables where table_schema='public'"),
            "businessObjects": len(bo_rows),
            "semanticReleases": len(releases),
            "relationTableExists": pub_exists,
            "relationRows": rel_rows,
            "publishedPointers": await q("select count(*) from business_object where published_release_id is not null"),
            "menuConfigRows": await q("select count(*) from menu_config"),
            "menuVisibleFalse": len(menu_hidden),
            "menuHiddenCodes": [r["code"] for r in menu_hidden],
            "users": await q("select count(*) from users"),
            "roles": await q("select count(*) from roles"),
            "dataPermissionGrant": await q("select count(*) from data_permission_grant"),
            "aiApplications": await q("select count(*) from ai_application"),
            "agentDefinitions": await q("select count(*) from agent_definition"),
            "copilotScenarios": await q("select count(*) from copilot_scenario"),
            "dataDomain": await q("select count(*) from data_domain"),
        }
    finally:
        await conn.close()


async def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    result = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "dedicated": await snapshot(DEDICATED_DSN),
        "shared5433ReadOnly": await snapshot(SHARED_DSN),
    }
    (EVID / "00-env-snapshot.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps({k: {"alembic": v["alembicVersion"], "tables": v["publicTables"], "menu": v["menuConfigRows"], "users": v["users"]} for k, v in result.items() if k != "capturedAt"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
