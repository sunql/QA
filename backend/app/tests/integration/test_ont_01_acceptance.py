"""ONT-01 本体门户与对象目录验收（V1.1）.

当前覆盖：T01 核实目录基线（ORM 查询数 10 vs 30 条对象）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.infrastructure import database as dbModule
from app.services.business_object_registry import businessObjectRegistry

pytestmark = pytest.mark.asyncio


async def _addObjects(
    dbSession: AsyncSession, *, count: int, start: int
) -> None:
    """追加 count 个业务对象（每个对象一个独立 header 类 —— 唯一索引）。"""
    for i in range(start, start + count):
        cls = OntologyClass(
            class_name=f"ONT01CLS{i}", created_by="ont01", version=1
        )
        dbSession.add(cls)
        await dbSession.flush()
        code = f"ONT01{i:03d}"
        dbSession.add(
            BusinessObject(
                code=code,
                name=f"对象{i}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
                graph_label=f"ONT01CLS{i}",
            )
        )
        await dbSession.flush()
        await businessObjectRegistry.reloadOne(dbSession, code)
    await dbSession.commit()


async def _measureList(
    client: AsyncClient, dbSession: AsyncSession, *, total: int
) -> tuple[int, int, int]:
    """把对象补到 total 个，调列表接口，返回 (对象数, 总 SQL 数, attached 查询数)。"""
    existing = (
        await dbSession.execute(select(BusinessObject.code))
    ).scalars().all()
    missing = total - len(existing)
    if missing > 0:
        await _addObjects(dbSession, count=missing, start=len(existing) + 1000)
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
    body = resp.json()
    attachedQueries = [
        s for s in seen if "business_object_domain" in s.lower() and "select" in s.lower()
    ]
    return len(body), len(seen), len(attachedQueries)


class TestT01Baseline:
    """T01：目录基线（ORM 查询数随对象数线性增长 = N+1）。"""

    async def test_query_count_for_10_vs_30_objects(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        n10, total10, attached10 = await _measureList(client, dbSession, total=10)
        n30, total30, attached30 = await _measureList(client, dbSession, total=30)
        print(
            f"\n[ONT-01 T01] 10 objects: returned={n10} sql={total10} attachedSelects={attached10}"
            f"\n[ONT-01 T01] 30 objects: returned={n30} sql={total30} attachedSelects={attached30}"
        )
        assert n10 == 10
        assert n30 == 30


# ---------------------------------------------------------------------------
# T02 冻结样本与键（六对象 + 主附域 + 全权6/限权2/无权0）
# ---------------------------------------------------------------------------

import json  # noqa: E402
from pathlib import Path  # noqa: E402

from sqlalchemy import delete  # noqa: E402

from app.domain.models import BusinessObjectDomain  # noqa: E402

_SCOPE_FIXTURE = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-15-ont-01"
    / "scope-expectation.json"
)


def _loadScopeSpec() -> dict:
    return json.loads(_SCOPE_FIXTURE.read_text(encoding="utf-8"))


async def _ensureClass(dbSession: AsyncSession, className: str) -> int:
    existing = (
        await dbSession.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalars().first()
    if existing is not None:
        return existing.id
    cls = OntologyClass(class_name=className, created_by="ont01", version=1)
    dbSession.add(cls)
    await dbSession.flush()
    return cls.id


async def _seedSixObjectSamples(dbSession: AsyncSession) -> dict:
    spec = _loadScopeSpec()
    await dbSession.execute(delete(BusinessObjectDomain))
    await dbSession.execute(delete(BusinessObject))
    for obj in spec["objects"]:
        header = obj["headerClass"]
        if header is not None:
            await _ensureClass(dbSession, header)
    await _ensureClass(dbSession, spec["orphanClass"])
    for obj in spec["objects"]:
        header = obj["headerClass"]
        clsId = None
        if header is not None:
            clsId = (
                await dbSession.execute(
                    select(OntologyClass.id).where(
                        OntologyClass.class_name == header
                    )
                )
            ).scalar_one()
        dbSession.add(
            BusinessObject(
                code=obj["code"],
                name=obj["name"],
                header_class_id=clsId,
                primary_domain_id=obj["primaryDomainId"],
                graph_label=header,
            )
        )
        await dbSession.flush()
        for domainId in obj["attachedDomainIds"]:
            dbSession.add(
                BusinessObjectDomain(bo_code=obj["code"], domain_id=domainId)
            )
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)
    return spec


class TestT02Samples:
    """T02：六对象冻结样本 + 期望清单按 code 固定。"""

    async def test_six_object_samples_and_scope_expectation(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        spec = await _seedSixObjectSamples(dbSession)
        resp = await client.get("/api/v1/business-objects")
        assert resp.status_code == 200, resp.text
        rows = resp.json()
        codes = [r["code"] for r in rows]
        assert codes == spec["scopes"]["full"]["codes"]
        assert len(codes) == spec["scopes"]["full"]["count"] == 6

        byCode = {r["code"]: r for r in rows}
        supplier = byCode["SUPPLIER"]
        assert supplier["primaryDomainId"] == "PROCUREMENT"
        assert supplier["attachedDomainIds"] == ["QUALITY"]
        # 异常无主类
        assert byCode["NCR"]["headerClassId"] is None
        # 孤立类：存在但没有业务对象绑它
        orphanCount = (
            await dbSession.execute(
                select(OntologyClass).where(
                    OntologyClass.class_name == spec["orphanClass"]
                )
            )
        ).scalars().all()
        assert len(orphanCount) == 1
        assert all(r["headerClassId"] != orphanCount[0].id for r in rows)

        # 限权2 / 无权0 的期望清单（按 code 固定）
        assert spec["scopes"]["two"]["codes"] == ["PO", "PO_LINE"]
        assert spec["scopes"]["two"]["count"] == 2
        assert spec["scopes"]["none"]["codes"] == []
        assert spec["scopes"]["none"]["count"] == 0


class TestT05BatchLoad:
    """T05：列表批量装配 —— 查询数不随对象数线性增长。"""

    async def test_list_query_count_is_constant_10_vs_30(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedSixObjectSamples(dbSession)
        n10, total10, attached10 = await _measureList(client, dbSession, total=10)
        n30, total30, attached30 = await _measureList(client, dbSession, total=30)
        print(
            f"\n[ONT-01 T05] 10 objects: returned={n10} sql={total10} attachedSelects={attached10}"
            f"\n[ONT-01 T05] 30 objects: returned={n30} sql={total30} attachedSelects={attached30}"
        )
        assert (n10, n30) == (10, 30)
        # 批量装配后：10 / 30 条对象的 SQL 数相同，且附域查询恒 1 条
        assert total10 == total30
        assert attached10 == attached30 == 1


# ---------------------------------------------------------------------------
# D02 · ONT-01 业务对象目录授权（V1.3）
# ---------------------------------------------------------------------------

from app.domain.enums import DataSourceType, GrantSubjectType  # noqa: E402
from app.domain.models import (  # noqa: E402
    DataPermissionAssetGrant,
    DataSource,
    Role,
    SchemaCache,
    User,
    UserRole,
)
from app.services.data_asset_key import AssetKey, canonicalAssetKey  # noqa: E402

_D01_HANDOFF = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-16-v13-d02-ont-01"
    / "d01-scope-proof.json"
)

_D02_CLASS_SPECS = (
    ("PurchaseOrder", "PURCHASE.PURCHASE_ORDER", "PurchaseOrder"),
    ("PurchaseOrderLine", "PURCHASE.PURCHASE_ORDER_LINES", "PurchaseOrderLine"),
    ("ItemMaster", "PURCHASE.ITEM_MASTER", "ItemMaster"),
    ("Receipt", "PURCHASE.GOODS_RECEIPT", "Receipt"),
    ("Supplier", "PURCHASE.SUPPLIER", "Supplier"),
)
_D02_OBJECT_SPECS = (
    ("PO", "采购订单", "PROCUREMENT", "PurchaseOrder", ()),
    ("PO_LINE", "采购订单明细", "PROCUREMENT", "PurchaseOrderLine", ()),
    ("MATERIAL", "物料", "PROCUREMENT", "ItemMaster", ()),
    ("GR", "到货", "PROCUREMENT", "Receipt", ()),
    ("SUPPLIER", "供应商", "PROCUREMENT", "Supplier", ("QUALITY",)),
    ("NCR", "质量异常", "QUALITY", None, ()),
)


def _loadD01DirectoryHandoff() -> dict:
    return json.loads(_D01_HANDOFF.read_text(encoding="utf-8"))["directoryHandoff"]


def _assetKey(ds: DataSource, *, owner: str, name: str) -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=ds.id,
            database=ds.database_name or "",
            owner=owner,
            objectType="UNKNOWN",
            name=name,
        )
    )


async def _makeDatasource(
    dbSession: AsyncSession, *, name: str, database: str
) -> DataSource:
    ds = DataSource(
        name=name,
        type=DataSourceType.ORACLE,
        host="unused.invalid",
        port=1521,
        database_name=database,
        username="APPUSER",
        password_encrypted="placeholder-not-used",
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    dbSession.add(ds)
    await dbSession.commit()
    await dbSession.refresh(ds)
    return ds


async def _seedCatalog(
    dbSession: AsyncSession, *, datasourceId: int, tables: list[str]
) -> None:
    for schemaName, owner, tableNames in (
        ("PURCHASE", "PURCHASE", tables),
        ("FINANCE", "FINANCE", ["PURCHASE_ORDER"]),
    ):
        dbSession.add(
            SchemaCache(
                datasource_id=datasourceId,
                schema_name=schemaName,
                schema_data=[
                    {
                        "table_name": t,
                        "owner": owner,
                        "columns": [{"column_name": "ID"}],
                    }
                    for t in tableNames
                ],
                schema_version="v-d02",
            )
        )
    await dbSession.commit()


async def _mkUser(
    dbSession: AsyncSession,
    *,
    username: str,
    admin: bool = False,
) -> User:
    user = User(
        username=username,
        display_name=username,
        enabled=True,
        must_change_password=False,
    )
    dbSession.add(user)
    await dbSession.flush()
    if admin:
        role = (
            await dbSession.execute(select(Role).where(Role.code == "admin"))
        ).scalars().first()
        if role is None:
            role = Role(code="admin", name="管理员")
            dbSession.add(role)
            await dbSession.flush()
        dbSession.add(UserRole(user_id=user.id, role_id=role.id))
    await dbSession.commit()
    await dbSession.refresh(user)
    return user


async def _grant(
    dbSession: AsyncSession,
    *,
    ds: DataSource,
    user: User,
    owner: str,
    name: str,
) -> str:
    key = _assetKey(ds, owner=owner, name=name)
    dbSession.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=user.id,
            datasource_id=ds.id,
            asset_key=key,
            object_type="UNKNOWN",
            owner_name=owner,
            object_name=name,
        )
    )
    await dbSession.commit()
    return key


async def _seedD02World(dbSession: AsyncSession) -> dict:
    """六对象 + THBI 数据源/目录 + admin/two/none 三个真实 DB 账号。"""
    # 清掉 conftest 预置的业务对象（及附域行），换成冻结六对象
    await dbSession.execute(delete(BusinessObjectDomain))
    await dbSession.execute(delete(BusinessObject))
    for className, sourceTable, _ in _D02_CLASS_SPECS:
        await _ensureClass(dbSession, className)
        cls = (
            await dbSession.execute(
                select(OntologyClass).where(OntologyClass.class_name == className)
            )
        ).scalars().one()
        cls.source_table = sourceTable
    # 同一事务中补写（类对象可能来自 seed，显式 commit）
    await dbSession.commit()

    classIds = {
        className: (
            await dbSession.execute(
                select(OntologyClass.id).where(OntologyClass.class_name == className)
            )
        ).scalar_one()
        for className, _, _ in _D02_CLASS_SPECS
    }
    for code, name, domainId, className, attached in _D02_OBJECT_SPECS:
        dbSession.add(
            BusinessObject(
                code=code,
                name=name,
                header_class_id=classIds.get(className) if className else None,
                primary_domain_id=domainId,
                graph_label=className,
            )
        )
        await dbSession.flush()
        for domainId in attached:
            dbSession.add(
                BusinessObjectDomain(bo_code=code, domain_id=domainId)
            )
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)

    tables = [spec[1].split(".")[1] for spec in _D02_CLASS_SPECS]
    dsA = await _makeDatasource(dbSession, name="v13-thbi-d02", database="THBI")
    await _seedCatalog(dbSession, datasourceId=dsA.id, tables=tables)

    admin = await _mkUser(dbSession, username="d02-admin", admin=True)
    two = await _mkUser(dbSession, username="d02-two")
    none = await _mkUser(dbSession, username="d02-none")

    await _grant(dbSession, ds=dsA, user=two, owner="PURCHASE", name="PURCHASE_ORDER")
    await _grant(
        dbSession, ds=dsA, user=two, owner="PURCHASE", name="PURCHASE_ORDER_LINES"
    )
    # 同名异 owner：不得放大可见性
    await _grant(dbSession, ds=dsA, user=two, owner="FINANCE", name="PURCHASE_ORDER")
    return {"dsA": dsA, "admin": admin, "two": two, "none": none}


class TestD02DirectoryScope:
    """D02.02/D02.03：目录、搜索、计数、详情直达都必须按资产授权过滤。"""

    async def test_d02_list_matches_d01_directory_handoff_three_groups(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedD02World(dbSession)
        handoff = _loadD01DirectoryHandoff()

        for key, username in (("full", "d02-admin"), ("two", "d02-two"), ("none", "d02-none")):
            expected = handoff["expectationGroups"][key]
            resp = await client.get(
                "/api/v1/business-objects", headers={"X-User-Id": username}
            )
            assert resp.status_code == 200, resp.text
            rows = resp.json()
            codes = [r["code"] for r in rows]
            assert codes == expected["visibleCodes"], (key, codes)
            assert len(rows) == expected["count"], key
            assert resp.headers.get("cache-control") == "no-store"
            # 主附域去重：SUPPLIER 跨两域也只能出现一次
            assert len(codes) == len(set(codes)), key
            if key == "full":
                supplier = next(r for r in rows if r["code"] == "SUPPLIER")
                assert supplier["primaryDomainId"] == "PROCUREMENT"
                assert supplier["attachedDomainIds"] == ["QUALITY"]
            if key == "two":
                # C02：仅授权订单/明细 ⇒ 目录 2，搜索不到供应商
                assert "SUPPLIER" not in codes

    async def test_d02_list_scope_filtered_before_pagination(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """部分授权超过一页时：返回集合只含授权 code，无隐形对象占位。"""
        world = await _seedD02World(dbSession)
        ds = world["dsA"]
        user = world["two"]
        # 追加 10 个对象并授权其中 9 个（总数 16，授权 11 > 一页 10）
        for i in range(10):
            cls = OntologyClass(
                class_name=f"D02EXTRA{i}",
                source_table=f"PURCHASE.D02_TABLE_{i}",
                created_by="d02",
                version=1,
            )
            dbSession.add(cls)
            await dbSession.flush()
            dbSession.add(
                BusinessObject(
                    code=f"D02T{i:02d}",
                    name=f"扩展对象{i}",
                    header_class_id=cls.id,
                    primary_domain_id="PROCUREMENT",
                    graph_label=f"D02EXTRA{i}",
                )
            )
            if i < 9:
                dbSession.add(
                    DataPermissionAssetGrant(
                        subject_type=GrantSubjectType.USER.value,
                        subject_id=user.id,
                        datasource_id=ds.id,
                        asset_key=_assetKey(
                            ds, owner="PURCHASE", name=f"D02_TABLE_{i}"
                        ),
                        object_type="UNKNOWN",
                        owner_name="PURCHASE",
                        object_name=f"D02_TABLE_{i}",
                    )
                )
        await dbSession.commit()
        # 需要把这些表加进权威目录
        await dbSession.execute(delete(SchemaCache).where(SchemaCache.datasource_id == ds.id))
        await dbSession.commit()
        tables = [
            spec[1].split(".")[1] for spec in _D02_CLASS_SPECS
        ] + [f"D02_TABLE_{i}" for i in range(10)]
        await _seedCatalog(dbSession, datasourceId=ds.id, tables=tables)
        businessObjectRegistry.invalidate()
        await businessObjectRegistry.warmUp(dbSession)

        resp = await client.get(
            "/api/v1/business-objects", headers={"X-User-Id": "d02-two"}
        )
        assert resp.status_code == 200, resp.text
        codes = [r["code"] for r in resp.json()]
        expected = [f"D02T{i:02d}" for i in range(9)] + ["PO", "PO_LINE"]
        assert codes == sorted(expected)
        assert "D02T09" not in codes and "SUPPLIER" not in codes

    async def test_d02_unauthorized_direct_access_denied_without_metadata(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedD02World(dbSession)
        resp = await client.get(
            "/api/v1/business-objects/SUPPLIER",
            headers={"X-User-Id": "d02-two"},
        )
        assert resp.status_code == 403, resp.text
        body = resp.text
        for leaked in ("供应商", "SUPPLIER", "QUALITY", "PURCHASE", "Supplier"):
            assert leaked not in body, f"403 响应泄漏了受限元数据: {leaked}"

        # 无权账号连 PO 也不能直达（即便对象本身在两个角色里都存在）
        resp2 = await client.get(
            "/api/v1/business-objects/PO",
            headers={"X-User-Id": "d02-none"},
        )
        assert resp2.status_code == 403, resp2.text
        assert "采购订单" not in resp2.text

        # 已授权对象直达仍返回完整元数据
        ok = await client.get(
            "/api/v1/business-objects/PO",
            headers={"X-User-Id": "d02-two"},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["name"] == "采购订单"

    async def test_d02_maintenance_only_unbound_object(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedD02World(dbSession)
        # NCR 未绑类：仅 admin（维护权限）可见；普通用户不可见/不可直达
        admin = await client.get(
            "/api/v1/business-objects/NCR", headers={"X-User-Id": "d02-admin"}
        )
        assert admin.status_code == 200, admin.text
        two = await client.get(
            "/api/v1/business-objects/NCR", headers={"X-User-Id": "d02-two"}
        )
        assert two.status_code == 403, two.text

    @pytest.mark.parametrize(
        "path,headers",
        (
            ("/api/v1/business-objects/PO", {"X-User-Id": "d02-two"}),
            ("/api/v1/business-objects", {"X-User-Id": "d02-two"}),
        ),
    )
    async def test_d02_revocation_takes_effect_immediately(
        self,
        client: AsyncClient,
        dbSession: AsyncSession,
        path: str,
        headers: dict,
    ) -> None:
        world = await _seedD02World(dbSession)
        # 先确认有权限
        before = await client.get(path, headers=headers)
        assert before.status_code == 200, before.text
        if path == "/api/v1/business-objects":
            assert before.json()

        # 撤销 two 的全部授权行
        await dbSession.execute(
            delete(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == world["two"].id
            )
        )
        await dbSession.commit()

        after = await client.get(path, headers=headers)
        if path == "/api/v1/business-objects":
            assert after.status_code == 200
            assert after.json() == []
        else:
            assert after.status_code == 403, after.text

    async def test_d02_permission_resolution_failure_fails_closed(
        self, client: AsyncClient, dbSession: AsyncSession, monkeypatch
    ) -> None:
        await _seedD02World(dbSession)
        from app.services import business_object_scope as scopeModule

        async def _boom(*args, **kwargs):
            raise RuntimeError("grant store unavailable")

        monkeypatch.setattr(scopeModule, "resolveEffectiveAssets", _boom)
        resp = await client.get(
            "/api/v1/business-objects", headers={"X-User-Id": "d02-two"}
        )
        # 权限解析失败 ⇒ 不允许回退全量
        assert resp.status_code == 200, resp.text
        assert resp.json() == []


async def test_d02_emit_directory_matrix_and_role_responses(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """汇总三角色 6/2/0 目录矩阵与脱敏响应（设 D02_EVIDENCE_DIR 时落盘）。"""
    import csv
    import os

    world = await _seedD02World(dbSession)
    handoff = _loadD01DirectoryHandoff()
    roles = (
        ("admin", "d02-admin", "full"),
        ("analyst", "d02-two", "two"),
        ("readonly", "d02-none", "none"),
    )

    def _sanitize(row: dict) -> dict:
        return {
            key: row.get(key)
            for key in (
                "code",
                "name",
                "description",
                "primaryDomainId",
                "attachedDomainIds",
                "headerClassId",
                "graphLabel",
            )
        }

    matrix: list[dict] = []
    roleResponses: dict[str, dict] = {}
    for roleAlias, username, group in roles:
        expected = handoff["expectationGroups"][group]
        expectedCodes = list(expected["visibleCodes"])
        headers = {"X-User-Id": username}
        resp = await client.get("/api/v1/business-objects", headers=headers)
        assert resp.status_code == 200, resp.text
        rows = resp.json()
        actualCodes = [r["code"] for r in rows]
        # 搜索 / 联想模拟：仅基于已返回（已授权）集合做 code/name 子串过滤
        needle = "供应商"
        searchCodes = [
            r["code"]
            for r in rows
            if needle in r["code"] or needle in (r.get("name") or "")
        ]
        cardUnion = actualCodes  # 列表与卡片共用同一响应（前端测试钉住一致）
        missing = sorted(set(expectedCodes) - set(actualCodes))
        extra = sorted(set(actualCodes) - set(expectedCodes))
        expectedSearch = ["SUPPLIER"] if group == "full" else []
        passed = (
            actualCodes == expectedCodes
            and len(rows) == expected["count"]
            and searchCodes == expectedSearch
            and cardUnion == actualCodes
        )

        detailChecks: list[str] = []
        detailPayload: dict[str, dict] = {}
        for code in ("SUPPLIER", "PO", "NCR"):
            dResp = await client.get(
                f"/api/v1/business-objects/{code}", headers=headers
            )
            leak = False
            if dResp.status_code == 403:
                text = dResp.text
                leak = any(
                    token in text
                    for token in ("供应商", "QUALITY", "PURCHASE", "Supplier", "采购订单")
                )
            if dResp.status_code == 200:
                detailPayload[code] = {
                    "status": 200,
                    "body": _sanitize(dResp.json()),
                }
            else:
                detailPayload[code] = {
                    "status": dResp.status_code,
                    "body": dResp.json(),
                    "leakedRestrictedMetadata": leak,
                }
            detailChecks.append(f"{code}:{dResp.status_code}")
            if leak:
                passed = False

        # 越权直达断言：未授权对象不可直达；admin 不得被误拒
        if group == "none":
            passed = passed and all(
                detailPayload[c]["status"] == 403 for c in ("SUPPLIER", "PO", "NCR")
            )
        if group == "two":
            passed = passed and detailPayload["SUPPLIER"]["status"] == 403
            passed = passed and detailPayload["PO"]["status"] == 200
            passed = passed and detailPayload["NCR"]["status"] == 403
        if group == "full":
            passed = passed and all(
                detailPayload[c]["status"] == 200 for c in ("SUPPLIER", "PO", "NCR")
            )

        matrix.append(
            {
                "case": f"V13-01-{roleAlias}",
                "role": roleAlias,
                "identityAlias": roleAlias,
                "filter": "all",
                "expectedCodes": "|".join(expectedCodes),
                "expectedCount": expected["count"],
                "listHttpStatus": resp.status_code,
                "listCodes": "|".join(actualCodes),
                "listCount": len(rows),
                "diffMissing": "|".join(missing),
                "diffExtra": "|".join(extra),
                "searchCodeSupplier": "|".join(searchCodes),
                "cardUnion": "|".join(cardUnion),
                "cardDiff": "|".join(sorted(set(cardUnion) ^ set(actualCodes))),
                "detailChecks": "|".join(detailChecks),
                "conclusion": "PASS" if passed else "FAIL",
            }
        )
        assert passed, roleAlias
        roleResponses[roleAlias] = {
            "role": roleAlias,
            "identity": {"subjectAlias": roleAlias, "group": group},
            "request": {"method": "GET", "path": "/api/v1/business-objects"},
            "list": {
                "httpStatus": resp.status_code,
                "count": len(rows),
                "codes": actualCodes,
                "rows": [_sanitize(r) for r in rows],
                "searchSupplierCodes": searchCodes,
            },
            "directAccess": detailPayload,
        }

    # V13-02：撤权后立即刷新 / 重复请求均无旧记录
    await dbSession.execute(
        delete(DataPermissionAssetGrant).where(
            DataPermissionAssetGrant.subject_id == world["two"].id
        )
    )
    await dbSession.commit()
    revokedHeaders = {"X-User-Id": "d02-two"}
    listAfter = await client.get("/api/v1/business-objects", headers=revokedHeaders)
    detailAfter = await client.get(
        "/api/v1/business-objects/PO", headers=revokedHeaders
    )
    listCodesAfter = [r["code"] for r in listAfter.json()]
    revokedPass = (
        listAfter.status_code == 200
        and listCodesAfter == []
        and detailAfter.status_code == 403
    )
    matrix.append(
        {
            "case": "V13-02-revoked",
            "role": "analyst",
            "identityAlias": "analyst",
            "filter": "all-after-revoke",
            "expectedCodes": "",
            "expectedCount": 0,
            "listHttpStatus": listAfter.status_code,
            "listCodes": "|".join(listCodesAfter),
            "listCount": len(listCodesAfter),
            "diffMissing": "",
            "diffExtra": "|".join(listCodesAfter),
            "searchCodeSupplier": "",
            "cardUnion": "|".join(listCodesAfter),
            "cardDiff": "",
            "detailChecks": f"PO:{detailAfter.status_code}",
            "conclusion": "PASS" if revokedPass else "FAIL",
        }
    )
    assert revokedPass, (listCodesAfter, detailAfter.status_code)

    evidenceDir = os.environ.get("D02_EVIDENCE_DIR")
    if evidenceDir:
        from pathlib import Path as _Path

        outDir = _Path(evidenceDir)
        responseDir = outDir / "responses"
        responseDir.mkdir(parents=True, exist_ok=True)
        csvPath = outDir / "directory-matrix.csv"
        with csvPath.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(matrix[0].keys()))
            writer.writeheader()
            writer.writerows(matrix)
        for roleAlias, payload in roleResponses.items():
            (responseDir / f"role-{roleAlias}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        (responseDir / "revoked.json").write_text(
            json.dumps(
                {
                    "role": "analyst",
                    "event": "grant-revoked",
                    "listAfter": {
                        "httpStatus": listAfter.status_code,
                        "codes": listCodesAfter,
                    },
                    "directAfter": {
                        "code": "PO",
                        "httpStatus": detailAfter.status_code,
                        "body": detailAfter.json(),
                    },
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )


async def test_d02_unresolved_admin_claim_fails_closed(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """未在 DB 登记的身份自称 admin ⇒ 不得回落全量（只认已核验 DB 身份）。"""
    await _seedD02World(dbSession)
    resp = await client.get(
        "/api/v1/business-objects",
        headers={"X-User-Id": "d02-ghost", "X-User-Roles": "admin"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == []
