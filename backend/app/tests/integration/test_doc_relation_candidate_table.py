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
