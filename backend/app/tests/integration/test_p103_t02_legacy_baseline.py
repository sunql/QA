"""P1-03.T02 验收：复现旧链路（证据丢失基线）+ 未知范围标记不可证。

任务书 T02：

> 用一条含查询数字和制度解释的回答，记录同步、流式、重试及多步下引用何时丢失。
> 明确不可恢复的历史数据范围。
> 完成判据　旧消息不得将当前规则伪造为当时指纹。未知范围标记不可证。

本文件交付三组断言（真实 PostgreSQL + 完整 API 链路）：

1. **判据 A（不得伪造当时指纹）**——交付面一致性：导出 / 单条导出 / 会话列表
   预览必须与 ``/messages`` 走**同一条**收窄判定。此前三条路径把执行时指纹
   取到却丢弃 ⇒ 策略收窄后的旧聚合值在导出/列表里照出（等于把当前规则当成
   当时的指纹）。
2. **判据 B（未知范围标记不可证）**——``ChatMessageRead.policy_status`` 落三态：
   ``complete`` / ``narrowed`` / ``unknown``；``unknown`` = 不可证，但**放行行为
   不变**（沿用 P1-03.T01 的既定决策，不因 unknown 隔离）。
3. **不可恢复范围**——旧行三列 NULL ⇒ 永久不可证（不可回填）；制度解释的来源
   在 chat 渠道**没有任何表承载**（见 T02 报告「不可恢复的历史数据范围」）。

指纹来源：借用**执行守卫**对同一 SQL 的真实判定（与 T01 J03 用例同法），
消息行手工种入该指纹（对照）或一个不存在的旧指纹（收窄态）。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SessionMessage, SessionQueryState
from app.infrastructure.request_scope import RequestScope, resetScope, setScope
from app.services.data_access_guard import assertTablesAllowed
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.policy_decision_recorder import (
    clearPolicyDecision,
    peekPolicyDecision,
)
from app.tests.integration.test_p103_dependency_contract import (
    _setupAssetDatasource,
)

pytestmark = pytest.mark.asyncio

#: 回答里的**查询数字**（旧聚合值）与**制度解释**放在一起 —— 任务书要求的形状。
ANSWER_TEXT = "合计 5000 万；按《收货管理制度》第三条，超过 3000 万需总监审批。"

#: 回答所依据的查询（asset 模式下的 ZJTH.PRECEIPT，已授权 ⇒ 资产级核对通过）。
QUERY_SQL = "SELECT ID FROM ZJTH.PRECEIPT"

#: 一个**不存在于当前授权**的旧指纹（模拟：执行后策略收窄）。
STALE_FINGERPRINT = "0000000000000000"


async def _currentFingerprint(
    dbSession: AsyncSession, ds: object, user: object
) -> str:
    """当前授权下这条 SQL 的判定指纹（执行守卫的真实判定）。"""
    clearPolicyDecision()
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
        await assertTablesAllowed(
            session=dbSession,
            datasourceId=ds.id,
            sql=QUERY_SQL,
        )
        snapshot = peekPolicyDecision()
    finally:
        resetScope(token)
    assert snapshot is not None, "前置：守卫应留下执行时快照"
    return snapshot.fingerprint


async def _seedSession(
    dbSession: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
    fingerprint: str | None,
) -> None:
    """种一个会话：user 提问 + assistant 回答（带执行时指纹）。"""
    now = datetime.now(UTC)
    dbSession.add_all([
        SessionMessage(
            session_id=sessionId,
            role="user",
            content="上个月收货总量是多少？按制度需要审批吗？",
            channel="chat",
            user_id=owner,
            created_time=now,
            updated_time=now,
        ),
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content=ANSWER_TEXT,
            sql_generated=QUERY_SQL,
            channel="chat",
            user_id=owner,
            policy_fingerprint=fingerprint,
            policy_version=1 if fingerprint else None,
            policy_assets=["v1:UNKNOWN:THBI:ZJTH:PRECEIPT"] if fingerprint else None,
            created_time=now,
            updated_time=now,
        ),
        SessionQueryState(
            session_id=sessionId,
            datasource_id=datasourceId,
            user_id=userId,
            turn_count=1,
        ),
    ])
    await dbSession.commit()


async def _messagesOf(
    client: AsyncClient, sessionId: str, username: str
) -> list[dict]:
    """读某会话的消息流（走完整 API 链路）。"""
    resp = await client.get(
        f"/api/v1/sessions/{sessionId}/messages",
        headers={"X-User-Id": username},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["messages"]


def _uniqueSessionId(prefix: str) -> str:
    from app.tests.integration.test_p0_01_acceptance import _unique

    return _unique(prefix)


# ---------------------------------------------------------------------------
# 判据 A：交付面一致性（导出 / 单条导出 / 会话列表）
# ---------------------------------------------------------------------------


class TestT02DeliveryPathParity:
    """旧消息不得把当前规则当成当时的指纹：三条交付路径必须与 /messages 同判。"""

    async def test_export_payload_isolates_narrowed_answer(
        self,
        client: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """导出：策略已收窄（指纹不一致）⇒ 旧聚合值必须被占位替换。"""
        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-export-narrowed")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=STALE_FINGERPRINT,
        )

        import app.api.v1.session as sessionModule

        captured: dict[str, object] = {}

        class _CapturingBuilder:
            def build(self, payload):
                captured["payload"] = payload
                return b"%PDF-1.4 captured"

        monkeypatch.setattr(sessionModule, "ChatExportPdfBuilder", _CapturingBuilder)
        resp = await client.post(
            f"/api/v1/sessions/{sessionId}/export.pdf",
            json={},
            headers={"X-User-Id": user.username},
        )

        assert resp.status_code == 200, resp.text
        payload = captured["payload"]
        texts = [turn.assistant_content for turn in payload.turns]
        assert ANSWER_TEXT not in "".join(texts), (
            "指纹不一致（策略收窄）⇒ 旧聚合值不得在导出里照出"
        )
        hiddenTurn = next(
            turn for turn in payload.turns if turn.assistant_content == ISOLATED_HISTORY_CONTENT
        )
        assert hiddenTurn.sql is None
        assert hiddenTurn.chart_option is None

    async def test_export_payload_keeps_matching_fingerprint_answer(
        self,
        client: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """对照：指纹与当前授权一致 ⇒ 导出内容照常（防过度隔离）。"""
        user, ds = await _setupAssetDatasource(dbSession)
        fingerprint = await _currentFingerprint(dbSession, ds, user)
        sessionId = _uniqueSessionId("s-p103-t02-export-ok")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=fingerprint,
        )

        import app.api.v1.session as sessionModule

        captured: dict[str, object] = {}

        class _CapturingBuilder:
            def build(self, payload):
                captured["payload"] = payload
                return b"%PDF-1.4 captured"

        monkeypatch.setattr(sessionModule, "ChatExportPdfBuilder", _CapturingBuilder)
        resp = await client.post(
            f"/api/v1/sessions/{sessionId}/export.pdf",
            json={},
            headers={"X-User-Id": user.username},
        )

        assert resp.status_code == 200, resp.text
        payload = captured["payload"]
        texts = [turn.assistant_content for turn in payload.turns]
        assert ANSWER_TEXT in texts, "指纹一致 ⇒ 导出应照常"

    async def test_single_turn_export_of_narrowed_answer_is_404(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """单条导出失权（收窄）回答 ⇒ 404，不交付只有占位的文件。"""
        from sqlalchemy import select

        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-single-narrowed")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=STALE_FINGERPRINT,
        )
        messageId = (
            await dbSession.execute(
                select(SessionMessage.id).where(
                    SessionMessage.session_id == sessionId,
                    SessionMessage.role == "assistant",
                )
            )
        ).scalar_one()

        resp = await client.post(
            f"/api/v1/sessions/{sessionId}/export.pdf",
            json={"messageId": messageId},
            headers={"X-User-Id": user.username},
        )

        assert resp.status_code == 404, resp.text
        assert not resp.content.startswith(b"%PDF-1.")

    async def test_forked_copy_inherits_execution_snapshot(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """fork 副本必须继承执行时快照 ⇒ 收窄判定在副本里同样生效。

        副本没有重新执行过 ⇒ 快照说的仍是**同一批结果**当初的范围；
        不继承 ⇒ 副本变成 unknown ⇒ 旧聚合值在副本里照出。
        """
        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-fork")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=STALE_FINGERPRINT,
        )

        resp = await client.post(
            f"/api/v1/sessions/{sessionId}/fork",
            headers={"X-User-Id": user.username},
        )
        assert resp.status_code == 200, resp.text
        forkId = resp.json()["sessionId"]

        # ① 副本继承执行时快照（副本没重新执行过 ⇒ 说的是同一批结果的范围）
        from sqlalchemy import select

        copied = (
            await dbSession.execute(
                select(SessionMessage.policy_fingerprint).where(
                    SessionMessage.session_id == forkId,
                    SessionMessage.role == "assistant",
                )
            )
        ).scalar_one()
        assert copied == STALE_FINGERPRINT, (
            "fork 副本必须继承执行时快照（否则副本悄悄丢掉范围证据）"
        )

        # ② 副本本身没有数据源归因（不复制 session_query_state）⇒ 当前范围
        #    算不出来 ⇒ 状态 unknown（不可证），且内容按既定口径隔离。
        messages = await _messagesOf(client, forkId, user.username)
        assistant = next(m for m in messages if m["role"] == "assistant")
        assert assistant["policyStatus"] == "unknown", (
            "无法归因数据源 ⇒ 范围不可复核 ⇒ 必须标记 unknown"
        )
        assert assistant["content"] == ISOLATED_HISTORY_CONTENT

    async def test_chat_history_preview_isolates_narrowed_answer(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """会话列表预览也是内容出口 ⇒ 收窄回答的摘要必须换成中性占位。"""
        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-list-narrowed")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=STALE_FINGERPRINT,
        )

        resp = await client.get(
            "/api/v1/sessions/chat-history",
            headers={"X-User-Id": user.username},
        )

        assert resp.status_code == 200, resp.text
        items = resp.json()
        item = next(i for i in items if i["sessionId"] == sessionId)
        assert item["lastAnswerPreview"] == ISOLATED_HISTORY_CONTENT, (
            "指纹不一致 ⇒ 列表摘要不得照出旧聚合值"
        )


# ---------------------------------------------------------------------------
# 判据 B：未知范围标记不可证
# ---------------------------------------------------------------------------


class TestT02DependencyStatusMarker:
    """``policy_status`` 三态：complete / narrowed / unknown（unknown = 不可证）。"""

    async def test_legacy_row_is_marked_unknown_and_still_released(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """旧行（无指纹）⇒ 标记 unknown（不可证），但**放行行为不变**。"""
        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-unknown")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=None,
        )

        messages = await _messagesOf(client, sessionId, user.username)
        assistant = next(m for m in messages if m["role"] == "assistant")
        assert assistant["policyStatus"] == "unknown", (
            "未记录执行时范围 ⇒ 必须显式标记为不可证"
        )
        assert assistant["content"] == ANSWER_TEXT, (
            "unknown 不改放行行为（P1-03.T01 既定决策）"
        )

    async def test_matching_fingerprint_is_marked_complete(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指纹与当前一致 ⇒ 标记 complete（范围可证，规则未变）。"""
        user, ds = await _setupAssetDatasource(dbSession)
        fingerprint = await _currentFingerprint(dbSession, ds, user)
        sessionId = _uniqueSessionId("s-p103-t02-complete")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=fingerprint,
        )

        messages = await _messagesOf(client, sessionId, user.username)
        assistant = next(m for m in messages if m["role"] == "assistant")
        assert assistant["policyStatus"] == "complete"
        assert assistant["content"] == ANSWER_TEXT

    async def test_narrowed_row_is_isolated_and_marked_narrowed(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指纹不一致 ⇒ 标记 narrowed 且旧聚合值被隔离。"""
        user, ds = await _setupAssetDatasource(dbSession)
        sessionId = _uniqueSessionId("s-p103-t02-narrowed")
        await _seedSession(
            dbSession,
            sessionId=sessionId,
            owner=user.username,
            userId=user.id,
            datasourceId=ds.id,
            fingerprint=STALE_FINGERPRINT,
        )

        messages = await _messagesOf(client, sessionId, user.username)
        assistant = next(m for m in messages if m["role"] == "assistant")
        assert assistant["policyStatus"] == "narrowed"
        assert assistant["content"] == ISOLATED_HISTORY_CONTENT
        assert assistant["sql"] is None
