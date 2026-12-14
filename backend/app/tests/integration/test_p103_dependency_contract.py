"""P1-03.T01 集成验证：执行时权限指纹的两段链路（0209）。

**链路拆两段验证**（全链路 chat 测试用假适配器 ⇒ 守卫不跑 ⇒ 无法端到端）：

1. **守卫记录段**：asset 模式判定通过 ⇒ ``policy_decision_recorder`` 留下快照
   （指纹 = ``PermissionDecision.policyVersion``，资产 = 判定通过的引用）；
2. **落库写入段**：``_storeSessionMessages`` 从 ContextVar 读取快照，随
   assistant 行落 ``policy_fingerprint`` / ``policy_version`` / ``policy_assets``。

未知语义：无快照 ⇒ 三列 NULL（存量路径 / 闲聊 / system 域）。

数据源用 **asset 模式**（legacy 无结构化判定 ⇒ 不记录）。真实 PG + 完整守卫链路。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.exceptions import TableAccessDenied
from app.domain.models import DataPermissionAssetGrant, SessionMessage
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.chat_service import ChatService
from app.services.data_access_guard import assertTablesAllowed
from app.services.policy_decision_recorder import (
    PolicyDecisionSnapshot,
    clearPolicyDecision,
    peekPolicyDecision,
    recordPolicyDecision,
)
from app.tests.integration.test_chat_api import _seed
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _seedCatalog,
    _unique,
)

pytestmark = pytest.mark.asyncio


async def _setupAssetDatasource(dbSession: AsyncSession) -> tuple[object, object]:
    """asset 模式数据源 + 目录 + 角色全表授权 + 真实用户（dbUserId 非空）。"""
    from app.tests.integration.test_table_acl_end_to_end import _mkUser

    config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = "THBI"
    await dbSession.commit()
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("ZJTH", "ZJTH", ["PRECEIPT"])],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p103-role"))
    assert role is not None
    # asset 模式 ⇒ 授权必须写 DataPermissionAssetGrant（_grant 写的是 legacy 行）
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="ZJTH",
        name="PRECEIPT",
        database="THBI",
    )
    await dbSession.commit()
    return user, ds


class TestGuardRecordsSnapshot:
    async def test_allow_leaves_snapshot_with_fingerprint_and_assets(
        self, dbSession: AsyncSession
    ) -> None:
        """asset 判定通过 ⇒ ContextVar 留快照：指纹 16 hex + 引用资产。"""
        clearPolicyDecision()
        user, ds = await _setupAssetDatasource(dbSession)

        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            query = await assertTablesAllowed(
                session=dbSession,
                datasourceId=ds.id,
                sql="SELECT ID FROM ZJTH.PRECEIPT",
            )
        finally:
            resetScope(token)

        snapshot = peekPolicyDecision()
        assert snapshot is not None, "判定通过必须留下执行时快照"
        assert snapshot.datasourceId == ds.id
        assert len(snapshot.fingerprint) == 16, "指纹 = SHA-256[:16]"
        assert any(
            "PRECEIPT" in asset for asset in snapshot.assets
        ), f"快照资产应含引用的表：{snapshot.assets}"
        # 返回值契约不受影响（T06 行为不变）
        assert "PRECEIPT" in query.sql.upper()

    async def test_denied_execution_leaves_no_snapshot(
        self, dbSession: AsyncSession
    ) -> None:
        """判定被拒 ⇒ 不留快照（被拒的 SQL 不会产出回答）。"""
        clearPolicyDecision()
        user, ds = await _setupAssetDatasource(dbSession)
        # 收走授权：删掉角色授权行
        await dbSession.execute(
            delete(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.datasource_id == ds.id
            )
        )
        await dbSession.commit()

        token = setScope(
            RequestScope(
                scope_kind="user",
                user_id=user.id,
                role_codes=("member",),
                datasource_id=ds.id,
                application="chat",
                username=user.username,
            )
        )
        try:
            with pytest.raises(TableAccessDenied):
                await assertTablesAllowed(
                    session=dbSession,
                    datasourceId=ds.id,
                    sql="SELECT ID FROM ZJTH.PRECEIPT",
                )
        finally:
            resetScope(token)

        assert peekPolicyDecision() is None, "拒绝路径不得留快照"


class TestWriterPersistsSnapshot:
    async def test_store_messages_persists_snapshot_columns(
        self, dbSession: AsyncSession
    ) -> None:
        """落库段：ContextVar 有快照 ⇒ assistant 行带三列；user 行不带。"""
        clearPolicyDecision()
        recordPolicyDecision(
            PolicyDecisionSnapshot(
                datasourceId=1,
                fingerprint="3f9a1c2d4e5b6071",
                assets=frozenset({"v1:UNKNOWN:THBI:ZJTH:PRECEIPT"}),
            )
        )

        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-writer",
            question="各供应商的收货数量汇总",
            answer="查询完成",
            sql="SELECT NAME, SUM(QTY) FROM PRECEIPT GROUP BY NAME",
            routing_layer="L1",
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage)
                    .where(SessionMessage.session_id == "s-p103-writer")
                    .order_by(SessionMessage.id.asc())
                )
            )
            .scalars()
            .all()
        )
        assistantRows = [r for r in rows if r.role == "assistant"]
        assert len(assistantRows) == 1
        target = assistantRows[0]
        assert target.policy_fingerprint == "3f9a1c2d4e5b6071"
        assert target.policy_version is not None, "单调计数随落库读取"
        assert target.policy_assets == ["v1:UNKNOWN:THBI:ZJTH:PRECEIPT"]
        userRows = [r for r in rows if r.role == "user"]
        assert userRows[0].policy_fingerprint is None, "快照描述回答的执行依赖"

    async def test_no_snapshot_means_unknown_columns(
        self, dbSession: AsyncSession
    ) -> None:
        """无快照（存量路径 / 闲聊）⇒ 三列 NULL = 未知语义。"""
        clearPolicyDecision()
        svc = ChatService()
        await svc._storeSessionMessages(
            dbSession,
            "s-p103-writer-unknown",
            question="你好",
            answer="你好，有什么可以帮您？",
            sql=None,
        )

        rows = (
            (
                await dbSession.execute(
                    select(SessionMessage).where(
                        SessionMessage.session_id == "s-p103-writer-unknown"
                    )
                )
            )
            .scalars()
            .all()
        )
        assistantRows = [r for r in rows if r.role == "assistant"]
        assert assistantRows[0].policy_fingerprint is None
        assert assistantRows[0].policy_version is None
        assert assistantRows[0].policy_assets is None
