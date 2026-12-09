"""数据表权限：表名归一 / 授权集归并 / SQL 表抽取纯函数（迁移 0201 配套）。

**不变量（本测试存在的理由）**：

1. ``normalizeTableName`` 的口径必须与 ``buildSchemaTableIndex`` 的 key 形态一致
   —— 后者是仓内「本体 source_table ↔ schema_cache」匹配的**唯一实现**。若这里
   自造一套（例如保留 owner 限定名、或不做 ``.upper()``），授权表集合就会与召回
   过滤/漂移检测的口径分叉，出现「授权了却匹配不上」的静默漏权。故用同一份
   ``schema_data`` 做交叉断言：索引里的每个 key 经归一后都必须落回裸名 key 集合。
2. ``extractReferencedTables`` 是执行层表级守卫的输入。CTE 别名 / 三段式 / 引号
   处理错一个，守卫就会把「引用了禁表」的 SQL 当成「只引用 CTE」放行（越权）。
3. 解析失败必须 **fail-closed**：抛 ``TableAclUnavailable``，绝不返回空集
   （空集在守卫语义里等价于「没有引用任何表」⇒ 放行）。
"""

from __future__ import annotations

import pytest

from app.domain.exceptions import TableAclUnavailable
from app.services.data_table_keys import (
    extractReferencedTables,
    normalizeGrantSet,
    normalizeTableName,
)
from app.services.schema_table_index import buildSchemaTableIndex

# ---------------------------------------------------------------------------
# normalizeTableName
# ---------------------------------------------------------------------------


def test_normalize_table_name_handles_owner_and_quotes() -> None:
    assert normalizeTableName('MAIN_DATA.PORDER') == 'PORDER'
    assert normalizeTableName('"POrder"') == 'PORDER'
    assert normalizeTableName('  porder ') == 'PORDER'
    assert normalizeTableName('') is None


def test_normalize_table_name_handles_qualified_quoted_identifier() -> None:
    assert normalizeTableName('"MAIN_DATA"."POrder"') == 'PORDER'
    assert normalizeTableName('main_data.porder') == 'PORDER'


def test_normalize_table_name_handles_mysql_backtick() -> None:
    assert normalizeTableName('`db`.`porder`') == 'PORDER'
    assert normalizeTableName('`POrder`') == 'PORDER'


def test_normalize_table_name_rejects_dirty_values() -> None:
    assert normalizeTableName(None) is None  # type: ignore[arg-type]
    assert normalizeTableName('   ') is None
    # 只由分隔符/引号组成 ⇒ 取不到最后一段
    assert normalizeTableName('db.') is None
    assert normalizeTableName('""') is None


def test_normalize_matches_schema_table_index_key_shape() -> None:
    """交叉断言：``normalizeTableName`` 的输出必须与 ``buildSchemaTableIndex`` 同一口径。

    - 索引的裸名 key（``PRECEIPT``）经归一必须**不变**；
    - 索引的 owner 限定名 key（``ZJTH.PRECEIPT``）经归一必须落回裸名 key 集合。
    """
    schemaData = [
        {"table_name": "PRECEIPT", "owner": "ZJTH", "columns": []},
        {"table_name": "porder", "owner": "zjth", "columns": []},
        {"table_name": "BPSUPPLIER", "columns": []},
        {"table_name": "", "columns": []},  # 脏行由 buildSchemaTableIndex 跳过
    ]
    index = buildSchemaTableIndex(schemaData)

    for bareName in index.bareNames:
        assert normalizeTableName(bareName) == bareName

    for qualifiedName in index.qualifiedNames:
        normalized = normalizeTableName(qualifiedName)
        assert normalized is not None
        assert normalized in index.bareNames, (
            f"限定名 {qualifiedName!r} 归一后 {normalized!r} 不在裸名 key 集合中"
        )

    # 反向：由原始 schema 行经归一得到的裸名集合，必须与索引的裸名 key 集合相等
    # （spec §6.1「key 集合互相包含」）。缺这一向只钉住「索引 → 归一」，钉不住
    # 「schema_data 里有、索引却没登记」的偏移。
    normalizedFromRows = {
        name
        for row in schemaData
        if (name := normalizeTableName(row.get("table_name"))) is not None
    }
    assert normalizedFromRows == index.bareNames

    for row in schemaData:
        owner = row.get("owner")
        tableName = row.get("table_name")
        if not owner or not tableName:
            continue
        # owner 限定名与裸名归一后必须一致（限定名只影响索引 key，不改变表身份）
        assert normalizeTableName(f"{owner}.{tableName}") == normalizeTableName(tableName)


