"""引用锚点（版本 + 位置）集成测试（历史引用锁定版本 + 位置，Task 1）。

覆盖 brief §Step 1 五项：

1. **v2 态带出锚点**：`searchDocuments` 返回项含 `version_id`/`parse_run_id`/
   `block_ids`（等于写入值；逗号串 ⇒ 列表）；
2. **v1 态零破坏**：返回项 key 集合**恰为** v1 既有集合（复用批 3b 契约守卫常量
   `_V1_OUTPUT_KEYS`——同一事实源，契约漂移会同时打红两处）；
3. **QA citations 事件**：v2 态每项含 `versionId`/`pageNumber`/`sectionName`/
   `paragraphNo`/`blockIds`（camelCase 引用字段）；
4. **哨兵归一**：`page_number=-1` ⇒ `pageNumber=None`；`section_name=""` ⇒
   `sectionName=None`；`block_ids=""` ⇒ `[]`（**不产出 `[""]` 噪声**）；
5. **v1 态引用形态**：版本字段为 `None`/`[]`，定位字段（页码/章节/段号）仍可用。

打桩形态：Milvus 检索替身（``app.services.rag_service.searchDocumentChunksV2`` /
``searchDocumentChunks``）+ embedding 替身 + **真实 PG** catalog 行；
QA 侧走真 `RagQaService.answer_stream`（仅 LLM 客户端替身）⇒ 引用事件与
落库 citations 都走真代码路径。
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.models import LlmConfig
from app.domain.schemas import DocQaRequest
from app.infrastructure.llm.base_client import StreamChunk
from app.services.rag_qa_service import RagQaService
from app.services.rag_service import RagService
from app.services.stream_events import EVENT_QA_CITATIONS
from app.tests.integration.test_search_cutover import (
    _EMB,
    _V1_OUTPUT_KEYS,
    _seedPublishedCatalog,
    _v1Hit,
    _V1SearchStub,
    _v2Hit,
    _V2SearchStub,
)

# ---------------------------------------------------------------------------
# 夹具：embedding 替身 + 开关态检索替身（形态与批 3b 守卫同款，单点来源）
# ---------------------------------------------------------------------------


@pytest.fixture
def fixedEmbedding(monkeypatch: pytest.MonkeyPatch) -> None:
    """embedding 替身：所有文本同向量（检索全命中，过滤行为由数据侧区分）。"""

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str) -> list[float]:
            return list(_EMB)

    monkeypatch.setattr(
        "app.services.rag_service._getEmbeddingService",
        lambda: _FixedEmbedding(),
    )


@pytest.fixture
def stubV2Search(monkeypatch: pytest.MonkeyPatch) -> _V2SearchStub:
    """v2 替身 + 开关切 v2（不打桩则默认 v1 态会真连 Milvus）。"""
    monkeypatch.setenv("DOCUMENT_VECTOR_COLLECTION", "v2")
    getSettings.cache_clear()
    stub = _V2SearchStub()
    monkeypatch.setattr(
        "app.services.rag_service.searchDocumentChunksV2", stub
    )
    yield stub
    getSettings.cache_clear()


@pytest.fixture
def stubV1Search(monkeypatch: pytest.MonkeyPatch) -> _V1SearchStub:
    """v1 替身（默认开关态即是 v1）。"""
    stub = _V1SearchStub()
    monkeypatch.setattr("app.services.rag_service.searchDocumentChunks", stub)
    return stub


class _FakeLlmClient:
    """LLM 客户端替身：固定吐一个 token（本任务只验引用契约，不验合成质量）。"""

    def __init__(self) -> None:
        self.calls: list[Any] = []

    async def completeStream(self, messages: Any, **kwargs: Any):
        self.calls.append(messages)
        yield StreamChunk(
            content="依据所引文档。",
            isDone=True,
            promptTokens=10,
            completionTokens=5,
            modelName="fake-anchor-mdl",
        )


async def _seedLlmConfig(dbSession: AsyncSession) -> LlmConfig:
    """种一条 llm_config（token 台账的 FK 目标，见 core 约束 #3）。"""
    config = LlmConfig(
        model_name="fake-anchor-mdl",
        provider="openai",
        cost_per_1k_input=Decimal("0.001"),
        cost_per_1k_output=Decimal("0.002"),
    )
    dbSession.add(config)
    await dbSession.commit()
    await dbSession.refresh(config)
    return config


