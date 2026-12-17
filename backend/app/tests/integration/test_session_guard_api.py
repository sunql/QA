"""会话归属守卫集成测试（真实 PG + 完整 API 链路）。

背景：chat 的归属守卫（v3.1 B6）此前**只有** `GET /chat/sessions/{id}/hypotheses`
一个调用者，于是下列端点全都没有校验 —— 任何登录用户只要拿到 sessionId 就能读别人的
会话、删别人的会话（连带成本台账）、继承别人会话的服务端追问锚点：

- GET    /api/v1/sessions/{sid}/messages
- DELETE /api/v1/sessions/{sid}
- POST   /api/v1/sessions/{sid}/export.pdf
- POST   /api/v1/chat
- POST   /api/v1/chat/stream

每个端点都做**双向**断言：别人的会话被拦（403），自己的放行。
P0-08 起，「有记录但无归属」（历史 NULL 行）与「多归属者冲突」同样**拒绝**；
只有「完全没有任何记录」的全新会话在读取路径上放行（不存在即空结果），
写路径由服务端原子认领后才允许写入。
只测「被拦」会漏掉「守卫把自己人也拦了」这种更常见的回归。

读/删/导出三类端点服务 **chat / doc_qa / wiki_qa 三个渠道**，所以每条断言都要在
非 chat 渠道上复验：守卫的归属查询曾写死 `channel='chat'`，那会让另外两个渠道恒返
空集而静默 fail-open（doc_qa 行由 rag_qa_service 打标、wiki_qa 行由 wiki 侧打标）。

身份用 stub 头表达：`X-User-Id: alice` + `X-User-Roles: user`（不带 admin）。
不带 header 的请求走 DEFAULT_STUB_ROLES（含 admin）→ 放行，正好用来测 admin 旁路。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.domain.models import SessionMessage
from app.services.messages_zh import MSG_SESSION_NOT_OWNED
from app.tests.integration.test_chat_api import _chat_payload, _seed
from app.tests.integration.test_chat_stream_api import _installStreamFakes

ALICE = {"X-User-Id": "alice", "X-User-Roles": "user"}
BOB = {"X-User-Id": "bob", "X-User-Roles": "user"}
# 不带 X-User-* → stub 默认角色含 admin（旁路路径）
ADMIN = {}


async def _seedMessage(
    db_session,
    *,
    sessionId: str,
    owner: str | None,
    role: str = "assistant",
    content: str = "回答",
    channel: str = "chat",
) -> SessionMessage:
    """插入一行带归属标记（或 NULL 归属）的会话消息。"""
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
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)
    return msg


async def _countMessages(db_session, sessionId: str) -> int:
    from sqlalchemy import func, select

    rows = await db_session.execute(
        select(func.count()).select_from(SessionMessage).where(
            SessionMessage.session_id == sessionId
        )
    )
    return int(rows.scalar() or 0)


class TestMessagesEndpointOwnership:
    async def test_foreign_session_blocked_without_side_channel(
        self, pg_client, db_session
    ) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=BOB)

        assert resp.status_code == 403, resp.text
        # detail 不回显归属者（防侧信道枚举）
        assert resp.json()["detail"] == MSG_SESSION_NOT_OWNED
        assert "alice" not in resp.text

    async def test_own_session_allowed(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ALICE)

        assert resp.status_code == 200, resp.text
        assert len(resp.json()["messages"]) == 1

    async def test_untagged_legacy_session_blocked(self, pg_client, db_session) -> None:
        # 存量行（user_id IS NULL，2026-09-30 之前写的 920 行都是这样）→ 隔离；
        # P0-08 取消了「无主历史 fail-open」兼容：不把未知所有者自动认领给访问者。
        await _seedMessage(db_session, sessionId="s-legacy", owner=None)

        resp = await pg_client.get("/api/v1/sessions/s-legacy/messages", headers=BOB)

        assert resp.status_code == 403, resp.text
        assert resp.json()["detail"] == MSG_SESSION_NOT_OWNED

    async def test_admin_bypasses_guard(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ADMIN)

        assert resp.status_code == 200, resp.text

    @pytest.mark.parametrize("channel", ["doc_qa", "wiki_qa"])
    async def test_foreign_non_chat_channel_session_blocked(
        self, pg_client, db_session, channel
    ) -> None:
        """回归：守卫的归属事实源曾写死 channel='chat'。

        `/messages` 服务三个渠道，而 doc_qa / wiki_qa 的行分别由 rag_qa_service 与
        wiki 侧打标 —— 只查 chat 时它们恒返空集 ⇒ 守卫静默 fail-open，别人的文档问答 /
        Wiki 问答照样能读。这条用例在修之前必红。
        """
        await _seedMessage(
            db_session, sessionId="s-alice-doc", owner="alice", channel=channel
        )

        resp = await pg_client.get("/api/v1/sessions/s-alice-doc/messages", headers=BOB)

        assert resp.status_code == 403, resp.text

    @pytest.mark.parametrize("channel", ["doc_qa", "wiki_qa"])
    async def test_own_non_chat_channel_session_allowed(
        self, pg_client, db_session, channel
    ) -> None:
        # 双向：拓宽口径不能把本人也拦了
        await _seedMessage(
            db_session, sessionId="s-alice-doc", owner="alice", channel=channel
        )

        resp = await pg_client.get("/api/v1/sessions/s-alice-doc/messages", headers=ALICE)

        assert resp.status_code == 200, resp.text


class TestDeleteEndpointOwnership:
    async def test_foreign_session_blocked_and_nothing_deleted(
        self, pg_client, db_session
    ) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.delete("/api/v1/sessions/s-alice", headers=BOB)

        assert resp.status_code == 403, resp.text
        # 关键：拒绝不能「先删后拒」—— 行必须还在
        assert await _countMessages(db_session, "s-alice") == 1

    async def test_own_session_deleted(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.delete("/api/v1/sessions/s-alice", headers=ALICE)

        assert resp.status_code == 204, resp.text
        assert await _countMessages(db_session, "s-alice") == 0

    async def test_untagged_legacy_session_not_deletable(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-legacy", owner=None)

        resp = await pg_client.delete("/api/v1/sessions/s-legacy", headers=BOB)

        assert resp.status_code == 403, resp.text
        # 拒绝必须发生在删除台账之前：行必须还在
        assert await _countMessages(db_session, "s-legacy") == 1

    async def test_foreign_doc_qa_session_blocked_and_nothing_deleted(
        self, pg_client, db_session
    ) -> None:
        # 破坏性操作 + 非 chat 渠道：最坏组合，必须双向都钉住
        await _seedMessage(
            db_session, sessionId="s-alice-doc", owner="alice", channel="doc_qa"
        )

        resp = await pg_client.delete("/api/v1/sessions/s-alice-doc", headers=BOB)

        assert resp.status_code == 403, resp.text
        assert await _countMessages(db_session, "s-alice-doc") == 1


class TestExportEndpointOwnership:
    async def test_foreign_session_blocked(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user")

        resp = await pg_client.post(
            "/api/v1/sessions/s-alice/export.pdf", json={}, headers=BOB
        )

        assert resp.status_code == 403, resp.text

    async def test_own_session_exports_pdf(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="问题")
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="assistant", content="回答")

        resp = await pg_client.post(
            "/api/v1/sessions/s-alice/export.pdf", json={}, headers=ALICE
        )

        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("application/pdf")

    async def test_foreign_doc_qa_session_blocked(self, pg_client, db_session) -> None:
        await _seedMessage(
            db_session, sessionId="s-alice-doc", owner="alice", role="user",
            content="问题", channel="doc_qa",
        )

        resp = await pg_client.post(
            "/api/v1/sessions/s-alice-doc/export.pdf", json={}, headers=BOB
        )

        assert resp.status_code == 403, resp.text

    async def test_untagged_legacy_session_export_blocked(
        self, pg_client, db_session
    ) -> None:
        # 无归属标记的**已有记录**（存量 NULL）→ 隔离，不可导出；
        # 与「全新会话」（无任何记录）区分：后者仍可 404/空语义（见新会话用例）。
        await _seedMessage(db_session, sessionId="s-legacy", owner=None, role="user", content="问题")

        resp = await pg_client.post(
            "/api/v1/sessions/s-legacy/export.pdf", json={}, headers=BOB
        )

        assert resp.status_code == 403, resp.text


class TestUsageEndpointOwnership:
    """用量端点也是「按 sessionId 暴露单会话内容」的对称端点：拿到 id 就能读别人的
    token / 成本 / 模型明细。归属口径与 messages / delete / export 一致。"""

    async def test_foreign_session_blocked_on_summary(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/usage", headers=BOB)

        assert resp.status_code == 403, resp.text
        assert resp.json()["detail"] == MSG_SESSION_NOT_OWNED

    async def test_foreign_session_blocked_on_usage_list(
        self, pg_client, db_session
    ) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/usage/list", headers=BOB)

        assert resp.status_code == 403, resp.text

    async def test_own_session_allowed(self, pg_client, db_session) -> None:
        await _seedMessage(db_session, sessionId="s-alice", owner="alice")

        resp = await pg_client.get("/api/v1/sessions/s-alice/usage", headers=ALICE)

        assert resp.status_code == 200, resp.text
        assert resp.json()["sessionId"] == "s-alice"

    async def test_untagged_legacy_session_blocked(self, pg_client, db_session) -> None:
        # 无归属标记的已有记录 → 隔离；费用 / 模型明细不得外泄
        await _seedMessage(db_session, sessionId="s-legacy", owner=None)

        resp = await pg_client.get("/api/v1/sessions/s-legacy/usage/list", headers=BOB)

        assert resp.status_code == 403, resp.text


class TestChatWriteEndpointsOwnership:
    """写端点也要守卫：追问锚点（last_plan/last_sql）按 session_id 存在服务端，
    不校验归属就能被继承 —— 「拿到别人的 sessionId」等于「用别人的上下文提问」。"""

    async def test_chat_foreign_session_blocked(self, pg_client, db_session, monkeypatch) -> None:
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=BOB,
        )

        assert resp.status_code == 403, resp.text

    async def test_chat_own_session_allowed(self, pg_client, db_session, monkeypatch) -> None:
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ALICE,
        )

        assert resp.status_code == 200, resp.text

    async def test_chat_new_session_allowed(self, pg_client, db_session, monkeypatch) -> None:
        # 全新会话没有任何消息行 → fail-open（否则前端第一条消息就发不出去）
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-brand-new"),
            headers=ALICE,
        )

        assert resp.status_code == 200, resp.text

    async def test_chat_stream_foreign_session_blocked(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")

        resp = await pg_client.post(
            "/api/v1/chat/stream",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=BOB,
        )

        # 守卫在流开始之前 → 还能回 HTTP 状态码（进了 eventSource 就只能发 error 事件）
        assert resp.status_code == 403, resp.text

    async def test_chat_stream_own_session_allowed(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")

        resp = await pg_client.post(
            "/api/v1/chat/stream",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ALICE,
        )

        assert resp.status_code == 200, resp.text
        assert "event: done" in resp.text


# ---------------------------------------------------------------------------
# D06 · P0-08 历史归属与治理读取（V1.3）
# ---------------------------------------------------------------------------
#
# 本节按任务书 D06.01/D06.02/D06.03 补 **四类角色**（普通用户 / 普通管理员 /
# 治理授权 / 无主会话）× **六个操作**（列表 / 分页 / 详情 / 复制 / 续问 / 导出）
# 的可见集合，并给 V13-01「拒绝访问不新增消息、任务或副本」取证。
#
# 为什么管理员的**写**路径要单独钉住：治理排障只需**读**；一旦管理员往他人
# 会话里写内容，该会话的归属就变成「混合所有者」（owners = {原属主, 管理员}）
# ⇒ 冲突态下**原属主自己**也读不到自己的会话（详情 / 复制 / 续问 / 导出全 403）
# ⇒ 归属者被治理操作锁死。无主会话则永久失去回填 / 认领路径。
# ⇒ 管理员保留只读治理通道（读取照旧写 SESSION_ACCESS 审计），写入一律拒绝。
#
# ⚠️ 本文件在 CI 的核心测试集合里（.github/ci-core-test-set.json），且 integration
# 分片是「排序后下标 mod N」⇒ **不新增 integration 测试文件**（会让其它文件的
# 分片归属整体轮转 ⇒ 失败集合对差出噪声）。新增用例一律加在本文件内。

#: 显式身份的 admin（``ADMIN = {}`` 走 stub 默认角色，actor 记成 anonymous）。
ADMIN_USER = {"X-User-Id": "root-admin", "X-User-Roles": "admin"}


async def _auditRows(db_session, sessionId: str) -> list:
    from sqlalchemy import select

    from app.domain.models import AuditLog

    return (
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.entity_id_str == sessionId)
            )
        )
        .scalars()
        .all()
    )


async def _ownershipRows(db_session, sessionId: str) -> list:
    from sqlalchemy import select

    from app.domain.models import SessionOwnership

    return (
        (
            await db_session.execute(
                select(SessionOwnership).where(SessionOwnership.session_id == sessionId)
            )
        )
        .scalars()
        .all()
    )


class TestD06AdminWriteBoundary:
    """D06 缺陷（RED→GREEN）：管理员**只读**，不得写入他人 / 无主会话。

    修复前：管理员往 alice 的会话续问 ⇒ owners 变成 {alice, root-admin} ⇒
    alice 对自己的会话 403（被锁死），且该次写入只留 ``SESSION_ACCESS``（读语义）
    一条审计。
    """

    async def test_admin_write_into_foreign_session_is_rejected(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )
        before = await _countMessages(db_session, "s-alice")

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ADMIN_USER,
        )

        assert resp.status_code == 403, resp.text
        # 拒绝必须零副作用：不得新增任何消息行
        assert await _countMessages(db_session, "s-alice") == before

    async def test_admin_write_does_not_lock_out_the_real_owner(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """**核心回归**：治理写入不得让原属主失去对自己会话的访问。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )

        denied = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ADMIN_USER,
        )
        assert denied.status_code == 403, denied.text

        # alice 仍能读自己的会话（修复前：管理员一写入就 403 锁死）
        own = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ALICE)
        assert own.status_code == 200, own.text
        assert "alice 的问题" in own.text

    async def test_admin_write_into_ownerless_session_is_rejected(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """无主会话处于「隔离待认领」状态 ⇒ 管理员写入 = 变相认领，拒绝。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-legacy", owner=None, role="user", content="历史无主问题"
        )
        before = await _countMessages(db_session, "s-legacy")

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-legacy"),
            headers=ADMIN_USER,
        )

        assert resp.status_code == 403, resp.text
        assert await _countMessages(db_session, "s-legacy") == before
        # 不产生归属登记（不自动认领）
        assert await _ownershipRows(db_session, "s-legacy") == []

    async def test_admin_delete_foreign_session_is_rejected(
        self, pg_client, db_session
    ) -> None:
        """删除是破坏性写：管理员只读治理通道不得删他人的会话（证据销毁）。"""
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )

        resp = await pg_client.delete("/api/v1/sessions/s-alice", headers=ADMIN_USER)

        assert resp.status_code == 403, resp.text
        assert await _countMessages(db_session, "s-alice") == 1

    async def test_admin_write_is_still_audited(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """拒绝写入也要留痕：跨用户访问审计按既有规则（SESSION_ACCESS）写入。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ADMIN_USER,
        )
        assert resp.status_code == 403, resp.text

        rows = await _auditRows(db_session, "s-alice")
        sessionAccess = [r for r in rows if r.action == "SESSION_ACCESS"]
        assert len(sessionAccess) == 1, "跨用户访问（含被拒写入）必须留痕"
        assert sessionAccess[0].actor == "root-admin"
        assert sessionAccess[0].before_json == {"ownerUserId": "alice"}

    async def test_admin_write_to_own_session_is_allowed(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """双向：收紧不能误伤管理员自己的会话（本人独占 ⇒ 可写）。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-root-admin", owner="root-admin", role="user", content="我自己的会话"
        )

        resp = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-root-admin"),
            headers=ADMIN_USER,
        )

        assert resp.status_code == 200, resp.text


class TestD06RoleMatrix:
    """D06.01/D06.02：四类角色 × 六个操作的可见集合。"""

    async def test_regular_user_own_session_visible_on_every_operation(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """普通用户 × 本人会话：列表 / 详情 / 复制 / 续问 / 导出 全部可见。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="assistant", content="alice 的回答"
        )

        history = await pg_client.get("/api/v1/sessions/chat-history", headers=ALICE)
        assert history.status_code == 200, history.text
        assert "s-alice" in [item["sessionId"] for item in history.json()]

        detail = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ALICE)
        assert detail.status_code == 200, detail.text

        fork = await pg_client.post("/api/v1/sessions/s-alice/fork", headers=ALICE)
        assert fork.status_code == 200, fork.text

        export = await pg_client.post(
            "/api/v1/sessions/s-alice/export.pdf", headers=ALICE, json={}
        )
        assert export.status_code == 200, export.text

        cont = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
            headers=ALICE,
        )
        assert cont.status_code == 200, cont.text

    async def test_regular_user_mixed_owner_session_detail_copy_continue_export_denied(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """普通用户 × 混合归属：两个归属者都读不到对方那半截，详情/复制/续问/导出全拒。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-mixed", owner="alice", role="user", content="alice 的问题"
        )
        await _seedMessage(
            db_session, sessionId="s-mixed", owner="bob", role="assistant", content="bob 的回答"
        )

        for headers in (ALICE, BOB):
            detail = await pg_client.get("/api/v1/sessions/s-mixed/messages", headers=headers)
            assert detail.status_code == 403, (headers, detail.text)
            fork = await pg_client.post("/api/v1/sessions/s-mixed/fork", headers=headers)
            assert fork.status_code == 403, (headers, fork.text)
            export = await pg_client.post(
                "/api/v1/sessions/s-mixed/export.pdf", headers=headers, json={}
            )
            assert export.status_code == 403, (headers, export.text)
            cont = await pg_client.post(
                "/api/v1/chat",
                json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-mixed"),
                headers=headers,
            )
            assert cont.status_code == 403, (headers, cont.text)

    async def test_regular_user_mixed_session_list_shows_only_own_preview(
        self, pg_client, db_session
    ) -> None:
        """混合归属会话出现在本人列表里，但预览**只**用本人那半截（V13-02 取证）。"""
        await _seedMessage(
            db_session, sessionId="s-mixed", owner="alice", role="user", content="alice 的问题"
        )
        await _seedMessage(
            db_session, sessionId="s-mixed", owner="bob", role="assistant", content="BOB-SECRET"
        )

        history = await pg_client.get("/api/v1/sessions/chat-history", headers=ALICE)
        assert history.status_code == 200, history.text
        assert "BOB-SECRET" not in history.text
        assert "alice 的问题" in history.text

    async def test_regular_user_ownerless_session_denied_and_not_claimed(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        """普通用户 × 无主会话：隔离，不自动认领（详情/复制/续问/导出全拒）。"""
        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-legacy", owner=None, role="user", content="历史无主问题"
        )

        detail = await pg_client.get("/api/v1/sessions/s-legacy/messages", headers=BOB)
        assert detail.status_code == 403, detail.text
        fork = await pg_client.post("/api/v1/sessions/s-legacy/fork", headers=BOB)
        assert fork.status_code == 403, fork.text
        export = await pg_client.post(
            "/api/v1/sessions/s-legacy/export.pdf", headers=BOB, json={}
        )
        assert export.status_code == 403, export.text
        cont = await pg_client.post(
            "/api/v1/chat",
            json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-legacy"),
            headers=BOB,
        )
        assert cont.status_code == 403, cont.text
        # 不产生归属登记（历史无主不自动认领给访问者）
        assert await _ownershipRows(db_session, "s-legacy") == []

    async def test_admin_read_of_ownerless_session_is_audited(
        self, pg_client, db_session
    ) -> None:
        """普通管理员 × 无主会话：只读排障放行，但必须写 SESSION_ACCESS 审计。"""
        await _seedMessage(
            db_session, sessionId="s-legacy", owner=None, role="assistant", content="历史无主回答"
        )

        resp = await pg_client.get("/api/v1/sessions/s-legacy/messages", headers=ADMIN_USER)
        assert resp.status_code == 200, resp.text

        rows = [
            r for r in await _auditRows(db_session, "s-legacy") if r.action == "SESSION_ACCESS"
        ]
        assert len(rows) == 1
        assert rows[0].actor == "root-admin"
        assert rows[0].before_json == {"ownerUserId": None}

    async def test_governance_role_is_not_introduced(self, pg_client, db_session) -> None:
        """D06.01 硬约束：**未批准不新增角色** —— 仓库 RBAC 仍只有 admin 一个治理角色。

        「治理授权」与「普通管理员」分离属 T05 待决事项（需业务决策）：本轮**不**
        新增角色、不新增角色判定分支，只把当前既成事实（admin = 唯一治理读通道 +
        审计留痕）登记进 role-matrix.csv。
        """
        from app.services.messages_zh import MSG_SESSION_NOT_OWNED

        # 守卫的角色判定只有两种：命中 admin 角色 ⇒ 治理读通道；否则按归属。
        resp = await pg_client.get("/api/v1/sessions/s-nothing/messages", headers=ALICE)
        assert resp.status_code == 200, resp.text

        # 非 admin 读他人会话仍按归属拒绝（没有第三种「治理授权」身份）
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )
        denied = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=BOB)
        assert denied.status_code == 403, denied.text
        assert denied.json()["detail"] == MSG_SESSION_NOT_OWNED


class TestD06V13_01ZeroSideEffect:
    """V13-01：拒绝访问**不新增**消息、任务或副本；审计按既有规则写入。"""

    async def test_reject_paths_create_no_messages_tasks_or_copies(
        self, pg_client, db_session, monkeypatch
    ) -> None:
        from sqlalchemy import func, select

        from app.domain.models import (
            AnalysisHypothesis,
            Evidence,
            SessionMessage,
            SessionOwnership,
            SessionQueryState,
            SessionTokenUsage,
        )

        config, ds = await _seed(db_session)
        _installStreamFakes(monkeypatch, config)
        await _seedMessage(
            db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题"
        )
        await _seedMessage(
            db_session, sessionId="s-legacy", owner=None, role="user", content="历史无主问题"
        )

        async def _snapshot() -> dict[str, int]:
            counts: dict[str, int] = {}
            for model in (
                SessionMessage,
                SessionTokenUsage,
                SessionQueryState,
                AnalysisHypothesis,
                Evidence,
            ):
                counts[model.__tablename__] = int(
                    (
                        await db_session.execute(
                            select(func.count()).select_from(model)
                        )
                    ).scalar_one()
                    or 0
                )
            counts["session_ownership"] = int(
                (
                    await db_session.execute(
                        select(func.count()).select_from(SessionOwnership)
                    )
                ).scalar_one()
                or 0
            )
            return counts

        before = await _snapshot()
        # 拒绝矩阵：普通用户读他人 / 无主；管理员写入他人 / 无主
        rejects = [
            ("GET", "/api/v1/sessions/s-alice/messages", BOB, None),
            ("GET", "/api/v1/sessions/s-legacy/messages", ALICE, None),
            ("POST", "/api/v1/sessions/s-alice/fork", BOB, None),
            ("POST", "/api/v1/sessions/s-alice/export.pdf", BOB, {}),
            ("POST", "/api/v1/chat", BOB, _chat_payload("各供应商的收货数量汇总", ds.id, "s-alice")),
            ("POST", "/api/v1/chat", ADMIN_USER, _chat_payload("各供应商的收货数量汇总", ds.id, "s-alice")),
            ("POST", "/api/v1/chat", ADMIN_USER, _chat_payload("各供应商的收货数量汇总", ds.id, "s-legacy")),
            ("DELETE", "/api/v1/sessions/s-alice", ADMIN_USER, None),
        ]
        for method, url, headers, payload in rejects:
            kwargs = {"json": payload} if payload is not None else {}
            resp = await pg_client.request(method, url, headers=headers, **kwargs)
            assert resp.status_code in (403, 422), (method, url, resp.status_code, resp.text)

        after = await _snapshot()
        assert after == before, f"拒绝路径产生了副作用：{before} -> {after}"

        # 副本零新增：没有任何 fork-* 会话产生
        forkRows = (
            (
                await db_session.execute(
                    select(SessionMessage.session_id).where(
                        SessionMessage.session_id.like("fork-%")
                    )
                )
            )
            .scalars()
            .all()
        )
        assert forkRows == []

        # 审计按既有规则：普通用户被拒不写审计；管理员跨用户访问（含被拒写入）
        # 每次写一条 SESSION_ACCESS。
        aliceAudits = [
            r for r in await _auditRows(db_session, "s-alice") if r.action == "SESSION_ACCESS"
        ]
        # s-alice 上有 **2 次**管理员跨用户动作（续问写入 + 删除），各留一条
        assert len(aliceAudits) == 2, aliceAudits
        assert {r.actor for r in aliceAudits} == {"root-admin"}
        legacyAudits = [
            r for r in await _auditRows(db_session, "s-legacy") if r.action == "SESSION_ACCESS"
        ]
        assert len(legacyAudits) == 1, legacyAudits
        assert {r.actor for r in legacyAudits} == {"root-admin"}
