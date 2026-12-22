"""V1.5 · INT-07 —— Wiki 写工具的**审计**与**操作归属**。

## 为什么要有这个文件

INT-07 要求：「**核查 Wiki 写工具审计和操作归属，不向外部开放写入**」。

核查结论（源码 + 实测）：

| 写面 | 操作归属 | 审计 | 本文件用例 |
|---|---|---|---|
| `POST /api/v1/wiki/pages`（REST 创建） | ✅ `wiki_page.created_by_user_id` | ❌ **无** `audit_log` CREATE 行 | `test_wiki_create_records_owner_but_no_audit_row` |
| `PATCH /api/v1/wiki/pages/{id}`（REST 更新，**不带** dimension） | ❌ **无任何操作人** | ❌ **无** `audit_log` UPDATE 行 | `test_wiki_update_without_dimension_records_no_operator` |
| `PATCH /api/v1/wiki/pages/{id}`（REST 更新，**带** dimension 且页面有分类建议） | ✅ `learning_feedback.feedback_user_id` | —（学习闭环，非审计表） | `test_wiki_update_with_dimension_records_operator` |
| `DELETE /api/v1/wiki/pages/{id}`（REST 删除） | ✅ `audit_log.actor` | ✅ `audit_log` DELETE 行 | `test_wiki_delete_writes_audit_row_with_actor` |
| 任意已认证用户（非 admin）写/删 | — | — | `test_any_authenticated_user_can_write_wiki_page` |

## 纪律

- **不改生产代码**：缺口按现状**如实固化**并登记为**待决项**（交总控/签署人裁决），
  **不擅自补审计行、也不擅自加角色门**（加角色门会改变写面授权范围，属业务裁决）。
- **不向外部开放写入**：外部面（`/api/v1/open/*` 与 MCP over HTTP）的只读与
  写工具拒绝由 `test_v15_int_07_int05_rejection.py` 覆盖（同一批交付）。
- 真实 PostgreSQL + 完整 API 链路；断言一律走 **raw SQL**（绕开 identity map）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.wiki_models import WikiPage
from app.tests.integration.test_table_acl_end_to_end import _mkUser

pytestmark = pytest.mark.asyncio

_BASE = "/api/v1/wiki/pages"


@pytest.fixture(autouse=True)
def _disableWikiVectorSync(monkeypatch: pytest.MonkeyPatch):
    """关掉 Wiki 向量同步（``WIKI_VECTOR_SYNC_ENABLED=false``）。

    本包核查的是**审计与操作归属**，与向量无关；本地 Milvus 是**死端口**
    （``127.0.0.1:19531``）⇒ 每次写正文/标题都会等一次 gRPC 连接超时
    （单次 ~30s），把用例拖慢并把日志淹没。用**既有生产开关**关掉，
    不是 mock 任何被测逻辑。
    """
    monkeypatch.setenv("WIKI_VECTOR_SYNC_ENABLED", "false")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def _mkWriter(dbSession: AsyncSession):
    """造一个**已启用**的真实用户（⇒ stub 头命中 DB ⇒ ``dbUserId`` 有值）。"""
    user, role, _org = await _mkUser(dbSession, roleCode=None)
    assert role is None
    return user


async def _createPage(
    client: AsyncClient, *, pageId: str, headers: dict[str, str], title: str = "供应商准入规则"
) -> str:
    resp = await client.post(
        _BASE,
        json={"pageId": pageId, "title": title, "content": "注册资本 >= 1000 万"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["pageId"]


async def _pagePk(dbSession: AsyncSession, pageId: str) -> int:
    """条目的整型主键（``audit_log.entity_id`` 记的是它，不是 ``page_id``）。"""
    return int(
        (
            await dbSession.execute(
                text("SELECT id FROM wiki_page WHERE page_id = :pid"),
                {"pid": pageId},
            )
        ).scalar_one()
    )


async def _auditRows(dbSession: AsyncSession, entityId: int) -> list[dict]:
    """该条目的 ``audit_log`` 行（raw SQL，绕开 identity map）。

    ``audit_log.entity_id`` 存的是 ``wiki_page.id``（整型主键），条目删除后
    该行仍在 ⇒ 用删除前取到的主键来查。
    """
    rows = (
        await dbSession.execute(
            text(
                "SELECT entity_type, entity_id, action, actor FROM audit_log "
                "WHERE entity_type = 'wiki_page' AND entity_id = :eid "
                "ORDER BY id"
            ),
            {"eid": entityId},
        )
    ).mappings().all()
    return [dict(row) for row in rows]


async def _feedbackRows(dbSession: AsyncSession, pageId: str) -> list[dict]:
    """该条目的 ``learning_feedback`` 行（raw SQL）。"""
    rows = (
        await dbSession.execute(
            text(
                "SELECT mechanism, entity_type, entity_id, user_action, feedback_user_id "
                "FROM learning_feedback WHERE entity_id = :pid ORDER BY id"
            ),
            {"pid": pageId},
        )
    ).mappings().all()
    return [dict(row) for row in rows]


async def _ownerOf(dbSession: AsyncSession, pageId: str) -> int | None:
    return (
        await dbSession.execute(
            text("SELECT created_by_user_id FROM wiki_page WHERE page_id = :pid"),
            {"pid": pageId},
        )
    ).scalar_one()


async def _setAutoClassification(
    dbSession: AsyncSession, pageId: str, primary: str = "RULE"
) -> None:
    """给条目补一条系统分类建议（``decideClassificationAction`` 需要它才记反馈）。

    用 **ORM 实例**改而不是批量 UPDATE：批量 UPDATE 不刷新 identity map
    （请求侧读到的仍是旧值 ⇒ 反馈不落），而 ``expire_all()`` 会把本会话里其它
    已加载对象（如 ``user``）一起过期 ⇒ 之后访问 ``user.id`` 触发同步懒加载 ⇒
    ``MissingGreenlet``。
    """
    page = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == pageId)
        )
    ).scalar_one()
    page.auto_classification = {
        "primary": primary,
        "confidence": 0.9,
        "alternatives": [],
    }
    await dbSession.commit()


# ---------------------------------------------------------------------------
# 创建：owner 有记录，但**无**审计行（缺口固化 ⇒ 待决）
# ---------------------------------------------------------------------------


async def test_wiki_create_records_owner_but_no_audit_row(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """REST 创建 Wiki 条目 ⇒ owner 落 ``created_by_user_id``，但**不写** ``audit_log``。

    ⚠️ **待决**：`audit_log` 只有 DELETE 行（见
    `Harness/changes/2026-12-20-v14-p110/baseline.md` 的「Wiki 写工具审计缺口」
    登记）。本用例把该缺口**如实钉住**，**不是**批准。
    """
    user = await _mkWriter(dbSession)
    headers = {"X-User-Id": user.username}
    pageId = "INT07-WIKI-CREATE"

    await _createPage(client, pageId=pageId, headers=headers)

    assert await _ownerOf(dbSession, pageId) == user.id, (
        "创建人必须落 wiki_page.created_by_user_id（操作归属的现有载体）"
    )
    assert await _auditRows(dbSession, await _pagePk(dbSession, pageId)) == [], (
        "现状：REST 创建 Wiki 条目**不写** audit_log 行（待决缺口）"
    )


# ---------------------------------------------------------------------------
# 更新（不带 dimension）：**无操作人**、**无审计**（缺口固化 ⇒ 待决）
# ---------------------------------------------------------------------------


async def test_wiki_update_without_dimension_records_no_operator(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """REST 更新 Wiki 条目（只改标题）⇒ **既不记学习反馈，也不写审计行**。

    ⇒ 这次写操作**没有留下任何操作人痕迹**（缺口固化 ⇒ 待决）。
    """
    user = await _mkWriter(dbSession)
    headers = {"X-User-Id": user.username}
    pageId = "INT07-WIKI-UPDATE-PLAIN"
    await _createPage(client, pageId=pageId, headers=headers)

    resp = await client.patch(
        f"{_BASE}/{pageId}",
        json={"title": "供应商准入规则（修订）"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["title"] == "供应商准入规则（修订）"

    assert await _feedbackRows(dbSession, pageId) == [], (
        "现状：不带 dimension 的更新不记 learning_feedback ⇒ 无操作人"
    )
    assert await _auditRows(dbSession, await _pagePk(dbSession, pageId)) == [], (
        "现状：REST 更新 Wiki 条目**不写** audit_log 行（待决缺口）"
    )


# ---------------------------------------------------------------------------
# 更新（带 dimension）：操作人记在学习闭环里（已实现面）
# ---------------------------------------------------------------------------


async def test_wiki_update_with_dimension_records_operator(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """REST 更新 Wiki 条目**带** dimension（且页面有系统分类建议）
    ⇒ ``learning_feedback.feedback_user_id`` 记录操作人。

    这是 Wiki 写面**当前唯一**能追到操作人的更新路径（且它只在「有分类建议」
    时才写 ⇒ 覆盖面有限，见归档待决项）。
    """
    user = await _mkWriter(dbSession)
    headers = {"X-User-Id": user.username}
    pageId = "INT07-WIKI-UPDATE-DIM"
    await _createPage(client, pageId=pageId, headers=headers)
    await _setAutoClassification(dbSession, pageId, primary="RULE")

    resp = await client.patch(
        f"{_BASE}/{pageId}",
        json={"dimension": "PROCESS"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text

    rows = await _feedbackRows(dbSession, pageId)
    assert rows, "带 dimension 的更新应记一条 learning_feedback"
    assert rows[-1]["feedback_user_id"] == user.id, (
        f"learning_feedback 必须记录操作人：{rows}"
    )
    assert rows[-1]["entity_id"] == pageId


# ---------------------------------------------------------------------------
# 删除：写审计行 + actor（已实现面）
# ---------------------------------------------------------------------------


async def test_wiki_delete_writes_audit_row_with_actor(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """REST 删除 Wiki 条目 ⇒ ``audit_log`` DELETE 行 + ``actor`` = 调用人。

    与创建/更新形成对照：删除有审计，创建与更新没有。
    """
    user = await _mkWriter(dbSession)
    headers = {"X-User-Id": user.username}
    pageId = "INT07-WIKI-DELETE"
    await _createPage(client, pageId=pageId, headers=headers)
    entityId = await _pagePk(dbSession, pageId)

    resp = await client.delete(f"{_BASE}/{pageId}", headers=headers)
    assert resp.status_code == 204, resp.text

    rows = await _auditRows(dbSession, entityId)
    assert len(rows) == 1, f"删除应写恰好一条 audit_log 行：{rows}"
    assert rows[0]["action"] == "DELETE"
    assert rows[0]["actor"], "audit_log.actor 不得为空"


# ---------------------------------------------------------------------------
# 写面**无角色门**（现状固化 ⇒ 待决）
# ---------------------------------------------------------------------------


async def test_any_authenticated_user_can_write_wiki_page(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """**任意已认证用户**（无 admin 角色）都能创建/更新/删除 Wiki 条目。

    ⚠️ **待决**：这是 `app/api/v1/wiki.py` 模块 docstring 显式声明的
    「**刻意的阶段性简化，不是遗漏** —— 接 JWT/IdP 前必须补」。本用例把现状
    **如实钉住**；**不得**据此宣称「Wiki 写面权限已验收」。
    """
    writer = await _mkWriter(dbSession)
    other = await _mkWriter(dbSession)
    writerHeaders = {"X-User-Id": writer.username}
    otherHeaders = {"X-User-Id": other.username}
    pageId = "INT07-WIKI-NO-ROLE-GATE"

    await _createPage(client, pageId=pageId, headers=writerHeaders)
    entityId = await _pagePk(dbSession, pageId)

    # 另一个**非 admin** 用户可以改它
    updated = await client.patch(
        f"{_BASE}/{pageId}",
        json={"title": "被他人改写"},
        headers=otherHeaders,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "被他人改写"

    # 也能删它
    deleted = await client.delete(f"{_BASE}/{pageId}", headers=otherHeaders)
    assert deleted.status_code == 204, deleted.text

    rows = await _auditRows(dbSession, entityId)
    assert rows and rows[-1]["actor"] == other.username, (
        f"删除审计必须记录真正的操作人：{rows}"
    )