async def _collectCitations(
    dbSession: AsyncSession,
    *,
    sessionId: str,
) -> list[dict[str, Any]]:
    """跑一轮真 ``RagQaService.answer_stream``，取回引用事件里的 citations。"""
    config = await _seedLlmConfig(dbSession)
    fakeClient = _FakeLlmClient()
    svc = RagQaService(
        rag_service=RagService(),
        llm_factory=lambda cfg: fakeClient,
    )
    dto = DocQaRequest(session_id=sessionId, question="供应商暂停供货怎么判定？")
    actor = CurrentUser(userId="u-anchor", departments=[])

    events = [
        event
        async for event in svc.answer_stream(
            dbSession, dto, actor=actor, configs=[config],
        )
    ]
    citationEvents = [e for e in events if e.event == EVENT_QA_CITATIONS]
    assert citationEvents, f"缺引用事件：{[e.event for e in events]}"
    return list(citationEvents[0].data["citations"])


# ---------------------------------------------------------------------------
# (1) v2 态：检索返回项带出版本 / 解析批次 / 块证据链
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_search_returns_version_anchor_fields(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态：返回项含 version_id/parse_run_id/block_ids（等于写入值）。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-ANCHOR")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-ANCHOR",
            runId,
            version_id=77,
            parse_run_id=88,
            block_ids="12,13",
            page_number=3,
            section_name="公告",
            paragraph_no=2,
        ),
    ]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert len(result) == 1
    out = result[0]
    assert out["version_id"] == 77
    assert out["parse_run_id"] == 88
    # 逗号串 ⇒ 列表（引用侧按列表消费）
    assert out["block_ids"] == ["12", "13"]
    # 定位符仍是原样透传（检索层哨兵契约不变，批 3b 守卫钉死）
    assert out["page_number"] == 3
    assert out["section_name"] == "公告"


# ---------------------------------------------------------------------------
# (2) v1 态零破坏：返回项 key 集合逐字不变
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v1_search_key_set_unchanged(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV1Search: _V1SearchStub,
) -> None:
    """v1 态：返回项 key 集合恰为既有 v1 集合（**不新增**版本锚点字段）。"""
    stubV1Search.hits = [_v1Hit("DOC-V1")]
    result = await RagService().searchDocuments("查询", session=dbSession)
    assert len(result) == 1
    out = result[0]
    assert set(out) == _V1_OUTPUT_KEYS, (
        f"v1 输出契约漂移：{set(out) ^ _V1_OUTPUT_KEYS}"
    )
    assert "version_id" not in out
    assert "parse_run_id" not in out
    assert "block_ids" not in out


# ---------------------------------------------------------------------------
# (3) QA citations 事件：v2 态带出版本 + 定位（camelCase 引用字段）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v2_qa_citations_carry_version_and_anchor(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """v2 态：引用事件每项含 versionId/parseRunId/pageNumber/sectionName/
    paragraphNo/blockIds。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-QA-V2")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-QA-V2",
            runId,
            version_id=501,
            parse_run_id=601,
            block_ids="701,702",
            page_number=5,
            section_name="暂停供货",
            paragraph_no=3,
        ),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-v2")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["id"] == 1
    assert citation["versionId"] == 501
    assert citation["parseRunId"] == 601
    assert citation["pageNumber"] == 5
    assert citation["sectionName"] == "暂停供货"
    assert citation["paragraphNo"] == 3
    assert citation["blockIds"] == ["701", "702"]
    # 旧字段（snake_case）逐字保留 ⇒ 旧消费方零破坏
    assert citation["document_id"] == "DOC-QA-V2"
    assert citation["chunk_text"]


