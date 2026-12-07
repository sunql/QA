"""解析产物读取端点（批 5b T4）。

路由（挂在 ``/api/v1/documents`` 下，由 ``document_versions`` 的 router 收录）：

  GET /api/v1/documents/{catalogId:int}/versions/{versionId:int}/artifacts
       该版本最新 READY run 的 ``manifest.json``（清单本体）
  GET /api/v1/documents/{catalogId:int}/versions/{versionId:int}/artifacts/{name}
       ``name`` 必须是**清单登记**的条目；``manifest.json`` = 清单本身

**校验顺序**（任一步不符即拒读，**不返回可疑字节**）：

1. ACL（密级闸）⇒ 403；目录不存在 ⇒ 404；
2. 版本归属（``version.catalog_id == catalogId``）⇒ 404；
3. run 三列：``artifact_key`` 为空 ⇒ 404 + ``artifactStatus=MISSING``；
4. 读清单字节（**体积上限守卫**：超 ``MAX_ARTIFACT_BYTES`` ⇒ 409）⇒
   ``verifyManifest(bytes, artifact_hash)``；不符 ⇒ **409**；
5. ``name`` 走**允许列表**（``resolveArtifactEntry``）：未登记 / ``..`` ⇒ **400**；
6. 读条目字节（同样有体积上限守卫）⇒ ``verifyArtifactEntry``；不符 ⇒ **409**。

**返回的是被校验过的那份原始字节**（不重序列化）⇒ 审计方按 ``artifact_hash``
复算下载到的字节必然成立（「哈希即承诺」）。

**权威关系**（设计 §D6）：返回的是**解析时点的不可变快照**（审计 / 导出 /
灾备）；**生效内容与检索仍以 PG 块行为准** —— 复核只改块行、不重写快照。

**与块 API 同敏感级**：产物含全文 ⇒ 与块行同密级闸（不额外要求 admin）。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.document_versions_lookup import (
    loadVersionForCatalog,
    resolveParseRun,
)
from app.api.v1.documents import getDocumentService
from app.dependencies import CurrentUser, getCurrentUser, getDb
from app.domain.document_pipeline_models import DocumentParseRun
from app.infrastructure.object_storage import ObjectStorageError
from app.services.document_artifact_read_service import (
    ARTIFACT_STATUS_HASH_MISMATCH,
    ARTIFACT_STATUS_MISSING,
    ArtifactHashMismatchError,
    ArtifactNameNotAllowedError,
    ArtifactTooLargeError,
    isObjectNotFound,
    readVerifiedEntry,
    readVerifiedManifest,
    resolveArtifactEntry,
)
from app.services.document_artifact_service import ARTIFACT_MANIFEST_NAME
from app.services.document_service import DocumentService

logger = logging.getLogger(__name__)

router = APIRouter()

_MSG_ARTIFACT_MISSING = "该解析运行没有产物清单"
_MSG_ARTIFACT_NOT_FOUND = "产物对象不存在"
_MSG_ARTIFACT_HASH_MISMATCH = "产物哈希校验失败（对象可能已被篡改）"
_MSG_ARTIFACT_NAME_NOT_ALLOWED = "产物名不在清单允许列表内"
_MSG_ARTIFACT_STORAGE_FAILED = "对象存储暂不可用"
_MSG_ARTIFACT_TOO_LARGE = "产物超过体积上限，拒绝读取"


@router.get(
    "/{catalogId:int}/versions/{versionId:int}/artifacts",
    summary="解析产物清单（默认 manifest.json）",
)
@router.get(
    "/{catalogId:int}/versions/{versionId:int}/artifacts/{name}",
    summary="解析产物读取（清单 / 清单内登记条目）",
)
async def readDocumentArtifact(
    catalogId: int,
    versionId: int,
    name: str = ARTIFACT_MANIFEST_NAME,
    runId: int | None = Query(default=None, alias="runId"),
    user: CurrentUser = Depends(getCurrentUser),
    session: AsyncSession = Depends(getDb),
    service: DocumentService = Depends(getDocumentService),
) -> Response:
    """读某次解析运行的产物（清单或清单内登记的条目）。

    - ``name`` 缺省 ``manifest.json``（清单本体）；其它名字必须在清单
      ``artifacts[].path`` 里登记（**允许列表**：拒绝 ``..`` / 绝对路径 /
      未登记名 ⇒ 400），**不按路径拼接读对象**；
    - ``runId`` 缺省该版本最新 READY run；显式指定时必须属于该版本
      （历史 run 的产物保留供审计）；
    - 字节与登记哈希不符 ⇒ **409**（``artifactStatus=HASH_MISMATCH``），
      **不返回可疑字节**；对象不存在 ⇒ 404（``artifactStatus=MISSING``）。
    """
    # 1) ACL 先行（密级闸 ⇒ 403；目录不存在 ⇒ 404）
    await service.getDocument(session, catalogId, user=user)
    # 2) 版本归属（跨目录 ⇒ 404，不泄露他人版本/产物）
    await loadVersionForCatalog(session, catalogId, versionId)
    # 3) 定位 run（缺省最新 READY run）
    run = await resolveParseRun(session, versionId, runId)
    return await _serveArtifact(run=run, name=name)


async def _serveArtifact(*, run: DocumentParseRun, name: str) -> Response:
    """产物读取编排：清单校验 → 允许列表 → 条目校验 → 返回**原始字节**。"""
    artifactKey = run.artifact_key
    artifactHash = run.artifact_hash
    if not artifactKey or not artifactHash:
        return _artifactError(
            404, _MSG_ARTIFACT_MISSING, artifactStatus=ARTIFACT_STATUS_MISSING
        )

    try:
        verified = readVerifiedManifest(
            artifactKey=artifactKey, artifactHash=artifactHash
        )
    except ArtifactHashMismatchError:
        logger.warning(
            "产物清单哈希不符（拒读）：runId=%s key=%s", run.id, artifactKey
        )
        return _artifactError(
            409,
            _MSG_ARTIFACT_HASH_MISMATCH,
            artifactStatus=ARTIFACT_STATUS_HASH_MISMATCH,
        )
    except ArtifactTooLargeError:
        logger.warning("产物清单超体积上限（拒读）：runId=%s key=%s", run.id, artifactKey)
        return _artifactError(409, _MSG_ARTIFACT_TOO_LARGE)
    except ObjectStorageError as exc:
        return _storageError(exc, run=run, artifactKey=artifactKey)

    if name == ARTIFACT_MANIFEST_NAME:
        # 回**被校验过的那份字节**（不重序列化）：审计方按 artifact_hash 复算
        # 下载到的字节必须成立 ⇒ 「哈希即承诺」。
        return Response(content=verified.content, media_type="application/json")

    try:
        entry = resolveArtifactEntry(verified.manifest, name)
    except ArtifactNameNotAllowedError:
        return _artifactError(400, _MSG_ARTIFACT_NAME_NOT_ALLOWED)

    try:
        content = readVerifiedEntry(manifestKey=artifactKey, entry=entry)
    except ArtifactHashMismatchError:
        logger.warning(
            "产物条目哈希不符（拒读）：runId=%s path=%s", run.id, entry.get("path")
        )
        return _artifactError(
            409,
            _MSG_ARTIFACT_HASH_MISMATCH,
            artifactStatus=ARTIFACT_STATUS_HASH_MISMATCH,
        )
    except ArtifactTooLargeError:
        logger.warning(
            "产物条目超体积上限（拒读）：runId=%s path=%s", run.id, entry.get("path")
        )
        return _artifactError(409, _MSG_ARTIFACT_TOO_LARGE)
    except ObjectStorageError as exc:
        return _storageError(exc, run=run, artifactKey=artifactKey)

    mediaType = str(entry.get("mediaType") or "application/json")
    return Response(content=content, media_type=mediaType)


def _storageError(
    exc: ObjectStorageError, *, run: DocumentParseRun, artifactKey: str
) -> Response:
    """对象存储故障分流：**不存在 ⇒ 404**（正常未命中）；其余 ⇒ 503。"""
    if isObjectNotFound(exc):
        logger.info("产物对象不存在：runId=%s key=%s", run.id, artifactKey)
        return _artifactError(
            404, _MSG_ARTIFACT_NOT_FOUND, artifactStatus=ARTIFACT_STATUS_MISSING
        )
    logger.exception("产物对象读取失败：runId=%s key=%s", run.id, artifactKey)
    return _artifactError(503, _MSG_ARTIFACT_STORAGE_FAILED)


def _artifactError(
    statusCode: int, detail: str, *, artifactStatus: str | None = None
) -> JSONResponse:
    """错误响应（``detail`` + 可选 ``artifactStatus``）。

    ``artifactStatus`` 只在「状态本身就是结论」时给出（404 ⇒ MISSING、
    409 ⇒ HASH_MISMATCH）；400（条目名不合法）、503（存储故障）与
    409（**体积超限**）不带 —— 超限不是「状态结论」，只是拒读。
    """
    content: dict[str, Any] = {"detail": detail}
    if artifactStatus is not None:
        content["artifactStatus"] = artifactStatus
    return JSONResponse(status_code=statusCode, content=content)
