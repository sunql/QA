"""文档源文件接收管线（upload-async 与后续换版共用）。

从 ``app/api/v1/documents.py`` 的 ``uploadDocumentAsync`` 接收段逐字搬出：
50 MB 上限 → 魔数校验 → zip 解压预算 → SHA-256/计数 → 内容寻址写 MinIO。

HTTP 耦合说明：本模块**有意**直接抛 ``fastapi.HTTPException``（400/413，
上传流不可回绕时 500）—— 与既有 upload-async 端点契约逐字一致；批 1 的
新入口（``POST /versions``）复用同一契约，因此不在服务层做异常翻译。
"""

from __future__ import annotations

import logging
import zipfile
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, UploadFile, status

from app.infrastructure.object_storage import (
    DEFAULT_BUCKET,
    buildSourceObjectName,
    hashStream,
    putSourceObjectStream,
    sourceObjectExists,
)

logger = logging.getLogger(__name__)

# 上传字节上限：统一 50 MB（同步入口与异步入口共用本常量）。
#
# 为什么不是「完全无限制」：上传路径是「**全量读进内存**再解析」
# （``await file.read()`` ⇒ ``b"".join(chunks)``）⇒ 真无限制等于留一扇
# 「单个登录用户就能把后端容器 OOM 掉」的门（影响**所有**用户，不只是他）。
# 50 MB 对采购制度/合同/指标文档绰绰有余（实测最大样本 3.9 MB）。
#
# 历史注记（2026-11-28）：此前模块级默认 1024 MB，而 /upload 的 413 文案
# 写死「50 MB」—— 边界与文案不一致；现统一为 50 MB。
MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024

# --- 魔数 / zip 预算 ------------------------------------------------------

#: Office Open XML 家族的 MIME（docx/xlsx/xlsm/pptx 均为 zip 容器）。
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "spreadsheetml.sheet"
)
PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "presentationml.presentation"
)
XLSM_MIME = "application/vnd.ms-excel.sheet.macroEnabled.12"

#: 魔数白名单：mime → 文件头必须匹配的前缀字节。
#: txt/md 等纯文本没有魔数，不在表内 ⇒ 跳过校验。
MAGIC_BYTES: dict[str, bytes] = {
    "application/pdf": b"%PDF-",
    DOCX_MIME: b"PK\x03\x04",
    XLSX_MIME: b"PK\x03\x04",
    XLSM_MIME: b"PK\x03\x04",
    PPTX_MIME: b"PK\x03\x04",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}

#: 需要做「解压预算」校验的 zip 容器类型（与上面 PK 魔数同源）。
ZIP_MIMES = frozenset({DOCX_MIME, XLSX_MIME, XLSM_MIME, PPTX_MIME})
ZIP_MAX_ENTRIES = 500
ZIP_MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
MAGIC_HEAD_BYTES = 8


def assertMagicBytes(head: bytes, mime: str) -> None:
    """校验文件头与声明的 MIME 一致（伪造后缀 ⇒ 400）。"""
    expected = MAGIC_BYTES.get(mime)
    if expected is None:
        return  # 纯文本等无魔数类型跳过
    if not head.startswith(expected):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"文件内容与声明的格式不符（疑似伪造后缀，mime={mime}）",
        )


def assertZipBudget(stream: Any, mime: str) -> None:
    """docx/xlsx/xlsm/pptx 是 zip ⇒ 打开校验条目数与总解压大小（zip 炸弹拦截）。

    ``stream`` 必须可 seek；只读中央目录，不把压缩包解压进内存。
    """
    if mime not in ZIP_MIMES:
        return
    try:
        with zipfile.ZipFile(stream) as zf:
            infos = zf.infolist()
            entries = len(infos)
            total = sum(i.file_size for i in infos)
    except zipfile.BadZipFile as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"容器文件损坏：{e}",
        ) from e
    if entries > ZIP_MAX_ENTRIES or total > ZIP_MAX_TOTAL_UNCOMPRESSED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="压缩容器超出解压预算（疑似 zip 炸弹）",
        )


#: 接收结果。``object_name`` / ``created_object`` 供调用方做 intent 登记与
#: 回滚补偿：内容寻址下对象可能早已存在（``created_object=False``），此时
#: DB 提交失败**不能**删对象（会误删他人文档的源文件）。
@dataclass(frozen=True)
class ReceivedSource:
    object_url: str
    content_hash: str
    file_size: int
    mime_type: str
    object_name: str
    created_object: bool


async def receiveUploadedSource(
    *, file: UploadFile, mime: str, filename: str
) -> ReceivedSource:
    """流式接收：50 MB 上限 + 魔数 + zip 预算 + SHA-256，写 MinIO。

    搬运自 upload-async 的接收段（批 1 起 ``POST /versions`` 共用）。
    失败一律 ``HTTPException``（400/413/500）—— 与既有 upload-async 契约
    逐字一致。
    """
    stream = file.file
    try:
        stream.seek(0)
    except (AttributeError, OSError) as exc:
        logger.exception("上传流不可回绕: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="上传流不可回绕，请重试",
        ) from exc

    head = stream.read(MAGIC_HEAD_BYTES)
    stream.seek(0)
    assertMagicBytes(head, mime)
    assertZipBudget(stream, mime)
    stream.seek(0)

    try:
        contentHash, fileSize = hashStream(stream)
    except Exception as exc:
        logger.exception("上传流读取失败: filename=%s", filename)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="上传内容读取失败",
        ) from exc
    if fileSize == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="文件为空"
        )
    if fileSize > MAX_UPLOAD_BYTES:
        # 文案引用常量而非写死数字（避免调大/调小上限后文案与真实边界腐化）。
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"文件超过 {MAX_UPLOAD_BYTES // (1024 * 1024)} MB 上传边界"
            ),
        )

    objectName = buildSourceObjectName(contentHash, filename)
    if sourceObjectExists(objectName):
        objectUrl = f"s3://{DEFAULT_BUCKET}/{objectName}"
        createdObject = False
    else:
        objectUrl = putSourceObjectStream(
            objectName, stream, mime, length=fileSize
        )
        createdObject = True

    return ReceivedSource(
        object_url=objectUrl,
        content_hash=contentHash,
        file_size=fileSize,
        mime_type=mime,
        object_name=objectName,
        created_object=createdObject,
    )
