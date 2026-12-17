"""引用回查目标解析（P1-03.V1.3 A03 · A03.03）。

## 解决的问题

引用（citation）点开时必须回到**当时那一份**原件，而不是「当前最新版」。
既有实现的两个洞：

1. **文档级复核不看版本**（``history_visibility._citationsUnverifiable`` 只查
   ``document_id`` 的密级/归档/AI 上下文开关）⇒ 版本行已被清理、对象已被回收
   的引用**照样留在回答里**，用户点开才 404。
2. **v1 检索态没有版本维度**（``citation_anchor`` 归一后 ``versionId=None``）
   ⇒ 点开时端点按「当前版」返回 ⇒ **旧引用被最新版顶替**（任务书 A03.03
   明令禁止）。

本模块给出**逐条引用**的回查判定，并明确区分三种「不可用」：

| 状态 | 含义 | 处置 |
|---|---|---|
| ``resolved`` | 版本存在、归属该文档、可用 | 正常回查（按该版本取原件） |
| ``no_version`` | 引用**没有版本维度**（v1 检索态） | **不得**静默按最新版顶替 ⇒ 标记「版本未知」 |
| ``unknown_version`` | 引用带了版本号，但该版本不存在 | 拒绝回查（不可追溯） |
| ``foreign_version`` | 版本存在但**不属于**该文档 | 拒绝回查（不泄露存在性） |

⚠️ **ACL 不在这里判**：密级/归档判定是 :mod:`app.services.history_visibility`
与文档服务的事（403 / 404 的分工已定）；本模块只回答「版本这一维可不可信」。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentVersion

__all__ = [
    "CITATION_TARGET_NO_VERSION",
    "CITATION_TARGET_RESOLVED",
    "CITATION_TARGET_UNKNOWN_VERSION",
    "CITATION_TARGET_FOREIGN_VERSION",
    "CitationTarget",
    "citationVersionId",
    "resolveCitationTarget",
    "resolveCitationTargets",
]


CITATION_TARGET_RESOLVED = "resolved"
#: 引用没有版本维度（v1 检索态）⇒ 版本**未知**，不得默认按最新版回查。
CITATION_TARGET_NO_VERSION = "no_version"
#: 引用带了版本号，但该版本在库里**查不到**。
CITATION_TARGET_UNKNOWN_VERSION = "unknown_version"
#: 版本存在，但**不属于**该文档（跨文档越权）⇒ 与「不存在」同样处置。
CITATION_TARGET_FOREIGN_VERSION = "foreign_version"


@dataclass(frozen=True)
class CitationTarget:
    """一条引用的回查判定（不可变）。"""

    documentId: str
    versionId: int | None
    status: str
    #: 版本行确实属于该文档时的原件指针（``document_version.source_key``）。
    originalPointer: str | None = None

    @property
    def isVersionPinned(self) -> bool:
        """引用是否**锁定了版本**（⇒ 可回查当时那一份）。"""
        return self.versionId is not None

    @property
    def isTraceable(self) -> bool:
        """是否可追溯到具体版本的原件。

        ``no_version`` **不算可追溯**：没有版本维度 ⇒ 拿不到「当时那一份」⇒
        按最新版顶替是**错的**（任务书 A03.03）。
        """
        return self.status == CITATION_TARGET_RESOLVED


def citationVersionId(citation: dict[str, Any]) -> int | None:
    """引用里的版本号（camelCase ``versionId`` 优先，其次 snake_case）。

    归一口径与 :mod:`app.services.citation_anchor` 一致：非正整数 ⇒ ``None``
    （**不猜**）。``versionId`` 与 ``version_id`` 同时存在且不一致时**取
    camelCase**（引用契约字段），不一致的事实由上层并列核对。
    """
    for key in ("versionId", "version_id"):
        value = citation.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        return value if value > 0 else None
    return None


async def resolveCitationTarget(
    session: AsyncSession, citation: dict[str, Any]
) -> CitationTarget:
    """单条引用 ⇒ 回查判定。

    需要 ``document_id``；没有 ⇒ 视为不可追溯（调用方按「无据」处置）。
    """
    rawDocumentId = citation.get("document_id")
    if not rawDocumentId:
        return CitationTarget(
            documentId="", versionId=None, status=CITATION_TARGET_NO_VERSION
        )
    documentId = str(rawDocumentId)
    versionId = citationVersionId(citation)
    if versionId is None:
        return CitationTarget(
            documentId=documentId, versionId=None, status=CITATION_TARGET_NO_VERSION
        )

    from app.domain.models import DocumentCatalog

    catalog = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == documentId
            )
        )
    ).scalar_one_or_none()
    if catalog is None:
        # 文档不存在 ⇒ 引用无据（不是「版本未知」）。
        return CitationTarget(
            documentId=documentId,
            versionId=versionId,
            status=CITATION_TARGET_UNKNOWN_VERSION,
        )
    version = (
        await session.execute(
            select(DocumentVersion).where(
                DocumentVersion.id == versionId,
                DocumentVersion.catalog_id == catalog.id,
            )
        )
    ).scalar_one_or_none()
    if version is None:
        # 版本不存在 **或** 属于别的文档 ⇒ 同样处置（不泄露存在性）。
        return CitationTarget(
            documentId=documentId,
            versionId=versionId,
            status=CITATION_TARGET_UNKNOWN_VERSION,
        )
    return CitationTarget(
        documentId=documentId,
        versionId=versionId,
        status=CITATION_TARGET_RESOLVED,
        originalPointer=version.source_key,
    )


async def resolveCitationTargets(
    session: AsyncSession, citations: list[dict[str, Any]]
) -> list[CitationTarget]:
    """批量解析（逐条一条 ⇒ 失败不影响其它条目）。"""
    targets: list[CitationTarget] = []
    for citation in citations:
        if not isinstance(citation, dict):
            targets.append(
                CitationTarget(
                    documentId="", versionId=None, status=CITATION_TARGET_NO_VERSION
                )
            )
            continue
        targets.append(await resolveCitationTarget(session, citation))
    return targets
