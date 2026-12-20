"""采购本体绑定种子（2026-11-25，P5 到货跟踪）。

背景
----
`DIM_FACILITY`（基地字典）本体类**已存在**（117 属性，含 `FCY_0` / `FCYNAM_0`），
但 `procurement_source_binding` 里没有它的行 ⇒ 运行时解析器解析不到物理表
⇒ 待到货的 `siteKeys` 过滤拿不到基地名。

本脚本补这条绑定，是 P5 **唯一新增的本体资产**。

写路径走 **service 层**（`ProcurementBindingService`）而不是裸 INSERT
------------------------------------------------------------------
1. **版本冻结点**：service 强制「候选 → 确认」的顺序（先确认全部属性绑定，
   再确认源绑定）⇒ 生效视图不会出现「父已确认、子还是候选」的空壳映射；
   裸 INSERT 直接落 `is_candidate=false` 会绕过这条纪律。
2. **留痕**：每次写入都落 `audit_log`（治理动作必须可反查）。
3. **闸门**：属性必须属于本源绑定的类、复合键序号从 1 起连续 ⇒ service 有闸门。

⚠️ **列映射只能来自属性绑定**：`ontology_binding_resolver` 的物理列名**只**认
`procurement_property_binding.source_column`（本体表里的 `source_column` 是历史遗留列）
⇒ 只补源绑定行的话，解析器能拿到表名但**拿不到任何列** ⇒ `requiredProperties`
（`FCY_0` / `FCYNAM_0`）必然 fail-closed ⇒ 本脚本**同时**补属性绑定。

物理表名 / 物理列名**不写死在脚本里**：表名取自本体模型
（`ontology_class.source_table`），列名取自 `ontology_property.source_column`
（两者都是本体发现的结果）⇒ 脚本里只有一份真相，漂移时响亮失败。

幂等：按 (class_id, datasource_id, schema_name, source_table, binding_role)
预查生效行；已存在且已确认 ⇒ 不覆盖既有确认信息，直接返回 0。
若上次运行中断留下**候选**行 ⇒ 复用该行续跑（补属性 → 确认属性 → 确认源绑定）。

⚠️ **已确认的绑定不会补属性**（重跑不追平本体）：service 把「已确认源绑定」的
子集合视为**冻结**（`createPropertyBinding` 对已确认父行直接拒绝）⇒ 若 `DIM_FACILITY`
后续新增了属性，重跑本脚本**不会**把它们补进来，必须先失效旧绑定 / 建新版本
（业务裁决后另行发布）。因此返回 0 只表示「源绑定已确认生效」，
**不**表示「属性集合与本体一致」。

用法（backend/ 下）：
    python -m scripts.seed_procurement_bindings
"""

from __future__ import annotations

import asyncio
from typing import TypedDict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import getSettings
from app.domain.models import DataSource, OntologyClass, OntologyProperty
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.schemas.procurement_binding import (
    PropertyBindingCreate,
    SourceBindingCreate,
)
from app.services.procurement_binding_service import ProcurementBindingService
from app.services.procurement_query_utils import (
    ORG_PROPERTY_CANDIDATES,
    STATUS_PROPERTY_CANDIDATES,
)
from app.services.procurement_unit_capability import UNIT_PROPERTY_CANDIDATES


class FacilityBindingSpec(TypedDict):
    """源绑定规格的键契约（`TypedDict` ⇒ 键名笔误在静态检查期就暴露）。

    **每个键都必须驱动行为**：`className` / `datasourceId` / `schemaName` /
    `sourceTable` / `bindingRole` 进绑定的唯一键与取值；`confirmedBy` 是审计 actor
    （调用点直接读本字典，**不设**第二份 actor 字面量 ⇒ 改规格即改留痕）；
    `isCandidate` 是**期望终态**（`False` = 已确认生效），由 `_assertTerminalState`
    拿实际落库行与之比对 ⇒ 流程没走到预期终态时响亮失败（不是死字段）。
    """

    className: str
    datasourceId: int
    schemaName: str
    sourceTable: str
    bindingRole: str
    isCandidate: bool
    confirmedBy: str


