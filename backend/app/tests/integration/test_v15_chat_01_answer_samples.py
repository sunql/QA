"""CHAT-01 标准响应样本与回答反馈的**集成**测试（V1.5.1 A 线）。

真实 PostgreSQL + 完整 API 链路（``client`` fixture 走 ASGI + 真实 DB）：

- 样本端点默认**关** ⇒ 404（回退面）；开关打开后返回**真实网络响应**；
- 采购样本在真实 HTTP 链路上仍是 A=2 行 60 件 / 追问甲=1 行 30 件 / A+B=3 行 140 件；
- **翻页不改变总量**（真实分页参数往返）；
- 图表按维度选图（趋势 / 条形 / 表格）在真实响应里分别命中；
- 反馈端点：带 ``executionId`` ⇒ 201 且**真的落库**；缺执行号 / 非法评分 ⇒ 422。

⚠️ 新增 integration 文件 ⇒ **CI 基线需重算**（交 INT-08，见归档 summary）。
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.answer_feedback_models import AnswerFeedback
from app.models.rbac import Organization, Role, User, UserOrganization, UserRole
from app.tests.integration._agent_runs_api_helpers import ADMIN_HEADERS

pytestmark = pytest.mark.asyncio

SAMPLE_PATH = "/api/v1/answer-samples/procurement"
PRODUCTION_PATH = "/api/v1/answer-samples/production"
CAPABILITIES_PATH = "/api/v1/answer-samples/capabilities"
FEEDBACK_PATH = "/api/v1/answer-feedback"

#: 服务端派生授权范围用的测试身份（X-User-Id 只用于定位 DB 用户，授权按 DB 组织）。
A_HEADERS = {"X-User-Id": "chat01-a", "X-User-Roles": "analyst"}
AB_HEADERS = {"X-User-Id": "chat01-ab", "X-User-Roles": "analyst"}
NO_ORG_HEADERS = {"X-User-Id": "chat01-none", "X-User-Roles": "viewer"}


async def _seedScopeIdentity(session: AsyncSession) -> None:
    """种入组织 A/B 与四个测试身份（ADMIN_HEADERS 的 orch-admin 授权 A）。

    - ``orch-admin``（ADMIN_HEADERS）⇒ 组织 A（保持既有 60 件证据的口径）；
    - ``chat01-ab`` ⇒ A+B（140 件）；
    - ``chat01-a`` ⇒ 仅 A（用于越权篡改筛选负例）；
    - ``chat01-none`` ⇒ 无组织（无授权范围 ⇒ 空卡，不回落 A）。
    """
    orgs: dict[str, Organization] = {}
    for code in ("A", "B"):
        org = Organization(code=code, name=f"组织{code}")
        session.add(org)
        await session.flush()
        orgs[code] = org
    roles: dict[str, Role] = {}
    for code in ("admin", "analyst", "viewer"):
        role = Role(code=code, name=code)
        session.add(role)
        await session.flush()
        roles[code] = role
    specs = [
        ("orch-admin", ["admin"], ["A"]),
        ("chat01-ab", ["analyst"], ["A", "B"]),
        ("chat01-a", ["analyst"], ["A"]),
        ("chat01-none", ["viewer"], []),
    ]
    for username, roleCodes, orgCodes in specs:
        user = User(username=username, display_name=username, enabled=True)
        session.add(user)
        await session.flush()
        for code in roleCodes:
            session.add(UserRole(user_id=user.id, role_id=roles[code].id))
        for code in orgCodes:
            session.add(
                UserOrganization(user_id=user.id, organization_id=orgs[code].id)
            )
    await session.commit()


@pytest.fixture()
async def scopeIdentity(dbSession: AsyncSession) -> None:
    await _seedScopeIdentity(dbSession)


def _enableSamples(monkeypatch) -> None:
    monkeypatch.setenv("ENABLE_ANSWER_SAMPLES", "true")
    getSettings.cache_clear()


def _disableSamples(monkeypatch) -> None:
    monkeypatch.delenv("ENABLE_ANSWER_SAMPLES", raising=False)
    getSettings.cache_clear()


def _metric(body: dict, key: str):
    for metric in body["metrics"]:
        if metric["key"] == key:
            return metric["value"]
    raise AssertionError(f"响应里缺少指标 {key}")


async def test_sample_endpoints_are_disabled_by_default(client, monkeypatch):
    """默认关 ⇒ capabilities 报告未启用（前端据此隐藏演示面板）。"""
    monkeypatch.delenv("ENABLE_ANSWER_SAMPLES", raising=False)
    getSettings.cache_clear()
    response = await client.get(CAPABILITIES_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    assert response.json()["enabled"] is False


async def test_sample_data_endpoints_404_when_disabled(client, monkeypatch):
    monkeypatch.delenv("ENABLE_ANSWER_SAMPLES", raising=False)
    getSettings.cache_clear()
    response = await client.get(SAMPLE_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 404


async def test_procurement_sample_over_http(client, monkeypatch, scopeIdentity):
    """真实网络响应：A 共 2 行 60 件（授权范围由服务端从 DB 身份派生）。"""
    _enableSamples(monkeypatch)
    response = await client.get(SAMPLE_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "READY"
    assert body["protocolVersion"] == "chat01-card/v2"
    assert body["degraded"] is False
    assert _metric(body, "overdueLines") == 2
    assert _metric(body, "overdueQty") == 60
    assert body["unit"] == "件"
    assert body["total"] == 2
    assert body["asOfDate"] == "2026-12-14"


async def test_followup_scope_and_reset_over_http(client, monkeypatch, scopeIdentity):
    """追问（甲）→ 1 行 30 件；重置并扩大到授权 A+B → 3 行 140 件。"""
    _enableSamples(monkeypatch)
    followup = await client.get(
        SAMPLE_PATH, headers=ADMIN_HEADERS, params={"orgs": "A", "suppliers": "甲"}
    )
    assert followup.status_code == 200
    assert _metric(followup.json(), "overdueQty") == 30
    assert followup.json()["total"] == 1

    reset = await client.get(
        SAMPLE_PATH, headers=AB_HEADERS, params={"orgs": "A,B"}
    )
    assert reset.status_code == 200
    assert _metric(reset.json(), "overdueQty") == 140
    assert reset.json()["total"] == 3
    # 旧范围（甲 的 1 行）不得留在扩大后的卡片里：甲 的逾期行应当**多出一行**
    # （D5 属于 B），而不是把甲 的行数原样保留。
    followupOrgKeys = {f"{row['orgCode']}/{row['poNo']}-{row['poLine']}" for row in followup.json()["rows"]}
    resetOrgKeys = {f"{row['orgCode']}/{row['poNo']}-{row['poLine']}" for row in reset.json()["rows"]}
    assert followupOrgKeys == {"A/PO01-10"}
    assert resetOrgKeys == {"A/PO04-10", "A/PO01-10", "B/PO01-10"}
    assert followupOrgKeys < resetOrgKeys


async def test_server_derived_scope_grants_all_authorized_orgs_by_default(
    client, monkeypatch, scopeIdentity
):
    """未传 orgs ⇒ 用服务端派生的全部授权组织（A+B 身份 ⇒ 140），不是默认 A。"""
    _enableSamples(monkeypatch)
    response = await client.get(SAMPLE_PATH, headers=AB_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert _metric(body, "overdueQty") == 140
    assert body["filters"]["organizationCodes"] == ["A", "B"]


async def test_tampered_org_filter_cannot_expand_scope(
    client, monkeypatch, scopeIdentity
):
    """仅授权 A 的身份请求 B / A,B ⇒ 403 ORGANIZATION_OUT_OF_SCOPE，且不泄露任何行/合计。"""
    _enableSamples(monkeypatch)
    for requested in ("A,B", "B"):
        denied = await client.get(
            SAMPLE_PATH, headers=A_HEADERS, params={"orgs": requested}
        )
        assert denied.status_code == 403, denied.text
        assert denied.json()["details"]["code"] == "ORGANIZATION_OUT_OF_SCOPE"
        assert "PO01" not in denied.text
        assert "140" not in denied.text
        assert "80" not in denied.text


async def test_supplier_filter_only_narrows_within_derived_scope(
    client, monkeypatch, scopeIdentity
):
    """篡改供应商筛选只能收窄：A 身份问「甲」只得 A/PO01-10 的 30 件，看不到 B 的 80 件。"""
    _enableSamples(monkeypatch)
    response = await client.get(
        SAMPLE_PATH, headers=A_HEADERS, params={"suppliers": "甲"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert _metric(body, "overdueQty") == 30
    assert [row["orgCode"] for row in body["rows"]] == ["A"]
    assert "B/PO01" not in response.text


async def test_no_authorized_org_returns_empty_without_leak(
    client, monkeypatch, scopeIdentity
):
    """无授权组织 ⇒ 空卡（NO_AUTHORIZED_SCOPE），不回落默认组织 A、无指标/行。"""
    _enableSamples(monkeypatch)
    response = await client.get(SAMPLE_PATH, headers=NO_ORG_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "EMPTY"
    assert body["reason"] == "NO_AUTHORIZED_SCOPE"
    assert body["rows"] == []
    assert body["metrics"] == []
    assert body["total"] == 0
    assert "PO01" not in response.text


async def test_paging_over_http_keeps_total_and_metric(client, monkeypatch, scopeIdentity):
    """翻页不改变总量，也不改变服务端汇总。"""
    _enableSamples(monkeypatch)
    first = await client.get(
        SAMPLE_PATH, headers=AB_HEADERS, params={"orgs": "A,B", "limit": 2, "offset": 0}
    )
    second = await client.get(
        SAMPLE_PATH, headers=AB_HEADERS, params={"orgs": "A,B", "limit": 2, "offset": 2}
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["total"] == second.json()["total"] == 3
    assert _metric(first.json(), "overdueQty") == _metric(second.json(), "overdueQty") == 140
    assert len(first.json()["rows"]) == 2
    assert len(second.json()["rows"]) == 1


async def test_chart_kind_selection_over_http(client, monkeypatch, scopeIdentity):
    """时间序列 ⇒ 趋势；分类 ⇒ 条形；单位混合 ⇒ 表格（互斥）。"""
    _enableSamples(monkeypatch)
    trend = await client.get(
        SAMPLE_PATH,
        headers=AB_HEADERS,
        params={"orgs": "A,B", "groupBy": "promiseDate"},
    )
    assert trend.json()["chartType"] == "line"

    category = await client.get(
        SAMPLE_PATH, headers=AB_HEADERS, params={"orgs": "A,B", "groupBy": "supplier"}
    )
    assert category.json()["chartType"] == "bar"

    mixed = await client.get(
        SAMPLE_PATH,
        headers=AB_HEADERS,
        params={"orgs": "A,B", "groupBy": "supplier", "includeOtherUnits": "true"},
    )
    assert mixed.json()["chartType"] == "table"
    assert mixed.json()["mixedUnits"] is True


async def test_production_sample_over_http(client, monkeypatch):
    """生产双行样例：110/150 = 73.33%（不是行比例的平均）。"""
    _enableSamples(monkeypatch)
    response = await client.get(PRODUCTION_PATH, headers=ADMIN_HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert _metric(body, "plannedQty") == 150
    assert _metric(body, "completedQty") == 110
    assert _metric(body, "completionRate") == 73.33


async def test_production_zero_plan_over_http(client, monkeypatch):
    _enableSamples(monkeypatch)
    response = await client.get(
        PRODUCTION_PATH, headers=ADMIN_HEADERS, params={"scenario": "zero"}
    )
    body = response.json()
    assert body["state"] == "EMPTY"
    assert body["reason"] == "ZERO_TOTAL_PLAN"


async def test_feedback_requires_execution_id(client, monkeypatch):
    """缺执行号 ⇒ 422（反馈必须挂在一次执行上）。"""
    _enableSamples(monkeypatch)
    response = await client.post(
        FEEDBACK_PATH, headers=ADMIN_HEADERS, json={"rating": "down"}
    )
    assert response.status_code == 422


async def test_feedback_rejects_unknown_rating(client, monkeypatch):
    _enableSamples(monkeypatch)
    response = await client.post(
        FEEDBACK_PATH,
        headers=ADMIN_HEADERS,
        json={"executionId": "exec-1", "rating": "maybe"},
    )
    assert response.status_code == 422


async def test_feedback_is_persisted_with_execution_id(client, dbSession, monkeypatch):
    """带 executionId ⇒ 201，且**真的落库**（反馈关联原执行）。"""
    _enableSamples(monkeypatch)
    response = await client.post(
        FEEDBACK_PATH,
        headers=ADMIN_HEADERS,
        json={
            "executionId": "exec-chat-01-001",
            "sessionId": "sess-1",
            "rating": "down",
            "reasonCode": "MISSING_EVIDENCE",
            "comment": "结论没有给出单位",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["executionId"] == "exec-chat-01-001"

    rows = (
        await dbSession.execute(
            select(AnswerFeedback).where(
                AnswerFeedback.execution_id == "exec-chat-01-001"
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].rating == "down"
    assert rows[0].reason_code == "MISSING_EVIDENCE"
    assert rows[0].actor == "orch-admin"


async def test_feedback_does_not_accept_client_supplied_actor(client, monkeypatch):
    """身份服务端派生 ⇒ 客户端自报 actor 被拒（extra=forbid ⇒ 422）。"""
    _enableSamples(monkeypatch)
    response = await client.post(
        FEEDBACK_PATH,
        headers=ADMIN_HEADERS,
        json={"executionId": "exec-x", "rating": "up", "actor": "someone-else"},
    )
    assert response.status_code == 422
