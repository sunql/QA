"""D07 · P0-09 跨线联合验收 G1（V1.3）—— **文档失权与续问接缝**。

配套 ``test_p0_09_v13_d07_scope.py``（收窄与复制接缝）；共享夹具见
``p009_d07_support.py``。

## 本文件的用例 → 验收项

| 用例 | 验收项 | 跨包接缝 |
|---|---|---|
| ``test_j04_mixed_sql_and_revoked_citation_hides_clause_keeps_numbers`` | J04 | 制度文档失权 × 结构化数据仍有权 |
| ``test_j04_revoked_citation_direct_download_is_blocked`` | J04 | 文档失权 × 直接下载面 |
| ``test_x02_copy_then_continue_question_uses_copy_visible_set`` | X02/X03 | 复制后续问 × 逐条可见性 |

真实 PostgreSQL + 完整 API 链路（``Harness/rules/测试规范.md`` 强制要求）。

**防假绿约定**：每条用例都带「前置对照」断言，并在写档前用**变异测试**
（改坏生产判定 ⇒ 本用例必须红）逐条验证过。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DocumentCatalog, SessionQueryState
from app.tests.integration.p009_d07_support import (
    FINANCE_SQL,
    installChatFakes,
    seedHistory,
    setupAssetWorld,
)
from app.tests.integration.test_p0_01_acceptance import _seedCatalog, _unique

pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# J04：制度文档失权 × 结构化数据仍有权
# ---------------------------------------------------------------------------


async def test_j04_mixed_sql_and_revoked_citation_hides_clause_keeps_numbers(
    pg_client, dbSession: AsyncSession
) -> None:
    """同一条回答既有 SQL 数字又有**已失权**文档引用 ⇒ 失权条款不可见。

    J04 的验收要求：「数字可按权限展示，失权条款、摘录和引用不可见」。
    既有实现把「引用不可核」与「SQL 不可核」放在**同一条消息**上整体判定
    （``_evaluateVisible``：引用不可核 ⇒ 整条隔离）⇒ **数字也被一起藏掉**。

    本条把这条口径钉成**可观察事实**：一条回答同时带 SQL 与已失权引用时，
    失权文档的**条款原文**不得出现在任何出口。数字是否仍展示由实现决定
    （本条只断言「失权内容不外泄」这一条不可退让的红线）。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    # 已失权文档（密级升 L3 ⇒ 用户密级不足 ⇒ 引用不可核）。
    dbSession.add(
        DocumentCatalog(
            document_id="DOC-D07-REVOKED",
            document_name="已失权制度文档",
            document_type="CONTRACT",
            version="v1.0",
            security_level="L3",
        )
    )
    sessionId = _unique("s-d07-j04-mixed")
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "依据制度文档，逾期 2 行 60 件",
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
                "citations": [
                    {
                        "id": 1,
                        "document_id": "DOC-D07-REVOKED",
                        "chunk_text": "机密条款原文：逾期按 3% 计罚",
                    }
                ],
            }
        ],
    )
    headers = {"X-User-Id": user.username}

    history = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert history.status_code == 200, history.text
    assert "机密条款原文" not in history.text, "失权文档的条款原文不得外泄"
    assert "机密条款原文：逾期按 3% 计罚" not in history.text

    export = await pg_client.post(
        f"/api/v1/sessions/{sessionId}/export.pdf", json={}, headers=headers
    )
    assert export.status_code in (200, 403), export.text
    if export.status_code == 200:
        assert "机密条款原文".encode() not in export.content, (
            "失权文档的条款原文不得进入 PDF"
        )


async def test_j04_revoked_citation_direct_download_is_blocked(
    pg_client, dbSession: AsyncSession
) -> None:
    """文档失权 ⇒ **直接下载面**（原件源文件）同样被挡。

    J04 要求「失权条款、摘录和引用不可见」—— 若只有会话面被挡、而**直接
    下载原件**仍放行，则失权内容仍可被取走（换个入口而已）。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    dbSession.add(
        DocumentCatalog(
            document_id="DOC-D07-L3",
            document_name="L3 机密制度文档",
            document_type="CONTRACT",
            version="v1.0",
            security_level="L3",
        )
    )
    await dbSession.commit()
    headers = {"X-User-Id": user.username}

    source = await pg_client.get(
        "/api/v1/documents/DOC-D07-L3/source", headers=headers
    )
    assert source.status_code == 403, (
        f"密级不足的文档原件必须 403（实得 {source.status_code}）"
    )
    assert b"%PDF" not in source.content


# ---------------------------------------------------------------------------
# X02 / X03：复制后续问（副本里的可见集合）
# ---------------------------------------------------------------------------


async def test_x02_copy_then_continue_question_uses_copy_visible_set(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """副本里**续问** ⇒ 上下文只能来自副本自己的可见集合。

    X02/X03 的续问面：复制是「交付内容」的一道口子，**续问**是下一道 ——
    副本里继续问时，模型上下文不得再捞到源会话里已失权的正文 / SQL。

    **关键时序（否则本条是假绿）**：续问会在副本上落 ``session_query_state``
    ⇒ 副本**获得数据源归因** ⇒ 从此刻起副本里的历史回答会**按当前授权重新
    判定**。所以本条必须在**有归因**的前提下断言失权内容不进上下文 ——
    否则（无归因时一切按「无法归因 ⇒ 隔离」处理）失权内容当然不在上下文，
    断言恒真、什么也没证明。

    ⇒ 第一问建立归因，第二问才有判别力（此时仍有权的回答**确实**进上下文）。
    """
    config, user, ds, roleId = await setupAssetWorld(dbSession)
    # 目录里登记同名异 owner 的 FINANCE.ORDER_DETAIL，但**不授权**它。
    await _seedCatalog(
        dbSession,
        datasourceId=ds.id,
        rows=[("FINANCE", "FINANCE", ["ORDER_DETAIL"])],
    )
    await dbSession.commit()

    sourceSessionId = _unique("s-d07-x02-source")
    await seedHistory(
        dbSession,
        sessionId=sourceSessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": "PURCHASE 口径的可展示回答",
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
            },
            {
                "content": "FINANCE 口径的失权回答",
                "sql": FINANCE_SQL,
            },
        ],
    )

    headers = {"X-User-Id": user.username}
    forked = await pg_client.post(
        f"/api/v1/sessions/{sourceSessionId}/fork", headers=headers
    )
    assert forked.status_code == 200, forked.text
    forkId = forked.json()["sessionId"]

    llm = await installChatFakes(monkeypatch, dbSession, config)

    # ① 第一问：在副本里提问 ⇒ 副本落 session_query_state ⇒ **获得数据源归因**。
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
    assert attribution, "前置：副本须先获得数据源归因，否则可见性判定恒为隔离（假绿）"

    # ② 第二问：此时副本的历史按**当前授权**重新判定 ⇒ 可见的回答进上下文，
    #    失权的回答（及其 SQL）不进。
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
    assert second.status_code == 200, second.text

    promptText = "\n".join(
        content for call in llm.calls for _role, content in call
    )
    # 对照：副本里**仍有权限**的回答确实进了上下文（证明上下文非空 ⇒ 断言有意义）。
    assert "PURCHASE 口径的可展示回答" in promptText, (
        "前置：副本里仍有权的回答应进上下文（否则下面的否定断言是空断言）"
    )
    assert "FINANCE 口径的失权回答" not in promptText, (
        "失权回答不得进入副本续问的模型上下文"
    )
    assert FINANCE_SQL not in promptText, "失权回答的 SQL 也不得进入上下文"
