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

import csv
import io
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app.config import getSettings
from app.domain.ai_application_models import (
    AiApplication,
    AiApplicationRun,
    AiApplicationVersion,
)
from app.domain.answer_feedback_models import AnswerFeedback
from app.domain.gov_quality_models import GovQualityIssue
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
EXPORT_PATH = "/api/v1/ops-metrics/export"
DICTIONARY_PATH = "/api/v1/ops-metrics/dictionary"
FEEDBACK_INGEST_PATH = "/api/v1/ops-feedback/ingest"
FEEDBACK_CASES_PATH = "/api/v1/ops-feedback/cases"
OFFICIAL_SAMPLES_PATH = "/api/v1/ops-feedback/official-samples"


def _evidenceDir() -> Path | None:
    """可选证据目录（``OPS01_V152_EVIDENCE_DIR``）⇒ 落盘真实响应/对照。"""
    raw = os.environ.get("OPS01_V152_EVIDENCE_DIR")
    if not raw:
        return None
    target = Path(raw)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _writeEvidence(name: str, content: str) -> None:
    target = _evidenceDir()
    if target is None:
        return
    (target / name).write_text(content, encoding="utf-8")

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


async def _seedAppRun(
    dbSession,
    *,
    executionId: uuid.UUID,
    userId: str,
    degradation: dict | None,
    sessionId: str = "s-ops-deg",
) -> str:
    """落一条应用运行（A1 ``result.runContract.degradation`` 显式契约来源）。

    ``degradation=None`` ⇒ 历史运行（结果里没有 runContract ⇒ 降级状态未知）。
    """
    appKey = f"deg-{executionId.hex[:8]}"
    appRow = AiApplication(app_key=appKey, name=appKey, status="ACTIVE")
    dbSession.add(appRow)
    await dbSession.flush()
    versionRow = AiApplicationVersion(
        application_id=appRow.id,
        version_no=1,
        status="PUBLISHED",
        manifest={},
        manifest_digest="a" * 64,
    )
    dbSession.add(versionRow)
    await dbSession.flush()
    result: dict = {
        "status": "OK",
        "answer": {"answerStatus": "OK", "answer": "回答"},
    }
    if degradation is not None:
        result["runContract"] = {
            "contractVersion": "int04-run-contract-v1",
            "unknown": False,
            "degradation": degradation,
        }
    runId = f"run-{executionId.hex[:12]}"
    dbSession.add(
        AiApplicationRun(
            run_id=runId,
            execution_id=str(executionId),
            session_id=sessionId,
            application_id=appRow.id,
            app_key=appKey,
            version_id=versionRow.id,
            version_no=1,
            manifest_digest="a" * 64,
            principal=userId,
            roles_snapshot=[],
            org_scope=["IT"],
            question="q",
            parameters={},
            status="SUCCEEDED",
            result=result,
            evidence_locator={},
            created_time=NOW,
            finished_time=NOW,
        )
    )
    await dbSession.commit()
    return runId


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
        await client.get(EXPORT_PATH, headers=ADMIN_HEADERS)
    ).status_code == 404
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
    # 恢复后重跑关键正例：导出与汇总恢复可用，且没有新增业务副作用。
    assert (await client.get(EXPORT_PATH, headers=ADMIN_HEADERS)).status_code == 200
    assert (await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)).status_code == 200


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


# ---------------------------------------------------------------------------
# V1.5.2 · Δ：显式降级口径（替换 semantic_release_id 代理）与历史未知单列
# ---------------------------------------------------------------------------


def _oldProxyClassification(row: dict) -> str:
    """旧代理口径（仅供 metric-diff.csv 对照；生产已不再使用）。"""
    classification = row["classification"]
    if classification in ("CANCELLED", "NO_ANSWER", "REJECTED"):
        return classification
    if row["hasSql"] and row["semanticReleaseId"] is None:
        return "DEGRADED"
    if classification in ("ANSWERED", "DEGRADED"):
        return "ANSWERED"
    return "UNKNOWN"


