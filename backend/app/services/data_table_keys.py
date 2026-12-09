"""数据表权限的共享纯函数：表名归一、授权集归并、SQL 表抽取（迁移 0201）。

**口径单一来源**：``normalizeTableName`` 必须与 ``schema_table_index.buildSchemaTableIndex``
的 key 形态一致（裸名 ∪ owner 限定名、``.upper()``、脏值跳过）。索引的裸名 key 经
归一后不变；owner 限定名 key（``OWNER.TABLE``）经归一后落回裸名 —— 授权表集合与
召回过滤/漂移检测因此同口径，不会出现「授权了却匹配不上」的静默漏权。

``extractReferencedTables`` 是执行层表级守卫（Task 3）的输入：

- ``sqlglot.parse_one(sql, read=dialect)`` → ``find_all(exp.Table)``；
- **CTE 别名排除**：``WITH x AS (...)`` 里的 ``x`` 不是表，从 ``exp.CTE.alias``
  收集后跳过**无 schema/catalog 限定**的同名 ``exp.Table``（带限定的同名节点
  仍是真实表，不得误排）；
- **三段式** ``db.schema.table`` 取 ``schema.table`` 两段参与归一（``db`` 段不参与，
  因 Oracle 无跨库；归一取最后一段，故结果为裸表名）；
- **解析失败 / 方言不支持 ⇒ fail-closed**：抛 ``TableAclUnavailable``。绝不返回
  空集 —— 空集在守卫语义里等于「没有引用任何表」⇒ 放行越权。
"""

from __future__ import annotations

from collections.abc import Iterable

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

    ``None``（即 ``table_name IS NULL``）出现一次即 ``full_access=True``；此时表名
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


def extractReferencedTables(sql: str, dialect: str) -> frozenset[str]:
    """抽取 SQL 引用的业务表（归一后的裸名大写集合）。

    Args:
        sql: 待执行的只读 SQL。
        dialect: ``data_source.type``（oracle/mysql/postgresql）或 sqlglot 方言名
            （oracle/mysql/postgres），大小写不敏感。

    Raises:
        TableAclUnavailable: 方言不支持或 SQL 无法解析（fail-closed，不得放行）。
    """
    read = _sqlglotRead(dialect)
    try:
        expression = parse_one(sql, read=read)
    except SqlglotError as exc:
        raise TableAclUnavailable(
            f"SQL 无法按 {read} 方言解析，拒绝表权限判定（fail-closed）"
        ) from exc

    cteNames = {
        cte.alias.upper()
        for cte in expression.find_all(exp.CTE)
        if cte.alias
    }

    referenced: set[str] = set()
    for table in expression.find_all(exp.Table):
        name = table.name
        if not name:
            continue
        # 无 schema/catalog 限定且与 CTE 别名同名 ⇒ 这是对 CTE 的引用，不是表。
        if not table.db and not table.catalog and name.upper() in cteNames:
            continue
        rawName = f"{table.db}.{name}" if table.db else name
        normalized = normalizeTableName(rawName)
        if normalized is not None:
            referenced.add(normalized)
    return frozenset(referenced)
