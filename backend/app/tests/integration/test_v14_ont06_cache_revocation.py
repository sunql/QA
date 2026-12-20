"""ONT-06 · T04 / T05 可独立执行部分：范围切换、缓存与撤权复验（真实 PG）。

已能证明的安全性质（保留为回归）：
- 缓存的**身份维度**：同过滤参数下 A 与 A+B 不同身份不互相复用结果；
- 缓存的**权限版本维度**：撤销 B 后策略版本递增 ⇒ 旧缓存条目不再命中，新查询
  按当前范围（仅 A）重算；
- 追问筛选切换（甲 → 清除筛选）不会复用旧筛选结果。

已复现的功能缺口（**如实登记，不标记通过**）：
- **C10 缺口**：待到货进程内同日结果缓存不绑定数据新鲜度戳 ⇒ 同日源库补收后
  同参查询仍返回旧值；
- **T05 缺口**：Copilot 会话历史直接返回旧 ``final_answer``，撤权后未按当前
  权限重算/拒绝（复制/导出能力不存在，不新建）。

⚠️ 缺口复现用例以「当前缺口行为」断言并写入证据；修复后需同步更新本文件与
归档（它们不是通过判据，是缺口登记）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.agent_orchestration_models import AgentOrchestrationRun
from app.domain.procurement_copilot_models import (
    ProcurementCopilotConversation,
    ProcurementCopilotTurn,
)
from app.services.pending_delivery_query import (
    _PENDING_RESULT_CACHE,
    clearPendingResultCache,
)
from app.services.policy_version_service import readVersion
from app.tests.integration._agent_runs_api_helpers import client as client
from app.tests.integration._v14_ont06_support import (
    IDENTITY_HEADERS,
    Ont06World,
    cleanupOnt06World,
    installFixedToday,
    installLocalAdapter,
    revokeOrgB,
    seedOnt06World,
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

SUMMARY_PATH = "/api/v1/procurement/pending-delivery/summary"
LINES_PATH = "/api/v1/procurement/pending-delivery/lines"
COPILOT_CONVERSATIONS_PATH = "/api/v1/procurement/copilot/conversations"


@pytest.fixture(autouse=True)
def _clearCaches():
    from app.services.data_permission_service import getDataPermissionService

    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()
    yield
    _PENDING_RESULT_CACHE.clear()
    getDataPermissionService().clearCache()


@pytest.fixture()
async def world(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    seeded = await seedOnt06World(dbSession)
    installFixedToday(monkeypatch)
    installLocalAdapter(monkeypatch, seeded)
    try:
        yield seeded
    finally:
        await cleanupOnt06World(dbSession)


def _headers(identity: str) -> dict[str, str]:
    return dict(IDENTITY_HEADERS[identity])


def _po01Rows(body: dict) -> list[dict]:
    rows = body.get("rows", body.get("topLines", []))
    return [
        row for row in rows
        if row["poNo"] == "PO01" and str(row["poLine"]) == "10"
    ]


def _overdue(rows: list[dict]) -> list[dict]:
    return [
        row for row in rows
        if row.get("overdueDays") is not None and float(row["overdueDays"]) > 0
    ]


# ---------------------------------------------------------------------------
# T04：筛选切换 / 身份缓存隔离 / 撤权后权限版本失效
# ---------------------------------------------------------------------------


async def test_t04_filter_switch_identity_cache_and_policy_revoke(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    # 注意：summary 走 pendingDeliveryHandler（带同日结果缓存），lines 不走缓存。
    # 1) 追问甲：集中到 1 行 30 件（供应商过滤生效）
    filtered = await client.get(
        SUMMARY_PATH,
        headers=_headers("A"),
        params={"supplierKeys": "甲"},
    )
    assert filtered.status_code == 200, filtered.text
    overdueFiltered = _overdue(filtered.json()["topLines"])
    assert len(overdueFiltered) == 1 and float(overdueFiltered[0]["openQty"]) == 30

    # 2) 明确清除供应商筛选：结果不得复用旧筛选（D6 等行回来）
    cleared = await client.get(
        SUMMARY_PATH,
        headers=_headers("A"),
        params={},
    )
    assert cleared.status_code == 200, cleared.text
    overdueCleared = _overdue(cleared.json()["topLines"])
    assert len(overdueCleared) > len(overdueFiltered)
    assert len(_po01Rows(cleared.json())) == 1

    # 3) 切至 A+B（同参）：身份不同 ⇒ 不得复用 A 的缓存结果（PO01-10 两行可见）
    ab = await client.get(
        SUMMARY_PATH,
        headers=_headers("A+B"),
        params={},
    )
    assert ab.status_code == 200, ab.text
    assert len(_po01Rows(ab.json())) == 2, _po01Rows(ab.json())

    versionBefore = await readVersion(dbSession, datasourceId=world.datasourceId)

    # 4) 撤销 B（资产行谓词收窄到 A + 策略版本递增）→ 同参再问 A+B
    versionAfter = await revokeOrgB(dbSession, world)
    assert versionAfter > versionBefore

    afterRevoke = await client.get(
        SUMMARY_PATH,
        headers=_headers("A+B"),
        params={},
    )
    assert afterRevoke.status_code == 200, afterRevoke.text
    # 新范围（仅 A）：PO01-10 只剩一行且未交 = 30（不再出现 B 组织行/碰撞值 10）
    po01After = _po01Rows(afterRevoke.json())
    assert len(po01After) == 1, po01After
    assert float(po01After[0]["openQty"]) == 30

    writeEvidenceJson(
        "scope-switch-cache.json",
        {
            "filteredA_overdue": overdueFiltered,
            "clearedA_overdue_count": len(overdueCleared),
            "A_B_po01_rows_before_revoke": len(_po01Rows(ab.json())),
            "policyVersionBefore": versionBefore,
            "policyVersionAfter": versionAfter,
            "A_B_po01_rows_after_revoke": po01After,
            "cacheEntries": len(_PENDING_RESULT_CACHE),
        },
    )


# ---------------------------------------------------------------------------
# T04 / C10：同日补收的缓存陈旧缺口（复现登记）
# ---------------------------------------------------------------------------


async def test_t04_same_day_receipt_change_is_not_seen_by_cache_gap(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    params = {"supplierKeys": "甲"}

    first = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert first.status_code == 200, first.text
    firstPo01 = _po01Rows(first.json())
    assert len(firstPo01) == 1
    assert float(firstPo01[0]["openQty"]) == 30

    # 「另起副本让 D1 同日补收 30」：向真实 PG 源库补一条 +30 收货（净收货 100）
    await dbSession.execute(
        text(
            "INSERT INTO thbi.dwd_goods_receipt_dtl "
            "(po_no, po_line_no, item_code, rcv_qty_stu, rcv_date, org_code, "
            "source_system, is_reversal) VALUES "
            "('PO01', '10', 'MAT-D1', 30, DATE '2026-12-13', 'A', 'ERP', false)"
        )
    )
    await dbSession.commit()

    # 未清缓存 ⇒ 同参同日命中旧值（缺口：缓存不含数据新鲜度戳）
    cached = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert cached.status_code == 200, cached.text
    cachedPo01 = _po01Rows(cached.json())
    assert len(cachedPo01) == 1
    assert float(cachedPo01[0]["openQty"]) == 30, "缺口复现：应已变为 0 却仍为 30"

    # 清缓存后重新查询 ⇒ 源数据变化可见（D1 交齐 100 ⇒ 不再欠交）
    clearPendingResultCache()
    fresh = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert fresh.status_code == 200, fresh.text
    freshPo01 = _po01Rows(fresh.json())
    assert freshPo01 == [], freshPo01

    # 复原夹具：删除补收行；清缓存后回到补收前（D1 未交 30）
    await dbSession.execute(
        text(
            "DELETE FROM thbi.dwd_goods_receipt_dtl "
            "WHERE po_no = 'PO01' AND po_line_no = '10' AND org_code = 'A' "
            "AND rcv_date = DATE '2026-12-13' AND rcv_qty_stu = 30"
        )
    )
    await dbSession.commit()
    clearPendingResultCache()
    restored = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert restored.status_code == 200, restored.text
    restoredPo01 = _po01Rows(restored.json())
    assert len(restoredPo01) == 1
    assert float(restoredPo01[0]["openQty"]) == 30

    writeEvidenceJson(
        "cache-staleness.json",
        {
            "gap": "PENDING_CACHE_NO_DATA_STAMP",
            "note": "同日补收 30 后同参查询命中旧缓存（30），清缓存后 D1 交齐（0）；"
                    "复原夹具并清缓存后回到 30。",
            "beforeTopUpPo01OpenQty": float(firstPo01[0]["openQty"]),
            "afterTopUpCachedPo01OpenQty": float(cachedPo01[0]["openQty"]),
            "afterTopUpFreshPo01Rows": freshPo01,
            "afterRestorePo01OpenQty": float(restoredPo01[0]["openQty"]),
        },
    )


# ---------------------------------------------------------------------------
# T05：撤权后新查询按新范围重算（PASS）；历史会话旧答案未重算（缺口登记）
# ---------------------------------------------------------------------------


async def _seedCopilotHistory(
    session: AsyncSession, *, userId: str, answer: str
) -> tuple[str, str]:
    runId = f"ont06-run-{uuid4().hex[:8]}"
    conversationId = uuid4()
    now = datetime.now(UTC)
    session.add(
        AgentOrchestrationRun(
            run_id=runId,
            profile_revision=1,
            instructions_snapshot="",
            tool_bindings_snapshot=[],
            max_observation_chars=50000,
            max_iterations=20,
            max_tool_calls=30,
            max_cost_usd=5,
            timeout_seconds=900,
            agent_code="PROCUREMENT_READONLY_TEST",
            model_config_id=1,
            question="截至今天，哪些订单已过承诺交期仍未交齐？",
            created_by=userId,
            status="SUCCEEDED",
            final_answer=answer,
            created_time=now,
            queued_at=now,
        )
    )
    session.add(
        ProcurementCopilotConversation(
            conversation_id=conversationId,
            created_by=userId,
            agent_code="PROCUREMENT_READONLY_TEST",
            model_config_id=1,
        )
    )
    await session.flush()
    session.add(
        ProcurementCopilotTurn(
            conversation_id=conversationId,
            seq=1,
            question="截至今天，哪些订单已过承诺交期仍未交齐？",
            run_id=runId,
            created_time=now,
        )
    )
    await session.commit()
    return str(conversationId), runId


async def test_t05_revoke_b_recomputes_new_query_but_history_leaks_gap(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    answerWithB = (
        "A+B 范围：共 3 行 140 件；其中组织 B / PO01-10 逾期未交 80 件。"
    )
    conversationId, runId = await _seedCopilotHistory(
        dbSession, userId=world.users["A+B"].username, answer=answerWithB
    )

    await revokeOrgB(dbSession, world)

    # 1) 新查询按当前范围重算（仅 A；不含 B 的 80/140）
    newQuery = await client.get(
        LINES_PATH, headers=_headers("A+B"), params={"limit": 50}
    )
    assert newQuery.status_code == 200, newQuery.text
    newBody = newQuery.json()
    po01 = _po01Rows(newBody)
    assert len(po01) == 1 and float(po01[0]["openQty"]) == 30
    assert newBody["total"] == 5, "撤销 B 后仅 A 组织 5 条未交行（D5 不可见）"
    assert all(float(row["openQty"]) != 80 for row in newBody["rows"])
    assert "140" not in newQuery.text

    # 2) 缺口复现：会话历史仍直接返回旧 final_answer（含 B 信息 / 旧 140）
    detail = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}",
        headers=_headers("A+B"),
    )
    assert detail.status_code == 200, detail.text
    detailBody = detail.json()
    oldAnswer = detailBody["turns"][0]["answer"]
    assert "80" in oldAnswer and "140" in oldAnswer and "B" in oldAnswer

    runDetail = await client.get(
        f"/api/v1/agent-runs/{runId}", headers=_headers("A+B")
    )
    assert runDetail.status_code == 200, runDetail.text
    assert "140" in (runDetail.json()["finalAnswer"] or "")

    # 3) 复制 / 导出能力当前不可达（不新建）
    copyResp = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}/copy",
        headers=_headers("A+B"),
    )
    exportResp = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}/export",
        headers=_headers("A+B"),
    )
    assert copyResp.status_code in (404, 405)
    assert exportResp.status_code in (404, 405)

    writeEvidenceJson(
        "revocation-gap.json",
        {
            "newQueryAfterRevoke": {
                "po01Rows": po01,
                "containsBValues": False,
            },
            "historyAfterRevoke": {
                "conversationId": conversationId,
                "runId": runId,
                "answerStillContainsB": True,
                "answer": oldAnswer,
            },
            "copyStatus": copyResp.status_code,
            "exportStatus": exportResp.status_code,
        },
    )
