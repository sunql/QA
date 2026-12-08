"""默认首页（工作台）聚合 service（批 6 T3）。

六块统计全部走 PG；**不碰 Neo4j**（图是镜像，可能滞后）。
只读：本模块**不写任何表**（本体资产统计是只读聚合）。

口径 SSOT：``docs/superpowers/specs/2026-12-07-home-dashboard-design.md`` §2.1
（「统计口径细则」）；SQL 片段在 ``app.services.home_dashboard_sql``。

⚠️ **本体资产口径已拆到独立模块**（批 6 T3 第 1 轮修复 MINOR-5）：
``app.services.home_dashboard_assets_service``（``collectOntologyAssets``）。
本模块只留编排层与其余五块统计，并 **re-export** ``collectOntologyAssets``
（保持 brief 约定的 ``app.services.home_dashboard_service.collectOntologyAssets``
引用路径可用）。本体资产的两条裁决（脏值过滤 / 多 owner 并集）与三条易读错的
口径（未归属桶 / 合计行 / KPI 派生）写在 assets 模块的 docstring 里。

⚠️ **「一次请求同快照」的聚合入口也已拆出**（批 6 T4）：
``app.services.home_dashboard_aggregate``（``collectHomeOverview`` /
``clearHomeDashboardCache``）。本模块体量被
``app/tests/unit/test_home_dashboard_service.py::
test_home_dashboard_service_is_slim_after_split`` **硬断言 ≤ 400 行**
⇒ 编排层必须另起模块。本模块用 PEP 562 的模块级 ``__getattr__`` **惰性**
re-export 那两个符号 ⇒ brief 约定的
``from app.services.home_dashboard_service import collectHomeOverview`` 仍可用，
且不产生 import 环（见 ``home_dashboard_aggregate`` 模块 docstring 的依赖方向）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import PermissionDeniedError
from app.domain.role_codes import parse_role_codes
from app.services.home_dashboard_assets_service import (
    ATTRIBUTION_SCHEMA_MATCH,
    collectOntologyAssets,
)
from app.services.home_dashboard_sql import (
    DATA_SOURCE_VISIBLE_SQL,
    QUALITY_COUNTS_SQL,
    selectDocumentCount,
    selectRecentCopilotTurns,
    selectRecentQuestions,
)
from app.services.workflow_approval_query import WorkflowApprovalQueryService

__all__ = [
    "ATTRIBUTION_SCHEMA_MATCH",
    "collectDocumentCount",
    "collectOntologyAssets",
    "collectPendingApprovals",
    "collectQualityIssueCounts",
    "collectRecentQuestions",
    "isDatasourceVisible",
    "resolveVisibleDatasourceIds",
]
# ⚠️ ``collectHomeOverview`` / ``clearHomeDashboardCache`` **不在** ``__all__`` 里：
# 它们由下面的 PEP 562 ``__getattr__`` **惰性**提供 ⇒ 静态分析看不见 ⇒ 写进
# ``__all__`` 会被 ruff F822 判为「未定义」。显式 import 仍然可用：
# ``from app.services.home_dashboard_service import collectHomeOverview``。

#: 经 PEP 562 惰性 re-export 的编排层符号（实现见
#: ``app.services.home_dashboard_aggregate``）。
_LAZY_REEXPORTS = frozenset({"clearHomeDashboardCache", "collectHomeOverview"})


def __getattr__(name: str) -> Any:
    """惰性 re-export 编排层符号（PEP 562）。

    ⚠️ **为什么不用普通 import**：``home_dashboard_aggregate`` 依赖本模块的
    ``collectXxx`` 系列 ⇒ 本模块若在导入期直接 import 聚合模块 ⇒ 循环导入
    （且导入顺序不同会有不同的失败形态）。惰性属性访问把解析推迟到**首次访问**
    —— 那时本模块早已加载完毕 ⇒ 单向依赖，无环。
    """
    if name in _LAZY_REEXPORTS:
        from app.services import home_dashboard_aggregate

        return getattr(home_dashboard_aggregate, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

#: 前端路由常量（首页卡片点进去的落点）。
CHAT_LINK_URL = "/chat"
COPILOT_LINK_URL = "/procurement/copilot"
APPROVAL_LINK_URL = "/workflow/approvals"
#: 近期提问来源标记。
SOURCE_CHAT = "CHAT"
SOURCE_COPILOT = "COPILOT"
#: 审批待办类型标记。
APPROVAL_ITEM_TYPE = "APPROVAL"
#: 审批标题的**最后**兜底（前面还有 definition_json.name / capability_code /
#: 被审对象 + matrix_code 几级 —— 见 ``_approvalTitle``）。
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
        "title": _approvalTitle(task, definition),
        "dueAt": task.due_at,
        "linkUrl": APPROVAL_LINK_URL,
        "type": APPROVAL_ITEM_TYPE,
    }


def _approvalTitle(task: Any, definition: Any) -> str:
    """审批标题（**多级兜底**；组合式标题逐条可区分）。

    ⚠️ ``WorkflowDefinition`` **没有** ``name`` 列（真实列：``domain_code`` /
    ``capability_code`` / ``version`` / ``definition_json`` / ``status`` /
    ``created_by``）⇒ 线上定义体多半也没有 ``name`` ⇒ 单一兜底文案会让
    **每条待办标题都一样**（用户分不出是哪一条）。

    ⚠️ **「被审对象标识」不足以逐条区分**（第 2 轮修复 IMPORTANT-2）：
    ``workflow_approval_service._createRoundTasks`` 建任务时把
    ``subject_id`` 写死成 ``str(instance.id)``、``subject_type`` 取矩阵项
    （默认 ``"workflow_instance"``）⇒ **同一实例**的多条矩阵任务
    ``subject_type`` / ``subject_id`` **完全一样** ⇒ 只拿它们当标题必然重复。
    真正**逐条唯一**的标识是 ``approval_task.matrix_code``
    （唯一约束 ``uq_approval_task_matrix = (instance_id, matrix_code)``）。

    取值顺序：

    1. **组合式**（``capability_code`` / 被审对象 / ``matrix_code`` **三者皆非空**才拼）：
       ``f"{capability_code} · {subject_type} {subject_id} · {matrix_code}"``
       —— 这是**最像人话**且**逐条唯一**的一级；
    2. ``definition_json["name"]``；
    3. ``definition.capability_code``（再退 ``domain_code``）；
    4. 被审对象 + ``matrix_code`` / 单个 ``matrix_code``（保住区分度）；
    5. 字面兜底 ``"待办审批"``。

    ⚠️ **区分度的准确表述**：**跨实例**的待办标题必然不同；**同一实例内**
    只有带上 ``matrix_code`` 才唯一（没有它就分不出同一实例的第 2、第 3 条）。
    """
    matrixCode = _text(getattr(task, "matrix_code", None))
    capabilityCode = _text(getattr(definition, "capability_code", None))
    subject = _subjectLabel(task)
    if matrixCode and capabilityCode and subject:
        return f"{capabilityCode} · {subject} · {matrixCode}"
    definitionJson = getattr(definition, "definition_json", None)
    if isinstance(definitionJson, Mapping):
        rawName = definitionJson.get("name")
        name = _text(rawName)
        if name:
            return name
    if capabilityCode:
        return capabilityCode
    if matrixCode and subject:
        return f"{subject} · {matrixCode}"
    if matrixCode:
        return matrixCode
    return DEFAULT_APPROVAL_TITLE


def _text(value: Any) -> str | None:
    """字符串化并去空白；非 str / 空 ⇒ None（避免拼出 ``None`` / 空串）。"""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _subjectLabel(task: Any) -> str | None:
    """被审对象标识（``subject_type`` + ``subject_id``）。

    ⚠️ 只用**非空**的部分拼（``subject_id`` 可能是空串）⇒ 拼不出东西返回 None
    （交由上一级兜底）。
    """
    subjectType = _text(getattr(task, "subject_type", None))
    subjectId = _text(getattr(task, "subject_id", None))
    parts = [part for part in (subjectType, subjectId) if part]
    return " ".join(parts) if parts else None