#: `DIM_FACILITY` 的源绑定规格（THBI 硬规则：数据源 id=1 + schema THBI + BASE 角色）。
FACILITY_BINDING: FacilityBindingSpec = {
    "className": "DIM_FACILITY",
    "datasourceId": 1,
    "schemaName": "THBI",
    "sourceTable": "DIM_FACILITY",
    "bindingRole": "BASE",
    "isCandidate": False,
    "confirmedBy": "m1-b-confirm",
}

#: `DWD_PURCHASE_ORDER_DTL`（订单行宽表）的源绑定规格。
#:
#: **为什么它也需要种**（2026-11-26 生产实测）：到货跟踪与迁本体后的待到货都经
#: `ontology_binding_resolver` 读这两个 DWD 类，且解析器 fail-closed（无生效绑定
#: ⇒ 抛 `BindingResolutionError`，绝不回退默认源）。此前假定「这两个类早就有绑定」
#: —— 生产实测绑定表**总共只有 1 行**（DIM_FACILITY），两个 DWD 类从未录入 ⇒
#: 发版后待到货/到货跟踪直接不可用。仓库里也没有别的脚本能补它们
#: （`m1b_confirm_procurement_bindings.py` 是 dev 引导脚本，自带 dev-only 守卫且
#: 会顺带做域发布），故本脚本一并覆盖。
ORDER_BINDING: FacilityBindingSpec = {
    "className": "DWD_PURCHASE_ORDER_DTL",
    "datasourceId": 1,
    "schemaName": "THBI",
    "sourceTable": "DWD_PURCHASE_ORDER_DTL",
    "bindingRole": "BASE",
    "isCandidate": False,
    "confirmedBy": "m1-b-confirm",
}

#: `DWD_GOODS_RECEIPT_DTL`（收货行宽表）的源绑定规格（理由同上）。
RECEIPT_BINDING: FacilityBindingSpec = {
    "className": "DWD_GOODS_RECEIPT_DTL",
    "datasourceId": 1,
    "schemaName": "THBI",
    "sourceTable": "DWD_GOODS_RECEIPT_DTL",
    "bindingRole": "BASE",
    "isCandidate": False,
    "confirmedBy": "m1-b-confirm",
}

#: 采购只读工具依赖的**全部**本体源绑定规格（按依赖顺序，非必需）。
#:
#: 新增一个靠本体取数的工具时，若用到了新类，把它的规格加进这里 ——
#: 这是「换环境还会再踩」的唯一防线。
BINDING_SPECS: tuple[FacilityBindingSpec, ...] = (
    FACILITY_BINDING,
    ORDER_BINDING,
    RECEIPT_BINDING,
)

#: 每个类里**工具实际会读**的属性（= 工具的 `requiredProperties`）。
#:
#: 与 `BINDING_SPECS` 分开维护（规格的 7 键是冻结契约，不塞新键），
#: 但语义上是同一件事的两半：规格说「绑哪个类」，这里说「绑完必须能用」。
#: 种子结束前会拿它做终态校验 —— 缺一个就抛错，避免「补录成功但工具仍 502」。
REQUIRED_PROPERTIES_BY_CLASS: dict[str, tuple[str, ...]] = {
    "DWD_PURCHASE_ORDER_DTL": (
        "PO_NO",
        "PO_LINE_NO",
        "PO_QTY",
        "ORDER_DATE",
        "SUPPLIER_CODE",
        "ITEM_CODE",
        "EXP_RCV_DATE",
    ),
    "DWD_GOODS_RECEIPT_DTL": (
        "PO_NO",
        "PO_LINE_NO",
        "RCV_QTY_STU",
        "ITEM_DESC",
        "RCV_DATE",
    ),
    "DIM_FACILITY": ("FCY_0", "FCYNAM_0"),
}

