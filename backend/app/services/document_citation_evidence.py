"""V1.4 A03.02：文档问答的**引用** ⇒ 文档型证据（资产 / 版本 / 片段 / 原件指针 / 定位符）。

为什么需要这个模块
------------------
V1.3 交付了 ``persistDocumentEvidence``（证据信封 v1：资产 / 版本 / 片段 /
原件指针 + 定位符）与 ``resolveLocatorForBlocks``（按版本解析页框 / 页签 /
单元格 / 图片锚点），但**生产链路上一处都没调用** ⇒

- 文档问答的引用**只活在 SSE 的 ``citations`` 帧与 ``session_message.citations``
  里**（一个 JSON 数组），**没有任何一行 ``evidence`` 记录它**；
- ⇒ ``GET /api/v1/evidences/{id}/target``（按证据绑定的版本回查原件）**永远
  404**（没有证据行）；
- ⇒ 「换版后旧回答不可跳最新」只在**引用帧**层面成立（前端按 ``versionId``
  打开），在**证据层**没有任何可核对的记录。

本模块把这条链接上：文档问答的每条引用 ⇒ 一行 ``evidence``
（``source_type="DOCUMENT"``）⇒ 再绑到**本次问答的结论**上（问答结论 ⇒
``claim_id`` 为 NULL，见 ``evidence_binding_pipeline``）。

版本维度的诚实口径
------------------
- **v2 检索**（``DOCUMENT_VECTOR_COLLECTION=v2``）⇒ chunk 带 ``version_id``
  ⇒ 证据**钉住那一版** ⇒ 换版后回查仍指旧版（``original_pointer`` 快照）。
- **v1 检索**（当前默认）⇒ chunk **没有版本维度** ⇒ 证据的 ``version_id``
  为 NULL ⇒ 回查端点如实返回 ``status="no_version"``，
  **绝不回落当前版本**（用最新版顶替旧引用 = 失真）。

⚠️ 因此「换版后旧回答不可跳最新」在**证据层**只在 v2 检索态成立；v1 态的
诚实结论是「版本未知」。切换检索版本属 B01/B03 域，不在本包范围。
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentVersion
from app.domain.wiki_models import Evidence
from app.services.document_evidence_service import (
    SOURCE_TYPE_DOCUMENT,
    persistDocumentEvidence,
    resolveLocatorForBlocks,
)

logger = logging.getLogger(__name__)

__all__ = [
    "buildCitationLocator",
    "citationAssetId",
    "citationVersionId",
    "persistCitationEvidence",
    "persistCitationEvidences",
]


def citationAssetId(citation: dict[str, Any]) -> str | None:
    """引用 ⇒ 资产键（``document_id``）。

    ⚠️ **缺失即未知**：没有 ``document_id`` ⇒ ``None``（不猜、不用文档名当键）。
    """
    value = citation.get("document_id")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def citationVersionId(citation: dict[str, Any]) -> int | None:
    """引用 ⇒ 版本 id（camelCase ``versionId`` 优先，其次 snake_case）。

    非正整数 / bool ⇒ ``None`` = **未知**（口径同 ``citation_anchor``）。
    """
    for key in ("versionId", "version_id"):
        value = citation.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        if value > 0:
            return value
    return None


def buildCitationLocator(
    citation: dict[str, Any], *, resolved: dict[str, Any] | None = None
) -> dict[str, Any]:
    """引用 ⇒ 定位符（**加性**，取不到的字段不填、不猜）。

    - ``resolved``：``resolveLocatorForBlocks`` 的结果（按版本解析的真实块
      定位符 + 该版本的绘图证据）⇒ **优先**（它来自 DB 真值）；
    - 引用帧自带的页码 / 章节 / 段号作为**兜底**（v1 检索没有块 id 时）。
    """
    locator: dict[str, Any] = dict(resolved or {})
    page = citation.get("pageNumber")
    if isinstance(page, int) and not isinstance(page, bool) and page > 0:
        locator.setdefault("page", page)
    sectionName = citation.get("sectionName")
    if isinstance(sectionName, str) and sectionName.strip():
        locator.setdefault("sectionName", sectionName.strip())
    paragraphNo = citation.get("paragraphNo")
    if (
        isinstance(paragraphNo, int)
        and not isinstance(paragraphNo, bool)
        and paragraphNo >= 0
    ):
        locator.setdefault("paragraphNo", paragraphNo)
    blockIds = citation.get("blockIds")
    if isinstance(blockIds, list) and blockIds:
        locator.setdefault(
            "blockIds", [str(item) for item in blockIds if isinstance(item, str)]
        )
    if not locator:
        return {}
    return locator


async def _resolveOriginalPointer(
    session: AsyncSession, versionId: int | None
) -> str | None:
    """版本 ⇒ 原件指针（``document_version.source_key`` 快照）。

    版本未知 ⇒ ``None`` = 未知（**不回落当前版本**）。
    """
    if versionId is None:
        return None
    version = (
        await session.execute(
            select(DocumentVersion).where(DocumentVersion.id == versionId)
        )
    ).scalar_one_or_none()
    if version is None:
        return None
    return version.source_key


async def persistCitationEvidence(
    session: AsyncSession,
    *,
    citation: dict[str, Any],
    executionId: uuid.UUID | None = None,
    sessionId: str | None = None,
    stepId: str | None = None,
) -> Evidence | None:
    """一条文档引用 ⇒ 一行文档型证据（``source_type="DOCUMENT"``）。

    返回 ``None`` 的两种情形：

    - 引用里**没有资产键**（``document_id`` 缺失）⇒ 无从落证据（不猜）；
    - 落库失败（best-effort；**不得把问答主链路带崩**）。

    ⚠️ **定位符取不到就是取不到**：块命中不了 ⇒ 定位符只有引用帧自带的页码 /
    章节 / 段号；**不回落「第一页」**（任务书硬要求）。
    """
    assetId = citationAssetId(citation)
    if assetId is None:
        return None

    versionId = citationVersionId(citation)
    blockIds = [
        str(item)
        for item in (citation.get("blockIds") or [])
        if isinstance(item, str) and item
    ]

    resolvedLocator: dict[str, Any] = {}
    if versionId is not None:
        try:
            resolvedLocator = await resolveLocatorForBlocks(
                session, versionId=versionId, blockIds=blockIds
            )
        except Exception:  # noqa: BLE001 - 定位符取不到 ⇒ 未知，不阻断
            logger.warning("引用定位符解析失败（按未知处理）", exc_info=True)
            resolvedLocator = {}

    locator = buildCitationLocator(citation, resolved=resolvedLocator)
    originalPointer = await _resolveOriginalPointer(session, versionId)
    chunkText = citation.get("chunk_text")
    contentHash = (
        hashlib.sha256(chunkText.encode()).hexdigest()
        if isinstance(chunkText, str) and chunkText
        else None
    )

    try:
        return await persistDocumentEvidence(
            session,
            assetId=assetId,
            versionId=versionId,
            segmentId=blockIds[0] if blockIds else None,
            originalPointer=originalPointer,
            locator=locator,
            content=chunkText if isinstance(chunkText, str) else None,
            contentHash=contentHash,
            pageNumber=locator.get("page") if isinstance(locator.get("page"), int) else None,
            sectionName=(
                locator.get("sectionName")
                if isinstance(locator.get("sectionName"), str)
                else None
            ),
            paragraphNo=(
                locator.get("paragraphNo")
                if isinstance(locator.get("paragraphNo"), int)
                else None
            ),
            executionId=executionId,
            stepId=stepId,
            sessionId=sessionId,
        )
    except Exception:  # noqa: BLE001 - 证据是旁路能力，不带崩问答
        logger.warning("文档引用落证据失败（问答不受影响）", exc_info=True)
        return None


async def persistCitationEvidences(
    session: AsyncSession,
    *,
    citations: list[dict[str, Any]],
    executionId: uuid.UUID | None = None,
    sessionId: str | None = None,
    stepId: str | None = None,
) -> list[Evidence]:
    """一批引用 ⇒ 若干行文档证据（best-effort；失败的条目被跳过）。"""
    rows: list[Evidence] = []
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        evidence = await persistCitationEvidence(
            session,
            citation=citation,
            executionId=executionId,
            sessionId=sessionId,
            stepId=stepId,
        )
        if evidence is not None:
            rows.append(evidence)
    return rows
