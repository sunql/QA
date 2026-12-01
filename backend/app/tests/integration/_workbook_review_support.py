"""复核 API 集成测试的造数/HTTP 辅助（真实 PG 表结构，ORM 直插）。

从 ``test_workbook_review_api.py`` 抽出，保持测试文件 <800 行治理线。
"""

from __future__ import annotations

import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_PATH = "/api/v1/documents"
_BUCKET = "qa-knowledge-sources"
_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)

ADMIN = {"X-User-Id": "wb-review-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "wb-review-viewer", "X-User-Roles": "viewer"}

_TEMPLATE_SEEDS = (
    ("stamping", "冲压", ["作业顺序", "图片说明", "控制重点"]),
    ("injection", "注塑", ["操作步骤", "制品常见缺陷"]),
    (
        "assembly_packaging",
        "装配包装",
        ["工步内容", "工序特性规范", "控制方法", "反应计划"],
    ),
)


# ---------------------------------------------------------------------------
# 造数辅助
# ---------------------------------------------------------------------------


async def _seedCatalog(
    db: AsyncSession, *, securityLevel: str = "L1"
):
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="workinstruction.xlsx",
        document_type="SOP",
        version="v1.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.xlsx",
        mime_type=_DOCX_MIME,
        file_size=4096,
    )
    db.add(catalog)
    await db.flush()
    return catalog


async def _seedVersion(db: AsyncSession, catalog, *, status: str = "PUBLISHED"):
    from app.domain.document_pipeline_models import DocumentVersion

    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.xlsx",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
        mime_type=_DOCX_MIME,
        file_size=4096,
        created_by="seed-user",
        status=status,
    )
    db.add(version)
    await db.flush()
    catalog.published_version_id = version.id
    await db.commit()
    return version


async def _seedRun(db: AsyncSession, version, *, qualityStatus: str = "READY"):
    from app.domain.document_pipeline_models import DocumentParseRun

    run = DocumentParseRun(
        version_id=version.id,
        run_no=1,
        parser_name="xlsx-grid",
        parser_config_hash=uuid.uuid4().hex,
        schema_version=1,
        block_count=0,
        page_count=1,
        quality_status=qualityStatus,
    )
    db.add(run)
    await db.flush()
    await db.commit()
    return run


async def _seedTemplates(db: AsyncSession) -> None:
    from app.domain.document_pipeline_models import WorkbookTemplate

    existingKeys = set(
        (
            await db.execute(
                select(WorkbookTemplate.template_key)
            )
        ).scalars().all()
    )
    for key, name, phrases in _TEMPLATE_SEEDS:
        if key in existingKeys:
            continue
        db.add(
            WorkbookTemplate(
                template_key=key,
                template_name=name,
                locate_phrases=phrases,
                column_map={"version": 1},
                step_band_rule={"version": 1},
                figure_pattern=None,
                enabled=True,
            )
        )
    await db.commit()


async def _seedTableBlock(
    db: AsyncSession,
    run,
    *,
    sheet: str,
    header: list[str],
    rows: list[list[str]],
    merged: list[tuple[str, str]] | None = None,
    topRow: int = 1,
    blockNo: int = 1,
):
    from app.domain.document_pipeline_models import DocumentBlock

    width = max([len(header)] + [len(row) for row in rows], default=1)
    lastRow = topRow + len(rows)
    block = DocumentBlock(
        parse_run_id=run.id,
        block_no=blockNo,
        block_id=f"b_{blockNo:04d}",
        block_type="table",
        text="",
        original_text="",
        locator={
            "sheet": sheet,
            "cellRange": f"A{topRow}:{chr(64 + width)}{lastRow}",
            "rowStart": topRow,
            "rowEnd": lastRow,
            "visible": True,
        },
        table_data={
            "header": header,
            "rows": rows,
            "mergedRegions": [
                {"range": rangeText, "topLeftValue": value}
                for rangeText, value in (merged or [])
            ],
            "truncated": False,
            "rowsExpanded": True,
        },
    )
    db.add(block)
    await db.flush()
    await db.commit()
    return block


async def _seedEvidence(
    db: AsyncSession,
    version,
    run,
    *,
    sheet: str = "AA版",
    cellRange: str = "A2",
    objectId: str = "1",
    extractedText: str | None = "图1",
    sourceType: str = "native_xlsx",
    confirmationStatus: str = "AUTO",
):
    from app.domain.document_pipeline_models import GraphicEvidence

    evidence = GraphicEvidence(
        version_id=version.id,
        parse_run_id=run.id,
        sheet_name=sheet,
        cell_range=cellRange,
        object_id=objectId,
        anchor_type="one_cell",
        source_type=sourceType,
        extracted_text=extractedText,
        media_key=f"media/{uuid.uuid4().hex}",
        media_sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
        media_size=1024,
        confirmation_status=confirmationStatus,
    )
    db.add(evidence)
    await db.flush()
    await db.commit()
    return evidence