#: 待到货查询**口径能力**所需属性（每组任选其一即可；全缺 ⇒ fail-fast）。
#:
#: 组织键与行状态键是 C03/C04 修复的硬前提：查询层缺任一即 fail-closed
#: （不猜跨组织同号 / 不猜关闭行）；种子阶段把缺口提前暴露，避免「补录成功
#: 但工具一调即 422」。
REQUIRED_CAPABILITY_GROUPS_BY_CLASS: dict[str, tuple[tuple[str, ...], ...]] = {
    "DWD_PURCHASE_ORDER_DTL": (
        ORG_PROPERTY_CANDIDATES,
        STATUS_PROPERTY_CANDIDATES,
    ),
    "DWD_GOODS_RECEIPT_DTL": (ORG_PROPERTY_CANDIDATES,),
}

#: **必须有单位属性**的类（数量口径类；其余类不涉及数量加总）。
#:
#: 订单行类是唯一直接持有数量的类 ⇒ 它判不出逐行单位时，采购只读工具无法
#: 保证「不同单位不直接加总」。收货行类的单位是**可选**（有则按单位分组连接，
#: 无则按标准单位计），基地字典更与数量无关 ⇒ 不在这张表里。
#:
#: ⚠️ 与上面的**口径能力组**是**两件事**：能力组管「组织 / 状态 / 来源」
#: （C03/C04 修复线 1 的口径），这里管「单位」（缺口修复线 2 的口径）⇒
#: 两边各自 fail-fast，缺失时**各自**报自己的原因码。
UNIT_REQUIRED_CLASSES: tuple[str, ...] = ("DWD_PURCHASE_ORDER_DTL",)


async def _findClassRow(
    session: AsyncSession, spec: FacilityBindingSpec
) -> OntologyClass:
    """取生效中的本体类行（未墓碑 + 版本最高）。

    口径与 `ontology_binding_resolver._loadClassRow` 一致（读路径与写路径必须
    指向**同一行** ⇒ 否则解析器读到的类与绑定的类对不上）。
    """
    rows = (
        await session.execute(
            select(OntologyClass)
            .where(
                OntologyClass.class_name == spec["className"],
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.version.desc())
        )
    ).scalars().all()
    if not rows:
        raise RuntimeError(
            f"本体类不存在或已墓碑：{spec['className']}（先跑 seed_ontology）"
        )
    return rows[0]


def _assertSourceTable(
    classRow: OntologyClass, spec: FacilityBindingSpec
) -> None:
    """本体模型声明的物理表必须与脚本规格一致（不一致 ⇒ 响亮失败，人工裁决）。

    为什么要有这道闸：物理表名有两处可能的真相（本体模型 vs 脚本规格）⇒
    不一致时静默取其一 = 把漂移埋进数据里。
    """
    declared = str(classRow.source_table or "")
    if declared != str(spec["sourceTable"]):
        raise RuntimeError(
            f"本体类 {classRow.class_name} 的 source_table 与绑定规格不一致："
            f"本体={declared!r} 规格={spec['sourceTable']!r}"
        )


async def _assertDatasource(
    session: AsyncSession, spec: FacilityBindingSpec
) -> None:
    """数据源必须存在且启用（否则绑定了也读不出来）。"""
    datasourceId = int(spec["datasourceId"])
    datasource = await session.get(DataSource, datasourceId)
    if datasource is None:
        raise RuntimeError(f"数据源不存在：{datasourceId}")
    if not datasource.is_active:
        raise RuntimeError(f"数据源未启用：{datasourceId}")


async def _findActiveSourceBinding(
    session: AsyncSession,
    classId: int,
    sourceTable: str,
    spec: FacilityBindingSpec,
) -> ProcurementSourceBinding | None:
    """按唯一键（class + ds + schema + table + role）找**生效**源绑定行。"""
    return (
        await session.execute(
            select(ProcurementSourceBinding).where(
                ProcurementSourceBinding.class_id == classId,
                ProcurementSourceBinding.datasource_id == spec["datasourceId"],
                ProcurementSourceBinding.schema_name == spec["schemaName"],
                ProcurementSourceBinding.source_table == sourceTable,
                ProcurementSourceBinding.binding_role == spec["bindingRole"],
                ProcurementSourceBinding.valid_to.is_(None),
            )
        )
    ).scalars().first()


