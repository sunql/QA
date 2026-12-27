"""V1.5.2 INT-02 测试共享夹具（非 test_ 文件 ⇒ 不进 CI 分片收集）。"""

from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DocumentCatalog,
    OntologyClass,
    OntologyProperty,
    OntologyRelation,
)
from app.domain.semantic_manifest_schema import SCHEMA_VERSION, manifestHash
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule

_ADMIN = {"X-User-Id": "v152c1-admin", "X-User-Roles": "admin"}
_PLAIN = {"X-User-Id": "v152c1-plain", "X-User-Roles": "user"}
_CLASS_A = "V152PurchaseOrder"
_CLASS_B = "V152Supplier"


def _buildApp() -> Any:
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=_buildApp()), base_url="http://test")


def _propBody(name: str = "promisedDate", alias: str = "承诺交期") -> dict[str, Any]:
    return {
        "propertyName": name,
        "propertyAlias": alias,
        "businessAliases": [],
        "description": None,
        "dataType": "STRING",
        "isPrimaryKey": False,
        "isForeignKey": False,
        "refClassName": None,
        "sourceColumn": "PROMISED_DATE",
        "unit": None,
        "allowedValues": [],
        "isNotNull": None,
        "minValue": None,
        "maxValue": None,
        "regexPattern": None,
    }


def _manifest(
    classes: tuple[str, ...] = (_CLASS_A, _CLASS_B), alias: str = "承诺交期"
) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": [],
        "classes": [
            {
                "className": name,
                "classAlias": name,
                "description": None,
                "sourceTable": name.upper(),
                "objectType": "Master",
                "objectOwner": None,
                "parentClassName": None,
                "properties": [_propBody(alias=alias)] if index == 0 else [],
            }
            for index, name in enumerate(classes)
        ],
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [],
        "sourceBindings": [],
    }


async def _seedClasses(
    session: AsyncSession, names: tuple[str, ...] = (_CLASS_A, _CLASS_B)
) -> dict[str, OntologyClass]:
    rows: dict[str, OntologyClass] = {}
    for name in names:
        row = OntologyClass(
            class_name=name,
            class_alias=name,
            source_table=name.upper(),
            object_type="Master",
            created_by="v152c1",
            version=1,
        )
        session.add(row)
        rows[name] = row
    await session.commit()
    for row in rows.values():
        await session.refresh(row)
    return rows


