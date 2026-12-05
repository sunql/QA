"""批 4b T6：图片只读端点（ACL / 跨文档 versionId / 非图片块空）。"""
from __future__ import annotations

import uuid

import pytest

from app.domain.document_image_models import DocumentImageObject
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "img-admin", "X-User-Roles": "admin"}


async def _seed(factory, *, blockId: str | None):
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-API-{uuid.uuid4().hex[:8]}",
            document_name="x.pdf",
            document_type="OTHER",
            security_level="L1",
        )
        s.add(catalog)
        await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key="s3://x.pdf",
            sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
            mime_type="application/pdf",
            file_size=1,
            created_by="seed",
            status="PUBLISHED",
        )
        s.add(version)
        await s.flush()
        run = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="text-blocks",
            parser_config_hash="h",
            schema_version=1,
            quality_status="READY",
        )
        s.add(run)
        await s.flush()
        if blockId:
            s.add(
                DocumentBlock(
                    parse_run_id=run.id,
                    block_no=1,
                    block_id=blockId,
                    block_type="image",
                    text="[OCR] x",
                    original_text="[OCR] x",
                    locator={"page": 1, "imageOrdinal": 1},
                )
            )
        s.add(
            DocumentImageObject(
                version_id=version.id,
                parse_run_id=run.id,
                block_id=blockId,
                page_number=1,
                object_ordinal=1,
                source_kind="pdf_page",
                media_key="media/x.png",
                media_sha256="e" * 64,
                media_size=10,
                media_mime="image/png",
                ocr_text="图中文字",
                ocr_status="DONE",
            )
        )
        await s.commit()
        return catalog.document_id, version.id, blockId


@pytest.fixture
def factory(client):
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def test_images_by_block_ids(factory, client):
    documentId, versionId, blockId = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["images"]
    assert len(rows) == 1 and rows[0]["ocrText"] == "图中文字"
    assert rows[0]["mediaUrl"] == (
        f"/api/v1/documents/{documentId}/images/{rows[0]['id']}/file"
    )


async def test_non_image_block_returns_empty(factory, client):
    documentId, versionId, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds=b_9_9999",
        headers=ADMIN,
    )
    assert resp.status_code == 200 and resp.json()["images"] == []


async def test_cross_document_version_rejected(factory, client):
    documentId, _, blockId = await _seed(factory, blockId="b_1_0001")
    _, otherVersionId, _ = await _seed(factory, blockId=None)
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={otherVersionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 404


async def test_image_file_not_found(factory, client):
    documentId, _, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/999999/file", headers=ADMIN
    )
    assert resp.status_code == 404


async def test_image_file_cross_document_rejected(factory, client):
    """图片行存在但属于别的文档版本 ⇒ 404（自增 imageId 不能枚举他人图片）。"""
    documentId, versionId, blockId = await _seed(factory, blockId="b_1_0001")
    otherDocId, _, _ = await _seed(factory, blockId=None)
    listResp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    imageId = listResp.json()["images"][0]["id"]
    resp = await client.get(
        f"/api/v1/documents/{otherDocId}/images/{imageId}/file", headers=ADMIN
    )
    assert resp.status_code == 404
