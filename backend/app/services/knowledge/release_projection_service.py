"""**投影按版本核对 + 可重放 + 现有同步执行器接线**（V1.5 INT-02 → V1.5.2 收口）。

为什么要这一层
--------------
「成组发布」切换的是**权威版本**（``semantic_release`` 的 ACTIVE 快照）。
仓内还有几面**派生**数据：

- 文档关联有效期（``document_entity_relation``）与**语义关系**
  （``ontology_relation``）—— 不是 manifest 分区，按版本落库并记账；
- 图投影（Neo4j）与向量索引（Milvus）—— 由治理表 / 快照派生 ⇒ **可以滞后**，
  但滞后必须**可查**、**可重放**；V1.5.2 接入**现有同步执行器**：
  ``OntologyService.syncMissingGraph`` / ``syncMissingClassEmbeddings``。

记账口径
--------
- 按 ``(release_id, target)`` 唯一记一行（``PENDING`` / ``OK`` / ``FAILED`` +
  ``attempts`` + ``last_error``）；
- 同时记录 ``source_digest`` 与 ``object_keys`` ⇒ **按对象键 + 源摘要对账**；
- 重放失败 ⇒ ``FAILED``（**不吞异常**），且**不报成功**（执行器不可用 ⇒ ``PENDING``）；
- 重放成功 ⇒ 依赖既有幂等执行器（MERGE / 只补缺失 / 按三元组复用）⇒ 不重复。

⚠️ **投影不是权威版本** ⇒ 投影失败**不阻塞**切换；但滞后在发布回执与
``GET /knowledge-drafts/releases/{id}/projections`` 中**可查**。
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import NotFoundError
from app.domain.knowledge_draft_models import (
    KnowledgeDraftChange,
    ReleaseProjectionState,
)
from app.domain.models import DocumentEntityRelation, OntologyClass, OntologyRelation
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_DOCUMENT_RELATION,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_DELETE,
    ResolvedDraftItem,
)
from app.services.knowledge.draft_semantic_relation import (
    applySemanticRelationItem,
    relationTypeText,
    semanticRelationObjectKey,
)
from app.services.knowledge.relation_validity import (
    prepareRelationValidityWindow,
)

logger = logging.getLogger(__name__)

#: 投影目标。
PROJECTION_DOCUMENT_RELATION = "DOCUMENT_RELATION"
PROJECTION_SEMANTIC_RELATION = "SEMANTIC_RELATION"
PROJECTION_GRAPH = "GRAPH"
PROJECTION_VECTOR = "VECTOR"

#: 全部投影目标（登记顺序 = 确定性）。
PROJECTION_TARGETS = (
    PROJECTION_DOCUMENT_RELATION,
    PROJECTION_SEMANTIC_RELATION,
    PROJECTION_GRAPH,
    PROJECTION_VECTOR,
)

#: 关系类投影目标（草稿项直接落生效表；重放按 release 回查草稿项）。
RELATION_PROJECTION_TARGETS = (
    PROJECTION_DOCUMENT_RELATION,
    PROJECTION_SEMANTIC_RELATION,
)

#: 投影状态。
STATUS_PENDING = "PENDING"
STATUS_OK = "OK"
STATUS_FAILED = "FAILED"

#: 草稿项状态：已发布（重放投影时按 ``release_id`` 回查）。
_DRAFT_STATUS_PUBLISHED = "PUBLISHED"

#: 未接入 / 已断开执行器时的明确说明（**不报成功**）。
_NO_EXECUTOR_ERROR = "投影执行器不可用（未接入或已断开）⇒ 不报成功"


@dataclass(frozen=True, slots=True)
class ProjectionOutcome:
    """一次投影执行的结果（不可变）。"""

    target: str
    status: str
    attempts: int
    lastError: str | None = None
    sourceDigest: str | None = None
    objectKeys: tuple[str, ...] = ()

    def asJson(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "status": self.status,
            "attempts": self.attempts,
            "lastError": self.lastError,
            "sourceDigest": self.sourceDigest,
            "objectKeys": list(self.objectKeys),
        }


#: 投影执行器（可注入 ⇒ 测试可模拟「图同步中断」）。
Projector = Callable[[AsyncSession, int, str], Awaitable[None]]

#: 覆盖注册表（测试注入 / 运维临时替换）与断开集合。
_OVERRIDES: dict[str, Projector] = {}
_DISABLED: set[str] = set()
#: 默认执行器（模块底部填充）。
_DEFAULT_PROJECTORS: dict[str, Projector] = {}


def registerProjector(target: str, projector: Projector) -> None:
    """注册一个投影执行器（覆盖同目标的默认执行器）。"""
    _OVERRIDES[target] = projector
    _DISABLED.discard(target)


def unregisterProjector(target: str) -> None:
    """**断开**一个投影执行器（模拟依赖不可用 ⇒ 重放不得报成功）。"""
    _OVERRIDES.pop(target, None)
    _DISABLED.add(target)


def resetProjectors() -> None:
    """恢复默认执行器（清理测试注入 / 断开状态）。"""
    _OVERRIDES.clear()
    _DISABLED.clear()


def _resolveProjector(target: str) -> Projector | None:
    """取目标当前生效的执行器（断开 ⇒ ``None``）。"""
    if target in _DISABLED:
        return None
    override = _OVERRIDES.get(target)
    if override is not None:
        return override
    return _DEFAULT_PROJECTORS.get(target)


def _projectors() -> dict[str, Projector]:
    """当前生效的执行器映射（兼容既有内部调用）。"""
    result: dict[str, Projector] = {}
    for target in PROJECTION_TARGETS:
        projector = _resolveProjector(target)
        if projector is not None:
            result[target] = projector
    return result


async def recordProjection(
    session: AsyncSession,
    *,
    releaseId: int,
    target: str,
    manifestHash: str,
    sourceDigest: str | None = None,
    objectKeys: list[str] | None = None,
) -> ReleaseProjectionState:
    """登记（或更新）一条投影状态（幂等：同 ``(release, target)`` 只有一行）。"""
    row = await _findProjection(session, releaseId=releaseId, target=target)
    if row is None:
        row = ReleaseProjectionState(
            release_id=releaseId,
            target=target,
            manifest_hash=manifestHash,
            source_digest=sourceDigest,
            object_keys=list(objectKeys) if objectKeys is not None else None,
            status=STATUS_PENDING,
            attempts=0,
        )
        session.add(row)
        await session.flush()
        return row
    if row.manifest_hash != manifestHash:
        row.manifest_hash = manifestHash
        row.status = STATUS_PENDING
        row.last_error = None
    if sourceDigest is not None:
        row.source_digest = sourceDigest
    if objectKeys is not None:
        row.object_keys = list(objectKeys)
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
    """重放指定目标的投影（失败记 ``FAILED``；执行器缺失 ⇒ 不报成功）。

    - 逐个执行 ⇒ 一个失败不阻断其它；
    - 失败回滚该目标的**半成品**后记账 ``FAILED`` + 最后错误（不吞异常）；
    - 重放成功 ⇒ ``OK``；重复重放靠执行器幂等（不重复写入）；
    - 断开 / 未接入执行器 ⇒ ``PENDING`` + 原因（**不是** ``OK``）。
    """
    release = await _releaseOf(session, releaseId)
    if release is None:
        raise NotFoundError(f"语义发布 {releaseId} 不存在")
    manifestHash = release.manifest_hash
    manifest = release.manifest_json
    outcomes: list[ProjectionOutcome] = []
    for target in targets:
        sourceDigest, objectKeys = await _projectionSource(
            session,
            releaseId=releaseId,
            target=target,
            manifestHash=manifestHash,
            manifest=manifest,
        )
        row = await recordProjection(
            session,
            releaseId=releaseId,
            target=target,
            manifestHash=manifestHash,
            sourceDigest=sourceDigest,
            objectKeys=objectKeys,
        )
        attempts = row.attempts + 1
        row.attempts = attempts
        row.source_digest = sourceDigest
        row.object_keys = list(objectKeys)
        await session.commit()
        projector = _resolveProjector(target)
        if projector is None:
            row = await _requireProjection(session, releaseId=releaseId, target=target)
            row.status = STATUS_PENDING
            row.last_error = _NO_EXECUTOR_ERROR
            await session.commit()
            outcomes.append(
                ProjectionOutcome(
                    target, STATUS_PENDING, attempts, _NO_EXECUTOR_ERROR,
                    sourceDigest, tuple(objectKeys),
                )
            )
            continue
        try:
            await projector(session, releaseId, manifestHash)
        except Exception as exc:  # noqa: BLE001 - 失败必须记账而不是吞掉
            await session.rollback()
            row = await _requireProjection(session, releaseId=releaseId, target=target)
            row.attempts = attempts
            row.source_digest = sourceDigest
            row.object_keys = list(objectKeys)
            row.status = STATUS_FAILED
            row.last_error = f"{type(exc).__name__}: {exc}"
            await session.commit()
            logger.warning(
                "投影重放失败：release=%s target=%s error=%s",
                releaseId,
                target,
                row.last_error,
            )
            outcomes.append(
                ProjectionOutcome(
                    target, STATUS_FAILED, attempts, row.last_error,
                    sourceDigest, tuple(objectKeys),
                )
            )
            continue
        row = await _requireProjection(session, releaseId=releaseId, target=target)
        row.attempts = attempts
        row.source_digest = sourceDigest
        row.object_keys = list(objectKeys)
        row.status = STATUS_OK
        row.last_error = None
        await session.commit()
        outcomes.append(
            ProjectionOutcome(
                target, STATUS_OK, attempts, None, sourceDigest, tuple(objectKeys)
            )
        )
    return outcomes


async def runDocumentRelationProjection(
    session: AsyncSession,
    *,
    releaseId: int,
    manifestHash: str,
    items: list[Any] | None = None,
    actor: str | None = None,
) -> str:
    """**文档关联有效期**投影：把草稿项落到生效关联表（增 / 改 / 删）。

    幂等：按目标行 id 设置窗口 / 删除不存在的行 no-op ⇒ 重复重放同一终态。
    冲突：写前窗口自洽校验；区间冲突在发布**切换前**已判过（这里只落窗口）。
    """
    if items is None:
        items = await loadReleaseItems(session, releaseId)
    state = await recordProjection(
        session,
        releaseId=releaseId,
        target=PROJECTION_DOCUMENT_RELATION,
        manifestHash=manifestHash,
    )
    filtered = [item for item in items if item.kind == KIND_DOCUMENT_RELATION]
    if not filtered:
        state.status = STATUS_OK
        state.last_error = None
        return STATUS_OK
    for item in filtered:
        if item.operation == OPERATION_DELETE:
            if item.relationId is None:
                continue
            row = await session.get(DocumentEntityRelation, item.relationId)
            if row is not None:
                await session.delete(row)
                await session.flush()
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


async def runSemanticRelationProjection(
    session: AsyncSession,
    *,
    releaseId: int,
    manifestHash: str,
    items: list[Any] | None = None,
    actor: str | None = None,
) -> str:
    """**本体治理投影**：同批 CLASS 落 ``ontology_class`` + 语义关系落
    ``ontology_relation``，并记录可逆差异（R4）。

    幂等：类按名 upsert、关系按三元组复用 / 删除不存在行 no-op ⇒ 重放不重复。
    重放路径优先应用该版本记录的可逆差异（含回滚副本）；若无差异记录则回查
    已发布草稿项（发布后投影失败的重试）。
    """
    from app.services.knowledge.draft_governance_projection import (
        applyRelationDiff,
        loadGovernanceDiff,
        loadPublishedGovernanceItems,
    )

    state = await recordProjection(
        session,
        releaseId=releaseId,
        target=PROJECTION_SEMANTIC_RELATION,
        manifestHash=manifestHash,
    )
    if items is not None:
        await _applyGovernanceItems(
            session, releaseId=releaseId, items=list(items), actor=actor
        )
    else:
        diffPayload = await loadGovernanceDiff(session, releaseId)
        if diffPayload is not None:
            await applyRelationDiff(
                session,
                list(diffPayload.get("relationDiff", [])),
                actor=actor,
            )
            await session.flush()
        else:
            governanceItems = await loadPublishedGovernanceItems(session, releaseId)
            if governanceItems:
                await _applyGovernanceItems(
                    session,
                    releaseId=releaseId,
                    items=list(governanceItems),
                    actor=actor,
                )
    state.status = STATUS_OK
    state.last_error = None
    return STATUS_OK


async def _applyGovernanceItems(
    session: AsyncSession,
    *,
    releaseId: int,
    items: list[Any],
    actor: str | None,
) -> None:
    """落盘治理对象（先类后关系）并记录可逆差异（同一事务）。"""
    from app.services.knowledge.draft_governance_projection import (
        materializeClasses,
        recordGovernanceDiff,
        snapshotClassStates,
        snapshotLiveRelations,
    )

    classItems = [i for i in items if i.kind == KIND_CLASS]
    relationItems = [i for i in items if i.kind == KIND_SEMANTIC_RELATION]
    if not classItems and not relationItems:
        return
    touchedNames = {
        str(i.className or i.payload.get("className") or "")
        for i in classItems
    } - {""}
    beforeClasses = await snapshotClassStates(session, touchedNames)
    beforeRelations = await snapshotLiveRelations(session)
    await materializeClasses(session, classItems, actor=actor)
    for item in relationItems:
        await applySemanticRelationItem(session, item, actor=actor)
    await session.flush()
    afterClasses = await snapshotClassStates(session, touchedNames)
    afterRelations = await snapshotLiveRelations(session)
    await recordGovernanceDiff(
        session,
        releaseId=releaseId,
        beforeClasses=beforeClasses,
        afterClasses=afterClasses,
        beforeRelations=beforeRelations,
        afterRelations=afterRelations,
        actor=actor,
    )


async def _defaultDocumentRelationProjector(
    session: AsyncSession, releaseId: int, manifestHash: str
) -> None:
    await runDocumentRelationProjection(
        session, releaseId=releaseId, manifestHash=manifestHash
    )


async def _defaultSemanticRelationProjector(
    session: AsyncSession, releaseId: int, manifestHash: str
) -> None:
    await runSemanticRelationProjection(
        session, releaseId=releaseId, manifestHash=manifestHash
    )


async def _defaultGraphProjector(
    session: AsyncSession, releaseId: int, manifestHash: str
) -> None:
    """GRAPH 投影：复用既有 ``OntologyService.syncMissingGraph``（幂等补齐）。

    部分失败 / 连接异常 ⇒ 抛错 ⇒ 记账 ``FAILED``（可重放恢复）。
    """
    from app.services.ontology_service import OntologyService

    result = await OntologyService().syncMissingGraph(session)
    failed = int(result.get("failedCount") or 0)
    failures = result.get("failures") or []
    failed = max(failed, len(failures))
    if failed > 0:
        first = failures[0] if failures else {}
        raise RuntimeError(
            f"GRAPH 投影部分失败（{failed} 项）："
            f"{first.get('entityType', '?')}/{first.get('entityId', '?')}: "
            f"{first.get('error', '未知原因')}"
        )


async def _defaultVectorProjector(
    session: AsyncSession, releaseId: int, manifestHash: str
) -> None:
    """VECTOR 投影：复用既有 ``OntologyService.syncMissingClassEmbeddings``。"""
    from app.services.ontology_service import OntologyService

    result = await OntologyService().syncMissingClassEmbeddings(session)
    failed = sum(
        int(result.get(key) or 0)
        for key in ("failedCount", "failedPropertyCount", "failedMetricCount")
    )
    if failed > 0:
        candidates = (
            result.get("failures")
            or result.get("propertyFailures")
            or result.get("metricFailures")
            or []
        )
        first = candidates[0] if candidates else {}
        raise RuntimeError(
            f"VECTOR 投影部分失败（{failed} 项）：{first.get('error', '未知原因')}"
        )


_DEFAULT_PROJECTORS.update(
    {
        PROJECTION_DOCUMENT_RELATION: _defaultDocumentRelationProjector,
        PROJECTION_SEMANTIC_RELATION: _defaultSemanticRelationProjector,
        PROJECTION_GRAPH: _defaultGraphProjector,
        PROJECTION_VECTOR: _defaultVectorProjector,
    }
)


async def loadReleaseItems(
    session: AsyncSession, releaseId: int
) -> list[ResolvedDraftItem]:
    """按权威版本回查**已发布**的草稿项（重放投影用）。"""
    rows = (
        await session.execute(
            select(KnowledgeDraftChange)
            .where(
                KnowledgeDraftChange.release_id == releaseId,
                KnowledgeDraftChange.status == _DRAFT_STATUS_PUBLISHED,
                KnowledgeDraftChange.target_kind.in_(
                    (KIND_DOCUMENT_RELATION, KIND_SEMANTIC_RELATION)
                ),
            )
            .order_by(KnowledgeDraftChange.item_order)
        )
    ).scalars().all()
    items: list[ResolvedDraftItem] = []
    for row in rows:
        items.append(await _resolvePublishedRow(session, row))
    return items


async def _resolvePublishedRow(
    session: AsyncSession, row: KnowledgeDraftChange
) -> ResolvedDraftItem:
    payload = dict(row.payload or {})
    if row.target_kind == KIND_DOCUMENT_RELATION:
        return ResolvedDraftItem(
            kind=row.target_kind,
            operation=row.operation,
            payload=payload,
            targetId=row.target_id,
            relationId=(
                row.target_id if row.operation != OPERATION_CREATE else None
            ),
        )
    sourceName = payload.get("sourceClassName")
    targetName = payload.get("targetClassName")
    relationType = payload.get("relationType")
    relationId = row.target_id
    if row.operation != OPERATION_CREATE and relationId is not None:
        relation = await session.get(OntologyRelation, relationId)
        if relation is not None:
            source = await session.get(OntologyClass, relation.source_class_id)
            target = await session.get(OntologyClass, relation.target_class_id)
            sourceName = source.class_name if source is not None else sourceName
            targetName = target.class_name if target is not None else targetName
            relationType = relationTypeText(relation.relation_type)
    return ResolvedDraftItem(
        kind=row.target_kind,
        operation=row.operation,
        payload=payload,
        targetId=row.target_id,
        relationId=relationId,
        sourceClassName=sourceName,
        targetClassName=targetName,
        relationType=relationType,
    )


def relationSourceDigest(items: list[Any]) -> str:
    """关系类投影的**源摘要**（草稿项规范化 JSON 的 SHA-256）。"""
    canonical = [
        {
            "kind": item.kind,
            "operation": item.operation,
            "targetId": item.targetId,
            "payload": item.payload,
            "sourceClassName": item.sourceClassName,
            "targetClassName": item.targetClassName,
            "relationType": item.relationType,
        }
        for item in items
    ]
    raw = json.dumps(
        canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def relationObjectKeys(target: str, items: list[Any]) -> list[str]:
    """关系类投影涉及的**对象键**（去重、排序 ⇒ 对账稳定）。"""
    keys: set[str] = set()
    for item in items:
        if target == PROJECTION_SEMANTIC_RELATION:
            if item.kind != KIND_SEMANTIC_RELATION:
                continue
            payload = item.payload or {}
            keys.add(
                semanticRelationObjectKey(
                    item.sourceClassName or payload.get("sourceClassName"),
                    item.targetClassName or payload.get("targetClassName"),
                    item.relationType or payload.get("relationType"),
                )
            )
            continue
        if item.kind != KIND_DOCUMENT_RELATION:
            continue
        payload = item.payload or {}
        if item.operation == OPERATION_CREATE:
            keys.add(
                "document_relation:"
                f"{payload.get('documentId')}:{payload.get('entityType')}:"
                f"{payload.get('entityKey')}:{payload.get('relationType')}"
            )
        else:
            keys.add(
                f"document_relation:#{item.relationId or item.targetId or '?'}"
            )
    return sorted(keys)


def manifestObjectKeys(manifest: dict[str, Any]) -> list[str]:
    """manifest 的对象键（类 / JOIN / 指标 / KPI）——图与向量投影对账用。"""
    keys: set[str] = set()
    sections = (
        ("classes", "class", "className"),
        ("joins", "join", "joinKey"),
        ("metrics", "metric", "metricName"),
        ("kpis", "kpi", "kpiCode"),
    )
    for section, prefix, nameKey in sections:
        rows = manifest.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict) and row.get(nameKey) is not None:
                keys.add(f"{prefix}:{row[nameKey]}")
    return sorted(keys)


async def _projectionSource(
    session: AsyncSession,
    *,
    releaseId: int,
    target: str,
    manifestHash: str,
    manifest: dict[str, Any],
) -> tuple[str, list[str]]:
    """算一条投影的 ``(source_digest, object_keys)``。"""
    if target in RELATION_PROJECTION_TARGETS:
        items = await loadReleaseItems(session, releaseId)
        if target == PROJECTION_SEMANTIC_RELATION:
            filtered = [i for i in items if i.kind == KIND_SEMANTIC_RELATION]
            if not filtered:
                from app.services.knowledge.draft_governance_projection import (
                    loadGovernanceDiff,
                    relationDiffAsResolvedItems,
                )

                diffPayload = await loadGovernanceDiff(session, releaseId)
                if diffPayload is not None:
                    filtered = relationDiffAsResolvedItems(
                        list(diffPayload.get("relationDiff", []))
                    )
        else:
            filtered = [i for i in items if i.kind == KIND_DOCUMENT_RELATION]
        return relationSourceDigest(filtered), relationObjectKeys(target, filtered)
    return manifestHash, manifestObjectKeys(manifest)


async def _createRelationRow(
    session: AsyncSession, item: Any, window: Any
) -> None:
    """按草稿载荷**新建**一条生效关联（幂等：同身份+同窗口已存在 ⇒ 跳过）。"""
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


async def _requireProjection(
    session: AsyncSession, *, releaseId: int, target: str
) -> ReleaseProjectionState:
    row = await _findProjection(session, releaseId=releaseId, target=target)
    if row is None:
        raise RuntimeError(
            f"投影状态行丢失：release={releaseId} target={target}"
        )
    return row


async def _manifestHashOf(session: AsyncSession, releaseId: int) -> str:
    row = await _releaseOf(session, releaseId)
    return row.manifest_hash if row is not None else ""


async def _releaseOf(session: AsyncSession, releaseId: int) -> Any:
    from app.domain.semantic_release_models import SemanticRelease

    return await session.get(SemanticRelease, releaseId)


__all__ = [
    "PROJECTION_DOCUMENT_RELATION",
    "PROJECTION_GRAPH",
    "PROJECTION_SEMANTIC_RELATION",
    "PROJECTION_TARGETS",
    "PROJECTION_VECTOR",
    "RELATION_PROJECTION_TARGETS",
    "STATUS_FAILED",
    "STATUS_OK",
    "STATUS_PENDING",
    "ProjectionOutcome",
    "listProjections",
    "manifestObjectKeys",
    "recordProjection",
    "registerProjector",
    "relationObjectKeys",
    "relationSourceDigest",
    "replayProjections",
    "resetProjectors",
    "runDocumentRelationProjection",
    "runSemanticRelationProjection",
    "unregisterProjector",
]
