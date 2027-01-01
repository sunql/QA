#!/usr/bin/env python3
"""Q4-C01 · 环境快照（只读）：0235 迁移版本 / 表数 / 菜单快照 / 发布数据现状。

- 5434 `qa_metadata_test_q4c01`：本包专用库（可写，但本脚本只读）。
- 5433 `qa_metadata`：dev/prod 同库（**只读 SELECT**；不写）。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone

import asyncpg

Q4C01_DSN = f"postgresql://qa_user:{os.environ.get('Q4C01_PG_PASSWORD', '')}@localhost:5434/qa_metadata_test_q4c01"
SHARED_DSN = f"postgresql://qa_user:{os.environ.get('Q4C01_PG_PASSWORD', '')}@localhost:5433/qa_metadata"


async def snapshot(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        q = lambda sql: conn.fetchval(sql)  # noqa: E731
        menuHidden = await conn.fetch(
            "select code from menu_config where visible=false order by code"
        )
        releases = await conn.fetch(
            "select id, version, status, domain_code from semantic_release order by id"
        )
        boRows = await conn.fetch(
            "select code, name, primary_domain_id, published_release_id "
            "from business_object order by code"
        )
        pubExists = await q(
            "select to_regclass('public.business_object_release_publication') is not null"
        )
        relRows = 0
        if pubExists:
            relRows = await q("select count(*) from business_object_release_publication")
        return {
            "database": (await q("select current_database()")),
            "alembicVersion": await q("select version_num from alembic_version"),
            "publicTables": await q(
                "select count(*) from information_schema.tables where table_schema='public'"
            ),
            "businessObjects": len(boRows),
            "semanticReleases": len(releases),
            "relationTableExists": pubExists,
            "relationRows": relRows,
            "publishedPointers": await q(
                "select count(*) from business_object where published_release_id is not null"
            ),
            "menuConfigRows": await q("select count(*) from menu_config"),
            "menuVisibleFalse": len(menuHidden),
            "menuHiddenCodes": [r["code"] for r in menuHidden],
            "users": await q("select count(*) from users"),
            "roles": await q("select count(*) from roles"),
            "releaseRows": [
                {
                    "id": r["id"],
                    "version": r["version"],
                    "status": r["status"],
                    "domain": r["domain_code"],
                }
                for r in releases
            ],
            "objectPublish": {
                r["code"]: r["published_release_id"] for r in boRows
            },
        }
    finally:
        await conn.close()


async def main() -> int:
    result = {
        "capturedAt": datetime.now(timezone.utc).isoformat(),
        "dedicated": await snapshot(Q4C01_DSN),
        "shared5433ReadOnly": await snapshot(SHARED_DSN),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
