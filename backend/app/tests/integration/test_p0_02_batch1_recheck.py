"""P0-02 V1.2 增量验收：污染候选（X01）与旧版共存（X02）。

覆盖任务书 §3 的 T04（按失败补修）与 §4 的 X01/X02：

- **X01**：正确 chunk_id 集合但**错误文档 / 错误版本** ⇒ 污染候选不得生效，
  指针不动、可见集合不变（既有 C03 只拦「数量 / ID 集合不符」，
  **不校验片段归属的 document_id / version_id**）。
- **X02**：旧无版本数据（无 version 归属）与当前候选共存 ⇒ 按兼容范围核验，
  缺归属的旧数据不得进入正式结果。

真实 PostgreSQL + Milvus v2 集合替身（`_p002_support` 的 V2Store）。
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import (
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import DocumentCatalog
from app.services.document_index_publish_service import (
    ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    verifyAndPublishIndexRun,
)
from app.tests.integration._p002_support import (
    V2Store,
    enableAsyncUploads,
    expectedChunkIds,
    installFakeMinio,
    installV2Store,
    markerBlocks,
    readChain,
    runWorker,
    stubParser,
    uploadAsync,
    uploadVersion,
)

pytestmark = pytest.mark.asyncio

_BLOCK_COUNT = 3
_V1_TAG = "v1"
_V2_TAG = "v2"


@pytest.fixture()
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> object:
    return installFakeMinio(monkeypatch)


@pytest.fixture()
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> None:
    enableAsyncUploads(monkeypatch)


@pytest.fixture()
def v2Store(monkeypatch: pytest.MonkeyPatch, fakeMinio: object) -> V2Store:
    return installV2Store(monkeypatch, fakeMinio)


async def _seedTwoVersions(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
) -> tuple[int, int, int]:
    """版本 A 上传并发布 + 版本 B 换版并发布 ⇒ (catalogId, runA, runB)。"""
    stubParser(monkeypatch, markerBlocks(_V1_TAG, _BLOCK_COUNT))
    receiptA = await uploadAsync(
        client, key="p002b1-v-a", filename="a.txt", content=b"version-a-bytes",
    )
    assert await runWorker() == "succeeded"

    stubParser(monkeypatch, markerBlocks(_V2_TAG, _BLOCK_COUNT))
    await uploadVersion(
        client, catalogId=receiptA["id"], key="p002b1-v-b",
        filename="b.txt", content=b"version-b-bytes",
    )
    assert await runWorker() == "succeeded"

    catalogId = receiptA["id"]
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    return catalogId, chain.runs[0].id, chain.runs[1].id


async def _insertRun(
    dbSession: AsyncSession, *, versionId: int, runNo: int, expectedCount: int
) -> int:
    """直接落一行 index_run（合成批次：绕过解析/切分，只测发布链）。"""
    from app.config import getSettings

    run = DocumentIndexRun(
        version_id=versionId,
        parse_run_id=versionId,
        run_no=runNo,
        model_id=getSettings().embeddingModel,
        chunk_profile="p002b1-profile",
        expected_count=expectedCount,
        written_count=expectedCount,
        state=INDEX_RUN_STATE_WRITTEN,
    )
    dbSession.add(run)
    await dbSession.commit()
    await dbSession.refresh(run)
    return run.id


def _factory():
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def _latestVersion(dbSession: AsyncSession, *, catalogId: int):
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
    return version


async def _documentIdOf(dbSession: AsyncSession, catalogId: int) -> str:
    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    return catalog.document_id


# ---------------------------------------------------------------------------
# X01：污染候选（chunk_id 集合正确但归属错误）不得发布
# ---------------------------------------------------------------------------


async def test_x01_candidate_with_foreign_document_is_not_published(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """chunk_id 集合**完全正确**，但片段的 document_id 指向**别的文档** ⇒ 禁止发布。

    既有 C03 只拦「数量不齐 / chunk_id 集合不符」；本用例是**归属污染**：
    片段 ID 对得上、条数对得上，但内容属于另一份文档 ⇒ 放行即跨文档泄露。
    """
    catalogId, _runA, _runB = await _seedTwoVersions(
        client, dbSession, monkeypatch, v2Store
    )
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId

    version = await _latestVersion(dbSession, catalogId=catalogId)
    runNo = max(run.runNo for run in chain.runs) + 1
    badRunId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )
    # chunk_id **完全正确**，但 document_id 指向另一个文档 ⇒ 归属污染。
    v2Store.addRows(
        badRunId,
        [
            {
                "vector_id": f"i{badRunId}s{seq:04d}",
                "index_run_id": badRunId,
                "document_id": f"DOC-FOREIGN-{uuid.uuid4().hex[:8]}",
                "version_id": version.id,
                "parse_run_id": version.id,
                "chunk_id": chunkId,
                "chunk_text": "别的文档的片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq, chunkId in enumerate(
                expectedChunkIds(version.id, runNo, _BLOCK_COUNT), start=1
            )
        ],
    )

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=badRunId, catalogId=catalogId
    )

    assert result["published"] is False, "归属污染的候选不得发布"
    assert result["state"] == INDEX_RUN_STATE_WRITTEN, "污染候选不得晋升 VERIFIED"
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner, "指针不得动"
    assert after.visibleChunkIds == chain.visibleChunkIds, "可见集合不得变"
    assert after.runOf(badRunId).state == INDEX_RUN_STATE_WRITTEN
    assert after.runOf(badRunId).errorCode == ERROR_CODE_PUBLISH_CHUNK_MISMATCH


async def test_x01_candidate_with_wrong_version_is_not_published(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """chunk_id 集合正确、document_id 正确，但片段的 version_id 指向**别的版本** ⇒ 禁止发布。"""
    catalogId, _runA, _runB = await _seedTwoVersions(
        client, dbSession, monkeypatch, v2Store
    )
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId

    version = await _latestVersion(dbSession, catalogId=catalogId)
    olderVersion = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.asc())
            .limit(1)
        )
    ).scalars().first()
    assert olderVersion is not None
    runNo = max(run.runNo for run in chain.runs) + 1
    badRunId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )
    v2Store.addRows(
        badRunId,
        [
            {
                "vector_id": f"i{badRunId}s{seq:04d}",
                "index_run_id": badRunId,
                "document_id": await _documentIdOf(dbSession, catalogId),
                # version_id 指向**旧版本** ⇒ 归属污染（版本维）。
                "version_id": olderVersion.id,
                "parse_run_id": version.id,
                "chunk_id": chunkId,
                "chunk_text": "旧版本片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq, chunkId in enumerate(
                expectedChunkIds(version.id, runNo, _BLOCK_COUNT), start=1
            )
        ],
    )

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=badRunId, catalogId=catalogId
    )

    assert result["published"] is False
    assert result["state"] == INDEX_RUN_STATE_WRITTEN
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner, "指针不得动"
    assert after.visibleChunkIds == chain.visibleChunkIds
    assert after.runOf(badRunId).errorCode == ERROR_CODE_PUBLISH_CHUNK_MISMATCH


# ---------------------------------------------------------------------------
# X02：旧无版本数据与当前候选共存 ⇒ 缺归属不得进入正式结果
# ---------------------------------------------------------------------------


async def test_x02_legacy_rows_without_version_are_not_published(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """候选批次里混入**无版本归属**的旧行 ⇒ 不得发布（缺归属不进入正式结果）。

    「旧无版本数据」= 片段没有本 run 的 version_id 归属（历史 v1 态遗留）。
    """
    catalogId, _runA, _runB = await _seedTwoVersions(
        client, dbSession, monkeypatch, v2Store
    )
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId

    version = await _latestVersion(dbSession, catalogId=catalogId)
    runNo = max(run.runNo for run in chain.runs) + 1
    badRunId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )
    documentId = await _documentIdOf(dbSession, catalogId)
    rows = []
    for seq, chunkId in enumerate(
        expectedChunkIds(version.id, runNo, _BLOCK_COUNT), start=1
    ):
        rows.append(
            {
                "vector_id": f"i{badRunId}s{seq:04d}",
                "index_run_id": badRunId,
                "document_id": documentId,
                "version_id": version.id,
                "parse_run_id": version.id,
                "chunk_id": chunkId,
                "chunk_text": "片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
        )
    # 其中一行**没有版本归属**（旧 v1 遗留形态）
    rows[0]["version_id"] = 0
    v2Store.addRows(badRunId, rows)

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=badRunId, catalogId=catalogId
    )

    assert result["published"] is False, "缺归属的候选不得发布"
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner
    assert after.visibleChunkIds == chain.visibleChunkIds
    assert after.runOf(badRunId).state == INDEX_RUN_STATE_WRITTEN


async def test_x02_clean_candidate_still_publishes(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """对照组：归属齐整的候选**仍能**发布（防过度收紧）。"""
    catalogId, _runA, _runB = await _seedTwoVersions(
        client, dbSession, monkeypatch, v2Store
    )
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)

    version = await _latestVersion(dbSession, catalogId=catalogId)
    runNo = max(run.runNo for run in chain.runs) + 1
    goodRunId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )
    documentId = await _documentIdOf(dbSession, catalogId)
    v2Store.addRows(
        goodRunId,
        [
            {
                "vector_id": f"i{goodRunId}s{seq:04d}",
                "index_run_id": goodRunId,
                "document_id": documentId,
                "version_id": version.id,
                "parse_run_id": version.id,
                "chunk_id": chunkId,
                "chunk_text": "片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq, chunkId in enumerate(
                expectedChunkIds(version.id, runNo, _BLOCK_COUNT), start=1
            )
        ],
    )

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=goodRunId, catalogId=catalogId
    )

    assert result["published"] is True, result
    assert result["state"] == INDEX_RUN_STATE_VERIFIED
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == goodRunId
