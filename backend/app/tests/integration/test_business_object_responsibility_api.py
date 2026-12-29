"""业务对象**责任归属**接口契约测试（UI-B03 · V1.3）。

真实 PostgreSQL + 完整 API 链路（仓库硬规则：禁止 sqlite 内存库、禁止直调 service）。

覆盖：
- 列表 / 详情都返回责任归属（部门标识 + 显示名、责任人标识 + 显示名）；
- 头表类无责任元数据 ⇒ 四项皆 null（**空值可辨识**）；
- 标识解析不到实体 ⇒ 标识保留、显示名为空（未建立关联 = 未填）；
- **不得泄露 ``object_owner``**（ACL 归属列）；
- 发布字段随契约下发（权威发布指针，见 ``test_business_object_publish_api.py``）；
- **不可见对象不得经新增字段泄露受限元数据**（与 resolveObjectDirectoryScope 同口径）；
- **禁止逐条取数**：列表 SQL 数与对象数无关。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType
from app.domain.models import BusinessObject, DataSource, OntologyClass
from app.infrastructure import database as dbModule
from app.models.rbac import Organization, User
from app.services.business_object_registry import businessObjectRegistry

pytestmark = pytest.mark.asyncio

_DEPT_CODE = "B03_DEPT"
_DEPT_NAME = "B03 责任部门"
_OWNER_USERNAME = "b03_owner"
_OWNER_DISPLAY = "B03 责任人"
_ACL_OWNER = "B03_ACL_OWNER_SECRET"


async def _seedOrganization(dbSession: AsyncSession) -> None:
    dbSession.add(Organization(code=_DEPT_CODE, name=_DEPT_NAME))
    await dbSession.commit()


async def _seedUser(dbSession: AsyncSession) -> None:
    dbSession.add(
        User(
            username=_OWNER_USERNAME,
            display_name=_OWNER_DISPLAY,
            enabled=True,
            must_change_password=False,
        )
    )
    await dbSession.commit()


async def _newHeaderClass(
    dbSession: AsyncSession,
    name: str,
    *,
    department: str | None = None,
    user: str | None = None,
    objectOwner: str | None = None,
) -> int:
    """造独立头表类（rule ②：一个本体类只能挂一个业务对象）。"""
    cls = OntologyClass(
        class_name=name,
        created_by="test-b03",
        version=1,
        responsible_department=department,
        responsible_user=user,
        object_owner=objectOwner,
    )
    dbSession.add(cls)
    await dbSession.commit()
    await dbSession.refresh(cls)
    return cls.id


async def _newObject(
    dbSession: AsyncSession,
    *,
    code: str,
    headerClassId: int | None,
) -> None:
    dbSession.add(
        BusinessObject(
            code=code,
            name=f"对象{code}",
            header_class_id=headerClassId,
            primary_domain_id="PROCUREMENT",
            graph_label=None,
        )
    )
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, code)


async def _rows(client: AsyncClient) -> dict:
    resp = await client.get("/api/v1/business-objects")
    assert resp.status_code == 200, resp.text
    return {row["code"]: row for row in resp.json()}


class TestResponsibilityContract:
    """正向：列表与详情都带真实责任归属。"""

    async def test_list_and_detail_carry_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedOrganization(dbSession)
        await _seedUser(dbSession)
        headerId = await _newHeaderClass(
            dbSession,
            "B03Supplier",
            department=_DEPT_CODE,
            user=_OWNER_USERNAME,
            objectOwner=_ACL_OWNER,
        )
        await _newObject(dbSession, code="B03SUPPLIER", headerClassId=headerId)

        rows = await _rows(client)
        row = rows["B03SUPPLIER"]
        assert row["responsibleDepartment"] == _DEPT_CODE
        assert row["responsibleDepartmentName"] == _DEPT_NAME
        assert row["responsibleUser"] == _OWNER_USERNAME
        assert row["responsibleUserName"] == _OWNER_DISPLAY

        resp = await client.get("/api/v1/business-objects/B03SUPPLIER")
        assert resp.status_code == 200, resp.text
        detail = resp.json()
        assert detail["responsibleDepartment"] == _DEPT_CODE
        assert detail["responsibleDepartmentName"] == _DEPT_NAME
        assert detail["responsibleUser"] == _OWNER_USERNAME
        assert detail["responsibleUserName"] == _OWNER_DISPLAY

    async def test_acl_owner_is_not_exposed_as_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """``object_owner`` 是 ACL 归属 ⇒ 不得作为「责任人」下发。"""
        await _seedOrganization(dbSession)
        await _seedUser(dbSession)
        headerId = await _newHeaderClass(
            dbSession,
            "B03AclOnly",
            department=_DEPT_CODE,
            user=_OWNER_USERNAME,
            objectOwner=_ACL_OWNER,
        )
        await _newObject(dbSession, code="B03ACLONLY", headerClassId=headerId)

        resp = await client.get("/api/v1/business-objects")
        assert resp.status_code == 200, resp.text
        assert _ACL_OWNER not in resp.text
        row = next(r for r in resp.json() if r["code"] == "B03ACLONLY")
        assert row["responsibleUser"] == _OWNER_USERNAME
        assert "objectOwner" not in row
        assert "object_owner" not in row

    async def test_missing_responsibility_is_all_null(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """头表类上没有责任元数据 ⇒ 四项皆 null（空值可辨识，不回落成假值）。"""
        headerId = await _newHeaderClass(dbSession, "B03NoOwner")
        await _newObject(dbSession, code="B03NOOWNER", headerClassId=headerId)

        row = (await _rows(client))["B03NOOWNER"]
        assert row["responsibleDepartment"] is None
        assert row["responsibleDepartmentName"] is None
        assert row["responsibleUser"] is None
        assert row["responsibleUserName"] is None

    async def test_object_without_header_class_has_null_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _newObject(dbSession, code="B03NOHEADER", headerClassId=None)
        row = (await _rows(client))["B03NOHEADER"]
        assert row["responsibleDepartment"] is None
        assert row["responsibleUserName"] is None

    async def test_unresolvable_identifiers_keep_code_and_null_name(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """组织/用户被删 ⇒ 标识保留、显示名为空（未建立关联 = 未填）。"""
        headerId = await _newHeaderClass(
            dbSession,
            "B03Ghost",
            department="B03_GHOST_DEPT",
            user="b03_ghost_user",
        )
        await _newObject(dbSession, code="B03GHOST", headerClassId=headerId)

        row = (await _rows(client))["B03GHOST"]
        assert row["responsibleDepartment"] == "B03_GHOST_DEPT"
        assert row["responsibleDepartmentName"] is None
        assert row["responsibleUser"] == "b03_ghost_user"
        assert row["responsibleUserName"] is None

    async def test_contract_carries_publish_fields(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """契约带**权威发布指针**派生的发布字段（UI-B03 · 迁移 0234）。

        指针为空 ⇒ 三个字段皆 null（**未知**：不回落成「已发布」）。
        发布字段的**写路径与状态派生**另见
        ``test_business_object_publish_api.py``。
        """
        headerId = await _newHeaderClass(dbSession, "B03StatusProbe")
        await _newObject(dbSession, code="B03STATUS", headerClassId=headerId)

        resp = await client.get("/api/v1/business-objects")
        assert resp.status_code == 200, resp.text
        row = next(r for r in resp.json() if r["code"] == "B03STATUS")
        assert row["publishStatus"] is None
        assert row["publishedReleaseId"] is None
        assert row["publishedReleaseVersion"] is None
        # 禁止的推导字段不得出现（enabled / 是否关联本体 ⇒ 不是发布状态）
        assert "enabled" not in row
        assert "isPublished" not in row


class TestResponsibilityScope:
    """权限口径：不可见对象不得经新增字段泄露受限元数据。"""

    async def test_invisible_object_does_not_leak_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedOrganization(dbSession)
        await _seedUser(dbSession)
        headerId = await _newHeaderClass(
            dbSession,
            "B03Restricted",
            department=_DEPT_CODE,
            user=_OWNER_USERNAME,
        )
        await _newObject(dbSession, code="B03RESTRICTED", headerClassId=headerId)
        # 一个真实 DB 账号（非 admin）+ 一个数据源 ⇒ 走 fail-closed 的授权解析
        dbSession.add(
            User(
                username="b03_nobody",
                display_name="B03 无权账号",
                enabled=True,
                must_change_password=False,
            )
        )
        dbSession.add(
            DataSource(
                name="B03_DS",
                type=DataSourceType.ORACLE,
                host="unused.invalid",
                port=1521,
                database_name="B03DB",
                username="APPUSER",
                password_encrypted="placeholder-not-used",
                is_active=True,
            )
        )
        await dbSession.commit()

        headers = {"X-User-Id": "b03_nobody"}
        resp = await client.get("/api/v1/business-objects", headers=headers)
        assert resp.status_code == 200, resp.text
        codes = [row["code"] for row in resp.json()]
        assert "B03RESTRICTED" not in codes
        # 整个响应体都不得出现受限元数据
        assert _DEPT_NAME not in resp.text
        assert _OWNER_DISPLAY not in resp.text

        resp2 = await client.get(
            "/api/v1/business-objects/B03RESTRICTED", headers=headers
        )
        assert resp2.status_code == 403, resp2.text
        for leaked in (_DEPT_NAME, _OWNER_DISPLAY, _DEPT_CODE, _OWNER_USERNAME, "B03RESTRICTED"):
            assert leaked not in resp2.text, f"403 响应泄漏了受限元数据: {leaked}"


class TestResponsibilityBatch:
    """禁止逐条取数：列表 SQL 数与对象数无关。"""

    async def test_query_count_is_constant_across_object_counts(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        counts: list[int] = []
        for total in (10, 30):
            await _ensureObjectCount(dbSession, total)
            engine = dbModule.getEngine()
            seen: list[str] = []

            def _record(conn, cursor, statement, params, context, executemany):
                seen.append(" ".join(statement.split()))

            event.listen(engine.sync_engine, "before_cursor_execute", _record)
            try:
                resp = await client.get("/api/v1/business-objects")
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", _record)
            assert resp.status_code == 200, resp.text
            counts.append(len(seen))
        print(f"\n[UI-B03] 列表 SQL 数：10 对象={counts[0]} / 30 对象={counts[1]}")
        assert counts[0] == counts[1], (
            f"责任归属装配疑似逐条取数：{counts[0]} != {counts[1]}"
        )


async def _ensureObjectCount(dbSession: AsyncSession, total: int) -> None:
    """把业务对象补到 total 个（每个对象一个独立头表类）。"""
    existing = (
        await dbSession.execute(select(BusinessObject.code))
    ).scalars().all()
    missing = total - len(existing)
    if missing <= 0:
        return
    # 类名与对象码都要**全局唯一**（``uq_ontology_class_name_version`` /
    # ``business_object`` 主键）⇒ 用已存在行数做偏移，重复调用不撞约束。
    offset = len(existing)
    for i in range(offset, offset + missing):
        cls = OntologyClass(
            class_name=f"B03BULK{i}",
            created_by="b03",
            version=1,
            responsible_department=_DEPT_CODE,
            responsible_user=_OWNER_USERNAME,
        )
        dbSession.add(cls)
        await dbSession.flush()
        code = f"B03BULK{i:03d}"
        dbSession.add(
            BusinessObject(
                code=code,
                name=f"批量对象{i}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
            )
        )
        await dbSession.flush()
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)
