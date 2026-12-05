"""合同/条款本体种子（批 4a 图谱试点 T2）—— **纯数据**，可重复执行。

做什么
------
在 ``ontology_class`` / ``ontology_property`` 里种下图谱试点要用的两个本体类：

- ``Contract``：文档合同（类定义；合同节点属性来自文档目录，不在此重复建模）
- ``Clause``：合同条款；必需属性逐字对应抽取候选表字段
  （clause_no / clause_type / title / content / amount / effective_date /
  counterparty / page_number）

两个类都**不设 source_table**：它们的事实来自文档抽取而非业务库表，
``nl2sql_schema`` 只渲染有 source_table 的类 ⇒ 不会被误当作 NL2SQL 表。

为什么走 OntologyService（不直写 PG）
------------------------------------
仓内本体导入先例 ``scripts/import_ontology.py`` 明确：类/属性写入走
``OntologyService.createClass`` / ``createProperty`` 完整链路（audit + id_mapping
+ Neo4j best-effort 入图），**不直写 PG**。本脚本照抄该形态。

幂等语义
--------
- 类：按 ``class_name`` 查存在性；活类存在即 skip（同名墓碑则显式报错，
  不静默建重名行——``createClass`` 对墓碑名本就拒绝）；
- 属性：按 ``(class_id, property_name)`` 查存在性，存在即 skip；
- 批量 upsert 一律传 ``sync_embedding=False``：逐条后台向量同步会抢 Milvus
  集合级 flush 令牌（2026-11-17 生产事故），种子不应制造 N 个并发 flush。

Neo4j 同步
----------
复用既有写路径 ``OntologyService.syncMissingGraph``（与
``POST /ontology/graph/sync-missing`` 同一实现）：以 PG 为真源补齐缺失节点/边，
幂等 MERGE，不自造图写入路径。

用法::

    cd backend
    uv run python -m scripts.seed_contract_ontology
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ObjectType
from app.domain.models import OntologyClass, OntologyProperty
from app.domain.schemas import OntologyClassCreate, OntologyPropertyCreate
from app.infrastructure.database import getSessionFactory
from app.services.ontology_service import OntologyService

logger = logging.getLogger(__name__)

#: 种子操作的审计 actor（与 import_ontology 的 "ontology-migrate" 同形）。
SEED_ACTOR = "contract-ontology-seed"

CONTRACT_CLASS_NAME = "Contract"
CLAUSE_CLASS_NAME = "Clause"


@dataclass(frozen=True)
class ClassSeed:
    class_name: str
    class_alias: str
    description: str
    object_type: ObjectType


@dataclass(frozen=True)
class PropertySeed:
    property_name: str
    property_alias: str
    data_type: str
    description: str


CLASS_SEEDS: tuple[ClassSeed, ...] = (
    ClassSeed(
        class_name=CONTRACT_CLASS_NAME,
        class_alias="合同",
        description="文档形式的合同（供应商—企业签署）；合同事实来自文档目录与抽取链。",
        object_type=ObjectType.TRANSACTION,
    ),
    ClassSeed(
        class_name=CLAUSE_CLASS_NAME,
        class_alias="合同条款",
        description="合同条款片段；带版本/页/块锚点，供图谱事实追溯到原文。",
        object_type=ObjectType.TRANSACTION,
    ),
)

# brief 的属性集逐字对应 contract_clause_candidate 的抽取字段 ⇒ 全部挂在 Clause。
CLAUSE_PROPERTY_SEEDS: tuple[PropertySeed, ...] = (
    PropertySeed("clause_no", "条款号", "STRING", "条款编号（如 5.2）"),
    PropertySeed(
        "clause_type",
        "条款类型",
        "STRING",
        "条款类型（obligation/penalty/payment/date/other）",
    ),
    PropertySeed("title", "条款标题", "STRING", "条款标题"),
    PropertySeed("content", "条款正文", "STRING", "条款正文（抽取原文）"),
    PropertySeed("amount", "金额", "STRING", "条款涉及金额（抽取原文）"),
    PropertySeed("effective_date", "生效日期", "STRING", "条款生效/约定日期（抽取原文）"),
    PropertySeed(
        "counterparty",
        "相对方",
        "STRING",
        "条款相对方/供应商（抽取原文，与业务实体 key 对照）",
    ),
    PropertySeed("page_number", "页码", "INT", "条款所在页码（引用锚点）"),
)


async def _findClassRow(session: AsyncSession, className: str) -> Any:
    """按 class_name 取占用行（活类优先；只取判重所需列）。"""
    result = await session.execute(
        select(
            OntologyClass.id,
            OntologyClass.valid_to,
            OntologyClass.source_table,
            OntologyClass.object_type,
        )
        .where(OntologyClass.class_name == className)
        .order_by(
            OntologyClass.valid_to.asc().nullsfirst(),
            OntologyClass.version.desc(),
            OntologyClass.id.asc(),
        )
    )
    return result.first()


async def _ensureClass(session: AsyncSession, service: OntologyService, seed: ClassSeed) -> tuple[int, str]:
    """确保类存在；返回 (class_id, "created" | "skipped")。"""
    row = await _findClassRow(session, seed.class_name)
    if row is None:
        entity = await service.createClass(
            session,
            OntologyClassCreate(
                class_name=seed.class_name,
                class_alias=seed.class_alias,
                description=seed.description,
                object_type=seed.object_type,
            ),
            actor=SEED_ACTOR,
            sync_embedding=False,
        )
        return int(entity.id), "created"
    if row.valid_to is not None:
        raise RuntimeError(
            f"本体类 {seed.class_name!r} 已存在但处于软删除（墓碑）状态 "
            f"(id={row.id})；种子拒绝在墓碑上补属性，请先恢复或改名该行后重跑。"
        )
    if row.source_table is not None or row.object_type != seed.object_type.value:
        logger.warning(
            "本体类 %s 已存在但定义与种子不一致（source_table=%r, object_type=%r；"
            "种子期望 source_table=None, object_type=%r）；按幂等语义保留现状。",
            seed.class_name,
            row.source_table,
            row.object_type,
            seed.object_type.value,
        )
    return int(row.id), "skipped"


async def _ensureProperty(
    session: AsyncSession,
    service: OntologyService,
    classId: int,
    seed: PropertySeed,
) -> str:
    """确保属性存在；返回 "created" | "skipped"。幂等维度 = (class_id, property_name)。"""
    existing = (
        await session.execute(
            select(
                OntologyProperty.data_type,
                OntologyProperty.property_alias,
                OntologyProperty.description,
            ).where(
                OntologyProperty.class_id == classId,
                OntologyProperty.property_name == seed.property_name,
            )
        )
    ).first()
    if existing is not None:
        drift = [
            fieldName
            for fieldName, current, expected in (
                ("data_type", existing.data_type, seed.data_type),
                ("property_alias", existing.property_alias, seed.property_alias),
                ("description", existing.description, seed.description),
            )
            if current != expected
        ]
        if drift:
            logger.warning(
                "属性 %s.%s 已存在但定义与种子不一致（%s）；按幂等语义保留现状。",
                CLAUSE_CLASS_NAME,
                seed.property_name,
                ", ".join(drift),
            )
        return "skipped"
    await service.createProperty(
        session,
        OntologyPropertyCreate(
            class_id=classId,
            property_name=seed.property_name,
            property_alias=seed.property_alias,
            data_type=seed.data_type,
            description=seed.description,
        ),
        actor=SEED_ACTOR,
        sync_embedding=False,
    )
    return "created"


async def _verifySeed(session: AsyncSession) -> None:
    """事后计数校验：预期类全部在库、Clause 必需属性全部在库，缺一即炸。

    用 RuntimeError 而非 assert（``python -O`` 会跳过 assert，种子缺失将静默过关）。
    """
    classNames = set(
        (
            await session.execute(
                select(OntologyClass.class_name).where(
                    OntologyClass.class_name.in_(tuple(seed.class_name for seed in CLASS_SEEDS)),
                    OntologyClass.valid_to.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    missingClasses = [seed.class_name for seed in CLASS_SEEDS if seed.class_name not in classNames]
    if missingClasses:
        raise RuntimeError(f"合同/条款本体种子缺失类：{missingClasses}")

    clauseId = (
        (
            await session.execute(
                select(OntologyClass.id).where(
                    OntologyClass.class_name == CLAUSE_CLASS_NAME,
                    OntologyClass.valid_to.is_(None),
                )
            )
        )
        .scalars()
        .first()
    )
    if clauseId is None:
        raise RuntimeError("合同/条款本体种子：Clause 类未落库")

    propertyNames = set(
        (
            await session.execute(
                select(OntologyProperty.property_name).where(OntologyProperty.class_id == int(clauseId))
            )
        )
        .scalars()
        .all()
    )
    missingProperties = [
        seed.property_name for seed in CLAUSE_PROPERTY_SEEDS if seed.property_name not in propertyNames
    ]
    if missingProperties:
        raise RuntimeError(f"Clause 类缺失必需属性：{missingProperties}")


async def seedContractOntology(session_factory: Any) -> dict[str, Any]:
    """幂等种下 Contract/Clause 类与属性，并用既有 service 对账 Neo4j。

    Args:
        session_factory: 无参可调用对象，返回 AsyncSession 上下文管理器
            （生产用 ``getSessionFactory()``；测试可注入测试库工厂）。

    Returns:
        本次运行摘要：created/skipped 清单 + ``graphSync``（syncMissingGraph 返回值）。
    """
    service = OntologyService()
    classesCreated: list[str] = []
    classesSkipped: list[str] = []
    propertiesCreated: list[str] = []
    propertiesSkipped: list[str] = []

    async with session_factory() as session:
        classIds: dict[str, int] = {}
        for seed in CLASS_SEEDS:
            classId, outcome = await _ensureClass(session, service, seed)
            classIds[seed.class_name] = classId
            if outcome == "created":
                classesCreated.append(seed.class_name)
            else:
                classesSkipped.append(seed.class_name)

        clauseId = classIds[CLAUSE_CLASS_NAME]
        for seed in CLAUSE_PROPERTY_SEEDS:
            outcome = await _ensureProperty(session, service, clauseId, seed)
            key = f"{CLAUSE_CLASS_NAME}.{seed.property_name}"
            if outcome == "created":
                propertiesCreated.append(key)
            else:
                propertiesSkipped.append(key)

        await _verifySeed(session)
        graphSync = await service.syncMissingGraph(session)

    if graphSync.get("failedCount"):
        logger.warning(
            "本体入图对账存在 %d 项失败：%s",
            graphSync["failedCount"],
            graphSync.get("failures"),
        )

    return {
        "classesCreated": classesCreated,
        "classesSkipped": classesSkipped,
        "propertiesCreated": propertiesCreated,
        "propertiesSkipped": propertiesSkipped,
        "graphSync": graphSync,
    }


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    summary = await seedContractOntology(getSessionFactory())
    print(
        "合同/条款本体种子完成："
        f"classes created={len(summary['classesCreated'])} "
        f"skipped={len(summary['classesSkipped'])}；"
        f"properties created={len(summary['propertiesCreated'])} "
        f"skipped={len(summary['propertiesSkipped'])}；"
        f"graph failed={summary['graphSync']['failedCount']}"
    )
    print(
        "按批量导入惯例，本种子未逐条同步 Milvus 向量；"
        "如需本体参与向量召回：python -m scripts.backfill_milvus_embeddings --cleanup"
    )


if __name__ == "__main__":
    asyncio.run(main())
