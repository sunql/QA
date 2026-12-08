"""本体召回结果 → entityKeys（文档检索的「按本体对象定位」入参）。

匹配口径（``knowledge/document_search.py``）：``"TYPE:KEY"``、两侧大写、
元组必须完全相等 ⇒ 本模块统一输出大写形态。
"""

from __future__ import annotations

from collections.abc import Iterable


def _normalize(value: str) -> str:
    return (value or "").strip().upper()


def classEntityKey(className: str) -> str:
    return f"ONTOLOGY_CLASS:{_normalize(className)}"


def metricEntityKey(metricName: str) -> str:
    return f"ONTOLOGY_METRIC:{_normalize(metricName)}"


def propertyEntityKey(className: str, propertyName: str) -> str:
    return f"ONTOLOGY_PROPERTY:{_normalize(className)}.{_normalize(propertyName)}"


def _propertyKeys(rawKeys: Iterable[str]) -> list[str]:
    """``"DIM_PO.QTY"`` → 属性键；无点/空名原始键一律**丢弃**。

    不变式：本模块产出的每个键都必须是 ``"TYPE:KEY"`` 形态。无点原始键没有
    前缀，会被 ``filterDocumentHits`` 静默忽略（且可能伪命中其他类型），
    故不产出，而非原样透传。
    """
    out: list[str] = []
    for raw in rawKeys:
        if "." not in raw:
            continue
        className, propertyName = raw.split(".", 1)
        if _normalize(className) and _normalize(propertyName):
            out.append(propertyEntityKey(className, propertyName))
    return out


def entityKeysFromRecall(
    classNames: Iterable[str],
    metricNames: Iterable[str],
    propertyKeys: Iterable[str],
) -> list[str]:
    """按 类 → 指标 → 属性 顺序产出，去重保序；空名不产出键。"""
    out: list[str] = []
    seen: set[str] = set()
    candidates = [
        *(classEntityKey(n) for n in classNames if _normalize(n)),
        *(metricEntityKey(n) for n in metricNames if _normalize(n)),
        *_propertyKeys(propertyKeys),
    ]
    for key in candidates:
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out
