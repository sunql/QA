"""P0-09 T02：``session_query_state`` 的失权轮次不得进入续问注入。

续问上下文有两个来源：``session_message``（已由 ``/messages`` 同一求值器过滤）
与 ``session_query_state`` 的 ``last_sql`` / ``last_plan`` / ``recent_rounds``。
本文件钉住第二条：上一轮 SQL 失权 ⇒ 整块不注入；历史轮次逐条剔除。

真实 PostgreSQL（unit/conftest 强制真实库）。
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    DataPermissionAssetGrant,
    DataSource,
    Role,
    SchemaCache,
    SessionMessage,
    SessionQueryState,
    User,
    UserRole,
)
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.history_visibility import stateForPrompt

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _installSessionFactory(pg_engine, monkeypatch):
    """把全局会话工厂钉到本用例的引擎上。

    权威复核（``assertSensitiveAccessCurrent``）刻意用**独立短会话**读版本 /
    重新解析授权；单元测试若不安装工厂，它会落到进程级单例（属于别的用例、
    可能绑在已关闭的事件循环上）⇒ ``Future attached to a different loop``。
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker

    import app.infrastructure.database as dbModule

    factory = async_sessionmaker(
        pg_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    monkeypatch.setattr(dbModule, "_sessionFactory", factory)
    monkeypatch.setattr(dbModule, "_engine", pg_engine)

VISIBLE_SQL = "SELECT ID FROM PURCHASE.ORDER_DETAIL"
HIDDEN_SQL = "SELECT ID FROM FINANCE.ORDER_DETAIL"
_DB = "THBI"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def _assetKey(owner: str, name: str) -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=0,
            database=_DB,
            owner=owner,
            objectType="UNKNOWN",
            name=name,
        )
    )


async def _setup(dbSession: AsyncSession) -> tuple[DataSource, User, CurrentUser]:
    ds = DataSource(
        name=_unique("vis-ds"),
        type=DataSourceType.ORACLE,
        host="unused.invalid",
        port=1521,
        database_name=_DB,
        username="APPUSER",
        password_encrypted="x",
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    dbSession.add(ds)
    await dbSession.flush()
    dbSession.add_all([
        SchemaCache(
            datasource_id=ds.id,
            schema_name="PURCHASE",
            schema_data=[
                {"table_name": "ORDER_DETAIL", "owner": "PURCHASE", "columns": [{"column_name": "ID"}]}
            ],
            schema_version="v-test",
        ),
        SchemaCache(
            datasource_id=ds.id,
            schema_name="FINANCE",
            schema_data=[
                {"table_name": "ORDER_DETAIL", "owner": "FINANCE", "columns": [{"column_name": "ID"}]}
            ],
            schema_version="v-test",
        ),
    ])
    user = User(username=_unique("vis-user"), display_name="vis user")
    dbSession.add(user)
    await dbSession.flush()
    role = Role(code=_unique("vis-role"), name="vis role")
    dbSession.add(role)
    await dbSession.flush()
    dbSession.add(UserRole(user_id=user.id, role_id=role.id))
    dbSession.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.ROLE.value,
            subject_id=role.id,
            datasource_id=ds.id,
            asset_key=_assetKey("PURCHASE", "ORDER_DETAIL"),
            object_type="UNKNOWN",
            owner_name="PURCHASE",
            object_name="ORDER_DETAIL",
        )
    )
    await dbSession.commit()
    currentUser = CurrentUser(
        userId=user.username,
        roles=(),
        dbUserId=user.id,
    )
    return ds, user, currentUser


async def test_state_with_revoked_last_sql_is_removed_from_prompt(
    dbSession: AsyncSession,
) -> None:
    ds, user, currentUser = await _setup(dbSession)
    state = SessionQueryState(
        session_id=_unique("s-vis"),
        datasource_id=ds.id,
        user_id=user.id,
        last_question="上个月各供应商的订单金额",
        last_plan={"selectedClasses": ["FINANCE"]},
        last_sql=HIDDEN_SQL,
        last_result_columns=["ID"],
        recent_rounds=[
            {"q": "更早的问题", "s": VISIBLE_SQL},
            {"q": "失权的问题", "s": HIDDEN_SQL},
        ],
        turn_count=2,
    )
    dbSession.add(state)
    await dbSession.commit()

    view = await stateForPrompt(dbSession, state=state, user=currentUser)

    assert view.last_sql is None
    assert view.last_plan is None
    assert view.last_result_columns is None
    assert view.last_question is None
    assert view.recent_rounds == [{"q": "更早的问题", "s": VISIBLE_SQL}]


