"""P1-04 · V1.4 测试共用夹具（**非** ``test_`` 前缀，不进 CI 分片）。

提供一份合法 v2 发布快照样本（采购订单行对象 + 源绑定 + 指标 + 对照类），
纯编译单测与真实 PG 集成测试共用同一份，避免「单测 manifest 与集成
manifest 漂移」导致假绿。
"""

from __future__ import annotations

from typing import Any

from app.domain.controlled_query_schemas import ActorScope
from app.domain.semantic_manifest_schema import SCHEMA_VERSION

DATASOURCE_NAME = "P104_ERP"
OBJECT_CODE = "PUR_ORDER_LINE"
HEADER_CLASS = "PurchaseOrderLine"
UNRELATED_OBJECT = "UNRELATED_OBJ"
UNRELATED_CLASS = "UnrelatedRecord"
SUPPLIER_CLASS = "Supplier"


def _property(
    name: str,
    *,
    alias: str | None = None,
    dataType: str = "STRING",
    isPrimaryKey: bool = False,
    sourceColumn: str | None = None,
    unit: str | None = None,
    allowedValues: list[str] | None = None,
    minValue: str | None = None,
    maxValue: str | None = None,
    regexPattern: str | None = None,
    isNotNull: bool | None = None,
) -> dict[str, Any]:
    return {
        "propertyName": name,
        "propertyAlias": alias,
        "businessAliases": [],
        "description": None,
        "dataType": dataType,
        "isPrimaryKey": isPrimaryKey,
        "isForeignKey": False,
        "refClassName": None,
        "sourceColumn": sourceColumn or name.upper(),
        "unit": unit,
        "allowedValues": list(allowedValues or []),
        "isNotNull": isNotNull,
        "minValue": minValue,
        "maxValue": maxValue,
        "regexPattern": regexPattern,
    }


def _class(
    name: str,
    *,
    alias: str,
    sourceTable: str,
    properties: list[dict[str, Any]],
    objectType: str = "Transaction",
) -> dict[str, Any]:
    return {
        "className": name,
        "classAlias": alias,
        "description": None,
        "sourceTable": sourceTable,
        "objectType": objectType,
        "objectOwner": None,
        "parentClassName": None,
        "properties": properties,
    }


def _bindingProperty(
    propertyName: str,
    sourceColumn: str,
    keyOrdinal: int | None = None,
) -> dict[str, Any]:
    return {
        "propertyName": propertyName,
        "sourceColumn": sourceColumn,
        "keyOrdinal": keyOrdinal,
        "transformExpression": None,
    }


