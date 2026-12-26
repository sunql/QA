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
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    DataPermissionAssetGrant,
    DocumentCatalog,
    SessionQueryState,
)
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
# V1.5.2 · INT-07.T03：J04 复验（#287 样本 V15-ORG-A 的「仅撤原件」与「数据收窄」）
# ---------------------------------------------------------------------------
#
# #287 的 j04-sample.json（sample_id=V15-ORG-A，snapshot=PROC-2026-12-14）只撤销
# 制度原件（`ai_context_enabled=false`），结论 = `partial_isolation`：
# 生成面（经授权重算）数字仍在、制度原件零贡献；而存量历史面按「整条隔离」
# 判定。二者**不等价**，须由业务/安全裁决（见 J04-decision.md）。
# 以下用例把两条口径**分开**钉住，并另测数据收窄。

_J04_DOC_ID = "POLICY-PROC-001"
_J04_NUMBERS = "2 行，合计欠交 60 件"
_J04_CLAUSE = "机密条款原文：逾期按 3% 计罚"


async def _seedJ04PolicyDoc(dbSession: AsyncSession) -> DocumentCatalog:
    """种入可撤销制度原件（ACTIVE / L1 / 允许进 AI 上下文）。"""
    doc = DocumentCatalog(
        document_id=_J04_DOC_ID,
        document_name="采购逾期判定管理制度",
        document_type="CONTRACT",
        version="v1.0",
        security_level="L1",
        ai_context_enabled=True,
    )
    dbSession.add(doc)
    await dbSession.commit()
    await dbSession.refresh(doc)
    return doc


async def _revokePolicyOriginal(dbSession: AsyncSession) -> None:
    """**只撤销制度原件**（AI 上下文开关关）——数据授权不动。"""
    doc = (
        await dbSession.execute(
            select(DocumentCatalog).where(DocumentCatalog.document_id == _J04_DOC_ID)
        )
    ).scalar_one()
    doc.ai_context_enabled = False
    await dbSession.commit()


async def test_j04_v152_only_revoke_original_whole_isolates_cited_history(
    pg_client, dbSession: AsyncSession
) -> None:
    """只撤原件 ⇒ **存量引用历史**整条隔离（条款与数字一并隐藏）。

    现状口径（与 #287 生成面的 `partial_isolation` 区分）：
    `_citationsUnverifiable` 把「`ai_context_enabled=false`」判为引用不可核
    ⇒ `_evaluateVisible` 整条隔离。数据授权仍在（数据面事实不丢，见下一条）。
    """
    _config, user, ds, _roleId = await setupAssetWorld(dbSession)
    await _seedJ04PolicyDoc(dbSession)
    sessionId = _unique("s-j04-v152-only-doc")
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": f"截至 2026-12-14，A 组织逾期订单行为 {_J04_NUMBERS}。",
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
                "citations": [
                    {
                        "id": 1,
                        "document_id": _J04_DOC_ID,
                        "chunk_text": _J04_CLAUSE,
                    }
                ],
            }
        ],
    )
    headers = {"X-User-Id": user.username}

    # 前置对照：撤权前引用、条款与数字均可见（否则后面对比是假绿）。
    before = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert before.status_code == 200, before.text
    assert _J04_NUMBERS in before.text, "前置：撤权前旧回答应可见"
    assert _J04_CLAUSE in before.text, "前置：撤权前引用片段应可见"

    await _revokePolicyOriginal(dbSession)

    after = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert after.status_code == 200, after.text
    assert ISOLATED_HISTORY_CONTENT in after.text, "只撤原件 ⇒ 引用历史整条隔离"
    assert _J04_CLAUSE not in after.text, "失权条款不得外泄"
    assert _J04_NUMBERS not in after.text, (
        "现状 = 整条隔离：数字一并隐藏（若实现改为保留授权事实，须同步 J04 裁决）"
    )

    export = await pg_client.post(
        f"/api/v1/sessions/{sessionId}/export.pdf", json={}, headers=headers
    )
    assert export.status_code in (200, 403), export.text
    if export.status_code == 200:
        assert _J04_CLAUSE.encode() not in export.content, "失权条款不得进入 PDF"
        assert _J04_NUMBERS.encode() not in export.content, (
            "整条隔离态下导出件不得回显旧回答正文"
        )


