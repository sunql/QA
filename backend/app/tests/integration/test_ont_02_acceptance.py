"""ONT-02 对象工作台与建模交互 —— 验收集成测试（V1.1）。

真实 PostgreSQL（专用测试库）+ 完整 API 链路（``client`` fixture 走 HTTP 入口）。

覆盖任务书最小验收矩阵：

| 编号 | 要求 | 本文件用例 |
|---|---|---|
| C01 | A01 | 订单头/明细/供应商切换只显示目标类字段 |
| C02 | A01 | 迟到响应不覆写当前对象（服务端口径：作用域按 code 隔离） |
| C03 | A02 | 新旧入口读同一字段的标识/单位/值域一致 |
| C04 | A02 | 共享字段展示受影响对象；缺少版本隔离时禁写 |
| C05 | A03 | 并发提交只有符合原版本者成功，冲突保留后提交者输入 |
| C07 | A04 | 空绑定禁查实例/禁发布；未验证关系不产生可执行 Join |
| C08 | A04 | 旧五页签功能与原权限不变（墓碑恢复仍可用） |
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    BusinessObject,
    DataPermissionAssetGrant,
    DataPermissionGrant,
    DataSource,
    OntologyClass,
    OntologyJoin,
    KpiCatalog,
    OntologyMetric,
    OntologyProperty,
    OntologyRelation,
)
from app.models.rbac import User
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.kpi_sql_compiler import loadAndCompileMetricSql

pytestmark = pytest.mark.asyncio

#: stub 身份：``X-User-Id`` 查无 DB 账号 ⇒ 直接采用请求头里的角色。
ADMIN_HEADERS = {"X-User-Id": "ont02-admin", "X-User-Roles": "admin"}
VIEWER_HEADERS = {"X-User-Id": "ont02-viewer", "X-User-Roles": "user"}

WORKBENCH_URL = "/api/v1/object-workbench"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


async def _makeClass(
    dbSession: AsyncSession,
    name: str,
    *,
    sourceTable: str | None = None,
) -> OntologyClass:
    cls = OntologyClass(
        class_name=name,
        source_table=sourceTable,
        created_by="ont02",
        version=1,
    )
    dbSession.add(cls)
    await dbSession.commit()
    await dbSession.refresh(cls)
    return cls


async def _makeProperty(
    dbSession: AsyncSession,
    classId: int,
    name: str,
    *,
    alias: str | None = None,
    unit: str | None = None,
    allowedValues: list[str] | None = None,
    sourceColumn: str | None = None,
    dataType: str = "STRING",
) -> OntologyProperty:
    prop = OntologyProperty(
        class_id=classId,
        property_name=name,
        property_alias=alias,
        data_type=dataType,
        unit=unit,
        allowed_values=allowedValues,
        source_column=sourceColumn,
        is_primary_key=False,
        is_foreign_key=False,
    )
    dbSession.add(prop)
    await dbSession.commit()
    await dbSession.refresh(prop)
    return prop


async def _makeObject(
    dbSession: AsyncSession,
    code: str,
    name: str,
    headerClassId: int | None,
    *,
    domain: str = "PROCUREMENT",
) -> BusinessObject:
    obj = BusinessObject(
        code=code,
        name=name,
        header_class_id=headerClassId,
        primary_domain_id=domain,
        graph_label=None,
        created_by="ont02",
    )
    dbSession.add(obj)
    await dbSession.commit()
    await dbSession.refresh(obj)
    return obj


async def _makeJoin(
    dbSession: AsyncSession,
    sourceClassId: int,
    targetClassId: int,
    *,
    sourceColumns: list[str],
    targetColumns: list[str],
) -> OntologyJoin:
    join = OntologyJoin(
        source_class_id=sourceClassId,
        source_columns=sourceColumns,
        target_class_id=targetClassId,
        target_columns=targetColumns,
        join_type="INNER",
        relation_type="foreign_key",
        join_key=f"{sourceClassId}:{','.join(sourceColumns)}->"
        f"{targetClassId}:{','.join(targetColumns)}",
        created_by="ont02",
    )
    dbSession.add(join)
    await dbSession.commit()
    await dbSession.refresh(join)
    return join


async def _seedProcurementGraph(
    dbSession: AsyncSession,
) -> dict[str, object]:
    """采购域最小图：订单头 / 订单明细 / 供应商（头行经 Join 绑定）。

    - ``PurchaseOrder``  ← 订单头（PO 独占）
    - ``PurchaseOrderLine`` ← 订单明细（PO_LINE 独占，但被 PO 作用域包含 ⇒ 共享）
    - ``Supplier`` ← 供应商（SUPPLIER 独占）
    """
    order = await _makeClass(
        dbSession, "Ont02OrderHeader", sourceTable="PURCHASE.ONT02_ORDER"
    )
    line = await _makeClass(
        dbSession, "Ont02OrderLine", sourceTable="PURCHASE.ONT02_ORDER_LINES"
    )
    supplier = await _makeClass(
        dbSession, "Ont02Supplier", sourceTable="PURCHASE.ONT02_SUPPLIER"
    )
    material = await _makeClass(
        dbSession, "Ont02Material", sourceTable="PURCHASE.ONT02_MATERIAL"
    )
    await _makeJoin(
        dbSession,
        order.id,
        line.id,
        sourceColumns=["ORDER_NO"],
        targetColumns=["ORDER_NO"],
    )
    promiseDate = await _makeProperty(
        dbSession,
        order.id,
        "ONT02_PROMISE_DATE",
        alias="承诺日期",
        dataType="DATETIME",
        sourceColumn="ONT02_PROMISE_DATE",
    )
    await _makeProperty(
        dbSession,
        order.id,
        "ONT02_AMT",
        alias="订单金额",
        unit="元",
        dataType="DECIMAL",
        sourceColumn="ONT02_AMT",
    )
    lineProp = await _makeProperty(
        dbSession,
        line.id,
        "ONT02_LINE_AMT",
        alias="行金额",
        unit="元",
        dataType="DECIMAL",
        sourceColumn="ONT02_LINE_AMT",
    )
    supplierProp = await _makeProperty(
        dbSession,
        supplier.id,
        "ONT02_SUPPLIER_NAME",
        alias="供应商名称",
        sourceColumn="ONT02_SUPPLIER_NAME",
    )
    materialProp = await _makeProperty(
        dbSession,
        material.id,
        "ONT02_MATERIAL_NAME",
        alias="物料名称",
        sourceColumn="ONT02_MATERIAL_NAME",
    )
    await _makeObject(dbSession, "ONT02PO", "采购订单", order.id)
    await _makeObject(dbSession, "ONT02PO_LINE", "采购订单明细", line.id)
    await _makeObject(dbSession, "ONT02SUPPLIER", "供应商", supplier.id)
    await _makeObject(dbSession, "ONT02MATERIAL", "物料", material.id)
    return {
        "order": order,
        "line": line,
        "supplier": supplier,
        "material": material,
        "promiseDate": promiseDate,
        "lineProp": lineProp,
        "supplierProp": supplierProp,
        "materialProp": materialProp,
    }


def _fieldByTechnicalName(
    payload: dict, technicalName: str
) -> dict | None:
    for field in payload.get("fields", []):
        if field.get("technicalName") == technicalName:
            return field
    return None


# ---------------------------------------------------------------------------
# C01 / C02（A01）：按对象切换只看目标类的字段
# ---------------------------------------------------------------------------


class TestObjectScope:
    async def test_c01_po_scope_contains_header_and_line_only(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C01：从采购订单进入，只看到订单头 + 订单明细字段，不含供应商字段。"""
        await _seedProcurementGraph(dbSession)

        resp = await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()

        technicalNames = {f["technicalName"] for f in body["fields"]}
        assert "ONT02_PROMISE_DATE" in technicalNames
        assert "ONT02_LINE_AMT" in technicalNames
        assert "ONT02_SUPPLIER_NAME" not in technicalNames

        classNames = {c["className"] for c in body["classes"]}
        assert classNames == {"Ont02OrderHeader", "Ont02OrderLine"}

    async def test_c01_supplier_scope_is_isolated(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C01：切到供应商后只显示供应商字段（作用域按绑定隔离，不按同名推断）。"""
        await _seedProcurementGraph(dbSession)

        resp = await client.get(f"{WORKBENCH_URL}/ONT02SUPPLIER", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()

        technicalNames = {f["technicalName"] for f in body["fields"]}
        assert technicalNames == {"ONT02_SUPPLIER_NAME"}
        assert {c["className"] for c in body["classes"]} == {"Ont02Supplier"}

    async def test_c02_scope_does_not_leak_between_codes(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C02：不同 code 的作用域互不串用（服务端隔离；前端迟到响应另测）。"""
        await _seedProcurementGraph(dbSession)

        po = (
            await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        ).json()
        supplier = (
            await client.get(f"{WORKBENCH_URL}/ONT02SUPPLIER", headers=ADMIN_HEADERS)
        ).json()

        poFieldIds = {f["id"] for f in po["fields"]}
        supplierFieldIds = {f["id"] for f in supplier["fields"]}
        assert poFieldIds & supplierFieldIds == set()
        assert po["revision"] != supplier["revision"]


# ---------------------------------------------------------------------------
# C03（A02）：新旧入口读同一字段
# ---------------------------------------------------------------------------


class TestFieldIdentity:
    async def test_c03_same_field_identity_across_entries(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C03：旧属性接口与工作台读同一字段 ⇒ 标识/单位/值域一致。"""
        seed = await _seedProcurementGraph(dbSession)
        promiseDate = seed["promiseDate"]
        assert isinstance(promiseDate, OntologyProperty)
        await dbSession.execute(
            OntologyProperty.__table__.update()
            .where(OntologyProperty.id == promiseDate.id)
            .values(allowed_values=["2026-01-01", "2026-12-31"])
        )
        await dbSession.commit()

        oldResp = await client.get(
            "/api/v1/ontology/properties", headers=ADMIN_HEADERS
        )
        assert oldResp.status_code == 200, oldResp.text
        oldRows = {r["id"]: r for r in oldResp.json()}

        newResp = await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        assert newResp.status_code == 200, newResp.text
        newField = _fieldByTechnicalName(newResp.json(), "ONT02_PROMISE_DATE")
        assert newField is not None

        oldRow = oldRows[newField["id"]]
        assert oldRow["propertyName"] == newField["technicalName"]
        assert oldRow["unit"] == newField["unit"]
        assert oldRow["allowedValues"] == newField["allowedValues"]


# ---------------------------------------------------------------------------
# C04（A02）：共享字段 → 展示影响 + 禁写
# ---------------------------------------------------------------------------


class TestSharedFieldIsolation:
    async def test_c04_shared_field_reports_impact_and_is_not_editable(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C04：PO 作用域里的明细类字段被 PO / PO_LINE 共享 ⇒ 展示受影响对象。"""
        await _seedProcurementGraph(dbSession)

        resp = await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()

        lineField = _fieldByTechnicalName(body, "ONT02_LINE_AMT")
        assert lineField is not None
        assert lineField["editable"] is False
        assert set(lineField["impactObjectCodes"]) == {"ONT02PO", "ONT02PO_LINE"}

        # 头表类同样被 PO_LINE 通过 Join 绑定看到 ⇒ 也是共享类
        headerField = _fieldByTechnicalName(body, "ONT02_PROMISE_DATE")
        assert headerField is not None
        assert headerField["editable"] is False
        assert set(headerField["impactObjectCodes"]) == {"ONT02PO", "ONT02PO_LINE"}

        # 独占类（无任何绑定）⇒ 可写
        materialResp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL", headers=ADMIN_HEADERS
        )
        materialBody = materialResp.json()
        exclusiveField = _fieldByTechnicalName(materialBody, "ONT02_MATERIAL_NAME")
        assert exclusiveField is not None
        assert exclusiveField["editable"] is True
        assert exclusiveField["impactObjectCodes"] == []

    async def test_c04_shared_field_write_is_blocked(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C04：共享字段写入 ⇒ 409 SHARED_FIELD_BLOCKED（缺少版本隔离）。"""
        seed = await _seedProcurementGraph(dbSession)
        lineProp = seed["lineProp"]
        assert isinstance(lineProp, OntologyProperty)

        readResp = await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        field = _fieldByTechnicalName(readResp.json(), "ONT02_LINE_AMT")
        assert field is not None

        resp = await client.put(
            f"{WORKBENCH_URL}/ONT02PO/fields/{lineProp.id}",
            headers=ADMIN_HEADERS,
            json={"expectedRevision": field["revision"], "unit": "美元"},
        )
        assert resp.status_code == 409, resp.text
        details = resp.json().get("details") or {}
        assert details.get("code") == "SHARED_FIELD_BLOCKED"
        assert set(details.get("impactObjectCodes", [])) == {"ONT02PO", "ONT02PO_LINE"}

        await dbSession.refresh(lineProp)
        assert lineProp.unit == "元"


# ---------------------------------------------------------------------------
# C05（A03）：并发冲突
# ---------------------------------------------------------------------------


class TestOptimisticConcurrency:
    async def test_c05_second_writer_gets_conflict_and_keeps_input(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C05：两个账号同版本提交 ⇒ 后提交者 409，服务端值不被覆盖。"""
        seed = await _seedProcurementGraph(dbSession)
        materialProp = seed["materialProp"]
        assert isinstance(materialProp, OntologyProperty)

        readResp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL", headers=ADMIN_HEADERS
        )
        field = _fieldByTechnicalName(readResp.json(), "ONT02_MATERIAL_NAME")
        assert field is not None
        staleRevision = field["revision"]

        first = await client.put(
            f"{WORKBENCH_URL}/ONT02MATERIAL/fields/{materialProp.id}",
            headers={**ADMIN_HEADERS, "X-User-Id": "ont02-writer-a"},
            json={"expectedRevision": staleRevision, "businessName": "物料名称A"},
        )
        assert first.status_code == 200, first.text

        second = await client.put(
            f"{WORKBENCH_URL}/ONT02MATERIAL/fields/{materialProp.id}",
            headers={**ADMIN_HEADERS, "X-User-Id": "ont02-writer-b"},
            json={"expectedRevision": staleRevision, "businessName": "物料名称B"},
        )
        assert second.status_code == 409, second.text
        details = second.json().get("details") or {}
        assert details.get("code") == "REVISION_CONFLICT"
        assert details.get("currentRevision") != staleRevision
        assert details.get("current", {}).get("businessName") == "物料名称A"

        await dbSession.refresh(materialProp)
        assert materialProp.property_alias == "物料名称A"

    async def test_c05_non_admin_cannot_write_workbench(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C05：非 admin 写工作台 ⇒ 403（原入口权限不变，见 C08）。"""
        seed = await _seedProcurementGraph(dbSession)
        materialProp = seed["materialProp"]
        assert isinstance(materialProp, OntologyProperty)
        readResp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL", headers=VIEWER_HEADERS
        )
        field = _fieldByTechnicalName(readResp.json(), "ONT02_MATERIAL_NAME")
        assert field is not None

        resp = await client.put(
            f"{WORKBENCH_URL}/ONT02MATERIAL/fields/{materialProp.id}",
            headers=VIEWER_HEADERS,
            json={"expectedRevision": field["revision"], "businessName": "越权改名"},
        )
        assert resp.status_code == 403, resp.text


# ---------------------------------------------------------------------------
# C07（A04）：空绑定禁查实例/禁发布；未验证关系不产生 Join
# ---------------------------------------------------------------------------


class TestUnboundAndUnverifiedRelation:
    async def test_c07_unbound_object_cannot_query_or_publish(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C07：空绑定对象 ⇒ 不可查实例、不可发布（服务端判定，非前端过滤）。"""
        await _makeObject(dbSession, "ONT02NCR", "质量异常", None, domain="QUALITY")

        resp = await client.get(f"{WORKBENCH_URL}/ONT02NCR", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["bound"] is False
        assert body["capabilities"]["canQueryInstances"] is False
        assert body["capabilities"]["canPublish"] is False
        assert any("未绑定" in reason for reason in body["capabilities"]["reasons"])

    async def test_c07_semantic_relation_without_join_produces_no_sql(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C07：未验证的语义关系不产生可执行 Join（编译器只认 ontology_join）。"""
        left = await _makeClass(
            dbSession, "Ont02RatioLeft", sourceTable="PURCHASE.RATIO_LEFT"
        )
        right = await _makeClass(
            dbSession, "Ont02RatioRight", sourceTable="PURCHASE.RATIO_RIGHT"
        )
        relation = OntologyRelation(
            source_class_id=left.id,
            target_class_id=right.id,
            relation_type="RELATED_TO",
            description="未验证关系",
            created_by="ont02",
        )
        dbSession.add(relation)
        metric = OntologyMetric(
            metric_name="ONT02_RATIO",
            formula="SUM(L.AMT)/SUM(R.AMT)",
            agg_function="SUM",
            metric_type="RATIO",
            numerator_measure={
                "agg": "SUM",
                "expr": "ONT02_AMT",
                "filter": None,
                "class_id": left.id,
                "class_alias": None,
            },
            denominator_measure={
                "agg": "SUM",
                "expr": "ONT02_AMT",
                "filter": None,
                "class_id": right.id,
                "class_alias": None,
            },
            created_by="ont02",
        )
        dbSession.add(metric)
        await dbSession.commit()
        await dbSession.refresh(metric)

        compiled = await loadAndCompileMetricSql(
            dbSession, metric, datasourceType="postgresql"
        )
        assert compiled.ok is False, compiled.sql
        assert compiled.sql is None
        assert "join" in (compiled.reason or "").lower()

        workbench = (
            await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        )
        assert workbench.status_code in (200, 404)

    async def test_c07_workbench_marks_relation_without_join(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C07：工作台把语义关系与可执行 Join 分开标注（未验证 ⇒ 无可执行 Join）。"""
        order = await _makeClass(
            dbSession, "Ont02RelHeader", sourceTable="PURCHASE.REL_HEADER"
        )
        other = await _makeClass(
            dbSession, "Ont02RelOther", sourceTable="PURCHASE.REL_OTHER"
        )
        dbSession.add(
            OntologyRelation(
                source_class_id=order.id,
                target_class_id=other.id,
                relation_type="RELATED_TO",
                created_by="ont02",
            )
        )
        await _makeObject(dbSession, "ONT02RELBO", "关系对象", order.id)
        await dbSession.commit()

        resp = await client.get(f"{WORKBENCH_URL}/ONT02RELBO", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        relations = body["relations"]
        assert relations, "语义关系未出现在工作台"
        assert all(r["hasExecutableJoin"] is False for r in relations)
        assert body["joins"] == []


# ---------------------------------------------------------------------------
# C08（A04）：旧五页签功能与原权限不变
# ---------------------------------------------------------------------------


class TestLegacyRegression:
    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/ontology/classes",
            "/api/v1/ontology/properties",
            "/api/v1/ontology/metrics",
            "/api/v1/ontology/joins",
            "/api/v1/ontology/relations",
        ],
    )
    async def test_c08_legacy_read_endpoints_still_work(
        self, client: AsyncClient, dbSession: AsyncSession, path: str
    ) -> None:
        """C08：旧五页签读接口不受影响。"""
        await _seedProcurementGraph(dbSession)
        resp = await client.get(path, headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text

    async def test_c08_non_admin_keeps_legacy_property_write_permission(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C08：旧属性写入口权限不变（仍限 admin）⇒ 新工作台与旧入口同口径。"""
        seed = await _seedProcurementGraph(dbSession)
        materialProp = seed["materialProp"]
        assert isinstance(materialProp, OntologyProperty)
        denied = await client.put(
            f"/api/v1/ontology/properties/{materialProp.id}",
            headers=VIEWER_HEADERS,
            json={"property_alias": "旧入口改名"},
        )
        assert denied.status_code == 403, denied.text

        allowed = await client.put(
            f"/api/v1/ontology/properties/{materialProp.id}",
            headers=ADMIN_HEADERS,
            json={"property_alias": "旧入口改名"},
        )
        assert allowed.status_code == 200, allowed.text
        await dbSession.refresh(materialProp)
        assert materialProp.property_alias == "旧入口改名"

    async def test_c08_tombstone_restore_still_available(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """C08：墓碑类恢复能力保留（旧 ClassTab 的原能力）。

        墓碑行**直接置位**（不调删除接口）：删除路径会同步清 Milvus 向量，
        那是共享状态（需 flock 串行），与本包断言的「恢复能力」无关。
        """
        cls = await _makeClass(dbSession, "Ont02TombstoneClass")
        clsId = cls.id
        await dbSession.execute(
            OntologyClass.__table__.update()
            .where(OntologyClass.id == clsId)
            .values(valid_to=datetime.now(timezone.utc))
        )
        await dbSession.commit()

        restored = await client.post(
            f"/api/v1/ontology/classes/{clsId}/restore", headers=ADMIN_HEADERS
        )
        assert restored.status_code == 204, restored.text
        await dbSession.refresh(cls)
        assert cls.valid_to is None


# ---------------------------------------------------------------------------
# 对象级授权（P0-01 契约项 3：目录/工作台按资产授权判定可查询）
# ---------------------------------------------------------------------------


class TestObjectQueryAccess:
    async def _makeDatasource(
        self, dbSession: AsyncSession
    ) -> DataSource:
        ds = DataSource(
            name="ont02-ds",
            type="oracle",
            host="127.0.0.1",
            port=1521,
            database_name="THBI",
            username="ont02",
            password_encrypted="enc",
            is_active=True,
            table_acl_enabled=True,
            table_acl_asset_mode="asset",
        )
        dbSession.add(ds)
        await dbSession.commit()
        await dbSession.refresh(ds)
        return ds

    async def _makeUser(self, dbSession: AsyncSession, username: str) -> User:
        user = User(
            username=username,
            display_name=username,
            enabled=True,
            must_change_password=False,
        )
        dbSession.add(user)
        await dbSession.commit()
        await dbSession.refresh(user)
        return user

    async def test_granted_asset_allows_query_instances(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """有该表资产授权的主体 ⇒ 可查实例（服务端判定，非前端过滤）。"""
        await _seedProcurementGraph(dbSession)
        ds = await self._makeDatasource(dbSession)
        user = await self._makeUser(dbSession, "ont02-grantee")
        assetKey = canonicalAssetKey(
            AssetKey(
                datasourceId=ds.id,
                database="THBI",
                owner="PURCHASE",
                objectType="UNKNOWN",
                name="ONT02_MATERIAL",
            )
        )
        dbSession.add(
            DataPermissionAssetGrant(
                subject_type="USER",
                subject_id=user.id,
                datasource_id=ds.id,
                asset_key=assetKey,
                object_type="UNKNOWN",
                owner_name="PURCHASE",
                object_name="ONT02_MATERIAL",
            )
        )
        await dbSession.commit()

        resp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL",
            headers={"X-User-Id": "ont02-grantee", "X-User-Roles": "user"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["capabilities"]["canQueryInstances"] is True

    async def test_ungranted_user_cannot_query_instances(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """无授权主体 ⇒ 不可查实例（fail-closed）。"""
        await _seedProcurementGraph(dbSession)
        await self._makeDatasource(dbSession)
        await self._makeUser(dbSession, "ont02-nobody")

        resp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL",
            headers={"X-User-Id": "ont02-nobody", "X-User-Roles": "user"},
        )
        assert resp.status_code == 200, resp.text
        capabilities = resp.json()["capabilities"]
        assert capabilities["canQueryInstances"] is False
        assert any("授权" in reason for reason in capabilities["reasons"])

    async def test_legacy_table_grant_allows_query_instances(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """旧裸名表授权口径同样放行（两套授权并集）。"""
        await _seedProcurementGraph(dbSession)
        ds = await self._makeDatasource(dbSession)
        user = await self._makeUser(dbSession, "ont02-legacy-grantee")
        dbSession.add(
            DataPermissionGrant(
                subject_type="USER",
                subject_id=user.id,
                datasource_id=ds.id,
                table_name="ONT02_MATERIAL",
            )
        )
        await dbSession.commit()

        resp = await client.get(
            f"{WORKBENCH_URL}/ONT02MATERIAL",
            headers={"X-User-Id": "ont02-legacy-grantee", "X-User-Roles": "user"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["capabilities"]["canQueryInstances"] is True


# ---------------------------------------------------------------------------
# 建模向导「查重」
# ---------------------------------------------------------------------------


class TestModelingCheck:
    async def test_duplicate_code_and_class_name_are_reported(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """查重：对象 code 与本体类名被占用时可被发现，并给出候选 code。"""
        await _seedProcurementGraph(dbSession)
        resp = await client.get(
            f"{WORKBENCH_URL}/modeling-check",
            headers=ADMIN_HEADERS,
            params={"code": "ONT02PO", "className": "Ont02OrderHeader"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["duplicateCodes"] == ["ONT02PO"]
        assert body["duplicateClassNames"] == ["Ont02OrderHeader"]
        assert body["suggestedCode"] == "ONT02PO_2"


# ---------------------------------------------------------------------------
# 业务能力：指标显式挂载（ONT-02，迁移 0215 business_object_metric）
# ---------------------------------------------------------------------------



async def _makeKpi(dbSession: AsyncSession, name: str = "ONT02_AMT_KPI") -> KpiCatalog:
    """造一个**业务指标（KPI 目录）**条目（夹具里没有 ⇒ 关联用例需要自己造）。"""
    kpi = KpiCatalog(
        kpi_code=name,
        kpi_name="测试业务指标",
        business_definition="用于 ONT-02 关联用例",
        formula="SUM(ONT02_LINE_AMT)",
        numerator="行金额合计",
        denominator="订单行数",
        grain="供应商+月",
        unit="元",
        datasource_id=None,
        owner="ont02",
        version="v1",
        status="DRAFT",
        created_by="ont02",
    )
    dbSession.add(kpi)
    await dbSession.commit()
    await dbSession.refresh(kpi)
    return kpi


class TestKpiAttachment:
    """把**已有业务指标（KPI 目录）**关联到业务对象上（纯关联层，不改 KPI 目录口径）。"""

    async def test_attach_and_detach_kpi(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedProcurementGraph(dbSession)
        kpi = await _makeKpi(dbSession)
        kpiId = kpi.id

        # 可挂载清单：全部指标 + 未挂载标记
        options = await client.get(
            f"{WORKBENCH_URL}/ONT02PO/kpis/attachable", headers=ADMIN_HEADERS
        )
        assert options.status_code == 200, options.text
        rows = options.json()
        assert any(row["id"] == kpiId and row["attached"] is False for row in rows)

        # 挂载（幂等）
        attach = await client.post(
            f"{WORKBENCH_URL}/ONT02PO/kpis",
            json={"kpiIds": [kpiId, kpiId]},
            headers=ADMIN_HEADERS,
        )
        assert attach.status_code == 200, attach.text
        assert attach.json() == [kpiId]

        # 工作台里能看到该指标（显式挂载 ∪ 推导）
        workbench = await client.get(
            f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS
        )
        assert workbench.status_code == 200, workbench.text
        assert kpiId in {row["id"] for row in workbench.json()["kpis"]}

        # 清单里标记为已挂载
        options2 = await client.get(
            f"{WORKBENCH_URL}/ONT02PO/kpis/attachable", headers=ADMIN_HEADERS
        )
        assert any(
            row["id"] == kpiId and row["attached"] is True
            for row in options2.json()
        )

        # 卸载
        detach = await client.delete(
            f"{WORKBENCH_URL}/ONT02PO/kpis/{kpiId}", headers=ADMIN_HEADERS
        )
        assert detach.status_code == 204, detach.text
        # 再卸载 ⇒ 404（未挂载）
        again = await client.delete(
            f"{WORKBENCH_URL}/ONT02PO/kpis/{kpiId}", headers=ADMIN_HEADERS
        )
        assert again.status_code == 404, again.text

    async def test_relations_carry_both_class_names(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """关系/Join 的**两侧**都要有类名。

        回归：前端曾用「对象作用域内的类」自查类名 ⇒ 关系的另一侧（常在作用域外）
        查不到就显示「-」（2026-12-15 本地反馈：源类有值、目标类没值）。
        ⇒ 类名一律由**服务端**（全量活跃类表）解析。
        """
        await _seedProcurementGraph(dbSession)
        resp = await client.get(f"{WORKBENCH_URL}/ONT02PO", headers=ADMIN_HEADERS)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        rows = list(body["relations"]) + list(body.get("joins", []))
        assert rows, "夹具应有关系/Join 行"
        for row in rows:
            assert row["sourceClassName"], f"源类缺类名：{row}"
            assert row["targetClassName"], f"目标类缺类名：{row}"

    async def test_attach_unknown_kpi_returns_404(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedProcurementGraph(dbSession)
        resp = await client.post(
            f"{WORKBENCH_URL}/ONT02PO/kpis",
            json={"kpiIds": [999999]},
            headers=ADMIN_HEADERS,
        )
        assert resp.status_code == 404, resp.text

    async def test_attach_kpi_requires_admin(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedProcurementGraph(dbSession)
        kpi = await _makeKpi(dbSession)
        resp = await client.post(
            f"{WORKBENCH_URL}/ONT02PO/kpis",
            json={"kpiIds": [kpi.id]},
            headers=VIEWER_HEADERS,
        )
        assert resp.status_code == 403, resp.text
