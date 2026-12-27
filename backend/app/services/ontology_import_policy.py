"""ONT-09 导入确认的策略式拒绝（权限/摘要/修订/冲突/预检/幂等键）。

集中本包对外承诺的**拒绝码与审计载荷**构造（每次拒绝写一条
``ONTOLOGY_IMPORT / REJECT`` 审计），避免分散在服务主流程里。
"""

from __future__ import annotations

from typing import Any, NoReturn

from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, ValidationError
from app.services.knowledge.draft_change_service import DraftItemInput
from app.services.knowledge.draft_preflight import (
    PREFLIGHT_PROTOCOL_VERSION,
    preflightItems,
)
from app.services.ontology_import_audit import ImportAuditTrail
from app.services.ontology_template_service import (
    DRAFT_WRITE_BLOCKER,
    DRAFT_WRITE_MESSAGE,
)

#: 拒绝 / 审计码（导入确认）。
CODE_TEMPLATE_INVALID = "ONT09_TEMPLATE_INVALID"
CODE_PREVIEW_STALE = "ONT09_PREVIEW_STALE"
CODE_CONFLICT_PRESENT = "ONT09_CONFLICT_PRESENT"
CODE_DRAFT_NOT_SUPPORTED = "ONT09_DRAFT_NOT_SUPPORTED"
CODE_PREFLIGHT_FAILED = "ONT09_PREFLIGHT_FAILED"
CODE_DRAFT_DISABLED = "ONT09_DRAFT_DISABLED"
CODE_DRAFT_KEY_CONFLICT = "ONT09_DRAFT_KEY_CONFLICT"
CODE_DRAFT_UPSTREAM_FAILED = "ONT09_DRAFT_UPSTREAM_FAILED"
CODE_BASELINE_DRIFTED = "DRAFT_BASELINE_DRIFTED"
CODE_NO_CHANGES = "NO_CHANGES"

#: 单个模板最多返回多少条问题 / 冲突 / 不支持项（防响应体失控）。
MAX_LISTED_ISSUES = 50


