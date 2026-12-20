#!/usr/bin/env python3
"""ONT-05 证据采集脚本（仅隔离测试库；输出 C6 样例 / 授权撤销 / 禁用样例）。

用法（从 backend 目录）：
    TEST_DATABASE_URL=... python3 ../Harness/changes/2026-12-20-v14-ont05/deliverables/capture_ont05_evidence.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[4]
_BACKEND = _REPO / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14ont05",
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["APP_ENV"] = "test"
os.environ["ENABLE_ONTOLOGY_ACTIONS"] = "true"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["SECRET_KEY"] = Fernet.generate_key().decode()
os.environ.setdefault("MILVUS_DB_NAME", os.environ.get("MILVUS_TEST_DB_NAME", "qa_v14ont05"))
os.environ.setdefault("MILVUS_URI", "http://127.0.0.1:19531")

from app.config import getSettings  # noqa: E402
from app.infrastructure import database as dbModule  # noqa: E402
from app.tests import _pg_support  # noqa: E402
from app.tests._ont05_support import (  # noqa: E402
    USER_A_APPROVER,
    USER_A_OP,
    USER_ADMIN,
    dryRunBody,
    executeBody,
    headers,
    seedOnt05,
)

BASE = "/api/v1/ontology-actions"


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


async def main() -> None:
    getSettings.cache_clear()
    out: dict = {"env": {"APP_ENV": "test", "ENABLE_ONTOLOGY_ACTIONS": "true"}}
    async for client in _pg_support.pgApiClient():
        async with dbModule.getSessionFactory()() as session:
            seeded = await seedOnt05(session)

        def req(method, path, user, body=None):
            fn = getattr(client, method)
            kwargs = {"headers": headers(user)}
            if body is not None:
                kwargs["json"] = body
            return fn(f"{BASE}{path}", **kwargs)

        dry_ok = await req("post", "/dry-run", USER_A_OP, dryRunBody(requestId="ev-dry-1"))
        dry_rej = await req(
            "post", "/dry-run", USER_A_OP,
            dryRunBody(itemCode="X-02", quantity=0, requestId="ev-dry-2"),
        )
        tamper = await req(
            "post", "/dry-run", USER_A_OP,
            dryRunBody(quantity=9, requestId="ev-tamper"),
        )
        out["dryRunX01"] = {"request": dryRunBody(requestId="ev-dry-1"), "status": dry_ok.status_code, "response": dry_ok.json()}
        out["dryRunX02"] = {"request": dryRunBody(itemCode="X-02", quantity=0, requestId="ev-dry-2"), "status": dry_rej.status_code, "response": dry_rej.json()}
        out["dryRunTamper"] = {"request": dryRunBody(quantity=9, requestId="ev-tamper"), "status": tamper.status_code, "response": tamper.json()}

        preview_id = dry_ok.json()["previewId"]
        grant = await req("post", "/grants", USER_A_OP, {"previewId": preview_id, "requestId": "ev-g1"})
        grant_id = grant.json()["grantId"]
        approve = await req("post", f"/grants/{grant_id}/approve", USER_A_APPROVER, {"requestId": "ev-a1"})
        exec_body = executeBody(intentId=dry_ok.json()["intentId"], grantId=grant_id, requestId="ev-ex1")
        executed = await req("post", "/execute", USER_A_OP, exec_body)
        out["c6Execute"] = {"request": exec_body, "status": executed.status_code, "response": executed.json()}
        run_id = executed.json()["runId"]
        detail = await req("get", f"/runs/{run_id}", USER_A_OP)
        out["runTimeline"] = {"status": detail.status_code, "response": detail.json()}
        out["authorizationRecord"] = {
            "grantRequested": grant.json(),
            "grantApproved": approve.json(),
            "grantConsumedStatus": "CONSUMED (after execute)",
        }

        # 撤销流程（新意图）
        dry2 = await req("post", "/dry-run", USER_A_OP, dryRunBody(requestId="ev-dry-rev"))
        grant2 = await req("post", "/grants", USER_A_OP, {"previewId": dry2.json()["previewId"]})
        grant2Id = grant2.json()["grantId"]
        approve2 = await req("post", f"/grants/{grant2Id}/approve", USER_A_APPROVER, {})
        revoked = await req("post", f"/grants/{grant2Id}/revoke", USER_A_APPROVER, {"reason": "evidence revoke"})
        blocked = await req(
            "post", "/execute", USER_A_OP,
            executeBody(intentId=dry2.json()["intentId"], grantId=grant2Id, requestId="ev-rev-exec"),
        )
        out["revocationRecord"] = {
            "approveStatus": approve2.json()["status"],
            "revokeStatus": revoked.json()["status"],
            "revokeReason": revoked.json()["revokeReason"],
            "executeAfterRevoke": {"status": blocked.status_code, "response": blocked.json()},
        }

        caps = await req("get", "/capabilities?objectCode=SIM_ITEM", USER_ADMIN)
        out["bindingSamples"] = caps.json()

        action_id = int(seeded["capabilities"]["action"].id)
        disabled = await req(
            "post", f"/capabilities/{action_id}/disable", USER_ADMIN,
            {"reason": "P1-08 禁用样例"},
        )
        caps2 = await req("get", "/capabilities?objectCode=SIM_ITEM", USER_ADMIN)
        out["disabledSample"] = {
            "disableStatus": disabled.status_code,
            "capability": next(c for c in caps2.json()["capabilities"] if c["id"] == action_id),
            "binding": next(b for b in caps2.json()["bindings"] if b["kind"] == "ACTION"),
        }
        from sqlalchemy import text

        async with dbModule.getSessionFactory()() as checkSession:
            out["realBusinessCounts"] = {
                t: int(
                    (
                        await checkSession.execute(
                            text(f"SELECT count(*) FROM {t}")
                        )
                    ).scalar_one()
                )
                for t in (
                    "procurement_chase_draft",
                    "procurement_chase_line",
                    "procurement_rfq_draft",
                    "workflow_instance",
                    "workflow_outbox",
                    "business_command",
                    "audit_log",
                )
            }
    sys.stdout.write(json.dumps(_clean(out), ensure_ascii=False, indent=2, default=str) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
