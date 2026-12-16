"""D03 · ONT-02 类详情与工作台回归 —— **读侧共享 vs 归属控写**的口径取证。

本文件锁住 D03.01/D03.04 的两条核心结论（**不新增产品口径，只把既有口径钉成可执行断言**）：

1. **读是开放的**（本体类/属性是共享知识资产）：非 admin 也能读
   - 类列表 ``GET /ontology/classes``
   - 类详情 ``GET /ontology/classes/{id}``
   - 类属性 ``GET /ontology/classes/{id}/properties``
   - 卡片分组 ``GET /ontology/classes/grouping``
   ⇒ 四条读路径**同口径**：都能看到「源表 / 字段 / 责任信息」三类信息。
   既有契约见 ``test_ontology_class_property_write_gate``（"非 admin 仍可读"）。

2. **写受归属控**（owner ACL + admin 门禁）：
   - 非 admin 写类（含**只改责任字段**）⇒ **403**（服务端拦，不靠前端隐藏）；
   - **admin 改责任字段不会改 ``object_owner``**（ACL 归属 ≠ 维护元数据）；
   - DTO **不接受** ``objectOwner``（显式传 ⇒ 422）⇒ 归属列不可被客户端声明。

⚠️ 假绿防线：断言**状态码 + 响应体字段**，不是「有返回就行」。
⚠️ 隔离：真实 PostgreSQL（专用测试库）+ 完整 HTTP 链路；不触 Milvus/Neo4j。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass, OntologyProperty
from app.models.rbac import Organization, User

pytestmark = pytest.mark.integration

ADMIN_HEADERS = {"X-User-Id": "d03-admin", "X-User-Roles": "admin"}
READER_HEADERS = {"X-User-Id": "d03-reader", "X-User-Roles": "user"}


async def _clean(dbSession: AsyncSession) -> None:
    """清掉本体类（含 seed 的 header 类与业务对象引用）。"""
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _seedRefs(dbSession: AsyncSession) -> None:
    dbSession.add(Organization(id=None, code="purchase", name="采购部"))
    dbSession.add(User(id=None, username="zhangmin", display_name="张敏", enabled=True))
    await dbSession.commit()


async def _seedClass(dbSession: AsyncSession) -> OntologyClass:
    """一个「三类信息齐全」的类：源表 + 属性 + 责任信息 + ACL 归属。"""
    row = OntologyClass(
        class_name="采购订单",
        class_alias="PO",
        source_table="PURCHASE.PURCHASE_ORDER",
        object_type="Transaction",
        responsible_department="purchase",
        responsible_user="zhangmin",
        # ACL 归属（创建者部门）—— 与「责任部门」是两件事
        object_owner="purchase",
        version=1,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    prop = OntologyProperty(
        class_id=row.id,
        property_name="po_no",
        property_alias="订单号",
        data_type="STRING",
        is_primary_key=True,
        is_foreign_key=False,
    )
    dbSession.add(prop)
    await dbSession.commit()
    return row


# ── D03.01：读开放（四条读路径同口径） ──────────────────────────────────


async def test_reader_can_read_class_list_detail_properties_and_grouping(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**读是开放的**：非 admin 在四条读路径上看到**同一份**类信息。

    覆盖「源表 / 字段 / 责任信息」三类信息的可见性：
    - 源表（``sourceTable``）：类列表 / 类详情 / 分组卡片三处都应给出；
    - 字段（属性清单）：类属性端点；
    - 责任信息（责任部门 / 责任人 / ACL 归属）：类详情 + 分组卡片。
    """
    await _clean(dbSession)
    await _seedRefs(dbSession)
    row = await _seedClass(dbSession)

    # 1) 类列表
    listResp = await client.get("/api/v1/ontology/classes", headers=READER_HEADERS)
    assert listResp.status_code == 200, listResp.text
    listed = next(c for c in listResp.json() if c["id"] == row.id)
    assert listed["sourceTable"] == "PURCHASE.PURCHASE_ORDER"
    assert listed["responsibleDepartment"] == "purchase"
    assert listed["responsibleUser"] == "zhangmin"

    # 2) 类详情（深链 ?classId=<id> 的服务端入口）
    detailResp = await client.get(
        f"/api/v1/ontology/classes/{row.id}", headers=READER_HEADERS
    )
    assert detailResp.status_code == 200, detailResp.text
    detail = detailResp.json()
    assert detail["id"] == row.id
    assert detail["sourceTable"] == "PURCHASE.PURCHASE_ORDER"
    assert detail["responsibleDepartment"] == "purchase"
    assert detail["responsibleUser"] == "zhangmin"
    assert detail["objectOwner"] == "purchase"

    # 3) 类属性（字段）
    propResp = await client.get(
        f"/api/v1/ontology/classes/{row.id}/properties", headers=READER_HEADERS
    )
    assert propResp.status_code == 200, propResp.text
    props = propResp.json()
    assert [p["propertyName"] for p in props] == ["po_no"]
    assert props[0]["isPrimaryKey"] is True
    assert props[0]["isForeignKey"] is False

    # 4) 卡片分组（与列表同口径 ⇒ 同一份可见集合）
    groupResp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=type", headers=READER_HEADERS
    )
    assert groupResp.status_code == 200, groupResp.text
    body = groupResp.json()
    assert body["total"] == 1
    card = next(c for c in body["classes"] if c["id"] == row.id)
    assert card["sourceTable"] == "PURCHASE.PURCHASE_ORDER"
    # 分组端点给的是**服务端解析好的显示名**（不是编码）
    assert card["responsibleDepartmentName"] == "采购部"
    assert card["responsibleUserName"] == "张敏"
    assert card["missingFields"] == []


