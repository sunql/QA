"""文档-实体关联的**有效期窗口**判定（V1.4 · ONT-04 关系有效期缺口）。

为什么单独一个模块
------------------
0225 之前 ``document_entity_relation`` **没有**有效期列 ⇒「这条关联还算不算
生效」只能靠 ``document_catalog.status`` / ``effective_date`` **间接**推导
⇒ 文档级口径一变，关系级的真实有效期就被连带改写（且**无法表达**
「关联本身只在一段时间内成立」）。

0225 起关联**自身**带窗口（``valid_from`` / ``valid_to``）⇒ 判定口径必须
**只有一份**：ONT-04 读侧（依据状态）、P1-05 读侧（授权关联查询）、
未来的写入口都从**本模块**取 ⇒ 不建第二套有效期判定。

窗口语义（任务书口径）
----------------------
| 条件 | 判定 | 含义 |
|---|---|---|
| ``valid_from IS NULL`` | 立即生效 | 无起点 |
| ``valid_to IS NULL`` | 长期有效 | 无终点 |
| 两者皆空 | **恒有效** | = 0225 之前所有存量行的语义 ⇒ **零改写、行为不变** |
| ``valid_to < now`` | **已过期** | ``EXPIRED`` |
| ``valid_from > now`` | **尚未生效** | ``NOT_YET_EFFECTIVE`` |
| 其余 | **有效期内** | ``EFFECTIVE`` |

边界（**右闭**）：``valid_to == now`` 仍算有效（``valid_to >= now`` 生效）。

⚠️ 与仓内**文档级**口径的差异（登记项，勿静默改动）
---------------------------------------------------
文档级（``filterDocumentHits``）用的是「左闭右开」：``catalog.effective_date
> effectiveAt`` 剔除 ⇒ ``effective_date == 当日`` 生效、**无失效侧**。
P1-05 设计草案 ``design.md §4.1`` 把拟建的列描述为「有效期（左闭右开）」。
本模块按**本包任务书**取「右闭」（``valid_to >= now`` 有效）⇒ 两者差异只在
``valid_to == now`` 这**一个瞬间**。

⇒ 该边界由常量 :data:`VALIDITY_END_IS_INCLUSIVE` **钉在一处**；D02/D03 若要
改成右开（与文档级对齐），只改这一个常量 + 本模块的用例即可。

纯函数 ⇒ 无 IO ⇒ 可直接单测（``Harness/rules/测试规范.md`` 的「无 IO 纯逻辑」例外）。

写侧（V1.4 关系有效期缺口 · 写入口补齐）
--------------------------------------
:func:`prepareRelationValidityWindow` 是**写入口**的唯一口径：
调用方传入的窗口先归一到 UTC 带时区，再按 **DB CHECK 同口径**校验自洽
（终点必须晚于起点）⇒ 写侧与读侧共用本模块，**不建第二份**。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement

#: 有效期状态：有效期内（含「无期限约束」）。
VALIDITY_EFFECTIVE = "EFFECTIVE"
#: 有效期状态：已过期（``valid_to < now``）。
VALIDITY_EXPIRED = "EXPIRED"
#: 有效期状态：尚未生效（``valid_from > now``）。
VALIDITY_NOT_YET_EFFECTIVE = "NOT_YET_EFFECTIVE"

#: 终点是否**含**（``valid_to == now`` 仍算有效）。任务书口径 = 含（``>=``）。
#: 改成 ``False`` ⇒ 变成「左闭右开」（与文档级 / P1-05 草案一致）。
VALIDITY_END_IS_INCLUSIVE = True


@dataclass(frozen=True, slots=True)
class RelationValidityWindow:
    """**写入口**归一后的有效期窗口 + 自洽校验结果（不可变）。

    由 :func:`prepareRelationValidityWindow` 产出 ⇒ 写入口与读侧共用
    **同一份**口径（不建第二套）。

    Attributes:
        validFrom: 归一后的窗口起点（UTC 带时区；``None`` = 无起点）。
        validTo: 归一后的窗口终点（UTC 带时区；``None`` = 无终点）。
        isValid: 窗口是否自洽（终点必须**晚于**起点）。
        reason: 不自洽时的中文原因（可直接进用户可见消息）。
    """

    validFrom: datetime | None
    validTo: datetime | None
    isValid: bool
    reason: str | None = None

    @property
    def isUnbounded(self) -> bool:
        """是否**无期限约束**（两列皆空 ⇒ 恒有效 = 存量行语义）。"""
        return self.validFrom is None and self.validTo is None


@dataclass(frozen=True, slots=True)
class RelationValidity:
    """一条关联在某时刻的有效期判定结果（不可变）。

    Attributes:
        state: 有效期状态（``EFFECTIVE`` / ``EXPIRED`` / ``NOT_YET_EFFECTIVE``）。
        validFrom: 窗口起点（``None`` = 无起点）。
        validTo: 窗口终点（``None`` = 无终点）。
        isBounded: 是否**存在**期限约束（两者皆空 ⇒ ``False`` = 恒有效）。
        reason: 人类可读原因（仅在非有效期内给出）。
    """

    state: str
    validFrom: datetime | None
    validTo: datetime | None
    isBounded: bool
    reason: str | None = None

    @property
    def isEffective(self) -> bool:
        """此刻是否处于有效期内（含「无期限约束」）。"""
        return self.state == VALIDITY_EFFECTIVE


def asUtc(value: datetime) -> datetime:
    """把时刻归一到 **UTC 带时区**（naive 视作 UTC）。

    PG 的 ``timestamptz`` 读出来是 aware；naive 时刻直接与 aware 比较会抛
    ``TypeError`` ⇒ 归一后再比较，避免把「时区缺失」变成运行时炸。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def prepareRelationValidityWindow(
    *,
    validFrom: datetime | None,
    validTo: datetime | None,
) -> RelationValidityWindow:
    """**写入口**用：把窗口归一到 UTC 带时区 + 校验自洽（纯函数）。

    归一
    ----
    调用方传来的时刻可能是 **naive**（JSON 里没带时区偏移）⇒ 与 aware 值比较
    会抛 ``TypeError``，写 ``timestamptz`` 也会被 asyncpg 拒 ⇒ 一律按
    :func:`asUtc` 归一（naive 视作 UTC）。

    校验口径
    --------
    与 DB CHECK ``ck_doc_rel_valid_range``
    （``valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from``）
    **同口径** ⇒ 两列都给出时终点必须**严格晚于**起点。

    ⚠️ 为什么「等于」也拒：DB CHECK 是严格 ``>`` ⇒ 只拦「早于」会让
    「应用层放行 + DB 拒绝」⇒ 500 + 错误信息错位（用户看到的是
    「关联目标不合法」）。⇒ 校验与 CHECK 逐字对齐。

    Args:
        validFrom: 窗口起点（``None`` = 无起点）。
        validTo: 窗口终点（``None`` = 无终点）。

    Returns:
        `RelationValidityWindow`（归一后的值 + 校验结果）。
    """
    start = None if validFrom is None else asUtc(validFrom)
    end = None if validTo is None else asUtc(validTo)
    if start is None or end is None:
        # 单边为空 = 无起点 / 无终点 ⇒ 恒真（CHECK 同样放行）。
        return RelationValidityWindow(validFrom=start, validTo=end, isValid=True)
    if end > start:
        return RelationValidityWindow(validFrom=start, validTo=end, isValid=True)
    return RelationValidityWindow(
        validFrom=start,
        validTo=end,
        isValid=False,
        reason=(
            f"关联有效期窗口不合法：终点（{end.isoformat()}）必须晚于起点"
            f"（{start.isoformat()}）"
        ),
    )


