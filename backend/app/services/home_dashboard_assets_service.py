"""首页「本体资产」聚合（批 6 T3）。

从 ``home_dashboard_service`` 拆出（第 1 轮修复 MINOR-5）：原文件已 508 行，
而 T4 还要往编排层加「一次请求同快照」的聚合入口 ⇒ 按「本体资产 / 其余五块」
拆成两个模块。本模块是**本体资产口径的 SSOT**（T4 / T8 引用这里的导出符号）。

口径（设计稿 §2.1 统计口径表，逐条实现）：

| 计数 | SQL 口径 |
|---|---|
| 本体 classCount | ``\\|C(ds)\\|``，C(ds) = ``source_table`` 命中该 ds 表名集合的**有效**类（``valid_to IS NULL``） |
| 属性 propertyCount | ``ontology_property WHERE class_id ∈ C(ds)`` |
| 指标 metricCount | ``ontology_metric WHERE target_class_id ∈ C(ds)``（本体指标，status 计入全部） |
| KPI kpiCount | ``kpi_catalog WHERE datasource_id = ds`` |
| 关联 joinCount | ``ontology_join WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)`` |
| 语义关系 relationCount | ``ontology_relation WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)`` |

⚠️ **三条容易读错的口径（务必读完再用）**：

1. **「未归属桶」是「真·未归属」，不是「我没看见的」**（第 1 轮修复 IMPORTANT-1）：
   ``unbound`` = 全部有效类 − **∪**(所有**存在**的数据源的 C(ds))。
   - 「存在」= ``data_source`` 表里有行，**不看 ``is_active``** ⇒ 停用源的定义
     仍算「已定义」，不进未归属桶；
   - ⇒ 未归属桶对**所有用户口径一致**，且**不含不可见数据源的实体**。
2. **「合计行」是全局口径**（需求原文：「所有数据源下**一共**定义了多少本体」）：
   ``totals`` = 全库计数（含不可见 / 停用数据源的实体）。

   设 A = 全部有效类，E = 全部**存在**数据源（含停用），V = 可见且 active 数据源，
   ``C(d)`` = 数据源 d 的类集合 ⇒ **真正成立**的关系只有这些：

   - **唯一恒等式**：``unbound.classCount = |A| − |∪_{d∈E} C(d)|``
     （= 未绑定任何**存在**数据源的类）；
   - ``Σ_{d∈V} |C(d)|`` 与 ``|∪_{d∈E} C(d)|`` **无固定大小关系**：
     - **充要条件**：``Σrows + unbound ≤ totals`` ⟺ ``Σ_{d∈V}|C(d)| ≤ |∪_{d∈E} C(d)|``；
     - **充分条件（非必要）**：V 内各 ``C(d)`` **两两不交** ⇒
       ``Σ_{d∈V}|C(d)| = |∪_{d∈V}C(d)| ≤ |∪_{d∈E}C(d)|`` ⇒ 不等式**成立**；
     - V 内存在**同名物理表**时（生产实证：THBI / ZJTH 都有 ``PRECEIPT``），
       同一个类被**多行各记一次** ⇒ ``Σ_{d∈V}|C(d)|`` 可能超出 ``|∪_{d∈E}C(d)|``
       ⇒ 不等式**可能不成立**（差值可为负）。
       ⚠️ 但「存在同名物理表」**不必然**破坏该不等式 —— ``∪_E`` 与 ``∪_V``
       之差里的额外类可以抵消重复计数。
     ⇒ **不存在**「Σrows + unbound = totals」这种**恒等式**；但三者之差**可被算出**
     （V 内两两不交时 = 绑到不可见/停用 ds 的类数）⇒ 前端**不得展示、也不得据此反推**
     任何不可见数据源的信息；
   - ``joinCount`` / ``relationCount`` 同理：一条关联横跨两个数据源会被两行各记一次。

   ⚠️ **前端口径指引（T8 必读）**：展示「一共定义了多少本体」**必须取 ``totals``**
   （全局口径），并标注「各行之和 ≠ 合计」；**不得**把「未归属 + 各数据源」当合计，
   **不得**用三者的差反推任何不可见数据源的信息。
3. **KPI 三档的派生公式**：
   - ``rows[].kpiCount`` = 该 ds 的 KPI 数（``kpi_catalog.datasource_id = ds``）；
   - ``unbound.kpiCount`` = **全库 KPI 数 − Σ(所有存在 ds 的 KPI 数)** ⇒ 落进
     未归属桶的是「**未绑定任何数据源**」的 KPI（即 ``datasource_id IS NULL`` 那一组）；
   - ``totals.kpiCount`` = **全库 KPI 数**（全局口径）。

⚠️ **两条裁决**（T2 审查产出，本模块必须落地）：

1. **脏值先过滤**：``schema_cache.schema_data`` 是无类型 JSONB，历史行可能含
   非 dict 表条目 / 非 dict 列元素 / 非 str 列名 ⇒ ``buildSchemaTableIndex``
   会抛 ``AttributeError``。本模块遍历**所有可见数据源**的缓存行 ⇒ 一条脏行即
   首页 500。⇒ 调 ``buildSchemaTableIndex`` **之前**先过
   ``schema_data_sanitize.sanitizeSchemaData``（脏值**跳过**，不 ``str()`` 归一 ——
   归一会凭空造出可被 ``source_table`` 冒名命中的表名）。
2. **本体归属按「多 owner 行并集」**：Oracle 一个数据源可拆成多份 ``schema_cache``
   （每份一个 owner）⇒ 本模块取该 datasource 的**全部**缓存行，逐行建索引后取
   **并集**。⚠️ 这与漂移检测（``schema_introspection_service.getCached(..., owner=None)``
   只读连接用户那一个 owner 的缓存行）**口径不同**，且这是**有意为之**：
   归属对齐的是召回过滤（``recall_datasource_filter.loadDatasourceTableSet`` 取
   全部 owner 行并集）。**不要**为了让两边数字对上而把归属收窄到单 owner ——
   漂移检测的 owner 作用域另立一批修。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.home_dashboard_sql import (
    selectClassSetCounts,
    selectDatasourceRows,
    selectKpiCountsByDatasource,
    selectSchemaCacheRows,
    selectValidOntologyClasses,
)
from app.services.schema_data_sanitize import sanitizeSchemaData
from app.services.schema_table_index import SchemaTableIndex, buildSchemaTableIndex

#: 归属口径标记（设计稿 §2.1：未来接入 ``procurement_source_binding`` 则加 ``BOUND``）。
ATTRIBUTION_SCHEMA_MATCH = "SCHEMA_MATCH"

__all__ = ["ATTRIBUTION_SCHEMA_MATCH", "collectOntologyAssets"]


async def collectOntologyAssets(
    session: AsyncSession,
    *,
    datasourceIds: Sequence[int],
) -> dict[str, Any]:
    """本体资产统计：每个可见数据源一行 + 未归属桶 + 合计行。

    返回 ``{"rows": [...], "unbound": {...}, "totals": {...}}``；每个计数块含
    ``classCount / propertyCount / metricCount / kpiCount / joinCount /
    relationCount`` 六个键。

    ⚠️ **前置条件**：``datasourceIds`` 应是
    ``home_dashboard_service.resolveVisibleDatasourceIds`` 的输出（已按角色 +
    ``is_active`` 过滤）。本函数**再兜一层** ``is_active``（MINOR-4）⇒ 传入
    停用源 id 时该源**不出行**（而不是留一行恒 0 的空壳）。

    口径见模块 docstring（三条易读错的口径 + 两条裁决）。
    """
    requestedIds = sorted({int(value) for value in datasourceIds})
    sources = await _loadDatasourceRows(session)
    existingIds = sorted(sources)
    visibleIds = [
        datasourceId
        for datasourceId in requestedIds
        if datasourceId in sources and sources[datasourceId].isActive
    ]
    classes = await _loadValidClasses(session)
    indexes = _buildDatasourceIndexes(await _loadSchemaRows(session, existingIds))
    classIdsByDatasource = {
        datasourceId: _classIdsForIndex(indexes.get(datasourceId), classes)
        for datasourceId in existingIds
    }
    kpiCounts, totalKpiCount = await _loadKpiCountsByDatasource(session)
    rows = await _collectDatasourceRows(
        session,
        ids=visibleIds,
        sources=sources,
        classIdsByDatasource=classIdsByDatasource,
        kpiCounts=kpiCounts,
    )
    return {
        "rows": rows,
        "unbound": await _collectUnbound(
            session,
            classes=classes,
            classIdsByDatasource=classIdsByDatasource,
            existingIds=existingIds,
            kpiCounts=kpiCounts,
            totalKpiCount=totalKpiCount,
        ),
        "totals": await _collectTotals(
            session,
            classes=classes,
            totalKpiCount=totalKpiCount,
        ),
    }


# ---------------------------------------------------------------------------
# 内部：数据源 / 类 / 索引
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _DatasourceInfo:
    """数据源的展示信息（名称 + 活跃标记）。"""

    name: str
    isActive: bool


async def _loadDatasourceRows(session: AsyncSession) -> dict[int, _DatasourceInfo]:
    """**全部**数据源（id → 名称 / 是否活跃）。

    一次查询供三处使用：可见行展示、「未归属桶」口径所需的全部存在数据源
    （含停用源）、以及 ``is_active`` 兜底。
    """
    rows = (await session.execute(selectDatasourceRows())).all()
    return {
        int(row.id): _DatasourceInfo(row.name, bool(row.is_active)) for row in rows
    }


async def _loadSchemaRows(
    session: AsyncSession, datasourceIds: Sequence[int]
) -> list[tuple[int, Any]]:
    """指定数据源的全部 ``schema_cache`` 行（**多 owner 行全取** —— 裁决 2）。"""
    if not datasourceIds:
        return []
    rows = (await session.execute(selectSchemaCacheRows(datasourceIds))).all()
    return [(int(row.datasource_id), row.schema_data) for row in rows]


async def _loadValidClasses(
    session: AsyncSession,
) -> tuple[tuple[int, str | None], ...]:
    """全部有效本体类（``valid_to IS NULL``）的 (id, source_table)。"""
    rows = (await session.execute(selectValidOntologyClasses())).all()
    return tuple((int(row.id), row.source_table) for row in rows)


def _buildDatasourceIndexes(
    schemaRows: Sequence[tuple[int, Any]],
) -> dict[int, SchemaTableIndex]:
    """按数据源建表名索引（该 ds 的**全部** owner 行取并集 —— 裁决 2）。

    ⚠️ 调 ``buildSchemaTableIndex`` **之前**必须过滤脏值（裁决 1）：
    ``schema_data`` 是无类型 JSONB，一条脏行即抛 ``AttributeError``。
    """
    perDatasource: dict[int, list[SchemaTableIndex]] = {}
    for datasourceId, schemaData in schemaRows:
        index = buildSchemaTableIndex(sanitizeSchemaData(schemaData))
        perDatasource.setdefault(datasourceId, []).append(index)
    return {
        datasourceId: _mergeIndexes(indexes)
        for datasourceId, indexes in perDatasource.items()
    }


def _mergeIndexes(indexes: Sequence[SchemaTableIndex]) -> SchemaTableIndex:
    """多个 owner 行的索引合并成一个（裸名 / 限定名 / 列集合各取并集）。

    ``SchemaTableIndex`` 是 frozen dataclass ⇒ 合并必须**新建**对象（不原地改）。
    """
    bare: set[str] = set()
    qualified: set[str] = set()
    columns: dict[str, frozenset[str]] = {}
    for index in indexes:
        bare |= index.bareNames
        qualified |= index.qualifiedNames
        for table, tableColumns in index.columnsByTable.items():
            columns[table] = columns.get(table, frozenset()) | tableColumns
    return SchemaTableIndex(
        bareNames=frozenset(bare),
        qualifiedNames=frozenset(qualified),
        columnsByTable=MappingProxyType(columns),
    )


def _classIdsForIndex(
    index: SchemaTableIndex | None,
    classes: Sequence[tuple[int, str | None]],
) -> tuple[int, ...]:
    """C(ds) = ``source_table`` 命中该索引的有效类 id 集合（无索引 ⇒ 空集）。

    ``source_table`` 为空的类**不归属**任何数据源（``matches`` 对空值返回 False）
    ⇒ 它们进「未归属」桶。
    """
    if index is None:
        return ()
    return tuple(
        classId for classId, sourceTable in classes if index.matches(sourceTable)
    )


# ---------------------------------------------------------------------------
# 内部：计数
# ---------------------------------------------------------------------------


async def _collectDatasourceRows(
    session: AsyncSession,
    *,
    ids: Sequence[int],
    sources: Mapping[int, _DatasourceInfo],
    classIdsByDatasource: Mapping[int, tuple[int, ...]],
    kpiCounts: Mapping[int, int],
) -> list[dict[str, Any]]:
    """每个可见数据源一行（无类的数据源也出行，计数为 0）。"""
    rows: list[dict[str, Any]] = []
    for datasourceId in ids:
        classIds = classIdsByDatasource.get(datasourceId, ())
        counts = await _classSetCounts(session, classIds)
        rows.append(
            {
                "datasourceId": datasourceId,
                "datasourceName": sources[datasourceId].name,
                **_assetCounts(
                    len(classIds), counts, kpiCounts.get(datasourceId, 0)
                ),
                "attribution": ATTRIBUTION_SCHEMA_MATCH,
            }
        )
    return rows


async def _collectUnbound(
    session: AsyncSession,
    *,
    classes: Sequence[tuple[int, str | None]],
    classIdsByDatasource: Mapping[int, tuple[int, ...]],
    existingIds: Sequence[int],
    kpiCounts: Mapping[int, int],
    totalKpiCount: int,
) -> dict[str, int]:
    """未归属桶 = 全部有效类 − **∪**(所有**存在**数据源的 C(ds))。

    ⚠️ 与「各行之和」的关系见模块 docstring 第 2 条（Σ 可能 > totals；差值 =
    不可见数据源的实体数）。
    """
    boundIds = {
        classId for values in classIdsByDatasource.values() for classId in values
    }
    unboundIds = tuple(classId for classId, _ in classes if classId not in boundIds)
    counts = await _classSetCounts(session, unboundIds)
    existingKpiCount = sum(kpiCounts.get(datasourceId, 0) for datasourceId in existingIds)
    return _assetCounts(
        len(unboundIds), counts, max(totalKpiCount - existingKpiCount, 0)
    )


async def _collectTotals(
    session: AsyncSession,
    *,
    classes: Sequence[tuple[int, str | None]],
    totalKpiCount: int,
) -> dict[str, int]:
    """合计行 = **全库**计数（全局口径，含不可见 / 停用数据源的实体）。"""
    counts = await _classSetCounts(session, tuple(classId for classId, _ in classes))
    return _assetCounts(len(classes), counts, totalKpiCount)


async def _classSetCounts(
    session: AsyncSession, classIds: Sequence[int]
) -> dict[str, int]:
    """一个类集合上的四项计数（属性 / 指标 / 关联 / 语义关系）。

    类集合以**单个数组参数**传入（``bindIdArray``）⇒ 参数数与类数无关
    （``in_()`` 展开会在类数 > 5461 时撞 asyncpg 的 32767 参数上限）。
    """
    if not classIds:
        return {
            "propertyCount": 0,
            "metricCount": 0,
            "joinCount": 0,
            "relationCount": 0,
        }
    row = (await session.execute(selectClassSetCounts(classIds))).one()
    return {
        "propertyCount": int(row.property_count or 0),
        "metricCount": int(row.metric_count or 0),
        "joinCount": int(row.join_count or 0),
        "relationCount": int(row.relation_count or 0),
    }


async def _loadKpiCountsByDatasource(
    session: AsyncSession,
) -> tuple[dict[int, int], int]:
    """``datasource_id`` → KPI 数，以及**全库** KPI 总数。

    ⚠️ ``datasource_id`` 为 NULL 的 KPI 在 GROUP BY 里自成一组 ⇒ 它既不属于
    任何数据源、也不进 ``countsByDatasource``，但**必须**计入全库总数
    （否则「合计行」会漏掉未绑定的 KPI，且未归属桶会算错）。
    """
    rows = (await session.execute(selectKpiCountsByDatasource())).all()
    counts = {
        int(row.datasource_id): int(row.kpi_count)
        for row in rows
        if row.datasource_id is not None
    }
    total = sum(int(row.kpi_count) for row in rows)
    return counts, total


def _assetCounts(
    classCount: int, classSetCounts: Mapping[str, int], kpiCount: int
) -> dict[str, int]:
    """统一计数块形状（六个键，缺一不可 —— 前端按固定键渲染）。"""
    return {
        "classCount": classCount,
        "propertyCount": classSetCounts["propertyCount"],
        "metricCount": classSetCounts["metricCount"],
        "kpiCount": kpiCount,
        "joinCount": classSetCounts["joinCount"],
        "relationCount": classSetCounts["relationCount"],
    }