async def test_显式降级口径_历史未知单列_不误报降级(
    client, dbSession, monkeypatch
):
    """C02 / V1.5.2 退出条件：历史未知不误报降级，显式契约才计降级。"""
    _enableOps(monkeypatch)
    explicitDegraded = uuid.uuid4()
    explicitOk = uuid.uuid4()
    legacyRun = uuid.uuid4()
    chatOnly = uuid.uuid4()

    await _seedExecution(
        dbSession,
        executionId=explicitDegraded,
        sessionId="s-deg-1",
        userId="ops-deg",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )
    await _seedAppRun(
        dbSession,
        executionId=explicitDegraded,
        userId="ops-deg",
        degradation={
            "known": True,
            "degraded": True,
            "reasons": ["UNIFIED_QUERY_NOT_BOUND"],
        },
        sessionId="s-deg-1",
    )
    await _seedExecution(
        dbSession,
        executionId=explicitOk,
        sessionId="s-deg-2",
        userId="ops-deg",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )
    await _seedAppRun(
        dbSession,
        executionId=explicitOk,
        userId="ops-deg",
        degradation={"known": True, "degraded": False, "reasons": []},
        sessionId="s-deg-2",
    )
    await _seedExecution(
        dbSession,
        executionId=legacyRun,
        sessionId="s-deg-3",
        userId="ops-deg",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )
    await _seedAppRun(
        dbSession,
        executionId=legacyRun,
        userId="ops-deg",
        degradation=None,
        sessionId="s-deg-3",
    )
    await _seedExecution(
        dbSession,
        executionId=chatOnly,
        sessionId="s-deg-4",
        userId="ops-deg",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )

    summary = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    assert summary.status_code == 200
    groups = summary.json()["groups"]
    assert _metric(groups, "degradedCount")["value"] == 1.0
    assert _metric(groups, "degradationKnownCount")["value"] == 2.0
    assert _metric(groups, "degradationUnknownCount")["value"] == 2.0
    assert _metric(groups, "answeredCount")["value"] == 4.0

    detail = await client.get(EXECUTIONS_PATH, headers=ADMIN_HEADERS)
    rows = {row["executionId"]: row for row in detail.json()["rows"]}
    assert rows[str(explicitDegraded)]["classification"] == "DEGRADED"
    assert rows[str(explicitDegraded)]["degraded"] is True
    assert rows[str(explicitDegraded)]["degradationKnown"] is True
    assert rows[str(explicitDegraded)]["degradationReasons"] == [
        "UNIFIED_QUERY_NOT_BOUND"
    ]
    assert rows[str(explicitOk)]["classification"] == "ANSWERED"
    assert rows[str(explicitOk)]["degraded"] is False
    # 历史未知：不报降级，单列（degraded=None + degradationKnown=False）。
    for legacyId in (str(legacyRun), str(chatOnly)):
        assert rows[legacyId]["classification"] == "ANSWERED"
        assert rows[legacyId]["degraded"] is None
        assert rows[legacyId]["degradationKnown"] is False
        assert rows[legacyId]["degradationReasons"] == []

    # 指标字典同步（新指标已下发且口径说明不再写代理）。
    dictionary = await client.get(DICTIONARY_PATH, headers=ADMIN_HEADERS)
    keys = {item["key"] for item in dictionary.json()["metrics"]}
    assert {"degradationKnownCount", "degradationUnknownCount"} <= keys
    assert any("显式" in note for note in dictionary.json()["notes"])

    # 落盘 metric-diff.csv（旧代理口径 vs 新显式口径；真实响应数据）。
    ordered = sorted(rows.values(), key=lambda row: row["executionId"])
    oldClasses = {row["executionId"]: _oldProxyClassification(row) for row in ordered}
    oldDegraded = sum(1 for value in oldClasses.values() if value == "DEGRADED")
    newDegraded = int(_metric(groups, "degradedCount")["value"])
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        (
            "kind",
            "key",
            "executionId",
            "old_proxy",
            "new_explicit",
            "delta",
            "note",
        )
    )
    for row in ordered:
        executionId = row["executionId"]
        writer.writerow(
            (
                "execution",
                "classification",
                executionId,
                oldClasses[executionId],
                row["classification"],
                "",
                (
                    f"degradationKnown={row['degradationKnown']};"
                    f"degraded={row['degraded']};"
                    f"reasons={'|'.join(row['degradationReasons'])}"
                ),
            )
        )
    writer.writerow(
        (
            "metric",
            "degradedCount",
            "",
            oldDegraded,
            newDegraded,
            newDegraded - oldDegraded,
            "显式契约替换语义发布号代理口径；历史未知不误报降级",
        )
    )
    writer.writerow(
        (
            "metric",
            "degradationKnownCount",
            "",
            "n/a",
            int(_metric(groups, "degradationKnownCount")["value"]),
            "",
            "旧口径无此项",
        )
    )
    writer.writerow(
        (
            "metric",
            "degradationUnknownCount",
            "",
            "n/a",
            int(_metric(groups, "degradationUnknownCount")["value"]),
            "",
            "历史运行 / 无显式契约执行单列",
        )
    )
    writer.writerow(
        (
            "metric",
            "answeredCount",
            "",
            sum(1 for value in oldClasses.values() if value in ("ANSWERED", "DEGRADED")),
            int(_metric(groups, "answeredCount")["value"]),
            "",
            "降级仍计入已交付回答",
        )
    )
    _writeEvidence("metric-diff.csv", buffer.getvalue())


