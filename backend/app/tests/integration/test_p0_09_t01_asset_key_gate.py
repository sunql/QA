"""P0-09 T01 验收：历史 / 敏感路径按**完整资产键**判定，不再降为裸表名。

任务书 T01：
> 比较 data_asset_key、data_permission_resolver、sensitive_access_gate 和
> session_access_revalidation。**定位完整资产键被降为裸表名的位置**。复用现有
> 解析器，保持数据源、库、Schema/Owner、类型及名称语义。
>
> 必须交付的验证依据：同名异 Schema 授权差异、缺失资产依赖的处理、行列收窄
> 后的回放结果。

背景（2026-12-13 静态审查）：判定核心 `resolveAssetDecision` 已按完整键判定
（`test_p0_01_acceptance.py::test_c01_same_name_other_owner_denied`），但
**历史回放 / 敏感交付**这条路径把键降成了裸名：

- `sensitive_access_gate._assertAssetModeStillAllowed` 把授权键解析出 ``name``
  再 ``.upper()`` ⇒ ``PURCHASE.ORDER_DETAIL`` 与 ``FINANCE.ORDER_DETAIL`` 不可区分；
- `session_access_revalidation._sqlTablesNoLongerAllowed` 用
  `extractReferencedTables`（裸名）提交复核。

⇒ 「只授权 PURCHASE.ORDER_DETAIL」的用户，历史回放里 FINANCE 同名表的旧结果
仍会展示（J01 失败）。

本文件用 **Oracle** 方言（owner 与未加引号标识符均大写 ⇒ 与 ``schema_cache``
的字面拼写一致），真实 PG + 完整 API 链路。行列收窄的检测依赖执行期策略指纹，
属 B6（P1-03 依赖字段）范围，不在本批。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.exceptions import TableAccessDenied, TableAclUnavailable
from app.domain.models import SessionMessage, SessionQueryState
from app.services.sensitive_access_gate import assertSensitiveAccessCurrent
from app.services.session_access_revalidation import ISOLATED_HISTORY_CONTENT
from app.tests.integration.test_p0_01_acceptance import (
    _assetKey,
    _grantAsset,
    _mkDatasource,
    _mkUser,
    _seedCatalog,
    _unique,
)

pytestmark = pytest.mark.asyncio

VISIBLE_ANSWER = "PURCHASE 口径的旧回答（可见）"
HIDDEN_ANSWER = "FINANCE 口径的旧回答（应被隔离）"


async def _seedHistory(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
    rows: list[tuple[str, str]],
) -> None:
    """种入本人会话：user 行 + 若干 assistant 行（各带 SQL）+ 查询状态。"""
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
    for content, sql in rows:
        dbSession.add(
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content=content,
                sql_generated=sql,
                channel="chat",
                user_id=owner,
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


async def _seedOwnersAndDatasource(
    dbSession: AsyncSession,
) -> tuple[object, object, int, int]:
    """Oracle 数据源 + 两个同名异 owner 的目录条目 + 只授权 PURCHASE。"""
    ds = await _mkDatasource(
        dbSession,
        name=_unique("t01-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
        assetMode="asset",
    )
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t01-role"))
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
    return ds, user, ds.id, role.id


# ---------------------------------------------------------------------------
# J01：同名异 owner —— 历史回放按完整键判定
# ---------------------------------------------------------------------------


async def test_history_isolates_same_name_other_owner(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """只授权 PURCHASE.ORDER_DETAIL 时，FINANCE 同名表的旧回答必须被隔离。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedHistory(
        db_session,
        sessionId="s-t01-owners",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            (VISIBLE_ANSWER, "SELECT ID FROM PURCHASE.ORDER_DETAIL"),
            (HIDDEN_ANSWER, "SELECT ID FROM FINANCE.ORDER_DETAIL"),
        ],
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-owners/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert VISIBLE_ANSWER in resp.text, "被授权的 owner 的旧结果应保留"
    assert HIDDEN_ANSWER not in resp.text, "同名异 owner 的旧结果不得展示"
    assert ISOLATED_HISTORY_CONTENT in resp.text


