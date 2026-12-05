"""批 4b T6：图片只读端点（ACL / 跨文档 versionId / 非图片块空 / 文件成功与失败）。"""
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
from app.infrastructure.object_storage import ObjectStorageError

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "img-admin", "X-User-Roles": "admin"}
# 非 DB 用户（dbUserId=None）⇒ 默认密级 ["L0","L1"] ⇒ L3 文档 403
LOW_CLEARANCE = {"X-User-Id": "img-viewer", "X-User-Roles": "user"}
PNG_BYTES = b"\x89PNG\r\n\x1a\nfake-image-bytes"


async def _seed(
    factory,
    *,
    blockId: str | None,
    securityLevel: str = "L1",
    mediaKey: str | None = "media/x.png",
):
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-API-{uuid.uuid4().hex[:8]}",
            document_name="x.pdf",
            document_type="OTHER",
            security_level=securityLevel,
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
        image = DocumentImageObject(
            version_id=version.id,
            parse_run_id=run.id,
            block_id=blockId,
            page_number=1,
            object_ordinal=1,
            source_kind="pdf_page",
            media_key=mediaKey,
            media_sha256="e" * 64,
            media_size=10,
            media_mime="image/png",
            ocr_text="图中文字",
            ocr_status="DONE",
        )
        s.add(image)
        await s.commit()
        return catalog.document_id, version.id, blockId, image.id


@pytest.fixture
def factory(client):
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def test_images_by_block_ids(factory, client):
    documentId, versionId, blockId, imageId = await _seed(
        factory, blockId="b_1_0001"
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["images"]
    assert len(rows) == 1 and rows[0]["ocrText"] == "图中文字"
    assert rows[0]["mediaUrl"] == (
        f"/api/v1/documents/{documentId}/images/{imageId}/file"
    )


async def test_non_image_block_returns_empty(factory, client):
    documentId, versionId, _, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds=b_9_9999",
        headers=ADMIN,
    )
    assert resp.status_code == 200 and resp.json()["images"] == []


async def test_empty_block_ids_filters_out_all(factory, client):
    """显式 ``blockIds=``（空串）⇒ 明确要求过滤 ⇒ 空数组（不是「返回全部」）。"""
    documentId, versionId, _, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds=",
        headers=ADMIN,
    )
    assert resp.status_code == 200 and resp.json()["images"] == []


async def test_cross_document_version_rejected(factory, client):
    documentId, _, blockId, _ = await _seed(factory, blockId="b_1_0001")
    _, otherVersionId, _, _ = await _seed(factory, blockId=None)
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={otherVersionId}&blockIds={blockId}",
        headers=ADMIN,
    )
    assert resp.status_code == 404


async def test_image_file_success(factory, client, monkeypatch):
    documentId, _, _, imageId = await _seed(factory, blockId="b_1_0001")
    monkeypatch.setattr(
        "app.infrastructure.object_storage.getSourceObject",
        lambda _key: PNG_BYTES,
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/{imageId}/file", headers=ADMIN
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("image/png")
    assert resp.content == PNG_BYTES


async def test_image_file_null_media_key_404(factory, client):
    documentId, _, _, imageId = await _seed(
        factory, blockId="b_1_0001", mediaKey=None
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/{imageId}/file", headers=ADMIN
    )
    assert resp.status_code == 404


async def test_image_file_not_found(factory, client):
    documentId, _, _, _ = await _seed(factory, blockId="b_1_0001")
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/999999/file", headers=ADMIN
    )
    assert resp.status_code == 404


async def test_image_file_cross_document_rejected(factory, client):
    """图片行存在但属于别的文档版本 ⇒ 404（自增 imageId 不能枚举他人图片）。"""
    _, _, _, imageId = await _seed(factory, blockId="b_1_0001")
    otherDocId, _, _, _ = await _seed(factory, blockId=None)
    resp = await client.get(
        f"/api/v1/documents/{otherDocId}/images/{imageId}/file", headers=ADMIN
    )
    assert resp.status_code == 404


async def test_image_file_storage_unavailable_503(factory, client, monkeypatch):
    documentId, _, _, imageId = await _seed(factory, blockId="b_1_0001")

    def _boom(_key: str) -> bytes:
        raise ObjectStorageError("storage down")

    monkeypatch.setattr(
        "app.infrastructure.object_storage.getSourceObject", _boom
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/{imageId}/file", headers=ADMIN
    )
    assert resp.status_code == 503


async def test_images_l3_document_forbidden(factory, client):
    """低密级用户请求 L3 文档图片 ⇒ 403（ACL 与 /source 同口径）。"""
    documentId, versionId, blockId, _ = await _seed(
        factory, blockId="b_1_0001", securityLevel="L3"
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&blockIds={blockId}",
        headers=LOW_CLEARANCE,
    )
    assert resp.status_code == 403, resp.text


async def test_image_file_l3_document_forbidden(factory, client):
    """低密级用户直接取 L3 图片原图 ⇒ 403（文件端点与列表端点同口径）。"""
    documentId, _, _, imageId = await _seed(
        factory, blockId="b_1_0001", securityLevel="L3"
    )
    resp = await client.get(
        f"/api/v1/documents/{documentId}/images/{imageId}/file",
        headers=LOW_CLEARANCE,
    )
    assert resp.status_code == 403, resp.text


async def test_list_images_defaults_to_latest_parse_run(factory, client):
    """同版本重解析后，默认只返回最新 run 的图片行；parseRunId 可回看旧 run。"""
    suffix = uuid.uuid4().hex[:8]
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id=f"DOC-LATEST-{suffix}",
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
        oldRun = DocumentParseRun(
            version_id=version.id, run_no=1, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        newRun = DocumentParseRun(
            version_id=version.id, run_no=2, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        s.add_all([oldRun, newRun])
        await s.flush()
        for run, ocrText in ((oldRun, "旧run图片"), (newRun, "新run图片")):
            s.add(DocumentImageObject(
                version_id=version.id, parse_run_id=run.id, block_id=None,
                page_number=1, object_ordinal=1, source_kind="pdf_page",
                media_key="media/x.png", media_sha256="e" * 64, media_size=10,
                media_mime="image/png", ocr_text=ocrText, ocr_status="DONE",
            ))
        await s.commit()
        documentId, versionId, oldRunId = catalog.document_id, version.id, oldRun.id

    resp = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}",
        headers=ADMIN,
    )
    assert resp.status_code == 200, resp.text
    assert [row["ocrText"] for row in resp.json()["images"]] == ["新run图片"]

    respOld = await client.get(
        f"/api/v1/documents/{documentId}/images?versionId={versionId}&parseRunId={oldRunId}",
        headers=ADMIN,
    )
    assert respOld.status_code == 200, respOld.text
    assert [row["ocrText"] for row in respOld.json()["images"]] == ["旧run图片"]