def sampleControlledManifest(
    *, datasourceName: str = DATASOURCE_NAME
) -> dict[str, Any]:
    """合法 v2 快照：采购订单行对象（含组织键 / 主键 / 指标）+ 无关对照类。"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": [
            {
                "code": "PROCUREMENT",
                "name": "采购",
                "description": "采购域",
                "enabled": True,
            }
        ],
        "classes": [
            _class(
                HEADER_CLASS,
                alias="采购订单行",
                sourceTable="THBI.DWD_PURCHASE_ORDER_DTL",
                properties=[
                    _property("org_code", alias="组织", isPrimaryKey=True),
                    _property("po_no", alias="订单号", isPrimaryKey=True),
                    _property("po_line", alias="行号", isPrimaryKey=True),
                    _property("order_date", alias="下单日期", dataType="DATE"),
                    _property("expected_date", alias="承诺到货日", dataType="DATE"),
                    _property("supplier_code", alias="供应商编码"),
                    _property("ordered_qty", alias="订购数量", dataType="DECIMAL", unit="件", minValue="0", maxValue="1000000"),
                    _property("open_qty", alias="未交数量", dataType="DECIMAL", unit="件", minValue="0"),
                    _property("line_status", alias="行状态", allowedValues=["OPEN", "CLOSED", "CANCELLED"]),
                    _property("amount", alias="金额", dataType="DECIMAL", unit="元", minValue="0"),
                    _property("region", alias="区域", allowedValues=["EAST", "WEST"]),
                ],
            ),
            _class(
                SUPPLIER_CLASS,
                alias="供应商",
                sourceTable="THBI.DIM_SUPPLIER",
                objectType="Master",
                properties=[
                    _property("supplier_code", alias="供应商编码", isPrimaryKey=True),
                    _property("supplier_name", alias="供应商名称"),
                ],
            ),
            _class(
                UNRELATED_CLASS,
                alias="无关记录",
                sourceTable="THBI.DWD_OTHER",
                properties=[
                    _property("other_id", alias="记录号", isPrimaryKey=True),
                ],
            ),
            _class(
                "UnrelatedLookup",
                alias="无关查表",
                sourceTable="THBI.DIM_OTHER_LOOKUP",
                objectType="Reference",
                properties=[
                    _property("code", alias="编码", isPrimaryKey=True),
                ],
            ),
        ],
        "joins": [
            {
                "joinKey": "po_supplier",
                "sourceClassName": HEADER_CLASS,
                "sourceColumns": ["SUPPLIER_CODE"],
                "targetClassName": SUPPLIER_CLASS,
                "targetColumns": ["SUPPLIER_CODE"],
                "joinType": "LEFT",
                "relationType": "foreign_key",
                "description": "订单行 → 供应商",
            },
            {
                "joinKey": "unrelated_lookup",
                "sourceClassName": UNRELATED_CLASS,
                "sourceColumns": ["OTHER_ID"],
                "targetClassName": "UnrelatedLookup",
                "targetColumns": ["code"],
                "joinType": "INNER",
                "relationType": "foreign_key",
                "description": "无关记录 → 无关查表",
            },
        ],
        "metrics": [
            {
                "metricName": "overdue_open_qty",
                "metricAlias": "逾期未交数量",
                "formula": "SUM(OPEN_QTY)",
                "aggFunction": "SUM",
                "metricType": "MEASURE",
                "targetClassName": HEADER_CLASS,
                "dimensionDefaults": None,
                "grainKeys": ["order_date"],
                "aggregationOrder": "NONE",
                "numeratorMeasure": {
                    "agg": "SUM",
                    "expr": "OPEN_QTY",
                    "filter": None,
                    "className": HEADER_CLASS,
                    "classAlias": None,
                },
                "denominatorMeasure": None,
                "filterExpression": None,
                "status": "PUBLISHED",
                "owner": "p104",
                "executionSource": "COMPILED",
                "sources": [{"className": HEADER_CLASS, "role": "BASE"}],
                "kpiCodes": ["KPI_OVERDUE_QTY"],
            },
            {
                "metricName": "unrelated_metric",
                "metricAlias": "无关指标",
                "formula": "COUNT(OTHER_ID)",
                "aggFunction": "COUNT",
                "metricType": "MEASURE",
                "targetClassName": UNRELATED_CLASS,
                "dimensionDefaults": None,
                "grainKeys": [],
                "aggregationOrder": "NONE",
                "numeratorMeasure": {
                    "agg": "COUNT",
                    "expr": "OTHER_ID",
                    "filter": None,
                    "className": UNRELATED_CLASS,
                    "classAlias": None,
                },
                "denominatorMeasure": None,
                "filterExpression": None,
                "status": "PUBLISHED",
                "owner": "p104",
                "executionSource": "COMPILED",
                "sources": [{"className": UNRELATED_CLASS, "role": "BASE"}],
                "kpiCodes": ["KPI_UNRELATED"],
            },
        ],
        "kpis": [
            {
                "kpiCode": "KPI_OVERDUE_QTY",
                "kpiName": "逾期未交数量",
                "businessDefinition": "逾期未交数量",
                "formula": "SUM(OPEN_QTY)",
                "numerator": "OPEN_QTY",
                "denominator": None,
                "grain": "天",
                "unit": "件",
                "grainKeys": ["order_date"],
                "numeratorColumns": ["OPEN_QTY"],
                "denominatorColumns": [],
                "owner": "p104",
                "version": "1",
                "status": "PUBLISHED",
                "semanticKeywords": ["逾期", "未交"],
                "metricName": "overdue_open_qty",
                "datasourceName": datasourceName,
            },
            {
                "kpiCode": "KPI_UNRELATED",
                "kpiName": "无关指标",
                "businessDefinition": "无关指标",
                "formula": "COUNT(OTHER_ID)",
                "numerator": "OTHER_ID",
                "denominator": None,
                "grain": None,
                "unit": "个",
                "grainKeys": [],
                "numeratorColumns": ["OTHER_ID"],
                "denominatorColumns": [],
                "owner": "p104",
                "version": "1",
                "status": "PUBLISHED",
                "semanticKeywords": ["无关"],
                "metricName": "unrelated_metric",
                "datasourceName": datasourceName,
            },
        ],
        "businessObjects": [
            {
                "code": OBJECT_CODE,
                "name": "采购订单行",
                "headerClassName": HEADER_CLASS,
                "primaryDomainCode": "PROCUREMENT",
                "attachedDomainCodes": [],
                "graphLabel": HEADER_CLASS,
                "description": None,
            },
            {
                "code": UNRELATED_OBJECT,
                "name": "无关对象",
                "headerClassName": UNRELATED_CLASS,
                "primaryDomainCode": "PROCUREMENT",
                "attachedDomainCodes": [],
                "graphLabel": UNRELATED_CLASS,
                "description": None,
            },
        ],
        "sourceBindings": [
            {
                "className": HEADER_CLASS,
                "datasourceName": datasourceName,
                "schemaName": "THBI",
                "sourceTable": "DWD_PURCHASE_ORDER_DTL",
                "bindingRole": "BASE",
                "filterExpression": None,
                "filterAllowlist": [],
                "properties": [
                    _bindingProperty("org_code", "ORG_CODE", 1),
                    _bindingProperty("po_no", "PO_NO", 2),
                    _bindingProperty("po_line", "PO_LINE", 3),
                    _bindingProperty("order_date", "ORDER_DATE"),
                    _bindingProperty("expected_date", "EXP_RCV_DATE"),
                    _bindingProperty("supplier_code", "SUPPLIER_CODE"),
                    _bindingProperty("ordered_qty", "PO_QTY"),
                    _bindingProperty("open_qty", "OPEN_QTY"),
                    _bindingProperty("line_status", "LINE_STATUS"),
                    _bindingProperty("amount", "ORDER_AMT"),
                    _bindingProperty("region", "REGION"),
                ],
            },
            {
                "className": UNRELATED_CLASS,
                "datasourceName": datasourceName,
                "schemaName": "THBI",
                "sourceTable": "DWD_OTHER",
                "bindingRole": "BASE",
                "filterExpression": None,
                "filterAllowlist": [],
                "properties": [
                    _bindingProperty("other_id", "OTHER_ID", 1),
                ],
            },
        ],
    }


def adminActor(
    *, userId: int = 1, departments: tuple[str, ...] = ()
) -> ActorScope:
    return ActorScope(
        subject="p104-admin",
        userId=userId,
        roleCodes=("admin",),
        departmentCodes=departments,
        isAdmin=True,
    )


def userActor(
    *,
    userId: int = 2,
    departments: tuple[str, ...] = ("A",),
) -> ActorScope:
    return ActorScope(
        subject="p104-user",
        userId=userId,
        roleCodes=("user",),
        departmentCodes=departments,
        isAdmin=False,
    )
