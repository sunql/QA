"""绘图证据落表 + 媒体 MinIO 持久化（批 2b-iii-a Task 3）。

职责边界：**提取**在 ``drawing_extractor``（纯标准库、无 IO），**落表/存储**在本
模块。Worker 只负责在 PARSE 段把两者串起来（``document_worker._executePipeline``）。

落表语义（Task 2 交接裁决逐条落实）：

1. ``object_id=None``（畸形对象无 ``cNvPr@id``）⇒ 合成**确定性**占位符
   ``{sheet_name}#obj{ordinal}``（该表内同表序号从 1 起）——**不跳过**：跳过
   会丢掉证据；``object_id`` 列 NOT NULL。
2. ``absoluteAnchor`` 的 ``cell_range=""`` 合法（坐标在 ``page_coords.pos/ext``），
   原样落空串，不伪造单元格。
3. ``sheet_index`` 是 0-based 索引语义；落库时在 ``page_coords["page"]`` 写
   **1-based** 页号（与批 2b-i 的 ``page_number`` 同口径：工作表序号，不是打印页）。
4. 媒体按 SHA-256 命名写 MinIO（``media/{sha256}.{ext}``，对象名即
   ``graphic_evidence.media_key``）；同一媒体多处放置 ⇒ 字节**只存一份**，
   多行 evidence 指向同一 key（V0.2 FX11：放置分别记录、媒体可复用）。
5. MinIO 写入失败**不毁整次解析**：证据照落，``media_key=None`` + warning
   （``media_sha256``/``media_size`` 仍保留，便于重试/核对后补 key）。
6. 图片 OCR（批 2b-iii-b Task 4）：``PARSE_ENGINE_URL`` 配置时，每个去重媒体
   调 sidecar ``/ocr-image`` 一次，文本以 ``[OCR]`` 前缀追加进
   ``extracted_text``（供图号/NG 标签匹配）；失败 warning，证据照落。
"""

from __future__ import annotations

import hashlib
import logging
import mimetypes

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, getSettings
from app.domain.document_pipeline_models import (
    GRAPHIC_EVIDENCE_AUTO,
    GraphicEvidence,
)
from app.infrastructure.object_storage import putSourceObject
from app.services.drawing_extractor import (
    DrawingExtraction,
    ExtractedGraphic,
    ExtractedMedia,
    extractDrawings,
)
from app.services.excel_conversion_check import assertConversionComplete
from app.services.parse_engine_client import (
    EngineUnavailableError,
    OcrImageError,
    convertXls,
    ocrImage,
)

logger = logging.getLogger(__name__)

#: 媒体对象名前缀（与源文件 ``sources/`` 内容寻址并存，不混桶内空间）。
MEDIA_KEY_PREFIX = "media"
#: 原始 BIFF8 留存前缀：转换是「派生件」动作，原件必须独立可回溯
#: （红线：内容寻址、不随文档级联删除 —— 与 sources/ 留存同一姿态）。
ORIGINAL_XLS_PREFIX = "media/orig"
_XLS_CONTENT_TYPE = "application/vnd.ms-excel"
_FALLBACK_CONTENT_TYPE = "application/octet-stream"

#: Excel 双格式（批 2b-iii-a）：PARSE 段需同时提取绘图/媒体。
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_XLS_MIME = "application/vnd.ms-excel"

_WARN_MEDIA_STORE_FAILED = (
    "媒体 {sha256} 写入对象存储失败，证据保留但 media_key 为空：{error}"
)
#: OCR 文本前缀：区分「DrawingML 形状文字」与「图片 OCR 文字」。
OCR_TEXT_PREFIX = "[OCR] "
#: 可送 sidecar OCR 的位图扩展名（drawing_extractor 的媒体基本都命中）。
_OCR_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "bmp", "gif", "webp"})
_WARN_OCR_FAILED = (
    "图片 OCR 失败（sha256={sha256}），extracted_text 不含 OCR 文本：{error}"
)


def _objectIdFor(graphic: ExtractedGraphic, ordinal: int) -> str:
    """对象 ID；缺失 ⇒ 合成确定性占位符（不跳过证据）。

    ``ordinal`` 是**同一工作表内**缺失 ID 的对象序号（1-based）⇒ 同一份文件
    重复落表得到同样的占位符（幂等/可追溯）；不同表以 ``sheet_name`` 区分。
    """
    if graphic.object_id:
        return graphic.object_id
    return f"{graphic.sheet_name}#obj{ordinal}"


