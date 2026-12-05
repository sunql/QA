"""抽取候选域（迁移 0192 / ORM ``ContractClauseCandidate``）集成测试。

真实 PostgreSQL（禁止 sqlite 内存库）：表结构、CHECK 约束、幂等唯一键、
round-trip、以及 ``deleteDocument`` 的候选级联删除。

覆盖红线：

1. 列 / 类型 / 非空与设计「数据模型（迁移 0192）」节逐项一致；
2. 五态 CHECK（``CANDIDATE / NEEDS_EVIDENCE / ACCEPTED / REJECTED / MERGED``）
   的非法值 ⇒ IntegrityError；
3. ``evidence_refs`` 空数组 / NULL ⇒ 拒绝（证据完整率红线，照 G3/G4）；
4. ``confidence`` 越界 ⇒ 拒绝；``block_ids`` 非数组 ⇒ 拒绝；
5. 幂等唯一键 ``(version_id, COALESCE(clause_no, ''), content_hash)``：
   同版本同条款同内容二次插入 ⇒ 冲突；**``clause_no`` 为 NULL 时同样冲突**
   （PG 的 UNIQUE 把 NULL 当互不相等 ⇒ 表达式索引不可省）；
6. 删除文档 ⇒ 该文档候选行 0，且不误删他人文档的候选；
7. 列注释与迁移 0192 逐字一致（``alembic check`` 不比注释文本）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.domain.contract_clause_models import ContractClauseCandidate
from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

_TABLE = "contract_clause_candidate"
_HASH_A = "a" * 64
_HASH_B = "b" * 64

#: 表结构权威口径：列名 → (SQLAlchemy 类型类, 长度/精度, 可空, 注释关键字)。
#: 注释只断言非空（逐字对称由 `test_column_comments_match_orm` 钉住）。
_EXPECTED_COLUMNS: dict[str, tuple[type, Any, bool]] = {
    "id": (sa.BigInteger, None, False),
    "catalog_id": (sa.BigInteger, None, False),
    "version_id": (sa.BigInteger, None, False),
    "status": (sa.String, 20, False),
    "clause_no": (sa.String, 64, True),
    "clause_type": (sa.String, 32, False),
    "title": (sa.String, 255, False),
    "content": (sa.Text, None, False),
    "amount": (sa.String, 64, True),
    "effective_date": (sa.String, 32, True),
    "counterparty": (sa.String, 255, True),
    "contract_no": (sa.String, 64, True),
    "page_number": (sa.Integer, None, True),
    "block_ids": (postgresql.JSONB, None, False),
    "confidence": (sa.Float, None, True),
    "llm_model": (sa.String, 64, False),
    "evidence_refs": (postgresql.JSONB, None, False),
    "extracted_by": (sa.String, 64, True),
    "reviewed_by": (sa.String, 64, True),
    "reviewed_time": (sa.DateTime, None, True),
    "content_hash": (sa.String, 64, False),
    "created_time": (sa.DateTime, None, False),
    "updated_time": (sa.DateTime, None, False),
}

_EXPECTED_CHECKS = {
    "ck_contract_clause_candidate_status",
    "ck_contract_clause_candidate_evidence_nonempty",
    "ck_contract_clause_candidate_confidence_range",
    "ck_contract_clause_candidate_block_ids_array",
}

_EXPECTED_FKS = {
    "fk_contract_clause_candidate_catalog": ("document_catalog", "RESTRICT"),
    "fk_contract_clause_candidate_version": ("document_version", "RESTRICT"),
}

_IDEMPOTENT_INDEX = "uq_contract_clause_candidate_scope"


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG 会话工厂（``client`` 夹具负责 TRUNCATE + 引擎替换）。"""
    return dbModule.getSessionFactory()


@pytest.fixture(autouse=True)
def _stubExternalStores(monkeypatch: pytest.MonkeyPatch) -> None:
    """Milvus / Neo4j 打桩成 no-op：本文件只验证候选表的 DB 语义。

    删除链在函数体内 ``from ... import`` 取外部客户端（运行时解析）⇒
    打桩模块属性即可生效，不会触碰任何外部存储。
    """
    import app.infrastructure.milvus_client as milvusModule
    from app.services import document_service as documentServiceModule

    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [])
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", lambda *_a, **_k: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunksV2ByRun", lambda _runId: None
    )

    async def _noop(_documentId: str) -> None:
        return None

    monkeypatch.setattr(documentServiceModule, "_deleteGraphContracts", _noop)


