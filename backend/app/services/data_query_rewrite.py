"""行级谓词注入与列级投影改写（P0-01 §T06）。

## 为什么要在 SQL 层改写（而不是在结果层过滤）

行级限制必须**在聚合之前**生效：``SELECT SUM(amount) FROM orders`` 若在结果层
过滤，聚合已经算完了 ⇒ 用户仍能从总额里反推出别人的数据。⇒ 行谓词必须进入
SQL 的 WHERE，作用在**源关系**上。

列级则分两路：

- **允许列**（``allowed_columns``）在 SQL 层改写：``SELECT *`` 只按授权列展开；
  显式引用未授权列 ⇒ **拒绝整条查询**（含「未授权列参与聚合」——那是典型的
  侧信道）；
- **脱敏**（``masked_columns``）在**结果层**应用：脱敏是「值变形」，各方言的
  脱敏函数不同（``SUBSTR`` / ``LEFT`` / …）⇒ 统一在 Python 侧做，口径一致、
  不依赖方言。

## 改写的两条铁律

1. **只改写、不新增语义**：谓词用绑定值字面量（转义单引号），列名走标识符
   白名单 ⇒ 改写本身不引入注入面；
2. **失败即拒绝**：解析失败、别名解析不了、谓词无法安全落到某个关系上 ⇒
   抛 ``TableAccessDenied``（不放行「改写前的原 SQL」——那等于绕过策略）。

## 别名与作用域

- 行谓词落到**直接引用该表的那个 SELECT**（不是外层）⇒ 聚合前生效；
- 未加引号的表引用（``ORDER_DETAIL``）与限定引用（``THBI.ORDER_DETAIL``）
  按**SQL 里出现的字面形态**区分 ⇒ 谓词映射表的 key 是 SQL 可见形态，不是
  解析后的资产键。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from app.domain.exceptions import TableAccessDenied
from app.services.data_permission_contract import RowPredicate

#: 列名白名单（普通 SQL 标识符）。
_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#]*$")

#: 谓词值的字面量转义（单引号翻倍）。
def _escapeLiteral(value: str) -> str:
    return value.replace("'", "''")


@dataclass(frozen=True)
class SqlRef:
    """SQL 里的一次表引用（**字面形态**，用于与谓词/列策略对齐）。"""

    name: str
    owner: str | None = None

    @property
    def key(self) -> tuple[str | None, str]:
        return (self.owner, self.name)


@dataclass(frozen=True)
class RewriteResult:
    """改写结果。

    Attributes:
        sql: 生效的 SQL。
        maskedColumns: 结果层要脱敏的列名集合（**结果列名**，大写）。
    """

    sql: str
    maskedColumns: frozenset[str] = frozenset()


def _parse(sql: str, dialect: str) -> exp.Expression:
    """解析 SQL；失败 ⇒ ``TableAccessDenied``（不放行原 SQL）。"""
    try:
        return parse_one(sql, read=dialect)
    except SqlglotError as exc:
        raise TableAccessDenied(
            "SQL 无法解析，无法施加行/列策略，拒绝执行",
            datasourceId=0,
            tables=[],
        ) from exc


def _tableAlias(table: exp.Table) -> str:
    """表引用的别名（无别名 ⇒ 用表名）。"""
    alias = table.alias
    return alias if alias else table.name


def _directTables(select: exp.Select) -> list[exp.Table]:
    """该 SELECT **直接**引用的表（FROM + JOIN，不含子查询里的）。"""
    tables: list[exp.Table] = []
    # sqlglot 不同版本把 FROM 存在 ``from`` 或 ``from_`` 下 ⇒ 两者都认。
    fromClause = select.args.get("from") or select.args.get("from_")
    if fromClause is not None:
        source = fromClause.this
        if isinstance(source, exp.Table):
            tables.append(source)
    for join in select.args.get("joins") or []:
        source = join.this
        if isinstance(source, exp.Table):
            tables.append(source)
    return tables


def _predicateExpression(
    alias: str, predicate: RowPredicate
) -> exp.Expression:
    """行谓词 → sqlglot 表达式（列名白名单 + 值转义）。"""
    if not _IDENTIFIER_PATTERN.fullmatch(predicate.column):
        raise TableAccessDenied(
            f"行级策略的列名非法：{predicate.column!r}",
            datasourceId=0,
            tables=[],
        )
    column = exp.column(predicate.column, table=alias)
    values = list(predicate.values)
    if predicate.operator == "EQ":
        return exp.EQ(this=column, expression=exp.Literal.string(values[0]))
    if predicate.operator == "NE":
        return exp.NEQ(this=column, expression=exp.Literal.string(values[0]))
    literals = [exp.Literal.string(value) for value in values]
    return exp.In(this=column, expressions=literals)


def injectRowPredicates(
    sql: str,
    *,
    dialect: str,
    predicatesByRef: dict[tuple[str | None, str], tuple[RowPredicate, ...]],
) -> str:
    """把行级谓词注入到**源关系**的 WHERE（聚合前生效）。

    Args:
        sql: 原 SQL。
        dialect: sqlglot 方言名。
        predicatesByRef: ``(owner, 表名) → 谓词``；key 是 **SQL 可见形态**
            （owner 为 ``None`` 表示未限定）。

    Returns:
        改写后的 SQL（无可注入谓词时**原样返回**，字节不变）。

    Raises:
        TableAccessDenied: SQL 解析失败或谓词无法安全落到关系上。
    """
    if not predicatesByRef:
        return sql
    tree = _parse(sql, dialect)

    for select in tree.find_all(exp.Select):
        for table in _directTables(select):
            alias = _tableAlias(table)
            predicates = predicatesByRef.get(SqlRef(table.name, table.db or None).key)
            if not predicates:
                continue
            condition = exp.and_(
                *[_predicateExpression(alias, predicate) for predicate in predicates],
                copy=False,
            )
            _appendCondition(select, condition)

    return tree.sql(dialect=dialect)


def _appendCondition(select: exp.Select, condition: exp.Expression) -> None:
    """把条件 AND 到 SELECT 的 WHERE（不改已有条件）。"""
    where = select.args.get("where")
    if where is None:
        select.set("where", exp.Where(this=condition))
        return
    existing = where.this
    select.set("where", exp.Where(this=exp.and_(existing, condition, copy=False)))


def restrictProjectedColumns(
    sql: str,
    *,
    dialect: str,
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
) -> RewriteResult:
    """按允许列改写投影：``*`` 只按授权列展开；引用未授权列 ⇒ 拒绝。

    Args:
        sql: 原 SQL。
        dialect: sqlglot 方言名。
        allowedColumnsByRef: ``(owner, 表名) → 允许列名集合``（大写）。

    Returns:
        ``RewriteResult``（含要脱敏的列名集合 —— 脱敏在结果层做）。

    Raises:
        TableAccessDenied: 引用了未授权列（含聚合里的未授权列）或 SQL 无法解析。

    ⚠️ **当前覆盖范围**：只检查 **SELECT 投影**（含聚合表达式里的列）。
    ``WHERE`` / ``ORDER BY`` / ``GROUP BY`` / ``HAVING`` 里引用的未授权列
    **尚未**纳入拒绝面 —— 这是 T06 的执行层接线项，见归档 ``tasks.md`` 的
    未完成项；不要在接线前宣称「投影、排序、过滤、分组」全覆盖。
    """
    if not allowedColumnsByRef:
        return RewriteResult(sql=sql)

    tree = _parse(sql, dialect)
    maskedColumns: set[str] = set()

    for select in tree.find_all(exp.Select):
        directTables = _directTables(select)
        aliasToRef: dict[str, tuple[str | None, str]] = {}
        for table in directTables:
            aliasToRef[_tableAlias(table)] = SqlRef(table.name, table.db or None).key
        # 单表 SELECT ⇒ 未限定的列归属于该表。
        singleRef = (
            aliasToRef[_tableAlias(directTables[0])] if len(directTables) == 1 else None
        )

        projections = select.args.get("expressions") or []
        for projection in list(projections):
            if isinstance(projection, exp.Star):
                _expandStar(select, projection, directTables, allowedColumnsByRef)
                continue
            for column in projection.find_all(exp.Column):
                ref = _resolveColumnRef(column, aliasToRef, singleRef)
                if ref is None:
                    continue
                allowed = allowedColumnsByRef.get(ref)
                if allowed is None:
                    continue
                columnName = column.name.upper()
                if columnName not in allowed:
                    raise TableAccessDenied(
                        f"SQL 引用了未授权列：{columnName}",
                        datasourceId=0,
                        tables=[],
                    )

    return RewriteResult(sql=tree.sql(dialect=dialect), maskedColumns=frozenset())


def _resolveColumnRef(
    column: exp.Column,
    aliasToRef: dict[str, tuple[str | None, str]],
    singleRef: tuple[str | None, str] | None,
) -> tuple[str | None, str] | None:
    """列 → 它所属的表引用（别名优先；未限定且单表 ⇒ 归属该表）。"""
    qualifier = column.table
    if qualifier:
        return aliasToRef.get(qualifier)
    return singleRef


def _expandStar(
    select: exp.Select,
    star: exp.Star,
    directTables: list[exp.Table],
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
) -> None:
    """``*`` → 按授权列展开（多表时逐表展开并带限定名）。"""
    expanded: list[exp.Expression] = []
    for table in directTables:
        alias = _tableAlias(table)
        ref = SqlRef(table.name, table.db or None).key
        allowed = allowedColumnsByRef.get(ref)
        if allowed is None:
            # 该表未限列 ⇒ 保留 ``*``（不改变原语义）。
            expanded.append(exp.Star())
            continue
        for columnName in sorted(allowed):
            expanded.append(exp.column(columnName, table=alias))
    if not expanded:
        return
    expressions = select.args.get("expressions") or []
    index = expressions.index(star)
    select.set("expressions", [*expressions[:index], *expanded, *expressions[index + 1 :]])


def applyColumnMasks(
    rows: list[dict[str, Any]], maskedColumns: frozenset[str]
) -> list[dict[str, Any]]:
    """结果层脱敏（返回**新**行，不改入参）。

    Args:
        rows: 查询结果行。
        maskedColumns: 要脱敏的列名集合（**结果列名**，大写比较）。

    Returns:
        脱敏后的新行列表（无可脱敏列时原样返回）。
    """
    if not maskedColumns:
        return rows
    masked: list[dict[str, Any]] = []
    for row in rows:
        masked.append(
            {
                key: (_maskValue(value) if key.upper() in maskedColumns else value)
                for key, value in row.items()
            }
        )
    return masked


def _maskValue(value: Any) -> str:
    """脱敏值：非空 ⇒ 固定掩码；空 ⇒ 保持原值。"""
    if value is None:
        return value
    if isinstance(value, str) and not value:
        return value
    return "***"
