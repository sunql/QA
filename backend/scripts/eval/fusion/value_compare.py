"""期望行 × 实测值的**单一事实源**对照（Q4-A01 评审修复）。

## 为什么要有这个模块

Q4-A01 修完量纲归一化后，评审指出**三处判定点各写了一份对照逻辑**
（评分器 / 运行器 / 四模式结果表）⇒ 口径漂移：

- ``scoring._valuesMatch``：查数值 + 单位 + 粒度 + breakdown + 多出指标；
- ``v152_mode_results._valueMatchFlag``：**只查数值** ⇒ 结果表写
  ``value_match=yes`` 而评分器判 ``VALUE_MISMATCH``（表内自相矛盾）；
- ``v15_runner_judge.valueProblems``：只查数值 ⇒ 与评分器不同源。

⇒ 本模块把对照逻辑收成**一份**，三处都调它。

## 四条比较口径

1. **数值**：率值维度先归一到比例刻度再比（容差仍按**期望口径**）；
2. **单位**：按**维度族**比（比例 ≡ 百分数）；**两侧都有注释尾巴时必须逐字相等**
   （口径尾巴是分母说明，丢弃它会把「同值异义」放行 ⇒ Q4-A01 评审 HIGH-3）；
3. **粒度**：字面等值；
4. **拆分（breakdown）**：字典全等（期望有 ⇒ 实测必须有且相同）。

另：**多出指标**判不符；**类型不同**（``"0.3"`` vs ``0.3``、``True`` vs ``1``、
``None`` vs ``0``）一律判不符（**不宽松转型**）。

## 边界

- 只读、纯函数、无副作用；
- **不放宽容差**（``tolerance`` 缺省 0）；
- **不写死任何真值**（期望值与单位全部来自期望行）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from scripts.eval.fusion.unit_convention import (
    PERCENT,
    normalizedPair,
    splitUnit,
)

__all__ = [
    "ValueComparison",
    "compareExpectedRows",
    "valueProblems",
]


@dataclass(frozen=True)
class ValueComparison:
    """一次对照的结论（**不可变**）。

    :param matched: 是否完全一致
    :param problems: 不一致的原因（人类可读）
    :param notesUnverified: 只有一侧带**注释尾巴** ⇒ 口径无法互校（**提示，不是失败**）
    :param dimensionMismatch: 单位 / 粒度维度错配
    :param factorMismatch: 归一后相差 100 倍（量纲差）
    :param missingMetric: 缺指标
    :param extraMetric: 多出指标
    :param breakdownMismatch: 拆分维度不符
    """

    matched: bool
    problems: tuple[str, ...]
    notesUnverified: tuple[str, ...] = ()
    dimensionMismatch: bool = False
    factorMismatch: bool = False
    missingMetric: bool = False
    extraMetric: bool = False
    breakdownMismatch: bool = False


def _isNumber(value: Any) -> bool:
    """是否为**数值**（布尔**不算**数值 ⇒ 防止 ``True == 1`` 的宽松相等）。"""

    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sameValue(want: Any, gotValue: Any) -> bool:
    """非数值分支的相等判定（**不宽松转型**）。

    ⚠️ ``True == 1`` 在 Python 成立 ⇒ 布尔与数值**混型**必须判不符。
    """

    if isinstance(want, bool) != isinstance(gotValue, bool):
        return False
    return want == gotValue


def compareExpectedRows(
    expectedRows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    actualValues: list[dict[str, Any]] | tuple[dict[str, Any], ...],
) -> ValueComparison:
    """期望行 × 实测值的逐项对照（**唯一事实源**）。"""

    expected = [row for row in (expectedRows or []) if isinstance(row, dict)]
    actual = {
        str(value.get("metric")): value
        for value in (actualValues or [])
        if isinstance(value, dict)
    }
    problems: list[str] = []
    notesUnverified: list[str] = []
    dimensionMismatch = False
    factorMismatch = False
    missingMetric = False
    breakdownMismatch = False

    for row in expected:
        metric = str(row.get("metric"))
        tolerance = float(row.get("tolerance", 0) or 0)
        got = actual.get(metric)
        if got is None:
            problems.append(f"缺指标 {metric}")
            missingMetric = True
            continue
        want = row.get("value")
        gotValue = got.get("value")
        wantUnit = str(row.get("unit") or "")
        gotUnit = str(got.get("unit") or "")
        storageUnit = str(row.get("storage_unit") or "") or wantUnit

        # ── 数值 ────────────────────────────────────────────────────────
        if _isNumber(want) and _isNumber(gotValue):
            pair = normalizedPair(
                float(want),
                wantUnit,
                float(gotValue),
                gotUnit,
                wantStorageUnit=storageUnit,
            )
            if pair.comparable:
                toleranceRatio = (
                    tolerance / 100.0
                    if splitUnit(storageUnit).dimension == PERCENT
                    else tolerance
                )
                if abs(pair.gotRatio - pair.wantRatio) > toleranceRatio:
                    problems.append(
                        f"{metric} 期望 {want:g} 实得 {gotValue:g}"
                        f"（量纲归一：期望 {pair.wantRatio:g} 实得 {pair.gotRatio:g}；"
                        f"单位 {wantUnit or '无'} vs {gotUnit or '无'}）"
                    )
                    if pair.wantRatio and (
                        math.isclose(
                            pair.gotRatio / pair.wantRatio, 100.0, rel_tol=1e-9
                        )
                        or math.isclose(
                            pair.gotRatio / pair.wantRatio, 0.01, rel_tol=1e-9
                        )
                    ):
                        factorMismatch = True
            elif abs(float(gotValue) - float(want)) > tolerance:
                problems.append(f"{metric} 期望 {want:g} 实得 {gotValue:g}")
        elif not _sameValue(want, gotValue):
            problems.append(f"{metric} 期望 {want!r} 实得 {gotValue!r}")

        # ── 单位（维度族 + 注释尾巴）────────────────────────────────────
        if "unit" in row:
            wantSpec = splitUnit(wantUnit)
            gotSpec = splitUnit(gotUnit)
            if wantSpec.family != gotSpec.family:
                problems.append(
                    f"{metric} unit 期望 {row.get('unit')!r} 实得 {got.get('unit')!r}"
                )
                dimensionMismatch = True
            elif wantSpec.note and gotSpec.note:
                if wantSpec.note != gotSpec.note:
                    problems.append(
                        f"{metric} unit 口径注释 期望 {wantSpec.note!r} "
                        f"实得 {gotSpec.note!r}"
                    )
                    dimensionMismatch = True
            elif wantSpec.note or gotSpec.note:
                # 只有一侧带尾巴 ⇒ **无法互校**（不判失败，但必须可见）
                notesUnverified.append(
                    f"{metric} 单位口径注释仅一侧存在（期望 {wantSpec.note or '（无）'}"
                    f" / 实测 {gotSpec.note or '（无）'}）"
                )

        # ── 粒度 ────────────────────────────────────────────────────────
        if "granularity" in row and str(row.get("granularity") or "") != str(
            got.get("granularity") or ""
        ):
            problems.append(
                f"{metric} granularity 期望 {row.get('granularity')!r} "
                f"实得 {got.get('granularity')!r}"
            )
            dimensionMismatch = True

        # ── 拆分维度 ────────────────────────────────────────────────────
        wantBreak = row.get("breakdown")
        gotBreak = got.get("breakdown")
        if isinstance(wantBreak, dict) and wantBreak:
            if not isinstance(gotBreak, dict) or gotBreak != wantBreak:
                problems.append(
                    f"{metric} breakdown 期望 {wantBreak} 实得 {gotBreak}"
                )
                breakdownMismatch = True

    extra = sorted(set(actual) - {str(row.get("metric")) for row in expected})
    if extra:
        problems.append("多出指标 " + ",".join(extra))

    return ValueComparison(
        matched=not problems,
        problems=tuple(problems),
        notesUnverified=tuple(notesUnverified),
        dimensionMismatch=dimensionMismatch,
        factorMismatch=factorMismatch,
        missingMetric=missingMetric,
        extraMetric=bool(extra),
        breakdownMismatch=breakdownMismatch,
    )


def valueProblems(
    expectedRows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    actualValues: list[dict[str, Any]] | tuple[dict[str, Any], ...],
) -> list[str]:
    """对照结论的问题列表（**三处判定点共用**）。"""

    return list(compareExpectedRows(expectedRows, actualValues).problems)
