"""B03-MV M2/M3：Wiki 批量删除表达式编码、分块与合并 flush 纯逻辑守卫（无 IO）。"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest
from pymilvus.exceptions import MilvusException

from app.infrastructure.milvus_wiki_batch import (
    WIKI_DELETE_CHUNK_MAX_IDS,
    WIKI_DELETE_EXPR_MAX_BYTES,
    WIKI_PAGE_ID_MAX_BYTES,
    WikiPageIdError,
    buildWikiPageIdsDeleteExpr,
    encodeWikiPageIdLiteral,
    executeWikiPagesDelete,
    planWikiPagesDelete,
)


class TestEncodeWikiPageIdLiteral:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("PAGE-001_a", "PAGE-001_a"),
            ('QUOTE-"-1', 'QUOTE-\\"-1'),
            ("BACK-\\-2", "BACK-\\\\-2"),
            ('BOTH-"-\\', 'BOTH-\\"-\\\\'),
            ("中文-1", "中文-1"),
        ],
    )
    def test_safe_encoding(self, raw: str, expected: str) -> None:
        assert encodeWikiPageIdLiteral(raw) == expected

    @pytest.mark.parametrize(
        "bad",
        ["", "   ", "x" * 65, "中" * 22, "NEW\nLINE", "TAB\tID", "NUL\x00ID", "DEL\x7f", None, 123, True],
    )
    def test_rejects_empty_overlong_control_and_non_string(self, bad: object) -> None:
        with pytest.raises(WikiPageIdError):
            encodeWikiPageIdLiteral(bad)

    def test_64_byte_multibyte_boundary_accepted(self) -> None:
        value = "中" * 20 + "abcd"  # 60 + 4 = 64 bytes
        assert len(value.encode("utf-8")) == WIKI_PAGE_ID_MAX_BYTES
        assert encodeWikiPageIdLiteral(value) == value


class TestBuildAndPlan:
    def test_build_expr_quotes_and_dedupes(self) -> None:
        expr = buildWikiPageIdsDeleteExpr(['A"1', "B-2", 'A"1'])
        assert expr == 'page_id in ["A\\"1","B-2"]'

    def test_empty_expr_is_rejected(self) -> None:
        with pytest.raises(WikiPageIdError):
            buildWikiPageIdsDeleteExpr([])

    def test_plan_quarantines_invalid_without_poisoning_valid(self) -> None:
        plan = planWikiPagesDelete(["P-1", "", "P-2", "x" * 65, "P-1", 'P-"3'])
        assert plan.validIds == ("P-1", "P-2", 'P-"3')
        assert plan.invalidIds == ("", "x" * 65)
        assert plan.chunks == (("P-1", "P-2", 'P-"3'),)

    def test_plan_chunks_by_max_ids(self) -> None:
        ids = [f"PAGE-{i:04d}" for i in range(401)]
        plan = planWikiPagesDelete(ids)
        assert [len(c) for c in plan.chunks] == [200, 200, 1]
        flattened = [pid for chunk in plan.chunks for pid in chunk]
        assert flattened == ids

    def test_plan_chunks_by_utf8_expr_bytes(self) -> None:
        # 每条 ID 为 46 字节，表达式单条 62 字节、双条 111 字节、三条 160 字节
        ids = ["中" * 15 + str(i) for i in range(5)]
        plan80 = planWikiPagesDelete(ids, maxExprBytes=80)
        assert len(plan80.chunks) == 5
        plan120 = planWikiPagesDelete(ids, maxExprBytes=120)
        assert [len(c) for c in plan120.chunks] == [2, 2, 1]
        for chunk in plan120.chunks:
            assert len(buildWikiPageIdsDeleteExpr(chunk).encode("utf-8")) <= 120

    def test_200_max_length_ids_fit_in_one_default_chunk(self) -> None:
        ids = [("P" + f"{i:03d}").ljust(64, "a") for i in range(200)]
        assert all(len(pid.encode("utf-8")) == 64 for pid in ids)
        plan = planWikiPagesDelete(ids)
        assert len(plan.chunks) == 1
        expr = buildWikiPageIdsDeleteExpr(plan.chunks[0])
        assert len(expr.encode("utf-8")) <= WIKI_DELETE_EXPR_MAX_BYTES


class _FakeCollection:
    def __init__(
        self,
        *,
        failDeletes: dict[int, Exception] | None = None,
        flushError: Exception | None = None,
        remainingByAttempt: list[set[str]] | None = None,
        queryError: Exception | None = None,
    ) -> None:
        self.failDeletes = failDeletes or {}
        self.flushError = flushError
        self.remainingByAttempt = list(remainingByAttempt or [])
        self.queryError = queryError
        self.deletedExprs: list[str] = []
        self.flushTimeouts: list[float | None] = []
        self.queries: list[str] = []

    def delete(self, expr: str, *, timeout: float | None = None):
        idx = len(self.deletedExprs)
        self.deletedExprs.append(expr)
        if idx in self.failDeletes:
            raise self.failDeletes[idx]
        return MagicMock(delete_count=1)

    def flush(self, *, timeout: float | None = None) -> None:
        self.flushTimeouts.append(timeout)
        if self.flushError is not None:
            raise self.flushError

    def query(self, *, expr: str, output_fields: list[str], consistency_level: str, timeout: float):
        self.queries.append(expr)
        if self.queryError is not None:
            raise self.queryError
        remaining = self.remainingByAttempt.pop(0) if self.remainingByAttempt else set()
        return [{"page_id": pid} for pid in sorted(remaining)]


class TestExecuteWikiPagesDelete:
    def test_empty_or_all_invalid_does_not_touch_collection(self) -> None:
        factory = MagicMock()
        report = executeWikiPagesDelete(factory, ["", "x" * 65])
        factory.assert_not_called()
        assert report.deleteCalls == 0
        assert report.flushCalls == 0
        assert report.invalidCount == 2
        assert report.isClean is False

    def test_200_ids_single_delete_and_single_flush(self) -> None:
        col = _FakeCollection()
        ids = [f"PAGE-{i:03d}" for i in range(200)]
        with patch("app.infrastructure.milvus_wiki_batch.flushTimeoutSeconds", return_value=42.0):
            report = executeWikiPagesDelete(col, ids)
        assert col.deletedExprs == [buildWikiPageIdsDeleteExpr(ids)]
        assert col.flushTimeouts == [42.0]
        assert report.deleteCalls == 1
        assert report.flushCalls == 1
        assert report.succeededChunks == 1
        assert report.verification == "not_needed"
        assert report.isClean is True

    def test_201_ids_chunks_without_gap_or_duplicate(self) -> None:
        col = _FakeCollection()
        ids = [f"PAGE-{i:03d}" for i in range(201)]
        report = executeWikiPagesDelete(col, ids)
        assert len(col.deletedExprs) == 2
        assert col.flushTimeouts == [120.0]
        assert report.succeededChunks == 2

    def test_definitive_middle_failure_does_not_block_other_chunks(self) -> None:
        col = _FakeCollection(failDeletes={1: MilvusException(1100, "bad expr")})
        ids = [f"P{i:03d}" for i in range(WIKI_DELETE_CHUNK_MAX_IDS * 2 + 1)]
        report = executeWikiPagesDelete(col, ids)
        assert report.failedChunks == 1
        assert report.succeededChunks == 2
        assert report.notAttemptedChunks == 0
        assert col.flushTimeouts == [120.0]
        assert report.firstErrorType == "MilvusException"
        assert report.isClean is False

    def test_delete_timeout_classified_unknown_and_never_retried(self) -> None:
        col = _FakeCollection(failDeletes={0: MilvusException(1000, "wait for delete timeout")})
        ids = [f"P{i:03d}" for i in range(201)]
        report = executeWikiPagesDelete(col, ids)
        assert col.deletedExprs[0] == buildWikiPageIdsDeleteExpr(ids[:200])
        assert report.unknownChunks == 1
        assert report.succeededChunks == 1
        assert col.flushTimeouts == [120.0]

    def test_flush_timeout_verified_cleared_when_query_empty(self) -> None:
        col = _FakeCollection(
            flushError=MilvusException(1000, "wait for flush timeout, collection: wiki"),
            remainingByAttempt=[set()],
        )
        report = executeWikiPagesDelete(col, ["P-1", "P-2"], sleep=lambda _: None)
        assert report.flushCalls == 1
        assert report.verification == "cleared"
        assert col.flushTimeouts == [120.0]
        assert col.queries == ['page_id in ["P-1","P-2"]']

    def test_flush_timeout_large_batch_verifies_in_bounded_chunks(self) -> None:
        ids = [f"PAGE-{i:04d}" for i in range(401)]
        col = _FakeCollection(
            flushError=MilvusException(1000, "wait for flush timeout"),
            remainingByAttempt=[{"PAGE-0400"}, set(), set()],
        )
        report = executeWikiPagesDelete(col, ids, sleep=lambda _: None)
        plan = planWikiPagesDelete(ids)
        assert report.flushCalls == 1
        assert report.verification == "cleared"
        assert report.isClean is True
        assert col.queries == [
            buildWikiPageIdsDeleteExpr(plan.chunks[0]),
            buildWikiPageIdsDeleteExpr(plan.chunks[1]),
            buildWikiPageIdsDeleteExpr(plan.chunks[2]),
            buildWikiPageIdsDeleteExpr(plan.chunks[0]),
        ]
        assert all(len(c) <= WIKI_DELETE_CHUNK_MAX_IDS for c in plan.chunks)
        assert all(
            len(expr.encode("utf-8")) <= WIKI_DELETE_EXPR_MAX_BYTES
            for expr in col.queries
        )

    def test_flush_timeout_verified_not_cleared_when_rows_remain(self) -> None:
        col = _FakeCollection(
            flushError=MilvusException(1000, "wait for flush timeout"),
            remainingByAttempt=[{"P-2"}] * 3,
        )
        report = executeWikiPagesDelete(col, ["P-1", "P-2"], sleep=lambda _: None)
        assert report.verification == "not_cleared"
        assert report.isClean is False

    def test_flush_timeout_verification_unknown_when_query_fails(self) -> None:
        col = _FakeCollection(
            flushError=MilvusException(1000, "wait for flush timeout"),
            queryError=MilvusException(1000, "query timeout"),
        )
        report = executeWikiPagesDelete(col, ["P-1"], sleep=lambda _: None)
        assert report.verification == "unknown"
        assert report.isClean is False

    def test_flush_error_does_not_overwrite_prior_delete_error(self) -> None:
        col = _FakeCollection(
            failDeletes={0: MilvusException(1100, "delete failed first")},
            flushError=MilvusException(1000, "flush failed second"),
        )
        ids = [f"P{i:03d}" for i in range(201)]
        report = executeWikiPagesDelete(col, ids)
        assert report.failedChunks == 1
        assert report.firstErrorType == "MilvusException"
        assert "flush failed second" not in repr(report)


class TestServiceBatchWrapper:
    @pytest.mark.asyncio
    async def test_delete_pages_vectors_runs_single_thread_call(self) -> None:
        from app.services import wiki_vector_service as wvs

        svc = wvs.WikiVectorService()
        fakeReport = MagicMock(isClean=True)
        ids = [f"P{i:03d}" for i in range(200)]
        with patch.object(wvs.milvus, "deleteWikiPagesChunks", return_value=fakeReport) as mDel:
            result = await svc.deletePagesVectors(ids)
        mDel.assert_called_once_with(ids)
        assert result is fakeReport

    @pytest.mark.asyncio
    async def test_delete_pages_vectors_empty_skips_milvus(self) -> None:
        from app.services import wiki_vector_service as wvs

        svc = wvs.WikiVectorService()
        with patch.object(wvs.milvus, "deleteWikiPagesChunks") as mDel:
            assert await svc.deletePagesVectors([]) is None
        mDel.assert_not_called()

    @pytest.mark.asyncio
    async def test_unclean_report_raises_domain_error_preserving_report(self) -> None:
        from app.services import wiki_vector_service as wvs

        svc = wvs.WikiVectorService()
        fakeReport = MagicMock(isClean=False, requestId="req-1")
        with patch.object(wvs.milvus, "deleteWikiPagesChunks", return_value=fakeReport), \
             pytest.raises(wvs.WikiVectorError) as excInfo:
            await svc.deletePagesVectors(["P-1"])
        assert getattr(excInfo.value, "report", None) is fakeReport

    @pytest.mark.asyncio
    async def test_cancellation_is_not_swallowed(self) -> None:
        from app.services import wiki_vector_service as wvs

        svc = wvs.WikiVectorService()
        with patch.object(wvs.milvus, "deleteWikiPagesChunks", side_effect=asyncio.CancelledError()), \
             pytest.raises(asyncio.CancelledError):
            await svc.deletePagesVectors(["P-1"])
