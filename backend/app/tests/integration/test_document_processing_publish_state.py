"""GET /documents/{id}/processing 的 publishState / effectiveAt（加性字段）。"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.document_pipeline_models import (
    VERSION_STATUS_PENDING,
    VERSION_STATUS_PUBLISHED,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "pubstate-admin", "X-User-Roles": "admin"}


async def _seed(factory, *, effectiveAt, status) -> int:
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="x.txt", document_type="OTHER", status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        session.add(DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, effective_at=effectiveAt, status=status,
        ))
        session.add(DocumentProcessingJob(
            catalog_id=catalog.id, kind="FULL", stage="PARSE", state="SUCCEEDED",
            next_run_at=datetime.now(UTC),
        ))
        await session.commit()
        return catalog.id


@pytest.fixture
def factory(client):
    return dbModule.getSessionFactory()


async def test_future_pending_version_reports_awaiting_effective(client, factory):
    catalogId = await _seed(
        factory, effectiveAt=date.today() + timedelta(days=5),
        status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "AWAITING_EFFECTIVE"
    assert body["effectiveAt"] == (date.today() + timedelta(days=5)).isoformat()


async def test_published_version_reports_published(client, factory):
    catalogId = await _seed(factory, effectiveAt=None, status=VERSION_STATUS_PUBLISHED)
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    body = resp.json()
    assert body["publishState"] == "PUBLISHED"
    assert body["effectiveAt"] is None


async def test_past_pending_version_reports_published(client, factory):
    catalogId = await _seed(
        factory, effectiveAt=date.today() - timedelta(days=1),
        status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.json()["publishState"] == "PUBLISHED"
