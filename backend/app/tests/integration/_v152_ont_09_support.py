"""V1.5.2 C3 · ONT-09 导入确认集成测试共享夹具（非 test_ 文件 ⇒ 不进 CI 分片收集）。"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import AuditLog
from app.domain.semantic_manifest_schema import manifestHash
from app.domain.semantic_manifest_version import SCHEMA_VERSION
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services.ontology_template_excel import buildTemplateWorkbook
from app.services.semantic_compiler import compileManifest
from app.services.semantic_registry_service import semanticRegistry

_ADMIN = {
    "X-User-Id": "ont09-admin",
    "X-User-Roles": "admin",
    "X-User-Departments": "dept-a",
}
_ADMIN2 = {
    "X-User-Id": "ont09-admin-2",
    "X-User-Roles": "admin",
    "X-User-Departments": "dept-b",
}
_PLAIN = {
    "X-User-Id": "ont09-user",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}
_CLASS_A = "V152PurchaseOrder"
_CLASS_B = "V152Supplier"
_SAMPLE_VERSION = "v152-ont09-sample/v1"
_EVIDENCE_DIR_ENV = "V152_C3_EVIDENCE_DIR"


@pytest.fixture()
async def draftClient(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> Any:
    """草稿层 / 语义发布开关打开后的真实 API 客户端（在 TRUNCATE 之后 build）。"""
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    semanticRegistry.invalidate()
    from app.tests._testapp import buildTestApp

    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()
    semanticRegistry.invalidate()


# ---------------------------------------------------------------------------
# 夹具 / 工具
# ---------------------------------------------------------------------------


def _template(
    *,
    code: str = "ont09-test",
    classes: list[dict[str, Any]] | None = None,
    properties: list[dict[str, Any]] | None = None,
    joins: list[dict[str, Any]] | None = None,
    relations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schemaVersion": "ont-template/v1",
        "templateCode": code,
        "templateName": "C3 测试模板",
        "templateVersion": "1.0.0",
        "classes": classes or [],
        "properties": properties or [],
        "joins": joins or [],
        "relations": relations or [],
    }


def _classOnlyTemplate(code: str) -> dict[str, Any]:
    return _template(
        code="ont09-class-only",
        classes=[
            {
                "code": code,
                "alias": "导入类",
                "description": "由模板导入",
                "sourceTable": code,
                "objectType": "Master",
            }
        ],
    )


def _relationTemplate(
    source: str, target: str, *, relationType: str = "SUPPLIES",
    description: str = "采购订单由供应商供应",
) -> dict[str, Any]:
    return _template(
        code="ont09-relation",
        relations=[
            {
                "sourceClassCode": source,
                "targetClassCode": target,
                "relationType": relationType,
                "description": description,
            }
        ],
    )


async def _preview(
    ac: AsyncClient, template: dict[str, Any], headers: dict[str, str] | None = None
) -> dict[str, Any]:
    resp = await ac.post(
        "/api/v1/ontology/import/preview",
        json=template,
        headers=headers or _ADMIN,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _applyBody(preview: dict[str, Any], template: dict[str, Any], **extra: Any) -> dict:
    body = {
        "template": template,
        "inputDigest": preview["inputDigest"],
        "previewDigest": preview["previewDigest"],
        "baseReleaseId": preview["baseReleaseId"],
    }
    body.update(extra)
    return body


async def _apply(
    ac: AsyncClient,
    preview: dict[str, Any],
    template: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> Any:
    return await ac.post(
        "/api/v1/ontology/import/apply",
        json=_applyBody(preview, template, **extra),
        headers=headers or _ADMIN,
    )


async def _createClass(
    ac: AsyncClient, name: str, *, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    resp = await ac.post(
        "/api/v1/ontology/classes",
        json={"className": name, "sourceTable": name, "objectType": "Master"},
        headers=headers or _ADMIN,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _seedActiveRelease(
    session: AsyncSession, *, version: str = "v1-ont09"
) -> SemanticRelease:
    """按当前治理表编译 manifest 写成 ACTIVE 发布（基线号来源）。"""
    manifest = await compileManifest(session)
    row = SemanticRelease(
        version=version,
        status="ACTIVE",
        manifest_json=manifest,
        manifest_hash=manifestHash(manifest),
        schema_version=manifest.get("schemaVersion", SCHEMA_VERSION),
        created_by="ont09",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    semanticRegistry.invalidate()
    return row


async def _draftRows(
    session: AsyncSession, key: str | None = None
) -> list[KnowledgeDraftChange]:
    stmt = select(KnowledgeDraftChange).order_by(KnowledgeDraftChange.id)
    if key is not None:
        stmt = stmt.where(KnowledgeDraftChange.draft_key == key)
    return list((await session.execute(stmt)).scalars().all())


async def _importAudits(session: AsyncSession) -> list[AuditLog]:
    rows = (
        await session.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "ONTOLOGY_IMPORT")
            .order_by(AuditLog.id)
        )
    ).scalars().all()
    return list(rows)


async def _approveAndPublish(
    ac: AsyncClient, key: str, version: str, *, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    hdrs = headers or _ADMIN
    approved = await ac.post(f"/api/v1/knowledge-drafts/{key}/approve", headers=hdrs)
    assert approved.status_code == 200, approved.text
    published = await ac.post(
        f"/api/v1/knowledge-drafts/{key}/publish",
        json={"version": version},
        headers=hdrs,
    )
    assert published.status_code == 200, published.text
    return published.json()


_BATCH_SAMPLES: list[dict[str, Any]] = []
_REJECTION_SAMPLES: list[dict[str, Any]] = []
_ROUNDTRIP_ROWS: list[dict[str, Any]] = []

_ROUNDTRIP_FIELDS = [
    "sampleVersion",
    "sample",
    "entityType",
    "code",
    "draftKey",
    "releaseVersion",
    "exportBefore",
    "exportAfter",
    "previewAddedAfter",
    "previewUnchangedAfter",
    "relationConsistent",
    "status",
    "note",
]


def _recordBatch(**row: Any) -> None:
    _BATCH_SAMPLES.append(row)


def _recordRejection(
    sample: str, statusCode: int, code: str, message: str | None = None
) -> None:
    row: dict[str, Any] = {
        "sample": sample,
        "statusCode": statusCode,
        "code": code,
    }
    if message:
        row["message"] = message
    _REJECTION_SAMPLES.append(row)


def _recordRoundtrip(**row: Any) -> None:
    _ROUNDTRIP_ROWS.append({"sampleVersion": _SAMPLE_VERSION, **row})


def flushEvidence() -> None:
    """把本轮收集的批次 / 拒绝 / 往返样本写入证据目录（仅在设置环境变量时）。"""
    directory = os.environ.get(_EVIDENCE_DIR_ENV)
    if not directory:
        return
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    payload = {
        "protocolVersion": "v152-int02/1.0",
        "package": "V1.5.2 C3 ONT-09",
        "sampleVersion": _SAMPLE_VERSION,
        "generatedBy": "pytest app/tests/integration/test_v152_ont_09_import_apply.py",
        "consumerMapping": {
            "C3_ONT_09_import": {
                "batchIdentity": "draftKey（一次导入 = 一个 draftKey）",
                "preflight": "POST /api/v1/knowledge-drafts/preflight（apply 内已调用）",
                "draft": "POST /api/v1/ontology/import/apply → draftChangeService.openDraft",
                "revoke": "POST /api/v1/knowledge-drafts/{draftKey}/revoke",
            }
        },
        "batches": _BATCH_SAMPLES,
        "rejections": _REJECTION_SAMPLES,
    }
    (target / "import-batch.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if _ROUNDTRIP_ROWS:
        with (target / "roundtrip.csv").open(
            "w", newline="", encoding="utf-8"
        ) as handle:
            writer = csv.DictWriter(
                handle, fieldnames=_ROUNDTRIP_FIELDS, lineterminator="\n"
            )
            writer.writeheader()
            for row in _ROUNDTRIP_ROWS:
                writer.writerow({key: row.get(key, "") for key in _ROUNDTRIP_FIELDS})




def buildTemplateWorkbook_from_dict(template: dict[str, Any]) -> bytes:
    """dict → 版本化模板 Excel（走既有模型校验，保证与导出同一投影）。"""
    from app.schemas.ontology_template import OntologyTemplate

    return buildTemplateWorkbook(OntologyTemplate.model_validate(template))
