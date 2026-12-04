"""同步路径真链化集成测试（批 3b Task 8）。

**回归目标（用户裁决的根因）**：批 3a 的同步路径（``POST /upload`` 与手动
向量化）只写**哨兵** index_run（无 DB 块 / 无 parse_run）⇒ 发布链防御拒绝
（``ERROR_CODE_PUBLISH_SENTINEL_REJECTED``）⇒ ``catalog.published_index_run_id``
永远 NULL ⇒ 检索 v2 态按指针 fail-closed ⇒ **同步上传的文档在 v2 态永远检索不到**
（A5 语料 55 篇 DOC-EVAL-* 正是经 ``ingestDocument`` 入库 ⇒ v2 态必然全空）。

**不变量（本测试存在的理由）**：

1. 同步上传 ⇒ 落 ``document_version`` + ``document_parse_run`` +
   ``document_block``（块 id 形态 ``b_{runNo}_{blockNo:04d}``，与 Worker 落盘
   口径一致——「照抄第二份」迟早漂移）；
2. 同步上传的 index_run 是**真链**：``version_id`` / ``parse_run_id`` 均非
   NULL（非哨兵），v2 记录带真 ``block_ids``；
3. 发布链 ⇒ VERIFIED ⇒ ``catalog.published_index_run_id`` 指向该批次；
4. **v2 态检索命中该文档**（Task 4 开关态）——这是 Task 7 A5 验收的前置；
5. 手动向量化路径同样落真链（不产生哨兵 run）。

打桩形态与 ``test_index_service_pipeline`` 同款：外部世界（读源 / 解析 /
embedding / Milvus v1+v2）打桩，落库与发布链全真（真实 PG + 真实发布链）。
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import getSettings
from app.domain.document_index_models import (
    INDEX_RUN_STATE_VERIFIED,
    DocumentIndexRun,
)
from app.domain.document_pipeline_models import (
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.services.rag_service import RagService
from app.tests.integration.test_index_service_pipeline import (
    _loadBlocks,
    _loadCatalogId,
    _stubExternalWorld,
    _uploadSync,
)

_TXT_MIME = "text/plain"


async def _loadChainByCatalogId(
    factory: async_sessionmaker[AsyncSession], catalogId: int
) -> tuple[DocumentCatalog, DocumentVersion, DocumentParseRun, DocumentIndexRun]:
    """catalog + 版本 + 最新 parse run + 最新 index run（链路产物一次取全）。"""

    async with factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        assert catalog is not None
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
        parseRun = (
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
        indexRun = (
            (
                await session.execute(
                    select(DocumentIndexRun)
                    .where(DocumentIndexRun.version_id == version.id)
                    .order_by(DocumentIndexRun.run_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )
    return catalog, version, parseRun, indexRun


# ---------------------------------------------------------------------------
# (1) 同步上传落真链：版本 + parse_run + 块 + index_run + 指针
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_sync_upload_persists_real_chain(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同步上传 ⇒ 真链产物齐备（版本行 / parse_run / 块行 / 真 index_run / 指针）。"""

    _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")

    catalogId = await _loadCatalogId(factory, body["document_id"])
    catalog, version, parseRun, run = await _loadChainByCatalogId(factory, catalogId)

    # 版本行：有原件的目录都有版本行（批 1 不变量）+ 指针立设
    assert version.catalog_id == catalogId
    assert version.status == "PUBLISHED"
    assert version.source_key == catalog.storage_url
    assert version.sha256 == catalog.content_hash
    assert catalog.published_version_id == version.id

    # parse_run + 块行真身（版本化切分 block_ids 的载体）
    assert parseRun.version_id == version.id
    assert parseRun.quality_status == "READY"
    assert parseRun.block_count == 3
    blocks = await _loadBlocks(factory, parseRun.id)
    assert [b.block_id for b in blocks] == ["b_1_0001", "b_1_0002", "b_1_0003"]
    assert blocks[0].locator["page"] == 1
    assert blocks[0].locator["sectionName"] == "供应商公告"
    assert blocks[0].locator["paragraphNo"] == 1

    # index_run 真链：version_id / parse_run_id 均非 NULL（非哨兵）
    assert run.version_id == version.id
    assert run.parse_run_id == parseRun.id
    assert run.state == INDEX_RUN_STATE_VERIFIED
    assert run.written_count == run.expected_count == 2

    # 指针指向本批次 ⇒ v2 态按指针可检索
    async with factory() as session:
        freshCatalog = await session.get(DocumentCatalog, catalogId)
        assert freshCatalog.published_index_run_id == run.id


