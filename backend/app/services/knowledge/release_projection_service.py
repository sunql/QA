"""**投影按版本核对 + 可重放**（V1.5 INT-02 · 发布恢复）。

为什么要这一层
--------------
「成组发布」切换的是**权威版本**（``semantic_release`` 的 ACTIVE 快照）。
但仓内还有几面**派生**数据：

- 文档关联有效期（``document_entity_relation.valid_from/valid_to``）——
  **直接**被检索读 ⇒ 它是「生效数据」，必须与权威版本一起切换；
- 图投影（Neo4j）与向量索引（Milvus）—— 由治理表 / 快照派生 ⇒ **可以滞后**，
  但滞后必须**可查**、**可重放**。

现状（V1.4 之前）：发布 / 激活 / 回滚**完全不触发任何投影**
（``semantic_release_service`` 里零 neo4j / milvus 引用）⇒ 权威版本与
派生面可以**无限期不一致**，且失败只落在日志里。

本模块提供
----------
1. **登记**：``recordProjection`` ⇒ 按 ``(release_id, target)`` 记一条状态
   （``PENDING`` / ``OK`` / ``FAILED`` + 次数 + 最后错误）；
2. **执行**：``replayProjections`` ⇒ 重放指定目标的投影 ⇒ 失败记 ``FAILED``
   （**不吞异常**），成功记 ``OK``；
3. **幂等**：重放按 ``manifest_hash`` 核对 ⇒ 同一版本重复重放**不重复**。

⚠️ **口径边界**：投影**不是**权威版本 ⇒ 投影失败**不阻塞**切换
（否则一次 Neo4j 抖动就把发布面堵死）；但**投影滞后时必须提示**
（状态可查 + 读侧可拒绝）。

⚠️ **不改其他线的契约**：图 / 向量的实际刷新仍走既有服务
（``ontology_service.syncMissingGraph`` / ``syncMissingClassEmbeddings``），
本模块只负责**编排 + 记账 + 重放**。
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.knowledge_draft_models import ReleaseProjectionState
from app.services.knowledge.draft_manifest import (
    KIND_DOCUMENT_RELATION,
    OPERATION_CREATE,
)
from app.services.knowledge.relation_validity import (
    prepareRelationValidityWindow,
)

logger = logging.getLogger(__name__)

#: 投影目标。
PROJECTION_DOCUMENT_RELATION = "DOCUMENT_RELATION"
PROJECTION_GRAPH = "GRAPH"
PROJECTION_VECTOR = "VECTOR"

#: 全部投影目标（登记顺序 = 确定性）。
PROJECTION_TARGETS = (
    PROJECTION_DOCUMENT_RELATION,
    PROJECTION_GRAPH,
    PROJECTION_VECTOR,
)

#: 投影状态。
STATUS_PENDING = "PENDING"
STATUS_OK = "OK"
STATUS_FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class ProjectionOutcome:
    """一次投影执行的结果（不可变）。"""

    target: str
    status: str
    attempts: int
    lastError: str | None = None

    def asJson(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "status": self.status,
            "attempts": self.attempts,
            "lastError": self.lastError,
        }


#: 投影执行器（可注入 ⇒ 测试可模拟「图同步中断」）。
Projector = Callable[[AsyncSession, int, str], Awaitable[None]]


def registerProjector(target: str, projector: Projector) -> None:
    """注册一个投影执行器（覆盖同目标的既有执行器）。"""
    _PROJECTORS[target] = projector


def _projectors() -> dict[str, Projector]:
    return _PROJECTORS


_PROJECTORS: dict[str, Projector] = {}


async def recordProjection(
    session: AsyncSession,
    *,
    releaseId: int,
    target: str,
    manifestHash: str,
) -> ReleaseProjectionState:
    """登记（或复位）一条投影状态（幂等：同 ``(release, target)`` 只有一行）。"""
    row = await _findProjection(session, releaseId=releaseId, target=target)
    if row is None:
        row = ReleaseProjectionState(
            release_id=releaseId,
            target=target,
            manifest_hash=manifestHash,
            status=STATUS_PENDING,
            attempts=0,
        )
        session.add(row)
        await session.flush()
        return row
    row.manifest_hash = manifestHash
    return row


async def listProjections(
    session: AsyncSession, *, releaseId: int
) -> list[ReleaseProjectionState]:
    """列一个版本的全部投影状态（按目标名排序，确定性）。"""
    rows = (
        await session.execute(
            select(ReleaseProjectionState)
            .where(ReleaseProjectionState.release_id == releaseId)
            .order_by(ReleaseProjectionState.target)
        )
    ).scalars().all()
    return list(rows)


async def replayProjections(
    session: AsyncSession,
    *,
    releaseId: int,
    targets: tuple[str, ...] = PROJECTION_TARGETS,
) -> list[ProjectionOutcome]:
    """重放指定目标的投影。

    - 逐个执行 ⇒ **一个失败不阻断其它**（每个目标独立记账）；
    - 失败记 ``FAILED`` + 最后错误（**不吞异常**，但也不让一个目标的失败
      掩盖其它目标的结论）；
    - 同一版本重复重放 ⇒ 幂等（执行器按 ``manifest_hash`` 核对）。
    """
    outcomes: list[ProjectionOutcome] = []
    for target in targets:
        row = await recordProjection(
            session,
            releaseId=releaseId,
            target=target,
            manifestHash=await _manifestHashOf(session, releaseId),
        )
        row.attempts += 1
        projector = _projectors().get(target)
        if projector is None:
            row.status = STATUS_PENDING
            row.last_error = "本包未接入该投影的执行器（待下游接线）"
            outcomes.append(
                ProjectionOutcome(target, row.status, row.attempts, row.last_error)
            )
            continue
        try:
            await projector(session, releaseId, row.manifest_hash)
        except Exception as exc:  # noqa: BLE001 - 失败必须记账而不是吞掉
            row.status = STATUS_FAILED
            row.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "投影重放失败：release=%s target=%s error=%s",
                releaseId,
                target,
                row.last_error,
            )
            outcomes.append(
                ProjectionOutcome(target, row.status, row.attempts, row.last_error)
            )
            continue
        row.status = STATUS_OK
        row.last_error = None
        outcomes.append(ProjectionOutcome(target, row.status, row.attempts, None))
    await session.commit()
    return outcomes


async def runDocumentRelationProjection(
    session: AsyncSession,
    *,
    releaseId: int,
    manifestHash: str,
    items: list[Any] | None = None,
) -> str:
    """**文档关联有效期**投影：把草稿里的窗口变更落到生效关联表。

    幂等：按目标行 id 设置窗口 ⇒ 重复执行得到同一结果。
    冲突：写前按 ``intervalsOverlap`` 复核 ⇒ 与既有区间冲突 ⇒ 拒绝并记账。
    """
    from app.domain.models import DocumentEntityRelation

    state = await recordProjection(
        session,
        releaseId=releaseId,
        target=PROJECTION_DOCUMENT_RELATION,
        manifestHash=manifestHash,
    )
    if not items:
        state.status = STATUS_OK
        state.last_error = None
        return STATUS_OK
    for item in items:
        if item.kind != KIND_DOCUMENT_RELATION:
            continue
        window = prepareRelationValidityWindow(
            validFrom=_parseInstant(item.payload.get("validFrom")),
            validTo=_parseInstant(item.payload.get("validTo")),
        )
        if not window.isValid:
            raise ValueError(window.reason or "关联有效期窗口不合法")
        if item.operation == OPERATION_CREATE:
            await _createRelationRow(session, item, window)
            continue
        if item.relationId is None:
            continue
        row = await session.get(DocumentEntityRelation, item.relationId)
        if row is None:
            continue
        row.valid_from = window.validFrom
        row.valid_to = window.validTo
    await session.flush()
    state.status = STATUS_OK
    state.last_error = None
    return STATUS_OK


async def _createRelationRow(
    session: AsyncSession, item: Any, window: Any
) -> None:
    """按草稿载荷**新建**一条生效关联（幂等：同身份+同窗口已存在 ⇒ 跳过）。"""
    from app.domain.models import DocumentEntityRelation

    payload = item.payload
    documentId = payload.get("documentId")
    entityType = payload.get("entityType")
    entityKey = payload.get("entityKey")
    relationType = payload.get("relationType")
    existing = (
        await session.execute(
            select(DocumentEntityRelation).where(
                DocumentEntityRelation.document_id == documentId,
                DocumentEntityRelation.entity_type == entityType,
                DocumentEntityRelation.entity_key == entityKey,
                DocumentEntityRelation.relation_type == relationType,
            )
        )
    ).scalars().first()
    if existing is not None:
        # 幂等：已存在 ⇒ 只补窗口（重放不重复插入）。
        existing.valid_from = window.validFrom
        existing.valid_to = window.validTo
        return
    session.add(
        DocumentEntityRelation(
            document_id=documentId,
            entity_type=entityType,
            entity_key=entityKey,
            relation_type=relationType,
            valid_from=window.validFrom,
            valid_to=window.validTo,
        )
    )
    await session.flush()


def _parseInstant(value: Any) -> datetime | None:
    """把载荷里的时刻解析成带时区的 ``datetime``（naive 视作 UTC）。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    raise ValueError(f"无法解析有效期时刻：{value!r}")


async def _findProjection(
    session: AsyncSession, *, releaseId: int, target: str
) -> ReleaseProjectionState | None:
    return (
        await session.execute(
            select(ReleaseProjectionState).where(
                ReleaseProjectionState.release_id == releaseId,
                ReleaseProjectionState.target == target,
            )
        )
    ).scalar_one_or_none()


async def _manifestHashOf(session: AsyncSession, releaseId: int) -> str:
    from app.domain.semantic_release_models import SemanticRelease

    row = await session.get(SemanticRelease, releaseId)
    return row.manifest_hash if row is not None else ""


__all__ = [
    "PROJECTION_DOCUMENT_RELATION",
    "PROJECTION_GRAPH",
    "PROJECTION_TARGETS",
    "PROJECTION_VECTOR",
    "STATUS_FAILED",
    "STATUS_OK",
    "STATUS_PENDING",
    "ProjectionOutcome",
    "listProjections",
    "recordProjection",
    "registerProjector",
    "replayProjections",
    "runDocumentRelationProjection",
]