# ---------------------------------------------------------------------------
# (4) 哨兵归一：-1 / "" / 纯逗号 ⇒ None / None / []
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sentinels_normalized_in_citations(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV2Search: _V2SearchStub,
) -> None:
    """哨兵值进引用侧必须归一：``-1`` 页 ⇒ None、``""`` 章节 ⇒ None、
    ``""`` 块链 ⇒ ``[]``（不产出 ``[""]`` 噪声）。"""
    runId = await _seedPublishedCatalog(dbSession, "DOC-SENTINEL")
    stubV2Search.hits = [
        _v2Hit(
            "DOC-SENTINEL",
            runId,
            version_id=0,      # 无版本哨兵
            parse_run_id=0,    # 内联路径哨兵
            block_ids="",      # 无 DB 块证据
            page_number=-1,    # 无页码哨兵
            section_name="",   # 无章节哨兵
            paragraph_no=-1,   # 无段号哨兵
        ),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-sentinel")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["pageNumber"] is None
    assert citation["sectionName"] is None
    assert citation["paragraphNo"] is None
    assert citation["blockIds"] == []
    assert citation["blockIds"] != [""], "空块链不得产出伪块 id"
    assert citation["versionId"] is None
    assert citation["parseRunId"] is None


# ---------------------------------------------------------------------------
# (5) v1 态引用形态：版本字段 None/[]，定位字段仍可用
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_v1_qa_citations_keep_locator_without_version(
    dbSession: AsyncSession,
    fixedEmbedding: None,
    stubV1Search: _V1SearchStub,
) -> None:
    """v1 态：versionId/parseRunId 为 None、blockIds 为 []，定位字段照常可用。"""
    stubV1Search.hits = [
        _v1Hit("DOC-QA-V1", page_number=3, section_name="总则", paragraph_no=1),
    ]
    citations = await _collectCitations(dbSession, sessionId="sess-anchor-v1")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["versionId"] is None
    assert citation["parseRunId"] is None
    assert citation["blockIds"] == []
    # 定位字段 v1 仍可用（点回原文对 v1 成立，只是锁不了当时版本）
    assert citation["pageNumber"] == 3
    assert citation["sectionName"] == "总则"
    assert citation["paragraphNo"] == 1


# ===========================================================================
# Task 2：原文源件支持按引用当时版本取（`/source?versionId=`）
#
# 覆盖 brief §Step 1 五项：
#
# 1. **不传 versionId ⇒ 现状行为**（当前版源件，字节逐字相同；加性红线）；
# 2. **传本 catalog 的有效 versionId ⇒ 该版本的源件字节**（两版本不同字节
#    ⇒ 断言返回的是「当时版本」而不是当前版）；
# 3. **跨文档 versionId ⇒ 404**（本任务最关键的安全用例：不泄露他人源件
#    字节；且「不存在」与「属于他人」不可区分 ⇒ 无侧信道）；
# 4. **不存在的 versionId ⇒ 404**；版本行缺 source_key ⇒ 404；
# 5. **存储不可用 ⇒ 503**（三档语义不变）；
# 6. **密级闸先于版本解析**（L3 文档 + 任意 versionId ⇒ 403，不泄露存在性）。
#
# 打桩形态：真实 PG（catalog + document_version 行）+ 假 MinIO（按
# (bucket, objectName) 存字节）+ 真 HTTP 链路（`client` 夹具）。
# ===========================================================================


_BUCKET = "qa-knowledge-sources"
_SOURCE_PATH = "/api/v1/documents/{key}/source"

_CURRENT_BYTES = "当前版正文（catalog 的 storage_url 指向它）。".encode()
_V1_BYTES = "第一版正文（历史引用当时看到的原件）。".encode()
_V2_BYTES = "第二版正文（另一历史版本）。".encode()
_OTHER_BYTES = "他人文档正文（**绝不可**经跨文档 versionId 泄露）。".encode()


class _FakeMinioVersions:
    """最小 MinIO 替身：按 ``(bucket, objectName)`` 存字节。

    与 ``test_document_source_api`` 的替身同款语义（读不到 ⇒
    ``NoSuchKey: not found``），但**不共享实例**（两个文件各自独立）。
    """

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.getError: Exception | None = None

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def get_object(self, bucket: str, objectName: str):
        if self.getError is not None:
            raise self.getError
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        outer = self

        class _Resp:
            def read(self) -> bytes:
                return outer.objects[(bucket, objectName)]

            def close(self) -> None:
                pass

            def release_conn(self) -> None:
                pass

        return _Resp()

    def stat_object(self, bucket: str, objectName: str):
        data = self.objects[(bucket, objectName)]
        return type("Stat", (), {"size": len(data)})()


@pytest.fixture
def fakeVersionStorage(
    monkeypatch: pytest.MonkeyPatch,
) -> _FakeMinioVersions:
    """假 MinIO（内容寻址键与生产一致：``sources/<hash[:2]>/<hash>/<name>``）。"""
    fake = _FakeMinioVersions()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


def _putObject(
    fake: _FakeMinioVersions, content: bytes, filename: str
) -> str:
    """写入假 MinIO ⇒ 返回 ``s3://<bucket>/<objectName>``（生产同形状）。"""
    digest = hashlib.sha256(content).hexdigest()
    objectName = f"sources/{digest[:2]}/{digest}/{filename}"
    fake.objects[(_BUCKET, objectName)] = content
    return f"s3://{_BUCKET}/{objectName}"


async def _seedCatalogWithVersions(
    dbSession: AsyncSession,
    fake: _FakeMinioVersions,
    *,
    documentId: str,
    securityLevel: str = "L1",
    versionSourceKey: str | None = None,
) -> dict[str, Any]:
    """造一份「catalog 行 + 2 个版本行 + 3 份不同字节的源对象」。

    ``versionSourceKey`` 覆盖某个版本的 source_key（用于造「版本行缺
    source_key」）；缺省三个版本各有自己的字节。
    """
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    currentUrl = _putObject(fake, _CURRENT_BYTES, "current.md")
    v1Url = _putObject(fake, _V1_BYTES, "v1.md")
    v2Url = _putObject(fake, _V2_BYTES, "v2.md")

    catalog = DocumentCatalog(
        document_id=documentId,
        document_name="current.md",
        document_type="OTHER",
        version="v2.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=currentUrl,
        content_hash=hashlib.sha256(_CURRENT_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_CURRENT_BYTES),
        preview_kind="MARKDOWN",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)

    v1 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=versionSourceKey if versionSourceKey is not None else v1Url,
        sha256=hashlib.sha256(_V1_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_V1_BYTES),
        status="SUPERSEDED",
    )
    v2 = DocumentVersion(
        catalog_id=catalog.id,
        version_no=2,
        version_label="v2.0",
        source_key=v2Url,
        sha256=hashlib.sha256(_V2_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_V2_BYTES),
        status="PUBLISHED",
    )
    dbSession.add(v1)
    dbSession.add(v2)
    await dbSession.commit()
    await dbSession.refresh(v1)
    await dbSession.refresh(v2)
    catalog.published_version_id = v2.id
    await dbSession.commit()
    return {
        "catalogId": catalog.id,
        "documentId": documentId,
        "v1Id": v1.id,
        "v2Id": v2.id,
    }


