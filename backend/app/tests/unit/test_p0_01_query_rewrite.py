"""P0-01 §T06 行级谓词注入 / 列级投影改写的纯函数测试。

本文件只验证 SQL 改写层（无 DB、无业务连接）：

- 行谓词进入**源关系**的 WHERE（聚合前生效），别名正确；
- ``SELECT *`` 只按授权列展开；显式/聚合引用未授权列 ⇒ 拒绝；
- 结果层脱敏返回**新行**（不改入参）。

⚠️ 覆盖边界：列限制目前只检查 SELECT 投影（含聚合表达式），
``WHERE``/``ORDER BY``/``GROUP BY`` 尚未纳入 —— 见归档 ``tasks.md`` 未完成项。
"""

from __future__ import annotations

import pytest
from sqlglot import exp, parse_one

from app.domain.exceptions import TableAccessDenied
from app.services.data_permission_contract import RowPredicate
from app.services.data_query_rewrite import (
    applyColumnMasks,
    injectRowPredicates,
    restrictProjectedColumns,
)

_DIALECT = "oracle"


def _parse(sql: str) -> exp.Expression:
    return parse_one(sql, read=_DIALECT)


def _refKeyOf(sql: str) -> tuple[str | None, str]:
    """从 SQL 推出 ``(owner, 表名)`` 字面形态（与改写层 key 同口径）。"""
    table = _parse(sql).find(exp.Table)
    assert table is not None
    return (table.db or None, table.name)


# ---------------------------------------------------------------------------
# 行级谓词
# ---------------------------------------------------------------------------


def test_no_predicates_returns_sql_unchanged() -> None:
    """无需注入谓词 ⇒ 原样返回（字节不变，避免无谓改写）。"""
    sql = "SELECT SUM(AMOUNT) FROM ORDERS"
    assert injectRowPredicates(sql, dialect=_DIALECT, predicatesByRef={}) == sql


def test_row_predicate_lands_on_source_before_aggregation() -> None:
    """行谓词进入与聚合同一个 SELECT 的 WHERE（聚合前生效）。"""
    sql = "SELECT SUM(AMOUNT) FROM ORDERS"
    predicate = RowPredicate(column="BUYER_CODE", operator="EQ", values=("BUYER_A",))
    out = injectRowPredicates(
        sql,
        dialect=_DIALECT,
        predicatesByRef={_refKeyOf(sql): (predicate,)},
    )

    tree = _parse(out)
    select = tree.find(exp.Select)
    assert select is not None
    where = select.args.get("where")
    assert where is not None, "谓词没有落到 WHERE"
    assert "BUYER_A" in out
    # 聚合仍在同一 SELECT（即谓词作用于聚合的输入行）。
    assert "SUM" in out.upper()


def test_row_predicate_uses_table_alias() -> None:
    """带别名时谓词限定到别名（否则多表 JOIN 会列名歧义）。"""
    sql = "SELECT SUM(o.AMOUNT) FROM ORDERS o"
    predicate = RowPredicate(column="BUYER_CODE", operator="IN", values=("A", "B"))
    out = injectRowPredicates(
        sql,
        dialect=_DIALECT,
        predicatesByRef={_refKeyOf(sql): (predicate,)},
    )
    tree = _parse(out)
    column = tree.find(exp.Column)
    assert column is not None
    assert column.table == "o"
    assert "IN" in out.upper()
    # IN 不得被误写成 NOT IN（回归：曾用 exp.Not(exp.In(...))）。
    assert "NOT IN" not in out.upper()


def test_multiple_predicates_are_anded() -> None:
    """同一资产多条谓词 ⇒ AND（全部生效）。"""
    sql = "SELECT ID FROM ORDERS"
    predicates = (
        RowPredicate(column="BUYER_CODE", operator="EQ", values=("BUYER_A",)),
        RowPredicate(column="STATUS", operator="NE", values=("CANCELLED",)),
    )
    out = injectRowPredicates(
        sql,
        dialect=_DIALECT,
        predicatesByRef={_refKeyOf(sql): predicates},
    )
    assert "BUYER_A" in out and "CANCELLED" in out
    upper = out.upper()
    assert " AND " in upper


def test_illegal_predicate_column_is_rejected() -> None:
    """谓词列名含运算符/空格 ⇒ 拒绝（不得拼进 SQL）。"""
    sql = "SELECT ID FROM ORDERS"
    predicate = RowPredicate(
        column="1=1 OR 1=1", operator="EQ", values=("x",)
    )
    with pytest.raises(TableAccessDenied):
        injectRowPredicates(
            sql,
            dialect=_DIALECT,
            predicatesByRef={_refKeyOf(sql): (predicate,)},
        )


# ---------------------------------------------------------------------------
# 列级投影
# ---------------------------------------------------------------------------


def test_star_expands_only_to_allowed_columns() -> None:
    """``SELECT *`` ⇒ 只展开授权列。"""
    sql = "SELECT * FROM ORDERS"
    out = restrictProjectedColumns(
        sql,
        dialect=_DIALECT,
        allowedColumnsByRef={_refKeyOf(sql): frozenset({"ID", "AMOUNT"})},
    )
    tree = _parse(out.sql)
    assert tree.find(exp.Star) is None, "星号未被展开"
    names = {column.name.upper() for column in tree.find_all(exp.Column)}
    assert {"ID", "AMOUNT"} <= names


def test_explicit_unauthorized_column_is_rejected() -> None:
    """显式引用未授权列 ⇒ 拒绝整条查询。"""
    sql = "SELECT SECRET FROM ORDERS"
    with pytest.raises(TableAccessDenied):
        restrictProjectedColumns(
            sql,
            dialect=_DIALECT,
            allowedColumnsByRef={_refKeyOf(sql): frozenset({"ID"})},
        )


def test_unauthorized_column_in_aggregate_is_rejected() -> None:
    """未授权列参与聚合 ⇒ 拒绝（聚合是典型侧信道）。"""
    sql = "SELECT SUM(SECRET) FROM ORDERS"
    with pytest.raises(TableAccessDenied):
        restrictProjectedColumns(
            sql,
            dialect=_DIALECT,
            allowedColumnsByRef={_refKeyOf(sql): frozenset({"ID"})},
        )


def test_unrestricted_table_keeps_star() -> None:
    """未配置允许列的表 ⇒ 不改变原投影。"""
    sql = "SELECT * FROM ORDERS"
    out = restrictProjectedColumns(
        sql,
        dialect=_DIALECT,
        allowedColumnsByRef={(_refKeyOf(sql)[0], "OTHER_TABLE"): frozenset({"ID"})},
    )
    assert out.sql == sql


# ---------------------------------------------------------------------------
# 结果层脱敏
# ---------------------------------------------------------------------------


def test_apply_column_masks_returns_new_rows_without_mutation() -> None:
    """脱敏返回**新对象**，入参行不变（不可变原则）。"""
    rows = [{"ID": 1, "SECRET": "raw"}]
    masked = applyColumnMasks(rows, frozenset({"SECRET"}))
    assert masked == [{"ID": 1, "SECRET": "***"}]
    assert rows == [{"ID": 1, "SECRET": "raw"}], "入参行被原地修改"


def test_apply_column_masks_keeps_null_and_empty() -> None:
    """空值不脱敏（保持原值，便于区分「无数据」与「被掩码」）。"""
    rows = [{"SECRET": None}, {"SECRET": ""}]
    assert applyColumnMasks(rows, frozenset({"SECRET"})) == rows
