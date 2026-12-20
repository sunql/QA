"""D03 · V1.4 —— 「生效绑定」的计数与明细（真实 PG + 完整 API 链路）。

对应 **V22**（绑定 /effective 条数泄漏）与 D03.04 的四类场景：
**父失效 / 子超期 / 候选 / 冻结版本下确认**，外加**分页总数**口径。

口径（不可越）
----------------
- **父** = 源绑定（``procurement_source_binding``）；**子** = 属性绑定
  （``procurement_property_binding``）；
- 「生效」= 已确认（``is_candidate=False``）**且**未失效（``valid_to IS NULL``）；
- **父一旦确认 ⇒ 子集合冻结**（不能再增删子行）⇒ 「冻结版本下确认」= 409；
- 登录即可见的读面只有两个端点：``GET /effective``（计数）与
  ``GET /effective/properties``（明细）⇒ **这两者不得泄漏候选 / 已失效行**。

⚠️ 假绿防线
------------
1. 断言**具体条数**（不是「大于 0」）；
2. 候选 / 孤儿态**直接写库构造**（API 造不出来 ⇒ 只能构造才能验读路径）；
3. 状态码逐条钉死（403/404/409/422）。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource, OntologyClass, OntologyProperty
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)

pytestmark = pytest.mark.integration

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
USER_HEADERS = {"X-User-Id": "plain-user", "X-User-Roles": "user"}

_BASE = "/api/v1/procurement-bindings"

#: 已失效行的有效期窗（CHECK：valid_to > valid_from ⇒ 起点必须更早）
_EXPIRED_FROM = datetime(2025, 1, 1, tzinfo=timezone.utc)
_EXPIRED_TO = datetime(2026, 1, 1, tzinfo=timezone.utc)


async def _clean(dbSession: AsyncSession) -> None:
    await dbSession.execute(
        delete(ProcurementPropertyBinding).where(
            ProcurementPropertyBinding.id.is_not(None)
        )
    )
    await dbSession.execute(
        delete(ProcurementSourceBinding).where(ProcurementSourceBinding.id.is_not(None))
    )
    # ⚠️ **不删** ontology_class：夹具已种入业务对象（FK 引用 header 类）⇒
    # 删类会撞 FK。本组用例的类名带 D03 前缀 ⇒ 天然与种子不撞。
    await dbSession.execute(delete(OntologyProperty).where(OntologyProperty.id.is_not(None)))
    await dbSession.commit()


async def _seedClass(dbSession: AsyncSession, name: str) -> OntologyClass:
    row = OntologyClass(class_name=name, version=1)
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def _seedProperty(
    dbSession: AsyncSession, classId: int, name: str
) -> OntologyProperty:
    row = OntologyProperty(
        class_id=classId,
        property_name=name,
        data_type="varchar",
        is_primary_key=False,
        is_foreign_key=False,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def _seedDatasource(dbSession: AsyncSession, name: str = "DS_D03") -> DataSource:
    row = DataSource(
        name=name,
        type="mysql",
        host="x",
        port=3306,
        database_name="x",
        username="x",
        password_encrypted="x",
        is_active=True,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def _seedBinding(
    dbSession: AsyncSession,
    *,
    classId: int,
    datasourceId: int,
    isCandidate: bool = True,
    validTo: datetime | None = None,
    sourceTable: str = "t_d03",
) -> ProcurementSourceBinding:
    """直接写库造一条源绑定（**候选**或已确认）。

    ⚠️ CHECK 约束（0154）：
    - ``is_candidate=False`` ⇒ ``confirmed_by`` / ``confirmed_time`` **必填**；
    - ``valid_to IS NULL OR valid_to > valid_from`` ⇒ 失效行必须给更早的
      ``valid_from``；
    - 活跃唯一索引 (class, ds, schema, table, role) ⇒ 同组用例要用不同
      ``source_table``。
    """
    row = ProcurementSourceBinding(
        class_id=classId,
        datasource_id=datasourceId,
        schema_name="public",
        source_table=sourceTable,
        binding_role="BASE",
        is_candidate=isCandidate,
        confirmed_by=None if isCandidate else "d03-admin",
        confirmed_time=None if isCandidate else datetime(2025, 6, 1, tzinfo=timezone.utc),
        valid_from=_EXPIRED_FROM if validTo is not None else datetime.now(timezone.utc),
        valid_to=validTo,
        created_by="d03",
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def _seedPropertyBinding(
    dbSession: AsyncSession,
    *,
    sourceBindingId: int,
    propertyId: int,
    isCandidate: bool = True,
    validTo: datetime | None = None,
    keyOrdinal: int = 1,
) -> ProcurementPropertyBinding:
    row = ProcurementPropertyBinding(
        source_binding_id=sourceBindingId,
        property_id=propertyId,
        # ⚠️ source_column NOT NULL（0154）
        source_column=f"col_{propertyId}",
        key_ordinal=keyOrdinal,
        is_candidate=isCandidate,
        confirmed_by=None if isCandidate else "d03-admin",
        confirmed_time=None if isCandidate else datetime(2025, 6, 1, tzinfo=timezone.utc),
        valid_from=_EXPIRED_FROM if validTo is not None else datetime.now(timezone.utc),
        valid_to=validTo,
        created_by="d03",
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row

async def _seedFixture(
    dbSession: AsyncSession,
) -> tuple[OntologyClass, DataSource, list[OntologyProperty]]:
    """一套最小夹具：1 个类 + 2 个属性 + 1 个数据源。

    ⚠️ 属性绑定有 FK → ``ontology_property.id`` ⇒ 必须先有真实属性行。
    """
    cls = await _seedClass(dbSession, "D03_采购订单")
    props = [await _seedProperty(dbSession, cls.id, f"p{i}") for i in (1, 2)]
    ds = await _seedDatasource(dbSession)
    return cls, ds, props


async def _effectiveCount(client: AsyncClient, headers: dict[str, str]) -> int:
    """``GET /effective`` 里某个绑定的 propertyCount（登录可见的计数面）。"""
    resp = await client.get(f"{_BASE}/effective", headers=headers)
    assert resp.status_code == 200, resp.text
    return int(resp.json()[0]["propertyCount"]) if resp.json() else 0


# ---------------------------------------------------------------------------
# D03.04 —— 计数与明细：父失效 / 子超期 / 候选
# ---------------------------------------------------------------------------


async def test_d03_04_effective_count_excludes_candidate_children(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**候选**子行 ⇒ 计数与明细**都不出现**（直接写库构造：API 造不出来）。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False
    )
    # 一个生效子 + 一个候选子（**直接写库** ⇒ 绕过「父确认后子集合冻结」）
    await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession,
        sourceBindingId=source.id,
        propertyId=props[1].id,
        isCandidate=True,
        keyOrdinal=2,
    )

    # 计数面（登录即可见）：只数生效子 ⇒ 1
    assert await _effectiveCount(client, USER_HEADERS) == 1

    # 明细面（登录即可见）：只列生效子 ⇒ 1 行
    detail = await client.get(f"{_BASE}/effective/properties", headers=USER_HEADERS)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()) == 1
    assert detail.json()[0]["propertyId"] == props[0].id

    # ⚠️ 候选子行的 id 不出现在明细里（逐行核对）
    assert all(row["propertyId"] != props[1].id for row in detail.json())


async def test_d03_04_effective_count_excludes_expired_children(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**子超期**（valid_to 非空）⇒ 计数与明细都不出现。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession,
        sourceBindingId=source.id,
        propertyId=props[1].id,
        isCandidate=False,
        validTo=_EXPIRED_TO,
        keyOrdinal=2,
    )

    assert await _effectiveCount(client, USER_HEADERS) == 1
    detail = await client.get(f"{_BASE}/effective/properties", headers=USER_HEADERS)
    assert detail.status_code == 200, detail.text
    assert len(detail.json()) == 1
    assert detail.json()[0]["propertyId"] == props[0].id


async def test_d03_04_orphan_child_of_expired_parent_is_not_leaked(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """**父失效**但子仍有效（孤儿态，直接写库构造）⇒ 明细里**不出现**。

    ⚠️ API 路径造不出孤儿态（失效父会级联失效子）⇒ 只能直接写库构造，
    才能验读路径自己的「父未失效」谓词（**冗余防御**，不是级联的副产物）。
    """
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession,
        classId=cls.id,
        datasourceId=ds.id,
        isCandidate=False,
        validTo=_EXPIRED_TO,
    )
    await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )

    # 父已失效 ⇒ 父本身不在生效视图里
    effective = await client.get(f"{_BASE}/effective", headers=USER_HEADERS)
    assert effective.status_code == 200, effective.text
    assert effective.json() == []

    # 明细里也不该出现这个孤儿子行
    detail = await client.get(f"{_BASE}/effective/properties", headers=USER_HEADERS)
    assert detail.status_code == 200, detail.text
    assert detail.json() == []


async def test_d03_04_effective_only_list_count_is_self_consistent(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """``GET /?effectiveOnly=true`` 的 propertyCount 与 ``GET /effective`` **一致**。

    ⚠️ D03 · V1.4 修复点：此前该端点虽按「生效」过滤**源绑定行**，却仍用
    **全量**口径统计属性条数 ⇒ 同一绑定在两个端点给出两个不同的
    ``propertyCount``（计数与明细不自洽）。
    """
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession,
        sourceBindingId=source.id,
        propertyId=props[1].id,
        isCandidate=True,
        keyOrdinal=2,
    )

    only = await client.get(f"{_BASE}?effectiveOnly=true", headers=ADMIN_HEADERS)
    assert only.status_code == 200, only.text
    assert len(only.json()) == 1
    effectiveOnlyCount = int(only.json()[0]["propertyCount"])

    effective = await client.get(f"{_BASE}/effective", headers=USER_HEADERS)
    assert effective.status_code == 200, effective.text
    effectiveCount = int(effective.json()[0]["propertyCount"])

    # ⚠️ 两个「生效」视图必须给出同一个条数
    assert effectiveOnlyCount == effectiveCount == 1


async def test_d03_04_admin_detail_count_matches_detail_rows(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """admin 详情端点：``propertyCount`` 与**列出的行数**一致（含候选）。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )
    await _seedPropertyBinding(
        dbSession,
        sourceBindingId=source.id,
        propertyId=props[1].id,
        isCandidate=True,
        keyOrdinal=2,
    )

    resp = await client.get(f"{_BASE}/{source.id}", headers=ADMIN_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["binding"]["propertyCount"] == len(body["properties"]) == 2


# ---------------------------------------------------------------------------
# D03.04 —— 冻结版本下确认（状态码）
# ---------------------------------------------------------------------------


async def test_d03_04_confirm_child_under_confirmed_parent_is_409(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """父已确认（子集合**冻结**）后再确认子 ⇒ **409**。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False
    )
    child = await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=True
    )

    resp = await client.post(
        f"{_BASE}/{source.id}/properties/{child.id}/confirm", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 409, resp.text


async def test_d03_04_reconfirm_confirmed_child_is_409(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """重复确认已是确认态的子 ⇒ **409**。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=True
    )
    child = await _seedPropertyBinding(
        dbSession, sourceBindingId=source.id, propertyId=props[0].id, isCandidate=False
    )

    resp = await client.post(
        f"{_BASE}/{source.id}/properties/{child.id}/confirm", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 409, resp.text


async def test_d03_04_confirm_expired_child_is_422(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """确认一个**已失效**的子 ⇒ **422**。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    source = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=True
    )
    child = await _seedPropertyBinding(
        dbSession,
        sourceBindingId=source.id,
        propertyId=props[0].id,
        isCandidate=True,
        validTo=_EXPIRED_TO,
    )

    resp = await client.post(
        f"{_BASE}/{source.id}/properties/{child.id}/confirm", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 422, resp.text


async def test_d03_04_confirm_child_with_wrong_parent_is_404(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """用 A 的父 id 去确认 B 的子 ⇒ **404**（文案不区分「不存在」与「不属于」）。"""
    await _clean(dbSession)
    cls, ds, props = await _seedFixture(dbSession)
    sourceA = await _seedBinding(
        dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=True
    )
    # ⚠️ 活跃唯一索引 (class, ds, schema, table, role) ⇒ 两条源绑定须用不同源表
    sourceB = await _seedBinding(
        dbSession,
        classId=cls.id,
        datasourceId=ds.id,
        isCandidate=True,
        sourceTable="t_d03_b",
    )
    child = await _seedPropertyBinding(
        dbSession, sourceBindingId=sourceB.id, propertyId=props[0].id, isCandidate=True
    )

    resp = await client.post(
        f"{_BASE}/{sourceA.id}/properties/{child.id}/confirm", headers=ADMIN_HEADERS
    )
    assert resp.status_code == 404, resp.text


async def test_d03_04_non_admin_cannot_read_admin_views(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """admin 视图（候选 / 已失效）⇒ 非 admin **403**；生效视图 ⇒ 登录可见。"""
    await _clean(dbSession)
    cls = await _seedClass(dbSession, "D03_采购订单")
    ds = await _seedDatasource(dbSession)
    await _seedBinding(dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=True)

    denied = await client.get(f"{_BASE}", headers=USER_HEADERS)
    assert denied.status_code == 403, denied.text

    allowed = await client.get(f"{_BASE}/effective", headers=USER_HEADERS)
    assert allowed.status_code == 200, allowed.text


# ---------------------------------------------------------------------------
# D03.04 —— 分页总数
# ---------------------------------------------------------------------------


async def test_d03_04_no_server_side_pagination_total(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """绑定读面**无服务端分页** ⇒ 不存在「分页总数」口径（显式登记为 N/A）。

    ⚠️ 断言「端点不接受分页参数」⇒ 前端分页的 total 只能是**前端数组长度**
    （`ProcurementBindingsPage.tsx` 的 antd 默认行为）。
    """
    await _clean(dbSession)
    cls = await _seedClass(dbSession, "D03_采购订单")
    ds = await _seedDatasource(dbSession)
    await _seedBinding(dbSession, classId=cls.id, datasourceId=ds.id, isCandidate=False)

    resp = await client.get(f"{_BASE}/effective?limit=1&offset=1&page=2", headers=USER_HEADERS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 分页参数被忽略 ⇒ 返回**全量**且**不带** total 字段
    assert isinstance(body, list)
    assert len(body) == 1
    assert "total" not in body[0]
