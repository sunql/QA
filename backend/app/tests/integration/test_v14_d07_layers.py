"""D07 · V1.4 —— **拒绝层归属**（X02b / X03 的实际阻断层取证）。

## 为什么要有这个文件（V1.4 增量）

V1.3 的 D07 包（`test_p0_09_v13_d07_scope.py` / `..._doc.py`）对 X02b 与 X03
各给了一条用例，但**两条断言落在不同层**，V1.3 归档没有把「哪一层拒的」写出来：

| 场景 | V1.3 断言 | 实际阻断层 |
|---|---|---|
| X03 | 复制后撤权 ⇒ 读副本 **403** | **会话级**资产复核（`revalidateSessionReadAccess`）|
| X02b | 副本续问 ⇒ 失权回答不进模型上下文 | **逐条**消息可见性求值（`_evaluateVisible`）|

⚠️ **不能把会话级阻断当作逐条指纹已覆盖**：X03 的 403 发生在**加载正文之前**
（`api/v1/session.py` 的 `getSessionMessages` 先调 `revalidateSessionReadAccess`）
⇒ 那条路径上**逐条指纹比对（`_evaluateVisible` 的 `policy_fingerprint` 比对）
根本没被执行**。若把 X03 的 PASS 记成「逐条指纹防线已验」，就是**假绿**。

本文件用**三条鉴别性用例**把两条防线分开钉住：

| 用例 | 鉴别什么 |
|---|---|
| `test_x03_full_revoke_blocks_at_session_level` | 全量撤权 ⇒ **整会话 403**（会话级），响应体是**错误体**（无消息流）|
| `test_x03_narrow_revoke_isolates_at_per_item_fingerprint` | **列级收窄**（资产仍有权 ⇒ 会话级放行）⇒ **200 + 逐条指纹比对**隔离 ⇒ 逐条指纹是**独立**的一条防线 |
| `test_x02b_exclusion_is_per_message_asset_level` | 失权回答：会话级**放行**（200）+ `policyFingerprint` 为空（指纹比对**不适用**）⇒ 排除只能来自**逐条资产级**判定 |

真实 PostgreSQL + 完整 API 链路（`Harness/rules/测试规范.md` 强制要求）。

**防假绿约定**：每条用例都带**前置对照**断言（撤权/收窄前可见），并在写档前用
**变异测试**（改坏生产判定 ⇒ 本用例必须红）逐条验证过。
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DataPermissionAssetGrant,
    SessionMessage,
    SessionQueryState,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.tests.integration.p009_d07_support import (
    DATABASE,
    FINANCE_SQL,
    OWNER,
    TABLE,
    currentFingerprint,
    installChatFakes,
    seedHistory,
    setupAssetWorld,
)
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _seedCatalog,
    _unique,
)

pytestmark = pytest.mark.asyncio

#: 受控表上那条 SQL（与 `p009_d07_support` 同源）。
_SQL = f"SELECT ID, AMOUNT FROM {OWNER}.{TABLE}"
#: 旧聚合标记（撤权/收窄前可见，撤权/收窄后不得出现）。
_SECRET = "SECRET-旧聚合值 8888"


async def _readMessages(pgClient, sessionId: str, *, userName: str):
    """读某会话的消息流（走完整 API 链路）。"""
    return await pgClient.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": userName},
    )


async def _establishCopyAttribution(
    pgClient,
    dbSession: AsyncSession,
    monkeypatch,
    *,
    forkId: str,
    config,
    ds,
    userName: str,
) -> None:
    """在副本里问一个真问题 ⇒ 副本落 ``session_query_state`` ⇒ **获得数据源归因**。

    为什么必须有归因：``HistoryVisibility.build`` 要求会话**唯一绑定一个数据源**
    （``datasourceCount == 1``）才逐条求值 ⇒ 无归因时一切都按「无法归因 ⇒ 隔离」
    处理 ⇒ 断言恒真、什么也证明不了。
    """
    llm = await installChatFakes(monkeypatch, dbSession, config)
    response = await pgClient.post(
        "/api/v1/chat",
        json={
            "sessionId": forkId,
            "question": "各供应商的收货数量汇总",
            "datasourceId": ds.id,
        },
        headers={"X-User-Id": userName},
    )
    assert response.status_code == 200, response.text
    attribution = (
        await dbSession.execute(
            select(SessionQueryState).where(
                SessionQueryState.session_id == forkId
            )
        )
    ).scalars().all()
    assert attribution, "前置：副本须先获得数据源归因，否则逐条判定恒为隔离（假绿）"
    llm.calls.clear()


async def _narrowGrant(
    dbSession: AsyncSession, *, ds, roleId: int, allowedColumns: list[str]
) -> None:
    """把受控表的资产授权**收窄**到 ``allowedColumns``（真实改授权行）。"""
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.owner_name == OWNER,
        )
    )
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType="ROLE",
        subjectId=roleId,
        owner=OWNER,
        name=TABLE,
        database=DATABASE,
        allowedColumns=allowedColumns,
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# X03 · 全量撤权 ⇒ 会话级 403（逐条指纹比对未被执行）
# ---------------------------------------------------------------------------


async def test_x03_full_revoke_blocks_at_session_level(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """复制后**全量撤权** ⇒ 读副本 ⇒ **整个会话 403**（会话级资产复核）。

    鉴别要点：403 由 ``revalidateSessionReadAccess`` 在**加载正文之前**抛出 ⇒
    响应体是**错误体**（没有 ``messages`` 数组），**逐条指纹比对从未执行**。
    ⇒ 这条 PASS **不能**被记成「逐条指纹防线已验」。

    对照断言：撤权前副本读得到旧聚合值（证明不是「本来就不可见」的假绿）。
    """
    config, user, ds, _roleId = await setupAssetWorld(dbSession)
    sourceSessionId = _unique("s-d07-v14-x03-session")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[{"content": _SECRET, "sql": _SQL}],
    )
    headers = {"X-User-Id": user.username}

    forked = await pg_client.post(
        f"/api/v1/sessions/{sourceSessionId}/fork", headers=headers
    )
    assert forked.status_code == 200, forked.text
    forkId = forked.json()["sessionId"]

    await _establishCopyAttribution(
        pg_client,
        dbSession,
        monkeypatch,
        forkId=forkId,
        config=config,
        ds=ds,
        userName=user.username,
    )

    # 对照：撤权前副本旧值可见。
    before = await _readMessages(pg_client, forkId, userName=user.username)
    assert before.status_code == 200, before.text
    assert _SECRET in before.text, "前置：撤权前副本旧聚合应可见"

    # 全量撤权（删掉该数据源上的全部资产授权）。
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    after = await _readMessages(pg_client, forkId, userName=user.username)
    assert after.status_code == 403, after.text
    body = after.json()
    # 会话级阻断 ⇒ 响应是**错误体**：没有消息流，旧值一个字都不该出现。
    assert "messages" not in body, f"会话级阻断不应返回消息流：{after.text[:400]}"
    assert _SECRET not in after.text
    assert body.get("details", {}).get("code") == "TABLE_ACCESS_DENIED", (
        f"会话级阻断的错误码应为 TABLE_ACCESS_DENIED：{after.text[:400]}"
    )


# ---------------------------------------------------------------------------
# X03 · 列级收窄 ⇒ 200 + 逐条指纹比对隔离（会话级放行）
# ---------------------------------------------------------------------------


async def test_x03_narrow_revoke_isolates_at_per_item_fingerprint(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """复制后**列级收窄**（资产仍有权）⇒ 读副本 ⇒ **200 + 逐条指纹比对隔离**。

    为什么必须有这条：全量撤权被**会话级**挡在前面（上一条用例）⇒ 逐条指纹
    比对在那条路径上**没被执行**。本条让会话级放行（资产键仍在授权集内 ⇒
    ``_assertAssetModeStillAllowed`` 不触发），于是只剩**逐条指纹**能拒 ⇒
    两条防线**互相独立**，且逐条指纹这一条**确实有效**。

    鉴别要点：响应 **200**（不是 403）⇒ 拒绝来自逐条求值器；被隔离的那条回答
    ``policyStatus == "narrowed"``（执行时指纹 ≠ 当前指纹）。
    """
    config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]),)
    )
    wideFingerprint = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=_SQL
    )
    sourceSessionId = _unique("s-d07-v14-x03-narrow")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": _SECRET,
                "sql": _SQL,
                "fingerprint": wideFingerprint,
                "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE}"],
            }
        ],
    )
    headers = {"X-User-Id": user.username}

    forked = await pg_client.post(
        f"/api/v1/sessions/{sourceSessionId}/fork", headers=headers
    )
    assert forked.status_code == 200, forked.text
    forkId = forked.json()["sessionId"]

    await _establishCopyAttribution(
        pg_client,
        dbSession,
        monkeypatch,
        forkId=forkId,
        config=config,
        ds=ds,
        userName=user.username,
    )

    # 对照：收窄前副本旧值可见。
    before = await _readMessages(pg_client, forkId, userName=user.username)
    assert before.status_code == 200, before.text
    assert _SECRET in before.text, "前置：收窄前副本旧聚合应可见"

    # 真实收窄：AMOUNT 列不再授权（**表本身仍有权** ⇒ 会话级放行）。
    await _narrowGrant(dbSession, ds=ds, roleId=roleId, allowedColumns=["ID"])

    after = await _readMessages(pg_client, forkId, userName=user.username)
    # 200 ⇒ 会话级**没有**阻断 ⇒ 拒绝只能来自逐条求值器。
    assert after.status_code == 200, after.text
    assert _SECRET not in after.text, "列级收窄后副本不得继续展示旧聚合值"
    assert ISOLATED_HISTORY_CONTENT in after.text, "被隔离的回答应写中性占位"

    # 被隔离的消息被清空了 SQL ⇒ 响应里不应再有这条 SQL。
    assert _SQL not in after.text, "被隔离的回答不应再带出原 SQL"

    # 逐条指纹这一条的判据：执行时指纹 ≠ 当前指纹 ⇒ policyStatus=narrowed。
    statuses = [
        message.get("policyStatus")
        for message in after.json()["messages"]
        if message.get("role") == "assistant"
    ]
    assert "narrowed" in statuses, (
        f"逐条指纹比对应把该回答标成 narrowed：{statuses}"
    )


# ---------------------------------------------------------------------------
# X02b · 逐条**资产级**排除（指纹比对不适用）
# ---------------------------------------------------------------------------


async def test_x02b_exclusion_is_per_message_asset_level(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """副本续问 ⇒ 失权回答不进上下文 ⇒ 排除来自**逐条资产级**判定。

    鉴别要点（四条一起才成立）：

    1. 续问返回 **200** ⇒ **会话级**资产复核**放行**（该数据源上还有别的资产有权）
       ⇒ 排除不是会话级阻断造成的；
    2. 失权那条消息在副本里**保留了 SQL**（复制不抹 SQL，它是依赖证据）
       ⇒ 续问时若不逐条过滤，它就会进 prompt ⇒ prompt 里没有它 ⇒ **确实是续问面
       的逐条过滤**把它挡住了；
    3. 该消息**没有记录执行时指纹**（``policy_fingerprint`` 为空）⇒ 指纹比对
       **不适用**（比对需要两端都有指纹）⇒ 排除只可能来自**逐条资产级**判定
       （``_sqlStillAllowed`` 的资产键比对）；
    4. 对照组：同源会话里**仍有权**的那条回答**确实**进了上下文 ⇒ 排除是**逐条**的
       （不是「整会话一刀切」）。

    ⇒ X02b 与 X03 的拒绝层**不同**：X02b = 逐条（消息级），X03 = 会话级。
    """
    config, user, ds, _roleId = await setupAssetWorld(dbSession)
    # 目录里登记同名异 owner 的 FINANCE.ORDER_DETAIL，但**不授权**它。
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("FINANCE", "FINANCE", ["ORDER_DETAIL"])],
    )
    await dbSession.commit()

    sourceSessionId = _unique("s-d07-v14-x02b")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {"content": "PURCHASE 口径的可展示回答", "sql": _SQL},
            {"content": "FINANCE 口径的失权回答", "sql": FINANCE_SQL},
        ],
    )
    headers = {"X-User-Id": user.username}

    forked = await pg_client.post(
        f"/api/v1/sessions/{sourceSessionId}/fork", headers=headers
    )
    assert forked.status_code == 200, forked.text
    forkId = forked.json()["sessionId"]

    llm = await installChatFakes(monkeypatch, dbSession, config)
    first = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": forkId,
            "question": "各供应商的收货数量汇总",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    assert first.status_code == 200, first.text
    attribution = (
        await dbSession.execute(
            select(SessionQueryState).where(
                SessionQueryState.session_id == forkId
            )
        )
    ).scalars().all()
    assert attribution, "前置：副本须先获得数据源归因（否则可见性判定恒为隔离）"

    # 副本里那条失权回答：SQL **保留**（依赖证据）、指纹**为空**。
    copyRows = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == forkId,
                SessionMessage.role == "assistant",
            )
        )
    ).scalars().all()
    financeRows = [row for row in copyRows if row.sql_generated == FINANCE_SQL]
    assert financeRows, "前置：副本里应有那条失权回答（SQL 保留）"
    for row in financeRows:
        assert row.policy_fingerprint is None, (
            "失权回答未记录执行时指纹 ⇒ 指纹比对不适用 ⇒ 排除只能来自逐条资产级判定"
        )

    # ② 第二问：此时副本历史按**当前授权**重新判定。
    llm.calls.clear()
    second = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": forkId,
            "question": "再对比一下",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    # ① 会话级**放行**（该数据源上 PURCHASE 资产仍有权）⇒ 不是 403。
    assert second.status_code == 200, second.text

    promptText = "\n".join(
        content for call in llm.calls for _role, content in call
    )
    # ④ 对照组：仍有权的回答确实进了上下文（否则下面的否定断言是空断言）。
    assert "PURCHASE 口径的可展示回答" in promptText, (
        "前置：副本里仍有权的回答应进上下文（否则下面的否定断言是空断言）"
    )
    assert "FINANCE 口径的失权回答" not in promptText, (
        "失权回答不得进入副本续问的模型上下文"
    )
    # ② 载荷级：失权回答的 SQL 仍在副本行里，却**没有**进 prompt ⇒ 续问面逐条过滤生效。
    assert FINANCE_SQL not in promptText, "失权回答的 SQL 也不得进入上下文"
    assert _SQL in promptText, (
        "对照：仍有权的回答的 SQL 应进上下文（证明上面的否定断言有判别力）"
    )
