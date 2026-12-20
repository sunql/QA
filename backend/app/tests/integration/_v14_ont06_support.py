"""ONT-06 · 采购只读演示与运营验证的共享夹具（真实 PG 元数据 + 本地源库替身）。

- 数据/复算/证据/本地适配器见 ``_v14_ont06_fixture.py``（本模块再导出同名符号，
  既有测试导入路径不变）；
- 本模块负责：真实 PG 元数据夹具（数据源/目录/本体类 + 确认生效绑定/业务对象/
  三种身份）、隔离 schema 水合/清理、撤权模拟与 adapter 注入。

⚠️ 源库替身边界：生产业务源是 Oracle THBI；本机无 Oracle 实例且全仓测试禁止
真实 Oracle 连接 ⇒ 用真实 PG 独立 schema ``thbi`` 装载 D1–D7（只读事务执行），
先过真实 ``assertTablesAllowed``，不复制查询/权限引擎。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    BusinessObject,
    BusinessObjectDomain,
    DataPermissionAssetGrant,
    DataPermissionGrant,
    DataSource,
    OntologyClass,
    OntologyProperty,
    SchemaCache,
    User,
)
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.models.rbac import Organization, Role, UserOrganization, UserRole
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.ontology_binding_resolver import THBI_DATASOURCE_ID
from app.tests._pg_support import resolveTestDatabaseUrl
from app.tests.integration._v14_ont06_fixture import (
    BINDING_GAPS,
    BUSINESS_SCHEMA,
    RESOLVED_GAPS,
    EXPECTED_OVERDUE,
    FACILITY_COLUMNS,
    FACILITY_TABLE,
    FACTORY_TIMEZONE,
    FIXED_TODAY,
    FIXED_TODAY_ISO,
    IDENTITY_HEADERS,
    ORDER_COLUMNS,
    ORDER_TABLE,
    ORG_A,
    ORG_B,
    RAW_ORDERS,
    RAW_RECEIPTS,
    RECEIPT_COLUMNS,
    RECEIPT_TABLE,
    SUPPLIER_TABLE,
    USER_A,
    USER_AB,
    USER_NONE,
    LocalThbiAdapter,
    evidenceDir,
    installFixedToday,
    oracleToPostgres,
    reconcileFixture,
    writeEvidenceCsv,
    writeEvidenceJson,
)

# ---------------------------------------------------------------------------
# 元数据夹具
# ---------------------------------------------------------------------------


async def _dropBusinessSchema(session: AsyncSession) -> None:
    await session.rollback()
    await session.execute(text(f"DROP SCHEMA IF EXISTS {BUSINESS_SCHEMA.lower()} CASCADE"))
    await session.commit()


async def _createBusinessSchema(session: AsyncSession) -> None:
    await _dropBusinessSchema(session)
    await session.execute(text(f"CREATE SCHEMA {BUSINESS_SCHEMA.lower()}"))
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{ORDER_TABLE} ("
            "po_no text, po_line_no text, item_code text, supplier_code text, "
            "po_qty integer, order_date date, exp_rcv_date date, "
            "pur_site_code text, org_code text, source_system text, "
            "order_status text, unit text)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{RECEIPT_TABLE} ("
            "po_no text, po_line_no text, item_code text, rcv_qty_stu integer, "
            "rcv_date date, org_code text, source_system text, is_reversal boolean)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{FACILITY_TABLE} ("
            "fcy_0 text, fcynam_0 text)"
        )
    )
    await session.execute(
        text(
            f"CREATE TABLE {BUSINESS_SCHEMA}.{SUPPLIER_TABLE} ("
            "bpsnum_0 text, bpsnam_0 text)"
        )
    )
    await session.commit()

    orderInsert = text(
        f"INSERT INTO {BUSINESS_SCHEMA}.{ORDER_TABLE} ("
        "po_no, po_line_no, item_code, supplier_code, po_qty, order_date, "
        "exp_rcv_date, pur_site_code, org_code, source_system, order_status, unit"
        ") VALUES (:poNo, :poLine, :itemCode, :supplierCode, :orderQty, :orderDate, "
        ":expDate, :siteCode, :org, :sourceSystem, :orderStatus, :unit)"
    )
    for order in RAW_ORDERS:
        await session.execute(
            orderInsert,
            {
                "poNo": order["poNo"],
                "poLine": str(order["poLine"]),
                "itemCode": order["itemCode"],
                "supplierCode": order["supplierCode"],
                "orderQty": int(order["orderQty"]),
                "orderDate": date.fromisoformat(order["orderDate"]),
                "expDate": (
                    date.fromisoformat(order["expDate"]) if order["expDate"] else None
                ),
                "siteCode": order["siteCode"],
                "org": order["org"],
                "sourceSystem": order["sourceSystem"],
                "orderStatus": order["orderStatus"],
                "unit": order["unit"],
            },
        )
    receiptInsert = text(
        f"INSERT INTO {BUSINESS_SCHEMA}.{RECEIPT_TABLE} ("
        "po_no, po_line_no, item_code, rcv_qty_stu, rcv_date, org_code, "
        "source_system, is_reversal) VALUES (:poNo, :poLine, :itemCode, :qty, "
        ":rcvDate, :org, :sourceSystem, :isReversal)"
    )
    for receipt in RAW_RECEIPTS:
        await session.execute(
            receiptInsert,
            {
                "poNo": receipt["poNo"],
                "poLine": str(receipt["poLine"]),
                "itemCode": "MAT-R",
                "qty": int(receipt["qty"]),
                "rcvDate": date.fromisoformat(receipt["rcvDate"]),
                "org": receipt["org"],
                "sourceSystem": receipt["sourceSystem"],
                "isReversal": bool(receipt["isReversal"]),
            },
        )
    await session.execute(
        text(
            f"INSERT INTO {BUSINESS_SCHEMA}.{FACILITY_TABLE} VALUES "
            "('SITE_A','工厂A'), ('SITE_B','工厂B')"
        )
    )
    await session.commit()


async def _seedClassAndBinding(
    session: AsyncSession,
    *,
    className: str,
    sourceTable: str,
    propertyColumns: dict[str, str],
    needBinding: bool = True,
) -> OntologyClass:
    """建本体类（+ 属性 + 已确认生效绑定），类 ``source_table`` 指向 THBI 物理表。"""
    existing = (
        await session.execute(
            select(OntologyClass).where(OntologyClass.class_name == className)
        )
    ).scalars().first()
    if existing is None:
        cls = OntologyClass(
            class_name=className,
            source_table=f"{BUSINESS_SCHEMA}.{sourceTable}",
            version=1,
            created_by="ont06-fixture",
        )
        session.add(cls)
        await session.flush()
    else:
        cls = existing
        cls.source_table = f"{BUSINESS_SCHEMA}.{sourceTable}"
        await session.flush()

    if not needBinding:
        await session.commit()
        return cls

    props: dict[str, Any] = {}
    for propName in propertyColumns:
        prop = (
            await session.execute(
                select(OntologyProperty).where(
                    OntologyProperty.class_id == cls.id,
                    OntologyProperty.property_name == propName,
                )
            )
        ).scalars().first()
        if prop is None:
            prop = OntologyProperty(
                class_id=cls.id,
                property_name=propName,
                data_type="string",
                is_primary_key=False,
                is_foreign_key=False,
                source_column=propertyColumns[propName],
            )
            session.add(prop)
            await session.flush()
        props[propName] = prop

    source = ProcurementSourceBinding(
        class_id=cls.id,
        datasource_id=THBI_DATASOURCE_ID,
        schema_name=BUSINESS_SCHEMA,
        source_table=sourceTable,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by="ont06-fixture",
        confirmed_time=datetime.now(UTC),
    )
    session.add(source)
    await session.flush()
    for prop in props.values():
        session.add(
            ProcurementPropertyBinding(
                source_binding_id=source.id,
                property_id=prop.id,
                source_column=propertyColumns[prop.property_name],
                key_ordinal=None,
                is_candidate=False,
                confirmed_by="ont06-fixture",
                confirmed_time=datetime.now(UTC),
            )
        )
    await session.commit()
    await session.refresh(cls)
    return cls


async def _mkUser(
    session: AsyncSession,
    *,
    username: str,
    roleCode: str,
    orgCodes: tuple[str, ...],
) -> User:
    user = User(
        username=username,
        display_name=username,
        enabled=True,
        must_change_password=False,
    )
    session.add(user)
    await session.flush()
    role = (
        await session.execute(select(Role).where(Role.code == roleCode))
    ).scalars().first()
    if role is None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    for orgCode in orgCodes:
        org = (
            await session.execute(
                select(Organization).where(Organization.code == orgCode)
            )
        ).scalars().first()
        if org is None:
            org = Organization(code=orgCode, name=orgCode)
            session.add(org)
            await session.flush()
        session.add(UserOrganization(user_id=user.id, organization_id=org.id))
    await session.commit()
    await session.refresh(user)
    return user


def _assetKey(
    *,
    datasourceId: int,
    database: str,
    owner: str,
    name: str,
) -> str:
    return canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType="UNKNOWN",
            name=name,
        )
    )


@dataclass
class Ont06World:
    """隔离副本世界（真实 PG 行 + 本地源库替身）。"""

    adapter: LocalThbiAdapter
    datasourceId: int
    users: dict[str, User]
    truth: dict[str, Any]
    orderAssetKey: str
    receiptAssetKey: str
    facilityAssetKey: str


async def seedOnt06World(
    session: AsyncSession,
    *,
    keepGrants: bool = True,
) -> Ont06World:
    """装载 D1～D7 到真实 PG 源库 + 元数据夹具（三种身份）。"""
    from app.services.business_object_registry import businessObjectRegistry

    urlString = resolveTestDatabaseUrl()

    await _createBusinessSchema(session)

    # 数据源 id 必须 = 1（ontology_binding_resolver 硬闸）。
    dataSource = DataSource(
        name="THBI Oracle",
        type=DataSourceType.ORACLE,
        host="oracle-thbi.internal",
        port=1521,
        database_name="THBI",
        username="THBI",
        password_encrypted="encrypted-placeholder",
        is_active=True,
        oracle_version="19c",
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    session.add(dataSource)
    await session.flush()
    assert dataSource.id == THBI_DATASOURCE_ID
    await session.commit()

    session.add(
        SchemaCache(
            datasource_id=dataSource.id,
            schema_name=BUSINESS_SCHEMA,
            schema_data=[
                {
                    "table_name": ORDER_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in ORDER_COLUMNS],
                },
                {
                    "table_name": RECEIPT_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in RECEIPT_COLUMNS],
                },
                {
                    "table_name": FACILITY_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": c} for c in FACILITY_COLUMNS],
                },
                {
                    "table_name": SUPPLIER_TABLE,
                    "owner": BUSINESS_SCHEMA,
                    "columns": [{"column_name": "BPSNUM_0"}, {"column_name": "BPSNAM_0"}],
                },
            ],
            schema_version="v-ont06",
        )
    )
    await session.commit()

    orderClass = await _seedClassAndBinding(
        session,
        className=ORDER_TABLE,
        sourceTable=ORDER_TABLE,
        propertyColumns=ORDER_COLUMNS,
    )
    receiptClass = await _seedClassAndBinding(
        session,
        className=RECEIPT_TABLE,
        sourceTable=RECEIPT_TABLE,
        propertyColumns=RECEIPT_COLUMNS,
    )
    await _seedClassAndBinding(
        session,
        className=FACILITY_TABLE,
        sourceTable=FACILITY_TABLE,
        propertyColumns=FACILITY_COLUMNS,
    )
    supplierClass = await _seedClassAndBinding(
        session,
        className="ThbiDimSupplier",
        sourceTable=SUPPLIER_TABLE,
        propertyColumns={"BPSNUM_0": "BPSNUM_0", "BPSNAM_0": "BPSNAM_0"},
        needBinding=False,
    )

    # 目录：清掉 conftest 默认 BO，换成夹具对象。
    await session.execute(delete(BusinessObjectDomain))
    await session.execute(delete(BusinessObject))
    objects = (
        ("PO", "采购订单", "PROCUREMENT", orderClass, "DWD_PURCHASE_ORDER_DTL", ()),
        ("GR", "到货", "PROCUREMENT", receiptClass, "DWD_GOODS_RECEIPT_DTL", ()),
        (
            "SUPPLIER", "供应商", "PROCUREMENT", supplierClass,
            "ThbiDimSupplier", ("QUALITY",),
        ),
        ("NCR", "质量异常", "QUALITY", None, None, ()),
    )
    for code, name, domainId, cls, graphLabel, attached in objects:
        session.add(
            BusinessObject(
                code=code,
                name=name,
                header_class_id=cls.id if cls is not None else None,
                primary_domain_id=domainId,
                graph_label=graphLabel,
            )
        )
        await session.flush()
        for domainCode in attached:
            session.add(
                BusinessObjectDomain(bo_code=code, domain_id=domainCode)
            )
    await session.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(session)

    # 三种身份（真实 DB 账号 + 组织归属 + 行/表授权）。
    userA = await _mkUser(
        session, username=USER_A, roleCode="procurement_buyer_a", orgCodes=(ORG_A,)
    )
    userAB = await _mkUser(
        session,
        username=USER_AB,
        roleCode="procurement_buyer_ab",
        orgCodes=(ORG_A, ORG_B),
    )
    userNone = await _mkUser(
        session, username=USER_NONE, roleCode="viewer", orgCodes=()
    )

    orderAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=ORDER_TABLE,
    )
    receiptAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=RECEIPT_TABLE,
    )
    facilityAssetKey = _assetKey(
        datasourceId=dataSource.id,
        database="THBI",
        owner=BUSINESS_SCHEMA,
        name=FACILITY_TABLE,
    )

    def _addGrant(
        *,
        user: User,
        assetKey: str,
        tableName: str,
        rowPredicate: dict[str, Any],
    ) -> None:
        session.add(
            DataPermissionAssetGrant(
                subject_type=GrantSubjectType.USER.value,
                subject_id=user.id,
                datasource_id=dataSource.id,
                asset_key=assetKey,
                object_type="UNKNOWN",
                owner_name=BUSINESS_SCHEMA,
                object_name=tableName,
                row_predicate=rowPredicate,
            )
        )
        session.add(
            DataPermissionGrant(
                subject_type=GrantSubjectType.USER.value,
                subject_id=user.id,
                datasource_id=dataSource.id,
                table_name=tableName,
            )
        )

    if keepGrants:
        for user, operator, values in (
            (userA, "EQ", [ORG_A]),
            (userAB, "IN", [ORG_A, ORG_B]),
        ):
            predicate = {
                "column": "ORG_CODE",
                "operator": operator,
                "values": values,
                "source": "LITERAL",
            }
            _addGrant(
                user=user,
                assetKey=orderAssetKey,
                tableName=ORDER_TABLE,
                rowPredicate=predicate,
            )
            _addGrant(
                user=user,
                assetKey=receiptAssetKey,
                tableName=RECEIPT_TABLE,
                rowPredicate=predicate,
            )
            facilityPredicate = {
                "column": "FCY_0",
                "operator": operator,
                "values": ["SITE_A"] if operator == "EQ" else ["SITE_A", "SITE_B"],
                "source": "LITERAL",
            }
            _addGrant(
                user=user,
                assetKey=facilityAssetKey,
                tableName=FACILITY_TABLE,
                rowPredicate=facilityPredicate,
            )
        await session.commit()

    adapter = LocalThbiAdapter(datasourceId=dataSource.id, url=urlString)
    return Ont06World(
        adapter=adapter,
        datasourceId=dataSource.id,
        users={"A": userA, "A+B": userAB, "none": userNone},
        truth=reconcileFixture(),
        orderAssetKey=orderAssetKey,
        receiptAssetKey=receiptAssetKey,
        facilityAssetKey=facilityAssetKey,
    )


async def revokeOrgB(session: AsyncSession, world: Ont06World) -> int:
    """撤销 ``A+B`` 身份对组织 B 的访问（资产行谓词收窄到 A）+ 权威版本递增。

    模拟真实授权写事务：更新 ``data_permission_asset_grant`` 行谓词 →
    ``bumpPolicyVersion`` → commit → 清本进程授权缓存。
    返回新的统一策略版本号。
    """
    from app.services.data_permission_service import getDataPermissionService
    from app.services.policy_version_service import bumpPolicyVersion

    userAB = world.users["A+B"]
    rows = (
        await session.execute(
            select(DataPermissionAssetGrant).where(
                DataPermissionAssetGrant.subject_id == userAB.id,
                DataPermissionAssetGrant.datasource_id == world.datasourceId,
            )
        )
    ).scalars().all()
    for row in rows:
        predicate = dict(row.row_predicate or {})
        if predicate.get("operator") == "IN":
            predicate = {
                **predicate,
                "operator": "EQ",
                "values": [ORG_A],
            }
        elif predicate.get("column") == "FCY_0":
            predicate = {**predicate, "values": ["SITE_A"]}
        row.row_predicate = predicate
    await session.flush()
    newVersion = await bumpPolicyVersion(
        session, datasourceIds=(world.datasourceId,), reason="ont06:revoke-b"
    )
    await session.commit()
    getDataPermissionService().clearCache()
    return int(newVersion)


async def cleanupOnt06World(session: AsyncSession) -> None:
    """清理隔离源库 schema（元数据由每用例 TRUNCATE 清理）。"""
    await _dropBusinessSchema(session)


def installLocalAdapter(monkeypatch: Any, world: Ont06World) -> None:
    """把业务库 adapter 替换为本地 PG 替身（仍经过真实执行层守卫）。"""

    def _getAdapter(datasourceId: int, ds: Any) -> Any:
        if datasourceId == world.datasourceId:
            return world.adapter
        raise AssertionError(f"ONT-06 夹具不应访问其它数据源：{datasourceId}")

    monkeypatch.setattr(
        "app.infrastructure.business_db_pool.get_adapter", _getAdapter
    )


__all__ = [
    "BINDING_GAPS",
    "RESOLVED_GAPS",
    "EXPECTED_OVERDUE",
    "FACTORY_TIMEZONE",
    "FIXED_TODAY",
    "FIXED_TODAY_ISO",
    "IDENTITY_HEADERS",
    "LocalThbiAdapter",
    "Ont06World",
    "RAW_ORDERS",
    "RAW_RECEIPTS",
    "cleanupOnt06World",
    "evidenceDir",
    "installFixedToday",
    "installLocalAdapter",
    "oracleToPostgres",
    "reconcileFixture",
    "revokeOrgB",
    "seedOnt06World",
    "writeEvidenceCsv",
    "writeEvidenceJson",
]
