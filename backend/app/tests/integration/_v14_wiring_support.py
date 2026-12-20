"""V1.4 接线消费线 · ONT-04 ↔ C4（P1-04）集成测试共用夹具。

提供「ONT-04 采购订单明细世界 + 一份已激活语义发布快照」的组合：

- ONT-04 侧：复用 ``_v14_ont04_support.seedOnt04World``（真实 PG 元数据 +
  真实 PG THBI 替身 schema + 真实资产授权）；
- C4 侧：把 P1-04 的 ``sampleControlledManifest`` **改写成同一对象 / 同一物理列**
  的快照，再走 ONT-03 真实发布流程（草稿 → 校验 → 激活）⇒ ACTIVE 发布行。

⚠️ 改写而非另写：manifest 的字段形态（class / metric / kpi / binding）
直接来自 P1-04 的已校验样本，只替换「对象 code / 物理列 / 数据源名 / KPI 码」，
避免「手写 manifest 与 P1-04 校验口径漂移」造成假绿。
"""

from __future__ import annotations

import copy
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource, Organization
from app.domain.semantic_release_models import SemanticRelease
from app.models.rbac import User, UserOrganization
from app.services.semantic_release_service import semanticReleaseService
from app.tests._v14_p104_support import sampleControlledManifest

#: ONT-04 的对象 / 指标（与 ``_v14_ont04_support`` 一致）。
OBJECT_CODE = "PUR_ORDER_DETAIL"
KPI_CODE = "OVERDUE_LINES"

#: 发布快照里的头类名（语义侧命名，与采购侧的物理类名解耦）。
HEADER_CLASS = "PurchaseOrderLine"

#: 物理列（与 ONT-04 替身 schema 的真实列一致）。
_COLUMNS = {
    "org_code": "ORG_CODE",
    "po_no": "PO_NO",
    "po_line": "PO_LINE_NO",
    "order_date": "ORDER_DATE",
    "expected_date": "EXP_RCV_DATE",
    "supplier_code": "SUPPLIER_CODE",
    "material_code": "ITEM_CODE",
    "ordered_qty": "PO_QTY",
    "line_status": "LINE_STATUS",
    "amount": "ORDER_AMT",
}

#: 语义属性 → 键序号（供 C4 构造稳定排序与实例键契约）。
_KEY_ORDINALS = {"org_code": 1, "po_no": 2, "po_line": 3}


def buildOnt04Manifest(*, datasourceName: str) -> dict[str, Any]:
    """把 P1-04 样本 manifest 改写成 ONT-04 对象 / 物理列口径的发布快照。"""
    base = sampleControlledManifest(datasourceName=datasourceName)
    manifest = copy.deepcopy(base)

    headerClass = next(
        cls for cls in manifest["classes"] if cls["className"] == "PurchaseOrderLine"
    )
    headerClass["sourceTable"] = "THBI.DWD_PURCHASE_ORDER_DTL"
    keptProps = []
    for prop in headerClass["properties"]:
        name = prop["propertyName"]
        if name not in _COLUMNS:
            continue
        prop = copy.deepcopy(prop)
        prop["sourceColumn"] = _COLUMNS[name]
        if name in ("order_date", "expected_date"):
            prop["dataType"] = "DATE"
        if name == "ordered_qty":
            prop["unit"] = "件"
            prop["minValue"] = None
            prop["maxValue"] = None
        if name == "amount":
            prop["unit"] = "元"
            prop["minValue"] = None
            prop["maxValue"] = None
        keptProps.append(prop)
    # 样本里没有「明细码」属性 ⇒ 用供应商属性的形状派生一个（同样 STRING）。
    materialProp = copy.deepcopy(
        next(p for p in keptProps if p["propertyName"] == "supplier_code")
    )
    materialProp["propertyName"] = "material_code"
    materialProp["propertyAlias"] = "明细编码"
    materialProp["sourceColumn"] = _COLUMNS["material_code"]
    materialProp["isPrimaryKey"] = False
    keptProps.append(materialProp)
    headerClass["properties"] = keptProps
    # 发布闸门要求「绑定类不得是零 JOIN 边的孤岛」⇒ 保留供应商对照类与 JOIN。
    supplierClass = copy.deepcopy(
        next(c for c in manifest["classes"] if c["className"] == "Supplier")
    )
    manifest["classes"] = [headerClass, supplierClass]
    manifest["joins"] = [
        copy.deepcopy(
            next(j for j in manifest["joins"] if j["joinKey"] == "po_supplier")
        )
    ]

    metric = copy.deepcopy(
        next(m for m in manifest["metrics"] if m["metricName"] == "overdue_open_qty")
    )
    metric["kpiCodes"] = [KPI_CODE]
    metric["sources"] = [{"className": HEADER_CLASS, "role": "BASE"}]
    metric["numeratorMeasure"] = {
        "agg": "SUM",
        "expr": "PO_QTY",
        "filter": None,
        "className": HEADER_CLASS,
        "classAlias": None,
    }
    manifest["metrics"] = [metric]

    kpi = copy.deepcopy(
        next(k for k in manifest["kpis"] if k["kpiCode"] == "KPI_OVERDUE_QTY")
    )
    kpi["kpiCode"] = KPI_CODE
    kpi["kpiName"] = "逾期行数"
    kpi["businessDefinition"] = "承诺交期早于当天且未交大于 0 的行数"
    kpi["formula"] = "SUM(PO_QTY)"
    kpi["numerator"] = "逾期未交行数"
    kpi["denominator"] = None
    kpi["grain"] = "组织 / 供应商 / 订单行"
    kpi["unit"] = "件"
    kpi["grainKeys"] = ["order_date"]
    kpi["numeratorColumns"] = ["PO_QTY"]
    kpi["denominatorColumns"] = []
    kpi["semanticKeywords"] = ["逾期", "未交"]
    kpi["metricName"] = "overdue_open_qty"
    kpi["datasourceName"] = datasourceName
    manifest["kpis"] = [kpi]

    businessObject = copy.deepcopy(
        next(b for b in manifest["businessObjects"] if b["code"] == "PUR_ORDER_LINE")
    )
    businessObject["code"] = OBJECT_CODE
    businessObject["name"] = "采购订单明细"
    businessObject["headerClassName"] = HEADER_CLASS
    manifest["businessObjects"] = [businessObject]

    binding = copy.deepcopy(
        next(
            b
            for b in manifest["sourceBindings"]
            if b["className"] == "PurchaseOrderLine"
        )
    )
    binding["className"] = HEADER_CLASS
    binding["datasourceName"] = datasourceName
    binding["schemaName"] = "thbi"
    binding["sourceTable"] = "dwd_purchase_order_dtl"
    binding["properties"] = [
        {
            "propertyName": name,
            "sourceColumn": column,
            "keyOrdinal": _KEY_ORDINALS.get(name),
            "transformExpression": None,
        }
        for name, column in _COLUMNS.items()
    ]
    manifest["sourceBindings"] = [binding]
    return manifest


