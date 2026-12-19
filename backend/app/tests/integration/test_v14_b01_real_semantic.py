"""V1.4 · B01 真实语义召回 —— 身份核对与语义召回取证（B01.01 / B01.02）。

任务书 ``B01_真实语义召回与版本恢复_Harness_V1.4.md``：

- **B01.01**　核对真实模型名、版本、维数、度量、归一化与集合身份。列出全部 HNSW
  调用，已走统一函数只登记证据。
- **B01.02**　使用隔离命名空间与 D04 许可的真实模型。为固定同义提问准备真值 ID、
  干扰文档和两版文档，记录 TopK、排名和召回分母。

## 与 V1.3 的差别（增量）

V1.3（``test_p0_02_v13_real_milvus.py`` / ``test_p0_02_v13_recovery.py``）在真实
集合上证的是**机械口径**，向量是确定性合成向量 ⇒ **语义召回质量未证**。

本文件把向量换成**真实模型**（OpenAI 兼容 ``/v1/embeddings``，端点与模型名由
环境注入，见 ``_v14_b01_support``）⇒ 本文件证的是**语义口径**：真值召回率、
排名、漏召、干扰文档排序。

⚠️ **真实模型不可用时本文件整体 skip**（不静默改用合成向量冒充语义结果）——
对应归档里的「外部待验」条目。

（发布 / 恢复 / 回滚 / 清理那一半在 ``test_v14_b01_publish_recovery.py``。）
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.document_index_publish_service import verifyAndPublishIndexRun
from app.tests.integration._p002_v13_support import (
    addVersionToCatalog,
    insertCatalogVersion,
    realV2Rows,
    resetRealV2Collection,
)
from app.tests.integration._v14_b01_support import (
    DISTRACTOR_DOC,
    FIXED_QUERY,
    TRUTH_DOC_V1,
    TRUTH_DOC_V2,
    TRUTH_KEYS,
    RealEmbeddingConfig,
    deliveredByQuery,
    documentIdFor,
    embedCorpus,
    pointerOf,
    rawSearch,
    readRealEmbeddingConfig,
    seedActiveEmbeddingProvider,
    sessionFactory,
    vectorNorm,
    writeEvidenceCsv,
    writeEvidenceJson,
    writeRun,
)

pytestmark = pytest.mark.asyncio

#: 检索窗口（TopK）。
_TOPK = 10
#: 召回率口径的窗口（Recall@K 的 K）。
_RECALL_K = 5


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
# B01.01：模型 / 维数 / 度量 / 归一化 / 集合身份
# ---------------------------------------------------------------------------


async def test_b0101_embedding_identity_matches_active_provider(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.01：解析出的当前身份 = 激活 provider；真实向量维数与归一化口径核对。

    断言要点：

    - 生效身份（``resolveCurrentEmbeddingIdentity``）= 激活 provider 的
      ``(provider_type, model_name, dimension)``；
    - 真实模型输出维数 == provider 声明维数（1024）；
    - **归一化**：真实向量 L2 范数 ≈ 1 ⇒ 与集合的 L2 度量自洽（归一化后
      L2 序 ≡ 余弦序）；
    - 端点是内网（内部模型 ⇒ 受控数据恒授权，且样本不出内网）。
    """
    from app.services.model_gateway.embedding_identity import (
        resolveCurrentEmbeddingIdentity,
    )

    identity = await resolveCurrentEmbeddingIdentity(dbSession)
    assert identity.providerType == embeddingConfig.providerType, identity
    assert identity.modelName == embeddingConfig.model, identity
    assert identity.dimension == embeddingConfig.dimension, identity

    vectors, promptTokens, modelName = await _embedWithUsage(["到货统计口径核对"])
    assert modelName == embeddingConfig.model, modelName
    assert promptTokens > 0, f"真实服务应回报 prompt_tokens（计量证据）：{promptTokens}"
    assert len(vectors[0]) == embeddingConfig.dimension, len(vectors[0])
    norm = vectorNorm(vectors[0])
    assert abs(norm - 1.0) < 1e-3, f"真实模型向量应已 L2 归一化：norm={norm}"
    assert embeddingConfig.isInternal(), (
        "本轮只允许内网 embedding 端点（内部模型恒授权；样本不出内网）："
        f"{embeddingConfig.baseUrl}"
    )


