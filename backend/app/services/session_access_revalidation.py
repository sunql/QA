"""P0-08 C05：历史会话的二次授权（撤权后不得靠所有权继续看失权内容）。

归属（``session_ownership``，P0-08）与数据权限（P0-01 / P0-07）是**两个独立
维度**：会话仍属于甲，不代表甲当下仍有权查看其中的正文 / 引用 / 证据。

本模块保留**会话级**入口 ``revalidateSessionReadAccess``：按
``session_query_state.datasource_id`` 逐源用 authoritative 重算，失去 ⇒
``TableAccessDenied``（403），权威库不可用 ⇒ ``TableAclUnavailable``（503）。

**逐条消息**的隔离语义自 P0-09 T02 起搬到 ``history_visibility``：那里是四个
入口（历史回放 / 导出 / 续问上下文 / 证据）共用的求值器。本模块只保留旧导入
路径的再导出，避免调用方与测试出现两套名字。
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.history_visibility import (  # noqa: F401 - 兼容再导出
    ISOLATED_HISTORY_CONTENT,
    HistoryVisibility,
    MessageVisibilityInput,
    isolateUnverifiableHistory,
)
from app.services.sensitive_access_gate import revalidateSessionDataAccess

__all__ = [
    "ISOLATED_HISTORY_CONTENT",
    "HistoryVisibility",
    "MessageVisibilityInput",
    "isolateUnverifiableHistory",
    "revalidateSessionReadAccess",
]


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