async def _seedDocument(factory: Any, *, documentId: str) -> tuple[int, int]:
    """直插 catalog + 版本行（真实 PG），返回 ``(catalog_id, version_id)``。

    版本行必须有：候选表以 RESTRICT FK 挂 ``document_version``，级联删除
    用例要证明「删 version 前先清候选」，不能只挂 catalog。
    """
    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="CONTRACT",
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://test/{documentId}.txt",
            status="PUBLISHED",
        )
        session.add(version)
        await session.commit()
        return catalog.id, version.id


def _candidate(
    catalogId: int,
    versionId: int,
    *,
    clauseNo: str | None = "5.2",
    contentHash: str = _HASH_A,
    **overrides: Any,
) -> ContractClauseCandidate:
    """构造一条完整候选（默认全部必填字段合法，overrides 用于负例）。"""
    payload: dict[str, Any] = {
        "catalog_id": catalogId,
        "version_id": versionId,
        "clause_no": clauseNo,
        "clause_type": "obligation",
        "title": "付款条款",
        "content": "甲方应于验收后 30 日内支付合同价款。",
        "amount": "100000.00",
        "effective_date": "2026-01-01",
        "counterparty": "100001",
        "page_number": 3,
        "block_ids": [11, 12],
        "confidence": 0.875,
        "llm_model": "test-llm",
        "evidence_refs": [{"versionId": versionId, "blockId": 11}],
        "content_hash": contentHash,
    }
    payload.update(overrides)
    return ContractClauseCandidate(**payload)


async def _insert(factory: Any, candidate: ContractClauseCandidate) -> None:
    async with factory() as session:
        session.add(candidate)
        await session.commit()


async def _expectIntegrityError(
    factory: Any, candidate: ContractClauseCandidate
) -> None:
    """插入应被库层拒绝（CHECK / NOT NULL / UNIQUE）⇒ IntegrityError。"""
    with pytest.raises(IntegrityError):
        async with factory() as session:
            session.add(candidate)
            await session.commit()


async def _countByCatalog(factory: Any, catalogId: int) -> int:
    async with factory() as session:
        return (
            await session.execute(
                select(func.count())
                .select_from(ContractClauseCandidate)
                .where(ContractClauseCandidate.catalog_id == catalogId)
            )
        ).scalar_one()


# ---------------------------------------------------------------- 表结构


@pytest.mark.integration
async def test_table_columns_types_and_nullability_match_design(
    client: Any, factory: Any
) -> None:
    """列 / 类型 / 非空与设计「数据模型（迁移 0192）」节逐项一致。"""

    async with factory() as session:
        connection = await session.connection()
        columns = await connection.run_sync(
            lambda syncConn: sa.inspect(syncConn).get_columns(_TABLE)
        )

    actual = {column["name"]: column for column in columns}
    assert set(actual) == set(_EXPECTED_COLUMNS), "列集合与设计不一致"

    for name, (expectedType, length, nullable) in _EXPECTED_COLUMNS.items():
        column = actual[name]
        assert isinstance(column["type"], expectedType), (
            f"{name} 类型应为 {expectedType.__name__}，实际 {type(column['type']).__name__}"
        )
        if length is not None:
            assert column["type"].length == length, f"{name} 长度应为 {length}"
        assert column["nullable"] is nullable, f"{name} 可空性不一致"
        if isinstance(column["type"], sa.DateTime):
            assert column["type"].timezone is True, f"{name} 必须带时区"


@pytest.mark.integration
async def test_fks_and_check_constraints_match_design(
    client: Any, factory: Any
) -> None:
    """FK（RESTRICT 挂 catalog/version）与四个 CHECK 均存在。"""

    async with factory() as session:
        connection = await session.connection()
        foreignKeys = await connection.run_sync(
            lambda syncConn: sa.inspect(syncConn).get_foreign_keys(_TABLE)
        )
        checkNames = await connection.run_sync(
            lambda syncConn: [
                constraint["name"]
                for constraint in sa.inspect(syncConn).get_check_constraints(_TABLE)
            ]
        )
        indexRows = (
            await session.execute(
                sa.text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = :table"
                ),
                {"table": _TABLE},
            )
        ).all()

    actualFks = {
        fk["name"]: (
            fk["referred_table"],
            (fk.get("options") or {}).get("ondelete", ""),
        )
        for fk in foreignKeys
    }
    assert actualFks == _EXPECTED_FKS, "FK 名称/目标/ondelete 与设计不一致"
    assert set(checkNames) == _EXPECTED_CHECKS, "CHECK 约束集合与设计不一致"

    indexDefs = {name: definition for name, definition in indexRows}
    scopeDef = indexDefs.get(_IDEMPOTENT_INDEX, "")
    assert scopeDef, f"幂等唯一索引 {_IDEMPOTENT_INDEX} 缺失"
    assert "UNIQUE" in scopeDef.upper(), "幂等索引必须是 UNIQUE"
    assert "COALESCE" in scopeDef.upper(), (
        "幂等索引必须用 COALESCE(clause_no, '')——否则 clause_no 为 NULL 时去重失效"
    )


