"""P0-08 C05：历史会话的二次授权（撤权后不得靠所有权继续查看失权内容）。

真实 PostgreSQL + 完整 API 链路 + **真实 DB 用户**（``dbUserId`` 非空）——
stub 头用户的 ``dbUserId`` 为空，P0-07 入口只做权威版本健康检查，无法验证
撤权，因此本文件用 ``_mkUser`` 造真实主体。

覆盖任务书 T07 / C05：

1. 甲保留会话所有权 + 有数据源授权 ⇒ 历史回放 / 续问 / 导出均通过；
2. 撤销该数据源授权 ⇒ 历史回放 **拒绝（403，不是返回空内容）**、续问拒绝、
   导出拒绝、费用 / 证据拒绝；权威库不可用 ⇒ 503（受控失败，不是放行）；
3. 重新授权 ⇒ 又能看到（证明不是永久锁死）；
4. 拒绝响应不含正文 / 引用 / 附件地址 / 费用；
5. 无法确定影响范围 ⇒ **隔离相关回答**（带 SQL 但无法归因 / 所需表失权 /
   引用文档失权时用中性占位替换，而不是整段放行）。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import GrantSubjectType
from app.domain.models import (
    DocumentCatalog,
    SessionMessage,
    SessionQueryState,
)
from app.services.data_permission_service import getDataPermissionService
from app.services.permission_cache_monitor import resetPermissionCacheMonitor
from app.services.session_access_revalidation import ISOLATED_HISTORY_CONTENT
from app.tests.integration.test_chat_api import _chat_payload, _installFakes, _seed
from app.tests.integration.test_table_acl_end_to_end import (
    _ADMIN_HEADERS,
    _BASE_PERMISSIONS,
    _grant,
    _mkUser,
    _unique,
)

pytestmark = pytest.mark.asyncio

_TABLE = "BPSUPPLIER"
_SECRET_ANSWER = "机密回答：各供应商合计 42 单，见 https://secret.example/a.pdf"


@pytest.fixture(autouse=True)
def _resetPermissionState() -> None:
    """进程内权限缓存是单例；每用例清空，避免跨用例授权串味。"""
    resetPermissionCacheMonitor()
    getDataPermissionService().clearCache()
    yield
    getDataPermissionService().clearCache()


async def _mkSessionWithDatasource(
    db_session: AsyncSession,
    *,
    sessionId: str,
    owner: str,
    userId: int,
    datasourceId: int,
    sql: str | None = None,
) -> None:
    """种入本人会话：user 行 + assistant 行 + 查询状态（绑定数据源）。"""
    now = datetime.now(UTC)
    db_session.add_all(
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
                content=_SECRET_ANSWER,
                sql_generated=sql,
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
    await db_session.commit()


async def _setupOwnedDatasource(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> tuple[object, object, object, object]:
    """Seed 模型/本体 + 真实用户 + 开启表 ACL 的数据源（ROLE 全表授权）。"""
    config, ds = await _seed(db_session)
    ds.table_acl_enabled = True
    # P1-07.T03：受控数据（table_acl_enabled）默认**拒绝**外部模型 ⇒ 本用例
    # 要验证的是「有授权⇒历史/续问可用」，故显式把测试模型加入受控数据授权
    # 名单（生产上同名开关为 system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS）。
    from app.models.system_config import SystemConfig

    db_session.add(
        SystemConfig(
            key="LLM_CONTROLLED_DATA_ALLOWED_MODELS",
            value=config.model_name,
        )
    )
    await db_session.commit()
    _installFakes(monkeypatch, config)

    user, role, _ = await _mkUser(db_session, roleCode=_unique("c05-role"))
    assert role is not None
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[None],  # NULL = 全表授权（fullAccess）
    )
    await db_session.commit()
    return config, ds, user, role


async def _revoke(client: AsyncClient, *, datasourceId: int, roleId: int) -> None:
    resp = await client.put(
        f"{_BASE_PERMISSIONS}/roles/{roleId}",
        headers=_ADMIN_HEADERS,
        json={"datasourceId": datasourceId, "tables": []},
    )
    assert resp.status_code == 204, resp.text
    getDataPermissionService().clearCache()


# ---------------------------------------------------------------------------
# 1 / 3：本人 + 有授权 ⇒ 历史 / 续问 / 导出可用；恢复授权后再次可用
# ---------------------------------------------------------------------------


async def test_c05_owner_with_grant_sees_history_and_continues(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config, ds, user, role = await _setupOwnedDatasource(db_session, monkeypatch)
    await _mkSessionWithDatasource(
        db_session,
        sessionId="s-c05-own",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        sql="SELECT * FROM PRECEIPT",
    )
    headers = {"X-User-Id": user.username}

    history = await pg_client.get(
        "/api/v1/sessions/s-c05-own/messages", headers=headers
    )
    assert history.status_code == 200, history.text
    assert _SECRET_ANSWER in history.text

    chat = await pg_client.post(
        "/api/v1/chat",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-c05-own"),
        headers=headers,
    )
    assert chat.status_code == 200, chat.text

    export = await pg_client.post(
        "/api/v1/sessions/s-c05-own/export.pdf", json={}, headers=headers
    )
    assert export.status_code == 200, export.text


# ---------------------------------------------------------------------------
# 2 / 4：撤权 ⇒ 全读面拒绝（403），响应不含正文 / 引用 / 附件 / 费用
# ---------------------------------------------------------------------------


async def test_c05_revocation_denies_history_continue_export_usage_evidence(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config, ds, user, role = await _setupOwnedDatasource(db_session, monkeypatch)
    await _mkSessionWithDatasource(
        db_session,
        sessionId="s-c05-revoked",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        sql="SELECT * FROM PRECEIPT",
    )
    headers = {"X-User-Id": user.username}

    # 撤权前先证明能看到（否则撤权后的 403 可能是别的守卫）。
    assert (
        await pg_client.get("/api/v1/sessions/s-c05-revoked/messages", headers=headers)
    ).status_code == 200

    await _revoke(pg_client, datasourceId=ds.id, roleId=role.id)

    # 历史回放：拒绝，且**不是**返回空内容（status 403 + 错误码）。
    history = await pg_client.get(
        "/api/v1/sessions/s-c05-revoked/messages", headers=headers
    )
    assert history.status_code == 403, history.text
    assert history.json()["details"]["code"] == "TABLE_ACCESS_DENIED"
    _assert_no_content_leak(history.text)

    # 费用台账（含 cost / token）
    usage = await pg_client.get(
        "/api/v1/sessions/s-c05-revoked/usage", headers=headers
    )
    assert usage.status_code == 403, usage.text
    _assert_no_content_leak(usage.text)

    # 续问（非流式 + 流式都必须拒绝；流式在首帧之前）
    chat = await pg_client.post(
        "/api/v1/chat",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-c05-revoked"),
        headers=headers,
    )
    assert chat.status_code == 403, chat.text
    stream = await pg_client.post(
        "/api/v1/chat/stream",
        json=_chat_payload("各供应商的收货数量汇总", ds.id, "s-c05-revoked"),
        headers=headers,
    )
    assert stream.status_code == 403, stream.text
    assert "event:" not in stream.text

    # 导出
    export = await pg_client.post(
        "/api/v1/sessions/s-c05-revoked/export.pdf", json={}, headers=headers
    )
    assert export.status_code == 403, export.text
    _assert_no_content_leak(export.text)

    # 证据（SQL 原文 / 结果哈希）
    evidence = await pg_client.get(
        "/api/v1/evidences/by-session/s-c05-revoked", headers=headers
    )
    assert evidence.status_code == 403, evidence.text

    # 复制（fork 等同把内容交付给用户）：失权后同样拒绝，且不产生副本
    fork = await pg_client.post(
        "/api/v1/sessions/s-c05-revoked/fork", headers=headers
    )
    assert fork.status_code == 403, fork.text
    _assert_no_content_leak(fork.text)


def _assert_no_content_leak(text: str) -> None:
    """拒绝响应不得回显正文 / 引用 / 附件地址 / 费用。"""
    assert "机密回答" not in text
    assert "历史问题" not in text
    assert "secret.example" not in text
    assert "chunk_text" not in text
    assert "cost" not in text.lower()
    assert "total_tokens" not in text.lower()
    assert "sql_generated" not in text


# ---------------------------------------------------------------------------
# 3：恢复授权 ⇒ 又能看到（不是永久锁死）
# ---------------------------------------------------------------------------


async def test_c05_regrant_restores_access(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config, ds, user, role = await _setupOwnedDatasource(db_session, monkeypatch)
    await _mkSessionWithDatasource(
        db_session,
        sessionId="s-c05-regrant",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        sql="SELECT * FROM PRECEIPT",
    )
    headers = {"X-User-Id": user.username}

    await _revoke(pg_client, datasourceId=ds.id, roleId=role.id)
    assert (
        await pg_client.get("/api/v1/sessions/s-c05-regrant/messages", headers=headers)
    ).status_code == 403

    # 重新授权（直接写库，绕过 API 对业务表名存在性的校验）。
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[None],
    )
    await db_session.commit()
    getDataPermissionService().clearCache()

    restored = await pg_client.get(
        "/api/v1/sessions/s-c05-regrant/messages", headers=headers
    )
    assert restored.status_code == 200, restored.text
    assert _SECRET_ANSWER in restored.text

    # 恢复授权后复制入口一并恢复（副本归属本人，源会话不变）
    fork = await pg_client.post(
        "/api/v1/sessions/s-c05-regrant/fork", headers=headers
    )
    assert fork.status_code == 200, fork.text
    body = fork.json()
    assert body["sessionId"] != "s-c05-regrant"
    assert body["sourceSessionId"] == "s-c05-regrant"
    assert body["copiedMessages"] == 2


# ---------------------------------------------------------------------------
# 4：权威库不可用 ⇒ 503（受控失败，不是放行）
# ---------------------------------------------------------------------------


async def test_c05_authority_unavailable_returns_503(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    _config, ds, user, _role = await _setupOwnedDatasource(db_session, monkeypatch)
    await _mkSessionWithDatasource(
        db_session,
        sessionId="s-c05-authority-down",
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        sql="SELECT * FROM PRECEIPT",
    )
    headers = {"X-User-Id": user.username}

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("authority db down")

    monkeypatch.setattr(
        "app.services.sensitive_access_gate.readVersion", _boom
    )

    history = await pg_client.get(
        "/api/v1/sessions/s-c05-authority-down/messages", headers=headers
    )
    assert history.status_code == 503, history.text
    _assert_no_content_leak(history.text)

    export = await pg_client.post(
        "/api/v1/sessions/s-c05-authority-down/export.pdf", json={}, headers=headers
    )
    assert export.status_code == 503, export.text


# ---------------------------------------------------------------------------
# 5：无法确定影响范围 ⇒ 隔离相关回答（不整段放行）
# ---------------------------------------------------------------------------


async def test_c05_undeterminable_scope_isolates_sql_answer(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """带 SQL 但会话**无数据源绑定** ⇒ 无法归因 ⇒ 该条回答被隔离。"""
    _config, _ds, user, _role = await _setupOwnedDatasource(db_session, monkeypatch)
    now = datetime.now(UTC)
    db_session.add_all(
        [
            SessionMessage(
                session_id="s-c05-undeterminable",
                role="user",
                content="历史问题",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id="s-c05-undeterminable",
                role="assistant",
                content=_SECRET_ANSWER,
                sql_generated="SELECT * FROM BPSUPPLIER",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
        ]
    )
    await db_session.commit()

    resp = await pg_client.get(
        "/api/v1/sessions/s-c05-undeterminable/messages",
        headers={"X-User-Id": user.username},
    )
    assert resp.status_code == 200, resp.text
    assistant = [m for m in resp.json()["messages"] if m["role"] == "assistant"]
    assert len(assistant) == 1
    assert assistant[0]["content"] == ISOLATED_HISTORY_CONTENT
    assert assistant[0]["sql"] is None
    assert "机密回答" not in resp.text


async def test_c05_revoked_table_isolates_only_affected_answer(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """单数据源下：已授权表的历史回答保留，失权表的回答被隔离。"""
    _config, ds, user, role = await _setupOwnedDatasource(db_session, monkeypatch)
    # 改为只授权 BPSUPPLIER（重写授权集合）。
    from sqlalchemy import delete

    from app.domain.models import DataPermissionGrant

    await db_session.execute(
        delete(DataPermissionGrant).where(
            DataPermissionGrant.datasource_id == ds.id
        )
    )
    _grant(
        db_session,
        ds,
        subjectType=GrantSubjectType.ROLE.value,
        subjectId=role.id,
        tables=[_TABLE],
    )
    await db_session.commit()
    getDataPermissionService().clearCache()

    now = datetime.now(UTC)
    db_session.add_all(
        [
            SessionQueryState(
                session_id="s-c05-partial",
                datasource_id=ds.id,
                user_id=user.id,
                turn_count=2,
            ),
            SessionMessage(
                session_id="s-c05-partial",
                role="assistant",
                content="允许的旧结果",
                sql_generated=f"SELECT * FROM {_TABLE}",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
            SessionMessage(
                session_id="s-c05-partial",
                role="assistant",
                content="失权的旧结果 99",
                sql_generated="SELECT * FROM SECRET_ORDERS",
                channel="chat",
                user_id=user.username,
                created_time=now,
                updated_time=now,
            ),
        ]
    )
    await db_session.commit()

    resp = await pg_client.get(
        "/api/v1/sessions/s-c05-partial/messages",
        headers={"X-User-Id": user.username},
    )
    assert resp.status_code == 200, resp.text
    assistant = [m for m in resp.json()["messages"] if m["role"] == "assistant"]
    allowed = next(m for m in assistant if m["sql"] is not None)
    isolated = next(m for m in assistant if m["sql"] is None)
    assert allowed["content"] == "允许的旧结果"
    assert isolated["content"] == ISOLATED_HISTORY_CONTENT
    assert "失权的旧结果" not in resp.text


async def test_c05_revoked_document_citation_is_isolated(
    pg_client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """引用文档当前不可达（密级超出身）⇒ 隔离该条回答及引用。"""
    _config, _ds, user, _role = await _setupOwnedDatasource(db_session, monkeypatch)

    # 用户默认密级 L0/L1；把引用文档设为 L3 ⇒ 当前不可达。
    db_session.add(
        DocumentCatalog(
            document_id="DOC-C05-L3",
            document_name="L3 机密文档",
            document_type="CONTRACT",
            version="v1.0",
            security_level="L3",
        )
    )
    await db_session.commit()

    now = datetime.now(UTC)
    db_session.add_all(
        [
            SessionMessage(
                session_id="s-c05-doc",
                role="assistant",
                content="依据 L3 文档给出的机密结论",
                channel="doc_qa",
                user_id=user.username,
                citations=[
                    {
                        "id": 1,
                        "document_id": "DOC-C05-L3",
                        "chunk_text": "机密原文片段",
                    }
                ],
                created_time=now,
                updated_time=now,
            ),
        ]
    )
    await db_session.commit()

    resp = await pg_client.get(
        "/api/v1/sessions/s-c05-doc/messages",
        headers={"X-User-Id": user.username},
    )
    assert resp.status_code == 200, resp.text
    assistant = resp.json()["messages"][0]
    assert assistant["content"] == ISOLATED_HISTORY_CONTENT
    assert assistant["citations"] is None
    assert "机密原文片段" not in resp.text
    assert "机密结论" not in resp.text
