"""批 4b T4：预算/去重/失败语义 + 落表 block_id 回填（真实 PG，OCR 用 monkeypatch）。"""
from __future__ import annotations

import io
import time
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

    calls: list[bytes] = []

    async def _down(imageBytes, **_k):
        calls.append(imageBytes)
        raise EngineUnavailableError("down")

    monkeypatch.setattr(svc, "ocrImage", _down)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    objects = [svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
               for i in range(1, 4)]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(calls) == 1  # 熔断后剩余图片不再尝试
    assert len(result.blocks) == 0
    assert {p.ocrStatus for p in result.placements} == {"SKIPPED"}
    assert {p.ocrSkipReason for p in result.placements} == {"engine_unavailable"}


async def test_single_image_ocr_error_does_not_circuit(monkeypatch):
    from app.services.parse_engine_client import OcrImageError

    calls: list[bytes] = []

    async def _ocr(imageBytes, **_k):
        calls.append(imageBytes)
        if len(calls) == 2:
            raise OcrImageError("bad image")
        return "识别文字"

    monkeypatch.setattr(svc, "ocrImage", _ocr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    objects = [svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
               for i in range(1, 4)]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(calls) == 3  # 单图失败不熔断，第 3 张仍 OCR
    assert [p.ocrStatus for p in result.placements] == ["DONE", "FAILED", "DONE"]
    assert result.placements[1].ocrSkipReason == "ocr_failed"
    assert len(result.blocks) == 2


async def test_cached_sha_beats_engine_down(monkeypatch):
    from app.services.parse_engine_client import EngineUnavailableError

    calls: list[bytes] = []
    shared = _png(color=(1, 1, 1))
    other = _png(color=(2, 2, 2))

    async def _ocr(imageBytes, **_k):
        calls.append(imageBytes)
        if len(calls) == 2:
            raise EngineUnavailableError("down")
        return "缓存文字"

    monkeypatch.setattr(svc, "ocrImage", _ocr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    objects = [
        svc.ImageObject(1, 1, None, shared, "image/png", "pptx"),
        svc.ImageObject(1, 2, None, other, "image/png", "pptx"),
        svc.ImageObject(2, 1, None, shared, "image/png", "pptx"),
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(calls) == 2
    assert [p.ocrStatus for p in result.placements] == ["DONE", "SKIPPED", "DONE"]
    assert result.placements[2].ocrSkipReason is None
    assert len(result.blocks) == 2


async def test_failed_sha_is_cached_and_not_retried(monkeypatch):
    from app.services.parse_engine_client import OcrImageError

    calls: list[bytes] = []

    async def _ocr(imageBytes, **_k):
        calls.append(imageBytes)
        raise OcrImageError("bad image")

    monkeypatch.setattr(svc, "ocrImage", _ocr)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
    png = _png()
    objects = [
        svc.ImageObject(1, 1, None, png, "image/png", "pptx"),
        svc.ImageObject(2, 1, None, png, "image/png", "pptx"),
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert len(calls) == 1  # 失败 sha 也 exactly once
    assert [p.ocrStatus for p in result.placements] == ["FAILED", "FAILED"]
    assert {p.ocrSkipReason for p in result.placements} == {"ocr_failed"}


async def test_deadline_exceeded_skips_all_without_ocr(ocrStub):
    """同步路径总预算到期 ⇒ 剩余图片全部 SKIPPED(budget)，OCR 零调用。"""
    objects = [
        svc.ImageObject(1, i, None, _png(color=(i, i, i)), "image/png", "pptx")
        for i in range(1, 4)
    ]
    result = await svc.processImages(
        images=objects, settings=_Settings(),
        deadlineMonotonic=time.monotonic() - 1,
    )
    assert ocrStub == [], "预算到期后不得再调用 OCR"
    assert [p.ocrStatus for p in result.placements] == ["SKIPPED"] * 3
    assert {p.ocrSkipReason for p in result.placements} == {"budget"}


async def test_future_deadline_does_not_skip(ocrStub):
    """正常 deadline（未来）⇒ 照常 OCR。"""
    result = await svc.processImages(
        images=[svc.ImageObject(1, 1, None, _png(), "image/png", "pptx")],
        settings=_Settings(),
        deadlineMonotonic=time.monotonic() + 60,
    )
    assert len(ocrStub) == 1
    assert result.placements[0].ocrStatus == "DONE"


async def test_total_image_bytes_cap_skips_remaining_without_storage(monkeypatch):
    """总量上限：超限图片不存媒体、不 OCR，只落 SKIPPED(budget) 证据行。"""
    stored: list[str] = []
    calls: list[bytes] = []

    async def _fakeOcr(imageBytes, **_kwargs):
        calls.append(imageBytes)
        return "识别文字"

    monkeypatch.setattr(svc, "ocrImage", _fakeOcr)
    monkeypatch.setattr(
        svc, "putSourceObject",
        lambda key, data, mime: stored.append(key) or key,
    )
    first = _png(color=(1, 1, 1))
    second = _png(color=(2, 2, 2))
    monkeypatch.setattr(svc, "MAX_TOTAL_IMAGE_BYTES", len(first) + 1)
    objects = [
        svc.ImageObject(1, 1, None, first, "image/png", "pptx"),
        svc.ImageObject(1, 2, None, second, "image/png", "pptx"),
    ]
    result = await svc.processImages(images=objects, settings=_Settings())
    assert [p.ocrStatus for p in result.placements] == ["DONE", "SKIPPED"]
    assert result.placements[1].ocrSkipReason == "budget"
    assert result.placements[1].mediaKey is None
    assert len(stored) == 1, "超限图片不得写入媒体存储"
    assert len(calls) == 1, "超限图片不得调用 OCR"


async def test_storage_failure_keeps_row_without_media_key(ocrStub, monkeypatch):
    import hashlib

    def _boom(key, data, mime):
        raise RuntimeError("s3 down")

    monkeypatch.setattr(svc, "putSourceObject", _boom)
    png = _png()
    result = await svc.processImages(
        images=[svc.ImageObject(1, 1, None, png, "image/png", "pptx")],
        settings=_Settings(),
    )
    placement = result.placements[0]
    assert placement.mediaKey is None
    assert placement.mediaSha256 == hashlib.sha256(png).hexdigest()
    assert len(result.blocks) == 1  # OCR 与证据行不受存储失败影响


async def test_duplicate_placement_key_kept_once(ocrStub):
    png = _png()
    duplicate = svc.ImageObject(1, 1, None, png, "image/png", "pptx")
    result = await svc.processImages(
        images=[duplicate, duplicate], settings=_Settings(),
    )
    assert len(result.placements) == 1
    assert len(result.blocks) == 1
    assert len(ocrStub) == 1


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


# ---------------------------------------------------------------------------
# 批 4b T5 复审：有图无文的可行动错误（未配置 OCR 引擎）
# ---------------------------------------------------------------------------


class _NoEngineSettings:
    parseEngineUrl = ""
    parsePageTimeoutS = 20.0


async def test_image_doc_without_engine_raises_actionable(monkeypatch):
    """独立图片 + 无 OCR 引擎 ⇒ 明确提示配置 PARSE_ENGINE_URL。"""

    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)

    with pytest.raises(svc.ImageDocWithoutTextError, match="请配置 OCR 引擎"):
        await svc.runImagePipelineForDocument(
            content=_png(), mimeType="image/png", filename="scan.png",
            sidecarImages=[], blocks=[], settings=_NoEngineSettings(),
        )


async def test_image_doc_engine_unavailable_message(monkeypatch):
    """引擎已配置但不可达/冷启动超时 ⇒ 提示「稍后重试」，不是「配置引擎」。"""
    from app.services.parse_engine_client import EngineUnavailableError

    async def _down(imageBytes, **_kwargs):
        raise EngineUnavailableError("connection refused")

    monkeypatch.setattr(svc, "ocrImage", _down)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)

    with pytest.raises(svc.ImageDocWithoutTextError, match="不可达|首次加载超时"):
        await svc.runImagePipelineForDocument(
            content=_png(), mimeType="image/png", filename="scan.png",
            sidecarImages=[], blocks=[], settings=_Settings(),
        )


async def test_image_doc_ocr_empty_text_message(monkeypatch):
    """OCR 跑成功但返回空串 ⇒ 「未能识别到文字」，不误导为未配置引擎。"""

    async def _empty(imageBytes, **_kwargs):
        return ""

    monkeypatch.setattr(svc, "ocrImage", _empty)
    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)

    with pytest.raises(svc.ImageDocWithoutTextError, match="未能从图片中识别到文字"):
        await svc.runImagePipelineForDocument(
            content=_png(), mimeType="image/png", filename="scan.png",
            sidecarImages=[], blocks=[], settings=_Settings(),
        )


async def test_image_doc_with_text_blocks_does_not_raise(monkeypatch):
    """含文字文档即使图片 OCR SKIPPED 也照常通过（只对纯图片文档报错）。"""

    from app.services.document_parser import TextBlock

    monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)

    blocks, placements = await svc.runImagePipelineForDocument(
        content=_png(), mimeType="image/png", filename="scan.png",
        sidecarImages=[], blocks=[TextBlock("正文", 1, None, 1)],
        settings=_NoEngineSettings(),
    )
    assert [block.text for block in blocks] == ["正文"]
    assert len(placements) == 1
    assert placements[0].ocrStatus == "SKIPPED"
