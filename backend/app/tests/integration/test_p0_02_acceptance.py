"""P0-02 验收：知识版本与索引一致性（T02–T04）。

任务书 P0-02 §4 最小验收矩阵（只实现有对应代码/夹具的项）：

| 编号 | 输入与动作 | 预期 |
|---|---|---|
| C01 | 旧版有效，候选写到一半中断 | 旧版仍可读且候选命中 0 |
| C02 | 两个运行并发争用旧指针 | 一次成功，另一运行可重试且不覆盖赢家 |
| C03 | 片段数量相等但 ID 不符或向量不可见 | **禁止发布** |
| C04 | flush 超时后实际已落库 | 复查后不重复插入 |

另含 T03 的两条终态纪律（对应 state-map §11-7）：已完成/已失败的批次不被
并发写入覆盖；``run_no`` 撞车时重取号而不是丢弃整批。

夹具见 ``_p002_support``（两版本 + 同版本两次索引 + 唯一内容标记 + 指针/可见
集合/运行状态读数）。
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import DocumentCatalog
from app.services.document_index_publish_service import (
    ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    ERROR_CODE_PUBLISH_SURPLUS_ROWS,
    verifyAndPublishIndexRun,
)
from app.services.document_index_service import (
    ERROR_CODE_V2_FLUSH_UNKNOWN,
    markIndexRunFailed,
)
from app.tests.integration._p002_support import (
    FakeMinio,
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


# 夹具薄壳：共享件以**普通函数**提供（避免同名参数遮蔽，ruff F811 ——
# 仓内 ``app/tests/unit/_milvus_backfill_support.py`` 同款约定）。
@pytest.fixture()
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> FakeMinio:
    return installFakeMinio(monkeypatch)


@pytest.fixture()
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> None:
    enableAsyncUploads(monkeypatch)


@pytest.fixture()
def v2Store(monkeypatch: pytest.MonkeyPatch, fakeMinio: FakeMinio) -> V2Store:
    return installV2Store(monkeypatch, fakeMinio)

_BLOCK_COUNT = 3
_V1_TAG = "v1"
_V2_TAG = "v2"


# ---------------------------------------------------------------------------
# 夹具：两个文件版本 + 同版本两次索引
# ---------------------------------------------------------------------------


async def _seedTwoVersions(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
) -> tuple[int, int, int]:
    """版本 A 上传并发布 + 版本 B 换版并发布 ⇒ 返回 (catalogId, runA, runB)。"""
    stubParser(monkeypatch, markerBlocks(_V1_TAG, _BLOCK_COUNT))
    receiptA = await uploadAsync(
        client,
        key="p002-v-a",
        filename="a.txt",
        content=b"version-a-bytes",
    )
    assert await runWorker() == "succeeded"

    stubParser(monkeypatch, markerBlocks(_V2_TAG, _BLOCK_COUNT))
    await uploadVersion(
        client,
        catalogId=receiptA["id"],
        key="p002-v-b",
        filename="b.txt",
        content=b"version-b-bytes",
    )
    assert await runWorker() == "succeeded"

    catalogId = receiptA["id"]
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    runs = [run for run in chain.runs]
    assert len(runs) == 2, chain
    runA = runs[0]
    runB = runs[1]
    return catalogId, runA.id, runB.id


# ---------------------------------------------------------------------------
# C01：候选写到一半中断 ⇒ 旧版仍可读、候选命中 0
# ---------------------------------------------------------------------------


async def test_c01_interrupted_candidate_keeps_old_version_visible(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    catalogId, _runA, _runB = await _seedTwoVersions(
        client, dbSession, monkeypatch, v2Store
    )
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert chain.pointerRunId is not None

    # 候选批次：同版本新 run 停在 WRITING（写一半中断）
    candidateVersionId = chain.runs[0].versionId
    assert candidateVersionId is not None
    candidateRunNo = chain.runs[0].runNo + 1
    candidateId = await _insertRun(
        dbSession,
        versionId=candidateVersionId,
        runNo=candidateRunNo,
        expectedCount=_BLOCK_COUNT,
    )
    v2Store.addRows(
        candidateId,
        [
            {
                "vector_id": f"i{candidateId}s{seq:04d}",
                "index_run_id": candidateId,
                "document_id": chain.catalog.document_id,
                "version_id": candidateVersionId,
                "parse_run_id": candidateVersionId,
                "chunk_id": chunkId,
                "chunk_text": "候选片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq, chunkId in enumerate(
                expectedChunkIds(candidateVersionId, candidateRunNo, _BLOCK_COUNT),
                start=1,
            )
        ],
    )

    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == chain.pointerRunId, "候选不得抢指针"
    assert after.visibleChunkIds == chain.visibleChunkIds, "可见集合不得变"
    assert after.visibleChunkIds, "旧版仍可读"
    # 候选批次的片段不在可见集合里（指针过滤 fail-closed）
    candidateRows = v2Store.rowsOfRun(candidateId)
    for row in candidateRows:
        assert row["chunk_id"] not in after.visibleChunkIds


# ---------------------------------------------------------------------------
# C02：两个运行争用旧指针 ⇒ 一次成功，另一不覆盖赢家
# ---------------------------------------------------------------------------


async def test_c02_late_run_does_not_overwrite_pointer(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    catalogId, runA, runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId
    assert winner == runB

    # 旧批次晚到发布：可 VERIFIED，但指针不动
    late = await verifyAndPublishIndexRun(
        _factory(), indexRunId=runA, catalogId=catalogId
    )
    assert late["state"] == INDEX_RUN_STATE_VERIFIED
    assert late["published"] is False

    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner, "晚到的旧批次不得回滚指针"


# ---------------------------------------------------------------------------
# C03：数量相同但片段 ID 不符 ⇒ 禁止发布
# ---------------------------------------------------------------------------


async def test_c03_chunk_set_mismatch_blocks_publish(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    catalogId, runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId

    # 造一个 WRITTEN 的批次，其 Milvus 片段**数量正确但 chunk_id 全错**
    # 取**最新**版本：指针 CAS 的版本守卫要求 run.version_id == MAX(version.id)
    # （发布链只放行当前生效版本），否则用例会被版本守卫拦下而非被待测逻辑拦下。
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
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
                "document_id": await documentIdOf(dbSession, catalogId),
                "version_id": version.id,
                "parse_run_id": version.id,
                # 数量相同、chunk_id 集合**不同**（属于另一个 run_no）
                "chunk_id": f"v{version.id}r{runNo + 100}s{seq:04d}",
                "chunk_text": "错配片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq in range(1, _BLOCK_COUNT + 1)
        ],
    )

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=badRunId, catalogId=catalogId
    )

    assert result["state"] == INDEX_RUN_STATE_WRITTEN, "片段错配不得晋升"
    assert result["published"] is False
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner, "指针不得动"
    badState = after.runOf(badRunId)
    assert badState.state == INDEX_RUN_STATE_WRITTEN
    assert badState.errorCode == ERROR_CODE_PUBLISH_CHUNK_MISMATCH


async def test_c03_surplus_rows_block_publish(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """片段**多出**一条（数量不等）⇒ 同样禁止发布（限次重查后仍不齐）。"""
    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    winner = chain.pointerRunId
    # 取**最新**版本：指针 CAS 的版本守卫要求 run.version_id == MAX(version.id)
    # （发布链只放行当前生效版本），否则用例会被版本守卫拦下而非被待测逻辑拦下。
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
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
                "document_id": await documentIdOf(dbSession, catalogId),
                "version_id": version.id,
                "parse_run_id": version.id,
                "chunk_id": f"v{version.id}r{runNo}s{seq:04d}",
                "chunk_text": "片段",
                "chunk_sequence": seq,
                "page_number": seq,
            }
            for seq in range(1, _BLOCK_COUNT + 2)  # 多一条
        ],
    )

    result = await verifyAndPublishIndexRun(
        _factory(), indexRunId=badRunId, catalogId=catalogId
    )

    assert result["state"] == INDEX_RUN_STATE_WRITTEN
    assert result["published"] is False
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == winner
    assert after.runOf(badRunId).errorCode == ERROR_CODE_PUBLISH_SURPLUS_ROWS


async def test_c03_matching_chunk_set_publishes(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """片段集合**逐条相符** ⇒ 正常发布（防「过度严格」）。"""
    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    # 取**最新**版本：指针 CAS 的版本守卫要求 run.version_id == MAX(version.id)
    # （发布链只放行当前生效版本），否则用例会被版本守卫拦下而非被待测逻辑拦下。
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
    runNo = max(run.runNo for run in chain.runs) + 1
    goodRunId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )
    v2Store.addRows(
        goodRunId,
        [
            {
                "vector_id": f"i{goodRunId}s{seq:04d}",
                "index_run_id": goodRunId,
                "document_id": await documentIdOf(dbSession, catalogId),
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

    assert result["state"] == INDEX_RUN_STATE_VERIFIED
    assert result["published"] is True
    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.pointerRunId == goodRunId


# ---------------------------------------------------------------------------
# T03：终态写入纪律（state-map §11-7）
# ---------------------------------------------------------------------------


async def test_t03_completed_run_is_not_resurrected_after_failure(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """已被并发标 FAILED 的批次，后续「写完」不得把它改回 WRITTEN。"""
    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    # 取**最新**版本：指针 CAS 的版本守卫要求 run.version_id == MAX(version.id)
    # （发布链只放行当前生效版本），否则用例会被版本守卫拦下而非被待测逻辑拦下。
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
    runNo = max(run.runNo for run in chain.runs) + 1
    runId = await _insertRun(
        dbSession,
        versionId=version.id,
        runNo=runNo,
        expectedCount=_BLOCK_COUNT,
    )

    # 并发：清扫把它标 FAILED，随后影子写「完成」到达
    await markIndexRunFailed(
        _factory(), indexRunId=runId, errorCode="INDEX_V2_SHADOW_WRITE_FAILED"
    )
    await _completeRun(_factory(), indexRunId=runId, writtenCount=_BLOCK_COUNT)

    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    state = after.runOf(runId)
    assert state.state == INDEX_RUN_STATE_FAILED, "FAILED 终态不得被 WRITTEN 覆盖"


async def test_t03_failure_marker_does_not_clobber_published_run(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """已 VERIFIED（已发布）的批次，迟到的失败标记不得把它改成 FAILED。"""
    catalogId, runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)

    await markIndexRunFailed(
        _factory(), indexRunId=runA, errorCode="LATE_FAILURE"
    )

    after = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert after.runOf(runA).state == INDEX_RUN_STATE_VERIFIED


async def test_t03_run_no_collision_retries_with_new_number(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """``run_no`` 撞车时重取号重试（而不是整批丢弃）。"""
    from app.services.document_index_service import splitAndOpenIndexRun

    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)
    # 取**最新**版本：指针 CAS 的版本守卫要求 run.version_id == MAX(version.id)
    # （发布链只放行当前生效版本），否则用例会被版本守卫拦下而非被待测逻辑拦下。
    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.id.desc())
            .limit(1)
        )
    ).scalars().first()
    assert version is not None
    parseRunId = await _parseRunId(dbSession, versionId=version.id)

    # 让「最新 run_no」读数落后一拍 ⇒ 首取号必撞车
    import app.services.document_index_run_open as indexModule

    original = indexModule._latestRunNo
    calls = {"n": 0}

    async def staleOnce(sessionFactory, *, versionId):
        """只第一次读数落后一拍 ⇒ 首取号撞车，后续读真实值（自愈）。"""
        calls["n"] += 1
        latest = await original(sessionFactory, versionId=versionId)
        if calls["n"] == 1:
            return max(0, latest - 1)
        return latest

    monkeypatch.setattr(indexModule, "_latestRunNo", staleOnce)

    runId, chunks = await splitAndOpenIndexRun(
        _factory(), versionId=version.id, parseRunId=parseRunId
    )

    assert runId is not None
    assert chunks, "撞车重试后仍应产出分片"
    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    # 撞车后必须取到**比撞车号更大**的新号（不是重试同一个号）
    latestBefore = max(
        r.runNo for r in (await readChain(dbSession, v2Store, catalogId=catalogId)).runs
    )
    assert run.run_no > 1, f"应取到新号，实得 run_no={run.run_no}"
    assert run.run_no <= latestBefore + 1, run.run_no


# ---------------------------------------------------------------------------
# C04：flush 超时 ⇒ 状态未知 ⇒ 复查后不重复插入
# ---------------------------------------------------------------------------


async def test_c04_flush_timeout_with_landed_data_does_not_duplicate(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """flush 超时但数据**已落库** ⇒ 复查后按已写入处理，不重复插入。"""
    import app.infrastructure.milvus_client as milvusModule

    original = milvusModule.insertDocumentChunksV2
    calls: list[int] = []

    def flakyInsert(records):
        calls.append(len(records))
        original(records)  # 数据落库
        raise _flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", flakyInsert)

    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)

    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    assert chain.runs, chain
    assert calls, "应走过 v2 写"
    # **每个批次只写一次**（flush 超时不得触发重复插入）
    assert len(calls) == len(chain.runs), f"每批次应只写一次：{calls}"
    assert all(count == _BLOCK_COUNT for count in calls), calls
    # 复查确认 ⇒ 按已写入记账（**未失败**且计数正确；Worker 随后可能已发布 ⇒ VERIFIED）
    assert all(
        run.state in (INDEX_RUN_STATE_WRITTEN, INDEX_RUN_STATE_VERIFIED)
        and run.writtenCount == _BLOCK_COUNT
        for run in chain.runs
    ), chain.runs
    # 行数不增（每 vector_id 一行）
    for run in chain.runs:
        rows = v2Store.rowsOfRun(run.id)
        assert len(rows) == _BLOCK_COUNT, f"run {run.id} 行数异常：{len(rows)}"


async def test_c04_flush_timeout_without_data_marks_run_failed(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    v2Store: V2Store,
    asyncEnabled: None,
) -> None:
    """flush 超时且数据**确未落库** ⇒ 该批次 FAILED（可重入），不冒充成功。"""
    import app.infrastructure.milvus_client as milvusModule

    def failingInsert(records):
        raise _flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", failingInsert)

    catalogId, _runA, _runB = await _seedTwoVersions(client, dbSession, monkeypatch, v2Store)

    chain = await readChain(dbSession, v2Store, catalogId=catalogId)
    failed = [run for run in chain.runs if run.state == INDEX_RUN_STATE_FAILED]
    assert failed, "写失败的批次应落 FAILED"
    assert failed[0].errorCode == ERROR_CODE_V2_FLUSH_UNKNOWN


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


async def _mkCatalog(dbSession: AsyncSession) -> DocumentCatalog:
    """建一个 ACTIVE 目录行（检索与发布链的对照面）。"""
    catalog = DocumentCatalog(
        document_id=f"DOC-T07-{uuid.uuid4().hex[:8]}",
        document_name="t07.txt",
        document_type="SOP",
        ai_context_enabled=True,
        status="ACTIVE",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)
    return catalog


async def _mkVersion(dbSession: AsyncSession, *, catalogId: int):
    """建一个版本行（发布链的版本守卫需要它）。"""
    from app.domain.document_pipeline_models import DocumentVersion

    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=1,
        version_label="v1.0",
        source_key="s3://qa-knowledge-sources/t07.txt",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.commit()
    await dbSession.refresh(version)
    return version


async def documentIdOf(dbSession: AsyncSession, catalogId: int) -> str:
    """取目录的真实 document_id（替身必须用真值，否则「不可见」是因文档未知）。"""
    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    return catalog.document_id


def _factory():
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def _insertRun(
    dbSession: AsyncSession,
    *,
    versionId: int,
    runNo: int,
    expectedCount: int,
) -> int:
    """直接落一行 index_run（合成批次：绕过解析/切分，只测发布链）。"""
    from app.config import getSettings

    run = DocumentIndexRun(
        version_id=versionId,
        parse_run_id=versionId,  # 非哨兵（发布链拒绝 parse_run_id 为空/0）
        run_no=runNo,
        model_id=getSettings().embeddingModel,
        chunk_profile="p002-profile",
        expected_count=expectedCount,
        written_count=expectedCount,
        state=INDEX_RUN_STATE_WRITTEN,
    )
    dbSession.add(run)
    await dbSession.commit()
    await dbSession.refresh(run)
    return run.id


async def _parseRunId(dbSession: AsyncSession, *, versionId: int) -> int:
    """取该版本的 parse run id（没有就造一个）。"""
    from app.domain.document_pipeline_models import DocumentParseRun

    row = (
        await dbSession.execute(
            select(DocumentParseRun).where(
                DocumentParseRun.version_id == versionId
            )
        )
    ).scalars().first()
    if row is not None:
        return row.id
    parseRun = DocumentParseRun(
        version_id=versionId,
        run_no=1,
        parser_name="p002-support",
        parser_config_hash="p002-support-hash",
        quality_status="READY",
    )
    dbSession.add(parseRun)
    await dbSession.commit()
    await dbSession.refresh(parseRun)
    return parseRun.id


async def _completeRun(sessionFactory, *, indexRunId: int, writtenCount: int) -> None:
    """触发「影子写完成」记账（内部私有函数，走生产同一条路）。"""
    from app.services.document_index_service import _completeIndexRun

    await _completeIndexRun(
        sessionFactory, indexRunId=indexRunId, writtenCount=writtenCount
    )


def _flushTimeoutError() -> Exception:
    """构造与 pymilvus flush 超时同款的异常（消息特征一致）。"""
    from pymilvus.exceptions import MilvusException

    return MilvusException(
        message="wait for flush timeout, collection: document_embeddings_v2, flusht_ts: 1"
    )


# ---------------------------------------------------------------------------
# T06 治理读路径：停用 / 归档的文档不得再被检索到
# ---------------------------------------------------------------------------


async def test_t06_disabled_document_is_not_retrievable(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``status=EXPIRED`` 的文档：检索命中必须被丢弃（P0-02 T06）。

    修复前：RAG v1/v2 都不看 ``document_catalog.status`` ⇒ 已停用的文档
    仍能被检索到、命中内容照旧返回（state-map §11-13）。
    """
    import app.services.rag_service as ragModule

    documentId = f"DOC-T06-{uuid.uuid4().hex[:8]}"

    async def _seed(status: str) -> None:
        from app.domain.models import DocumentCatalog

        await dbSession.execute(
            DocumentCatalog.__table__.delete().where(
                DocumentCatalog.document_id == documentId
            )
        )
        dbSession.add(
            DocumentCatalog(
                document_id=documentId,
                document_name="停用测试.txt",
                document_type="SOP",
                ai_context_enabled=True,
                status=status,
            )
        )
        await dbSession.commit()

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1] * 1024

    monkeypatch.setattr(
        ragModule, "_getEmbeddingService", lambda: _FixedEmbedding()
    )
    monkeypatch.setattr(
        ragModule,
        "searchDocumentChunks",
        lambda *_a, **_k: [
            {
                "document_id": documentId,
                "chunk_id": "chunk-0",
                "chunk_text": "命中正文",
                "chunk_sequence": 0,
                "distance": 0.01,
                "page_number": 1,
                "paragraph_no": 1,
                "section_name": "章节",
            }
        ],
    )

    svc = ragModule.RagService()

    await _seed("ACTIVE")
    activeHits = await svc.searchDocuments("任意查询", session=dbSession)
    assert [h["document_id"] for h in activeHits] == [documentId], "ACTIVE 应可检索"

    await _seed("EXPIRED")
    expiredHits = await svc.searchDocuments("任意查询", session=dbSession)
    assert expiredHits == [], "停用（EXPIRED）的文档不得再被检索到"

    await _seed("ARCHIVED")
    archivedHits = await svc.searchDocuments("任意查询", session=dbSession)
    assert archivedHits == [], "归档（ARCHIVED）的文档不得再被检索到"