async def _createSourceBinding(
    session: AsyncSession,
    service: ProcurementBindingService,
    classRow: OntologyClass,
    spec: FacilityBindingSpec,
) -> ProcurementSourceBinding:
    """建**候选**源绑定（物理表名取自本体模型，不是脚本常量）。"""
    return await service.createSourceBinding(
        session,
        SourceBindingCreate(
            class_id=classRow.id,
            datasource_id=int(spec["datasourceId"]),
            schema_name=str(spec["schemaName"]),
            source_table=str(classRow.source_table),
            binding_role=str(spec["bindingRole"]),
            filter_expression=None,
            filter_allowlist=[],
        ),
        actor=spec["confirmedBy"],
    )


async def _loadBindableProperties(
    session: AsyncSession, classId: int
) -> list[OntologyProperty]:
    """取本类所有「有物理列」的属性（按属性名排序）。

    物理列名取自 `ontology_property.source_column`（本体模型的发现结果）⇒
    脚本里不出现任何物理列名字面量。
    """
    return list(
        (
            await session.execute(
                select(OntologyProperty)
                .where(
                    OntologyProperty.class_id == classId,
                    OntologyProperty.source_column.is_not(None),
                )
                .order_by(OntologyProperty.property_name)
            )
        ).scalars().all()
    )


async def _propertyCoverage(
    session: AsyncSession, classId: int
) -> tuple[int, int]:
    """返回 `(属性总数, 可绑定属性数)`。

    两者不等 ⇒ 有属性缺物理列（`source_column IS NULL`），**无法绑定**：
    运行时解析器对它 fail-closed（不会静默错列），但种子若只报「新建 N 条」
    就看不出这个缺口 ⇒ 调用方据此打一行覆盖提示。
    """
    total = (
        await session.execute(
            select(func.count())
            .select_from(OntologyProperty)
            .where(OntologyProperty.class_id == classId)
        )
    ).scalar_one()
    bindable = (
        await session.execute(
            select(func.count())
            .select_from(OntologyProperty)
            .where(
                OntologyProperty.class_id == classId,
                OntologyProperty.source_column.is_not(None),
            )
        )
    ).scalar_one()
    return int(total), int(bindable)


def _creationOrder(
    properties: list[OntologyProperty],
    keyOrdinalByPropId: dict[int, int],
    existingPropIds: set[int],
) -> list[OntologyProperty]:
    """排出待建属性的顺序：**键列在前**（按 `key_ordinal` 升序），非键列在后。

    为什么键列必须升序：service 在建行时就校验「序号前缀齐全」
    （`_assertKeyOrdinalFree`）⇒ 先建 `key_ordinal=3` 会当场撞闸。
    非键列不占序号（`key_ordinal=None`，闸门直接放行），排在键列之后即可。
    """
    return sorted(
        (prop for prop in properties if prop.id not in existingPropIds),
        key=lambda prop: (
            keyOrdinalByPropId.get(prop.id) is None,
            keyOrdinalByPropId.get(prop.id) or 0,
            prop.property_name,
        ),
    )