async def test_b0101_collection_contract_metric_and_dimension(
    activeProvider: int, embeddingConfig: RealEmbeddingConfig
) -> None:
    """B01.01：集合身份 + 度量 + 维数（真实集合上的实测读数）。

    - 逻辑库名 = **隔离库**（非 ``default``）；
    - 集合名 = ``document_embeddings_v2``；
    - schema 的 embedding 维数 = provider 维数；
    - 索引 = HNSW，``metric_type=L2``（归一化向量下与余弦同序）。
    """
    from app.infrastructure.milvus_client import (
        ensureDocumentCollectionV2,
        getDbName,
    )
    from app.infrastructure.milvus_collections import (
        DOCUMENT_EMBEDDINGS_V2_COLLECTION,
    )

    dbName = getDbName()
    assert dbName and dbName != "default", f"必须用隔离库：{dbName}"
    collection = ensureDocumentCollectionV2()
    assert collection.name == DOCUMENT_EMBEDDINGS_V2_COLLECTION, collection.name

    fields = {field.name: field for field in collection.schema.fields}
    vectorField = fields["embedding"]
    assert vectorField.dim == embeddingConfig.dimension, vectorField.dim

    # pymilvus 3.0.1：索引参数挂在 ``Index.params``（index_type/metric_type/params）
    indexInfo = next(
        index for index in collection.indexes if index.field_name == "embedding"
    ).params
    indexType = indexInfo.get("index_type")
    metricType = indexInfo.get("metric_type")
    params = indexInfo.get("params") or {}
    assert indexType == "HNSW", indexInfo
    assert metricType == "L2", indexInfo
    assert str(params.get("M")) == "16", params
    assert str(params.get("efConstruction")) == "200", params

    writeEvidenceJson(
        "collection-contract.json",
        {
            "milvusDatabase": dbName,
            "collection": collection.name,
            "vectorDimension": vectorField.dim,
            "indexType": indexType,
            "metricType": metricType,
            "indexParams": params,
            "embeddingProvider": embeddingConfig.describe(),
        },
    )


