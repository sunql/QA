"""ONT-04 集成测试共享夹具：D1–D7 采购业务真值 + 绑定 + 文档制度样本。

⚠️ 仅造数据，不含断言。业务源用**真实 PostgreSQL 的独立 schema** 作为
THBI 业务库替身（与 ``test_p0_01_execution_wiring`` 同口径：真实 asyncpg +
真实只读事务 + 真实执行守卫），元数据与 API 走真实 PostgreSQL 测试库。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentEntityRelationCandidate, DocumentVersion
from app.domain.enums import DataSourceType, GrantSubjectType
from app.domain.models import (
    BusinessObject,
    BusinessObjectKpi,
    DataPermissionAssetGrant,
    DataSource,
    DocumentCatalog,
    DocumentEntityRelation,
    KpiCatalog,
    OntologyClass,
    OntologyProperty,
    SchemaCache,
)
from app.domain.procurement_binding_models import (
    ProcurementPropertyBinding,
    ProcurementSourceBinding,
)
from app.infrastructure.security.crypto import encryptApiKey
from app.models.rbac import Role, User, UserRole
from app.services.data_asset_key import AssetKey, canonicalAssetKey
from app.services.document_evidence_service import (
    persistDocumentEvidence,
    resolveLocatorForBlocks,
)
from app.tests._pg_support import resolveTestDatabaseUrl

ORDER_CLASS = "DWD_PURCHASE_ORDER_DTL"
RECEIPT_CLASS = "DWD_GOODS_RECEIPT_DTL"
OBJECT_CODE = "PUR_ORDER_DETAIL"
KPI_CODE = "OVERDUE_LINES"

ORDER_COLUMNS = (
    "PO_NO",
    "PO_LINE_NO",
    "PO_QTY",
    "ORDER_DATE",
    "SUPPLIER_CODE",
    "PUR_SITE_CODE",
    "EXP_RCV_DATE",
    "ITEM_CODE",
    "ORG_CODE",
    "LINE_STATUS",
    "ORDER_AMT",
    # 单位属性（V1.4 缺口修复线 2 · UNIT_GROUPING）：不同单位不直接加总 ⇒
    # 受控实例查询必须能从绑定拿到逐行单位（缺 ⇒ fail-closed）。
    "UNIT",
)
RECEIPT_COLUMNS = ("PO_NO", "PO_LINE_NO", "RCV_QTY_STU", "ORG_CODE")

#: A 组织全部列（C05 列级权限测试的基线白名单）。
ORDER_ALLOWED_COLUMNS = list(ORDER_COLUMNS)
RECEIPT_ALLOWED_COLUMNS = list(RECEIPT_COLUMNS)


@dataclass(frozen=True)
class Ont04World:
    datasourceId: int
    database: str
    schema: str
    adminHeaders: dict[str, str]
    userAHeaders: dict[str, str]
    userABHeaders: dict[str, str]
    revokedHeaders: dict[str, str]
    adminUserId: int
    userAId: int
    userABId: int
    revokedId: int
    orderClassId: int
    objectCode: str = OBJECT_CODE


async def _mkUser(
    session: AsyncSession, *, username: str, roleCode: str
) -> User:
    role = (
        await session.execute(select(Role).where(Role.code == roleCode))
    ).scalar_one_or_none()
    if role is None:
        role = Role(code=roleCode, name=roleCode)
        session.add(role)
        await session.flush()
    user = User(username=username, display_name=username)
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    await session.refresh(user)
    return user


async def _mkClassWithBinding(
    session: AsyncSession,
    *,
    className: str,
    sourceTable: str,
    columns: dict[str, str],
    datasourceId: int,
) -> int:
    cls = OntologyClass(
        class_name=className,
        source_table=f"THBI.{sourceTable}",
        version=1,
        created_by="ont04",
    )
    session.add(cls)
    await session.flush()
    binding = ProcurementSourceBinding(
        class_id=cls.id,
        datasource_id=datasourceId,
        schema_name="THBI",
        source_table=sourceTable,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by="ont04-fixture",
        confirmed_time=datetime.now(UTC),
        created_by="ont04",
    )
    session.add(binding)
    await session.flush()
    for propertyName, physicalColumn in columns.items():
        prop = OntologyProperty(
            class_id=cls.id,
            property_name=propertyName,
            property_alias=propertyName,
            data_type="STRING",
            is_primary_key=False,
            is_foreign_key=False,
            source_column=physicalColumn,
        )
        session.add(prop)
        await session.flush()
        session.add(
            ProcurementPropertyBinding(
                source_binding_id=binding.id,
                property_id=prop.id,
                source_column=physicalColumn,
                is_candidate=False,
                confirmed_by="ont04-fixture",
                confirmed_time=datetime.now(UTC),
            )
        )
    await session.commit()
    return cls.id


async def _grantTable(
    session: AsyncSession,
    *,
    user: User,
    datasourceId: int,
    database: str,
    owner: str,
    table: str,
    rowPredicate: dict[str, Any] | None = None,
    allowedColumns: list[str] | None = None,
) -> None:
    key = canonicalAssetKey(
        AssetKey(
            datasourceId=datasourceId,
            database=database,
            owner=owner,
            objectType="UNKNOWN",
            name=table,
        )
    )
    session.add(
        DataPermissionAssetGrant(
            subject_type=GrantSubjectType.USER.value,
            subject_id=user.id,
            datasource_id=datasourceId,
            asset_key=key,
            object_type="UNKNOWN",
            owner_name=owner,
            object_name=table,
            row_predicate=rowPredicate,
            allowed_columns=allowedColumns,
            masked_columns=None,
        )
    )


def _orgPredicate(*values: str) -> dict[str, Any]:
    return {
        "column": "ORG_CODE",
        "operator": "IN",
        "values": list(values),
        "source": "LITERAL",
    }


async def _createBusinessTables(session: AsyncSession) -> None:
    await session.execute(text("DROP SCHEMA IF EXISTS thbi CASCADE"))
    await session.execute(text("CREATE SCHEMA thbi"))
    await session.execute(
        text(
            "CREATE TABLE thbi.dwd_purchase_order_dtl ("
            "po_no text, po_line_no integer, po_qty numeric(14,2), order_date date, "
            "supplier_code text, pur_site_code text, exp_rcv_date date, item_code text, "
            "org_code text, line_status text, order_amt numeric(14,2), unit text)"
        )
    )
    await session.execute(
        text(
            "CREATE TABLE thbi.dwd_goods_receipt_dtl ("
            "po_no text, po_line_no integer, rcv_qty_stu numeric(14,2), org_code text)"
        )
    )
    orderRows = [
        # D1 A PO01-10 甲 promise 12-13 qty 100（收货 40+30）
        ("PO01", 10, 100, "2026-11-20", "JIA", "S1", "2026-12-13", "M1", "A", "OPEN", 1000),
        # D2 A PO01-20 甲 promise 12-14 qty 50（收货 10）今天不逾期
        ("PO01", 20, 50, "2026-11-20", "JIA", "S1", "2026-12-14", "M1", "A", "OPEN", 500),
        # D3 A PO02-10 乙 promise 12-12 qty 60（收货 60）已交齐
        ("PO02", 10, 60, "2026-11-21", "YI", "S1", "2026-12-12", "M2", "A", "OPEN", 600),
        # D4 A PO03-10 乙 promise NULL qty 20（收货 0）日期异常
        ("PO03", 10, 20, "2026-11-22", "YI", "S1", None, "M2", "A", "OPEN", 200),
        # D5 B PO01-10 甲 promise 12-12 qty 100（收货 20）与 D1 同号跨组织
        ("PO01", 10, 100, "2026-11-20", "JIA", "S1", "2026-12-12", "M1", "B", "OPEN", 1000),
        # D6 A PO04-10 乙 promise 12-11 qty 80（收货 60、冲销 10 ⇒ 净 50）
        ("PO04", 10, 80, "2026-11-23", "YI", "S1", "2026-12-11", "M2", "A", "OPEN", 800),
        # D7 A PO05-10 乙 promise 12-10 qty 20 已关闭 ⇒ 排除
        ("PO05", 10, 20, "2026-11-23", "YI", "S1", "2026-12-10", "M2", "A", "CLOSED", 200),
        # 异常大额行：OPEN_QTY ≥ 1e6 ⇒ 单列 EXCLUDED_ROWS
        ("PO06", 10, 2000000, "2026-11-24", "YI", "S1", "2026-12-10", "M2", "A", "OPEN", 999),
    ]
    for row in orderRows:
        await session.execute(
            text(
                "INSERT INTO thbi.dwd_purchase_order_dtl VALUES "
                "(:po_no,:line,:qty,:odate,:sup,:site,:exp,:item,:org,:status,:amt,:unit)"
            ),
            {
                "po_no": row[0],
                "line": row[1],
                "qty": row[2],
                "odate": date.fromisoformat(row[3]),
                "sup": row[4],
                "site": row[5],
                "exp": date.fromisoformat(row[6]) if row[6] else None,
                "item": row[7],
                "org": row[8],
                "status": row[9],
                "amt": row[10],
                "unit": "件",
            },
        )
    receiptRows = [
        ("PO01", 10, 40, "A"),
        ("PO01", 10, 30, "A"),
        ("PO01", 20, 10, "A"),
        ("PO02", 10, 60, "A"),
        ("PO01", 10, 20, "B"),
        ("PO04", 10, 60, "A"),
        ("PO04", 10, -10, "A"),  # 冲销
    ]
    for row in receiptRows:
        await session.execute(
            text(
                "INSERT INTO thbi.dwd_goods_receipt_dtl "
                "VALUES (:po_no,:line,:qty,:org)"
            ),
            {"po_no": row[0], "line": row[1], "qty": row[2], "org": row[3]},
        )
    await session.commit()


async def seedOnt04World(
    dbSession: AsyncSession,
    *,
    withOrgBinding: bool = True,
    withStatusBinding: bool = True,
    withAmountBinding: bool = True,
) -> Ont04World:
    """构建可销毁的 D1–D7 逻辑世界（真实 PG 元数据 + 真实 PG THBI 替身 schema）。"""
    url = make_url(resolveTestDatabaseUrl())
    await _createBusinessTables(dbSession)

    ds = DataSource(
        name=f"ont04-thbi-pg-{uuid.uuid4().hex[:8]}",
        type=DataSourceType.POSTGRESQL,
        host=url.host or "localhost",
        port=url.port or 5432,
        database_name=url.database or "",
        username=url.username or "",
        password_encrypted=encryptApiKey(url.password or ""),
        is_active=True,
        table_acl_enabled=True,
        table_acl_asset_mode="asset",
    )
    dbSession.add(ds)
    await dbSession.flush()
    assert ds.id == 1, f"THBI 硬规则要求 datasource_id=1，实得 {ds.id}"

    dbSession.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name="thbi",
            schema_data=[
                {
                    "table_name": "dwd_purchase_order_dtl",
                    "owner": "thbi",
                    "object_type": "UNKNOWN",
                    "columns": [{"column_name": c} for c in ORDER_COLUMNS],
                },
                {
                    "table_name": "dwd_goods_receipt_dtl",
                    "owner": "thbi",
                    "object_type": "UNKNOWN",
                    "columns": [{"column_name": c} for c in RECEIPT_COLUMNS],
                },
            ],
            schema_version="ont04-v1",
        )
    )

    orderProps = {
        name: name
        for name in (
            "PO_NO",
            "PO_LINE_NO",
            "PO_QTY",
            "ORDER_DATE",
            "SUPPLIER_CODE",
            "PUR_SITE_CODE",
            "EXP_RCV_DATE",
            "ITEM_CODE",
            # 单位属性（V1.4 缺口修复线 2 · UNIT_GROUPING）：不同单位不直接加总
            # ⇒ 受控实例查询必须能拿到逐行单位（缺 ⇒ fail-closed）。
            "UNIT",
        )
    }
    if withOrgBinding:
        orderProps["ORG_CODE"] = "ORG_CODE"
    if withStatusBinding:
        orderProps["LINE_STATUS"] = "LINE_STATUS"
    if withAmountBinding:
        orderProps["ORDER_AMT"] = "ORDER_AMT"
    receiptProps = {
        "PO_NO": "PO_NO",
        "PO_LINE_NO": "PO_LINE_NO",
        "RCV_QTY_STU": "RCV_QTY_STU",
    }
    if withOrgBinding:
        receiptProps["ORG_CODE"] = "ORG_CODE"

    orderClassId = await _mkClassWithBinding(
        dbSession,
        className=ORDER_CLASS,
        sourceTable="DWD_PURCHASE_ORDER_DTL",
        columns=orderProps,
        datasourceId=ds.id,
    )
    await _mkClassWithBinding(
        dbSession,
        className=RECEIPT_CLASS,
        sourceTable="DWD_GOODS_RECEIPT_DTL",
        columns=receiptProps,
        datasourceId=ds.id,
    )

    dbSession.add(
        BusinessObject(
            code=OBJECT_CODE,
            name="采购订单明细",
            header_class_id=orderClassId,
            primary_domain_id="PROCUREMENT",
            created_by="ont04",
        )
    )
    await dbSession.flush()
    kpi = KpiCatalog(
        kpi_code=KPI_CODE,
        kpi_name="逾期行数",
        business_definition="承诺交期早于当天且未交大于 0 的行数",
        formula="COUNT(OPEN_QTY > 0 AND EXP_RCV_DATE < TODAY)",
        numerator="逾期未交行数",
        denominator="有效未关闭行数",
        grain="组织 / 供应商 / 订单行",
        unit="件",
        data_source="THBI",
        owner="采购部",
        version="v1",
        status="PUBLISHED",
        created_by="ont04",
    )
    dbSession.add(kpi)
    await dbSession.flush()
    dbSession.add(
        BusinessObjectKpi(bo_code=OBJECT_CODE, kpi_id=kpi.id, created_by="ont04")
    )

    admin = await _mkUser(dbSession, username="ont04-admin", roleCode="admin")
    userA = await _mkUser(dbSession, username="ont04-user-a", roleCode="user")
    userAB = await _mkUser(dbSession, username="ont04-user-ab", roleCode="user")
    revoked = await _mkUser(dbSession, username="ont04-user-revoked", roleCode="user")

    database = url.database or ""
    for user, orgs in ((userA, ("A",)), (userAB, ("A", "B"))):
        predicate = _orgPredicate(*orgs)
        await _grantTable(
            dbSession,
            user=user,
            datasourceId=ds.id,
            database=database,
            owner="thbi",
            table="dwd_purchase_order_dtl",
            rowPredicate=predicate,
        )
        await _grantTable(
            dbSession,
            user=user,
            datasourceId=ds.id,
            database=database,
            owner="thbi",
            table="dwd_goods_receipt_dtl",
            rowPredicate=predicate,
        )
    await dbSession.commit()

    def headers(username: str, roles: str = "user") -> dict[str, str]:
        return {"X-User-Id": username, "X-User-Roles": roles}

    return Ont04World(
        datasourceId=ds.id,
        database=database,
        schema="thbi",
        adminHeaders=headers(admin.username, "admin"),
        userAHeaders=headers(userA.username),
        userABHeaders=headers(userAB.username),
        revokedHeaders=headers(revoked.username),
        adminUserId=int(admin.id),
        userAId=int(userA.id),
        userABId=int(userAB.id),
        revokedId=int(revoked.id),
        orderClassId=int(orderClassId),
    )


async def cleanupBusinessSchema(dbSession: AsyncSession) -> None:
    try:
        await dbSession.rollback()
        await dbSession.execute(text("DROP SCHEMA IF EXISTS thbi CASCADE"))
        await dbSession.commit()
    except Exception:  # noqa: BLE001
        await dbSession.rollback()


async def grantColumnRestrictedUser(
    dbSession: AsyncSession,
    world: Ont04World,
    *,
    username: str,
    allowedOrderColumns: list[str],
    allowedReceiptColumns: list[str],
    orgs: tuple[str, ...] = ("A",),
) -> SimpleNamespace:
    """建一个带列级白名单的受限用户（C05 隐藏金额列用）。"""
    user = await _mkUser(dbSession, username=username, roleCode="user")
    predicate = _orgPredicate(*orgs)
    await _grantTable(
        dbSession,
        user=user,
        datasourceId=world.datasourceId,
        database=world.database,
        owner="thbi",
        table="dwd_purchase_order_dtl",
        rowPredicate=predicate,
        allowedColumns=allowedOrderColumns,
    )
    await _grantTable(
        dbSession,
        user=user,
        datasourceId=world.datasourceId,
        database=world.database,
        owner="thbi",
        table="dwd_goods_receipt_dtl",
        rowPredicate=predicate,
        allowedColumns=allowedReceiptColumns,
    )
    await dbSession.commit()
    return SimpleNamespace(
        id=int(user.id),
        username=username,
        headers={"X-User-Id": username, "X-User-Roles": "user"},
    )


async def seedPolicyDocument(
    dbSession: AsyncSession,
    *,
    documentId: str,
    name: str | None = None,
    status: str = "ACTIVE",
    securityLevel: str = "L1",
    aiContextEnabled: bool = True,
    effectiveDate: date | None = None,
    withPublishedVersion: bool = True,
    versionLabel: str = "v1.0",
) -> tuple[DocumentCatalog, DocumentVersion | None]:
    """造一份制度文档（+ 已发布版本）。"""
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=name or f"制度 {documentId}",
        document_type="SOP",
        version=versionLabel,
        status=status,
        security_level=securityLevel,
        effective_date=effectiveDate,
        storage_url=f"s3://qa-knowledge-sources/sources/{documentId}/source.pdf",
        content_hash=f"hash-{documentId}",
        mime_type="application/pdf",
        file_size=128,
        preview_kind="PDF",
        ai_context_enabled=aiContextEnabled,
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = None
    if withPublishedVersion:
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label=versionLabel,
            source_key=f"s3://qa-knowledge-sources/sources/{documentId}/source.pdf",
            sha256=f"sha-{documentId}",
            mime_type="application/pdf",
            file_size=128,
            status="PUBLISHED",
            effective_at=effectiveDate,
        )
        dbSession.add(version)
        await dbSession.flush()
        catalog.published_version_id = version.id
    await dbSession.commit()
    await dbSession.refresh(catalog)
    if version is not None:
        await dbSession.refresh(version)
    return catalog, version


async def seedRelation(
    dbSession: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str = "CONTRACT",
    validFrom: datetime | None = None,
    validTo: datetime | None = None,
) -> DocumentEntityRelation:
    """造一条生效关联。

    ``validFrom`` / ``validTo`` = 关联**自身**的有效期窗口（0224）。
    默认两者皆空 ⇒ **无期限约束** = 恒有效（= 存量行语义）。
    """
    row = DocumentEntityRelation(
        document_id=documentId,
        entity_type=entityType,
        entity_key=entityKey,
        relation_type=relationType,
        valid_from=validFrom,
        valid_to=validTo,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


async def seedCandidate(
    dbSession: AsyncSession,
    *,
    documentId: str,
    entityType: str,
    entityKey: str,
    relationType: str = "OTHER",
    status: str = "PENDING",
    confidence: float = 0.72,
) -> DocumentEntityRelationCandidate:
    row = DocumentEntityRelationCandidate(
        document_id=documentId,
        entity_type=entityType,
        entity_key=entityKey,
        relation_type=relationType,
        confidence=confidence,
        reason="ont04-fixture",
        status=status,
    )
    dbSession.add(row)
    await dbSession.commit()
    await dbSession.refresh(row)
    return row


# ---------------------------------------------------------------------------
# 测试夹具 / 行整形辅助（两个 ONT-04 集成测试文件共用；导入同名夹具即可）
# ---------------------------------------------------------------------------

BASE_PATH = "/api/v1/object-knowledge/workbench"
FIXED_TODAY = date(2026, 12, 14)
#: 关联有效期窗口的判定时刻（UTC 带时区）—— 与 `FIXED_TODAY` 同一天、同一时钟。
FIXED_NOW = datetime(2026, 12, 14, 12, 0, 0, tzinfo=UTC)


async def getPath(
    client: Any, path: str, headers: dict[str, str], **params: Any
) -> Any:
    return await client.get(path, headers=headers, params=params or None)


def rowKeys(body: dict[str, Any]) -> list[str]:
    return [row["rowKey"] for row in body.get("rows", [])]


def byPoLine(body: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (str(row["orgCode"]), f"{row['poNo']}-{row['poLine']}"): row
        for row in body.get("rows", [])
    }


async def pdfEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v1Id,
        parseRunId=seeded.v1RunId,
        blockIds=[seeded.v1BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v1Id,
        segmentId=seeded.v1BlockId,
        originalPointer=seeded.v1Pointer,
        locator=locator,
        parseRunId=seeded.v1RunId,
        content="合同付款条件条款正文。",
        contentHash="p" * 64,
    )


async def excelEvidence(dbSession: AsyncSession, seeded: Any) -> Any:
    locator = await resolveLocatorForBlocks(
        dbSession,
        versionId=seeded.v2Id,
        parseRunId=seeded.v2RunId,
        blockIds=[seeded.v2BlockId],
    )
    return await persistDocumentEvidence(
        dbSession,
        assetId=seeded.documentId,
        versionId=seeded.v2Id,
        segmentId=seeded.v2BlockId,
        originalPointer=seeded.v2Pointer,
        locator=locator,
        parseRunId=seeded.v2RunId,
        content="送货表明细。",
        contentHash="e" * 64,
    )
