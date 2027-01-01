"""Q4 第四批缺陷修复集成验收（D05 · ONT-08 候选 objectType 预检早期拦截）。

真实 PostgreSQL + 完整 API 链路。复现 2027-01-01 实测链路：

- 缺陷：候选载荷 ``objectType="ENTITY"`` 通过接受 → 草稿 → 审批 → **发布 422**；
- 修复：与 manifest 同源枚举在**草稿建立 / 预检**即拦截（422 INVALID_PAYLOAD）。

不涉及 DB 写入的期望：失败请求不得建立草稿行。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.tests.integration._v152_int02_support import (
    _ADMIN,
    _client,
    _seedActiveRelease,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
def appFlags(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _classCreate(objectType: str, className: str = "Q4Ont08Order") -> dict[str, Any]:
    return {
        "kind": "CLASS",
        "operation": "CREATE",
        "payload": {"className": className, "objectType": objectType},
    }


async def test_invalid_object_type_rejected_at_draft_open_and_preflight(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    await _seedActiveRelease(dbSession)
    async with _client() as ac:
        rejected = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={"draftKey": "q4-d05-bad-object-type", "items": [_classCreate("ENTITY")]},
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["details"]["code"] == "INVALID_PAYLOAD"
        assert "objectType" in rejected.text
        assert (
            await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange))
            == 0
        ), "非法载荷不得建立草稿行"

        preflight = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            json={"items": [_classCreate("DIM")]},
        )
        assert preflight.status_code == 200, preflight.text
        body = preflight.json()
        assert body["ok"] is False
        assert any(
            issue["code"] == "INVALID_PAYLOAD" and "objectType" in issue["message"]
            for issue in body["issues"]
        ), body
        assert (
            await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange))
            == 0
        )


async def test_manifest_enum_object_type_is_accepted(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    await _seedActiveRelease(dbSession)
    async with _client() as ac:
        ok = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "q4-d05-good-object-type",
                "items": [_classCreate("Transaction", className="Q4Ont08GoodOrder")],
            },
        )
        assert ok.status_code == 201, ok.text
        assert ok.json()["items"][0]["kind"] == "CLASS"
