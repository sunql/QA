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
"""

from __future__ import annotations

import logging
import mimetypes

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    GRAPHIC_EVIDENCE_AUTO,
    GraphicEvidence,
)
from app.infrastructure.object_storage import putSourceObject
from app.services.drawing_extractor import (
    DrawingExtraction,
    ExtractedGraphic,
    ExtractedMedia,
)

logger = logging.getLogger(__name__)

#: 媒体对象名前缀（与源文件 ``sources/`` 内容寻址并存，不混桶内空间）。
MEDIA_KEY_PREFIX = "media"
_FALLBACK_CONTENT_TYPE = "application/octet-stream"

_WARN_MEDIA_STORE_FAILED = (
    "媒体 {sha256} 写入对象存储失败，证据保留但 media_key 为空：{error}"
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


def _extractedTextFor(graphic: ExtractedGraphic) -> str | None:
    """形状文字片段 → 单列文本（``\\n`` 拼接）；无文本 ⇒ NULL。"""
    fragments = [fragment for fragment in graphic.text_fragments if fragment]
    return "\n".join(fragments) if fragments else None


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
                extracted_text=_extractedTextFor(graphic),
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
