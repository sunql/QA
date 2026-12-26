"""ONT-09 导入确认的审计写入（拒绝原因 / 成功回执）。

口径
----
- 每次**拒绝**写一条 ``audit_log``：``entity_type="ONTOLOGY_IMPORT"``、
  ``action="REJECT"``、``after_json`` 含结构化拒绝码 ⇒ 拒绝原因可审计；
- 每次**成功建草稿**写 ``action="CREATE"``（draftKey / 摘要 / 项数）；
- 审计写入失败只记日志、不掩盖主流程结论（主错误照常上抛）；
- 写审计前先 ``rollback``，避免上游异常留下的坏事务连累审计提交。
"""

from __future__ import annotations

import logging
from typing import Any, NoReturn

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import DomainError
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)

#: 审计实体类型（≤50 字符）。
AUDIT_ENTITY = "ONTOLOGY_IMPORT"


class ImportAuditTrail:
    """导入确认的审计轨迹（拒绝 / 成功）。"""

    def __init__(self) -> None:
        self._audit = AuditService()

    async def reject(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        error: DomainError,
        payload: dict[str, Any],
    ) -> NoReturn:
        """记录拒绝原因后抛出领域错误。"""
        await self.record(session, actor, action="REJECT", payload=payload)
        raise error

    async def record(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        """写一条导入审计；失败只记日志，不掩盖主错误。"""
        try:
            await self.rollbackQuietly(session)
            await self._audit.record(
                session,
                entity_type=AUDIT_ENTITY,
                entity_id=None,  # type: ignore[arg-type] - 批次无整数主键（走 after_json）
                action=action,
                actor=actor.userId,
                actor_departments=actor.departments,
                after=payload,
            )
            await session.commit()
        except Exception:  # noqa: BLE001 - 审计失败不应掩盖主流程结论
            logger.exception("导入审计写入失败：action=%s payload=%s", action, payload)
            await self.rollbackQuietly(session)

    async def rollbackQuietly(self, session: AsyncSession) -> None:
        """静默回滚（rollback 自身失败只记日志）。"""
        try:
            await session.rollback()
        except Exception:  # noqa: BLE001
            logger.exception("导入事务 rollback 失败")


__all__ = ["AUDIT_ENTITY", "ImportAuditTrail"]
