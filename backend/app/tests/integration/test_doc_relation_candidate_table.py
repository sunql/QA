"""document_entity_relation_candidate 表结构（真实 PG）。"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate


async def test_table_exists_with_expected_columns(dbSession) -> None:
    rows = (await dbSession.execute(text(
        "select column_name from information_schema.columns "
        "where table_name = 'document_entity_relation_candidate' order by column_name"
    ))).all()
    names = {r[0] for r in rows}
    assert {
        "id", "document_id", "entity_type", "entity_key", "relation_type",
        "confidence", "reason", "status", "extracted_by", "reviewed_by",
        "reviewed_time", "created_time", "updated_time",
    } <= names


async def test_status_check_rejects_bogus(dbSession) -> None:
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-1", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.9, status="BOGUS",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()


async def test_confidence_range_check(dbSession) -> None:
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-1", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=1.5, status="PENDING",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()


async def test_pending_unique_dedupes_same_triple(dbSession) -> None:
    """部分唯一索引核心不变量：同三元组第二条 PENDING 必须撞索引去重。"""
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-2", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.4, status="PENDING",
    ))
    await dbSession.commit()
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-2", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.5, status="PENDING",
    ))
    with pytest.raises(IntegrityError):
        await dbSession.commit()
    await dbSession.rollback()


async def test_rejected_row_does_not_block_new_pending(dbSession) -> None:
    """部分索引只约束 PENDING：已有 REJECTED 行，再插同三元组 PENDING 应成功。"""
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-3", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.3, status="REJECTED",
    ))
    await dbSession.commit()
    dbSession.add(DocumentEntityRelationCandidate(
        document_id="DOC-3", entity_type="ONTOLOGY_CLASS", entity_key="DIM_SUPPLIER",
        relation_type="OTHER", confidence=0.6, status="PENDING",
    ))
    await dbSession.commit()
    rows = (await dbSession.execute(text(
        "select status from document_entity_relation_candidate "
        "where document_id = 'DOC-3' order by status"
    ))).all()
    assert [r[0] for r in rows] == ["PENDING", "REJECTED"]
    await dbSession.rollback()
