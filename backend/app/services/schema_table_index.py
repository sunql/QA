"""schema 表名索引（批 6）—— 本体→数据源归属与漂移检测**共用**的匹配规则。

⚠️ 匹配规则**不得**与漂移检测分叉：漂移检测漏一个表名 ⇒ 首页归属数偏少，
漂移检测多认一个表名 ⇒ 首页归属数虚高。故本模块是唯一实现，
``schema_introspection_service`` 已改为调用本函数（批 6 T2）。

规则（逐字照抄原实现）：表名 ``.upper()``；``owner`` 存在时额外登记
``OWNER.TABLE`` 限定名；两侧大小写不敏感；``source_table`` 为空 ⇒ 不匹配。

**纯函数层**：只依赖 ``collections.abc`` / ``typing`` / ``dataclasses``，
**不得 import 任何 ``app.*`` 模块** —— ``app.domain.schemas`` 与
``app.domain.models`` 之间已有 re-export 关系，纯函数层再引入 app 依赖
容易成环（import 环 ⇒ 启动期崩）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class SchemaTableIndex:
    """schema 缓存的表名索引（大小写归一后的裸表名 / 限定名 / 列集合）。

    不可变：``frozen=True`` + ``columnsByTable`` 以 ``MappingProxyType`` 只读暴露，
    调用方无法原地改写索引（否则归属统计与漂移检测会互相污染）。
    """

    bareNames: frozenset[str]
    qualifiedNames: frozenset[str]
    columnsByTable: Mapping[str, frozenset[str]]

    def matches(self, sourceTable: str | None) -> bool:
        """``source_table`` 是否命中本索引（空值 ⇒ 不命中）。

        命中条件：``source_table.upper()`` 落在裸表名集合或 ``OWNER.TABLE`` 限定名集合内。
        """
        if not sourceTable:
            return False
        upper = sourceTable.upper()
        return upper in self.bareNames or upper in self.qualifiedNames


def buildSchemaTableIndex(
    schemaData: Sequence[Mapping[str, Any]],
) -> SchemaTableIndex:
    """schema_data（``[{table_name, owner, columns:[{column_name}]}]``）⇒ 表名索引。

    无 ``table_name`` 的条目跳过；``owner`` 缺失时不登记限定名；
    列集合取自 ``columns[*].column_name``（空值跳过）并 ``.upper()`` 归一，
    以裸表名（大写）为键。返回新索引，不改动入参。
    """
    bare: set[str] = set()
    qualified: set[str] = set()
    columnsByTable: dict[str, frozenset[str]] = {}
    for table in schemaData:
        name = table.get("table_name")
        if not name:
            continue
        bare.add(name.upper())
        owner = table.get("owner")
        if owner:
            qualified.add(f"{owner}.{name}".upper())
        columnsByTable[name.upper()] = frozenset(
            str(column["column_name"]).upper()
            for column in table.get("columns", [])
            if column.get("column_name")
        )
    return SchemaTableIndex(
        bareNames=frozenset(bare),
        qualifiedNames=frozenset(qualified),
        columnsByTable=MappingProxyType(columnsByTable),
    )
