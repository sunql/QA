"""V1.4 · B01 发布 / 恢复 / 回滚 / 清理取证（B01.03 / B01.04）。

任务书 ``B01_真实语义召回与版本恢复_Harness_V1.4.md``：

- **B01.03**　插入、核验数量与 ID 及归属，再切换指针。模拟超时后先读回核验，禁止
  假定失败直接重复写入。区分存储可见和语义有效。
- **B01.04**　核对换版、恢复旧指针、重复运行与隔离清理，交同一版本清单给
  A01、B02、C01。

## 与 V1.3 的差别（增量）

V1.3（``test_p0_02_v13_recovery.py``）用**确定性合成向量**证了同一批机械口径。
本文件把向量换成**真实模型**（OpenAI 兼容 ``/v1/embeddings``，端点与模型名由
环境注入，见 ``_v14_b01_support``）⇒ 证的是「真实模型向量下**同样**成立」，
并补上 V1.3 未单独覆盖的三点：

- **存储可见 / 语义有效 / 交付有效**三层分开断言；
- **超时后先读回核验**（写入只发生一次 ⇒ 不重复写入）；
- **换版登记顺序**（换版版本须在上一版发布之后登记）。

（身份核对与语义召回那一半在 ``test_v14_b01_real_semantic.py``。）
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITTEN,
)
from app.services.document_index_publish_service import (
    ERROR_CODE_PUBLISH_CHUNK_MISMATCH,
    verifyAndPublishIndexRun,
)
from app.tests.integration._p002_v13_support import (
    addVersionToCatalog,
    insertCatalogVersion,
    insertIndexRun,
    insertParseRun,
    realV2Rows,
    resetRealV2Collection,
)
from app.tests.integration._v14_b01_support import (
    FIXED_QUERY,
    TRUTH_DOC_V1,
    TRUTH_DOC_V2,
    RealEmbeddingConfig,
    deliveredByQuery,
    documentIdFor,
    embedCorpus,
    flushTimeoutError,
    pointerOf,
    rawSearch,
    readRealEmbeddingConfig,
    seedActiveEmbeddingProvider,
    sessionFactory,
    versionedChunks,
    writeEvidenceCsv,
    writeHandoffManifest,
    writeRun,
)

pytestmark = pytest.mark.asyncio

#: 检索窗口（TopK）。
_TOPK = 10


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session", autouse=True)
def _isolatedMilvusDatabase() -> None:
    """确保**隔离库**存在（惰性创建；不设则连接报 ``database not found``）。"""
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    ensureIsolatedDatabaseForTest()


@pytest.fixture(autouse=True)
def _realMilvusEnv(monkeypatch: pytest.MonkeyPatch) -> Any:
    """隔离库每例重建 v2 集合 + v2 读路径（口径同 V1.3 两个文件）。"""
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    resetRealV2Collection()
    yield
    getSettings.cache_clear()


@pytest.fixture()
def embeddingConfig() -> RealEmbeddingConfig:
    """真实 embedding 服务参数；**未注入 ⇒ skip**（如实登记外部待验）。"""
    config = readRealEmbeddingConfig()
    if config is None:
        pytest.skip(
            "真实 embedding 服务未注入（环境变量 V14_B01_EMBEDDING_BASE_URL / "
            "V14_B01_EMBEDDING_MODEL 缺失）⇒ 真实模型语义召回项为外部待验；"
            "禁止用合成向量冒充"
        )
    return config


@pytest.fixture()
async def activeProvider(
    dbSession: AsyncSession, embeddingConfig: RealEmbeddingConfig
) -> int:
    """把真实 provider 种进测试库（激活行）⇒ 生产解析路径可用。

    依赖 ``dbSession``（其上游 ``client`` 会先 TRUNCATE 全库）⇒ 种入的行不会被
    清库冲掉。
    """
    from app.infrastructure.llm.embedding_provider_factory import (
        resetEmbeddingClientCache,
    )

    providerId = await seedActiveEmbeddingProvider(dbSession, embeddingConfig)
    resetEmbeddingClientCache()
    return providerId


@pytest.fixture(autouse=True)
def _purgeRealRows() -> Any:
    """收尾清掉本轮造出的文档在真实集合里的行（不留残留给别的用例/别的线）。"""
    from app.tests.integration._p002_v13_support import purgeRealV2ByDocument
    from app.tests.integration._v14_b01_support import CREATED_DOCUMENT_IDS

    yield
    for documentId in list(CREATED_DOCUMENT_IDS):
        purgeRealV2ByDocument(documentId)
    CREATED_DOCUMENT_IDS.clear()



# ---------------------------------------------------------------------------
# B01.03：核验数量/ID/归属 → 切指针；超时后先读回；存储可见 vs 语义有效
# ---------------------------------------------------------------------------


async def test_b0103_wrong_ownership_blocks_publish(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B01-C02：数量同但**归属错** ⇒ 禁止发布（指针不动）。

    手法：把某一片段的 ``version_id`` 改成别的版本 ⇒ 数量齐、chunk_id 齐，
    但归属不符 ⇒ 对账第三关拦下（错误码 = 片段不匹配）。
    """
    import app.infrastructure.milvus_client as milvusModule

    documentId = documentIdFor("ownership")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="归属污染候选（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )
    otherVersionId = await addVersionToCatalog(
        dbSession,
        catalogId=catalogId,
        versionNo=2,
        versionLabel="v2.0",
    )

    original = milvusModule.insertDocumentChunksV2

    def pollutedInsert(records):
        polluted = [dict(record) for record in records]
        polluted[0]["version_id"] = otherVersionId  # 归属错（数量/ID 不变）
        return original(polluted)

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", pollutedInsert)

    runId, _chunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )

    rows = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert len(rows) == len(TRUTH_DOC_V1.chunks), "数量相同"
    publish = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert publish["published"] is False, publish
    assert publish["state"] == INDEX_RUN_STATE_WRITTEN, publish

    from app.domain.document_index_models import DocumentIndexRun

    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    assert run.error_code == ERROR_CODE_PUBLISH_CHUNK_MISMATCH, run.error_code
    assert await pointerOf(dbSession, catalogId=catalogId) is None, "指针不得动"


