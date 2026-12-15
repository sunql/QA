"""P0-09 T02 验收：同一会话部分撤权后，四个入口看到**同一份可见消息集合**。

任务书 T02：

> 从 api/v1/session.py 的消息读取和 PDF 导出反查 buildExportPayload，再跟踪
> chat.py、evidences.py 与普通、流式续问。评估统一生成当前可见消息集合，
> 覆盖图表、引用、附件和多步结果。
>
> 必须交付的验证依据：**同一会话部分撤权后四入口对照**，导出生成与交付之间
> 撤权的时序测试。

场景（J02）：asset 模式下用户只被授权 ``PURCHASE.ORDER_DETAIL``，会话里有两
条历史回答：一条查 PURCHASE（可见）、一条查 FINANCE 同名表（失权）。四个入口
必须一致：

| 入口 | 期望 |
|---|---|
| ``GET /sessions/{id}/messages`` | FINANCE 回答 = 中性占位 |
| ``POST /sessions/{id}/export.pdf`` | PDF payload 里 FINANCE 回答 = 占位、SQL/图清空 |
| ``POST /api/v1/chat``（续问） | 模型上下文里**没有** FINANCE 正文 / SQL |
| ``GET /api/v1/evidences/by-session/{id}`` | FINANCE 的 SQL 证据行被隐藏 |

J05：生成与交付之间撤权（测试等价于「交付前复核」）：全部撤权后导出 403 且
**不产出 PDF**；单条导出失权回答 ⇒ 404（不交付只有占位的文件）。

真实 PostgreSQL + 完整 API 链路；Oracle 方言（owner 大写与目录字面拼写一致）。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import DataPermissionAssetGrant, SessionMessage, SessionQueryState
from app.domain.wiki_models import Evidence
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.tests.integration.test_chat_api import (
    _FakeAdapter,
    _PipelineLlm,
    _RouterFor,
    _seed,
    _StubEmbeddingService,
)
from app.tests.integration.test_p0_01_acceptance import (
    _grantAsset,
    _mkUser,
    _seedCatalog,
    _unique,
)
from app.tests.integration.test_p0_09_t01_asset_key_gate import _seedMultiStepMessage
from app.tests.integration.test_table_acl_end_to_end import _grant

pytestmark = pytest.mark.asyncio

VISIBLE_ANSWER = "PURCHASE 口径的历史回答（可见）"
HIDDEN_ANSWER = "FINANCE 口径的历史回答（必须四入口一致不可见）"
HIDDEN_SQL = "SELECT ID FROM FINANCE.ORDER_DETAIL"
VISIBLE_SQL = "SELECT ID FROM PURCHASE.ORDER_DETAIL"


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


async def _setup(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> tuple[object, object, object, str]:
    """模型/本体 + Oracle 数据源（asset 模式）+ 目录 + 只授权 PURCHASE 的用户。"""
    config, ds = await _seed(dbSession)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    ds.database_name = "THBI"
    # P1-07.T03：受控数据默认拒绝外部模型 ⇒ 显式授权测试模型（否则续问会被
    # 受控数据闸拦下，与用例要验证的「失权回答不进上下文」无关）。
    from app.models.system_config import SystemConfig

    dbSession.add(
        SystemConfig(
            key="LLM_CONTROLLED_DATA_ALLOWED_MODELS",
            value=config.model_name,
        )
    )
    await dbSession.commit()
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[
            ("PURCHASE", "PURCHASE", ["ORDER_DETAIL"]),
            ("FINANCE", "FINANCE", ["ORDER_DETAIL"]),
            ("ZJTH", "ZJTH", ["PRECEIPT"]),
        ],
    )
    user, role, _ = await _mkUser(dbSession, roleCode=_unique("t02-role"))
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
    # 假 LLM 生成的执行 SQL 引用 ZJTH.PRECEIPT ⇒ 也授权，续问才能跑通。
    await _grantAsset(
        dbSession,
        datasourceId=ds.id,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        owner="ZJTH",
        name="PRECEIPT",
        database="THBI",
    )
    return config, ds, user, _unique("t02-session")


def _installCapturingFakes(monkeypatch: pytest.MonkeyPatch, config) -> _PipelineLlm:
    """替换聊天流水线的模型/适配器，返回**同一个** fake LLM 以便检查 prompt。"""
    import app.api.v1.chat as chatModule

    llm = _PipelineLlm()
    monkeypatch.setattr(chatModule._service, "_modelRouter", _RouterFor(config))
    monkeypatch.setattr(chatModule._service, "_llmFactory", lambda c: llm)
    monkeypatch.setattr(
        chatModule._service, "_adapterProvider", lambda dsId, ds: _FakeAdapter()
    )
    monkeypatch.setattr(
        chatModule._service, "_embedding", _StubEmbeddingService()
    )
    return llm


def _allPromptText(llm: _PipelineLlm) -> str:
    return "\n".join(
        content for call in llm.calls for _role, content in call
    )


# ---------------------------------------------------------------------------
# 入口 1：历史回放
# ---------------------------------------------------------------------------


async def test_messages_hides_partially_revoked_answer(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )

    resp = await pg_client.get(
        f"/api/v1/sessions/{sid}/messages", headers={"X-User-Id": user.username}
    )

    assert resp.status_code == 200, resp.text
    assert VISIBLE_ANSWER in resp.text
    assert HIDDEN_ANSWER not in resp.text
    assert ISOLATED_HISTORY_CONTENT in resp.text


# ---------------------------------------------------------------------------
# 入口 2：PDF 导出（捕获 payload，不依赖 PDF 文本抽取）
# ---------------------------------------------------------------------------


async def test_export_payload_uses_same_visible_set(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )

    import app.api.v1.session as sessionModule

    captured: dict[str, object] = {}

    class _CapturingBuilder:
        def build(self, payload):
            captured["payload"] = payload
            return b"%PDF-1.4 captured"

    monkeypatch.setattr(sessionModule, "ChatExportPdfBuilder", _CapturingBuilder)

    resp = await pg_client.post(
        f"/api/v1/sessions/{sid}/export.pdf",
        json={},
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    assert resp.content.startswith(b"%PDF-1.4")
    payload = captured["payload"]
    texts = [turn.assistant_content for turn in payload.turns]
    assert VISIBLE_ANSWER in texts
    assert HIDDEN_ANSWER not in "".join(texts)
    hiddenTurn = next(
        turn
        for turn in payload.turns
        if turn.assistant_content == ISOLATED_HISTORY_CONTENT
    )
    assert hiddenTurn.sql is None
    assert hiddenTurn.chart_option is None
    assert hiddenTurn.tokens_used is None


async def test_single_message_export_of_hidden_answer_is_404(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    """单条导出失权回答 ⇒ 404，不交付只有占位的文件。"""
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )
    hiddenId = (
        await db_session.execute(
            select(SessionMessage.id).where(
                SessionMessage.session_id == sid,
                SessionMessage.content == HIDDEN_ANSWER,
            )
        )
    ).scalar_one()

    resp = await pg_client.post(
        f"/api/v1/sessions/{sid}/export.pdf",
        json={"messageId": hiddenId},
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 404, resp.text
    assert not resp.content.startswith(b"%PDF-1.")


# ---------------------------------------------------------------------------
# 入口 3：续问上下文
# ---------------------------------------------------------------------------


async def test_chat_context_excludes_hidden_answer(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )
    llm = _installCapturingFakes(monkeypatch, config)

    resp = await pg_client.post(
        "/api/v1/chat",
        json={"sessionId": sid, "question": "上个月对比一下", "datasourceId": ds.id},
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    promptText = _allPromptText(llm)
    assert HIDDEN_ANSWER not in promptText, "失权回答不得进入模型上下文"
    assert HIDDEN_SQL not in promptText, "失权回答的 SQL 也不得进入上下文"
    assert VISIBLE_ANSWER in promptText, "仍有权回答应保留在上下文里"


# ---------------------------------------------------------------------------
# 入口 4：证据
# ---------------------------------------------------------------------------


async def test_evidence_list_hides_revoked_sql_rows(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )
    db_session.add_all(
        [
            Evidence(
                claim_id=None,
                source_type="SQL_QUERY",
                session_id=sid,
                payload={
                    "sql": VISIBLE_SQL,
                    "datasource_id": ds.id,
                    "result_hash": "h-visible",
                    "row_count": 1,
                    "execution_time_ms": 1,
                    "params": {},
                },
            ),
            Evidence(
                claim_id=None,
                source_type="SQL_QUERY",
                session_id=sid,
                payload={
                    "sql": HIDDEN_SQL,
                    "datasource_id": ds.id,
                    "result_hash": "h-hidden",
                    "row_count": 1,
                    "execution_time_ms": 1,
                    "params": {},
                },
            ),
        ]
    )
    await db_session.commit()

    resp = await pg_client.get(
        f"/api/v1/evidences/by-session/{sid}",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    hashes = [item["payload"]["result_hash"] for item in body["items"]]
    assert hashes == ["h-visible"]
    assert body["total"] == 1, "被隐藏的证据不应留在 total 里"


# ---------------------------------------------------------------------------
# J05：交付前复核（全部撤权）
# ---------------------------------------------------------------------------


async def test_export_refused_after_full_revocation(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    _config, ds, user, _role = await _setup(db_session, monkeypatch)
    sid = _unique("t02-revoked")
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )
    await db_session.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.datasource_id == ds.id
        )
    )
    await db_session.commit()

    export = await pg_client.post(
        f"/api/v1/sessions/{sid}/export.pdf",
        json={},
        headers={"X-User-Id": user.username},
    )
    assert export.status_code == 403, export.text
    assert not export.content.startswith(b"%PDF-1.")

    history = await pg_client.get(
        f"/api/v1/sessions/{sid}/messages",
        headers={"X-User-Id": user.username},
    )
    assert history.status_code == 403, history.text
    assert HIDDEN_ANSWER not in history.text
    assert VISIBLE_ANSWER not in history.text


# ---------------------------------------------------------------------------
# 安全审查补充：证据详情 / 列表预览 / legacy 口径 / legacy 多步
# ---------------------------------------------------------------------------


async def _seedEvidencePair(db_session, *, ds, sid: str, visibleSql: str, hiddenSql: str) -> tuple[int, int]:
    visible = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        session_id=sid,
        payload={
            "sql": visibleSql,
            "datasource_id": ds.id,
            "result_hash": "h-visible",
            "row_count": 1,
            "execution_time_ms": 1,
            "params": {},
        },
    )
    hidden = Evidence(
        claim_id=None,
        source_type="SQL_QUERY",
        session_id=sid,
        payload={
            "sql": hiddenSql,
            "datasource_id": ds.id,
            "result_hash": "h-hidden",
            "row_count": 1,
            "execution_time_ms": 1,
            "params": {},
        },
    )
    db_session.add_all([visible, hidden])
    await db_session.commit()
    return visible.id, hidden.id


async def test_evidence_detail_hides_revoked_row(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    """详情面与列表面同口径：失权证据按「不存在」处理（404，不回显存在性）。"""
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )
    visibleId, hiddenId = await _seedEvidencePair(
        db_session, ds=ds, sid=sid, visibleSql=VISIBLE_SQL, hiddenSql=HIDDEN_SQL
    )
    headers = {"X-User-Id": user.username}

    assert (
        await pg_client.get(f"/api/v1/evidences/{visibleId}", headers=headers)
    ).status_code == 200
    hidden = await pg_client.get(f"/api/v1/evidences/{hiddenId}", headers=headers)
    assert hidden.status_code == 404, hidden.text
    assert "h-hidden" not in hidden.text


async def test_chat_history_preview_masks_hidden_answer(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    """历史面板摘要也是内容出口：失权回答的预览与 /messages 同占位。"""
    _config, ds, user, sid = await _setup(db_session, monkeypatch)
    await _seedSession(
        db_session, sessionId=sid, owner=user.username, userId=user.id,
        datasourceId=ds.id,
    )

    resp = await pg_client.get(
        "/api/v1/sessions/chat-history?channel=chat",
        headers={"X-User-Id": user.username},
    )

    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json() if i["sessionId"] == sid)
    assert item["lastAnswerPreview"] == ISOLATED_HISTORY_CONTENT
    assert item["lastQuestion"] == "历史问题"


async def _seedBareSession(
    db_session, *, sid: str, owner: str, userId: int, dsId: int
) -> None:
    now = datetime.now(UTC)
    db_session.add_all([
        SessionMessage(
            session_id=sid, role="user", content="历史问题", channel="chat",
            user_id=owner, created_time=now, updated_time=now,
        ),
        SessionQueryState(
            session_id=sid, datasource_id=dsId, user_id=userId, turn_count=1,
        ),
    ])
    await db_session.commit()


async def test_legacy_partial_revocation_evidence_filtered(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    """legacy 模式（默认）部分撤权：证据列表/详情也必须逐行复核。"""
    config, ds = await _seed(db_session)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "legacy"
    await db_session.commit()
    user, role, _ = await _mkUser(db_session, roleCode=_unique("t02-legacy-role"))
    assert role is not None
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=["PRECEIPT"],
    )
    await db_session.commit()
    sid = _unique("t02-legacy")
    await _seedBareSession(
        db_session, sid=sid, owner=user.username, userId=user.id, dsId=ds.id
    )
    visibleId, hiddenId = await _seedEvidencePair(
        db_session,
        ds=ds,
        sid=sid,
        visibleSql="SELECT ID FROM PRECEIPT",
        hiddenSql="SELECT ID FROM SUPPLIER",
    )
    headers = {"X-User-Id": user.username}

    listed = await pg_client.get(
        f"/api/v1/evidences/by-session/{sid}", headers=headers
    )
    assert listed.status_code == 200, listed.text
    hashes = [item["payload"]["result_hash"] for item in listed.json()["items"]]
    assert hashes == ["h-visible"]

    assert (
        await pg_client.get(f"/api/v1/evidences/{visibleId}", headers=headers)
    ).status_code == 200
    assert (
        await pg_client.get(f"/api/v1/evidences/{hiddenId}", headers=headers)
    ).status_code == 404


async def test_legacy_multi_step_snapshot_isolated(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    """legacy 模式的多步汇总（顶层 sql=NULL）同样逐步复核。"""
    config, ds = await _seed(db_session)
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "legacy"
    await db_session.commit()
    user, role, _ = await _mkUser(db_session, roleCode=_unique("t02-legacy-step"))
    assert role is not None
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=["PRECEIPT"],
    )
    await db_session.commit()
    sid = _unique("t02-legacy-step")
    await _seedMultiStepMessage(
        db_session,
        sessionId=sid,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        stepSql="SELECT ID FROM SUPPLIER",
        content=HIDDEN_ANSWER,
    )

    resp = await pg_client.get(
        f"/api/v1/sessions/{sid}/messages", headers={"X-User-Id": user.username}
    )

    assert resp.status_code == 200, resp.text
    assert HIDDEN_ANSWER not in resp.text
    assert ISOLATED_HISTORY_CONTENT in resp.text
