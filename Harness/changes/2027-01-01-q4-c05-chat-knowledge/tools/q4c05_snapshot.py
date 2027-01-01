#!/usr/bin/env python3
"""Q4-C05 · 环境快照（只读）：0235 / 表数 / 菜单 / 知识数据 / 5433 只读对照。

- 5434 `qa_metadata_test_q4c05`：本包专用库（可写，本脚本只读）。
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
        "Q4C05_EVIDENCE_DIR",
        str(Path(__file__).resolve().parents[1] / "evidence"),
    )
)

DEDICATED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C05_PG_PASSWORD", "") + "@localhost:5434/qa_metadata_test_q4c05"
SHARED_DSN = "postgresql://qa_user:" + os.environ.get("Q4C05_PG_PASSWORD", "") + "@localhost:5433/qa_metadata"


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
            "documentCatalog": await q("select count(*) from document_catalog"),
            "documentVersion": await q("select count(*) from document_version"),
            "documentBlock": await q("select count(*) from document_block"),
            "documentParseRun": await q("select count(*) from document_parse_run"),
            "wikiPage": await q("select count(*) from wiki_page"),
            "wikiCategory": await q("select count(*) from wiki_category"),
            "wikiOntologyLink": await q("select count(*) from wiki_ontology_link"),
            "knowledgeClaim": await q("select count(*) from knowledge_claim"),
            "knowledgeConflict": await q("select count(*) from knowledge_conflict"),
            "structureSuggestion": await q("select count(*) from structure_suggestion"),
            "retrievalEvalRun": await q("select count(*) from retrieval_eval_run"),
            "contractClauseCandidate": await q("select count(*) from contract_clause_candidate"),
            "documentRelationCandidate": await q("select count(*) from document_entity_relation_candidate"),
            "wikiImportTask": await q("select count(*) from wiki_import_task"),
            "sessionMessage": await q("select count(*) from session_message"),
            "sessionMessageWithCitations": await q("select count(*) from session_message where citations is not null"),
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
