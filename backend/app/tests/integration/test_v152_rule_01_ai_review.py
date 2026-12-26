"""V1.5.2 B2 · RULE-01 Δ · AI 规则候选 → 人工审阅 → 规则版本（真实 PG + 完整 API 链路）。

覆盖任务书 §4 / §3 的本轮增量：

- Δ/T03：C4 `RULE` 候选转人工审阅 —— **只生成 DRAFT 规则版本**；
  候选 ID / 来源 / 输入版本 / 审批结果关联到规则版本；候选不自动执行；
- C04/C07：未获准候选不改变执行（旧行为）；权限不足 / 缺来源 / 非法定义拒绝；
- C05/T04：两实例一热一冷切换阈值、触发同级冲突、重放旧题并恢复；命中一致；
- C06：回退恢复原命中解释（版本切换与失效缓存）；
- C09：候选带入的同优先级相反结论阻止发布、保留两条规则来源、外部写为零。

真值锚点：固定工厂当地日期 **2026-12-14**、单位件；D1–D7 取自任务书。
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import os
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiApplicationDatasetRow
from app.domain.business_rule_models import BusinessRuleSet, BusinessRuleTrialRun
from app.domain.models import AuditOutbox
from app.domain.ontology_modeling_models import (
    CANDIDATE_STATUS_INVALID,
    CANDIDATE_TYPE_OBJECT,
    CANDIDATE_TYPE_RULE,
    EVENT_ACCEPTED,
    ModelingCandidate,
    ModelingCandidateEvent,
    ModelingRun,
)
from app.services.ai_application_query import _evaluateOverdue
from app.services.business_rule.procurement_rules import (
    OUTCOME_DUE_TODAY,
    OUTCOME_OVERDUE,
    PROCUREMENT_RULE_CODE,
    PROCUREMENT_RULE_TEMPLATE,
    buildProcurementFacts,
)
from app.services.business_rule.rule_evaluator import evaluate
from app.services.business_rule.rule_registry import (
    NOTIFY_CHANNEL,
    BusinessRuleRegistry,
    business_rule_registry,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/business-rules"
DATASET = "rule01_procurement"
FIXED_TODAY = date(2026, 12, 14)
PROTOCOL_VERSION = "v152-rule01/1.0"

AUTHOR = {"X-User-Id": "rule01-author"}
APPROVER = {"X-User-Id": "rule01-approver"}
ADMIN = {"X-User-Id": "rule01-admin"}
READER = {"X-User-Id": "rule01-reader", "X-User-Roles": "user"}

_NOTIFIER_CONNECTIONS: list[Any] = []

#: D1–D7 真值（与 V1.5.1 RULE-01 同一份任务书样本）。
ORDERS: tuple[dict[str, Any], ...] = (
    {"org": "A", "poNo": "PO01", "poLine": "10", "supplierCode": "甲",
     "expectedDate": "2026-12-13", "orderQty": 100, "orderStatus": "OPEN",
     "receipts": [{"qty": 40}, {"qty": 30}]},
    {"org": "A", "poNo": "PO01", "poLine": "20", "supplierCode": "甲",
     "expectedDate": "2026-12-14", "orderQty": 50, "orderStatus": "OPEN",
     "receipts": [{"qty": 10}]},
    {"org": "A", "poNo": "PO02", "poLine": "10", "supplierCode": "乙",
     "expectedDate": "2026-12-12", "orderQty": 60, "orderStatus": "OPEN",
     "receipts": [{"qty": 60}]},
    {"org": "A", "poNo": "PO03", "poLine": "10", "supplierCode": "乙",
     "expectedDate": None, "orderQty": 20, "orderStatus": "OPEN", "receipts": []},
    {"org": "B", "poNo": "PO01", "poLine": "10", "supplierCode": "甲",
     "expectedDate": "2026-12-12", "orderQty": 100, "orderStatus": "OPEN",
     "receipts": [{"qty": 20}]},
    {"org": "A", "poNo": "PO04", "poLine": "10", "supplierCode": "乙",
     "expectedDate": "2026-12-11", "orderQty": 80, "orderStatus": "OPEN",
     "receipts": [{"qty": 60}, {"qty": -10}]},
    {"org": "A", "poNo": "PO05", "poLine": "10", "supplierCode": "乙",
     "expectedDate": "2026-12-10", "orderQty": 20, "orderStatus": "CLOSED",
     "receipts": []},
)

DEFAULT_SOURCES = (
    {"kind": "table", "sourceId": 1, "tableName": "T_PO"},
    {"kind": "column", "sourceId": 1, "tableName": "T_PO", "columnName": "EXPECTED_DATE"},
)


@pytest.fixture(autouse=True)
async def _ruleIsolation():
    business_rule_registry.invalidate(None)
    yield
    business_rule_registry.invalidate(None)
    while _NOTIFIER_CONNECTIONS:
        conn = _NOTIFIER_CONNECTIONS.pop()
        with contextlib.suppress(Exception):
            await conn.close()


def _definition(code: str = PROCUREMENT_RULE_CODE, *, threshold: int | None = None) -> dict[str, Any]:
    """合法规则定义（可改逾期阈值）。"""
    table = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    table["code"] = code
    if threshold is not None:
        for row in table["rows"]:
            if row["rowId"] == "overdue":
                for condition in row["whenAll"]:
                    if condition["field"] == "openQty":
                        condition["value"] = threshold
    return table


def _conflictDefinition(code: str) -> dict[str, Any]:
    """同优先级相反结论的冲突样例。"""
    table = _definition(code)
    table["rows"].append(
        {
            "rowId": "overdue-alt",
            "priority": 30,
            "whenAll": [
                {"field": "authoritativeOutcome", "operator": "eq", "value": "OVERDUE"},
                {"field": "openQty", "operator": "gt", "value": 0},
            ],
            "conclusion": "NORMAL_OPEN",
            "severity": "LOW",
            "explanation": "与 overdue 同优先级但结论相反",
        }
    )
    return table


def _rulePayload(definition: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    payload = {
        "ruleCode": definition["code"],
        "ruleName": definition["name"],
        "domain": definition["domain"],
        "definition": definition,
        "description": "AI 规则候选：人工审阅后经四眼审批与发布生效",
    }
    payload.update(overrides)
    return payload


async def _seedCandidate(
    dbSession: AsyncSession,
    *,
    scopeKey: str,
    definition: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    candidateType: str = CANDIDATE_TYPE_RULE,
    status: str = "PROPOSED",
    sourceRefs: list[dict[str, Any]] | None = None,
    targetKey: str | None = None,
) -> int:
    """种一条建模运行 + 候选（Arrange；动作仍全部走 HTTP）。"""
    run = ModelingRun(
        scope_key=scopeKey,
        status="SUCCEEDED",
        source_ids=[1],
        table_names=["T_PO"],
        document_ids=[],
        model_version="fake-model-v1",
        prompt_version="ont08-modeling-v2",
        prompt_tokens=120,
        completion_tokens=45,
        cost=Decimal("0"),
        elapsed_ms=10,
        created_by="rule01-modeler",
    )
    dbSession.add(run)
    await dbSession.flush()
    if payload is None:
        table = definition if definition is not None else _definition()
        payload = _rulePayload(table)
    candidate = ModelingCandidate(
        run_id=run.id,
        scope_key=scopeKey,
        candidate_type=candidateType,
        target_key=targetKey or f"rule:{payload.get('ruleCode') or 'X'}",
        payload=payload,
        reason="从授权表结构抽取的规则方案",
        source_refs=list(DEFAULT_SOURCES if sourceRefs is None else sourceRefs),
        conflicts=[],
        similar_objects=[],
        confidence=Decimal("0.900"),
        status=status,
        invalid_reason="缺来源" if status == CANDIDATE_STATUS_INVALID else None,
        revision_count=1,
    )
    dbSession.add(candidate)
    await dbSession.flush()
    dbSession.add(
        ModelingCandidateEvent(
            candidate_id=candidate.id,
            action="PROPOSED",
            actor="rule01-modeler",
            note="候选提出",
            snapshot={"targetKey": candidate.target_key},
        )
    )
    await dbSession.commit()
    return candidate.id


async def _seedDataset(dbSession: AsyncSession) -> None:
    for order in ORDERS:
        dbSession.add(
            AiApplicationDatasetRow(
                dataset_key=DATASET,
                org_code=str(order["org"]),
                row_key=f"{order['org']}:{order['poNo']}:{order['poLine']}",
                payload={
                    "orgCode": order["org"],
                    "poNo": order["poNo"],
                    "poLine": order["poLine"],
                    "supplierCode": order["supplierCode"],
                    "expectedDate": order["expectedDate"],
                    "orderQty": order["orderQty"],
                    "orderStatus": order["orderStatus"],
                    "unit": "件",
                    "receipts": copy.deepcopy(order["receipts"]),
                },
                created_by="rule01",
            )
        )
    await dbSession.commit()


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


async def _facts(dbSession: AsyncSession, *, orgs: list[str]):
    rows = (
        await dbSession.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == DATASET,
                AiApplicationDatasetRow.org_code.in_(orgs),
            )
        )
    ).scalars().all()
    sourceRows = [{"rowKey": row.row_key, **dict(row.payload or {})} for row in rows]
    caliber = _evaluateOverdue(
        None,
        {"defaultAsOfDate": "2026-12-14", "closedStatuses": ["CLOSED", "已关闭"]},
        list(rows),
        {},
        {"asOfDate": "2026-12-14"},
        orgs,
    )
    return buildProcurementFacts(
        sourceRows, asOfDate=FIXED_TODAY, caliber=caliber
    )


def _jsonFacts(facts) -> list[dict[str, Any]]:
    return [
        {"factId": fact.factId,
         "fields": {key: _plain(value) for key, value in fact.fields.items()}}
        for fact in facts
    ]


async def _evaluate(
    client: AsyncClient,
    facts,
    *,
    version: int | None = None,
    code: str = PROCUREMENT_RULE_CODE,
) -> list[dict[str, Any]]:
    response = await client.post(
        f"{BASE}/{code}/evaluate",
        headers=READER,
        json={"version": version, "facts": _jsonFacts(facts)},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _intake(client: AsyncClient, candidateId: int, *, headers: dict[str, str] = AUTHOR):
    return await client.post(
        f"{BASE}/from-candidate/{candidateId}", headers=headers, json={}
    )


async def _intakeAndPublish(
    client: AsyncClient, candidateId: int, *, retireFirst: bool = False, code: str = PROCUREMENT_RULE_CODE
) -> dict[str, Any]:
    created = await _intake(client, candidateId)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{code}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    if retireFirst:
        retired = await client.post(f"{BASE}/{code}/retire", headers=ADMIN)
        assert retired.status_code == 200, retired.text
    published = await client.post(
        f"{BASE}/{code}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 200, published.text
    return published.json()


def _overdueTotals(results: list[dict[str, Any]]) -> tuple[int, Decimal]:
    lines = 0
    qty = Decimal(0)
    for item in results:
        if item["conclusion"] != OUTCOME_OVERDUE:
            continue
        lines += 1
        for trace in (item.get("hit") or {}).get("traces", []):
            if trace["field"] == "openQty":
                qty += Decimal(str(trace["actual"]))
    return lines, qty


async def _datasetCount(dbSession: AsyncSession) -> int:
    return (
        await dbSession.execute(select(func.count()).select_from(AiApplicationDatasetRow))
    ).scalar_one()


async def _openNotifier() -> list[str]:
    import asyncpg

    url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/"
        "qa_metadata_test_v152_rule01",
    )
    dsn = url.replace("postgresql+asyncpg://", "postgresql://")
    received: list[str] = []
    conn = await asyncpg.connect(dsn)
    await conn.add_listener(
        NOTIFY_CHANNEL,
        lambda _c, _pid, _ch, payload: received.append(payload),
    )
    _NOTIFIER_CONNECTIONS.append(conn)
    return received


async def _waitNotify(received: list[str], *, expectVersion: int) -> dict[str, Any]:
    for _ in range(60):
        for item in reversed(received):
            payload = json.loads(item)
            if payload.get("version") == expectVersion:
                return payload
        await asyncio.sleep(0.1)
    raise AssertionError(f"未收到 version={expectVersion} 的失效通知：{received}")


# ---------------------------------------------------------------------------
# Δ / T03 · 候选转审阅 + 追踪（候选 ID / 来源 / 输入版本 / 审批结果）
# ---------------------------------------------------------------------------


async def test_delta_candidate_review_creates_draft_with_trace(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    beforeRows = await _datasetCount(dbSession)
    candidateId = await _seedCandidate(dbSession, scopeKey="scope-rule-review-v1")

    denied = await _intake(client, candidateId, headers=READER)
    assert denied.status_code == 403, denied.text

    created = await _intake(client, candidateId)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["protocolVersion"] == PROTOCOL_VERSION
    assert body["candidateId"] == candidateId
    assert body["draftRef"] == f"rule:{PROCUREMENT_RULE_CODE}@1"
    assert body["rule"]["status"] == "DRAFT"
    assert body["rule"]["version"] == 1

    # 四眼：创建人不得自己审批（审批结果与规则版本绑定）
    selfApprove = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=AUTHOR
    )
    assert selfApprove.status_code == 409, selfApprove.text

    # 候选侧追踪：ACCEPTED + draft_ref + 事件流水（快照含 reviewLink）
    candidate = await dbSession.get(ModelingCandidate, candidateId)
    assert candidate.status == "ACCEPTED"
    assert candidate.draft_ref == f"rule:{PROCUREMENT_RULE_CODE}@1"
    assert candidate.decided_by == AUTHOR["X-User-Id"]
    events = (
        await dbSession.execute(
            select(ModelingCandidateEvent)
            .where(ModelingCandidateEvent.candidate_id == candidateId)
            .order_by(ModelingCandidateEvent.id)
        )
    ).scalars().all()
    accepted = [event for event in events if event.action == EVENT_ACCEPTED]
    assert len(accepted) == 1
    link = (accepted[0].snapshot or {}).get("reviewLink") or {}
    assert link["candidateId"] == candidateId
    assert link["sourceRefs"] == list(DEFAULT_SOURCES)
    assert link["inputVersion"]["runId"] == candidate.run_id
    assert link["inputVersion"]["modelVersion"] == "fake-model-v1"

    # 无生效版、无业务写入（只生成 DRAFT，不自动发布/执行）
    rows = (await dbSession.execute(select(BusinessRuleSet))).scalars().all()
    assert [(row.code, row.version, row.status) for row in rows] == [
        (PROCUREMENT_RULE_CODE, 1, "DRAFT")
    ]
    assert await _datasetCount(dbSession) == beforeRows
    noPublished = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/evaluate",
        headers=READER,
        json={"facts": _jsonFacts(await _facts(dbSession, orgs=["A"]))},
    )
    assert noPublished.status_code == 404, noPublished.text

    # 审阅读面限 admin；返回规则版本 + 候选溯源 + 审批结果 + 行级命中原因
    assert (await client.get(f"{BASE}/{PROCUREMENT_RULE_CODE}/review", headers=READER)).status_code == 403
    review = await client.get(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/review", headers=ADMIN
    )
    assert review.status_code == 200, review.text
    reviewBody = review.json()
    assert reviewBody["status"] == "DRAFT"
    assert reviewBody["reviewLink"]["candidateId"] == candidateId
    assert reviewBody["reviewLink"]["sourceRefs"] == list(DEFAULT_SOURCES)
    assert reviewBody["reviewLink"]["inputVersion"]["scopeKey"] == "scope-rule-review-v1"
    assert reviewBody["approvedBy"] is None
    assert {row["rowId"] for row in reviewBody["hitReasons"]} >= {
        "overdue", "due-today", "settled", "missing-date-anomaly", "closed-excluded"
    }
    assert [event["action"] for event in reviewBody["candidateEvents"]] == [
        "PROPOSED", "ACCEPTED"
    ]

    # 获准清单（仅 PUBLISHED）此刻为空；普通用户 403
    assert (await client.get(f"{BASE}/approved", headers=READER)).status_code == 403
    approved = await client.get(f"{BASE}/approved", headers=ADMIN)
    assert approved.status_code == 200, approved.text
    assert approved.json() == []


# ---------------------------------------------------------------------------
# 拒绝样例（缺来源 / 类型不符 / INVALID / 缺定义 / 非法定义 / 编码不一致）
# ---------------------------------------------------------------------------


async def test_rejection_samples_for_candidate_intake(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    missing = await _intake(client, 999999)
    assert missing.status_code == 404, missing.text

    objectId = await _seedCandidate(
        dbSession,
        scopeKey="scope-reject-object",
        candidateType=CANDIDATE_TYPE_OBJECT,
        payload={"className": "PurOrder"},
        targetKey="class:PurOrder",
    )
    notRule = await _intake(client, objectId)
    assert notRule.status_code == 422, notRule.text
    assert notRule.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_RULE"

    invalidId = await _seedCandidate(
        dbSession,
        scopeKey="scope-reject-invalid",
        status=CANDIDATE_STATUS_INVALID,
        sourceRefs=[],
        definition=_definition(),
    )
    invalid = await _intake(client, invalidId)
    assert invalid.status_code == 409, invalid.text
    assert invalid.json()["details"]["code"] == "RULE_REVIEW_CANDIDATE_NOT_PENDING"

    noSourceId = await _seedCandidate(
        dbSession, scopeKey="scope-reject-source", sourceRefs=[]
    )
    noSource = await _intake(client, noSourceId)
    assert noSource.status_code == 422, noSource.text
    assert noSource.json()["details"]["code"] == "RULE_REVIEW_SOURCE_REQUIRED"

    noDefId = await _seedCandidate(
        dbSession,
        scopeKey="scope-reject-nodef",
        payload={"ruleCode": "NO_DEF_RULE", "ruleName": "无定义", "domain": "procurement"},
        targetKey="rule:NO_DEF_RULE",
    )
    noDef = await _intake(client, noDefId)
    assert noDef.status_code == 422, noDef.text
    assert noDef.json()["details"]["code"] == "RULE_REVIEW_DEFINITION_MISSING"

    badDef = _definition("BAD_FIELD_RULE")
    badDef["rows"][0]["whenAll"].append(
        {"field": "secretField", "operator": "eq", "value": "x"}
    )
    badDefId = await _seedCandidate(
        dbSession,
        scopeKey="scope-reject-field",
        definition=badDef,
    )
    rejected = await _intake(client, badDefId)
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["details"]["code"] == "RULE_REVIEW_DEFINITION_INVALID"
    codes = {issue["code"] for issue in rejected.json()["details"]["issues"]}
    assert "FIELD_NOT_AUTHORIZED" in codes

    mismatch = _definition("DEF_CODE")
    mismatchPayload = _rulePayload(mismatch, ruleCode="OTHER_CODE")
    mismatchId = await _seedCandidate(
        dbSession,
        scopeKey="scope-reject-mismatch",
        payload=mismatchPayload,
        targetKey="rule:OTHER_CODE",
    )
    mismatched = await _intake(client, mismatchId)
    assert mismatched.status_code == 422, mismatched.text
    assert mismatched.json()["details"]["code"] == "RULE_REVIEW_CODE_MISMATCH"

    count = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleSet))
    ).scalar_one()
    assert count == 0

    # 同 code 已有未发布草稿 ⇒ 409 RULE_REVIEW_DRAFT_EXISTS（候选仍保持 PROPOSED）
    firstId = await _seedCandidate(dbSession, scopeKey="scope-reject-dup-1")
    first = await _intake(client, firstId)
    assert first.status_code == 201, first.text
    duplicateId = await _seedCandidate(dbSession, scopeKey="scope-reject-dup-2")
    duplicate = await _intake(client, duplicateId)
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["details"]["code"] == "RULE_REVIEW_DRAFT_EXISTS"
    stillPending = await dbSession.get(ModelingCandidate, duplicateId)
    assert stillPending.status == "PROPOSED"


# ---------------------------------------------------------------------------
# C04 · 未获准候选不影响执行；获准切换后差异与来源可查、无业务写入
# ---------------------------------------------------------------------------


async def test_c04_unapproved_candidate_keeps_previous_behaviour(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    v1Id = await _seedCandidate(dbSession, scopeKey="scope-c04-v1")
    await _intakeAndPublish(client, v1Id)
    facts = await _facts(dbSession, orgs=["A"])
    beforeResults = await _evaluate(client, facts)
    assert _overdueTotals(beforeResults) == (2, Decimal(60))
    beforeRows = await _datasetCount(dbSession)

    # 新候选（改阈值 35）转审阅 ⇒ DRAFT 第 2 版，但**不改变执行**
    v2Id = await _seedCandidate(
        dbSession,
        scopeKey="scope-c04-v2",
        definition=_definition(PROCUREMENT_RULE_CODE, threshold=35),
    )
    draft = await _intake(client, v2Id)
    assert draft.status_code == 201, draft.text
    assert draft.json()["rule"]["version"] == 2
    assert await _evaluate(client, facts) == beforeResults
    approvedList = (await client.get(f"{BASE}/approved", headers=ADMIN)).json()
    assert [(item["code"], item["version"]) for item in approvedList] == [
        (PROCUREMENT_RULE_CODE, 1)
    ]

    # 审批后仍未发布 ⇒ 仍是旧行为
    approved = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER
    )
    assert approved.status_code == 200, approved.text
    assert await _evaluate(client, facts) == beforeResults

    # 下线 v1 ⇒ 发布 v2 ⇒ 新版本可见差异（重放旧题）
    retired = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN)
    assert retired.status_code == 200, retired.text
    published = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={})
    assert published.status_code == 200, published.text
    afterResults = await _evaluate(client, facts)
    assert _overdueTotals(afterResults) == (0, Decimal(0))
    trial = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/trial",
        headers=ADMIN,
        json={
            "version": 2,
            "compareVersion": 1,
            "snapshot": {"asOfDate": "2026-12-14", "facts": _jsonFacts(facts)},
        },
    )
    assert trial.status_code == 200, trial.text
    assert trial.json()["diff"]["changedCount"] >= 1
    hits = [item["hit"] for item in trial.json()["results"] if item["hit"]]
    assert any(
        trace["source"].startswith("procurement.caliber")
        for hit in hits
        for trace in hit["traces"]
    )
    # 无业务写入：数据集行数不变；只多 1 个规则版本与 1 条试算留痕
    assert await _datasetCount(dbSession) == beforeRows
    ruleCount = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleSet))
    ).scalar_one()
    assert ruleCount == 2
    trialCount = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleTrialRun))
    ).scalar_one()
    assert trialCount == 1


# ---------------------------------------------------------------------------
# C05 / T04 · 两实例一热一冷：切换阈值、通知、命中一致、不复用失效规则
# ---------------------------------------------------------------------------


async def test_c05_candidate_approved_version_converges_across_instances(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    received = await _openNotifier()
    await _seedDataset(dbSession)
    v1Id = await _seedCandidate(dbSession, scopeKey="scope-c05-v1")
    await _intakeAndPublish(client, v1Id)
    facts = await _facts(dbSession, orgs=["A"])
    byKey = {fact.factId: fact for fact in facts}

    hot = BusinessRuleRegistry()
    cold = BusinessRuleRegistry()
    await hot.warmUp(dbSession)
    assert hot.isReady() and not cold.isReady()
    hotV1 = hot.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    assert hotV1 is not None and hotV1.version == 1
    assert cold.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY) is None

    v1Results = {
        factId: evaluate(hotV1, byKey[factId].fields)
        for factId in ("A:PO01:10", "A:PO01:20", "A:PO04:10")
    }
    assert v1Results["A:PO01:10"].conclusion == OUTCOME_OVERDUE
    assert v1Results["A:PO01:20"].conclusion == OUTCOME_DUE_TODAY
    assert v1Results["A:PO04:10"].conclusion == OUTCOME_OVERDUE

    # 候选 v2（阈值 35）→ 审阅 → 审批 → 下线 v1 → 发布 v2
    v2Id = await _seedCandidate(
        dbSession,
        scopeKey="scope-c05-v2",
        definition=_definition(PROCUREMENT_RULE_CODE, threshold=35),
    )
    published = await _intakeAndPublish(client, v2Id, retireFirst=True)
    assert published["version"] == 2
    payload = await _waitNotify(received, expectVersion=2)
    assert payload["code"] == PROCUREMENT_RULE_CODE

    await hot.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    await cold.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    hotTable = hot.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    coldTable = cold.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    assert hotTable is not None and coldTable is not None
    assert hotTable.version == coldTable.version == 2
    # 失效版本不得留在缓存
    assert hot.getVersion(PROCUREMENT_RULE_CODE, 1) is None
    assert cold.getVersion(PROCUREMENT_RULE_CODE, 1) is None
    for factId in ("A:PO01:10", "A:PO04:10"):
        hotEval = evaluate(hotTable, byKey[factId].fields)
        coldEval = evaluate(coldTable, byKey[factId].fields)
        assert hotEval.toDict() == coldEval.toDict()
        assert hotEval.conclusion == "NO_MATCH"
    # API 默认求值也用 v2（一致）
    apiResults = await _evaluate(client, facts)
    assert _overdueTotals(apiResults) == (0, Decimal(0))
    assert {item["ruleVersion"] for item in apiResults} == {2}


# ---------------------------------------------------------------------------
# C06 · 回退恢复原命中解释（候选来源的规则版本同样适用）
# ---------------------------------------------------------------------------


async def test_c06_candidate_version_rollback_restores_hit(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    v1Id = await _seedCandidate(dbSession, scopeKey="scope-c06-v1")
    await _intakeAndPublish(client, v1Id)
    facts = await _facts(dbSession, orgs=["A"])
    before = await _evaluate(client, facts)
    beforeRows = await _datasetCount(dbSession)
    hot = BusinessRuleRegistry()
    cold = BusinessRuleRegistry()
    await hot.warmUp(dbSession)
    await cold.warmUp(dbSession)

    v2Id = await _seedCandidate(
        dbSession,
        scopeKey="scope-c06-v2",
        definition=_definition(PROCUREMENT_RULE_CODE, threshold=35),
    )
    await _intakeAndPublish(client, v2Id, retireFirst=True)
    assert await _evaluate(client, facts) != before

    rollback = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN)
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["version"] == 1
    await hot.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    await cold.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    hotTable = hot.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    coldTable = cold.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    assert hotTable.version == 1 and coldTable.version == 1
    assert hot.getVersion(PROCUREMENT_RULE_CODE, 2) is None
    assert cold.getVersion(PROCUREMENT_RULE_CODE, 2) is None
    byKey = {fact.factId: fact for fact in facts}
    for table in (hotTable, coldTable):
        restored = evaluate(table, byKey["A:PO01:10"].fields)
        assert restored.conclusion == OUTCOME_OVERDUE
        assert restored.hit.rowId == "overdue"

    after = await _evaluate(client, facts)
    assert after == before
    afterByKey = {item["factId"]: item for item in after}
    assert afterByKey["A:PO01:10"]["hit"]["rowId"] == "overdue"
    assert await _datasetCount(dbSession) == beforeRows
    transitions = {
        (row.payload or {}).get("transition")
        for row in (await dbSession.execute(select(AuditOutbox))).scalars().all()
        if row.entity_type == "business_rule_set"
    }
    assert {"DRAFT", "APPROVED", "PUBLISHED", "ARCHIVED", "ROLLBACK"} <= transitions


# ---------------------------------------------------------------------------
# C09 / T04 · 候选带入同优先级冲突：阻止发布、保留两条来源、外部写为零
# ---------------------------------------------------------------------------


async def test_c09_conflict_candidate_blocks_publish_and_retains_both_rows(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    beforeRows = await _datasetCount(dbSession)
    code = "PROCUREMENT_LINE_JUDGEMENT_CONFLICT"
    conflictId = await _seedCandidate(
        dbSession,
        scopeKey="scope-c09-conflict",
        definition=_conflictDefinition(code),
    )
    created = await _intake(client, conflictId)
    assert created.status_code == 201, created.text
    assert created.json()["rule"]["status"] == "DRAFT"
    assert created.json()["draftRef"] == f"rule:{code}@1"

    approved = await client.post(f"{BASE}/{code}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    published = await client.post(f"{BASE}/{code}/publish", headers=ADMIN, json={})
    assert published.status_code == 422, published.text
    issues = published.json()["details"]["issues"]
    conflicts = [issue for issue in issues if issue["code"] == "PRIORITY_CONFLICT"]
    assert conflicts, issues
    assert set(conflicts[0]["rowIds"]) == {"overdue", "overdue-alt"}

    rows = (
        await dbSession.execute(select(BusinessRuleSet).where(BusinessRuleSet.code == code))
    ).scalars().all()
    assert [(row.version, row.status) for row in rows] == [(1, "APPROVED")]
    review = await client.get(f"{BASE}/{code}/review", headers=ADMIN)
    assert review.status_code == 200, review.text
    reviewRows = {row["rowId"] for row in review.json()["hitReasons"]}
    assert {"overdue", "overdue-alt"} <= reviewRows
    assert review.json()["status"] == "APPROVED"
    assert review.json()["reviewLink"]["candidateId"] == conflictId
    # 外部写 / 业务写入为零（数据集行数不变；无 PUBLISHED 版本）
    assert await _datasetCount(dbSession) == beforeRows
    outboxTypes = {
        row.entity_type
        for row in (await dbSession.execute(select(AuditOutbox))).scalars().all()
    }
    assert outboxTypes <= {"business_rule_set"}
    approvedList = (await client.get(f"{BASE}/approved", headers=ADMIN)).json()
    assert all(item["code"] != code for item in approvedList)