async def test_t07_reconcile_query_error_retries_before_failing(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Milvus 查询瞬时异常 ⇒ **退避重试**，不立刻把批次钉死（P0-02 T07）。

    修复前：查询异常立即返回（只计数不齐才重试）⇒ 一次抖动就让本可发布的批次
    停在 WRITTEN + ``INDEX_V2_PUBLISH_RECONCILE_ERROR``。
    """
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_index_publish_service as publishModule

    calls = {"n": 0}

    def flakyQuery(expr, *, outputFields, limit=10, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("milvus query transient failure")
        # 归属字段必须与真实目录/版本一致（P0-02 V1.2 X01：对账核归属）——
        # 这里用闭包里的 catalog/version 取真值，不写死字面量。
        return [
            {
                "document_id": catalog.document_id,
                "page_number": 1,
                "chunk_id": f"v{version.id}r1s0001",
                "chunk_sequence": 1,
                "version_id": version.id,
            }
        ]

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", flakyQuery)
    monkeypatch.setattr(publishModule, "RECONCILE_ATTEMPTS", 3)
    monkeypatch.setattr(publishModule, "RECONCILE_RETRY_INTERVAL_SECONDS", 0.01)

    from app.domain.document_index_models import DocumentIndexRun

    # 造真实的 catalog → version → parse_run（parse_run_id 有 FK ⇒ 不能瞎填）
    catalog = await _mkCatalog(dbSession)
    version = await _mkVersion(dbSession, catalogId=catalog.id)
    parseRunId = await _parseRunId(dbSession, versionId=version.id)
    run = DocumentIndexRun(
        version_id=version.id,
        parse_run_id=parseRunId,
        run_no=1,
        model_id="t07",
        chunk_profile="t07",
        expected_count=1,
        written_count=1,
        state="WRITTEN",
    )
    dbSession.add(run)
    await dbSession.commit()

    result = await publishModule.verifyAndPublishIndexRun(
        _factory(), indexRunId=run.id, catalogId=catalog.id
    )

    # 前两次查询异常 ⇒ 退避重试；第三次正常 ⇒ 对账通过 ⇒ 正常发布
    assert calls["n"] == 3, f"应退避重试到第三次，实得 {calls['n']} 次"
    assert result["state"] == "VERIFIED", result
    assert result["published"] is True