def _pageCoordsFor(graphic: ExtractedGraphic) -> dict:
    """``page_coords`` + 1-based 页号（不修改提取器产出的 dict）。

    ``sheet_index`` 是 0-based 索引；页号语义按批 2b-i 的 ``page_number``
    （1-based）。原坐标（from/to/pos/ext/editAs/groupId）原样保留。
    """
    return {**graphic.page_coords, "page": graphic.sheet_index + 1}


def _extractedTextFor(
    graphic: ExtractedGraphic, ocrText: str | None = None
) -> str | None:
    """形状文字片段 + 图片 OCR 文本 → 单列文本；都无 ⇒ NULL。

    OCR 文本带 ``[OCR]`` 前缀，避免与 DrawingML ``a:t`` 形状文字混淆
    （spec「source_type 标 ocr 或在 extracted_text 前缀 [OCR]」二选一；
    ``source_type`` 仍需保留 ``native_xlsx``/``converted_xls``，故用前缀）。
    """
    fragments = [fragment for fragment in graphic.text_fragments if fragment]
    text = "\n".join(fragments) if fragments else None
    if ocrText:
        ocrLine = f"{OCR_TEXT_PREFIX}{ocrText}"
        text = f"{text}\n{ocrLine}" if text else ocrLine
    return text


def _mediaObjectName(media: ExtractedMedia) -> str:
    extension = media.suggested_ext or "bin"
    return f"{MEDIA_KEY_PREFIX}/{media.media_sha256}.{extension}"


def _contentTypeFor(extension: str) -> str:
    return (
        mimetypes.guess_type(f"media.{extension}")[0] or _FALLBACK_CONTENT_TYPE
    )


def _storeMedia(media: ExtractedMedia) -> str | None:
    """把一处媒体字节写入对象存储；失败 ⇒ warning + ``None``（不抛给调用方）。"""
    objectName = _mediaObjectName(media)
    try:
        putSourceObject(
            objectName, media.media_bytes, _contentTypeFor(media.suggested_ext)
        )
    except Exception as error:  # noqa: BLE001 —— 存储抖动不毁整次解析（契约）
        logger.warning(
            _WARN_MEDIA_STORE_FAILED.format(
                sha256=media.media_sha256, error=error
            )
        )
        return None
    return objectName


def _storeAllMedia(
    extraction: DrawingExtraction,
) -> dict[str, str | None]:
    """逐条**去重**存储媒体，返回 ``{sha256: objectName|None}``。

    提取器已按 SHA-256 去重 ``extraction.media``；这里仍用字典兜一层
    （防御重复条目），保证同一哈希只调用一次 ``putSourceObject``。
    """
    mediaKeys: dict[str, str | None] = {}
    for media in extraction.media:
        if media.media_sha256 in mediaKeys:
            continue
        mediaKeys[media.media_sha256] = _storeMedia(media)
    return mediaKeys


async def _ocrMediaTexts(
    extraction: DrawingExtraction, settings: Settings
) -> dict[str, str]:
    """逐媒体 OCR（同一 SHA-256 一次），返回 ``{sha256: text}``。

    预算：媒体集合已被 ``extractDrawings`` 的 ``parseMedia*`` 预算截断，
    这里按去重后的媒体逐个调用，每个恰一次。``PARSE_ENGINE_URL`` 未配置 ⇒
    全部跳过（灰度关闭）。单图问题（``OcrImageError``：4xx/413/payload
    error）⇒ 该图 warning 后继续下一媒体；连接级不可达（拒绝/超时/5xx）⇒
    warning 一次即停（熔断，不再逐媒体重试）。
    """
    if not settings.parseEngineUrl:
        return {}

    mediaBySha: dict[str, ExtractedMedia] = {}
    for media in extraction.media:
        mediaBySha.setdefault(media.media_sha256, media)

    texts: dict[str, str] = {}
    for sha256, media in mediaBySha.items():
        if (media.suggested_ext or "").lower() not in _OCR_EXTENSIONS:
            continue
        try:
            text = await ocrImage(
                media.media_bytes,
                url=settings.parseEngineUrl,
                timeoutS=settings.parsePageTimeoutS,
            )
        except OcrImageError as error:
            # 单图问题（4xx/413/payload error）⇒ 只跳过这一张，继续下一媒体。
            logger.warning(
                _WARN_OCR_FAILED.format(sha256=sha256, error=error)
            )
            continue
        except EngineUnavailableError as error:
            # 连接级（拒绝/超时/5xx）⇒ 熔断整批，避免 N 次重试放大故障。
            logger.warning(
                _WARN_OCR_FAILED.format(sha256=sha256, error=error)
            )
            break
        except Exception as error:  # noqa: BLE001 —— OCR 失败不毁证据（契约）
            logger.warning(
                _WARN_OCR_FAILED.format(sha256=sha256, error=error)
            )
            continue
        if text:
            texts[sha256] = text
    return texts


