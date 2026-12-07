"""批 5c T5：看板端点（admin-only / 参数校验 / 形状 / 缓存）。"""
from __future__ import annotations

import pytest

from app.services.ops_dashboard_service import clearOpsDashboardCache

pytestmark = pytest.mark.integration
ADMIN = {"X-User-Id": "ops-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "ops-viewer", "X-User-Roles": "viewer"}


@pytest.fixture(autouse=True)
def _clearOpsDashboardCache() -> None:
    """30s 缓存跨用例共享 ⇒ 每个用例前后清零，避免读到别的用例的旧快照。"""
    clearOpsDashboardCache()
    yield
    clearOpsDashboardCache()


async def test_summary_requires_admin(client):
    resp = await client.get("/api/v1/ops-dashboard/summary", headers=VIEWER)
    assert resp.status_code == 403


async def test_summary_returns_expected_shape(client):
    resp = await client.get("/api/v1/ops-dashboard/summary?windowHours=24", headers=ADMIN)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    for key in ("generatedAt", "window", "severity", "queue", "timing",
                "failures", "review", "evidence", "recall", "dataNotes"):
        assert key in body, key
    assert body["window"]["hours"] == 24
    assert body["timing"]["queueWait"]["sampleCount"] >= 0
    assert body["recall"] is None or "metrics" in body["recall"]


async def test_summary_rejects_bad_window(client):
    resp = await client.get("/api/v1/ops-dashboard/summary?windowHours=0", headers=ADMIN)
    assert resp.status_code == 422
