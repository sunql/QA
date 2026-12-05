"""批 4b T4：预算/去重/失败语义 + 落表 block_id 回填（真实 PG，OCR 用 monkeypatch）。"""
from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app.domain.document_pipeline_models import DocumentBlock
from app.services import image_evidence_service as svc


def _png(size=(120, 80), color=(10, 20, 30)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class _Settings:
    parseEngineUrl = "http://sidecar"
    parsePageTimeoutS = 20.0


@pytest.fixture
def factory(client):
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


@pytest.fixture()
def ocrStub(monkeypatch):
    calls: list[bytes] = []

    async def _fakeOcr(imageBytes, *, url, timeoutS, transport=None):
        calls.append(imageBytes)
        return "识别文字"

    monkeypatch.setattr(svc, "ocrImage", _fakeOcr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    return calls


async def test_dedupe_ocr_once_and_one_block_per_placement(ocrStub):
    png = _png()
    objects = [
        svc.ImageObject(1, 1, None, png, "image/png", "pptx"),
        svc.ImageObject(2, 1, None, png, "image/png", "pptx"),
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(ocrStub) == 1
    assert len(result.blocks) == 2
    assert all("识别文字" in b.text for b in result.blocks)
    assert len(result.placements) == 2


async def test_small_image_is_skipped_without_ocr(ocrStub):
    tiny = _png(size=(32, 32))
    result = await svc.processImages(
        images=[svc.ImageObject(1, 1, None, tiny, "image/png", "pptx")],
        settings=_Settings(),
    )
    assert ocrStub == []
    assert result.blocks == []
    assert result.placements[0].ocrStatus == "SKIPPED"
    assert result.placements[0].ocrSkipReason == "too_small"


async def test_budget_caps_ocr_calls(ocrStub, monkeypatch):
    monkeypatch.setattr(svc, "MAX_OCR_IMAGES_PER_DOC", 2)
    objects = [
        svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
        for i in range(1, 5)
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(ocrStub) == 2
    skipped = [p for p in result.placements if p.ocrStatus == "SKIPPED"]
    assert {p.ocrSkipReason for p in skipped} == {"budget"}


async def test_engine_unavailable_circuit_breaks(monkeypatch):
    from app.services.parse_engine_client import EngineUnavailableError

    async def _down(*_a, **_k):
        raise EngineUnavailableError("down")

    monkeypatch.setattr(svc, "ocrImage", _down)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    objects = [svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
               for i in range(1, 4)]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(result.blocks) == 0
    assert {p.ocrStatus for p in result.placements} == {"SKIPPED"}
    assert {p.ocrSkipReason for p in result.placements} == {"engine_unavailable"}


async def test_persist_links_block_id_by_locator(client, factory):
    # 造 version/run + 一个图片块（模拟 processImages 产物落盘后的 block 行）
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    from app.domain.models import DocumentCatalog

    async with factory() as s:
        catalog = DocumentCatalog(document_id=f"DOC-P-{uuid.uuid4().hex[:8]}",
                                  document_name="x", document_type="OTHER")
        s.add(catalog)
        await s.flush()
        version = DocumentVersion(catalog_id=catalog.id, version_no=1,
                                  version_label="v1.0", source_key="s3://x",
                                  sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
                                  mime_type="application/pdf", file_size=1,
                                  created_by="seed", status="PUBLISHED")
        s.add(version)
        await s.flush()
        run = DocumentParseRun(version_id=version.id, run_no=1,
                               parser_name="text-blocks", parser_config_hash="h",
                               schema_version=1, quality_status="READY")
        s.add(run)
        await s.flush()
        s.add(DocumentBlock(
            parse_run_id=run.id, block_no=1, block_id="b_1_0001",
            block_type="image", text="[OCR] 识别文字", original_text="[OCR] 识别文字",
            locator={"page": 1, "imageOrdinal": 1, "imageSha256": "f" * 64},
        ))
        await s.commit()
        runId, versionId = run.id, version.id

    placement = svc.ImagePlacement(
        pageNumber=1, objectOrdinal=1, sourceKind="pptx", bbox=None,
        mediaKey="media/f.png", mediaSha256="f" * 64, mediaSize=10,
        mediaMime="image/png", ocrText="识别文字", ocrStatus="DONE",
        ocrSkipReason=None,
    )
    written = await svc.persistImageObjects(
        factory, parseRunId=runId, versionId=versionId, placements=[placement],
    )
    assert written == 1
    async with factory() as s:
        from app.domain.document_image_models import DocumentImageObject
        row = (await s.execute(select(DocumentImageObject))).scalars().one()
        assert row.block_id == "b_1_0001"
