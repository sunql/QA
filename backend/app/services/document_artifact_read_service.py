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

from typing import Any

from app.infrastructure.object_storage import getSourceObject
from app.services.document_artifact_service import (
    ArtifactHashMismatchError,
    ArtifactNameNotAllowedError,
    resolveArtifactEntry,
    verifyArtifactEntry,
    verifyManifest,
)

#: 产物状态三态（列表与读取端点共用）
ARTIFACT_STATUS_PRESENT = "PRESENT"
ARTIFACT_STATUS_MISSING = "MISSING"
ARTIFACT_STATUS_HASH_MISMATCH = "HASH_MISMATCH"

__all__ = [
    "ARTIFACT_STATUS_HASH_MISMATCH",
    "ARTIFACT_STATUS_MISSING",
    "ARTIFACT_STATUS_PRESENT",
    "ArtifactHashMismatchError",
    "ArtifactNameNotAllowedError",
    "deriveArtifactStatus",
    "entryObjectKey",
    "readArtifactBytes",
    "readVerifiedEntry",
    "readVerifiedManifest",
    "resolveArtifactEntry",
]


def deriveArtifactStatus(
    *, artifactKey: str | None, artifactHash: str | None
) -> str:
    """DB 列派生产物状态（**不读对象存储**）。

    ``artifact_key`` 与 ``artifact_hash`` 成对（DB CHECK 保证）⇒ 缺任一即视为
    「无产物」（旧 run 或写盘失败），状态 ``MISSING``；两列都在 ⇒ ``PRESENT``
    （清单已登记、字节级校验留给读取端点）。
    """
    if not artifactKey or not artifactHash:
        return ARTIFACT_STATUS_MISSING
    return ARTIFACT_STATUS_PRESENT


def readArtifactBytes(objectKey: str) -> bytes:
    """读产物对象字节（薄封装：便于打桩与错误归一）。

    Raises:
        ObjectStorageError: 对象不存在或对象存储故障。
    """
    return getSourceObject(objectKey)


def readVerifiedManifest(*, artifactKey: str, artifactHash: str) -> dict[str, Any]:
    """读清单字节 + 校验哈希 + 解析 JSON。

    Raises:
        ArtifactHashMismatchError: 字节哈希与登记值不符 / 不是合法 JSON。
        ObjectStorageError: 对象不存在或对象存储故障。
    """
    manifestBytes = readArtifactBytes(artifactKey)
    return verifyManifest(manifestBytes, artifactHash)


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
