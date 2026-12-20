"""绘图证据落表 + 媒体 MinIO 持久化 + 删除级联 + Worker 接线（批 2b-iii-a Task 3）。

真实 PostgreSQL + 完整 API 链路；MinIO 用进程内假客户端（只实现本任务用到的
bucket/put/stat）。合成 xlsx 复用绘图提取器单测的包构造辅助（openpyxl 打底 +
zipfile 注入 DrawingML 变体），保证夹具与 Task 2 的单测同源。

**不变量（本测试存在的理由）**：

1. `persistGraphics` 把绘图对象逐条落成 `graphic_evidence`；媒体字节按
   SHA-256 命名写 MinIO，**同一媒体多处放置只存一份**，多行 evidence 共享 key；
2. Task 2 交接裁决：`object_id=None` ⇒ 合成确定性占位符（不跳过证据）；
   `absoluteAnchor` 的 `cell_range=""` 合法；`sheet_index` 0-based ⇒ `page` +1；
3. MinIO 写入失败 ⇒ 证据仍落库，`media_key=None` + warning（存储抖动不毁 parse）；
4. `deleteDocument` 级联按 RESTRICT 删除序：workbook_issue → inspection_item →
   process_step → graphic_relation → graphic_evidence → block → run → version
   （缺一跳恒 500）；
5. Worker PARSE 段对 xlsx 调用提取 + 落表（`run.engine` 不动）。
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
    GraphicEvidence,
    GraphicRelation,
    InspectionItem,
    ProcessStep,
    WorkbookIssue,
)
from app.domain.models import DocumentCatalog
from app.services.drawing_extractor import (
    DrawingExtraction,
    ExtractedGraphic,
    ExtractedMedia,
    extractDrawings,
)
from app.services.graphic_persistence import persistGraphics
from app.services.parse_engine_client import OcrImageError
from app.tests import _pg_support

# 合成 xlsx 辅助与 Task 2 单测同源（openpyxl 骨架 + zipfile 注入 DrawingML）。
from app.tests.unit.test_drawing_extractor import (
    _PNG_BYTES,
    _absoluteAnchor,
    _drawing,
    _drawingRels,
    _injectDrawing,
    _makeWorkbook,
    _oneCellAnchor,
    _shape,
    _twoCellAnchor,
)

_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_BUCKET = "qa-knowledge-sources"
_DEFAULT_BUDGET = {
    "maxObjects": 1000,
    "maxTotalBytes": 100 * 1024 * 1024,
    "maxSingleBytes": 20 * 1024 * 1024,
}
_LOGGER = "app.services.graphic_persistence"


class _FakeMinio:
    """最小 MinIO 替身：记录 put 调用与对象字节；可配置 put 直接失败。"""

    def __init__(self, *, failPut: bool = False) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.putCalls: list[dict[str, Any]] = []
        self.failPut = failPut

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        from types import SimpleNamespace

        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
        if self.failPut:
            raise RuntimeError("minio unavailable")
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content
        self.putCalls.append(
            {
                "bucket": bucket,
                "objectName": objectName,
                "content": content,
                "contentType": content_type,
            }
        )

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture()
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> _FakeMinio:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


def _shapeWithoutId(text: str) -> str:
    """无 ``cNvPr@id`` 的形状（畸形 DrawingML）⇒ 提取器 object_id=None。"""
    return (
        "<xdr:sp><xdr:nvSpPr><xdr:cNvSpPr/></xdr:nvSpPr><xdr:spPr/>"
        f'<xdr:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p>'
        "</xdr:txBody></xdr:sp>"
    )


def _twoSheetWorkbook() -> bytes:
    """两张工作表：冲压（形状/绝对锚点/无 id 形状）+ 注塑（同媒体放置两次）。"""
    xlsx = _makeWorkbook(["冲压", "注塑"])
    xlsx = _injectDrawing(
        xlsx,
        drawingXml=_drawing(
            _twoCellAnchor(_shape(42, ["工序一"])),
            _absoluteAnchor(_shape(9, ["绝对"])),
            _twoCellAnchor(_shapeWithoutId("无编号")),
        ),
        sheetNumber=1,
        drawingNumber=1,
    )
    xlsx = _injectDrawing(
        xlsx,
        drawingXml=_drawing(
            _twoCellAnchor(_pictureAnchor(1)),
            _oneCellAnchor(_pictureAnchor(2)),
        ),
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
        sheetNumber=2,
        drawingNumber=2,
    )
    return xlsx


def _pictureAnchor(picId: int) -> str:
    return (
        f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{picId}" name="Pic {picId}"/>'
        f"<xdr:cNvPicPr/></xdr:nvPicPr><xdr:blipFill>"
        f'<a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch>'
        f"</xdr:blipFill><xdr:spPr/></xdr:pic>"
    )


def _singlePictureWorkbook() -> bytes:
    xlsx = _makeWorkbook(["S"])
    return _injectDrawing(
        xlsx,
        drawingXml=_drawing(_twoCellAnchor(_pictureAnchor(1))),
        relsXml=_drawingRels(("rId1", "image1.png")),
        media={"image1.png": _PNG_BYTES},
    )


async def _seedVersionRun(dbSession: AsyncSession) -> tuple[int, int]:
    """造 catalog + PUBLISHED version + READY run（真实 PG 行）。"""
    catalogRow = await dbSession.execute(
        text(
            "INSERT INTO document_catalog "
            "(document_id, document_name, document_type, version, status, "
            " security_level, storage_url, mime_type, file_size, "
            " effective_date, created_time, updated_time) "
            "VALUES ('DOC-WI-PERSIST', '作业指导书落表测试', 'SOP', 'v1.0', "
            " 'ACTIVE', 'L1', 's3://bucket/typed/obj', :mime, "
            " 4096, DATE '2026-01-01', now(), now()) "
            "RETURNING id"
        ),
        {"mime": _XLSX_MIME},
    )
    catalogId = int(catalogRow.scalar_one())
    await dbSession.commit()

    versionRow = await dbSession.execute(
        text(
            "INSERT INTO document_version "
            "(catalog_id, version_no, version_label, source_key, status, mime_type) "
            "VALUES (:catalog_id, 1, 'v1.0', 's3://bucket/typed/obj', "
            " 'PUBLISHED', :mime) "
            "RETURNING id"
        ),
        {"catalog_id": catalogId, "mime": _XLSX_MIME},
    )
    versionId = int(versionRow.scalar_one())
    await dbSession.commit()

    runRow = await dbSession.execute(
        text(
            "INSERT INTO document_parse_run "
            "(version_id, run_no, parser_name, parser_config_hash, quality_status) "
            "VALUES (:version_id, 1, 'openpyxl', 'abc123', 'READY') "
            "RETURNING id"
        ),
        {"version_id": versionId},
    )
    runId = int(runRow.scalar_one())
    await dbSession.commit()
    return versionId, runId


async def _evidenceRows(
    dbSession: AsyncSession, runId: int
) -> list[GraphicEvidence]:
    rows = await dbSession.execute(
        select(GraphicEvidence)
        .where(GraphicEvidence.parse_run_id == runId)
        .order_by(GraphicEvidence.id)
    )
    return list(rows.scalars().all())


# ---------------------------------------------------------------------------
# 持久化：证据行 + MinIO 哈希命名/去重 + Task 2 交接语义
# ---------------------------------------------------------------------------


async def test_persist_graphics_rows_media_dedupe_and_handoff_decisions(
    dbSession: AsyncSession, fakeMinio: _FakeMinio
) -> None:
    """合成 xlsx → 提取 → 落表：5 条证据、媒体只存一份、裁决语义逐条钉住。"""
    versionId, runId = await _seedVersionRun(dbSession)
    extraction = extractDrawings(_twoSheetWorkbook(), **_DEFAULT_BUDGET)
    assert extraction.warnings == []

    count = await persistGraphics(
        dbSession,
        versionId=versionId,
        parseRunId=runId,
        extraction=extraction,
        sourceType="native_xlsx",
    )
    assert count == 5 == len(extraction.graphics)

    rows = await _evidenceRows(dbSession, runId)
    assert len(rows) == 5
    # FK 与来源类型
    assert all(row.version_id == versionId for row in rows)
    assert all(row.source_type == "native_xlsx" for row in rows)
    assert all(row.confirmation_status == "AUTO" for row in rows)

    # 裁决 ②：absoluteAnchor 的 cell_range="" 合法落库，坐标在 page_coords
    absolute = rows[1]
    assert absolute.anchor_type == "absolute"
    assert absolute.cell_range == ""
    assert absolute.page_coords["pos"] == {"x": 100, "y": 200}

    # 裁决 ③：sheet_index 0-based ⇒ page 持久化为 1-based（防 off-by-one）
    assert [row.page_coords["page"] for row in rows] == [1, 1, 1, 2, 2]
    assert rows[0].sheet_name == "冲压"
    assert rows[3].sheet_name == "注塑"
    # 原坐标 JSONB 不被 page 键破坏
    assert rows[0].page_coords["from"] == {
        "col": 3, "colOff": 0, "row": 7, "rowOff": 0
    }
    assert rows[0].cell_range == "D8:E12"

    # 形状文字落 extracted_text（\n 拼接）；纯形状无媒体 ⇒ media_key NULL
    assert rows[0].object_role == "sp"
    assert rows[0].extracted_text == "工序一"
    assert rows[0].media_key is None
    assert rows[0].media_sha256 is None

    # 裁决 ①：object_id=None ⇒ 合成确定性占位符（ **不跳过**，证据不丢）
    assert rows[0].object_id == "42"
    assert rows[2].object_id == "冲压#obj1"
    assert rows[2].extracted_text == "无编号"

    # 媒体：同一图片两处放置 ⇒ 2 行 evidence 指向同一 media_key；MinIO 只写一次
    import hashlib

    sha = hashlib.sha256(_PNG_BYTES).hexdigest()
    objectName = f"media/{sha}.png"
    for row in rows[3:]:
        assert row.media_key == objectName
        assert row.media_sha256 == sha
        assert row.media_size == len(_PNG_BYTES)
    assert fakeMinio.objects == {(_BUCKET, objectName): _PNG_BYTES}
    assert len(fakeMinio.putCalls) == 1, "同 SHA 字节只应写一次（哈希去重）"
    assert fakeMinio.putCalls[0]["contentType"] == "image/png"


async def test_persist_graphics_keeps_evidence_when_minio_put_fails(
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """MinIO 写入失败 ⇒ 证据照落、media_key=None、warning（存储抖动不毁 parse）。"""
    versionId, runId = await _seedVersionRun(dbSession)
    failing = _FakeMinio(failPut=True)
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: failing
    )
    caplog.set_level(logging.WARNING, logger=_LOGGER)

    extraction = extractDrawings(_singlePictureWorkbook(), **_DEFAULT_BUDGET)
    count = await persistGraphics(
        dbSession,
        versionId=versionId,
        parseRunId=runId,
        extraction=extraction,
        sourceType="native_xlsx",
    )
    assert count == 1

    row = (await _evidenceRows(dbSession, runId))[0]
    assert row.media_key is None, "存储失败不得伪造 media_key"
    # 媒体完整性事实仍保留（可据此重试/核对）
    import hashlib

    assert row.media_sha256 == hashlib.sha256(_PNG_BYTES).hexdigest()
    assert row.media_size == len(_PNG_BYTES)
    assert any("存储失败" in record.getMessage() for record in caplog.records), (
        "存储失败必须留 warning，不得静默吞掉"
    )


async def test_ocr_per_image_fault_continues_remaining_media(
    dbSession: AsyncSession,
    fakeMinio: _FakeMinio,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """单图 OCR 失败（4xx/413/payload error）只跳过该图，后续媒体照常 OCR。

    ``[corrupt, good1, good2]``：corrupt 抛 ``OcrImageError`` ⇒ warning + continue；
    good1/good2 仍各 OCR 一次 —— 不得因一张坏图丢掉全部 OCR 文本
    （否则关联层会冒出假的 IMAGE_MISMATCH）。
    """

    import hashlib
    from types import SimpleNamespace

    versionId, runId = await _seedVersionRun(dbSession)
    corrupt = b"corrupt-image"
    good1 = b"good-image-1"
    good2 = b"good-image-2"

    def media(data: bytes) -> ExtractedMedia:
        return ExtractedMedia(
            media_bytes=data,
            media_sha256=hashlib.sha256(data).hexdigest(),
            media_size=len(data),
            suggested_ext="png",
        )

    def graphic(objectId: str, data: bytes) -> ExtractedGraphic:
        return ExtractedGraphic(
            sheet_index=0,
            sheet_name="S",
            cell_range="A1",
            anchor_type="one_cell",
            object_id=objectId,
            page_coords={},
            object_role="pic",
            text_fragments=[],
            media_sha256=hashlib.sha256(data).hexdigest(),
        )

    extraction = DrawingExtraction(
        graphics=[
            graphic("1", corrupt),
            graphic("2", good1),
            graphic("3", good2),
        ],
        media=[media(corrupt), media(good1), media(good2)],
        warnings=[],
    )

    calls: list[bytes] = []

    async def fakeOcr(imageBytes: bytes, *, url: str, timeoutS: float) -> str:
        if imageBytes == corrupt:
            raise OcrImageError("HTTP 413: image too large")
        calls.append(imageBytes)
        return f"text-{imageBytes.decode()}"

    monkeypatch.setattr(
        "app.services.graphic_persistence.ocrImage", fakeOcr
    )
    monkeypatch.setattr(
        "app.services.graphic_persistence.getSettings",
        lambda: SimpleNamespace(
            parseEngineUrl="http://parse-engine:8100", parsePageTimeoutS=20
        ),
    )
    caplog.set_level(logging.WARNING, logger=_LOGGER)

    await persistGraphics(
        dbSession,
        versionId=versionId,
        parseRunId=runId,
        extraction=extraction,
        sourceType="native_xlsx",
    )

    rows = await _evidenceRows(dbSession, runId)
    assert rows[0].extracted_text is None, "坏图不得伪造 OCR 文本"
    assert rows[1].extracted_text == "[OCR] text-good-image-1"
    assert rows[2].extracted_text == "[OCR] text-good-image-2"
    assert calls == [good1, good2], "后续媒体必须继续尝试"
    assert any(
        "OCR" in record.getMessage() for record in caplog.records
    ), "坏图必须留 warning"


# ---------------------------------------------------------------------------
# 删除级联（RESTRICT 全序）
# ---------------------------------------------------------------------------


async def test_delete_document_cascades_all_new_workinstruction_tables(
    client: Any, dbSession: AsyncSession
) -> None:
    """含四表证据的文档：DELETE 204，新表/块/run/version 全部清空（无 FK 500）。"""
    create = await client.post(
        "/api/v1/documents",
        json={
            "documentId": "DOC-WI-DEL",
            "documentName": "待删除-作业指导书证据",
            "documentType": "SOP",
        },
    )
    assert create.status_code == 201, create.text
    docId = create.json()["id"]

    version = DocumentVersion(
        catalog_id=docId, version_no=1, version_label="v1.0",
        source_key="s3://bucket/typed/obj", status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    run = DocumentParseRun(
        version_id=version.id, run_no=1, parser_name="openpyxl",
        parser_config_hash="abc123", quality_status="READY",
    )
    dbSession.add(run)
    await dbSession.flush()
    block = DocumentBlock(
        parse_run_id=run.id, block_no=1, block_id="b_001",
        block_type="text", text="步骤", original_text="步骤",
    )
    dbSession.add(block)
    await dbSession.flush()

    evidence = GraphicEvidence(
        version_id=version.id, parse_run_id=run.id, sheet_name="冲压",
        cell_range="D8:E12", object_id="42", anchor_type="two_cell",
        source_type="native_xlsx",
    )
    dbSession.add(evidence)
    await dbSession.flush()
    step = ProcessStep(
        version_id=version.id, parse_run_id=run.id, step_block_id=block.id,
        process_name="OP20",
    )
    dbSession.add(step)
    await dbSession.flush()
    dbSession.add_all([
        GraphicRelation(
            version_id=version.id, parse_run_id=run.id,
            step_block_id=block.id, evidence_id=evidence.id, figure_no="图1",
        ),
        InspectionItem(
            version_id=version.id, parse_run_id=run.id,
            process_step_id=step.id, item_name="外观检查",
        ),
        # 批 2b-iii-b Task 4 首个写入方：块级 + run 级（block_id=NULL）问题
        # 都挂 version/run RESTRICT FK，删文档时若不先清 ⇒ 删 block/run 500。
        WorkbookIssue(
            version_id=version.id, parse_run_id=run.id, block_id=block.id,
            issue_code="IMAGE_MISMATCH", detail={"figure_no": "图9"},
        ),
        WorkbookIssue(
            version_id=version.id, parse_run_id=run.id, block_id=None,
            issue_code="UNKNOWN_TEMPLATE", detail={"status": "UNKNOWN"},
        ),
    ])
    # catalog 发布指针指向该版本（真实路径几乎总有指针；删前须先置 NULL）
    catalog = await dbSession.get(DocumentCatalog, docId)
    assert catalog is not None
    catalog.published_version_id = version.id
    await dbSession.commit()

    response = await client.delete(f"/api/v1/documents/{docId}")
    assert response.status_code == 204, response.text
    assert (await client.get(f"/api/v1/documents/{docId}")).status_code == 404

    # 全部新表/解析产物/版本随之清空（任何一跳缺失都会 FK RESTRICT 500）
    for model in (
        WorkbookIssue, InspectionItem, ProcessStep, GraphicRelation,
        GraphicEvidence, DocumentBlock, DocumentParseRun, DocumentVersion,
    ):
        remaining = (
            await dbSession.execute(select(model))
        ).scalars().all()
        assert remaining == [], f"{model.__tablename__} 未级联删除"

    # 用 SELECT（不走 identity map 的陈旧缓存）：API 请求在独立会话删的行。
    catalogRows = (
        await dbSession.execute(
            select(DocumentCatalog).where(DocumentCatalog.id == docId)
        )
    ).scalars().all()
    assert catalogRows == []


# ---------------------------------------------------------------------------
# Worker 接线：xlsx PARSE 段落表
# ---------------------------------------------------------------------------


@pytest.fixture()
async def sessionFactory(pg_engine: Any) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """真实 PG 会话工厂；进出 TRUNCATE 全库（与 worker 集成测试同款）。"""
    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


async def test_worker_pipeline_persists_xlsx_graphic_evidence(
    sessionFactory: async_sessionmaker[AsyncSession],
    fakeMinio: _FakeMinio,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`_executePipeline` 对 xlsx 调用提取 + 落表（解析/embedding/Milvus 打桩）。"""
    from app.services.document_parser import TextBlock
    from app.workers import document_worker

    xlsxBytes = _singlePictureWorkbook()

    async with sessionFactory() as session:
        catalog = DocumentCatalog(
            document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
            document_name="src.xlsx",
            document_type="SOP",
            version="v1.0",
            status="ACTIVE",
            security_level="L1",
            storage_url="s3://bucket/src.xlsx",
            mime_type=_XLSX_MIME,
        )
        session.add(catalog)
        await session.flush()
        catalogId = catalog.id
        version = DocumentVersion(
            catalog_id=catalogId, version_no=1, version_label="v1.0",
            source_key="s3://bucket/src.xlsx", mime_type=_XLSX_MIME,
            status="PENDING",
        )
        session.add(version)
        await session.flush()
        versionId = version.id
        now = datetime.now(UTC)
        job = DocumentProcessingJob(
            catalog_id=catalogId, stage="PARSE", state="LEASED",
            lease_token="test-token", lease_until=now + timedelta(seconds=600),
            next_run_at=now,
        )
        session.add(job)
        await session.commit()
        jobId = job.id

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return xlsxBytes

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[TextBlock]:
        return [
            TextBlock(
                text="工序一", page_number=1, section_name=None, paragraph_no=1
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)

    result = await document_worker._executePipeline(
        sessionFactory,
        catalogId=catalogId,
        jobId=jobId,
        leaseToken="test-token",
    )
    assert result.pageCount == 1

    async with sessionFactory() as session:
        rows = (
            await session.execute(
                select(GraphicEvidence).where(
                    GraphicEvidence.version_id == versionId
                )
            )
        ).scalars().all()
    assert len(rows) == 1
    # ⚠️ 不能用 `putCalls[0]`：批 5b 解析产物落地后，上传/解析链路还会写
    # manifest.json / parse.json，媒体对象**不再**是第一次写入
    # （2026-12-11 integration 普查实证）。按对象名前缀挑出媒体那一次。
    mediaCalls = [
        c for c in fakeMinio.putCalls
        if str(c["objectName"]).startswith("media/")
    ]
    assert len(mediaCalls) == 1, f"媒体对象应只写一次：{fakeMinio.putCalls}"
    assert rows[0].media_key == mediaCalls[0]["objectName"]
    assert rows[0].source_type == "native_xlsx"
    assert rows[0].page_coords["page"] == 1
