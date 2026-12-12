"""P0-08 C05：历史会话的二次授权（撤权后不得靠所有权继续看失权内容）。

归属（``session_ownership``，P0-08）与数据权限（P0-01 / P0-07）是**两个独立
维度**：会话仍属于甲，不代表甲当下仍有权查看其中的正文 / 引用 / 证据。本模块
把 P0-07 的权威复核入口接到「历史回放 / 续问 / 引用」读面：

1. **已知数据源绑定**（``session_query_state.datasource_id``）⇒ 逐源用
   authoritative 重算；失去 ⇒ ``TableAccessDenied``（403），权威库不可用 ⇒
   ``TableAclUnavailable``（503）。这是 ``revalidateSessionReadAccess``。
2. **无法确定影响范围** ⇒ **隔离相关回答**，而不是整段放行：
   - 历史 assistant 消息带 SQL，但无法归因到唯一数据源 ⇒ 隔离该条；
   - 能归因到唯一数据源，但 SQL 依赖的**表**已失权 ⇒ 隔离该条；
   - 文档问答引用（``citations``）指向的文档已归档 / 失去密级 / 关闭 AI
     上下文 / 已删除 ⇒ 隔离该条。

**幂等 / 不改写历史数据**：隔离只发生在**响应装配**阶段（``model_copy`` 生成
新对象），不动 ``session_message`` 原行；恢复授权后同一请求又能看到原内容。

**身份边界**：stub / anonymous 的 ``dbUserId`` 为空（无 DB 主键）⇒ 无法重算
授权，与 P0-07 入口同口径只做权威版本健康检查；隔离裁同样跳过这类身份
（生产 real-auth 下 ``dbUserId`` 恒有值）。admin 保持跨用户视角（P0-08 T05）。
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import DataSource, DocumentCatalog, SessionQueryState
from app.domain.schemas import ChatMessageRead, SessionMessagesResponse
from app.services.data_table_keys import extractReferencedTables
from app.services.document_clearance import buildClearanceFilter
from app.services.sensitive_access_gate import (
    assertSensitiveAccessCurrent,
    revalidateSessionDataAccess,
)

logger = logging.getLogger(__name__)

#: 被隔离回答的占位正文（中性，不含原正文 / 引用 / 附件地址 / 费用）。
ISOLATED_HISTORY_CONTENT = "该回答依赖的数据权限已变更，内容已隔离；如需继续，请重新发起查询。"

_ACTIVE_DOCUMENT_STATUS = "ACTIVE"


async def revalidateSessionReadAccess(
    session: AsyncSession, *, sessionId: str, userId: int | None
) -> int:
    """历史读 / 续问 / 引用读取前的权威复核（沿 P0-07 语义）。

    薄封装而非另写一套：唯一事实源是 ``revalidateSessionDataAccess``
    （按会话查询状态里的数据源逐个用新会话 + authoritative 重算）。

    Raises:
        TableAccessDenied: 会话绑定的某数据源已失去全部授权（403）。
        TableAclUnavailable: 权威库不可用（503，受控拒绝，绝不使用旧允许值）。
    """
    return await revalidateSessionDataAccess(
        session, sessionId=sessionId, userId=userId
    )


async def isolateUnverifiableHistory(
    session: AsyncSession,
    *,
    sessionId: str,
    user: CurrentUser,
    response: SessionMessagesResponse,
) -> SessionMessagesResponse:
    """无法确定影响范围时隔离相关回答（不整段放行）。

    只在能复核的身份（有 DB 主键、非 admin）上执行；stub / anonymous 的
    ``dbUserId`` 为空时保持既有回放行为（与 P0-07 入口同口径）。
    """
    if user.dbUserId is None or _isAdmin(user) or not response.messages:
        return response

    datasourceIds = await _distinctDatasourceIds(session, sessionId)
    datasource = (
        await session.get(DataSource, datasourceIds[0])
        if len(datasourceIds) == 1
        else None
    )
    clearance = await buildClearanceFilter(session, user)

    isolatedMessages: list[ChatMessageRead] = []
    changed = False
    for message in response.messages:
        shouldIsolate = await _shouldIsolate(
            session,
            message=message,
            userId=user.dbUserId,
            datasource=datasource,
            datasourceCount=len(datasourceIds),
            clearance=clearance,
        )
        if shouldIsolate:
            isolatedMessages.append(_isolateMessage(message))
            changed = True
        else:
            isolatedMessages.append(message)

    if not changed:
        return response
    return response.model_copy(update={"messages": isolatedMessages})


async def _shouldIsolate(
    session: AsyncSession,
    *,
    message: ChatMessageRead,
    userId: int,
    datasource: DataSource | None,
    datasourceCount: int,
    clearance: list[str],
) -> bool:
    """单条回答是否必须隔离（True ⇒ 用中性占位替换正文与全部引用负载）。"""
    if message.role != "assistant":
        # user 行只是本人的提问，不是「旧结果」；隔离它会破坏对话结构。
        return False

    # 文档问答引用：按**当前**文档状态复核（归档 / 密级 / AI 上下文开关）。
    if message.citations:
        return await _citationsUnverifiable(session, message.citations, clearance)

    # SQL 结果：必须能归因到唯一数据源，且所需表仍在授权范围内。
    if message.sql:
        if datasource is None or datasourceCount != 1:
            return True
        return await _sqlTablesNoLongerAllowed(
            message.sql, datasource=datasource, userId=userId
        )

    # 图表 / 明细表 / 多步快照：没有 SQL / 引用可核对来源。
    if (
        message.chart_option is not None
        or message.table_option is not None
        or message.steps_snapshot is not None
    ):
        # 唯一数据源 ⇒ 会话级复核（revalidateSessionReadAccess）已覆盖；
        # 无绑定 / 多源无法归因 ⇒ 隔离，避免放行无法核验的旧结果。
        return datasource is None or datasourceCount != 1

    return False


async def _sqlTablesNoLongerAllowed(
    sql: str, *, datasource: DataSource, userId: int
) -> bool:
    """历史 SQL 引用的表是否仍全部授权（False ⇒ 可安全保留；True ⇒ 隔离）。

    解析失败 ⇒ 隔离（不能证明安全）；权威库不可用 ⇒ ``TableAclUnavailable``
    向上传播（503），**不得**当作放行。
    """
    dialect = str(getattr(datasource.type, "value", datasource.type))
    try:
        tables = extractReferencedTables(sql, dialect)
    except TableAclUnavailable:
        return True
    if not tables:
        return False
    try:
        await assertSensitiveAccessCurrent(
            datasourceId=datasource.id,
            userId=userId,
            requiredTables=tables,
        )
    except TableAccessDenied:
        return True
    return False


async def _citationsUnverifiable(
    session: AsyncSession,
    citations: list[dict],
    clearance: list[str],
) -> bool:
    """引用里任一文档当前不可达 ⇒ 隔离（True）。"""
    documentIds: set[str] = set()
    for citation in citations:
        if not isinstance(citation, dict):
            return True
        documentId = citation.get("document_id")
        if not documentId:
            # 没有文档标识 ⇒ 无法核对来源 ⇒ 隔离。
            return True
        documentIds.add(str(documentId))
    if not documentIds:
        return False

    rows = (
        await session.execute(
            select(
                DocumentCatalog.document_id,
                DocumentCatalog.status,
                DocumentCatalog.security_level,
                DocumentCatalog.ai_context_enabled,
            ).where(DocumentCatalog.document_id.in_(documentIds))
        )
    ).all()
    accessible = {
        row.document_id
        for row in rows
        if _statusOf(row.status) == _ACTIVE_DOCUMENT_STATUS
        and _levelOf(row.security_level) in clearance
        and bool(row.ai_context_enabled)
    }
    return not documentIds.issubset(accessible)


async def _distinctDatasourceIds(
    session: AsyncSession, sessionId: str
) -> list[int]:
    rows = (
        await session.execute(
            select(SessionQueryState.datasource_id)
            .where(
                SessionQueryState.session_id == sessionId,
                SessionQueryState.datasource_id.is_not(None),
            )
            .distinct()
        )
    ).scalars().all()
    return [int(value) for value in rows]


def _isolateMessage(message: ChatMessageRead) -> ChatMessageRead:
    """生成隔离后的**新**消息对象（不修改入参，保持不可变约定）。"""
    return message.model_copy(
        update={
            "content": ISOLATED_HISTORY_CONTENT,
            "sql": None,
            "chart_type": None,
            "chart_option": None,
            "table_option": None,
            "visual_rationale": None,
            "query_plan": None,
            "steps_snapshot": None,
            "agent_trace": None,
            "report_sections": None,
            "citations": None,
        }
    )


def _statusOf(value: object) -> str:
    return str(getattr(value, "value", value)).upper()


def _levelOf(value: object) -> str:
    return str(getattr(value, "value", value))


def _isAdmin(user: CurrentUser) -> bool:
    return "admin" in (user.roles or [])