async def _ensurePropertyBindings(
    session: AsyncSession,
    service: ProcurementBindingService,
    sourceBindingId: int,
    classId: int,
    spec: FacilityBindingSpec,
) -> int:
    """补齐属性绑定，返回新建条数。

    主键属性按 `property_name` 序标 `key_ordinal` 1..N（复合键序号必须连续）
    ⇒ 建行顺序由 `_creationOrder` 决定（键列在前、序号升序）。
    """
    properties = await _loadBindableProperties(session, classId)
    keyOrdinalByPropId = {
        prop.id: ordinal + 1
        for ordinal, prop in enumerate(
            [item for item in properties if item.is_primary_key]
        )
    }
    existingPropIds = set(
        (
            await session.execute(
                select(ProcurementPropertyBinding.property_id).where(
                    ProcurementPropertyBinding.source_binding_id == sourceBindingId,
                    ProcurementPropertyBinding.valid_to.is_(None),
                )
            )
        ).scalars().all()
    )
    ordered = _creationOrder(properties, keyOrdinalByPropId, existingPropIds)
    created = 0
    for prop in ordered:
        await service.createPropertyBinding(
            session,
            sourceBindingId,
            PropertyBindingCreate(
                property_id=prop.id,
                source_column=str(prop.source_column),
                key_ordinal=keyOrdinalByPropId.get(prop.id),
                transform_expression=None,
            ),
            actor=spec["confirmedBy"],
        )
        created += 1
    return created


async def _confirmBindings(
    session: AsyncSession,
    service: ProcurementBindingService,
    sourceBindingId: int,
    spec: FacilityBindingSpec,
) -> None:
    """确认全部属性绑定，再确认源绑定（service 强制的顺序，不可颠倒）。"""
    pending = (
        await session.execute(
            select(ProcurementPropertyBinding).where(
                ProcurementPropertyBinding.source_binding_id == sourceBindingId,
                ProcurementPropertyBinding.valid_to.is_(None),
                ProcurementPropertyBinding.is_candidate.is_(True),
            )
        )
    ).scalars().all()
    for binding in pending:
        await service.confirmPropertyBinding(
            session, sourceBindingId, binding.id, actor=spec["confirmedBy"]
        )
    source = await service.getSourceBinding(session, sourceBindingId)
    if source.is_candidate:
        await service.confirmSourceBinding(
            session, sourceBindingId, actor=spec["confirmedBy"]
        )


async def _assertTerminalState(
    session: AsyncSession, sourceBindingId: int, spec: FacilityBindingSpec
) -> None:
    """校验种子结束后的**目标终态**：实际落库行与规格期望一致（已确认、未失效）。

    期望值取自 `FACILITY_BINDING["isCandidate"]`（契约：已确认 = `False`）——
    拿**实际状态**与规格比对，而不是把期望再写一遍字面量 ⇒ 规格字段真正被消费。

    为什么必须校验：解析器只消费 `is_candidate IS FALSE` 且 `valid_to IS NULL` 的行
    ⇒ 若确认链路哪天被短路，「新建 1 条」会写进去但**永远读不到**（静默失效）。
    """
    source = await session.get(
        ProcurementSourceBinding, sourceBindingId, populate_existing=True
    )
    if source is None or source.valid_to is not None:
        raise RuntimeError(
            f"源绑定 id={sourceBindingId} 已失效或不存在"
            f"（valid_to={None if source is None else source.valid_to}）"
        )
    if source.is_candidate != spec["isCandidate"]:
        raise RuntimeError(
            f"源绑定 id={sourceBindingId} 的 is_candidate={source.is_candidate} "
            f"与规格期望 {spec['isCandidate']} 不一致"
        )


