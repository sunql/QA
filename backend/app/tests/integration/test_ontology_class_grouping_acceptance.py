"""本体类卡片视图 —— **V1.2 计划 §3.1 的验收样例**（逐条对数）。

计划原文的样例表：

| 类 | 对象类型 | 责任部门 | 责任人 | 预期提示 |
|---|---|---|---|---|
| 采购订单 | 交易对象 | 采购部 | 张敏 | 无 |
| 采购订单行 | 交易对象 | 采购部 | 张敏 | 无 |
| 到货通知 | 交易对象 | 采购部 | 未填 | 请维护责任人 |
| 供应商 | 未填 | 采购部 | 李华 | 请维护对象类型 |
| 合同附件 | 未填 | 未填 | 未填 | 请维护对象类型、责任部门及责任人 |

计划给的期望数（§3.1「验收样例」1/2 两条）：

1. **按类型**：交易对象 3 个、待维护对象类型 2 个；
   **按责任**：采购部 4 个（张敏 2 + 李华 1 + 待维护责任人 1）、待维护责任部门 1 个；
   **两种视图均有 3 个类待维护**；
2. W3 把「到货通知」的责任人补为张敏 ⇒ 张敏组增至 3 个、采购部仍 4 个、
   交易对象仍 3 个、全页待维护降至 2 个；「仅看待维护」时该卡片立即移出。

⚠️ **「交易对象」= 仓内枚举 ``object_type="Transaction"``**（计划 W1 核实项的结论：
仓内没有中文类型字典，沿用枚举；见 Harness 变更记录 §1 第 1 条）。

⚠️ 假绿防线：断言**每个组的计数**与**待维护类数**，不是「有就行」。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.models.rbac import Organization, User

pytestmark = pytest.mark.integration

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}

#: 计划样例的五个类（object_type 用仓内枚举值）
SAMPLE_CLASSES = [
    # (类名, 对象类型, 责任部门标识, 责任人标识)
    ("采购订单", "Transaction", "purchase", "zhangmin"),
    ("采购订单行", "Transaction", "purchase", "zhangmin"),
    ("到货通知", "Transaction", "purchase", None),
    ("供应商", None, "purchase", "lihua"),
    ("合同附件", None, None, None),
]


async def _clean(dbSession: AsyncSession) -> None:
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _seedRefs(dbSession: AsyncSession) -> None:
    dbSession.add(Organization(id=None, code="purchase", name="采购部"))
    dbSession.add(User(id=None, username="zhangmin", display_name="张敏", enabled=True))
    dbSession.add(User(id=None, username="lihua", display_name="李华", enabled=True))
    await dbSession.commit()


async def _seedSample(dbSession: AsyncSession) -> dict[str, int]:
    ids: dict[str, int] = {}
    for name, objectType, department, user in SAMPLE_CLASSES:
        row = OntologyClass(
            class_name=name,
            object_type=objectType,
            responsible_department=department,
            responsible_user=user,
            object_owner="purchase",
            version=1,
        )
        dbSession.add(row)
        await dbSession.commit()
        await dbSession.refresh(row)
        ids[name] = row.id
    return ids


async def _grouping(client: AsyncClient, dimension: str) -> dict:
    resp = await client.get(
        f"/api/v1/ontology/classes/grouping?dimension={dimension}", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_sample_matches_plan_expected_counts(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    await _clean(dbSession)
    await _seedRefs(dbSession)
    await _seedSample(dbSession)

    # ---- 1a. 按类型：交易对象 3 个、待维护对象类型 2 个 ----
    byType = await _grouping(client, "type")
    typeGroups = {g["kind"]: g for g in byType["groups"]}
    assert typeGroups["type"]["key"] == "Transaction"
    assert typeGroups["type"]["count"] == 3
    assert typeGroups["pendingType"]["count"] == 2
    assert byType["total"] == 5

    # ---- 1b. 按责任：采购部 4 个（张敏 2 + 李华 1 + 待维护责任人 1）、待维护责任部门 1 个 ----
    byOwner = await _grouping(client, "owner")
    ownerGroups = {g["kind"]: g for g in byOwner["groups"]}
    dept = ownerGroups["department"]
    assert dept["key"] == "purchase"
    assert dept["label"] == "采购部"
    assert dept["count"] == 4
    subCounts: dict[str, int] = {}
    subLabels: dict[str, int] = {}
    for sub in dept["subgroups"]:
        subCounts[sub["kind"]] = subCounts.get(sub["kind"], 0) + sub["count"]
        subLabels[sub["label"] or sub["kind"]] = sub["count"]
    assert subCounts["user"] == 3  # 张敏 2 + 李华 1
    assert subCounts["pendingUser"] == 1
    assert subLabels["张敏"] == 2
    assert subLabels["李华"] == 1
    assert ownerGroups["pendingDepartment"]["count"] == 1

    # ---- 1c. 两种视图均有 3 个类待维护（同一类缺多项只计一次） ----
    assert byType["pendingCount"] == 3
    assert byOwner["pendingCount"] == 3

    # ---- 逐项缺项提示 ----
    cards = {c["className"]: c for c in byType["classes"]}
    assert cards["采购订单"]["missingFields"] == []
    assert cards["到货通知"]["missingFields"] == ["user"]
    assert cards["供应商"]["missingFields"] == ["objectType"]
    assert cards["合同附件"]["missingFields"] == ["objectType", "department", "user"]


async def test_maintaining_owner_moves_card_out_of_pending(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """W3：把「到货通知」的责任人补为张敏 ⇒ 张敏组 3 个、采购部仍 4 个、
    交易对象仍 3 个、全页待维护降至 2 个。"""
    await _clean(dbSession)
    await _seedRefs(dbSession)
    ids = await _seedSample(dbSession)

    resp = await client.put(
        f"/api/v1/ontology/classes/{ids['到货通知']}",
        json={"className": "到货通知", "responsibleUser": "zhangmin"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text

    byType = await _grouping(client, "type")
    typeGroups = {g["kind"]: g for g in byType["groups"]}
    assert typeGroups["type"]["count"] == 3  # 交易对象仍 3 个
    assert byType["pendingCount"] == 2  # 全页待维护 3 → 2

    byOwner = await _grouping(client, "owner")
    ownerGroups = {g["kind"]: g for g in byOwner["groups"]}
    dept = ownerGroups["department"]
    assert dept["count"] == 4  # 采购部仍 4 个
    subLabels = {
        sub["label"] or sub["kind"]: sub["count"]
        for sub in dept["subgroups"]
        if sub["kind"] == "user"
    }
    assert subLabels["张敏"] == 3  # 张敏组增至 3 个
    assert "pendingUser" not in {sub["kind"] for sub in dept["subgroups"]}

    # 「仅看待维护」：到货通知不再出现在待维护集合里
    cards = {c["className"]: c for c in byType["classes"]}
    assert cards["到货通知"]["missingFields"] == []
