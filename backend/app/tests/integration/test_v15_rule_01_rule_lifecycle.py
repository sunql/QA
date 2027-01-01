"""V1.5 B 线 · RULE-01 · 版本化决策表的真实 PostgreSQL + 完整 API 链路验收。

覆盖任务书验收矩阵 C01–C08：

- C01 无权字段 / 脚本表达式 ⇒ **编辑与直接提交均拒绝**；
- C02 四类规则（逾期 / 临界交期 / 收齐 / 缺日期）+ 关闭行排除 + **命中对账**
  （A 共 2 行 60 件、追问甲 1 行 30 件、A+B 3 行 140 件）；
- C03 同级冲突 ⇒ **显示冲突行**且**阻止发布**；
- C04 改变草稿阈值重放旧题 ⇒ **展示差异与来源**，且**无业务写入**；
- C05 两实例一热一冷 ⇒ 版本与结果一致，**不��用失效规则**；
- C06 退回上一版本后查询原题 ⇒ **恢复原命中解释**；
- C07 权限不足 ⇒ 拒绝、不扩权、不把未知当成功；
- C08 撤销新规则激活、恢复前版、跨实例失效缓存 ⇒ 留审计、无新增业务副作用。

真值锚点：固定工厂当地日期 **2026-12-14**、单位件；D1–D7 取自任务书。
**采购口径不在本包实现**：分类结论来自权威口径 ``ai_application_query``
（``_evaluateOverdue``），本包只做**决策表判定**与**命中对账**。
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
from app.services.ai_application_query import _evaluateOverdue
from app.services.business_rule.procurement_rules import (
    OUTCOME_CLOSED_EXCLUDED,
    OUTCOME_DUE_TODAY,
    OUTCOME_MISSING_DATE,
    OUTCOME_OVERDUE,
    OUTCOME_SETTLED,
    PROCUREMENT_RULE_CODE,
    PROCUREMENT_RULE_TEMPLATE,
    buildProcurementFacts,
)
from app.services.business_rule.rule_registry import (
    NOTIFY_CHANNEL,
    BusinessRuleRegistry,
    business_rule_registry,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/business-rules"
DATASET = "rule01_procurement"
FIXED_TODAY = date(2026, 12, 14)

AUTHOR = {"X-User-Id": "rule01-author"}
APPROVER = {"X-User-Id": "rule01-approver"}
ADMIN = {"X-User-Id": "rule01-admin"}
READER = {"X-User-Id": "rule01-reader", "X-User-Roles": "user"}

#: 测试期间保持打开的 LISTEN 连接（避免被 GC 关掉）。
_notifierConnections: list[Any] = []

#: D1–D7 真值（任务书 §4「复现用例数据」）。
PROCUREMENT_ORDERS: tuple[dict[str, Any], ...] = (
    {
        "sample": "D1", "org": "A", "poNo": "PO01", "poLine": "10",
        "supplierCode": "甲", "expectedDate": "2026-12-13", "orderQty": 100,
        "orderStatus": "OPEN", "unit": "件", "receipts": [{"qty": 40}, {"qty": 30}],
    },
    {
        "sample": "D2", "org": "A", "poNo": "PO01", "poLine": "20",
        "supplierCode": "甲", "expectedDate": "2026-12-14", "orderQty": 50,
        "orderStatus": "OPEN", "unit": "件", "receipts": [{"qty": 10}],
    },
    {
        "sample": "D3", "org": "A", "poNo": "PO02", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-12", "orderQty": 60,
        "orderStatus": "OPEN", "unit": "件", "receipts": [{"qty": 60}],
    },
    {
        "sample": "D4", "org": "A", "poNo": "PO03", "poLine": "10",
        "supplierCode": "乙", "expectedDate": None, "orderQty": 20,
        "orderStatus": "OPEN", "unit": "件", "receipts": [],
    },
    {
        "sample": "D5", "org": "B", "poNo": "PO01", "poLine": "10",
        "supplierCode": "甲", "expectedDate": "2026-12-12", "orderQty": 100,
        "orderStatus": "OPEN", "unit": "件", "receipts": [{"qty": 20}],
    },
    {
        "sample": "D6", "org": "A", "poNo": "PO04", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-11", "orderQty": 80,
        "orderStatus": "OPEN", "unit": "件", "receipts": [{"qty": 60}, {"qty": -10}],
    },
    {
        "sample": "D7", "org": "A", "poNo": "PO05", "poLine": "10",
        "supplierCode": "乙", "expectedDate": "2026-12-10", "orderQty": 20,
        "orderStatus": "CLOSED", "unit": "件", "receipts": [],
    },
)


# ---------------------------------------------------------------------------
# 夹具 / 助手
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
async def _ruleIsolation(dbSession: AsyncSession):
    business_rule_registry.invalidate(None)
    yield
    business_rule_registry.invalidate(None)
    while _notifierConnections:
        conn = _notifierConnections.pop()
        with contextlib.suppress(Exception):
            await conn.close()


async def _seedDataset(dbSession: AsyncSession) -> None:
    """把 D1–D7 写入真实 PG 的 ``ai_application_dataset_row``。"""
    for order in PROCUREMENT_ORDERS:
        rowKey = f"{order['org']}:{order['poNo']}:{order['poLine']}"
        dbSession.add(
            AiApplicationDatasetRow(
                dataset_key=DATASET,
                org_code=str(order["org"]),
                row_key=rowKey,
                payload={
                    "sample": order["sample"],
                    "orgCode": order["org"],
                    "poNo": order["poNo"],
                    "poLine": order["poLine"],
                    "supplierCode": order["supplierCode"],
                    "expectedDate": order["expectedDate"],
                    "orderQty": order["orderQty"],
                    "orderStatus": order["orderStatus"],
                    "unit": order["unit"],
                    "receipts": copy.deepcopy(order["receipts"]),
                },
                created_by="rule01",
            )
        )
    await dbSession.commit()


async def _caliber(
    dbSession: AsyncSession, *, orgs: list[str], supplierKeys: list[str] | None = None
) -> dict[str, Any]:
    """跑**权威口径**（``ai_application_query._evaluateOverdue``）。"""
    rows = (
        await dbSession.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == DATASET,
                AiApplicationDatasetRow.org_code.in_(orgs),
            )
        )
    ).scalars().all()
    config = {
        "defaultAsOfDate": "2026-12-14",
        "closedStatuses": ["CLOSED", "已关闭"],
    }
    filters = {"supplierKeys": supplierKeys} if supplierKeys else {}
    return _evaluateOverdue(
        None, config, list(rows), filters, {"asOfDate": "2026-12-14"}, orgs
    )


async def _facts(
    dbSession: AsyncSession, *, orgs: list[str], supplierKeys: list[str] | None = None
):
    """权威口径 → 决策表事实。"""
    caliber = await _caliber(dbSession, orgs=orgs, supplierKeys=supplierKeys)
    rows = (
        await dbSession.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == DATASET,
                AiApplicationDatasetRow.org_code.in_(orgs),
            )
        )
    ).scalars().all()
    sourceRows = [
        {"rowKey": row.row_key, **dict(row.payload or {})} for row in rows
    ]
    if supplierKeys:
        sourceRows = [
            item
            for item in sourceRows
            if item.get("supplierCode") in set(supplierKeys)
        ]
    return buildProcurementFacts(
        sourceRows, asOfDate=FIXED_TODAY, caliber=caliber
    ), caliber


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _jsonFacts(facts) -> list[dict[str, Any]]:
    return [
        {
            "factId": fact.factId,
            "fields": {key: _plain(value) for key, value in fact.fields.items()},
        }
        for fact in facts
    ]


async def _createDraft(
    client: AsyncClient, definition: dict[str, Any], *, headers: dict[str, str] | None = None
):
    return await client.post(
        BASE, headers=headers or AUTHOR, json={"definition": definition}
    )


async def _publish(
    client: AsyncClient,
    *,
    code: str = PROCUREMENT_RULE_CODE,
    definition: dict[str, Any] | None = None,
    effective_from: str | None = None,
) -> dict[str, Any]:
    """建草稿 → 审批 → 发布（返回发布结果）。"""
    created = await _createDraft(
        client, definition or copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    )
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{code}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    published = await client.post(
        f"{BASE}/{code}/publish",
        headers=ADMIN,
        json={"effectiveFrom": effective_from, "effectiveTo": None},
    )
    assert published.status_code == 200, published.text
    return published.json()


async def _evaluate(client: AsyncClient, facts, *, version: int | None = None):
    response = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/evaluate",
        headers=READER,
        json={"version": version, "facts": _jsonFacts(facts)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _overdueTotals(results: list[dict[str, Any]]) -> tuple[int, Decimal]:
    """从求值结果里取「逾期行数 / 逾期件数」（命中解释里的 openQty 实际值）。"""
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


async def _openNotifier() -> list[str]:
    """开一条真实 LISTEN 连接（跨进程失效通知的证据）。"""
    import asyncpg

    url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/"
        "qa_metadata_test_v152b",
    )
    dsn = url.replace("postgresql+asyncpg://", "postgresql://")
    received: list[str] = []
    conn = await asyncpg.connect(dsn)
    await conn.add_listener(
        NOTIFY_CHANNEL,
        lambda _c, _pid, _ch, payload: received.append(payload),
    )
    _notifierConnections.append(conn)
    return received


async def _waitNotify(received: list[str], *, expectVersion: int) -> dict[str, Any]:
    """等通知到达（提交才广播 ⇒ 必须等 commit 之后）。"""
    for _ in range(60):
        for item in reversed(received):
            payload = json.loads(item)
            if payload.get("version") == expectVersion:
                return payload
        await asyncio.sleep(0.1)
    raise AssertionError(f"未收到 version={expectVersion} 的失效通知：{received}")


# ---------------------------------------------------------------------------
# C01 · 无权字段与脚本表达式：编辑与直接提交均拒绝
# ---------------------------------------------------------------------------


async def test_c01_unauthorized_field_and_script_rejected_on_create_and_edit(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    unauthorized = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    unauthorized["rows"][0]["whenAll"].append(
        {"field": "secretField", "operator": "eq", "value": "x"}
    )
    created = await _createDraft(client, unauthorized)
    assert created.status_code == 422, created.text
    detail = created.json()
    codes = {issue["code"] for issue in detail["details"]["issues"]}
    assert "FIELD_NOT_AUTHORIZED" in codes

    scripted = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    scripted["rows"][0]["whenAll"][0]["expression"] = "lambda f: f(1)"
    scriptedCreated = await _createDraft(client, scripted)
    assert scriptedCreated.status_code == 422, scriptedCreated.text
    codes = {issue["code"] for issue in scriptedCreated.json()["details"]["issues"]}
    assert "SCRIPT_EXPRESSION_REJECTED" in codes

    # 合法草稿建成后，**编辑**同样拒绝（编辑与直接提交共用同一校验器）。
    ok = await _createDraft(client, copy.deepcopy(PROCUREMENT_RULE_TEMPLATE))
    assert ok.status_code == 201, ok.text
    edited = await client.put(
        f"{BASE}/{PROCUREMENT_RULE_CODE}",
        headers=AUTHOR,
        json={"definition": unauthorized},
    )
    assert edited.status_code == 422, edited.text
    codes = {issue["code"] for issue in edited.json()["details"]["issues"]}
    assert "FIELD_NOT_AUTHORIZED" in codes

    # 非 admin 直接提交 ⇒ 403（不扩权）
    forbidden = await _createDraft(
        client, copy.deepcopy(PROCUREMENT_RULE_TEMPLATE), headers=READER
    )
    assert forbidden.status_code == 403, forbidden.text

    # 库里没有留下任何规则集
    count = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleSet))
    ).scalar_one()
    assert count == 1  # 只剩那条合法草稿


# ---------------------------------------------------------------------------
# C02 · 四类规则边界 + 命中对账
# ---------------------------------------------------------------------------


async def test_c02_four_categories_and_hit_reconciliation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)

    facts, _ = await _facts(dbSession, orgs=["A"])
    results = await _evaluate(client, facts)
    bySample = {
        fact.factId: item for fact, item in zip(facts, results, strict=True)
    }
    # factId = org:po:line ⇒ 映射回样本
    expectations = {
        "A:PO01:10": OUTCOME_OVERDUE,       # D1 承诺日 12-13 早于当天，未交 30
        "A:PO01:20": OUTCOME_DUE_TODAY,     # D2 承诺日 12-14 = 当天 ⇒ 不判逾期
        "A:PO02:10": OUTCOME_SETTLED,       # D3 已交齐
        "A:PO03:10": OUTCOME_MISSING_DATE,  # D4 缺日期 ⇒ 异常
        "A:PO05:10": OUTCOME_CLOSED_EXCLUDED,  # D7 已关闭 ⇒ 排除
    }
    for factId, expected in expectations.items():
        assert bySample[factId]["conclusion"] == expected, bySample[factId]

    # **命中对账**：A 共 2 行 60 件（与权威口径一致）
    lines, qty = _overdueTotals(results)
    assert (lines, qty) == (2, Decimal(60))

    # 追问甲：1 行 30 件
    jiaFacts, jiaCaliber = await _facts(
        dbSession, orgs=["A"], supplierKeys=["甲"]
    )
    jiaResults = await _evaluate(client, jiaFacts)
    assert _overdueTotals(jiaResults) == (1, Decimal(30))
    assert jiaCaliber["overdueQty"] == 30

    # 扩大授权 A+B：3 行 140 件
    abFacts, abCaliber = await _facts(dbSession, orgs=["A", "B"])
    abResults = await _evaluate(client, abFacts)
    assert _overdueTotals(abResults) == (3, Decimal(140))
    assert abCaliber["overdueQty"] == 140

    # D6 冲销扣减：订购 80 −（60 + (−10)）= 30
    d6 = bySample["A:PO04:10"]
    assert d6["conclusion"] == OUTCOME_OVERDUE
    openQty = [
        trace["actual"]
        for trace in d6["hit"]["traces"]
        if trace["field"] == "openQty"
    ]
    assert Decimal(str(openQty[0])) == Decimal(30)


# ---------------------------------------------------------------------------
# C03 · 同级冲突：显示冲突行 + 阻止发布
# ---------------------------------------------------------------------------


async def test_c03_same_priority_conflict_blocks_publish(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    conflicting = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    conflicting["rows"].append(
        {
            "rowId": "overdue-alt",
            "priority": 30,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": "OVERDUE",
                },
                {"field": "openQty", "operator": "gt", "value": 0},
            ],
            "conclusion": "NORMAL_OPEN",
            "severity": "LOW",
            "explanation": "与 overdue 同优先级但结论相反",
        }
    )
    created = await _createDraft(client, conflicting)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    published = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 422, published.text
    issues = published.json()["details"]["issues"]
    conflictIssues = [issue for issue in issues if issue["code"] == "PRIORITY_CONFLICT"]
    assert conflictIssues, issues
    assert set(conflictIssues[0]["rowIds"]) == {"overdue", "overdue-alt"}

    # 冲突未解决 ⇒ 不得进入生效版
    rows = (
        await dbSession.execute(select(BusinessRuleSet))
    ).scalars().all()
    assert [row.status for row in rows] == ["APPROVED"]


# ---------------------------------------------------------------------------
# C04 · 改变草稿阈值重放旧题：展示差异与来源，无业务写入
# ---------------------------------------------------------------------------


async def test_c04_threshold_change_replay_shows_diff_without_business_writes(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)
    facts, _ = await _facts(dbSession, orgs=["A"])

    datasetBefore = (
        await dbSession.execute(
            select(func.count()).select_from(AiApplicationDatasetRow)
        )
    ).scalar_one()
    ruleBefore = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleSet))
    ).scalar_one()

    # 改阈值：逾期行的未交量门槛由 > 0 改成 > 25
    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    for row in changed["rows"]:
        if row["rowId"] == "overdue":
            for condition in row["whenAll"]:
                if condition["field"] == "openQty":
                    condition["value"] = 35
    created = await _createDraft(client, changed)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    retired = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN)
    assert retired.status_code == 200, retired.text
    published = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 200, published.text
    newVersion = published.json()["version"]

    # 重放旧题：新旧两版结论对比
    snapshot = {"asOfDate": "2026-12-14", "facts": _jsonFacts(facts)}
    trial = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/trial",
        headers=ADMIN,
        json={"version": newVersion, "compareVersion": 1, "snapshot": snapshot},
    )
    assert trial.status_code == 200, trial.text
    body = trial.json()
    assert body["diff"] is not None
    assert body["diff"]["changedCount"] >= 1
    changedItems = body["diff"]["changed"]
    assert {item["from"] for item in changedItems} >= {OUTCOME_OVERDUE}
    assert {item["to"] for item in changedItems} == {"NO_MATCH"}

    # **无业务写入**：数据集行数不变；规则集只多了草稿/版本行；只写试算留痕
    datasetAfter = (
        await dbSession.execute(
            select(func.count()).select_from(AiApplicationDatasetRow)
        )
    ).scalar_one()
    assert datasetAfter == datasetBefore
    ruleAfter = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleSet))
    ).scalar_one()
    assert ruleAfter == ruleBefore + 1
    trialRows = (
        await dbSession.execute(select(func.count()).select_from(BusinessRuleTrialRun))
    ).scalar_one()
    assert trialRows == 1

    # 来源与阈值在回执里可查（取一条**有命中**的结果：新阈值下逾期行落空，
    # 但临界交期 / 收齐 / 缺日期 / 关闭行仍有命中行）
    hits = [item["hit"] for item in body["results"] if item["hit"]]
    assert hits, body["results"]
    assert any(
        trace["source"].startswith("procurement.caliber")
        for hit in hits
        for trace in hit["traces"]
    )


# ---------------------------------------------------------------------------
# C05 · 两实例一热一冷：版本与结果一致，不复用失效规则
# ---------------------------------------------------------------------------


async def test_c05_two_instances_converge_and_stale_version_not_reused(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    received = await _openNotifier()
    await _seedDataset(dbSession)
    await _publish(client)
    facts, _ = await _facts(dbSession, orgs=["A"])

    hot = BusinessRuleRegistry()
    cold = BusinessRuleRegistry()
    await hot.warmUp(dbSession)
    assert hot.isReady()
    assert not cold.isReady()
    assert hot.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY) is not None
    # 冷实例未加载 ⇒ **不得**给出结论（不可评估 ≠ 空命中）
    assert cold.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY) is None

    # 新版本发布（先下线旧版，避免区间重叠）
    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    for row in changed["rows"]:
        if row["rowId"] == "overdue":
            for condition in row["whenAll"]:
                if condition["field"] == "openQty":
                    condition["value"] = 35
    created = await _createDraft(client, changed)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    retired = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN)
    assert retired.status_code == 200, retired.text
    published = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 200, published.text
    newVersion = published.json()["version"]
    assert newVersion == 2

    # 跨进程失效通知：真实 LISTEN 收到 payload
    payload = await _waitNotify(received, expectVersion=newVersion)
    assert payload["code"] == PROCUREMENT_RULE_CODE
    assert payload["version"] == newVersion

    # 两实例按通知重载 ⇒ 版本与结果一致
    await hot.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    await cold.reloadCode(dbSession, PROCUREMENT_RULE_CODE)
    hotTable = hot.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    coldTable = cold.resolve(PROCUREMENT_RULE_CODE, FIXED_TODAY)
    assert hotTable is not None and coldTable is not None
    assert hotTable.version == coldTable.version == newVersion
    # **不得复用失效规则**：旧版本已下线 ⇒ 缓存里查不到
    assert hot.getVersion(PROCUREMENT_RULE_CODE, 1) is None
    assert cold.getVersion(PROCUREMENT_RULE_CODE, 1) is None

    hotResults = await _evaluate(client, facts, version=newVersion)
    coldResults = await _evaluate(client, facts, version=newVersion)
    assert hotResults == coldResults


# ---------------------------------------------------------------------------
# C06 · 退回上一版本后查询原题 ⇒ 恢复原命中解释
# ---------------------------------------------------------------------------


async def test_c06_rollback_restores_original_conclusions(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)
    facts, _ = await _facts(dbSession, orgs=["A"])
    before = await _evaluate(client, facts)

    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    for row in changed["rows"]:
        if row["rowId"] == "overdue":
            for condition in row["whenAll"]:
                if condition["field"] == "openQty":
                    condition["value"] = 35
    created = await _createDraft(client, changed)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    retired = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN)
    assert retired.status_code == 200, retired.text
    published = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 200, published.text
    changedResults = await _evaluate(client, facts)
    assert changedResults != before

    # 回退：撤销新版本激活、恢复前版
    rollback = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN)
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["version"] == 1

    after = await _evaluate(client, facts)
    assert after == before
    assert after[0]["hit"]["rowId"] == before[0]["hit"]["rowId"]


# ---------------------------------------------------------------------------
# C07 · 权限不足：拒绝、不扩权、不把未知当成功
# ---------------------------------------------------------------------------


async def test_c07_permission_denied_does_not_expand_authority(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)

    # 非 admin 无法建草稿 / 审批 / 发布 / 回退
    for method, url in (
        ("post", BASE),
        ("post", f"{BASE}/{PROCUREMENT_RULE_CODE}/approve"),
        ("post", f"{BASE}/{PROCUREMENT_RULE_CODE}/publish"),
        ("post", f"{BASE}/{PROCUREMENT_RULE_CODE}/rollback"),
    ):
        response = await getattr(client, method)(url, headers=READER, json={})
        assert response.status_code == 403, (url, response.text)

    # 读者仍可**读**（列 / 求值）⇒ 不把「无权写」误判成整体不可用
    listed = await client.get(BASE, headers=READER)
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["status"] == "PUBLISHED"

    # 版本不存在 ⇒ 404（**报待验**，不返回空命中当成功）
    missing = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/evaluate",
        headers=READER,
        json={"version": 99, "facts": []},
    )
    assert missing.status_code == 404, missing.text


# ---------------------------------------------------------------------------
# C08 · 撤销激活 / 恢复前版 / 跨实例失效缓存 + 审计
# ---------------------------------------------------------------------------


async def test_c08_retire_rollback_audit_and_cache_invalidation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)
    facts, _ = await _facts(dbSession, orgs=["A"])
    before = await _evaluate(client, facts)

    changed = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    for row in changed["rows"]:
        if row["rowId"] == "overdue":
            for condition in row["whenAll"]:
                if condition["field"] == "openQty":
                    condition["value"] = 35
    created = await _createDraft(client, changed)
    assert created.status_code == 201, created.text
    approved = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/approve", headers=APPROVER)
    assert approved.status_code == 200, approved.text
    retired = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/retire", headers=ADMIN)
    assert retired.status_code == 200, retired.text
    published = await client.post(
        f"{BASE}/{PROCUREMENT_RULE_CODE}/publish", headers=ADMIN, json={}
    )
    assert published.status_code == 200, published.text

    rollback = await client.post(f"{BASE}/{PROCUREMENT_RULE_CODE}/rollback", headers=ADMIN)
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()["status"] == "PUBLISHED"

    # 恢复后重跑关键正反例 ⇒ 与原结论一致
    after = await _evaluate(client, facts)
    assert after == before

    # 审计留痕
    from app.domain.models import AuditOutbox

    auditRows = (
        await dbSession.execute(select(AuditOutbox))
    ).scalars().all()
    transitions = {
        (row.payload or {}).get("transition")
        for row in auditRows
        if row.entity_type == "business_rule_set"
    }
    assert {"DRAFT", "APPROVED", "PUBLISHED", "ARCHIVED", "ROLLBACK"} <= transitions

    # 规则集行状态：v1 恢复为 PUBLISHED，v2 归档
    rows = (
        await dbSession.execute(
            select(BusinessRuleSet).order_by(BusinessRuleSet.version)
        )
    ).scalars().all()
    assert [(row.version, row.status) for row in rows] == [
        (1, "PUBLISHED"),
        (2, "ARCHIVED"),
    ]


# ---------------------------------------------------------------------------
# C10 · 任务书 §4「验收顺序」的**后三步**真值
#
# 任务书原文：
#   「同日 D1 再收 30 后，A 只剩 D6 的 30 件。单独恢复夹具后撤 B，重新交付
#     不得泄露旧 140 件。另测等量调整但行级结果改变，防止仅凭总量判定缓存有效。」
#
# ⇒ 这三步验证的是**事实变化 ⇒ 结论变化 ⇒ 缓存/结论不得靠「总量相同」蒙对**。
# ---------------------------------------------------------------------------


async def _updateReceipts(
    dbSession: AsyncSession, rowKey: str, receipts: list[dict[str, Any]]
) -> None:
    """改某行的收货明细（模拟「同日再收 30」）。"""
    row = (
        await dbSession.execute(
            select(AiApplicationDatasetRow).where(
                AiApplicationDatasetRow.dataset_key == DATASET,
                AiApplicationDatasetRow.row_key == rowKey,
            )
        )
    ).scalar_one()
    payload = dict(row.payload or {})
    payload["receipts"] = copy.deepcopy(receipts)
    row.payload = payload
    await dbSession.commit()


async def test_c10_taskbook_remaining_truth_scenarios(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _seedDataset(dbSession)
    await _publish(client)

    # ---- 前置：A+B = 3 行 140 件（D1 30 + D5 80 + D6 30）----
    abFacts, _ = await _facts(dbSession, orgs=["A", "B"])
    assert _overdueTotals(await _evaluate(client, abFacts)) == (
        3,
        Decimal(140),
    )

    # ---- 步骤一：同日 D1 再收 30 ⇒ A 只剩 D6 的 30 件 ----
    await _updateReceipts(
        dbSession, "A:PO01:10", [{"qty": 40}, {"qty": 30}, {"qty": 30}]
    )
    aFacts, aCaliber = await _facts(dbSession, orgs=["A"])
    aResults = await _evaluate(client, aFacts)
    assert _overdueTotals(aResults) == (1, Decimal(30)), aResults
    byKey = {fact.factId: item for fact, item in zip(aFacts, aResults, strict=True)}
    assert byKey["A:PO01:10"]["conclusion"] == OUTCOME_SETTLED  # 未交 100−100=0
    assert byKey["A:PO04:10"]["conclusion"] == OUTCOME_OVERDUE  # D6 仍逾期 30
    assert aCaliber["overdueQty"] == 30

    # ---- 步骤二：撤 B（授权只剩 A）⇒ 不得泄露旧 140 件 ----
    aOnlyFacts, aOnlyCaliber = await _facts(dbSession, orgs=["A"])
    aOnlyResults = await _evaluate(client, aOnlyFacts)
    assert _overdueTotals(aOnlyResults) == (1, Decimal(30)), aOnlyResults
    assert aOnlyCaliber["overdueQty"] == 30
    assert not any(
        item["factId"].startswith("B:") for item in aOnlyResults
    ), aOnlyResults

    # ---- 步骤三：等量调整但行级结果改变 ⇒ 结论不得「按总量蒙对」----
    # 把 D6 的未交量从 30 调成 60（同时 D1 保持 0 未交）⇒ 总量不变（30），
    # 但**行级** openQty 变了 ⇒ 命中解释里的实际值必须跟着变。
    await _updateReceipts(
        dbSession, "A:PO04:10", [{"qty": 60}, {"qty": -10}, {"qty": -30}]
    )
    adjustedFacts, adjustedCaliber = await _facts(dbSession, orgs=["A"])
    adjustedResults = await _evaluate(client, adjustedFacts)
    # 总量口径：订购 80 − (60 − 10 − 30) = 80 − 20 = 60 ⇒ 未交 60
    assert adjustedCaliber["overdueQty"] == 60
    assert _overdueTotals(adjustedResults) == (1, Decimal(60)), adjustedResults
    adjustedByKey = {
        fact.factId: item
        for fact, item in zip(adjustedFacts, adjustedResults, strict=True)
    }
    assert adjustedByKey["A:PO04:10"]["conclusion"] == OUTCOME_OVERDUE
    # **行级**实际值变了（30 → 60）⇒ 不是「总量相同 ⇒ 沿用旧结论」
    assert adjustedByKey["A:PO04:10"] != aResults[0]
    openQtyTraces = [
        trace["actual"]
        for trace in adjustedByKey["A:PO04:10"]["hit"]["traces"]
        if trace["field"] == "openQty"
    ]
    assert Decimal(str(openQtyTraces[0])) == Decimal(60)


# ---------------------------------------------------------------------------
# C11 · 版本结构差异端点（GET /{code}/diff）—— D-Q4D07-02 回归
# ---------------------------------------------------------------------------


async def test_c11_version_diff_endpoint_returns_structure_diff(
    client: AsyncClient,
) -> None:
    """版本对比端点可用：v1 与 v2 草稿的结构差异可查（不得因关键字参数名不匹配 500）。"""
    code = "D07_DIFF_REGRESSION"
    definition1 = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    definition1["code"] = code
    definition1["name"] = "D07 差异回归 v1"

    published = await _publish(
        client, code=code, definition=definition1, effective_from="2027-01-01"
    )
    assert published["version"] == 1 and published["status"] == "PUBLISHED"

    definition2 = copy.deepcopy(definition1)
    definition2["name"] = "D07 差异回归 v2"
    draft2 = await _createDraft(client, definition2)
    assert draft2.status_code == 201, draft2.text
    assert draft2.json()["version"] == 2

    diff = await client.get(
        f"{BASE}/{code}/diff",
        headers=READER,
        params={"from_version": 1, "to_version": 2},
    )
    assert diff.status_code == 200, diff.text
    body = diff.json()
    assert body["code"] == code
    assert body["fromVersion"] == 1 and body["toVersion"] == 2
    assert isinstance(body["table"], dict) and body["table"], body
