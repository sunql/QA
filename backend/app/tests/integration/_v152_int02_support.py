"""V1.5.2 INT-02 测试共享夹具（非 test_ 文件 ⇒ 不进 CI 分片收集）。"""

from __future__ import annotations

import csv
import json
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




def _c5EvidenceDir() -> Path | None:
    directory = os.environ.get("V152_C5_EVIDENCE_DIR")
    if not directory:
        return None
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _writeC5Csv(name: str, rows: list[dict[str, Any]]) -> None:
    directory = _c5EvidenceDir()
    if directory is None or not rows:
        return
    with (directory / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(rows[0].keys()), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)


def _writeC5Json(name: str, payload: Any) -> None:
    directory = _c5EvidenceDir()
    if directory is None:
        return
    (directory / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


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



def _rejectionSample(
    action: str, httpStatus: int, body: dict[str, Any]
) -> dict[str, Any]:
    from datetime import UTC, datetime

    return {
        "scenario": f"发布占用中并发{action}",
        "action": action,
        "draftKey": "c5-busy",
        "httpStatus": httpStatus,
        "code": (body.get("details") or {}).get("code"),
        "message": body.get("error") or body.get("message"),
        "timestamp": datetime.now(UTC).isoformat(),
        "artifactPath": (
            "backend/app/tests/integration/test_v152_int02_projection.py::"
            "test_发布占用时驳回撤销重复发布均被拒"
        ),
    }


def _writeProjectionEvidence(
    published: dict[str, Any],
    replayed: list[dict[str, Any]],
    broken: list[dict[str, Any]],
    failed: list[dict[str, Any]],
    recovered: list[dict[str, Any]],
    again: list[dict[str, Any]],
    projectionRows: list[Any],
    releaseId: int,
) -> None:
    """写出投影失败/重放路径的真实回执（draft-release.json + projection-check.csv）。"""
    from datetime import UTC, datetime

    _writeC5Json(
        "draft-release.json",
        {
            "environment": "隔离真实 PostgreSQL + 测试投影执行器（非生产）",
            "capturedAt": datetime.now(UTC).isoformat(),
            "receipt": published,
            "failurePath": {
                "disconnected": broken,
                "downstreamFailed": failed,
                "recovered": recovered,
            },
            "replayAgain": again,
            "finalProjectionRows": [
                {
                    "releaseId": r.release_id,
                    "target": r.target,
                    "status": r.status,
                    "attempts": r.attempts,
                    "sourceDigest": r.source_digest,
                    "objectKeys": list(r.object_keys or []),
                    "lastError": r.last_error,
                }
                for r in projectionRows
            ],
            "note": "已发布 ≠ 投影全部成功：发布与投影分开记账；失败后只重放指定目标。",
        },
    )

    def _row(
        target: str,
        status: str,
        stage: str,
        note: str,
        payload: dict[str, Any] | None = None,
        row: Any = None,
    ) -> dict[str, Any]:
        source = payload or {}
        return {
            "releaseId": releaseId,
            "draftKey": "v152-proj",
            "projectionTarget": target,
            "status": status,
            "attempts": source.get("attempts", row.attempts if row else ""),
            "sourceDigest": source.get("sourceDigest")
            or (row.source_digest if row else "")
            or "",
            "objectKeys": "|".join(
                source.get("objectKeys") or (row.object_keys if row else []) or []
            ),
            "lastError": source.get("lastError")
            or (row.last_error if row else "")
            or "",
            "stage": stage,
            "note": note,
        }

    rows = [
        _row(
            p["target"],
            p["status"],
            "发布回执",
            "发布回执响应字段含目标+状态（attempts 为 schema 默认 0，详细状态需 GET 回读）",
            payload=p,
        )
        for p in published["projections"]
    ]
    rows += [
        _row(p["target"], p["status"], "发布后重放(GRAPH,VECTOR)", "复用既有同步执行器", payload=p)
        for p in replayed
    ]
    rows.append(
        _row("GRAPH", broken[0]["status"], "断开执行器重放(GRAPH)", "执行器不可用不报成功", payload=broken[0])
    )
    rows.append(
        _row("GRAPH", failed[0]["status"], "注入下游失败重放(GRAPH)", "失败可见，仅重放指定目标", payload=failed[0])
    )
    rows.append(
        _row("GRAPH", recovered[0]["status"], "修复后重放(GRAPH)", "重放成功，仍每(release,target)唯一", payload=recovered[0])
    )
    rows += [
        _row(r.target, r.status, "最终对账", "四目标各一行（不重复）", row=r)
        for r in projectionRows
    ]
    _writeC5Csv("projection-check.csv", rows)


def _writeC5RejectionSamples(samples: list[dict[str, Any]]) -> None:
    from datetime import UTC, datetime

    _writeC5Json(
        "rejection-samples.json",
        {
            "environment": "隔离真实 PostgreSQL（独立事务，asyncio.Event 同步点，非固定等待）",
            "capturedAt": datetime.now(UTC).isoformat(),
            "samples": samples,
        },
    )


def _writeC5Handoff(
    published: dict[str, Any],
    receipt: dict[str, Any],
    imported: dict[str, Any],
    modeled: dict[str, Any],
    candidateId: int,
) -> None:
    """把草稿 / 来源 / 发布归属按 L2.03–L2.05 交接字段写成真实回执。"""
    from datetime import UTC, datetime

    timestamp = datetime.now(UTC).isoformat()
    artifact = (
        "backend/app/tests/integration/test_v152_int02_projection.py::"
        "test_草稿读模型返回发布归属与可核实来源"
    )

    def _row(
        source: dict[str, Any],
        note: str,
        sourceReason: str,
        *,
        sent: bool = False,
        projectionStatus: str = "",
    ) -> dict[str, Any]:
        return {
            "traceId": "",
            "sourceType": source.get("sourceType") or "",
            "sourceRef": source.get("sourceRef") or "",
            "draftKey": source["draftKey"],
            "baseReleaseId": source["baseReleaseId"],
            "releaseId": source.get("releaseId"),
            "previousReleaseId": receipt.get("previousReleaseId", "") if sent else "",
            "version": receipt.get("version", "") if sent else "",
            "manifestHash": receipt.get("manifestHash", "") if sent else "",
            "projectionTarget": "GRAPH" if sent else "",
            "status": projectionStatus if sent and projectionStatus else source["status"],
            "actorAlias": "v152c1-admin",
            "timestamp": timestamp,
            "artifactPath": artifact,
            "sourceReason": sourceReason,
            "note": note,
        }

    graphStatus = next(
        (
            p["status"]
            for p in receipt.get("projections", [])
            if p.get("target") == "GRAPH"
        ),
        "",
    )
    rows = [
        _row(
            published,
            "已发布草稿：releaseId 取发布产物，baseReleaseId 仅创建时基线",
            "草稿读模型未保存来源记录（画布等无审计批记录），不按键前缀推断",
            sent=True,
            projectionStatus=graphStatus,
        ),
        _row(
            imported,
            "模板导入来源：取审计记录 after_json.draftKey / previewDigest（隔离测试夹具）",
            "",
        ),
        _row(
            modeled,
            f"AI 建模来源：取 modeling_candidate.draft_ref 反查 candidate:{candidateId}（隔离测试夹具）",
            "",
        ),
    ]
    _writeC5Csv("L2-handoff.csv", rows)
