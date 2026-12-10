"""NL2SQL 工具 handler（供给 L4 Agent Loop 调用）。

5 个工具：
- list_tables       → 返回 ontology_class 表名列表（schema.table 格式，去重）
- describe_table    → 返回指定表的列定义（列式紧凑编码 + 自描述表头）
- sample_rows       → 返回表前 N 行
- execute_sql       → 执行只读 SELECT（SQL Guard 必走；LLM 可见行数截到 100）
- list_joins        → 返回 TABLE.COL -> TABLE.COL 文本边（去重、可按表过滤）

所有 handler 返回 frozen ToolResult，content 为 JSON 字符串。
异常路径返回 ToolResult(is_error=True)。

工具结果是 L4 prompt 的最大头（2026-10-31 取证：占 prompt 92%），因此输出格式
按「列式 + 表名化 + 行数上限」紧凑编码；row_count 等语义字段仍报真实值。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import SqlSafetyError
from app.domain.models import (
    DataSource,
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
)
from app.infrastructure.business_db_pool import _assert_read_only
from app.infrastructure.llm.base_client import ToolCall
from app.services.agent_tool_metadata_boundary import (
    MetadataTableNotAllowed,
    assertMetadataTableAllowed,
)
from app.services.agent_tool_sample_query import (
    SAMPLE_ROWS_DEFAULT_LIMIT,
    buildSampleRowsSql,
    normalizeSampleRowsLimit,
)
from app.services.agent_tools_semantic_gate import ToolOntologyView, loadToolOntology
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName

log = logging.getLogger(__name__)

# LLM 可见的 execute_sql 行数上限。执行器仍取全量（row_count 报真实总数），
# 只截「喂给 LLM 的序列化」——一次 286 行的明细曾产生 12 万字符工具结果。
L4_TOOL_ROW_CAP = 100

# describe_table 列式输出的自描述表头（LLM 靠它把数组位映射回字段）。
DESCRIBE_TABLE_COLUMN_FORMAT = (
    "[name,alias,data_type,source_column,flags,ref]; "
    "alias='' means same as name/source_column; "
    "flags='PK'|'FK'|'PK,FK'|''; ref=referenced table ('' if none)"
)


# =============================================================================
# 输出编码器
# =============================================================================


def encodeExecuteSqlResult(rows: list[dict]) -> dict:
    """把 execute_sql 的行字典列表编码成「列名一次 + 值数组」的紧凑结构。

    - 列取所有行键的并集（按首次出现顺序），不规则行缺失值补 None；
    - 最多输出 ``L4_TOOL_ROW_CAP`` 行；``row_count`` 永远报真实总行数；
    - 截断时追加 ``truncated`` + ``note``（提示聚合应在 SQL 内完成）。
    """
    columns: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                columns.append(key)
    encodedRows = [[row.get(c) for c in columns] for row in rows[:L4_TOOL_ROW_CAP]]
    payload: dict[str, object] = {
        "columns": columns,
        "rows": encodedRows,
        "row_count": len(rows),
    }
    if len(rows) > L4_TOOL_ROW_CAP:
        payload["truncated"] = True
        payload["note"] = (
            f"showing first {L4_TOOL_ROW_CAP} of {len(rows)} rows; "
            "aggregate in SQL if the full set matters"
        )
    return payload


# =============================================================================
# ToolResult（frozen dataclass）
# =============================================================================


@dataclass(frozen=True)
class ToolResult:
    """工具执行结果（不可变）。content 为 JSON 字符串（OpenAI tool message 要求）。"""

    tool_call_id: str
    name: str
    content: str
    is_error: bool = False


# =============================================================================
# 元数据库边界（spec §5.4）—— 只允许查平台自有表
#
# ⚠️ 实现已迁到 ``app/services/agent_tool_metadata_boundary.py``（唯一事实源）：
# 含凭据的平台表（users / data_source / llm_config …）**不在**白名单内，
# 且解析失败也收敛成同一种结构化拒绝（F8）。
# =============================================================================

#: 需要按用户授权过滤的读工具（体验层；执行层守卫仍是边界）。
_FILTERED_READ_TOOLS = frozenset(
    {"list_tables", "describe_table", "sample_rows", "list_joins"}
)


def _tableAllowed(
    sourceTable: str, allowedTables: frozenset[str] | None
) -> bool:
    """表名（可带 owner 前缀）是否落在归一后的授权集；None = 不启用过滤。"""
    if allowedTables is None:
        return True
    normalized = normalizeTableName(sourceTable)
    return normalized is not None and normalized in allowedTables


async def _resolveAllowedTables(
    session: AsyncSession,
    *,
    userId: int | None,
    roles: tuple[str, ...],
    datasourceId: int | None,
) -> frozenset[str] | None:
    """用户在该数据源上的有效授权表集。

    ⚠️ **返回值是三态，别混**（复审 I3 修正）：

    - ``None`` = **不启用过滤** —— 该数据源 ``table_acl_enabled=false``
      （与上线前一致），或**根本没有数据源**（无 ACL 域，也没有业务 SQL
      可执行：执行层同样拿不到数据源）。
    - ``frozenset()`` = **拒绝一切** —— 该数据源开了表 ACL，但调用方身份
      缺失（stub 匿名 / 身份未贯通）⇒ 无法判定授权 ⇒ **fail-closed**。
      旧实现在这里回落成「不过滤」，等于把全量本体表名交给未认证调用方。
    - 非空集合 = 归一后的授权表名。

    - 有授权行且全表授权 ⇒ 不过滤（``None``）；否则返回归一后的裸表名集合。
    - **admin 旁路不在这里判** —— 由 ``resolveEffective`` 依据 **DB 里 join
      出来的角色码**决定（``fullAccess``）。``roles`` 形参只保留在签名里
      （接口契约），不参与授权判定：信任调用方传进来的角色元组等于信任
      一份可伪造的输入。
    - 数据源行不存在 ⇒ 同样按「拒绝一切」处理（拿不到开关状态 ⇒ 不放行）。

    ⚠️ 这是**体验层**（候选表清单不泄漏无权表名）；越权执行仍由
    ``execute_read_only`` 里的 ``assertTablesAllowed`` 兜底。
    """
    del roles  # 只保留在签名里（接口契约），不参与授权判定 —— 见 docstring
    if datasourceId is None:
        log.warning("未选定数据源：表 ACL 过滤未生效（无 ACL 域）")
        return None
    ds = await session.get(DataSource, datasourceId)
    if ds is None:
        log.warning("数据源 %s 不存在：拒绝一切表（fail-closed）", datasourceId)
        return frozenset()
    if not ds.table_acl_enabled:
        return None
    if userId is None:
        log.warning(
            "数据源 %s 开启了表 ACL 但调用方身份缺失：拒绝一切表（fail-closed）",
            datasourceId,
        )
        return frozenset()
    access = await getDataPermissionService().resolveEffective(
        session, user_id=userId, datasource_id=datasourceId
    )
    return None if access.fullAccess else access.tables


def _accessDeniedResult(
    tool_call_id: str, name: str, table_name: str
) -> ToolResult:
    normalized = normalizeTableName(table_name)
    return ToolResult(
        tool_call_id=tool_call_id,
        name=name,
        content=json.dumps(
            {
                "error": "TABLE_ACCESS_DENIED",
                "tables": [normalized] if normalized else [],
            },
            ensure_ascii=False,
        ),
        is_error=True,
    )


def _metadataBoundaryResult(
    tool_call_id: str, name: str, sql: str
) -> ToolResult | None:
    """元数据库边界拒绝结果；放行返回 None。

    ⚠️ **所有**边界拒绝（表不在白名单 / SQL 无法解析）都走这一个结构化错误码
    ``TABLE_NOT_IN_DATASOURCE``（F8）：LLM 侧看到的形态一致，且解析失败同样
    是**拒绝**（fail-closed），绝不回落成放行。
    """
    try:
        assertMetadataTableAllowed(sql)
    except MetadataTableNotAllowed as exc:
        # 拒绝必须留服务端痕迹（LLM 侧只看到统一的结构化错误码，
        # 运营看不到「谁在哪条 SQL 上被挡下」）。
        log.warning(
            "元数据库边界拒绝：tool=%s reason=%s tables=%s",
            name,
            exc.reason,
            list(exc.tables),
        )
        return ToolResult(
            tool_call_id=tool_call_id,
            name=name,
            content=json.dumps(
                {
                    "error": "TABLE_NOT_IN_DATASOURCE",
                    "tables": list(exc.tables),
                },
                ensure_ascii=False,
            ),
            is_error=True,
        )
    return None


# =============================================================================
# 5 个 handler
# =============================================================================


async def handle_list_tables(
    *,
    session: AsyncSession,
    pinnedReleaseId: int | None = None,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult:
    """列出 ontology 全部表（schema.table 格式，仅未软删除）。

    钉住了发布（P3c D27 冻结进 run 的 `semantic_release_id`）⇒ 读那一版快照；
    没钉住/钉不住 ⇒ 直读治理表（与现状逐字一致）。

    ``allowedTables`` 非 None ⇒ 只返回该用户在该数据源被授权的表（体验层）。
    """
    try:
        view = await loadToolOntology(session, pinnedReleaseId=pinnedReleaseId)
        if view is not None:
            return _listTablesFromView(view, allowedTables=allowedTables)
        stmt = (
            select(OntologyClass.source_table)
            .where(OntologyClass.valid_to.is_(None))
            .where(OntologyClass.source_table.isnot(None))
            .order_by(OntologyClass.source_table)
        )
        result = await session.execute(stmt)
        # 同一 source_table 可能对应多个 ontology_class：去重保序
        tables = list(dict.fromkeys(row[0] for row in result.fetchall()))
        if allowedTables is not None:
            tables = [t for t in tables if _tableAllowed(t, allowedTables)]
        return ToolResult(
            tool_call_id="",
            name="list_tables",
            content=json.dumps({"tables": tables}, ensure_ascii=False),
        )
    except Exception as exc:
        return _errorResult("", "list_tables", exc)


async def handle_describe_table(
    *,
    session: AsyncSession,
    table_name: str,
    pinnedReleaseId: int | None = None,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult:
    """返回指定表的列定义（property 行 + 类型 + 是否 PK/FK）。钉住语义同 list_tables。

    ``allowedTables`` 非 None 且未命中 ⇒ ``TABLE_ACCESS_DENIED``（is_error）。
    """
    if allowedTables is not None and not _tableAllowed(table_name, allowedTables):
        return _accessDeniedResult("", "describe_table", table_name)
    try:
        view = await loadToolOntology(session, pinnedReleaseId=pinnedReleaseId)
        if view is not None:
            return _describeTableFromView(view, table_name=table_name)
        return await _describeTableDirect(session=session, table_name=table_name)
    except Exception as exc:
        return _errorResult("", "describe_table", exc)


async def _describeTableDirect(
    *, session: AsyncSession, table_name: str
) -> ToolResult:
    """describe_table 的直读分支（未钉住 ⇒ 与现状逐字一致）。"""
    # 1. 找到对应的 ontology_class
    stmt = select(OntologyClass).where(
        OntologyClass.source_table == table_name,
        OntologyClass.valid_to.is_(None),
    )
    result = await session.execute(stmt)
    cls = result.scalar_one_or_none()
    if cls is None:
        return ToolResult(
            tool_call_id="",
            name="describe_table",
            content=json.dumps(
                {"error": "TABLE_NOT_FOUND", "detail": f"表 {table_name} 不存在"},
                ensure_ascii=False,
            ),
            is_error=True,
        )

    # 2. 读取属性列表
    propStmt = (
        select(OntologyProperty)
        .where(OntologyProperty.class_id == cls.id)
        .order_by(OntologyProperty.property_name)
    )
    propResult = await session.execute(propStmt)
    props = list(propResult.scalars().all())

    # 3. 外键目标 class_id → 表名（class_id 对 LLM 不可用：没有工具能映射）
    refIds = sorted({p.ref_class_id for p in props if p.ref_class_id})
    refTableById = await _loadClassTables(session, refIds)

    return ToolResult(
        tool_call_id="",
        name="describe_table",
        content=json.dumps(
            {
                "table": table_name,
                "column_format": DESCRIBE_TABLE_COLUMN_FORMAT,
                "columns": _describeColumns(props, refTableById),
            },
            ensure_ascii=False,
            default=str,
        ),
    )


def _describeColumns(props: list[Any], tableById: dict[int, str]) -> list[list[str]]:
    """列构造（直读与快照**共用**：ORM 行与 SnapshotProperty 字段名逐字对齐）。"""
    columns: list[list[str]] = []
    for prop in props:
        alias = prop.property_alias or ""
        if alias in (prop.property_name, prop.source_column):
            alias = ""
        flags = ",".join(
            flag
            for flag, enabled in (
                ("PK", prop.is_primary_key),
                ("FK", prop.is_foreign_key),
            )
            if enabled
        )
        ref = tableById.get(prop.ref_class_id, "") if prop.ref_class_id else ""
        columns.append(
            [
                prop.property_name,
                alias,
                prop.data_type,
                prop.source_column,
                flags,
                ref,
            ]
        )
    return columns


async def handle_sample_rows(
    *,
    session: AsyncSession,
    table_name: str,
    limit: int = SAMPLE_ROWS_DEFAULT_LIMIT,
    allowedTables: frozenset[str] | None = None,
    sql: str | None = None,
) -> ToolResult:
    """返回表前 N 行数据（直接 SQL 查询）。

    ⚠️ 元数据库边界（``TABLE_NOT_IN_DATASOURCE``）在 dispatcher 层校验；
    本 handler 只做授权过滤（``allowedTables``）。

    ``sql`` 由 dispatcher 传入（= 边界校验过的那一份，见 F6）；直接调用本
    handler 时按同一构造函数重新生成（``buildSampleRowsSql``），保证
    "校验的"与"执行的"永远是同一份字符串。
    """
    if allowedTables is not None and not _tableAllowed(table_name, allowedTables):
        return _accessDeniedResult("", "sample_rows", table_name)
    try:
        # 先确认表存在（通过 ontology_class）
        clsStmt = select(OntologyClass).where(
            OntologyClass.source_table == table_name,
            OntologyClass.valid_to.is_(None),
        )
        clsResult = await session.execute(clsStmt)
        if clsResult.scalar_one_or_none() is None:
            return ToolResult(
                tool_call_id="",
                name="sample_rows",
                content=json.dumps(
                    {"error": "TABLE_NOT_FOUND", "detail": f"表 {table_name} 不存在"},
                    ensure_ascii=False,
                ),
                is_error=True,
            )

        # SQL Guard 校验（校验的正是将执行的那一份）
        effectiveSql = sql or buildSampleRowsSql(table_name, normalizeSampleRowsLimit(limit))
        _assert_read_only(effectiveSql)

        result = await session.execute(text(effectiveSql))
        rows = [dict(row._mapping) for row in result.fetchall()]
        return ToolResult(
            tool_call_id="",
            name="sample_rows",
            content=json.dumps(
                {"rows": rows, "limit": normalizeSampleRowsLimit(limit)},
                ensure_ascii=False,
                default=str,
            ),
        )
    except SqlSafetyError as exc:
        return ToolResult(
            tool_call_id="",
            name="sample_rows",
            content=json.dumps({"error": "SQL_GUARD_REJECTED", "reason": str(exc)}, ensure_ascii=False),
            is_error=True,
        )
    except Exception as exc:
        return _errorResult("", "sample_rows", exc)


async def handle_execute_sql(
    *,
    session: AsyncSession,
    sql: str,
) -> ToolResult:
    """执行只读 SELECT（SQL Guard 必走）。"""
    try:
        _assert_read_only(sql)
        result = await session.execute(text(sql))
        rows = [dict(row._mapping) for row in result.fetchall()]
        return ToolResult(
            tool_call_id="",
            name="execute_sql",
            content=json.dumps(
                encodeExecuteSqlResult(rows), ensure_ascii=False, default=str
            ),
        )
    except SqlSafetyError as exc:
        return ToolResult(
            tool_call_id="",
            name="execute_sql",
            content=json.dumps({"error": "SQL_GUARD_REJECTED", "reason": str(exc)}, ensure_ascii=False),
            is_error=True,
        )
    except Exception as exc:
        return _errorResult("", "execute_sql", exc)


async def handle_list_joins(
    *,
    session: AsyncSession,
    tables: list[str] | str | None = None,
    pinnedReleaseId: int | None = None,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult:
    """列出 join 关系，渲染成 ``TABLE.COL -> TABLE.COL`` 文本边。钉住语义同 list_tables。

    - class_id 批量解析成表名；端点不可解析（软删类等）的边跳过；
    - 反向重复边（A→B 与 B→A 同列）去重，同表对不同列的多条边保留；
    - ``tables`` 非空时只保留任一端命中的边（大小写不敏感，支持裸表名）；
    - ``allowedTables`` 非 None ⇒ 两条端点都需在授权集内（否则边会泄漏表名）。
    """
    try:
        view = await loadToolOntology(session, pinnedReleaseId=pinnedReleaseId)
        if view is not None:
            return _listJoinsFromView(
                view, tables=tables, allowedTables=allowedTables
            )
        stmt = select(OntologyJoin).order_by(OntologyJoin.id)
        result = await session.execute(stmt)
        joins = list(result.scalars().all())

        classIds = sorted(
            {j.source_class_id for j in joins} | {j.target_class_id for j in joins}
        )
        tableById = await _loadClassTables(session, classIds)
        edges, skipped = _renderJoinEdges(
            joins, tableById, tables, allowedTables=allowedTables
        )
        if skipped:
            log.info("list_joins: 跳过 %d 条端点不可解析的边", skipped)
        return ToolResult(
            tool_call_id="",
            name="list_joins",
            content=json.dumps(
                {"count": len(edges), "edges": edges}, ensure_ascii=False
            ),
        )
    except Exception as exc:
        return _errorResult("", "list_joins", exc)


def _renderJoinEdges(
    joins: list[Any],
    tableById: dict[int, str],
    tables: list[str] | str | None,
    *,
    allowedTables: frozenset[str] | None = None,
) -> tuple[list[str], int]:
    """join 渲染管线（直读与快照**共用**：ORM Join 与 SnapshotJoin 字段对齐）。

    返回 (edges, skipped)：端点不可解析的边计入 skipped（调用方自行记日志）。
    """
    # LLM 可能把数组传成单个字符串：统一成列表再过滤（否则会逐字符迭代）
    if isinstance(tables, str):
        tables = [tables]
    wanted = {t.strip().upper() for t in (tables or []) if t.strip()}
    seen: set[tuple] = set()
    edges: list[str] = []
    skipped = 0
    for join in joins:
        sourceTable = tableById.get(join.source_class_id)
        targetTable = tableById.get(join.target_class_id)
        if not sourceTable or not targetTable:
            skipped += 1
            continue
        sourceCols = _joinColumns(join.source_columns)
        targetCols = _joinColumns(join.target_columns)
        key = tuple(sorted([
            (sourceTable.upper(), sourceCols),
            (targetTable.upper(), targetCols),
        ]))
        if key in seen:
            continue
        # 授权过滤放在去重之后：两条端点都无权 ⇒ 整条边不出现（否则会泄漏另一表名）
        if not (
            _tableAllowed(sourceTable, allowedTables)
            and _tableAllowed(targetTable, allowedTables)
        ):
            continue
        seen.add(key)
        if wanted and not (
            _matchesTable(sourceTable, wanted) or _matchesTable(targetTable, wanted)
        ):
            continue
        edges.append(
            _renderEdge(join, sourceTable, sourceCols, targetTable, targetCols)
        )
    return edges, skipped


def _joinColumns(value: object) -> tuple[str, ...]:
    """join 列字段（JSONB list）转成稳定 tuple。"""
    if isinstance(value, (list, tuple)):
        return tuple(str(v) for v in value)
    return (str(value),) if value else ()


def _matchesTable(tableName: str, wanted: set[str]) -> bool:
    """表名匹配：全名或裸表名（最后一个 . 之后）命中即可。"""
    upper = tableName.upper()
    return upper in wanted or upper.rsplit(".", 1)[-1] in wanted


def _renderEdge(
    join: OntologyJoin,
    sourceTable: str,
    sourceCols: tuple[str, ...],
    targetTable: str,
    targetCols: tuple[str, ...],
) -> str:
    """单条边渲染：``TABLE.COL -> TABLE.COL (LEFT) # 描述``。"""
    left = f"{sourceTable}.{','.join(sourceCols) or '*'}"
    right = f"{targetTable}.{','.join(targetCols) or '*'}"
    edge = f"{left} -> {right}"
    if (join.join_type or "INNER").upper() != "INNER":
        edge += f" ({join.join_type})"
    if join.description:
        edge += f" # {join.description}"
    return edge


