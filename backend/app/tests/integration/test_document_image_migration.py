"""document_image_object（批 4b T1）：表结构 / CHECK / 唯一键 / 删除级联。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.domain.document_image_models import (
    IMAGE_OCR_DONE,
    IMAGE_SOURCE_PDF_PAGE,
    DocumentImageObject,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

pytestmark = pytest.mark.integration


async def _seedCatalogAndRun(factory):
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-IMG-{uuid.uuid4().hex[:8]}",
            document_name="x.pdf", document_type="OTHER",
        )
        s.add(catalog)
        await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://qa-knowledge-sources/x.pdf",
            sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
            mime_type="application/pdf", file_size=1, created_by="seed",
            status="PUBLISHED",
        )
        s.add(version)
        await s.flush()
        run = DocumentParseRun(
            version_id=version.id, run_no=1, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        s.add(run)
        await s.commit()
        return catalog.id, version.id, run.id


@pytest.fixture
def factory(client):
    return dbModule.getSessionFactory()


async def test_image_object_round_trip(factory):
    _, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, block_id=None,
            page_number=2, object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            bbox=[0.1, 0.2, 0.3, 0.4], media_key="media/abc.png",
            media_sha256="a" * 64, media_size=10, media_mime="image/png",
            ocr_text="图中文字", ocr_status=IMAGE_OCR_DONE,
        ))
        await s.commit()
        row = (await s.execute(select(DocumentImageObject))).scalars().one()
        assert row.page_number == 2 and row.ocr_text == "图中文字"


async def test_image_object_rejects_bad_source_kind_and_status(factory):
    from sqlalchemy.exc import IntegrityError

    from app.domain.document_image_models import IMAGE_OCR_DONE
    _, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind="nope", media_sha256="b" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        with pytest.raises(IntegrityError):
            await s.commit()
        await s.rollback()
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_sha256="c" * 64, ocr_status="PENDING",
        ))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_delete_document_clears_image_objects_keeps_objects(factory, client):
    catalogId, versionId, runId = await _seedCatalogAndRun(factory)
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=versionId, parse_run_id=runId, page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_key="media/abc.png", media_sha256="d" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        await s.commit()
    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text
    async with factory() as s:
        assert (await s.execute(
            select(func.count()).select_from(DocumentImageObject)
        )).scalar_one() == 0
