"""合同/条款本体种子（批 4a T2）—— 真实 PostgreSQL + 真实测试 Neo4j。

种子是**纯数据**：Contract/Clause 两个本体类 + Clause 的 8 个属性。
- PG 写入走 ``OntologyService``（含 audit / id_mapping），不直写 PG；
- Neo4j 走既有 ``OntologyService.syncMissingGraph`` 对账路径（不自造写路径）。

断言口径：
1. 幂等：同一份种子跑两次，第二次 created 全 0、skipped 全量；
2. Clause 必需属性齐全（逐字对照 brief 的 8 个属性名）；
3. 人为删掉图节点后再跑种子 ⇒ 节点与 HAS_PROPERTY 边被重新补齐
   （createClass/createProperty 本次是 skip，只有 syncMissingGraph 能补图）。
"""

from __future__ import annotations

import importlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import OntologyClass, OntologyProperty
from app.infrastructure import database as dbModule

SEED_MODULE_NAME = "scripts.seed_contract_ontology"

EXPECTED_CLASS_NAMES = frozenset({"Contract", "Clause"})
EXPECTED_CLAUSE_PROPERTIES = frozenset(
    {
        "clause_no",
        "clause_type",
        "title",
        "content",
        "amount",
        "effective_date",
        "counterparty",
        "page_number",
    }
)


def _loadSeedModule() -> Any:
    """运行时导入：模块缺失时是**测试失败**，而非收集期 ERROR。"""
    return importlib.import_module(SEED_MODULE_NAME)


def _prefixed(propertyName: str) -> str:
    return f"Clause.{propertyName}"


async def _classRows(session: AsyncSession) -> list[tuple[int, str]]:
    result = await session.execute(
        select(OntologyClass.id, OntologyClass.class_name).where(
            OntologyClass.class_name.in_(EXPECTED_CLASS_NAMES)
        )
    )
    return [(int(rowId), str(rowName)) for rowId, rowName in result.all()]


async def _propertyNames(session: AsyncSession, classId: int) -> set[str]:
    result = await session.execute(
        select(OntologyProperty.property_name).where(OntologyProperty.class_id == classId)
    )
    return set(result.scalars().all())


async def test_seed_is_idempotent_and_clause_properties_complete(client, dbSession, neo4jCleanDriver) -> None:
    module = _loadSeedModule()
    factory = dbModule.getSessionFactory()

    first = await module.seedContractOntology(factory)
    assert set(first["classesCreated"]) == EXPECTED_CLASS_NAMES
    assert first["classesSkipped"] == []
    assert set(first["propertiesCreated"]) == {_prefixed(name) for name in EXPECTED_CLAUSE_PROPERTIES}
    assert first["propertiesSkipped"] == []

    second = await module.seedContractOntology(factory)
    assert second["classesCreated"] == []
    assert set(second["classesSkipped"]) == EXPECTED_CLASS_NAMES
    assert second["propertiesCreated"] == []
    assert set(second["propertiesSkipped"]) == {_prefixed(name) for name in EXPECTED_CLAUSE_PROPERTIES}
    assert second["graphSync"]["failedCount"] == 0

    rows = await _classRows(dbSession)
    assert len(rows) == len(EXPECTED_CLASS_NAMES)  # 无重复行
    clauseId = next(rowId for rowId, name in rows if name == "Clause")
    assert await _propertyNames(dbSession, clauseId) == EXPECTED_CLAUSE_PROPERTIES


async def test_graph_sync_restores_contract_and_clause_nodes(client, neo4jCleanDriver) -> None:
    module = _loadSeedModule()
    factory = dbModule.getSessionFactory()
    await module.seedContractOntology(factory)

    # 人为制造图缺口：删掉本次种子对应的 Class/Property 节点。
    with neo4jCleanDriver.session() as graphSession:
        graphSession.run(
            "MATCH (n:Class) WHERE n.name IN $names DETACH DELETE n",
            names=sorted(EXPECTED_CLASS_NAMES),
        )
        graphSession.run(
            "MATCH (n:Property) WHERE n.name IN $names DETACH DELETE n",
            names=sorted(EXPECTED_CLAUSE_PROPERTIES),
        )
        remaining = graphSession.run(
            "MATCH (c:Class) WHERE c.name IN $names RETURN count(c) AS total",
            names=sorted(EXPECTED_CLASS_NAMES),
        ).single()["total"]
        assert remaining == 0

    # 第二次跑：PG 侧全部 skip（不触发 create→入图），图只能由 syncMissingGraph 补齐。
    summary = await module.seedContractOntology(factory)
    assert summary["classesCreated"] == []
    assert summary["propertiesCreated"] == []
    assert summary["graphSync"]["failedCount"] == 0

    with neo4jCleanDriver.session() as graphSession:
        classNames = {
            record["name"]
            for record in graphSession.run(
                "MATCH (c:Class) WHERE c.name IN $names RETURN c.name AS name",
                names=sorted(EXPECTED_CLASS_NAMES),
            )
        }
        assert classNames == EXPECTED_CLASS_NAMES

        linkedProperties = graphSession.run(
            "MATCH (:Class {name: 'Clause'})-[:HAS_PROPERTY]->(p:Property) RETURN count(p) AS total"
        ).single()["total"]
        assert linkedProperties == len(EXPECTED_CLAUSE_PROPERTIES)
