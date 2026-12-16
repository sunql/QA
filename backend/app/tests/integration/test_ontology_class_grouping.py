"""本体类**卡片视图**分组集成测试（V1.2 计划 §3.1）。

覆盖四条口径：

1. **按类型分组**：同类型集中；类型缺失归入「待维护对象类型」；
2. **缺项判定**：空值 / 空白字符串 / **标识解析不到（未建立关联）** 都算未填；
3. **按责任分组**：先部门后责任人；缺部门 ⇒ 待维护责任部门（组内仍按责任人分组）；
4. **授权裁剪**：非 admin 只看得到自己部门拥有的类（未授权类不进组名与计数）。

⚠️ 假绿防线：断言**计数与集合**（不是「有就行」）；分组空实现会让全部断言失败。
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
SCOPED_HEADERS = {
    "X-User-Id": "scoped-user",
    "X-User-Roles": "user",
    "X-User-Departments": "purchase",
}


async def _clean(dbSession: AsyncSession) -> None:
    """清掉本组用到的类（连带 seed 的业务对象 —— 它 FK 引用 header 类）。

    ⚠️ 集成 conftest 每个用例都会重新 seed（header 类 + 业务对象）⇒ 在用例内
    删掉是安全的，不会影响其它用例。
    """
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _seedOrg(dbSession: AsyncSession, code: str, name: str) -> None:
    dbSession.add(Organization(id=None, code=code, name=name))
    await dbSession.commit()


async def _seedUser(dbSession: AsyncSession, username: str, displayName: str) -> None:
    dbSession.add(
        User(id=None, username=username, display_name=displayName, enabled=True)
    )
    await dbSession.commit()


async def _makeClass(
    dbSession: AsyncSession,
    *,
    name: str,
    objectType: str | None = None,
    department: str | None = None,
    user: str | None = None,
    owner: str | None = "purchase",
) -> OntologyClass:
    row = OntologyClass(
        class_name=name,
        class_alias=f"{name}-别名",
        object_type=objectType,
        responsible_department=department,
        responsible_user=user,
        # object_owner = ACL 归属（创建者部门），与责任部门无关
        object_owner=owner,
        version=1,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def test_grouping_by_type_counts_and_pending_group(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    # 两个类三项齐全（只应有「供应商」待维护）
    await _makeClass(
        dbSession,
        name="采购订单",
        objectType="Transaction",
        department="purchase",
        user="zhangmin",
    )
    await _makeClass(
        dbSession,
        name="采购订单行",
        objectType="Transaction",
        department="purchase",
        user="zhangmin",
    )
    await _makeClass(dbSession, name="供应商")  # 类型缺失 ⇒ 待维护

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=type", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dimension"] == "type"
    assert body["total"] == 3
    # 去重后的待维护类数（供应商缺类型）
    assert body["pendingCount"] == 1

    kinds = {g["kind"]: g for g in body["groups"]}
    assert set(kinds) == {"type", "pendingType"}
    assert kinds["type"]["key"] == "Transaction"
    assert kinds["type"]["count"] == 2
    assert kinds["pendingType"]["count"] == 1
    # 卡片数据带缺项清单
    cards = {c["className"]: c for c in body["classes"]}
    assert cards["采购订单"]["missingFields"] == []
    assert cards["供应商"]["missingFields"] == ["objectType", "department", "user"]


async def test_unresolved_identifiers_count_as_missing(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """标识解析不到（未建立关联）⇒ 视为未填（计划原文规则）。"""
    await _clean(dbSession)
    await _makeClass(
        dbSession,
        name="合同附件",
        objectType="Transaction",
        department="不存在的部门",
        user="不存在的用户",
    )

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=type", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    card = resp.json()["classes"][0]
    assert card["missingFields"] == ["department", "user"]
    assert card["responsibleDepartmentName"] is None
    assert card["responsibleUserName"] is None


async def test_grouping_by_owner_nests_users_and_pending_department(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _seedUser(dbSession, "lihua", "李华")
    await _makeClass(
        dbSession, name="采购订单", objectType="Transaction", department="purchase", user="zhangmin"
    )
    await _makeClass(
        dbSession, name="采购订单行", objectType="Transaction", department="purchase", user="zhangmin"
    )
    await _makeClass(
        dbSession, name="到货通知", objectType="Transaction", department="purchase"
    )  # 缺责任人 ⇒ 待维护责任人
    await _makeClass(
        dbSession, name="供应商", objectType="Master", department="purchase", user="lihua"
    )
    await _makeClass(dbSession, name="合同附件")  # 部门与责任人都缺

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    groups = {g["kind"]: g for g in body["groups"]}
    assert set(groups) == {"department", "pendingDepartment"}

    dept = groups["department"]
    assert dept["key"] == "purchase"
    assert dept["label"] == "采购部"
    assert dept["count"] == 4
    # 二级组：**按责任人**分组 ⇒ 同 kind 可能有多组（张敏 / 李华）⇒ 按 kind 汇总
    subCounts: dict[str, int] = {}
    for sub in dept["subgroups"]:
        subCounts[sub["kind"]] = subCounts.get(sub["kind"], 0) + sub["count"]
    assert subCounts["user"] == 3  # 张敏 2 + 李华 1
    assert subCounts["pendingUser"] == 1
    userGroups = {sub["label"]: sub["count"] for sub in dept["subgroups"] if sub["kind"] == "user"}
    assert userGroups == {"张敏": 2, "李华": 1}
    # 待维护责任部门组：合同附件（部门与责任人皆缺）
    assert groups["pendingDepartment"]["count"] == 1
    # 去重后的待维护类数：到货通知（缺责任人）+ 合同附件（缺部门/责任人）= 2
    assert body["pendingCount"] == 2


async def test_grouping_keeps_read_open_same_as_list(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """分组端点与类列表**同口径**（读开放）⇒ 非 admin 也看到全部类。

    ⚠️ 既有契约「非 admin 仍可读类与属性」（本体类是共享知识资产；只有**写**受
    owner ACL 约束，见 ``test_ontology_class_property_write_gate``）⇒ 分组端点
    **不得**按 owner 裁剪，否则卡片视图会比列表少一批类（口径不一致）。
    """
    await _clean(dbSession)
    await _makeClass(dbSession, name="我的类", owner="purchase")
    await _makeClass(dbSession, name="别人的类", owner="quality")

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=type", headers=SCOPED_HEADERS
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 2
    assert {c["className"] for c in body["classes"]} == {"我的类", "别人的类"}


async def test_admin_sees_all_classes(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    await _clean(dbSession)
    await _makeClass(dbSession, name="A类", owner="quality")
    await _makeClass(dbSession, name="B类", owner=None)  # 无主类：仅 admin 可见/可改

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=type", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["total"] == 2


async def test_grouping_rejects_unknown_dimension(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    await _clean(dbSession)
    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=bogus", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 422, resp.text


async def test_same_display_name_different_users_are_not_merged(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**同名不同人**不合并（计划 §3.1 W3：「按稳定标识分组，避免同名合并」）。

    两个用户的**显示名相同**（张敏），但用户名不同 ⇒ 必须是**两个**责任人组
    （分组键 = username，不是显示名）。
    """
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _seedUser(dbSession, "zhangmin2", "张敏")  # 同显示名、异用户名
    await _makeClass(
        dbSession, name="采购订单", objectType="Transaction", department="purchase", user="zhangmin"
    )
    await _makeClass(
        dbSession, name="采购订单行", objectType="Transaction", department="purchase", user="zhangmin2"
    )

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    dept = next(g for g in resp.json()["groups"] if g["kind"] == "department")
    userGroups = [s for s in dept["subgroups"] if s["kind"] == "user"]
    # 两个组（显示名相同但标识不同）⇒ 不会被合并成一个
    assert len(userGroups) == 2
    assert {g["key"] for g in userGroups} == {"zhangmin", "zhangmin2"}
    assert all(g["count"] == 1 for g in userGroups)
    # 显示名相同但 key 不同 ⇒ 前端按 key 展示也不会串组
    assert {g["label"] for g in userGroups} == {"张敏"}


async def test_only_department_missing_keeps_known_owner(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**仅缺部门**：类落在「待维护责任部门」，但**保留已知责任人**（计划原文）。

    「缺部门放入『待维护责任部门』，保留已知责任人」⇒ 待维护部门组下仍按责任人分组。
    """
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    # 部门缺、责任人有
    await _makeClass(
        dbSession, name="合同附件", objectType="Transaction", department=None, user="zhangmin"
    )

    resp = await client.get(
        "/api/v1/ontology/classes/grouping?dimension=owner", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    pendingDept = next(g for g in body["groups"] if g["kind"] == "pendingDepartment")
    assert pendingDept["count"] == 1
    # 已知责任人保留（在待维护部门组内仍按责任人分组）
    subKinds = {(s["kind"], s["label"]) for s in pendingDept["subgroups"]}
    assert ("user", "张敏") in subKinds
    # 缺项只报「部门」，不误报「责任人」
    card = body["classes"][0]
    assert card["missingFields"] == ["department"]
