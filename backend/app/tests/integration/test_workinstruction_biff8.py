"""BIFF8 转换接线（批 2b-iii-b 前置）：.xls 生产可用阻塞门。

链路：``upload-async``（.xls + WORK_INSTRUCTION，真实 PG + 进程内假 MinIO）
→ Worker ``runOnce`` →

1. 原始 BIFF8 字节**先**内容寻址落 MinIO ``media/orig/{sha256}.xls``
   （红线：原件持久化，不随文档级联删除；转换失败也不得丢原件）；
2. 转换件走 sidecar ``/convert-xls``（本测试打桩）→ 既有
   ``extractDrawings`` / ``persistGraphics`` 路径不变 ⇒
   ``graphic_evidence.source_type=converted_xls`` 有行 —— 批 2b-iii-a 时
   原始 .xls 字节直接进提取器（non-zip ⇒ 0 证据）的缺口在此闭合；
3. 转换失败 ⇒ 回退 legacy 路径（原始 BIFF8 不产生绘图证据）+ warning，
   Worker 不 500、原件仍在 MinIO。

合成带图工作簿复用 ``test_graphic_persistence`` 的构建辅助（与本批 2b-iii-a
Task 3 的夹具同源），保证转换件即「sidecar 会产出的 xlsx」同形状。
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    DocumentParseRun,
    DocumentVersion,
    GraphicEvidence,
)
from app.infrastructure import database as dbModule
from app.services.parse_engine_client import EngineUnavailableError

# 带图工作簿构建辅助与 2b-iii-a Task 3 集成测试同源。
from app.tests.integration.test_graphic_persistence import (
    _PNG_BYTES,
    _singlePictureWorkbook,
)
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"
_XLS_MIME = "application/vnd.ms-excel"
_LOGGER = "app.services.graphic_persistence"
_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class _FakeMinio:
    """最小 MinIO 替身：记录 put 调用（顺序 + 字节 + content-type）。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.putCalls: list[dict[str, Any]] = []

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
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


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr("app.infrastructure.object_storage._getClient", lambda: fake)
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    # sidecar 地址非空 = 灰度开（与生产部署形态一致）；实际调用被本模块打桩。
    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _stubExternalWorld(monkeypatch: pytest.MonkeyPatch, content: bytes) -> None:
    """打桩读源 / 主解析 / embedding / Milvus；绘图提取与落库保持真实。"""

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return content

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[Any]:
        from app.services.document_parser import TextBlock

        return [
            TextBlock(
                text="工序一", page_number=1, section_name=None, paragraph_no=1
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda documentId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)


async def _upload(
    client: AsyncClient,
    *,
    key: str,
    content: bytes,
    mime: str,
    filename: str,
) -> dict:
    resp = await client.post(
        _PATH,
        files={"file": (filename, content, mime)},
        data={
            "documentType": "SOP",
            "processingMode": "INDEX",
            "parseProfile": "WORK_INSTRUCTION",
        },
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def _evidenceRows(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> list[GraphicEvidence]:
    """Worker 消费任务后，取该 catalog 最新 run 的绘图证据行。"""

    assert await runOnce(factory, workerId="worker-biff8") == "succeeded"

    async with factory() as session:
        version = (
            (
                await session.execute(
                    select(DocumentVersion).where(
                        DocumentVersion.catalog_id == catalogId
                    )
                )
            )
            .scalars()
            .one()
        )
        run = (
            (
                await session.execute(
                    select(DocumentParseRun)
                    .where(DocumentParseRun.version_id == version.id)
                    .order_by(DocumentParseRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )
        rows = (
            (
                await session.execute(
                    select(GraphicEvidence)
                    .where(GraphicEvidence.parse_run_id == run.id)
                    .order_by(GraphicEvidence.id)
                )
            )
            .scalars()
            .all()
        )
    return list(rows)


def _originalXlsKey(xlsBytes: bytes) -> str:
    sha = hashlib.sha256(xlsBytes).hexdigest()
    return f"media/orig/{sha}.xls"


async def test_xls_upload_converts_and_persists_converted_xls_evidence(
    client: AsyncClient,
    asyncEnabled: None,
    fakeMinio: _FakeMinio,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """.xls 端到端：原件先落 MinIO，转换件产出 converted_xls 证据（不再 0 行）。"""

    xlsBytes = (_FIXTURES / "minimal.xls").read_bytes()
    convertedXlsx = _singlePictureWorkbook()
    calls: list[dict[str, Any]] = []

    async def fakeConvertXls(
        content: bytes, *, url: str, timeoutS: float
    ) -> bytes:
        calls.append({"content": content, "url": url, "timeoutS": timeoutS})
        return convertedXlsx

    monkeypatch.setattr(
        "app.services.graphic_persistence.convertXls", fakeConvertXls
    )
    _stubExternalWorld(monkeypatch, xlsBytes)

    receipt = await _upload(
        client,
        key="wi-biff8-ok",
        content=xlsBytes,
        mime=_XLS_MIME,
        filename="装配作业指导书.xls",
    )

    factory = dbModule.getSessionFactory()
    rows = await _evidenceRows(factory, receipt["id"])

    # sidecar 收到的是**原始 BIFF8 字节**（不是转换件）。
    assert len(calls) == 1
    assert calls[0]["content"] == xlsBytes

    # 阻塞门解除：converted_xls 证据有行；媒体落 MinIO。
    assert len(rows) == 1
    assert rows[0].source_type == "converted_xls"
    pngSha = hashlib.sha256(_PNG_BYTES).hexdigest()
    mediaKey = f"media/{pngSha}.png"
    assert rows[0].media_key == mediaKey
    assert fakeMinio.objects[(_BUCKET, mediaKey)] == _PNG_BYTES

    # 原件 .xls 内容寻址落 MinIO（字节逐位一致），且在媒体写入**之前**。
    origKey = _originalXlsKey(xlsBytes)
    assert fakeMinio.objects[(_BUCKET, origKey)] == xlsBytes
    putNames = [call["objectName"] for call in fakeMinio.putCalls]
    assert putNames.index(origKey) < putNames.index(mediaKey), (
        "原件必须先于转换/提取落存储：转换失败也不得丢原件"
    )
    origPut = next(c for c in fakeMinio.putCalls if c["objectName"] == origKey)
    assert origPut["contentType"] == _XLS_MIME


async def test_xls_conversion_failure_falls_back_to_legacy_path(
    client: AsyncClient,
    asyncEnabled: None,
    fakeMinio: _FakeMinio,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """sidecar 不可达 ⇒ warning + legacy 路径（无证据），Worker 不 500、原件仍在。"""

    xlsBytes = (_FIXTURES / "minimal.xls").read_bytes()

    async def failingConvertXls(
        content: bytes, *, url: str, timeoutS: float
    ) -> bytes:
        raise EngineUnavailableError("sidecar connection refused")

    monkeypatch.setattr(
        "app.services.graphic_persistence.convertXls", failingConvertXls
    )
    _stubExternalWorld(monkeypatch, xlsBytes)
    caplog.set_level("WARNING")

    receipt = await _upload(
        client,
        key="wi-biff8-fail",
        content=xlsBytes,
        mime=_XLS_MIME,
        filename="装配作业指导书.xls",
    )

    factory = dbModule.getSessionFactory()
    rows = await _evidenceRows(factory, receipt["id"])

    # legacy 路径：原始 BIFF8 字节不产生绘图证据（与 2b-iii-a 现状一致）。
    assert rows == []
    # 转换失败不得丢原件。
    origKey = _originalXlsKey(xlsBytes)
    assert fakeMinio.objects[(_BUCKET, origKey)] == xlsBytes
    # 失败必须留 warning（本模块 + 提取器 non-zip 各一条），不得静默吞掉。
    assert any(
        record.name == _LOGGER and "转换" in record.getMessage()
        for record in caplog.records
    ), "转换失败必须在本模块留 warning"
