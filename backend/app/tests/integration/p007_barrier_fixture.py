"""P0-07 可复用「撤权屏障」测试夹具（交 P0-09 消费，不重复实现会话导出）。

P0-09 的导出/交付类用例可直接复用本文件：
- ``revokeSubjectGrants``：通过正式写路径撤权（提交 + 版本递增 + 缓存清理）；
- ``assertArtifactClaimBlocked``：已生成未领取交付物（如 PDF）撤权后领取必须失败；
- ``assertSensitiveCheckBlocked``：敏感交付前权威复核撤权后必须失败。

仅测试辅助；不参与生产路径。
"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import TableAccessDenied
from app.services.data_permission_grant_service import (
    commitGrantWrite,
    replaceSubjectTableGrants,
)
from app.services.policy_version_service import readVersion
from app.services.sensitive_access_gate import (
    assertSensitiveAccessCurrent,
    getSensitiveArtifactRegistry,
)


async def revokeSubjectGrants(
    session: AsyncSession,
    *,
    subjectType: str = GrantSubjectType.USER.value,
    subjectId: int,
    datasourceId: int,
) -> None:
    """走正式写路径清空主体在该数据源的绑定表授权（提交并推进版本）。"""
    await replaceSubjectTableGrants(
        session,
        subjectType=subjectType,
        subjectId=subjectId,
        datasourceId=datasourceId,
        fullAccess=False,
        tables=[],
        actor="p007-barrier-fixture",
    )
    await commitGrantWrite(session)


async def assertSensitiveCheckBlocked(
    *,
    datasourceId: int,
    userId: int,
    requiredTables: frozenset[str] | set[str],
    requiredAssets: frozenset[str] | set[str] = frozenset(),
) -> None:
    """撤权后敏感交付前复核必须抛 ``TableAccessDenied``。"""
    with pytest.raises(TableAccessDenied):
        await assertSensitiveAccessCurrent(
            datasourceId=datasourceId,
            userId=userId,
            requiredTables=requiredTables,
            requiredAssets=requiredAssets,
        )


async def assertArtifactClaimBlocked(
    session: AsyncSession,
    *,
    artifactKey: str,
    userId: int,
    datasourceId: int,
    requiredTables: frozenset[str] | set[str],
    requiredAssets: frozenset[str] | set[str] = frozenset(),
) -> None:
    """已生成未领取的交付物（如 PDF）在撤权后领取必须失败。"""
    registry = getSensitiveArtifactRegistry()
    registry.register(
        artifactKey=artifactKey,
        userId=userId,
        datasourceId=datasourceId,
        policyVersion=await readVersion(session, datasourceId=datasourceId),
        requiredTables=requiredTables,
        requiredAssets=requiredAssets,
    )
    with pytest.raises(TableAccessDenied):
        await registry.claim(artifactKey)