async def _assertRequiredPropertiesBound(
    session: AsyncSession,
    classId: int,
    class_name: str,
    spec: FacilityBindingSpec,
) -> None:
    """校验**工具实际要读的属性**都已绑定；缺一个就响亮失败。

    为什么必须 fail-fast（而不是只打一行覆盖率警告）：解析器对
    `requiredProperties` 是 fail-closed 的 —— 缺 `EXP_RCV_DATE` 这类属性时，
    补录看起来"成功"（源绑定已确认、属性建了 29 个），但工具一调就
    `BindingResolutionError`。生产上这种「补完还是不通」比不补更费时间。

    另一条触发路径：本体侧 `ontology_property.source_column` 为空 ⇒ 该属性
    **无法绑定**（不能凭空造物理列名）。此时把缺口原样报出来，让人先补本体。
    """
    required = REQUIRED_PROPERTIES_BY_CLASS.get(class_name)
    if not required:
        return
    bound = set(
        (
            await session.execute(
                select(OntologyProperty.property_name)
                .join(
                    ProcurementPropertyBinding,
                    ProcurementPropertyBinding.property_id == OntologyProperty.id,
                )
                .join(
                    ProcurementSourceBinding,
                    ProcurementSourceBinding.id == ProcurementPropertyBinding.source_binding_id,
                )
                .where(
                    ProcurementSourceBinding.class_id == classId,
                    ProcurementSourceBinding.valid_to.is_(None),
                    ProcurementPropertyBinding.valid_to.is_(None),
                    ProcurementPropertyBinding.is_candidate.is_(False),
                )
            )
        ).scalars().all()
    )
    missing = sorted(set(required) - bound)
    if missing:
        raise RuntimeError(
            f"{class_name}: 工具必需的属性未绑定：{missing}。"
            "常见原因：① 本体属性 source_column 为空（先补本体再补绑定）；"
            "② 属性绑定仍是候选（未确认）。请先修好本体，再重跑本脚本。"
        )
    for candidates in REQUIRED_CAPABILITY_GROUPS_BY_CLASS.get(class_name, ()):
        if not (set(candidates) & bound):
            raise RuntimeError(
                f"{class_name}: 缺少查询口径必需属性（候选之一）：{list(candidates)}。"
                "在补全本体绑定前，待到货查询按 fail-closed 拒绝（不猜组织/关闭状态）。"
            )


async def _assertUnitPropertyBound(
    session: AsyncSession,
    classId: int,
    class_name: str,
) -> None:
    """校验订单行类**绑定了单位属性**（``UNIT_GROUPING`` 缺口修复）。

    为什么必须 fail-fast：「不同单位不直接加总」是采购域硬口径 ⇒ 绑定判不出
    逐行单位时，采购只读工具会 fail-closed（422 ``BINDING_MISSING_UNIT``）。
    若种子在缺单位属性时仍然「成功」，运维会得到「补录成功但工具一调就 422」
    的假象（与本文件既有的必需属性闸门同一类问题）。

    触发路径：本体侧没有单位属性，或该属性 ``source_column`` 为空（无法绑定）。
    """
    if class_name not in UNIT_REQUIRED_CLASSES:
        return
    bound = set(
        (
            await session.execute(
                select(OntologyProperty.property_name)
                .join(
                    ProcurementPropertyBinding,
                    ProcurementPropertyBinding.property_id == OntologyProperty.id,
                )
                .join(
                    ProcurementSourceBinding,
                    ProcurementSourceBinding.id
                    == ProcurementPropertyBinding.source_binding_id,
                )
                .where(
                    ProcurementSourceBinding.class_id == classId,
                    ProcurementSourceBinding.valid_to.is_(None),
                    ProcurementPropertyBinding.valid_to.is_(None),
                    ProcurementPropertyBinding.is_candidate.is_(False),
                    OntologyProperty.property_name.in_(UNIT_PROPERTY_CANDIDATES),
                )
            )
        ).scalars()
    )
    if not bound:
        raise RuntimeError(
            f"{class_name}: 未绑定单位属性（候选属性名 {list(UNIT_PROPERTY_CANDIDATES)}）。"
            "不同单位不直接加总 ⇒ 采购只读工具会 fail-closed（BINDING_MISSING_UNIT）。"
            "请先在本体补一个单位属性并填好 source_column，再重跑本脚本。"
        )


