"""文档源文件读取（原文阅览的后端出口，设计稿需求 1/2/4）。

职责边界（**只做三件事**）：
1. **ACL 先行**：取 catalog 行必须过密级闸（复用 ``DocumentService.getDocument``——
   它已经实现「密级不在 clearance 内 ⇒ 403」），**不许**自己查库绕过；
2. 从 ``storage_url`` 解析对象名 → 读回字节（``object_storage.getSourceObject``
   —— 这个函数此前是**死代码**，本服务是它的第一个调用方）；
3. 组装响应所需的元信息（Content-Type / 文件名 / 体积 / 是否可内联）。

**为什么原文阅览必须比检索更严**：
检索只回 chunk 片段（几百字），原文是**整份文件** ⇒ 一个 403 的疏漏
＝ 整份 L3 合同泄漏。所以「先 ACL、后读字节」的顺序不可颠倒，
且**错误语义要分清**：403（无密级权限）/ 404（不存在或无源文件）/ 503（对象存储不可用）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentVersion
from app.domain.models import DocumentCatalog
from app.services.document_preview_kinds import (
    isInlineViewable,
    kindFor,
    mimeFor,
)


@dataclass(frozen=True)
class SourceFile:
    """一份可回传的源文件（字节 + 响应元信息）。"""

    filename: str
    contentType: str
    content: bytes
    previewKind: str
    inline: bool

    @property
    def size(self) -> int:
        return len(self.content)


def objectNameFromStorageUrl(storageUrl: str) -> str | None:
    """``s3://bucket/sources/xx/<hash>/<name>`` → ``sources/xx/<hash>/<name>``。

    对象名里的中文已 URL 编码 ⇒ 需 ``unquote``（MinIO 的 key 是解码后的原文）。
    """
    if not storageUrl.startswith("s3://"):
        return None
    rest = storageUrl[len("s3://"):]
    slash = rest.find("/")
    if slash == -1:
        return None
    objectName = rest[slash + 1:]
    if not objectName:
        return None
    return unquote(objectName)


def filenameFromStorageUrl(storageUrl: str, fallback: str) -> str:
    """从 storage_url 取原文件名（最后一段）；取不到 ⇒ 用 catalog 的名字。"""
    objectName = objectNameFromStorageUrl(storageUrl)
    if not objectName:
        return fallback
    name = objectName.rsplit("/", 1)[-1]
    return name or fallback


def contentDisposition(filename: str, *, inline: bool) -> str:
    """``Content-Disposition`` 头。

    **中文文件名必须用 RFC 5987**（``filename*=UTF-8''…``）：
    只给 ASCII 的 ``filename=`` 会被浏览器按 latin-1 解释 ⇒ 下载下来是乱码。
    """
    from urllib.parse import quote

    disposition = "inline" if inline else "attachment"
    # ASCII 回退名：**保留扩展名**（否则全中文名会退成 ".pdf"，某些浏览器
    # 当成隐藏文件或解析失败）；主名剥不到 ASCII 就用 "document" 占位。
    extension = PurePosixPath(filename).suffix
    stem = filename[: -len(extension)] if extension else filename
    asciiStem = stem.encode("ascii", "ignore").decode("ascii").strip()
    asciiFallback = f"{asciiStem or 'document'}{extension}"
    quoted = quote(filename, safe="")
    return f"{disposition}; filename=\"{asciiFallback}\"; filename*=UTF-8''{quoted}"


def buildSourceFile(catalog: DocumentCatalog, content: bytes) -> SourceFile:
    """catalog 行 + 字节 → 回传对象（**不改 catalog**，纯视图）。"""
    mimeType = catalog.mime_type
    filename = filenameFromStorageUrl(catalog.storage_url or "", catalog.document_name)
    resolvedMime = mimeFor(mimeType, filename)
    kind = catalog.preview_kind or kindFor(mimeType, filename)
    return SourceFile(
        filename=filename,
        contentType=resolvedMime,
        content=content,
        previewKind=kind,
        inline=isInlineViewable(mimeType, filename),
    )


class SourceHashMismatchError(ValueError):
    """原件哈希与版本行登记的 sha256 不一致（源对象被替换 / 版本行脱钩）。

    解析必须失败：**不落 run、不写产物** —— 产物是对「这份原件」的证明，证明错了
    比没有更糟（设计 §D4）。错误消息以 ``SOURCE_HASH_MISMATCH`` 开头，便于按
    前缀检索。
    """


#: 内容寻址源键里的哈希段（``sources/<hash[:2]>/<hash>/<name>``）
_CONTENT_ADDRESSED_SOURCE_RE = re.compile(r"/sources/[0-9a-f]{2}/([0-9a-f]{64})/")


def sourceHashFromKey(sourceKey: str | None) -> str | None:
    """内容寻址源键里的原件哈希（``sources/<hash[:2]>/<hash>/<name>``）。

    非内容寻址（历史目录 / ``sync://`` 伪键 / 裸 URL）⇒ None ⇒ **无可回验的
    独立基准**（此时 ``source.verified`` 记 null，不冒充已验证）。
    """
    if not sourceKey:
        return None
    match = _CONTENT_ADDRESSED_SOURCE_RE.search(sourceKey)
    return match.group(1) if match else None


def verifySourceHash(
    *,
    sourceKey: str | None,
    expectedSha256: str | None,
) -> bool | None:
    """回验原件哈希（内容寻址源）；不一致 ⇒ ``SourceHashMismatchError``。

    判定：**原件对象键内嵌的内容哈希**（内容寻址 ⇒ 键即原件哈希，独立于 DB 行）
    ↔ **版本行登记的 ``sha256``**：不符 ⇒ 版本行指向了另一个原件（脱钩），
    产物会伪证「这份原件」。

    返回 True = 已回验且一致；None = 无可比对的期望（非内容寻址源 / 版本行无
    哈希）⇒ 调用方记 ``source.verified = null``（**不冒充已验证**；设计 §D2 规定
    该字段只取 true / null，绝不写 false）。

    失败 ⇒ job 失败、**不落 run、不写产物**（调用方必须在落 run **之前**调它）。

    ⚠️ **只比对登记值，不重读字节**：原件是内容寻址的，键内哈希即其字节哈希；
    解析期再读一遍原件只为重算哈希 = 一次无谓的 IO，且把「校验」与「读源」
    两个关注点耦在一起（读源失败 ≠ 校验失败）。字节级完整性由产物自身的哈希链
    （``artifact_hash`` → 条目 ``sha256``）承担。
    """
    baseline = sourceHashFromKey(sourceKey)
    if baseline is None or expectedSha256 is None:
        return None
    if baseline != expectedSha256:
        raise SourceHashMismatchError(
            "SOURCE_HASH_MISMATCH: 版本行 sha256="
            f"{expectedSha256} 与原件对象键哈希={baseline} 不一致"
        )
    return True


async def readSourceBytes(storageUrl: str | None) -> bytes | None:
    """读回源文件字节；对象不存在 ⇒ None（正常未命中）；存储故障 ⇒ 抛。"""
    if not storageUrl:
        return None
    objectName = objectNameFromStorageUrl(storageUrl)
    if not objectName:
        return None
    return await _readObjectBytes(objectName)


async def _readObjectBytes(objectName: str) -> bytes | None:
    """按对象名读回字节；对象不存在 ⇒ None；存储故障 ⇒ 抛。"""
    from app.infrastructure.object_storage import (
        ObjectStorageError,
        getSourceObject,
    )

    try:
        return getSourceObject(objectName)
    except ObjectStorageError as exc:
        # 「对象不存在」与「基础设施故障」要分清：前者是正常未命中（返回 None），
        # 后者必须冒泡（API 层转 503）——不能都吞成「文件没了」。
        if _isNotFound(exc):
            return None
        raise


def objectNameFromSourceKey(sourceKey: str | None) -> str | None:
    """``document_version.source_key`` ⇒ 对象名（可解析的两种形态都认）。

    形态 A：``s3://<bucket>/<object>``（``received.object_url`` 落库形态，
    与 ``document_catalog.storage_url`` 同形状）；
    形态 B：**裸对象名**（``sources/<hash[:2]>/<hash>/<name>``）。

    ⚠️ **其它 scheme 一律判为「不可解析」**（返回 None）：同步链写的
    ``sync://<document_id>`` 是**伪键**（背后没有真实对象）⇒ 当作不存在
    （⇒ 404），而不是拿去当对象名乱查一次（那会得到 503 之类的错语义）。

    两者都取不到 ⇒ None（⇒ 404「该版本没有源文件」）。
    """
    if not sourceKey:
        return None
    if sourceKey.startswith("s3://"):
        return objectNameFromStorageUrl(sourceKey)
    if "://" in sourceKey:
        # 其它 scheme（sync:// 等伪键）⇒ 背后无对象 ⇒ 不可解析
        return None
    return unquote(sourceKey) or None


def filenameFromSourceKey(sourceKey: str | None, fallback: str) -> str:
    """从 ``source_key`` 取原文件名（最后一段）；取不到 ⇒ 用 fallback。

    ⚠️ **不能直接用** ``filenameFromStorageUrl``：它只认 ``s3://`` 形态，
    对**裸对象名**返回 None ⇒ 回落到 ``catalog.document_name`` ⇒ 下载名
    张冠李戴（实测「当前版」文件名落到历史版头上）。
    """
    objectName = objectNameFromSourceKey(sourceKey)
    if not objectName:
        return fallback
    name = objectName.rsplit("/", 1)[-1]
    return name or fallback


def _isNotFound(error: Exception) -> bool:
    """对象存储的「不存在」判定（不同 SDK 的错误码/文案不同）。"""
    text = str(error).lower()
    return "no such key" in text or "not found" in text or "nosuchkey" in text


async def loadSourceFile(
    session: AsyncSession, catalog: DocumentCatalog
) -> SourceFile | None:
    """取源文件；没有源文件（storage_url 空 / 对象不存在）⇒ None。"""
    content = await readSourceBytes(catalog.storage_url)
    if content is None:
        return None
    return buildSourceFile(catalog, content)


# ---------------------------------------------------------------------------
# 按「引用当时版本」取源件（历史引用锁定版本 + 位置，批 5 Task 2）
# ---------------------------------------------------------------------------


async def resolveVersionForCatalog(
    session: AsyncSession, catalogId: int, versionId: int
) -> DocumentVersion | None:
    """按 ``(versionId, catalogId)`` 解析版本行；查不到 ⇒ None。

    ⚠️ **catalog 归属约束是硬约束**：只按 ``id`` 查会让「拿 A 文档的
    versionId 读 B 文档的源件」成为可能（越权读他人原件）。因此 WHERE
    同时带 ``id`` 与 ``catalog_id``——归属不符一律当作「不存在」
    （不区分「不存在」与「属于他人」，避免侧信道）。

    与 ``api/v1/document_versions.py::_loadVersionForCatalog`` 语义一致，
    但放在服务层：本模块不依赖 API 层（避免循环导入），且源件读取路径
    自己需要它。
    """
    stmt = select(DocumentVersion).where(
        DocumentVersion.id == versionId,
        DocumentVersion.catalog_id == catalogId,
    )
    return (await session.execute(stmt)).scalars().first()


def buildVersionSourceFile(
    catalog: DocumentCatalog, version: DocumentVersion, content: bytes
) -> SourceFile:
    """版本行 + 字节 → 回传对象（**不改** catalog / version，纯视图）。

    MIME / 文件名取**版本自己的**（``version.mime_type`` /
    ``version.source_key``），不取 catalog 的投影字段——catalog 的
    ``mime_type`` / ``storage_url`` / ``preview_kind`` 是**当前版**的投影，
    对历史版本会张冠李戴（当前版 PDF、历史版 MD ⇒ Content-Type 报错）。
    """
    filename = filenameFromSourceKey(
        version.source_key, catalog.document_name
    )
    mimeType = version.mime_type or catalog.mime_type
    resolvedMime = mimeFor(mimeType, filename)
    return SourceFile(
        filename=filename,
        contentType=resolvedMime,
        content=content,
        # 预览类别按版本自己的 MIME + 文件名推断（catalog.preview_kind 是
        # 当前版的投影，对历史版本不适用）
        previewKind=kindFor(mimeType, filename),
        inline=isInlineViewable(mimeType, filename),
    )


async def loadVersionSourceFile(
    catalog: DocumentCatalog, version: DocumentVersion
) -> SourceFile | None:
    """按**版本行的 source_key** 取当时版本的原件字节。

    与 :func:`loadSourceFile` 的关键差别：读的是 ``version.source_key``
    （当时版本的 MinIO 对象键），**不是** ``catalog.storage_url``
    （当前版的投影）。版本行没有可用 source_key / 对象已被删 ⇒ None
    （⇒ 404）；对象存储故障 ⇒ 冒泡（⇒ 503）。
    """
    objectName = objectNameFromSourceKey(version.source_key)
    if not objectName:
        return None
    content = await _readObjectBytes(objectName)
    if content is None:
        return None
    return buildVersionSourceFile(catalog, version, content)
