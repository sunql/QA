"""量纲（单位口径）归一化 —— 「比例」与「百分数」是同一维度的两种刻度。

## 为什么需要这个模块

Q4-A01 的诊断运行（``Harness/changes/2026-12-31-q4-a01-fusion-measure/
artifacts/run-diagnostic8/``）在 32 个键上暴露了 4 个键的判定分歧，**全部**
落在量纲上：

======================  ==============  ==============  ==================
键                     实测            期望行         语义差
======================  ==============  ==============  ==================
``FUSION-013#10/#11``  ``0.3`` + ``%`` ``0.3`` + 比例   0.3% vs 30%（100×）
``FUSION-014#10/#11``  ``30`` + ``%``  ``0.3`` + 比例   30% vs 30%（0×）
======================  ==============  ==============  ==================

旧评分器（:func:`scripts.eval.fusion.scoring._valuesMatch`）对 ``unit`` 做
**字面等值**、对 ``value`` 做**裸数值**比较 ⇒ 把「刻度不同但语义相同」判成
``VALUE_MISMATCH``（**量纲误判**），把「量纲差 100 倍」也报成同一类问题
（**无法区分量纲与事实错误**）。

## 三条口径（与 Q4-D01 交接件 §3 一一对应）

1. **比例 → 百分数单向换算**：比例 ``0.003`` ⇒ 展示 ``0.3%``；比例 ``0.3``
   ⇒ 展示 ``30%``；
2. **已带百分号的值不得再乘 100**：``30`` + ``%`` ⇒ ``30%``（不是 ``3000%``）；
3. **同值异义必须按题号区分存储单位**：同一个 ``0.3``，按「比例」读是 30%，
   按「百分数」读是 0.3% ⇒ **存储刻度由期望行显式声明**（``storage_unit``），
   **不得由数值本身猜**。

## 边界（不做的事）

- **不改金标**：``FUSION-013`` 的期望值改写等裁定（Q4-D01 交接件「A01 不能做
  的」），本模块只提供**机制**；
- **不放宽容差**：数值容差仍在**期望口径**下生效（归一化只换刻度，不放大容差）；
- **不臆造单位**：非率值单位（``行`` / ``件`` / ``万元`` …）一律**不换算**，
  维度仍是各自独立 ⇒ 跨维度比较仍然判不符。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "PERCENT",
    "RATE_FAMILY",
    "RATIO",
    "ComparablePair",
    "UnitSpec",
    "displayValue",
    "isRateDimension",
    "normalizedPair",
    "splitUnit",
    "toPercent",
    "toRatio",
]


#: 比例维度（``0.3`` ⇒ 30%）。
RATIO = "ratio"

#: 百分数维度（``30`` ⇒ 30%）。
PERCENT = "percent"

#: 率值族：比例与百分数**同族**（可互相换算），其余单位各自成族。
RATE_FAMILY = "rate"

#: 比例词头。
_RATIO_TOKENS = frozenset({"比例", "比率", "rate", "ratio", "fraction"})

#: 百分数词头。
_PERCENT_TOKENS = frozenset({"%", "％", "百分比", "百分数", "percent", "pct"})

#: 单位词头：遇到括号 / 空白 / 分隔符即止（其后为**注释尾巴**，不是单位本体）。
_UNIT_HEAD_RE = re.compile(r"^([^（()\s，,；;、]*)(.*)$")


@dataclass(frozen=True)
class UnitSpec:
    """一个单位字段的拆分结果（**不可变**）。

    :param token: 单位词头（如 ``%`` / ``比例`` / ``行``）
    :param dimension: 维度（``ratio`` / ``percent`` / 其余为不透明词头）
    :param note: 剥离出来的注释尾巴（如 ``每逾期一日按合同总金额计付``）
    :param raw: 原始单位字符串
    """

    token: str
    dimension: str
    note: str
    raw: str

    @property
    def family(self) -> str:
        """维度族：比例与百分数同族，其余单位各自成族。"""

        return RATE_FAMILY if self.dimension in {RATIO, PERCENT} else self.dimension


@dataclass(frozen=True)
class ComparablePair:
    """期望值与实测值的**归一化对照**（**不可变**）。

    :param wantRatio: 期望值归一化到比例刻度后的数值
    :param gotRatio: 实测值归一化到比例刻度后的数值
    :param comparable: 两侧是否同属率值维度（可换算）
    :param wantDimension: 期望值的维度
    :param gotDimension: 实测值的维度
    :param sameFamily: 两侧维度族是否一致
    """

    wantRatio: float
    gotRatio: float
    comparable: bool
    wantDimension: str
    gotDimension: str
    sameFamily: bool


def _dimensionOf(token: str) -> str:
    """词头 ⇒ 维度（非率值词头**原样**作为不透明维度）。"""

    key = (token or "").strip()
    if key in _RATIO_TOKENS:
        return RATIO
    if key in _PERCENT_TOKENS:
        return PERCENT
    lowered = key.lower()
    if lowered in _RATIO_TOKENS:
        return RATIO
    if lowered in _PERCENT_TOKENS:
        return PERCENT
    return key


def splitUnit(raw: str) -> UnitSpec:
    """拆分单位字段：**单位词头**与**注释尾巴**分离（O-7 拆分维度）。"""

    text = (raw or "").strip()
    if not text:
        return UnitSpec(token="", dimension="", note="", raw=text)
    match = _UNIT_HEAD_RE.match(text)
    token = (match.group(1) or "").strip()
    note = (match.group(2) or "").strip().strip("（()）").strip()
    return UnitSpec(
        token=token,
        dimension=_dimensionOf(token),
        note=note,
        raw=text,
    )


def isRateDimension(dimension: str) -> bool:
    """该维度是否属率值（比例 / 百分数）。"""

    return dimension in {RATIO, PERCENT}


def _toRatio(value: float, dimension: str) -> float:
    """按维度换算到比例刻度（百分数 ÷ 100；其余维度**原样**）。"""

    if dimension == PERCENT:
        return value / 100.0
    return value


def _toPercent(value: float, dimension: str) -> float:
    """按维度换算到百分数刻度（比例 × 100；其余维度**原样**）。"""

    if dimension == RATIO:
        return value * 100.0
    return value


def toRatio(value: float, unit: str) -> float:
    """把 ``value`` 按 ``unit`` 的刻度读成比例（``0.3`` + ``%`` ⇒ ``0.003``）。"""

    return _toRatio(float(value), splitUnit(unit).dimension)


def toPercent(value: float, unit: str) -> float:
    """把 ``value`` 按 ``unit`` 的刻度读成百分数（``0.3`` + ``比例`` ⇒ ``30``）。

    ⚠️ **已带百分号的值不再乘 100**（``30`` + ``%`` ⇒ ``30``）。
    """

    return _toPercent(float(value), splitUnit(unit).dimension)


def displayValue(value: float, unit: str) -> str:
    """展示值（率值一律以**百分数**展示，其余单位原样带出）。"""

    spec = splitUnit(unit)
    if isRateDimension(spec.dimension):
        return f"{_toPercent(float(value), spec.dimension):g}%"
    return f"{value:g} {spec.token}".strip()


def normalizedPair(
    want: float,
    wantUnit: str,
    got: float,
    gotUnit: str,
    *,
    wantStorageUnit: str | None = None,
) -> ComparablePair:
    """期望值与实测值的**量纲归一化对照**。

    :param wantStorageUnit: 期望数值本身的**存储刻度**（缺省时等于 ``wantUnit``）；
        这是「同值异义按题号区分」的唯一入口 —— **不得由数值猜**。

    ⚠️ 非率值维度（``行`` / ``件`` / ``万元`` …）**不换算**
    ⇒ ``comparable=False`` ⇒ 调用方按原口径比较（不放宽容差）。
    """

    wantSpec = splitUnit(wantStorageUnit or wantUnit)
    gotSpec = splitUnit(gotUnit)
    wantRatio = _toRatio(float(want), wantSpec.dimension)
    gotRatio = _toRatio(float(got), gotSpec.dimension)
    comparable = isRateDimension(wantSpec.dimension) and isRateDimension(
        gotSpec.dimension
    )
    return ComparablePair(
        wantRatio=wantRatio,
        gotRatio=gotRatio,
        comparable=comparable,
        wantDimension=wantSpec.dimension,
        gotDimension=gotSpec.dimension,
        sameFamily=wantSpec.family == gotSpec.family,
    )