async def test_b0103_publish_requires_verified_count_ids_and_ownership(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.03：插入后**先核验数量/ID/归属**再切指针；区分存储可见与语义有效。

    - **存储可见**：集合里确有该批次的行（query 可读），但**指针未切**时
      生产读取路径零交付（fail-closed）⇒ 存储可见 ≠ 交付；
    - **语义有效**：真实模型同义提问能召回真值片段；
    - 核验通过后才切指针 ⇒ 交付面出现，且归属逐条正确。
    """
    documentId = documentIdFor("verify")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="核验后切指针（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )
    runId, chunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )

    # 1) 存储可见：行数、chunk_id 集合、归属三项逐条核验
    rows = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert len(rows) == len(chunkIds), (len(rows), len(chunkIds))
    assert {str(row.get("chunk_id")) for row in rows} == set(chunkIds)
    assert {str(row.get("document_id")) for row in rows} == {documentId}
    assert {int(row.get("version_id")) for row in rows} == {versionId}
    assert {int(row.get("index_run_id")) for row in rows} == {runId}

    # 2) 指针未切 ⇒ 生产读取路径零交付（存储可见 ≠ 交付）
    assert await pointerOf(dbSession, catalogId=catalogId) is None
    assert await deliveredByQuery(dbSession, queryText=FIXED_QUERY) == []

    # 3) 语义有效：真实模型同义提问在集合级能召回真值
    queryVector = (await embedCorpus([FIXED_QUERY]))[0]
    rawHits = rawSearch(queryVector, topK=_TOPK)
    hitChunkIds = {str(hit.get("chunk_id")) for hit in rawHits}
    assert hitChunkIds & set(chunkIds), "真值片段应被真实模型召回"

    # 4) 核验通过 ⇒ 发布 ⇒ 指针切换 ⇒ 交付面出现且归属正确
    publish = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert publish["state"] == INDEX_RUN_STATE_VERIFIED, publish
    assert publish["published"] is True, publish
    assert await pointerOf(dbSession, catalogId=catalogId) == runId

    delivered = await deliveredByQuery(dbSession, queryText=FIXED_QUERY, topK=_TOPK)
    assert delivered, "发布后应有交付"
    for hit in delivered:
        assert int(hit.get("index_run_id")) == runId
        assert int(hit.get("version_id")) == versionId
        assert str(hit.get("document_id")) == documentId


async def test_b0103_flush_timeout_readback_before_any_rewrite(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B01-C03：flush 超时**后先读回核验**，禁止假定失败直接重复写入。

    手法：``insertDocumentChunksV2`` 先真写再抛超时（数据**已落库**）⇒
    断言：写入只发生一次、读回条数 == 期望条数（**不重写**）、批次可正常发布。
    """
    import app.infrastructure.milvus_client as milvusModule

    documentId = documentIdFor("flushreadback")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="超时读回（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )

    original = milvusModule.insertDocumentChunksV2
    calls: list[int] = []

    def flakyInsert(records):
        calls.append(len(records))
        original(records)  # 数据**真的**落库
        raise flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", flakyInsert)

    runId, chunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )

    assert calls == [len(chunkIds)], f"写入只应发生一次：{calls}"
    # 读回核验（先读回，不重写）
    rows = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert len(rows) == len(chunkIds), f"读回条数不符（不得重复写入）：{len(rows)}"
    assert {str(row.get("chunk_id")) for row in rows} == set(chunkIds)

    publish = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert publish["state"] == INDEX_RUN_STATE_VERIFIED, publish
    assert publish["published"] is True, publish
    assert await pointerOf(dbSession, catalogId=catalogId) == runId
    # 交付面再核一次行数（重写会翻倍）
    finalRows = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert len(finalRows) == len(chunkIds), len(finalRows)