# ---------------------------------------------------------------------------
# normalizeGrantSet
# ---------------------------------------------------------------------------


def test_normalize_grant_set_returns_tables_and_not_full() -> None:
    tables, fullAccess = normalizeGrantSet(['MAIN_DATA.PORDER', 'bpsupplier', 'BPSUPPLIER'])
    assert tables == frozenset({'PORDER', 'BPSUPPLIER'})
    assert fullAccess is False


def test_normalize_grant_set_none_means_full_access() -> None:
    tables, fullAccess = normalizeGrantSet(['PORDER', None])
    assert tables == frozenset()
    assert fullAccess is True


def test_normalize_grant_set_empty_is_not_full_access() -> None:
    tables, fullAccess = normalizeGrantSet([])
    assert tables == frozenset()
    assert fullAccess is False


def test_normalize_grant_set_skips_dirty_values() -> None:
    tables, fullAccess = normalizeGrantSet(['', '   ', 'porder'])
    assert tables == frozenset({'PORDER'})
    assert fullAccess is False


# ---------------------------------------------------------------------------
# extractReferencedTables
# ---------------------------------------------------------------------------


def test_extract_referenced_tables_excludes_cte_and_alias() -> None:
    sql = "WITH x AS (SELECT * FROM PORDER) SELECT * FROM x JOIN BPSUPPLIER s ON s.id = x.sid"
    assert extractReferencedTables(sql, 'oracle') == frozenset({'PORDER', 'BPSUPPLIER'})


# --- CTE 作用域 / 引号感知（授权绕过回归：真实表绝不能被误排成空集） ---


def test_extract_keeps_real_table_in_non_recursive_cte_self_reference() -> None:
    """PG 非递归 CTE 在自身 body 内不可见 ⇒ 内层同名引用是**真实表**。

    若按全局别名排除，两处同名节点都会被跳过 ⇒ 空集 ⇒ 守卫 ``referenced ⊆ granted``
    恒真 ⇒ 未授权读取真实表被放行。这是本组用例存在的理由。
    """
    sql = (
        "WITH menu_config AS (SELECT count(*) AS c FROM menu_config) "
        "SELECT * FROM menu_config"
    )
    assert extractReferencedTables(sql, 'postgres') == frozenset({'MENU_CONFIG'})


def test_extract_keeps_real_table_when_quoted_cte_case_differs() -> None:
    """带引号 ``"MENU_CONFIG"`` 与未引号 ``menu_config`` 在 PG 上不同名。

    CTE 名是大写（带引号），外层未引号引用折叠成小写 ⇒ 后者解析到真实表。
    """
    sql = 'WITH "MENU_CONFIG" AS (SELECT 1 AS id) SELECT count(*) FROM menu_config'
    assert extractReferencedTables(sql, 'postgres') == frozenset({'MENU_CONFIG'})


def test_extract_excludes_cte_matching_quoted_lower_case_alias() -> None:
    """对照用例：带引号的小写 CTE 名与未引号引用**确实**同名 ⇒ 应排除。"""
    sql = 'WITH "menu_config" AS (SELECT 1 AS id) SELECT count(*) FROM menu_config'
    assert extractReferencedTables(sql, 'postgres') == frozenset()


def test_extract_handles_multi_cte_order_and_nesting() -> None:
    """多 CTE：后定义的 body 可见先定义的别名；主查询可见全部别名。"""
    sql = (
        "WITH a AS (SELECT * FROM PORDER), "
        "b AS (SELECT * FROM a JOIN BPSUPPLIER s ON s.id = a.id) "
        "SELECT * FROM b JOIN COMPONENT c ON c.id = b.id"
    )
    assert extractReferencedTables(sql, 'postgres') == frozenset(
        {'PORDER', 'BPSUPPLIER', 'COMPONENT'}
    )


