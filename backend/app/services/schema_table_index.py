"""schema 表名索引（批 6）—— 本体→数据源归属与漂移检测**共用**的匹配规则。

⚠️ 匹配规则**不得**与漂移检测分叉：漂移检测漏一个表名 ⇒ 首页归属数偏少，
漂移检测多认一个表名 ⇒ 首页归属数虚高。故本模块是唯一实现，
``schema_introspection_service`` 已改为调用本函数（批 6 T2）。

规则（逐字照抄原实现）：表名 ``.upper()``；``owner`` 存在时额外登记
``OWNER.TABLE`` 限定名；两侧大小写不敏感；``source_table`` 为空 ⇒ 不匹配。

⚠️ **口径边界（2026-12-08 T2 审查发现，勿误读「唯一实现」为「全局同口径」）**：

1. **owner 行作用域仍不对称**——本模块只管「给定一组 schema 行怎么匹配表名」，
   **不管「取哪些 schema 行」**：
   - 召回过滤 ``recall_datasource_filter.loadDatasourceTableSet`` 取该 datasource 的
     **全部** owner 行取并集；
   - 漂移检测 ``schema_introspection_service.getCached(..., owner=None)`` 对 Oracle
     返回**连接用户那一个 owner** 的缓存行。

   ⇒ Oracle 一源多 owner（生产实证：OUTLN 3 表 / THBI 110 表 / ZJTH 1680 表）时，
   同一张表在两侧的口径不同：首页归属数与漂移「缺表」数会长期互斥。
   **T3 裁决：归属按多 owner 行并集**（与召回过滤对齐）；漂移检测的 owner 作用域
   另立一批修。**不要**为了让两边数字对上而把归属收窄到单 owner。

2. **与 ``kpi_datasource_suggestion_service.buildTableIndex`` 刻意不同**——
   那份只登记**裸名**（无 ``OWNER.TABLE`` 限定名）、兼容 camelCase 的 ``tableName`` 键、
   脏值跳过。它是 KPI 建议的另一种口径，**不要**收敛到本模块（会改变 KPI 建议结果）。

3. **脏值口径**（T3 起）：``schema_cache.schema_data`` 是无类型 JSONB，历史行可能含
   非 dict 条目 / 非 str 列名。本模块对非 dict 表行与非 dict 列元素抛
   ``AttributeError``（沿用旧漂移实现行为）；T3 遍历**所有可见数据源**的缓存行 ⇒
   一条脏行即首页 500，**T3 必须在调用前逐行过滤**（与
   ``kpi_datasource_suggestion_service`` 的「跳过脏值」约定对齐）。

**纯函数层**：只依赖 ``collections.abc`` / ``typing`` / ``dataclasses``，
**不得 import 任何 ``app.*`` 模块** —— ``app.domain.models`` 末尾 re-export
``app.models.*``，而 ``app.models.menu_config`` / ``rbac`` / ``system_config`` /
``home_favorite`` 又 import 回 ``app.domain.models``；``app.domain.schemas``
若反向 import ``app.models.*`` 即成环（import 环 ⇒ 启动期崩）。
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
