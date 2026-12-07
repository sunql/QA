"""解析产物**读取面**（批 5b T4）：清单/条目的读取与哈希校验。

写面在 ``document_artifact_service``（清单构造 + 落盘）；本模块是读面：把
「清单对象键 + 清单哈希」变成**受信的产物内容**，并把三类失败映射成明确的
异常类型，供 API 层映射成 HTTP 状态码：

- ``ArtifactHashMismatchError`` ⇒ **409**（字节与登记哈希不符，**不返回可疑字节**）
- ``ArtifactNameNotAllowedError`` ⇒ **400**（条目名不在清单允许列表内）
- ``ObjectStorageError`` ⇒ **404**（对象不存在）/ 503（存储故障）

**权威关系**（设计 §D6）：PG ``document_block`` 仍是生效内容与检索/重建的唯一
权威；本模块读出的是**解析时点的不可变快照**（审计 / 导出 / 灾备 / 校验）。

**状态派生**（``artifactStatus``）：列表侧**只看 DB 列**、不读对象存储 ⇒
``artifact_key`` / ``artifact_hash`` 皆空 ⇒ ``MISSING``，否则 ``PRESENT``。
理由：run 列表是 PG 元数据视图，不应因对象存储抖动而失真（PG 才是权威，
设计 §D6）；**字节级校验发生在产物读取端点**——只有那里读得到字节，才谈得上
``HASH_MISMATCH``。
"""

from __future__ import annotations

from typing import Any, NamedTuple

from app.infrastructure.object_storage import getSourceObject, statObjectSize
from app.services.document_artifact_service import (
    MAX_ARTIFACT_BYTES,
    ArtifactHashMismatchError,
    ArtifactNameNotAllowedError,
    ArtifactTooLargeError,
    resolveArtifactEntry,
    verifyArtifactEntry,
    verifyManifest,
)

class VerifiedManifest(NamedTuple):
    """**已校验**的清单：原始字节 + 解析结果。

    ``content`` 是被 ``verifyManifest`` 校验过的那份字节 —— 读取端点必须
    **原样回它**（重序列化会破坏「哈希即承诺」：审计方按 ``artifact_hash``
    复算下载到的字节必须成立）。
    """

    content: bytes
    manifest: dict[str, Any]


#: 产物状态取值词表（**列表侧只有两态**）：
#: ``PRESENT``（产物已登记、对象键可寻址）/ ``MISSING``（无产物：旧 run 或写盘失败）。
ARTIFACT_STATUS_PRESENT = "PRESENT"
ARTIFACT_STATUS_MISSING = "MISSING"
#: ``HASH_MISMATCH`` **仅**由产物读取端点的 409 表达（列表侧不读对象存储 ⇒
#: 永远得不到字节，也就谈不上一致性；见 ``deriveArtifactStatus``）。
ARTIFACT_STATUS_HASH_MISMATCH = "HASH_MISMATCH"

__all__ = [
    "ARTIFACT_STATUS_HASH_MISMATCH",
    "ARTIFACT_STATUS_MISSING",
    "ARTIFACT_STATUS_PRESENT",
    "ArtifactHashMismatchError",
    "ArtifactNameNotAllowedError",
    "ArtifactTooLargeError",
    "VerifiedManifest",
    "deriveArtifactStatus",
    "entryObjectKey",
    "isObjectNotFound",
    "readArtifactBytes",
    "readVerifiedEntry",
    "readVerifiedManifest",
    "resolveArtifactEntry",
]


def deriveArtifactStatus(
    *, artifactKey: str | None, artifactHash: str | None
) -> str:
    """DB 列派生产物状态（**不读对象存储**）。

    **取值词表（唯一口径）**：``PRESENT`` | ``MISSING``。

    - ``artifact_key`` 与 ``artifact_hash`` 成对（DB CHECK 保证）⇒ 缺任一即视为
      「无产物」（旧 run 或写盘失败）⇒ ``MISSING``；
    - 两列都在 ⇒ ``PRESENT``（产物**已登记、对象键可寻址**）。

    ⚠️ **列表侧只有这两态**：本函数**不读对象存储** ⇒ 既不会因 MinIO 抖动把整列
    误报成 ``MISSING``，也拿不到字节 ⇒ 无法判定一致性。``HASH_MISMATCH``
    **只**由产物读取端点在字节校验失败时以 409 表达（``ARTIFACT_STATUS_HASH_MISMATCH``）。
    """
    if not artifactKey or not artifactHash:
        return ARTIFACT_STATUS_MISSING
    return ARTIFACT_STATUS_PRESENT


