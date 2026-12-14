"""P0-09 T03 验收：公共示例副本的读/写边界与无主会话的管理员审计。

任务书 T03：
> 检查 session_guard.py 的 is_public 和管理员分支。**按读、复制、更新、删除、
> 续问区分授权**。续问生成个人副本；**无主正文需要显式权限与审计**。
>
> 完成判据：普通用户可读、**不可改删原副本**；他人和管理员边界、审计及零副作用断言。

背景（2026-12-13 静态审查）：`session_guard.py` 的 `if facts.is_public: return`
对**所有操作**放行 ⇒ 任意登录用户可向公共示例写入、甚至删除它；管理员访问
**无主**会话（`owners` 为空）时不写 `SESSION_ACCESS` 审计。

真实 PG + 完整 API 链路；公共示例用 `createPublicExample` 真实生成。
"""

from __future__ import annotations

from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    AnalysisHypothesis,
    AuditLog,
    SessionMessage,
    SessionOwnership,
)
from app.services.public_example_service import createPublicExample

ALICE = {"X-User-Id": "alice", "X-User-Roles": "user"}
BOB = {"X-User-Id": "bob", "X-User-Roles": "user"}
ADMIN = {"X-User-Id": "root-admin", "X-User-Roles": "admin"}


async def _seedSource(db_session: AsyncSession, sessionId: str = "src-alice") -> None:
    now = datetime.now(UTC)
    db_session.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content="脱敏后的回答",
            channel="chat",
            user_id="alice",
            created_time=now,
            updated_time=now,
        )
    )
    await db_session.commit()


async def _makePublic(db_session: AsyncSession) -> str:
    await _seedSource(db_session)
    created = await createPublicExample(
        db_session, sourceSessionId="src-alice", createdBy="alice"
    )
    return str(created["publicSessionId"])