async def _seedOtherCatalog(
    dbSession: AsyncSession,
    fake: _FakeMinioVersions,
    *,
    documentId: str,
) -> dict[str, Any]:
    """造一份**他人**文档 + 它的版本行（跨文档越权用例的靶子）。"""
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    otherUrl = _putObject(fake, _OTHER_BYTES, "other.md")
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name="other.md",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
        storage_url=otherUrl,
        content_hash=hashlib.sha256(_OTHER_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_OTHER_BYTES),
        preview_kind="MARKDOWN",
    )
    dbSession.add(catalog)
    await dbSession.commit()
    await dbSession.refresh(catalog)
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=otherUrl,
        sha256=hashlib.sha256(_OTHER_BYTES).hexdigest(),
        mime_type="text/markdown",
        file_size=len(_OTHER_BYTES),
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.commit()
    await dbSession.refresh(version)
    return {"catalogId": catalog.id, "versionId": version.id}


# ---------------------------------------------------------------------------
# (1) 不传 versionId ⇒ 现状行为（当前版源件，字节逐字相同）
# ---------------------------------------------------------------------------


async def test_source_without_version_id_returns_current_bytes(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """不传 versionId ⇒ 取 catalog 当前版（``storage_url``）的字节。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-CUR"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"])
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _CURRENT_BYTES
    # 加性红线：不传参数时行为与现状**完全一致**（含 MIME / 文件名）
    assert resp.headers["content-type"].startswith("text/markdown")


# ---------------------------------------------------------------------------
# (2) 传本 catalog 的有效 versionId ⇒ 返回**该版本**的源件字节
# ---------------------------------------------------------------------------


async def test_source_with_version_id_returns_that_version_bytes(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """有效 versionId ⇒ 返回该版本自己的源件字节（≠ 当前版字节）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-HIT"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _V1_BYTES
    # 关键：拿到的**不是**当前版字节（否则「按版本取」没生效）
    assert resp.content != _CURRENT_BYTES

    # 另一个版本 ⇒ 各自的字节（版本之间不串）
    resp2 = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v2Id"]},
    )
    assert resp2.status_code == 200, resp2.text
    assert resp2.content == _V2_BYTES


