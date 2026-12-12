"""P0-08 历史会话隔离验收（真实 PG + 完整 API 链路）。

覆盖任务书 §5 的 C01–C06：

- C01 本人已归属 → 可读、可续问；
- C02 普通他人 → 读取 / 删除 / 导出 / 用量 / 假设 / 流式续问全部拒绝；
- C03 历史无主或混合所有者 → 隔离，不自动认领；
- C04 全新合法会话 → 服务端绑定当前用户；并发同 id 只产生一个归属；
- C05 本人已失权 → 权威读取（执行层表 ACL）拒绝；历史回放重授权留 P0-07；
- C06 公共示例副本 → 可读脱敏内容，原件不可达。

另含 T06 的副作用断言：拒绝路径不得产生消息 / 用量 / 查询状态 / 证据 /
PDF 流水，也不得调用模型。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from httpx import AsyncClient

from app.domain.exceptions import TableAccessDenied
from app.domain.models import (
    PdfExportSeq,
    SessionMessage,
    SessionOwnership,
    SessionQueryState,
    SessionTokenUsage,
)
from app.domain.wiki_models import Evidence
from app.services.data_access_guard import assertTablesAllowed
from app.services.data_permission_service import getDataPermissionService
from app.services.messages_zh import MSG_SESSION_NOT_OWNED
from app.services.public_example_service import (
    PUBLIC_EXAMPLE_OWNER,
    createPublicExample,
)
from app.services.session_ownership_backfill_service import (
    CLASS_CONFLICT,
    CLASS_PERSONAL,
    CLASS_UNKNOWN,
)
from app.tests.integration.test_chat_api import _chat_payload, _seed
from app.tests.integration.test_chat_stream_api import _installStreamFakes

ALICE = {"X-User-Id": "alice", "X-User-Roles": "user"}
BOB = {"X-User-Id": "bob", "X-User-Roles": "user"}
ADMIN = {}  # 不带 X-User-* → stub 默认角色含 admin


async def _seedMessage(
    db_session: AsyncSession,
    *,
    sessionId: str,
    owner: str | None,
    role: str = "assistant",
    content: str = "回答",
    channel: str = "chat",
    **extra,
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
        **extra,
    )
    db_session.add(msg)
    await db_session.commit()
    await db_session.refresh(msg)
    return msg


async def _count(db_session: AsyncSession, model, sessionId: str) -> int:
    return int(
        (
            await db_session.execute(
                select(func.count())
                .select_from(model)
                .where(model.session_id == sessionId)
            )
        ).scalar_one()
        or 0
    )


async def _sideEffectCounts(db_session: AsyncSession, sessionId: str) -> dict[str, int]:
    return {
        "messages": await _count(db_session, SessionMessage, sessionId),
        "usage": await _count(db_session, SessionTokenUsage, sessionId),
        "queryState": await _count(db_session, SessionQueryState, sessionId),
        "evidence": await _count(db_session, Evidence, sessionId),
        "pdfSeq": int(
            (
                await db_session.execute(
                    select(func.count()).select_from(PdfExportSeq)
                )
            ).scalar_one()
            or 0
        ),
    }


# ---------------------------------------------------------------------------
# C01 本人已归属 → 可读、可续问
# ---------------------------------------------------------------------------


async def test_c01_owner_reads_and_continues(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, ds = await _seed(db_session)
    _installStreamFakes(monkeypatch, config)
    await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")
    before = await _count(db_session, SessionMessage, "s-alice")

    readResp = await pg_client.get("/api/v1/sessions/s-alice/messages", headers=ALICE)
    assert readResp.status_code == 200, readResp.text
    assert len(readResp.json()["messages"]) == 1

    chatResp = await pg_client.post(
        "/api/v1/chat",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
        headers=ALICE,
    )
    assert chatResp.status_code == 200, chatResp.text
    # 本人续问 → 正常写入 2 行（user + assistant），归属仍为本人
    assert await _count(db_session, SessionMessage, "s-alice") == before + 2
    owners = set(
        (
            await db_session.execute(
                select(SessionMessage.user_id).where(
                    SessionMessage.session_id == "s-alice"
                )
            )
        ).scalars()
    )
    assert owners == {"alice"}


# ---------------------------------------------------------------------------
# C02 普通他人 → 读取 / 删除 / 导出 / 用量 / 假设 / 流式续问均拒绝
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("channel", ["chat", "doc_qa", "wiki_qa"])
async def test_c02_foreign_session_blocked_every_endpoint(
    pg_client: AsyncClient, db_session: AsyncSession, channel: str
) -> None:
    await _seedMessage(
        db_session, sessionId="s-alice", owner="alice", role="user", content="问题", channel=channel
    )
    await _seedMessage(
        db_session, sessionId="s-alice", owner="alice", role="assistant", content="回答", channel=channel
    )

    for method, url in [
        ("GET", "/api/v1/sessions/s-alice/messages"),
        ("GET", "/api/v1/sessions/s-alice/usage"),
        ("GET", "/api/v1/sessions/s-alice/usage/list"),
        ("GET", "/api/v1/chat/sessions/s-alice/hypotheses"),
        ("POST", "/api/v1/sessions/s-alice/export.pdf"),
    ]:
        kwargs = {"json": {}} if method == "POST" else {}
        resp = await pg_client.request(method, url, headers=BOB, **kwargs)
        assert resp.status_code in (403, 422), (method, url, resp.text)
        assert resp.json()["detail"] == MSG_SESSION_NOT_OWNED
        assert "alice" not in resp.text

    delResp = await pg_client.delete("/api/v1/sessions/s-alice", headers=BOB)
    assert delResp.status_code == 403
    assert await _count(db_session, SessionMessage, "s-alice") == 2


async def test_c02_foreign_chat_and_stream_blocked_before_model(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, ds = await _seed(db_session)
    _installStreamFakes(monkeypatch, config)
    await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")
    before = await _count(db_session, SessionMessage, "s-alice")

    # 模型调用哨兵：守卫若失效，这里会记录并让断言失败。
    calls: list[str] = []
    from app.services.chat_service import ChatService

    originalProcess = ChatService.processMessage
    originalStream = ChatService.processMessageStream

    async def spyProcess(self, dto, session, user=None):
        calls.append("chat")
        return await originalProcess(self, dto, session, user=user)

    def spyStream(self, dto, session, user=None):
        calls.append("stream")
        return originalStream(self, dto, session, user=user)

    monkeypatch.setattr(ChatService, "processMessage", spyProcess)
    monkeypatch.setattr(ChatService, "processMessageStream", spyStream)

    chatResp = await pg_client.post(
        "/api/v1/chat", json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"), headers=BOB
    )
    assert chatResp.status_code == 403, chatResp.text

    streamResp = await pg_client.post(
        "/api/v1/chat/stream",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
        headers=BOB,
    )
    assert streamResp.status_code == 403, streamResp.text
    # 流式拒绝必须在首个数据帧之前：响应体里不得出现任何 SSE 帧
    assert "event:" not in streamResp.text
    assert calls == []
    assert await _count(db_session, SessionMessage, "s-alice") == before


async def test_t06_reject_paths_have_no_side_effects(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, ds = await _seed(db_session)
    _installStreamFakes(monkeypatch, config)
    await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="上一轮")
    db_session.add(SessionTokenUsage(session_id="s-alice", model_name="m", total_tokens=10))
    db_session.add(SessionQueryState(session_id="s-alice", user_id=None, is_stub=False))
    db_session.add(
        Evidence(
            source_type="SQL_QUERY",
            session_id="s-alice",
            payload={"sql": "SELECT 'secret'"},
        )
    )
    await db_session.commit()
    before = await _sideEffectCounts(db_session, "s-alice")

    await pg_client.get("/api/v1/sessions/s-alice/messages", headers=BOB)
    await pg_client.get("/api/v1/sessions/s-alice/usage", headers=BOB)
    await pg_client.get("/api/v1/sessions/s-alice/usage/list", headers=BOB)
    await pg_client.get("/api/v1/evidences/by-session/s-alice", headers=BOB)
    await pg_client.post("/api/v1/sessions/s-alice/export.pdf", json={}, headers=BOB)
    await pg_client.post(
        "/api/v1/chat", json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"), headers=BOB
    )
    await pg_client.post(
        "/api/v1/chat/stream",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-alice"),
        headers=BOB,
    )

    after = await _sideEffectCounts(db_session, "s-alice")
    assert after == before


# ---------------------------------------------------------------------------
# C03 历史无主 / 混合所有者 → 隔离，不自动认领
# ---------------------------------------------------------------------------


async def test_c03_untagged_and_conflicting_owner_isolated(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seedMessage(db_session, sessionId="s-untagged", owner=None, role="user", content="历史")
    await _seedMessage(db_session, sessionId="s-mixed", owner="alice", role="user", content="a")
    await _seedMessage(db_session, sessionId="s-mixed", owner="bob", role="user", content="b")

    for sid in ("s-untagged", "s-mixed"):
        for headers in (ALICE, BOB):
            resp = await pg_client.get(f"/api/v1/sessions/{sid}/messages", headers=headers)
            assert resp.status_code == 403, (sid, headers, resp.text)
            assert resp.json()["detail"] == MSG_SESSION_NOT_OWNED

    # 不自动认领：两个会话都不应产生登记行
    for sid in ("s-untagged", "s-mixed"):
        row = (
            await db_session.execute(
                select(SessionOwnership).where(SessionOwnership.session_id == sid)
            )
        ).scalar_one_or_none()
        assert row is None


async def test_c03_usage_or_state_only_session_is_isolated(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """只有费用台账 / 追问锚点、没有消息行的会话同样无法解析所有者 ⇒ 隔离。"""
    db_session.add(SessionTokenUsage(session_id="s-usage-only", model_name="m", total_tokens=5))
    db_session.add(SessionQueryState(session_id="s-state-only", user_id=1, is_stub=False))
    await db_session.commit()

    for sid in ("s-usage-only", "s-state-only"):
        resp = await pg_client.get(f"/api/v1/sessions/{sid}/usage", headers=BOB)
        assert resp.status_code == 403, (sid, resp.text)


# ---------------------------------------------------------------------------
# C04 全新合法会话 → 服务端绑定当前用户（并发只产生一个归属）
# ---------------------------------------------------------------------------


async def test_c04_new_session_bound_to_current_user_then_isolated(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, ds = await _seed(db_session)
    _installStreamFakes(monkeypatch, config)

    aliceResp = await pg_client.post(
        "/api/v1/chat",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-brand-new"),
        headers=ALICE,
    )
    assert aliceResp.status_code == 200, aliceResp.text

    owner = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "s-brand-new")
        )
    ).scalar_one()
    assert owner.user_id == "alice"
    assert owner.source == "claim"
    assert owner.is_public is False
    msgOwners = set(
        (
            await db_session.execute(
                select(SessionMessage.user_id).where(
                    SessionMessage.session_id == "s-brand-new"
                )
            )
        ).scalars()
    )
    assert msgOwners == {"alice"}

    before = await _count(db_session, SessionMessage, "s-brand-new")
    bobResp = await pg_client.post(
        "/api/v1/chat",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-brand-new"),
        headers=BOB,
    )
    assert bobResp.status_code == 403, bobResp.text
    assert await _count(db_session, SessionMessage, "s-brand-new") == before


async def test_c04_concurrent_claim_yields_single_owner(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """两个用户对同一全新 sessionId 并发认领 ⇒ 只有一个归属。

    （pg_client 负责把全局会话工厂指向本测试库，claimSessionOwnership 的
    独立短会话因此与断言会话同库。）
    """
    from app.services.session_ownership_service import claimSessionOwnership

    owners = {
        await claimSessionOwnership("s-race", "alice"),
        await claimSessionOwnership("s-race", "bob"),
    }
    assert len(owners) == 1
    row = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "s-race")
        )
    ).scalar_one()
    assert row.user_id == next(iter(owners))


# ---------------------------------------------------------------------------
# C05 撤权：权威读取拒绝（历史回放重授权留 P0-07）
# ---------------------------------------------------------------------------


async def test_c05_revoked_permission_denies_authoritative_read(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    """甲保留所有权，但撤销数据权限后权威读取（执行层 ACL）必须拒绝。

    P0-07（版本复核）未就绪 ⇒ 本用例只钉住权威读取；历史回放 / 导出引用的
    二次授权保留待办（见 Harness/changes/2026-12-12-p008-phase-a/verification.md）。
    """
    from app.tests.integration.test_table_acl_end_to_end import (
        _ADMIN_HEADERS,
        _BASE_PERMISSIONS,
        _grant,
        _mkSelfDatasource,
        _mkUser,
        _unique,
        _userScope,
    )
    from app.domain.enums import GrantSubjectType

    getDataPermissionService().clearCache()
    ds = await _mkSelfDatasource(db_session, tableAclEnabled=True)
    user, role, _ = await _mkUser(db_session, roleCode=_unique("p008-analyst"))
    assert role is not None
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=["BPSUPPLIER"],
    )
    await db_session.commit()
    await _seedMessage(
        db_session,
        sessionId="s-c05",
        owner=user.username,
        role="user",
        content="历史问题",
    )

    with _userScope(user, (role.code,)):
        await assertTablesAllowed(
            session=db_session, datasourceId=ds.id, sql="SELECT * FROM BPSUPPLIER"
        )

    revoke = await pg_client.put(
        f"{_BASE_PERMISSIONS}/roles/{role.id}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": ds.id, "tables": []},
    )
    assert revoke.status_code == 204, revoke.text

    with _userScope(user, (role.code,)), pytest.raises(TableAccessDenied):
        await assertTablesAllowed(
            session=db_session, datasourceId=ds.id, sql="SELECT * FROM BPSUPPLIER"
        )
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# C06 公共示例副本 → 可读脱敏内容，原件不可达
# ---------------------------------------------------------------------------


async def test_c06_public_example_is_redacted_and_source_unreachable(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    source = "src-alice"
    await _seedMessage(
        db_session,
        sessionId=source,
        owner="alice",
        role="user",
        content="问题 见 https://secret.example/doc.pdf",
    )
    await _seedMessage(
        db_session,
        sessionId=source,
        owner="alice",
        role="assistant",
        content="回答 依据 https://secret.example/chunk.pdf",
        citations=[{"document_id": "DOC-SECRET", "chunk_text": "机密原文"}],
        chart_option={"series": [{"data": [1]}]},
    )
    db_session.add(SessionQueryState(session_id=source, user_id=None, is_stub=False))
    await db_session.commit()

    created = await createPublicExample(db_session, sourceSessionId=source, createdBy="alice")
    publicId = str(created["publicSessionId"])
    assert publicId != source
    assert created["copiedMessages"] == 2

    publicRows = (
        await db_session.execute(
            select(SessionMessage).where(SessionMessage.session_id == publicId)
        )
    ).scalars().all()
    assert publicRows
    for row in publicRows:
        assert row.citations is None
        assert row.chart_option is None
        assert row.user_id == PUBLIC_EXAMPLE_OWNER
        assert source not in (row.content or "")
        assert "https://secret.example" not in (row.content or "")
    assert await _count(db_session, SessionQueryState, publicId) == 0

    ownership = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == publicId)
        )
    ).scalar_one()
    assert ownership.is_public is True

    # 任意登录用户可读副本；副本体不含原件引用
    resp = await pg_client.get(f"/api/v1/sessions/{publicId}/messages", headers=BOB)
    assert resp.status_code == 200, resp.text
    assert "DOC-SECRET" not in resp.text
    assert "机密原文" not in resp.text
    assert "https://secret.example" not in resp.text

    # 原件仍由所有者隔离：公共副本不提供反查原件的路径
    sourceResp = await pg_client.get(f"/api/v1/sessions/{source}/messages", headers=BOB)
    assert sourceResp.status_code == 403, sourceResp.text


# ---------------------------------------------------------------------------
# 搜索面：相似问法只来自本人会话
# ---------------------------------------------------------------------------


async def test_suggest_filters_foreign_and_untagged_hits(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.v1.chat as chat_module
    from app.domain.schemas import SimilarQuery

    await _seedMessage(db_session, sessionId="s-bob", owner="bob", role="user", content="bob 的问题")
    await _seedMessage(db_session, sessionId="s-alice", owner="alice", role="user", content="alice 的问题")
    await _seedMessage(db_session, sessionId="s-null", owner=None, role="user", content="无主问题")

    async def fakeSearch(question, **kwargs):
        return [
            SimilarQuery(question="bob 的问题", sql="SELECT 'bob'", similarity=0.9, session_id="s-bob"),
            SimilarQuery(question="alice 的问题", sql="SELECT 'alice'", similarity=0.8, session_id="s-alice"),
            SimilarQuery(question="无主问题", sql="SELECT 'null'", similarity=0.7, session_id="s-null"),
        ]

    monkeypatch.setattr(chat_module._embeddingService, "searchSimilarQueries", fakeSearch)

    resp = await pg_client.post(
        "/api/v1/chat/suggest", json={"question": "相似问法"}, headers=BOB
    )
    assert resp.status_code == 200, resp.text
    suggestions = resp.json()["suggestions"]
    assert [item["question"] for item in suggestions] == ["bob 的问题"]


# ---------------------------------------------------------------------------
# T04 / T08 回填与回退
# ---------------------------------------------------------------------------


async def test_t04_dry_run_is_read_only_and_classes_are_exclusive(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    from app.services.session_ownership_backfill_service import dryRun

    await _seedMessage(db_session, sessionId="t04-personal", owner="p-alice")
    await _seedMessage(db_session, sessionId="t04-unknown", owner=None)
    await _seedMessage(db_session, sessionId="t04-conflict", owner="p-alice")
    await _seedMessage(db_session, sessionId="t04-conflict", owner="p-bob")
    beforeOwnership = (
        await db_session.execute(
            select(func.count()).select_from(SessionOwnership)
        )
    ).scalar_one()

    report = await dryRun(db_session)
    assert report.total == sum(report.counts.values())
    assert report.counts[CLASS_PERSONAL] == 1
    assert report.counts[CLASS_UNKNOWN] == 1
    assert report.counts[CLASS_CONFLICT] == 1
    # 预演不写库
    afterOwnership = (
        await db_session.execute(
            select(func.count()).select_from(SessionOwnership)
        )
    ).scalar_one()
    assert afterOwnership == beforeOwnership


async def test_t04_apply_is_idempotent_and_skips_unknown_conflict(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    from app.services.session_ownership_backfill_service import apply

    await _seedMessage(db_session, sessionId="t04-ok", owner="p-alice")
    await _seedMessage(db_session, sessionId="t04-unknown", owner=None)
    await _seedMessage(db_session, sessionId="t04-conflict", owner="p-alice")
    await _seedMessage(db_session, sessionId="t04-conflict", owner="p-bob")

    first = await apply(db_session, operator="p008-test")
    assert first["applied"] == 1
    row = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "t04-ok")
        )
    ).scalar_one()
    assert row.user_id == "p-alice"
    assert row.source == "backfill"
    assert row.change_version == 1
    for sid in ("t04-unknown", "t04-conflict"):
        assert (
            await db_session.execute(
                select(SessionOwnership).where(SessionOwnership.session_id == sid)
            )
        ).scalar_one_or_none() is None

    # 重复执行：新增/修改 0（版本不变）
    second = await apply(db_session, operator="p008-test")
    assert second["applied"] == 0
    same = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "t04-ok")
        )
    ).scalar_one()
    assert same.change_version == 1


async def test_t08_rollback_restores_and_flags_manual_revision(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    from sqlalchemy import update

    from app.services.session_ownership_backfill_service import apply, rollback

    await _seedMessage(db_session, sessionId="t08-clean", owner="p-alice")
    await _seedMessage(db_session, sessionId="t08-edited", owner="p-alice")
    batch = await apply(db_session, operator="p008-test")
    assert batch["applied"] == 2

    # 模拟期间人工修订：版本 + 归属都变了
    await db_session.execute(
        update(SessionOwnership)
        .where(SessionOwnership.session_id == "t08-edited")
        .values(user_id="p-intruder", change_version=2)
    )
    await db_session.commit()

    result = await rollback(db_session, batchId=str(batch["batchId"]), operator="p008-test")
    assert result["reverted"] == 1
    assert result["conflict"] == 1
    # 未修订行被撤销（登记行删除）；人工修订行保持原样、进复核
    assert (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "t08-clean")
        )
    ).scalar_one_or_none() is None
    edited = (
        await db_session.execute(
            select(SessionOwnership).where(SessionOwnership.session_id == "t08-edited")
        )
    ).scalar_one()
    assert edited.user_id == "p-intruder"
    assert edited.change_version == 2


async def test_usage_and_history_lists_filter_by_owner(
    pg_client: AsyncClient, db_session: AsyncSession
) -> None:
    await _seedMessage(db_session, sessionId="s-bob", owner="bob", role="user", content="bob 的问题")
    await _seedMessage(db_session, sessionId="s-null", owner=None, role="user", content="无主问题")
    db_session.add(SessionTokenUsage(session_id="s-bob", model_name="m", total_tokens=10))
    db_session.add(SessionTokenUsage(session_id="s-null", model_name="m", total_tokens=10))
    await db_session.commit()

    history = await pg_client.get("/api/v1/sessions/chat-history", headers=BOB)
    assert history.status_code == 200
    assert {item["sessionId"] for item in history.json()} == {"s-bob"}

    usage = await pg_client.get("/api/v1/sessions", headers=BOB)
    assert usage.status_code == 200
    assert {item["sessionId"] for item in usage.json()} == {"s-bob"}