async def _seedProperty(
    session: AsyncSession, ontologyClass: OntologyClass, name: str = "promisedDate"
) -> OntologyProperty:
    row = OntologyProperty(
        class_id=ontologyClass.id,
        property_name=name,
        property_alias="承诺交期",
        data_type="STRING",
        source_column="PROMISED_DATE",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _seedRelation(
    session: AsyncSession,
    source: OntologyClass,
    target: OntologyClass,
    *,
    relationType: str = "SUPPLIES",
    description: str | None = "初始说明",
) -> OntologyRelation:
    row = OntologyRelation(
        source_class_id=source.id,
        target_class_id=target.id,
        relation_type=relationType,
        description=description,
        created_by="v152c1",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _seedActiveRelease(
    session: AsyncSession, *, version: str = "v1-base", manifest: dict[str, Any] | None = None
) -> SemanticRelease:
    body = manifest or _manifest()
    row = SemanticRelease(
        version=version,
        status="ACTIVE",
        manifest_json=body,
        manifest_hash=manifestHash(body),
        schema_version=body["schemaVersion"],
        created_by="v152c1",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _seedDocument(session: AsyncSession, documentId: str) -> DocumentCatalog:
    row = DocumentCatalog(
        document_id=documentId,
        document_name=f"文档 {documentId}",
        document_type="CONTRACT",
        version="v1.0",
        owner="v152c1",
        security_level="L1",
        ai_context_enabled=False,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


def _semanticCreate(
    source: str = _CLASS_A,
    target: str = _CLASS_B,
    relationType: str = "SUPPLIES",
    description: str = "采购订单由供应商供应",
) -> dict[str, Any]:
    return {
        "kind": "SEMANTIC_RELATION",
        "operation": "CREATE",
        "payload": {
            "sourceClassName": source,
            "targetClassName": target,
            "relationType": relationType,
            "description": description,
        },
    }


async def _activeReleases(session: AsyncSession) -> list[SemanticRelease]:
    return list(
        (
            await session.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
    )


def _writeEvidence(name: str, rows: list[dict[str, Any]]) -> None:
    directory = os.environ.get("V152_C1_EVIDENCE_DIR")
    if not directory or not rows:
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    with (path / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0].keys()), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)




async def _publishOnePropertyDraft(
    ac: AsyncClient,
    key: str,
    version: str,
    prop: OntologyProperty,
    alias: str = "约定交期",
) -> dict[str, Any]:
    created = await ac.post(
        "/api/v1/knowledge-drafts",
        headers=_ADMIN,
        json={
            "draftKey": key,
            "items": [
                {
                    "kind": "PROPERTY",
                    "operation": "UPDATE",
                    "targetId": prop.id,
                    "payload": {"propertyAlias": alias},
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    approved = await ac.post(f"/api/v1/knowledge-drafts/{key}/approve", headers=_ADMIN)
    assert approved.status_code == 200, approved.text
    published = await ac.post(
        f"/api/v1/knowledge-drafts/{key}/publish",
        headers=_ADMIN,
        json={"version": version},
    )
    assert published.status_code == 200, published.text
    return published.json()


async def _createPropertyDraft(
    ac: Any, key: str, propId: int, alias: str = "约定交期"
) -> None:
    """经 API 建一条单属性草稿（C5 ONT-10 用例共用）。"""
    created = await ac.post(
        "/api/v1/knowledge-drafts",
        headers=_ADMIN,
        json={
            "draftKey": key,
            "items": [
                {
                    "kind": "PROPERTY",
                    "operation": "UPDATE",
                    "targetId": propId,
                    "payload": {"propertyAlias": alias},
                }
            ],
        },
    )
    assert created.status_code == 201, created.text


async def _createTwoItemDraft(
    session: AsyncSession, key: str, propA: int, propB: int
) -> None:
    """直接落一条两项草稿（Arrange：验证读模型的多值冲突告警）。"""
    from app.domain.knowledge_draft_models import KnowledgeDraftChange
    from app.services.knowledge.draft_change_service import effectiveDigest

    for order, propId in enumerate((propA, propB), start=1):
        digest = await effectiveDigest(session, kind="PROPERTY", targetId=propId)
        session.add(
            KnowledgeDraftChange(
                draft_key=key,
                item_order=order,
                target_kind="PROPERTY",
                target_id=propId,
                operation="UPDATE",
                payload={"propertyAlias": f"别名{order}"},
                base_digest=digest,
                status="DRAFT",
                created_by="c5-admin",
            )
        )
    await session.commit()


async def _seedImportAudit(
    session: AsyncSession, draftKey: str, previewDigest: str
) -> None:
    """Arrange：种一条模板导入成功审计（来源反查的真实记录）。"""
    from app.domain.models import AuditLog

    session.add(
        AuditLog(
            entity_type="ONTOLOGY_IMPORT",
            action="CREATE",
            actor="c5-admin",
            after_json={"draftKey": draftKey, "previewDigest": previewDigest},
        )
    )
    await session.commit()


async def _seedModelingCandidate(
    session: AsyncSession, draftRef: str
) -> int:
    """Arrange：种建模运行 + 候选（``draft_ref`` 指向草稿的真实记录）。"""
    from app.domain.ontology_modeling_models import (
        ModelingCandidate,
        ModelingRun,
    )

    run = ModelingRun(
        scope_key="c5-scope",
        status="SUCCEEDED",
        source_ids=[],
        table_names=[],
        document_ids=[],
        prompt_version="v1",
        created_by="c5-admin",
    )
    session.add(run)
    await session.flush()
    candidate = ModelingCandidate(
        run_id=run.id,
        scope_key="c5-scope",
        candidate_type="OBJECT",
        target_key="class:C5Modeled",
        payload={},
        reason="演示",
        source_refs=[],
        conflicts=[],
        similar_objects=[],
        status="ACCEPTED",
        draft_ref=draftRef,
    )
    session.add(candidate)
    await session.commit()
    await session.refresh(candidate)
    return candidate.id