async def _seedRelation(
    db: AsyncSession,
    version,
    run,
    *,
    stepBlockId: int,
    evidenceId: int,
    figureNo: str = "图1",
    role: str = "step_photo",
    matchBasis: str = "figure_no",
    reviewStatus: str = "CANDIDATE",
):
    from app.domain.document_pipeline_models import GraphicRelation

    relation = GraphicRelation(
        version_id=version.id,
        parse_run_id=run.id,
        step_block_id=stepBlockId,
        evidence_id=evidenceId,
        figure_no=figureNo,
        role=role,
        match_basis=matchBasis,
        review_status=reviewStatus,
    )
    db.add(relation)
    await db.flush()
    await db.commit()
    return relation


async def _seedIssue(
    db: AsyncSession,
    version,
    run,
    *,
    issueCode: str = "IMAGE_MISMATCH",
    detail: dict | None = None,
    reviewStatus: str = "OPEN",
    blockId: int | None = None,
):
    from app.domain.document_pipeline_models import WorkbookIssue

    issue = WorkbookIssue(
        version_id=version.id,
        parse_run_id=run.id,
        block_id=blockId,
        issue_code=issueCode,
        detail=detail or {"marker": uuid.uuid4().hex},
        review_status=reviewStatus,
    )
    db.add(issue)
    await db.flush()
    await db.commit()
    return issue


async def _scenario(
    db: AsyncSession, *, securityLevel: str = "L1"
):
    """目录 + PUBLISHED 版本 + READY run + 三版式模板。"""
    catalog = await _seedCatalog(db, securityLevel=securityLevel)
    version = await _seedVersion(db, catalog)
    run = await _seedRun(db, version)
    await _seedTemplates(db)
    return catalog, version, run


def _stampingGrid(db: AsyncSession, run, *, blockNo: int = 1):
    return _seedTableBlock(
        db,
        run,
        sheet="OP20",
        header=["作业顺序", "", "图片说明", "", "控制重点"],
        rows=[
            ["1、将上工序零件放于模具型腔内", "", "冲压前", "", "对准定位销"],
            ["2、按下启动开关冲压零件", "", "冲压后", "", "禁止扔抛零件"],
        ],
        merged=[
            ("A1:B1", "作业顺序"),
            ("C1:D1", "图片说明"),
        ],
        blockNo=blockNo,
    )


def _injectionGrid(db: AsyncSession, run, *, blockNo: int = 1):
    return _seedTableBlock(
        db,
        run,
        sheet="AA版",
        header=["操作步骤", "", "", "制品常见缺陷"],
        rows=[
            ["图1：产品图。", "", "", ""],
            ["图2：机械手将产品取出。", "", "", ""],
            ["图5：将产品放到电子秤上称取重量，每箱抽取30PCS", "", "", ""],
        ],
        merged=[
            ("A1:B1", "操作步骤"),
            ("D1:E1", "制品常见缺陷"),
            ("A2:B2", "图1：产品图。"),
            ("A3:B3", "图2：机械手将产品取出。"),
            ("A4:B4", "图5：将产品放到电子秤上称取重量，每箱抽取30PCS"),
        ],
        blockNo=blockNo,
    )


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


async def _getBundle(client: AsyncClient, catalogId: int, *, headers=None):
    return await client.get(
        f"{_PATH}/{catalogId}/workbook/review",
        headers=headers or ADMIN,
    )


async def _decide(
    client: AsyncClient,
    catalogId: int,
    relationId: int,
    body: dict,
    *,
    headers=None,
):
    return await client.post(
        f"{_PATH}/{catalogId}/workbook/review/relations/{relationId}/decision",
        json=body,
        headers=headers or ADMIN,
    )


async def _resolve(
    client: AsyncClient, catalogId: int, issueId: int, *, headers=None
):
    return await client.post(
        f"{_PATH}/{catalogId}/workbook/review/issues/{issueId}/resolve",
        headers=headers or ADMIN,
    )


async def _reassign(
    client: AsyncClient, catalogId: int, body: dict, *, headers=None
):
    return await client.post(
        f"{_PATH}/{catalogId}/workbook/reassign-template",
        json=body,
        headers=headers or ADMIN,
    )


def _fetch(db: AsyncSession, model, rowId: int):
    return db.execute(
        select(model)
        .where(model.id == rowId)
        .execution_options(populate_existing=True)
    )
