"""Q4-A05 · 冻结候选/配置/数据快照/角色/模型/规则/文档版本（只读取证）。

纪律：
- 对共享 5433 只执行 SELECT；对隔离 5434 只读 SUMMARY；
- 不输出任何密钥/密文/口令；
- 结果写 JSON（证据用）。

用法（从 ``backend/``）::

    .venv/bin/python <this-file> --out <path.json>
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from pathlib import Path

import asyncpg

REPO_ROOT = Path(__file__).resolve().parents[4]


def _envDatabaseUrl() -> tuple[str, str]:
    """从 ``backend/.env`` 读 ``DATABASE_URL``（含口令，**不打印**）⇒ (user, password)。"""
    envPath = REPO_ROOT / "backend" / ".env"
    url = ""
    if envPath.is_file():
        for line in envPath.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
                break
    if not url:
        raise SystemExit("读不到 backend/.env 的 DATABASE_URL（口令不入库，请设置 A05_SOURCE_DB_URL / A05_TARGET_DB_URL）")
    credentials = url.split("://", 1)[1].split("@", 1)[0]
    user, _, password = credentials.partition(":")
    return user, password


def _defaultUrls() -> tuple[str, str]:
    user, password = _envDatabaseUrl()
    return (
        f"postgresql://{user}:{password}@localhost:5433/qa_metadata",
        f"postgresql://{user}:{password}@localhost:5434/qa_metadata_test_q4a05",
    )


SOURCE_URL = os.environ.get("A05_SOURCE_DB_URL", "")
TARGET_URL = os.environ.get("A05_TARGET_DB_URL", "")


def _sha256File(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        ).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        return f"unknown ({type(exc).__name__})"


async def _sharedFacts() -> dict:
    conn = await asyncpg.connect(SOURCE_URL)
    try:
        facts: dict = {}
        facts["alembic_version"] = await conn.fetchval(
            "SELECT version_num FROM alembic_version"
        )
        rule = await conn.fetchrow(
            "SELECT id, code, version, status, created_by, approved_by, published_by, "
            "effective_from, effective_to, digest, approved_digest "
            "FROM business_rule_set WHERE code = 'PROCUREMENT_LINE_JUDGEMENT' ORDER BY id LIMIT 1"
        )
        facts["business_rule_set"] = (
            {
                "id": rule["id"],
                "code": rule["code"],
                "version": rule["version"],
                "status": rule["status"],
                "created_by": rule["created_by"],
                "approved_by": rule["approved_by"],
                "published_by": rule["published_by"],
                "effective_from": str(rule["effective_from"]),
                "effective_to": str(rule["effective_to"]),
                "digest": rule["digest"],
                "approved_digest": rule["approved_digest"],
            }
            if rule
            else None
        )
        facts["counts"] = {
            "business_rule_set": await conn.fetchval("SELECT count(*) FROM business_rule_set"),
            "llm_config_total": await conn.fetchval("SELECT count(*) FROM llm_config"),
            "llm_config_active": await conn.fetchval(
                "SELECT count(*) FROM llm_config WHERE is_active"
            ),
            "roles": await conn.fetchval("SELECT count(*) FROM roles"),
            "users": await conn.fetchval("SELECT count(*) FROM users"),
            "semantic_release": await conn.fetchval("SELECT count(*) FROM semantic_release"),
            "business_object": await conn.fetchval("SELECT count(*) FROM business_object"),
            "ontology_class": await conn.fetchval("SELECT count(*) FROM ontology_class"),
            "document_catalog": await conn.fetchval("SELECT count(*) FROM document_catalog"),
            "document_entity_relation": await conn.fetchval(
                "SELECT count(*) FROM document_entity_relation"
            ),
            "menu_config": await conn.fetchval("SELECT count(*) FROM menu_config"),
        }
        facts["roles"] = [
            row["code"] for row in await conn.fetch("SELECT code FROM roles ORDER BY code")
        ]
        facts["llm_config_active"] = [
            {
                "id": row["id"],
                "model_name": row["model_name"],
                "provider": row["provider"],
                "api_endpoint": row["api_endpoint"],
                "capability_type": row["capability_type"],
                "cost_per_1k_input": float(row["cost_per_1k_input"]),
                "cost_per_1k_output": float(row["cost_per_1k_output"]),
            }
            for row in await conn.fetch(
                "SELECT id, model_name, provider, api_endpoint, capability_type, "
                "cost_per_1k_input, cost_per_1k_output FROM llm_config "
                "WHERE is_active ORDER BY id"
            )
        ]
        facts["system_config_llm"] = {
            row["key"]: row["value"]
            for row in await conn.fetch(
                "SELECT key, value FROM system_config WHERE key LIKE 'LLM%' ORDER BY key"
            )
        }
        facts["semantic_release"] = [
            {
                "id": row["id"],
                "version": row["version"],
                "status": row["status"],
                "manifest_hash": row["manifest_hash"],
            }
            for row in await conn.fetch(
                "SELECT id, version, status, manifest_hash FROM semantic_release ORDER BY id"
            )
        ]
        facts["document_catalog_keys"] = [
            {
                "document_id": row["document_id"],
                "document_type": row["document_type"],
                "status": row["status"],
                "ai_context_enabled": row["ai_context_enabled"],
            }
            for row in await conn.fetch(
                "SELECT document_id, document_type, status, ai_context_enabled "
                "FROM document_catalog WHERE document_id IN ('DOC-EVAL-001','POLICY-PROC-001')"
            )
        ]
        return facts
    finally:
        await conn.close()


async def _isolatedFacts() -> dict:
    conn = await asyncpg.connect(TARGET_URL)
    try:
        facts: dict = {
            "alembic_version": await conn.fetchval("SELECT version_num FROM alembic_version"),
            "public_tables": await conn.fetchval(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'"
            ),
            "llm_config_total": await conn.fetchval("SELECT count(*) FROM llm_config"),
            "llm_config_active": await conn.fetchval(
                "SELECT count(*) FROM llm_config WHERE is_active"
            ),
            "llm_config_models": [
                {
                    "id": row["id"],
                    "model_name": row["model_name"],
                    "api_endpoint": row["api_endpoint"],
                    "is_active": row["is_active"],
                }
                for row in await conn.fetch(
                    "SELECT id, model_name, api_endpoint, is_active FROM llm_config ORDER BY id"
                )
            ],
            "system_config_llm_allowlist": await conn.fetchval(
                "SELECT value FROM system_config WHERE key='LLM_CONTROLLED_DATA_ALLOWED_MODELS'"
            ),
            "document_catalog": [
                {
                    "document_id": row["document_id"],
                    "document_type": row["document_type"],
                    "status": row["status"],
                    "ai_context_enabled": row["ai_context_enabled"],
                }
                for row in await conn.fetch(
                    "SELECT document_id, document_type, status, ai_context_enabled "
                    "FROM document_catalog ORDER BY document_id"
                )
            ],
        }
        table = await conn.fetchval(
            "SELECT to_regclass('v14a05_proc.proc_order_line')"
        )
        facts["procurement_fixture_table_exists"] = bool(table)
        if table:
            facts["procurement_fixture_rows"] = await conn.fetchval(
                "SELECT count(*) FROM v14a05_proc.proc_order_line"
            )
        return facts
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    global SOURCE_URL, TARGET_URL
    parser = argparse.ArgumentParser(description="Q4-A05 基线冻结（只读取证）")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not SOURCE_URL or not TARGET_URL:
        defaultSource, defaultTarget = _defaultUrls()
        SOURCE_URL = SOURCE_URL or defaultSource
        TARGET_URL = TARGET_URL or defaultTarget

    backend = REPO_ROOT / "backend"
    fixtures = backend / "scripts/eval/fixtures/fusion"
    payload = {
        "candidate": {
            "kCandidateSha": "e3255fdb880e106651b32f470e050e16d93bdef5",
            "worktreeHead": _git("rev-parse", "HEAD"),
            "branch": _git("branch", "--show-current"),
            "mainHead": _git("log", "--oneline", "-1", "main"),
            "isKAncestorOfHead": subprocess.run(
                ["git", "merge-base", "--is-ancestor", "e3255fdb", "HEAD"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                timeout=15,
            ).returncode
            == 0,
            "backendImage": "qa-system-backend:k-e3255fdb = sha256:55ef8d764868efd8f3c5e0c2fcc228ff0cc50f0b4d7fb8a5339f0f68f14b5c10",
            "frontendImage": "qa-system-frontend:k-e3255fdb = sha256:a8080daa39e42a5d88d6d724c31a2f4a34408ba60c4db85bfc2014ec07b08e91",
        },
        "files": {
            "casesJsonl": {
                "path": "backend/scripts/eval/fixtures/fusion/cases.jsonl",
                "sha256": _sha256File(fixtures / "cases.jsonl"),
            },
            "plansJsonl": {
                "path": "backend/scripts/eval/fixtures/fusion/plans.jsonl",
                "sha256": _sha256File(fixtures / "plans.jsonl"),
            },
            "rosterJsonl": {
                "path": "backend/scripts/eval/fixtures/fusion/roster.jsonl",
                "sha256": _sha256File(fixtures / "roster.jsonl"),
            },
            "approvedRules": {
                "path": "Harness/changes/2026-12-27-v152-r13/approved-rules.json",
                "sha256": _sha256File(
                    REPO_ROOT / "Harness/changes/2026-12-27-v152-r13/approved-rules.json"
                ),
            },
            "scoringPy": {
                "path": "backend/scripts/eval/fusion/scoring.py",
                "sha256": _sha256File(backend / "scripts/eval/fusion/scoring.py"),
            },
            "procurementFixtureSha256": "e004c8193b4f1ce463b10450ba64225ebbbabbf2f667c20b7ced4d4e57dfa410",
        },
        "shared5433": asyncio.run(_sharedFacts()),
        "isolated5434": asyncio.run(_isolatedFacts()),
    }
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False)[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
