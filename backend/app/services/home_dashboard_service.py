"""默认首页（工作台）聚合 service（批 6 T3）。

六块统计全部走 PG；**不碰 Neo4j**（图是镜像，可能滞后）。
只读：本模块**不写任何表**（本体资产统计是只读聚合）。

口径 SSOT：``docs/superpowers/specs/2026-12-07-home-dashboard-design.md`` §2.1
（「统计口径细则」）；SQL 片段在 ``app.services.home_dashboard_sql``。

⚠️ **两条裁决（T2 审查产出，本模块必须落地）**：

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
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any

import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import PermissionDeniedError
from app.domain.models import DataSource
from app.domain.role_codes import parse_role_codes
from app.services.home_dashboard_sql import (
    DATA_SOURCE_VISIBLE_SQL,
    QUALITY_COUNTS_SQL,
    selectClassSetCounts,
    selectDocumentCount,
    selectKpiCountsByDatasource,
    selectRecentCopilotTurns,
    selectRecentQuestions,
    selectSchemaCacheRows,
    selectValidOntologyClasses,
)
from app.services.schema_data_sanitize import sanitizeSchemaData
from app.services.schema_table_index import SchemaTableIndex, buildSchemaTableIndex
from app.services.workflow_approval_query import WorkflowApprovalQueryService

#: 归属口径标记（设计稿 §2.1：未来接入 ``procurement_source_binding`` 则加 ``BOUND``）。
ATTRIBUTION_SCHEMA_MATCH = "SCHEMA_MATCH"
#: 前端路由常量（首页卡片点进去的落点）。
CHAT_LINK_URL = "/chat"
COPILOT_LINK_URL = "/procurement/copilot"
APPROVAL_LINK_URL = "/workflow/approvals"
#: 近期提问来源标记。
SOURCE_CHAT = "CHAT"
SOURCE_COPILOT = "COPILOT"
#: 审批待办类型标记。
APPROVAL_ITEM_TYPE = "APPROVAL"
#: 审批标题兜底（``WorkflowDefinition`` **没有** ``name`` 列 ⇒ 常态走兜底）。
DEFAULT_APPROVAL_TITLE = "待办审批"


def isDatasourceVisible(
    visibleRoles: str | None,
    *,
    roleCodes: Sequence[str],
    isAdmin: bool,
) -> bool:
    """数据源对该用户是否可见（纯函数）。

    - admin 恒可见全部（短路，不受 ``visible_roles`` 限制）；
    - ``visible_roles`` 为 NULL/空 ⇒ 全员可见（向后兼容存量）；
    - 否则用户任一角色命中即可见。
    """
    if isAdmin:
        return True
    codes = parse_role_codes(visibleRoles)
    if not codes:
        return True
    return bool(set(codes) & set(roleCodes))


async def resolveVisibleDatasourceIds(
    session: AsyncSession,
    *,
    roleCodes: Sequence[str],
    isAdmin: bool,
) -> list[int]:
    """可见数据源 id 列表（``is_active`` 为真 **且** 角色可见）。"""
    rows = (await session.execute(text(DATA_SOURCE_VISIBLE_SQL))).all()
    return [
        int(row.id)
        for row in rows
        if bool(row.is_active)
        and isDatasourceVisible(
            row.visible_roles, roleCodes=roleCodes, isAdmin=isAdmin
        )
    ]


# ---------------------------------------------------------------------------
# 本体资产（按可见数据源归属）
# ---------------------------------------------------------------------------


async def collectOntologyAssets(
    session: AsyncSession,
    *,
    datasourceIds: Sequence[int],
) -> dict[str, Any]:
    """本体资产统计：每个可见数据源一行 + 未归属桶 + 合计行。

    返回 ``{"rows": [...], "unbound": {...}, "totals": {...}}``；每个计数块含
    ``classCount / propertyCount / metricCount / kpiCount / joinCount /
    relationCount`` 六个键。

    口径（设计稿 §2.1 统计口径表，逐条）：

    | 列 | 口径 |
    |---|---|
    | classCount | ``\\|C(ds)\\|``（C(ds) = ``source_table`` 命中该 ds 表名集合的有效类） |
    | propertyCount | ``ontology_property WHERE class_id ∈ C(ds)`` |
    | metricCount | ``ontology_metric WHERE target_class_id ∈ C(ds)`` |
    | kpiCount | ``kpi_catalog WHERE datasource_id = ds`` |
    | joinCount | ``ontology_join WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)`` |
    | relationCount | ``ontology_relation WHERE source_class_id ∈ C(ds) OR target_class_id ∈ C(ds)`` |

    - **未归属桶** = 全部有效类 − Σ 各 ds 的 C(ds)，按同一规则计数；
    - **合计行** = 全库计数（独立算，**不等于**各行之和：一条关联横跨两个数据源
      ⇒ 会被两行各记一次）。
    """
    ids = sorted({int(value) for value in datasourceIds})
    sources = await _loadDatasourceNames(session, ids)
    # 已删除的数据源不出行（FK 约束下它的缓存行 / KPI 行也不存在 ⇒ 计数恒 0，
    # 只会在首页留一行空名字的数据源）。
    ids = [datasourceId for datasourceId in ids if datasourceId in sources]
    classes = await _loadValidClasses(session)
    indexes = _buildDatasourceIndexes(await _loadSchemaRows(session, ids))
    classIdsByDatasource = {
        datasourceId: _classIdsForIndex(indexes.get(datasourceId), classes)
        for datasourceId in ids
    }
    kpiCounts, totalKpiCount = await _loadKpiCountsByDatasource(session)
    rows = await _collectDatasourceRows(
        session,
        ids=ids,
        sources=sources,
        classIdsByDatasource=classIdsByDatasource,
        kpiCounts=kpiCounts,
    )
    boundIds = {classId for values in classIdsByDatasource.values() for classId in values}
    unboundIds = tuple(classId for classId, _ in classes if classId not in boundIds)
    unboundCounts = await _classSetCounts(session, unboundIds)
    visibleKpiCount = sum(kpiCounts.get(datasourceId, 0) for datasourceId in ids)
    totalsCounts = await _classSetCounts(session, tuple(classId for classId, _ in classes))
    return {
        "rows": rows,
        "unbound": _assetCounts(
            len(unboundIds),
            unboundCounts,
            max(totalKpiCount - visibleKpiCount, 0),
        ),
        "totals": _assetCounts(len(classes), totalsCounts, totalKpiCount),
    }


async def _loadDatasourceNames(
    session: AsyncSession, datasourceIds: Sequence[int]
) -> dict[int, str]:
    """数据源 id → 名称（不存在的 id 不出现在结果里）。"""
    if not datasourceIds:
        return {}
    rows = (
        await session.execute(
            sa.select(DataSource.id, DataSource.name).where(
                DataSource.id.in_(list(datasourceIds))
            )
        )
    ).all()
    return {int(row.id): row.name for row in rows}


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


async def _collectDatasourceRows(
    session: AsyncSession,
    *,
    ids: Sequence[int],
    sources: Mapping[int, str],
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
                "datasourceName": sources.get(datasourceId, ""),
                **_assetCounts(
                    len(classIds), counts, kpiCounts.get(datasourceId, 0)
                ),
                "attribution": ATTRIBUTION_SCHEMA_MATCH,
            }
        )
    return rows


async def _classSetCounts(
    session: AsyncSession, classIds: Sequence[int]
) -> dict[str, int]:
    """一个类集合上的四项计数（属性 / 指标 / 关联 / 语义关系）。"""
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
    （否则「合计行」会漏掉未绑定的 KPI）。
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


# ---------------------------------------------------------------------------
# 文档数 / 质量问题 / 近期提问
# ---------------------------------------------------------------------------


async def collectDocumentCount(
    session: AsyncSession,
    *,
    clearanceLevels: Sequence[str],
) -> int:
    """当前用户密级可见范围内的文档数。

    空密级列表 ⇒ 直接返回 0（不发 SQL）：``in_([])`` 的「恒假」语义虽正确，
    但空列表更像是「调用方没算出可见范围」⇒ 显式短路更好读。
    """
    levels = [level for level in clearanceLevels if level]
    if not levels:
        return 0
    row = (await session.execute(selectDocumentCount(levels))).one()
    return int(row[0] or 0)


async def collectQualityIssueCounts(session: AsyncSession) -> dict[str, int]:
    """质量问题两类分列 + 合计。

    - ``dqViolationCount`` = ``SUM(data_quality_violation_sample.total_violations)``；
    - ``workbookIssueCount`` = ``COUNT(workbook_issue WHERE review_status='OPEN')``；
    - ``total`` = 两者之和。
    """
    row = (await session.execute(text(QUALITY_COUNTS_SQL))).one()
    dqCount = int(row.dq_violation_count or 0)
    workbookCount = int(row.workbook_issue_count or 0)
    return {
        "dqViolationCount": dqCount,
        "workbookIssueCount": workbookCount,
        "total": dqCount + workbookCount,
    }


async def collectRecentQuestions(
    session: AsyncSession,
    *,
    userId: str,
    limit: int,
) -> list[dict[str, Any]]:
    """近期提问（chat / doc_qa + Copilot 两源合并，按提问时间倒序取 limit 条）。

    每条返回 ``{"source", "question", "askedAt", "conversationId", "linkUrl"}``。

    ⚠️ **归属口径**：chat / doc_qa 取「``user_id`` 是本人 **或** ``user_id IS NULL``」
    （存量匿名行 = 设计的「公共区」）；Copilot 严格按会话归属人隔离。
    """
    cap = max(int(limit), 0)
    if cap == 0:
        return []
    chatRows = (await session.execute(selectRecentQuestions(userId, cap))).all()
    copilotRows = (
        await session.execute(selectRecentCopilotTurns(userId, cap))
    ).all()
    items = [_chatQuestionItem(row) for row in chatRows]
    items += [_copilotQuestionItem(row) for row in copilotRows]
    items = [item for item in items if item["question"]]
    items.sort(key=_askedAtSortKey, reverse=True)
    return items[:cap]


def _chatQuestionItem(row: Any) -> dict[str, Any]:
    """chat / doc_qa 提问项（问题文本取 ``content``，见 SQL 模块说明）。"""
    return {
        "source": SOURCE_CHAT,
        "question": row.question,
        "askedAt": row.asked_at,
        "conversationId": row.conversation_id,
        "linkUrl": CHAT_LINK_URL,
    }


def _copilotQuestionItem(row: Any) -> dict[str, Any]:
    """Copilot 提问项（``conversation_id`` 是 UUID ⇒ 归一成字符串）。"""
    conversationId = row.conversation_id
    return {
        "source": SOURCE_COPILOT,
        "question": row.question,
        "askedAt": row.asked_at,
        "conversationId": str(conversationId) if conversationId is not None else None,
        "linkUrl": COPILOT_LINK_URL,
    }


def _askedAtSortKey(item: Mapping[str, Any]) -> datetime:
    """排序键：naive 时间补 UTC  tzinfo，避免 naive/aware 混排抛 TypeError。"""
    value = item.get("askedAt")
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


# ---------------------------------------------------------------------------
# 流程待办
# ---------------------------------------------------------------------------


async def collectPendingApprovals(
    session: AsyncSession,
    *,
    actor: str,
    roles: Sequence[str],
    isRealIdentity: bool,
    limit: int,
) -> dict[str, Any]:
    """流程待办（唯一口径 = ``WorkflowApprovalQueryService.listMyApprovals``）。

    返回 ``{"items": [...], "total": int, "available": bool}``。

    ⚠️ **未实名 ⇒ 降级不报错**：待办是**跨用户读**，未验签的 stub 头可冒充任意账号
    ⇒ ``listMyApprovals`` 会抛 ``PermissionDeniedError``。首页对这类用户**不展示
    待办**（``available=False``），而不是把整个首页打成 500。
    """
    if not isRealIdentity:
        return {"items": [], "total": 0, "available": False}
    try:
        rows, total = await WorkflowApprovalQueryService().listMyApprovals(
            session,
            actor=actor,
            roles=list(roles),
            isRealIdentity=True,
            limit=max(int(limit), 0),
        )
    except PermissionDeniedError:
        # 理论上不可达（上面已判 isRealIdentity）—— 兜底：宁可降级不展示。
        return {"items": [], "total": 0, "available": False}
    return {
        "items": [_approvalItem(task, instance, definition) for task, instance, definition in rows],
        "total": int(total),
        "available": True,
    }


def _approvalItem(task: Any, instance: Any, definition: Any) -> dict[str, Any]:
    """待办项（``id`` = 审批任务 id；``dueAt`` 可为 None）。"""
    return {
        "id": int(task.id),
        "title": _approvalTitle(definition),
        "dueAt": task.due_at,
        "linkUrl": APPROVAL_LINK_URL,
        "type": APPROVAL_ITEM_TYPE,
    }


def _approvalTitle(definition: Any) -> str:
    """审批标题。

    ⚠️ ``WorkflowDefinition`` **没有** ``name`` 列（只有 domain_code /
    capability_code / version / definition_json）⇒ 常态走兜底文案；
    这里仍按「先 ``name`` 列、再 ``definition_json.name``、最后兜底」的顺序取，
    便于将来定义体加名字时无需改本函数。
    """
    name = getattr(definition, "name", None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    definitionJson = getattr(definition, "definition_json", None)
    if isinstance(definitionJson, Mapping):
        rawName = definitionJson.get("name")
        if isinstance(rawName, str) and rawName.strip():
            return rawName.strip()
    return DEFAULT_APPROVAL_TITLE
