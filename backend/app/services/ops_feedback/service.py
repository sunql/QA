"""OPS-01 · V1.5.1 D 线 —— 反馈闭环服务。

闭环链路（每一步都留事件）::

    反馈（CHAT-01 落的 answer_feedback）
      → 导入（幂等）→ OPEN
      → 归因 → ATTRIBUTED（记责任包 / 首个失败）
      → 争议裁定 → ARBITRATED
      → 题目审批 → APPROVED / REJECTED
      → 修复重放（**新**案件，同一个 sample_key）
      → 关闭 → CLOSED

## 三条硬规则

1. **重复导入不重复建案**：``(sample_key, execution_id)`` 唯一 ⇒ 再次导入同一
   反馈只会命中既有案件（C09）。
2. **重放不重复入题**：正式评分分母 = ``DISTINCT sample_key``（已批准案件）
   ⇒ 重放案件即使被批准，也**不会**把分母 +1（G5：不能把重复执行算新增题）。
3. **未批准样本不进正式评分**：分母只数 ``APPROVED``；``OPEN`` / ``ATTRIBUTED``
   / ``ARBITRATED`` / ``REJECTED`` 一律不进。

**权限与脱敏**：写动作全部 admin-only（服务层不判权，API 层挂 ``requireAdmin``）；
读侧也限 admin（跨组织治理面）。案件与事件里**不存业务正文**。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.answer_feedback_models import AnswerFeedback
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.domain.ops_feedback_models import (
    ARBITRATIONS,
    ATTRIBUTIONS,
    EVENT_APPROVED,
    EVENT_ARBITRATED,
    EVENT_ATTRIBUTED,
    EVENT_CLOSED,
    EVENT_INGESTED,
    EVENT_REJECTED,
    EVENT_REPLAY_REGISTERED,
    STATE_APPROVED,
    STATE_ARBITRATED,
    STATE_ATTRIBUTED,
    STATE_CLOSED,
    STATE_OPEN,
    STATE_REJECTED,
    OpsFeedbackCase,
    OpsFeedbackEvent,
)

#: 一次导入最多处理多少条反馈（有界：不把整表拉进内存）。
INGEST_BATCH_MAX = 500

#: 案件分页上限。
CASE_PAGE_MAX = 200

#: 运营备注长度上限（不含业务原文，但也要限长）。
MAX_NOTE_LENGTH = 1000

#: 状态机（**单向推进**）：当前状态 ⇒ 允许的下一状态。
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    STATE_OPEN: (STATE_ATTRIBUTED, STATE_CLOSED),
    STATE_ATTRIBUTED: (STATE_ARBITRATED, STATE_APPROVED, STATE_REJECTED, STATE_CLOSED),
    STATE_ARBITRATED: (STATE_APPROVED, STATE_REJECTED, STATE_CLOSED),
    STATE_APPROVED: (STATE_CLOSED,),
    STATE_REJECTED: (STATE_CLOSED,),
    STATE_CLOSED: (),
}


@dataclass(frozen=True)
class IngestResult:
    """一次导入的结果（不可变）。"""

    scanned: int
    created: int
    skipped: int
    case_ids: tuple[int, ...]

    def toDict(self) -> dict[str, Any]:
        return {
            "scanned": self.scanned,
            "created": self.created,
            "skipped": self.skipped,
            "caseIds": list(self.case_ids),
        }


def _now() -> datetime:
    return datetime.now(UTC)


def _normalizeNote(note: str | None) -> str | None:
    """备注归一（去空白 + 限长）。"""
    if note is None:
        return None
    text = note.strip()
    if not text:
        return None
    if len(text) > MAX_NOTE_LENGTH:
        raise ValidationError(f"备注长度不能超过 {MAX_NOTE_LENGTH}")
    return text


def _assertTransition(current: str, target: str) -> None:
    """状态推进校验（**不允许倒退 / 跳级**）。"""
    allowed = ALLOWED_TRANSITIONS.get(current, ())
    if target not in allowed:
        raise ConflictError(
            f"状态不能从 {current} 推进到 {target}",
            details={"code": "INVALID_CASE_TRANSITION", "from": current, "to": target},
        )


async def _loadCase(session: AsyncSession, caseId: int) -> OpsFeedbackCase:
    case = await session.get(OpsFeedbackCase, caseId)
    if case is None:
        raise NotFoundError("反馈闭环案件不存在")
    return case


async def _appendEvent(
    session: AsyncSession,
    caseId: int,
    eventType: str,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> OpsFeedbackEvent:
    """追加一条事件（只增不改）。"""
    event = OpsFeedbackEvent(
        case_id=caseId,
        event_type=eventType,
        actor=actor[:100],
        payload=payload,
    )
    session.add(event)
    return event


async def ingestFeedback(
    session: AsyncSession,
    actor: str,
    *,
    limit: int = INGEST_BATCH_MAX,
) -> IngestResult:
    """把 ``answer_feedback`` 导入成闭环案件（**幂等**）。

    幂等口径：``(sample_key, execution_id)`` 唯一 ⇒ 已导入过的反馈再次导入时
    命中既有案件，**不新建、不重复计数**。
    """
    batch = max(1, min(limit, INGEST_BATCH_MAX))
    # 只取**尚未导入**的反馈（按 feedback_id / 执行号反查已建案件）⇒ 反复调用
    # 导入是幂等的，且不会被「前面的旧反馈」占满批次（否则新反馈永远轮不到）。
    # ⚠️ 必须同时按**执行号**排除：同一执行被重复提交多条反馈时，只有第一条
    # 成为案件 ⇒ 若只按 feedback_id 排除，重复提交的其余行会永远留在批次里、
    # 每轮导入都被重新扫描（V1.5.2 用例暴露的差异）。
    ingestedIds = select(OpsFeedbackCase.feedback_id).where(
        OpsFeedbackCase.feedback_id.isnot(None)
    )
    ingestedExecutions = select(OpsFeedbackCase.execution_id)
    rows = (
        (
            await session.execute(
                select(AnswerFeedback)
                .where(~AnswerFeedback.id.in_(ingestedIds))
                .where(~AnswerFeedback.execution_id.in_(ingestedExecutions))
                .order_by(AnswerFeedback.id)
                .limit(batch)
            )
        )
        .scalars()
        .all()
    )
    createdIds: list[int] = []
    skipped = 0
    for row in rows:
        existing = (
            await session.execute(
                select(OpsFeedbackCase.id).where(
                    OpsFeedbackCase.sample_key == row.execution_id,
                    OpsFeedbackCase.execution_id == row.execution_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            skipped += 1
            continue
        case = OpsFeedbackCase(
            sample_key=row.execution_id,
            execution_id=row.execution_id,
            session_id=row.session_id,
            feedback_id=row.id,
            rating=row.rating,
            reason_code=row.reason_code,
            state=STATE_OPEN,
            actor=actor[:100],
        )
        session.add(case)
        await session.flush()
        await _appendEvent(
            session,
            case.id,
            EVENT_INGESTED,
            actor,
            {
                "feedbackId": row.id,
                "rating": row.rating,
                "reasonCode": row.reason_code,
            },
        )
        createdIds.append(case.id)
    await session.commit()
    return IngestResult(
        scanned=len(rows),
        created=len(createdIds),
        skipped=skipped,
        case_ids=tuple(createdIds),
    )


async def listCases(
    session: AsyncSession,
    *,
    state: str | None = None,
    sampleKey: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[int, list[OpsFeedbackCase]]:
    """列出闭环案件（分页；过滤在查询层收敛）。"""
    stmt = select(OpsFeedbackCase)
    countStmt = select(func.count()).select_from(OpsFeedbackCase)
    if state:
        stmt = stmt.where(OpsFeedbackCase.state == state)
        countStmt = countStmt.where(OpsFeedbackCase.state == state)
    if sampleKey:
        stmt = stmt.where(OpsFeedbackCase.sample_key == sampleKey)
        countStmt = countStmt.where(OpsFeedbackCase.sample_key == sampleKey)
    total = int((await session.execute(countStmt)).scalar() or 0)
    rows = (
        (
            await session.execute(
                stmt.order_by(OpsFeedbackCase.created_at.desc())
                .offset(offset)
                .limit(min(limit, CASE_PAGE_MAX))
            )
        )
        .scalars()
        .all()
    )
    return total, list(rows)


async def listEvents(
    session: AsyncSession, caseId: int
) -> list[OpsFeedbackEvent]:
    """列出案件的事件历史（按时间升序）。"""
    rows = (
        (
            await session.execute(
                select(OpsFeedbackEvent)
                .where(OpsFeedbackEvent.case_id == caseId)
                .order_by(OpsFeedbackEvent.created_at, OpsFeedbackEvent.id)
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def attributeCase(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    attribution: str,
    note: str | None = None,
    ownerPackage: str | None = None,
    firstFailureNote: str | None = None,
) -> OpsFeedbackCase:
    """归因（记责任包与首个失败）。"""
    if attribution not in ATTRIBUTIONS:
        raise ValidationError(f"attribution 必须是 {', '.join(ATTRIBUTIONS)} 之一")
    case = await _loadCase(session, caseId)
    _assertTransition(case.state, STATE_ATTRIBUTED)
    failure = _normalizeNote(firstFailureNote) or case.first_failure_note
    case.attribution = attribution
    case.attribution_note = _normalizeNote(note)
    case.owner_package = (ownerPackage or "").strip()[:64] or case.owner_package
    # **首个失败保留**：后续重放不再覆盖它。
    case.first_failure_note = failure
    case.state = STATE_ATTRIBUTED
    case.actor = actor[:100]
    case.updated_at = _now()
    await _appendEvent(
        session,
        case.id,
        EVENT_ATTRIBUTED,
        actor,
        {
            "attribution": attribution,
            "ownerPackage": case.owner_package,
            "firstFailureRecorded": failure is not None,
        },
    )
    await session.commit()
    await session.refresh(case)
    return case


async def arbitrateCase(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    arbitration: str,
    note: str | None = None,
) -> OpsFeedbackCase:
    """争议裁定。"""
    if arbitration not in ARBITRATIONS:
        raise ValidationError(f"arbitration 必须是 {', '.join(ARBITRATIONS)} 之一")
    case = await _loadCase(session, caseId)
    _assertTransition(case.state, STATE_ARBITRATED)
    case.arbitration = arbitration
    case.arbitration_note = _normalizeNote(note)
    case.state = STATE_ARBITRATED
    case.actor = actor[:100]
    case.updated_at = _now()
    await _appendEvent(
        session,
        case.id,
        EVENT_ARBITRATED,
        actor,
        {"arbitration": arbitration},
    )
    await session.commit()
    await session.refresh(case)
    return case


async def approveCase(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    note: str | None = None,
) -> OpsFeedbackCase:
    """题目审批通过 ⇒ 进入正式评分分母。"""
    case = await _loadCase(session, caseId)
    _assertTransition(case.state, STATE_APPROVED)
    case.state = STATE_APPROVED
    case.approved_at = _now()
    case.actor = actor[:100]
    case.updated_at = _now()
    await _appendEvent(
        session,
        case.id,
        EVENT_APPROVED,
        actor,
        {"note": _normalizeNote(note), "sampleKey": case.sample_key},
    )
    await session.commit()
    await session.refresh(case)
    return case


async def rejectCase(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    note: str | None = None,
) -> OpsFeedbackCase:
    """题目审批驳回 ⇒ 不进正式评分分母。"""
    case = await _loadCase(session, caseId)
    _assertTransition(case.state, STATE_REJECTED)
    case.state = STATE_REJECTED
    case.actor = actor[:100]
    case.updated_at = _now()
    await _appendEvent(
        session,
        case.id,
        EVENT_REJECTED,
        actor,
        {"note": _normalizeNote(note), "sampleKey": case.sample_key},
    )
    await session.commit()
    await session.refresh(case)
    return case


async def registerReplay(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    executionId: str,
    note: str | None = None,
) -> OpsFeedbackCase:
    """登记修复重放 ⇒ **新案件**（同一个 ``sample_key`` ⇒ 不重复入题）。

    ⚠️ 原案件的**状态不变**（保持 APPROVED ⇒ 仍在正式分母里），只登记
    ``replay_execution_id`` 与事件 ⇒ 「首个失败保留」不被覆盖。
    """
    execution = executionId.strip()
    if not execution:
        raise ValidationError("executionId 不能为空")
    original = await _loadCase(session, caseId)
    if original.state == STATE_CLOSED:
        raise ConflictError(
            "已关闭的案件不能登记重放",
            details={"code": "CASE_CLOSED"},
        )
    if original.state != STATE_APPROVED:
        # **正式回放的前置条件是题目已批准**（C04：未审批时尝试正式回放 ⇒ 拒绝）。
        # 未批准的样本本就不进正式评分，先批准再复测才不会把「没批的题」带进
        # 正式名册。
        raise ConflictError(
            "未批准的题目不能登记正式重放",
            details={"code": "CASE_NOT_APPROVED", "state": original.state},
        )
    existing = (
        await session.execute(
            select(OpsFeedbackCase).where(
                OpsFeedbackCase.sample_key == original.sample_key,
                OpsFeedbackCase.execution_id == execution,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            "该执行号已登记为同一题目的重放",
            details={"code": "REPLAY_ALREADY_REGISTERED", "caseId": existing.id},
        )
    replay = OpsFeedbackCase(
        sample_key=original.sample_key,
        execution_id=execution,
        session_id=original.session_id,
        feedback_id=None,
        rating=original.rating,
        reason_code=original.reason_code,
        state=STATE_OPEN,
        attribution=original.attribution,
        attribution_note=original.attribution_note,
        arbitration=original.arbitration,
        arbitration_note=original.arbitration_note,
        owner_package=original.owner_package,
        # **首个失败随题目继承**（重放是同一道题）。
        first_failure_note=original.first_failure_note,
        replay_of_case_id=original.id,
        actor=actor[:100],
    )
    session.add(replay)
    await session.flush()
    original.replay_execution_id = execution
    original.actor = actor[:100]
    original.updated_at = _now()
    await _appendEvent(
        session,
        original.id,
        EVENT_REPLAY_REGISTERED,
        actor,
        {"replayCaseId": replay.id, "replayExecutionId": execution},
    )
    await _appendEvent(
        session,
        replay.id,
        EVENT_INGESTED,
        actor,
        {
            "replayOfCaseId": original.id,
            "sampleKey": original.sample_key,
            "note": _normalizeNote(note),
        },
    )
    await session.commit()
    await session.refresh(replay)
    return replay


async def closeCase(
    session: AsyncSession,
    caseId: int,
    actor: str,
    *,
    note: str | None = None,
) -> OpsFeedbackCase:
    """关闭闭环。"""
    case = await _loadCase(session, caseId)
    _assertTransition(case.state, STATE_CLOSED)
    case.state = STATE_CLOSED
    case.closed_at = _now()
    case.actor = actor[:100]
    case.updated_at = _now()
    await _appendEvent(
        session,
        case.id,
        EVENT_CLOSED,
        actor,
        {"note": _normalizeNote(note)},
    )
    await session.commit()
    await session.refresh(case)
    return case


async def officialSampleStats(session: AsyncSession) -> dict[str, Any]:
    """正式评分分母统计（**DISTINCT sample_key**）。

    - ``approvedCaseCount``：已批准**案件**数（重放会多算 1 —— 这是案件数，
      不是题数）；
    - ``officialSampleCount``：**唯一题数** = 已批准案件的 ``DISTINCT
      sample_key`` ⇒ **重放不重复入题**（G5 的硬要求）；
    - ``pendingCaseCount``：未批准案件数（**不进正式评分**）。
    """
    approvedCaseCount = int(
        (
            await session.execute(
                select(func.count())
                .select_from(OpsFeedbackCase)
                .where(OpsFeedbackCase.state == STATE_APPROVED)
            )
        ).scalar()
        or 0
    )
    officialSampleCount = int(
        (
            await session.execute(
                select(func.count(func.distinct(OpsFeedbackCase.sample_key))).where(
                    OpsFeedbackCase.state == STATE_APPROVED
                )
            )
        ).scalar()
        or 0
    )
    pendingCaseCount = int(
        (
            await session.execute(
                select(func.count())
                .select_from(OpsFeedbackCase)
                .where(OpsFeedbackCase.state != STATE_APPROVED)
            )
        ).scalar()
        or 0
    )
    return {
        "approvedCaseCount": approvedCaseCount,
        "officialSampleCount": officialSampleCount,
        "pendingCaseCount": pendingCaseCount,
    }
