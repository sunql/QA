"""D06 · V1.4 —— 历史归属与治理读取（J07 / J08 + 恢复后交付面）。

本文件只补 D06 上游归档未覆盖的判据（不重复 D07 的 J01–J08 联合用例）：

- **D06.02（J07）** 正文授权决策 vs 实际角色：元数据（列表）与正文（消息流）分离；
  审计成功 / 失败；治理角色仓库中不存在（T05 已决策未落地 ⇒ 只交差异，不造角色）。
- **D06.03（J08）** 旧消息缺依赖：撤权后不得回退到旧缓存；恢复授权后按最新策略
  重判；不伪造 / 不回填历史指纹。
- **D06.04** 恢复授权后的续问 / 复制 / 图表 / 摘要 / 导出五个交付面。

真实 PostgreSQL + 完整 API 链路 + 真实授权行（``Harness/rules/测试规范.md``）。
asset 模式世界复用 ``p009_d07_support``，不另造夹具口径。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    AuditLog,
    DataPermissionAssetGrant,
    SessionMessage,
    SessionTokenUsage,
)
from app.models.rbac import ADMIN_ROLE_CODE
from app.services.data_permission_service import getDataPermissionService
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.messages_zh import MSG_SESSION_NOT_OWNED
from app.services.permission_cache_monitor import resetPermissionCacheMonitor
from app.tests.integration.p009_d07_support import (
    OWNER,
    TABLE,
    currentFingerprint,
    installChatFakes,
    seedHistory,
    setupAssetWorld,
)

pytestmark = pytest.mark.asyncio

ALICE = {"X-User-Id": "alice", "X-User-Roles": "user"}
BOB = {"X-User-Id": "bob", "X-User-Roles": "user"}
ADMIN_USER = {"X-User-Id": "root-admin", "X-User-Roles": "admin"}


@pytest.fixture(autouse=True)
def _resetPermissionState() -> None:
    """进程内权限缓存是单例；每用例清空，避免跨用例授权串味。"""
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


async def _seedMessage(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str | None,
    role: str = "assistant",
    content: str = "回答",
    channel: str = "chat",
) -> SessionMessage:
    now = datetime.now(UTC)
    msg = SessionMessage(
        session_id=sessionId,
        role=role,
        content=content,
        channel=channel,
        user_id=owner,
        created_time=now,
        updated_time=now,
    )
    dbSession.add(msg)
    await dbSession.commit()
    await dbSession.refresh(msg)
    return msg


async def _auditRows(dbSession: AsyncSession, sessionId: str) -> list[AuditLog]:
    return list(
        (
            await dbSession.execute(
                select(AuditLog).where(AuditLog.entity_id_str == sessionId)
            )
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# D06.02 · 元数据 vs 正文；审计成功
# ---------------------------------------------------------------------------


async def test_d06_02_metadata_and_body_are_separate_surfaces(
    pg_client, dbSession: AsyncSession
) -> None:
    """管理员：元数据列表可见但**不写审计**；正文读取**写审计**。

    普通用户：元数据只见本人集合、预览不跨归属者；正文按归属 403/200。
    """
    await _seedMessage(
        dbSession, sessionId="s-alice", owner="alice", role="user", content="ALICE-QUESTION"
    )
    await _seedMessage(
        dbSession, sessionId="s-alice", owner="alice", role="assistant", content="ALICE-BODY"
    )
    await _seedMessage(
        dbSession, sessionId="s-unowned", owner=None, role="assistant", content="UNOWNED-BODY"
    )
    await _seedMessage(
        dbSession, sessionId="s-mixed", owner="alice", role="user", content="ALICE-MIXED-Q"
    )
    await _seedMessage(
        dbSession, sessionId="s-mixed", owner="bob", role="assistant", content="BOB-SECRET"
    )

    # ① 元数据面（管理员跨用户视角）：三个会话都在列表里，预览可见；**不产生审计**。
    adminList = await pg_client.get("/api/v1/sessions/chat-history", headers=ADMIN_USER)
    assert adminList.status_code == 200, adminList.text
    listedIds = {item["sessionId"] for item in adminList.json()}
    assert {"s-alice", "s-unowned", "s-mixed"} <= listedIds
    assert "UNOWNED-BODY" in adminList.text, "管理员列表的预览是跨用户元数据口径"
    for sid in ("s-alice", "s-unowned", "s-mixed"):
        assert await _auditRows(dbSession, sid) == [], (
            "列表面（元数据）读取当前不写审计 —— 与正文面口径不同"
        )

    # ② 正文面（管理员）：读得到正文，且每次跨用户读取写一条 SESSION_ACCESS。
    adminBody = await pg_client.get(
        "/api/v1/sessions/s-unowned/messages", headers=ADMIN_USER
    )
    assert adminBody.status_code == 200, adminBody.text
    assert "UNOWNED-BODY" in adminBody.text
    rows = [r for r in await _auditRows(dbSession, "s-unowned") if r.action == "SESSION_ACCESS"]
    assert len(rows) == 1
    assert rows[0].actor == "root-admin"
    assert rows[0].before_json == {"ownerUserId": None}
    # T05 D-1 差异取证：审计只记「谁读过 + 原属主」，**没有**「谁授权 / 为什么」字段。
    assert set(rows[0].before_json or {}) == {"ownerUserId"}
    assert set(rows[0].after_json or {}) == {"adminUserId"}

    # ③ 普通用户元数据面：只见本人集合；混合会话不泄露他人预览；无主不进列表。
    aliceList = await pg_client.get("/api/v1/sessions/chat-history", headers=ALICE)
    assert aliceList.status_code == 200, aliceList.text
    aliceIds = {item["sessionId"] for item in aliceList.json()}
    assert "s-alice" in aliceIds and "s-mixed" in aliceIds
    assert "s-unowned" not in aliceIds
    assert "BOB-SECRET" not in aliceList.text

    # ④ 普通用户正文面：本人 200；无主 / 混合 403（混合两归属者都被拒）。
    own = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ALICE)
    assert own.status_code == 200, own.text
    assert "ALICE-BODY" in own.text
    for headers in (ALICE, BOB):
        denied = await pg_client.get("/api/v1/sessions/s-mixed/messages", headers=headers)
        assert denied.status_code == 403, denied.text
        assert denied.json()["detail"] == MSG_SESSION_NOT_OWNED
    unownedDenied = await pg_client.get(
        "/api/v1/sessions/s-unowned/messages", headers=ALICE
    )
    assert unownedDenied.status_code == 403, unownedDenied.text


# ---------------------------------------------------------------------------
# D06.02 · 审计失败（无主正文的唯一授权依据是审计 ⇒ fail-closed）
# ---------------------------------------------------------------------------


async def test_d06_02_audit_failure_blocks_body_but_not_metadata(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """审计写失败：无主正文 ⇒ 503 且不交正文；元数据列表不依赖审计 ⇒ 仍 200。"""
    await _seedMessage(
        dbSession,
        sessionId="s-unowned-audit-down",
        owner=None,
        role="assistant",
        content="治理正文机密-不得外泄",
    )
    monkeypatch.setattr(
        "app.api.v1.session_guard.getSessionFactory",
        lambda: (_ for _ in ()).throw(RuntimeError("audit db down")),
    )

    body = await pg_client.get(
        "/api/v1/sessions/s-unowned-audit-down/messages", headers=ADMIN_USER
    )
    assert body.status_code == 503, body.text
    assert "治理正文机密" not in body.text, "审核失败不得返回受限正文"
    assert "messages" not in body.json(), "失败响应不得是消息流"

    meta = await pg_client.get("/api/v1/sessions/chat-history", headers=ADMIN_USER)
    assert meta.status_code == 200, meta.text
    assert "s-unowned-audit-down" in meta.text


# ---------------------------------------------------------------------------
# D06.02 · 实际角色 vs T05 决策（缺角色只交差异，不造角色）
# ---------------------------------------------------------------------------


async def test_d06_02_governance_role_is_not_honored_metadata_or_body(
    pg_client, dbSession: AsyncSession
) -> None:
    """T05 已决策但未落地：库里有同名角色也不授予跨用户读（元数据 + 正文都拒）。"""
    from app.tests.integration.test_table_acl_end_to_end import _mkUser

    govUser, govRole, _ = await _mkUser(dbSession, roleCode="governance")
    assert govRole is not None and govRole.code == "governance"
    await _seedMessage(
        dbSession, sessionId="s-alice", owner="alice", role="assistant", content="ALICE-BODY"
    )
    headers = {"X-User-Id": govUser.username}
    assert ADMIN_ROLE_CODE == "admin", "仓库只有内置 admin 一个治理角色"

    # 元数据：只返回本人集合（不含他人会话）
    listed = await pg_client.get("/api/v1/sessions/chat-history", headers=headers)
    assert listed.status_code == 200, listed.text
    assert "s-alice" not in listed.text

    # 正文：403 中性文案（治理角色未被实现为读放行分支）
    body = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=headers)
    assert body.status_code == 403, body.text
    assert body.json()["detail"] == MSG_SESSION_NOT_OWNED
    assert "ALICE-BODY" not in body.text


# ---------------------------------------------------------------------------
# D06.03 · J08 缺依赖：撤权不走旧缓存；恢复按最新策略重判；不伪造指纹
# ---------------------------------------------------------------------------


_SQL = f"SELECT ID, AMOUNT FROM {OWNER}.{TABLE}"
_LEGACY_SECRET = "旧依赖未知回答-SECRET-4242"


async def test_d06_03_missing_dependency_revoked_then_regranted(
    pg_client, dbSession: AsyncSession
) -> None:
    """缺执行时指纹的消息：可见性按当前资产级重判（unknown 不可证）。

    1. 有授权 ⇒ 200 + ``policyStatus=unknown``（当前批准口径 A；不标 complete）；
    2. 直接删授权行（**不清缓存**）⇒ 403，不凭旧缓存/旧允许值放行；
    3. 恢复授权 ⇒ 200，仍为 unknown，且 **不写回** 历史指纹（不伪造）。
    """
    _config, user, ds, roleId = await setupAssetWorld(dbSession)
    sessionId = "s-d06-j08-legacy"
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[{"content": _LEGACY_SECRET, "sql": _SQL}],  # fingerprint 缺省 None
    )
    headers = {"X-User-Id": user.username}

    before = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert before.status_code == 200, before.text
    assistant = next(m for m in before.json()["messages"] if m["role"] == "assistant")
    assert assistant["policyStatus"] == "unknown", "缺指纹不得被标成 complete"
    assert _LEGACY_SECRET in assistant["content"]

    row = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == sessionId,
                SessionMessage.role == "assistant",
            )
        )
    ).scalars().one()
    assert row.policy_fingerprint is None

    # 撤权：只删授权行；**不**调用 clearCache —— 验证不会凭旧缓存/旧放行值服务。
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.owner_name == OWNER,
        )
    )
    await dbSession.commit()

    revoked = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert revoked.status_code == 403, revoked.text
    assert _LEGACY_SECRET not in revoked.text, "撤权后不得交旧正文"

    # 恢复授权：按最新策略重判 ⇒ 可见；仍 unknown；历史指纹不回填。
    from app.domain.enums import GrantSubjectType
    from app.tests.integration.p009_d07_support import DATABASE
    from app.tests.integration.test_p0_01_acceptance import _grantAsset

    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=roleId,
        owner=OWNER,
        name=TABLE,
        database=DATABASE,
        allowedColumns=None,
    )
    await dbSession.commit()

    restored = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert restored.status_code == 200, restored.text
    assistant = next(m for m in restored.json()["messages"] if m["role"] == "assistant")
    assert assistant["policyStatus"] == "unknown", "恢复后仍不可证，不得伪造 complete"
    assert assistant["content"] == _LEGACY_SECRET

    dbSession.expire_all()
    row = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == sessionId,
                SessionMessage.role == "assistant",
            )
        )
    ).scalars().one()
    assert row.policy_fingerprint is None, "读路径不得伪造/回填历史执行时指纹"


# ---------------------------------------------------------------------------
# D06.04 · 恢复授权后的五面：续问 / 复制 / 图表 / 摘要 / 导出
# ---------------------------------------------------------------------------


async def test_d06_04_regrant_restores_all_delivery_surfaces(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """撤权后全部拒绝；恢复后五面一致恢复（同一份可见集合）。"""
    from app.tests.integration.p009_d07_support import DATABASE
    from app.tests.integration.test_p0_01_acceptance import _grantAsset

    config, user, ds, roleId = await setupAssetWorld(dbSession)
    fingerprint = await currentFingerprint(dbSession, user=user, ds=ds, sql=_SQL)
    sessionId = "s-d06-restore-surfaces"
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "恢复后可见回答-SECRET-7777",
                "sql": _SQL,
                "fingerprint": fingerprint,
                "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE}"],
            }
        ],
    )
    now = datetime.now(UTC)
    assistant = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == sessionId,
                SessionMessage.role == "assistant",
            )
        )
    ).scalars().one()
    assistant.chart_type = "BAR"
    assistant.chart_option = {
        "xAxis": {"type": "category", "data": ["A"]},
        "series": [{"type": "bar", "data": [1]}],
    }
    assistant.table_option = {"columns": ["ID", "AMOUNT"], "rows": [["1", "5000"]]}
    assistant.visual_rationale = {"code": "POLICY_TEST", "params": {"kind": "test"}}
    dbSession.add(
        SessionTokenUsage(
            session_id=sessionId,
            model_name="test-model",
            prompt_tokens=8,
            completion_tokens=2,
            total_tokens=10,
            cost=Decimal("0.25"),
            request_time=now,
        )
    )
    await dbSession.commit()
    headers = {"X-User-Id": user.username}
    await installChatFakes(monkeypatch, dbSession, config)

    async def _assert_all_visible() -> None:
        messages = await pg_client.get(
            f"/api/v1/sessions/{sessionId}/messages", headers=headers
        )
        assert messages.status_code == 200, messages.text
        asst = next(m for m in messages.json()["messages"] if m["role"] == "assistant")
        assert asst["content"] == "恢复后可见回答-SECRET-7777"
        assert asst["policyStatus"] == "complete"
        assert asst["chartType"] == "BAR"
        assert asst["chartOption"] == assistant.chart_option
        assert asst["tableOption"] == assistant.table_option

        listed = await pg_client.get("/api/v1/sessions/chat-history", headers=headers)
        assert listed.status_code == 200, listed.text
        item = next(i for i in listed.json() if i["sessionId"] == sessionId)
        assert "恢复后可见回答" in (item["lastAnswerPreview"] or "")

        usage = await pg_client.get(
            f"/api/v1/sessions/{sessionId}/usage", headers=headers
        )
        assert usage.status_code == 200, usage.text
        assert usage.json()["totalTokens"] == 10
        assert Decimal(str(usage.json()["totalCost"])) == Decimal("0.25")

        export = await pg_client.post(
            f"/api/v1/sessions/{sessionId}/export.pdf", headers=headers, json={}
        )
        assert export.status_code == 200, export.text
        assert export.content[:4] == b"%PDF"

    # 对照：撤权前五面均可见。
    await _assert_all_visible()

    # 撤权（删授权行）⇒ 五面均被拒 / 隔离（不泄露正文 / 图表 / 摘要 / 导出字节）。
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id,
            DataPermissionAssetGrant.owner_name == OWNER,
        )
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    deniedMsgs = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert deniedMsgs.status_code == 403, deniedMsgs.text
    assert "SECRET-7777" not in deniedMsgs.text

    deniedList = await pg_client.get("/api/v1/sessions/chat-history", headers=headers)
    assert deniedList.status_code == 200, deniedList.text
    item = next(i for i in deniedList.json() if i["sessionId"] == sessionId)
    assert item["lastAnswerPreview"] == ISOLATED_HISTORY_CONTENT

    deniedUsage = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/usage", headers=headers
    )
    assert deniedUsage.status_code == 403, deniedUsage.text

    deniedFork = await pg_client.post(
        f"/api/v1/sessions/{sessionId}/fork", headers=headers
    )
    assert deniedFork.status_code == 403, deniedFork.text

    deniedChat = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": sessionId,
            "question": "各供应商的收货数量汇总",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    assert deniedChat.status_code == 403, deniedChat.text

    deniedExport = await pg_client.post(
        f"/api/v1/sessions/{sessionId}/export.pdf", headers=headers, json={}
    )
    assert deniedExport.status_code == 403, deniedExport.text
    assert deniedExport.content[:4] != b"%PDF"

    # 恢复授权 ⇒ 五面重新一致可用。
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType="ROLE",
        subjectId=roleId,
        owner=OWNER,
        name=TABLE,
        database=DATABASE,
        allowedColumns=None,
    )
    await dbSession.commit()
    getDataPermissionService().clearCache()

    await _assert_all_visible()

    # 续问：恢复后 200，写入新消息。
    beforeCount = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
        or 0
    )
    chat = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": sessionId,
            "question": "各供应商的收货数量汇总",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    assert chat.status_code == 200, chat.text
    afterCount = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
        or 0
    )
    assert afterCount > beforeCount, "恢复后续问应正常落新消息"

    # 复制：恢复后 200；副本继承正文与图表负载（同一事务登记归属）。
    fork = await pg_client.post(
        f"/api/v1/sessions/{sessionId}/fork", headers=headers
    )
    assert fork.status_code == 200, fork.text
    forkId = fork.json()["sessionId"]
    copied = (
        await dbSession.execute(
            select(SessionMessage).where(
                SessionMessage.session_id == forkId,
                SessionMessage.role == "assistant",
            )
        )
    ).scalars().all()
    assert any(
        row.content == "恢复后可见回答-SECRET-7777"
        and row.chart_option == assistant.chart_option
        and row.table_option == assistant.table_option
        for row in copied
    ), "恢复后的复制应包含正文与图表/明细负载"
