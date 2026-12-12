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
  按 SQL 里出现的（限定, 名字）区分；名字按方言折叠后作为 key，与
  ``data_table_keys.extractReferencedRefs`` 产出的 ``TableRef`` 同口径 ⇒
  解析器可以把「资产键 → 策略」映射回 SQL 里的引用。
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

#: ``data_source.type`` → sqlglot 方言名（sqlglot 不认 ``postgresql``）。
_DIALECT_READS: dict[str, str] = {
    "oracle": "oracle",
    "mysql": "mysql",
    "postgres": "postgres",
    "postgresql": "postgres",
}


def _escapeLiteral(value: str) -> str:
    return value.replace("'", "''")


def _readDialect(dialect: str) -> str:
    """``data_source.type`` / sqlglot 方言名 → sqlglot ``read`` 方言名。"""
    key = (dialect or "").strip().lower()
    return _DIALECT_READS.get(key, key)


def _identifierKey(identifier: exp.Expression | None, read: str) -> str | None:
    """标识符 → 与目录/授权侧同口径的键（未加引号按方言折叠、加引号原样）。

    与 ``data_table_keys._identifierKey`` 逐字同口径：PG/MySQL 未加引号 → 小写，
    Oracle → 大写，加引号保留原拼写。这样改写层的表引用键能与
    ``extractReferencedRefs`` 产出的 ``TableRef``（同口径折叠）对齐。
    """
    if not isinstance(identifier, exp.Identifier):
        return identifier.name if identifier is not None else None
    if identifier.quoted:
        return identifier.name
    return identifier.name.upper() if read == "oracle" else identifier.name.lower()


def _tableRefKey(table: exp.Table, read: str) -> tuple[str | None, str]:
    """``exp.Table`` → ``(owner, 表名)``（已折叠）。"""
    name = _identifierKey(table.this, read) or table.name
    db = table.args.get("db")
    owner = _identifierKey(db, read) if db is not None else None
    return (owner, name)


def _generate(tree: exp.Expression, dialect: str) -> str:
    """按入参方言生成 SQL（与 ``_parse`` 使用同一方言名）。"""
    return tree.sql(dialect=_readDialect(dialect))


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
        return parse_one(sql, read=_readDialect(dialect))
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
    read = _readDialect(dialect)
    tree = _parse(sql, dialect)

    for select in tree.find_all(exp.Select):
        for table in _directTables(select):
            alias = _tableAlias(table)
            refKey = _tableRefKey(table, read)
            predicates = predicatesByRef.get(refKey)
            if not predicates:
                continue
            condition = exp.and_(
                *[_predicateExpression(alias, predicate) for predicate in predicates],
                copy=False,
            )
            _appendCondition(select, condition)

    return _generate(tree, dialect)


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
    maskedColumnsByRef: dict[tuple[str | None, str], frozenset[str]] | None = None,
) -> RewriteResult:
    """按允许列 / 脱敏规则改写并校验整条 SELECT。

    覆盖：

    - **投影**（含聚合/派生表达式）：引用未授权列 ⇒ 拒绝；
    - **WHERE / GROUP BY / HAVING / ORDER BY / JOIN ON**：引用未授权列 ⇒ 拒绝
      （排序/过滤/分组都是侧信道，不能只在投影上拦）；
    - **星号展开**：``*`` / ``t.*`` 只展开授权列；
    - **脱敏结果名**：返回结果层要脱敏的输出列名（大写）。显式投影把脱敏列
      别名成别的名字、或用表达式改写脱敏列 ⇒ 拒绝（无法保证脱敏后值不泄漏）。

    Args:
        sql: 原 SQL。
        dialect: sqlglot 方言名（``oracle`` / ``mysql`` / ``postgres``，或
            ``postgresql`` —— 内部映射）。
        allowedColumnsByRef: ``(owner, 表名) → 允许列名集合``（大写）。
        maskedColumnsByRef: ``(owner, 表名) → 脱敏列名集合``（大写）。

    Returns:
        ``RewriteResult``（``maskedColumns`` 是**结果列名**，供结果层脱敏）。

    Raises:
        TableAccessDenied: 引用了未授权列（含聚合/排序/过滤/分组/ON）或 SQL 无法解析。
    """
    maskedColumnsByRef = maskedColumnsByRef or {}
    if not allowedColumnsByRef and not maskedColumnsByRef:
        return RewriteResult(sql=sql)

    read = _readDialect(dialect)
    tree = _parse(sql, dialect)
    resultMasks: set[str] = set()

    for select in tree.find_all(exp.Select):
        directTables = _directTables(select)
        aliasToRef: dict[str, tuple[str | None, str]] = {}
        for table in directTables:
            aliasToRef[_tableAlias(table)] = _tableRefKey(table, read)
        # 单表 SELECT ⇒ 未限定的列归属于该表。
        singleRef = (
            aliasToRef[_tableAlias(directTables[0])] if len(directTables) == 1 else None
        )

        projections = list(select.args.get("expressions") or [])
        projectionAliases = {
            projection.alias.upper()
            for projection in projections
            if projection.alias
        }
        for projection in projections:
            starTarget = _starTargetOf(projection)
            if starTarget is not None:
                _expandStar(
                    select,
                    projection,
                    starTarget,
                    directTables,
                    allowedColumnsByRef,
                    maskedColumnsByRef,
                    resultMasks,
                    read,
                )
                continue
            for column in _columnsOfNode(projection, select):
                ref = _resolveColumnRef(column, aliasToRef, singleRef)
                if ref is None:
                    continue
                _checkColumnAllowed(column, ref, allowedColumnsByRef)
                _checkMaskedProjection(
                    projection,
                    column,
                    ref,
                    maskedColumnsByRef,
                    resultMasks,
                )

        _checkClauseColumns(
            select,
            aliasToRef=aliasToRef,
            singleRef=singleRef,
            allowedColumnsByRef=allowedColumnsByRef,
            projectionAliases=projectionAliases,
        )

    return RewriteResult(
        sql=_generate(tree, dialect), maskedColumns=frozenset(resultMasks)
    )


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