async def _loadClassTables(
    session: AsyncSession, classIds: list[int]
) -> dict[int, str]:
    """class_id → source_table 批量解析（只取未软删、有表名的类）。"""
    if not classIds:
        return {}
    stmt = select(OntologyClass.id, OntologyClass.source_table).where(
        OntologyClass.id.in_(classIds),
        OntologyClass.valid_to.is_(None),
    )
    result = await session.execute(stmt)
    tableById: dict[int, str] = {}
    for row in result.fetchall():
        mapping = row._mapping
        if mapping.get("source_table"):
            tableById[mapping["id"]] = mapping["source_table"]
    return tableById


# =============================================================================
# 快照分支渲染（P3d D29）：从 ToolOntologyView 产出与直读**逐字节一致**的输出
# =============================================================================


def _listTablesFromView(
    view: ToolOntologyView,
    *,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult:
    """list_tables 的快照分支：按 source_table 排序 + 去重（直读口径）。"""
    tables = list(
        dict.fromkeys(
            sorted(
                c.source_table
                for c in view.classes
                if c.source_table is not None
            )
        )
    )
    if allowedTables is not None:
        tables = [t for t in tables if _tableAllowed(t, allowedTables)]
    return ToolResult(
        tool_call_id="",
        name="list_tables",
        content=json.dumps({"tables": tables}, ensure_ascii=False),
    )


def _describeTableFromView(
    view: ToolOntologyView, *, table_name: str
) -> ToolResult:
    """describe_table 的快照分支：列格式与直读一致（含 FK 目标表名解析）。"""
    matches = [c for c in view.classes if c.source_table == table_name]
    if len(matches) > 1:
        # 与直读 scalar_one_or_none 同口径：多行 ⇒ 异常 ⇒ 统一错误返回
        raise ValueError(f"表 {table_name} 对应多个类（{len(matches)} 个）")
    if not matches:
        return ToolResult(
            tool_call_id="",
            name="describe_table",
            content=json.dumps(
                {"error": "TABLE_NOT_FOUND", "detail": f"表 {table_name} 不存在"},
                ensure_ascii=False,
            ),
            is_error=True,
        )
    cls = matches[0]
    tableById = _tableByIdFromView(view)
    columns = _describeColumns(
        sorted(cls.properties, key=lambda p: p.property_name), tableById
    )
    return ToolResult(
        tool_call_id="",
        name="describe_table",
        content=json.dumps(
            {
                "table": table_name,
                "column_format": DESCRIBE_TABLE_COLUMN_FORMAT,
                "columns": columns,
            },
            ensure_ascii=False,
            default=str,
        ),
    )


def _listJoinsFromView(
    view: ToolOntologyView,
    *,
    tables: list[str] | str | None,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult:
    """list_joins 的快照分支：**同一条渲染管线**（_renderJoinEdges）。"""
    tableById = _tableByIdFromView(view)
    edges, _ = _renderJoinEdges(
        sorted(view.joins, key=lambda j: j.id),
        tableById,
        tables,
        allowedTables=allowedTables,
    )
    return ToolResult(
        tool_call_id="",
        name="list_joins",
        content=json.dumps({"count": len(edges), "edges": edges}, ensure_ascii=False),
    )


def _tableByIdFromView(view: ToolOntologyView) -> dict[int, str]:
    """合成 class_id → source_table（与直读 _loadClassTables 同口径：只取有表名的）。"""
    return {
        c.id: c.source_table
        for c in view.classes
        if c.source_table is not None
    }


# =============================================================================
# 统一错误返回
# =============================================================================


def _errorResult(tool_call_id: str, name: str, exc: Exception) -> ToolResult:
    """统一错误返回（is_error=True）。"""
    log.warning("tool %s failed: %s", name, exc)
    return ToolResult(
        tool_call_id=tool_call_id,
        name=name,
        content=json.dumps(
            {"error": type(exc).__name__, "detail": str(exc)},
            ensure_ascii=False,
        ),
        is_error=True,
    )


# =============================================================================
# dispatcher
# =============================================================================


async def dispatch_tool_call(
    tool_call: ToolCall,
    *,
    session: AsyncSession,
    pinnedReleaseId: int | None = None,
    userId: int | None = None,
    roles: tuple[str, ...] = (),
    datasourceId: int | None = None,
) -> ToolResult:
    """根据 tool_call.name 路由到对应 handler。

    所有 handler 共享同一个 AsyncSession（来自调用方注入）。
    `pinnedReleaseId` = 编排 run 创建时冻结的语义发布 id（P3c D27）⇒
    本体读工具改读那一版快照（D29）；不传 = 直读治理表（与现状一致）。

    身份（spec §9.2）显式线程化：``userId`` 是元数据库 users.id（int，ACL 口径），
    ``datasourceId`` 是本 run 选定的数据源。4 个读工具据此过滤候选表；
    **执行层守卫仍是安全边界**。

    ⚠️ ``roles`` 形参**保留在签名里只为接口契约**（调用方按既定签名传参），
    但**不参与授权判定**：admin 旁路统一由 ``resolveEffective`` 依据 **DB 里
    join 出来的角色码**决定（``fullAccess``）—— 信任调用方传进来的角色元组
    等于信任一份可伪造的输入。

    元数据库边界（spec §5.4）：``sample_rows`` / ``execute_sql`` 只允许引用
    平台自有表，seed 的业务表副本 ⇒ ``TABLE_NOT_IN_DATASOURCE``（is_error）。
    """
    name = tool_call.name
    args = tool_call.args

    try:
        allowedTables = None
        if name in _FILTERED_READ_TOOLS:
            allowedTables = await _resolveAllowedTables(
                session,
                userId=userId,
                roles=roles,
                datasourceId=datasourceId,
            )
        content_obj = await _routeToolContent(
            name,
            args,
            session,
            pinnedReleaseId,
            allowedTables=allowedTables,
        )
        if content_obj is None:
            return ToolResult(
                tool_call_id=tool_call.id,
                name=name,
                content=json.dumps(
                    {
                        "error": "UNKNOWN_TOOL",
                        "known_tools": ["list_tables", "describe_table", "sample_rows", "execute_sql", "list_joins"],
                    },
                    ensure_ascii=False,
                ),
                is_error=True,
            )

        # 注入 tool_call_id（handler 不知道 caller 传来的 tc）
        return ToolResult(
            tool_call_id=tool_call.id,
            name=content_obj.name,
            content=content_obj.content,
            is_error=content_obj.is_error,
        )
    except Exception as exc:
        return _errorResult(tool_call.id, name, exc)


async def _routeToolContent(
    name: str,
    args: dict,
    session: AsyncSession,
    pinnedReleaseId: int | None,
    *,
    allowedTables: frozenset[str] | None = None,
) -> ToolResult | None:
    """按工具名路由到 handler；未知工具 ⇒ None（调用方回 UNKNOWN_TOOL）。

    ``sample_rows`` / ``execute_sql`` 先过元数据库边界（§5.4）；其余读工具
    把授权集下传做体验层过滤。
    """
    if name == "list_tables":
        return await handle_list_tables(
            session=session,
            pinnedReleaseId=pinnedReleaseId,
            allowedTables=allowedTables,
        )
    if name == "describe_table":
        return await handle_describe_table(
            session=session,
            table_name=args["table_name"],
            pinnedReleaseId=pinnedReleaseId,
            allowedTables=allowedTables,
        )
    if name == "sample_rows":
        table_name = args["table_name"]
        # F6：``limit`` 来自 LLM 入参 ⇒ 先归一成有界 int；且**边界校验的 SQL
        # 与执行的 SQL 必须是同一份**（构造一次，两处使用）。
        limit = normalizeSampleRowsLimit(args.get("limit", SAMPLE_ROWS_DEFAULT_LIMIT))
        sql = buildSampleRowsSql(table_name, limit)
        rejected = _metadataBoundaryResult("", "sample_rows", sql)
        if rejected is not None:
            return rejected
        return await handle_sample_rows(
            session=session,
            table_name=table_name,
            limit=limit,
            allowedTables=allowedTables,
            sql=sql,
        )
    if name == "execute_sql":
        rejected = _metadataBoundaryResult("", "execute_sql", args["sql"])
        if rejected is not None:
            return rejected
        return await handle_execute_sql(session=session, sql=args["sql"])
    if name == "list_joins":
        return await handle_list_joins(
            session=session,
            tables=args.get("tables"),
            pinnedReleaseId=pinnedReleaseId,
            allowedTables=allowedTables,
        )
    return None


# =============================================================================
# OpenAI function schemas（供 LLM 看到）
# =============================================================================

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "list_tables",
            "description": "列出数据库中所有可用表（含 schema 前缀）",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_table",
            "description": "获取指定表的列定义",
            "parameters": {
                "type": "object",
                "properties": {"table_name": {"type": "string"}},
                "required": ["table_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sample_rows",
            "description": "返回指定表前 N 行数据",
            "parameters": {
                "type": "object",
                "properties": {
                    "table_name": {"type": "string"},
                    "limit": {"type": "integer", "default": 5},
                },
                "required": ["table_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_sql",
            "description": (
                "执行只读 SELECT 查询（禁止 DML/DDL）；最多返回 100 行，"
                "聚合/计数请直接在 SQL 内完成"
            ),
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_joins",
            "description": "列出已建模的 join 关系（TABLE.COL -> TABLE.COL 形式）",
            "parameters": {
                "type": "object",
                "properties": {
                    "tables": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "只返回涉及这些表的边（可传裸表名或 schema.table）；"
                            "不传返回全部"
                        ),
                    }
                },
            },
        },
    },
]