async def _countMessages(db_session: AsyncSession, sessionId: str) -> int:
    return int(
        (
            await db_session.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
        or 0
    )


class TestPublicExampleReadWriteBoundary:
    async def test_public_copy_is_readable_by_any_logged_in_user(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """读：任何登录用户可读脱敏副本（保持既有放行，防回归）。"""
        publicId = await _makePublic(dbSession)

        resp = await client.get(
            f"/api/v1/sessions/{publicId}/messages", headers=BOB
        )

        assert resp.status_code == 200, resp.text
        assert "脱敏后的回答" in resp.text

    async def test_public_copy_rejects_write_for_normal_user(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """写（续问）：普通用户不得向**原副本**写入 —— 必须先 fork 出个人副本。"""
        publicId = await _makePublic(dbSession)
        before = await _countMessages(dbSession, publicId)

        resp = await client.post(
            "/api/v1/chat",
            headers=BOB,
            json={"sessionId": publicId, "question": "我能续问吗", "datasourceId": 1},
        )

        assert resp.status_code == 403, resp.text
        assert "只读" in resp.text
        assert await _countMessages(dbSession, publicId) == before, "拒绝路径不得写入原副本"

    async def test_public_copy_rejects_delete_for_normal_user(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """删除：普通用户不得删除公共示例原副本（含其用量台账）。"""
        publicId = await _makePublic(dbSession)
        before = await _countMessages(dbSession, publicId)
        assert before > 0

        resp = await client.delete(f"/api/v1/sessions/{publicId}", headers=BOB)

        assert resp.status_code == 403, resp.text
        assert await _countMessages(dbSession, publicId) == before, "拒绝路径不得删除原副本"

    async def test_public_copy_rejects_delete_even_for_admin(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """公共示例是系统公共资产：管理员也不能删除 / 改写它（只读对所有人）。"""
        publicId = await _makePublic(dbSession)
        before = await _countMessages(dbSession, publicId)

        resp = await client.delete(f"/api/v1/sessions/{publicId}", headers=ADMIN)
        assert resp.status_code == 403, resp.text
        assert await _countMessages(dbSession, publicId) == before

        write = await client.post(
            "/api/v1/chat",
            headers=ADMIN,
            json={"sessionId": publicId, "question": "管理员续问", "datasourceId": 1},
        )
        assert write.status_code == 403, write.text
        assert await _countMessages(dbSession, publicId) == before

    async def test_fork_creates_personal_copy_owned_by_caller(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """复制：fork 出个人副本（新 id、归本人），原件不变。

        「可在副本上续问」由该副本**归本人**保证 —— 写入口对本人独占会话放行，
        已由 `test_session_guard_api.py` 覆盖；这里断言归属事实与来源标签。
        """
        publicId = await _makePublic(dbSession)
        originalCount = await _countMessages(dbSession, publicId)

        resp = await client.post(
            f"/api/v1/sessions/{publicId}/fork", headers=BOB
        )

        assert resp.status_code == 200, resp.text
        newId = resp.json()["sessionId"]
        assert newId != publicId
        assert await _countMessages(dbSession, newId) == originalCount
        assert await _countMessages(dbSession, publicId) == originalCount, "原件不得被改动"

        # 归属登记来源必须是 fork（否则 0208 的约束放宽与「复制」审计区分都成空谈）
        source = (
            await dbSession.execute(
                select(SessionOwnership.source).where(
                    SessionOwnership.session_id == newId
                )
            )
        ).scalar_one()
        assert source == "fork"

        # 新副本归 bob：bob 读得到、alice 读不到
        ok = await client.get(f"/api/v1/sessions/{newId}/messages", headers=BOB)
        assert ok.status_code == 200, ok.text
        denied = await client.get(f"/api/v1/sessions/{newId}/messages", headers=ALICE)
        assert denied.status_code == 403, denied.text

    async def test_fork_requires_ownership_of_source(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """复制他人私有会话：拒绝（fork 不能绕过归属）。"""
        now = datetime.now(UTC)
        dbSession.add(
            SessionMessage(
                session_id="private-alice",
                role="assistant",
                content="alice 的私有回答",
                channel="chat",
                user_id="alice",
                created_time=now,
                updated_time=now,
            )
        )
        await dbSession.commit()

        resp = await client.post("/api/v1/sessions/private-alice/fork", headers=BOB)

        assert resp.status_code == 403, resp.text

    async def test_fork_of_own_session_is_allowed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """本人会话也可复制（副本独立），复制后原件不动。"""
        await _seedSource(dbSession, sessionId="mine")
        before = await _countMessages(dbSession, "mine")

        resp = await client.post("/api/v1/sessions/mine/fork", headers=ALICE)

        assert resp.status_code == 200, resp.text
        newId = resp.json()["sessionId"]
        assert newId.startswith("fork-")
        assert await _countMessages(dbSession, newId) == before
        assert await _countMessages(dbSession, "mine") == before

    async def test_admin_cannot_fork_other_users_session(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """管理员能读他人会话排障，但复制到自己名下会丢失来源 ⇒ 403。"""
        await _seedSource(dbSession, sessionId="alice-private-for-admin")
        # 先证明管理员身份确实被识别（能读他人会话），否则 403 可能只是「非管理员被拒」。
        readable = await client.get(
            "/api/v1/sessions/alice-private-for-admin/messages", headers=ADMIN
        )
        assert readable.status_code == 200, readable.text

        resp = await client.post(
            "/api/v1/sessions/alice-private-for-admin/fork", headers=ADMIN
        )

        assert resp.status_code == 403, resp.text

    async def test_admin_mixed_ownership_still_audited_and_not_forkable(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """混合归属（管理员曾往他人会话写过内容）：读要审计，复制仍拒绝。

        这是「管理员本人也在 owners 里」的情形 —— 用 `user not in owners`
        判断会把整条会话当成管理员自己的，审计与复制限制全部失效。
        """
        now = datetime.now(UTC)
        dbSession.add_all([
            SessionMessage(
                session_id="mixed-owner",
                role="user",
                content="alice 的提问",
                channel="chat",
                user_id="alice",
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id="mixed-owner",
                role="assistant",
                content="管理员排障时写下的回答",
                channel="chat",
                user_id="root-admin",
                created_time=now,
                updated_time=now,
            ),
        ])
        await dbSession.commit()

        read = await client.get("/api/v1/sessions/mixed-owner/messages", headers=ADMIN)
        assert read.status_code == 200, read.text

        auditRows = (
            (
                await dbSession.execute(
                    select(AuditLog).where(
                        AuditLog.action == "SESSION_ACCESS",
                        AuditLog.entity_id_str == "mixed-owner",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(auditRows) == 1, "混合归属不是「本人独占」，访问必须留痕"

        fork = await client.post("/api/v1/sessions/mixed-owner/fork", headers=ADMIN)
        assert fork.status_code == 403, fork.text

    async def test_admin_cannot_fork_unowned_session(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """无主正文经管理员复制后就「合法」归了管理员 ⇒ 同样拒绝。"""
        now = datetime.now(UTC)
        dbSession.add(
            SessionMessage(
                session_id="unowned-for-admin",
                role="assistant",
                content="无主内容",
                channel="chat",
                user_id=None,
                created_time=now,
                updated_time=now,
            )
        )
        await dbSession.commit()
        readable = await client.get(
            "/api/v1/sessions/unowned-for-admin/messages", headers=ADMIN
        )
        assert readable.status_code == 200, readable.text

        resp = await client.post(
            "/api/v1/sessions/unowned-for-admin/fork", headers=ADMIN
        )

        assert resp.status_code == 403, resp.text

    async def test_admin_can_fork_public_copy(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """公共副本对所有人可读 ⇒ 管理员也能复制（与普通用户同口径）。"""
        publicId = await _makePublic(dbSession)

        resp = await client.post(f"/api/v1/sessions/{publicId}/fork", headers=ADMIN)

        assert resp.status_code == 200, resp.text
        assert resp.json()["sessionId"].startswith("fork-")

    async def test_fork_of_empty_session_returns_404(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """源会话没有正文 ⇒ 404，不留下空壳副本。"""
        resp = await client.post(
            "/api/v1/sessions/not-here-at-all/fork", headers=ALICE
        )

        assert resp.status_code == 404, resp.text


class TestAdminUnownedAudit:
    async def test_admin_access_to_unowned_session_is_audited(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """无主会话：管理员可读（排障），但**必须**写 SESSION_ACCESS 审计。"""
        now = datetime.now(UTC)
        dbSession.add(
            SessionMessage(
                session_id="legacy-unowned",
                role="assistant",
                content="历史无主回答",
                channel="chat",
                user_id=None,
                created_time=now,
                updated_time=now,
            )
        )
        await dbSession.commit()

        resp = await client.get(
            "/api/v1/sessions/legacy-unowned/messages", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text

        auditRows = (
            (
                await dbSession.execute(
                    select(AuditLog).where(
                        AuditLog.action == "SESSION_ACCESS",
                        AuditLog.entity_id_str == "legacy-unowned",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(auditRows) == 1, "管理员访问无主会话必须留痕（且只写一条）"
        assert auditRows[0].actor == "root-admin"
        assert auditRows[0].before_json == {"ownerUserId": None}

    async def test_admin_access_to_other_users_session_is_still_audited(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """回归：有明确归属、管理员不是拥有者 ⇒ 审计仍写，且 ownerRef 是真实归属者。"""
        await _seedSource(dbSession, sessionId="owned-by-alice")

        resp = await client.get(
            "/api/v1/sessions/owned-by-alice/messages", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text

        auditRows = (
            (
                await dbSession.execute(
                    select(AuditLog).where(
                        AuditLog.action == "SESSION_ACCESS",
                        AuditLog.entity_id_str == "owned-by-alice",
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(auditRows) == 1, "管理员跨用户访问必须留痕（且只写一条）"
        assert auditRows[0].before_json == {"ownerUserId": "alice"}

    async def test_admin_reading_public_copy_is_not_audited(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """公共示例对管理员也是普通读：不产生跨用户访问审计噪音。"""
        publicId = await _makePublic(dbSession)

        resp = await client.get(
            f"/api/v1/sessions/{publicId}/messages", headers=ADMIN
        )
        assert resp.status_code == 200, resp.text

        rows = (
            (
                await dbSession.execute(
                    select(AuditLog).where(AuditLog.entity_id_str == publicId)
                )
            )
            .scalars()
            .all()
        )
        assert rows == []

    async def test_unowned_session_denied_when_audit_write_fails(
        self, client: AsyncClient, dbSession: AsyncSession, monkeypatch
    ) -> None:
        """无主正文：审计写不进去 ⇒ fail-closed（503），不放行无痕访问。"""
        now = datetime.now(UTC)
        dbSession.add(
            SessionMessage(
                session_id="unowned-audit-down",
                role="assistant",
                content="无主内容",
                channel="chat",
                user_id=None,
                created_time=now,
                updated_time=now,
            )
        )
        await dbSession.commit()

        def boom():
            raise RuntimeError("audit db down")

        monkeypatch.setattr(
            "app.api.v1.session_guard.getSessionFactory", lambda: boom
        )

        resp = await client.get(
            "/api/v1/sessions/unowned-audit-down/messages", headers=ADMIN
        )

        assert resp.status_code == 503, resp.text

    async def test_owned_session_still_readable_when_audit_write_fails(
        self, client: AsyncClient, dbSession: AsyncSession, monkeypatch
    ) -> None:
        """有主会话：审计是 best-effort，写失败不阻断管理员排障（保持 P0-08 语义）。"""
        await _seedSource(dbSession, sessionId="alice-audit-down")
        monkeypatch.setattr(
            "app.api.v1.session_guard.getSessionFactory",
            lambda: (_ for _ in ()).throw(RuntimeError("audit db down")),
        )

        resp = await client.get(
            "/api/v1/sessions/alice-audit-down/messages", headers=ADMIN
        )

        assert resp.status_code == 200, resp.text

    async def test_hypothesis_only_session_is_not_fail_open(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """只有分析假设行（无正文/无登记）的会话同样算「有记录」⇒ 普通用户拒绝。

        假设行按 sessionId 暴露内容（`/sessions/{id}/hypotheses`）；不把它算作
        「有记录」等于留一个只要拿到 sessionId 就能读的 fail-open 口径。
        """
        dbSession.add(
            AnalysisHypothesis(
                session_id="hypothesis-only",
                statement="可能是近 30 天无到货",
                verification_sql="SELECT 1",
            )
        )
        await dbSession.commit()

        resp = await client.get(
            "/api/v1/chat/sessions/hypothesis-only/hypotheses", headers=BOB
        )

        assert resp.status_code == 403, resp.text

    async def test_non_admin_still_denied_on_unowned_session(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """无主会话：普通用户仍拒绝（管理员审计不等于放宽普通用户）。"""
        now = datetime.now(UTC)
        dbSession.add(
            SessionMessage(
                session_id="legacy-unowned-2",
                role="assistant",
                content="历史无主回答",
                channel="chat",
                user_id=None,
                created_time=now,
                updated_time=now,
            )
        )
        await dbSession.commit()

        resp = await client.get(
            "/api/v1/sessions/legacy-unowned-2/messages", headers=BOB
        )

        assert resp.status_code == 403, resp.text