async def test_reader_and_admin_see_identical_class_read_set(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**共享读**：非 admin 与 admin 的读集合**逐项一致**（不得按 owner 收窄）。

    这是 D03.01 的核心口径：本体类是共享知识资产 ⇒ 列表 / 详情 / 属性 / 分组
    四处对两个角色给出**同一份**数据；差异只允许出现在**写**上。
    """
    await _clean(dbSession)
    await _seedRefs(dbSession)
    await _seedClass(dbSession)
    other = OntologyClass(
        class_name="别人的类",
        object_type="Reference",
        object_owner="quality",
        version=1,
    )
    dbSession.add(other)
    await dbSession.commit()

    readerList = await client.get("/api/v1/ontology/classes", headers=READER_HEADERS)
    adminList = await client.get("/api/v1/ontology/classes", headers=ADMIN_HEADERS)
    assert readerList.status_code == adminList.status_code == 200
    assert {c["id"] for c in readerList.json()} == {c["id"] for c in adminList.json()}

    readerGroup = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=READER_HEADERS
    )
    adminGroup = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=ADMIN_HEADERS
    )
    assert readerGroup.json()["total"] == adminGroup.json()["total"]
    assert {c["id"] for c in readerGroup.json()["classes"]} == {
        c["id"] for c in adminGroup.json()["classes"]
    }


async def test_class_detail_of_unknown_id_returns_404(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**非法链接**：深链指向不存在的类 ⇒ 404（前端据此提示，不当 403 处理）。

    403 语义是「无权」，404 是「不存在」⇒ 抽屉必须区分两种提示，
    否则非法链接会退化成永久 loading。
    """
    await _clean(dbSession)
    resp = await client.get(
        "/api/v1/ontology/classes/999999", headers=READER_HEADERS
    )
    assert resp.status_code == 404, resp.text


# ── D03.04：写受归属控（不靠前端隐藏） ──────────────────────────────────


async def test_reader_cannot_write_responsibility_fields(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """非 admin **只改责任字段**也必须 403（服务端拦，不靠前端隐藏按钮）。"""
    await _clean(dbSession)
    await _seedRefs(dbSession)
    row = await _seedClass(dbSession)

    resp = await client.put(
        f"/api/v1/ontology/classes/{row.id}",
        json={"responsibleDepartment": "quality", "responsibleUser": "lihua"},
        headers=READER_HEADERS,
    )
    assert resp.status_code == 403, resp.text

    # 服务端未落库
    await dbSession.refresh(row)
    assert row.responsible_department == "purchase"
    assert row.responsible_user == "zhangmin"


async def test_updating_responsibility_fields_keeps_object_owner(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """admin 改责任字段 ⇒ **``object_owner`` 不变**（归属 ≠ 维护元数据）。

    ⚠️ 这是 D03.04 的关键断言：把「责任部门/人」写进 ACL 归属列
    ⇒ 改一次责任人就改了权限 ⇒ 越权风险。故必须逐字断言归属列未变。
    """
    await _clean(dbSession)
    await _seedRefs(dbSession)
    row = await _seedClass(dbSession)
    assert row.object_owner == "purchase"

    resp = await client.put(
        f"/api/v1/ontology/classes/{row.id}",
        json={"responsibleDepartment": "quality", "responsibleUser": "lihua"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["responsibleDepartment"] == "quality"
    assert body["responsibleUser"] == "lihua"
    # 归属列：请求前后完全一致
    assert body["objectOwner"] == "purchase"

    await dbSession.refresh(row)
    assert row.object_owner == "purchase"
    assert row.responsible_department == "quality"
    assert row.responsible_user == "lihua"


async def test_object_owner_cannot_be_declared_by_client(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """客户端**声明** ``objectOwner`` 也改不动归属列（DTO 不含该字段）。

    ⚠️ 现状口径（2026-12-16 实测）：``CamelModel`` **没有** ``extra="forbid"``
    ⇒ 未知字段被**静默忽略**（200）而不是 422。所以这里断言的是**不变量**
    （归属列不变），而不是状态码 —— 将来若给 DTO 加 ``extra="forbid"``
    （变 422）本用例仍然成立。

    「静默忽略」本身是一条**待办**（见 read-policy.md 的 MEDIUM 项）：
    客户端以为改了归属 ⇒ 权限模型与界面显示不一致。
    """
    await _clean(dbSession)
    await _seedRefs(dbSession)
    row = await _seedClass(dbSession)

    resp = await client.put(
        f"/api/v1/ontology/classes/{row.id}",
        json={"objectOwner": "quality"},
        headers=ADMIN_HEADERS,
    )
    assert resp.status_code in (200, 422), resp.text

    await dbSession.refresh(row)
    assert row.object_owner == "purchase"
    if resp.status_code == 200:
        assert resp.json()["objectOwner"] == "purchase"


async def test_responsibility_fields_are_resolved_to_display_names(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**未建立关联 ⇒ 判未填**（服务端解析）：标识解析不到 ⇒ 计入待维护。

    「责任部门/责任人」存的是**标识**（organizations.code / users.username），
    显示名由服务端解析 ⇒ 标识写错（人已离职/组织已撤）时不能当成已维护。
    """
    await _clean(dbSession)
    await _seedRefs(dbSession)
    row = OntologyClass(
        class_name="到货通知",
        object_type="Transaction",
        responsible_department="purchase",
        responsible_user="nobody",  # users 表里查不到
        object_owner="purchase",
        version=1,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    card = next(c for c in resp.json()["classes"] if c["id"] == row.id)
    assert card["missingFields"] == ["user"]
    assert card["responsibleUserName"] is None
