"""P0-09 V1.2 增量验收：复制可见性过滤、复制原子性、PDF 交付前复核。

覆盖任务书 V1.2 §3：

- **T02（统一可见内容）**：复制（fork）取源后、构造新行前按**当前**可见性逐条
  过滤 ⇒ 失权回答不得被复制进个人副本；PDF 在 **build 之后、交付之前**重验确切
  依赖 ⇒ 窗口内撤权则**不交付字节**（J05/X02）。
- **T03（复制与管理员边界）**：副本写入与归属登记**同一事务** ⇒ 登记失败不留
  孤立副本（X01）；并发副本与原件隔离。

真实 PostgreSQL + 完整 API 链路；Oracle 方言（owner 大写与目录字面拼写一致）。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import (
    DataPermissionAssetGrant,
    SessionMessage,
    SessionOwnership,
    SessionQueryState,
)
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.session_ownership_service import SOURCE_FORK
from app.tests.integration.test_chat_api import _seed
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _mkUser,
    _seedCatalog,
    _unique,
)

pytestmark = pytest.mark.asyncio

VISIBLE_ANSWER = "PURCHASE 口径的历史回答（可见）"
HIDDEN_ANSWER = "FINANCE 口径的历史回答（复制时不可见）"
VISIBLE_SQL = "SELECT ID FROM PURCHASE.ORDER_DETAIL"
HIDDEN_SQL = "SELECT ID FROM FINANCE.ORDER_DETAIL"


async def _setup(
    dbSession: AsyncSession,
) -> tuple[object, object, str]:
    """asset 模式数据源（Oracle）+ 目录 + 只授权 PURCHASE 的用户。"""
    _config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = "THBI"
    await dbSession.commit()
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("p009-role"))
    assert role is not None
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    return ds, user, _unique("p009-session")


async def _seedSession(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
) -> None:
    now = datetime.now(UTC)
    dbSession.add_all(
        [
            SessionMessage(
                session_id=sessionId,
                role="user",
                content="历史问题",
                channel="chat",
                user_id=owner,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content=VISIBLE_ANSWER,
                sql_generated=VISIBLE_SQL,
                channel="chat",
                user_id=owner,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content=HIDDEN_ANSWER,
                sql_generated=HIDDEN_SQL,
                channel="chat",
                user_id=owner,
                created_time=now,
                updated_time=now,
            ),
            SessionQueryState(
                session_id=sessionId,
                datasource_id=datasourceId,
                user_id=userId,
                turn_count=1,
            ),
        ]
    )
    await dbSession.commit()


async def _messagesOf(
    dbSession: AsyncSession, sessionId: str
) -> list[SessionMessage]:
    return list(
        (
            await dbSession.execute(
                select(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
                .order_by(SessionMessage.id.asc())
            )
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# T02：复制前逐条可见性过滤
# ---------------------------------------------------------------------------


async def test_t02_fork_copies_only_visible_answers(
    pg_client: AsyncClient, dbSession: AsyncSession
) -> None:
    """失权回答不得被复制进个人副本（复制也是一道内容交付口子）。"""
    ds, user, sid = await _setup(dbSession)
    await _seedSession(
        dbSession,
        sessionId=sid,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
    )
    headers = {"X-User-Id": user.username}

    resp = await pg_client.post(f"/api/v1/sessions/{sid}/fork", headers=headers)
    assert resp.status_code == 200, resp.text
    forkId = resp.json()["sessionId"]

    rows = await _messagesOf(dbSession, forkId)
    contents = [row.content for row in rows]
    assert VISIBLE_ANSWER in contents, "仍可见的回答应被复制"
    assert HIDDEN_ANSWER not in contents, "失权回答原文不得被复制"
    # 失权那一行以中性占位出现（图表 / 引用 / 计划 / 步骤 / trace 全清）；
    # SQL 与执行时指纹**保留** —— 副本不复制 session_query_state ⇒ 无数据源
    # 归因 ⇒ 读时隔离（policy_status=unknown），SQL + 指纹正是让这份隔离
    # **可复核**的依赖证据（P1-03.T02 契约）。
    for row in rows:
        if row.content == HIDDEN_ANSWER:
            pytest.fail("失权回答原文被复制进副本")
        if row.content == ISOLATED_HISTORY_CONTENT:
            assert row.chart_option is None
            assert row.chart_type is None
            assert row.citations is None
            assert row.table_option is None
            assert row.steps_snapshot is None
            assert row.query_plan is None
            assert row.agent_trace is None

    # 原件零改动
    original = await _messagesOf(dbSession, sid)
    assert len(original) == 3
    assert any(row.content == HIDDEN_ANSWER for row in original)


async def test_t02_fork_of_all_hidden_session_masks_content(
    pg_client: AsyncClient, dbSession: AsyncSession
) -> None:
    """全部回答当前不可见 ⇒ 副本里只留中性占位（不得有原文）。

    ⚠️ **副本仍然建**：P1-03.T02 契约要求副本保留「已隔离」的 assistant 行
    （有 SQL + 指纹 ⇒ 读时隔离 + policy_status=unknown）；把行整条丢掉会让
    副本彻底没有 assistant 行，读端点无法表达「已隔离」。
    """
    ds, user, sid = await _setup(dbSession)
    now = datetime.now(UTC)
    dbSession.add_all(
        [
            SessionMessage(
                session_id=sid,
                role="assistant",
                content=HIDDEN_ANSWER,
                sql_generated=HIDDEN_SQL,
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
            SessionQueryState(
                session_id=sid,
                datasource_id=ds.id,
                user_id=user.id,
                turn_count=1,
            ),
        ]
    )
    await dbSession.commit()

    resp = await pg_client.post(
        f"/api/v1/sessions/{sid}/fork", headers={"X-User-Id": user.username}
    )
    assert resp.status_code == 200, resp.text
    forkId = resp.json()["sessionId"]
    rows = await _messagesOf(dbSession, forkId)
    assistantRows = [row for row in rows if row.role == "assistant"]
    assert len(assistantRows) == 1
    assert assistantRows[0].content == ISOLATED_HISTORY_CONTENT
    assert HIDDEN_ANSWER not in assistantRows[0].content
    forkCount = (
        await dbSession.execute(
            select(func.count())
            .select_from(SessionOwnership)
            .where(SessionOwnership.source == SOURCE_FORK)
        )
    ).scalar_one()
    assert forkCount == 1, "副本有归属登记（与消息同事务写入）"


# ---------------------------------------------------------------------------
# T03 / X01：副本写入与归属登记同一事务
# ---------------------------------------------------------------------------


async def test_x01_fork_registration_failure_leaves_no_orphan(
    pg_client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """归属登记失败 ⇒ 消息与归属**均无残留**（同一事务整体回滚）。"""
    ds, user, sid = await _setup(dbSession)
    await _seedSession(
        dbSession,
        sessionId=sid,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
    )

    import app.services.session_fork_service as forkService

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("登记故障注入")

    monkeypatch.setattr(forkService, "claimSessionOwnershipInSession", _boom)

    with pytest.raises(RuntimeError, match="登记故障注入"):
        await pg_client.post(
            f"/api/v1/sessions/{sid}/fork", headers={"X-User-Id": user.username}
        )

    forkMessages = (
        await dbSession.execute(
            select(func.count())
            .select_from(SessionMessage)
            .where(SessionMessage.session_id.like("fork-%"))
        )
    ).scalar_one()
    assert forkMessages == 0, "登记失败后不得残留已提交的消息行"
    forkOwners = (
        await dbSession.execute(
            select(func.count())
            .select_from(SessionOwnership)
            .where(SessionOwnership.source == SOURCE_FORK)
        )
    ).scalar_one()
    assert forkOwners == 0


async def test_t03_concurrent_forks_are_isolated_from_source(
    pg_client: AsyncClient, dbSession: AsyncSession
) -> None:
    """并发复制：各自副本独立，原件零改动。"""
    ds, user, sid = await _setup(dbSession)
    await _seedSession(
        dbSession,
        sessionId=sid,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
    )
    headers = {"X-User-Id": user.username}

    first = await pg_client.post(f"/api/v1/sessions/{sid}/fork", headers=headers)
    second = await pg_client.post(f"/api/v1/sessions/{sid}/fork", headers=headers)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    firstId = first.json()["sessionId"]
    secondId = second.json()["sessionId"]
    assert firstId != secondId

    # 两个副本都归本人、互不影响；原件零改动
    for forkId in (firstId, secondId):
        owner = (
            await dbSession.execute(
                select(SessionOwnership).where(
                    SessionOwnership.session_id == forkId
                )
            )
        ).scalar_one()
        assert owner.user_id == user.username
        assert owner.source == SOURCE_FORK
    assert len(await _messagesOf(dbSession, sid)) == 3


# ---------------------------------------------------------------------------
# T02 / J05 / X02：PDF 交付前复核（窗口内撤权 ⇒ 不交付字节）
# ---------------------------------------------------------------------------


async def test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes(
    pg_client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """build 与交付之间撤权 ⇒ 403 且响应体**不含 PDF 字节**。"""
    ds, user, sid = await _setup(dbSession)
    await _seedSession(
        dbSession,
        sessionId=sid,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
    )

    from app.services.session_history_service import SessionHistoryService

    original = SessionHistoryService.buildExportPayload

    async def _revokingBuild(self, session, sessionId, **kwargs):
        """payload 构造完成（= 生成前复核已过）之后撤权 ⇒ 交付前复核必须拦住。"""
        payload = await original(self, session, sessionId, **kwargs)
        await session.execute(
            delete(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.datasource_id == ds.id
            )
        )
        await session.commit()
        return payload

    monkeypatch.setattr(
        SessionHistoryService, "buildExportPayload", _revokingBuild
    )

    resp = await pg_client.post(
        f"/api/v1/sessions/{sid}/export.pdf",
        json={},
        headers={"X-User-Id": user.username},
    )
    assert resp.status_code == 403, resp.text
    assert not resp.content.startswith(b"%PDF-"), "撤权后不得交付 PDF 字节"