async def test_b0101_search_with_limit_above_64_after_reconnect(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01-C01：断连重连 + ``limit > 64`` ⇒ 健康检查执行、``ef`` 不低于 limit。

    Milvus 服务端硬校验 ``ef >= k``（写死 ef=64 而 limit=80 ⇒ code=65535 拒搜）。
    本例走「写入 → 断连 → 重连 → 大 limit 检索」四步，验证统一函数
    ``hnswSearchParams`` 的动态 ef 真的生效（不抛拒搜错误）。
    """
    from pymilvus import connections

    from app.infrastructure.milvus_client import _connAlias, hnswSearchParams

    largeLimit = 80
    params = hnswSearchParams(largeLimit)
    assert params["params"]["ef"] >= largeLimit, params

    documentId = documentIdFor("limit")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName="大 limit 检索（样例）",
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
    assert (
        await verifyAndPublishIndexRun(
            sessionFactory(), indexRunId=runId, catalogId=catalogId
        )
    )["published"] is True

    connections.disconnect(alias=_connAlias())  # 断连（下次调用自动重连）
    queryVector = (await embedCorpus([FIXED_QUERY]))[0]
    hits = rawSearch(queryVector, topK=largeLimit)
    assert isinstance(hits, list), hits
    assert len(hits) <= largeLimit, len(hits)
    assert len(hits) == len(chunkIds), f"重连后应仍能查到全部片段：{len(hits)}"


# ---------------------------------------------------------------------------
# B01.02：真实模型语义召回（真值 / 干扰 / 两版）
# ---------------------------------------------------------------------------


async def test_b0102_real_model_semantic_recall_with_ground_truth(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.02：固定同义提问 → 真值召回、排名、TopK 与**召回分母**。

    口径：

    - **召回分母 = 真值片段数**（``len(TRUTH_KEYS)`` = 2），不是命中数、不是 topK；
    - Recall@K = topK 窗口内命中的真值片段数 / 分母；
    - 漏召 = 分母里没进窗口的真值片段（逐条列出）；
    - 干扰文档（用词相近但答非所问）同批入库 ⇒ 记录其排名，验证真值不被挤掉。
    """
    documentId = documentIdFor("truth-doc")
    catalogId, versionId = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName=TRUTH_DOC_V1.documentName,
        versionNo=1,
        versionLabel="v1.0",
    )
    distractorDocumentId = documentIdFor("distractor-doc")
    _distractorCatalogId, distractorVersionId = await insertCatalogVersion(
        dbSession,
        documentId=distractorDocumentId,
        documentName=DISTRACTOR_DOC.documentName,
        versionNo=1,
        versionLabel="v1.0",
    )

    runId, truthChunkIds = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionId,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )
    distractorRunId, distractorChunkIds = await writeRun(
        dbSession,
        documentId=distractorDocumentId,
        versionId=distractorVersionId,
        runNo=1,
        corpus=DISTRACTOR_DOC,
        config=embeddingConfig,
    )

    publish = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runId, catalogId=catalogId
    )
    assert publish["state"] == "VERIFIED", publish
    assert publish["published"] is True, publish

    queryVector = (await embedCorpus([FIXED_QUERY]))[0]
    hits = rawSearch(queryVector, topK=_TOPK)
    assert hits, "真实模型向量检索必须有命中"

    # chunk_id → 语料键 + 角色（真值判定）
    keyByChunkId: dict[str, str] = {}
    roleByKey: dict[str, str] = {}
    for seq, (key, _text, role) in enumerate(TRUTH_DOC_V1.chunks, start=1):
        keyByChunkId[f"v{versionId}r1s{seq:04d}"] = key
        roleByKey[key] = role
    for seq, (key, _text, role) in enumerate(DISTRACTOR_DOC.chunks, start=1):
        keyByChunkId[f"v{distractorVersionId}r1s{seq:04d}"] = key
        roleByKey[key] = role

    truthKeys = set(TRUTH_KEYS)
    rankByKey: dict[str, int] = {}
    rows: list[list[Any]] = []
    for rank, hit in enumerate(hits, start=1):
        chunkId = str(hit.get("chunk_id"))
        key = keyByChunkId.get(chunkId, "")
        if key and key not in rankByKey:
            rankByKey[key] = rank
        rows.append(
            [
                rank,
                chunkId,
                key,
                hit.get("document_id"),
                hit.get("version_id"),
                hit.get("index_run_id"),
                round(float(hit.get("distance", 0.0)), 6),
                roleByKey.get(key, "other"),
            ]
        )

    denominator = len(TRUTH_KEYS)
    topKKeys = [
        keyByChunkId.get(str(hit.get("chunk_id")), "") for hit in hits[:_RECALL_K]
    ]
    hitTruthCount = sum(1 for key in topKKeys if key in truthKeys)
    recallAtK = hitTruthCount / denominator
    missed = sorted(truthKeys - {key for key in topKKeys if key in truthKeys})

    assert denominator == 2, denominator
    assert hitTruthCount >= 1, (
        f"真实模型应在 Recall@{_RECALL_K} 窗口内至少命中一个真值片段：{topKKeys}"
    )
    assert recallAtK == hitTruthCount / denominator

    # 真值片段必须**存储可见**（集合里确实有这一行）
    rowsInRun = realV2Rows(f"index_run_id == {runId}", limit=64)
    assert {str(row.get("chunk_id")) for row in rowsInRun} >= set(truthChunkIds)

    writeEvidenceCsv(
        "topk.csv",
        [
            "rank",
            "chunk_id",
            "corpus_key",
            "document_id",
            "version_id",
            "index_run_id",
            "distance_l2",
            "role",
        ],
        rows,
    )
    writeEvidenceJson(
        "recall.json",
        {
            "query": FIXED_QUERY,
            "model": embeddingConfig.model,
            "dimension": embeddingConfig.dimension,
            "requestedTopK": _TOPK,
            "actualHits": len(hits),
            "recallK": _RECALL_K,
            "recallDenominator": denominator,
            "recallAtK": recallAtK,
            "missedTruthKeys": missed,
            "rankByCorpusKey": rankByKey,
            "truthRunId": runId,
            "distractorRunId": distractorRunId,
            "distractorChunkIds": distractorChunkIds,
        },
    )


