"""图片对象通用管线（批 4b）：提取 → 去重/预算/OCR/存储 → 产块 → 落表。"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass

from app.infrastructure.object_storage import putSourceObject  # noqa: F401 —— T4 落盘/测试 monkeypatch 用
from app.services.document_parser import TextBlock  # noqa: F401 —— T4 产块/测试 monkeypatch 用
from app.services.parse_engine_client import (  # noqa: F401 —— T4 OCR/测试 monkeypatch 用
    EngineUnavailableError,
    OcrImageError,
    ocrImage,
)

logger = logging.getLogger(__name__)

IMAGE_SOURCE_PPTX = "pptx"
IMAGE_SOURCE_PDF_PAGE = "pdf_page"
IMAGE_SOURCE_IMAGE_DOC = "image_doc"
_PNG_MIME = "image/png"
_JPEG_MIME = "image/jpeg"


@dataclass(frozen=True)
class ImageObject:
    pageNumber: int
    objectOrdinal: int
    bbox: list[float] | None
    imageBytes: bytes
    mime: str
    sourceKind: str


def extractPptxImages(content: bytes) -> list[ImageObject]:
    """PPTX 图片 shape → ImageObject（按 shape 顺序；备注由 _parsePptx 产文本块）。"""
    import io

    from pptx import Presentation

    prs = Presentation(io.BytesIO(content))
    objects: list[ImageObject] = []
    for slideIndex, slide in enumerate(prs.slides, start=1):
        ordinal = 0
        for shape in slide.shapes:
            if getattr(shape, "shape_type", None) is None:
                continue
            if not hasattr(shape, "image"):
                continue
            ordinal += 1
            blob = shape.image.blob
            ext = (shape.image.ext or "png").lower()
            objects.append(ImageObject(
                pageNumber=slideIndex, objectOrdinal=ordinal, bbox=None,
                imageBytes=blob, mime=f"image/{'jpeg' if ext in ('jpg', 'jpeg') else ext}",
                sourceKind=IMAGE_SOURCE_PPTX,
            ))
    return objects


def _sidecarPageNumber(value: object) -> int:
    """sidecar ``page`` 安全解析；畸形/非正数回落 1（坏元数据不毁文档）。"""
    try:
        page = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 1
    return page if page >= 1 else 1


def _imageMimeFor(mimeType: str, filename: str) -> str:
    """独立图片 mime：精确类型优先；否则按扩展名派生（JPEG 后缀不能标成 PNG）。"""
    if mimeType in (_PNG_MIME, _JPEG_MIME):
        return mimeType
    return _JPEG_MIME if filename.lower().endswith((".jpg", ".jpeg")) else _PNG_MIME


def collectImages(
    *, content: bytes, mimeType: str, filename: str,
    sidecarImages: list[dict],
) -> list[ImageObject]:
    """三来源汇总：PDF 用 sidecar images；PPTX 走 python-pptx；独立图片整图。"""
    if mimeType == "application/pdf" or filename.lower().endswith(".pdf"):
        objects: list[ImageObject] = []
        for ordinal, item in enumerate(sidecarImages or [], start=1):
            if not isinstance(item, dict):
                logger.warning("sidecar image 条目非 dict，跳过 ordinal=%s", ordinal)
                continue
            try:
                raw = base64.b64decode(item.get("image_b64") or "", validate=True)
            except Exception:  # noqa: BLE001 —— 坏条目跳过，不毁文档
                logger.warning("sidecar image b64 非法，跳过 page=%s", item.get("page"))
                continue
            if not raw:
                continue
            objects.append(ImageObject(
                pageNumber=_sidecarPageNumber(item.get("page")),
                objectOrdinal=ordinal, bbox=item.get("bbox"),
                imageBytes=raw, mime=_PNG_MIME,
                sourceKind=IMAGE_SOURCE_PDF_PAGE,
            ))
        return objects
    if mimeType == "application/vnd.openxmlformats-officedocument.presentationml.presentation" \
            or filename.lower().endswith(".pptx"):
        return extractPptxImages(content)
    if mimeType in (_PNG_MIME, _JPEG_MIME) or filename.lower().endswith((".png", ".jpg", ".jpeg")):
        return [ImageObject(
            pageNumber=1, objectOrdinal=1, bbox=None, imageBytes=content,
            mime=_imageMimeFor(mimeType, filename),
            sourceKind=IMAGE_SOURCE_IMAGE_DOC,
        )]
    return []
