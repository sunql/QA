"""图片对象通用管线（批 4b）：提取 → 去重/预算/OCR/存储 → 产块 → 落表。"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field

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

#: 独立图片文档「有图无文」时的可行动错误（同步 422 / Worker ValueError）。
IMAGE_DOC_NO_TEXT_MESSAGE = (
    "图片文档未提取到文本：请配置 OCR 引擎（PARSE_ENGINE_URL）后重试"
)


class ImageDocWithoutTextError(ValueError):
    """独立图片文档有图无文（通常未配置 OCR 引擎）。

    继承 ``ValueError``：Worker 侧沿用既有失败语义（job 失败 + 可行动
    message）；同步侧显式转 ``RagError``（422）。
    """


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


#: 单文档 OCR 调用上限：超出的图片只落证据行，不产 OCR 块。
MAX_OCR_IMAGES_PER_DOC = 50
#: 最小边像素；低于此尺寸视为图标/装饰，不送 OCR。
MIN_IMAGE_EDGE_PX = 64
_OCR_PREFIX = "[OCR] "
_MEDIA_PREFIX = "media"
_MIME_EXT = {"image/png": "png", "image/jpeg": "jpg"}


@dataclass(frozen=True)
class ImagePlacement:
    """一张图片放置的待落库快照（一次 processImages 产出一行）。"""

    pageNumber: int
    objectOrdinal: int
    sourceKind: str
    bbox: list[float] | None
    mediaKey: str | None
    mediaSha256: str
    mediaSize: int
    mediaMime: str
    ocrText: str | None
    ocrStatus: str
    ocrSkipReason: str | None


@dataclass(frozen=True)
class ImageProcessingResult:
    """processImages 产物：待落盘文本块 + 待落表放置行。"""

    blocks: list = field(default_factory=list)       # TextBlock
    placements: list = field(default_factory=list)   # ImagePlacement


@dataclass
class _OcrState:
    """单次 processImages 内的去重/预算/熔断状态（局部，不外泄）。"""

    engineConfigured: bool
    engineDown: bool = False
    ocrCalls: int = 0
    #: sha → (attempted, text)。attempted=True 保证「exactly once」：
    #: text None = 失败（重复放置直接 FAILED，不再调用）；"" = 成功但无文本。
    bySha: dict[str, tuple[bool, str | None]] = field(default_factory=dict)


def _sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _edgeSize(data: bytes) -> tuple[int, int] | None:
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.size
    except Exception as exc:  # noqa: BLE001 —— 坏图无法测尺寸，调用方仍尝试 OCR
        logger.warning("图片尺寸解析失败（将仍尝试 OCR）：%r", exc)
        return None


def _storeMedia(data: bytes, mime: str, sha: str) -> str | None:
    ext = _MIME_EXT.get(mime, "bin")
    key = f"{_MEDIA_PREFIX}/{sha}.{ext}"
    try:
        putSourceObject(key, data, mime)
        return key
    except Exception as exc:  # noqa: BLE001 —— 存储失败不毁证据
        logger.warning("图片对象存储失败（sha=%s）：%r", sha, exc)
        return None


def _cachedOcr(state: _OcrState, sha: str) -> tuple[str, str | None, str | None] | None:
    """已尝试过的 sha 直接复用结论（成功/空文本/失败），保证 exactly once。"""
    cached = state.bySha.get(sha)
    if cached is None:
        return None
    text = cached[1]
    if text is None:
        return "FAILED", "ocr_failed", None
    return "DONE", None, text


async def _resolveOcr(
    obj: ImageObject, sha: str, dims: tuple[int, int] | None,
    settings, state: _OcrState,
) -> tuple[str, str | None, str | None]:
    """单图 OCR 决策：返回 (status, skipReason, text)。

    顺序：尺寸 → sha 缓存 → 熔断 → 预算 → 调用。缓存先于熔断，
    保证「先成功、后连接失败」时同 sha 重复放置仍能拿到既有结论。

    失败语义分层：``OcrImageError``（单图 4xx/坏 payload）仅该图 FAILED
    并继续；基类连接级失败才置 ``engineDown`` 熔断剩余。
    """
    if not state.engineConfigured:
        return "SKIPPED", "no_engine", None
    if dims is not None and min(dims) < MIN_IMAGE_EDGE_PX:
        return "SKIPPED", "too_small", None
    cached = _cachedOcr(state, sha)
    if cached is not None:
        return cached
    if state.engineDown:
        return "SKIPPED", "engine_unavailable", None
    if state.ocrCalls >= MAX_OCR_IMAGES_PER_DOC:
        return "SKIPPED", "budget", None
    state.ocrCalls += 1
    try:
        text = await ocrImage(
            obj.imageBytes, url=settings.parseEngineUrl,
            timeoutS=settings.parsePageTimeoutS,
        )
        state.bySha[sha] = (True, text)
        return "DONE", None, text
    except OcrImageError as exc:
        # 必须排在 EngineUnavailableError 之前：OcrImageError 是它的子类。
        state.bySha[sha] = (True, None)
        logger.warning("图片 OCR 失败（sha=%s）：%r", sha, exc)
        return "FAILED", "ocr_failed", None
    except EngineUnavailableError as exc:
        state.engineDown = True
        logger.warning("图片 OCR 引擎不可达，熔断剩余图片：%r", exc)
        return "SKIPPED", "engine_unavailable", None
    except Exception as exc:  # noqa: BLE001 —— OCR 失败不毁文档
        state.bySha[sha] = (True, None)
        logger.warning("图片 OCR 异常（sha=%s）：%r", sha, exc)
        return "FAILED", "ocr_failed", None


def _imageBlock(obj: ImageObject, text: str, sha: str) -> TextBlock:
    return TextBlock(
        text=_OCR_PREFIX + text,
        page_number=obj.pageNumber,
        section_name=None,
        paragraph_no=None,
        block_type="image",
        bbox=tuple(obj.bbox) if obj.bbox else None,
        locator={
            "imageSourceKind": obj.sourceKind,
            "imageOrdinal": obj.objectOrdinal,
            "imageSha256": sha,
        },
    )


def _dedupePlacements(images: list[ImageObject]) -> list[ImageObject]:
    """按 (pageNumber, objectOrdinal) 去重：重复放置只保留第一份。

    提前丢弃可避免落表时撞 ``uq_document_image_placement`` 整批回滚。
    """
    seen: set[tuple[int, int]] = set()
    unique: list[ImageObject] = []
    for obj in images:
        key = (obj.pageNumber, obj.objectOrdinal)
        if key in seen:
            logger.warning(
                "重复图片放置已忽略（page=%s, ordinal=%s）",
                obj.pageNumber, obj.objectOrdinal,
            )
            continue
        seen.add(key)
        unique.append(obj)
    return unique


async def processImages(*, images: list[ImageObject], settings) -> ImageProcessingResult:
    """去重 OCR + 预算 + 存储 + 产块；不落表（落表在 persistImageObjects）。"""
    blocks: list = []
    placements: list[ImagePlacement] = []
    state = _OcrState(engineConfigured=bool(getattr(settings, "parseEngineUrl", "")))

    for obj in _dedupePlacements(images):
        sha = _sha256(obj.imageBytes)
        dims = _edgeSize(obj.imageBytes)
        mediaKey = _storeMedia(obj.imageBytes, obj.mime, sha)
        status, reason, text = await _resolveOcr(obj, sha, dims, settings, state)

        if status == "DONE" and text:
            blocks.append(_imageBlock(obj, text, sha))
        placements.append(ImagePlacement(
            pageNumber=obj.pageNumber, objectOrdinal=obj.objectOrdinal,
            sourceKind=obj.sourceKind, bbox=obj.bbox, mediaKey=mediaKey,
            mediaSha256=sha, mediaSize=len(obj.imageBytes), mediaMime=obj.mime,
            ocrText=text if status == "DONE" else None,
            ocrStatus=status, ocrSkipReason=reason,
        ))
    return ImageProcessingResult(blocks=blocks, placements=placements)


def imageDocWithoutExtractedText(images: list, blocks: list) -> bool:
    """存在 ``image_doc`` 图片对象但零文本块 ⇒ 需要可行动错误。

    仅独立图片文档触发：含文字的 PPT/PDF 即使图片 OCR SKIPPED 也照常成功
    （它们的图片来源不是 ``image_doc``，且文字块非空）。
    """
    if blocks:
        return False
    return any(
        getattr(image, "sourceKind", None) == IMAGE_SOURCE_IMAGE_DOC
        for image in images
    )


async def collectAndProcessImages(
    *, content: bytes, mimeType: str, filename: str,
    sidecarImages: list[dict], blocks: list, settings,
    documentId: str | None = None,
) -> tuple[list, list, list]:
    """文档级图片管线：collect + process + 块合并；失败只 warning，不阻塞。

    返回 ``(imageObjects, mergedBlocks, placements)``。调用方须在空块检查
    **之前**调用（纯图片文档 parse 返回 ``[]`` ⇒ 图片块是唯一内容）。
    「有图无文」的判定留给调用方（``imageDocWithoutExtractedText``），因为
    同步路径映射 RagError(422)、Worker 映射 ValueError。
    媒体写入是内容寻址（同 sha ⇒ 同 key）：随后即使报错也无需回滚、无膨胀。
    """
    imageObjects: list = []
    imagePlacements: list = []
    mergedBlocks = list(blocks)
    try:
        imageObjects = collectImages(
            content=content, mimeType=mimeType, filename=filename,
            sidecarImages=sidecarImages,
        )
        imageResult = await processImages(images=imageObjects, settings=settings)
        mergedBlocks = [*mergedBlocks, *imageResult.blocks]
        imagePlacements = imageResult.placements
    except Exception:  # noqa: BLE001 —— 图片链路失败不阻塞主流程
        logger.warning(
            "图片对象管线失败（文档继续）：documentId=%s filename=%s",
            documentId, filename, exc_info=True,
        )
    return imageObjects, mergedBlocks, imagePlacements


async def runImagePipelineForDocument(
    *, content: bytes, mimeType: str, filename: str,
    sidecarImages: list[dict], blocks: list, settings,
    documentId: str | None = None,
) -> tuple[list, list]:
    """Worker / 同步路径共用的文档级接缝：并入图片块，返回 ``(blocks, placements)``。

    管线自身失败只 warning（不阻塞有文字文档）；但**独立图片文档有图无文**
    ⇒ 抛 :class:`ImageDocWithoutTextError`（ValueError 子类）。这是对「图片
    链路失败不阻塞 job」的明确偏离：配置缺失重试也不会好，必须显式暴露。
    """

    imageObjects, mergedBlocks, placements = await collectAndProcessImages(
        content=content, mimeType=mimeType, filename=filename,
        sidecarImages=sidecarImages, blocks=blocks,
        settings=settings, documentId=documentId,
    )
    if imageDocWithoutExtractedText(imageObjects, mergedBlocks):
        raise ImageDocWithoutTextError(IMAGE_DOC_NO_TEXT_MESSAGE)
    return mergedBlocks, placements


async def persistImageObjects(session_factory, *, parseRunId: int,
                              versionId: int, placements: list[ImagePlacement]) -> int:
    """落表；按 (page, imageOrdinal) 从块 locator 回填 block_id。"""
    from sqlalchemy import select

    from app.domain.document_image_models import DocumentImageObject
    from app.domain.document_pipeline_models import DocumentBlock

    if not placements:
        return 0
    async with session_factory() as session:
        rows = (await session.execute(
            select(DocumentBlock.block_id, DocumentBlock.locator).where(
                DocumentBlock.parse_run_id == parseRunId,
                DocumentBlock.block_type == "image",
            )
        )).all()
        blockByPlacement = {}
        for blockId, locator in rows:
            if not isinstance(locator, dict):
                continue
            key = (locator.get("page"), locator.get("imageOrdinal"))
            blockByPlacement[key] = blockId
        for item in placements:
            session.add(DocumentImageObject(
                version_id=versionId, parse_run_id=parseRunId,
                block_id=blockByPlacement.get((item.pageNumber, item.objectOrdinal)),
                page_number=item.pageNumber, object_ordinal=item.objectOrdinal,
                source_kind=item.sourceKind, bbox=item.bbox,
                media_key=item.mediaKey, media_sha256=item.mediaSha256,
                media_size=item.mediaSize, media_mime=item.mediaMime,
                ocr_text=item.ocrText, ocr_status=item.ocrStatus,
                ocr_skip_reason=item.ocrSkipReason,
            ))
        await session.commit()
        return len(placements)
