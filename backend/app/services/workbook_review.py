"""作业指导书复核 API 服务层（批 2b-iii-b Task 5）。

职责：把 Task 4 落下的 ``CANDIDATE`` 关系 / ``OPEN`` 问题做成可操作的复核面：

- ``listReviewBundle``：一次取齐版式（**重识别**，template_key 未持久化）、
  问题、图文关系、绘图证据；
- ``decideRelation``：关系决策状态机（CAS + 确认链同事务同步
  ``graphic_evidence.confirmation_status``）；
- ``resolveIssue``：人工核对后关闭问题代码；
- ``reassignTemplate``：未知/错判版式人工指定后按新模板重跑
  ``associateLayout`` + ``persistAssociation``（清旧 CANDIDATE/OPEN，
  CONFIRMED/RESOLVED 原样保留）。

定位口径（``/documents/{id}`` 只带目录 id）：取**当前发布版本**
（``published_version_id``；指针为空回退最新版本），再取该版本最新
``READY`` 解析 run。复核对象永远是「当前生效文档」的解析产物。

CAS 版本号：``graphic_relation`` 没有 ``revision`` 列（0183 未建），本服务
用 ``updated_time`` 的微秒时间戳作为乐观令牌。GET bundle 每条关系返回
``revision``；决策携带同一个值，过期即 409（与批 2a 块复核语义一致：
先读版本号再比对再写，行锁防并发静默丢写）。

边界：**CANDIDATE 关系不参与 2b-iii-c 的 Milvus 片段生成（仅 CONFIRMED 进入）**。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    GRAPHIC_EVIDENCE_CONFIRMED,
    GRAPHIC_EVIDENCE_REJECTED,
    GRAPHIC_RELATION_CANDIDATE,
    GRAPHIC_RELATION_CONFIRMED,
    GRAPHIC_RELATION_REJECTED,
    PARSE_STATUS_READY,
    WORKBOOK_REVIEW_RESOLVED,
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
    GraphicEvidence,
    GraphicRelation,
    WorkbookIssue,
    WorkbookTemplate,
)
from app.domain.models import DocumentCatalog
from app.services.workbook_association import associateLayout, identifyTemplate
from app.services.workbook_association_specs import templateSpecFromRow
from app.services.workbook_config import (
    SOURCE_REASSIGNED,
    applyWorkbookConfig,
    buildWorkbookConfig,
    readWorkbookConfig,
)
from app.services.workbook_persistence import persistAssociation

logger = logging.getLogger(__name__)

_MSG_NO_VERSION = "文档暂无可用版本"
_MSG_NOT_PARSED = "作业指导书尚未解析完成"
_MSG_RELATION_NOT_FOUND = "图文关系不存在"
_MSG_ISSUE_NOT_FOUND = "问题代码不存在"
_MSG_RELATION_CAS_CONFLICT = "图文关系已被他人复核，请刷新后重试"
_MSG_RELATION_DECIDED = "图文关系已复核，不能改判"
_MSG_TEMPLATE_NOT_FOUND = "未知模板：{templateKey}"
_MSG_TEMPLATE_REQUIRED = "templateKey 不能为空"

_ACTION_CONFIRM = "CONFIRM"
_ACTION_REJECT = "REJECT"
_TARGET_STATUS = {
    _ACTION_CONFIRM: GRAPHIC_RELATION_CONFIRMED,
    _ACTION_REJECT: GRAPHIC_RELATION_REJECTED,
}

#: ``updated_time``（timestamptz，微秒精度）→ 乐观版本号。
_REVISION_SCALE = 1_000_000


@dataclass(frozen=True)
class ReviewTarget:
    """复核定位结果：目录 → 版本 → 解析 run。"""

    catalog: DocumentCatalog
    version: DocumentVersion
    run: DocumentParseRun


def _revisionOf(value: datetime | None) -> int:
    return 0 if value is None else int(value.timestamp() * _REVISION_SCALE)


# ---------------------------------------------------------------------------
# 定位：目录 → 当前发布版本 → 最新 READY run
# ---------------------------------------------------------------------------


async def resolveReviewTarget(
    session: AsyncSession, catalog: DocumentCatalog
) -> ReviewTarget:
    version = None
    if catalog.published_version_id is not None:
        version = await session.get(DocumentVersion, catalog.published_version_id)
        if version is not None and version.catalog_id != catalog.id:
            version = None
    if version is None:
        version = (
            (
                await session.execute(
                    select(DocumentVersion)
                    .where(DocumentVersion.catalog_id == catalog.id)
                    .order_by(DocumentVersion.version_no.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_MSG_NO_VERSION
        )

    run = (
        (
            await session.execute(
                select(DocumentParseRun)
                .where(
                    DocumentParseRun.version_id == version.id,
                    DocumentParseRun.quality_status == PARSE_STATUS_READY,
                )
                .order_by(DocumentParseRun.run_no.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_MSG_NOT_PARSED
        )
    return ReviewTarget(catalog=catalog, version=version, run=run)


# ---------------------------------------------------------------------------
# 响应序列化（camelCase）
# ---------------------------------------------------------------------------


def _relationToDict(row: GraphicRelation) -> dict:
    return {
        "id": row.id,
        "versionId": row.version_id,
        "parseRunId": row.parse_run_id,
        "stepBlockId": row.step_block_id,
        "figureNo": row.figure_no,
        "evidenceId": row.evidence_id,
        "role": row.role,
        "matchBasis": row.match_basis,
        "reviewStatus": row.review_status,
        "revision": _revisionOf(row.updated_time),
        "updatedAt": row.updated_time.isoformat() if row.updated_time else None,
    }


def _evidenceToDict(row: GraphicEvidence) -> dict:
    return {
        "id": row.id,
        "versionId": row.version_id,
        "parseRunId": row.parse_run_id,
        "sheetName": row.sheet_name,
        "cellRange": row.cell_range,
        "objectId": row.object_id,
        "anchorType": row.anchor_type,
        "pageCoords": row.page_coords,
        "objectRole": row.object_role,
        "extractedText": row.extracted_text,
        "mediaKey": row.media_key,
        "previewKey": row.preview_key,
        "sourceType": row.source_type,
        "confirmationStatus": row.confirmation_status,
        "mediaSha256": row.media_sha256,
        "mediaSize": row.media_size,
    }


def _issueToDict(row: WorkbookIssue) -> dict:
    return {
        "id": row.id,
        "versionId": row.version_id,
        "parseRunId": row.parse_run_id,
        "blockId": row.block_id,
        "issueCode": row.issue_code,
        "detail": row.detail,
        "reviewStatus": row.review_status,
        "updatedAt": row.updated_time.isoformat() if row.updated_time else None,
    }


def _templateInfo(identification, templates: list[WorkbookTemplate]) -> tuple:
    """识别结果 → ``template`` 对象 / 候选列表（名称从模板行补全）。"""
    nameByKey = {
        spec.template_key: spec.template_name
        for spec in (templateSpecFromRow(row) for row in templates)
    }
    candidates = [
        {
            "templateKey": key,
            "templateName": nameByKey.get(key, key),
            "score": score,
        }
        for key, score in identification.candidates
    ]
    template = None
    if identification.template is not None:
        spec = templateSpecFromRow(identification.template)
        template = {
            "templateKey": spec.template_key,
            "templateName": spec.template_name,
            "score": identification.score,
            "status": identification.status,
            "candidates": candidates,
        }
    return template, candidates


# ---------------------------------------------------------------------------
# GET bundle
# ---------------------------------------------------------------------------


async def listReviewBundle(
    session: AsyncSession, catalog: DocumentCatalog
) -> dict:
    target = await resolveReviewTarget(session, catalog)

    blocks = list(
        (
            await session.execute(
                select(DocumentBlock)
                .where(DocumentBlock.parse_run_id == target.run.id)
                .order_by(DocumentBlock.block_no)
            )
        ).scalars()
    )
    templates = list(
        (
            await session.execute(
                select(WorkbookTemplate).order_by(WorkbookTemplate.id)
            )
        ).scalars()
    )
    identification = identifyTemplate(blocks, templates)
    template, candidates = _templateInfo(identification, templates)
    templateStatus = identification.status
    persistedConfig = readWorkbookConfig(target.run)
    configuredKey = (
        persistedConfig.get("templateKey") if persistedConfig else None
    )
    if configuredKey:
        configuredRow = next(
            (row for row in templates if row.template_key == configuredKey),
            None,
        )
        if configuredRow is not None:
            spec = templateSpecFromRow(configuredRow)
            configuredStatus = str(
                persistedConfig.get("source") or SOURCE_REASSIGNED
            )
            template = {
                "templateKey": spec.template_key,
                "templateName": spec.template_name,
                "score": 1.0,
                "status": configuredStatus,
                "configVersion": persistedConfig.get("configVersion"),
                "candidates": candidates,
            }
            templateStatus = configuredStatus

    relations = list(
        (
            await session.execute(
                select(GraphicRelation)
                .where(GraphicRelation.parse_run_id == target.run.id)
                .order_by(GraphicRelation.id)
            )
        ).scalars()
    )
    evidence = list(
        (
            await session.execute(
                select(GraphicEvidence)
                .where(GraphicEvidence.parse_run_id == target.run.id)
                .order_by(GraphicEvidence.id)
            )
        ).scalars()
    )
    issues = list(
        (
            await session.execute(
                select(WorkbookIssue)
                .where(WorkbookIssue.parse_run_id == target.run.id)
                .order_by(WorkbookIssue.id)
            )
        ).scalars()
    )

    return {
        "template": template,
        "templateStatus": templateStatus,
        "templateCandidates": candidates,
        "issues": [_issueToDict(row) for row in issues],
        "relations": [_relationToDict(row) for row in relations],
        "evidence": [_evidenceToDict(row) for row in evidence],
    }


# ---------------------------------------------------------------------------
# 关系决策（CAS + 确认链）
# ---------------------------------------------------------------------------


async def _lockRelation(
    session: AsyncSession,
    target: ReviewTarget,
    relationId: int,
) -> GraphicRelation:
    relation = (
        (
            await session.execute(
                select(GraphicRelation)
                .where(GraphicRelation.id == relationId)
                .with_for_update(of=GraphicRelation)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .first()
    )
    if (
        relation is None
        or relation.parse_run_id != target.run.id
        or relation.version_id != target.version.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_MSG_RELATION_NOT_FOUND,
        )
    return relation


async def _deriveEvidenceStatus(
    session: AsyncSession, relation: GraphicRelation, targetStatus: str
) -> str:
    """由证据下的**关系集合**派生 ``graphic_evidence.confirmation_status``。

    同一证据可被多条关系引用（``graphic_relation`` 去重键为
    ``(evidence_id, step_block_id, figure_no)``，E245「重复图5 多行共存」
    即此形态），故证据状态取关系状态的聚合，而非「最后一次决策」：
    任一兄弟关系 CONFIRMED ⇒ 证据保持 CONFIRMED —— 拒绝另一条关系不得
    把已确认的证据打成 REJECTED（否则复核包会出现「CONFIRMED 关系挂
    REJECTED 证据」的自相矛盾）。

    兄弟关系读取不加行锁：并发决策兄弟关系时按 id 加锁会互相等待成死锁；
    该窄竞态与既有确认链语义一致（同一关系终态不可改判已挡住并发双写）。
    """
    if targetStatus == GRAPHIC_RELATION_CONFIRMED:
        return GRAPHIC_EVIDENCE_CONFIRMED
    confirmedSibling = (
        await session.execute(
            select(GraphicRelation.id)
            .where(
                GraphicRelation.evidence_id == relation.evidence_id,
                GraphicRelation.parse_run_id == relation.parse_run_id,
                GraphicRelation.id != relation.id,
                GraphicRelation.review_status == GRAPHIC_RELATION_CONFIRMED,
            )
            .limit(1)
        )
    ).first()
    if confirmedSibling is not None:
        return GRAPHIC_EVIDENCE_CONFIRMED
    return GRAPHIC_EVIDENCE_REJECTED


async def decideRelation(
    session: AsyncSession,
    catalog: DocumentCatalog,
    relationId: int,
    *,
    action: str,
    expectedRevision: int | None,
) -> dict:
    target = await resolveReviewTarget(session, catalog)
    relation = await _lockRelation(session, target, relationId)

    currentRevision = _revisionOf(relation.updated_time)
    if expectedRevision is not None and expectedRevision != currentRevision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_MSG_RELATION_CAS_CONFLICT,
        )

    targetStatus = _TARGET_STATUS.get(action)
    if targetStatus is None:  # DTO Literal 已拦，保底
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="action 须为 CONFIRM 或 REJECT",
        )

    if (
        relation.review_status != GRAPHIC_RELATION_CANDIDATE
        and relation.review_status != targetStatus
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_MSG_RELATION_DECIDED,
        )

    # 确认链：关系状态与其证据同事务更新（spec §复核确认链）。
    relation.review_status = targetStatus
    evidence = await session.get(GraphicEvidence, relation.evidence_id)
    if evidence is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="关联绘图证据不存在",
        )
    evidence.confirmation_status = await _deriveEvidenceStatus(
        session, relation, targetStatus
    )

    await session.commit()
    return _relationToDict(relation)


# ---------------------------------------------------------------------------
# 问题关闭
# ---------------------------------------------------------------------------


async def resolveIssue(
    session: AsyncSession,
    catalog: DocumentCatalog,
    issueId: int,
) -> dict:
    target = await resolveReviewTarget(session, catalog)
    issue = (
        (
            await session.execute(
                select(WorkbookIssue)
                .where(WorkbookIssue.id == issueId)
                .with_for_update(of=WorkbookIssue)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .first()
    )
    if (
        issue is None
        or issue.parse_run_id != target.run.id
        or issue.version_id != target.version.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=_MSG_ISSUE_NOT_FOUND
        )

    if issue.review_status != WORKBOOK_REVIEW_RESOLVED:
        issue.review_status = WORKBOOK_REVIEW_RESOLVED
        await session.commit()
    return _issueToDict(issue)


# ---------------------------------------------------------------------------
# 模板重选（清旧 CANDIDATE/OPEN，保留人工判断）
# ---------------------------------------------------------------------------


async def reassignTemplate(
    session: AsyncSession,
    catalog: DocumentCatalog,
    *,
    templateKey: str,
) -> dict:
    key = (templateKey or "").strip()
    if not key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_MSG_TEMPLATE_REQUIRED,
        )
    target = await resolveReviewTarget(session, catalog)

    template = (
        (
            await session.execute(
                select(WorkbookTemplate).where(
                    WorkbookTemplate.template_key == key
                )
            )
        )
        .scalars()
        .first()
    )
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_MSG_TEMPLATE_NOT_FOUND.format(templateKey=key),
        )

    blocks = list(
        (
            await session.execute(
                select(DocumentBlock)
                .where(DocumentBlock.parse_run_id == target.run.id)
                .order_by(DocumentBlock.block_no)
            )
        ).scalars()
    )
    evidence = list(
        (
            await session.execute(
                select(GraphicEvidence)
                .where(GraphicEvidence.parse_run_id == target.run.id)
                .order_by(GraphicEvidence.id)
            )
        ).scalars()
    )

    extract = associateLayout(blocks, template, graphics=evidence)
    counts = await persistAssociation(
        session,
        versionId=target.version.id,
        parseRunId=target.run.id,
        extract=extract,
        blocks=blocks,
        evidence=evidence,
    )
    config = buildWorkbookConfig(template, source=SOURCE_REASSIGNED)
    applyWorkbookConfig(target.run, config)
    await session.commit()
    logger.info(
        "复核页模板重选（catalog=%s run=%s template=%s）：%s",
        catalog.id,
        target.run.id,
        key,
        counts,
    )
    return {
        "status": "REASSIGNED",
        "templateKey": extract.template_key,
        "configVersion": config["configVersion"],
        "source": SOURCE_REASSIGNED,
        **counts,
    }