# ---------------------------------------------------------------------------
# (3) 跨文档 versionId ⇒ 404（**不泄露他人源件**）—— 最关键的安全用例
# ---------------------------------------------------------------------------


async def test_source_with_cross_document_version_id_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """拿 B 文档的 versionId 来读 A 文档 ⇒ 404，且**不泄露 B 的源件字节**。

    越权防护的落点在「版本解析带 catalog 归属约束」⇒ 跨文档版本一律
    查不到（404），与「版本不存在」**不可区分**（无侧信道）。
    """
    mine = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-MINE"
    )
    other = await _seedOtherCatalog(
        dbSession, fakeVersionStorage, documentId="DOC-VER-OTHER"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=mine["catalogId"]),
        params={"versionId": other["versionId"]},
    )

    assert resp.status_code == 404, resp.text
    # 绝不返回他人源件的任何字节
    assert _OTHER_BYTES not in resp.content
    assert _OTHER_BYTES.decode("utf-8") not in resp.text


# ---------------------------------------------------------------------------
# (4) 不存在的 versionId ⇒ 404；版本行缺 source_key ⇒ 404
# ---------------------------------------------------------------------------


async def test_source_with_unknown_version_id_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """不存在的 versionId ⇒ 404（与跨文档版本**同码**，不泄露存在性）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-UNKNOWN"
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": 99999999},
    )

    assert resp.status_code == 404, resp.text


async def test_source_with_version_missing_source_key_is_404(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """版本行缺 source_key（伪键）⇒ 404（读不出字节 ⇒ 「没有源件」）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession,
        fakeVersionStorage,
        documentId="DOC-VER-NOKEY",
        versionSourceKey="sync://DOC-VER-NOKEY",
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 404, resp.text


async def test_source_with_version_bare_object_key_is_200(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """版本行 source_key 是**裸对象名**（非 s3:// URL）⇒ 也能取到字节。

    ``document_version.source_key`` 在落库路径上有两种形态：
    ``received.object_url``（``s3://<bucket>/<object>``）与同步链的
    ``sync://<id>`` 伪键；本用例钉死「能解析的裸对象名 ⇒ 200」，
    避免将来只认 URL 形态 ⇒ 静默 404。
    """
    from app.domain.document_pipeline_models import DocumentVersion
    from app.domain.models import DocumentCatalog

    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-BAREKEY"
    )
    bareKey = _putObject(fakeVersionStorage, _V1_BYTES, "bare.md")
    objectName = bareKey.split(f"{_BUCKET}/", 1)[1]
    version = (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.id == seeded["v1Id"]
            )
        )
    ).scalars().one()
    version.source_key = objectName
    await dbSession.commit()

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content == _V1_BYTES
    # 断言改动生效（避免 catalog 行被误改）
    catalog = (
        await dbSession.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.id == seeded["catalogId"]
            )
        )
    ).scalars().one()
    assert catalog.storage_url != objectName


# ---------------------------------------------------------------------------
# (5) 存储不可用 ⇒ 503（三档语义不变）
# ---------------------------------------------------------------------------


async def test_source_with_version_id_storage_failure_is_503(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """对象存储故障 ⇒ 503（基础设施问题，不是「文件没了」）。"""
    from app.infrastructure.object_storage import ObjectStorageError

    seeded = await _seedCatalogWithVersions(
        dbSession, fakeVersionStorage, documentId="DOC-VER-503"
    )
    fakeVersionStorage.getError = ObjectStorageError("connection refused")

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 503, resp.text


# ---------------------------------------------------------------------------
# (6) 密级闸先于版本解析（ACL 不降级）
# ---------------------------------------------------------------------------


async def test_source_with_version_id_denied_for_l3_document(
    client: Any,
    dbSession: AsyncSession,
    fakeVersionStorage: _FakeMinioVersions,
) -> None:
    """L3 文档 ⇒ 403，且**不泄露**该版本是否存在（密级闸先于版本解析）。"""
    seeded = await _seedCatalogWithVersions(
        dbSession,
        fakeVersionStorage,
        documentId="DOC-VER-L3",
        securityLevel="L3",
    )

    resp = await client.get(
        _SOURCE_PATH.format(key=seeded["catalogId"]),
        params={"versionId": seeded["v1Id"]},
    )

    assert resp.status_code == 403, resp.text
    assert _V1_BYTES.decode("utf-8") not in resp.text
