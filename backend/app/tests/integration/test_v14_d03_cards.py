"""D03 · V1.4 —— 本体类**卡片视图**六种情形 + 补录后重分组（集成，真实 PG + 完整 API 链路）。

覆盖
----
- **D03.01** 六种卡片情形：同名不同人 / 部门下分组 / 类型缺失 / 责任字段缺失 /
  仅待维护 / 去重数量（逐项断言**读数**，不是「有就行」）；
- **D03.02** 补录（保存）后卡片重分组、可见集合与列表一致、
  非管理员与失权角色复验（读开放 / 写拒绝）。

⚠️ 假绿防线
----------
1. 断言**计数与集合**（分组空实现 ⇒ 全部断言失败）；
2. 「同名不同人」断言**两个**责任人格（不是「有一个就行」）；
3. 「去重数量」断言**待维护类数**（不是缺项条数）—— 同一类缺三项只计一次；
4. 补录后**逐项**断言缺项清单清空 **且** 分组计数迁移。

⚠️ 可见集合口径
----------------
本体类的**读是开放的**（共享知识资产；只有**写**受 ACL 约束）⇒ 分组端点与
``GET /ontology/classes`` 同口径（都返回全部活类）⇒ 卡片视图与列表视图的
可见集合必然一致（本文件逐条对齐断言）。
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
#: 非管理员（**失权角色**：既不是 admin，也不在任何类的 owner 部门里）
NON_ADMIN_HEADERS = {
    "X-User-Id": "plain-user",
    "X-User-Roles": "user",
    "X-User-Departments": "sales",
}
#: 非管理员，但在类的 owner 部门里（owner ACL 命中，但 HTTP 写面仍是 admin-only）
OWNER_DEPT_HEADERS = {
    "X-User-Id": "owner-user",
    "X-User-Roles": "user",
    "X-User-Departments": "purchase",
}

_GROUPING_URL = "/api/v1/ontology/classes/grouping"


@pytest.fixture(autouse=True)
def _skipVectorSync(monkeypatch: pytest.MonkeyPatch) -> None:
    """关掉类向量的**后台同步**与 Milvus 写入（本组用例与向量无关）。

    ⚠️ 不关的后果：每次建类/改类都会 spawn 一个后台任务做 embedding 网络调用 +
    Milvus flush（单次 10-25s，flush 配额 0.1 qps）⇒ 用例慢到不可用。
    """
    from app.infrastructure import milvus_client as milvus_module
    from app.services import ontology_service as ontology_module

    async def _noop(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(
        ontology_module.OntologyService, "_syncClassEmbeddingBestEffort", _noop
    )
    monkeypatch.setattr(milvus_module, "insertEmbeddingsDual", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "deleteByOntologyIdDual", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "deleteByOntologyId", lambda *a, **kw: None)


async def _clean(dbSession: AsyncSession) -> None:
    """清掉本组用到的类（连带 seed 的业务对象 —— 它 FK 引用 header 类）。"""
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _seedOrg(dbSession: AsyncSession, code: str, name: str) -> None:
    dbSession.add(Organization(id=None, code=code, name=name))
    await dbSession.commit()


async def _seedUser(
    dbSession: AsyncSession, username: str, displayName: str
) -> None:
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
    parentClassId: int | None = None,
) -> OntologyClass:
    row = OntologyClass(
        class_name=name,
        class_alias=f"{name}-别名",
        object_type=objectType,
        responsible_department=department,
        responsible_user=user,
        # object_owner = ACL 归属（创建者部门），与责任部门无关
        object_owner=owner,
        parent_class_id=parentClassId,
        version=1,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def _grouping(
    client: AsyncClient, dimension: str = "type", headers: dict[str, str] | None = None
) -> dict:
    resp = await client.get(
        f"{_GROUPING_URL}?dimension={dimension}", headers=headers or ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# D03.01 —— 六种卡片情形
# ---------------------------------------------------------------------------


async def test_d03_01_same_display_name_different_users_are_not_merged(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """同名不同人 ⇒ **两个**责任人格（分组键用标识，不合并同名）。

    判据：分组键是 ``users.username``（稳定标识）⇒ 显示名相同也**不合并**。
    """
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    # ⚠️ 两个用户 **显示名相同**、用户名不同
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _seedUser(dbSession, "zhangmin2", "张敏")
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
        user="zhangmin2",
    )

    body = await _grouping(client, dimension="owner")
    dept = next(g for g in body["groups"] if g["kind"] == "department")
    assert dept["key"] == "purchase"
    assert dept["label"] == "采购部"
    assert dept["count"] == 2
    # 两个责任人格（显示名相同 ⇒ 文案一样，但 key 不同 ⇒ 两个组）
    subKeys = [s["key"] for s in dept["subgroups"]]
    assert subKeys == ["zhangmin", "zhangmin2"], subKeys
    assert all(s["label"] == "张敏" for s in dept["subgroups"]), dept["subgroups"]
    # 每组各 1 张
    assert [s["count"] for s in dept["subgroups"]] == [1, 1]


async def test_d03_01_department_grouping_is_two_levels(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """部门下分组 ⇒ 部门组内再按责任人分组（两级）。"""
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedOrg(dbSession, "quality", "质量部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _seedUser(dbSession, "lisi", "李四")
    await _makeClass(
        dbSession,
        name="采购订单",
        objectType="Transaction",
        department="purchase",
        user="zhangmin",
    )
    await _makeClass(
        dbSession,
        name="验收单",
        objectType="Transaction",
        department="purchase",
        user="lisi",
    )
    await _makeClass(
        dbSession,
        name="来料检验",
        objectType="Transaction",
        department="quality",
        user="lisi",
    )

    body = await _grouping(client, dimension="owner")
    groups = {g["key"]: g for g in body["groups"] if g["kind"] == "department"}
    assert set(groups) == {"purchase", "quality"}
    assert groups["purchase"]["count"] == 2
    assert groups["quality"]["count"] == 1
    assert [s["key"] for s in groups["purchase"]["subgroups"]] == ["zhangmin", "lisi"]
    assert [s["key"] for s in groups["quality"]["subgroups"]] == ["lisi"]
    # 组内类 id 与组计数一致（计数与明细一致）
    purchaseIds = set(groups["purchase"]["classIds"])
    subIds = {i for s in groups["purchase"]["subgroups"] for i in s["classIds"]}
    assert purchaseIds == subIds


async def test_d03_01_missing_object_type_goes_to_pending_group(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """类型缺失 ⇒ 归「待维护对象类型」组（不被静默丢弃）。"""
    await _clean(dbSession)
    await _makeClass(dbSession, name="供应商")  # 三项皆缺

    body = await _grouping(client, dimension="type")
    kinds = {g["kind"]: g for g in body["groups"]}
    assert set(kinds) == {"pendingType"}
    assert kinds["pendingType"]["count"] == 1
    assert kinds["pendingType"]["key"] is None
    card = body["classes"][0]
    assert card["objectType"] is None
    assert card["missingFields"] == ["objectType", "department", "user"]


async def test_d03_01_missing_responsibility_fields_are_listed(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """责任字段缺失 ⇒ 逐项列出（缺部门但有责任人 ⇒ 只报部门）。"""
    await _clean(dbSession)
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _makeClass(
        dbSession,
        name="合同附件",
        objectType="Transaction",
        department=None,
        user="zhangmin",
    )

    body = await _grouping(client, dimension="type")
    card = body["classes"][0]
    assert card["missingFields"] == ["department"]
    assert card["responsibleUser"] == "zhangmin"
    assert card["responsibleUserName"] == "张敏"
    assert card["responsibleDepartment"] is None
    assert card["responsibleDepartmentName"] is None

    # 责任维度下：缺部门 ⇒ 「待维护责任部门」组，但**保留**已知责任人
    ownerBody = await _grouping(client, dimension="owner")
    deptKinds = {g["kind"] for g in ownerBody["groups"]}
    assert deptKinds == {"pendingDepartment"}
    subKeys = [s["key"] for s in ownerBody["groups"][0]["subgroups"]]
    assert subKeys == ["zhangmin"], subKeys


async def test_d03_01_only_pending_filter_is_client_side_but_count_is_deduped(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """去重数量 ⇒ 同一类缺多项**只计一次**。"""
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    await _makeClass(dbSession, name="供应商")  # 缺 3 项
    await _makeClass(
        dbSession, name="采购订单", objectType="Transaction", department="purchase",
        user="zhangmin",
    )

    body = await _grouping(client, dimension="type")
    assert body["total"] == 2
    # ⚠️ 去重：缺 3 项的那个类只计 1（不是 3）
    assert body["pendingCount"] == 1
    pending = [c for c in body["classes"] if c["missingFields"]]
    assert len(pending) == 1
    assert len(pending[0]["missingFields"]) == 3


async def test_d03_01_unresolved_identifiers_count_as_missing(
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

    body = await _grouping(client, dimension="type")
    card = body["classes"][0]
    assert card["missingFields"] == ["department", "user"]
    assert card["responsibleDepartmentName"] is None
    assert card["responsibleUserName"] is None


# ---------------------------------------------------------------------------
# D03.02 —— 补录后重分组 / 可见集合一致 / 非管理员与失权角色复验
# ---------------------------------------------------------------------------


async def test_d03_02_after_save_card_is_regrouped(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """保存补录后 ⇒ 卡片重分组（缺项清空、计数迁移、待维护数下降）。"""
    await _clean(dbSession)
    await _seedOrg(dbSession, "purchase", "采购部")
    await _seedUser(dbSession, "zhangmin", "张敏")
    row = await _makeClass(
        dbSession, name="采购订单", objectType=None, department=None, user=None
    )

    before = await _grouping(client, dimension="type")
    assert before["pendingCount"] == 1
    assert before["groups"][0]["kind"] == "pendingType"

    # 补录：写入对象类型 + 责任部门 + 责任人（显式带 null 语义 ⇒ 字段真的落库）
    resp = await client.put(
        f"/api/v1/ontology/classes/{row.id}",
        headers=ADMIN_HEADERS,
        json={
            "className": row.class_name,
            "objectType": "Transaction",
            "responsibleDepartment": "purchase",
            "responsibleUser": "zhangmin",
        },
    )
    assert resp.status_code == 200, resp.text

    after = await _grouping(client, dimension="type")
    assert after["pendingCount"] == 0
    kinds = {g["kind"]: g for g in after["groups"]}
    assert set(kinds) == {"type"}
    assert kinds["type"]["key"] == "Transaction"
    assert kinds["type"]["count"] == 1
    card = after["classes"][0]
    assert card["missingFields"] == []
    assert card["responsibleDepartmentName"] == "采购部"
    assert card["responsibleUserName"] == "张敏"

    # 责任维度：补录后从「待维护责任部门」迁到真实部门组
    ownerBody = await _grouping(client, dimension="owner")
    ownerKinds = {g["kind"]: g for g in ownerBody["groups"]}
    assert set(ownerKinds) == {"department"}
    assert ownerKinds["department"]["key"] == "purchase"


async def test_d03_02_card_visible_set_equals_list_visible_set(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """卡片视图与列表视图**同一可见集合** ⇒ 不会「列表看不到、卡片看到」。

    ⚠️ 这是「分组异常不得回落到更宽列表」的**数据面**前提：
    两个端点读的是同一张表、同一套过滤（活类）。
    """
    await _clean(dbSession)
    await _makeClass(dbSession, name="供应商")
    await _makeClass(
        dbSession, name="采购订单", objectType="Transaction", department="purchase",
        user="zhangmin",
    )

    grouping = await _grouping(client, dimension="type")
    listResp = await client.get("/api/v1/ontology/classes", headers=ADMIN_HEADERS)
    assert listResp.status_code == 200, listResp.text
    listed = listResp.json()

    assert grouping["total"] == len(listed)
    assert {c["id"] for c in grouping["classes"]} == {c["id"] for c in listed}
    assert {c["className"] for c in grouping["classes"]} == {
        c["className"] for c in listed
    }


async def test_d03_02_non_admin_and_revoked_role_cannot_maintain(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """非管理员 / 失权角色复验：**读开放**（看得见）但**写被拒**（403）。

    ⚠️ 本体类的读是共享知识资产（读开放）；写面是 admin-only
    （``PUT /ontology/classes/{id}`` = ``requireAdmin``）⇒
    「看得见」≠「改得动」；「类可读」也**不**推导「数据可读」。
    """
    await _clean(dbSession)
    row = await _makeClass(
        dbSession, name="采购订单", objectType=None, department=None, user=None
    )

    for headers in (NON_ADMIN_HEADERS, OWNER_DEPT_HEADERS):
        # 读：开放（非 admin 也能拿到卡片分组）
        readResp = await client.get(f"{_GROUPING_URL}?dimension=type", headers=headers)
        assert readResp.status_code == 200, readResp.text
        assert readResp.json()["total"] == 1

        # 写：拒绝（非 admin 一律 403）
        writeResp = await client.put(
            f"/api/v1/ontology/classes/{row.id}",
            headers=headers,
            json={"className": row.class_name, "objectType": "Master"},
        )
        assert writeResp.status_code == 403, (headers, writeResp.status_code, writeResp.text)

    # 拒绝后**没有副作用**：类仍是原样
    await dbSession.refresh(row)
    assert row.object_type is None
    assert row.updated_time == row.created_time or row.object_type is None


async def test_d03_02_grouping_endpoint_rejects_unknown_dimension(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """非法维度 ⇒ 422（不静默回落到更宽列表）。"""
    await _clean(dbSession)
    resp = await client.get(f"{_GROUPING_URL}?dimension=bogus", headers=ADMIN_HEADERS)
    assert resp.status_code == 422, resp.text


async def test_d03_02_deep_link_class_not_found_is_404(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """深链指向不存在的类 ⇒ 404（前端据此给「不存在」提示，而不是空白）。"""
    await _clean(dbSession)
    resp = await client.get("/api/v1/ontology/classes/999999", headers=ADMIN_HEADERS)
    assert resp.status_code == 404, resp.text
