"""ONT-06 · T04 / T05 可独立执行部分：范围切换、缓存与撤权复验（真实 PG）。

修复线更新（原缺口复现用例改为真值断言 + 回归）：
- **C10 已修**：缓存键绑定源数据新鲜度戳 ⇒ 同日补收后同参查询（不清缓存）
  立即看到变化；跨身份/权限版本仍不共享；
- **C07 已修**：Copilot 会话历史与 Agent 运行详情返回前按**当前**权限重验
  （复用 ``HistoryVisibility`` 口径）⇒ 撤权收窄后旧回答被隔离（403 仅当
  该数据源完全失权）；既有正常运行（无依赖/未撤权）不受影响。

已能证明的安全性质（保留为回归）：
- 缓存的**身份维度**：同过滤参数下 A 与 A+B 不同身份不互相复用结果；
- 缓存的**权限版本维度**：撤销 B 后策略版本递增 ⇒ 旧缓存条目不再命中，新查询
  按当前范围（仅 A）重算；
- 追问筛选切换（甲 → 清除筛选）不会复用旧筛选结果。
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.agent_orchestration_models import (
    AgentOrchestrationRun,
    AgentOrchestrationStep,
)
from app.domain.models import DataPermissionAssetGrant, DataSource
from app.domain.procurement_copilot_models import (
    ProcurementCopilotConversation,
    ProcurementCopilotTurn,
)
from app.services.history_visibility import ISOLATED_HISTORY_CONTENT
from app.services.pending_delivery_query import _PENDING_RESULT_CACHE
from app.services.policy_version_service import readVersion
from app.tests.integration._agent_runs_api_helpers import client as client
from app.tests.integration._v14_ont06_support import (
    FIXED_TODAY,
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


async def test_t04_same_day_receipt_change_is_seen_without_clearing_cache(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    """C10 修复后：同日补收 30 ⇒ 同参查询即见变化（缓存键绑定数据新鲜度戳）。"""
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

    # **不清缓存**：新鲜度戳变化 ⇒ 同参同日不再命中旧值；D1 交齐 100 ⇒ 不再欠交
    fresh = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert fresh.status_code == 200, fresh.text
    freshPo01 = _po01Rows(fresh.json())
    assert freshPo01 == [], freshPo01

    # 复原夹具：删除补收行；不清缓存也回到补收前（D1 未交 30）
    await dbSession.execute(
        text(
            "DELETE FROM thbi.dwd_goods_receipt_dtl "
            "WHERE po_no = 'PO01' AND po_line_no = '10' AND org_code = 'A' "
            "AND rcv_date = DATE '2026-12-13' AND rcv_qty_stu = 30"
        )
    )
    await dbSession.commit()
    restored = await client.get(SUMMARY_PATH, headers=_headers("A"), params=params)
    assert restored.status_code == 200, restored.text
    restoredPo01 = _po01Rows(restored.json())
    assert len(restoredPo01) == 1
    assert float(restoredPo01[0]["openQty"]) == 30

    writeEvidenceJson(
        "cache-staleness.json",
        {
            "gap": "PENDING_CACHE_NO_DATA_STAMP",
            "status": "FIXED",
            "note": "缓存键绑定源数据新鲜度戳；同日补收 30 后同参查询（不清缓存）"
                    "即见 D1 交齐（0）；复原夹具后回到 30。",
            "beforeTopUpPo01OpenQty": float(firstPo01[0]["openQty"]),
            "afterTopUpPo01RowsWithoutClearCache": freshPo01,
            "afterRestorePo01OpenQty": float(restoredPo01[0]["openQty"]),
        },
    )


# ---------------------------------------------------------------------------
# T05：撤权后新查询按新范围重算（PASS）；历史会话旧答案未重算（缺口登记）
# ---------------------------------------------------------------------------


async def _recordedDependency(
    dbSession: AsyncSession, world: Ont06World, *, username: str
) -> dict:
    """按执行时（当前 A+B 授权）记录一个真实的查询依赖快照。"""
    from app.services.data_permission_resolver import computeCurrentFingerprint
    from app.services.pending_delivery_query import (
        PendingDeliveryFilters,
        buildPendingDeliveryLinesSql,
        resolvePendingDeliveryBindings,
    )

    order, receipt = await resolvePendingDeliveryBindings(dbSession)
    sql = buildPendingDeliveryLinesSql(
        monthsBack=12,
        today=FIXED_TODAY,
        filters=PendingDeliveryFilters(
            orderBinding=order, receiptBinding=receipt
        ),
        minOverdueDays=None,
        limit=50,
    )
    datasource = await dbSession.get(DataSource, world.datasourceId)
    assert datasource is not None
    user = world.users[username]
    fingerprint = await computeCurrentFingerprint(
        dbSession,
        datasource=datasource,
        sql=sql,
        user_id=user.id,
        username=user.username,
    )
    assert fingerprint, "执行时（A+B 授权下）应能算出策略指纹"
    return {
        "datasourceId": world.datasourceId,
        "fingerprint": fingerprint,
        "sql": sql,
        "assets": [],
    }


async def _seedCopilotHistory(
    session: AsyncSession,
    *,
    userId: str,
    answer: str,
    dependency: dict | None = None,
) -> tuple[str, str]:
    runId = f"ont06-run-{uuid4().hex[:8]}"
    conversationId = uuid4()
    now = datetime.now(UTC)
    run = AgentOrchestrationRun(
        run_id=runId,
        profile_revision=1,
        instructions_snapshot="",
        tool_bindings_snapshot=[
            {"toolName": "pending_delivery_query", "description": "", "sortOrder": 0}
        ],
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
    session.add(run)
    session.add(
        ProcurementCopilotConversation(
            conversation_id=conversationId,
            created_by=userId,
            agent_code="PROCUREMENT_READONLY_TEST",
            model_config_id=1,
        )
    )
    await session.flush()
    if dependency is not None:
        observation = {
            "text": json.dumps(
                {"data": {"via": "business_db", "answer": answer}},
                ensure_ascii=False,
            ),
            "truncated": False,
            "original_chars": 80,
            "policyDependency": dependency,
        }
        session.add(
            AgentOrchestrationStep(
                run_id=run.id,
                step_no=1,
                iteration_no=1,
                kind="TOOL",
                status="SUCCEEDED",
                tool_name="pending_delivery_query",
                input_json={"monthsBack": 12, "supplierKeys": []},
                output_json=observation,
                started_at=now,
                finished_at=now,
            )
        )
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


async def test_t05_revoke_b_computes_new_query_and_isolates_history(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    answerWithB = (
        "A+B 范围：共 3 行 140 件；其中组织 B / PO01-10 逾期未交 80 件。"
    )
    dependency = await _recordedDependency(
        dbSession, world, username="A+B"
    )
    conversationId, runId = await _seedCopilotHistory(
        dbSession,
        userId=world.users["A+B"].username,
        answer=answerWithB,
        dependency=dependency,
    )

    # 0) 撤权前：正常读取历史/运行（未被误隔离）
    beforeDetail = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}",
        headers=_headers("A+B"),
    )
    assert beforeDetail.status_code == 200, beforeDetail.text
    assert beforeDetail.json()["turns"][0]["answer"] == answerWithB
    beforeRun = await client.get(
        f"/api/v1/agent-runs/{runId}", headers=_headers("A+B")
    )
    assert beforeRun.status_code == 200, beforeRun.text
    assert beforeRun.json()["finalAnswer"] == answerWithB

    await revokeOrgB(dbSession, world)

    # 1) 新查询按当前范围重算（仅 A；不含 B 的 80/140）
    newQuery = await client.get(
        LINES_PATH, headers=_headers("A+B"), params={"limit": 50}
    )
    assert newQuery.status_code == 200, newQuery.text
    newBody = newQuery.json()
    po01 = _po01Rows(newBody)
    assert len(po01) == 1 and float(po01[0]["openQty"]) == 30
    assert newBody["total"] == 4, (
        "撤销 B 后仅 A 组织 4 条未交行（D1/D2/D4/D6；D3 交齐、D5 不可见、D7 已关闭排除）"
    )
    assert all(float(row["openQty"]) != 80 for row in newBody["rows"])
    assert "140" not in newQuery.text

    # 2) 撤权后历史重验：会话详情与 agent-run 详情均隔离旧回答（不泄露 B/140）
    detail = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}",
        headers=_headers("A+B"),
    )
    assert detail.status_code == 200, detail.text
    detailBody = detail.json()
    isolatedAnswer = detailBody["turns"][0]["answer"]
    assert isolatedAnswer == ISOLATED_HISTORY_CONTENT
    assert "80" not in isolatedAnswer and "140" not in isolatedAnswer
    assert "B" not in isolatedAnswer
    # 会话结构保留（仍可看到问题/状态），不破坏正常读取
    assert detailBody["turns"][0]["question"]
    assert detailBody["turns"][0]["status"] == "SUCCEEDED"

    runDetail = await client.get(
        f"/api/v1/agent-runs/{runId}", headers=_headers("A+B")
    )
    assert runDetail.status_code == 200, runDetail.text
    runBody = runDetail.json()
    assert runBody["finalAnswer"] == ISOLATED_HISTORY_CONTENT
    assert "140" not in (runBody["finalAnswer"] or "")
    assert runBody["status"] == "SUCCEEDED"

    stepsResp = await client.get(
        f"/api/v1/agent-runs/{runId}/steps", headers=_headers("A+B")
    )
    assert stepsResp.status_code == 200, stepsResp.text
    stepsBody = stepsResp.json()
    assert len(stepsBody) == 1
    # ⚠️ **不把整段步骤体直接塞进断言**：步骤体含 ISO 时间戳，其毫秒部分
    # 可能恰好出现 "140"（实测 2026-12-24 CI 上
    # `...938140Z` 命中 ⇒ 概率性假红）。⇒ 先剥掉时间戳再断言，
    # 保留原意（步骤体**不含 140 这项业务数值**），消除时间巧合。
    _stepsText = re.sub(
        r"\d{4}-\d{2}-\d{2}T[\d:.]+Z?", "", json.dumps(stepsBody, ensure_ascii=False)
    )
    assert "140" not in _stepsText
    assert "80" not in json.dumps(
        stepsBody[0].get("outputJson"), ensure_ascii=False
    )
    assert ISOLATED_HISTORY_CONTENT in (
        stepsBody[0].get("outputJson") or {}
    ).get("text", "")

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
                "answerStillContainsB": False,
                "isolated": isolatedAnswer == ISOLATED_HISTORY_CONTENT,
                "answer": isolatedAnswer,
            },
            "copyStatus": copyResp.status_code,
            "exportStatus": exportResp.status_code,
        },
    )


async def test_t05_full_data_revocation_denies_history_read(
    client: AsyncClient, world: Ont06World, dbSession: AsyncSession
) -> None:
    """完全失去数据源授权 ⇒ 历史读取按既有口径拒绝（403，不交旧正文）。"""
    secret = "A 组织旧回答-SECRET-140"
    dependency = await _recordedDependency(dbSession, world, username="A")
    conversationId, runId = await _seedCopilotHistory(
        dbSession,
        userId=world.users["A"].username,
        answer=secret,
        dependency=dependency,
    )
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.subject_id == world.users["A"].id,
            DataPermissionAssetGrant.datasource_id == world.datasourceId,
        )
    )
    await dbSession.commit()

    detail = await client.get(
        f"{COPILOT_CONVERSATIONS_PATH}/{conversationId}",
        headers=_headers("A"),
    )
    assert detail.status_code == 403, detail.text
    assert secret not in detail.text
    runDetail = await client.get(
        f"/api/v1/agent-runs/{runId}", headers=_headers("A")
    )
    assert runDetail.status_code == 403, runDetail.text
    assert secret not in runDetail.text
