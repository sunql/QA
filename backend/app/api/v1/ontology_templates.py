"""ONT-09 行业模板与批量导入导出 API（预检 / 导出 / 草稿确认）。

- GET  /ontology/templates                       内置模板目录（采购/供应商/物料）
- GET  /ontology/templates/{templateCode}        取模板（format=json|xlsx）
- GET  /ontology/export                          导出当前生效版（format=json|xlsx，脱敏+权限收窄）
- POST /ontology/import/preview                  JSON 模板只读预检（零写入）
- POST /ontology/import/preview-xlsx             Excel 模板只读预检（零写入）
- POST /ontology/import/apply                    JSON 模板批量确认（admin，仅生成草稿）
- POST /ontology/import/apply-xlsx               Excel 模板批量确认（admin，仅生成草稿）

全部路由继承 router 级 ``Depends(getCurrentUser)``（登录态）；``apply*`` 额外 admin。
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, File, Form, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.exceptions import NotFoundError, ValidationError
from app.schemas.ontology_template import (
    OntologyImportApplyRequest,
    OntologyImportApplyResult,
    OntologyTemplateSummary,
    TemplatePreviewResult,
)
from app.services.ontology_import_service import ontologyImportService
from app.services.ontology_template_catalog import (
    getBuiltinTemplate,
    listBuiltinTemplateSummaries,
)
from app.services.ontology_template_export import OntologyTemplateExporter
from app.services.ontology_template_service import OntologyTemplateService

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
_DIGEST_LENGTH = 64


async def _readUploadLimited(file: UploadFile) -> tuple[bytes, str]:
    """分块读取上传文件（5MB 上限）并返回 (bytes, 纯文件名)。"""
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_READ_CHUNK):
        total += len(chunk)
        if total > _MAX_UPLOAD_BYTES:
            raise ValidationError(_MSG_UPLOAD_TOO_LARGE)
        chunks.append(chunk)
    fileName = (file.filename or "template.xlsx").rsplit("/", 1)[-1]
    return b"".join(chunks), fileName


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
    data, fileName = await _readUploadLimited(file)
    return await _service.previewExcel(db, data, file_name=fileName)


@router.post("/import/apply", response_model=OntologyImportApplyResult)
async def applyOntologyImport(
    response: Response,
    request: OntologyImportApplyRequest,
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> OntologyImportApplyResult:
    """JSON 模板批量确认（admin）：**只生成草稿**（INT-02 统一草稿服务）。

    请求必须带预览响应里的 ``inputDigest`` / ``previewDigest`` / ``baseReleaseId``；
    服务端重新校验模板 / 权限 / 摘要 / 基线 / 预检，重复提交幂等返回同一草稿。
    """
    result = await ontologyImportService.applyJson(
        db, request.template, request=request, actor=user
    )
    response.status_code = 201 if result.created else 200
    return result


@router.post("/import/apply-xlsx", response_model=OntologyImportApplyResult)
async def applyOntologyImportExcel(
    response: Response,
    file: UploadFile = File(...),
    inputDigest: str = Form(..., min_length=_DIGEST_LENGTH, max_length=_DIGEST_LENGTH),
    previewDigest: str = Form(..., min_length=_DIGEST_LENGTH, max_length=_DIGEST_LENGTH),
    baseReleaseId: int | None = Form(default=None),
    draftKey: str | None = Form(default=None, min_length=1, max_length=64),
    user: CurrentUser = Depends(requireAdmin),
    db: AsyncSession = Depends(getDb),
) -> OntologyImportApplyResult:
    """Excel 模板批量确认（admin）：**只生成草稿**（与 JSON 同一路径）。"""
    data, fileName = await _readUploadLimited(file)
    request = OntologyImportApplyRequest(
        template={},
        input_digest=inputDigest,
        preview_digest=previewDigest,
        base_release_id=baseReleaseId,
        draft_key=draftKey,
    )
    result = await ontologyImportService.applyExcel(
        db, data, fileName=fileName, request=request, actor=user
    )
    response.status_code = 201 if result.created else 200
    return result