async def test_b0103_flush_timeout_without_data_must_not_publish(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B01-C03（另一半）：超时且**读回无数据** ⇒ 不得发布（指针不动）。"""
    import app.infrastructure.milvus_client as milvusModule
    from app.domain.document_index_models import DocumentIndexRun
    from app.services.document_index_service import shadowWriteV2

    documentId = documentIdFor("flushlost")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="超时未落库（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )

    def failingInsert(records):
        raise flushTimeoutError()

    monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", failingInsert)

    texts = [text for _key, text, _role in TRUTH_DOC_V1.chunks]
    versioned = versionedChunks(versionId, 1, texts)
    embeddings = await embedCorpus(texts)
    parseRunId = await insertParseRun(dbSession, versionId=versionId)
    runId = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=1,
        expectedCount=len(versioned),
        state="WRITING",
        embeddingModel=embeddingConfig.model,
        embeddingDimension=embeddingConfig.dimension,
    )
    written, status = await shadowWriteV2(
        sessionFactory(),
        origin="v14-b01-test",
        snapshot={
            "document_id": documentId,
            "version_id": versionId,
            "effective_date": "",
            "security_level": "",
        },
        chunks=[SimpleNamespace(text=chunk.text) for chunk in versioned],
        embeddings=embeddings,
        versionedChunks=versioned,
        indexRunId=runId,
        parseRunId=parseRunId,
    )
    assert written == 0, written
    assert status == "FAILED", status

    run = await dbSession.get(DocumentIndexRun, runId)
    assert run is not None
    assert run.state == INDEX_RUN_STATE_FAILED, run.state
    assert run.error_code == "INDEX_V2_FLUSH_UNKNOWN", run.error_code
    # 读回核验：确实无数据 ⇒ 不得发布
    assert realV2Rows(f"index_run_id == {runId}", limit=64) == []
    publish = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert publish["published"] is False, publish
    assert await pointerOf(dbSession, catalogId=catalogId) is None


# ---------------------------------------------------------------------------
# B01.04：换版 / 恢复旧指针 / 重复运行 / 隔离清理
# ---------------------------------------------------------------------------


async def test_b0104_rollback_restores_old_version_and_query(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01-C05：恢复旧版本 ⇒ 新查询与历史定位均指向**预期版本**。

    流程：发布 v1 → 换版发布 v2 → 回退到 v1 ⇒

    - 新查询（固定提问）返回 **v1** 的真值文本；
    - 交付项的 ``version_id`` = v1 的版本 id（历史定位一致）；
    - v2 批次零交付（指针批次过滤）。
    """
    from app.services.document_index_publish_service import rollbackToVerifiedRun

    documentId = documentIdFor("rollback")
    catalogId, versionIdV1 = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="换版回退（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )

    runV1, chunkIdsV1 = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionIdV1,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )
    assert (
        await verifyAndPublishIndexRun(
            sessionFactory(), indexRunId=runV1, catalogId=catalogId
        )
    )["published"] is True

    # 换版版本在 v1 发布**之后**登记（版本守卫取 MAX(document_version.id)）
    versionIdV2 = await addVersionToCatalog(
        dbSession,
        catalogId=catalogId,
        versionNo=2,
        versionLabel="v2.0",
    )

    runV2, chunkIdsV2 = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionIdV2,
        runNo=1,
        corpus=TRUTH_DOC_V2,
        config=embeddingConfig,
    )
    assert (
        await verifyAndPublishIndexRun(
            sessionFactory(), indexRunId=runV2, catalogId=catalogId
        )
    )["published"] is True
    assert await pointerOf(dbSession, catalogId=catalogId) == runV2

    # 回退 ⇒ 指针切回 v1 批次
    rollback = await rollbackToVerifiedRun(
        sessionFactory(), catalogId=catalogId, targetIndexRunId=runV1
    )
    assert rollback["rolledBack"] is True, rollback
    assert rollback["fromIndexRunId"] == runV2, rollback
    assert rollback["toIndexRunId"] == runV1, rollback
    assert await pointerOf(dbSession, catalogId=catalogId) == runV1

    delivered = await deliveredByQuery(dbSession, queryText=FIXED_QUERY, topK=_TOPK)
    assert delivered, "回退后固定提问仍应有交付"
    deliveredChunkIds = {str(hit.get("chunk_id")) for hit in delivered}
    assert deliveredChunkIds & set(chunkIdsV1), sorted(deliveredChunkIds)
    assert not (deliveredChunkIds & set(chunkIdsV2)), sorted(deliveredChunkIds)
    assert all(
        int(hit.get("version_id") or 0) == versionIdV1 for hit in delivered
    ), [hit.get("version_id") for hit in delivered]
    assert all(int(hit.get("index_run_id") or 0) == runV1 for hit in delivered)

    writeHandoffManifest(
        documentId=documentId,
        documentName="换版回退（样例）",
        versionV1={
            "versionId": versionIdV1,
            "versionLabel": "v1.0",
            "indexRunId": runV1,
            "chunkIds": list(chunkIdsV1),
        },
        versionV2={
            "versionId": versionIdV2,
            "versionLabel": "v2.0",
            "indexRunId": runV2,
            "chunkIds": list(chunkIdsV2),
        },
        pointerRunId=runV1,
        config=embeddingConfig,
    )


