"""批 6：schema 表名索引纯函数（本体→数据源归属与漂移检测共用）。

纯逻辑（无 IO、无 DB）：只依赖 stdlib（collections.abc / typing / dataclasses），
刻意不 import 任何 app.* 模块 —— app.domain.schemas ↔ app.domain.models 之间
已有 re-export 关系，纯函数层再引入 app 依赖容易成环。

覆盖：
- 裸表名大小写不敏感命中
- owner 限定名（OWNER.TABLE）命中；owner 不匹配 ⇒ 不命中
- source_table 为空 / 未知表名 ⇒ 不命中
- 列名集合按裸表名（大写）归一
- 模块零 app.* 依赖（防后续被塞 app 依赖导致 import 环）
"""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from app.services.schema_table_index import buildSchemaTableIndex


def test_matches_bare_table_name_case_insensitively() -> None:
    index = buildSchemaTableIndex([{"table_name": "PRECEIPT", "columns": []}])
    assert index.matches("preceipt") is True
    assert index.matches("PRECEIPT") is True


def test_matches_qualified_name_with_owner() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "PRECEIPT", "owner": "ZJTH", "columns": []}]
    )
    assert index.matches("ZJTH.PRECEIPT") is True
    assert index.matches("zjjth.preceipt") is False


def test_returns_false_for_none_and_unknown() -> None:
    index = buildSchemaTableIndex([{"table_name": "PRECEIPT", "columns": []}])
    assert index.matches(None) is False
    assert index.matches("UNKNOWN_TABLE") is False


def test_columns_by_table_are_upper_cased() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "T1", "columns": [{"column_name": "col_a"}]}]
    )
    assert "COL_A" in index.columnsByTable["T1"]


# --- 与漂移检测同口径的补充用例（对齐 _validateOntologyAgainstSchema 行为） ---


def test_bare_name_does_not_match_qualified_lookup_without_owner() -> None:
    # 无 owner ⇒ 只登记裸表名，"ZJTH.PRECEIPT" 不命中
    index = buildSchemaTableIndex([{"table_name": "PRECEIPT", "columns": []}])
    assert index.matches("ZJTH.PRECEIPT") is False


def test_table_without_name_is_skipped() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "", "columns": []}, {"columns": []}]
    )
    assert index.bareNames == frozenset()
    assert index.qualifiedNames == frozenset()
    assert index.columnsByTable == {}


def test_qualified_name_is_upper_cased() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "preceipt", "owner": "zjth", "columns": []}]
    )
    assert "ZJTH.PRECEIPT" in index.qualifiedNames
    assert "PRECEIPT" in index.bareNames


def test_column_without_name_is_ignored() -> None:
    index = buildSchemaTableIndex(
        [{"table_name": "T1", "columns": [{"column_name": ""}, {"data_type": "INT"}]}]
    )
    assert index.columnsByTable["T1"] == frozenset()


def test_index_is_immutable() -> None:
    index = buildSchemaTableIndex([{"table_name": "T1", "columns": []}])
    with pytest.raises(FrozenInstanceError):
        index.bareNames = frozenset()  # type: ignore[misc]
    with pytest.raises(TypeError):
        index.columnsByTable["T2"] = frozenset()  # type: ignore[index]


def test_module_has_no_app_imports() -> None:
    """纯函数层不得 import 任何 app.* 模块（防 import 环）。"""
    modulePath = Path(__file__).resolve().parents[2] / "services" / "schema_table_index.py"
    tree = ast.parse(modulePath.read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    assert not [name for name in imported if name.startswith("app")], imported
