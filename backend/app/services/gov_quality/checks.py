"""GOV-01 · 七类**质量联查检查**的实现（只读）。

每条检查产出 :class:`Finding`：
- ``objectKey`` —— **统一对象标识**（见 ``object_key.py``）；
- ``ruleKey`` —— 规则键（``rule_catalog.py`` 的清单）；
- ``versionKey`` —— 版本键（去重粒度）；
- ``owner`` / ``responsibleUser`` —— 责任归属；
- ``evidence`` —— **标识级**证据（表名 / 列名 / 状态码 / 计数……）。

⚠️ **只读、只存标识**
------------------
本模块**只 SELECT**，不写任何业务表；产出的 ``evidence`` 只放**标识级**字段
（表名 / 列名 / 状态码 / 计数 / id），**绝不复制受限正文**（文档正文 / 回答
正文 / 指标公式 / 连接串）。

⚠️ **不派发、不改状态**
----------------------
检查器**只发现**，不写台账、不发通知。台账写入与「重复扫描不重复派发」
由 ``scanner.py`` 统一负责（去重、关单、复发都在那一层）。

⚠️ **找不到统一对象键 ⇒ 不报**
------------------------------
「用统一对象标识串联」是本包的核心口径 ⇒ 主体定位不到统一键的异常
（如没有对应本体类的物理表）**不落台账**，只在类别 detail 里记数 ——
宁可少报，也**不另造一把键**。

⚠️ **单类失败不拖垮整批**
------------------------
每类检查包在 ``runCategoryCheck`` 里：任一检查抛错 ⇒ 该类记 ``ERROR``
（**不记零**），其余类照常 ⇒ 「超时不记零」。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import DocumentIndexRun
from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
from app.domain.wiki_models import ClaimEvidence
from app.domain.models import (
    DataQualityRule,
    DataQualityScore,
    DocumentCatalog,
    EmbeddingProvider,
    KnowledgeClaim,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyMetricSource,
    OntologyProperty,
    OntologyRelation,
)

from .object_key import (
    answerObjectKey,
    classObjectKey,
    documentObjectKey,
    joinObjectKey,
    metricObjectKey,
)
from .rule_catalog import (
    CHECK_STATE_ERROR,
    CHECK_STATE_FINDINGS,
    CHECK_STATE_NOT_RUN,
    CHECK_STATE_OK,
    CATEGORY_ANSWER_EVIDENCE,
    CATEGORY_ASSET_OWNER,
    CATEGORY_DATA_QUALITY,
    CATEGORY_DOCUMENT_STALE,
    CATEGORY_METRIC_DEPENDENCY,
    CATEGORY_ONTOLOGY_ISOLATION,
    CATEGORY_VECTOR_VERSION,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Finding:
    """一条**发现**（尚未落台账）。"""

    ruleKey: str
    objectKey: str
    versionKey: str
    owner: str | None = None
    responsibleUser: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CategoryResult:
    """一**类**检查的执行结果（**未运行 ≠ 零问题** 的载体）。"""

    category: str
    state: str
    findings: tuple[Finding, ...] = ()
    detail: str = ""

    @property
    def issueCount(self) -> int:
        """本类发现数（``NOT_RUN`` / ``ERROR`` 时**不代表零问题**）。"""
        return len(self.findings)


class _NotRunnable(RuntimeError):
    """本类检查**前提不具备**（⇒ ``NOT_RUN``，**不是**零问题）。"""


# ---------------------------------------------------------------------------
# 版本键
# ---------------------------------------------------------------------------


def classVersionKey(version: int) -> str:
    """本体类的版本键（``v<version>``）。

    ⚠️ 用 ``ontology_class.version``（治理版本）而不是 ``updated_time``：
    去重粒度是「**同一对象同一规则的同一版本**」，时间戳每次写入都变 ⇒
    会把同一条问题变成永远不同的两条。
    """
    return f"v{version}"


def documentVersionKey(version: str | None) -> str:
    """文档的版本键（``document_catalog.version``，如 ``v1.0``）。"""
    return version or "v0"


def metricVersionKey(status: str, updatedAt: Any) -> str:
    """指标的版本键（``status`` + 更新时间的稳定投影）。

    ⚠️ 指标表**没有** version 列 ⇒ 用「状态 + 更新时间」派生。
    时间戳精度到秒 ⇒ 同一秒内的重复扫描仍算同一版本 ⇒ 不会误判成新问题。
    """
    stamp = updatedAt.isoformat(timespec="seconds") if updatedAt else "none"
    return f"{status}@{stamp}"


def answerVersionKey(answerId: str) -> str:
    """回答的版本键（``exec:<answerId>`` —— 一次结论一个版本）。"""
    return f"exec:{answerId}"


# ---------------------------------------------------------------------------
# 主体解析工具
# ---------------------------------------------------------------------------


async def _classBySourceTable(
    session: AsyncSession, sourceTable: str | None
) -> OntologyClass | None:
    """物理表 → 本体类（**唯一命中才返回**）。

    ⚠️ 一个表可能对应多个类（同名 / 多版本）⇒ **歧义就不报**
    （宁可少报，不指错对象）。
    """
    if not sourceTable:
        return None
    rows = (
        await session.execute(
            select(OntologyClass).where(
                OntologyClass.source_table == sourceTable,
                OntologyClass.valid_to.is_(None),
            )
        )
    ).scalars().all()
    if len(rows) != 1:
        return None
    return rows[0]


# ---------------------------------------------------------------------------
# 一、数据空值与重复
# ---------------------------------------------------------------------------


async def _checkDataQuality(session: AsyncSession) -> tuple[Finding, ...]:
    """数据空值与重复：重复启用的质量规则 + 评分低于规则阈值。"""
    findings: list[Finding] = []

    # （a）规则重复：同一 (datasource, table, column) 上有多条**启用**规则。
    dupRows = await session.execute(
        select(
            DataQualityRule.datasource_id,
            DataQualityRule.target_table,
            DataQualityRule.target_column,
            func.count(DataQualityRule.id),
        )
        .where(DataQualityRule.is_enabled.is_(True))
        .group_by(
            DataQualityRule.datasource_id,
            DataQualityRule.target_table,
            DataQualityRule.target_column,
        )
        .having(func.count(DataQualityRule.id) > 1)
    )
    ruleCodesByTarget = await _ruleCodesByTarget(session)
    for datasourceId, targetTable, targetColumn, ruleCount in dupRows.all():
        cls = await _classBySourceTable(session, targetTable)
        if cls is None:
            continue
        codes = ruleCodesByTarget.get((datasourceId, targetTable, targetColumn), ())
        findings.append(
            Finding(
                ruleKey="DQ_RULE_DUPLICATE",
                objectKey=classObjectKey(cls.class_name),
                versionKey="rules",
                owner=cls.responsible_department,
                responsibleUser=cls.responsible_user,
                evidence={
                    "table": targetTable,
                    "column": targetColumn,
                    "ruleCodes": list(codes),
                    "ruleCount": int(ruleCount),
                },
            )
        )

    # （b）评分低于阈值：规则的 threshold 是通过率阈值（0-100）。
    lowRows = await session.execute(
        select(
            DataQualityRule.rule_code,
            DataQualityRule.target_table,
            DataQualityRule.threshold,
            DataQualityRule.datasource_id,
            DataQualityScore.overall_score,
        )
        .join(
            DataQualityScore,
            (DataQualityScore.target_table == DataQualityRule.target_table)
            & (DataQualityScore.score_type == "TABLE"),
        )
        .where(DataQualityRule.is_enabled.is_(True))
    )
    for ruleCode, targetTable, threshold, datasourceId, overallScore in lowRows.all():
        if overallScore is None or threshold is None:
            continue
        if float(overallScore) >= float(threshold):
            continue
        cls = await _classBySourceTable(session, targetTable)
        if cls is None:
            continue
        findings.append(
            Finding(
                ruleKey="DQ_SCORE_LOW",
                objectKey=classObjectKey(cls.class_name),
                versionKey="rules",
                owner=cls.responsible_department,
                responsibleUser=cls.responsible_user,
                evidence={
                    "table": targetTable,
                    "ruleCode": ruleCode,
                    "overallScore": float(overallScore),
                    "threshold": float(threshold),
                },
            )
        )
    return tuple(findings)


async def _ruleCodesByTarget(
    session: AsyncSession,
) -> dict[tuple[int, str, str | None], tuple[str, ...]]:
    """(datasource, table, column) → 启用规则的编码（**只取编码**，不含表达式）。"""
    rows = await session.execute(
        select(
            DataQualityRule.datasource_id,
            DataQualityRule.target_table,
            DataQualityRule.target_column,
            DataQualityRule.rule_code,
        ).where(DataQualityRule.is_enabled.is_(True))
    )
    grouped: dict[tuple[int, str, str | None], list[str]] = {}
    for datasourceId, targetTable, targetColumn, ruleCode in rows.all():
        grouped.setdefault((datasourceId, targetTable, targetColumn), []).append(ruleCode)
    return {key: tuple(sorted(value)) for key, value in grouped.items()}


# ---------------------------------------------------------------------------
# 二、资产责任缺失
# ---------------------------------------------------------------------------


async def _checkAssetOwner(session: AsyncSession) -> tuple[Finding, ...]:
    """资产责任缺失：本体类缺责任部门 / 责任人。

    ⚠️ 责任取 ``responsible_department`` / ``responsible_user``
    （**不是** ``object_owner`` —— 那是 ACL 归属，不是维护责任）。
    """
    rows = await session.execute(
        select(
            OntologyClass.class_name,
            OntologyClass.version,
            OntologyClass.responsible_department,
            OntologyClass.responsible_user,
        ).where(OntologyClass.valid_to.is_(None))
    )
    findings: list[Finding] = []
    for className, version, department, responsibleUser in rows.all():
        missing = tuple(
            name
            for name, value in (
                ("responsibleDepartment", department),
                ("responsibleUser", responsibleUser),
            )
            if not value
        )
        if not missing:
            continue
        findings.append(
            Finding(
                ruleKey="OWNER_MISSING",
                objectKey=classObjectKey(className),
                versionKey=classVersionKey(version),
                owner=department,
                responsibleUser=responsibleUser,
                evidence={
                    "className": className,
                    "missingFields": list(missing),
                },
            )
        )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 三、本体孤立与失效映射
# ---------------------------------------------------------------------------


async def _checkOntologyIsolation(session: AsyncSession) -> tuple[Finding, ...]:
    """本体孤立（无属性无关系）+ 失效映射（join 指向墓碑类）。"""
    findings: list[Finding] = []

    propertyCounts = dict(
        (
            await session.execute(
                select(OntologyProperty.class_id, func.count(OntologyProperty.id)).group_by(
                    OntologyProperty.class_id
                )
            )
        ).all()
    )
    outgoingCounts = dict(
        (
            await session.execute(
                select(OntologyRelation.source_class_id, func.count(OntologyRelation.id))
                .group_by(OntologyRelation.source_class_id)
            )
        ).all()
    )
    incomingCounts = dict(
        (
            await session.execute(
                select(OntologyRelation.target_class_id, func.count(OntologyRelation.id))
                .group_by(OntologyRelation.target_class_id)
            )
        ).all()
    )
    classRows = await session.execute(
        select(
            OntologyClass.id,
            OntologyClass.class_name,
            OntologyClass.version,
            OntologyClass.responsible_department,
            OntologyClass.responsible_user,
        ).where(OntologyClass.valid_to.is_(None))
    )
    for classId, className, version, department, responsibleUser in classRows.all():
        propertyCount = int(propertyCounts.get(classId, 0))
        relationCount = int(outgoingCounts.get(classId, 0)) + int(
            incomingCounts.get(classId, 0)
        )
        if propertyCount or relationCount:
            continue
        findings.append(
            Finding(
                ruleKey="ONTOLOGY_ORPHAN",
                objectKey=classObjectKey(className),
                versionKey=classVersionKey(version),
                owner=department,
                responsibleUser=responsibleUser,
                evidence={
                    "className": className,
                    "propertyCount": propertyCount,
                    "relationCount": relationCount,
                },
            )
        )

    # 失效映射：join 的任一端类已失效（墓碑或缺失）⇒ 映射指向死对象。
    # ⚠️ **单列 select 必须用 `.scalars()`** —— `.all()` 返回的是 1 元组
    # （``{(5,), (6,)}``）⇒ 直接 ``classId in liveClassIds`` **恒为假**
    # ⇒ 每个 join 都会被误判成失效映射。
    liveClassIds = set(
        (
            await session.execute(
                select(OntologyClass.id).where(OntologyClass.valid_to.is_(None))
            )
        )
        .scalars()
        .all()
    )
    allClassIds = set(
        (await session.execute(select(OntologyClass.id))).scalars().all()
    )
    joinRows = await session.execute(
        select(
            OntologyJoin.id,
            OntologyJoin.join_key,
            OntologyJoin.source_class_id,
            OntologyJoin.target_class_id,
        )
    )
    for joinId, joinKey, sourceId, targetId in joinRows.all():
        brokenEnds = [
            classId
            for classId in (sourceId, targetId)
            if classId not in liveClassIds
        ]
        if not brokenEnds:
            continue
        findings.append(
            Finding(
                ruleKey="MAPPING_INVALID",
                objectKey=joinObjectKey(joinKey),
                versionKey=f"join:{joinId}",
                evidence={
                    "joinKey": joinKey,
                    "brokenClassIds": brokenEnds,
                    "tombstoned": [
                        classId for classId in brokenEnds if classId in allClassIds
                    ],
                },
            )
        )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 四、文档过期或解析失败
# ---------------------------------------------------------------------------


async def _checkDocumentStale(session: AsyncSession) -> tuple[Finding, ...]:
    """文档过期 / 归档 + 解析失败。"""
    findings: list[Finding] = []

    catalogRows = await session.execute(
        select(
            DocumentCatalog.document_id,
            DocumentCatalog.version,
            DocumentCatalog.status,
            DocumentCatalog.effective_date,
            DocumentCatalog.owner,
        ).where(DocumentCatalog.status.in_(("EXPIRED", "ARCHIVED")))
    )
    for documentId, version, status, effectiveDate, owner in catalogRows.all():
        findings.append(
            Finding(
                ruleKey="DOCUMENT_EXPIRED",
                objectKey=documentObjectKey(documentId),
                versionKey=documentVersionKey(version),
                owner=owner,
                evidence={
                    "documentId": documentId,
                    "status": status,
                    "effectiveDate": effectiveDate.isoformat() if effectiveDate else None,
                },
            )
        )

    # 解析失败：每个版本取**最近一次**解析运行的状态。
    latestRunIds = dict(
        (
            await session.execute(
                select(
                    DocumentParseRun.version_id,
                    func.max(DocumentParseRun.id),
                ).group_by(DocumentParseRun.version_id)
            )
        ).all()
    )
    if latestRunIds:
        runRows = await session.execute(
            select(
                DocumentParseRun.id,
                DocumentParseRun.version_id,
                DocumentParseRun.quality_status,
                DocumentParseRun.error_code,
            ).where(DocumentParseRun.id.in_(tuple(latestRunIds.values())))
        )
        catalogOfVersion = dict(
            (
                await session.execute(
                    select(DocumentVersion.id, DocumentVersion.catalog_id)
                )
            ).all()
        )
        # ⚠️ **三列不能直接喂 ``dict()``** —— 行是 3 元组 ⇒
        # ``dictionary update sequence element #0 has length 3`` ⇒ 整类检查报错。
        # 这里显式建 ``id → (document_id, owner)`` 映射。
        catalogMeta = {
            row[0]: (row[1], row[2])
            for row in (
                await session.execute(
                    select(
                        DocumentCatalog.id,
                        DocumentCatalog.document_id,
                        DocumentCatalog.owner,
                    )
                )
            ).all()
        }
        for runId, versionId, qualityStatus, errorCode in runRows.all():
            if qualityStatus != "FAILED":
                continue
            catalogId = catalogOfVersion.get(versionId)
            if catalogId is None:
                continue
            documentId, owner = catalogMeta.get(catalogId, (None, None))
            if documentId is None:
                continue
            findings.append(
                Finding(
                    ruleKey="DOCUMENT_PARSE_FAILED",
                    objectKey=documentObjectKey(documentId),
                    versionKey=f"run:{runId}",
                    owner=owner,
                    evidence={
                        "documentId": documentId,
                        "errorCode": errorCode,
                    },
                )
            )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 五、向量版本错位
# ---------------------------------------------------------------------------


async def _checkVectorVersion(session: AsyncSession) -> tuple[Finding, ...]:
    """向量批次与当前嵌入模型不一致（换版未重建）。"""
    activeModel = await session.scalar(
        select(EmbeddingProvider.model_name).where(EmbeddingProvider.is_active.is_(True))
    )
    if not activeModel:
        # 没有生效的嵌入模型 ⇒ 本类**前提不具备** ⇒ NOT_RUN（不得记零）。
        raise _NotRunnable("no active embedding provider")
    rows = await session.execute(
        select(
            DocumentIndexRun.id,
            DocumentIndexRun.version_id,
            DocumentIndexRun.embedding_model,
            DocumentIndexRun.model_id,
            DocumentIndexRun.state,
        ).where(DocumentIndexRun.state.in_(("VERIFIED", "WRITTEN", "WRITING")))
    )
    documentOfVersion = dict(
        (
            await session.execute(
                select(DocumentVersion.id, DocumentVersion.catalog_id)
            )
        ).all()
    )
    # ⚠️ **三列不能直接喂 ``dict()``**（同 ``_checkDocumentStale``）。
    catalogMeta = {
        row[0]: (row[1], row[2])
        for row in (
            await session.execute(
                select(
                    DocumentCatalog.id,
                    DocumentCatalog.document_id,
                    DocumentCatalog.version,
                )
            )
        ).all()
    }
    findings: list[Finding] = []
    for runId, versionId, embeddingModel, modelId, state in rows.all():
        effectiveModel = embeddingModel or modelId
        if not effectiveModel or effectiveModel == activeModel:
            continue
        catalogId = documentOfVersion.get(versionId)
        if catalogId is None:
            continue
        documentId, catalogVersion = catalogMeta.get(catalogId, (None, None))
        if documentId is None:
            continue
        findings.append(
            Finding(
                ruleKey="VECTOR_MODEL_STALE",
                objectKey=documentObjectKey(documentId),
                versionKey=documentVersionKey(catalogVersion),
                evidence={
                    "documentId": documentId,
                    "runModel": effectiveModel,
                    "activeModel": activeModel,
                    "state": state,
                },
            )
        )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 六、指标依赖失效
# ---------------------------------------------------------------------------


async def _checkMetricDependency(session: AsyncSession) -> tuple[Finding, ...]:
    """指标依赖的本体类已失效（墓碑 / 缺失）。"""
    liveClassIds = set(
        (
            await session.execute(
                select(OntologyClass.id).where(OntologyClass.valid_to.is_(None))
            )
        )
        .scalars()
        .all()
    )
    allClassIds = set(
        (await session.execute(select(OntologyClass.id))).scalars().all()
    )
    rows = await session.execute(
        select(
            OntologyMetric.id,
            OntologyMetric.metric_name,
            OntologyMetric.status,
            OntologyMetric.owner,
            OntologyMetric.updated_time,
            OntologyMetricSource.class_id,
        )
        .outerjoin(
            OntologyMetricSource, OntologyMetricSource.metric_id == OntologyMetric.id
        )
        .where(OntologyMetric.status == "PUBLISHED")
    )
    findings: list[Finding] = []
    seen: set[tuple[int, int]] = set()
    classNames = dict(
        (
            await session.execute(
                select(OntologyClass.id, OntologyClass.class_name)
            )
        ).all()
    )
    for metricId, metricName, status, owner, updatedTime, classId in rows.all():
        if classId is None or classId in liveClassIds:
            continue
        if (metricId, classId) in seen:
            continue
        seen.add((metricId, classId))
        findings.append(
            Finding(
                ruleKey="METRIC_SOURCE_MISSING",
                objectKey=metricObjectKey(metricName),
                versionKey=metricVersionKey(status, updatedTime),
                owner=owner,
                evidence={
                    "metricName": metricName,
                    "missingClassId": classId,
                    "missingClassName": classNames.get(classId),
                    "classTombstoned": classId in allClassIds,
                },
            )
        )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 七、回答证据缺失
# ---------------------------------------------------------------------------


async def _checkAnswerEvidence(session: AsyncSession) -> tuple[Finding, ...]:
    """回答（Wiki 结论）缺证据绑定。

    ⚠️ 对象是**回答**（``answer:<pageId>#<claimId>``），证据侧只查**绑定
    数量**（**不取** ``claim_text`` / evidence 正文）。
    """
    claimEvidenceCounts = dict(
        (
            await session.execute(
                select(ClaimEvidence.claim_id, func.count(ClaimEvidence.id)).group_by(
                    ClaimEvidence.claim_id
                )
            )
        ).all()
    )
    rows = await session.execute(
        select(
            KnowledgeClaim.id,
            KnowledgeClaim.page_id,
            KnowledgeClaim.status,
            KnowledgeClaim.authority_department,
        )
    )
    findings: list[Finding] = []
    for claimId, pageId, status, department in rows.all():
        if status == "REJECTED":
            continue
        if int(claimEvidenceCounts.get(claimId, 0)):
            continue
        answerId = f"{pageId}#{claimId}"
        findings.append(
            Finding(
                ruleKey="ANSWER_EVIDENCE_MISSING",
                objectKey=answerObjectKey(answerId),
                versionKey=answerVersionKey(answerId),
                owner=department,
                evidence={
                    "pageId": pageId,
                    "claimId": claimId,
                    "evidenceCount": 0,
                },
            )
        )
    return tuple(findings)


# ---------------------------------------------------------------------------
# 类别 → 检查函数（扫描器按此表驱动）
# ---------------------------------------------------------------------------

#: 类别 → 检查实现（**清单驱动**：不在此表的类别不会被执行）。
CATEGORY_CHECKS: dict[str, Callable[[AsyncSession], Awaitable[tuple[Finding, ...]]]] = {
    CATEGORY_DATA_QUALITY: _checkDataQuality,
    CATEGORY_ASSET_OWNER: _checkAssetOwner,
    CATEGORY_ONTOLOGY_ISOLATION: _checkOntologyIsolation,
    CATEGORY_DOCUMENT_STALE: _checkDocumentStale,
    CATEGORY_VECTOR_VERSION: _checkVectorVersion,
    CATEGORY_METRIC_DEPENDENCY: _checkMetricDependency,
    CATEGORY_ANSWER_EVIDENCE: _checkAnswerEvidence,
}


async def runCategoryCheck(
    session: AsyncSession, category: str
) -> CategoryResult:
    """跑**一类**检查，返回该类结果（异常不外泄 ⇒ 记 ``ERROR``）。"""
    checker = CATEGORY_CHECKS.get(category)
    if checker is None:
        return CategoryResult(
            category=category,
            state=CHECK_STATE_NOT_RUN,
            detail="no checker registered",
        )
    try:
        findings = await checker(session)
    except _NotRunnable as exc:
        return CategoryResult(
            category=category,
            state=CHECK_STATE_NOT_RUN,
            detail=str(exc),
        )
    except Exception as exc:  # noqa: BLE001 -- 单类失败不得拖垮整批
        logger.warning("gov quality check failed: category=%s error=%s", category, exc)
        return CategoryResult(
            category=category,
            state=CHECK_STATE_ERROR,
            detail=type(exc).__name__,
        )
    return CategoryResult(
        category=category,
        state=CHECK_STATE_FINDINGS if findings else CHECK_STATE_OK,
        findings=findings,
    )


__all__ = [
    "CATEGORY_CHECKS",
    "CategoryResult",
    "Finding",
    "answerVersionKey",
    "classVersionKey",
    "documentVersionKey",
    "metricVersionKey",
    "runCategoryCheck",
]
