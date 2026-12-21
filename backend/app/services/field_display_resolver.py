"""字段显示名 / 单位解析（本体 + KPI/特征 + 代码字典）。

**它是什么**：把结果集列名翻译成「中文名 + 单位 + 是否数值」，供表头、图例与
治理提示共用。一次调用最多 4 条批量查询（类 / 属性 / KPI / 特征），不做 N+1。

**优先级**（已确认的设计）：
- 中文名：`property_alias` → `business_aliases[0]` → plan 聚合中文别名 →
  `DISPLAY_COLUMN_DICT` → None；
- 单位：`ontology_property.unit` → `kpi_catalog.unit` / `feature_definition.unit`
  （名字归一后**精确匹配**，不做模糊匹配）→ None。

**歧义不猜**：同名属性命中多个类且取值不一致 ⇒ 视为「无中文含义」。
**无上下文不提示**：既无 plan 也无 sourceTable ⇒ 返回空 map（调用方据此不发提示）。

**绝不抛错**：查询失败记 warning 并返回空 map —— 出图/出表不该被治理数据拖垮。
读取包在 `begin_nested()` 保存点内：失败只回滚本次查询，调用方事务仍可继续使用。
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    FeatureDefinition,
    KpiCatalog,
    OntologyClass,
    OntologyProperty,
)
from app.domain.query_plan import QueryPlan
from app.services.chart_spec_builder import aliasByField
from app.services.display_name_resolver import DISPLAY_COLUMN_DICT

logger = logging.getLogger(__name__)

SOURCE_ONTOLOGY_ALIAS = "ontology_alias"
SOURCE_BUSINESS_ALIAS = "business_alias"
SOURCE_PLAN_ALIAS = "plan_alias"
SOURCE_DICT = "dict"
SOURCE_NONE = "none"
#: **SQL 派生列**（用户 SQL 里 ``AS <别名>`` 产生、本体里没有对应属性）。
#: 它的「定义」就写在 SQL 语句里 ⇒ 别名即中文名，**直接使用**，不要求去本体维护属性。
SOURCE_SQL_ALIAS = "sql_alias"

__all__ = [
    "FieldDisplay",
    "SOURCE_BUSINESS_ALIAS",
    "SOURCE_DICT",
    "SOURCE_NONE",
    "SOURCE_ONTOLOGY_ALIAS",
    "SOURCE_PLAN_ALIAS",
    "SOURCE_SQL_ALIAS",
    "displayMaps",
    "missingFieldHints",
    "resolveFieldDisplays",
]


@dataclass(frozen=True)
class FieldDisplay:
    """单列的显示信息。`label` 不含单位；None = 无中文含义。

    `isDerived` = 该列是 **SQL 派生列**（``AS`` 别名 / 计算列）：本体里**没有**
    对应属性 ⇒ 它的定义就写在 SQL 语句里 ⇒ 别名即中文名（``label`` 直接取列名），
    且**不参与**「补充别名 / 补充单位」的治理提示（用户无法维护一个不存在的属性）。
    """

    label: str | None
    unit: str | None
    isNumeric: bool
    source: str
    isDerived: bool = False


async def resolveFieldDisplays(
    session: AsyncSession,
    *,
    columns: list[str],
    rows: list[dict[str, Any]],
    plan: QueryPlan | None = None,
    sourceTable: str | None = None,
) -> dict[str, FieldDisplay]:
    """解析每一列的显示信息；无解析上下文时返回 `{}`。"""
    if not columns:
        return {}
    class_names = _classNamesOf(plan)
    if not class_names and not sourceTable:
        return {}
    try:
        # 保存点：查询失败只回滚本次读取。直接吞掉 DB 错误会让调用方的 PG 事务
        # 停在 aborted 状态，同一 session 的后续语句全部 InFailedSQLTransaction ——
        # 「绝不打断出图」就必须连事务状态一起恢复。
        async with session.begin_nested():
            return await _resolve(
                session,
                columns=list(columns),
                rows=rows,
                class_names=class_names,
                source_table=sourceTable,
                plan=plan,
            )
    except Exception:  # noqa: BLE001 — 治理数据缺失不应打断出图
        logger.warning("字段显示解析失败，全部按未解析处理", exc_info=True)
        return {}


def _classNamesOf(plan: QueryPlan | None) -> list[str]:
    if plan is None:
        return []
    return [name.strip().upper() for name in plan.selectedClasses if name and name.strip()]


def _planAliasByColumn(
    plan: QueryPlan | None, columns: list[str]
) -> dict[str, str]:
    """plan 聚合别名（仅指标列）；复用 `aliasByField` 的同一口径。"""
    return aliasByField(plan, tuple(columns))


async def _loadClasses(
    session: AsyncSession, class_names: list[str], source_table: str | None
) -> list[OntologyClass]:
    statement = select(OntologyClass).where(OntologyClass.valid_to.is_(None))
    if class_names:
        statement = statement.where(func.upper(OntologyClass.class_name).in_(class_names))
    else:
        statement = statement.where(
            func.upper(OntologyClass.source_table) == (source_table or "").strip().upper()
        )
    result = await session.execute(statement)
    return list(result.scalars().all())


async def _loadProperties(
    session: AsyncSession, class_ids: list[int]
) -> list[OntologyProperty]:
    if not class_ids:
        return []
    result = await session.execute(
        select(OntologyProperty).where(OntologyProperty.class_id.in_(class_ids))
    )
    return list(result.scalars().all())


def _pick(values: Iterable[str | None]) -> str | None:
    """去空去重后恰好一个值才返回；0 个或 ≥2 个（歧义）一律 None。"""
    cleaned = {value.strip() for value in values if value and value.strip()}
    if len(cleaned) != 1:
        return None
    return next(iter(cleaned))


def _propertyLabels(properties: list[OntologyProperty]) -> dict[str, str | None]:
    """属性名（大写）→ 中文名（多行歧义 ⇒ None）。"""
    byName: dict[str, list[str | None]] = {}
    for prop in properties:
        alias = prop.property_alias
        if not alias and prop.business_aliases:
            alias = prop.business_aliases[0]
        byName.setdefault(prop.property_name.strip().upper(), []).append(alias)
    return {name: _pick(values) for name, values in byName.items()}


def _propertyUnits(properties: list[OntologyProperty]) -> dict[str, str | None]:
    byName: dict[str, list[str | None]] = {}
    for prop in properties:
        byName.setdefault(prop.property_name.strip().upper(), []).append(prop.unit)
    return {name: _pick(values) for name, values in byName.items()}


def _labelSource(properties: list[OntologyProperty], name: str, label: str) -> str:
    for prop in properties:
        if prop.property_name.strip().upper() != name:
            continue
        if prop.property_alias == label:
            return SOURCE_ONTOLOGY_ALIAS
    return SOURCE_BUSINESS_ALIAS


def _numericColumns(
    columns: list[str], rows: list[dict[str, Any]]
) -> set[str]:
    numeric: set[str] = set()
    for column in columns:
        for row in rows:
            value = row.get(column)
            if value is None:
                continue
            if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                numeric.add(column)
            break
    return numeric


def _normalizedNames(values: Iterable[str]) -> set[str]:
    return {value.strip().upper() for value in values if value and value.strip()}


def _addUnits(
    buckets: dict[str, list[str]], keys: tuple[str | None, ...], unit: str
) -> None:
    for key in keys:
        if key and key.strip():
            buckets.setdefault(key.strip().upper(), []).append(unit)


def _pickUnits(buckets: dict[str, list[str]]) -> dict[str, str]:
    """多行歧义（同名不同单位）⇒ 该名字不提供单位。"""
    picked: dict[str, str] = {}
    for name, values in buckets.items():
        unit = _pick(values)
        if unit:
            picked[name] = unit
    return picked


async def _loadUnitCatalog(
    session: AsyncSession, names: set[str]
) -> dict[str, str]:
    """KPI/特征单位：按归一后的名字精确匹配（不做模糊匹配）。"""
    if not names:
        return {}
    buckets: dict[str, list[str]] = {}
    kpi_rows = await session.execute(
        select(KpiCatalog.kpi_code, KpiCatalog.kpi_name, KpiCatalog.unit).where(
            KpiCatalog.unit.is_not(None),
            or_(
                func.upper(KpiCatalog.kpi_code).in_(names),
                func.upper(KpiCatalog.kpi_name).in_(names),
            ),
        )
    )
    for code, name, unit in kpi_rows.all():
        _addUnits(buckets, (code, name), unit)
    feature_rows = await session.execute(
        select(
            FeatureDefinition.feature_name,
            FeatureDefinition.feature_alias,
            FeatureDefinition.unit,
        ).where(
            FeatureDefinition.unit.is_not(None),
            or_(
                func.upper(FeatureDefinition.feature_name).in_(names),
                func.upper(FeatureDefinition.feature_alias).in_(names),
            ),
        )
    )
    for name, alias, unit in feature_rows.all():
        _addUnits(buckets, (name, alias), unit)
    return _pickUnits(buckets)


def _dictLabel(source_tables: set[str], column: str) -> str | None:
    if len(source_tables) != 1:
        return None
    table = next(iter(source_tables)).strip().upper()
    return DISPLAY_COLUMN_DICT.get((table, column.strip().upper()))


async def _resolve(
    session: AsyncSession,
    *,
    columns: list[str],
    rows: list[dict[str, Any]],
    class_names: list[str],
    source_table: str | None,
    plan: QueryPlan | None,
) -> dict[str, FieldDisplay]:
    classes = await _loadClasses(session, class_names, source_table)
    if not classes:
        return {}
    properties = await _loadProperties(session, [cls.id for cls in classes])
    labels = _propertyLabels(properties)
    units = _propertyUnits(properties)
    plan_aliases = _planAliasByColumn(plan, columns)
    source_tables = {
        cls.source_table.strip().upper()
        for cls in classes
        if cls.source_table and cls.source_table.strip()
    }
    numeric = _numericColumns(columns, rows)
    candidate_names = _normalizedNames(
        list(columns) + list(plan_aliases.values())
    )
    catalog_units = await _loadUnitCatalog(session, candidate_names)

    displays: dict[str, FieldDisplay] = {}
    for column in columns:
        name = column.strip().upper()
        ontology_label = labels.get(name)
        plan_label = plan_aliases.get(column)
        if ontology_label:
            label, source = ontology_label, _labelSource(properties, name, ontology_label)
        elif plan_label:
            label, source = plan_label, SOURCE_PLAN_ALIAS
        else:
            dict_label = _dictLabel(source_tables, column)
            if dict_label:
                label, source = dict_label, SOURCE_DICT
            elif name not in labels:
                # ⭐ **SQL 派生列**（``AS`` 别名 / 计算列）：本体里**没有**这一列的
                # 属性（``labels`` 的 key 是本体属性名集合；``name in labels`` 但
                # 别名为空 = 本体属性存在却没维护别名 ⇒ 那种**仍要**提示补别名）。
                # 派生列的定义就写在 SQL 语句里 ⇒ **别名即中文名，直接使用**，
                # 且**不**要求用户去本体维护一个不存在的属性。
                label, source = column, SOURCE_SQL_ALIAS
            else:
                label, source = None, SOURCE_NONE

        unit = units.get(name)
        if not unit:
            unit = catalog_units.get(name) or catalog_units.get(
                (plan_label or "").strip().upper()
            )
        displays[column] = FieldDisplay(
            label=label,
            unit=unit or None,
            isNumeric=column in numeric,
            source=source,
            isDerived=source == SOURCE_SQL_ALIAS,
        )
    return displays


def displayMaps(
    displays: Mapping[str, FieldDisplay],
) -> tuple[dict[str, str], dict[str, str]]:
    """`FieldDisplay` 映射 → (中文名映射, 单位映射)，两者都只收录非空值。

    两条构建链（chat / 研究）需要同一份映射喂给 `buildSpec`；抽在这里避免两处
    各自实现导致口径漂移（例如一处把空字符串也算进 override）。

    **plan 聚合别名不进 labels**：`buildSpec` 里维度列的表头只吃注入的 overrides
    （Task 4 的防改名规则）。若把 `SOURCE_PLAN_ALIAS` 也塞进来，`COUNT(<维度列>)`
    的中文别名就会改名维度表头，并让 `columnLabels` 误宣称该列已有中文名。指标列
    不受影响：`buildSpec` 内部仍通过 `aliasByField` 使用 plan 聚合别名。单位映射
    不按来源过滤。
    """
    labels = {
        column: display.label
        for column, display in displays.items()
        if display.label and display.source != SOURCE_PLAN_ALIAS
    }
    units = {
        column: display.unit
        for column, display in displays.items()
        if display.unit
    }
    return labels, units


def missingFieldHints(
    displays: Mapping[str, FieldDisplay], *, dimensionLike: Collection[str]
) -> dict[str, list[str]]:
    """未解析出中文名的列 + 无单位的数值列（按输入顺序，便于稳定断言）。

    **「有中文名」看 `display.label`，不看「是否出现在 columnLabels 里」**：表头可以
    只由单位拼出来（`qty（件）`），那不代表该列有中文名，仍须提示用户补充别名。

    规则：`display.label is None`，或该列是**非指标列**（`dimensionLike`）却只拿到
    plan 聚合别名（`SOURCE_PLAN_ALIAS`）。后者描述的是指标（如 `COUNT(维度列)` 的
    「记录数」），既进不了维度表头，也不该让维度列逃过治理。指标列不受此条约束：
    其 plan 聚合别名就是它的中文名（`buildSpec` 经 `aliasByField` 落到 label）。
    """
    missing_labels = [
        column
        for column, display in displays.items()
        if display.label is None
        or (display.source == SOURCE_PLAN_ALIAS and column in dimensionLike)
    ]
    # ⚠️ **派生列不进缺单位提示**：``AS`` 别名 / 计算列在本体里没有对应属性
    # ⇒ 没有「本体属性单位」可维护 ⇒ 提示「请在本体属性中补充单位」是**无法执行**的指引。
    # 派生列的中文名直接取列名（别名即定义），不需要任何治理动作。
    missing_units = [
        column
        for column, display in displays.items()
        if display.isNumeric and display.unit is None and not display.isDerived
    ]
    return {"missingLabels": missing_labels, "missingUnits": missing_units}
