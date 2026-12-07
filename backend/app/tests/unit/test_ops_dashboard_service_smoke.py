"""批 5c T4：`getDashboardSummary` 真实 PG 冒烟（只读聚合 + 缓存 + dataNotes）。

不是端点测试（留给 T5）；这里只证明查询层 SQL 在真实表结构上可执行、
口径（分子/分母、NULL 语义、窗口）与设计稿一致。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentParseRun,
    DocumentProcessingJob,
    DocumentVersion,
    RetrievalEvalRun,
)
from app.domain.models import DocumentCatalog
from app.services.ops_dashboard_service import (
    clearOpsDashboardCache,
    getDashboardSummary,
)


@pytest.fixture()
def cleanCache():
    clearOpsDashboardCache()
    yield
    clearOpsDashboardCache()


async def _seed(dbSession) -> None:
    """铺一行合同文档 + 一条成功/失败 job + 一条基线召回快照。"""
    now = datetime.now(UTC)
    catalog = DocumentCatalog(
        document_id="DOC-OPS-5C-SMOKE",
        document_name="批 5c 看板冒烟合同",
        document_type="CONTRACT",
        ai_context_enabled=True,
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key="s3://qa-docs/smoke/contract.pdf",
        status="PUBLISHED",
    )
    dbSession.add(version)
    await dbSession.flush()
    parseRun = DocumentParseRun(
        version_id=version.id,
        run_no=1,
        parser_name="paddle",
        parser_config_hash="a" * 64,
        quality_status="READY",
        created_time=now - timedelta(minutes=100),
    )
    dbSession.add(parseRun)
    await dbSession.flush()
    indexRun = DocumentIndexRun(
        version_id=version.id,
        parse_run_id=parseRun.id,
        run_no=1,
        model_id="bge-m3",
        chunk_profile="default",
        expected_count=1,
        written_count=1,
        state="VERIFIED",
        created_time=now - timedelta(hours=2),
        updated_time=now - timedelta(minutes=90),
    )
    dbSession.add(indexRun)
    await dbSession.flush()
    catalog.published_version_id = version.id
    catalog.published_index_run_id = indexRun.id

    for blockNo, status, blockType, boilerplate in (
        (1, "AUTO", "text", False),
        (2, "AUTO", "text", False),
        (3, "CONFIRMED", "text", False),
        (4, "AUTO", "table_row", False),
        (5, "CONFIRMED", "text", True),
    ):
        dbSession.add(
            DocumentBlock(
                parse_run_id=parseRun.id,
                block_no=blockNo,
                block_id=f"b{blockNo}",
                block_type=blockType,
                text=f"block {blockNo}",
                original_text=f"block {blockNo}",
                is_boilerplate=boilerplate,
                review_status=status,
            )
        )
    dbSession.add(
        ContractClauseCandidate(
            catalog_id=catalog.id,
            version_id=version.id,
            status="ACCEPTED",
            clause_type="payment",
            title="付款",
            content="付款条款",
            llm_model="qwen",
            evidence_refs=[{"kind": "manual"}],
            content_hash="c" * 64,
        )
    )
    dbSession.add(
        ContractClauseCandidate(
            catalog_id=catalog.id,
            version_id=version.id,
            status="CANDIDATE",
            clause_type="date",
            title="期限",
            content="期限条款",
            llm_model="qwen",
            evidence_refs=[{"kind": "manual"}],
            content_hash="d" * 64,
        )
    )

    dbSession.add(
        DocumentProcessingJob(
            catalog_id=catalog.id,
            stage="PARSE",
            kind="FULL",
            state="QUEUED",
            attempt=0,
            priority=0,
            next_run_at=now,
            created_time=now - timedelta(seconds=100),
        )
    )
    dbSession.add(
        DocumentProcessingJob(
            catalog_id=catalog.id,
            stage="PARSE",
            kind="FULL",
            state="SUCCEEDED",
            attempt=0,
            priority=0,
            next_run_at=now,
            created_time=now - timedelta(hours=2),
            first_started_at=now - timedelta(minutes=119),
            attempt_started_at=now - timedelta(minutes=110),
            finished_at=now - timedelta(minutes=30),
        )
    )
    dbSession.add(
        DocumentProcessingJob(
            catalog_id=catalog.id,
            stage="PARSE",
            kind="FULL",
            state="FAILED",
            attempt=1,
            priority=0,
            next_run_at=now,
            error_code="DOCUMENT_PIPELINE_FAILED",
            created_time=now - timedelta(hours=1),
            first_started_at=None,
            attempt_started_at=now - timedelta(minutes=50),
            finished_at=now - timedelta(minutes=10),
        )
    )
    dbSession.add(
        RetrievalEvalRun(
            run_at=now - timedelta(hours=4),
            golden_version=1,
            git_sha="deadbee",
            case_count=60,
            corpus_doc_count=40,
            metrics={
                "hitAt3": 0.98,
                "hitAt5": 1.0,
                "mrr": 0.98,
                "pageHitRate": 0.97,
                "negativeRejectRate": None,
                "sampleCount": 56,
            },
            passed=True,
            duration_ms=1234,
            engine=None,
        )
    )
    await dbSession.commit()


async def test_dashboard_summary_on_real_pg(seedEngine, dbSession, cleanCache):
    factory, _ = seedEngine
    await _seed(dbSession)

    summary = await getDashboardSummary(
        factory,
        windowHours=24,
        recallEngine="baseline",
    )

    assert summary["window"]["hours"] == 24
    assert summary["queue"]["byState"] == {"QUEUED": 1, "LEASED": 0, "RUNNING": 0}
    assert summary["queue"]["active"] == 1
    assert 95 <= summary["queue"]["oldestQueuedSeconds"] <= 105
    assert summary["queue"]["byStage"][0]["stage"] == "PARSE"
    assert summary["queue"]["waitByStageKind"][0]["sampleCount"] == 1

    timing = summary["timing"]
    assert timing["queueWait"]["sampleCount"] == 1
    assert timing["parse"]["sampleCount"] == 1
    assert timing["index"]["sampleCount"] == 1
    assert timing["jobTotal"]["sampleCount"] == 2
    assert timing["endToEnd"]["sampleCount"] == 2

    failures = summary["failures"]
    assert failures["byStage"][0]["succeeded"] == 1
    assert failures["byStage"][0]["failed"] == 1
    assert failures["byStage"][0]["failureRate"] == 0.5
    assert failures["byErrorCode"][0]["errorCode"] == "DOCUMENT_PIPELINE_FAILED"

    review = summary["review"]
    assert review["blocks"]["total"] == 3
    assert review["blocks"]["reviewed"] == 1
    assert review["blocks"]["byStatus"] == {"AUTO": 2, "CONFIRMED": 1, "CORRECTED": 0}
    assert review["clauseCandidates"]["total"] == 2
    assert review["clauseCandidates"]["reviewed"] == 1
    assert review["clauseCandidates"]["acceptanceRate"] == 1.0

    assert summary["evidence"]["documents"] == {
        "applicable": 1,
        "withAccepted": 1,
        "aiReady": 1,
        "rate": 1.0,
    }
    assert summary["evidence"]["clauses"]["rate"] == 1.0

    recall = summary["recall"]
    assert recall is not None and recall["runId"] >= 1
    assert recall["stale"] is False and recall["passed"] is True
    assert recall["metrics"]["hitAt5"] == 1.0
    assert recall["metrics"]["negativeRejectRate"] is None
    assert recall["sampleCount"] == 56

    codes = {note["code"]: note["count"] for note in summary["dataNotes"]}
    assert codes.get("LEGACY_QUEUE_WAIT_MISSING") == 1
    assert "NO_RECALL_RUN" not in codes
    assert summary["severity"]["failure"] == "error"
    assert summary["severity"]["recall"] == "ok"

    # 同一 key 二次调用命中缓存（返回副本，不共享可变对象）。
    again = await getDashboardSummary(factory, windowHours=24, recallEngine="baseline")
    assert again["generatedAt"] == summary["generatedAt"]
    assert again is not summary
    again["queue"]["active"] = 999
    assert summary["queue"]["active"] == 1
