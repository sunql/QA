"""D07 · P0-09 跨线联合验收（G1）—— **共享夹具**。

拆出来是为了让两个用例文件都低于仓库的文件规模上限（≤800 行），并避免
「asset 模式世界」在两个文件里各写一份（口径漂移的温床）。

仅测试辅助；不参与生产路径。提供的都是**真实行**（真实 PG + 真实授权 +
真实目录），不是替身。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import SessionMessage, SessionQueryState
from app.services.data_permission_service import getDataPermissionService
from app.tests.integration.test_chat_api import _seed
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _seedCatalog,
    _unique,
)

__all__ = [
    "DATABASE",
    "FINANCE_SQL",
    "OWNER",
    "TABLE",
    "TABLE_B",
    "currentFingerprint",
    "grantOwner",
    "installChatFakes",
    "seedHistory",
    "setupAssetWorld",
]

#: 受控世界的固定口径（ZJTH owner，THBI 库）。
OWNER = "ZJTH"
TABLE = "PRECEIPT"
#: 第二张受控表（多步用例的第二步依赖 ⇒ 两步指纹有区分度）。
TABLE_B = "PSUPPLIER"
DATABASE = "THBI"

#: 同名异 owner 的资产（**不授权** ⇒ 它的历史回答必须隔离）。
FINANCE_SQL = "SELECT ID FROM FINANCE.ORDER_DETAIL"


async def setupAssetWorld(
    dbSession: AsyncSession,
    *,
    grants: tuple[tuple[str, list[str] | None], ...] | None = None,
    extraOwners: tuple[str, ...] = (),
) -> tuple[object, object, object, int]:
    """asset 模式数据源 + 目录 + 角色授权 + 真实用户。

    Args:
        grants: ``((表名, 允许列), ...)`` —— 每张表一条资产授权。``None`` ⇒
            只授权受控表且不限制列。用于制造**列级收窄**与**多资产多步**。
        extraOwners: 除受控表外，额外登记的同名异 owner（用于同名歧义）。

    Returns:
        ``(config, user, ds, roleId)`` —— ``config`` 是本数据源用的模型配置
        （续问用例要拿它装假路由）。
    """
    from app.tests.integration.test_table_acl_end_to_end import _mkUser

    config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = DATABASE
    await dbSession.commit()
    grantSpecs = grants if grants is not None else ((TABLE, None),)
    tableNames = [name for name, _cols in grantSpecs]
    catalogRows = [(OWNER, OWNER, tableNames)]
    catalogRows += [(o, o, ["ORDER_DETAIL"]) for o in extraOwners]
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=catalogRows,
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("d07-role"))
    assert role is not None
    for name, columns in grantSpecs:
        await _grantAsset(
            dbSession,
            datasourceId=ds.id,
            subjectType=GrantSubjectType.ROLE.value,
            subjectId=role.id,
            owner=OWNER,
            name=name,
            database=DATABASE,
            allowedColumns=columns,
        )
    await dbSession.commit()
    return config, user, ds, role.id


async def grantOwner(
    dbSession: AsyncSession,
    *,
    ds,
    roleId: int,
    owner: str,
    name: str,
    allowedColumns: list[str] | None = None,
) -> None:
    """给同一角色补一条资产授权（另一 owner 的同名表）。"""
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=roleId,
        owner=owner,
        name=name,
        database=DATABASE,
        allowedColumns=allowedColumns,
    )
    await dbSession.commit()


async def seedHistory(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
    rows: list[dict],
) -> None:
    """种入历史消息行（``rows`` 每项描述一条 assistant 行）。"""
    now = datetime.now(UTC)
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="user",
            content="历史问题",
            channel="chat",
            user_id=owner,
            created_time=now,
            updated_time=now,
        )
    )
    for item in rows:
        dbSession.add(
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content=item["content"],
                sql_generated=item.get("sql"),
                channel="chat",
                user_id=owner,
                policy_fingerprint=item.get("fingerprint"),
                policy_assets=item.get("assets"),
                citations=item.get("citations"),
                created_time=now,
                updated_time=now,
            )
        )
    dbSession.add(
        SessionQueryState(
            session_id=sessionId,
            datasource_id=datasourceId,
            user_id=userId,
            turn_count=1,
        )
    )
    await dbSession.commit()


async def currentFingerprint(
    dbSession: AsyncSession, *, user, ds, sql: str
) -> str:
    """当前授权下这条 SQL 的判定指纹（**历史可见性路径用的同一个算子**）。

    用 ``computeCurrentFingerprint``（``history_visibility._currentFingerprintCached``
    调的就是它），而不是执行守卫 ``assertTablesAllowed``：两者口径一致，但
    **收窄后旧 SQL 可能已不可执行**（列被收走 ⇒ 守卫直接 403），而历史可见性
    仍要算出「当前指纹」来与消息上记录的指纹比对 ⇒ 收窄本身不应让取证脚本
    提前失败。
    """
    from app.services.data_permission_resolver import computeCurrentFingerprint

    fingerprint = await computeCurrentFingerprint(
        dbSession,
        datasource=ds,
        sql=sql,
        user_id=user.id,
        username=user.username,
    )
    assert fingerprint, "前置：当前授权下应能算出判定指纹"
    return fingerprint


async def installChatFakes(
    monkeypatch: pytest.MonkeyPatch, dbSession: AsyncSession, config
):
    """装上聊天链路的假模型/假适配器（记录 prompt 以便断言上下文内容）。

    同时把测试模型登记进受控数据白名单（``LLM_CONTROLLED_DATA_ALLOWED_MODELS``）——
    否则受控数据（``table_acl_enabled``）闸会把续问直接拦下，与用例要验证的
    「可见集合」无关。

    Returns:
        记录了每次调用 prompt 的假 LLM。
    """
    import app.api.v1.chat as chatModule
    from app.models.system_config import SystemConfig
    from app.tests.integration.test_chat_api import (
        _FakeAdapter,
        _PipelineLlm,
        _RouterFor,
        _StubEmbeddingService,
    )

    llm = _PipelineLlm()
    monkeypatch.setattr(chatModule._service, "_modelRouter", _RouterFor(config))
    monkeypatch.setattr(chatModule._service, "_llmFactory", lambda c: llm)
    monkeypatch.setattr(
        chatModule._service, "_adapterProvider", lambda dsId, dsObj: _FakeAdapter()
    )
    monkeypatch.setattr(
        chatModule._service, "_embedding", _StubEmbeddingService()
    )
    dbSession.add(
        SystemConfig(
            key="LLM_CONTROLLED_DATA_ALLOWED_MODELS",
            value=config.model_name,
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()
    return llm
