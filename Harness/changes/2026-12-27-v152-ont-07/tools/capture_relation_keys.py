#!/usr/bin/env python3
"""V1.5.2 C2/R3 · 交 C3/C4 的稳定关系键与回读样本（真实 PG + 完整 ASGI API 链路）。

用法（隔离测试库；会 TRUNCATE）：
  cd backend
  TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
    .venv/bin/python ../Harness/changes/2026-12-27-v152-ont-07/tools/capture_relation_keys.py \
    ../Harness/changes/2026-12-27-v152-ont-07/relation-keys.samples.json
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _classRow(code: str, alias: str) -> Any:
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
    from app.domain.models import (
        DocumentCatalog,
        DocumentEntityRelation,
        OntologyRelation,
    )

    async with factory() as session:
        supplier = _classRow("SUPPLIER", "同名对象")
        order = _classRow("PURCHASE_ORDER", "同名对象")
        session.add_all([supplier, order])
        await session.flush()
        session.add(
            OntologyRelation(
                source_class_id=supplier.id,
                target_class_id=order.id,
                relation_type="SUPPLIES",
                description="供应商供货采购订单",
                created_by="r3-sample",
            )
        )
        session.add(
            DocumentCatalog(
                document_id="DOC-KEY-1",
                document_name="供应商年度合同",
                document_type="CONTRACT",
                version="v1.0",
                owner="r3-sample",
                security_level="L1",
                ai_context_enabled=True,
            )
        )
        session.add(
            DocumentEntityRelation(
                document_id="DOC-KEY-1",
                entity_type="ONTOLOGY_CLASS",
                entity_key="SUPPLIER",
                relation_type="CONTRACT",
            )
        )
        await session.commit()


async def _call(client: Any, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    response = await client.request(method, path, **kwargs)
    return {"status": response.status_code, "body": response.json()}


async def main(out_path: Path) -> int:
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    os.environ["ENABLE_KNOWLEDGE_DRAFT"] = "true"
    from app.domain.knowledge_draft_models import KnowledgeDraftChange  # noqa: F401
    from app.infrastructure import database as dbModule
    from app.services.knowledge.draft_semantic_relation import (
        semanticRelationObjectKey,
    )
    from app.services.knowledge.release_projection_service import relationObjectKeys
    from app.services.ontology_object_key import (
        classObjectKey,
        inheritanceObjectKey,
        joinObjectKey,
        propertyObjectKey,
        relationObjectKey,
    )
    from app.tests import _pg_support
    from app.tests._testapp import buildTestApp

    engine = await _pg_support._newEngine()
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    dbModule._sessionFactory = factory
    dbModule._engine = engine
    out: dict[str, Any] = {
        "package": "V1.5.2 C2 ONT-07 / R3",
        "protocolVersion": "v152-int02/1.0",
        "keyContract": "backend/app/services/ontology_object_key.py",
        "keyFormats": {
            "class": classObjectKey("<className>"),
            "property": propertyObjectKey("<className>", "<propertyName>"),
            "inheritance": inheritanceObjectKey("<childClassName>"),
            "join": joinObjectKey("<joinKey>"),
            "semanticRelationCanvas": relationObjectKey(
                "<sourceClassName>", "<relationType>", "<targetClassName>"
            ),
            "semanticRelationC1Projection": semanticRelationObjectKey(
                "<sourceClassName>", "<targetClassName>", "<relationType>"
            ),
            "documentRelationIdentity": [
                "documentId",
                "entityType",
                "entityKey",
                "relationType",
            ],
            "documentRelationProjectionCreate": relationObjectKeys(
                "DOCUMENT_RELATION",
                [
                    SimpleNamespace(
                        kind="DOCUMENT_RELATION",
                        operation="CREATE",
                        payload={
                            "documentId": "<documentId>",
                            "entityType": "<entityType>",
                            "entityKey": "<entityKey>",
                            "relationType": "<relationType>",
                        },
                        relationId=None,
                        targetId=None,
                    )
                ],
            )[0],
            "documentRelationProjectionUpdateDelete": relationObjectKeys(
                "DOCUMENT_RELATION",
                [
                    SimpleNamespace(
                        kind="DOCUMENT_RELATION",
                        operation="DELETE",
                        payload={},
                        relationId=123,
                        targetId=123,
                    )
                ],
            )[0],
        },
    }
    try:
        await _pg_support._truncateAll(engine)
        await _seed(factory)
        app = buildTestApp(factory)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            graph = await _call(client, "GET", "/api/v1/ontology/canvas")
            edges = graph["body"]["edges"]
            out["readback"] = {
                "graph": {
                    "status": graph["status"],
                    "relationEdgeKeys": [
                        edge["objectKey"]
                        for edge in edges
                        if edge["kind"] == "RELATION"
                    ],
                    "inheritanceEdgeKeys": [
                        edge["objectKey"]
                        for edge in edges
                        if edge["kind"] == "INHERITANCE"
                    ],
                    "sampleRelationEdge": next(
                        (
                            edge
                            for edge in edges
                            if edge["kind"] == "RELATION"
                        ),
                        None,
                    ),
                },
                "canvasClassDetailWithValidityAt": await _call(
                    client,
                    "GET",
                    "/api/v1/ontology/canvas/classes/SUPPLIER",
                    params={"validityAt": "2026-12-14T12:00:00+00:00"},
                ),
                "draftCreateAndReopen": {},
            }
            created = await _call(
                client,
                "POST",
                "/api/v1/ontology/canvas/drafts",
                json={
                    "draftKey": "ont07-relation-key-sample",
                    "edits": [
                        {
                            "kind": "CREATE_RELATION",
                            "sourceCode": "PURCHASE_ORDER",
                            "targetCode": "SUPPLIER",
                            "relationType": "CONTAINS",
                        }
                    ],
                },
            )
            reopened = await _call(
                client, "GET", "/api/v1/knowledge-drafts/ont07-relation-key-sample"
            )
            out["readback"]["draftCreateAndReopen"] = {
                "create": {
                    "status": created["status"],
                    "draftKey": created["body"].get("draftKey"),
                    "items": created["body"].get("items", []),
                },
                "reopen": {
                    "status": reopened["status"],
                    "draftKey": reopened["body"].get("draftKey"),
                    "items": reopened["body"].get("items", []),
                },
            }
    finally:
        await engine.dispose()

    out_path.write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    target = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path("relation-keys.samples.json")
    )
    raise SystemExit(asyncio.run(main(target)))