def test_extract_shadowing_cte_keeps_real_table_in_its_body() -> None:
    """CTE 遮蔽真实表：body 内的引用是真表，外层的同名引用才是 CTE。"""
    sql = "WITH PORDER AS (SELECT * FROM PORDERQ) SELECT * FROM PORDER"
    assert extractReferencedTables(sql, 'postgres') == frozenset({'PORDERQ'})


def test_extract_recursive_cte_self_reference_is_cte_not_table() -> None:
    """``WITH RECURSIVE`` 的自身引用是 CTE（可见），不应产出真实表。"""
    sql = "WITH RECURSIVE x AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM x) SELECT * FROM x"
    assert extractReferencedTables(sql, 'postgres') == frozenset()


def test_extract_referenced_tables_parses_three_part() -> None:
    assert extractReferencedTables('SELECT * FROM db.main.PORDER', 'postgres') == frozenset({'PORDER'})


def test_extract_referenced_tables_normalizes_quoted_and_lower_case() -> None:
    sql = 'SELECT * FROM "main_data"."porder" JOIN `bpsupplier` s ON s.id = 1'
    assert extractReferencedTables(sql, 'mysql') == frozenset({'PORDER', 'BPSUPPLIER'})


def test_extract_referenced_tables_walks_union_and_subquery() -> None:
    sql = (
        "WITH helper AS (SELECT * FROM PORDERQ) "
        "SELECT * FROM (SELECT * FROM COMPONENT) c "
        "UNION ALL SELECT * FROM helper"
    )
    assert extractReferencedTables(sql, 'oracle') == frozenset({'PORDERQ', 'COMPONENT'})


def test_extract_referenced_tables_keeps_qualified_table_shadowing_cte_name() -> None:
    """带 schema 限定的是真实表，不能因为同名 CTE 而排除。"""
    sql = "WITH PORDER AS (SELECT 1 AS id) SELECT * FROM MAIN_DATA.PORDER"
    assert extractReferencedTables(sql, 'oracle') == frozenset({'PORDER'})


def test_extract_referenced_tables_accepts_datasource_type_names() -> None:
    """``data_source.type`` 的值（oracle/mysql/postgresql）与 sqlglot 名称都要接受。"""
    sql = "SELECT * FROM PORDER"
    assert extractReferencedTables(sql, 'ORACLE') == frozenset({'PORDER'})
    assert extractReferencedTables(sql, 'postgresql') == frozenset({'PORDER'})
    assert extractReferencedTables(sql, 'postgres') == frozenset({'PORDER'})
    assert extractReferencedTables(sql, 'mysql') == frozenset({'PORDER'})


def test_extract_function_sourced_table_fails_closed() -> None:
    """``dblink(...)`` / ``TABLE(func)`` 是函数式表源，sqlglot 仍给出空表名。

    函数内部可能读取任意真实表 ⇒ 无法证明授权 ⊆ 引用，必须 fail-closed。
    此前静默跳过会让引用集合为空 ⇒ 守卫恒放行（越权）。
    """
    for sql in (
        "SELECT * FROM dblink('conn', 'select * from PORDER') AS t(a int)",
        "SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY())",
        "SELECT * FROM TABLE(dblink('conn', 'select * from PORDER'))",
    ):
        with pytest.raises(TableAclUnavailable):
            extractReferencedTables(sql, 'oracle')


def test_extract_referenced_tables_unknown_dialect_fails_closed() -> None:
    with pytest.raises(TableAclUnavailable):
        extractReferencedTables("SELECT * FROM PORDER", 'db2')


def test_extract_referenced_tables_parse_error_fails_closed() -> None:
    """解析失败必须抛异常，绝不能返回空集（空集会被守卫当成「无表引用」放行）。"""
    with pytest.raises(TableAclUnavailable):
        extractReferencedTables("SELECT FROM WHERE (", 'oracle')
    with pytest.raises(TableAclUnavailable):
        extractReferencedTables("", 'oracle')
