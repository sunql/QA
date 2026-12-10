"""确定性功能的表级可用性计算（spec §10/§13）。

为什么在**后端**算，而不是前端硬编码表清单
------------------------------------------------
三个确定性功能（到货跟踪 / 待到货 / 催货单）的物理表在运行期才解析：

- ``delivery_tracking_query.py`` / ``pending_delivery_query.py`` /
  ``procurement_chase_lookup.py`` 都经
  ``ontology_binding_resolver.resolveBinding(className=ORDER_CLASS_NAME /
  RECEIPT_CLASS_NAME)`` 按**数据源**解析绑定；
- 物理表名来自本体类 ``OntologyClass.source_table``（``valid_to IS NULL`` 的
  生效行），不是代码常量。

⇒ 前端硬编码一份表清单必然与运行时绑定漂移（类改绑表后前端仍按旧清单判断），
因此可用性必须由后端按**同一份授权解析**计算，前端只消费结果。

口径
----
- 复用 ``getDataPermissionService().resolveEffective``（USER ∪ ROLE ∪
  ORGANIZATION 三主体并集、admin 旁路已内含），与 ``GET /effective`` 完全同源；
- ``fullAccess`` ⇒ 该功能 allowed（全表覆盖一切）；
- 反之，取功能所需本体类的 ``source_table``（``normalizeTableName`` 归一），
  任一必需表不在授权集 ⇒ 不可用，``missingTables`` 列出缺口；
- **类未绑定（``source_table`` NULL）/ 类不存在 ⇒ 不构成表级限制 ⇒ allowed**：
  功能本身会因绑定缺失自己失败（``BindingResolutionError`` fail-closed），
  权限层不越权代判。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import OntologyClass
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName

#: 功能 → 必需本体类（SSOT）。
#:
#: 与 SQL 模块同源：``delivery_tracking_query.ORDER_CLASS_NAME /
#: RECEIPT_CLASS_NAME``、``pending_delivery_query`` 同名常量、
#: ``procurement_chase_lookup`` 的 ORDER/RECEIPT_CLASS_NAME。
#: 加确定性功能 = 在此登记（前端按 ``code`` 消费，后端唯一计算点）。
FEATURE_REQUIRED_CLASSES: Mapping[str, tuple[str, ...]] = {
    "delivery_tracking": ("DWD_PURCHASE_ORDER_DTL", "DWD_GOODS_RECEIPT_DTL"),
    "pending_delivery": ("DWD_PURCHASE_ORDER_DTL", "DWD_GOODS_RECEIPT_DTL"),
    "procurement_chase": ("DWD_PURCHASE_ORDER_DTL", "DWD_GOODS_RECEIPT_DTL"),
}

#: 全部涉及的本体类（一次查询，避免按功能重复查库）。
_REQUIRED_CLASS_NAMES: tuple[str, ...] = tuple(
    sorted(
        {
            className
            for classes in FEATURE_REQUIRED_CLASSES.values()
            for className in classes
        }
    )
)


@dataclass(frozen=True, slots=True)
class FeatureAvailability:
    """单个确定性功能的可用性（``missingTables`` 已归一为大写裸表名）。"""

    code: str
    allowed: bool
    missingTables: tuple[str, ...]


async def computeFeatureAccess(
    session: AsyncSession,
    *,
    user_id: int | None,
    datasource_id: int,
) -> tuple[FeatureAvailability, ...]:
    """计算该用户在该数据源上各确定性功能的可用性。

    ``user_id=None``（身份不可解析）⇒ 等价空授权集（fail-closed 起点，与
    ``GET /effective`` 同口径）。数据源开关由 API 层判定（关闭 ⇒ 全 allowed）。
    """
    if user_id is None:
        fullAccess = False
        grantedTables: frozenset[str] = frozenset()
    else:
        access = await getDataPermissionService().resolveEffective(
            session, user_id=user_id, datasource_id=datasource_id
        )
        fullAccess = access.fullAccess
        grantedTables = access.tables

    # 全表覆盖一切 ⇒ 无需读本体类绑定（省一次查询）。
    sourceTables = (
        {} if fullAccess else await _loadSourceTables(session, _REQUIRED_CLASS_NAMES)
    )

    return tuple(
        _computeFeatureAvailability(
            code,
            requiredClasses,
            fullAccess=fullAccess,
            grantedTables=grantedTables,
            sourceTables=sourceTables,
        )
        for code, requiredClasses in FEATURE_REQUIRED_CLASSES.items()
    )


async def _loadSourceTables(
    session: AsyncSession, classNames: tuple[str, ...]
) -> dict[str, str]:
    """本体类 → 归一后的源表名（只取 ``valid_to IS NULL`` 的生效行）。

    同名多行时取最新（``id`` 降序），与「每类一个生效绑定」的治理口径一致。
    脏值 / 未绑定（``source_table`` NULL）⇒ 不入表（视为无表级限制）。
    """
    rows = (
        await session.execute(
            select(OntologyClass.class_name, OntologyClass.source_table)
            .where(
                OntologyClass.class_name.in_(classNames),
                OntologyClass.valid_to.is_(None),
            )
            .order_by(OntologyClass.id.desc())
        )
    ).all()
    sourceTables: dict[str, str] = {}
    for className, sourceTable in rows:
        normalized = normalizeTableName(sourceTable)
        # 降序取首行 ⇒ ``className`` 已存在即跳过更老的生效行。
        if normalized is not None and className not in sourceTables:
            sourceTables[className] = normalized
    return sourceTables


def _computeFeatureAvailability(
    code: str,
    requiredClasses: tuple[str, ...],
    *,
    fullAccess: bool,
    grantedTables: frozenset[str],
    sourceTables: Mapping[str, str],
) -> FeatureAvailability:
    """单个功能：全表 ⇒ allowed；否则必需表必须全部在授权集内。"""
    if fullAccess:
        return FeatureAvailability(code=code, allowed=True, missingTables=())
    requiredTables = {
        sourceTables[className]
        for className in requiredClasses
        if className in sourceTables
    }
    missing = tuple(sorted(requiredTables - grantedTables))
    return FeatureAvailability(code=code, allowed=not missing, missingTables=missing)
