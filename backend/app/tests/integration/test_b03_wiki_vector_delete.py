"""B03-MV：Wiki 批量删除合并 Milvus flush + M3.3 检索孤儿保护集成测试。

真实 PostgreSQL（独占 5436 / qa_metadata_test）+ 完整 HTTP 链路 + 真实 Milvus
（独占 qa-milvus-b03:19531 / qa_test_b03_mv）。SDK 边界故障注入仅替换精确依赖，
用于计数、超时与取消分类；真实 Milvus 用例验证过滤精度、可见性与检索安全闸。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from urllib.parse import urlparse

import pytest
import pytest_asyncio
from httpx import AsyncClient
from pymilvus import Collection, utility
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import milvus_client as milvus
from app.infrastructure.milvus_client import _connAlias
from app.tests import milvus_isolation

pytestmark = pytest.mark.asyncio

_PAGES = "/api/v1/wiki/pages"
_BATCH = f"{_PAGES}/batch-delete"
_SEMANTIC = f"{_PAGES}/semantic-search"
_ALLOWED_LOCAL_PORTS = frozenset({19531})
_ALLOWED_CI_PORTS = frozenset({19530, 19531})


@pytest.fixture(scope="module", autouse=True)
def guardB03MilvusTarget() -> None:
    """独占 Milvus 闸：校验回环地址、非生产端口与隔离逻辑库名。"""
    milvus_isolation.guardIsolatedDatabase()
    uri = os.environ.get("MILVUS_URI", "")
    parsed = urlparse(uri if "://" in uri else f"//{uri}")
    allowedPorts = (
        _ALLOWED_CI_PORTS if os.environ.get("CI") == "true" else _ALLOWED_LOCAL_PORTS
    )
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(f"B03-MV 拒绝非回环 Milvus 地址：{parsed.hostname!r}")
    if parsed.port not in allowedPorts:
        raise RuntimeError(f"B03-MV 拒绝非独占 Milvus 端口：{parsed.port!r}")
    expectedDb = os.environ.get("MILVUS_TEST_DB_NAME")
    if not expectedDb or milvus.getDbName() != expectedDb:
        raise RuntimeError(
            f"B03-MV 要求 MILVUS_DB_NAME 与 MILVUS_TEST_DB_NAME={expectedDb!r} "
            f"一致，实得 {milvus.getDbName()!r}"
        )
    milvus_isolation.ensureIsolatedDatabaseForTest()


@pytest_asyncio.fixture()
async def cleanWikiVectors(guardB03MilvusTarget: None) -> AsyncIterator[None]:
    """每个用例前后清空隔离库中的 wiki 向量集合（不触碰本体/文档集合）。"""
    milvus._connect()
    if utility.has_collection("wiki_page_embeddings", using=_connAlias()):
        Collection("wiki_page_embeddings", using=_connAlias()).drop()
    try:
        yield
    finally:
        milvus._connect()
        if utility.has_collection("wiki_page_embeddings", using=_connAlias()):
            Collection("wiki_page_embeddings", using=_connAlias()).drop()


class _FakeEmbeddingService:
    """确定性 embedding 替身（无外部模型依赖，真实 Milvus 检索/删除链路）。"""

    async def generateEmbedding(self, text: str) -> list[float]:
        return [0.1] * 1024

    async def embedWithUsage(
        self, texts: list[str]
    ) -> tuple[list[list[float]], int, str | None]:
        return [[0.1] * 1024 for _ in texts], 0, "b03-fake-embed"


@pytest_asyncio.fixture()
async def fakeEmbedding(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    from app.services import wiki_page_service as wps
    from app.services import wiki_vector_service as wvs

    monkeypatch.setattr(wvs, "_getEmbeddingService", lambda: _FakeEmbeddingService())
    monkeypatch.setattr(wps, "_vectorService", None)
    yield


async def _auditCount(dbSession: AsyncSession, pageId: str) -> int:
    return (
        await dbSession.execute(
            text(
                "SELECT count(*) FROM audit_log "
                "WHERE entity_type='wiki_page' AND action='DELETE' "
                "AND before_json->>'page_id' = :pid"
            ),
            {"pid": pageId},
        )
    ).scalar_one()


# ---------------------------------------------------------------------------
# M3.3：检索安全保护（独立于批量开关，回退优化不得撤销）
# ---------------------------------------------------------------------------


async def test_search_guard_orphan_vector_never_leaks_snapshot_content(
    client: AsyncClient,
    dbSession: AsyncSession,
    cleanWikiVectors: None,
    fakeEmbedding: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PG 已删但 Milvus 留有旧向量快照时，真实 HTTP 搜索不得输出标题/正文/引用。"""
    from app.services import wiki_vector_service as wvs

    pageId = "PAGE-B03-ORPHAN"
    resp = await client.post(
        _PAGES, json={"pageId": pageId, "title": "孤儿机密标题", "content": "孤儿机密正文"}
    )
    assert resp.status_code == 201, resp.text

    staleHit = {
        "page_id": pageId,
        "chunk_id": "orphan-chunk-0",
        "chunk_text": "孤儿机密正文",
        "chunk_sequence": 0,
        "title": "孤儿机密标题",
        "dimension": "RULE",
        "status": "EFFECTIVE",
        "distance": 0.01,
    }
    monkeypatch.setattr(wvs.milvus, "searchWikiPageChunks", lambda *a, **k: [staleHit])

    # 尚未删除时：PG 权威行存在，可正常返回
    before = await client.get(_SEMANTIC, params={"query": "孤儿"})
    assert before.status_code == 200
    assert before.json()[0]["title"] == "孤儿机密标题"

    # 删除 PG 行 + 审计，但保留 Milvus 旧快照（模拟删除窗口/残留）
    deleted = await client.delete(f"{_PAGES}/{pageId}")
    assert deleted.status_code == 204
    assert await _auditCount(dbSession, pageId) == 1

    after = await client.get(_SEMANTIC, params={"query": "孤儿"})
    assert after.status_code == 200
    assert after.json() == []
    assert "孤儿机密" not in after.text


async def test_search_guard_pg_verification_failure_maps_503(
    client: AsyncClient,
    cleanWikiVectors: None,
    fakeEmbedding: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PG 权威核验失败（区别于无记录）时受控失败 503，绝不回退 Milvus 快照。"""
    from app.domain.wiki_models import WikiPage
    from app.services import wiki_vector_service as wvs

    staleHit = {
        "page_id": "PAGE-B03-PGFAIL",
        "chunk_id": "pgfail-chunk-0",
        "chunk_text": "机密正文",
        "chunk_sequence": 0,
        "title": "机密标题",
        "dimension": "RULE",
        "status": "EFFECTIVE",
        "distance": 0.01,
    }
    monkeypatch.setattr(wvs.milvus, "searchWikiPageChunks", lambda *a, **k: [staleHit])

    realExecute = AsyncSession.execute

    async def failingPageLookup(self: AsyncSession, statement, *args, **kwargs):
        if statement.column_descriptions and statement.column_descriptions[0].get("entity") is WikiPage:
            raise RuntimeError("pg verification unavailable")
        return await realExecute(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", failingPageLookup)

    resp = await client.get(_SEMANTIC, params={"query": "机密"})
    assert resp.status_code == 503
    assert "机密标题" not in resp.text
    assert "机密正文" not in resp.text