#: ONT-05 沙箱对象 code（语义快照里也用它做业务对象 code）。
ONT05_OBJECT_CODE = "SIM_ITEM"
ONT05_DATASOURCE_NAME = "ONT05_ERP"


def buildOnt05Manifest(*, datasourceName: str = ONT05_DATASOURCE_NAME) -> dict[str, Any]:
    """含 ``SIM_ITEM`` 业务对象的发布快照（ONT-05 语义版本接线用）。

    与 ONT-04 侧同源：直接改写 P1-04 的已校验样本（字段形态不变），
    只换「业务对象 code / 数据源名 / 绑定类」。
    """
    manifest = buildOnt04Manifest(datasourceName=datasourceName)
    businessObject = manifest["businessObjects"][0]
    businessObject["code"] = ONT05_OBJECT_CODE
    businessObject["name"] = "沙箱动作对象"
    businessObject["headerClassName"] = HEADER_CLASS
    return manifest


async def publishOnt04Release(
    session: AsyncSession, *, version: str, datasourceName: str
) -> SemanticRelease:
    """走 ONT-03 真实发布流程（草稿 → 校验 → 激活）⇒ ACTIVE 发布行。"""
    operation = await semanticReleaseService.createDraftFromManifest(
        session,
        version=version,
        manifest=buildOnt04Manifest(datasourceName=datasourceName),
        actor="v14wiring-admin",
    )
    release = operation.release
    await semanticReleaseService.markValidated(
        session, release.id, actor="v14wiring-admin"
    )
    activated = await semanticReleaseService.activate(
        session, release.id, actor="v14wiring-admin"
    )
    await session.refresh(activated.release)
    return activated.release


async def datasourceNameOf(session: AsyncSession, datasourceId: int) -> str:
    row = await session.get(DataSource, datasourceId)
    assert row is not None
    return str(row.name)


async def ensureUserOrganization(
    session: AsyncSession, *, userId: int, orgCode: str
) -> None:
    """给用户补一个组织归属（ONT-04 夹具默认不建组织；C4 需要可见组织）。"""
    from sqlalchemy import select

    org = (
        await session.execute(
            select(Organization).where(Organization.code == orgCode)
        )
    ).scalar_one_or_none()
    if org is None:
        org = Organization(code=orgCode, name=orgCode)
        session.add(org)
        await session.flush()
    existing = (
        await session.execute(
            select(UserOrganization).where(
                UserOrganization.user_id == userId,
                UserOrganization.organization_id == org.id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(UserOrganization(user_id=userId, organization_id=org.id))
        await session.commit()


async def userByName(session: AsyncSession, username: str) -> User:
    from sqlalchemy import select

    row = (
        await session.execute(select(User).where(User.username == username))
    ).scalar_one()
    return row
