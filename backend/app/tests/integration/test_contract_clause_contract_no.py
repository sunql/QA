"""批 5a T2：contract_no 列 + 事实键三级回落（真实 PG）。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domain.contract_clause_models import ContractClauseCandidate
from app.services.contract_clause_service import buildFactKey

pytestmark = pytest.mark.integration


def test_fact_key_uses_contract_number_first() -> None:
    key = buildFactKey(
        contractNo="HT-2026-1205-001", counterparty="苏州精密部件有限公司",
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    assert key == "ht-2026-1205-001#2.3"


def test_fact_key_normalizes_contract_number() -> None:
    a = buildFactKey(contractNo=" HT-2026-1205-001 ", counterparty=None,
                     documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3")
    b = buildFactKey(contractNo="ht-2026-1205-001", counterparty=None,
                     documentType="CONTRACT", documentId="DOC-B", clauseNo="2.3")
    assert a == b


def test_fact_key_falls_back_to_counterparty_then_document() -> None:
    withoutNo = buildFactKey(
        contractNo=None, counterparty="苏州精密部件有限公司",
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    # 回落键**不含** document_id ⇒ 跨文档可共享
    assert "doc-a" not in withoutNo.lower()
    withoutBoth = buildFactKey(
        contractNo=None, counterparty=None,
        documentType="CONTRACT", documentId="DOC-A", clauseNo="2.3",
    )
    assert "doc-a" in withoutBoth.lower()


def test_fact_key_without_clause_no_is_document_private() -> None:
    key = buildFactKey(
        contractNo="HT-1", counterparty="X", documentType="CONTRACT",
        documentId="DOC-A", clauseNo=None,
    )
    assert "doc-a" in key.lower()


async def test_candidate_row_accepts_contract_no(client):
    from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
    from app.domain.models import DocumentCatalog
    from app.infrastructure import database as dbModule

    factory = dbModule.getSessionFactory()
    async with factory() as s:
        catalog = DocumentCatalog(
            document_id="DOC-CNO-1", document_name="x", document_type="CONTRACT",
        )
        s.add(catalog)
        await s.flush()
        version = DocumentVersion(
            catalog_id=catalog.id, version_no=1, version_label="v1.0",
            source_key="s3://x", sha256="a" * 64, mime_type="text/plain",
            file_size=1, created_by="seed", status="PUBLISHED",
        )
        s.add(version)
        await s.flush()
        run = DocumentParseRun(
            version_id=version.id, run_no=1, parser_name="text-blocks",
            parser_config_hash="h", schema_version=1, quality_status="READY",
        )
        s.add(run)
        await s.flush()
        row = ContractClauseCandidate(
            catalog_id=catalog.id, version_id=version.id, status="CANDIDATE",
            clause_no="2.3", clause_type="penalty", title="违约金", content="x",
            content_hash="a" * 64, contract_no="HT-2026-1205-001",
            evidence_refs=[{"documentId": "DOC-A"}], llm_model="m",
        )
        s.add(row)
        await s.commit()
        got = (await s.execute(
            select(ContractClauseCandidate).where(
                ContractClauseCandidate.contract_no == "HT-2026-1205-001"
            )
        )).scalars().one()
        assert got.contract_no == "HT-2026-1205-001"