async def test_state_with_allowed_last_sql_is_preserved(
    dbSession: AsyncSession,
) -> None:
    ds, user, currentUser = await _setup(dbSession)
    state = SessionQueryState(
        session_id=_unique("s-vis-ok"),
        datasource_id=ds.id,
        user_id=user.id,
        last_question="各供应商的订单明细",
        last_plan=None,
        last_sql=VISIBLE_SQL,
        last_result_columns=["ID"],
        recent_rounds=[{"q": "更早", "s": VISIBLE_SQL}],
        turn_count=1,
    )
    dbSession.add(state)
    await dbSession.commit()

    view = await stateForPrompt(dbSession, state=state, user=currentUser)

    assert view.last_sql == VISIBLE_SQL
    assert view.last_result_columns == ["ID"]
    assert view.last_question == "各供应商的订单明细"
    assert view.recent_rounds == [{"q": "更早", "s": VISIBLE_SQL}]


async def test_unverified_identity_keeps_state_unchanged(
    dbSession: AsyncSession,
) -> None:
    """无身份（dbUserId=None）⇒ 原样返回（与 C05「无身份不判」同口径）。"""
    ds, user, _currentUser = await _setup(dbSession)
    state = SessionQueryState(
        session_id=_unique("s-vis-anon"),
        datasource_id=ds.id,
        user_id=user.id,
        last_sql=HIDDEN_SQL,
        turn_count=1,
    )
    anonymous = CurrentUser(userId="anonymous", roles=(), dbUserId=None)

    view = await stateForPrompt(dbSession, state=state, user=anonymous)

    assert view is state


async def test_state_without_last_sql_follows_last_assistant_message(
    dbSession: AsyncSession,
) -> None:
    """多步汇总的 last_sql 恒为 NULL ⇒ 以**最后一条 assistant 消息**为准。

    只看 last_sql 会让隐藏多步回答的计划 / 继承字段漏进注入。
    """
    ds, user, currentUser = await _setup(dbSession)
    sid = _unique("s-vis-multistep")
    dbSession.add_all([
        SessionMessage(
            session_id=sid,
            role="assistant",
            content="多步汇总答案",
            sql_generated=HIDDEN_SQL,
            channel="chat",
            user_id=user.username,
        ),
        SessionQueryState(
            session_id=sid,
            datasource_id=ds.id,
            user_id=user.id,
            last_question="上个月各供应商金额",
            last_plan={"selectedClasses": ["FINANCE"]},
            last_sql=None,
            inheritance_snapshot={"inherited_metric": "AMOUNT"},
            turn_count=1,
        ),
    ])
    await dbSession.commit()
    state = (
        await dbSession.execute(
            select(SessionQueryState).where(SessionQueryState.session_id == sid)
        )
    ).scalar_one()

    view = await stateForPrompt(dbSession, state=state, user=currentUser)

    assert view.last_plan is None
    assert view.last_question is None
    assert view.inheritance_snapshot is None


async def test_state_without_last_sql_keeps_allowed_last_message(
    dbSession: AsyncSession,
) -> None:
    ds, user, currentUser = await _setup(dbSession)
    sid = _unique("s-vis-multistep-ok")
    dbSession.add_all([
        SessionMessage(
            session_id=sid,
            role="assistant",
            content="多步汇总答案",
            sql_generated=VISIBLE_SQL,
            channel="chat",
            user_id=user.username,
        ),
        SessionQueryState(
            session_id=sid,
            datasource_id=ds.id,
            user_id=user.id,
            last_question="上个月各供应商金额",
            last_plan=None,
            last_sql=None,
            turn_count=1,
        ),
    ])
    await dbSession.commit()
    state = (
        await dbSession.execute(
            select(SessionQueryState).where(SessionQueryState.session_id == sid)
        )
    ).scalar_one()

    view = await stateForPrompt(dbSession, state=state, user=currentUser)

    assert view.last_question == "上个月各供应商金额"
