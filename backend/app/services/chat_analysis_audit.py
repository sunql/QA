"""CHAT-02 分析面审计写入（V1.5.1 既有实现；V1.5.2 从路由层抽为小模块）。

- 创建事件（收藏 / 分析件）落 ``chat_query_favorite`` / ``chat_analysis_export``
  （``action=CREATE``）；
- 访问事件（下载 / 分享 / 复制 / 撤销）落**独立 entity_type**
  ``chat_analysis_access``（不放宽 ``audit_log.action`` 的 DB CHECK ⇒ 零迁移）；
- 审计失败即本次操作失败（不吞异常）。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.audit_service import AuditService


async def auditChatAction(
    session: AsyncSession,
    *,
    entityType: str,
    entityId: int,
    actor: str,
    after: dict[str, Any],
) -> None:
    """写一条创建 / 访问审计并提交（含原因；失败不吞）。"""
    await AuditService().record(
        session,
        entity_type=entityType,
        entity_id=entityId,
        action="CREATE",
        actor=actor,
        after=after,
    )
    await session.commit()


async def auditChatAccess(
    session: AsyncSession,
    *,
    exportId: int,
    actor: str,
    event: str,
    decision: str,
    reason: str | None = None,
) -> None:
    """访问事件审计（**独立 entity_type**：不改 ``audit_log.action`` 的 CHECK）。"""
    await auditChatAction(
        session,
        entityType="chat_analysis_access",
        entityId=exportId,
        actor=actor,
        after={
            "event": event,
            "decision": decision,
            "reason": reason,
            "export_id": exportId,
        },
    )
