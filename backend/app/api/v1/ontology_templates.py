"""ONT-09 行业模板与批量导入导出 API（只读预检 + 导出；草稿写入待 INT-02）。

- GET  /ontology/templates                       内置模板目录（采购/供应商/物料）
- GET  /ontology/templates/{templateCode}        取模板（format=json|xlsx）
- GET  /ontology/export                          导出当前生效版（format=json|xlsx，脱敏+权限收窄）
- POST /ontology/import/preview                  JSON 模板只读预检（零写入）
- POST /ontology/import/preview-xlsx             Excel 模板只读预检（零写入）
- POST /ontology/import/apply                    批量确认（admin）；当前返回 409 待 INT-02 联调

全部路由继承 router 级 ``Depends(getCurrentUser)``（登录态）；``apply`` 额外 admin。
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, File, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.exceptions import ConflictError, NotFoundError, ValidationError
from app.schemas.ontology_template import (
    OntologyTemplateSummary,
    TemplatePreviewResult,
)
from app.services.ontology_template_catalog import (
    getBuiltinTemplate,
    listBuiltinTemplateSummaries,
)
from app.services.ontology_template_export import OntologyTemplateExporter
from app.services.ontology_template_service import (
    DRAFT_WRITE_BLOCKER,
    DRAFT_WRITE_CODE,
    DRAFT_WRITE_MESSAGE,
    OntologyTemplateService,
)

router = APIRouter(
    prefix="/ontology",
    tags=["ontology-templates"],
    dependencies=[Depends(getCurrentUser)],
)

_service = OntologyTemplateService()
_exporter = OntologyTemplateExporter()

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_READ_CHUNK = 64 * 1024
_MSG_TEMPLATE_NOT_FOUND = "模板不存在：{code}"
_MSG_UPLOAD_TOO_LARGE = "模板 Excel 超过大小限制（5MB）"


@router.get("/templates", response_model=list[OntologyTemplateSummary])
async def listOntologyTemplates() -> list[OntologyTemplateSummary]:
    """列出内置行业模板（采购 / 供应商 / 物料）及其版本与规模。"""
    return listBuiltinTemplateSummaries()


@router.get("/templates/{templateCode}")
async def getOntologyTemplate(
    templateCode: str,
    format: Literal["json", "xlsx"] = "json",
) -> Response:
    """下载内置模板（版本化 JSON 或 Excel）。"""
    template = getBuiltinTemplate(templateCode)
    if template is None:
        raise NotFoundError(_MSG_TEMPLATE_NOT_FOUND.format(code=templateCode))
    if format == "xlsx":
        return Response(
            content=_exporter.exportWorkbook(template),
            media_type=_XLSX_MEDIA_TYPE,
            headers={
                "Content-Disposition":
                    f'attachment; filename="ontology_template_{templateCode}.xlsx"'
            },
        )
    return JSONResponse(content=template.model_dump(by_alias=True))


@router.get("/export")
async def exportOntologyTemplate(
    format: Literal["json", "xlsx"] = "json",
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
) -> Response:
    """导出当前生效版本体（脱敏；非 admin 仅导出本部门 owner 资源及其依赖）。"""
    template = await _exporter.exportTemplate(db, user)
    if format == "xlsx":
        return Response(
            content=_exporter.exportWorkbook(template),
            media_type=_XLSX_MEDIA_TYPE,
            headers={
                "Content-Disposition": 'attachment; filename="ontology_export.xlsx"'
            },
        )
    return JSONResponse(content=template.model_dump(by_alias=True))


@router.post("/import/preview", response_model=TemplatePreviewResult)
async def previewOntologyImport(
    payload: Any = Body(...),
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
) -> TemplatePreviewResult:
    """JSON 模板只读预检：新增/修改/冲突/无变化 + 行列/path 问题，零写入。"""
    return await _service.previewJson(db, payload)


@router.post("/import/preview-xlsx", response_model=TemplatePreviewResult)
async def previewOntologyImportExcel(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(getCurrentUser),
    db: AsyncSession = Depends(getDb),
) -> TemplatePreviewResult:
    """Excel 模板只读预检（分块读取 + 5MB 上限），零写入。"""
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_READ_CHUNK):
        total += len(chunk)
        if total > _MAX_UPLOAD_BYTES:
            raise ValidationError(_MSG_UPLOAD_TOO_LARGE)
        chunks.append(chunk)
    fileName = (file.filename or "template.xlsx").rsplit("/", 1)[-1]
    return await _service.previewExcel(db, b"".join(chunks), file_name=fileName)


@router.post("/import/apply")
async def applyOntologyImport(
    payload: Any = Body(default=None),
    user: CurrentUser = Depends(requireAdmin),
) -> None:
    """批量确认（仅生成草稿）：当前依赖 INT-02 草稿写入与统一校验，拒绝并报告待验。"""
    raise ConflictError(
        DRAFT_WRITE_MESSAGE,
        details={
            "code": DRAFT_WRITE_CODE,
            "blocker": DRAFT_WRITE_BLOCKER,
            "target": "draft",
            "writesPerformed": 0,
        },
    )
