"""三表 entity_type FK 约束：非法值 → DB 拒绝；合法值 → 写入成功。"""
import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.tests import _pg_support


@pytest.mark.asyncio
async def test_entity_mapping_invalid_entity_type_rejected_by_fk(
    client: AsyncClient,
) -> None:
    resp = await client.post(
        "/api/v1/entity-mappings",
        json={
            "entityType": "INVALID_TYPE",
            "enterpriseKey": 1,
            "enterpriseCode": "X",
            "sourceSystem": "ERP",
            "sourceKey": "K1",
            "sourceCode": "C1",
        },
    )
    assert resp.status_code == 422  # Pydantic 字面量拒绝（FK 是双层守卫）


@pytest.mark.asyncio
async def test_feature_definition_invalid_entity_type_rejected(
    client: AsyncClient,
) -> None:
    """Service 层字面量校验 → 422."""
    resp = await client.post(
        "/api/v1/features",
        json={
            "featureName": "TEST",
            "entityType": "INVALID",
            "calculationLogic": "SELECT 1",
            "datasourceId": 1,
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_document_entity_relation_invalid_entity_type_rejected(
    client: AsyncClient,
) -> None:
    resp = await client.post(
        "/api/v1/documents/relations",
        json={
            "documentId": "DOC1",
            "entityType": "INVALID",
            "entityKey": "Q630",
            "relationType": "CONTRACT",
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_db_fk_constraint_exists() -> None:
    """**两表** entity_type 上有 FK 指向 business_object.code。

    ⚠️ `document_entity_relation` 已按 **0164** 有意移除外键：一份制度/合同往往关联的是
    本体类/指标/属性（`ONTOLOGY_*`），而不是某个业务对象实例 ⇒ 单一 FK 指向
    `business_object(code)` 会把这些合法值全挡掉。它的合法性改由应用层白名单校验，
    并发重复由部分唯一索引 `uq_doc_rel_unbounded`（无期限语义）与写入口区间校验兜底（0226 起 `uq_doc_rel_document_entity` 已降级为普通索引，见下一个用例）。
    """
    engine = await _pg_support._newEngine()
    # 断言失败也要 dispose（否则连接池挂到测试结束，掩盖真正的断言错误）
    try:
        async with engine.connect() as conn:
            for table in ("entity_mapping", "feature_definition"):
                row = (
                    await conn.execute(
                        text(
                            f"""
                            SELECT pg_get_constraintdef(oid)
                            FROM pg_constraint
                            WHERE conrelid = '{table}'::regclass
                              AND contype = 'f'
                              AND pg_get_constraintdef(oid) LIKE '%business_object%'
                        """
                        )
                    )
                ).first()
                assert row is not None, f"{table} 缺少 FK 到 business_object"
            dropped = (
                await conn.execute(
                    text(
                        """
                        SELECT 1
                        FROM pg_constraint
                        WHERE conrelid = 'document_entity_relation'::regclass
                          AND contype = 'f'
                          AND pg_get_constraintdef(oid) LIKE '%business_object%'
                        """
                    )
                )
            ).first()
            assert dropped is None, (
                "document_entity_relation 不应再有到 business_object 的 FK（0164 已移除）"
            )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_document_relation_dedupe_unique_index_exists() -> None:
    """文档关联去重守卫（0164 → **0226 V1.5 INT-02** 放宽后的新不变量）。

    - 旧全键唯一索引 `uq_doc_rel_document_entity` **已降级**为普通索引
      `ix_doc_rel_document_entity`：同一 (文档, 实体, 关系类型) 允许并存
      **多个不重叠的有效期区间**（0225 加了窗口列，0226 放开索引）；
    - 存量不变量改由**部分唯一索引** `uq_doc_rel_unbounded` 保住：
      每个键**至多一条无期限关联**（`valid_from IS NULL AND valid_to IS NULL`）；
    - 区间冲突拒绝由写入口负责（应用层 + advisory lock，`relation_validity.py`）。
    """

    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        """
                        SELECT indexname, indexdef
                        FROM pg_indexes
                        WHERE tablename = 'document_entity_relation'
                          AND indexname IN (
                              'uq_doc_rel_document_entity',
                              'ix_doc_rel_document_entity',
                              'uq_doc_rel_unbounded'
                          )
                        """
                    )
                )
            ).all()
            byName = {r[0]: r[1] for r in rows}

            assert "uq_doc_rel_document_entity" not in byName, (
                "旧全键唯一索引 uq_doc_rel_document_entity 应已由 0226 降级（否则多区间存不下）"
            )
            assert "ix_doc_rel_document_entity" in byName, (
                "缺少普通索引 ix_doc_rel_document_entity"
            )
            assert "UNIQUE" not in byName["ix_doc_rel_document_entity"].upper()

            assert "uq_doc_rel_unbounded" in byName, (
                "缺少部分唯一索引 uq_doc_rel_unbounded"
            )
            unbounded = byName["uq_doc_rel_unbounded"].upper()
            assert "UNIQUE" in unbounded
            assert "WHERE" in unbounded
            assert "VALID_FROM IS NULL" in unbounded
            assert "VALID_TO IS NULL" in unbounded
    finally:
        await engine.dispose()