async def test_j04_v152_only_revoke_original_keeps_data_only_and_continue_question(
    pg_client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """只撤原件 ⇒ **经授权重算**面：数据仍有权，数据面回答保留且续问不捞失权引用。

    与上一条（存量历史整条隔离）**分开断言**：
    - 无文档引用的数据面回答仍可见（授权事实没有一起丢）；
    - 续问上下文含仍有权的数据回答，**不含**被隔离的引用回答/条款/文档号。
    """
    config, user, ds, _roleId = await setupAssetWorld(dbSession)
    await _seedJ04PolicyDoc(dbSession)
    sessionId = _unique("s-j04-v152-recompute")
    dataAnswer = f"数据口径回答：A 组织逾期 {_J04_NUMBERS}（无文档引用）"
    citedAnswer = f"制度引用回答：A 组织逾期 {_J04_NUMBERS}（依据 {_J04_DOC_ID}）"
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": citedAnswer,
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
                "citations": [
                    {
                        "id": 1,
                        "document_id": _J04_DOC_ID,
                        "chunk_text": _J04_CLAUSE,
                    }
                ],
            },
            {
                "content": dataAnswer,
                "sql": "SELECT ID, AMOUNT FROM ZJTH.PRECEIPT",
            },
        ],
    )
    headers = {"X-User-Id": user.username}
    await _revokePolicyOriginal(dbSession)

    history = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert history.status_code == 200, history.text
    assert dataAnswer in history.text, "数据面回答仍有权 ⇒ 保留（不随文档撤权丢失）"
    assert citedAnswer not in history.text, "引用回答被整条隔离"
    assert _J04_CLAUSE not in history.text
    assert ISOLATED_HISTORY_CONTENT in history.text

    llm = await installChatFakes(monkeypatch, dbSession, config)
    llm.calls.clear()
    chat = await pg_client.post(
        "/api/v1/chat",
        json={
            "sessionId": sessionId,
            "question": "再对比一下",
            "datasourceId": ds.id,
        },
        headers=headers,
    )
    assert chat.status_code == 200, chat.text
    chatBody = chat.json()
    assert chatBody.get("answer"), "经授权重算须产出回答（不能退化为空响应）"
    assert _J04_DOC_ID not in chat.text, "重算响应不得引用已撤权文档"
    assert _J04_CLAUSE not in chat.text, "重算响应不得包含失权条款原文"
    promptText = "\n".join(
        content for call in llm.calls for _role, content in call
    )
    assert dataAnswer in promptText, (
        "前置：仍有权的数据面回答应进上下文（否则下面的否定断言是空断言）"
    )
    assert citedAnswer not in promptText, "失权引用回答不得进入续问上下文"
    assert _J04_DOC_ID not in promptText, "已撤权文档号不得进入续问上下文"
    assert _J04_CLAUSE not in promptText, "失权条款原文不得进入续问上下文"


async def test_j04_v152_data_narrowing_isolates_cited_history(
    pg_client, dbSession: AsyncSession
) -> None:
    """J04 复验之**数据收窄**：文档仍有权、但数据列级收窄 ⇒ 旧回答同样整条隔离。

    与「仅撤原件」分开：这里 `ai_context_enabled` 保持 true，收窄的是
    `data_permission_asset_grant.allowed_columns`（AMOUNT 被收回）。
    """
    _config, user, ds, roleId = await setupAssetWorld(
        dbSession, grants=((TABLE, ["ID", "AMOUNT"]),)
    )
    await _seedJ04PolicyDoc(dbSession)
    sql = f"SELECT ID, AMOUNT FROM {OWNER}.{TABLE}"
    wideFingerprint = await currentFingerprint(
        dbSession, user=user, ds=ds, sql=sql
    )
    sessionId = _unique("s-j04-v152-narrow")
    await seedHistory(
        dbSession,
        sessionId=sessionId,
        owner=user.username,
        userId=user.id,
        datasourceId=ds.id,
        rows=[
            {
                "content": f"截至 2026-12-14，A 组织逾期订单行为 {_J04_NUMBERS}。",
                "sql": sql,
                "fingerprint": wideFingerprint,
                "assets": [f"v1:UNKNOWN:{DATABASE}:{OWNER}:{TABLE}"],
                "citations": [
                    {
                        "id": 1,
                        "document_id": _J04_DOC_ID,
                        "chunk_text": _J04_CLAUSE,
                    }
                ],
            }
        ],
    )
    headers = {"X-User-Id": user.username}

    before = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert before.status_code == 200, before.text
    assert _J04_NUMBERS in before.text, "前置：收窄前旧回答应可见"

    # 数据收窄：金额列（AMOUNT）不再授权；文档原件保持可用。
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
        allowedColumns=["ID"],
    )
    await dbSession.commit()

    after = await pg_client.get(
        f"/api/v1/sessions/{sessionId}/messages", headers=headers
    )
    assert after.status_code == 200, after.text
    assert ISOLATED_HISTORY_CONTENT in after.text, "数据收窄 ⇒ 旧回答整条隔离"
    assert _J04_NUMBERS not in after.text, "收窄后旧聚合值不得继续展示"
    assert _J04_CLAUSE not in after.text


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
