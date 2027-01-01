"""Q4-D07 · 准备隔离世界（只写 5434 / qa_metadata_test_q4d07）。

1. 先在**未改动的 5433 克隆态**做「待到货 422」负面探针（对应共享 5433 现状）；
2. 种入 D06 真实身份/组织/角色/KPI/知识快照/双数据集（D1–D7 + 生产两行等）；
3. 为 L1.04 第 9 行下钻接入 ONT-04 受控实例查询世界（隔离库内 datasource#1 改指
   本机 5434 的 thbi 替身 schema + 类 v2 绑定 + 授权行），不会写共享 5433。
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

D07_DB = "qa_metadata_test_q4d07"
def _dbPassword() -> str:
    from urllib.parse import urlparse

    parsed = urlparse(os.environ["DATABASE_URL"].replace("+asyncpg", ""))
    return parsed.password or ""

ORG_CODES = ("A", "B", "PLANT")
ROLE_PROC = "D07_PROC_VIEWER"
ROLE_PROD = "D07_PROD_VIEWER"
D07_USERS = (
    ("d07-user-a", "普通用户A", [ROLE_PROC, "user"], ["A"]),
    ("d07-user-b", "跨部门用户B", [ROLE_PROC, "user"], ["B"]),
    ("d07-user-revoked", "撤权用户", [ROLE_PROC, "user"], ["A"]),
    ("d07-ops", "授权运营", ["admin"], ["A"]),
    ("d07-maint-data", "数据维护者", ["admin"], ["A"]),
    ("d07-maint-rule", "规则维护者", ["admin"], ["A"]),
    ("d07-maint-ontology", "本体维护者", ["admin"], ["A"]),
    ("d07-maint-knowledge", "知识维护者", ["admin"], ["A"]),
    ("d07-user-prod", "生产用户", [ROLE_PROD, "user"], ["PLANT"]),
    ("d07-user-none", "无权用户", ["user"], []),
)
PROC_DATASET = "procurement_demo_v1"
PROD_DATASET = "production_plan_demo_v1"
PROC_SNAPSHOT = "ont06-policy-v1"
PROD_SNAPSHOT = "prod-plan-policy-v1"
KPI_PROC = "OVERDUE_LINES"
KPI_PROD = "PRODUCTION_PLAN_ATTAINMENT"
ORDER_CLASS = "DWD_PURCHASE_ORDER_DTL"
RECEIPT_CLASS = "DWD_GOODS_RECEIPT_DTL"
OBJECT_CODE = "PUR_ORDER_DETAIL"
ORIG_ORDER_CLASS_ID = 19

ORDER_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "PO_QTY": "PO_QTY",
    "ORDER_DATE": "ORDER_DATE",
    "SUPPLIER_CODE": "SUPPLIER_CODE",
    "PUR_SITE_CODE": "PUR_SITE_CODE",
    "EXP_RCV_DATE": "EXP_RCV_DATE",
    "ITEM_CODE": "ITEM_CODE",
    "ORG_CODE": "ORG_CODE",
    "LINE_STATUS": "LINE_STATUS",
    "ORDER_AMT": "ORDER_AMT",
    "UNIT": "UNIT",
}
RECEIPT_COLUMNS: dict[str, str] = {
    "PO_NO": "PO_NO",
    "PO_LINE_NO": "PO_LINE_NO",
    "RCV_QTY_STU": "RCV_QTY_STU",
    "ORG_CODE": "ORG_CODE",
}


async def _probePendingDelivery422(ac: Any) -> dict[str, Any]:
    """在克隆态（= 共享 5433 事实）探「待到货」入口：预期 422 BINDING_MISSING_STATUS。"""
    resp = await E.req(
        ac,
        "GET",
        "/api/v1/procurement/pending-delivery/lines",
        headers=E.stub("admin"),
        label="D06.pending-delivery.422-probe",
        params={"monthsBack": 12, "limit": 5},
    )
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = resp.text
    result = {
        "path": "/api/v1/procurement/pending-delivery/lines",
        "status": resp.status_code,
        "body": body,
        "probedOn": "pristine-5433-clone (before drilldown seeding)",
        "shared5433ReadOnlyFact": {
            "note": "5433 public.ontology_class id=19 无行状态属性绑定 ⇒ 口径能力缺失",
        },
    }
    E.writeEvidence("pending_delivery_422.json", result)
    return result


async def _seedBaseWorld(session: Any) -> None:
    from sqlalchemy import text

    from app.domain.ai_application_models import (
        AiApplicationDatasetRow,
        AiKnowledgeSnapshot,
    )
    from app.domain.models import BusinessObject, DataDomain, KpiCatalog, OntologyClass
    from app.models.rbac import Organization, Role, User, UserOrganization, UserRole
    from app.tests.integration._v14_p108_support import (
        PROCUREMENT_ORDERS,
        PRODUCTION_ROWS,
    )

    import bcrypt

    for domainCode, domainName in (("PROCUREMENT", "采购域"), ("PRODUCTION", "生产域")):
        exists = (
            await session.execute(
                text("SELECT 1 FROM data_domain WHERE code = :c").bindparams(c=domainCode)
            )
        ).first()
        if exists is None:
            session.add(
                DataDomain(code=domainCode, name=domainName, enabled=True, created_by="d07")
            )
    await session.flush()

    orgs: dict[str, Organization] = {}
    for code in ORG_CODES:
        org = (
            await session.execute(
                text("SELECT id FROM organizations WHERE code = :code").bindparams(code=code)
            )
        ).first()
        if org is None:
            newOrg = Organization(code=code, name=f"组织{code}")
            session.add(newOrg)
            await session.flush()
            orgs[code] = newOrg
        else:
            orgs[code] = await session.get(Organization, int(org[0]))
    roles: dict[str, Role] = {}
    for code in (ROLE_PROC, ROLE_PROD, "user", "admin"):
        role = (
            await session.execute(
                text("SELECT id FROM roles WHERE code = :code").bindparams(code=code)
            )
        ).first()
        if role is None:
            newRole = Role(code=code, name=code)
            session.add(newRole)
            await session.flush()
            roles[code] = newRole
        else:
            roles[code] = await session.get(Role, int(role[0]))

    password = secrets.token_urlsafe(12)
    passwordHash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    for username, display, roleCodes, orgCodes in D07_USERS:
        user = (
            await session.execute(text("SELECT id FROM users WHERE username = :u").bindparams(u=username))
        ).first()
        if user is None:
            userRow = User(
                username=username,
                display_name=display,
                enabled=True,
                must_change_password=False,
                password_hash=passwordHash,
            )
            session.add(userRow)
            await session.flush()
            userId = int(userRow.id)
        else:
            userId = int(user[0])
            await session.execute(
                text("UPDATE users SET must_change_password = false WHERE id = :i").bindparams(i=userId)
            )
        for code in roleCodes:
            exists = (
                await session.execute(
                    text(
                        "SELECT 1 FROM user_roles WHERE user_id = :u AND role_id = :r"
                    ).bindparams(u=userId, r=roles[code].id)
                )
            ).first()
            if exists is None:
                session.add(UserRole(user_id=userId, role_id=roles[code].id))
        for code in orgCodes:
            exists = (
                await session.execute(
                    text(
                        "SELECT 1 FROM user_organizations WHERE user_id = :u AND organization_id = :o"
                    ).bindparams(u=userId, o=orgs[code].id)
                )
            ).first()
            if exists is None:
                session.add(UserOrganization(user_id=userId, organization_id=orgs[code].id))
    # 记录到 /tmp（不进仓库）
    credsPath = Path("/tmp/q4d07/test-users.json")
    credsPath.write_text(
        json.dumps({"password": password, "note": "isolated test password; NOT committed"}, ensure_ascii=False),
        encoding="utf-8",
    )

    for kpiCode, kpiName, numerator, denominator, unit, version in (
        (KPI_PROC, "逾期行数", "逾期未交行数", "有效未关闭行数", "件", "v1"),
        (KPI_PROD, "生产计划达成率", "合计完成量", "合计计划量", "%", "v1.0"),
    ):
        row = (
            await session.execute(
                text(
                    "SELECT id FROM kpi_catalog WHERE kpi_code = :c AND version = :v"
                ).bindparams(c=kpiCode, v=version)
            )
        ).first()
        if row is None:
            session.add(
                KpiCatalog(
                    kpi_code=kpiCode,
                    kpi_name=kpiName,
                    business_definition="D06 隔离联验口径",
                    formula="COUNT / SUM",
                    numerator=numerator,
                    denominator=denominator,
                    unit=unit,
                    version=version,
                    status="PUBLISHED",
                    created_by="d07",
                )
            )

    snapshots = (
        await session.execute(
            text("SELECT count(*) FROM ai_knowledge_snapshot WHERE snapshot_id = :s").bindparams(s=PROC_SNAPSHOT)
        )
    ).scalar_one()
    if int(snapshots) == 0:
        session.add_all(
            [
                AiKnowledgeSnapshot(
                    snapshot_id=PROC_SNAPSHOT,
                    item_key="policy-v1-art2",
                    document_id="ont06_policy_v1.pdf",
                    version_id="v1",
                    locator="page:1;section:第二条",
                    text="承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
                    status="VALID",
                    created_by="d07",
                ),
                AiKnowledgeSnapshot(
                    snapshot_id=PROC_SNAPSHOT,
                    item_key="appendix-v1-overdue",
                    document_id="ont06_appendix_v1.xlsx",
                    version_id="v1",
                    locator="sheet:逾期明细;cell:B2",
                    text="A / PO01-10 / 2026-12-13 / 30",
                    status="VALID",
                    created_by="d07",
                ),
                AiKnowledgeSnapshot(
                    snapshot_id=PROD_SNAPSHOT,
                    item_key="prod-plan-metric-def",
                    document_id="production_plan_definition.md",
                    version_id="v1",
                    locator="section:计划达成率",
                    text="达成率=合计完成量/合计计划量；总计划为0时显示无数据。",
                    status="VALID",
                    created_by="d07",
                ),
            ]
        )
    await session.flush()

    for order in PROCUREMENT_ORDERS:
        rowKey = f"{order['org']}:{order['poNo']}:{order['poLine']}"
        exists = (
            await session.execute(
                text(
                    "SELECT 1 FROM ai_application_dataset_row WHERE dataset_key = :d AND row_key = :k"
                ).bindparams(d=PROC_DATASET, k=rowKey)
            )
        ).first()
        if exists is None:
            session.add(
                AiApplicationDatasetRow(
                    dataset_key=PROC_DATASET,
                    org_code=str(order["org"]),
                    row_key=rowKey,
                    payload={
                        "sample": order["sample"],
                        "orgCode": order["org"],
                        "poNo": order["poNo"],
                        "poLine": order["poLine"],
                        "supplierCode": order["supplierCode"],
                        "expectedDate": order["expectedDate"],
                        "orderQty": order["orderQty"],
                        "orderStatus": order["orderStatus"],
                        "unit": order["unit"],
                        "siteCode": order["siteCode"],
                        "receipts": copy.deepcopy(order["receipts"]),
                    },
                    created_by="d07",
                )
            )
    for row in PRODUCTION_ROWS:
        exists = (
            await session.execute(
                text(
                    "SELECT 1 FROM ai_application_dataset_row WHERE dataset_key = :d AND row_key = :k"
                ).bindparams(d=PROD_DATASET, k=str(row["rowKey"]))
            )
        ).first()
        if exists is None:
            session.add(
                AiApplicationDatasetRow(
                    dataset_key=PROD_DATASET,
                    org_code=str(row["org"]),
                    row_key=str(row["rowKey"]),
                    payload=copy.deepcopy(row["payload"]),
                    created_by="d07",
                )
            )

    exists = (
        await session.execute(text("SELECT 1 FROM ontology_class WHERE class_name = 'PRODUCTION_PLAN'"))
    ).first()
    prodClassId = None
    if exists is None:
        cls = OntologyClass(
            class_name="PRODUCTION_PLAN",
            source_table="THBI.MES_PRODUCTION_PLAN",
            version=1,
            created_by="d07",
        )
        session.add(cls)
        await session.flush()
        prodClassId = int(cls.id)
    else:
        prodClassId = int(exists[0])
    exists = (
        await session.execute(text("SELECT 1 FROM business_object WHERE code = 'PRODUCTION_PLAN'"))
    ).first()
    if exists is None:
        session.add(
            BusinessObject(
                code="PRODUCTION_PLAN",
                name="生产计划",
                header_class_id=prodClassId,
                primary_domain_id="PRODUCTION",
                created_by="d07",
            )
        )
    await session.commit()


async def _seedDrilldownWorld(session: Any) -> dict[str, Any]:
    """ONT-04 受控实例查询世界（隔离库内 THBI 替身 = 本机 5434 的 thbi schema）。"""
    import uuid

    from sqlalchemy import text

    from app.domain.enums import GrantSubjectType
    from app.domain.models import (
        BusinessObject,
        BusinessObjectKpi,
        DataPermissionAssetGrant,
        DataSource,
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
    from app.models.rbac import User
    from app.services.data_asset_key import AssetKey, canonicalAssetKey
    from app.tests.integration._v14_ont04_support import (
        ORDER_COLUMNS as ORDER_ALL,
        RECEIPT_COLUMNS as RECEIPT_ALL,
        _createBusinessTables,
    )

    await _createBusinessTables(session)

    ds = await session.get(DataSource, 1)
    if ds is None:
        raise AssertionError("clone 中缺少 datasource#1")
    ds.type = "postgresql"
    ds.host = "localhost"
    ds.port = 5434
    ds.database_name = D07_DB
    ds.username = "qa_user"
    ds.password_encrypted = encryptApiKey(_dbPassword())
    ds.is_active = True
    ds.table_acl_enabled = True
    ds.table_acl_asset_mode = "asset"
    await session.flush()

    # 新版本类（version=2）⇒ 读路径按最高版本取；不改 5433 克隆的 v1 类
    orderClass = OntologyClass(
        class_name=ORDER_CLASS,
        source_table=f"THBI.{ORDER_CLASS}",
        version=2,
        created_by="d07",
    )
    receiptClass = OntologyClass(
        class_name=RECEIPT_CLASS,
        source_table=f"THBI.{RECEIPT_CLASS}",
        version=2,
        created_by="d07",
    )
    session.add_all([orderClass, receiptClass])
    await session.flush()

    from datetime import UTC, datetime

    now = datetime.now(UTC)
    orderBinding = ProcurementSourceBinding(
        class_id=orderClass.id,
        datasource_id=ds.id,
        schema_name="THBI",
        source_table=ORDER_CLASS,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by="d07-fixture",
        confirmed_time=now,
        created_by="d07",
    )
    receiptBinding = ProcurementSourceBinding(
        class_id=receiptClass.id,
        datasource_id=ds.id,
        schema_name="THBI",
        source_table=RECEIPT_CLASS,
        binding_role="BASE",
        is_candidate=False,
        confirmed_by="d07-fixture",
        confirmed_time=now,
        created_by="d07",
    )
    session.add_all([orderBinding, receiptBinding])
    await session.flush()
    for binding, mapping in (
        (orderBinding, ORDER_COLUMNS),
        (receiptBinding, RECEIPT_COLUMNS),
    ):
        for propName, column in mapping.items():
            prop = OntologyProperty(
                class_id=binding.class_id,
                property_name=propName,
                property_alias=propName,
                data_type="STRING",
                is_primary_key=False,
                is_foreign_key=False,
                source_column=column,
            )
            session.add(prop)
            await session.flush()
            session.add(
                ProcurementPropertyBinding(
                    source_binding_id=binding.id,
                    property_id=prop.id,
                    source_column=column,
                    is_candidate=False,
                    confirmed_by="d07-fixture",
                    confirmed_time=now,
                )
            )

    bo = (
        await session.execute(text("SELECT 1 FROM business_object WHERE code = :c").bindparams(c=OBJECT_CODE))
    ).first()
    if bo is None:
        session.add(
            BusinessObject(
                code=OBJECT_CODE,
                name="采购订单明细",
                header_class_id=orderClass.id,
                primary_domain_id="PROCUREMENT",
                created_by="d07",
            )
        )
    kpi = (
        await session.execute(
            text("SELECT id FROM kpi_catalog WHERE kpi_code = :c AND version = 'v1'").bindparams(c=KPI_PROC)
        )
    ).first()
    if kpi is not None:
        link = (
            await session.execute(
                text("SELECT 1 FROM business_object_kpi WHERE bo_code = :b AND kpi_id = :k").bindparams(
                    b=OBJECT_CODE, k=int(kpi[0])
                )
            )
        ).first()
        if link is None:
            session.add(BusinessObjectKpi(bo_code=OBJECT_CODE, kpi_id=int(kpi[0]), created_by="d07"))
    await session.flush()

    # SchemaCache（表资源登记的元数据）
    session.add(
        SchemaCache(
            datasource_id=ds.id,
            schema_name="thbi",
            schema_data=[
                {
                    "table_name": "dwd_purchase_order_dtl",
                    "owner": "thbi",
                    "object_type": "UNKNOWN",
                    "columns": [{"column_name": c} for c in ORDER_ALL],
                },
                {
                    "table_name": "dwd_goods_receipt_dtl",
                    "owner": "thbi",
                    "object_type": "UNKNOWN",
                    "columns": [{"column_name": c} for c in RECEIPT_ALL],
                },
            ],
            schema_version="d06-v1",
        )
    )

    grantsSpec = (
        ("d07-user-a", ["A"]),
        ("d07-user-b", ["B"]),
        ("d07-user-revoked", ["A"]),
    )
    for username, orgs in grantsSpec:
        user = (
            await session.execute(text("SELECT id FROM users WHERE username = :u").bindparams(u=username))
        ).first()
        if user is None:
            raise AssertionError(f"缺少用户 {username}")
        userId = int(user[0])
        for table in ("dwd_purchase_order_dtl", "dwd_goods_receipt_dtl"):
            asset = canonicalAssetKey(
                AssetKey(
                    datasourceId=ds.id,
                    database=D07_DB,
                    owner="thbi",
                    objectType="UNKNOWN",
                    name=table,
                )
            )
            exists = (
                await session.execute(
                    text(
                        "SELECT 1 FROM data_permission_asset_grant WHERE subject_id = :u AND asset_key = :k"
                    ).bindparams(u=userId, k=asset)
                )
            ).first()
            if exists is None:
                session.add(
                    DataPermissionAssetGrant(
                        subject_type=GrantSubjectType.USER.value,
                        subject_id=userId,
                        datasource_id=ds.id,
                        asset_key=asset,
                        object_type="UNKNOWN",
                        owner_name="thbi",
                        object_name=table,
                        row_predicate={
                            "column": "ORG_CODE",
                            "operator": "IN",
                            "values": list(orgs),
                            "source": "LITERAL",
                        },
                        allowed_columns=None,
                        masked_columns=None,
                    )
                )
    await session.commit()
    return {"orderClassId": int(orderClass.id), "receiptClassId": int(receiptClass.id)}


async def main() -> int:
    from sqlalchemy import text

    summary: dict[str, Any] = {}
    async with E.apiClient() as ac:
        summary["pendingDelivery422"] = await _probePendingDelivery422(ac)

    async with E.dbSession() as session:
        await _seedBaseWorld(session)
        drill = await _seedDrilldownWorld(session)
        counts = {}
        for table in (
            "users",
            "organizations",
            "roles",
            "ai_knowledge_snapshot",
            "ai_application_dataset_row",
            "kpi_catalog",
            "business_object",
            "ontology_class",
            "procurement_source_binding",
            "data_permission_asset_grant",
            "business_rule_set",
        ):
            counts[table] = int(
                (await session.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
            )
        summary["counts"] = counts
        summary["drilldown"] = drill
    E.writeEvidence("setup_world.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