async def persistGraphics(
    session: AsyncSession,
    *,
    versionId: int,
    parseRunId: int,
    extraction: DrawingExtraction,
    sourceType: str,
) -> int:
    """把一次绘图提取结果落成 ``graphic_evidence`` 行，返回证据行数。

    调用方须传入**干净会话**：本函数在末尾 ``commit``（与 Worker 的
    ``_persistParseRun`` 相同的短事务边界）。媒体先写对象存储再落库；
    存储失败的行仍落库（``media_key=None``）。

    Args:
        versionId: ``document_version.id``（RESTRICT FK）
        parseRunId: ``document_parse_run.id``（RESTRICT FK）
        extraction: ``extractDrawings`` 的产物
        sourceType: ``native_xlsx`` / ``converted_xls`` / ``ocr``
    """
    mediaKeys = _storeAllMedia(extraction)
    mediaBySha = {media.media_sha256: media for media in extraction.media}
    ocrTexts = await _ocrMediaTexts(extraction, getSettings())
    objectOrdinals: dict[str, int] = {}

    for graphic in extraction.graphics:
        ordinal = 0
        if not graphic.object_id:
            ordinal = objectOrdinals.get(graphic.sheet_name, 0) + 1
            objectOrdinals[graphic.sheet_name] = ordinal

        media = (
            mediaBySha.get(graphic.media_sha256)
            if graphic.media_sha256
            else None
        )
        session.add(
            GraphicEvidence(
                version_id=versionId,
                parse_run_id=parseRunId,
                sheet_name=graphic.sheet_name,
                # absoluteAnchor 无单元格 ⇒ 空串合法（坐标在 page_coords）
                cell_range=graphic.cell_range,
                object_id=_objectIdFor(graphic, ordinal),
                anchor_type=graphic.anchor_type,
                page_coords=_pageCoordsFor(graphic),
                object_role=graphic.object_role,
                extracted_text=_extractedTextFor(
                    graphic,
                    ocrTexts.get(graphic.media_sha256)
                    if graphic.media_sha256
                    else None,
                ),
                media_key=(
                    mediaKeys.get(graphic.media_sha256)
                    if graphic.media_sha256
                    else None
                ),
                preview_key=None,
                source_type=sourceType,
                confirmation_status=GRAPHIC_EVIDENCE_AUTO,
                media_sha256=graphic.media_sha256,
                media_size=media.media_size if media is not None else None,
            )
        )

    await session.commit()
    return len(extraction.graphics)


def _spreadsheetSourceType(mimeType: str | None, filename: str) -> str | None:
    """Spreadsheet → ``graphic_evidence.source_type``；非 Excel ⇒ ``None``。

    xlsx（OOXML）走 ``native_xlsx``；xls（BIFF8）走 ``converted_xls`` ——
    转换由 worker 管线经 sidecar ``/convert-xls`` 完成（批 2b-iii-b 接线，
    ``_xlsContentForExtraction``），转换件仍走同一提取器。
    后缀兜底：mime 常被上传端报成 octet-stream，扩展名才是稳定信号。
    """
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if mimeType == _XLSX_MIME or extension == "xlsx":
        return "native_xlsx"
    if mimeType == _XLS_MIME or extension == "xls":
        return "converted_xls"
    return None


