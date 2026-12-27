"""V1.5.2 B2 · RULE-01 Δ · AI 规则候选 → 人工审阅 → 规则版本追踪。

协议版本 **``v152-rule01/1.0``**（交 A4 / A5 / C4）。

不变量
------
1. **只生成草稿**：候选转审阅只落 ``DRAFT`` 规则版本；不审批、不发布、
   不执行、不写生效版 ⇒ 候选**不自动执行**；
2. **未获准不影响执行**：``DRAFT`` / ``APPROVED`` 不被 ``evaluate`` 或
   ``BusinessRuleRegistry`` 消费（保持旧生效版；无生效版则 404）；
3. **可追踪**：候选 ID / 来源坐标 / 输入版本 / 审阅人写入
   ``business_rule_set.note`` 的协议 JSON；审批与发布结果 = 规则版本既有列；
   候选侧 ``draft_ref = rule:{code}@{version}`` + ``ACCEPTED`` 事件快照；
4. **同一事务**：规则版本 + 候选状态 + 候选事件 + 审计 outbox 一次提交；
5. **无外部动作**：只读写规则表 / 候选表 / 审计；不触碰业务表。

⚠️ 不新增迁移：``business_rule_set.note``（0228 已建、此前未用）承载溯源 JSON。
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.business_rule_models import STATUS_PUBLISHED, BusinessRuleSet
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.models import DocumentCatalog
from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_ACCEPTED,
    CANDIDATE_STATUS_PROPOSED,
    CANDIDATE_TYPE_RULE,
    EVENT_ACCEPTED,
    ModelingCandidate,
    ModelingCandidateEvent,
    ModelingRun,
)
from app.services.business_rule.rule_catalog_service import business_rule_service
from app.services.business_rule.rule_model import parseTable

logger = logging.getLogger(__name__)

#: 审阅协议版本（交接给 A4 / A5 / C4）。
REVIEW_PROTOCOL_VERSION = "v152-rule01/1.0"

#: 候选 → 规则版本的追踪引用前缀。
DRAFT_REF_PREFIX = "rule:"

#: ``modeling_candidate.draft_ref`` 列宽 64 ⇒ 规则编码上限 48（余出 ``rule:@version``）。
MAX_RULE_CODE_LENGTH = 48

#: 错误码（写入 ``details.code``）。
CODE_CANDIDATE_NOT_FOUND = "RULE_REVIEW_CANDIDATE_NOT_FOUND"
CODE_CANDIDATE_NOT_RULE = "RULE_REVIEW_CANDIDATE_NOT_RULE"
CODE_CANDIDATE_NOT_PENDING = "RULE_REVIEW_CANDIDATE_NOT_PENDING"
CODE_SOURCE_REQUIRED = "RULE_REVIEW_SOURCE_REQUIRED"
CODE_DEFINITION_MISSING = "RULE_REVIEW_DEFINITION_MISSING"
CODE_DEFINITION_INVALID = "RULE_REVIEW_DEFINITION_INVALID"
CODE_MISMATCH = "RULE_REVIEW_CODE_MISMATCH"
CODE_CODE_TOO_LONG = "RULE_REVIEW_CODE_TOO_LONG"
CODE_DRAFT_EXISTS = "RULE_REVIEW_DRAFT_EXISTS"


def _now() -> datetime:
    return datetime.now(UTC)


def draftRefOf(code: str, version: int) -> str:
    """候选侧追踪引用：``rule:{code}@{version}``（≤ 64 列宽）。"""
    return f"{DRAFT_REF_PREFIX}{code}@{int(version)}"


def candidatePayloadDigest(payload: Mapping[str, Any]) -> str:
    """候选载荷的稳定摘要（canonical JSON 的 sha256）。"""
    raw = json.dumps(
        dict(payload),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def encodeReviewLink(link: Mapping[str, Any]) -> str:
    """溯源 JSON 的规范编码（存 ``business_rule_set.note``）。"""
    return json.dumps(
        dict(link),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def decodeReviewLink(note: str | None) -> dict[str, Any] | None:
    """读取溯源（非协议 JSON / 旧行 ⇒ ``None``，不抛错）。"""
    if not note:
        return None
    try:
        data = json.loads(note)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("protocolVersion") != REVIEW_PROTOCOL_VERSION:
        return None
    return data


def parseCandidateDefinition(
    payload: Mapping[str, Any], targetKey: str
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """规范化候选 payload 里的决策表定义。

    返回 ``(definition, errorCode, errorMessage)``；``errorCode is None`` 表示通过。

    - 缺 ``definition`` ⇒ ``RULE_REVIEW_DEFINITION_MISSING``；
    - 非对象 / JSON 字符串解析失败 ⇒ ``RULE_REVIEW_DEFINITION_INVALID``；
    - ``payload.ruleCode`` 与 ``definition.code`` 冲突 ⇒ ``RULE_REVIEW_CODE_MISMATCH``；
    - ``code`` 超过 48 ⇒ ``RULE_REVIEW_CODE_TOO_LONG``（容纳 ``draft_ref`` 列宽）。
    """
    if not isinstance(payload, Mapping):
        return None, CODE_DEFINITION_INVALID, "候选 payload 不是对象"
    raw = payload.get("definition")
    if raw is None:
        return None, CODE_DEFINITION_MISSING, "候选 payload 缺 definition（决策表定义）"
    parsed, error = _loadDefinition(raw)
    if error is not None or parsed is None:
        return None, CODE_DEFINITION_INVALID, error or "definition 不合法"
    definition = _fillDefinitionIdentity(parsed, payload=payload, targetKey=targetKey)
    mismatch = _checkCode(definition, payload)
    if mismatch is not None:
        return None, mismatch[0], mismatch[1]
    code = str(definition.get("code") or "").strip()
    if len(code) > MAX_RULE_CODE_LENGTH:
        return (
            None,
            CODE_CODE_TOO_LONG,
            f"ruleCode 超过 {MAX_RULE_CODE_LENGTH} 字符（draft_ref 列宽 64）",
        )
    return definition, None, None


def _loadDefinition(raw: Any) -> tuple[Mapping[str, Any] | None, str | None]:
    value = raw
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None, "definition 不是合法 JSON"
    if not isinstance(value, Mapping):
        return None, "definition 必须是对象"
    return value, None


def _fillDefinitionIdentity(
    definition: Mapping[str, Any],
    *,
    payload: Mapping[str, Any],
    targetKey: str,
) -> dict[str, Any]:
    """定义缺身份键时由 payload 同名字段补齐（不覆盖定义里已有的值）。"""
    result = dict(definition)
    payloadCode = str(payload.get("ruleCode") or "").strip()
    if not str(result.get("code") or "").strip():
        if payloadCode:
            result["code"] = payloadCode
        elif category := _codeFromTargetKey(targetKey):
            result["code"] = category
    if not str(result.get("name") or "").strip() and payload.get("ruleName"):
        result["name"] = str(payload["ruleName"])
    if not str(result.get("domain") or "").strip() and payload.get("domain"):
        result["domain"] = str(payload["domain"])
    if not str(result.get("description") or "").strip() and payload.get("description"):
        result["description"] = str(payload["description"])
    return result


def _codeFromTargetKey(targetKey: str) -> str | None:
    if not targetKey.startswith(DRAFT_REF_PREFIX):
        return None
    code = targetKey[len(DRAFT_REF_PREFIX) :].strip()
    return code or None


def _checkCode(
    definition: Mapping[str, Any], payload: Mapping[str, Any]
) -> tuple[str, str] | None:
    payloadCode = str(payload.get("ruleCode") or "").strip()
    if not payloadCode:
        return None
    definitionCode = str(definition.get("code") or "").strip()
    if definitionCode and definitionCode != payloadCode:
        return (
            CODE_MISMATCH,
            f"payload.ruleCode={payloadCode} 与 definition.code={definitionCode} 不一致",
        )
    return None


def _inputVersion(run: ModelingRun | None) -> dict[str, Any]:
    """C4 输入版本（运行期模型 / 提示版本 + 授权范围坐标）。"""
    if run is None:
        return {
            "runId": None,
            "scopeKey": None,
            "modelVersion": None,
            "promptVersion": None,
            "sourceIds": [],
            "tableNames": [],
            "documentIds": [],
        }
    return {
        "runId": int(run.id),
        "scopeKey": run.scope_key,
        "modelVersion": run.model_version,
        "promptVersion": run.prompt_version,
        "sourceIds": list(run.source_ids or []),
        "tableNames": list(run.table_names or []),
        "documentIds": list(run.document_ids or []),
    }


def _candidateSnapshot(candidate: ModelingCandidate) -> dict[str, Any]:
    """候选快照（与 ONT-08 事件快照同口径）。"""
    return {
        "candidateType": candidate.candidate_type,
        "targetKey": candidate.target_key,
        "payload": dict(candidate.payload or {}),
        "reason": candidate.reason,
        "sourceRefs": [dict(ref) for ref in candidate.source_refs or []],
        "status": candidate.status,
    }


def _ruleRead(row: BusinessRuleSet) -> dict[str, Any]:
    """规则集读模型（camelCase；供 ``RuleCandidateReviewRead.rule`` 使用）。"""
    return {
        "code": row.code,
        "version": int(row.version),
        "name": row.name,
        "domain": row.domain,
        "status": row.status,
        "digest": row.digest,
        "effectiveFrom": row.effective_from,
        "effectiveTo": row.effective_to,
        "createdBy": row.created_by,
        "approvedBy": row.approved_by,
        "publishedBy": row.published_by,
        "createdTime": row.created_time,
        "updatedTime": row.updated_time,
        "definition": dict(row.definition),
    }


def _hitReasons(definition: Mapping[str, Any]) -> list[dict[str, Any]]:
    """行级命中原因（决策行的 conclusion / severity / explanation）。"""
    table, _report = parseTable(definition)
    if table is None:
        return []
    return [
        {
            "rowId": row.rowId,
            "priority": row.priority,
            "conclusion": row.conclusion,
            "severity": row.severity,
            "explanation": row.explanation,
        }
        for row in table.rows
    ]


class RuleCandidateReviewService:
    """AI 规则候选的审阅接入 + 追踪查询（协议 v152-rule01/1.0）。"""

    async def submitCandidate(
        self,
        session: AsyncSession,
        *,
        candidateId: int,
        actor: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        """规则候选转人工审阅：**只生成 DRAFT 规则版本**并建立双向追踪。"""
        candidate = await self._loadForUpdate(session, candidateId)
        await self._assertSourcesStillVisible(session, candidate)
        self._assertReviewable(candidate)
        payload = dict(candidate.payload or {})
        definition, errorCode, message = parseCandidateDefinition(
            payload, candidate.target_key
        )
        if errorCode is not None or definition is None:
            raise ValidationError(
                message or "候选规则定义不合法",
                details={"code": errorCode, "candidateId": candidate.id},
            )
        _table, report = parseTable(definition)
        if report.hasHardError:
            raise ValidationError(
                "候选规则定义不合法",
                details={
                    "code": CODE_DEFINITION_INVALID,
                    "candidateId": candidate.id,
                    **report.toDict(),
                },
            )
        ruleCode = str(definition["code"]).strip()
        # 同 code 并发转草稿 ⇒ 串行化（与 stageDraft 同一把事务级锁；可重入）。
        await business_rule_service.lockCode(session, code=ruleCode)
        existing = await business_rule_service.openDraft(session, code=ruleCode)
        if existing is not None:
            raise ConflictError(
                "该规则集已有未发布的草稿，请先发布或撤回",
                details={
                    "code": CODE_DRAFT_EXISTS,
                    "candidateId": candidate.id,
                    "ruleCode": ruleCode,
                    "version": existing.version,
                },
            )
        link = await self._buildLink(session, candidate, payload, actor)
        candidateIdValue = int(candidate.id)
        try:
            row = await business_rule_service.stageDraft(
                session,
                definition=definition,
                actor=actor,
                code=ruleCode,
                note=encodeReviewLink(link),
            )
        except IntegrityError:
            # 并发（不同候选同 ruleCode）撞唯一约束 ``(code, version)``：
            # 回滚本事务（候选保持 PROPOSED）并给出明确的 409 冲突，而不是 500。
            # ⚠️ 不按名称把请求猜成「已有草稿」复用：只报冲突，让调用方显式处置。
            await session.rollback()
            existing = await business_rule_service.openDraft(session, code=ruleCode)
            raise ConflictError(
                "该规则集已有未发布的草稿，请先发布或撤回",
                details={
                    "code": CODE_DRAFT_EXISTS,
                    "candidateId": candidateIdValue,
                    "ruleCode": ruleCode,
                    "version": existing.version if existing is not None else None,
                },
            ) from None
        draftRef = draftRefOf(row.code, int(row.version))
        self._markAccepted(
            session,
            candidate,
            draftRef=draftRef,
            actor=actor,
            note=note,
            link=link,
        )
        await session.commit()
        await session.refresh(row)
        logger.info(
            "event=RULE_REVIEW_CANDIDATE_ACCEPTED candidate_id=%s rule=%s@%s",
            candidate.id,
            row.code,
            row.version,
        )
        return {
            "protocolVersion": REVIEW_PROTOCOL_VERSION,
            "candidateId": candidate.id,
            "draftRef": draftRef,
            "rule": _ruleRead(row),
        }

    async def getReview(
        self,
        session: AsyncSession,
        *,
        code: str,
        version: int | None = None,
    ) -> dict[str, Any]:
        """审阅追踪：规则版本 + 候选溯源 + 审批发布结果 + 行级原因。"""
        row = await self._findVersion(session, code=code, version=version)
        return await self._buildReview(session, row)

    async def listApproved(self, session: AsyncSession) -> list[dict[str, Any]]:
        """**获准规则清单**：只含 ``PUBLISHED``（未发布 / 已归档不可被消费）。"""
        rows = (
            await session.execute(
                select(BusinessRuleSet)
                .where(BusinessRuleSet.status == STATUS_PUBLISHED)
                .order_by(BusinessRuleSet.code, BusinessRuleSet.version)
            )
        ).scalars().all()
        return [await self._buildReview(session, row) for row in rows]

    # ------------------------------------------------------------ 内部

    async def _loadForUpdate(
        self, session: AsyncSession, candidateId: int
    ) -> ModelingCandidate:
        candidate = (
            await session.execute(
                select(ModelingCandidate)
                .where(ModelingCandidate.id == int(candidateId))
                .with_for_update()
            )
        ).scalars().first()
        if candidate is None:
            raise NotFoundError(
                f"建模候选 {candidateId} 不存在",
                details={"code": CODE_CANDIDATE_NOT_FOUND, "candidateId": candidateId},
            )
        return candidate

    async def _assertSourcesStillVisible(
        self, session: AsyncSession, candidate: ModelingCandidate
    ) -> None:
        """文档来源已过期 / 停用（或被删）⇒ 与建模读面同口径按「不存在」处理。

        ⚠️ 与 ONT-08 ``filterVisibleCandidates`` 的文档维度对齐：过期 / 归档 /
        关了 AI 上下文的文档 ⇒ 候选不可见 ⇒ 返回 404 ``RULE_REVIEW_CANDIDATE_NOT_FOUND``
        （不泄露存在性 / 不暴露来源坐标）；表维度在 admin 路由是全表旁路（见 redaction）。
        """
        docIds = {
            str(ref.get("documentId"))
            for ref in candidate.source_refs or []
            if isinstance(ref, dict) and ref.get("documentId")
        }
        if not docIds:
            return
        rows = (
            await session.execute(
                select(
                    DocumentCatalog.document_id,
                    DocumentCatalog.status,
                    DocumentCatalog.ai_context_enabled,
                ).where(DocumentCatalog.document_id.in_(sorted(docIds)))
            )
        ).all()
        visible: set[str] = set()
        for documentId, status, aiEnabled in rows:
            if str(status) in ("ACTIVE", "DocumentStatus.ACTIVE") and bool(aiEnabled):
                visible.add(str(documentId))
        if docIds - visible:
            raise NotFoundError(
                f"建模候选 {candidate.id} 不存在",
                details={
                    "code": CODE_CANDIDATE_NOT_FOUND,
                    "candidateId": candidate.id,
                },
            )

    def _assertReviewable(self, candidate: ModelingCandidate) -> None:
        if candidate.candidate_type != CANDIDATE_TYPE_RULE:
            raise ValidationError(
                "只有 RULE 候选可转规则审阅",
                details={
                    "code": CODE_CANDIDATE_NOT_RULE,
                    "candidateId": candidate.id,
                    "candidateType": candidate.candidate_type,
                },
            )
        if candidate.status != CANDIDATE_STATUS_PROPOSED:
            raise ConflictError(
                f"候选状态为 {candidate.status}，不可转规则审阅",
                details={
                    "code": CODE_CANDIDATE_NOT_PENDING,
                    "candidateId": candidate.id,
                    "status": candidate.status,
                    # 已转过草稿的候选仍可回到原草稿（只读引用；不重复建单）。
                    "draftRef": candidate.draft_ref,
                },
            )
        if not candidate.source_refs:
            raise ValidationError(
                "候选无来源 ⇒ 不可转规则审阅（无来源不得采纳）",
                details={"code": CODE_SOURCE_REQUIRED, "candidateId": candidate.id},
            )

    async def _buildLink(
        self,
        session: AsyncSession,
        candidate: ModelingCandidate,
        payload: Mapping[str, Any],
        actor: str,
    ) -> dict[str, Any]:
        run = await session.get(ModelingRun, candidate.run_id)
        return {
            "protocolVersion": REVIEW_PROTOCOL_VERSION,
            "candidateId": candidate.id,
            "candidateType": candidate.candidate_type,
            "candidateTargetKey": candidate.target_key,
            "candidatePayloadDigest": candidatePayloadDigest(payload),
            "candidateReason": candidate.reason,
            "sourceRefs": [dict(ref) for ref in candidate.source_refs or []],
            "conflicts": [dict(item) for item in candidate.conflicts or []],
            "similarObjects": [dict(item) for item in candidate.similar_objects or []],
            "inputVersion": _inputVersion(run),
            "acceptedBy": actor,
            "acceptedAt": _now().isoformat(),
        }

    def _markAccepted(
        self,
        session: AsyncSession,
        candidate: ModelingCandidate,
        *,
        draftRef: str,
        actor: str,
        note: str | None,
        link: Mapping[str, Any],
    ) -> None:
        now = _now()
        candidate.status = CANDIDATE_STATUS_ACCEPTED
        candidate.draft_ref = draftRef
        candidate.decided_by = actor
        candidate.decided_time = now
        candidate.decision_note = note or (
            f"规则候选转审阅：生成规则草稿 {draftRef}（审批前不生效）"
        )
        snapshot = {**_candidateSnapshot(candidate), "reviewLink": dict(link)}
        session.add(
            ModelingCandidateEvent(
                candidate_id=candidate.id,
                action=EVENT_ACCEPTED,
                actor=actor,
                note=candidate.decision_note,
                draft_ref=draftRef,
                snapshot=snapshot,
            )
        )

    async def _findVersion(
        self, session: AsyncSession, *, code: str, version: int | None
    ) -> BusinessRuleSet:
        stmt = select(BusinessRuleSet).where(BusinessRuleSet.code == code)
        if version is not None:
            stmt = stmt.where(BusinessRuleSet.version == int(version))
        rows = (
            await session.execute(
                stmt.order_by(BusinessRuleSet.version.desc()).limit(1)
            )
        ).scalars().all()
        if not rows:
            raise NotFoundError(
                f"规则集版本不存在：{code}"
                + (f"@{version}" if version is not None else ""),
                details={"code": code, "version": version},
            )
        return rows[0]

    async def _buildReview(
        self, session: AsyncSession, row: BusinessRuleSet
    ) -> dict[str, Any]:
        link = decodeReviewLink(row.note)
        events: list[dict[str, Any]] = []
        if link is not None:
            eventRows = (
                await session.execute(
                    select(ModelingCandidateEvent)
                    .where(ModelingCandidateEvent.candidate_id == int(link["candidateId"]))
                    .order_by(ModelingCandidateEvent.id)
                )
            ).scalars().all()
            events = [
                {
                    "action": event.action,
                    "actor": event.actor,
                    "note": event.note,
                    "draftRef": event.draft_ref,
                    "createdTime": event.created_time,
                }
                for event in eventRows
            ]
        return {
            "code": row.code,
            "version": int(row.version),
            "name": row.name,
            "domain": row.domain,
            "status": row.status,
            "digest": row.digest,
            "approvedDigest": row.approved_digest,
            "approvedBy": row.approved_by,
            "approvedAt": row.approved_at,
            "publishedBy": row.published_by,
            "publishedAt": row.published_at,
            "effectiveFrom": row.effective_from,
            "effectiveTo": row.effective_to,
            "reviewLink": link,
            "candidateEvents": events,
            "hitReasons": _hitReasons(row.definition),
        }


rule_candidate_review_service = RuleCandidateReviewService()

__all__ = [
    "CODE_CANDIDATE_NOT_FOUND",
    "CODE_CANDIDATE_NOT_PENDING",
    "CODE_CANDIDATE_NOT_RULE",
    "CODE_CODE_TOO_LONG",
    "CODE_DEFINITION_INVALID",
    "CODE_DEFINITION_MISSING",
    "CODE_DRAFT_EXISTS",
    "CODE_MISMATCH",
    "CODE_SOURCE_REQUIRED",
    "DRAFT_REF_PREFIX",
    "MAX_RULE_CODE_LENGTH",
    "REVIEW_PROTOCOL_VERSION",
    "RuleCandidateReviewService",
    "candidatePayloadDigest",
    "decodeReviewLink",
    "draftRefOf",
    "encodeReviewLink",
    "parseCandidateDefinition",
    "rule_candidate_review_service",
]
