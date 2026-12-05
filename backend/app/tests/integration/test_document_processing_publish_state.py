"""GET /documents/{id}/processing 的 publishState / effectiveAt（加性字段）。"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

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


def _todayUtc():
    """与实现 ``todayUtc()`` 同时钟（测试不用本地 ``date.today()``）。"""
    return datetime.now(UTC).date()


def _newCatalog() -> DocumentCatalog:
    return DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="x.txt", document_type="OTHER", status="ACTIVE",
        security_level="L1",
    )


def _newJob(catalogId: int) -> DocumentProcessingJob:
    return DocumentProcessingJob(
        catalog_id=catalogId, kind="FULL", stage="PARSE", state="SUCCEEDED",
        next_run_at=datetime.now(UTC),
    )


async def _seed(factory, *, effectiveAt, status) -> int:
    async with factory() as session:
        catalog = _newCatalog()
        session.add(catalog)
        await session.flush()
        session.add(DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, effective_at=effectiveAt, status=status,
        ))
        session.add(_newJob(catalog.id))
        await session.commit()
        return catalog.id


async def _seedWithoutVersion(factory) -> int:
    """目录 + 处理任务，但**没有版本行**（存量同步上传目录）。"""
    async with factory() as session:
        catalog = _newCatalog()
        session.add(catalog)
        await session.flush()
        session.add(_newJob(catalog.id))
        await session.commit()
        return catalog.id


@pytest.fixture
def factory(client):
    return dbModule.getSessionFactory()


async def test_future_pending_version_reports_awaiting_effective(client, factory):
    effectiveAt = _todayUtc() + timedelta(days=5)
    catalogId = await _seed(
        factory, effectiveAt=effectiveAt, status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "AWAITING_EFFECTIVE"
    assert body["effectiveAt"] == effectiveAt.isoformat()


async def test_future_published_version_reports_published(client, factory):
    """PUBLISHED + 非空 effectiveAt（未来）仍 ⇒ PUBLISHED。

    锁定「已发布版本可以带 effective_at」这一合法组合；同时守卫
    ``status == PENDING`` 条件（删掉后本用例会误报 AWAITING_EFFECTIVE）。
    """
    effectiveAt = _todayUtc() + timedelta(days=5)
    catalogId = await _seed(
        factory, effectiveAt=effectiveAt, status=VERSION_STATUS_PUBLISHED,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "PUBLISHED"
    assert body["effectiveAt"] == effectiveAt.isoformat()


async def test_published_version_reports_published(client, factory):
    catalogId = await _seed(factory, effectiveAt=None, status=VERSION_STATUS_PUBLISHED)
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "PUBLISHED"
    assert body["effectiveAt"] is None


async def test_past_pending_version_reports_published(client, factory):
    catalogId = await _seed(
        factory, effectiveAt=_todayUtc() - timedelta(days=1),
        status=VERSION_STATUS_PENDING,
    )
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    assert resp.json()["publishState"] == "PUBLISHED"


async def test_no_version_row_reports_published(client, factory):
    """无版本行但有任务 ⇒ PUBLISHED + effectiveAt=null（守卫 ``version is not None``）。"""
    catalogId = await _seedWithoutVersion(factory)
    resp = await client.get(f"/api/v1/documents/{catalogId}/processing", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["publishState"] == "PUBLISHED"
    assert body["effectiveAt"] is None
