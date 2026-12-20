"""ONT-05 · 语义版本解析（接线点 W2：复用 ONT-03 发布版本）。

**为什么**：ONT-05 此前把 ``semanticVersion`` 硬编码成 ``ONT05-SANDBOX-V1``
占位串；而 ``app/domain/semantic_version.py`` 明确要求「任何消费方都应引用
**同一个**发布版本标识，不得自造版本号代替发布版本」。

**边界**：

- 唯一权威 = ONT-03 的 ``semantic_release``（经 P1-04 ``resolveSemanticVersionRef``
  解析）；**不新建第二套语义版本体系**、不新增权威表；
- 未发布 / 非 ACTIVE / 完整性失败 ⇒ **不编造版本**：保留占位串，但**显式标注**
  ``source=SANDBOX_PLACEHOLDER`` 与原因码（占位不是发布版本）；
- 本模块只读，不写任何表。
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import DomainError
from app.services.ont05_policy import (
    SEMANTIC_REASON_NO_RELEASE,
    SEMANTIC_SOURCE_PLACEHOLDER,
    SEMANTIC_SOURCE_RELEASE,
    SEMANTIC_VERSION,
)
from app.services.semantic_version_ref import resolveSemanticVersionRef


@dataclass(frozen=True)
class Ont05SemanticVersion:
    """一次解析得到的语义版本标识（不可变）。"""

    version: str
    source: str
    reason: str | None = None
    releaseId: int | None = None
    manifestHash: str | None = None
    baseReleaseId: int | None = None
    schemaVersion: str | None = None

    @property
    def isRelease(self) -> bool:
        """是否引用了真实的已激活发布（False = 占位，必须显式标注）。"""
        return self.source == SEMANTIC_SOURCE_RELEASE


def _placeholder(reason: str | None) -> Ont05SemanticVersion:
    return Ont05SemanticVersion(
        version=SEMANTIC_VERSION,
        source=SEMANTIC_SOURCE_PLACEHOLDER,
        reason=reason or SEMANTIC_REASON_NO_RELEASE,
    )


async def resolveOnt05SemanticVersion(
    session: AsyncSession, *, objectCode: str
) -> Ont05SemanticVersion:
    """解析对象当前可用的语义发布版本。

    - 解析到 ⇒ ``source=SEMANTIC_RELEASE`` + releaseId / manifestHash / baseReleaseId；
    - 解析不到（无发布 / 非 ACTIVE / 完整性失败）⇒ 占位 + **原因码**。
    """
    try:
        ref = await resolveSemanticVersionRef(
            session,
            objectCode=objectCode,
            allowDomainFallback=True,
        )
    except DomainError as exc:
        code = getattr(exc, "code", None)
        reason = (
            code
            if isinstance(code, str) and code.startswith("c4_")
            else SEMANTIC_REASON_NO_RELEASE
        )
        return _placeholder(reason)
    return Ont05SemanticVersion(
        version=ref.version,
        source=SEMANTIC_SOURCE_RELEASE,
        releaseId=ref.releaseId,
        manifestHash=ref.manifestHash,
        baseReleaseId=ref.baseReleaseId,
        schemaVersion=ref.schemaVersion,
    )


__all__ = [
    "Ont05SemanticVersion",
    "resolveOnt05SemanticVersion",
]
