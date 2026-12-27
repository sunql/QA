"""ONT-09 批量确认（apply）：接入 INT-02 统一草稿服务（**只生成草稿**）。

口径
----
1. **零直写**：本服务只调用 ``draftChangeService.openDraft`` 建草稿；绝不写
   ``ontology_class / ontology_property / ontology_join / ontology_relation``。
2. **三件事实重验**（预览 → 确认）：模板输入摘要 ``inputDigest``、基线发布号
   ``baseReleaseId``、预览摘要 ``previewDigest`` 任一不符 ⇒ 拒绝并留审计。
3. **批次幂等**：同一份已确认差异 ⇒ 确定性批次键；重复提交返回同一草稿
   （不重复建行）；已撤销/已驳回则分配新后缀键（保留旧批次历史）。
4. **失败无半成品**：预检失败 / 上游草稿服务异常 ⇒ 不产生草稿行（异常路径
   rollback）；拒绝原因写 ``audit_log``（``ONTOLOGY_IMPORT`` + ``REJECT``）。
5. **契约缺口不静默**：JOIN 变更 / 不支持的字段 ⇒ 显式 ``ONT09_*`` 拒绝码；
   不把「未知/上游缺陷」当作成功（如 C1 草稿服务异常 ⇒ 明确 409 上游失败）。
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any, NoReturn

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.dependencies import CurrentUser
from app.domain.exceptions import ConflictError, DomainError
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.schemas.ontology_template import (
    OntologyImportApplyRequest,
    OntologyImportApplyResult,
)
from app.services.knowledge.draft_change_service import (
    DraftItemInput,
    draftChangeService,
)
from app.services.ontology_import_audit import ImportAuditTrail
from app.services.ontology_import_policy import (
    CODE_DRAFT_DISABLED,
    CODE_DRAFT_UPSTREAM_FAILED,
    CODE_NO_CHANGES,
    ImportRejectionPolicy,
)
from app.services.ontology_template_digest import (
    IMPORT_PROTOCOL_VERSION,
    canonicalDigest,
    draftKeyBase,
)
from app.services.ontology_template_excel import parseExcelTemplate
from app.services.ontology_template_import_plan import (
    DraftPlanItem,
    buildDraftPlan,
)
from app.services.ontology_template_json import parseJsonTemplate
from app.services.ontology_template_service import (
    LiveSnapshot,
    OntologyTemplateService,
)
from app.services.ontology_template_validation import ParsedTemplate

logger = logging.getLogger(__name__)

#: 自动批次键后缀重试上限（-r2 … -r100）。
MAX_DRAFT_KEY_SUFFIX = 100

_INACTIVE_STATUSES = frozenset({"REVOKED", "REJECTED"})


def _groupStatus(rows: list[KnowledgeDraftChange]) -> str:
    statuses = {row.status for row in rows}
    if statuses == {"PUBLISHED"}:
        return "PUBLISHED"
    if "REVOKED" in statuses:
        return "REVOKED"
    if "REJECTED" in statuses:
        return "REJECTED"
    if "APPROVED" in statuses:
        return "APPROVED"
    return "DRAFT"


def _signatureFromItems(items: tuple[DraftPlanItem, ...]) -> str:
    return canonicalDigest(
        [
            {
                "kind": item.kind,
                "operation": item.operation,
                "targetId": item.targetId,
                "payload": item.payload,
            }
            for item in items
        ]
    )


def _signatureFromRows(rows: list[KnowledgeDraftChange]) -> str:
    ordered = sorted(rows, key=lambda row: row.item_order)
    return canonicalDigest(
        [
            {
                "kind": row.target_kind,
                "operation": row.operation,
                "targetId": row.target_id,
                "payload": dict(row.payload or {}),
            }
            for row in ordered
        ]
    )


def _itemsByKind(kinds: list[str]) -> dict[str, int]:
    return dict(sorted(Counter(kinds).items()))


class OntologyImportService:
    """导入确认服务（封装摘要重验 / 幂等 / 草稿创建 / 审计）。"""

    def __init__(self, templateService: OntologyTemplateService | None = None) -> None:
        self._templateService = templateService or OntologyTemplateService()
        self._trail = ImportAuditTrail()
        self._rejections = ImportRejectionPolicy(self._trail)

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------

    async def applyJson(
        self,
        session: AsyncSession,
        payload: Any,
        *,
        request: OntologyImportApplyRequest,
        actor: CurrentUser,
    ) -> OntologyImportApplyResult:
        """JSON 模板批量确认（只生成草稿）。"""
        self._assertDraftEnabled()
        snapshot = await self._templateService.loadLiveSnapshot(session)
        parsed = parseJsonTemplate(
            payload,
            file_name="template.json",
            existing_class_names=snapshot.existingClassNames,
            existing_parent_by_code=snapshot.existingParentByCode,
        )
        return await self._applyParsed(
            session, parsed, snapshot, request=request, actor=actor
        )

    async def applyExcel(
        self,
        session: AsyncSession,
        data: bytes,
        *,
        fileName: str,
        request: OntologyImportApplyRequest,
        actor: CurrentUser,
    ) -> OntologyImportApplyResult:
        """Excel 模板批量确认（只生成草稿）。"""
        self._assertDraftEnabled()
        snapshot = await self._templateService.loadLiveSnapshot(session)
        parsed = parseExcelTemplate(
            data,
            file_name=fileName,
            existing_class_names=snapshot.existingClassNames,
            existing_parent_by_code=snapshot.existingParentByCode,
        )
        return await self._applyParsed(
            session, parsed, snapshot, request=request, actor=actor
        )

    # ------------------------------------------------------------------
    # 主体
    # ------------------------------------------------------------------

    async def _applyParsed(
        self,
        session: AsyncSession,
        parsed: ParsedTemplate,
        snapshot: LiveSnapshot,
        *,
        request: OntologyImportApplyRequest,
        actor: CurrentUser,
    ) -> OntologyImportApplyResult:
        baseId, preview, inputDigest, previewDigest, plan = (
            await self._validatedPlan(session, actor, parsed, snapshot)
        )
        idempotent = await self._earlyIdempotent(
            session,
            request=request,
            planItems=plan.items,
            currentInputDigest=inputDigest,
            currentPreviewDigest=previewDigest,
            preview=preview,
        )
        if idempotent is not None:
            return idempotent
        await self._rejections.verifyBindings(
            session, actor,
            inputDigest=inputDigest, expectedInputDigest=request.input_digest,
            baseReleaseId=baseId, expectedBaseReleaseId=request.base_release_id,
            previewDigest=previewDigest, expectedPreviewDigest=request.preview_digest,
        )
        if not plan.items:
            return self._noChangesResult(
                baseId=baseId, inputDigest=inputDigest,
                previewDigest=previewDigest, summary=preview.summary,
            )
        draftInputs = self._toDraftInputs(plan.items)
        return await self._resolveAndCreate(
            session,
            actor,
            request=request,
            planItems=plan.items,
            draftInputs=draftInputs,
            preview=preview,
            baseId=baseId,
            inputDigest=inputDigest,
            previewDigest=previewDigest,
        )

    async def _resolveAndCreate(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        request: OntologyImportApplyRequest,
        planItems: tuple[DraftPlanItem, ...],
        draftInputs: list[DraftItemInput],
        preview: Any,
        baseId: int | None,
        inputDigest: str,
        previewDigest: str,
    ) -> OntologyImportApplyResult:
        key, existingRows = await self._resolveTargetKey(
            session,
            actor,
            baseKey=request.draft_key or draftKeyBase(previewDigest),
            explicit=request.draft_key is not None,
            signature=_signatureFromItems(planItems),
        )
        if existingRows is not None:
            return self._existingResult(
                rows=existingRows,
                key=key,
                preview=preview,
                inputDigest=inputDigest,
                previewDigest=previewDigest,
            )
        # 批内跨域检查排除本请求的目标键自身：同摘要并发时先到者已提交的
        # 同一批次不得被误报为「另一未发布草稿占用」；其他批次照旧报冲突。
        await self._rejections.assertPreflightOk(
            session, actor, draftInputs, excludeDraftKey=key
        )
        return await self._openDraft(
            session,
            actor,
            key=key,
            draftInputs=draftInputs,
            items=planItems,
            preview=preview,
            baseId=baseId,
            inputDigest=inputDigest,
            previewDigest=previewDigest,
        )

    async def _validatedPlan(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        parsed: ParsedTemplate,
        snapshot: LiveSnapshot,
    ) -> tuple[int | None, Any, str, str, Any]:
        """重算预览/差异并拒绝非法模板、冲突与不支持项（零写入）。"""
        baseId = await self._templateService.activeReleaseId(session)
        preview = self._templateService.buildPreview(
            parsed, snapshot, baseReleaseId=baseId
        )
        if parsed.hasErrors or parsed.template is None or preview.has_errors:
            await self._rejections.invalidTemplate(session, actor, preview)
        inputDigest = preview.input_digest or ""
        previewDigest = preview.preview_digest or ""
        await self._rejections.conflicts(session, actor, preview)
        plan = buildDraftPlan(parsed, preview, snapshot)
        if plan.unsupported:
            await self._rejections.unsupported(session, actor, plan.unsupported)
        return baseId, preview, inputDigest, previewDigest, plan

    def _noChangesResult(
        self,
        *,
        baseId: int | None,
        inputDigest: str,
        previewDigest: str,
        summary: Any,
    ) -> OntologyImportApplyResult:
        return OntologyImportApplyResult(
            protocol_version=IMPORT_PROTOCOL_VERSION,
            draft_key=None,
            status=CODE_NO_CHANGES,
            created=False,
            idempotent=False,
            base_release_id=baseId,
            input_digest=inputDigest,
            preview_digest=previewDigest,
            item_count=0,
            items_by_kind={},
            summary=summary,
            message="模板与现行生效版无差异，未创建草稿",
        )

    def _toDraftInputs(
        self, items: tuple[DraftPlanItem, ...]
    ) -> list[DraftItemInput]:
        return [
            DraftItemInput(
                kind=item.kind,
                operation=item.operation,
                targetId=item.targetId,
                payload=dict(item.payload),
            )
            for item in items
        ]

    async def _earlyIdempotent(
        self,
        session: AsyncSession,
        *,
        request: OntologyImportApplyRequest,
        planItems: tuple[DraftPlanItem, ...],
        currentInputDigest: str,
        currentPreviewDigest: str,
        preview: Any,
    ) -> OntologyImportApplyResult | None:
        """重复提交同一批次（含发布后的重试）⇒ 幂等返回既有草稿，不重复发布。"""
        if request.input_digest != currentInputDigest or not request.preview_digest:
            return None
        key = request.draft_key or draftKeyBase(request.preview_digest)
        rows = await self._loadDraftRows(session, key)
        if not rows or _groupStatus(rows) in _INACTIVE_STATUSES:
            return None
        if planItems and _signatureFromRows(rows) != _signatureFromItems(planItems):
            return None
        return self._existingResult(
            rows=rows,
            key=key,
            preview=preview,
            inputDigest=currentInputDigest,
            previewDigest=request.preview_digest or currentPreviewDigest,
        )

    def _assertDraftEnabled(self) -> None:
        if getSettings().enableKnowledgeDraft:
            return
        # 开关关闭 = 依赖不可用：零写入直接拒绝（不写审计 / 不建草稿）
        raise self._rejections.draftDisabledError()

    # ------------------------------------------------------------------
    # 幂等与草稿创建
    # ------------------------------------------------------------------

    async def _loadDraftRows(
        self, session: AsyncSession, draftKey: str
    ) -> list[KnowledgeDraftChange]:
        rows = (
            await session.execute(
                select(KnowledgeDraftChange)
                .where(KnowledgeDraftChange.draft_key == draftKey)
                .order_by(KnowledgeDraftChange.item_order)
            )
        ).scalars().all()
        return list(rows)

    async def _resolveTargetKey(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        baseKey: str,
        explicit: bool,
        signature: str,
    ) -> tuple[str, list[KnowledgeDraftChange] | None]:
        if explicit:
            rows = await self._loadDraftRows(session, baseKey)
            if not rows:
                return baseKey, None
            await self._checkExisting(session, actor, baseKey, rows, signature)
            return baseKey, rows
        key = baseKey
        for attempt in range(1, MAX_DRAFT_KEY_SUFFIX + 1):
            rows = await self._loadDraftRows(session, key)
            if not rows:
                return key, None
            if (
                _signatureFromRows(rows) == signature
                and _groupStatus(rows) not in _INACTIVE_STATUSES
            ):
                return key, rows
            key = f"{baseKey}-r{attempt + 1}"
        await self._rejections.keyConflict(
            session, actor, baseKey, "重复批次键过多"
        )

    async def _checkExisting(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        key: str,
        rows: list[KnowledgeDraftChange],
        signature: str,
    ) -> None:
        status = _groupStatus(rows)
        if _signatureFromRows(rows) != signature:
            await self._rejections.keyConflict(
                session, actor, key, f"已存在不同内容的草稿（状态={status}）"
            )
        if status in _INACTIVE_STATUSES:
            await self._rejections.keyConflict(
                session, actor, key, f"草稿已{status}，请使用新的 draftKey 重新提交"
            )

    def _existingResult(
        self,
        *,
        rows: list[KnowledgeDraftChange],
        key: str,
        preview: Any,
        inputDigest: str,
        previewDigest: str,
    ) -> OntologyImportApplyResult:
        releaseIds = {row.release_id for row in rows if row.release_id is not None}
        releaseId = next(iter(releaseIds)) if len(releaseIds) == 1 else None
        return OntologyImportApplyResult(
            protocol_version=IMPORT_PROTOCOL_VERSION,
            draft_key=key,
            status=_groupStatus(rows),
            created=False,
            idempotent=True,
            base_release_id=rows[0].base_release_id,
            input_digest=inputDigest,
            preview_digest=previewDigest,
            item_count=len(rows),
            items_by_kind=_itemsByKind([row.target_kind for row in rows]),
            summary=preview.summary,
            release_id=releaseId,
            message="同一批次已存在：未重复创建（幂等）",
        )

    async def _openDraft(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        key: str,
        draftInputs: list[DraftItemInput],
        items: tuple[DraftPlanItem, ...],
        preview: Any,
        baseId: int | None,
        inputDigest: str,
        previewDigest: str,
    ) -> OntologyImportApplyResult:
        try:
            group = await draftChangeService.openDraft(
                session, draftKey=key, items=draftInputs, actor=actor.userId
            )
        except DomainError as exc:
            converged = await self._convergeConcurrentExisting(
                session, actor, key=key, items=items,
                preview=preview, inputDigest=inputDigest, previewDigest=previewDigest,
            )
            if converged is not None:
                return converged
            await self._recordDomainReject(session, actor, key, exc)
            raise
        except Exception as exc:  # noqa: BLE001 - 上游异常必须 fail-closed 且可审计
            # 同摘要并发确认：另一个请求先提交了同一批次 ⇒ 唯一索引冲突 ⇒
            # 回滚本请求后按既有批次幂等返回（不产生重复行 / 不报上游失败）。
            converged = await self._convergeConcurrentExisting(
                session, actor, key=key, items=items,
                preview=preview, inputDigest=inputDigest, previewDigest=previewDigest,
            )
            if converged is not None:
                return converged
            await self._openFailed(session, actor, key, draftInputs, exc)
        kinds = _itemsByKind([item.kind for item in items])
        await self._recordCreatedAudit(
            session, actor, key=key, status=group.status, itemCount=len(group.items),
            kinds=kinds, baseId=baseId, inputDigest=inputDigest,
            previewDigest=previewDigest,
        )
        return self._createdResult(
            key=key,
            status=group.status,
            itemCount=len(group.items),
            kinds=kinds,
            summary=preview.summary,
            baseId=baseId,
            inputDigest=inputDigest,
            previewDigest=previewDigest,
        )

    async def _convergeConcurrentExisting(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        key: str,
        items: tuple[DraftPlanItem, ...],
        preview: Any,
        inputDigest: str,
        previewDigest: str,
    ) -> OntologyImportApplyResult | None:
        """并发建草稿失败后回读：同摘要 → 幂等返回；异内容/非法状态 → 409。

        回读不到任何行 ⇒ 返回 ``None``，由调用方按原错误路径处理（审计后上抛）。
        ``openDraft`` 既有「重复建草稿」409 语义不变，仅由本层收敛为幂等。
        """
        await self._trail.rollbackQuietly(session)
        rows = await self._loadDraftRows(session, key)
        if not rows:
            return None
        status = _groupStatus(rows)
        signatureMatches = _signatureFromRows(rows) == _signatureFromItems(items)
        if not signatureMatches or status in _INACTIVE_STATUSES:
            reason = (
                "并发提交的批次内容不一致"
                if not signatureMatches
                else f"草稿已{status}，请使用新的 draftKey 重新提交"
            )
            await self._rejections.keyConflict(session, actor, key, reason)
        return self._existingResult(
            rows=rows,
            key=key,
            preview=preview,
            inputDigest=inputDigest,
            previewDigest=previewDigest,
        )

    async def _recordDomainReject(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        key: str,
        exc: DomainError,
    ) -> None:
        """草稿服务领域错误（非并发收敛）：写拒绝审计后由调用方原样上抛。"""
        code = (
            (exc.details or {}).get("code")
            if isinstance(exc.details, dict)
            else None
        )
        await self._trail.record(
            session,
            actor,
            action="REJECT",
            payload={"code": code or CODE_DRAFT_UPSTREAM_FAILED, "draftKey": key},
        )

    async def _recordCreatedAudit(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        *,
        key: str,
        status: str,
        itemCount: int,
        kinds: dict[str, int],
        baseId: int | None,
        inputDigest: str,
        previewDigest: str,
    ) -> None:
        await self._trail.record(
            session,
            actor,
            action="CREATE",
            payload={
                "draftKey": key,
                "status": status,
                "baseReleaseId": baseId,
                "inputDigest": inputDigest,
                "previewDigest": previewDigest,
                "itemCount": itemCount,
                "itemsByKind": kinds,
            },
        )

    def _createdResult(
        self,
        *,
        key: str,
        status: str,
        itemCount: int,
        kinds: dict[str, int],
        summary: Any,
        baseId: int | None,
        inputDigest: str,
        previewDigest: str,
    ) -> OntologyImportApplyResult:
        return OntologyImportApplyResult(
            protocol_version=IMPORT_PROTOCOL_VERSION,
            draft_key=key,
            status=status,
            created=True,
            idempotent=False,
            base_release_id=baseId,
            input_digest=inputDigest,
            preview_digest=previewDigest,
            item_count=itemCount,
            items_by_kind=kinds,
            summary=summary,
            release_id=None,
            message="草稿已创建（生效版在审批发布前不变）",
        )

    async def _openFailed(
        self,
        session: AsyncSession,
        actor: CurrentUser,
        key: str,
        draftInputs: list[DraftItemInput],
        exc: Exception,
    ) -> NoReturn:
        """上游草稿服务异常：回滚 → 写拒绝审计 → 显式 409（不留半成品）。"""
        await self._trail.rollbackQuietly(session)
        logger.exception(
            "导入草稿创建失败（上游草稿服务）：draftKey=%s items=%s",
            key,
            len(draftInputs),
        )
        await self._trail.record(
            session,
            actor,
            action="REJECT",
            payload={
                "code": CODE_DRAFT_UPSTREAM_FAILED,
                "draftKey": key,
                "blocker": "INT-02",
                "errorType": type(exc).__name__,
            },
        )
        raise ConflictError(
            "导入草稿创建失败：草稿服务（INT-02）处理该批次出错，本次未写入任何草稿",
            details={
                "code": CODE_DRAFT_UPSTREAM_FAILED,
                "blocker": "INT-02",
                "errorType": type(exc).__name__,
                "writesPerformed": 0,
            },
        ) from exc


ontologyImportService = OntologyImportService()

__all__ = [
    "CODE_DRAFT_DISABLED",
    "CODE_NO_CHANGES",
    "MAX_DRAFT_KEY_SUFFIX",
    "OntologyImportService",
    "ontologyImportService",
]
