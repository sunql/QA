"""敏感操作的权威权限复核（P0-07 T05）。

## 为什么普通缓存不算数

普通读路径可以容忍「最多 5s 的失效窗口」（LISTEN + 周期核对兜底）。但
**导出执行 / 文件交付 / 工具每一步 / 调度启动 / 历史引用 / 流式后续数据**
一旦发出就无法撤回 ⇒ 必须在发出**之前**从**权威库**读新版本并重算：

1. 用**新会话**读 ``permission_policy_version``（避开请求事务的旧快照）；
2. 版本变化（或调用方无法提供期望版本）⇒ 用**新会话 + authoritative** 重算
   有效授权；
3. 重算失败 / 权威库不可用 ⇒ ``TableAclUnavailable``（503，受控拒绝）；
4. 授权已失去 ⇒ ``TableAccessDenied``（403）；调用方必须取消剩余工作并清理
   未交付文件。

## 边界说明

- 已发送的内容不可撤回：本模块只能保证「发送前」的复核；调用方在发出第一帧
  之后不能再宣称「后续仍受保护」。
- 已生成文件的后续下载必须**再次**调用本模块（见 ``SensitiveArtifactRegistry``）。
- 新版结构化口径（``data_permission_asset_grant``）的执行期判定由
  ``data_access_guard`` 每次执行复核；本模块的复核落在**裸名口径**（P0-01
  默认）上，作为交付前的二次闸门。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import DataSource, SessionQueryState
from app.infrastructure.database import getSessionFactory
from app.services.data_asset_key import parseCanonicalAssetKey
from app.services.data_permission_asset_service import resolveEffectiveAssets
from app.services.data_permission_service import getDataPermissionService
from app.services.data_table_keys import normalizeTableName
from app.services.messages_zh import MSG_TABLE_ACL_UNAVAILABLE
from app.services.policy_version_service import readVersion

logger = logging.getLogger(__name__)


async def readAuthoritativePolicyVersion() -> int:
    """用**独立短会话**读权威版本（敏感操作的前置条件）。

    Raises:
        TableAclUnavailable: 权威库不可用 ⇒ 受控拒绝（不得使用过期允许值）。
    """
    try:
        async with getSessionFactory()() as session:
            return await readVersion(session)
    except Exception as exc:  # noqa: BLE001 - 权威不可用 ⇒ fail-closed
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="权限版本权威源不可用")
        ) from exc


async def assertAuthorityAvailable() -> int:
    """仅确认权威版本可读（调度启动 / 交付前的健康闸）。"""
    return await readAuthoritativePolicyVersion()


async def assertSensitiveAccessCurrent(
    *,
    datasourceId: int | None,
    userId: int | None,
    requiredTables: frozenset[str] = frozenset(),
    expectedVersion: int | None = None,
) -> int:
    """敏感操作前的权威复核。

    Args:
        datasourceId: 受保护数据源；``None`` ⇒ 只确认权威版本可读。
        userId: ``users.id``；``None`` ⇒ 无法重算 ⇒ 只做版本健康检查。
        requiredTables: 本次交付依赖的裸表名（大写归一）；空集 ⇒ 只要用户
            在该源上仍有**任一**授权即可。
        expectedVersion: 操作开始时记录的版本。**相同且无 requiredTables**
            时可跳过重算（仅省一次查询，不改变安全性）；不同 ⇒ 强制重算。

    Returns:
        复核后的权威版本。

    Raises:
        TableAclUnavailable: 权威库不可用（503）。
        TableAccessDenied: 授权已失去（403）。
    """
    liveVersion = await readAuthoritativePolicyVersion()
    if datasourceId is None or userId is None:
        return liveVersion
    if expectedVersion is not None and liveVersion == expectedVersion and not requiredTables:
        return liveVersion

    try:
        async with getSessionFactory()() as session:
            datasource = await session.get(DataSource, datasourceId)
            if datasource is None:
                raise TableAclUnavailable(
                    MSG_TABLE_ACL_UNAVAILABLE.format(
                        reason=f"数据源 {datasourceId} 不存在"
                    )
                )
            # 开关关闭 ⇒ 表级 ACL 不生效（只保留 L0 可见性，由守卫负责）⇒
            # 这里没有「表授权」可复核，仅返回权威版本健康结果。
            if not datasource.table_acl_enabled:
                return liveVersion
            if _assetModeOf(datasource) == "asset":
                await _assertAssetModeStillAllowed(
                    session,
                    datasourceId=datasourceId,
                    userId=userId,
                    requiredTables=requiredTables,
                )
                return liveVersion
            access = await getDataPermissionService().resolveEffective(
                session,
                user_id=userId,
                datasource_id=datasourceId,
                authoritative=True,
            )
    except (TableAclUnavailable, TableAccessDenied):
        raise
    except Exception as exc:  # noqa: BLE001 - 读授权失败 ⇒ 503，不放行
        raise TableAclUnavailable(
            MSG_TABLE_ACL_UNAVAILABLE.format(reason="敏感操作权限复核失败")
        ) from exc

    if access.fullAccess:
        return liveVersion

    required = _normalizedTables(requiredTables)
    if required:
        missing = sorted(required - access.tables)
        if missing:
            raise TableAccessDenied(
                f"敏感操作依赖的表已失去授权：{', '.join(missing)}",
                datasourceId=datasourceId,
                tables=missing,
            )
    elif not access.tables:
        raise TableAccessDenied(
            f"用户在该数据源上已无任何表授权（ds={datasourceId}）",
            datasourceId=datasourceId,
            tables=[],
        )
    return liveVersion


async def _assertAssetModeStillAllowed(
    session: AsyncSession,
    *,
    datasourceId: int,
    userId: int,
    requiredTables: frozenset[str],
) -> None:
    """资产口径的复核：仍持有（所需）资产授权，否则拒绝。"""
    assetAccess = await resolveEffectiveAssets(
        session, user_id=userId, datasource_id=datasourceId
    )
    if assetAccess.fullAccess:
        return
    if requiredTables:
        allowedNames = {
            (parsed.name if parsed is not None else "").upper()
            for parsed in (
                parseCanonicalAssetKey(key) for key in assetAccess.assets
            )
        }
        missing = sorted(_normalizedTables(requiredTables) - allowedNames)
        if missing:
            raise TableAccessDenied(
                f"敏感操作依赖的资产已失去授权：{', '.join(missing)}",
                datasourceId=datasourceId,
                tables=missing,
            )
    elif not assetAccess.assets:
        raise TableAccessDenied(
            f"用户在该数据源上已无任何资产授权（ds={datasourceId}）",
            datasourceId=datasourceId,
            tables=[],
        )


def _normalizedTables(tables: frozenset[str]) -> set[str]:
    return {
        normalized
        for name in tables
        if (normalized := normalizeTableName(name)) is not None
    }


def _assetModeOf(datasource: DataSource) -> str:
    mode = (datasource.table_acl_asset_mode or "legacy").strip().lower()
    return mode if mode in ("legacy", "asset") else "legacy"


async def revalidateSessionDataAccess(
    session: AsyncSession,
    *,
    sessionId: str,
    userId: int | None,
) -> int:
    """会话导出 / 回放前的复核：按会话查询状态里绑定的数据源逐个复核。

    会话可能跨多个数据源；任一源上失去全部授权 ⇒ 拒绝整次交付。没有绑定
    数据源的会话只做「权威版本可读」检查。
    """
    liveVersion = await readAuthoritativePolicyVersion()
    if userId is None:
        return liveVersion
    datasourceIds = (
        await session.execute(
            select(SessionQueryState.datasource_id)
            .where(
                SessionQueryState.session_id == sessionId,
                SessionQueryState.datasource_id.is_not(None),
            )
            .distinct()
        )
    ).scalars().all()
    for datasourceId in datasourceIds:
        await assertSensitiveAccessCurrent(
            datasourceId=int(datasourceId),
            userId=userId,
        )
    return liveVersion


# ---------------------------------------------------------------------------
# 已生成文件的交付闸（C06）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SensitiveArtifact:
    """一个已生成、待领取的受保护文件。

    生产侧（PDF 导出）当前是「生成即返回」单请求；本注册表为**两段式交付**
    （先生成、后下载）提供真实的二次授权闸，并作为 C06 的可验证载体。
    """

    artifactKey: str
    datasourceId: int | None
    userId: int
    policyVersion: int
    requiredTables: frozenset[str] = frozenset()
    createdAt: datetime = field(default_factory=datetime.now)
    consumed: bool = False


class SensitiveArtifactRegistry:
    """进程内「已生成未领取」台账；领取前必须通过 ``claim`` 的权威复核。"""

    def __init__(self) -> None:
        self._artifacts: dict[str, SensitiveArtifact] = {}

    def register(
        self,
        *,
        artifactKey: str,
        userId: int,
        datasourceId: int | None = None,
        policyVersion: int = 0,
        requiredTables: frozenset[str] = frozenset(),
    ) -> SensitiveArtifact:
        artifact = SensitiveArtifact(
            artifactKey=artifactKey,
            datasourceId=datasourceId,
            userId=userId,
            policyVersion=int(policyVersion),
            requiredTables=frozenset(requiredTables),
        )
        self._artifacts[artifactKey] = artifact
        return artifact

    async def claim(self, artifactKey: str) -> SensitiveArtifact:
        """领取交付物：先权威复核，失败 ⇒ 拒绝且不标记已领取。"""
        artifact = self._artifacts.get(artifactKey)
        if artifact is None:
            raise TableAccessDenied("交付物不存在或已过期", datasourceId=0, tables=[])
        if artifact.consumed:
            raise TableAccessDenied("交付物已被领取", datasourceId=0, tables=[])
        await assertSensitiveAccessCurrent(
            datasourceId=artifact.datasourceId,
            userId=artifact.userId,
            requiredTables=artifact.requiredTables,
            expectedVersion=artifact.policyVersion,
        )
        consumed = SensitiveArtifact(
            artifactKey=artifact.artifactKey,
            datasourceId=artifact.datasourceId,
            userId=artifact.userId,
            policyVersion=artifact.policyVersion,
            requiredTables=artifact.requiredTables,
            createdAt=artifact.createdAt,
            consumed=True,
        )
        self._artifacts[artifactKey] = consumed
        return consumed

    def clear(self) -> None:
        self._artifacts.clear()


_artifactRegistry = SensitiveArtifactRegistry()


def getSensitiveArtifactRegistry() -> SensitiveArtifactRegistry:
    return _artifactRegistry
