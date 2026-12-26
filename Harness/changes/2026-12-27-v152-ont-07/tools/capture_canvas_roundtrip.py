#!/usr/bin/env python3
"""V1.5.2 ONT-07 · 画布 ↔ C1 草稿往返样例抓取（真实 PG + 完整 ASGI API 链路）。

用法（隔离测试库；脚本会 TRUNCATE）：
  cd backend
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
    .venv/bin/python ../Harness/changes/2026-12-27-v152-ont-07/tools/capture_canvas_roundtrip.py \
    ../Harness/changes/2026-12-27-v152-ont-07/canvas-roundtrip.samples.json

输出**脱敏** JSON：只含状态码、协议字段与问题码，不含连接串 / 密钥。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

_READER = {
    "X-User-Id": "ont07-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}


def _classRow(code: str, alias: str = "同名对象") -> Any:
    from app.domain.models import OntologyClass

    return OntologyClass(
        class_name=code,
        class_alias=alias,
        source_table=f"T_{code}",
        object_type="Transaction",
        responsible_department="dept-a",
        responsible_user="owner1",
        version=1,
    )


async def _seed(factory: Any) -> None:
    from app.domain.models import OntologyRelation

    async with factory() as session:
        classes = {
            name: _classRow(name, "同名对象" if name.startswith("SAME_") else name)
            for name in (
                "SUPPLIER",
                "PURCHASE_ORDER",
                "CONTRACT",
                "SAME_NAME_A",
                "SAME_NAME_B",
            )
        }
        session.add_all(list(classes.values()))
        await session.flush()
        session.add_all(
            [
                OntologyRelation(
                    source_class_id=classes["PURCHASE_ORDER"].id,
                    target_class_id=classes["CONTRACT"].id,
                    relation_type="CONTAINS",
                )
            ]
        )
        await session.commit()


async def _call(
    client: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = await client.request(
        method, path, headers=headers or {}, json=body
    )
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text[:300]}
    return {"status": response.status_code, "body": payload}


async def main(out_path: Path) -> int:
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    os.environ["ENABLE_KNOWLEDGE_DRAFT"] = "true"
    from app.infrastructure import database as dbModule
    from app.tests import _pg_support
    from app.tests._testapp import buildTestApp

    engine = await _pg_support._newEngine()
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    dbModule._sessionFactory = factory
    dbModule._engine = engine
    samples: dict[str, Any] = {}
    try:
        await _pg_support._truncateAll(engine)
        await _seed(factory)
        app = buildTestApp(factory)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            samples["validate_ok_create"] = await _call(
                client,
                "POST",
                "/api/v1/ontology/canvas/validate",
                body={
                    "edits": [
                        {
                            "kind": "CREATE_RELATION",
                            "sourceCode": "SUPPLIER",
                            "targetCode": "PURCHASE_ORDER",
                            "relationType": "SUPPLIES",
                        }
                    ]
                },
            )
            samples["validate_reject_samples"] = await _call(
                client,
                "POST",
                "/api/v1/ontology/canvas/validate",
                body={
                    "edits": [
                        {
                            "kind": "CREATE_RELATION",
                            "sourceCode": "SUPPLIER",
                            "targetCode": "SUPPLIER",
                            "relationType": "SUPPLIES",
                        },
                        {
                            "kind": "CREATE_RELATION",
                            "sourceCode": "SUPPLIER",
                            "targetCode": "CONTRACT",
                            "relationType": "BOGUS",
                        },
                        {
                            "kind": "CREATE_RELATION",
                            "sourceCode": "PURCHASE_ORDER",
                            "targetCode": "CONTRACT",
                            "relationType": "CONTAINS",
                        },
                        {
                            "kind": "SET_PARENT",
                            "sourceCode": "SUPPLIER",
                            "targetCode": "CONTRACT",
                            "baseDigest": "0" * 64,
                        },
                        {
                            "kind": "DELETE_RELATION",
                            "sourceCode": "SUPPLIER",
                            "targetCode": "CONTRACT",
                            "relationType": "SUPPLIES",
                        },
                    ]
                },
            )
            createBody = {
                "draftKey": "ont07-roundtrip",
                "edits": [
                    {
                        "kind": "CREATE_RELATION",
                        "sourceCode": "SUPPLIER",
                        "targetCode": "PURCHASE_ORDER",
                        "relationType": "SUPPLIES",
                    },
                    {
                        "kind": "CREATE_RELATION",
                        "sourceCode": "SUPPLIER",
                        "targetCode": "CONTRACT",
                        "relationType": "CONTAINS",
                    },
                ],
            }
            samples["reader_direct_save"] = await _call(
                client,
                "POST",
                "/api/v1/ontology/canvas/drafts",
                headers=_READER,
                body=createBody,
            )
            samples["create_draft"] = await _call(
                client, "POST", "/api/v1/ontology/canvas/drafts", body=createBody
            )
            samples["reopen_draft"] = await _call(
                client, "GET", "/api/v1/knowledge-drafts/ont07-roundtrip"
            )
            samples["publish_without_approve"] = await _call(
                client,
                "POST",
                "/api/v1/knowledge-drafts/ont07-roundtrip/publish",
                body={"version": "v-next"},
            )
            samples["delete_draft"] = await _call(
                client,
                "POST",
                "/api/v1/ontology/canvas/drafts",
                body={
                    "draftKey": "ont07-roundtrip-delete",
                    "edits": [
                        {
                            "kind": "DELETE_RELATION",
                            "sourceCode": "PURCHASE_ORDER",
                            "targetCode": "CONTRACT",
                            "relationType": "CONTAINS",
                        }
                    ],
                },
            )
            samples["graph_partial_focus"] = await _call(
                client,
                "GET",
                "/api/v1/ontology/canvas?focus=class:SUPPLIER&depth=1",
                headers=_READER,
            )
    finally:
        await engine.dispose()

    # 只留证据用字段，压缩输出体积。
    summary = {
        "protocolVersion": "v152-int02/1.0",
        "samples": {},
    }
    for name, item in samples.items():
        body = item["body"]
        slim: dict[str, Any] = {"httpStatus": item["status"]}
        if isinstance(body, dict):
            for key in (
                "ok",
                "issues",
                "affectedClassCodes",
                "affectedEdgeKeys",
                "draftKey",
                "status",
                "items",
                "details",
                "error",
                "nodeCount",
                "edgeCount",
                "totalNodeCount",
                "totalEdgeCount",
            ):
                if key in body:
                    outKey = "draftStatus" if key == "status" else key
                    slim[outKey] = body[key]
        summary["samples"][name] = slim
    out_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    target = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path("canvas-roundtrip.samples.json")
    )
    raise SystemExit(asyncio.run(main(target)))
