#!/usr/bin/env python3
"""Q4-C06 · 环境快照（只读）：0235 / 表数 / 菜单 / 配置数据 / 5433 只读对照。

- 5434 `qa_metadata_test_q4c06`：本包专用库（可写，本脚本只读）。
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
        "Q4C06_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)

DEDICATED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C06_PG_PASSWORD", "") + "@localhost:5434/qa_metadata_test_q4c06"
SHARED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C06_PG_PASSWORD", "") + "@localhost:5433/qa_metadata"


async def snapshot(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        q = lambda sql: conn.fetchval(sql)  # noqa: E731
        menu_hidden = await conn.fetch("select code from menu_config where visible=false order by code")
        return {
            "database": await q("select current_database()"),
            "alembicVersion": await q("select version_num from alembic_version"),
            "publicTables": await q("select count(*) from information_schema.tables where table_schema='public'"),
            "menuConfigRows": await q("select count(*) from menu_config"),
            "menuVisibleFalse": len(menu_hidden),
            "menuHiddenCodes": [r["code"] for r in menu_hidden],
            "users": await q("select count(*) from users"),
            "roles": await q("select count(*) from roles"),
            "datasource": await q("select count(*) from data_source"),
            "llmConfig": await q("select count(*) from llm_config"),
            "embeddingProvider": await q("select count(*) from embedding_provider"),
            "systemConfig": await q("select count(*) from system_config"),
            "systemDictionaryItem": await q("select count(*) from system_dictionary_item"),
            "workflowDefinition": await q("select count(*) from workflow_definition"),
            "workflowInstance": await q("select count(*) from workflow_instance"),
            "workflowStep": await q("select count(*) from workflow_step"),
            "auditLog": await q("select count(*) from audit_log"),
            "agentToolConfig": await q("select count(*) from agent_tool_config"),
            "organization": await q("select count(*) from organizations"),
            "permissionGrant": await q("select count(*) from permission_grant"),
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