def isObjectNotFound(error: Exception) -> bool:
    """对象存储的「不存在」判定（不同 SDK 的错误码/文案不同）。

    本模块**自判**（不跨模块 import 私有 `_isNotFound`）：仓内已有两处同款
    实现，本任务内收敛到这一处即可，不去改动别的模块。
    """
    text = str(error).lower()
    return "no such key" in text or "not found" in text or "nosuchkey" in text


def readArtifactBytes(objectKey: str) -> bytes:
    """读产物对象字节（薄封装：便于打桩与错误归一）+ **体积上限守卫**。

    **上限**：读到的字节超过 ``MAX_ARTIFACT_BYTES``（与写面同一个常量）⇒
    抛 ``ArtifactTooLargeError`` ⇒ 读取端点 409 拒读。理由：对象可能被换成
    超大内容，**不设上限就整份进内存**（且会被原样回给调用方）。

    Raises:
        ArtifactTooLargeError: 读到的字节超过体积上限（拒读，不截断）。
        ObjectStorageError: 对象不存在或对象存储故障。
    """
    size = statObjectSize(objectKey)
    if size is not None and size > MAX_ARTIFACT_BYTES:
        # 先按 content-length 拒读 ⇒ 超大对象**不整份进内存**（原实现是先读后判，
        # 内存守卫形同虚设）。
        raise ArtifactTooLargeError(
            f"产物超上限：{size} > {MAX_ARTIFACT_BYTES}（拒读，不截断）"
        )
    content = getSourceObject(objectKey)
    if len(content) > MAX_ARTIFACT_BYTES:
        raise ArtifactTooLargeError(
            f"产物超上限：{len(content)} > {MAX_ARTIFACT_BYTES}（拒读，不截断）"
        )
    return content


def readVerifiedManifest(
    *, artifactKey: str, artifactHash: str
) -> "VerifiedManifest":
    """读清单字节 + 校验哈希 + 解析 JSON，返回**原始字节 + 解析结果**。

    ⚠️ 必须把**原始字节**带回给调用方：读取端点要回的就是这份被校验过的字节
    （重序列化会破坏「哈希即承诺」——审计方按 ``artifact_hash`` 复算下载到的
    字节必须成立）。

    Raises:
        ArtifactHashMismatchError: 字节哈希与登记值不符 / 不是合法 JSON。
        ArtifactTooLargeError: 字节超过体积上限。
        ObjectStorageError: 对象不存在或对象存储故障。
    """
    manifestBytes = readArtifactBytes(artifactKey)
    manifest = verifyManifest(manifestBytes, artifactHash)
    return VerifiedManifest(content=manifestBytes, manifest=manifest)


def entryObjectKey(*, manifestKey: str, entryPath: str) -> str:
    """条目对象键 = 清单所在目录 + 清单登记的路径。

    以**清单键**为锚（它是运行行的权威指针），而不是重新按 ID 拼路径 ⇒
    目录布局若调整，读取侧不必同步改。``entryPath`` 来自允许列表解析结果
    （不含 ``..`` / 绝对路径）。
    """
    prefix = manifestKey.rsplit("/", 1)[0]
    return f"{prefix}/{entryPath}"


def readVerifiedEntry(
    *, manifestKey: str, entry: dict[str, Any]
) -> bytes:
    """读清单登记条目的字节 + 校验条目哈希。

    Raises:
        ArtifactHashMismatchError: 条目字节哈希与清单登记值不符。
        ObjectStorageError: 对象不存在或对象存储故障。
    """
    entryPath = str(entry.get("path") or "")
    content = readArtifactBytes(
        entryObjectKey(manifestKey=manifestKey, entryPath=entryPath)
    )
    verifyArtifactEntry(entry, content)
    return content
