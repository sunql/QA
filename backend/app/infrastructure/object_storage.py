"""对象存储（MinIO）：知识源文件留存。

P0 溯源地基的一部分。此前源文件上传后不留底，``document_catalog.storage_url``
写的是 ``milvus://N_chunks`` 这种假 URL，``content_hash`` 恒为 None。本模块
提供真实的对象存储读写，使证据链能回指原始文件。

对象名内容寻址（``sources/<hash[:2]>/<hash>/<name>``）：同一文件重复上传落到
同一 key，天然去重。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_BUCKET = "qa-knowledge-sources"

# 文件名里可能带路径分隔符或 ..，落到对象名上会越权，统一净化。
_UNSAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._一-鿿-]")


class ObjectStorageError(Exception):
    """对象存储操作失败。

    与「对象不存在」区分：前者是基础设施故障（调用方应上报并中止），
    后者是正常的查询未命中。
    """
    pass


def hashContent(content: bytes) -> str:
    """内容 SHA-256（十六进制小写）。"""
    return hashlib.sha256(content).hexdigest()


def hashStream(
    stream: Any, *, chunkSize: int = 1024 * 1024
) -> tuple[str, int]:
    """流式计算 SHA-256 与字节数（按块读取，不把整文件读进内存）。

    返回 ``(sha256_hex, size)``。读取到流末尾为止；调用方若还需再读，须
    自行 ``stream.seek(0)`` 回绕。
    """
    if chunkSize <= 0:
        raise ValueError("chunkSize 必须为正数")
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(chunkSize)
        if not chunk:
            break
        digest.update(chunk)
        total += len(chunk)
    return digest.hexdigest(), total


def buildSourceObjectName(contentHash: str, filename: str) -> str:
    """由内容哈希 + 文件名派生对象名（内容寻址）。"""
    safeName = _UNSAFE_NAME_RE.sub("_", filename.rsplit("/", 1)[-1]).strip("_")
    if not safeName:
        safeName = "unnamed"
    return f"sources/{contentHash[:2]}/{contentHash}/{safeName}"


def _getClient() -> Any:
    """构造 MinIO 客户端。配置缺失即失败，不降级。

    先校验配置，再 import SDK：配置缺失是本模块**自己的**错误，不该被
    SDK 未安装的 ``ModuleNotFoundError`` 抢在前面掩盖掉 —— 那会把
    「没配 key」误报成「依赖没装」，排查方向完全错。
    """
    endpoint = os.environ.get("MINIO_ENDPOINT")
    accessKey = os.environ.get("MINIO_ROOT_USER")
    secretKey = os.environ.get("MINIO_ROOT_PASSWORD")
    if not endpoint:
        raise ObjectStorageError("MINIO_ENDPOINT 未配置")
    if not accessKey:
        raise ObjectStorageError("MINIO_ROOT_USER 未配置")
    if not secretKey:
        raise ObjectStorageError("MINIO_ROOT_PASSWORD 未配置")

    from minio import Minio

    return Minio(endpoint, access_key=accessKey, secret_key=secretKey, secure=False)


def ensureBucket(bucket: str = DEFAULT_BUCKET) -> None:
    """幂等创建桶。"""
    client = _getClient()
    try:
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
            logger.info("Created object storage bucket '%s'", bucket)
    except ObjectStorageError:
        raise
    except Exception as e:
        raise ObjectStorageError(f"确保桶 {bucket} 存在失败: {e}") from e


def putSourceObject(
    objectName: str,
    content: bytes,
    contentType: str,
    bucket: str = DEFAULT_BUCKET,
) -> str:
    """存入源文件，返回 ``s3://<bucket>/<objectName>``。

    Raises:
        ObjectStorageError: 配置缺失或写入失败
    """
    import io

    client = _getClient()
    try:
        ensureBucket(bucket)
        client.put_object(
            bucket,
            objectName,
            io.BytesIO(content),
            length=len(content),
            content_type=contentType or "application/octet-stream",
        )
    except ObjectStorageError:
        raise
    except Exception as e:
        raise ObjectStorageError(f"源文件写入失败 {objectName}: {e}") from e
    return f"s3://{bucket}/{objectName}"


def putSourceObjectStream(
    objectName: str,
    stream: Any,
    contentType: str,
    bucket: str = DEFAULT_BUCKET,
    *,
    length: int | None = None,
) -> str:
    """把**可 seek 的二进制流**流式写入对象存储（不整文件进内存）。

    与 :func:`putSourceObject`（只收 ``bytes``）的区别：本函数把流直接交给
    MinIO SDK 按块读取，进程堆里不会出现整份文件。要求 ``stream`` 可
    ``seek(0)``（``UploadFile.file`` 底层的 ``SpooledTemporaryFile`` 满足）。

    Args:
        length: 已知字节数时传入（调用方通常已用 :func:`hashStream` 计过）；
            未传则在内部先 :func:`hashStream` 计长并回绕。

    Raises:
        ObjectStorageError: 流不可回绕、配置缺失或写入失败
    """
    if length is None:
        _, length = hashStream(stream)
    try:
        stream.seek(0)
    except (AttributeError, OSError) as e:
        raise ObjectStorageError(
            f"源文件流不可回绕（需要可 seek 的临时文件）: {e}"
        ) from e

    client = _getClient()
    try:
        ensureBucket(bucket)
        client.put_object(
            bucket,
            objectName,
            stream,
            length=length,
            content_type=contentType or "application/octet-stream",
        )
    except ObjectStorageError:
        raise
    except Exception as e:
        raise ObjectStorageError(f"源文件写入失败 {objectName}: {e}") from e
    return f"s3://{bucket}/{objectName}"


def sourceObjectExists(
    objectName: str, bucket: str = DEFAULT_BUCKET
) -> bool:
    """对象是否已存在（内容寻址去重：同内容已落盘则不必重复写）。"""
    client = _getClient()
    try:
        client.stat_object(bucket, objectName)
        return True
    except Exception:
        # stat 的「对象不存在」与基础设施故障在此都按「不存在」处理：
        # 随后的 put 会再次暴露真正的故障（ObjectStorageError）。
        return False


def deleteSourceObject(
    objectName: str, bucket: str = DEFAULT_BUCKET
) -> None:
    """删除源对象（补偿用：DB 提交失败时清掉本请求新建的对象）。

    Raises:
        ObjectStorageError: 配置缺失或删除失败
    """
    client = _getClient()
    try:
        ensureBucket(bucket)
        client.remove_object(bucket, objectName)
    except ObjectStorageError:
        raise
    except Exception as e:
        raise ObjectStorageError(f"源文件删除失败 {objectName}: {e}") from e


def _isNotFoundError(error: Exception) -> bool:
    """「对象不存在」判定（不同 SDK 的错误码/文案不同）。"""
    text = str(error).lower()
    return "no such key" in text or "not found" in text or "nosuchkey" in text


def _isNoSuchBucketError(error: Exception) -> bool:
    """「桶不存在」判定（列举路径上等价于「前缀下没有任何对象」）。"""
    return "nosuchbucket" in str(error).lower() or "no such bucket" in str(error).lower()


def listObjectsByPrefix(prefix: str, bucket: str = DEFAULT_BUCKET) -> list[str]:
    """列出前缀下的全部对象名（递归列举）。

    ⚠️ **前缀按字符串前缀匹配**：``documents/1/2`` 会连带命中
    ``documents/1/20/...`` ⇒ 调用方必须传**带尾斜杠**的前缀
    （``documents/1/2/``）。

    桶不存在 ⇒ 返回空列表（等价于「该前缀下没有任何对象」）。

    Raises:
        ObjectStorageError: 配置缺失或列举失败
    """
    client = _getClient()
    try:
        return [
            obj.object_name
            for obj in client.list_objects(bucket, prefix=prefix, recursive=True)
        ]
    except ObjectStorageError:
        raise
    except Exception as e:
        if _isNoSuchBucketError(e):
            return []
        raise ObjectStorageError(f"对象列举失败 {prefix}: {e}") from e


def getSourceObjectOrNone(
    objectName: str, bucket: str = DEFAULT_BUCKET
) -> bytes | None:
    """读回源文件；**对象不存在 ⇒ None**，存储故障 ⇒ 抛 ``ObjectStorageError``。

    与 :func:`getSourceObject` 的区别：后者把「对象不存在」也报成
    ``ObjectStorageError``；本函数把「不存在」与「基础设施故障」分开 ——
    对账/校验路径需要前者当正常未命中、后者必须冒泡（不能把「MinIO 挂了」
    误报成「文件没了」）。
    """
    try:
        return getSourceObject(objectName, bucket)
    except ObjectStorageError as exc:
        if _isNotFoundError(exc):
            return None
        raise


def deleteObjectsByPrefix(prefix: str, bucket: str = DEFAULT_BUCKET) -> int:
    """按前缀删除对象，返回**删除数**。

    ⚠️ 前缀按字符串前缀匹配 ⇒ 调用方必须传带尾斜杠的前缀
    （``documents/1/2/``），否则会连带删掉 ``documents/1/20/...``。

    「桶/对象不存在」不是错误（删 0 个即返回 0）；**存储故障抛
    ``ObjectStorageError``**（调用方据此决定是否降级）。

    Raises:
        ObjectStorageError: 配置缺失、列举失败或删除失败
    """
    client = _getClient()
    try:
        names = [
            obj.object_name
            for obj in client.list_objects(bucket, prefix=prefix, recursive=True)
        ]
    except ObjectStorageError:
        raise
    except Exception as e:
        if _isNoSuchBucketError(e):
            return 0
        raise ObjectStorageError(f"对象列举失败 {prefix}: {e}") from e
    deleted = 0
    for name in names:
        try:
            client.remove_object(bucket, name)
            deleted += 1
        except Exception as e:
            raise ObjectStorageError(f"对象删除失败 {name}: {e}") from e
    return deleted


def statObjectSize(
    objectName: str, bucket: str = DEFAULT_BUCKET
) -> int | None:
    """对象字节数（content-length）；**对象不存在 ⇒ None**；存储故障 ⇒ 抛。

    用于「先判体积、后读内容」：避免被换成超大对象时整份进内存。
    """
    client = _getClient()
    try:
        stat = client.stat_object(bucket, objectName)
    except Exception as e:
        if _isNoSuchBucketError(e):
            return None
        if _isNotFoundError(e):
            return None
        raise ObjectStorageError(f"对象读取失败 {objectName}: {e}") from e
    return int(stat.size)


def getSourceObject(objectName: str, bucket: str = DEFAULT_BUCKET) -> bytes:
    """读回源文件。

    Raises:
        ObjectStorageError: 配置缺失、对象不存在或读取失败
    """
    client = _getClient()
    response = None
    try:
        response = client.get_object(bucket, objectName)
        return response.read()
    except ObjectStorageError:
        raise
    except Exception as e:
        raise ObjectStorageError(f"源文件读取失败 {objectName}: {e}") from e
    finally:
        if response is not None:
            response.close()
            response.release_conn()
