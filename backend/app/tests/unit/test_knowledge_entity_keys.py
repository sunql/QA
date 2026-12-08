"""本体召回结果 → entityKeys（"TYPE:KEY"，两侧大写）。"""

from __future__ import annotations

from app.services.knowledge_entity_keys import (
    classEntityKey,
    entityKeysFromRecall,
    metricEntityKey,
    propertyEntityKey,
)


def test_class_key_format() -> None:
    assert classEntityKey("DIM_SUPPLIER") == "ONTOLOGY_CLASS:DIM_SUPPLIER"


def test_class_key_uppercases() -> None:
    assert classEntityKey("  dim_supplier ") == "ONTOLOGY_CLASS:DIM_SUPPLIER"


def test_metric_key_format() -> None:
    assert metricEntityKey("到货及时率") == "ONTOLOGY_METRIC:到货及时率"


def test_property_key_format() -> None:
    assert propertyEntityKey("DIM_PO", "QTY") == "ONTOLOGY_PROPERTY:DIM_PO.QTY"


def test_entity_keys_dedup_and_preserve_order() -> None:
    out = entityKeysFromRecall(
        classNames=["DIM_SUPPLIER", "DIM_PO"],
        metricNames=["到货及时率"],
        propertyKeys=["DIM_PO.QTY"],
    )
    assert out == [
        "ONTOLOGY_CLASS:DIM_SUPPLIER",
        "ONTOLOGY_CLASS:DIM_PO",
        "ONTOLOGY_METRIC:到货及时率",
        "ONTOLOGY_PROPERTY:DIM_PO.QTY",
    ]


def test_entity_keys_dedup_case_insensitively() -> None:
    out = entityKeysFromRecall(
        classNames=["dim_supplier", "DIM_SUPPLIER"],
        metricNames=[],
        propertyKeys=[],
    )
    assert out == ["ONTOLOGY_CLASS:DIM_SUPPLIER"]


def test_entity_keys_skip_blank_names() -> None:
    out = entityKeysFromRecall(
        classNames=["", "  ", "DIM_PO"],
        metricNames=[],
        propertyKeys=[""],
    )
    assert out == ["ONTOLOGY_CLASS:DIM_PO"]


def test_property_keys_without_dot_are_dropped() -> None:
    """无点原始键没有 ``TYPE:`` 前缀 ⇒ 丢弃（不产出违反不变量的裸字符串）。"""
    out = entityKeysFromRecall(
        classNames=[],
        metricNames=[],
        propertyKeys=["DIM_PO.QTY", "NO_DOT", "", "  "],
    )
    assert out == ["ONTOLOGY_PROPERTY:DIM_PO.QTY"]


def test_empty_inputs_yield_empty_list() -> None:
    assert entityKeysFromRecall([], [], []) == []
