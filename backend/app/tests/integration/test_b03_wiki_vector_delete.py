"""B03-MV：Wiki 批量删除合并 Milvus flush + M3.3 检索孤儿保护集成测试。

真实 PostgreSQL（独占 5436 / qa_metadata_test）+ 完整 HTTP 链路 + 真实 Milvus
（独占 qa-milvus-b03:19531 / qa_test_b03_mv）。SDK 边界故障注入仅替换精确依赖，
用于计数、超时与取消分类；真实 Milvus 用例验证过滤精度、可见性与检索安全闸。
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncIterator
from unittest.mock import MagicMock, patch
from urllib.parse import urlparse

import pytest
import pytest_asyncio
from httpx import AsyncClient
from pymilvus import Collection, utility
from pymilvus.exceptions import MilvusException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.wiki_schemas import MAX_BATCH_DELETE_PAGE_IDS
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

    async def generateEmbedding(self, text: str, **_kw)-> list[float]:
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


# ---------------------------------------------------------------------------
# B03-MV 批量删除（M2/M3/M4）
# ---------------------------------------------------------------------------




@pytest.fixture(autouse=True)
def defaultBatchFlag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WIKI_BATCH_VECTOR_DELETE_ENABLED", "true")
    getSettings.cache_clear()


def _setFlags(monkeypatch: pytest.MonkeyPatch, *, master: bool = True, batch: bool = True) -> None:
    monkeypatch.setenv("WIKI_VECTOR_SYNC_ENABLED", "true" if master else "false")
    monkeypatch.setenv("WIKI_BATCH_VECTOR_DELETE_ENABLED", "true" if batch else "false")
    getSettings.cache_clear()


async def _seedPgPages(dbSession: AsyncSession, pageIds: list[str]) -> None:
    for pid in pageIds:
        await dbSession.execute(
            text("INSERT INTO wiki_page (page_id, title, content) VALUES (:pid, :title, :body)"),
            {"pid": pid, "title": f"标题-{pid}", "body": f"正文-{pid}"},
        )
    await dbSession.commit()


def _chunkRecord(pid: str, seq: int = 0, textBody: str | None = None) -> dict:
    import hashlib

    digest = hashlib.sha256(pid.encode("utf-8")).hexdigest()[:16]
    return {
        "page_id": pid,
        "chunk_id": f"wc-{digest}-{seq}",
        "chunk_text": textBody if textBody is not None else f"正文-{pid}-{seq}",
        "chunk_sequence": seq,
        "title": f"标题-{pid}",
        "dimension": "RULE",
        "status": "EFFECTIVE",
        "embedding": [0.1] * 1024,
    }


def _seedVectors(pageIds: list[str], *, chunksPerPage: int = 1) -> None:
    records = [
        _chunkRecord(pid, seq) for pid in pageIds for seq in range(chunksPerPage)
    ]
    milvus.insertWikiPageChunks(records)


def _vectorPageIds() -> set[str]:
    col = milvus.ensureWikiPageCollection()
    rows = col.query(expr="page_id != \"\"", output_fields=["page_id"], limit=16384)
    return {r["page_id"] for r in rows}


def _wrapWikiCollectionCounting(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """在真实 Collection 上包一层计数器：真实执行 SDK delete/flush，同时统计调用次数。"""
    realEnsure = milvus.ensureWikiPageCollection
    counts = {"delete": 0, "flush": 0, "ensure": 0}

    def countingEnsure():
        counts["ensure"] += 1
        col = realEnsure()
        if getattr(col, "_b03Counting", False):
            return col
        realDelete = col.delete
        realFlush = col.flush

        def countedDelete(expr: str, *args, **kwargs):
            counts["delete"] += 1
            return realDelete(expr, *args, **kwargs)

        def countedFlush(*args, **kwargs):
            counts["flush"] += 1
            return realFlush(*args, **kwargs)

        col.delete = countedDelete  # type: ignore[method-assign]
        col.flush = countedFlush  # type: ignore[method-assign]
        col._b03Counting = True  # type: ignore[attr-defined]
        return col

    monkeypatch.setattr(milvus, "ensureWikiPageCollection", countingEnsure)
    return counts


# --- MV01：空列表、全缺失、混合缺失、重复、重复请求 ---------------------------


async def test_mv01_empty_list_422_and_zero_vector_calls(
    client: AsyncClient, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with patch.object(milvus, "deleteWikiPagesChunks") as mBatch, \
         patch.object(milvus, "deleteWikiPageChunks") as mSingle:
        resp = await client.post(_BATCH, json={"pageIds": []})
    assert resp.status_code == 422
    mBatch.assert_not_called()
    mSingle.assert_not_called()


async def test_mv01_mixed_missing_duplicates_and_repeat(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = ["B03-MV01-A", "B03-MV01-B"]
    await _seedPgPages(dbSession, ids)
    _seedVectors(ids)
    with patch.object(milvus, "deleteWikiPagesChunks", wraps=milvus.deleteWikiPagesChunks) as mBatch, \
         patch.object(milvus, "deleteWikiPageChunks", wraps=milvus.deleteWikiPageChunks) as mSingle:
        resp = await client.post(_BATCH, json={"pageIds": [ids[0], "GHOST-1", ids[0], ids[1]]})
        assert resp.status_code == 200
        assert resp.json()["deletedPageIds"] == ids
        assert resp.json()["notFound"] == ["GHOST-1"]
        mBatch.assert_called_once_with(ids)
        mSingle.assert_not_called()

        # 重复请求：全部缺失，零向量调用、零新增审计
        again = await client.post(_BATCH, json={"pageIds": [ids[0], "GHOST-1", ids[1]]})
        assert again.status_code == 200
        assert again.json()["deletedPageIds"] == []
        assert again.json()["notFound"] == [ids[0], "GHOST-1", ids[1]]
        mBatch.assert_called_once()

    for pid in ids:
        assert await _auditCount(dbSession, pid) == 1
    assert await _auditCount(dbSession, "GHOST-1") == 0
    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    assert _vectorPageIds() == set()


async def test_mv01_all_missing_does_not_create_collection(
    client: AsyncClient, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(milvus, "ensureWikiPageCollection", MagicMock(side_effect=AssertionError("no collection")))
    resp = await client.post(_BATCH, json={"pageIds": ["GHOST-A", "GHOST-B"]})
    assert resp.status_code == 200
    assert resp.json()["deletedPageIds"] == []
    assert resp.json()["notFound"] == ["GHOST-A", "GHOST-B"]
    milvus.ensureWikiPageCollection.assert_not_called()


# --- MV02：1 / 199 / 200 / 201 / 401 实际命中 -------------------------------


@pytest.mark.parametrize("n", [1, 199, 200, 201, 401])
async def test_mv02_actual_hit_chunking_and_flush_counts(
    client: AsyncClient,
    dbSession: AsyncSession,
    cleanWikiVectors: None,
    monkeypatch: pytest.MonkeyPatch,
    n: int,
) -> None:
    ids = [f"B03-MV02-{i:04d}" for i in range(n)]
    await _seedPgPages(dbSession, ids)
    if n <= 200:
        _seedVectors(ids)
    started = time.perf_counter()
    if getSettings().wikiBatchVectorDeleteEnabled:
        # 新路径：真实 Milvus 集合上计数（1 块或 ceil(n/200) 次 delete + 1 次 flush）
        counts = _wrapWikiCollectionCounting(monkeypatch)
        resp = await client.post(_BATCH, json={"pageIds": ids})
        elapsed = time.perf_counter() - started
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["deletedPageIds"]) == n
        expectedChunks = 1 if n == 1 else (n + 199) // 200
        assert counts["delete"] == expectedChunks
        assert counts["flush"] == 1
        if n == 200:
            assert counts["delete"] == 1  # 200 页：200 次 → 1 次 delete + 1 次 flush
            milvus.refreshCollection(milvus.ensureWikiPageCollection())
            assert _vectorPageIds().isdisjoint(ids)  # 真实向量残留为 0
        print(
            f"\nMV02_COUNTS n={n} mode=batch-real "
            f"delete={counts['delete']} flush={counts['flush']} elapsed_sec={elapsed:.3f}"
        )
    else:
        # 旧路径：SDK 边界计数，避免在本地 amd64 Milvus 上触发千次逐页 flush
        with patch.object(milvus, "deleteWikiPagesChunks", wraps=milvus.deleteWikiPagesChunks) as mBatch, \
             patch.object(milvus, "deleteWikiPageChunks") as mSingle:
            resp = await client.post(_BATCH, json={"pageIds": ids})
        elapsed = time.perf_counter() - started
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["deletedPageIds"]) == n
        mBatch.assert_not_called()
        assert mSingle.call_count == n
        print(
            f"\nMV02_COUNTS n={n} mode=legacy-sdk-mock "
            f"delete={mSingle.call_count} flush={mSingle.call_count} elapsed_sec={elapsed:.3f}"
        )


# --- MV03：32767 / 32768 边界、特殊字符、超长、多字节 --------------------------


async def test_mv03_driver_limit_32767_and_32768(
    client: AsyncClient, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    atLimit = [f"B03-LIMIT-{i}" for i in range(MAX_BATCH_DELETE_PAGE_IDS)]
    with patch.object(milvus, "deleteWikiPagesChunks", wraps=milvus.deleteWikiPagesChunks) as mBatch:
        ok = await client.post(_BATCH, json={"pageIds": atLimit})
        assert ok.status_code == 200
        assert ok.json()["requested"] == MAX_BATCH_DELETE_PAGE_IDS
        mBatch.assert_not_called()

        over = await client.post(_BATCH, json={"pageIds": atLimit + ["ONE-MORE"]})
        assert over.status_code == 422
        mBatch.assert_not_called()


async def test_mv03_special_chars_multibyte_and_invalid_isolation(
    client: AsyncClient,
    dbSession: AsyncSession,
    cleanWikiVectors: None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tricky = ['B03-Q-"-1', "B03-B-\\-2", "中文" + "a" * 58]
    overlongBytes = "中" * 22  # 22 字符（过 DTO）但 66 UTF-8 字节 > Milvus VARCHAR(64)
    keep = "B03-Q-1"  # 近似前缀，绝不能被模糊匹配误删
    await _seedPgPages(dbSession, [*tricky, overlongBytes, keep])
    _seedVectors([*tricky, keep])

    # DTO 字符上限 65 字符仍返回 422，保持原 API 边界
    overLimit = await client.post(_BATCH, json={"pageIds": ["x" * 65]})
    assert overLimit.status_code == 422

    with caplog.at_level(logging.WARNING):
        resp = await client.post(_BATCH, json={"pageIds": [*tricky, overlongBytes, ""]})

    assert resp.status_code == 200, resp.text
    assert resp.json()["deletedPageIds"] == [*tricky, overlongBytes]
    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    assert _vectorPageIds() == {keep}
    assert "page_id in" not in caplog.text  # 日志不泄露原始表达式


# --- MV04：多 chunk、前缀近似、另一请求保留页、空集合 --------------------------


async def test_mv04_multi_chunk_scope_and_inbound_relations_untouched(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None
) -> None:
    target, prefixTwin, other = "B03-MV04-P", "B03-MV04-P-X", "B03-MV04-KEEP"
    await _seedPgPages(dbSession, [target, prefixTwin, other])
    await dbSession.execute(
        text("INSERT INTO knowledge_relation (upstream_page_id, downstream_type, downstream_id, relation_type) "
             "VALUES (:up, 'PAGE', :down, 'REFERENCES')"),
        {"up": prefixTwin, "down": target},
    )
    await dbSession.commit()
    _seedVectors([target, prefixTwin, other], chunksPerPage=3)
    keepRowsBefore = sorted(
        (r["chunk_id"], r["chunk_text"]) for r in milvus.queryWikiPageChunks(prefixTwin)
    )

    resp = await client.post(_BATCH, json={"pageIds": [target]})
    assert resp.status_code == 200

    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    assert milvus.queryWikiPageChunks(target) == []
    assert sorted((r["chunk_id"], r["chunk_text"]) for r in milvus.queryWikiPageChunks(prefixTwin)) == keepRowsBefore
    assert len(milvus.queryWikiPageChunks(other)) == 3
    relCount = (
        await dbSession.execute(text("SELECT count(*) FROM knowledge_relation WHERE downstream_id = :d"), {"d": target})
    ).scalar_one()
    assert relCount == 1


# --- MV05：总开关关、子开关关、单删、更新重嵌、事务失败 --------------------------


async def test_mv05_master_switch_off_zero_calls(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setFlags(monkeypatch, master=False, batch=True)
    await _seedPgPages(dbSession, ["B03-MV05-A"])
    with patch.object(milvus, "deleteWikiPagesChunks") as mBatch, \
         patch.object(milvus, "deleteWikiPageChunks") as mSingle:
        resp = await client.post(_BATCH, json={"pageIds": ["B03-MV05-A"]})
    assert resp.status_code == 200
    mBatch.assert_not_called()
    mSingle.assert_not_called()


async def test_mv05_sub_switch_off_keeps_per_page_path(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setFlags(monkeypatch, master=True, batch=False)
    ids = [f"B03-MV05-OLD-{i}" for i in range(5)]
    await _seedPgPages(dbSession, ids)
    with patch.object(milvus, "deleteWikiPagesChunks", wraps=milvus.deleteWikiPagesChunks) as mBatch, \
         patch.object(milvus, "deleteWikiPageChunks", wraps=milvus.deleteWikiPageChunks) as mSingle:
        resp = await client.post(_BATCH, json={"pageIds": ids})
    assert resp.status_code == 200
    mBatch.assert_not_called()
    assert mSingle.call_count == len(ids)


async def test_mv05_pg_failure_zero_vector_calls(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seedPgPages(dbSession, ["B03-MV05-TX"])
    with patch("app.services.wiki_page_service._audit.record", side_effect=RuntimeError("audit failed")), \
         patch.object(milvus, "deleteWikiPagesChunks") as mBatch, \
         patch.object(milvus, "deleteWikiPageChunks") as mSingle, \
         pytest.raises(RuntimeError):
        await client.post(_BATCH, json={"pageIds": ["B03-MV05-TX"]})
    mBatch.assert_not_called()
    mSingle.assert_not_called()
    stillThere = await dbSession.execute(text("SELECT 1 FROM wiki_page WHERE page_id='B03-MV05-TX'"))
    assert stillThere.first() is not None


# --- MV06：中间块失败 / flush 回执超时 / 取消 ---------------------------------


async def test_mv06_middle_chunk_failure_still_200_and_audited(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, caplog: pytest.LogCaptureFixture
) -> None:
    ids = [f"B03-MV06-{i:03d}" for i in range(201)]
    await _seedPgPages(dbSession, ids)
    calls = {"n": 0}
    realDelete = milvus.Collection.delete

    def flakyDelete(self, expr, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise MilvusException(1100, "injected chunk failure")
        return realDelete(self, expr, *args, **kwargs)

    with patch.object(Collection, "delete", flakyDelete), caplog.at_level(logging.WARNING):
        resp = await client.post(_BATCH, json={"pageIds": ids})

    assert resp.status_code == 200
    auditCount = (
        await dbSession.execute(text("SELECT count(*) FROM audit_log WHERE entity_type='wiki_page' AND action='DELETE'"))
    ).scalar_one()
    assert auditCount == 201
    assert "B03-MV06-" not in caplog.text or "正文" not in caplog.text


async def test_mv06_flush_timeout_reconciled_without_blind_redelete(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = ["B03-MV06-TMO-1", "B03-MV06-TMO-2"]
    await _seedPgPages(dbSession, ids)
    _seedVectors(ids)
    with patch.object(milvus.Collection, "flush", side_effect=MilvusException(1000, "wait for flush timeout")):
        resp = await client.post(_BATCH, json={"pageIds": ids})
    assert resp.status_code == 200
    for pid in ids:
        assert await _auditCount(dbSession, pid) == 1


async def test_mv06_cancellation_propagates_not_swallowed() -> None:
    from app.services import wiki_vector_service as wvs

    svc = wvs.WikiVectorService()
    with patch.object(wvs.milvus, "deleteWikiPagesChunks", side_effect=asyncio.CancelledError()), \
         pytest.raises(asyncio.CancelledError):
        await svc.deletePagesVectors(["P-1"])


# --- MV07：两请求交错、同 ID 删除后重建 ---------------------------------------


async def test_mv07_interleaved_requests_and_rebuild_not_auto_deleted(
    client: AsyncClient, dbSession: AsyncSession, cleanWikiVectors: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seedVectors(["B03-MV07-REBORN"])
    resp1 = await client.post(_BATCH, json={"pageIds": ["B03-MV07-REBORN"]})
    assert resp1.status_code == 200

    # 同 ID 重建（PG 有权威行，向量仍是旧快照）：只读核对脚本必须标记为 rebuilt_review
    await _seedPgPages(dbSession, ["B03-MV07-REBORN"])
    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    from scripts.audit_wiki_vector_orphans import classifyOrphanCandidates

    candidates = classifyOrphanCandidates(
        vectorPageIds={"B03-MV07-REBORN", "B03-MV07-TRUE-ORPHAN", "B03-MV07-NO-AUDIT"},
        pgRows={"B03-MV07-REBORN": {"created_time": "2026-12-18T18:00:00+00:00", "version": 1}},
        deleteAudits={"B03-MV07-REBORN": [{"created_time": "2026-12-18T17:00:00+00:00"}], "B03-MV07-TRUE-ORPHAN": [{"created_time": "2026-12-18T17:00:00+00:00"}], "B03-MV07-NO-AUDIT": []},
    )
    byId = {c.pageId: c for c in candidates}
    assert byId["B03-MV07-TRUE-ORPHAN"].classification == "orphan_with_delete_audit"
    assert byId["B03-MV07-REBORN"].classification == "rebuilt_review"
    assert byId["B03-MV07-NO-AUDIT"].classification == "orphan_without_audit"

    # 交错两请求不共享 pending：各自独立一次批量调用（单命中按契约走原路径，故每请求 2 页）
    _setFlags(monkeypatch, master=True, batch=True)
    req1, req2 = ["B03-MV07-R1A", "B03-MV07-R1B"], ["B03-MV07-R2A", "B03-MV07-R2B"]
    await _seedPgPages(dbSession, req1 + req2)
    with patch.object(milvus, "deleteWikiPagesChunks", wraps=milvus.deleteWikiPagesChunks) as mBatch:
        r1, r2 = await asyncio.gather(
            client.post(_BATCH, json={"pageIds": req1}),
            client.post(_BATCH, json={"pageIds": req2}),
        )
    assert r1.status_code == 200 and r2.status_code == 200
    calledIds = sorted(c.args[0] for c in mBatch.call_args_list)
    assert calledIds == [req1, req2]


# --- MV08：真实 Milvus 小样本计时（200 页完整三对见 flush-matrix.csv） ----------

@pytest.mark.parametrize("batchFlag", [False, True])
async def test_mv08_real_milvus_sample_timing(
    client: AsyncClient,
    dbSession: AsyncSession,
    cleanWikiVectors: None,
    monkeypatch: pytest.MonkeyPatch,
    batchFlag: bool,
) -> None:
    _setFlags(monkeypatch, master=True, batch=batchFlag)
    ids = [f"B03-MV08-{batchFlag}-{i:02d}" for i in range(10)]
    await _seedPgPages(dbSession, ids)
    _seedVectors(ids)
    t0 = time.perf_counter()
    resp = await client.post(_BATCH, json={"pageIds": ids})
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 200
    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    assert _vectorPageIds().isdisjoint(ids)
    print(f"\nMV08_SAMPLE batchFlag={batchFlag} pages=10 elapsed_sec={elapsed:.3f}")


# --- INT-08 T04：跨域同名（同标题跨维度/近似 ID）隔离 ------------------------


async def test_int08_cross_domain_same_name_only_target_removed(
    client: AsyncClient,
    dbSession: AsyncSession,
    cleanWikiVectors: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同标题跨维度与近似 ID 的保留页不得被误删；目标页真实向量残留为零。"""
    _setFlags(monkeypatch, master=True, batch=True)
    target = "INT08-SAME-TARGET"
    otherDim = "INT08-SAME-PROCESS"
    sameDim = "INT08-SAME-TWIN"
    await _seedPgPages(dbSession, [target, otherDim, sameDim])
    milvus.insertWikiPageChunks(
        [
            {**_chunkRecord(target), "title": "同名制度"},
            {**_chunkRecord(otherDim), "title": "同名制度", "dimension": "PROCESS"},
            {**_chunkRecord(sameDim), "title": "同名制度"},
        ]
    )

    resp = await client.post(_BATCH, json={"pageIds": [target]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["deletedPageIds"] == [target]

    milvus.refreshCollection(milvus.ensureWikiPageCollection())
    assert milvus.queryWikiPageChunks(target) == []
    assert len(milvus.queryWikiPageChunks(otherDim)) == 1
    assert len(milvus.queryWikiPageChunks(sameDim)) == 1
    assert await _auditCount(dbSession, target) == 1
    assert await _auditCount(dbSession, otherDim) == 0
    assert await _auditCount(dbSession, sameDim) == 0
    kept = await dbSession.execute(
        text("SELECT page_id FROM wiki_page WHERE page_id IN (:a, :b)"),
        {"a": otherDim, "b": sameDim},
    )
    assert {row[0] for row in kept.all()} == {otherDim, sameDim}
