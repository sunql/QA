"""C02 · V1.4 Wiki 导入生命周期复核（C02.02）。

任务书四场景：重复导入 / 同键不同指纹 / 删除重建 / 分类失败重试
⇒ 核对 page_id 生成、成功/失败/跳过计数与维度覆盖。

既有覆盖（不重复实现）：重复跳过 / 冲突失败 / 重试链已在
``test_wiki_dedup_api`` / ``test_wiki_import_retry_api`` 钉住；
本文件补三块缺口：
1. 删除重建（删除后同内容重导入 ⇒ 同 page_id 新行）；
2. 整批全跳过的重跑任务必须落 SUCCEEDED（不是 FAILED）；
3. 向量同步「启用时恰好一次 / 关闭时零次」——实证修复静默双重同步。
"""

from __future__ import annotations

from typing import Any, Iterator
from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.wiki_models import WikiPage
from app.services.wiki_vector_service import WikiVectorService

pytestmark = pytest.mark.asyncio

_BASE = "/api/v1/wiki/import"
_PAGES = "/api/v1/wiki/pages"
_ADMIN = {"X-User-Id": "v14c02-wiki-admin", "X-User-Roles": "admin"}


@pytest.fixture(autouse=True)
def fakeMinio() -> Iterator[MagicMock]:
    fake = MagicMock()
    fake.bucket_exists.return_value = True
    with patch("app.infrastructure.object_storage._getClient", return_value=fake):
        yield fake


async def _importDraft(
    client: AsyncClient, drafts: list[dict[str, Any]]
) -> dict[str, Any]:
    resp = await client.post(
        f"{_BASE}/execute",
        json={"drafts": drafts, "autoClassify": False},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_delete_then_reimport_rebuilds_same_page_id(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """删除重建：同 (sourceRef, title, content) 重导入 ⇒ 同 page_id、全新行。

    page_id 是内容派生键（无 tombstone）⇒ 删除后重建不留冲突窗口；
    业务键复原、代理主键是新的（新行新 id）。
    """
    draft = [{"title": "供应商准入规则", "content": "注册资本 >= 1000 万。"}]
    first = await _importDraft(client, draft)
    assert first["successPages"] == 1
    pageId = first["pageIds"][0]

    resp = await client.delete(f"{_PAGES}/{pageId}", headers=_ADMIN)
    assert resp.status_code == 204, resp.text
    remaining = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == pageId)
        )
    ).scalars().all()
    assert remaining == [], "删除后原行应不存在"

    second = await _importDraft(client, draft)
    assert second["status"] == "SUCCEEDED"
    assert second["successPages"] == 1, "重建是新导入不是跳过"
    assert second["skippedPages"] == 0
    assert second["pageIds"] == [pageId], "page_id 由内容派生 ⇒ 删除重建同键"

    rebuilt = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == pageId)
        )
    ).scalars().one()
    assert rebuilt.imported_via_task_id == second["id"], "重建行挂在新任务上"


async def test_rerun_all_skipped_batch_status_succeeded(
    client: AsyncClient,
) -> None:
    """整批全是重跑（全部跳过）⇒ 任务 SUCCEEDED，不是 FAILED / PARTIAL。

    pinned 语义（P1）：skipped 计入「有产出」——旧分类学把重跑记成失败
    是假失败。反向举证：失败计数恒 0。
    """
    draft = [{"title": "分级规则", "content": "按年度采购额分 A/B/C 级。"}]
    first = await _importDraft(client, draft)
    assert first["status"] == "SUCCEEDED" and first["successPages"] == 1

    rerun = await _importDraft(client, draft)
    assert rerun["status"] == "SUCCEEDED", "全跳过批次不得落成 FAILED"
    assert rerun["failedPages"] == 0
    assert rerun["skippedPages"] == 1
    assert rerun["successPages"] == 0


async def test_same_page_id_different_fingerprint_never_overwrites(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """同键不同指纹：显式 page_id 撞号且内容不同 ⇒ 显式失败，原行零改动。

    不误覆盖三证：content_hash 不变、正文不变、维度不被新导入带走。
    """
    created = await client.post(
        _PAGES,
        json={
            "pageId": "C02-FP-001",
            "title": "原条目",
            "content": "原始正文 v1",
            "dimension": "RULE",
        },
    )
    assert created.status_code == 201, created.text
    before = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == "C02-FP-001")
        )
    ).scalars().one()

    conflict = await _importDraft(
        client,
        [{"pageId": "C02-FP-001", "title": "撞号条目", "content": "不同正文 v2"}],
    )
    assert conflict["failedPages"] == 1, "同键不同指纹必须显式失败"
    assert conflict["successPages"] == 0

    after = (
        await dbSession.execute(
            select(WikiPage).where(WikiPage.page_id == "C02-FP-001")
        )
    ).scalars().one()
    assert after.id == before.id
    assert after.content_hash == before.content_hash, "指纹不得被覆盖"
    assert after.content == "原始正文 v1", "正文不得被覆盖"
    assert after.dimension == "RULE", "维度不得被失败导入改写"
    assert after.title == "原条目", "标题不得被覆盖"


async def test_vector_sync_runs_exactly_once_when_enabled(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """向量同步调用次数契约：启用 ⇒ 每次导入恰好 1 次；关闭 ⇒ 0 次。

    实证缺陷（2026-12-19 复核）：``wiki_import_service.execute`` 收尾段
    在 ``wikiVectorSyncEnabled`` 分支内调一次之后，又无条件再调一次
    ⇒ 开关打开时双倍向量写（Milvus flush 配额 0.1qps 下是真实压力），
    开关关闭时仍写一次（开关失效）。本用例先红（2 次 / 1 次），
    修复后绿（1 次 / 0 次）。
    """
    from app.config import getSettings

    settings = getSettings()
    calls: list[list[str]] = []

    async def _recorder(_self: Any, _session: Any, pageIds: list[str]) -> None:
        calls.append(list(pageIds))

    monkeypatch.setattr(WikiVectorService, "syncPagesBestEffort", _recorder)
    monkeypatch.setattr(settings, "wikiVectorSyncEnabled", True)

    first = await _importDraft(
        client, [{"title": "向量同步一次", "content": "内容 A"}]
    )
    assert first["status"] == "SUCCEEDED"
    assert len(calls) == 1, (
        f"启用向量同步 ⇒ 恰好 1 次批量同步，实得 {len(calls)} 次（{calls}）"
    )
    assert calls[0] == first["pageIds"]

    calls.clear()
    monkeypatch.setattr(settings, "wikiVectorSyncEnabled", False)
    second = await _importDraft(
        client, [{"title": "向量关闭不写", "content": "内容 B"}]
    )
    assert second["status"] == "SUCCEEDED"
    assert calls == [], "关闭向量同步 ⇒ 不得有任何向量写入"
