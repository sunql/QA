"""批 5b T3：解析产物落盘接线（真实 PG + 真 MinIO）。

守住的语义（与设计稿 §D4 / §D2 对齐）：

1. **三列同事务落库**：`persistParseRun` 返回后，``document_parse_run`` 的
   ``artifact_key`` / ``artifact_hash`` / ``coverage`` 非空，且
   ``artifact_key`` 形如 ``documents/{catalogId}/{versionId}/{runId}/manifest.json``、
   ``artifact_hash`` 为 64 位小写 hex、``coverage`` 为对象（DB CHECK 要求
   ``jsonb_typeof = 'object'``）。
2. **块行与 parse.json 同源**：块行的 ``block_type`` 与 ``parse.json`` 里的
   ``type`` 逐条相等、块行 ``original_text`` 与 ``originalText`` 逐条相等 ⇒
   产物不是「另写一套 JSON」，而是块行的快照。
3. **对象真落 MinIO**：``manifest.json`` / ``parse.json`` 两个对象都存在，
   清单里登记的 ``parse.json`` 哈希与实际字节一致。
4. **写失败降级**：写对象抛 ``ObjectStorageError`` ⇒ 三列留 NULL、run 仍
   ``READY``（检索只依赖块行，产物写失败不得让解析失败）、日志有 warning。
5. **源哈希不符 ⇒ 解析失败**：原件字节与版本行登记的 sha256 不符 ⇒ 抛
   ``SourceHashMismatchError``，**不落 run、不写产物**（证据链不指向错误原件）。

⚠️ **对象存储依赖**：本文件走 ``object_storage.putSourceObject``（桶
``qa-knowledge-sources``）。**有 MinIO 就走真的**（本地开发）；CI 的 integration
分片未启动该桶 ⇒ 退到 **SDK 层内存替身**（``putSourceObject`` / ``getSourceObject``
的真实逻辑仍被执行，只替掉 MinIO SDK 那一层）。**不整体跳过**——跳过 = CI 上
这条用例恒绿 = 假绿。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import DocumentBlock, DocumentParseRun
from app.domain.models import DocumentCatalog
from app.services.document_parser import TextBlock
from app.tests import _pg_support

pytestmark = pytest.mark.integration

#: 真 MinIO 是否配置（本地 .env 有；CI integration 分片无）
_MINIO_READY = bool(os.environ.get("MINIO_ENDPOINT"))

#: 产物目录前缀（与 ``document_artifact_service.ARTIFACT_KEY_PREFIX`` 一致）
_ARTIFACT_PREFIX = "documents"


@pytest.fixture()
async def sessionFactory(
    pg_engine: Any,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """真实 PG 会话工厂；进出都 TRUNCATE 全库（与其它 integration 用例隔离）。"""

    await _pg_support._truncateAll(pg_engine)
    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    yield factory
    await _pg_support._truncateAll(pg_engine)


class _ArtifactStore:
    """产物对象存储的读回口（真 MinIO 或内存替身，见 ``artifactStore`` 夹具）。"""

    def __init__(self, read: Any, cleanup: Any) -> None:
        self._read = read
        self._cleanup = cleanup

    def get(self, objectName: str) -> bytes:
        return self._read(objectName)

    def close(self) -> None:
        self._cleanup()


class _InMemoryMinio:
    """MinIO SDK 客户端的最小替身（CI 无对象存储时的兜底）。

    只实现 ``object_storage`` 真正用到的那几个方法（建桶 / 写 / 读）⇒ 被测
    代码走的**仍是真实的** ``putSourceObject`` / ``getSourceObject`` 逻辑，只有
    SDK 那一层被替掉。
    """

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def put_object(
        self, bucket: str, objectName: str, data: Any, length: int = 0, content_type: str = ""
    ) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def get_object(self, bucket: str, objectName: str) -> Any:
        from types import SimpleNamespace

        if (bucket, objectName) not in self.objects:
            raise RuntimeError(f"NoSuchKey: {objectName}")
        content = self.objects[(bucket, objectName)]
        return SimpleNamespace(
            read=lambda: content,
            close=lambda: None,
            release_conn=lambda: None,
        )


@pytest.fixture()
def artifactStore(monkeypatch: pytest.MonkeyPatch) -> Any:
    """产物对象存储：**有 MinIO 就用真的**（本地开发），否则用内存替身（CI）。

    ⚠️ **不能只依赖真 MinIO**：CI 的 integration 分片**不启动对象存储** ⇒
    「真 MinIO 才有覆盖」= CI 上这条用例恒跳过 = 假绿。故：真 MinIO 可用时走
    真路径，不可用时把 SDK 那一层替掉（``putSourceObject`` / ``getSourceObject``
    的**真实**逻辑仍被执行）。
    """
    import contextlib

    from app.infrastructure import object_storage

    if _MINIO_READY:
        written: list[str] = []
        realPut = object_storage.putSourceObject

        def _trackedPut(objectName: str, content: bytes, contentType: str) -> str:
            written.append(objectName)
            return realPut(objectName, content, contentType)

        monkeypatch.setattr(object_storage, "putSourceObject", _trackedPut)

        def _cleanup() -> None:
            for objectName in written:
                with contextlib.suppress(Exception):
                    object_storage.deleteSourceObject(objectName)

        yield _ArtifactStore(object_storage.getSourceObject, _cleanup)
        return

    fake = _InMemoryMinio()
    monkeypatch.setattr(object_storage, "_getClient", lambda: fake)
    yield _ArtifactStore(
        lambda objectName: fake.get_object(
            object_storage.DEFAULT_BUCKET, objectName
        ).read(),
        lambda: None,
    )


async def _seedCatalogAndVersion(
    factory: async_sessionmaker[AsyncSession],
    *,
    versionSha256: str,
    sourceKey: str,
) -> tuple[int, int]:
    """建「目录 + 版本行」，返回 ``(catalogId, versionId)``。"""

    from app.domain.document_pipeline_models import DocumentVersion

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id="DOC-ARTIFACT-0001",
            document_name="artifact.txt",
            document_type="OTHER",
            version="v1.0",
            status="ACTIVE",
            security_level="L1",
            storage_url=sourceKey,
            content_hash=versionSha256,
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=sourceKey,
            sha256=versionSha256,
            mime_type="text/plain",
            file_size=11,
            status="PUBLISHED",
        )
        session.add(version)
        await session.commit()
        return catalog.id, version.id


def _blocks() -> list[TextBlock]:
    """两个块的解析结果（覆盖 text / table_row 两种类型）。"""

    return [
        TextBlock("第一条 正文", 1, "第一章", 1),
        TextBlock("第二条 正文", 2, "第一章", 2, block_type="table_row"),
    ]


def _contentAddressedKey(contentHash: str, name: str = "doc.txt") -> str:
    """内容寻址原件键（与 ``object_storage.buildSourceObjectName`` 同形态）。"""

    return f"s3://qa-knowledge-sources/sources/{contentHash[:2]}/{contentHash}/{name}"


async def test_persist_parse_run_fills_artifact_columns_and_writes_objects(
    sessionFactory: async_sessionmaker[AsyncSession],
    artifactStore: _ArtifactStore,
) -> None:
    """三列非空 + 块行与 parse.json 同源 + 两个对象真落对象存储。"""

    from app.services.document_parse_persistence import persistParseRun

    contentHash = hashlib.sha256(b"hello world").hexdigest()
    sourceKey = _contentAddressedKey(contentHash)
    catalogId, versionId = await _seedCatalogAndVersion(
        sessionFactory, versionSha256=contentHash, sourceKey=sourceKey
    )

    run = await persistParseRun(
        sessionFactory,
        versionId=versionId,
        blocks=_blocks(),
        pageCount=2,
        parserConfigHash="p" * 64,
        catalogId=catalogId,
        sourceKey=sourceKey,
        sourceSha256=contentHash,
        totalPageCount=2,
    )
    assert run is not None

    async with sessionFactory() as session:
        stored = await session.get(DocumentParseRun, run.id)
        assert stored is not None
        assert stored.quality_status == "READY"
        assert stored.artifact_key == (
            f"{_ARTIFACT_PREFIX}/{catalogId}/{versionId}/{run.id}/manifest.json"
        )
        assert stored.artifact_hash is not None
        assert len(stored.artifact_hash) == 64
        assert stored.artifact_hash == stored.artifact_hash.lower()
        assert isinstance(stored.coverage, dict)
        assert stored.coverage["source"] == "blocks"
        assert stored.coverage["pageCount"] == 2
        assert stored.coverage["blockCount"] == 2

        rows = (
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == run.id)
                    .order_by(DocumentBlock.block_no)
                )
            )
            .scalars()
            .all()
        )

    manifestBytes = artifactStore.get(stored.artifact_key)
    standardizedBytes = artifactStore.get(
        f"{_ARTIFACT_PREFIX}/{catalogId}/{versionId}/{run.id}/parse.json"
    )
    manifest = json.loads(manifestBytes.decode("utf-8"))
    standardized = json.loads(standardizedBytes.decode("utf-8"))

    # 清单登记的 parse.json 哈希必须与实际字节一致
    entry = manifest["artifacts"][0]
    assert entry["path"] == "parse.json"
    assert entry["sha256"] == hashlib.sha256(standardizedBytes).hexdigest()
    assert manifest["source"]["key"] == sourceKey
    assert manifest["source"]["sha256"] == contentHash
    assert manifest["counts"]["blocks"] == 2

    # 块行与 parse.json 逐条同源
    assert len(standardized["blocks"]) == len(rows)
    for row, block in zip(rows, standardized["blocks"], strict=True):
        assert block["type"] == row.block_type
        assert block["originalText"] == row.original_text
        assert block["blockId"] == row.block_id


async def test_artifact_write_failure_degrades_to_null_columns(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """写对象失败 ⇒ 三列留 NULL、run 仍 READY、日志有 warning（降级不阻断）。"""

    from app.infrastructure.object_storage import ObjectStorageError
    from app.services.document_parse_persistence import persistParseRun

    contentHash = hashlib.sha256(b"hello world").hexdigest()
    sourceKey = _contentAddressedKey(contentHash)
    catalogId, versionId = await _seedCatalogAndVersion(
        sessionFactory, versionSha256=contentHash, sourceKey=sourceKey
    )

    def _boom(*_args: Any, **_kwargs: Any) -> str:
        raise ObjectStorageError("minio unavailable")

    monkeypatch.setattr("app.infrastructure.object_storage.putSourceObject", _boom)

    with caplog.at_level("WARNING"):
        run = await persistParseRun(
            sessionFactory,
            versionId=versionId,
            blocks=_blocks(),
            pageCount=2,
            parserConfigHash="p" * 64,
            catalogId=catalogId,
            sourceKey=sourceKey,
            sourceSha256=contentHash,
            totalPageCount=2,
        )
    assert run is not None

    async with sessionFactory() as session:
        stored = await session.get(DocumentParseRun, run.id)
        assert stored is not None
        assert stored.quality_status == "READY", "产物写失败不得让解析失败"
        assert stored.artifact_key is None
        assert stored.artifact_hash is None
        assert stored.coverage is None
    assert any("产物" in record.message for record in caplog.records)


async def test_source_hash_mismatch_fails_parse_without_run(
    sessionFactory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """源哈希不符 ⇒ 解析失败（抛错），**不落 run、不写产物**。"""

    from app.services.document_source_service import SourceHashMismatchError
    from app.workers import document_worker

    contentHash = hashlib.sha256(b"hello world").hexdigest()
    sourceKey = _contentAddressedKey(contentHash)
    # 版本行登记的是**另一个**哈希 ⇒ 与原件（对象键内的内容哈希）脱钩
    catalogId, versionId = await _seedCatalogAndVersion(
        sessionFactory, versionSha256="d" * 64, sourceKey=sourceKey
    )

    async def _fakeReadSource(_storageUrl: str | None) -> bytes:
        return b"hello world"

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", _fakeReadSource
    )

    with pytest.raises(SourceHashMismatchError) as excinfo:
        await document_worker._executePipeline(
            sessionFactory, catalogId=catalogId, jobId=0, leaseToken="lease"
        )
    assert "SOURCE_HASH_MISMATCH" in str(excinfo.value)

    async with sessionFactory() as session:
        runs = (await session.execute(select(DocumentParseRun))).scalars().all()
    assert runs == [], "源哈希不符 ⇒ 不得留下任何 parse_run 行"


def test_verify_source_hash_is_tri_state() -> None:
    """回验结论只有 true / null（设计 §D2：``source.verified`` 绝不写 false）。"""

    from app.services.document_source_service import verifySourceHash

    contentHash = hashlib.sha256(b"hello world").hexdigest()
    sourceKey = _contentAddressedKey(contentHash)

    # 一致 ⇒ True
    assert (
        verifySourceHash(sourceKey=sourceKey, expectedSha256=contentHash) is True
    )
    # 脱钩 ⇒ 抛错
    with pytest.raises(ValueError, match="SOURCE_HASH_MISMATCH"):
        verifySourceHash(sourceKey=sourceKey, expectedSha256="d" * 64)
    # 无可比对的期望（非内容寻址源 / 版本行无哈希）⇒ null（不冒充已验证）
    assert (
        verifySourceHash(
            sourceKey="s3://qa-knowledge-sources/sources/plain.txt",
            expectedSha256=contentHash,
        )
        is None
    )
    assert verifySourceHash(sourceKey=sourceKey, expectedSha256=None) is None