async def _seedOneSpec(
    session: AsyncSession,
    service: ProcurementBindingService,
    spec: FacilityBindingSpec,
) -> int:
    """幂等补一个类的源绑定 + 属性绑定；返回新建的**源绑定**行数（0 = 已存在且已确认）。

    已确认的绑定**不会**补新属性（见模块 docstring 的冻结说明）。
    无论新建还是已存在，结束前都校验「工具必需属性已绑定」（见
    `_assertRequiredPropertiesBound`）—— 否则会出现"补录成功但工具仍 502"。
    """
    classRow = await _findClassRow(session, spec)
    _assertSourceTable(classRow, spec)
    await _assertDatasource(session, spec)
    totalProperties, bindableProperties = await _propertyCoverage(session, classRow.id)
    if bindableProperties != totalProperties:
        print(
            f"seed_procurement_bindings: ⚠️ {classRow.class_name} 属性可绑定 "
            f"{bindableProperties}/{totalProperties}"
            "（其余 source_column IS NULL，无法绑定）"
        )
    sourceTable = str(classRow.source_table)
    existing = await _findActiveSourceBinding(session, classRow.id, sourceTable, spec)
    if existing is not None and not existing.is_candidate:
        # 已确认也要校验必需属性：既有绑定可能缺列（历史上按「本体有列才绑」建的），
        # 那种情况下工具照样 502 —— 必须在补录时暴露，而不是等用户点开场景。
        await _assertRequiredPropertiesBound(
            session, classRow.id, str(spec["className"]), spec
        )
        await _assertUnitPropertyBound(
            session, classRow.id, str(spec["className"])
        )
        return 0
    source = existing or await _createSourceBinding(session, service, classRow, spec)
    await _ensurePropertyBindings(session, service, source.id, classRow.id, spec)
    await _confirmBindings(session, service, source.id, spec)
    await _assertTerminalState(session, source.id, spec)
    await _assertRequiredPropertiesBound(
        session, classRow.id, str(spec["className"]), spec
    )
    await _assertUnitPropertyBound(session, classRow.id, str(spec["className"]))
    return 0 if existing is not None else 1


async def _seedSpecs(
    session_factory: async_sessionmaker[AsyncSession],
    specs: tuple[FacilityBindingSpec, ...],
) -> dict[str, int]:
    """逐个规格跑种子；返回 `{className: 新建源绑定行数}`。

    单类失败**不吞**：抛错即中止（部署时缺一个类的绑定 ⇒ 对应场景不可用，
    静默跳过只会把问题推迟到用户点开场景那一刻）。
    """
    service = ProcurementBindingService()
    outcome: dict[str, int] = {}
    async with session_factory() as session:
        for spec in specs:
            outcome[str(spec["className"])] = await _seedOneSpec(session, service, spec)
    return outcome


async def seed_facility_binding(
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """幂等补 `DIM_FACILITY` 的源绑定 + 属性绑定（启动链用，行为与历史一致）。

    返回**新建的源绑定行数**（0 = 已存在且已确认）。
    """
    outcome = await _seedSpecs(session_factory, (FACILITY_BINDING,))
    return outcome[FACILITY_BINDING["className"]]


async def seed_procurement_bindings(
    session_factory: async_sessionmaker[AsyncSession],
) -> dict[str, int]:
    """幂等补**全部**采购只读工具依赖的本体源绑定（`BINDING_SPECS`）。

    返回 `{className: 新建源绑定行数}`。这是生产/新环境的**主入口**：
    `seed_facility_binding` 只覆盖基地字典，缺了订单行/收货行两个类时
    「待到货」和「到货跟踪」会 fail-closed（2026-11-26 生产实测踩到）。
    """
    return await _seedSpecs(session_factory, BINDING_SPECS)


async def main() -> None:
    """CLI 入口：独立引擎跑种子，跑完释放连接池。"""
    settings = getSettings()
    engine = create_async_engine(settings.databaseUrl, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        outcome = await seed_procurement_bindings(factory)
        for className, created in outcome.items():
            state = "新建" if created else "已存在且已确认"
            print(f"seed_procurement_bindings: {className} → {state}")
        print(
            "seed_procurement_bindings: 合计新建 "
            f"{sum(outcome.values())} 条（覆盖 {len(outcome)} 个类）"
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