async def test_b0104_repeat_publish_is_idempotent(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.04：重复运行（重放发布）⇒ 指针不动、集合行数不增。"""
    documentId = documentIdFor("repeat")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="重复运行（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )
    runId, chunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )
    first = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert first["published"] is True, first
    rowsAfterFirst = len(realV2Rows(f"index_run_id == {runId}", limit=64))

    second = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert second["state"] == INDEX_RUN_STATE_VERIFIED, second
    assert await pointerOf(dbSession, catalogId=catalogId) == runId
    rowsAfterSecond = len(realV2Rows(f"index_run_id == {runId}", limit=64))
    assert rowsAfterSecond == rowsAfterFirst == len(chunkIds), (
        rowsAfterFirst,
        rowsAfterSecond,
    )


async def test_b0104_isolated_cleanup_leaves_no_residue(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.04：隔离清理 —— 本轮集合可整体清空，**默认库不受影响**。

    记录：清理前/后行数、集合名、逻辑库名、默认库不被触碰的闸门口径。
    """
    from pymilvus import Collection, utility

    from app.infrastructure.milvus_client import _connAlias, getDbName
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )

    documentId = documentIdFor("cleanup")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="隔离清理（样例）",
        versionNo=1,
        versionLabel="v1.0",
    )
    runId, chunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )
    before = len(realV2Rows(f"index_run_id == {runId}", limit=64))
    assert before == len(chunkIds), before

    dbName = getDbName()
    assert dbName != "default", dbName
    collection = Collection(DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias())
    collection.drop()
    assert not utility.has_collection(
        DOCUMENT_EMBEDDINGS_V2_COLLECTION, using=_connAlias()
    ), "隔离集合应已删除"

    writeEvidenceCsv(
        "collection-cleanup.csv",
        ["milvus_database", "collection", "rows_before", "rows_after", "gate"],
        [
            [
                dbName,
                DOCUMENT_EMBEDDINGS_V2_COLLECTION,
                before,
                0,
                "guardIsolatedDatabase（default 库物理拦截）",
            ]
        ],
    )