async def test_history_isolation_is_per_message(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """隔离只作用在失权那条：同会话里另一条合法回答不被牵连。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedHistory(
        db_session,
        sessionId="s-t01-per-message",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            (VISIBLE_ANSWER, "SELECT ID FROM PURCHASE.ORDER_DETAIL"),
            (HIDDEN_ANSWER, "SELECT ID FROM FINANCE.ORDER_DETAIL"),
        ],
    )

    body = (
        await pg_client.get(
            "/api/v1/sessions/s-t01-per-message/messages",
            headers={"X-User-Id": user.username},
        )
    ).json()
    assistantContents = [
        message["content"]
        for message in body["messages"]
        if message["role"] == "assistant"
    ]

    assert assistantContents == [VISIBLE_ANSWER, ISOLATED_HISTORY_CONTENT]


async def test_history_not_isolated_when_table_acl_disabled(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """`table_acl_enabled=false` 时与执行层同序：不做资产复核、不隔离。

    两个列是独立的（asset 模式可以先于总开关编排）；只看 mode 不看 master
    switch 会把「管理员已关掉表级 ACL」的源的历史无谓隔离。
    """
    ds = await _mkDatasource(
        db_session,
        name=_unique("t01-acloff-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
        tableAclEnabled=False,
        assetMode="asset",
    )
    user, _, _ = await _mkUser(db_session, roleCode=_unique("t01-acloff-role"))
    await _seedHistory(
        db_session,
        sessionId="s-t01-acloff",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[(VISIBLE_ANSWER, "SELECT ID FROM PURCHASE.ORDER_DETAIL")],
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-acloff/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert VISIBLE_ANSWER in resp.text


async def test_catalog_is_loaded_once_per_history_request(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """逐条消息复核必须复用同一份目录（否则每条 SQL 都重读整表 schema_cache）。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedHistory(
        db_session,
        sessionId="s-t01-catalog-once",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            (VISIBLE_ANSWER, "SELECT ID FROM PURCHASE.ORDER_DETAIL"),
            ("第二条", "SELECT ID FROM PURCHASE.ORDER_DETAIL"),
            (HIDDEN_ANSWER, "SELECT ID FROM FINANCE.ORDER_DETAIL"),
        ],
    )

    import app.services.data_permission_resolver as resolverModule

    realLoader = resolverModule.loadDatasourceAssetCatalog
    calls: list[int] = []

    async def countingLoader(session, *, datasourceId):
        calls.append(datasourceId)
        return await realLoader(session, datasourceId=datasourceId)

    monkeypatch.setattr(
        resolverModule, "loadDatasourceAssetCatalog", countingLoader
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-catalog-once/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert calls.count(ds.id) == 1, f"目录应按请求加载一次，实得 {calls}"


async def _seedMultiStepMessage(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
    stepSql: str,
    content: str,
) -> None:
    """种入一条多步汇总消息：顶层无 SQL，结果行在 steps_snapshot 里。"""
    now = datetime.now(UTC)
    dbSession.add_all(
        [
            SessionMessage(
                session_id=sessionId,
                role="user",
                content="多步问题",
                channel="chat",
                user_id=owner,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id=sessionId,
                role="assistant",
                content=content,
                sql_generated=None,
                steps_snapshot=[
                    {
                        "stepIndex": 1,
                        "sql": stepSql,
                        "chartOption": {"columns": ["ID"], "rows": [[1]]},
                    }
                ],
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


async def test_multi_step_snapshot_other_owner_is_isolated(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """多步汇总（顶层 sql=NULL）也必须逐步按完整资产键复核。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedMultiStepMessage(
        db_session,
        sessionId="s-t01-multistep-bad",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        stepSql="SELECT ID FROM FINANCE.ORDER_DETAIL",
        content=HIDDEN_ANSWER,
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-multistep-bad/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert HIDDEN_ANSWER not in resp.text
    assert ISOLATED_HISTORY_CONTENT in resp.text


async def test_multi_step_snapshot_granted_owner_is_visible(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """多步汇总的每一步都在授权范围内 ⇒ 正常展示（防过度隔离）。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedMultiStepMessage(
        db_session,
        sessionId="s-t01-multistep-ok",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        stepSql="SELECT ID FROM PURCHASE.ORDER_DETAIL",
        content=VISIBLE_ANSWER,
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-multistep-ok/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert VISIBLE_ANSWER in resp.text
    assert ISOLATED_HISTORY_CONTENT not in resp.text


# ---------------------------------------------------------------------------
# 敏感闸门的契约：asset 模式只认完整键；两种口径不得混用
# ---------------------------------------------------------------------------


async def test_sensitive_gate_compares_full_asset_keys(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """asset 模式：requiredAssets 按完整键比对（同名的另一个 owner ⇒ 403）。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    purchaseKey = _assetKey(
        datasourceId=ds.id, owner="PURCHASE", name="ORDER_DETAIL", database="THBI"
    )
    financeKey = _assetKey(
        datasourceId=ds.id, owner="FINANCE", name="ORDER_DETAIL", database="THBI"
    )

    await assertSensitiveAccessCurrent(
        datasourceId=ds.id,
        userId=user.id,
        requiredAssets=frozenset({purchaseKey}),
    )

    with pytest.raises(TableAccessDenied):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id,
            userId=user.id,
            requiredAssets=frozenset({financeKey}),
        )


async def test_sensitive_gate_refuses_dependencies_without_identity(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """声明了依赖却缺数据源 / 主体 ⇒ 503，不得当成「无需复核」放行。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    key = _assetKey(
        datasourceId=ds.id, owner="PURCHASE", name="ORDER_DETAIL", database="THBI"
    )

    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=None,
            userId=user.id,
            requiredAssets=frozenset({key}),
        )

    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id,
            userId=None,
            requiredAssets=frozenset({key}),
        )


async def test_sensitive_gate_rejects_legacy_names_in_asset_mode(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """asset 模式收到裸表名 ⇒ 受控失败（503），不得按名字放行。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)

    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id,
            userId=user.id,
            requiredTables=frozenset({"ORDER_DETAIL"}),
        )


async def test_sensitive_gate_rejects_asset_keys_in_legacy_mode(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """legacy 模式收到资产键 ⇒ 受控失败（503），两种口径不得混用。"""
    ds = await _mkDatasource(
        db_session,
        name=_unique("t01-legacy-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
        assetMode="legacy",
    )
    user, _, _ = await _mkUser(db_session, roleCode=_unique("t01-legacy-role"))
    key = _assetKey(
        datasourceId=ds.id, owner="PURCHASE", name="ORDER_DETAIL", database="THBI"
    )

    with pytest.raises(TableAclUnavailable):
        await assertSensitiveAccessCurrent(
            datasourceId=ds.id,
            userId=user.id,
            requiredAssets=frozenset({key}),
        )


async def test_asset_mode_normalization_is_identical_across_modules() -> None:
    """`data_access_guard` 与 `sensitive_access_gate` 的口径归一必须逐值一致。

    两处各有一份 `assetModeOf`（执行层与交付层）；口径漂移会让「执行放行、
    回放拒绝」或反之 —— 用一次穷举把两份实现钉在一起。
    """
    from types import SimpleNamespace

    from app.services.data_access_guard import _assetModeOf as guardMode
    from app.services.sensitive_access_gate import assetModeOf

    for value in (None, "", "legacy", "asset", "ASSET", " asset ", "weird"):
        ds = SimpleNamespace(table_acl_asset_mode=value)
        assert assetModeOf(ds) == guardMode(ds), value


# ---------------------------------------------------------------------------
# 缺失依赖：解析不出完整键 ⇒ 隔离那条结果（不是整段放行，也不是假 503）
# ---------------------------------------------------------------------------


async def test_history_without_catalog_is_isolated_not_leaked(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """asset 模式但目录为空 ⇒ 无法解析引用 ⇒ 隔离该条（200 + 中性占位）。"""
    ds = await _mkDatasource(
        db_session,
        name=_unique("t01-nocat-ds"),
        dsType=DataSourceType.ORACLE,
        database="THBI",
        username="APPUSER",
        assetMode="asset",
    )
    user, role, _ = await _mkUser(db_session, roleCode=_unique("t01-nocat-role"))
    assert role is not None
    await _grantAsset(
        db_session,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="PURCHASE",
        name="ORDER_DETAIL",
        database="THBI",
    )
    await _seedHistory(
        db_session,
        sessionId="s-t01-nocat",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[(HIDDEN_ANSWER, "SELECT ID FROM ORDER_DETAIL")],
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-nocat/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert HIDDEN_ANSWER not in resp.text
    assert ISOLATED_HISTORY_CONTENT in resp.text


async def test_history_with_unresolvable_reference_is_isolated(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """目录里查不到的引用 ⇒ 无法证明安全 ⇒ 隔离。"""
    ds, user, _, _ = await _seedOwnersAndDatasource(db_session)
    await _seedHistory(
        db_session,
        sessionId="s-t01-unresolved",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[(HIDDEN_ANSWER, "SELECT ID FROM PURCHASE.NO_SUCH_TABLE")],
    )

    resp = await pg_client.get(
        "/api/v1/sessions/s-t01-unresolved/messages",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert HIDDEN_ANSWER not in resp.text
    assert ISOLATED_HISTORY_CONTENT in resp.text
