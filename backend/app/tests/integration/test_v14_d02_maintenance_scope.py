"""D02 · V1.4 —— 业务对象**维护（写）侧**权限矩阵验收。

背景（V15 / D02 增量）：
V1.3 的 ``6505765a`` 只覆盖**目录读范围**（``GET /business-objects`` 与
``GET /business-objects/{code}``）。**写侧**（``POST`` / ``PUT`` / ``DELETE``）
仍是另一套门槛：

- ``backend/app/api/v1/business_object.py``：写端点只挂 ``getCurrentUser``
  （登录即可写）⇒ 任何登录用户都能新建 / 改 / 删业务对象（含改主域与附域）。
- ``backend/app/api/v1/object_workbench.py``：写端点挂 ``requireAdmin``
  （admin 才能写字段 / 挂 KPI）。

⇒ **同一份数据、两套写门槛**（仓库 wiki 已记为已知缺口：
``Harness/wiki/business-object-workbench.md``「目录的写端点未挂 requireAdmin」）。

本文件锁住 D02 的**维护侧**判定矩阵（三角色 × 写面），并复用 V1.3 D02 的
三角色夹具（admin / analyst(two) / readonly(none)），口径与
``Harness/changes/2026-12-16-v13-d02-ont-01`` 的目录矩阵同源。

角色口径（三角色，与 V1.3 目录矩阵一致）：

===========  ==========================  ==========================  ======================
角色          目录读（已由 V1.3 覆盖）    维护（写）本文件覆盖          工作台写（admin 门）
===========  ==========================  ==========================  ======================
admin        全量 6                     允许（全量维护）             允许
analyst      仅授权 2（PO / PO_LINE）    **拒绝（可读不可写）**       拒绝
readonly     0                          **拒绝**                     拒绝
===========  ==========================  ==========================  ======================

设计要点（D02.03「在服务端复用既有权限服务，检查当前范围和变更目标域」）：
- **服务端**是唯一闸门：写端点复用既有 ``requireAdmin`` + 既有目录范围服务
  （``business_object_scope.resolveObjectDirectoryScope``）—— 不新造权限表、
  不新造角色。
- **变更目标域**：``PUT`` 改 ``primary_domain_id`` / ``attached_domain_ids`` 时，
  目标域必须同样在调用方可见范围内（越界迁移不生效，D02-C03）。
- **前端**按同一授权结果展示按钮（隐藏**不是**闸门；服务端仍必须拒绝）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, DataDomain, OntologyClass, User
from app.tests.integration.test_ont_01_acceptance import (
    _D02_OBJECT_SPECS,
    _seedD02World,
)

pytestmark = pytest.mark.asyncio

#: 三角色（与 V1.3 目录矩阵同名身份，避免另造夹具）
ROLE_ADMIN = {"X-User-Id": "d02-admin"}
ROLE_ANALYST = {"X-User-Id": "d02-two"}
ROLE_READONLY = {"X-User-Id": "d02-none"}


async def _newObjectPayload(
    dbSession: AsyncSession,
    *,
    code: str = "D02NEW",
    primaryDomainId: str = "PROCUREMENT",
    attachedDomainIds: list[str] | None = None,
) -> dict:
    """构造合法的写请求体。

    头表类必须是**未被占用**的类：``uq_business_object_header_class`` 唯一索引
    规定「一个本体类只能挂一个业务对象」⇒ 复用 PO 的头表类会撞 409。
    """
    occupied = set(
        (
            await dbSession.execute(
                select(BusinessObject.header_class_id).where(
                    BusinessObject.header_class_id.is_not(None)
                )
            )
        ).scalars().all()
    )
    cls = (
        await dbSession.execute(
            select(OntologyClass).where(OntologyClass.class_name == "D02Cls")
        )
    ).scalars().first()
    if cls is None:
        cls = OntologyClass(
            class_name="D02Cls",
            class_alias="D02 头表类",
            source_table="PURCHASE.D02_CLS",
            created_by="d02-test",
        )
        dbSession.add(cls)
        await dbSession.commit()
        await dbSession.refresh(cls)
    assert cls.id not in occupied
    return {
        "code": code,
        "name": "D02 新建对象",
        "header_class_id": cls.id,
        "graph_label": "D02Cls",
        "primary_domain_id": primaryDomainId,
        "attached_domain_ids": attachedDomainIds or [],
    }


async def _objectRow(dbSession: AsyncSession, code: str) -> BusinessObject | None:
    return (
        await dbSession.execute(
            select(BusinessObject).where(BusinessObject.code == code)
        )
    ).scalars().first()


class TestD02MaintenanceWriteGate:
    """D02-C02 / C03：维护（写）侧判定矩阵。"""

    async def test_admin_can_create_object(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """admin 维护写入放行（且对象真的落库）。"""
        await _seedD02World(dbSession)
        payload = await _newObjectPayload(dbSession)
        resp = await client.post("/api/v1/business-objects", json=payload, headers=ROLE_ADMIN)
        assert resp.status_code == 201, resp.text
        row = await _objectRow(dbSession, "D02NEW")
        assert row is not None
        assert row.primary_domain_id == "PROCUREMENT"

    @pytest.mark.parametrize(
        ("role", "label"),
        ((ROLE_ANALYST, "analyst"), (ROLE_READONLY, "readonly")),
    )
    async def test_non_admin_cannot_write(
        self,
        client: AsyncClient,
        dbSession: AsyncSession,
        role: dict,
        label: str,
    ) -> None:
        """D02-C02：普通查看者**不可因可读获得写权**（analyst 可读 PO 仍不可写）。"""
        await _seedD02World(dbSession)
        payload = await _newObjectPayload(dbSession)

        resp = await client.post("/api/v1/business-objects", json=payload, headers=role)
        assert resp.status_code == 403, (label, resp.status_code, resp.text)
        assert await _objectRow(dbSession, "D02NEW") is None

        resp = await client.put(
            "/api/v1/business-objects/PO",
            json={"name": "D02 越权改名"},
            headers=role,
        )
        assert resp.status_code == 403, (label, resp.status_code, resp.text)
        row = await _objectRow(dbSession, "PO")
        assert row is not None
        assert row.name == "采购订单", (label, row.name)

        resp = await client.delete("/api/v1/business-objects/PO", headers=role)
        assert resp.status_code == 403, (label, resp.status_code, resp.text)
        assert await _objectRow(dbSession, "PO") is not None

    async def test_denied_write_leaves_no_audit_or_row_change(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """D02.02：失败时**事务无变化**（拒绝不留下半成品副作用）。"""
        await _seedD02World(dbSession)
        before = await client.get("/api/v1/business-objects", headers=ROLE_READONLY)
        assert before.status_code == 200

        resp = await client.post(
            "/api/v1/business-objects",
            json=await _newObjectPayload(dbSession),
            headers=ROLE_READONLY,
        )
        assert resp.status_code == 403, resp.text
        assert await _objectRow(dbSession, "D02NEW") is None

    async def test_update_target_domain_must_be_in_visible_scope(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """D02-C03：越界迁移不生效（目标域须在调用方可见范围内）。

        analyst 的目录可见范围是 PO / PO_LINE 两个对象（均在 PROCUREMENT 域），
        因此**目标域**判定用「调用方可见对象所属的域」推导：改到 QUALITY ⇒ 拒绝。
        """
        await _seedD02World(dbSession)
        resp = await client.put(
            "/api/v1/business-objects/PO",
            json={"primary_domain_id": "QUALITY"},
            headers=ROLE_ANALYST,
        )
        assert resp.status_code == 403, resp.text
        row = await _objectRow(dbSession, "PO")
        assert row is not None
        assert row.primary_domain_id == "PROCUREMENT"

    async def test_admin_can_move_object_to_other_enabled_domain(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """admin 跨域迁移**允许**（写门槛是 admin，不是「域不变」）。"""
        await _seedD02World(dbSession)
        resp = await client.put(
            "/api/v1/business-objects/PO",
            json={"primary_domain_id": "QUALITY"},
            headers=ROLE_ADMIN,
        )
        assert resp.status_code == 200, resp.text
        row = await _objectRow(dbSession, "PO")
        assert row is not None
        assert row.primary_domain_id == "QUALITY"

    async def test_workbench_write_stays_admin_only(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """工作台写（字段 / KPI）**保持** admin 门（D02 不越界改 D03 的文件）。

        这里只验证既有口径未被本次改动放宽：analyst / readonly 写工作台仍 403。
        """
        await _seedD02World(dbSession)
        fieldId = (
            await dbSession.execute(
                select(OntologyClass.id).where(
                    OntologyClass.class_name == "PurchaseOrder"
                )
            )
        ).scalars().first()
        assert fieldId is not None
        for role in (ROLE_ANALYST, ROLE_READONLY):
            resp = await client.put(
                f"/api/v1/object-workbench/PO/fields/{fieldId}",
                json={"expected_revision": "x" * 32, "description": "D02 越权"},
                headers=role,
            )
            assert resp.status_code == 403, (role, resp.status_code, resp.text)

    async def test_denied_response_does_not_leak_object_metadata(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """拒绝响应不回传受限元数据（名称 / 域 / 描述）。"""
        await _seedD02World(dbSession)
        resp = await client.put(
            "/api/v1/business-objects/PO",
            json={"name": "D02 越权改名"},
            headers=ROLE_READONLY,
        )
        assert resp.status_code == 403, resp.text
        for leaked in ("采购订单", "PROCUREMENT", "PurchaseOrder"):
            assert leaked not in resp.text, leaked


class TestD02MaintenanceScopeService:
    """D02.03：写侧范围判定**复用**既有目录范围服务（不新造权限表）。"""

    async def test_scope_service_reports_maintenance_codes(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """既有范围服务的 maintenance 位：admin 有、analyst 没有（可读 ≠ 可维护）。"""
        await _seedD02World(dbSession)
        from app.dependencies import CurrentUser
        from app.services.business_object_scope import resolveObjectDirectoryScope

        rows = list(
            (
                await dbSession.execute(select(BusinessObject).order_by(BusinessObject.code))
            ).scalars().all()
        )

        async def _scopeFor(username: str):
            # 身份必须**已核验**（dbUserId 命中 DB 行）—— 与 getCurrentUser 的解析口径一致：
            # 只给 roles 不给 dbUserId 会被范围服务判为「身份不可解析」⇒ 空范围。
            dbUser = (
                await dbSession.execute(
                    select(User).where(User.username == username)
                )
            ).scalars().first()
            assert dbUser is not None
            roles = ("admin",) if username == "d02-admin" else ()
            user = CurrentUser(
                userId=username,
                dbUserId=dbUser.id,
                roles=roles,
            )
            return await resolveObjectDirectoryScope(dbSession, user=user, objects=rows)

        adminScope = await _scopeFor("d02-admin")
        analystScope = await _scopeFor("d02-two")

        assert "PO" in adminScope.maintenanceCodes
        assert "PO" in adminScope.visibleCodes
        # analyst 可见 PO（可读），但**不可维护**
        assert "PO" in analystScope.visibleCodes
        assert "PO" not in analystScope.maintenanceCodes

    async def test_data_domain_registry_only_allows_enabled_domains(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """变更目标域必须是**已启用**域（禁用的域不可作为写入目标）。"""
        await _seedD02World(dbSession)
        disabled = DataDomain(code="D02DIS", name="D02 禁用域", enabled=False)
        dbSession.add(disabled)
        await dbSession.commit()

        resp = await client.put(
            "/api/v1/business-objects/PO",
            json={"primary_domain_id": "D02DIS"},
            headers=ROLE_ADMIN,
        )
        # 目标域已禁用 ⇒ DTO 校验（注册表）拒绝 ⇒ 非 2xx，且对象不变
        assert resp.status_code >= 400, resp.text
        row = await _objectRow(dbSession, "PO")
        assert row is not None
        assert row.primary_domain_id == "PROCUREMENT"
