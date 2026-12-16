"""本体类**详情直取的读侧 ACL**（ONT-01「详情直接访问复核」）。

背景：本体管理页的列表/卡片按 owner ACL 裁剪（admin 全量；非 admin 自己部门
拥有的），但**按 id 直取**若不过滤 ⇒「列表里看不到、按 id 就能看到」= 越权读出口。

本组用例锁住三条：
1. 非 admin 取**别的部门**的类 ⇒ 403（类本体与属清单都拦）；
2. 非 admin 取**自己部门**的类 ⇒ 200（正常路径不被误伤）；
3. admin ⇒ 200（旁路仍在）。

⚠️ 假绿防线：断言**状态码**（不是「有就行」）；403 与 200 都要覆盖。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass, OntologyProperty

pytestmark = pytest.mark.integration

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
SCOPED_HEADERS = {
    "X-User-Id": "scoped-user",
    "X-User-Roles": "user",
    "X-User-Departments": "purchase",
}


async def _clean(dbSession: AsyncSession) -> None:
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _makeClass(
    dbSession: AsyncSession,
    *,
    name: str,
    owner: str | None,
    withProperty: bool = True,
) -> OntologyClass:
    row = OntologyClass(
        class_name=name,
        class_alias=f"{name}-别名",
        source_table=f"T_{name}",
        object_type="Transaction",
        # object_owner = ACL 归属（创建者部门）
        object_owner=owner,
        version=1,
    )
    if withProperty:
        row.properties = [
            OntologyProperty(
                property_name="CODE", data_type="STRING", source_column="CODE"
            )
        ]
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def test_other_department_class_detail_is_forbidden(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """别的部门的类：按 id 直取 ⇒ 403（类本体 + 属性清单都拦）。"""
    await _clean(dbSession)
    row = await _makeClass(dbSession, name="别人的类", owner="quality")

    resp = await client.get(f"/api/v1/ontology/classes/{row.id}", headers=SCOPED_HEADERS)
    assert resp.status_code == 403, resp.text
    # 消息不暴露 owner / 部门等内部状态
    assert "quality" not in resp.text

    propsResp = await client.get(
        f"/api/v1/ontology/classes/{row.id}/properties", headers=SCOPED_HEADERS
    )
    assert propsResp.status_code == 403, propsResp.text


async def test_own_department_class_detail_is_allowed(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """自己部门的类：正常可读（不误伤）。"""
    await _clean(dbSession)
    row = await _makeClass(dbSession, name="我的类", owner="purchase")

    resp = await client.get(f"/api/v1/ontology/classes/{row.id}", headers=SCOPED_HEADERS)
    assert resp.status_code == 200, resp.text
    assert resp.json()["className"] == "我的类"

    propsResp = await client.get(
        f"/api/v1/ontology/classes/{row.id}/properties", headers=SCOPED_HEADERS
    )
    assert propsResp.status_code == 200, propsResp.text
    assert len(propsResp.json()) == 1


async def test_admin_bypasses_detail_acl(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """admin 旁路仍在（含无主类）。"""
    await _clean(dbSession)
    row = await _makeClass(dbSession, name="无主类", owner=None)

    resp = await client.get(f"/api/v1/ontology/classes/{row.id}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text

    propsResp = await client.get(
        f"/api/v1/ontology/classes/{row.id}/properties", headers=ADMIN_HEADERS
    )
    assert propsResp.status_code == 200, propsResp.text
