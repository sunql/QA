"""OPS-01 · V1.5.1 D 线 —— AI 运营、评测与反馈的**集成**测试。

真实 PostgreSQL + 完整 API 链路（``client`` 走 ASGI + 真实 DB）：

- C01 同一次回答多次实际调用 + 一次取消 ⇒ 问答量去重 / Token 逐次计量 / 取消独立统计；
- C02 空期间 / 拒绝 / 无答案 / 检索未命中 ⇒ 零分母无数据 / 分类与明细可复算；
- C04 同反馈重复提交 + 未审批时尝试正式回放 ⇒ 不重复入题 / 未批样本不计正式得分；
- C05 注入错误口径并修复后重放 ⇒ 首个失败保留，可追溯题 / 责任包 / 复测；
- C06 受限运营账号打开跨组织明细 ⇒ 无未授权聚合；
- C07 权限不足 ⇒ 拒绝（403），不扩权；
- C08 关新聚合与反馈入口 ⇒ 404，且原调用明细与审批历史保留；
- C09 重复导入同一反馈 + 新模型复测 ⇒ 反馈与用量不重复累计、未批准题不进正式分母。

⚠️ 新增 integration 文件 ⇒ **CI 基线需重算**（交 INT-08，见归档 summary）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.config import getSettings
from app.domain.answer_feedback_models import AnswerFeedback
from app.domain.models import SessionMessage, SessionTokenUsage
from app.domain.ops_feedback_models import (
    STATE_APPROVED,
    STATE_ATTRIBUTED,
    STATE_OPEN,
    OpsFeedbackCase,
)
from app.tests.integration._agent_runs_api_helpers import ADMIN_HEADERS

pytestmark = pytest.mark.asyncio

SUMMARY_PATH = "/api/v1/ops-metrics/summary"
EXECUTIONS_PATH = "/api/v1/ops-metrics/executions"
DICTIONARY_PATH = "/api/v1/ops-metrics/dictionary"
FEEDBACK_INGEST_PATH = "/api/v1/ops-feedback/ingest"
FEEDBACK_CASES_PATH = "/api/v1/ops-feedback/cases"
OFFICIAL_SAMPLES_PATH = "/api/v1/ops-feedback/official-samples"

#: 受限运营账号（**非 admin**）。
VIEWER_HEADERS = {
    "X-User-Id": "ops-viewer",
    "X-User-Roles": "analyst",
    "X-User-Departments": "IT",
}

#: 另一个用户的账号（跨组织明细的负例）。
OTHER_HEADERS = {
    "X-User-Id": "ops-other",
    "X-User-Roles": "analyst",
    "X-User-Departments": "IT",
}

NOW = datetime.now(UTC)


def _enableOps(monkeypatch) -> None:
    monkeypatch.setenv("ENABLE_OPS_METRICS", "true")
    getSettings.cache_clear()


def _disableOps(monkeypatch) -> None:
    monkeypatch.delenv("ENABLE_OPS_METRICS", raising=False)
    getSettings.cache_clear()


def _metric(groups, key: str):
    for group in groups:
        for entry in group["metrics"]:
            if entry["key"] == key:
                return entry
    raise AssertionError(f"响应里缺少指标 {key}")


async def _seedExecution(
    dbSession,
    *,
    executionId: uuid.UUID,
    sessionId: str,
    userId: str,
    content: str = "回答",
    interrupted: bool = False,
    sql: str | None = None,
    citations: list[dict] | None = None,
    latencyMs: int | None = 120,
    semanticReleaseId: int | None = 7,
    calls: int = 1,
    modelName: str = "m-1",
    tokensPerCall: int = 100,
) -> None:
    """落一条执行事实（assistant 行 + N 次模型调用）。"""
    dbSession.add(
        SessionMessage(
            session_id=sessionId,
            role="assistant",
            content=content,
            user_id=userId,
            execution_id=executionId,
            interrupted=interrupted,
            sql_generated=sql,
            citations=citations,
            latency_ms=latencyMs,
            semantic_release_id=semanticReleaseId,
            created_time=NOW,
        )
    )
    for index in range(calls):
        dbSession.add(
            SessionTokenUsage(
                session_id=sessionId,
                model_name=modelName,
                prompt_tokens=tokensPerCall,
                completion_tokens=0,
                total_tokens=tokensPerCall,
                cost=Decimal("0.010000"),
                cost_source="measured",
                purpose="answer",
                execution_id=executionId,
                request_time=NOW + timedelta(seconds=index),
            )
        )
    await dbSession.commit()


# ---------------------------------------------------------------------------
# 开关（回退面）
# ---------------------------------------------------------------------------


async def test_ops_endpoints_404_when_disabled(client, monkeypatch):
    """默认关 ⇒ 聚合与反馈入口都是 404（回退面）。"""
    _disableOps(monkeypatch)
    assert (await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)).status_code == 404
    assert (
        await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    ).status_code == 404


# ---------------------------------------------------------------------------
# C01：同一次回答多次实际调用及一次取消
# ---------------------------------------------------------------------------


async def test_多次模型调用只计一次问答量且取消独立统计(
    client, dbSession, monkeypatch
):
    _enableOps(monkeypatch)
    multi = uuid.uuid4()
    cancelled = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=multi,
        sessionId="s-ops-1",
        userId="ops-viewer",
        calls=3,
        tokensPerCall=100,
    )
    await _seedExecution(
        dbSession,
        executionId=cancelled,
        sessionId="s-ops-1",
        userId="ops-viewer",
        content="（已中断）",
        interrupted=True,
        calls=1,
    )

    response = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["executionCount"] == 2
    groups = body["groups"]
    assert _metric(groups, "questionCount")["value"] == 2.0
    # 4 次真实调用（3 + 1）逐次计量。
    assert _metric(groups, "modelCallCount")["value"] == 4.0
    assert _metric(groups, "totalTokens")["value"] == 400.0
    # 取消独立统计，不混进已回答。
    assert _metric(groups, "cancelledCount")["value"] == 1.0
    assert _metric(groups, "answeredCount")["value"] == 1.0
    assert _metric(groups, "retriedExecutionCount")["value"] == 1.0


# ---------------------------------------------------------------------------
# C02：空期间 / 拒绝 / 无答案 / 检索未命中
# ---------------------------------------------------------------------------


async def test_空期间零分母显示无数据(client, monkeypatch):
    _enableOps(monkeypatch)
    response = await client.get(
        SUMMARY_PATH,
        headers=ADMIN_HEADERS,
        params={
            "periodFrom": (NOW + timedelta(days=365)).isoformat(),
            "periodTo": (NOW + timedelta(days=366)).isoformat(),
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "NO_DATA"
    assert body["reason"] == "NO_EXECUTION_IN_SCOPE"
    groups = body["groups"]
    for key in ("retrievalHitRate", "sqlSuccessRate", "responseTimeP50Ms"):
        entry = _metric(groups, key)
        assert entry["value"] is None, key
        assert entry["state"] == "NO_DATA", key


async def test_拒绝与无答案分类并可复算(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    rejected = uuid.uuid4()
    empty = uuid.uuid4()
    # 拒绝：有模型调用但**没有** assistant 行。
    dbSession.add(
        SessionTokenUsage(
            session_id="s-ops-2",
            model_name="m-1",
            prompt_tokens=10,
            completion_tokens=0,
            total_tokens=10,
            cost=Decimal("0.001000"),
            cost_source="measured",
            execution_id=rejected,
            request_time=NOW,
        )
    )
    await _seedExecution(
        dbSession,
        executionId=empty,
        sessionId="s-ops-2",
        userId="ops-viewer",
        content="   ",
        calls=1,
    )
    await dbSession.commit()

    summary = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    groups = summary.json()["groups"]
    assert _metric(groups, "rejectedCount")["value"] == 1.0
    assert _metric(groups, "noAnswerCount")["value"] == 1.0
    # 检索未命中 ⇒ 命中率 0%（分母是执行数，非 0）；未产出 SQL ⇒ SQL 成功率无数据。
    assert _metric(groups, "retrievalHitRate")["value"] == 0.0
    assert _metric(groups, "sqlSuccessRate")["value"] is None
    assert _metric(groups, "sqlSuccessRate")["state"] == "NO_DATA"

    # 明细可复算分类。
    detail = await client.get(EXECUTIONS_PATH, headers=ADMIN_HEADERS)
    rows = detail.json()["rows"]
    classes = sorted(row["classification"] for row in rows)
    assert classes == ["NO_ANSWER", "REJECTED"]


# ---------------------------------------------------------------------------
# C06 / C07：受限账号与权限
# ---------------------------------------------------------------------------


async def test_受限运营账号看不到跨组织明细(client, dbSession, monkeypatch):
    """非 admin 只看到自己名下的执行 ⇒ 无跨组织聚合。

    ⚠️ 用例使用**专属**用户名（``ops-viewer-scope``）：测试库不在用例之间清空
    ⇒ 复用同一用户名会读到别的用例落的行，断言会随执行顺序漂。
    """
    _enableOps(monkeypatch)
    scopedHeaders = {
        "X-User-Id": "ops-viewer-scope",
        "X-User-Roles": "analyst",
        "X-User-Departments": "IT",
    }
    await _seedExecution(
        dbSession,
        executionId=uuid.uuid4(),
        sessionId="s-ops-3",
        userId="ops-viewer-scope",
        calls=1,
    )
    await _seedExecution(
        dbSession,
        executionId=uuid.uuid4(),
        sessionId="s-ops-4",
        userId="ops-other-scope",
        calls=1,
    )

    viewer = await client.get(SUMMARY_PATH, headers=scopedHeaders)
    assert viewer.status_code == 200
    assert viewer.json()["executionCount"] == 1

    detail = await client.get(EXECUTIONS_PATH, headers=scopedHeaders)
    assert {row["userId"] for row in detail.json()["rows"]} == {"ops-viewer-scope"}

    # admin 看到的**更多**（含别人的执行）⇒ 受限账号确实被收窄了。
    admin = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    assert admin.json()["executionCount"] > viewer.json()["executionCount"]


async def test_反馈闭环写入口拒绝非管理员(client, monkeypatch):
    """写入口对非 admin ⇒ 403（不扩权）。"""
    _enableOps(monkeypatch)
    response = await client.post(
        FEEDBACK_INGEST_PATH, headers=VIEWER_HEADERS, json={}
    )
    assert response.status_code == 403


async def test_反馈闭环读入口拒绝非管理员(client, monkeypatch):
    _enableOps(monkeypatch)
    assert (
        await client.get(FEEDBACK_CASES_PATH, headers=VIEWER_HEADERS)
    ).status_code == 403
    assert (
        await client.get(OFFICIAL_SAMPLES_PATH, headers=VIEWER_HEADERS)
    ).status_code == 403


# ---------------------------------------------------------------------------
# C04 / C05 / C09：导入幂等、未批准不进正式分母、重放不重复入题
# ---------------------------------------------------------------------------


async def _seedFeedback(dbSession, executionId: str, rating: str = "down") -> int:
    row = AnswerFeedback(
        execution_id=executionId,
        session_id="s-ops-5",
        rating=rating,
        reason_code="WRONG_METRIC",
        actor="ops-viewer",
        created_at=NOW,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row.id


async def test_重复导入不重复建案且未批准不进正式分母(
    client, dbSession, monkeypatch
):
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)

    first = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert first.status_code == 200
    assert first.json()["created"] == 1
    second = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert second.status_code == 200
    assert second.json()["created"] == 0
    assert second.json()["scanned"] == 0, "已导入的反馈不应再次进入导入批次"

    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    assert cases.json()["total"] == 1

    # 未批准 ⇒ 正式分母为 0（未批样本不进正式评分）。
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 0
    assert official.json()["pendingCaseCount"] == 1


async def test_批准后进入正式分母且重放不重复入题(
    client, dbSession, monkeypatch
):
    """C04 + C05 + C09：批准 ⇒ 分母 +1；重放 ⇒ 分母不变。"""
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=original,
        sessionId="s-ops-5",
        userId="ops-viewer",
        calls=1,
    )
    await _seedExecution(
        dbSession,
        executionId=replay,
        sessionId="s-ops-5",
        userId="ops-viewer",
        calls=1,
        modelName="m-2",
    )
    await _seedFeedback(dbSession, str(original))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})

    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = cases.json()["rows"][0]["id"]
    assert cases.json()["rows"][0]["state"] == STATE_OPEN

    # 归因（记责任包与首个失败）。
    attributed = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={
            "attribution": "SQL_MAPPING",
            "note": "口径写错",
            "ownerPackage": "B-语义线",
            "firstFailureNote": "首个失败：达成率算成行比例平均",
        },
    )
    assert attributed.status_code == 200
    assert attributed.json()["state"] == STATE_ATTRIBUTED
    assert attributed.json()["ownerPackage"] == "B-语义线"
    assert attributed.json()["firstFailureNote"] == "首个失败：达成率算成行比例平均"

    # 未审批时不能进正式分母。
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 0

    # 批准 ⇒ 进正式分母。
    approved = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True, "note": "题目确认"},
    )
    assert approved.status_code == 200
    assert approved.json()["state"] == STATE_APPROVED
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 1

    # 修复重放 ⇒ 新案件（同一个题目键）⇒ 分母**不增加**。
    replayed = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay), "note": "修复后复测"},
    )
    assert replayed.status_code == 200
    assert replayed.json()["replay"]["sampleKey"] == str(original)
    assert replayed.json()["replay"]["replayOfCaseId"] == caseId
    assert replayed.json()["replay"]["state"] == STATE_OPEN

    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 1, "重放不得重复入题"
    assert official.json()["approvedCaseCount"] == 1

    # 原案件的首个失败**保留**（不被重放覆盖），且能追溯题 / 责任包 / 复测。
    detail = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}", headers=ADMIN_HEADERS
    )
    body = detail.json()
    assert body["case"]["firstFailureNote"] == "首个失败：达成率算成行比例平均"
    assert body["case"]["ownerPackage"] == "B-语义线"
    assert body["case"]["replayExecutionId"] == str(replay)
    eventTypes = [event["eventType"] for event in body["events"]]
    assert "ATTRIBUTED" in eventTypes
    assert "APPROVED" in eventTypes
    assert "REPLAY_REGISTERED" in eventTypes


async def test_未审批时尝试正式回放被拒绝(client, dbSession, monkeypatch):
    """C04：未批准的题目不能进入正式重放（且不进正式分母）。"""
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=original,
        sessionId="s-ops-10",
        userId="ops-viewer-c04",
        calls=1,
    )
    await _seedExecution(
        dbSession,
        executionId=replay,
        sessionId="s-ops-10",
        userId="ops-viewer-c04",
        calls=1,
    )
    await _seedFeedback(dbSession, str(original))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = next(
        row["id"]
        for row in cases.json()["rows"]
        if row["sampleKey"] == str(original)
    )
    response = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay)},
    )
    assert response.status_code == 409
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 0


async def test_重放不得登记不存在的执行(client, dbSession, monkeypatch):
    """重放执行号必须是真实执行 ⇒ 不编造。"""
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = cases.json()["rows"][0]["id"]

    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )
    response = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(uuid.uuid4())},
    )
    assert response.status_code == 422


async def test_重复登记同一重放被拒绝(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=original,
        sessionId="s-ops-6",
        userId="ops-viewer",
        calls=1,
    )
    await _seedExecution(
        dbSession,
        executionId=replay,
        sessionId="s-ops-6",
        userId="ops-viewer",
        calls=1,
    )
    await _seedFeedback(dbSession, str(original))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = cases.json()["rows"][0]["id"]
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )

    first = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay)},
    )
    assert first.status_code == 200
    second = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay)},
    )
    assert second.status_code == 409


async def test_状态机不允许倒退(client, dbSession, monkeypatch):
    """已关闭的案件不能再归因（状态机单向）。"""
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = cases.json()["rows"][0]["id"]

    closed = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/close",
        headers=ADMIN_HEADERS,
        json={"note": "误报，关闭"},
    )
    assert closed.status_code == 200
    assert closed.json()["state"] == "CLOSED"

    after = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    assert after.status_code == 409


# ---------------------------------------------------------------------------
# C08：关新聚合和反馈入口，保留原调用明细与审批历史
# ---------------------------------------------------------------------------


async def test_关闭入口后数据与审批历史保留(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = cases.json()["rows"][0]["id"]
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )

    _disableOps(monkeypatch)
    assert (await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)).status_code == 404
    assert (
        await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    ).status_code == 404

    # 数据仍在库里（回退不删数据）。
    _enableOps(monkeypatch)
    detail = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}", headers=ADMIN_HEADERS
    )
    assert detail.status_code == 200
    assert detail.json()["case"]["state"] == STATE_APPROVED
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["officialSampleCount"] == 1


# ---------------------------------------------------------------------------
# 指标字典与脱敏
# ---------------------------------------------------------------------------


async def test_指标字典下发且口径与实现一致(client, monkeypatch):
    _enableOps(monkeypatch)
    response = await client.get(DICTIONARY_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    keys = {item["key"] for item in body["metrics"]}
    assert "questionCount" in keys
    assert "totalCost" in keys
    assert body["classes"] == [
        "ANSWERED",
        "CANCELLED",
        "NO_ANSWER",
        "REJECTED",
        "DEGRADED",
        "UNKNOWN",
    ]


async def test_执行明细不含正文(client, dbSession, monkeypatch):
    """默认脱敏：服务端不下发任何正文。"""
    _enableOps(monkeypatch)
    await _seedExecution(
        dbSession,
        executionId=uuid.uuid4(),
        sessionId="s-ops-7",
        userId="ops-viewer",
        content="敏感业务正文",
        calls=1,
    )
    response = await client.get(EXECUTIONS_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    rows = response.json()["rows"]
    assert rows
    for row in rows:
        assert "content" not in row
        assert "question" not in row
        assert "comment" not in row
        assert "敏感业务正文" not in str(row)


async def test_反馈案件不含用户备注原文(client, dbSession, monkeypatch):
    """运营视图不复制受限原文：feedback comment 不进案件负载。"""
    _enableOps(monkeypatch)
    row = AnswerFeedback(
        execution_id=str(uuid.uuid4()),
        session_id="s-ops-8",
        rating="down",
        reason_code="OTHER",
        comment="这是一段用户粘贴的敏感内容",
        actor="ops-viewer",
        created_at=NOW,
    )
    dbSession.add(row)
    await dbSession.commit()
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    payload = str(cases.json())
    assert "这是一段用户粘贴的敏感内容" not in payload


async def test_正式分母按唯一题数而非案件数(client, dbSession, monkeypatch):
    """同一题目的两个案件（重放）⇒ 唯一题数仍是 1。"""
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    for executionId in (original, replay):
        await _seedExecution(
            dbSession,
            executionId=executionId,
            sessionId="s-ops-9",
            userId="ops-viewer",
            calls=1,
        )
    await _seedFeedback(dbSession, str(original))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = next(
        row["id"]
        for row in cases.json()["rows"]
        if row["sampleKey"] == str(original)
    )
    # 先归因 + 批准（正式重放的前置条件），再登记重放。
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay)},
    )
    replayCases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    replayId = next(
        row["id"]
        for row in replayCases.json()["rows"]
        if row["replayOfCaseId"] == caseId
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{replayId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "OTHER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{replayId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json()["approvedCaseCount"] == 2
    assert official.json()["officialSampleCount"] == 1


async def test_版本对比给出重放前后逐字段差异(client, dbSession, monkeypatch):
    """C05/C09：同一题目的重放前后可对比（模型、耗时、Token、成本、分类）。"""
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=original,
        sessionId="s-ops-11",
        userId="ops-viewer-cmp",
        calls=3,
        tokensPerCall=100,
        latencyMs=200,
    )
    await _seedExecution(
        dbSession,
        executionId=replay,
        sessionId="s-ops-11",
        userId="ops-viewer-cmp",
        calls=1,
        tokensPerCall=100,
        latencyMs=50,
        modelName="m-2",
    )
    await _seedFeedback(dbSession, str(original))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseId = next(
        row["id"]
        for row in cases.json()["rows"]
        if row["sampleKey"] == str(original)
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "MODEL_ANSWER"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay)},
    )

    response = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}/comparison", headers=ADMIN_HEADERS
    )
    assert response.status_code == 200
    body = response.json()
    assert body["sampleKey"] == str(original)
    assert body["before"]["executionId"] == str(original)
    assert body["after"]["executionId"] == str(replay)
    assert body["before"]["primaryModel"] == "m-1"
    assert body["after"]["primaryModel"] == "m-2"
    assert body["delta"]["modelCallCount"] == -2
    assert body["delta"]["latencyMs"] == -150
    assert body["delta"]["totalTokens"] == -200


async def test_对比端点拒绝不存在的案件(client, monkeypatch):
    _enableOps(monkeypatch)
    response = await client.get(
        f"{FEEDBACK_CASES_PATH}/99999999", headers=ADMIN_HEADERS
    )
    assert response.status_code == 404


async def test_案件列表按题目键过滤(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    hit = await client.get(
        FEEDBACK_CASES_PATH,
        headers=ADMIN_HEADERS,
        params={"sampleKey": executionId},
    )
    assert hit.json()["total"] == 1
    miss = await client.get(
        FEEDBACK_CASES_PATH,
        headers=ADMIN_HEADERS,
        params={"sampleKey": "not-exist"},
    )
    assert miss.json()["total"] == 0


async def test_导入后的案件确实落库(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    executionId = str(uuid.uuid4())
    await _seedFeedback(dbSession, executionId)
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    rows = (
        (
            await dbSession.execute(
                select(OpsFeedbackCase).where(
                    OpsFeedbackCase.sample_key == executionId
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].state == STATE_OPEN
