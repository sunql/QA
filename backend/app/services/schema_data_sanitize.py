"""``schema_cache.schema_data`` 脏值过滤（批 6 T3）。

``schema_cache.schema_data`` 是**无类型 JSONB**（见 ``app.domain.models.SchemaCache``），
历史行里可能含：

- **非 dict 的表条目**（字符串 / 数字 / null）；
- **非 dict 的列元素**；
- **非 str 的** ``table_name`` / ``column_name``（数字 / 布尔 / null）。

``app.services.schema_table_index.buildSchemaTableIndex``（批 6 T2）对上述脏值
会抛 ``AttributeError``（沿用旧漂移实现的行为，本批**不改**它）⇒ **调用方必须
在调用前逐行过滤**：

- 首页聚合（批 6 T3）遍历**所有可见数据源**的缓存行 ⇒ 一条脏行即首页 500；
- 召回过滤（批 6 T3 C6 收敛到 ``buildSchemaTableIndex``）同理。

⚠️ **为什么不用 ``str()`` 归一**：``str(None).upper() == "NONE"`` ⇒ 凭空造出一个
可被 ``ontology_class.source_table`` **冒名命中**的表名。仓内
``kpi_datasource_suggestion_service.buildTableIndex`` 已明确写下这条约定
（「脏值跳过，不归一」）⇒ 本模块与它同口径。

⚠️ **行为变化留痕**：召回过滤此前遇到非 dict 表条目会抛 ``AttributeError``
（⇒ 500）；收敛到共享索引后**跳过脏值**，不再炸。方向是「更宽容」，
与全仓「脏值跳过」约定一致。

**纯函数层**：零 ``app.*`` 依赖（与 ``schema_table_index`` 同款约束 —— 避免
``app.domain.models`` ↔ ``app.models.*`` 的 import 环）。
"""

from __future__ import annotations

from typing import Any

__all__ = ["sanitizeSchemaData"]


def sanitizeSchemaData(schemaData: Any) -> list[dict[str, Any]]:
    """过滤 ``schema_data`` 里的脏值，返回**新**列表（不改动入参）。

    过滤规则（逐条）：

    1. 表条目**非 dict** ⇒ 跳过；
    2. ``table_name`` **非 str** 或为空串 ⇒ 跳过（空串本就匹配不到任何类）；
    3. ``owner`` 非 str（含 None / 空串）⇒ 视为「无 owner」（不登记限定名）；
    4. 列元素**非 dict** ⇒ 跳过；
    5. ``column_name`` **非 str** 或为空 ⇒ 跳过（不 ``str()`` 归一）。

    返回的每条表条目都是**新 dict**（``{**table, ...}``），调用方可以安全改写。
    """
    if not isinstance(schemaData, (list, tuple)):
        return []
    clean: list[dict[str, Any]] = []
    for table in schemaData:
        if not isinstance(table, dict):
            continue
        rawName = table.get("table_name")
        if not isinstance(rawName, str) or not rawName:
            continue
        rawOwner = table.get("owner")
        owner = rawOwner if isinstance(rawOwner, str) and rawOwner else None
        clean.append(
            {
                **table,
                "table_name": rawName,
                "owner": owner,
                "columns": _cleanColumns(table.get("columns")),
            }
        )
    return clean


def _cleanColumns(rawColumns: Any) -> list[dict[str, Any]]:
    """列元素过滤：非 dict 跳过；``column_name`` 非 str / 空 ⇒ 跳过。"""
    if not isinstance(rawColumns, (list, tuple)):
        return []
    columns: list[dict[str, Any]] = []
    for column in rawColumns:
        if not isinstance(column, dict):
            continue
        columnName = column.get("column_name")
        if not isinstance(columnName, str) or not columnName:
            continue
        columns.append({**column, "column_name": columnName})
    return columns
