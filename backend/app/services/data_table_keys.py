"""数据表权限的共享纯函数：表名归一、授权集归并、SQL 表抽取（迁移 0201）。

**口径单一来源**：``normalizeTableName`` 必须与 ``schema_table_index.buildSchemaTableIndex``
的 key 形态一致（裸名 ∪ owner 限定名、``.upper()``、脏值跳过）。索引的裸名 key 经
归一后不变；owner 限定名 key（``OWNER.TABLE``）经归一后落回裸名 —— 授权表集合与
召回过滤/漂移检测因此同口径，不会出现「授权了却匹配不上」的静默漏权。

``extractReferencedTables`` 是执行层表级守卫（Task 3）的输入：

- ``sqlglot.parse_one(sql, read=dialect)`` → ``find_all(exp.Table)``；
- **CTE 别名排除（作用域 + 引号感知）**：只跳过**在该位置确实可见**的 CTE 引用。
  ⚠️ 绝不全局收集别名后按 ``.upper()`` 一刀切 —— 那会把「同名真实表」也排掉：
  - ``WITH menu_config AS (SELECT * FROM menu_config) SELECT * FROM menu_config``：
    PG 非递归 CTE 在其自身 body 内**不可见** ⇒ body 内的 ``menu_config`` 是真实表，
    外层才是 CTE；全局排除会返回空集 ⇒ 守卫误放行（授权绕过）。
  - ``WITH "MENU_CONFIG" AS (...) SELECT * FROM menu_config``：PG 未加引号标识符
    折叠为小写，与带引号的大写 CTE 不同名 ⇒ 外层引用是真实表。
  - 规则：CTE body 内可见 = 外层可见 ∪ 本条 WITH 中**更早**定义的别名（递归
    ``WITH RECURSIVE`` 额外含自身）；主查询可见 = 外层可见 ∪ 全部别名。比较按
    方言折叠（PG/MySQL 未引号→小写、Oracle→大写；带引号保留原样）。
  - **保守兜底**：无法证明是 CTE 引用的一律**保留**在抽取集合（宁可误拒，不可漏放）。
- **三段式** ``db.schema.table`` 取 ``schema.table`` 两段参与归一（``db`` 段不参与，
  因 Oracle 无跨库；归一取最后一段，故结果为裸表名）；
- **解析失败 / 方言不支持 ⇒ fail-closed**：抛 ``TableAclUnavailable``。绝不返回
  空集 —— 空集在守卫语义里等于「没有引用任何表」⇒ 放行越权。

## owner 感知的引用（P0-01 §T04 新增）

``extractReferencedRefs`` 在同一套 CTE 作用域判定之上**额外保留 owner/schema
限定**（``OWNER.TABLE`` 的 ``OWNER``）⇒ 结构化资产键（``data_asset_key``）得以
区分「同名的不同 owner 表」。裸名投影 ``extractReferencedTables`` 与旧行为
**逐字一致**（同一套遍历 ⇒ 不可能漂移）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from app.domain.exceptions import TableAclUnavailable

#: ``data_source.type``（或直接给 sqlglot 方言名）→ ``parse_one(read=...)``。
#: sqlglot 的 PG 方言名是 ``postgres``，不认 ``postgresql`` ⇒ 必须显式映射。
_DIALECT_READS: dict[str, str] = {
    "oracle": "oracle",
    "mysql": "mysql",
    "postgres": "postgres",
    "postgresql": "postgres",
}

_QUOTE_PAIRS: dict[str, str] = {'"': '"', "`": "`", "[": "]"}


@dataclass(frozen=True)
class TableRef:
    """SQL 里的一次真实表引用（**已按方言折叠**，保留 owner/schema 限定）。

    Attributes:
        name: 表名 —— 已按方言折叠成「数据库实际解析出的名字」
            （未加引号 ⇒ PG/MySQL 小写、Oracle 大写；加引号 ⇒ 原样）。
        owner: schema/owner 限定（同样已折叠）；无限定 ⇒ ``None``。
        catalog: 三段式的首段（``db.schema.table`` 的 ``db``）；无 ⇒ ``None``。
        rawName: 表名的原始拼写（诊断用）。
        rawOwner: owner 的原始拼写（诊断用）。
    """

    name: str
    owner: str | None = None
    catalog: str | None = None
    rawName: str = ""
    rawOwner: str | None = None


def _unquote(segment: str) -> str:
    """去掉一段标识符外层的 SQL 引号（``"x"`` / `` `x` `` / ``[x]``）。"""
    segment = segment.strip()
    if len(segment) >= 2:
        closing = _QUOTE_PAIRS.get(segment[0])
        if closing is not None and segment[-1] == closing:
            return segment[1:-1].strip()
    return segment


def normalizeTableName(raw: str | None) -> str | None:
    """``'MAIN_DATA.PORDER'`` / ``'porder'`` / ``'"POrder"'`` → ``'PORDER'``；脏值 → None。

    规则与 ``buildSchemaTableIndex`` 同口径：去外层引号、去空白、取点号最后一段、
    ``.upper()``。空值 / 空白 / 只剩分隔符或引号 ⇒ ``None``（脏值跳过）。
    """
    if not raw or not raw.strip():
        return None
    lastSegment = _unquote(raw.strip().rsplit(".", 1)[-1])
    if not lastSegment:
        return None
    return lastSegment.upper()


def normalizeGrantSet(grants: Iterable[str | None]) -> tuple[frozenset[str], bool]:
    """授权行 → ``(表名集合, 是否全表)``。

    ``None``（即 ``table_name IS NULL``）出现一次即 ``fullAccess=True``；此时表名
    集合恒为空集（全表覆盖一切，再枚举表名无意义）。空集且无 ``None`` ⇒
    ``(frozenset(), False)``，语义是「该主体在该源没有任何表权限」——这是
    ``table_acl_enabled=true`` 时的 fail-closed 起点，**不是**全开。
    """
    rawGrants = list(grants)
    if any(grant is None for grant in rawGrants):
        return frozenset(), True
    normalized = (normalizeTableName(grant) for grant in rawGrants)
    return frozenset(name for name in normalized if name is not None), False


def _sqlglotRead(dialect: str) -> str:
    """把 ``data_source.type`` / sqlglot 方言名映射为 ``parse_one`` 的 ``read``。"""
    key = (dialect or "").strip().lower()
    read = _DIALECT_READS.get(key)
    if read is None:
        raise TableAclUnavailable(
            f"不支持的数据源方言 {dialect!r}，无法抽取 SQL 引用表（fail-closed）"
        )
    return read


def _foldUnquoted(name: str, read: str) -> str:
    """未加引号标识符按方言折叠成 DB 实际解析的名字。

    PG/MySQL：未加引号标识符折叠为小写；Oracle：折叠为大写。带引号标识符保留原样
    （见 ``_identifierKey``），因此 ``"MENU_CONFIG"`` 与未引号 ``menu_config``
    在 PG 上是**不同**的名字（前者是 CTE，后者是真实表）。
    """
    return name.upper() if read == "oracle" else name.lower()


def _identifierKey(identifier: exp.Expression | None, read: str) -> str | None:
    """标识符 → 大小写/引号感知的比较键；非 Identifier 返回 None（保守保留）。"""
    if not isinstance(identifier, exp.Identifier):
        return None
    if identifier.quoted:
        return identifier.name
    return _foldUnquoted(identifier.name, read)


def _cteAliasKey(cte: exp.CTE, read: str) -> str | None:
    alias = cte.args.get("alias")
    return _identifierKey(getattr(alias, "this", None), read)


def _recordTable(
    table: exp.Table,
    visibleCteKeys: frozenset[str],
    read: str,
    referenced: set[str],
    refs: set[TableRef] | None = None,
) -> None:
    """记录一个 ``exp.Table``；只有**证明确属可见 CTE 引用**时才排除。

    带 schema/catalog 限定的引用不可能是 CTE（CTE 名不可限定）⇒ 一定是真实表。
    无限定但无法证明是 CTE（引号/大小写不匹配、别名不在当前作用域）⇒ 保守保留。

    ⚠️ **空表名 ⇒ fail-closed**（复审 HIGH）：``dblink(...)`` / ``TABLE(func)``
    这类函数式表源在 sqlglot 里也是 ``exp.Table`` 但 ``name == ""`` ⇒ 无法证明
    它引用了哪些真实表（函数内部可能读任意表）。此前静默跳过 ⇒ 引用集合为空
    ⇒ 守卫 ``referenced ⊆ granted`` 恒真 ⇒ 放行越权。宁可误拒，不可漏放。
    """
    name = table.name
    if not name:
        raise TableAclUnavailable(
            "SQL 含无法解析的表引用（函数式/空表名），拒绝表权限判定（fail-closed）"
        )
    if not table.db and not table.catalog:
        key = _identifierKey(table.this, read)
        if key is not None and key in visibleCteKeys:
            return  # 该位置可见的 CTE 引用，不是真实表
    rawName = f"{table.db}.{name}" if table.db else name
    normalized = normalizeTableName(rawName)
    if normalized is not None:
        referenced.add(normalized)
    if refs is not None:
        # 引用侧按方言折叠（未加引号 ⇒ PG/MySQL 小写、Oracle 大写；加引号 ⇒ 原样）。
        # 折叠后即「数据库实际解析出的名字」⇒ 与目录（字面拼写）逐字可比。
        nameKey = _identifierKey(table.this, read) or name
        ownerKey = _identifierKey(table.args.get("db"), read) if table.db else None
        refs.add(
            TableRef(
                name=nameKey,
                owner=ownerKey,
                catalog=_unquote(table.catalog) if table.catalog else None,
                rawName=name,
                rawOwner=_unquote(table.db) if table.db else None,
            )
        )


def _collectReferenced(
    node: exp.Expression,
    visibleCteKeys: frozenset[str],
    read: str,
    referenced: set[str],
    refs: set[TableRef] | None = None,
) -> None:
    """按作用域递归遍历 AST，收集真实表引用。

    CTE 可见性规则（与 PG/Oracle/MySQL 一致）：
    - CTE **body** 内：外层可见 + 本 WITH 中**更早**定义的别名；
      ``WITH RECURSIVE`` 额外含自身（否则非递归 CTE 在自身 body 内不可见，
      同名引用是真实表 —— 这正是必须按作用域排除的原因）；
    - **主查询**内：外层可见 + 本 WITH 的全部别名；
    - 子查询/嵌套查询继承所在作用域的可见集。
    """
    withNode = node.args.get("with_") or node.args.get("with")
    if isinstance(withNode, exp.With):
        ctes = [item for item in withNode.expressions if isinstance(item, exp.CTE)]
        isRecursive = bool(withNode.args.get("recursive"))
        earlierKeys: set[str] = set()
        for cte in ctes:
            bodyVisible = visibleCteKeys | earlierKeys
            aliasKey = _cteAliasKey(cte, read)
            if isRecursive and aliasKey is not None:
                bodyVisible = bodyVisible | {aliasKey}
            _collectReferenced(cte.this, frozenset(bodyVisible), read, referenced, refs)
            if aliasKey is not None:
                earlierKeys.add(aliasKey)
        mainVisible = frozenset(visibleCteKeys | earlierKeys)
        for child in node.iter_expressions():
            if child is withNode:
                continue
            _collectReferenced(child, mainVisible, read, referenced, refs)
        return
    if isinstance(node, exp.Table):
        _recordTable(node, visibleCteKeys, read, referenced, refs)
        return
    for child in node.iter_expressions():
        _collectReferenced(child, visibleCteKeys, read, referenced, refs)


def _parseSql(sql: str, dialect: str) -> tuple[exp.Expression, str]:
    """解析 SQL → (AST, 方言)。解析失败 ⇒ fail-closed 抛 ``TableAclUnavailable``。"""
    read = _sqlglotRead(dialect)
    try:
        expression = parse_one(sql, read=read)
    except SqlglotError as exc:
        raise TableAclUnavailable(
            f"SQL 无法按 {read} 方言解析，拒绝表权限判定（fail-closed）"
        ) from exc
    return expression, read


def extractReferencedTables(sql: str, dialect: str) -> frozenset[str]:
    """抽取 SQL 引用的业务表（归一后的裸名大写集合）。

    Args:
        sql: 待执行的只读 SQL。
        dialect: ``data_source.type``（oracle/mysql/postgresql）或 sqlglot 方言名
            （oracle/mysql/postgres），大小写不敏感。

    Raises:
        TableAclUnavailable: 方言不支持或 SQL 无法解析（fail-closed，不得放行）。
    """
    expression, read = _parseSql(sql, dialect)
    referenced: set[str] = set()
    _collectReferenced(expression, frozenset(), read, referenced)
    return frozenset(referenced)


def extractReferencedRefs(sql: str, dialect: str) -> frozenset[TableRef]:
    """抽取 SQL 引用的**真实表**（保留 owner/schema 限定）。

    与 ``extractReferencedTables`` **共用同一套 CTE 作用域遍历** ⇒ 两者不可能
    漂移；差别只在「是否保留 owner 限定」。

    Raises:
        TableAclUnavailable: 方言不支持或 SQL 无法解析（fail-closed）。
    """
    expression, read = _parseSql(sql, dialect)
    referenced: set[str] = set()
    refs: set[TableRef] = set()
    _collectReferenced(expression, frozenset(), read, referenced, refs)
    return frozenset(refs)