# ---------------------------------------------------------------------------
# V1.5.2 · Δ / T03 / T04：同权限导出 + 下载时重验 + 取件前撤权
# ---------------------------------------------------------------------------


async def _deleteUserRoles(dbSession, userId: int) -> None:
    await dbSession.execute(
        text("DELETE FROM user_roles WHERE user_id = :uid"), {"uid": userId}
    )
    await dbSession.commit()


async def test_导出同权限_受限仅本人_管理员全量_取件前撤权(
    client, dbSession, monkeypatch
):
    """C06 / C07：导出复用 OpsScope；撤权/撤角色在下载时立即生效。"""
    from app.tests.integration._v14_p110_support import (
        revokeAllSessions,
        seedUserWithSession,
    )

    _enableOps(monkeypatch)
    restrictedHeaders = {
        "X-User-Id": "ops-export-viewer",
        "X-User-Roles": "analyst",
        "X-User-Departments": "IT",
    }
    ownExec = uuid.uuid4()
    otherExec = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=ownExec,
        sessionId="s-exp-1",
        userId="ops-export-viewer",
        content="敏感正文A",
        calls=1,
    )
    await _seedExecution(
        dbSession,
        executionId=otherExec,
        sessionId="s-exp-2",
        userId="ops-export-other",
        content="敏感正文B",
        calls=1,
    )

    restricted = await client.get(EXPORT_PATH, headers=restrictedHeaders)
    assert restricted.status_code == 200
    assert restricted.headers["content-type"].startswith("text/csv")
    assert restricted.headers["cache-control"] == "no-store"
    restrictedText = restricted.text
    assert str(ownExec) in restrictedText
    assert str(otherExec) not in restrictedText
    assert "敏感正文" not in restrictedText
    assert restrictedText.splitlines()[0] == "scope,self"

    adminExport = await client.get(EXPORT_PATH, headers=ADMIN_HEADERS)
    assert adminExport.status_code == 200
    assert str(ownExec) in adminExport.text
    assert str(otherExec) in adminExport.text
    assert adminExport.text.splitlines()[0] == "scope,admin"

    # 真实 Bearer：admin 撤角色后下载时重算范围（只剩本人）；受限账号撤会话后 401。
    adminUser, adminToken = await seedUserWithSession(
        dbSession, username=f"v152-ops-exp-admin-{uuid.uuid4().hex[:6]}", roleCode="admin"
    )
    limitedUser, limitedToken = await seedUserWithSession(
        dbSession, username=f"v152-ops-exp-user-{uuid.uuid4().hex[:6]}", roleCode="analyst"
    )
    limitedExec = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=limitedExec,
        sessionId="s-exp-3",
        userId=limitedUser.username,
        calls=1,
    )
    adminHeaders = {"Authorization": f"Bearer {adminToken}"}
    limitedHeaders = {"Authorization": f"Bearer {limitedToken}"}

    adminBefore = await client.get(EXPORT_PATH, headers=adminHeaders)
    assert adminBefore.status_code == 200
    assert str(limitedExec) in adminBefore.text

    await _deleteUserRoles(dbSession, adminUser.id)
    adminAfter = await client.get(EXPORT_PATH, headers=adminHeaders)
    assert adminAfter.status_code == 200
    assert adminAfter.text.splitlines()[0] == "scope,self"
    assert str(limitedExec) not in adminAfter.text
    # 撤权后反馈闭环读面（含 trace / comparison）同样拒绝，不暴露旧行。
    assert (
        await client.get(FEEDBACK_CASES_PATH, headers=adminHeaders)
    ).status_code == 403
    assert (
        await client.get(f"{FEEDBACK_CASES_PATH}/1/trace", headers=adminHeaders)
    ).status_code == 403

    limitedBefore = await client.get(EXPORT_PATH, headers=limitedHeaders)
    assert limitedBefore.status_code == 200
    assert str(limitedExec) in limitedBefore.text
    assert str(otherExec) not in limitedBefore.text
    # 导出与页面按相同范围过滤：/executions 的执行号集合 == 导出集合。
    pageRows = await client.get(EXECUTIONS_PATH, headers=limitedHeaders)
    assert pageRows.status_code == 200
    pageIds = {row["executionId"] for row in pageRows.json()["rows"]}
    assert pageIds == {str(limitedExec)}
    assert pageIds == {
        line.split(",")[0]
        for line in limitedBefore.text.splitlines()[2:]
        if line and not line.startswith(("executionId", "scope,"))
    }

    await revokeAllSessions(dbSession, userId=limitedUser.id)
    limitedAfter = await client.get(EXPORT_PATH, headers=limitedHeaders)
    assert limitedAfter.status_code in (401, 403)
    assert str(limitedExec) not in limitedAfter.text

    _writeEvidence(
        "export-auth-evidence.json",
        json.dumps(
            {
                "endpoint": EXPORT_PATH,
                "protocol": "ops01-export-auth/v1",
                "cases": [
                    {
                        "identity": "restricted-stub(analyst)",
                        "status": restricted.status_code,
                        "scopeLine": restrictedText.splitlines()[0],
                        "ownExecutionIncluded": str(ownExec) in restrictedText,
                        "crossOrgExecutionExcluded": str(otherExec) not in restrictedText,
                        "contentRedacted": "敏感正文" not in restrictedText,
                    },
                    {
                        "identity": "admin-stub",
                        "status": adminExport.status_code,
                        "scopeLine": adminExport.text.splitlines()[0],
                        "crossOrgExecutionIncluded": str(otherExec) in adminExport.text,
                    },
                    {
                        "identity": "admin-real-bearer(before revoke)",
                        "status": adminBefore.status_code,
                        "scopeLine": adminBefore.text.splitlines()[0],
                        "crossOrgExecutionIncluded": str(limitedExec) in adminBefore.text,
                    },
                    {
                        "identity": "admin-real-bearer(after role revoke)",
                        "status": adminAfter.status_code,
                        "scopeLine": adminAfter.text.splitlines()[0],
                        "crossOrgExecutionExcluded": str(limitedExec) not in adminAfter.text,
                        "note": "下载时重验身份与角色，范围由全量收窄为本人",
                    },
                    {
                        "identity": "limited-real-bearer(before session revoke)",
                        "status": limitedBefore.status_code,
                        "scopeLine": limitedBefore.text.splitlines()[0],
                        "ownExecutionIncluded": str(limitedExec) in limitedBefore.text,
                        "otherExecutionExcluded": str(otherExec) not in limitedBefore.text,
                    },
                    {
                        "identity": "limited-real-bearer(after session revoke)",
                        "status": limitedAfter.status_code,
                        "executionNotDelivered": str(limitedExec) not in limitedAfter.text,
                        "note": "取件前撤权 ⇒ 拒绝，不交付旧字节",
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


# ---------------------------------------------------------------------------
# V1.5.2 · C04 / C09：重复反馈不重复建案、用量不重复累计
# ---------------------------------------------------------------------------


async def test_重复提交同一反馈不重复建案且用量不重复累计(
    client, dbSession, monkeypatch
):
    _enableOps(monkeypatch)
    executionId = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=executionId,
        sessionId="s-dup-1",
        userId="ops-dup",
        calls=2,
        tokensPerCall=100,
    )
    before = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    beforeGroups = before.json()["groups"]
    beforeTokens = _metric(beforeGroups, "totalTokens")["value"]
    beforeQuestions = _metric(beforeGroups, "questionCount")["value"]

    # 同一执行被重复提交两条反馈（走 A2 已合并的真实反馈入口 POST /answer-feedback）。
    for _ in range(2):
        submitted = await client.post(
            "/api/v1/answer-feedback",
            headers=VIEWER_HEADERS,
            json={
                "executionId": str(executionId),
                "sessionId": "s-dup-1",
                "rating": "down",
                "reasonCode": "WRONG_METRIC",
            },
        )
        assert submitted.status_code == 201
        assert submitted.json()["executionId"] == str(executionId)

    first = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert first.status_code == 200
    assert first.json()["created"] == 1
    assert first.json()["skipped"] == 1
    second = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert second.json()["created"] == 0
    assert second.json()["scanned"] == 0

    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    assert cases.json()["total"] == 1
    after = await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)
    afterGroups = after.json()["groups"]
    # 反馈去重与用量去重分开：重复反馈不改动用执行口径的用量。
    assert _metric(afterGroups, "questionCount")["value"] == beforeQuestions == 1.0
    assert _metric(afterGroups, "totalTokens")["value"] == beforeTokens == 200.0


# ---------------------------------------------------------------------------
# V1.5.2 · T02 / T03 / T07：反馈追踪标识 + 问题号回链（供 B4）
# ---------------------------------------------------------------------------


async def test_反馈追踪标识与问题号回链(client, dbSession, monkeypatch):
    _enableOps(monkeypatch)
    executionId = uuid.uuid4()
    sessionId = "s-trace-1"
    await _seedExecution(
        dbSession,
        executionId=executionId,
        sessionId=sessionId,
        userId="ops-trace",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )
    runId = await _seedAppRun(
        dbSession,
        executionId=executionId,
        userId="ops-trace",
        degradation={
            "known": True,
            "degraded": True,
            "reasons": ["STATIC_DATASET_NO_REFRESH"],
        },
        sessionId=sessionId,
    )
    await _seedFeedback(dbSession, str(executionId))
    await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    caseRow = next(
        row for row in cases.json()["rows"] if row["sampleKey"] == str(executionId)
    )
    caseId = caseRow["id"]
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={
            "attribution": "DATA_QUALITY",
            "ownerPackage": "B-数据线",
            "firstFailureNote": "首个失败：逾期口径错算",
        },
    )

    # 模拟 B4 按回答对象键建立的问题（回链问题号）。
    issue = GovQualityIssue(
        object_key=f"answer:{executionId}",
        object_kind="answer",
        rule_key="ANSWER_EVIDENCE_MISSING",
        category="ANSWER_EVIDENCE",
        version_key="v1",
        severity="HIGH",
        title="回答结论缺少证据绑定",
        owner="IT",
        status="OPEN",
        first_seen_at=NOW,
        last_seen_at=NOW,
        occurrence_count=1,
        first_batch_no="GOV-20261227-1",
        last_batch_no="GOV-20261227-1",
        updated_at=NOW,
    )
    dbSession.add(issue)
    await dbSession.commit()
    await dbSession.refresh(issue)

    # 重放样例（交 B4）：审批后登记同一题目的重放 ⇒ 新旧案件双向关联。
    replayExecution = uuid.uuid4()
    await _seedExecution(
        dbSession,
        executionId=replayExecution,
        sessionId=sessionId,
        userId="ops-trace",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
    )
    replayRunId = await _seedAppRun(
        dbSession,
        executionId=replayExecution,
        userId="ops-trace",
        degradation={"known": True, "degraded": False, "reasons": []},
        sessionId=sessionId,
    )
    approved = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True, "note": "题目确认"},
    )
    assert approved.status_code == 200
    replayed = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replayExecution), "note": "修复后复测"},
    )
    assert replayed.status_code == 200
    replayCaseId = replayed.json()["replay"]["id"]

    trace = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}/trace", headers=ADMIN_HEADERS
    )
    assert trace.status_code == 200
    body = trace.json()
    assert body["protocolVersion"] == "ops01-feedback-trace/v1"
    identifiers = body["identifiers"]
    assert identifiers["sampleKey"] == str(executionId)
    assert identifiers["questionKey"] == str(executionId)
    assert identifiers["executionId"] == str(executionId)
    assert identifiers["runId"] == runId
    assert identifiers["feedbackId"] == caseRow["feedbackId"]
    assert identifiers["answerObjectKey"] == f"answer:{executionId}"
    assert identifiers["replayExecutionId"] == str(replayExecution)
    assert body["degradation"] == {
        "known": True,
        "degraded": True,
        "reasons": ["STATIC_DATASET_NO_REFRESH"],
    }
    assert [item["id"] for item in body["linkedIssues"]] == [issue.id]
    assert body["linkedIssues"][0]["ruleKey"] == "ANSWER_EVIDENCE_MISSING"
    assert body["navigation"]["originalExecutionId"] == str(executionId)
    assert body["navigation"]["qualityPath"] == "/data-quality?tab=governanceQuality"

    traceReplay = await client.get(
        f"{FEEDBACK_CASES_PATH}/{replayCaseId}/trace", headers=ADMIN_HEADERS
    )
    assert traceReplay.status_code == 200
    replayBody = traceReplay.json()
    assert replayBody["identifiers"]["sampleKey"] == str(executionId)
    assert replayBody["identifiers"]["executionId"] == str(replayExecution)
    assert replayBody["identifiers"]["runId"] == replayRunId
    assert replayBody["identifiers"]["replayOfCaseId"] == caseId
    assert replayBody["degradation"] == {
        "known": True,
        "degraded": False,
        "reasons": [],
    }

    # 拒绝样例：非 admin 403；不存在案件 404。
    denied = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}/trace", headers=VIEWER_HEADERS
    )
    assert denied.status_code == 403
    missing = await client.get(
        f"{FEEDBACK_CASES_PATH}/99999999/trace", headers=ADMIN_HEADERS
    )
    assert missing.status_code == 404

    _writeEvidence(
        "feedback-trace.json",
        json.dumps(
            {
                "protocolVersion": "ops01-feedback-trace/v1",
                "package": "D3 · OPS-01",
                "receiver": "B4 · GOV-01",
                "usableScope": {
                    "endpoints": [
                        f"GET {FEEDBACK_CASES_PATH}/{{caseId}}/trace",
                    ],
                    "auth": "admin-only（与其他反馈闭环读面一致）",
                    "content": "仅脱敏标识与标识级问题摘要；不含正文/备注原文",
                },
                "fields": {
                    "identifiers.sampleKey": "题目键（首次反馈执行号；重放沿用）",
                    "identifiers.executionId": "执行号",
                    "identifiers.runId": "应用运行号（ai_application_run.run_id；无则 null）",
                    "identifiers.answerObjectKey": "回答对象键 answer:<executionId>（与 GOV-01 object_key 同格式）",
                    "identifiers.replayOfCaseId": "重放案件指向原案件（新旧关联）",
                    "identifiers.replayExecutionId": "原案件登记的重放执行号（新旧关联）",
                    "linkedIssues[].id": "质量问题号（gov_quality_issue.id，按 answer 对象键回链）",
                },
                "successSample": body,
                "replaySample": {
                    "note": "同一题目的重放案件 trace（sampleKey 相同；replayOfCaseId 指向原案件）",
                    "originalTrace": body,
                    "replayTrace": replayBody,
                },
                "rejectionSamples": [
                    {
                        "request": f"GET {FEEDBACK_CASES_PATH}/{caseId}/trace",
                        "identity": "non-admin",
                        "status": denied.status_code,
                    },
                    {
                        "request": f"GET {FEEDBACK_CASES_PATH}/99999999/trace",
                        "identity": "admin",
                        "status": missing.status_code,
                    },
                ],
                "upstreamFeedbackIdentifiers": {
                    "chatCardProtocolVersion": "chat01-card/v2",
                    "answerRunContractVersion": "int04-run-contract-v1",
                    "note": "反馈挂在 executionId；runId 用于跨 A1 运行追踪",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
    )


# ---------------------------------------------------------------------------
# V1.5.2 第二批 · R11（应用运营）：事件字段、重复读取不增计、重放新旧关联
# ---------------------------------------------------------------------------


async def test_R11_应用事件字段与重复读取不增计_重放保留新旧关联(
    client, dbSession, monkeypatch
):
    """R11：消费 APP-02 关联键（appKey/versionNo/sessionId/runId/executionId）。

    - 同一回答 2 次模型调用、反馈重试重复提交、一次修复重放分别对账；
    - 重复读取（模拟页面重复渲染 / 会话恢复）不增计运行、不新增运行行；
    - 重放案件与原案件双向关联（同 sampleKey + replayOfCaseId / replayExecutionId）；
    - 非授权 / 撤权身份不能触发重放或读取对比（不暴露旧行）。
    """
    _enableOps(monkeypatch)
    original = uuid.uuid4()
    replay = uuid.uuid4()
    sessionId = "s-r11-1"
    await _seedExecution(
        dbSession,
        executionId=original,
        sessionId=sessionId,
        userId="ops-r11",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=2,
        tokensPerCall=100,
    )
    originalRunId = await _seedAppRun(
        dbSession,
        executionId=original,
        userId="ops-r11",
        degradation={"known": True, "degraded": False, "reasons": []},
        sessionId=sessionId,
    )
    await _seedExecution(
        dbSession,
        executionId=replay,
        sessionId=sessionId,
        userId="ops-r11",
        sql="SELECT 1",
        semanticReleaseId=None,
        calls=1,
        tokensPerCall=100,
        modelName="m-2",
    )
    replayRunId = await _seedAppRun(
        dbSession,
        executionId=replay,
        userId="ops-r11",
        degradation={"known": True, "degraded": False, "reasons": []},
        sessionId=sessionId,
    )

    # A2 真实反馈入口：缺 executionId ⇒ 422（事件字段拒绝样例）；
    # 同一回答反馈重试（重复提交两条）⇒ 导入只建 1 案、不重复累计。
    invalid = await client.post(
        "/api/v1/answer-feedback",
        headers=VIEWER_HEADERS,
        json={"rating": "down"},
    )
    assert invalid.status_code == 422
    for _ in range(2):
        submitted = await client.post(
            "/api/v1/answer-feedback",
            headers=VIEWER_HEADERS,
            json={
                "executionId": str(original),
                "sessionId": sessionId,
                "rating": "down",
                "reasonCode": "WRONG_METRIC",
            },
        )
        assert submitted.status_code == 201

    firstIngest = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert firstIngest.json()["created"] == 1
    assert firstIngest.json()["skipped"] == 1
    secondIngest = await client.post(FEEDBACK_INGEST_PATH, headers=ADMIN_HEADERS, json={})
    assert secondIngest.json()["scanned"] == 0
    cases = await client.get(FEEDBACK_CASES_PATH, headers=ADMIN_HEADERS)
    assert cases.json()["total"] == 1
    caseId = cases.json()["rows"][0]["id"]

    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "SQL_MAPPING", "ownerPackage": "B-语义线"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )
    replayed = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=ADMIN_HEADERS,
        json={"executionId": str(replay), "note": "修复后重测"},
    )
    assert replayed.status_code == 200
    replayCaseId = replayed.json()["replay"]["id"]
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{replayCaseId}/attribution",
        headers=ADMIN_HEADERS,
        json={"attribution": "SQL_MAPPING"},
    )
    await client.post(
        f"{FEEDBACK_CASES_PATH}/{replayCaseId}/approval",
        headers=ADMIN_HEADERS,
        json={"approved": True},
    )

    # 重复读取（模拟页面重复渲染 / 会话恢复）：两次结果完全一致，不增计运行。
    runCountBefore = int(
        (
            await dbSession.execute(
                select(func.count()).select_from(AiApplicationRun)
            )
        ).scalar()
        or 0
    )
    summaries = [
        (await client.get(SUMMARY_PATH, headers=ADMIN_HEADERS)).json()
        for _ in range(2)
    ]
    details = [
        (await client.get(EXECUTIONS_PATH, headers=ADMIN_HEADERS)).json()
        for _ in range(2)
    ]
    exports = [
        (await client.get(EXPORT_PATH, headers=ADMIN_HEADERS)).text
        for _ in range(2)
    ]
    runCountAfter = int(
        (
            await dbSession.execute(
                select(func.count()).select_from(AiApplicationRun)
            )
        ).scalar()
        or 0
    )
    assert runCountBefore == runCountAfter == 2
    assert summaries[0]["executionCount"] == summaries[1]["executionCount"] == 2
    for groups in (summaries[0]["groups"], summaries[1]["groups"]):
        assert _metric(groups, "questionCount")["value"] == 2.0
        assert _metric(groups, "modelCallCount")["value"] == 3.0
        assert _metric(groups, "totalTokens")["value"] == 300.0
        assert _metric(groups, "degradedCount")["value"] == 0.0
        assert _metric(groups, "degradationKnownCount")["value"] == 2.0
        assert _metric(groups, "degradationUnknownCount")["value"] == 0.0
    assert details[0]["rows"] == details[1]["rows"]
    assert exports[0] == exports[1]
    assert "runId" in exports[0].splitlines()[1]
    rows = {row["executionId"]: row for row in details[0]["rows"]}
    assert rows[str(original)]["runId"] == originalRunId
    assert rows[str(replay)]["runId"] == replayRunId
    for executionId in (str(original), str(replay)):
        row = rows[executionId]
        assert row["appKey"].startswith("deg-")
        assert row["versionNo"] == 1
        assert row["sessionId"] == sessionId
        assert row["classification"] == "ANSWERED"

    # 正式分母按唯一题数：两个案件都批准仍只算 1 题（重放不重复入题）。
    official = await client.get(OFFICIAL_SAMPLES_PATH, headers=ADMIN_HEADERS)
    assert official.json() == {
        "approvedCaseCount": 2,
        "officialSampleCount": 1,
        "pendingCaseCount": 0,
    }

    # 重放保留新旧关联（trace 双向 + 版本对比）。
    originalTrace = (
        await client.get(f"{FEEDBACK_CASES_PATH}/{caseId}/trace", headers=ADMIN_HEADERS)
    ).json()
    replayTrace = (
        await client.get(
            f"{FEEDBACK_CASES_PATH}/{replayCaseId}/trace", headers=ADMIN_HEADERS
        )
    ).json()
    assert originalTrace["identifiers"]["replayExecutionId"] == str(replay)
    assert replayTrace["identifiers"]["replayOfCaseId"] == caseId
    assert replayTrace["identifiers"]["sampleKey"] == originalTrace["identifiers"]["sampleKey"]
    assert replayTrace["identifiers"]["runId"] == replayRunId
    comparison = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}/comparison", headers=ADMIN_HEADERS
    )
    assert comparison.status_code == 200
    comparisonBody = comparison.json()
    assert comparisonBody["before"]["runId"] == originalRunId
    assert comparisonBody["after"]["runId"] == replayRunId
    assert comparisonBody["delta"]["modelCallCount"] == -1
    assert comparisonBody["delta"]["totalTokens"] == -100

    # 非授权身份不能重放 / 读对比（不暴露旧行）。
    viewerReplay = await client.post(
        f"{FEEDBACK_CASES_PATH}/{caseId}/replay",
        headers=VIEWER_HEADERS,
        json={"executionId": str(replay)},
    )
    assert viewerReplay.status_code == 403
    viewerComparison = await client.get(
        f"{FEEDBACK_CASES_PATH}/{caseId}/comparison", headers=VIEWER_HEADERS
    )
    assert viewerComparison.status_code == 403

    _writeEvidence(
        "app-event-fields.json",
        json.dumps(
            {
                "protocolVersion": "ops01-app-event-fields/v1",
                "package": "D3 · OPS-01 · R11 应用运营",
                "consumers": ["B4 · GOV-01", "A5 · INT-03", "D1/D2"],
                "fields": {
                    "appKey": "应用稳定键（ai_application_run.app_key / APP-02 RunRead.appKey）",
                    "versionNo": "应用版本号（ai_application_run.version_no / RunRead.versionNo）",
                    "sessionId": "会话号（session_message.session_id / ai_application_run.session_id）",
                    "runId": "应用运行号（ai_application_run.run_id / APP-02 RunRead.runId；无则 null）",
                    "executionId": "执行号（questionCount 去重键）",
                    "degradation": "执行侧显式降级 {degraded, reasons, known}（A1/A3 runContract.degradation）",
                    "modelCallCount / totalTokens / totalCost": "按 session_token_usage 每次真实调用逐次计量",
                    "classification": "ANSWERED / DEGRADED / NO_ANSWER / CANCELLED / REJECTED / UNKNOWN（互斥）",
                },
                "dedupe": {
                    "questionCount": "COUNT(DISTINCT execution_id)",
                    "tokensCost": "每次真实模型调用一行（session_token_usage）逐次累加",
                    "feedback": "按 execution_id 去重（重复提交不重复建案；scanned 不再重复）",
                    "officialDenominator": "DISTINCT sample_key（仅 APPROVED；重放不重复入题）",
                },
                "boundaries": [
                    "不在首页重复采集用量；不建设应用会话存储（APP-02 负责会话，OPS-01 只读聚合）",
                    "重复渲染 / 会话恢复只读（不写运行 / 用量）；重复读取不增计运行",
                    "重放保留新旧关联（同一 sampleKey + replayOfCaseId / replayExecutionId）",
                    "P1 应用运营统计单列；真实真值接 A3 R1/R2 待联",
                ],
                "successSample": {
                    "executions": [
                        {
                            "executionId": str(original),
                            "runId": originalRunId,
                            "appKey": rows[str(original)]["appKey"],
                            "versionNo": 1,
                            "sessionId": sessionId,
                            "classification": rows[str(original)]["classification"],
                            "modelCallCount": rows[str(original)]["modelCallCount"],
                            "totalTokens": rows[str(original)]["totalTokens"],
                            "degradationKnown": rows[str(original)]["degradationKnown"],
                        },
                        {
                            "executionId": str(replay),
                            "runId": replayRunId,
                            "appKey": rows[str(replay)]["appKey"],
                            "versionNo": 1,
                            "sessionId": sessionId,
                            "classification": rows[str(replay)]["classification"],
                            "modelCallCount": rows[str(replay)]["modelCallCount"],
                            "totalTokens": rows[str(replay)]["totalTokens"],
                            "degradationKnown": rows[str(replay)]["degradationKnown"],
                        },
                    ],
                    "summary": {
                        "executionCount": 2,
                        "questionCount": 2.0,
                        "modelCallCount": 3.0,
                        "totalTokens": 300.0,
                    },
                },
                "replaySample": {
                    "originalCaseId": caseId,
                    "replayCaseId": replayCaseId,
                    "sampleKey": replayTrace["identifiers"]["sampleKey"],
                    "replayOfCaseId": replayTrace["identifiers"]["replayOfCaseId"],
                    "replayExecutionId": originalTrace["identifiers"]["replayExecutionId"],
                    "comparisonDelta": comparisonBody["delta"],
                },
                "rejectionSamples": [
                    {
                        "request": "POST /api/v1/answer-feedback",
                        "payload": "缺 executionId",
                        "status": invalid.status_code,
                    },
                    {
                        "request": f"POST {FEEDBACK_CASES_PATH}/{caseId}/replay",
                        "identity": "non-admin",
                        "status": viewerReplay.status_code,
                    },
                    {
                        "request": f"GET {FEEDBACK_CASES_PATH}/{caseId}/comparison",
                        "identity": "non-admin",
                        "status": viewerComparison.status_code,
                    },
                ],
                "observation": {
                    "repeatedReads": 2,
                    "runRowsBefore": runCountBefore,
                    "runRowsAfter": runCountAfter,
                    "officialSamples": official.json(),
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
    )
