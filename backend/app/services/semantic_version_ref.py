"""语义版本解析：从 ``semantic_release`` 定出权威版本标识（P1-04）。

单一职责：把「钉住 releaseId / version」或「取当前 ACTIVE」解析成一份
``SemanticVersionRef`` + ``SemanticReleaseSnapshot``。**不新建第二套版本体系**
（复用 ONT-03 发布版本与 Registry 的完整性校验）；**不降级直读治理表**
（运行态编译必须建立在已发布快照之上 ⇒ 无法定出 ACTIVE 就 fail-closed）。

降级口径对比（刻意不同）：
- ``semantic_schema_adapter.resolveSchemaRelease``：取不到 ⇒ 降级直读治理表
  （问答可用性优先）；
- ``knowledge.release_context.resolveKnowledgeRelease``：取不到 ⇒ 空结果 + 降级标记；
- **本模块（C4 运行态编译）**：取不到 / 非 ACTIVE / 域不符 / 完整性失败 ⇒
  抛稳定原因码（由调用方映射 409 / 503），**绝不编造版本号**。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.controlled_query_schemas import (
    C4_REASON_RELEASE_DOMAIN_MISMATCH,
    C4_REASON_RELEASE_INACTIVE,
    C4_REASON_RELEASE_INTEGRITY_FAILED,
    C4_REASON_RELEASE_NOT_FOUND,
    C4_REASON_RELEASE_UNAVAILABLE,
    C4_REASON_RELEASE_VERSION_AMBIGUOUS,
    C4_REASON_RELEASE_VERSION_INVALID,
    C4_REASON_RELEASE_VERSION_MISMATCH,
    ControlledQueryConflictError,
    ControlledQueryNotFoundError,
    ControlledQueryUnavailableError,
)
from app.domain.exceptions import NotFoundError, ValidationError
from app.domain.semantic_release_models import SemanticRelease
from app.domain.semantic_version import (
    SemanticVersionRef,
    semanticVersionRefFromSnapshot,
)
from app.services.semantic_registry_service import (
    SemanticReleaseIntegrityError,
    SemanticReleaseSnapshot,
    semanticRegistry,
    verifySnapshotIntegrity,
)

logger = logging.getLogger(__name__)


def _containsBusinessObject(manifest: Any, objectCode: str) -> bool:
    if not isinstance(manifest, dict):
        return False
    items = manifest.get("businessObjects")
    if not isinstance(items, list):
        return False
    return any(
        isinstance(item, dict) and item.get("code") == objectCode
        for item in items
    )


async def _baseReleaseIdOf(session: AsyncSession, releaseId: int) -> int | None:
    """读取审批基线（ONT-03 ``base_release_id``）；读不到按未知（None）。"""
    try:
        value = (
            await session.execute(
                select(SemanticRelease.base_release_id).where(
                    SemanticRelease.id == releaseId
                )
            )
        ).scalar_one_or_none()
        return int(value) if value is not None else None
    except Exception:  # noqa: BLE001 - 基线是治理元数据，读失败不影响版本正文
        logger.debug("读取语义发布基线失败 releaseId=%s", releaseId, exc_info=True)
        return None


def _refOf(
    snapshot: SemanticReleaseSnapshot, baseReleaseId: int | None
) -> SemanticVersionRef:
    return semanticVersionRefFromSnapshot(
        snapshot, baseReleaseId=baseReleaseId
    )


def _assertActive(snapshot: SemanticReleaseSnapshot, *, target: str) -> None:
    if snapshot.status != "ACTIVE":
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_INACTIVE,
            f"语义发布 {target} 当前状态为 {snapshot.status}，"
            "未激活/已失效的版本不进入运行态编译",
        )


async def _resolveById(
    session: AsyncSession,
    releaseId: int,
    registry: Any,
) -> SemanticReleaseSnapshot:
    if releaseId < 1:
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_VERSION_INVALID,
            "语义发布 id 必须为正整数",
        )
    try:
        return await registry.getById(session, releaseId)
    except NotFoundError as exc:
        raise ControlledQueryNotFoundError(
            C4_REASON_RELEASE_NOT_FOUND,
            f"语义发布 {releaseId} 不存在",
        ) from exc
    except ValidationError as exc:
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_VERSION_INVALID,
            f"语义发布 id 非法：{releaseId}",
        ) from exc
    except SemanticReleaseIntegrityError as exc:
        raise ControlledQueryUnavailableError(
            C4_REASON_RELEASE_INTEGRITY_FAILED,
            "语义发布快照完整性校验失败，拒绝用于运行态编译",
        ) from exc


async def _resolveByVersion(
    session: AsyncSession,
    version: str,
    registry: Any,
) -> SemanticReleaseSnapshot:
    rows = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.version == version)
        )
    ).scalars().all()
    if not rows:
        raise ControlledQueryNotFoundError(
            C4_REASON_RELEASE_NOT_FOUND,
            f"语义发布版本 {version!r} 不存在",
        )
    if len(rows) > 1:
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_VERSION_AMBIGUOUS,
            f"语义发布版本 {version!r} 命中多条发布，无法唯一确定",
        )
    snapshot = await _resolveById(session, rows[0].id, registry)
    return snapshot


async def _domainActiveSnapshot(
    session: AsyncSession, *, objectCode: str
) -> SemanticReleaseSnapshot | None:
    rows = (
        await session.execute(
            select(SemanticRelease).where(
                SemanticRelease.status == "ACTIVE",
                SemanticRelease.domain_code.is_not(None),
            )
        )
    ).scalars().all()
    candidates: list[SemanticReleaseSnapshot] = []
    for row in rows:
        if not _containsBusinessObject(row.manifest_json, objectCode):
            continue
        try:
            candidates.append(verifySnapshotIntegrity(row))
        except SemanticReleaseIntegrityError as exc:
            raise ControlledQueryUnavailableError(
                C4_REASON_RELEASE_INTEGRITY_FAILED,
                "语义发布快照完整性校验失败，拒绝用于运行态编译",
            ) from exc
    if len(candidates) > 1:
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_VERSION_AMBIGUOUS,
            "存在多条可服务的已激活语义发布，无法唯一确定",
        )
    return candidates[0] if candidates else None


async def _resolveActive(
    session: AsyncSession,
    *,
    domainCode: str | None,
    objectCode: str | None,
    registry: Any,
) -> SemanticReleaseSnapshot:
    try:
        snapshot = await registry.getActive(session, domainCode=domainCode)
    except SemanticReleaseIntegrityError as exc:
        raise ControlledQueryUnavailableError(
            C4_REASON_RELEASE_INTEGRITY_FAILED,
            "语义发布快照完整性校验失败，拒绝用于运行态编译",
        ) from exc
    if snapshot is not None:
        return snapshot
    if domainCode is None and objectCode:
        # 全局 ACTIVE 不存在时：若恰有一条域级 ACTIVE 包含该对象 ⇒ 采用。
        fallback = await _domainActiveSnapshot(session, objectCode=objectCode)
        if fallback is not None:
            return fallback
    raise ControlledQueryConflictError(
        C4_REASON_RELEASE_UNAVAILABLE,
        "当前没有已激活的语义发布（运行态编译拒绝直读治理表）",
    )


async def _resolvePinned(
    session: AsyncSession,
    *,
    releaseId: int | None,
    normalizedVersion: str | None,
    registry: Any,
) -> SemanticReleaseSnapshot | None:
    if releaseId is not None and normalizedVersion is not None:
        byId = await _resolveById(session, releaseId, registry)
        byVersion = await _resolveByVersion(
            session, normalizedVersion, registry
        )
        if byId.id != byVersion.id:
            raise ControlledQueryConflictError(
                C4_REASON_RELEASE_VERSION_MISMATCH,
                f"releaseId={releaseId} 与 semanticVersion={normalizedVersion!r} "
                "指向不同发布",
            )
        return byId
    if releaseId is not None:
        return await _resolveById(session, releaseId, registry)
    if normalizedVersion is not None:
        return await _resolveByVersion(session, normalizedVersion, registry)
    return None


async def resolveSemanticRelease(
    session: AsyncSession,
    *,
    releaseId: int | None = None,
    version: str | None = None,
    domainCode: str | None = None,
    objectCode: str | None = None,
    allowDomainFallback: bool = False,
    registry: Any = None,
) -> tuple[SemanticReleaseSnapshot, SemanticVersionRef]:
    """解析一次运行态编译使用的语义发布 + 版本标识。

    - 钉住 ``releaseId`` / ``version``（任一或两者）⇒ 必须指向同一发布且
      状态为 **ACTIVE**（草稿 / 待激活 / 已归档 ⇒ ``c4_release_inactive``）。
    - 不钉住 ⇒ 取当前全局 ACTIVE；``allowDomainFallback=True`` 且全局无
      ACTIVE 时，允许按 ``objectCode`` 在唯一一条域级 ACTIVE 中定位。
    """
    activeRegistry = registry if registry is not None else semanticRegistry
    normalizedVersion = (version or "").strip() or None
    snapshot = await _resolvePinned(
        session,
        releaseId=releaseId,
        normalizedVersion=normalizedVersion,
        registry=activeRegistry,
    )
    if snapshot is None:
        snapshot = await _resolveActive(
            session,
            domainCode=domainCode,
            objectCode=objectCode if allowDomainFallback else None,
            registry=activeRegistry,
        )
    _assertActive(snapshot, target=f"#{snapshot.id}（{snapshot.version}）")
    if (
        domainCode is not None
        and snapshot.domain_code is not None
        and snapshot.domain_code != domainCode
    ):
        raise ControlledQueryConflictError(
            C4_REASON_RELEASE_DOMAIN_MISMATCH,
            f"语义发布域 {snapshot.domain_code!r} 与请求域 {domainCode!r} 不一致",
        )
    baseReleaseId = await _baseReleaseIdOf(session, snapshot.id)
    return snapshot, _refOf(snapshot, baseReleaseId)


async def resolveSemanticVersionRef(
    session: AsyncSession,
    *,
    releaseId: int | None = None,
    version: str | None = None,
    domainCode: str | None = None,
    objectCode: str | None = None,
    allowDomainFallback: bool = False,
    registry: Any = None,
) -> SemanticVersionRef:
    """只取版本标识的薄封装（ONT-05 / P1-08 / ONT-06 等下游消费）。"""
    _snapshot, ref = await resolveSemanticRelease(
        session,
        releaseId=releaseId,
        version=version,
        domainCode=domainCode,
        objectCode=objectCode,
        allowDomainFallback=allowDomainFallback,
        registry=registry,
    )
    return ref


__all__ = [
    "SemanticVersionRef",
    "resolveSemanticRelease",
    "resolveSemanticVersionRef",
]