def evaluateRelationValidity(
    *,
    validFrom: datetime | None,
    validTo: datetime | None,
    now: datetime,
) -> RelationValidity:
    """判定关联在某时刻的有效期状态（纯函数，**唯一**口径入口）。

    Args:
        validFrom: 窗口起点（``None`` = 立即生效）。
        validTo: 窗口终点（``None`` = 长期有效）。
        now: 判定时刻（会被归一到 UTC 带时区）。

    Returns:
        `RelationValidity`。
    """
    moment = asUtc(now)
    bounded = validFrom is not None or validTo is not None
    if validTo is not None and _isExpired(validTo=asUtc(validTo), now=moment):
        return RelationValidity(
            state=VALIDITY_EXPIRED,
            validFrom=validFrom,
            validTo=validTo,
            isBounded=bounded,
            reason=f"关联有效期已于 {asUtc(validTo).isoformat()} 结束（已过期）",
        )
    if validFrom is not None and _isNotYetEffective(
        validFrom=asUtc(validFrom), now=moment
    ):
        return RelationValidity(
            state=VALIDITY_NOT_YET_EFFECTIVE,
            validFrom=validFrom,
            validTo=validTo,
            isBounded=bounded,
            reason=f"关联有效期自 {asUtc(validFrom).isoformat()} 起（尚未生效）",
        )
    return RelationValidity(
        state=VALIDITY_EFFECTIVE,
        validFrom=validFrom,
        validTo=validTo,
        isBounded=bounded,
    )


def _isExpired(*, validTo: datetime, now: datetime) -> bool:
    """终点是否已过（``valid_to < now`` ⇒ 过期；``== now`` 仍有效）。"""
    if VALIDITY_END_IS_INCLUSIVE:
        return validTo < now
    return validTo <= now


def _isNotYetEffective(*, validFrom: datetime, now: datetime) -> bool:
    """起点是否未到（``valid_from > now`` ⇒ 尚未生效；``== now`` 即生效）。"""
    return validFrom > now


def relationValidityPredicate(
    *,
    validFrom: ColumnElement[datetime | None],
    validTo: ColumnElement[datetime | None],
    now: datetime,
) -> ColumnElement[bool]:
    """SQL 口径的有效期谓词（与 `evaluateRelationValidity` **同口径**）。

    用于把「此刻有效」下推到 DB（可选口径；默认路径不启用 ⇒ 行为不变）。

    Args:
        validFrom: ``valid_from`` 列。
        validTo: ``valid_to`` 列。
        now: 判定时刻（归一到 UTC 带时区 ⇒ asyncpg 不再拒绝 naive 值）。

    Returns:
        可直接放进 ``where`` 的布尔表达式。
    """
    moment = asUtc(now)
    started = or_(validFrom.is_(None), validFrom <= moment)
    if VALIDITY_END_IS_INCLUSIVE:
        notExpired = or_(validTo.is_(None), validTo >= moment)
    else:
        notExpired = or_(validTo.is_(None), validTo > moment)
    return and_(started, notExpired)


__all__ = [
    "VALIDITY_EFFECTIVE",
    "VALIDITY_END_IS_INCLUSIVE",
    "VALIDITY_EXPIRED",
    "VALIDITY_NOT_YET_EFFECTIVE",
    "RelationValidity",
    "RelationValidityWindow",
    "asUtc",
    "evaluateRelationValidity",
    "prepareRelationValidityWindow",
    "relationValidityPredicate",
]
