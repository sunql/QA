"""ONT-04 T05 · 对象关联知识（制度依据 / 候选 / 仍可核实事实）。

口径（任务书 §3 T05、验收 C07/C08）：

- **候选不参与正式判断**：正式列表来自 P1-05 的
  ``resolveEffectiveRelations``（排除文档缺失 / 同三元组有未决候选）+ 授权查询
  （``listAuthorizedRelations``：对象权限 ∩ 文档密级 / AI 上下文开关）；
- **过期 / 冲突 / 缺依据 / 服务失败不混同**：逐条给 ``basis_status``，
  服务失败整体 ``state=UNAVAILABLE`` 且保留 ``verifiable_facts``；
- **检索不可用时只显示仍可核实事实**：事实来自对象元数据与挂载 KPI 定义
  （不含实例数值、不含凭空补写条款）；
- **不暴露直接存储地址**：版本指向只给站内相对回查路径（逐次重验权限）。

**关联自身的有效期（0225 · ONT-04 关系有效期缺口）**
-----------------------------------------------------
依据状态的判定顺序：**先看关联自身**的有效期窗口
（``document_entity_relation.valid_from`` / ``valid_to``），**再回落**到
既有的文档级推导（文档状态 / 生效日 / 已发布版本）：

- 关联已过期 ⇒ ``EXPIRED``（**不**回落）；
- 关联尚未生效 ⇒ ``NOT_YET_EFFECTIVE``（**不**回落）；
- 关联有效 / 无期限约束 ⇒ 回落既有推导口径（**存量行行为不变**）。

有效期判定口径**唯一定义**在
``app/services/knowledge/relation_validity.py``（本模块不另造一套）。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.document_pipeline_models import DocumentEntityRelationCandidate, DocumentVersion
from app.domain.exceptions import NotFoundError
from app.domain.models import (
    BusinessObject,
    BusinessObjectKpi,
    DocumentCatalog,
    DocumentEntityRelation,
    KpiCatalog,
    OntologyClass,
)
from app.schemas.object_knowledge import (
    BASIS_CONFLICT,
    BASIS_DEGRADED,
    BASIS_EXPIRED,
    BASIS_MISSING,
    BASIS_NOT_YET_EFFECTIVE,
    BASIS_VERIFIED,
    KNOWLEDGE_STATE_EMPTY,
    KNOWLEDGE_STATE_READY,
    KNOWLEDGE_STATE_UNAVAILABLE,
    KnowledgeCandidateRead,
    KnowledgeFactRead,
    KnowledgePanelRead,
    KnowledgeRelationRead,
)
from app.services.knowledge.relation_access import (
    CANDIDATE_STATUS_PENDING,
    RelationAccessScope,
    deriveRelationAccessScope,
    listAuthorizedRelations,
    resolveEffectiveRelations,
)
from app.services.knowledge.relation_validity import (
    VALIDITY_EXPIRED,
    VALIDITY_NOT_YET_EFFECTIVE,
    evaluateRelationValidity,
)
from app.services.knowledge.validity_time import businessDateOf, requestValidityAt
from app.services.messages_zh import MSG_BUSINESS_OBJECT_NOT_FOUND

logger = logging.getLogger(__name__)

_MAX_RELATIONS_SCAN = 1000
_MAX_CANDIDATES = 100
_ACTIVE_DOCUMENT_STATUS = "ACTIVE"


def _today() -> date:
    return date.today()


def _now() -> datetime:
    """判定时刻（UTC 带时区）—— 关联有效期窗口按**时刻**裁决。

    与 :func:`_today`（文档级「生效日」按**日**比较）分开：有效期窗口是
    ``TIMESTAMPTZ`` ⇒ 必须按时刻比，且必须带时区（naive 与 aware 比较会抛
    ``TypeError``）。测试可 monkeypatch 本函数固定时钟。
    """
    return datetime.now(UTC)


@dataclass(frozen=True)
class _ObjectScope:
    """对象作用域（关联匹配用）。"""

    code: str
    classNames: frozenset[str]
    metricKeys: frozenset[str]


async def _loadScope(session: AsyncSession, code: str) -> tuple[BusinessObject, _ObjectScope]:
    obj = await session.get(BusinessObject, code)
    if obj is None:
        raise NotFoundError(MSG_BUSINESS_OBJECT_NOT_FOUND.format(code=code))
    classNames: set[str] = set()
    if obj.header_class_id is not None:
        header = await session.get(OntologyClass, obj.header_class_id)
        if header is not None:
            classNames.add(header.class_name)
        joins = (
            await session.execute(
                select(OntologyClass.class_name)
                .where(OntologyClass.valid_to.is_(None))
            )
        ).scalars().all()
        # 关联类作用域：与对象头类同名的类之外，用字段 FK 关系收窄成本太高；
        # 这里至少纳入头类，其他类通过实体类型/键精确匹配即可（见 _matchesScope）。
        _ = joins
    kpiRows = (
        await session.execute(
            select(KpiCatalog.kpi_code, KpiCatalog.kpi_name)
            .join(BusinessObjectKpi, BusinessObjectKpi.kpi_id == KpiCatalog.id)
            .where(BusinessObjectKpi.bo_code == code)
        )
    ).all()
    metricKeys = {str(row[0]) for row in kpiRows if row[0]} | {
        str(row[1]) for row in kpiRows if row[1]
    }
    return obj, _ObjectScope(
        code=code,
        classNames=frozenset(classNames),
        metricKeys=frozenset(metricKeys),
    )


def _matchesScope(
    row: DocumentEntityRelation,
    scope: _ObjectScope,
    visibleEntityTypes: frozenset[str],
    isAdmin: bool,
) -> bool:
    """关联是否适用当前对象（业务对象码 / 作用域类 / 指标）。"""
    entityType = str(row.entity_type or "").strip()
    entityKey = str(row.entity_key or "").strip()
    if entityType == scope.code:
        return True
    if entityType == "ONTOLOGY_CLASS" and entityKey in scope.classNames:
        return True
    if entityType == "ONTOLOGY_METRIC" and entityKey in scope.metricKeys:
        return True
    if entityType == "ONTOLOGY_PROPERTY":
        return any(
            entityKey == cls or entityKey.startswith(f"{cls}.")
            for cls in scope.classNames
        )
    return False


async def _verifiableFacts(
    session: AsyncSession, obj: BusinessObject
) -> list[KnowledgeFactRead]:
    """仍可核实的对象事实（元数据 + 挂载 KPI 定义；不含实例数值）。"""
    facts: list[KnowledgeFactRead] = [
        KnowledgeFactRead(kind="OBJECT", label="对象编码", value=obj.code),
        KnowledgeFactRead(kind="OBJECT", label="对象名称", value=obj.name),
    ]
    if obj.header_class_id is not None:
        header = await session.get(OntologyClass, obj.header_class_id)
        if header is not None:
            facts.append(
                KnowledgeFactRead(
                    kind="CLASS",
                    label="主类",
                    value=header.class_name,
                )
            )
    kpiRows = (
        await session.execute(
            select(KpiCatalog)
            .join(BusinessObjectKpi, BusinessObjectKpi.kpi_id == KpiCatalog.id)
            .where(BusinessObjectKpi.bo_code == obj.code)
            .order_by(KpiCatalog.id)
        )
    ).scalars().all()
    for kpi in kpiRows:
        facts.append(
            KnowledgeFactRead(
                kind="METRIC_DEFINITION",
                label=kpi.kpi_name,
                value=kpi.business_definition or kpi.formula or kpi.kpi_code,
            )
        )
    return facts


async def _documentInfo(
    session: AsyncSession, documentIds: set[str]
) -> dict[str, tuple[DocumentCatalog, DocumentVersion | None]]:
    if not documentIds:
        return {}
    catalogs = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id.in_(sorted(documentIds))
            )
        )
    ).scalars().all()
    versionIds = {
        int(row.published_version_id)
        for row in catalogs
        if row.published_version_id is not None
    }
    versions: dict[int, DocumentVersion] = {}
    if versionIds:
        for row in (
            await session.execute(
                select(DocumentVersion).where(DocumentVersion.id.in_(versionIds))
            )
        ).scalars().all():
            versions[int(row.id)] = row
    result: dict[str, tuple[DocumentCatalog, DocumentVersion | None]] = {}
    for catalog in catalogs:
        version = (
            versions.get(int(catalog.published_version_id))
            if catalog.published_version_id is not None
            else None
        )
        result[str(catalog.document_id)] = (catalog, version)
    return result


def _basisStatus(
    catalog: DocumentCatalog | None, version: DocumentVersion | None, today: date
) -> tuple[str, str | None]:
    if catalog is None:
        return BASIS_MISSING, "关联文档不存在"
    status = str(getattr(catalog.status, "value", catalog.status) or "")
    if status != _ACTIVE_DOCUMENT_STATUS:
        return BASIS_EXPIRED, f"文档状态为 {status}（已过期 / 已归档）"
    if catalog.effective_date is not None and catalog.effective_date > today:
        return (
            BASIS_NOT_YET_EFFECTIVE,
            f"制度生效日期 {catalog.effective_date.isoformat()} 尚未到达",
        )
    if version is None:
        return BASIS_MISSING, "文档没有已发布版本（缺依据）"
    return BASIS_VERIFIED, None


def _relationBasisStatus(
    row: DocumentEntityRelation,
    catalog: DocumentCatalog | None,
    version: DocumentVersion | None,
    today: date,
    now: datetime,
) -> tuple[str, str | None]:
    """依据状态：**优先**关联自身的有效期，**回落**既有文档级推导。

    - 关联窗口已过（``valid_to < now``）⇒ ``EXPIRED``；
    - 关联窗口未到（``valid_from > now``）⇒ ``NOT_YET_EFFECTIVE``；
    - 其余（含**两者皆空**的存量行）⇒ 回落 `_basisStatus`（文档状态 / 生效日 /
      已发布版本）⇒ **存量行行为逐条不变**。

    有效期判定口径唯一定义在 ``knowledge.relation_validity``（不另造一套）。
    """
    validity = evaluateRelationValidity(
        validFrom=row.valid_from, validTo=row.valid_to, now=now
    )
    if validity.state == VALIDITY_EXPIRED:
        return BASIS_EXPIRED, validity.reason
    if validity.state == VALIDITY_NOT_YET_EFFECTIVE:
        return BASIS_NOT_YET_EFFECTIVE, validity.reason
    return _basisStatus(catalog, version, today)


async def _formalRelations(
    session: AsyncSession,
    *,
    scope: _ObjectScope,
    accessScope: RelationAccessScope,
    today: date,
    now: datetime,
) -> tuple[list[KnowledgeRelationRead], list[str]]:
    """授权 + 生效的正式关联（候选不在此列）。"""
    rows: list[DocumentEntityRelation] = []
    for entityType in (
        scope.code,
        "ONTOLOGY_CLASS",
        "ONTOLOGY_METRIC",
        "ONTOLOGY_PROPERTY",
    ):
        rows.extend(
            await listAuthorizedRelations(
                session,
                scope=accessScope,
                entityType=entityType,
                limit=_MAX_RELATIONS_SCAN,
            )
        )
    matched = [row for row in rows if _matchesScope(row, scope, accessScope.visibleEntityTypes, accessScope.isAdmin)]
    if not matched:
        return [], []
    documentIds = {str(row.document_id) for row in matched}
    effective = await resolveEffectiveRelations(session, documentIds=documentIds)
    effectiveSet: set[tuple[str, str, str]] = set()
    for docId, pairs in effective.items():
        for entityType, entityKey in pairs:
            effectiveSet.add((docId, entityType.upper(), entityKey.upper()))
    seen: set[tuple[str, str, str, str]] = set()
    ordered: list[DocumentEntityRelation] = []
    for row in matched:
        triple = (
            str(row.document_id),
            str(row.entity_type).upper(),
            str(row.entity_key).upper(),
        )
        if triple not in effectiveSet:
            continue
        key = (*triple, str(row.relation_type))
        if key in seen:
            continue
        seen.add(key)
        ordered.append(row)
    if not ordered:
        return [], []
    docInfo = await _documentInfo(session, documentIds)
    # 冲突：同一 (entityType, entityKey, relationType) 指向多份不同文档。
    groups: dict[tuple[str, str, str], set[str]] = {}
    for row in ordered:
        groupKey = (
            str(row.entity_type),
            str(row.entity_key),
            str(row.relation_type),
        )
        groups.setdefault(groupKey, set()).add(str(row.document_id))
    conflictEntities = {
        groupKey for groupKey, docs in groups.items() if len(docs) > 1
    }
    conflicts = [
        f"{entityType}:{entityKey} 存在多份{relationType}依据：{', '.join(sorted(docs))}"
        for (entityType, entityKey, relationType), docs in sorted(groups.items())
        if len(docs) > 1
    ]
    result: list[KnowledgeRelationRead] = []
    for row in sorted(ordered, key=lambda item: int(item.id)):
        catalog, version = docInfo.get(str(row.document_id), (None, None))
        basisStatus, basisReason = _relationBasisStatus(
            row, catalog, version, today, now
        )
        groupKey = (
            str(row.entity_type),
            str(row.entity_key),
            str(row.relation_type),
        )
        if groupKey in conflictEntities:
            basisStatus = BASIS_CONFLICT
            basisReason = "同一对象在同一关系类型下存在多份制度依据（冲突）"
        appliesTo = sorted(
            {
                scope.code,
                f"{row.entity_type}:{row.entity_key}",
            }
        )
        previewPath = None
        if catalog is not None and version is not None:
            previewPath = (
                f"/api/v1/documents/{quote(str(row.document_id), safe='')}/preview"
                f"?versionId={version.id}&html=1"
            )
        result.append(
            KnowledgeRelationRead(
                relation_id=int(row.id),
                document_key=str(row.document_id),
                document_name=catalog.document_name if catalog is not None else None,
                version_id=int(version.id) if version is not None else None,
                version_label=version.version_label if version is not None else None,
                effective_at=(
                    version.effective_at.isoformat()
                    if version is not None and version.effective_at is not None
                    else None
                ),
                entity_type=str(row.entity_type),
                entity_key=str(row.entity_key),
                relation_type=str(row.relation_type),
                applies_to=appliesTo,
                basis_status=basisStatus,
                basis_reason=basisReason,
                policy_version=(
                    f"{row.document_id}:{version.version_label}"
                    if version is not None
                    else None
                ),
                evidence_path=previewPath,
            )
        )
    return result, conflicts


async def _candidates(
    session: AsyncSession,
    *,
    scope: _ObjectScope,
    accessScope: RelationAccessScope,
) -> list[KnowledgeCandidateRead]:
    """候选（未决 / 已拒 / 已接受）——不参与正式判断。"""
    rows = (
        await session.execute(
            select(DocumentEntityRelationCandidate)
            .order_by(DocumentEntityRelationCandidate.id.desc())
            .limit(_MAX_CANDIDATES * 4)
        )
    ).scalars().all()
    docIds = {str(row.document_id) for row in rows}
    # 文档可见性（与 relation_access 同口径：存在 + ai_context 开 + 密级可见）。
    docInfo = await _documentInfo(session, docIds)
    result: list[KnowledgeCandidateRead] = []
    for row in rows:
        entityType = str(row.entity_type or "").strip()
        entityKey = str(row.entity_key or "").strip()
        if not _matchesCandidateScope(entityType, entityKey, scope):
            continue
        if not accessScope.isAdmin and not accessScope.allowsEntityType(entityType):
            continue
        visible = _documentCandidateVisible(docInfo.get(str(row.document_id)), accessScope)
        if not visible:
            continue
        catalog = docInfo[str(row.document_id)][0]
        result.append(
            KnowledgeCandidateRead(
                candidate_id=int(row.id),
                document_key=str(row.document_id),
                document_name=catalog.document_name,
                entity_type=entityType,
                entity_key=entityKey,
                relation_type=str(row.relation_type),
                confidence=float(row.confidence or 0.0),
                status=str(row.status),
                reason=row.reason,
                review_href=(
                    "/admin/document-relations-review"
                    f"?candidateId={int(row.id)}"
                ),
                blocks_formal=(str(row.status) == CANDIDATE_STATUS_PENDING),
            )
        )
        if len(result) >= _MAX_CANDIDATES:
            break
    return result


def _matchesCandidateScope(
    entityType: str, entityKey: str, scope: _ObjectScope
) -> bool:
    if entityType == scope.code:
        return True
    if entityType == "ONTOLOGY_CLASS" and entityKey in scope.classNames:
        return True
    if entityType == "ONTOLOGY_METRIC" and entityKey in scope.metricKeys:
        return True
    if entityType == "ONTOLOGY_PROPERTY":
        return any(
            entityKey == cls or entityKey.startswith(f"{cls}.")
            for cls in scope.classNames
        )
    return False


def _documentCandidateVisible(
    info: tuple[DocumentCatalog, DocumentVersion | None] | None,
    accessScope: RelationAccessScope,
) -> bool:
    if info is None:
        return False
    catalog = info[0]
    if getattr(catalog, "ai_context_enabled", True) is not True:
        return False
    level = str(
        getattr(catalog.security_level, "value", catalog.security_level) or ""
    )
    if accessScope.isAdmin:
        return True
    allowed = {
        levelName
        for levelName, order in _SECURITY_LEVEL_ORDER.items()
        if order <= _SECURITY_LEVEL_ORDER.get(accessScope.maxSecurityLevel, 1)
    }
    return level.upper() in allowed


_SECURITY_LEVEL_ORDER = {"L1": 1, "L2": 2, "L3": 3}


def _overallBasisState(
    formal: list[KnowledgeRelationRead], candidates: list[KnowledgeCandidateRead]
) -> str:
    if not formal:
        return BASIS_MISSING
    statuses = {item.basis_status for item in formal}
    if BASIS_CONFLICT in statuses:
        return BASIS_CONFLICT
    if BASIS_EXPIRED in statuses:
        return BASIS_EXPIRED
    if BASIS_MISSING in statuses:
        return BASIS_MISSING
    if BASIS_NOT_YET_EFFECTIVE in statuses:
        return BASIS_NOT_YET_EFFECTIVE
    return BASIS_VERIFIED


async def buildKnowledgePanel(
    session: AsyncSession,
    code: str,
    *,
    user: CurrentUser,
    validityAt: datetime | None = None,
) -> KnowledgePanelRead:
    """装配对象知识面板（检索失败 ⇒ 降级为「仅仍可核实事实」）。

    ``validityAt``（V1.5.2 INT-01）：请求业务时点。显式给出 ⇒ 一律按该时刻判定
    关联有效期（``basisStatus``）；未给出且入口开启默认固定时点 ⇒ 固定当前时刻；
    否则沿用 ``_today()`` / ``_now()``（旧行为逐字不变）。判定时刻在响应
    ``validityAt`` 字段回显（可对账 T02 四组证据）。
    """
    obj, scope = await _loadScope(session, code)
    resolved = requestValidityAt("object_knowledge", validityAt)
    if resolved is not None:
        today = businessDateOf(resolved)
        now = resolved
    else:
        today = _today()
        now = _now()
    try:
        accessScope = await deriveRelationAccessScope(session, user)
        formal, conflicts = await _formalRelations(
            session,
            scope=scope,
            accessScope=accessScope,
            today=today,
            now=now,
        )
        candidates = await _candidates(
            session, scope=scope, accessScope=accessScope
        )
    except Exception as exc:  # noqa: BLE001 - 检索不可用 ⇒ 保留可核实事实
        logger.warning("对象知识检索失败 code=%s: %s", code, exc, exc_info=True)
        facts = await _verifiableFacts(session, obj)
        return KnowledgePanelRead(
            code=obj.code,
            state=KNOWLEDGE_STATE_UNAVAILABLE,
            degraded=True,
            basis_state=BASIS_DEGRADED,
            warnings=["知识检索暂不可用：仅显示仍可核实的对象事实，未生成任何条款依据"],
            verifiable_facts=facts,
            formal=[],
            candidates=[],
            conflicts=[],
            coverage_note="检索服务不可用 ⇒ 正式依据为空，不补写条款。",
            validity_at=now,
        )
    facts = await _verifiableFacts(session, obj)
    basisState = _overallBasisState(formal, candidates)
    warnings: list[str] = []
    if conflicts:
        warnings.append("存在冲突依据：同一对象同一关系类型指向多份制度文档")
    if candidates:
        warnings.append("待复核候选不参与正式判断，需完成审核后才生效")
    state = (
        KNOWLEDGE_STATE_EMPTY
        if not formal and not candidates
        else KNOWLEDGE_STATE_READY
    )
    return KnowledgePanelRead(
        code=obj.code,
        state=state,
        degraded=False,
        basis_state=basisState,
        warnings=warnings,
        verifiable_facts=facts,
        formal=formal,
        candidates=candidates,
        conflicts=conflicts,
        coverage_note=(
            "正式依据 = 授权生效关联（排除未决候选与文档缺失）；"
            "过期 / 冲突 / 缺依据按 basisStatus 分开；候选仅在候选区展示；"
            "关联自身有效期优先于文档级推导。"
        ),
        validity_at=now,
    )
