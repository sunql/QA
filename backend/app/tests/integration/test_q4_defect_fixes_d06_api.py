"""Q4 第四批缺陷修复集成验收（D06 · L1.06 撤组织 B 后旧运行快照不得泄露 140）。

复现（2027-01-01 第 20 / 22 行）：
- A+B 用户创建一次运行（结果 3 行 140 件，含 ``B:PO01:10``）；
- 撤销其组织 B 成员关系后：新查询/旧会话查询收窄为 2 行 60，但
  ``GET /api/v1/ai-applications/{appKey}/runs/{runId}`` 仍 200 返回旧 140。

修复口径（fail-closed）：读取历史运行快照（详情 / 恢复）前按**现行授权组织**
校验快照所含组织；快照含范围外组织 ⇒ 403 ``RUN_SNAPSHOT_OUT_OF_SCOPE``（不返回
任何旧数据；不猜测、不悄悄漏掉旧行）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.models.rbac import Organization, User, UserOrganization
from app.services.ai_application_runtime import clearApplicationResultCache
from app.services.business_rule.rule_registry import business_rule_registry
from app.services.unified_semantic_query import clearUnifiedQueryCache
from app.tests import _pg_support
from app.tests.integration._v14_p108_support import (
    BASE,
    PROC_AB_HEADERS,
    PROC_APP,
    seedIdentityWorld,
    setupProcurementApp,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_AI_APPLICATIONS", "true")
    monkeypatch.setenv("ENABLE_AI_APP_DESIGNER", "true")
    getSettings.cache_clear()
    clearApplicationResultCache()
    clearUnifiedQueryCache()
    business_rule_registry.invalidate(None)
    async for ac in _pg_support.pgApiClient():
        yield ac
    clearApplicationResultCache()
    clearUnifiedQueryCache()
    business_rule_registry.invalidate(None)
    getSettings.cache_clear()


async def test_revoked_org_blocks_stale_run_snapshot(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    world = await seedIdentityWorld(dbSession)
    await setupProcurementApp(client, world)

    queried = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_AB_HEADERS,
        json={
            "question": "A 与 B 组织当前逾期未交有多少",
            "filters": {"organizationCodes": ["A", "B"]},
        },
    )
    assert queried.status_code == 200, queried.text
    body = queried.json()
    runId = body["runId"]
    assert body["result"]["overdueQty"] == 140
    assert "B:PO01:10" in {
        item["rowKey"] for item in (body["result"].get("rows") or [])
    }

    # 前置对照：撤权前详情可读
    before = await client.get(f"{BASE}/{PROC_APP}/runs/{runId}", headers=PROC_AB_HEADERS)
    assert before.status_code == 200, before.text

    # 撤销组织 B（成员关系删 B；真实 DB 行）
    userId = await dbSession.scalar(select(User.id).where(User.username == "p108-proc-ab"))
    orgBId = await dbSession.scalar(select(Organization.id).where(Organization.code == "B"))
    assert userId is not None and orgBId is not None
    deleted = await dbSession.execute(
        delete(UserOrganization).where(
            UserOrganization.user_id == userId,
            UserOrganization.organization_id == orgBId,
        )
    )
    assert deleted.rowcount == 1
    await dbSession.commit()

    # 旧运行详情：拒绝（不得回带旧 140 / B 行）
    after = await client.get(f"{BASE}/{PROC_APP}/runs/{runId}", headers=PROC_AB_HEADERS)
    assert after.status_code == 403, after.text
    assert after.json()["details"]["code"] == "RUN_SNAPSHOT_OUT_OF_SCOPE"
    assert "B:PO01:10" not in after.text
    assert "140" not in after.text

    # 旧运行恢复：同样拒绝（同一份存储快照）
    resumed = await client.post(
        f"{BASE}/{PROC_APP}/runs/{runId}/resume", headers=PROC_AB_HEADERS
    )
    assert resumed.status_code == 403, resumed.text
    assert "B:PO01:10" not in resumed.text

    # 新查询仍按现行授权收窄为 A 2 行 60（确认拒绝不是全体失效）
    fresh = await client.post(
        f"{BASE}/{PROC_APP}/query",
        headers=PROC_AB_HEADERS,
        json={"question": "A 组织当前逾期未交有多少", "filters": {}},
    )
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["result"]["overdueQty"] == 60