@pytest.mark.integration
async def test_column_comments_match_orm(client: Any, factory: Any) -> None:
    """库里的列注释与 ORM 声明逐字一致（alembic check 不比注释文本）。"""

    async with factory() as session:
        connection = await session.connection()
        columns = await connection.run_sync(
            lambda syncConn: sa.inspect(syncConn).get_columns(_TABLE)
        )

    actual = {column["name"]: column.get("comment") for column in columns}
    ormComments = {
        column.name: column.comment
        for column in ContractClauseCandidate.__table__.columns
        if column.comment
    }
    assert ormComments, "ORM 至少应为状态/证据/四眼等关键列声明注释"
    for name, comment in ormComments.items():
        assert actual.get(name) == comment, f"{name} 的库注释与 ORM 不一致"


# ---------------------------------------------------------------- 约束负例


@pytest.mark.integration
async def test_unknown_status_rejected(client: Any, factory: Any) -> None:
    """五态之外的状态 ⇒ 库层 CHECK 拒绝。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-STATUS")

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, status="BOGUS")
    )


@pytest.mark.integration
async def test_all_five_states_accepted(client: Any, factory: Any) -> None:
    """五个合法状态均可落库（逐条插不同 clause_no 避免幂等键相撞）。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-STATES")
    states = ("CANDIDATE", "NEEDS_EVIDENCE", "ACCEPTED", "REJECTED", "MERGED")

    for index, state in enumerate(states):
        await _insert(
            factory,
            _candidate(
                catalogId,
                versionId,
                clauseNo=f"1.{index}",
                contentHash=f"{index:x}" * 64,
                status=state,
            ),
        )

    assert await _countByCatalog(factory, catalogId) == len(states)


@pytest.mark.integration
async def test_empty_evidence_rejected(client: Any, factory: Any) -> None:
    """证据空数组 ⇒ 拒绝（不可复核的结论不得落库）。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-EVID")

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, evidence_refs=[])
    )


@pytest.mark.integration
async def test_null_evidence_rejected(client: Any, factory: Any) -> None:
    """证据 NULL ⇒ 拒绝（NOT NULL）。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-EVIDNULL")

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, evidence_refs=None)
    )


@pytest.mark.integration
@pytest.mark.parametrize("confidence", [-0.5, 1.5])
async def test_confidence_out_of_range_rejected(
    client: Any, factory: Any, confidence: float
) -> None:
    """置信度越界 [0, 1] ⇒ 拒绝。"""
    catalogId, versionId = await _seedDocument(
        factory, documentId=f"DOC-0192-CONF-{confidence}"
    )

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, confidence=confidence)
    )


@pytest.mark.integration
async def test_block_ids_non_array_rejected(client: Any, factory: Any) -> None:
    """block_ids 不是 JSON 数组 ⇒ 拒绝（锚点契约）。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-BLOCKS")

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, block_ids={"block": 11})
    )


# ---------------------------------------------------------------- 幂等键


@pytest.mark.integration
async def test_idempotent_key_rejects_duplicate(client: Any, factory: Any) -> None:
    """同 version + clause_no + content_hash 二次插入 ⇒ 冲突。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-DUP")
    await _insert(factory, _candidate(catalogId, versionId))

    await _expectIntegrityError(factory, _candidate(catalogId, versionId))

    assert await _countByCatalog(factory, catalogId) == 1


@pytest.mark.integration
async def test_idempotent_key_with_null_clause_no_rejects_duplicate(
    client: Any, factory: Any
) -> None:
    """``clause_no`` 为 NULL 时二次插入也冲突。

    PG 的 UNIQUE 把 NULL 当互不相等 ⇒ 若用普通唯一约束，重抽取会无限重复
    落行。表达式唯一索引 ``COALESCE(clause_no, '')`` 是本用例钉住的红线。
    """
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-DUP-NULL")
    await _insert(factory, _candidate(catalogId, versionId, clauseNo=None))

    await _expectIntegrityError(
        factory, _candidate(catalogId, versionId, clauseNo=None)
    )

    assert await _countByCatalog(factory, catalogId) == 1


