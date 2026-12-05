"""document_image_object（批 4b T1）：表结构 / CHECK / 唯一键 / 删除级联。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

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


async def _seedInterleavedCatalogs(factory):
    """交错造数：令 ``catalog.id`` 与 ``version.id`` 发散。

    只建一个 catalog/version 时（TRUNCATE RESTART IDENTITY）两者 id 恒相同，
    把删除条件错写成 ``version_id == entity.id`` 也会绿。这里刻意让
    ``versionB.id == catalogA.id``、``versionA.id == catalogB.id``——任何
    「拿 catalog.id 当 version_id」的错删/漏删都会在断言处暴露。
    """
    from app.domain.document_pipeline_models import DocumentVersion

    suffix = uuid.uuid4().hex[:8]
    async with factory() as s:
        catalogA = DocumentCatalog(
            document_id=f"DOC-IMG-A-{suffix}",
            document_name="a.pdf", document_type="OTHER",
        )
        catalogB = DocumentCatalog(
            document_id=f"DOC-IMG-B-{suffix}",
            document_name="b.pdf", document_type="OTHER",
        )
        s.add_all([catalogA, catalogB])
        await s.flush()  # catalogA.id=1, catalogB.id=2

        def _version(catalogId: int, name: str) -> DocumentVersion:
            return DocumentVersion(
                catalog_id=catalogId, version_no=1, version_label="v1.0",
                source_key=f"s3://qa-knowledge-sources/{name}",
                sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
                mime_type="application/pdf", file_size=1, created_by="seed",
                status="PUBLISHED",
            )

        versionB = _version(catalogB.id, "b.pdf")
        s.add(versionB)
        await s.flush()  # versionB.id=1（== catalogA.id，专抓混淆）
        versionA = _version(catalogA.id, "a.pdf")
        s.add(versionA)
        await s.flush()  # versionA.id=2（== catalogB.id）
        runA = await _addRun(s, versionA.id)
        runB = await _addRun(s, versionB.id)
        await s.commit()
        return {
            "catalogA": catalogA.id,
            "catalogB": catalogB.id,
            "versionA": versionA.id,
            "versionB": versionB.id,
            "runA": runA,
            "runB": runB,
        }


async def _addRun(session, versionId: int) -> int:
    from app.domain.document_pipeline_models import DocumentParseRun

    run = DocumentParseRun(
        version_id=versionId, run_no=1, parser_name="text-blocks",
        parser_config_hash="h", schema_version=1, quality_status="READY",
    )
    session.add(run)
    await session.flush()
    return run.id


async def test_delete_document_clears_only_target_image_objects(factory, client):
    ids = await _seedInterleavedCatalogs(factory)
    # 前提自检：两序列确实发散（否则本用例抓不到 version_id/catalog.id 混淆）
    assert ids["catalogA"] != ids["versionA"]
    async with factory() as s:
        s.add(DocumentImageObject(
            version_id=ids["versionA"], parse_run_id=ids["runA"], page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_key="media/a.png", media_sha256="d" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        s.add(DocumentImageObject(
            version_id=ids["versionB"], parse_run_id=ids["runB"], page_number=1,
            object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
            media_key="media/b.png", media_sha256="e" * 64,
            ocr_status=IMAGE_OCR_DONE,
        ))
        await s.commit()

    resp = await client.delete(f"/api/v1/documents/{ids['catalogA']}")
    assert resp.status_code == 204, resp.text

    async with factory() as s:
        rows = (await s.execute(select(DocumentImageObject))).scalars().all()
    # 目标文档行被清；另一文档行仍在（不误删他人）
    assert len(rows) == 1
    assert rows[0].version_id == ids["versionB"], (
        "误删/漏删：删除按 catalog.id 当 version_id 圈错集合"
    )


async def test_image_object_rejects_duplicate_placement(factory):
    """UNIQUE(parse_run_id, page_number, object_ordinal) 重复放置 ⇒ 拒绝。"""
    from sqlalchemy.exc import IntegrityError

    _, versionId, runId = await _seedCatalogAndRun(factory)
    payload = dict(
        version_id=versionId, parse_run_id=runId, page_number=1,
        object_ordinal=1, source_kind=IMAGE_SOURCE_PDF_PAGE,
        media_sha256="f" * 64, ocr_status=IMAGE_OCR_DONE,
    )
    async with factory() as s:
        s.add(DocumentImageObject(**payload))
        await s.commit()
    async with factory() as s:
        s.add(DocumentImageObject(**{**payload, "media_sha256": "9" * 64}))
        with pytest.raises(IntegrityError, match="uq_document_image_placement"):
            await s.commit()
        await s.rollback()
