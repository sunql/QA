"""采购只读查询的**单位口径**能力判定（V1.4 缺口修复线 2 · ``UNIT_GROUPING``）。

为什么需要这一层
----------------
「不同单位不直接加总」是采购域的一条硬口径（ONT-06 任务书 §4 与独立复算口径
「不同单位不直接加总（夹具全部为「件」；按单位分组汇报）」）。但绑元数据
**没有单位属性** ⇒ 汇总 SQL 直接对数量求和 ⇒ 一旦某条订单行是「吨」、另一条是
「件」，求和结果是一个**没有物理含义的数**（ONT-06 已把该缺口登记为
``evidence/binding-gaps.json`` 的 ``UNIT_GROUPING``，**未关闭**）。

本模块给出**唯一一份**单位能力判定（与 ONT-04 的组织键 / 状态键判定同构）：

1. 订单行绑定必须能给出**逐行单位**（单位属性 → 物理列）；
2. 收货行绑定要么**没有**单位属性（收货量按标准单位计，与订单行同单位），
   要么有**同名**单位属性（此时收货聚合同样按单位分组，连接条件带单位）；
3. 缺任何一环 ⇒ **fail-closed**（明确原因码），**不猜、不静默加总**。

为什么不新建第二份权威表
------------------------
单位是**本体属性**（``procurement_property_binding`` 把类属性映射到物理列），
与组织键 / 状态键同一套绑定机制 ⇒ **复用既有绑定表**，不另立门户。

⚠️ 为什么**不用** ``ontology_property.unit``（字段级静态声明单位）做本判定：
静态单位是「该属性恒为某单位」的声明，**无法区分同一属性在不同行上的单位差异**
（同一列里可能既有「件」也有「吨」）⇒ 跨行加总仍会算错。静态单位只适合
「单列单位恒定」的假设，不适合本口径。

对外只抛一种异常（``UnitCapabilityUnavailable``，带 ``reason``），
由各调用方映射到自己的错误约定（采购只读工具 ⇒ 422 + ``details.reason``；
ONT-04 受控实例查询 ⇒ 503 + ``reason``）⇒ **判定单份、错误形状按面适配**。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.exceptions import ValidationError
from app.services.ontology_binding_resolver import ResolvedBinding

#: 单位属性名候选（本体属性名；物理列名只从绑定取，不写死）。
#:
#: 命名沿用本体侧既有风格（``ORG_CODE`` / ``LINE_STATUS`` / ``ORDER_AMT``），
#: 覆盖「单位 / 单位编码 / 计量单位 / 数量单位」四类常见写法。
#:
#: ``PO_UOM`` 是**生产 THBI 本体里已存在的**采购单位属性：订单行与收货行**同名**
#: （``DWD_PURCHASE_ORDER_DTL.PO_UOM`` / ``DWD_GOODS_RECEIPT_DTL.PO_UOM``）
#: ⇒ 两侧命中同名属性 ⇒ 不触发 ``BINDING_UNIT_KEY_MISMATCH``（该码只在两侧
#: **都存在单位属性但不同名**时才出现）。
#:
#: ⚠ 收货行同时存在 ``PO_UOM``（采购单位）与 ``STK_UOM``（库存单位）⇒
#: **跨侧比较用哪一列属采购口径裁决**，本包不代签（见 C1）。
#:
#: ⚠ 名单**顺序敏感**（``firstBoundProperty`` 取第一个命中项）⇒ ``PO_UOM`` 放在
#: ``UNIT`` 之后：既有夹具（绑 ``UNIT``）解析结果不变。
UNIT_PROPERTY_CANDIDATES = (
    "UNIT",
    "PO_UOM",
    "UNIT_CODE",
    "MEASURE_UNIT",
    "MEASURE_UNIT_CODE",
    "QTY_UNIT",
    "PO_UNIT",
)

#: **收货行**的单位属性候选（与订单行**分开**）。
#:
#: 为什么分开：收货侧「哪个属性代表单位」与订单侧**不是同一个业务属性**
#: —— 订单行是**采购单位**、收货行是**库存单位**（2026-12-21 采购口径裁决：
#: 收货侧用 ``STK_UOM``）。共用一份名单会让收货侧先命中 ``PO_UOM``
#: （采购单位）⇒ 跨侧拿两个不同语义的单位属性互相比 ⇒ 口径漂移。
#:
#: ⚠ 名单**顺序敏感**（``firstBoundProperty`` 取第一个命中项）⇒ 收货侧把
#: ``STK_UOM`` 放在 ``PO_UOM`` **之前**（裁决优先库存单位）；``UNIT`` 仍排最前
#: ⇒ 既有夹具（绑 ``UNIT``）解析结果不变。
RECEIPT_UNIT_PROPERTY_CANDIDATES = (
    "UNIT",
    "STK_UOM",
    "PO_UOM",
    "UNIT_CODE",
    "MEASURE_UNIT",
    "MEASURE_UNIT_CODE",
    "QTY_UNIT",
    "PO_UNIT",
)

#: **订单单位属性 ↔ 收货单位属性**的显式配对（跨侧同名之外的第二种合法组合）。
#:
#: 语义：配对表里的两个属性**代表同一单位口径**（系数 1，无需换算）⇒ 收货量
#: 可以按该口径与订单量逐行抵减。
#:
#: 依据：2026-12-21 采购口径裁决 —— 收货侧用**库存单位** ``STK_UOM``、
#: 订单侧用**采购单位** ``PO_UOM`` ⇒ 两者属性名不同但**口径一致**。
#:
#: ⚠ 未在配对表里的「两侧不同名」组合 ⇒ **fail-closed**
#: （``BINDING_UNIT_KEY_MISMATCH``）⇒ 不猜、不静默跨单位抵减。
UNIT_ATTRIBUTE_PAIRS: tuple[tuple[str, str], ...] = (
    ("PO_UOM", "STK_UOM"),
)

#: 原因码（与 ONT-04 的 ``BINDING_MISSING_*`` 同族，便于前端/看板统一归类）。
REASON_MISSING_UNIT = "BINDING_MISSING_UNIT"
REASON_UNIT_KEY_MISMATCH = "BINDING_UNIT_KEY_MISMATCH"

#: 单位能力的全部原因码（**单位族**，**有序**）。
#:
#: 供「三类能力一次判定」的聚合方（``procurement_query_utils``）把单位码并入
#: 统一判定顺序 ⇒ 组织 / 状态 / 来源与单位**互不遮蔽**，且单位码只有**这一份**
#: 权威定义（不在聚合方里另抄一遍）。
UNIT_CAPABILITY_REASONS: tuple[str, ...] = (
    REASON_MISSING_UNIT,
    REASON_UNIT_KEY_MISMATCH,
)


class UnitCapabilityUnavailable(ValidationError):
    """单位口径不可判定 ⇒ fail-closed（不猜、不静默加总）。

    直接继承 ``ValidationError``（422）⇒ 采购只读工具/接口**不需要**各自
    再包一层转换；原因码放在 ``details.reason`` 里随响应体透出（可被看板
    归类），ONT-04 受控实例查询把它转成自己的 503 语义（见
    ``object_instance_query.resolveInstanceBindingCapabilities``）。
    """

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message, details={"reason": reason})
        self.reason = reason
        self.message = message


@dataclass(frozen=True, slots=True)
class UnitCapability:
    """单位口径能力：订单行必带单位属性；收货侧可选（同名才允许连接）。"""

    #: 选中的**订单行侧**单位属性名（本体属性名）。
    unitProperty: str
    #: 订单行侧单位物理列名。
    orderUnitColumn: str
    #: 收货行侧单位物理列名（``None`` = 收货量按标准单位计，与订单行同单位）。
    receiptUnitColumn: str | None = None
    #: 选中的**收货行侧**单位属性名（本体属性名；``None`` = 收货侧未绑单位属性）。
    #: ⚠ 与 :attr:`unitProperty` **可能不同名**（跨侧配对，见 ``UNIT_ATTRIBUTE_PAIRS``）
    #: ⇒ SQL 侧必须用**各自**的物理列名比对，不能拿订单侧属性名去查收货表。
    receiptUnitProperty: str | None = None

    @property
    def hasReceiptUnit(self) -> bool:
        """收货侧是否也绑定了单位属性（决定收货聚合要不要按单位分组）。"""
        return self.receiptUnitColumn is not None


def firstBoundProperty(
    binding: ResolvedBinding, candidates: tuple[str, ...]
) -> str | None:
    """取候选属性里**第一个已绑定**的属性名；没有则 ``None``。"""
    for name in candidates:
        if name in binding.columns:
            return name
    return None


def probeUnitGaps(
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
) -> tuple[str, ...]:
    """**探测**单位能力缺口（**不抛**）⇒ 返回缺失原因码元组（空 = 无缺口）。

    为什么需要「探测」而不是直接抛：待到货/ONT-04 的**执行顺序**是
    ``入口能力判定（组织/状态/来源）→ 表 ACL 守卫（403）→ 单位判定（builder）``。
    单位缺口若在入口就抛 ⇒ 会**抢在 ACL 之前**⇒ 破坏「权限边界优先」的安全语义
    （表都无权访问时，应报 403 越权，而不是 422 口径缺失）。

    ⇒ 口径缺失时**在别处失败**的一侧，把单位缺口**一并附上**（补录方一次看全），
    而**不抢先**抛单位错。
    """
    gaps: list[str] = []
    unitProperty = firstBoundProperty(orderBinding, UNIT_PROPERTY_CANDIDATES)
    if unitProperty is None:
        gaps.append(REASON_MISSING_UNIT)
        return tuple(gaps)
    receiptUnitProperty = firstBoundProperty(
        receiptBinding, RECEIPT_UNIT_PROPERTY_CANDIDATES
    )
    if (
        receiptUnitProperty is not None
        and receiptUnitProperty != unitProperty
        and (unitProperty, receiptUnitProperty) not in UNIT_ATTRIBUTE_PAIRS
    ):
        gaps.append(REASON_UNIT_KEY_MISMATCH)
    return tuple(gaps)


def resolveUnitCapability(
    orderBinding: ResolvedBinding,
    receiptBinding: ResolvedBinding,
) -> UnitCapability:
    """判定绑定能否表达「逐行单位」；不能则明确拒绝（不降级猜）。

    Raises:
        UnitCapabilityUnavailable: 缺单位属性 / 两侧单位属性不同名。
    """
    unitProperty = firstBoundProperty(orderBinding, UNIT_PROPERTY_CANDIDATES)
    if unitProperty is None:
        raise UnitCapabilityUnavailable(
            REASON_MISSING_UNIT,
            "订单行绑定缺少单位属性（不同单位不直接加总 ⇒ 无法判定数量口径，拒绝汇总）",
        )
    # ⚠ 收货侧用**自己的**候选名单（收货侧是「库存单位」语义，订单侧是「采购单位」）
    receiptUnitProperty = firstBoundProperty(
        receiptBinding, RECEIPT_UNIT_PROPERTY_CANDIDATES
    )
    # 跨侧**不同名**：仅当在显式配对表里（业务裁决：同一口径、系数 1）才允许。
    if (
        receiptUnitProperty is not None
        and receiptUnitProperty != unitProperty
        and (unitProperty, receiptUnitProperty) not in UNIT_ATTRIBUTE_PAIRS
    ):
        raise UnitCapabilityUnavailable(
            REASON_UNIT_KEY_MISMATCH,
            "收货行绑定的单位属性与订单行不同名"
            f"（订单={unitProperty} 收货={receiptUnitProperty} ⇒ 连接口径不一致，拒绝汇总）",
        )
    return UnitCapability(
        unitProperty=unitProperty,
        orderUnitColumn=orderBinding.column(unitProperty),
        receiptUnitColumn=(
            receiptBinding.column(receiptUnitProperty)
            if receiptUnitProperty is not None
            else None
        ),
        receiptUnitProperty=receiptUnitProperty,
    )