def _storeOriginalXls(content: bytes) -> str | None:
    """原始 BIFF8 内容寻址落 MinIO（``media/orig/{sha256}.xls``）。

    存储失败 ⇒ warning + ``None``（不阻塞后续转换；与媒体存储同一姿态）。
    """
    sha256 = hashlib.sha256(content).hexdigest()
    objectName = f"{ORIGINAL_XLS_PREFIX}/{sha256}.xls"
    try:
        putSourceObject(objectName, content, _XLS_CONTENT_TYPE)
    except Exception as error:  # noqa: BLE001 —— 存储抖动不毁整次解析（契约）
        logger.warning(
            "原始 XLS 写入对象存储失败（sha256=%s），证据提取继续：%s",
            sha256,
            error,
        )
        return None
    return objectName


async def _xlsContentForExtraction(
    content: bytes, *, filename: str, settings: Settings
) -> bytes:
    """BIFF8 → 供提取的 xlsx 字节（worker 管线 sidecar 转换）。

    顺序红线：**先**留存原件（``_storeOriginalXls``），再尝试转换 ——
    转换失败不得丢原件。

    - ``PARSE_ENGINE_URL`` 未配置（灰度关闭）⇒ warning + 回退原件；
    - sidecar 不可达 / 转换失败（``EngineUnavailableError``）⇒ warning +
      回退原件（legacy 路径：原始 BIFF8 字节不是 zip ⇒ 提取器产出
      0 条绘图 + 自身 non-zip warning，与 2b-iii-a 现状逐字节一致）。
    """
    _storeOriginalXls(content)
    if not settings.parseEngineUrl:
        logger.warning(
            "XLS 绘图提取 (%s)：PARSE_ENGINE_URL 未配置，转换待验（未执行），"
            "回退 legacy 路径",
            filename,
        )
        return content
    try:
        converted = await convertXls(
            content,
            url=settings.parseEngineUrl,
            timeoutS=settings.parseConvertTimeoutS,
        )
    except EngineUnavailableError as error:
        logger.warning(
            "XLS 转换待验（%s）：转换引擎不可用，回退 legacy 路径"
            "（原始 BIFF8 不产生绘图证据）：%s",
            filename,
            error,
        )
        return content
    # 转换不完整（页签/图片丢失）⇒ 抛错阻断本次解析/发布，不把缺失内容当全量。
    assertConversionComplete(content, converted)
    return converted


async def persistSpreadsheetGraphics(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    versionId: int,
    parseRunId: int,
    content: bytes,
    mimeType: str | None,
    filename: str,
) -> None:
    """Excel PARSE 段：提取绘图对象/媒体并落成 ``graphic_evidence``（短事务）。

    提取逻辑在 ``drawing_extractor``、落表/存储逻辑在本模块的
    ``persistGraphics``——本函数只是「提取 → 落表」的编排。Worker 只调用它，
    不承载绘图解析细节。预算读 ``parseMedia*`` 配置；预算超限/坏包均转
    warning（不阻塞解析）。

    .xls（BIFF8）先经 sidecar 转换（见 ``_xlsContentForExtraction``），
    转换件走既有提取路径不变（``source_type=converted_xls``）。
    """
    sourceType = _spreadsheetSourceType(mimeType, filename)
    if sourceType is None:
        return

    settings = getSettings()
    extractContent = content
    if sourceType == "converted_xls":
        extractContent = await _xlsContentForExtraction(
            content, filename=filename, settings=settings
        )
    extraction = extractDrawings(
        extractContent,
        maxObjects=settings.parseMediaMaxObjects,
        maxTotalBytes=settings.parseMediaTotalMaxBytes,
        maxSingleBytes=settings.parseMediaSingleMaxBytes,
    )
    for warning in extraction.warnings:
        logger.warning("绘图提取 (%s)：%s", filename, warning)
    if not extraction.graphics:
        return

    async with session_factory() as session:
        count = await persistGraphics(
            session,
            versionId=versionId,
            parseRunId=parseRunId,
            extraction=extraction,
            sourceType=sourceType,
        )
    logger.info(
        "绘图证据落表 (%s)：%s 行（媒体 %s 个）",
        filename,
        count,
        len(extraction.media),
    )