def _columnsOfNode(
    node: exp.Expression, select: exp.Select
) -> list[exp.Column]:
    """该节点里**属于本 SELECT**的列（跳过子查询内部的列）。

    子查询由外层 ``find_all(exp.Select)`` 单独处理；若在外层子句里把子查询的
    列也按外层别名归属，会张冠李戴（误拒或误放）。
    """
    return [
        column
        for column in node.find_all(exp.Column)
        if column.find_ancestor(exp.Select) is select
    ]


def _checkColumnAllowed(
    column: exp.Column,
    ref: tuple[str | None, str],
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
) -> None:
    """该列若属于「已限列」的表 ⇒ 必须在允许集内。"""
    allowed = allowedColumnsByRef.get(ref)
    if allowed is None:
        return
    columnName = column.name.upper()
    if columnName not in allowed:
        raise TableAccessDenied(
            f"SQL 引用了未授权列：{columnName}",
            datasourceId=0,
            tables=[],
        )


def _checkMaskedProjection(
    projection: exp.Expression,
    column: exp.Column,
    ref: tuple[str | None, str],
    maskedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
    resultMasks: set[str],
) -> None:
    """脱敏列只能以「原名列」形式输出；别名/表达式改写 ⇒ 拒绝。"""
    masked = maskedColumnsByRef.get(ref)
    if not masked:
        return
    columnName = column.name.upper()
    if columnName not in masked:
        return
    if not (isinstance(projection, exp.Column) and projection is column):
        raise TableAccessDenied(
            f"脱敏列被表达式或别名改写，无法保证脱敏：{columnName}",
            datasourceId=0,
            tables=[],
        )
    alias = projection.alias
    if alias and alias.upper() != columnName:
        raise TableAccessDenied(
            f"脱敏列被别名改写，无法保证脱敏：{columnName}",
            datasourceId=0,
            tables=[],
        )
    resultMasks.add(columnName)


