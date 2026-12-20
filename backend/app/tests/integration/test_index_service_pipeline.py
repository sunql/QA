"""document_index_service 编排 + Worker INDEX 影子写 v2（批 3a Task 5）。

链路：``upload-async``（txt）→ Worker ``runOnce`` → INDEX 段调
``runIndexForVersion`` → v1 删旧写新（契约逐字段不变）+ v2 影子写
（``document_index_run`` 记账 + ``document_embeddings_v2`` 确定性 vector_id）。

**不变量（本测试存在的理由）**：

1. ``document_index_run``：对账通过 ⇒ VERIFIED（批 3b Task 3 起 Worker 直发
   发布链；对账不齐停 WRITTEN）且 ``expected_count == written_count``，
   ``model_id``/``chunk_profile`` 落值；
2. v2 影子写记录携带溯源（version_id / index_run_id / parse_run_id /
   block_ids / 新口径 chunk_id / ``i{run}s{seq}`` vector_id）；
3. **v1 行为逐字段不变**：记录字段集合、旧口径 ``chunk-{seq}``、
   先删后写顺序——检索/A5/密级链零变化；
4. v2 影子写失败 ⇒ index_run FAILED + v1 照常 + worker 仍 SUCCEEDED
   （影子不阻塞）；
5. 全字段 roundtrip（真实 Milvus + ``refreshCollection`` 防 Bounded 5s
   快照窗口，Task 4 前车之鉴）：15 字段一次 query 逐字段断言，封死
   4 对同类型错位盲区（version↔parse_run、page↔paragraph、
   block_ids↔section、effective↔security）。

只打桩「外部世界」：读源 / 解析（确定性块）/ embedding / Milvus v1；
落库全真（真实 PG）。
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    INDEX_RUN_STATE_FAILED,
    INDEX_RUN_STATE_PENDING,
    INDEX_RUN_STATE_VERIFIED,
    INDEX_RUN_STATE_WRITING,
    INDEX_RUN_STATE_WRITTEN,
    PARSE_STATUS_READY,
    VERSION_STATUS_PUBLISHED,
    DocumentBlock,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.services.chunk_splitter import Chunk, VersionedChunk, parseConfigHash
from app.workers.document_worker import runOnce

_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"
_TXT_MIME = "text/plain"
_WORKER_ID = "worker-index-svc"

#: 15 字段一次取全（Task 4 审查硬约束：同类型错位盲区必须全字段对账）。
_V2_OUTPUT_FIELDS = [
    "vector_id",
    "document_id",
    "version_id",
    "index_run_id",
    "parse_run_id",
    "block_ids",
    "chunk_id",
    "chunk_text",
    "chunk_sequence",
    "effective_date",
    "security_level",
    "page_number",
    "section_name",
    "paragraph_no",
    "embedding",
]

#: 三块两页：切分产出 2 个 chunk（跨页 flush ⇒ 第二块独立成段）。
_BLOCKS = (
    ("供应商A暂停采购通知", 1, "供应商公告", 1),
    ("供应商B恢复供货计划", 1, "供应商公告", 2),
    ("特此公告周知各部门", 2, "供应商公告", 3),
)
#: chunk 正文（v1/v2 切分边界一致 ⇒ 文本逐字相同）。
_CHUNK0_TEXT = "供应商A暂停采购通知\n供应商B恢复供货计划"
_CHUNK1_TEXT = "特此公告周知各部门"


def _announcementBlocks() -> list[Any]:
    from app.services.document_parser import TextBlock

    return [
        TextBlock(
            text=text,
            page_number=page,
            section_name=section,
            paragraph_no=paragraph,
        )
        for text, page, section, paragraph in _BLOCKS
    ]


class _FakeMinio:
    """最小 MinIO 替身（upload-async 归档路径需要；内容不被读源消费）。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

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

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    # sidecar 关闭：parse_document 本身被打桩，路由层不外呼。
    monkeypatch.setenv("PARSE_ENGINE_URL", "")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _stubExternalWorld(
    monkeypatch: pytest.MonkeyPatch,
    *,
    embeddingDim: int = 2,
    queryResult: list[dict] | None = None,
    v2Error: Exception | None = None,
    useRealV2: bool = False,
) -> dict[str, list[Any]]:
    """打桩读源 / 解析 / embedding / Milvus；返回捕获器供逐字段断言。

    - ``queryResult`` 非空 ⇒ v1 ``queryDocumentChunks`` 返回它 ⇒ 触发
      「先删后写」分支（删除顺序可观测）；
    - ``useRealV2`` ⇒ v2 写不打桩（真实 Milvus roundtrip 用例）；
    - ``v2Error`` ⇒ v2 写抛错（影子失败不阻塞用例）。
    """

    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_parser as parserModule
    import app.services.document_source_service as sourceModule
    import app.services.rag_service as ragModule

    capture: dict[str, list[Any]] = {
        "v1Events": [],  # (动作, 参数) 保序：query → delete → insert
        "v1Records": [],
        "v2Records": [],
    }

    async def fakeReadSource(storageUrl: str | None) -> bytes:
        return b"announcement-bytes"

    async def fakeParse(content: bytes, mime: str, filename: str) -> list[Any]:
        return _announcementBlocks()

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1] * embeddingDim

    def fakeQuery(documentId: str) -> list[dict]:
        capture["v1Events"].append(("query", documentId))
        return list(queryResult or [])

    def fakeDelete(documentId: str) -> None:
        capture["v1Events"].append(("delete", documentId))

    def fakeInsert(records: list[dict]) -> None:
        capture["v1Events"].append(("insert", len(records)))
        capture["v1Records"].extend(records)

    def fakeInsertV2(records: list[dict]) -> int:
        if v2Error is not None:
            raise v2Error
        capture["v2Records"].extend(records)
        return len(records)

    def fakeQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        import re as _re

        match = _re.search(r"index_run_id == (\d+)", expr)
        runId = int(match.group(1)) if match else -1
        return [
            dict(r) for r in capture["v2Records"] if r["index_run_id"] == runId
        ][:limit]

    monkeypatch.setattr(sourceModule, "readSourceBytes", fakeReadSource)
    monkeypatch.setattr(parserModule, "parse_document", fakeParse)
    # rag_service 顶层 import 绑定了自己的引用 ⇒ 同步上传路径的解析要打在
    # ``rag_service`` 模块属性上（与 insertDocumentChunks 同理，既有 patch 点）。
    monkeypatch.setattr(ragModule, "parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", fakeQuery)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", fakeDelete)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", fakeInsert)
    # 同步上传路径的 v1 写经 ``rag_service`` 模块属性解析（既有 patch 点，
    # 与 test_rag_ingest_provenance 一致）；Worker/手动路径经
    # ``milvus_client`` 函数级导入解析 ⇒ 两侧各打各的，不会重复计数。
    monkeypatch.setattr(ragModule, "insertDocumentChunks", fakeInsert)
    if not useRealV2:
        monkeypatch.setattr(milvusModule, "insertDocumentChunksV2", fakeInsertV2)
        # 批 3b Task 3：发布链对账（queryDocumentChunksV2 按 run 计数）也是
        # 外部世界——替身从 v2 捕获记录按 run_id 合成（发布链上线后的预期
        # 行为：WRITTEN ⇒ 对账通过 ⇒ VERIFIED）。
        monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", fakeQueryV2)
    return capture