@pytest.mark.integration
async def test_sync_upload_v2_records_carry_real_block_ids(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 记录带真溯源：真 version_id / 真 parse_run_id / 非空 block_ids。"""

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")
    catalogId = await _loadCatalogId(factory, body["document_id"])
    _, version, parseRun, _ = await _loadChainByCatalogId(factory, catalogId)

    first, second = capture["v2Records"]
    assert first["version_id"] == version.id
    assert first["parse_run_id"] == parseRun.id
    assert first["block_ids"] == "b_1_0001,b_1_0002"
    assert second["block_ids"] == "b_1_0003"
    assert first["chunk_id"] == f"v{version.id}r1s0001"


# ---------------------------------------------------------------------------
# (2) v2 态检索命中（Task 4 开关态）——Task 7 A5 验收的前置
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_sync_upload_document_retrievable_in_v2_mode(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同步上传的文档在 **v2 态**检索命中（指针对账通过 ⇒ 不被 fail-closed 丢弃）。

    哨兵路径下本用例必空（指针 NULL ⇒ 全丢）——这正是批 3b Task 7 坐实的
    验收阻塞（A5 语料走同步路径 ⇒ v2 态必空）。
    """

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")
    catalogId = await _loadCatalogId(factory, body["document_id"])
    _, _, _, run = await _loadChainByCatalogId(factory, catalogId)

    # 切 v2 态（Task 4 开关）+ 检索替身回放本次写入的 v2 记录
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    try:
        hits = list(capture["v2Records"])

        def fakeSearchV2(
            queryEmbedding: list[float],
            *,
            securityLevel: str | None = None,
            clearanceLevels: list[str] | None = None,
            topK: int = 5,
            documentIds: list[str] | None = None,
        ) -> list[dict[str, Any]]:
            return [dict(hit, distance=0.1) for hit in hits[:topK]]

        monkeypatch.setattr(
            "app.services.rag_service.searchDocumentChunksV2", fakeSearchV2
        )

        result = await RagService().searchDocuments(
            "供应商供货", session=dbSession, top_k=10
        )
    finally:
        getSettings.cache_clear()

    assert len(result) == 2, f"v2 态应命中同步上传的文档（2 个 chunk）：{result}"
    assert {hit["document_id"] for hit in result} == {body["document_id"]}
    assert all(hit["index_run_id"] == run.id for hit in result)
    assert {hit["page_number"] for hit in result} == {1, 2}


# ---------------------------------------------------------------------------
# (3) 手动向量化路径同样落真链（不产生哨兵 run）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_manual_vectorize_persists_real_chain(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """手动向量化 ⇒ 真链（parse_run + 块 + 真 index_run + 指针前进）。

    走存量目录（有原件、无版本行）⇒ 顺带验证「存量目录补版本行」不变量。
    """

    from types import SimpleNamespace

    from app.services.document_vectorize_service import vectorizeDocument

    _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")
    catalogId = await _loadCatalogId(factory, body["document_id"])

    async with factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        result = await vectorizeDocument(
            session, catalog, actor=SimpleNamespace(), isAdmin=True
        )
    assert result.chunks == 2

    freshCatalog, version, parseRun, run = await _loadChainByCatalogId(
        factory, catalogId
    )
    assert version.catalog_id == catalogId
    assert parseRun.run_no == 2  # 同步上传已建 run_no=1
    assert run.run_no == 2
    assert run.version_id == version.id
    assert run.parse_run_id == parseRun.id
    assert run.state == INDEX_RUN_STATE_VERIFIED
    blocks = await _loadBlocks(factory, parseRun.id)
    assert [b.block_id for b in blocks] == ["b_2_0001", "b_2_0002", "b_2_0003"]

    async with factory() as session:
        fresh = await session.get(DocumentCatalog, catalogId)
        assert fresh.published_index_run_id == run.id


# ---------------------------------------------------------------------------
# (4) sha256 脱钩守卫：复用版本行与当前内容哈希不符 ⇒ 整链跳过（宁可不发布）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_manual_vectorize_skips_chain_when_version_sha256_decoupled(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """版本行 sha256 ≠ 目录当前内容哈希 ⇒ **不落 parse_run / 不写 v2 / 不发布**。

    理由（失败安全）：版本行描述 FILE_A 而块却是 FILE_B ⇒ 证据链断裂；且
    Worker 按活动版本 ``source_key`` 读源 ⇒ 后续 REINDEX 会读回 FILE_A 而
    指针仍放行 FILE_B ⇒ **v2 已发布内容静默回退**。宁可不发布。

    守卫**不就地改写复用行的 source_key/sha256**——那会反向污染异步换版的
    PENDING 版本（把新版本行的 source_key 改成旧文件），比现状更糟。
    """

    import logging
    from types import SimpleNamespace

    from app.services.document_vectorize_service import vectorizeDocument

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")
    catalogId = await _loadCatalogId(factory, body["document_id"])
    _, _, firstParseRun, firstRun = await _loadChainByCatalogId(factory, catalogId)

    # 制造脱钩：版本行 sha256 仍是上传时的哈希，目录内容哈希改成另一份
    async with factory() as session:
        catalog = await session.get(DocumentCatalog, catalogId)
        catalog.content_hash = "f" * 64
        await session.commit()

    # 重置捕获：只观测手动向量化这一次
    capture = _stubExternalWorld(monkeypatch)

    with caplog.at_level(
        logging.WARNING, logger="app.services.document_sync_index_service"
    ):
        async with factory() as session:
            catalog = await session.get(DocumentCatalog, catalogId)
            result = await vectorizeDocument(
                session, catalog, actor=SimpleNamespace(), isAdmin=True
            )

    # v1 契约不受影响：查→写照旧（脱钩只挡 v2 真链，不动 v1 热路径）
    assert result.chunks == 2
    assert capture["v1Events"][0][0] == "query"
    assert capture["v1Events"][-1] == ("insert", 2), "v1 写照旧"

    # 真链整链跳过：未新增 parse_run / index_run，未写 v2 记录
    _, _, parseRun, run = await _loadChainByCatalogId(factory, catalogId)
    assert parseRun.id == firstParseRun.id, "脱钩时不得落新的 parse_run"
    assert run.id == firstRun.id, "脱钩时不得落新的 index_run"
    assert capture["v2Records"] == [], "脱钩时不得写 v2 记录"

    # 可见性：必须有 warning（运维要看得见这次跳过）
    warnings = [
        record
        for record in caplog.records
        if "sha256" in record.getMessage() and "脱钩" in record.getMessage()
    ]
    assert warnings, "sha256 脱钩跳过必须有 warning 监控位"