class ImportRejectionPolicy:
    """导入确认的拒绝路径（统一审计 + 结构化错误码）。"""

    def __init__(self, trail: ImportAuditTrail) -> None:
        self._trail = trail

    async def invalidTemplate(
        self, session: AsyncSession, actor: CurrentUser, preview: Any
    ) -> NoReturn:
        issues = [
            issue.model_dump(mode="json", by_alias=True) for issue in preview.issues
        ]
        await self._trail.reject(
            session,
            actor,
            ValidationError(
                f"导入模板校验未通过：{preview.error_count} 个错误，请先修复后重试",
                details={
                    "code": CODE_TEMPLATE_INVALID,
                    "issues": issues[:MAX_LISTED_ISSUES],
                    "issueCount": len(issues),
                    "writesPerformed": 0,
                },
            ),
            {"code": CODE_TEMPLATE_INVALID, "errorCount": len(issues)},
        )

    async def verifyBindings(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        inputDigest: str,
        expectedInputDigest: str,
        baseReleaseId: int | None,
        expectedBaseReleaseId: int | None,
        previewDigest: str,
        expectedPreviewDigest: str,
    ) -> None:
        if expectedInputDigest != inputDigest:
            await self._previewStale(
                session, actor, "inputDigest", expectedInputDigest, inputDigest
            )
        if expectedBaseReleaseId != baseReleaseId:
            await self._baselineDrifted(
                session, actor, expectedBaseReleaseId, baseReleaseId
            )
        if expectedPreviewDigest != previewDigest:
            await self._previewStale(
                session,
                actor,
                "previewDigest",
                expectedPreviewDigest,
                previewDigest,
            )

    async def _previewStale(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        field: str,
        expected: str,
        actual: str,
    ) -> NoReturn:
        message = (
            "模板内容与预览时不一致，请重新预览后再确认"
            if field == "inputDigest"
            else "预览摘要与当前生效数据不一致（预览后发生并发修改），请重新预览"
        )
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                message,
                details={
                    "code": CODE_PREVIEW_STALE,
                    "field": field,
                    "expected": expected,
                    "actual": actual,
                    "writesPerformed": 0,
                },
            ),
            {
                "code": CODE_PREVIEW_STALE,
                "field": field,
                "expected": expected,
                "actual": actual,
            },
        )

    async def _baselineDrifted(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        expectedBaseId: int | None,
        currentBaseId: int | None,
    ) -> NoReturn:
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                "预览基线已变化（生效发布已切换），请重新预览后再确认",
                details={
                    "code": CODE_BASELINE_DRIFTED,
                    "expectedBaseReleaseId": expectedBaseId,
                    "currentBaseReleaseId": currentBaseId,
                    "writesPerformed": 0,
                },
            ),
            {
                "code": CODE_BASELINE_DRIFTED,
                "expectedBaseReleaseId": expectedBaseId,
                "currentBaseReleaseId": currentBaseId,
            },
        )

    async def conflicts(
        self, session: AsyncSession, actor: CurrentUser, preview: Any
    ) -> None:
        conflicts = [
            item.model_dump(mode="json", by_alias=True)
            for item in preview.changes
            if item.status == "conflict"
        ]
        if not conflicts:
            return
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                f"模板存在 {len(conflicts)} 项冲突，请先解决后再确认",
                details={
                    "code": CODE_CONFLICT_PRESENT,
                    "conflicts": conflicts[:MAX_LISTED_ISSUES],
                    "writesPerformed": 0,
                },
            ),
            {"code": CODE_CONFLICT_PRESENT, "conflictCount": len(conflicts)},
        )

    async def unsupported(
        self, session: AsyncSession, actor: CurrentUser, unsupported: tuple[Any, ...]
    ) -> NoReturn:
        entries = [
            {
                "code": entry.code,
                "entityType": entry.entityType,
                "entityCode": entry.entityCode,
                "message": entry.message,
                "fixHint": entry.fixHint,
            }
            for entry in unsupported
        ]
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                f"有 {len(entries)} 项差异无法用统一草稿（INT-02）表达，未创建草稿",
                details={
                    "code": CODE_DRAFT_NOT_SUPPORTED,
                    "unsupported": entries[:MAX_LISTED_ISSUES],
                    "writesPerformed": 0,
                },
            ),
            {
                "code": CODE_DRAFT_NOT_SUPPORTED,
                "unsupported": entries[:MAX_LISTED_ISSUES],
            },
        )

    async def assertPreflightOk(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        draftInputs: list[DraftItemInput],
        *,
        excludeDraftKey: str | None = None,
    ) -> None:
        result = await preflightItems(
            session, draftInputs, excludeDraftKey=excludeDraftKey
        )
        if result.ok:
            return
        issues = [issue.asJson() for issue in result.issues]
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                f"统一草稿预检未通过（{len(issues)} 个问题），未创建草稿",
                details={
                    "code": CODE_PREFLIGHT_FAILED,
                    "protocolVersion": PREFLIGHT_PROTOCOL_VERSION,
                    "issues": issues[:MAX_LISTED_ISSUES],
                    "writesPerformed": 0,
                },
            ),
            {
                "code": CODE_PREFLIGHT_FAILED,
                "protocolVersion": PREFLIGHT_PROTOCOL_VERSION,
                "issues": issues[:MAX_LISTED_ISSUES],
            },
        )

    async def keyConflict(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        key: str,
        reason: str,
    ) -> NoReturn:
        await self._trail.reject(
            session,
            actor,
            ConflictError(
                f"草稿键 {key} 冲突：{reason}",
                details={
                    "code": CODE_DRAFT_KEY_CONFLICT,
                    "draftKey": key,
                    "reason": reason,
                    "writesPerformed": 0,
                },
            ),
            {"code": CODE_DRAFT_KEY_CONFLICT, "draftKey": key, "reason": reason},
        )

    def draftDisabledError(self) -> ConflictError:
        """草稿层关闭（依赖不可用）：构造错误，不写审计（保持零写入）。"""
        return ConflictError(
            DRAFT_WRITE_MESSAGE,
            details={
                "code": CODE_DRAFT_DISABLED,
                "blocker": DRAFT_WRITE_BLOCKER,
                "target": "draft",
                "writesPerformed": 0,
            },
        )


__all__ = [
    "CODE_BASELINE_DRIFTED",
    "CODE_CONFLICT_PRESENT",
    "CODE_DRAFT_DISABLED",
    "CODE_DRAFT_KEY_CONFLICT",
    "CODE_DRAFT_NOT_SUPPORTED",
    "CODE_DRAFT_UPSTREAM_FAILED",
    "CODE_NO_CHANGES",
    "CODE_PREFLIGHT_FAILED",
    "CODE_PREVIEW_STALE",
    "CODE_TEMPLATE_INVALID",
    "MAX_LISTED_ISSUES",
    "ImportRejectionPolicy",
]