async def _upload(
    client: AsyncClient, *, key: str, filename: str
) -> dict:
    resp = await client.post(
        _PATH,
        files={"file": (filename, b"announcement-bytes", _TXT_MIME)},
        data={"documentType": "SOP", "processingMode": "INDEX"},
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 202, resp.text
    return resp.json()


async def _runWorker() -> str:
    return await runOnce(dbModule.getSessionFactory(), workerId=_WORKER_ID)


async def _loadChain(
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


def _expectedSecurityLevel(catalog: DocumentCatalog) -> str:
    return str(getattr(catalog.security_level, "value", catalog.security_level))


# ---------------------------------------------------------------------------
# 全管线 ⇒ index_run 对账后 VERIFIED（WRITTEN 兜底）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_pipeline_writes_written_index_run(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """upload-async 全管线 ⇒ index_run 对账后 VERIFIED（WRITTEN 兜底）+ 记账头落值。

    批 3b Task 3 起 Worker INDEX 成功后即跑发布编排（对账→VERIFIED→指针
    CAS）；替身路径对账恒通过 ⇒ 终态 VERIFIED，WRITTEN 分支是对账不齐的
    兜底形态（两态都不阻塞 v1 / job）。
    """

    _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-written", filename="供应商公告.txt")

    assert await _runWorker() == "succeeded"

    catalog, version, parseRun, indexRun = await _loadChain(
        factory, receipt["id"]
    )
    assert indexRun.version_id == version.id
    assert indexRun.parse_run_id == parseRun.id
    assert indexRun.run_no == 1
    # 批 3b Task 3 起 Worker INDEX 直发发布链：对账通过 ⇒ VERIFIED + 指针
    # 切换；对账不齐 ⇒ 停 WRITTEN 且指针不动（发布链绝不阻塞 v1 / job）。
    assert indexRun.state in (INDEX_RUN_STATE_WRITTEN, INDEX_RUN_STATE_VERIFIED)
    if indexRun.state == INDEX_RUN_STATE_VERIFIED:
        assert catalog.published_index_run_id == indexRun.id
    else:
        assert catalog.published_index_run_id is None
    assert indexRun.expected_count == 2
    assert indexRun.written_count == indexRun.expected_count
    from app.config import getSettings

    assert indexRun.model_id == getSettings().embeddingModel
    assert indexRun.chunk_profile == parseConfigHash()
    assert catalog.document_id  # 前置健全性：v1/v2 共用的 document_id 存在


# ---------------------------------------------------------------------------
# v2 影子写记录溯源字段
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_v2_shadow_records_carry_provenance(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 记录带 version/index_run/parse_run/block_ids/新口径 chunk_id/vector_id。"""

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-v2", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    _, version, parseRun, indexRun = await _loadChain(factory, receipt["id"])
    records = capture["v2Records"]
    assert len(records) == indexRun.expected_count == 2

    first, second = records
    assert first["vector_id"] == f"i{indexRun.id}s0001"
    assert first["version_id"] == version.id
    assert first["index_run_id"] == indexRun.id
    assert first["parse_run_id"] == parseRun.id
    assert first["block_ids"] == "b_1_0001,b_1_0002"
    assert first["chunk_id"] == f"v{version.id}r1s0001"
    assert first["chunk_text"] == _CHUNK0_TEXT
    assert first["chunk_sequence"] == 1
    assert first["page_number"] == 1
    assert first["section_name"] == "供应商公告"
    assert first["paragraph_no"] == 1
    assert first["embedding"] == [0.1, 0.1]

    assert second["vector_id"] == f"i{indexRun.id}s0002"
    assert second["block_ids"] == "b_1_0003"
    assert second["chunk_id"] == f"v{version.id}r1s0002"
    assert second["chunk_sequence"] == 2
    assert second["page_number"] == 2
    assert second["paragraph_no"] == 3


# ---------------------------------------------------------------------------
# v1 契约逐字段不变
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_v1_write_contract_unchanged_field_by_field(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v1 记录构造/删除键/先删后写顺序与改造前契约逐字段一致。

    ``queryResult`` 非空 ⇒ 走「先删后写」分支（删除可观测）；字段集合精确
    等于改造前 10 键（v2 溯源字段不得混入 v1 记录）；chunk_id 仍是旧口径
    ``chunk-{seq}``（sequence 从 0 起）。
    """

    capture = _stubExternalWorld(monkeypatch, queryResult=[{"chunk_id": "legacy"}])
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-v1", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    catalog, _, _, _ = await _loadChain(factory, receipt["id"])

    documentId = catalog.document_id
    assert capture["v1Events"] == [
        ("query", documentId),
        ("delete", documentId),
        ("insert", 2),
    ]
    records = capture["v1Records"]
    assert len(records) == 2
    expectedKeys = {
        "document_id",
        "chunk_id",
        "chunk_text",
        "chunk_sequence",
        "effective_date",
        "security_level",
        "page_number",
        "section_name",
        "paragraph_no",
        "embedding",
    }
    for record in records:
        assert set(record) == expectedKeys

    first, second = records
    assert [r["chunk_id"] for r in records] == ["chunk-0", "chunk-1"]
    assert first["document_id"] == documentId
    assert first["chunk_text"] == _CHUNK0_TEXT
    assert first["chunk_sequence"] == 0
    assert first["effective_date"] == (
        catalog.effective_date.isoformat() if catalog.effective_date else ""
    )
    assert first["security_level"] == _expectedSecurityLevel(catalog)
    assert first["page_number"] == 1
    assert first["section_name"] == "供应商公告"
    assert first["paragraph_no"] == 1
    assert first["embedding"] == [0.1, 0.1]

    assert second["chunk_text"] == _CHUNK1_TEXT
    assert second["chunk_sequence"] == 1
    assert second["page_number"] == 2
    assert second["paragraph_no"] == 3


# ---------------------------------------------------------------------------
# v2 影子写失败不阻塞 v1
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_v2_failure_marks_index_run_failed_and_v1_unaffected(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 写抛错 ⇒ index_run FAILED（error_code 落值）+ v1 照常 + job SUCCEEDED。"""

    capture = _stubExternalWorld(
        monkeypatch, v2Error=RuntimeError("milvus v2 down")
    )
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-fail", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    _, _, _, indexRun = await _loadChain(factory, receipt["id"])
    assert indexRun.state == INDEX_RUN_STATE_FAILED
    assert indexRun.error_code == "INDEX_V2_SHADOW_WRITE_FAILED"
    assert indexRun.written_count == 0
    assert indexRun.expected_count == 2

    assert len(capture["v1Records"]) == 2  # v1 照常写入
    from sqlalchemy import text as sqlText

    async with factory() as session:
        state = (
            await session.execute(
                sqlText(
                    "SELECT state FROM document_processing_job WHERE id = :id"
                ),
                {"id": receipt["jobId"]},
            )
        ).scalar_one()
    assert state == "SUCCEEDED"


# ---------------------------------------------------------------------------
# v2/v1 切分对齐守卫（影子错误的单点防御）
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_v2_record_builder_rejects_misaligned_chunks() -> None:
    """DB 块重切结果与 v1 切分不对齐（数量/文本）⇒ 拒绝构造 v2 记录。

    防御的是「复用 v1 embedding 必须逐位对齐」这条隐含契约：不对齐时宁可
    影子 FAILED（可重建），也不写错位向量。
    """

    from app.services import document_index_service as svc

    snapshot = {"document_id": "DOC-X", "version_id": 7, "effective_date": "", "security_level": "L1"}
    v1Chunks = [
        Chunk(chunk_id="chunk-0", text="alpha", sequence=0),
        Chunk(chunk_id="chunk-1", text="beta", sequence=1),
    ]
    versioned = [
        VersionedChunk(
            chunk_id="v7r1s0001",
            text="alpha",
            sequence=1,
            block_ids=("b_1_0001",),
            page_number=1,
            section_name=None,
            paragraph_no=1,
        ),
        VersionedChunk(
            # 文本与 v1 第二片不同 ⇒ 对齐守卫必须拒绝
            chunk_id="v7r1s0002",
            text="BETA-DRIFT",
            sequence=2,
            block_ids=("b_1_0002",),
            page_number=1,
            section_name=None,
            paragraph_no=2,
        ),
    ]
    with pytest.raises(ValueError, match="不对齐"):
        svc._buildV2Records(
            snapshot=snapshot,
            chunks=v1Chunks,
            embeddings=[[0.1], [0.2]],
            versionedChunks=versioned,
            indexRunId=42,
            parseRunId=9,
        )
    with pytest.raises(ValueError, match="不对齐"):
        svc._buildV2Records(
            snapshot=snapshot,
            chunks=v1Chunks[:1],  # 数量不一致
            embeddings=[[0.1]],
            versionedChunks=versioned,
            indexRunId=42,
            parseRunId=9,
        )


@pytest.mark.integration
def test_v2_record_builder_normalizes_empty_block_ids_sentinel() -> None:
    """block_ids 空哨兵归一（终审 F2）：多空块聚合不得产 ","/",," 冒充哨兵。

    - 全空聚合（"", ""）⇒ 归一 ""（三处声明的空哨兵契约）；
    - 混合聚合（"", "b_2"）⇒ 保留 join 原文（存在非空 id，非哨兵场景）。
    """

    from app.services import document_index_service as svc

    snapshot = {
        "document_id": "DOC-X",
        "version_id": 7,
        "effective_date": "",
        "security_level": "L1",
    }

    def _versioned(blockIds: tuple[str, ...]) -> VersionedChunk:
        return VersionedChunk(
            chunk_id="v7r1s0001",
            text="alpha",
            sequence=1,
            block_ids=blockIds,
            page_number=None,
            section_name=None,
            paragraph_no=1,
        )

    def _records(blockIds: tuple[str, ...]) -> dict[str, Any]:
        return svc._buildV2Records(
            snapshot=snapshot,
            chunks=[Chunk(chunk_id="chunk-0", text="alpha", sequence=0)],
            embeddings=[[0.1]],
            versionedChunks=[_versioned(blockIds)],
            indexRunId=42,
            parseRunId=0,
        )[0]

    assert _records(("", ""))["block_ids"] == ""  # 全空 ⇒ 空哨兵，非 ","
    assert _records(("", "", ""))["block_ids"] == ""  # ",," 同款归一
    assert _records(("", "b_2"))["block_ids"] == ",b_2"  # 混合保留 join 原文


# ---------------------------------------------------------------------------
# 影子前置段异常降级（v1 热路径零注入）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_shadow_prep_failure_skips_v2_and_v1_still_written(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """前置段抛非 ValueError 异常（DB 抖动形态）⇒ 降级跳过 v2。

    v1 记录照写 + job SUCCEEDED + 无 FAILED 误标悬挂行（前置在读块/切分处
    失败 ⇒ index_run 行未持久化，无行可标只 warning）。
    """

    from sqlalchemy import text as sqlText

    # ⚠️ `_loadSplitSources` 随「开批次段」搬到 ``document_index_run_open``
    # （P0-02 T03 为守住 ≤800 行红线拆模块）。
    import app.services.document_index_run_open as svcModule

    capture = _stubExternalWorld(monkeypatch)

    async def boom(session_factory, *, parseRunId: int) -> list:
        raise RuntimeError("db jitter during shadow prep")

    monkeypatch.setattr(svcModule, "_loadSplitSources", boom)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-prep-fail", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    assert len(capture["v1Records"]) == 2  # v1 照常写入（未被影子前置注入失败）
    assert capture["v2Records"] == []  # 影子写被降级跳过

    async with factory() as session:
        runs = (
            (
                await session.execute(
                    sqlText(
                        "SELECT state FROM document_index_run "
                        "WHERE version_id = (SELECT id FROM document_version "
                        "WHERE catalog_id = :cid)"
                    ),
                    {"cid": receipt["id"]},
                )
            )
            .mappings()
            .all()
        )
        jobState = (
            await session.execute(
                sqlText(
                    "SELECT state FROM document_processing_job WHERE id = :id"
                ),
                {"id": receipt["jobId"]},
            )
        ).scalar_one()
    assert runs == []  # 行未持久化 ⇒ 无 FAILED 悬挂误标
    assert jobState == "SUCCEEDED"


@pytest.mark.integration
async def test_worker_v2_bookkeeping_db_failure_is_swallowed(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Worker 路径记账层异常（``_completeIndexRun`` 抛）⇒ 外层吞掉，job 仍 SUCCEEDED。

    镜像同步版 ``test_sync_upload_v2_bookkeeping_db_failure_is_swallowed``：
    v2 写已成功、WRITTEN 落账时 DB 抖动 ⇒ 只 warning + v2Status=FAILED，
    **不回灌 v1 热路径**（否则 job FAILED 退避 ⇒ 违反影子红线）。index_run
    账面停在 WRITING——被吞异常的可观测终态（无 FAILED 误标可落）。
    """

    from sqlalchemy import text as sqlText

    # ⚠️ `_loadSplitSources` 随「开批次段」搬到 ``document_index_run_open``
    # （P0-02 T03 为守住 ≤800 行红线拆模块）。
    import app.services.document_index_service as svcModule

    capture = _stubExternalWorld(monkeypatch)

    async def boom(session_factory, *, indexRunId: int, writtenCount: int) -> None:
        raise RuntimeError("db jitter during index_run bookkeeping")

    monkeypatch.setattr(svcModule, "_completeIndexRun", boom)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(
        client, key="idx-svc-worker-bk-fail", filename="供应商公告.txt"
    )
    assert await _runWorker() == "succeeded"  # 记账抖动不置 job 失败退避

    assert len(capture["v1Records"]) == 2  # v1 照写（向量不回滚）
    assert len(capture["v2Records"]) == 2  # v2 写已成功，仅记账层抛错
    async with factory() as session:
        runs = (
            (
                await session.execute(
                    sqlText(
                        "SELECT state, written_count, expected_count "
                        "FROM document_index_run "
                        "WHERE version_id = (SELECT id FROM document_version "
                        "WHERE catalog_id = :cid)"
                    ),
                    {"cid": receipt["id"]},
                )
            )
            .mappings()
            .all()
        )
        jobState = (
            await session.execute(
                sqlText(
                    "SELECT state FROM document_processing_job WHERE id = :id"
                ),
                {"id": receipt["jobId"]},
            )
        ).scalar_one()
    assert runs == [
        {"state": "WRITING", "written_count": 0, "expected_count": 2}
    ]  # 账面停在 WRITING（无 FAILED 误标、无 WRITTEN 假账）
    assert jobState == "SUCCEEDED"


# ---------------------------------------------------------------------------
# 全字段 roundtrip（真实 Milvus）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_v2_full_field_roundtrip_against_real_milvus(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实 Milvus 写读对账：15 字段一次 query 逐字段断言。

    打桩只覆盖 v1（v1 契约另有专门用例）；v2 走真实
    ``insertDocumentChunksV2`` ⇒ ``refreshCollection``（阻塞版）强制
    QueryNode 重装 delta 后再对账（Task 4 实测：flush 后立即 query 会
    撞 Bounded 5s 快照窗口读到旧值）。
    """

    from app.infrastructure.milvus_client import (
        deleteDocumentChunksV2ByRun,
        ensureDocumentCollectionV2,
        queryDocumentChunksV2,
        refreshCollection,
    )
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    try:
        ensureIsolatedDatabaseForTest()
        ensureDocumentCollectionV2()
    except Exception as exc:  # noqa: BLE001 —— 环境缺真实 Milvus 时显式跳过
        pytest.skip(f"真实 Milvus 不可达，跳过 v2 全字段对账：{exc!r}")

    _stubExternalWorld(monkeypatch, embeddingDim=1024, useRealV2=True)
    factory = dbModule.getSessionFactory()
    # 预烧一个 version 序号（ARCHIVE_ONLY：建版本行，无 job / 无 parse_run）。
    # document_version 与 document_parse_run 是独立 sequence 且每次 INDEX
    # 上传同步 +1 ⇒ 新库两 id 可恒同值；预烧后 version.id = parseRun.id + 1
    # ⇒ version↔parse_run 错位断言才真正可判（封盲区而非碰运气）。
    burn = await client.post(
        _PATH,
        files={"file": ("烧号.txt", b"burn-bytes", _TXT_MIME)},
        data={"documentType": "SOP", "processingMode": "ARCHIVE_ONLY"},
        headers={"Idempotency-Key": "idx-svc-roundtrip-burn"},
    )
    assert burn.status_code == 201, burn.text
    receipt = await _upload(client, key="idx-svc-roundtrip", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    catalog, version, parseRun, indexRun = await _loadChain(
        factory, receipt["id"]
    )
    assert indexRun.written_count == 2  # 真实 Milvus 写入返回条数已对账落值
    # 前置健全性：version_id / parse_run_id 是同类型 INT64（独立 sequence 新库
    # 可双 1）——不封死该巧合，version↔parse_run 错位断言形同虚设。
    assert version.id != parseRun.id

    # 批 3b Task 3：Worker INDEX 后即跑发布链；内联对账撞 Bounded 快照窗口
    # 时批次停 WRITTEN（可重入，3a Task 4 前车之鉴）⇒ 阻塞 refresh 后重跑
    # 发布编排再断言终态 VERIFIED（两条时序殊途同归）。
    refreshCollection(ensureDocumentCollectionV2())  # 阻塞版：刷新完再查
    from app.services.document_index_service import verifyAndPublishIndexRun

    publishResult = await verifyAndPublishIndexRun(
        dbModule.getSessionFactory(),
        indexRunId=indexRun.id,
        catalogId=catalog.id,
    )
    assert publishResult["state"] == INDEX_RUN_STATE_VERIFIED
    assert publishResult["published"] is True
    async with factory() as session:  # 发布经独立会话提交 ⇒ 指针须重读
        freshCatalog = await session.get(DocumentCatalog, catalog.id)
    assert freshCatalog is not None
    assert freshCatalog.published_index_run_id == indexRun.id
    rows = queryDocumentChunksV2(
        f"index_run_id == {indexRun.id}",
        outputFields=_V2_OUTPUT_FIELDS,
        limit=10,
    )
    assert len(rows) == 2
    try:
        first = next(r for r in rows if r["chunk_sequence"] == 1)
        second = next(r for r in rows if r["chunk_sequence"] == 2)

        # 15 字段逐字段对账（含 4 对同类型错位盲区两两互证）
        assert first["vector_id"] == f"i{indexRun.id}s0001"
        assert first["document_id"] == catalog.document_id
        assert first["version_id"] == version.id
        assert first["index_run_id"] == indexRun.id
        assert first["parse_run_id"] == parseRun.id
        assert first["block_ids"] == "b_1_0001,b_1_0002"
        assert first["chunk_id"] == f"v{version.id}r1s0001"
        assert first["chunk_text"] == _CHUNK0_TEXT
        assert first["chunk_sequence"] == 1
        assert first["effective_date"] == (
            catalog.effective_date.isoformat() if catalog.effective_date else ""
        )
        assert first["security_level"] == _expectedSecurityLevel(catalog)
        assert first["page_number"] == 1
        assert first["section_name"] == "供应商公告"
        assert first["paragraph_no"] == 1
        assert len(first["embedding"]) == 1024

        assert second["vector_id"] == f"i{indexRun.id}s0002"
        assert second["parse_run_id"] == parseRun.id
        assert second["block_ids"] == "b_1_0003"
        assert second["chunk_id"] == f"v{version.id}r1s0002"
        assert second["chunk_text"] == _CHUNK1_TEXT
        assert second["version_id"] == version.id
        assert second["effective_date"] == first["effective_date"]
        assert second["security_level"] == first["security_level"]
        assert second["page_number"] == 2
        assert second["paragraph_no"] == 3
        assert second["section_name"] == "供应商公告"
    finally:
        deleteDocumentChunksV2ByRun(indexRun.id)  # 不给共享集合留残留


# ---------------------------------------------------------------------------
# Task 8：手动向量化 / 同步上传路径 v2 **真链**（版本 + parse_run + 块 + 指针）
#
# 批 3a 的哨兵内联路径（无 DB blocks/parse_run ⇒ parse_run_id=0 / version_id=0 /
# block_ids=""）已下线：哨兵 run 被发布链防御拒绝 ⇒ catalog 指针永远 NULL ⇒
# v2 态永远检索不到（A5 语料即由此路径入库）。两条同步路径现落真链——
# 版本行 + parse_run + document_block ⇒ 版本化切分 ⇒ v2 真链写 ⇒ 发布链
# VERIFIED ⇒ 指针 ⇒ v2 态可检索。
# ---------------------------------------------------------------------------


async def _uploadSync(client: AsyncClient, *, filename: str) -> dict:
    resp = await client.post(
        "/api/v1/documents/upload",
        params={"documentType": "SOP"},
        files={"file": (filename, b"announcement-bytes", _TXT_MIME)},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _loadCatalogId(
    factory: async_sessionmaker[AsyncSession], documentId: str
) -> int:
    """按业务编号取 catalog 行 id（同步上传回执只回 document_id）。"""

    async with factory() as session:
        catalog = (
            (
                await session.execute(
                    select(DocumentCatalog).where(
                        DocumentCatalog.document_id == documentId
                    )
                )
            )
            .scalars()
            .one()
        )
        return catalog.id


async def _loadLatestIndexRun(
    factory: async_sessionmaker[AsyncSession],
    *,
    catalogId: int,
) -> DocumentIndexRun:
    """目录下最新 index_run（真链：version_id 非 NULL，哨兵 run 不再产生）。"""

    async with factory() as session:
        return (
            (
                await session.execute(
                    select(DocumentIndexRun)
                    .join(
                        DocumentVersion,
                        DocumentIndexRun.version_id == DocumentVersion.id,
                    )
                    .where(DocumentVersion.catalog_id == catalogId)
                    .order_by(DocumentIndexRun.id.desc())
                    .limit(1)
                )
            )
            .scalars()
            .one()
        )


async def _loadBlocks(
    factory: async_sessionmaker[AsyncSession], parseRunId: int
) -> list[DocumentBlock]:
    """parse run 的块行（版本化切分 block_ids 证据链的载体）。"""

    async with factory() as session:
        return list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .order_by(DocumentBlock.block_no)
                )
            )
            .scalars()
            .all()
        )


@pytest.mark.integration
async def test_manual_vectorize_writes_real_chain_shadow_run(
    client: AsyncClient, asyncEnabled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """手动向量化：v1 契约（query→delete→insert）逐字段不变 + **真链** index_run
    （真 version_id / 真 parse_run_id / 真 block_ids）+ 发布链 VERIFIED + 指针。"""

    from app.services.document_vectorize_service import vectorizeDocument

    _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    receipt = await _upload(client, key="idx-svc-manual", filename="供应商公告.txt")
    assert await _runWorker() == "succeeded"

    catalog, version, _, _ = await _loadChain(factory, receipt["id"])
    assert catalog.published_version_id == version.id  # 前置：发布指针已挂

    # 重置捕获：只观测手动向量化这一次的 v1/v2 调用
    capture = _stubExternalWorld(
        monkeypatch, queryResult=[{"chunk_id": "legacy"}]
    )

    async with factory() as session:
        manualCatalog = await session.get(DocumentCatalog, receipt["id"])
        result = await vectorizeDocument(
            session, manualCatalog, actor=SimpleNamespace(), isAdmin=True
        )

    assert result.replaced is True
    assert result.chunks == 2
    # v1 契约：先查后删再写（replace 语义）+ 旧口径 chunk_id
    assert capture["v1Events"] == [
        ("query", catalog.document_id),
        ("delete", catalog.document_id),
        ("insert", 2),
    ]
    assert [r["chunk_id"] for r in capture["v1Records"]] == ["chunk-0", "chunk-1"]
    expectedKeys = {
        "document_id",
        "chunk_id",
        "chunk_text",
        "chunk_sequence",
        "effective_date",
        "security_level",
        "page_number",
        "section_name",
        "paragraph_no",
        "embedding",
    }
    assert all(set(r) == expectedKeys for r in capture["v1Records"])

    # 真链产物：新的 parse_run（run_no=2）+ 块行 + index_run（run_no=2）
    _, _, parseRun, run = await _loadChain(factory, receipt["id"])
    assert parseRun.run_no == 2  # Worker INDEX 已建 run_no=1
    assert run.run_no == 2
    assert run.version_id == version.id  # 真版本（非哨兵 NULL）
    assert run.parse_run_id == parseRun.id  # 真 parse_run（非哨兵 NULL）
    assert run.state == INDEX_RUN_STATE_VERIFIED  # 发布链对账通过 ⇒ VERIFIED
    assert run.written_count == run.expected_count == 2

    blocks = await _loadBlocks(factory, parseRun.id)
    assert [b.block_id for b in blocks] == ["b_2_0001", "b_2_0002", "b_2_0003"]

    records = capture["v2Records"]
    assert len(records) == 2
    first = records[0]
    assert first["version_id"] == version.id  # 真版本
    assert first["parse_run_id"] == parseRun.id  # 真 parse_run（非哨兵 0）
    assert first["block_ids"] == "b_2_0001,b_2_0002"  # 真块证据链（非空哨兵）
    assert first["chunk_text"] == _CHUNK0_TEXT
    assert first["embedding"] == [0.1, 0.1]
    assert first["vector_id"] == f"i{first['index_run_id']}s0001"
    assert records[1]["parse_run_id"] == parseRun.id
    assert records[1]["block_ids"] == "b_2_0003"
    assert first["index_run_id"] == run.id

    # 指针前进到本批次 ⇒ v2 态按指针可检索
    async with factory() as session:
        freshCatalog = await session.get(DocumentCatalog, receipt["id"])
        assert freshCatalog.published_index_run_id == run.id


@pytest.mark.integration
async def test_sync_upload_writes_real_chain_index_run(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同步上传：v1 契约（只插不删）不变 + **真链** index_run（真 version/parse_run
    溯源）+ 落块真身 + 发布链 VERIFIED + catalog 指针（⇒ v2 态可检索）。"""

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")

    assert capture["v1Events"] == [("insert", 2)]  # 同步契约：新文档只插不删

    catalogId = await _loadCatalogId(factory, body["document_id"])
    catalog, version, parseRun, run = await _loadChain(factory, catalogId)

    # 真链：版本行 + parse_run + 块行
    assert version.catalog_id == catalogId
    assert parseRun.version_id == version.id
    blocks = await _loadBlocks(factory, parseRun.id)
    assert [b.block_id for b in blocks] == ["b_1_0001", "b_1_0002", "b_1_0003"]
    assert [b.text for b in blocks] == [
        "供应商A暂停采购通知",
        "供应商B恢复供货计划",
        "特此公告周知各部门",
    ]

    # index_run 挂真 version_id + 真 parse_run_id（非哨兵 NULL）
    assert run.version_id == version.id
    assert run.parse_run_id == parseRun.id
    assert run.run_no == 1
    assert run.state == INDEX_RUN_STATE_VERIFIED  # 发布链对账通过 ⇒ VERIFIED
    assert run.written_count == run.expected_count == 2

    # 指针指向本批次 ⇒ v2 态按指针可检索（否则 fail-closed 空结果）
    async with factory() as session:
        freshCatalog = await session.get(DocumentCatalog, catalogId)
        assert freshCatalog.published_index_run_id == run.id

    records = capture["v2Records"]
    assert len(records) == 2
    assert [r["chunk_id"] for r in records] == [
        f"v{version.id}r1s0001",
        f"v{version.id}r1s0002",
    ]
    assert body["document_id"] == records[0]["document_id"]


@pytest.mark.integration
async def test_sync_upload_v2_records_carry_real_provenance(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真链溯源：parse_run_id / version_id 为真值（非哨兵 0）、block_ids 非空。

    哨兵语义（parse_run_id=0 / version_id=0 / block_ids=""）是批 3a 内联
    路径的产物，已随真链下线——发布链对哨兵 run 防御拒绝 ⇒ 指针永远 NULL。
    """

    capture = _stubExternalWorld(monkeypatch)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")
    catalogId = await _loadCatalogId(factory, body["document_id"])
    _, version, parseRun, _ = await _loadChain(factory, catalogId)

    first, second = capture["v2Records"]
    assert first["parse_run_id"] == parseRun.id
    assert first["version_id"] == version.id
    assert first["block_ids"] == "b_1_0001,b_1_0002"  # 两块聚合
    assert second["parse_run_id"] == parseRun.id
    assert second["version_id"] == version.id
    assert second["block_ids"] == "b_1_0003"  # 单块
    assert first["document_id"] == second["document_id"]


@pytest.mark.integration
async def test_sync_upload_v2_failure_marks_run_failed_and_v1_unaffected(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 写抛错 ⇒ index_run FAILED + v1 照常 + 上传照常 201（不阻塞）。"""

    capture = _stubExternalWorld(monkeypatch, v2Error=RuntimeError("milvus v2 down"))
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")

    assert capture["v1Events"] == [("insert", 2)]  # v1 照常写入
    assert body["status"] == "ingested"
    catalogId = await _loadCatalogId(factory, body["document_id"])
    run = await _loadLatestIndexRun(factory, catalogId=catalogId)
    assert run.state == INDEX_RUN_STATE_FAILED
    assert run.error_code == "INDEX_V2_SHADOW_WRITE_FAILED"
    assert run.written_count == 0
    assert run.expected_count == 2
    # 真链 run 仍有真溯源（parse_run_id 非 NULL）——失败的是写，不是链
    assert run.parse_run_id is not None


@pytest.mark.integration
async def test_sync_upload_v2_bookkeeping_db_failure_is_swallowed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """记账层 DB 异常（``_completeIndexRun`` 抛）⇒ 外层守卫吞掉，上传照常。

    v2 写已成功、WRITTEN 落账时 DB 抖动：``shadowWriteV2Guarded``
    只 warning + 返回 FAILED（``v2Status`` 调用方不消费），**不阻塞 v1
    已写完的同步流**。index_run 账面停在 WRITING——被吞异常的可观测终态
    （无 FAILED 标记可落）。
    """

    # ⚠️ `_loadSplitSources` 随「开批次段」搬到 ``document_index_run_open``
    # （P0-02 T03 为守住 ≤800 行红线拆模块）。
    import app.services.document_index_service as svcModule

    capture = _stubExternalWorld(monkeypatch)

    async def boom(session_factory, *, indexRunId: int, writtenCount: int) -> None:
        raise RuntimeError("db jitter during index_run bookkeeping")

    monkeypatch.setattr(svcModule, "_completeIndexRun", boom)
    factory = dbModule.getSessionFactory()
    body = await _uploadSync(client, filename="供应商公告.txt")

    assert capture["v1Events"] == [("insert", 2)]  # v1 照写（零注入）
    assert body["status"] == "ingested"  # 上传成功（异常被外层守卫吞掉）
    catalogId = await _loadCatalogId(factory, body["document_id"])
    run = await _loadLatestIndexRun(factory, catalogId=catalogId)
    assert run.state == INDEX_RUN_STATE_WRITING  # 账面未推进的实际终态
    assert run.written_count == 0
    assert run.expected_count == 2


# ---------------------------------------------------------------------------
# 悬挂 PENDING/WRITING sweep（批 3b Task 6 台账收尾）
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_opening_new_run_marks_stale_pending_writing_rows_failed(
    client: AsyncClient,
) -> None:
    """新 run 开启 ⇒ 同版本遗留 PENDING/WRITING 行标 FAILED（stale sweep）。

    Worker 崩溃/重试留悬挂非终态行（对账/发布只认终态 ⇒ 行永远卡住）：
    新 run 开启（``_openIndexRun``，Worker/内联/回填三路径共经，
    ``splitAndOpenIndexRun`` 亦然）时同版本旧行统一标 FAILED
    （``INDEX_RUN_STALE_SUCCEDDED``）；新 run 本身照常 WRITING。
    """

    from app.services.document_index_service import splitAndOpenIndexRun

    factory = dbModule.getSessionFactory()
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id="DOC-STALE-SWEEP",
            document_name="stale-sweep.txt",
            document_type="SOP",
            ai_context_enabled=True,
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key="s3://qa-knowledge-sources/stale-sweep.txt",
            status=VERSION_STATUS_PUBLISHED,
        )
        session.add(version)
        await session.flush()
        parseRun = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="stale-sweep-stub",
            parser_config_hash="stale-sweep-hash",
            quality_status=PARSE_STATUS_READY,
            block_count=1,
        )
        session.add(parseRun)
        await session.flush()
        session.add(
            DocumentBlock(
                parse_run_id=parseRun.id,
                block_no=1,
                block_id="b_1_0001",
                block_type="text",
                text="悬挂批次清扫验证块",
                original_text="悬挂批次清扫验证块",
                locator={"page": 1, "sectionName": "验证", "paragraphNo": 1},
            )
        )
        # 两种悬挂形态各一行（PENDING / WRITING），run_no 1/2
        #
        # ⚠️ **必须把时间戳改老**（P0-02 T03）：清扫只清「比 Worker 租约还老」的
        # 悬挂行 —— 没有 owner 字段时「够老」是唯一能区分「崩溃留下的死行」与
        # 「**并发正在写的活行**」的判据（无条件清会误杀健康批次）。
        from datetime import UTC, datetime, timedelta

        from app.services.document_index_publish_service import (
            _STALE_SWEEP_MIN_AGE_SECONDS,
        )

        oldStamp = datetime.now(UTC) - timedelta(
            seconds=_STALE_SWEEP_MIN_AGE_SECONDS + 60
        )
        for state, runNo in ((INDEX_RUN_STATE_PENDING, 1), (INDEX_RUN_STATE_WRITING, 2)):
            session.add(
                DocumentIndexRun(
                    version_id=version.id,
                    parse_run_id=parseRun.id,
                    run_no=runNo,
                    model_id="stale-sweep-stub",
                    chunk_profile="stale-sweep-stub",
                    expected_count=0,
                    written_count=0,
                    state=state,
                    created_time=oldStamp,
                    updated_time=oldStamp,
                )
            )
        # 新鲜的悬挂行（并发写者）⇒ **不得**被清（清扫年龄门槛的目的）
        session.add(
            DocumentIndexRun(
                version_id=version.id,
                parse_run_id=parseRun.id,
                run_no=9,
                model_id="stale-sweep-stub",
                chunk_profile="stale-sweep-stub",
                expected_count=0,
                written_count=0,
                state=INDEX_RUN_STATE_WRITING,
            )
        )
        await session.commit()
        versionId, parseRunId = version.id, parseRun.id

    newRunId, chunks = await splitAndOpenIndexRun(
        factory, versionId=versionId, parseRunId=parseRunId
    )
    assert len(chunks) == 1  # 新 run 正常切分（清扫不伤害前置段）

    async with factory() as session:
        runs = (
            (
                await session.execute(
                    select(DocumentIndexRun)
                    .where(DocumentIndexRun.version_id == versionId)
                    .order_by(DocumentIndexRun.run_no)
                )
            )
            .scalars()
            .all()
        )
    # ⚠️ 用 run_no 查表而非顺序列表：新 run 的 run_no 取决于当时的 max
    # （本用例里最大值是那条「新鲜悬挂行」的 9）⇒ 顺序不稳定。
    statesByRunNo = {r.run_no: r for r in runs}
    assert statesByRunNo[1].state == INDEX_RUN_STATE_FAILED
    assert statesByRunNo[2].state == INDEX_RUN_STATE_FAILED
    assert statesByRunNo[9].state == INDEX_RUN_STATE_WRITING  # 新鲜悬挂行不被清
    assert statesByRunNo[9].error_code is None
    assert statesByRunNo[1].error_code == "INDEX_RUN_STALE_SUCCEDDED"
    assert statesByRunNo[2].error_code == "INDEX_RUN_STALE_SUCCEDDED"
    newRun = next(r for r in runs if r.id == newRunId)
    assert newRun.state == INDEX_RUN_STATE_WRITING  # 新 run 正常开启（PENDING→WRITING）
    assert newRun.error_code is None
