"""批 4b T5：同步路径接图片管线（真实 PG；OCR/存储/embedding/Milvus 打桩）。"""
from __future__ import annotations

import io
import uuid

import pytest
from PIL import Image

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "img-sync-admin", "X-User-Roles": "admin"}


class _FakeEmbedding:
    async def generateEmbedding(self, text: str, **_kw)-> list[float]:
        return [0.1, 0.2]


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), (1, 2, 3)).save(buffer, format="PNG")
    return buffer.getvalue()


async def test_sync_ingest_standalone_image_produces_image_block_and_row(
    client, monkeypatch
):
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule
    import app.services.rag_service as ragModule
    from app.config import getSettings
    from app.infrastructure import database as dbModule
    from app.services import image_evidence_service as svc

    # OCR 端点仅通过 PARSE_ENGINE_URL 判定「引擎已配置」；空 ⇒ 只落 SKIPPED
    # 证据行、不产块（纯图片文档会被空块检查拒绝）。本用例验的是「产块 + 落表」。
    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()
    try:
        async def _fakeOcr(imageBytes, *, url, timeoutS, transport=None):
            return "图里的字：安全帽"

        monkeypatch.setattr(svc, "ocrImage", _fakeOcr)
        monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
        monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FakeEmbedding())
        monkeypatch.setattr(ragModule, "insertDocumentChunks", lambda records: None)
        monkeypatch.setattr(ragModule, "putSourceObject",
                            lambda key, data, mime: f"s3://{key}")
        # v2 真链外部世界（发布链对账）打桩：本用例只断言图片块/行落库。
        monkeypatch.setattr(milvusModule, "insertDocumentChunksV2",
                            lambda records: len(records))
        monkeypatch.setattr(milvusModule, "queryDocumentChunksV2",
                            lambda expr, **kw: [])
        monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 1)

        documentId = f"DOC-IMG-E2E-{uuid.uuid4().hex[:8]}"
        resp = await client.post(
            "/api/v1/documents/upload",
            params={"documentType": "OTHER", "documentId": documentId},
            files={"file": ("scan.png", _png(), "image/png")},
            headers=ADMIN,
        )
        assert resp.status_code == 201, resp.text

        from sqlalchemy import select

        from app.domain.document_image_models import DocumentImageObject
        from app.domain.document_pipeline_models import DocumentBlock
        async with dbModule.getSessionFactory()() as s:
            images = (await s.execute(select(DocumentImageObject))).scalars().all()
            assert len(images) == 1 and images[0].ocr_text == "图里的字：安全帽"
            assert images[0].block_id is not None
            blocks = (await s.execute(
                select(DocumentBlock).where(DocumentBlock.block_type == "image")
            )).scalars().all()
            assert len(blocks) == 1 and "安全帽" in blocks[0].text
    finally:
        getSettings.cache_clear()


async def test_sync_ingest_image_doc_without_ocr_engine_is_actionable(
    client, monkeypatch
):
    """独立图片 + 未配置 OCR ⇒ 422 明确提示「配置 OCR 引擎」，不是「内容为空」。

    图片媒体已写（内容寻址，同 sha 同 key，无需回滚/无膨胀——见服务注释）。
    """

    from app.config import getSettings
    from app.services import image_evidence_service as svc

    monkeypatch.delenv("PARSE_ENGINE_URL", raising=False)
    getSettings.cache_clear()
    try:
        monkeypatch.setattr(svc, "putSourceObject", lambda key, data, mime: key)
        resp = await client.post(
            "/api/v1/documents/upload",
            params={"documentType": "OTHER"},
            files={"file": ("scan.png", _png(), "image/png")},
            headers=ADMIN,
        )
        assert resp.status_code == 422, resp.text
        assert "OCR 引擎" in resp.json()["detail"]
    finally:
        getSettings.cache_clear()
