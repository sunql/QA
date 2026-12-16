"""模板关联结果落表（批 2b-iii-b Task 4）——Worker 自动关联的持久化边界。

职责拆分（worker 只保留一个调用点，文件规模治理同批 2b-iii-a Task 3）：

1. **parseProfile 取值链**：``upload-async`` 把档位写在
   ``document_upload_intent.response_ref["parseProfile"]``（批 2b-ii，零迁移）。
   Worker 只持有 ``jobId``，故用 ``response_ref->>'jobId'`` 找回 intent
   （两条受理路径——首次上传与换版——的回执都含 ``jobId``）。
2. **编排**：``runWorkbookAssociation`` = 读档位 → 取模板 → 识别 →
   ``associateLayout`` → ``persistAssociation``。关联失败按 spec 语义
   **warning 不阻塞管线**（批 0：低置信/坏样本不毁整次解析）。
3. **落表**：``process_step`` / ``inspection_item`` / ``graphic_relation``
   （CANDIDATE）/ ``workbook_issue``（OPEN）。识别失败/低置信/异常时落一条
   run 级 ``UNKNOWN_TEMPLATE``（``block_id=NULL``，0186）作为可查询信号。

两个 NOT NULL 交接（Task 3 复审）的落地方式：

- ``graphic_relation.step_block_id`` NOT NULL：工序级（``step_index=None``）
  关系带 ``step_block_ref={sheet, row_start: 表头行}``，这里解析到批 2b-ii
  落下的**表头 ``table`` 块**（同 sheet 同 ``rowStart`` 的精确命中）。
- ``inspection_item.process_step_id`` NOT NULL：section 段检验项
  （``parent_step_index=None``）不硬塞给某个工步，而是按 sheet 建一条
  **工序级 ``process_step`` 载体**（``step_block_id=NULL``，ORM 允许）。

幂等语义（人工判断优先于机器重跑）：同 parse_run 重跑时删除旧
``CANDIDATE`` 关系与 ``OPEN`` 问题后重生成；``CONFIRMED``/``REJECTED`` 关系与
``RESOLVED`` 问题**原样保留**，且同键候选项不再重复生成。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain.document_pipeline_models import (
    GRAPHIC_RELATION_CANDIDATE,
    GRAPHIC_RELATION_CONFIRMED,
    GRAPHIC_RELATION_REJECTED,
    WORKBOOK_ISSUE_UNKNOWN_TEMPLATE,
    WORKBOOK_REVIEW_OPEN,
    WORKBOOK_REVIEW_RESOLVED,
    DocumentBlock,
    DocumentParseRun,
    DocumentUploadIntent,
    GraphicEvidence,
    GraphicRelation,
    InspectionItem,
    ProcessStep,
    WorkbookIssue,
    WorkbookTemplate,
)
from app.services.graphic_persistence import _spreadsheetSourceType
from app.services.workbook_association import associateLayout
from app.services.workbook_association_specs import AssociationExtract
from app.services.workbook_config import (
    SOURCE_CONFLICT,
    applyWorkbookConfig,
    resolveTemplateForRun,
)

logger = logging.getLogger(__name__)

#: 解析档位（上传 DTO 的 Literal 值）。
WORK_INSTRUCTION_PROFILE = "WORK_INSTRUCTION"
PARSE_PROFILE_AUTO = "AUTO"
#: 人工指定模板后重跑（复核 API）的状态标记。
REASSIGNED = "REASSIGNED"

_WARN_ASSOCIATION_FAILED = (
    "作业指导书自动关联失败（不阻塞解析）：version={versionId} "
    "run={parseRunId} err={error}"
)

#: 列宽截断（与 ORM String 长度一致，避免超长样本触发 DataError）。
_LIMITS: dict[str, int] = {
    "process_name": 128,
    "process_name_raw": 256,
    "prev_process": 128,
    "prev_process_raw": 256,
    "next_process": 128,
    "next_process_raw": 256,
    "equipment": 256,
    "equipment_raw": 256,
    "material": 512,
    "material_raw": 512,
    "parameter": 512,
    "parameter_raw": 512,
    "control_point": 512,
    "control_point_raw": 512,
    "warning": 512,
    "warning_raw": 512,
    "item_name": 256,
    "characteristic_symbol": 32,
    "method": 256,
    "sample_size": 64,
    "frequency": 64,
    "responsible_role": 64,
    "reaction_plan": 512,
    "record_requirement": 512,
    "figure_no": 32,
    "role": 32,
    "match_basis": 128,
}


def _clip(value: object, field: str) -> str | None:
    """按列宽截断；None/空 ⇒ None（除 NOT NULL 字段由调用方兜底）。"""
    if value is None:
        return None
    text = str(value)
    if not text:
        return text
    return text[: _LIMITS[field]]


def _required(value: object, field: str, fallback: str) -> str:
    clipped = _clip(value, field)
    return clipped or fallback


# ---------------------------------------------------------------------------
# parseProfile 取值链
# ---------------------------------------------------------------------------


async def readParseProfileForJob(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    jobId: int,
    catalogId: int | None = None,
) -> str:
    """凭 jobId（或 catalogId 兜底）找回受理 intent 的 ``parseProfile``。

    两条受理路径的回执都含 ``jobId``：首次 ``upload-async``（回执键 ``id`` =
    catalogId）与换版（回执键 ``catalogId``/``versionId``）。重解析/重索引
    会登记**新 jobId**（无新 intent）⇒ 按 catalogId 复用该文档最近一次受理
    的档位，避免静默退化成 AUTO。都没有 ⇒ ``AUTO``（与上传 DTO 默认一致）。
    """
    async with session_factory() as session:
        receipt = (
            await session.execute(
                select(DocumentUploadIntent.response_ref)
                .where(
                    DocumentUploadIntent.response_ref.isnot(None),
                    DocumentUploadIntent.response_ref["jobId"].astext
                    == str(jobId),
                )
                .order_by(DocumentUploadIntent.id.desc())
                .limit(1)
            )
        ).scalars().first()
        if not isinstance(receipt, Mapping) and catalogId is not None:
            receipt = (
                await session.execute(
                    select(DocumentUploadIntent.response_ref)
                    .where(
                        DocumentUploadIntent.response_ref.isnot(None),
                        or_(
                            DocumentUploadIntent.response_ref["catalogId"].astext
                            == str(catalogId),
                            DocumentUploadIntent.response_ref["id"].astext
                            == str(catalogId),
                        ),
                    )
                    .order_by(DocumentUploadIntent.id.desc())
                    .limit(1)
                )
            ).scalars().first()
    if not isinstance(receipt, Mapping):
        return PARSE_PROFILE_AUTO
    return str(receipt.get("parseProfile") or PARSE_PROFILE_AUTO)


def isWorkInstructionSpreadsheet(
    profile: str, mimeType: str | None, filename: str
) -> bool:
    """档位 = WORK_INSTRUCTION 且文件是 xlsx/xls（与绘图提取同一判定）。"""
    return profile == WORK_INSTRUCTION_PROFILE and (
        _spreadsheetSourceType(mimeType, filename) is not None
    )


# ---------------------------------------------------------------------------
# 编排：识别 → 关联 → 落表
# ---------------------------------------------------------------------------


async def runWorkbookAssociation(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
    jobId: int | None = None,
    mimeType: str | None = None,
    filename: str | None = None,
    templateKey: str | None = None,
    catalogId: int | None = None,
) -> dict[str, Any] | None:
    """Worker 自动关联入口（警告非 fatal）。

    - 自动路径（``templateKey=None``）：读 ``jobId`` 对应 intent 的 parseProfile；
      非 ``WORK_INSTRUCTION`` 或非 xlsx/xls ⇒ 直接返回 ``None``（AUTO 行为不变）。
    - 人工指定（``templateKey`` 非空，复核 API 重跑）：跳过档位/格式门，按给定
      模板重跑（清旧 CANDIDATE 重生成，CONFIRMED 不动）。
    """
    try:
        if templateKey is None:
            if jobId is None:
                return None
            profile = await readParseProfileForJob(
                session_factory, jobId=jobId, catalogId=catalogId
            )
            if not isWorkInstructionSpreadsheet(
                profile, mimeType, filename or ""
            ):
                return None
        return await _associateAndPersist(
            session_factory,
            versionId=versionId,
            parseRunId=parseRunId,
            templateKey=templateKey,
        )
    except Exception as error:  # noqa: BLE001 —— spec：关联失败不阻塞管线
        logger.warning(
            _WARN_ASSOCIATION_FAILED.format(
                versionId=versionId, parseRunId=parseRunId, error=error
            ),
            exc_info=True,
        )
        # 失败也要留可查询信号（Task 5 复核页据此区分 AUTO / 失败 / UNKNOWN）。
        try:
            async with session_factory() as session:
                await _insertUnknownTemplate(
                    session,
                    versionId=versionId,
                    parseRunId=parseRunId,
                    detail={
                        "status": "FAILED",
                        "error": f"{type(error).__name__}: {error}",
                    },
                )
                await session.commit()
        except Exception as markerError:  # noqa: BLE001 —— 原异常优先
            logger.warning(
                "作业指导书失败标记写入失败（run=%s）：%s",
                parseRunId,
                markerError,
                exc_info=True,
            )
        return None


async def _associateAndPersist(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
    templateKey: str | None,
) -> dict[str, Any]:
    """单事务：加载输入 → 纯函数关联 → 幂等落表。

    输入与写入共用同一会话：避免 ORM 实例在会话关闭（rollback）后过期
    （仓内已知坑），也保证「清旧 + 写新」原子。
    """
    async with session_factory() as session:
        blocks = list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id == parseRunId)
                    .order_by(DocumentBlock.block_no)
                )
            ).scalars()
        )
        evidence = list(
            (
                await session.execute(
                    select(GraphicEvidence)
                    .where(GraphicEvidence.parse_run_id == parseRunId)
                    .order_by(GraphicEvidence.id)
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

        if not blocks:
            logger.warning(
                "作业指导书关联跳过：parse_run=%s 无块行", parseRunId
            )
            return {"status": "NO_BLOCKS", "steps": 0, "inspections": 0,
                    "relations": 0, "issues": 0}

        run = await session.get(DocumentParseRun, parseRunId)
        resolution = await resolveTemplateForRun(
            session,
            run=run,
            versionId=versionId,
            blocks=blocks,
            templates=templates,
            explicitKey=templateKey,
        )
        if resolution.status == "TEMPLATE_NOT_FOUND":
            return {"status": "TEMPLATE_NOT_FOUND", "templateKey": templateKey}
        if resolution.status == SOURCE_CONFLICT or resolution.template is None:
            if resolution.config is not None and run is not None:
                applyWorkbookConfig(run, resolution.config)
            await _insertUnknownTemplate(
                session,
                versionId=versionId,
                parseRunId=parseRunId,
                detail=resolution.conflictDetail
                or {
                    "status": resolution.status,
                    "score": resolution.score,
                    "candidates": [
                        {"templateKey": key, "score": score}
                        for key, score in resolution.candidates
                    ],
                },
            )
            await session.commit()
            return {
                "status": resolution.status,
                "score": resolution.score,
                "candidates": resolution.candidates,
                "steps": 0,
                "inspections": 0,
                "relations": 0,
                "issues": 1,
            }
        selected = resolution.template
        status = resolution.status
        if resolution.config is not None and run is not None:
            applyWorkbookConfig(run, resolution.config)

        extract = associateLayout(blocks, selected, graphics=evidence)
        counts = await persistAssociation(
            session,
            versionId=versionId,
            parseRunId=parseRunId,
            extract=extract,
            blocks=blocks,
            evidence=evidence,
        )
        await session.commit()
        logger.info(
            "作业指导书关联落表（run=%s template=%s）：%s",
            parseRunId,
            extract.template_key,
            counts,
        )
        return {
            "status": status,
            "templateKey": extract.template_key,
            **counts,
        }


# ---------------------------------------------------------------------------
# 落表（幂等）
# ---------------------------------------------------------------------------


async def persistAssociation(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    extract: AssociationExtract,
    blocks: Sequence[DocumentBlock],
    evidence: Sequence[GraphicEvidence],
) -> dict[str, int]:
    """把关联提取结果落成四类行（调用方负责 ``commit``）。

    删除/插入在同一事务内：旧 ``CANDIDATE``/``OPEN`` 清掉重生成；
    ``CONFIRMED``/``REJECTED`` 关系与 ``RESOLVED`` 问题保留，并按
    ``(evidence_id, step_block_id, figure_no)`` 去重，不再重复生成候选。

    Returns:
        各类**新增行数**（``steps`` 含工序级载体）。
    """
    keptRelations = list(
        (
            await session.execute(
                select(GraphicRelation).where(
                    GraphicRelation.parse_run_id == parseRunId,
                    GraphicRelation.review_status.in_(
                        (GRAPHIC_RELATION_CONFIRMED, GRAPHIC_RELATION_REJECTED)
                    ),
                )
            )
        ).scalars()
    )
    keptIssues = list(
        (
            await session.execute(
                select(WorkbookIssue).where(
                    WorkbookIssue.parse_run_id == parseRunId,
                    WorkbookIssue.review_status == WORKBOOK_REVIEW_RESOLVED,
                )
            )
        ).scalars()
    )

    # 删除序：inspection_item → process_step（RESTRICT FK），再机器候选/开放问题。
    await session.execute(
        delete(InspectionItem).where(InspectionItem.parse_run_id == parseRunId)
    )
    await session.execute(
        delete(ProcessStep).where(ProcessStep.parse_run_id == parseRunId)
    )
    await session.execute(
        delete(GraphicRelation).where(
            GraphicRelation.parse_run_id == parseRunId,
            GraphicRelation.review_status == GRAPHIC_RELATION_CANDIDATE,
        )
    )
    await session.execute(
        delete(WorkbookIssue).where(
            WorkbookIssue.parse_run_id == parseRunId,
            WorkbookIssue.review_status == WORKBOOK_REVIEW_OPEN,
        )
    )

    blockRefs = _BlockRefIndex(blocks)
    stepRows = _addProcessSteps(
        session, versionId=versionId, parseRunId=parseRunId,
        steps=extract.steps, blockRefs=blockRefs,
    )
    carriers = _addProcessCarriers(
        session, versionId=versionId, parseRunId=parseRunId,
        extract=extract,
    )
    await session.flush()
    stepIds = [row.id for row in stepRows]
    carrierIds = {sheet: row.id for sheet, row in carriers.items()}

    inspectionCount = _addInspections(
        session,
        versionId=versionId,
        parseRunId=parseRunId,
        inspections=extract.inspections,
        stepIds=stepIds,
        carrierIds=carrierIds,
    )
    relationCount = _addRelations(
        session,
        versionId=versionId,
        parseRunId=parseRunId,
        relations=extract.relations,
        evidence=evidence,
        blockRefs=blockRefs,
        keptRelations=keptRelations,
    )
    issueCount = _addIssues(
        session,
        versionId=versionId,
        parseRunId=parseRunId,
        issues=extract.issues,
        blockRefs=blockRefs,
        keptIssues=keptIssues,
    )
    return {
        "steps": len(stepRows) + len(carriers),
        "inspections": inspectionCount,
        "relations": relationCount,
        "issues": issueCount,
    }


async def _insertUnknownTemplate(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    detail: Mapping,
) -> None:
    """run 级 ``UNKNOWN_TEMPLATE`` 标记（幂等：同 run 重跑不累积）。

    先删旧 OPEN 标记再插一条 ⇒ 重跑/异常重试不会堆出多条相同问题。
    """
    await session.execute(
        delete(WorkbookIssue).where(
            WorkbookIssue.parse_run_id == parseRunId,
            WorkbookIssue.issue_code == WORKBOOK_ISSUE_UNKNOWN_TEMPLATE,
            WorkbookIssue.review_status == WORKBOOK_REVIEW_OPEN,
        )
    )
    session.add(
        WorkbookIssue(
            version_id=versionId,
            parse_run_id=parseRunId,
            block_id=None,
            issue_code=WORKBOOK_ISSUE_UNKNOWN_TEMPLATE,
            detail=dict(detail),
            review_status=WORKBOOK_REVIEW_OPEN,
        )
    )


def _addProcessSteps(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    steps: Sequence[Mapping],
    blockRefs: _BlockRefIndex,
) -> list[ProcessStep]:
    rows: list[ProcessStep] = []
    for step in steps:
        row = ProcessStep(
            version_id=versionId,
            parse_run_id=parseRunId,
            step_block_id=blockRefs.resolve(step.get("source")),
            process_name=_required(step.get("process_name"), "process_name", "UNKNOWN"),
            process_name_raw=_clip(step.get("process_name_raw"), "process_name_raw"),
            prev_process=_clip(step.get("prev_process"), "prev_process"),
            prev_process_raw=_clip(step.get("prev_process_raw"), "prev_process_raw"),
            next_process=_clip(step.get("next_process"), "next_process"),
            next_process_raw=_clip(step.get("next_process_raw"), "next_process_raw"),
            step_text=step.get("step_text") or None,
            step_text_normalized=step.get("step_text_normalized") or None,
            equipment=_clip(step.get("equipment"), "equipment"),
            equipment_raw=_clip(step.get("equipment_raw"), "equipment_raw"),
            material=_clip(step.get("material"), "material"),
            material_raw=_clip(step.get("material_raw"), "material_raw"),
            parameter=_clip(step.get("parameter"), "parameter"),
            parameter_raw=_clip(step.get("parameter_raw"), "parameter_raw"),
            control_point=_clip(step.get("control_point"), "control_point"),
            control_point_raw=_clip(step.get("control_point_raw"), "control_point_raw"),
            warning=_clip(step.get("warning"), "warning"),
            warning_raw=_clip(step.get("warning_raw"), "warning_raw"),
        )
        session.add(row)
        rows.append(row)
    return rows


def _addProcessCarriers(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    extract: AssociationExtract,
) -> dict[str, ProcessStep]:
    """section 段检验项的父行：按 sheet 建工序级 ``process_step``（块可为 NULL）。"""
    sheets: set[str] = set()
    for inspection in extract.inspections:
        if inspection.get("parent_step_index") is not None:
            continue
        sheet = (inspection.get("source") or {}).get("sheet")
        # 缺 sheet / 非字符串 ⇒ 不能把 str(None) 的 "None" 当载体名。
        if isinstance(sheet, str) and sheet:
            sheets.add(sheet)
    carriers: dict[str, ProcessStep] = {}
    for sheet in sorted(sheets):
        processName = next(
            (
                step.get("process_name")
                for step in extract.steps
                if (step.get("source") or {}).get("sheet") == sheet
            ),
            sheet,
        )
        row = ProcessStep(
            version_id=versionId,
            parse_run_id=parseRunId,
            step_block_id=None,
            process_name=_required(processName, "process_name", sheet),
            process_name_raw=_clip(processName, "process_name_raw"),
        )
        session.add(row)
        carriers[sheet] = row
    return carriers


def _addInspections(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    inspections: Sequence[Mapping],
    stepIds: Sequence[int],
    carrierIds: Mapping[str, int],
) -> int:
    count = 0
    for inspection in inspections:
        source = inspection.get("source") or {}
        parentIndex = inspection.get("parent_step_index")
        if parentIndex is not None and 0 <= int(parentIndex) < len(stepIds):
            parentId = stepIds[int(parentIndex)]
        else:
            sheet = str(source.get("sheet") or "")
            parentId = carrierIds.get(sheet)
            if parentId is None:
                # 理论上不会发生（_addProcessCarriers 已覆盖所有无父项所在 sheet）；
                # 保底：交给调用方发现的缺失，不伪造 FK。
                logger.warning(
                    "检验项缺父工步且无工序级载体（sheet=%s run=%s），跳过",
                    sheet,
                    parseRunId,
                )
                continue
        session.add(
            InspectionItem(
                version_id=versionId,
                parse_run_id=parseRunId,
                process_step_id=parentId,
                item_name=_required(inspection.get("item_name"), "item_name", "UNKNOWN"),
                characteristic_symbol=_clip(
                    inspection.get("characteristic_symbol"), "characteristic_symbol"
                ),
                method=_clip(inspection.get("method"), "method"),
                sample_size=_clip(inspection.get("sample_size"), "sample_size"),
                frequency=_clip(inspection.get("frequency"), "frequency"),
                responsible_role=_clip(
                    inspection.get("responsible_role"), "responsible_role"
                ),
                reaction_plan=_clip(
                    inspection.get("reaction_plan"), "reaction_plan"
                ),
                record_requirement=_clip(
                    inspection.get("record_requirement"), "record_requirement"
                ),
            )
        )
        count += 1
    return count


def _addRelations(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    relations: Sequence[Mapping],
    evidence: Sequence[GraphicEvidence],
    blockRefs: _BlockRefIndex,
    keptRelations: Sequence[GraphicRelation],
) -> int:
    existingKeys = {
        (row.evidence_id, row.step_block_id, row.figure_no)
        for row in keptRelations
    }
    count = 0
    for relation in relations:
        index = relation.get("graphic_index")
        if not isinstance(index, int) or not 0 <= index < len(evidence):
            logger.warning(
                "图文关系引用无效 graphic_index=%r（run=%s），跳过",
                index,
                parseRunId,
            )
            continue
        stepBlockId = blockRefs.resolve(relation.get("step_block_ref"))
        if stepBlockId is None:
            logger.warning(
                "图文关系无法解析 step_block_ref=%r（run=%s），跳过",
                relation.get("step_block_ref"),
                parseRunId,
            )
            continue
        evidenceId = evidence[index].id
        figureNo = _clip(relation.get("figure_no"), "figure_no")
        key = (evidenceId, stepBlockId, figureNo)
        if key in existingKeys:
            continue
        session.add(
            GraphicRelation(
                version_id=versionId,
                parse_run_id=parseRunId,
                step_block_id=stepBlockId,
                figure_no=figureNo,
                evidence_id=evidenceId,
                role=_clip(relation.get("role"), "role"),
                match_basis=_clip(relation.get("match_basis"), "match_basis"),
                review_status=GRAPHIC_RELATION_CANDIDATE,
            )
        )
        existingKeys.add(key)
        count += 1
    return count


def _addIssues(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    issues: Sequence[Mapping],
    blockRefs: _BlockRefIndex,
    keptIssues: Sequence[WorkbookIssue],
) -> int:
    resolvedKeys = {_issueKey(row.issue_code, row.detail) for row in keptIssues}
    count = 0
    for issue in issues:
        code = str(issue.get("issue_code") or "")
        detail = issue.get("detail")
        key = _issueKey(code, detail)
        if key in resolvedKeys:
            continue
        session.add(
            WorkbookIssue(
                version_id=versionId,
                parse_run_id=parseRunId,
                block_id=blockRefs.resolve(issue.get("block_ref")),
                issue_code=code,
                detail=detail if isinstance(detail, Mapping) else None,
                review_status=WORKBOOK_REVIEW_OPEN,
            )
        )
        resolvedKeys.add(key)
        count += 1
    return count


def _issueKey(code: str, detail: object) -> tuple[str, str]:
    canonical = json.dumps(detail, sort_keys=True, ensure_ascii=False, default=str)
    return (code, canonical)


# ---------------------------------------------------------------------------
# 块引用解析
# ---------------------------------------------------------------------------


class _BlockRefIndex:
    """``{sheet, row_start}`` 引用 → ``document_block.id``（批 2b-ii 块形状）。"""

    def __init__(self, blocks: Sequence[DocumentBlock]) -> None:
        self._blocks = list(blocks)
        self._exact: dict[tuple[str, int], int] = {}
        self._ranges: list[tuple[str, int, int, int]] = []
        for block in self._blocks:
            locator = block.locator or {}
            sheet = locator.get("sheet")
            rowStart = locator.get("rowStart")
            if not sheet or rowStart is None:
                continue
            try:
                start = int(rowStart)
            except (TypeError, ValueError):
                continue
            end = int(locator.get("rowEnd") or start)
            self._exact.setdefault((str(sheet), start), block.id)
            self._ranges.append((str(sheet), start, end, block.id))

    def resolve(self, ref: object) -> int | None:
        if not isinstance(ref, Mapping):
            return None
        sheet = ref.get("sheet")
        rowStart = ref.get("row_start")
        if not sheet or rowStart is None:
            return None
        try:
            row = int(rowStart)
        except (TypeError, ValueError):
            return None
        exact = self._exact.get((str(sheet), row))
        if exact is not None:
            return exact
        for rangeSheet, start, end, blockId in self._ranges:
            if rangeSheet == str(sheet) and start <= row <= end:
                return blockId
        return None