async def test_b0102_two_versions_same_document_different_wording(
    dbSession: AsyncSession,
    activeProvider: int,
    embeddingConfig: RealEmbeddingConfig,
) -> None:
    """B01.02：两版同名文档 ⇒ 真值片段**改写**后仍可被同义提问召回。

    换版（v2.0）后指针切到新版批次 ⇒ 提问命中**新版**的真值文本（旧版零交付），
    且新版的措辞与提问用词不同 ⇒ 证明命中来自语义而非字面重合。
    """
    documentId = documentIdFor("truth-doc-2v")
    catalogId, versionIdV1 = await insertCatalogVersion(
        dbSession,
        documentId=documentId,
        documentName=TRUTH_DOC_V1.documentName,
        versionNo=1,
        versionLabel="v1.0",
    )

    runV1, _chunkIdsV1 = await writeRun(
        dbSession,
        documentId=documentId,
        versionId=versionIdV1,
        runNo=1,
        corpus=TRUTH_DOC_V1,
        config=embeddingConfig,
    )
    publishV1 = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runV1, catalogId=catalogId
    )
    assert publishV1["published"] is True, publishV1

    # ⚠️ 换版版本必须在 **v1 发布之后** 登记：指针 CAS 的版本守卫取
    # ``MAX(document_version.id)`` ⇒ 先登记 v2 会让 v1 的批次被版本守卫拦下
    # （那是被版本守卫拦，不是被对账拦）⇒ 换版顺序必须与生产一致。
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
    publishV2 = await verifyAndPublishIndexRun(
        sessionFactory(), indexRunId=runV2, catalogId=catalogId
    )
    assert publishV2["published"] is True, publishV2
    assert await pointerOf(dbSession, catalogId=catalogId) == runV2

    delivered = await deliveredByQuery(dbSession, queryText=FIXED_QUERY, topK=_TOPK)
    assert delivered, "换版后固定提问应仍有交付"
    deliveredChunkIds = {str(hit.get("chunk_id")) for hit in delivered}
    assert deliveredChunkIds & set(chunkIdsV2), (
        f"新版真值应命中：delivered={sorted(deliveredChunkIds)}"
    )
    # 旧版零交付（指针批次过滤）
    assert all(
        int(hit.get("index_run_id") or 0) == runV2 for hit in delivered
    ), [hit.get("index_run_id") for hit in delivered]
    # 交付面带版本锚点（历史定位）
    assert all(
        int(hit.get("version_id") or 0) == versionIdV2 for hit in delivered
    ), [hit.get("version_id") for hit in delivered]


async def _embedWithUsage(texts: list[str]) -> tuple[list[list[float]], int, str | None]:
    """真实模型向量化 + 计量（``(向量, prompt_tokens, 模型名)``）。"""
    from app.tests.integration._v14_b01_support import realEmbeddings

    return await realEmbeddings(texts)