def _checkClauseColumns(
    select: exp.Select,
    *,
    aliasToRef: dict[str, tuple[str | None, str]],
    singleRef: tuple[str | None, str] | None,
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
    projectionAliases: set[str],
) -> None:
    """校验 WHERE / GROUP BY / HAVING / ORDER BY / JOIN ON 的列授权。

    ORDER BY / GROUP BY / HAVING 允许引用**投影别名**（如
    ``SELECT SUM(AMOUNT) AS total ... ORDER BY total``）⇒ 这些位置跳过别名，
    否则会把输出名误当成物理列。WHERE 不允许别名，故不跳过。
    """
    if not allowedColumnsByRef:
        return
    clauseNodes: list[tuple[exp.Expression, bool]] = []
    where = select.args.get("where")
    if where is not None:
        clauseNodes.append((where, False))
    for key in ("group", "having", "order", "qualify"):
        node = select.args.get(key)
        if node is not None:
            clauseNodes.append((node, True))
    for join in select.args.get("joins") or []:
        on = join.args.get("on")
        if on is not None:
            clauseNodes.append((on, False))

    for node, aliasAllowed in clauseNodes:
        for column in _columnsOfNode(node, select):
            if aliasAllowed and not column.table and column.name.upper() in projectionAliases:
                continue
            ref = _resolveColumnRef(column, aliasToRef, singleRef)
            if ref is None:
                continue
            _checkColumnAllowed(column, ref, allowedColumnsByRef)


def _starTargetOf(
    projection: exp.Expression,
) -> tuple[str | None, exp.Expression] | None:
    """识别星号投影：``*`` ⇒ ``(None, star)``；``t.*`` ⇒ ``(t, column)``。"""
    if isinstance(projection, exp.Star):
        return (None, projection)
    if isinstance(projection, exp.Column) and isinstance(projection.this, exp.Star):
        return (projection.table or None, projection)
    return None


def _expandStar(
    select: exp.Select,
    projection: exp.Expression,
    starTarget: tuple[str | None, exp.Expression],
    directTables: list[exp.Table],
    allowedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
    maskedColumnsByRef: dict[tuple[str | None, str], frozenset[str]],
    resultMasks: set[str],
    read: str,
) -> None:
    """星号 → 按授权列展开；未限列表保留星号，但其脱敏列加入结果脱敏集。"""
    qualifier, starNode = starTarget
    if qualifier is None:
        targets = list(directTables)
    else:
        targets = [
            table for table in directTables if _tableAlias(table) == qualifier
        ]
        if not targets:
            # 限定符来自子查询/CTE 别名 ⇒ 不是直接表引用，原样保留。
            return

    anyRestricted = any(
        allowedColumnsByRef.get(_tableRefKey(table, read)) is not None
        for table in targets
    )
    if not anyRestricted and qualifier is None:
        # 全部未限列 ⇒ 保留 ``*``（语义不变），仅登记脱敏列的输出名。
        for table in targets:
            resultMasks.update(
                maskedColumnsByRef.get(_tableRefKey(table, read), frozenset())
            )
        return
    if not anyRestricted:
        ref = _tableRefKey(targets[0], read)
        resultMasks.update(maskedColumnsByRef.get(ref, frozenset()))
        return

    expanded: list[exp.Expression] = []
    for table in targets:
        alias = _tableAlias(table)
        ref = _tableRefKey(table, read)
        allowed = allowedColumnsByRef.get(ref)
        if allowed is None:
            # 未限列的表：若整体要展开（因为同 SELECT 有其它受限表），
            # 用 ``alias.*`` 保留其全部列，避免被其它表的列清单裁剪。
            expanded.append(exp.column(exp.Star(), table=alias))
            resultMasks.update(maskedColumnsByRef.get(ref, frozenset()))
            continue
        for columnName in sorted(allowed):
            expanded.append(exp.column(columnName, table=alias))
        resultMasks.update(
            columnName
            for columnName in maskedColumnsByRef.get(ref, frozenset())
            if columnName in allowed
        )

    if not expanded:
        return
    expressions = select.args.get("expressions") or []
    index = expressions.index(starNode)
    select.set(
        "expressions", [*expressions[:index], *expanded, *expressions[index + 1 :]]
    )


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