@pytest.mark.integration
async def test_same_clause_new_content_hash_allowed(client: Any, factory: Any) -> None:
    """同版本同条款但内容不同 ⇒ 允许并存（幂等键含 content_hash）。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-DIFF")
    await _insert(factory, _candidate(catalogId, versionId, contentHash=_HASH_A))
    await _insert(
        factory,
        _candidate(
            catalogId,
            versionId,
            contentHash=_HASH_B,
            content="修订后的付款条款：60 日内支付。",
        ),
    )

    assert await _countByCatalog(factory, catalogId) == 2


# ---------------------------------------------------------------- round-trip


@pytest.mark.integration
async def test_round_trip_preserves_all_fields(client: Any, factory: Any) -> None:
    """插入 → 用 ORM 读回：每个字段值一致。"""
    catalogId, versionId = await _seedDocument(factory, documentId="DOC-0192-RT")
    reviewedTime = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    candidate = _candidate(
        catalogId,
        versionId,
        clauseNo="7.3",
        block_ids=[21, 22, 23],
        evidence_refs=[{"versionId": versionId, "blockId": 21}],
        extracted_by="extractor-1",
        reviewed_by="reviewer-2",
        reviewed_time=reviewedTime,
    )
    await _insert(factory, candidate)

    async with factory() as session:
        stored = (
            await session.execute(
                select(ContractClauseCandidate).where(
                    ContractClauseCandidate.catalog_id == catalogId
                )
            )
        ).scalar_one()

    assert stored.catalog_id == catalogId
    assert stored.version_id == versionId
    assert stored.status == "CANDIDATE", "默认状态应为 CANDIDATE"
    assert stored.clause_no == "7.3"
    assert stored.clause_type == "obligation"
    assert stored.title == "付款条款"
    assert stored.content == "甲方应于验收后 30 日内支付合同价款。"
    assert stored.amount == "100000.00"
    assert stored.effective_date == "2026-01-01"
    assert stored.counterparty == "100001"
    assert stored.page_number == 3
    assert stored.block_ids == [21, 22, 23]
    assert stored.confidence == pytest.approx(0.875)
    assert stored.llm_model == "test-llm"
    assert stored.evidence_refs == [{"versionId": versionId, "blockId": 21}]
    assert stored.extracted_by == "extractor-1"
    assert stored.reviewed_by == "reviewer-2"
    assert stored.reviewed_time == reviewedTime
    assert stored.content_hash == _HASH_A


# ---------------------------------------------------------------- 删除级联


@pytest.mark.integration
async def test_delete_document_clears_candidates(client: Any, factory: Any) -> None:
    """删文档 ⇒ 其候选行 0（候选 RESTRICT FK 挂 version ⇒ 级联序必须含它）。"""
    documentId = "DOC-0192-DEL"
    catalogId, versionId = await _seedDocument(factory, documentId=documentId)
    await _insert(factory, _candidate(catalogId, versionId))
    assert await _countByCatalog(factory, catalogId) == 1

    response = await client.delete(f"/api/v1/documents/{catalogId}")
    assert response.status_code == 204, response.text

    assert await _countByCatalog(factory, catalogId) == 0
    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert await session.get(DocumentVersion, versionId) is None


@pytest.mark.integration
async def test_delete_document_does_not_touch_other_candidates(
    client: Any, factory: Any
) -> None:
    """**不误删他人**：另一文档的候选行不受影响。"""
    keptCatalogId, keptVersionId = await _seedDocument(
        factory, documentId="DOC-0192-KEEP"
    )
    deletedCatalogId, deletedVersionId = await _seedDocument(
        factory, documentId="DOC-0192-TARGET"
    )
    await _insert(factory, _candidate(keptCatalogId, keptVersionId))
    await _insert(factory, _candidate(deletedCatalogId, deletedVersionId))

    response = await client.delete(f"/api/v1/documents/{deletedCatalogId}")
    assert response.status_code == 204, response.text

    assert await _countByCatalog(factory, keptCatalogId) == 1, (
        "他人文档的候选不得被误删"
    )
    assert await _countByCatalog(factory, deletedCatalogId) == 0
