"""ONT-09 内置行业模板目录：采购、供应商、物料（版本化 JSON 结构）。

每个模板自包含（类 / 属性 / 约束 / join 映射 / 语义关系 / 责任归属齐全），
不引用模板外对象 ⇒ 空环境预检不产生 MISSING_REFERENCE。
模板以**稳定编码**锚定（``code`` ⇔ class_name / property_name），不含数据库 id。
"""

from __future__ import annotations

from app.schemas.ontology_template import (
    OntologyTemplate,
    OntologyTemplateSummary,
    TemplateClass,
    TemplateConstraints,
    TemplateJoin,
    TemplateProperty,
    TemplateRelation,
)
from app.services.ontology_template_validation import TEMPLATE_SCHEMA_VERSION

TEMPLATE_VERSION = "1.0.0"


def _cls(
    code: str,
    alias: str,
    *,
    description: str,
    sourceTable: str,
    objectType: str,
    department: str,
    user: str | None = None,
    parentCode: str | None = None,
) -> TemplateClass:
    return TemplateClass(
        code=code,
        alias=alias,
        description=description,
        source_table=sourceTable,
        object_type=objectType,
        parent_code=parentCode,
        responsible_department=department,
        responsible_user=user,
    )


def _prop(
    classCode: str,
    code: str,
    alias: str,
    dataType: str,
    *,
    description: str | None = None,
    pk: bool = False,
    fk: bool = False,
    ref: str | None = None,
    unit: str | None = None,
    notNull: bool | None = None,
    minValue: str | None = None,
    maxValue: str | None = None,
    pattern: str | None = None,
    allowed: list[str] | None = None,
    aliases: list[str] | None = None,
) -> TemplateProperty:
    hasConstraints = any(
        v is not None for v in (notNull, minValue, maxValue, pattern, allowed)
    )
    return TemplateProperty(
        class_code=classCode,
        code=code,
        alias=alias,
        description=description,
        data_type=dataType,
        is_primary_key=pk,
        is_foreign_key=fk,
        ref_class_code=ref,
        source_column=code,
        unit=unit,
        business_aliases=aliases,
        constraints=(
            TemplateConstraints(
                not_null=notNull,
                min=minValue,
                max=maxValue,
                pattern=pattern,
                allowed_values=allowed,
            )
            if hasConstraints
            else None
        ),
    )


def _procurementTemplate() -> OntologyTemplate:
    """采购模板：采购订单 / 订单行 / 收货单 + 所需主数据（供应商/物料）。"""
    return OntologyTemplate(
        schema_version=TEMPLATE_SCHEMA_VERSION,
        template_code="procurement",
        template_name="采购行业模板",
        template_version=TEMPLATE_VERSION,
        description="采购订单、订单行、收货单及其与供应商/物料的关联映射",
        classes=[
            _cls(
                "PROCUREMENT_DOCUMENT", "采购单据基类",
                description="采购类单据的公共字段基类", sourceTable="PROCUREMENT_DOCUMENT",
                objectType="Reference", department="procurement",
            ),
            _cls(
                "PURCHASE_ORDER", "采购订单",
                description="采购订单头", sourceTable="PURCHASE_ORDER",
                objectType="Transaction", department="procurement",
                parentCode="PROCUREMENT_DOCUMENT",
            ),
            _cls(
                "PURCHASE_ORDER_LINE", "采购订单行",
                description="采购订单明细行", sourceTable="PURCHASE_ORDER_LINE",
                objectType="Transaction", department="procurement",
            ),
            _cls(
                "GOODS_RECEIPT", "收货单",
                description="采购收货单", sourceTable="GOODS_RECEIPT",
                objectType="Transaction", department="warehouse",
                parentCode="PROCUREMENT_DOCUMENT",
            ),
            _cls(
                "SUPPLIER", "供应商",
                description="供应商主数据（采购视角最小集合）", sourceTable="SUPPLIER",
                objectType="Master", department="supplier_management",
            ),
            _cls(
                "MATERIAL", "物料",
                description="物料主数据（采购视角最小集合）", sourceTable="MATERIAL",
                objectType="Master", department="material_management",
            ),
        ],
        properties=[
            _prop("PROCUREMENT_DOCUMENT", "DOC_NO", "单据编号", "STRING", pk=True, notNull=True),
            _prop("PROCUREMENT_DOCUMENT", "DOC_DATE", "单据日期", "DATETIME"),
            _prop(
                "PROCUREMENT_DOCUMENT", "DOC_STATUS", "单据状态", "STRING",
                allowed=["DRAFT", "APPROVED", "CLOSED"],
            ),
            _prop("PURCHASE_ORDER", "PO_ID", "订单标识", "STRING", pk=True, notNull=True),
            _prop(
                "PURCHASE_ORDER", "SUPPLIER_CODE", "供应商编码", "STRING",
                fk=True, ref="SUPPLIER", notNull=True,
            ),
            _prop(
                "PURCHASE_ORDER", "TOTAL_AMOUNT", "订单总金额", "DECIMAL",
                minValue="0",
            ),
            _prop(
                "PURCHASE_ORDER", "CURRENCY", "币种", "STRING",
                allowed=["CNY", "USD", "EUR"],
            ),
            _prop("PURCHASE_ORDER_LINE", "LINE_ID", "订单行标识", "STRING", pk=True, notNull=True),
            _prop(
                "PURCHASE_ORDER_LINE", "PO_ID", "订单标识", "STRING",
                fk=True, ref="PURCHASE_ORDER", notNull=True,
            ),
            _prop(
                "PURCHASE_ORDER_LINE", "LINE_NO", "行号", "INT",
                notNull=True, minValue="1",
            ),
            _prop(
                "PURCHASE_ORDER_LINE", "MATERIAL_CODE", "物料编码", "STRING",
                fk=True, ref="MATERIAL", notNull=True,
            ),
            _prop(
                "PURCHASE_ORDER_LINE", "QUANTITY", "订购数量", "DECIMAL",
                notNull=True, minValue="0",
            ),
            _prop(
                "PURCHASE_ORDER_LINE", "RECEIVED_QTY", "已收货数量", "DECIMAL",
                minValue="0",
            ),
            _prop("PURCHASE_ORDER_LINE", "UNIT", "单位", "STRING", unit="件"),
            _prop(
                "PURCHASE_ORDER_LINE", "UNIT_PRICE", "单价", "DECIMAL",
                minValue="0",
            ),
            _prop("GOODS_RECEIPT", "RECEIPT_ID", "收货单标识", "STRING", pk=True, notNull=True),
            _prop(
                "GOODS_RECEIPT", "PO_ID", "订单标识", "STRING",
                fk=True, ref="PURCHASE_ORDER", notNull=True,
            ),
            _prop(
                "GOODS_RECEIPT", "RECEIPT_QTY", "收货数量", "DECIMAL",
                notNull=True, minValue="0",
            ),
            _prop("GOODS_RECEIPT", "RECEIVED_DATE", "收货日期", "DATETIME"),
            _prop("SUPPLIER", "SUPPLIER_CODE", "供应商编码", "STRING", pk=True, notNull=True),
            _prop("SUPPLIER", "SUPPLIER_NAME", "供应商名称", "STRING", notNull=True),
            _prop(
                "SUPPLIER", "TAX_ID", "统一社会信用代码", "STRING",
                pattern=r"^[0-9A-Z]{18}$",
            ),
            _prop("SUPPLIER", "STATUS", "状态", "STRING"),
            _prop("MATERIAL", "MATERIAL_CODE", "物料编码", "STRING", pk=True, notNull=True),
            _prop("MATERIAL", "MATERIAL_NAME", "物料名称", "STRING", notNull=True),
            _prop("MATERIAL", "SPECIFICATION", "规格型号", "STRING"),
            _prop(
                "MATERIAL", "STD_COST", "标准成本", "DECIMAL",
                minValue="0",
            ),
        ],
        joins=[
            TemplateJoin(
                code="PO_TO_SUPPLIER",
                source_class_code="PURCHASE_ORDER",
                source_columns=["SUPPLIER_CODE"],
                target_class_code="SUPPLIER",
                target_columns=["SUPPLIER_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="采购订单 → 供应商（SUPPLIER_CODE）",
            ),
            TemplateJoin(
                code="LINE_TO_PO",
                source_class_code="PURCHASE_ORDER_LINE",
                source_columns=["PO_ID"],
                target_class_code="PURCHASE_ORDER",
                target_columns=["PO_ID"],
                join_type="INNER",
                relation_type="foreign_key",
                description="订单行 → 订单头（PO_ID）",
            ),
            TemplateJoin(
                code="LINE_TO_MATERIAL",
                source_class_code="PURCHASE_ORDER_LINE",
                source_columns=["MATERIAL_CODE"],
                target_class_code="MATERIAL",
                target_columns=["MATERIAL_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="订单行 → 物料（MATERIAL_CODE）",
            ),
            TemplateJoin(
                code="RECEIPT_TO_PO",
                source_class_code="GOODS_RECEIPT",
                source_columns=["PO_ID"],
                target_class_code="PURCHASE_ORDER",
                target_columns=["PO_ID"],
                join_type="INNER",
                relation_type="foreign_key",
                description="收货单 → 采购订单（PO_ID）",
            ),
        ],
        relations=[
            TemplateRelation(
                code="PO_CONTAINS_LINE",
                source_class_code="PURCHASE_ORDER",
                target_class_code="PURCHASE_ORDER_LINE",
                relation_type="CONTAINS",
                description="订单包含订单行",
            ),
            TemplateRelation(
                code="SUPPLIER_SUPPLIES_PO",
                source_class_code="SUPPLIER",
                target_class_code="PURCHASE_ORDER",
                relation_type="SUPPLIES",
                description="供应商供货给订单",
            ),
            TemplateRelation(
                code="RECEIPT_RELATED_TO_PO",
                source_class_code="GOODS_RECEIPT",
                target_class_code="PURCHASE_ORDER",
                relation_type="RELATED_TO",
                description="收货单关联采购订单",
            ),
        ],
    )


def _supplierTemplate() -> OntologyTemplate:
    """供应商模板：供应商档案 / 联系人 / 资质。"""
    return OntologyTemplate(
        schema_version=TEMPLATE_SCHEMA_VERSION,
        template_code="supplier",
        template_name="供应商行业模板",
        template_version=TEMPLATE_VERSION,
        description="供应商主档、联系人与资质证书结构及关联",
        classes=[
            _cls(
                "SUPPLIER_ENTITY", "往来实体基类",
                description="供应商与联系人共享的往来实体字段", sourceTable="SUPPLIER_ENTITY",
                objectType="Reference", department="supplier_management",
            ),
            _cls(
                "SUPPLIER", "供应商档案",
                description="供应商主档", sourceTable="SUPPLIER",
                objectType="Master", department="supplier_management",
                parentCode="SUPPLIER_ENTITY",
            ),
            _cls(
                "SUPPLIER_CONTACT", "供应商联系人",
                description="供应商联系人", sourceTable="SUPPLIER_CONTACT",
                objectType="Master", department="supplier_management",
                parentCode="SUPPLIER_ENTITY",
            ),
            _cls(
                "SUPPLIER_QUALIFICATION", "供应商资质",
                description="供应商标书与资质证书", sourceTable="SUPPLIER_QUALIFICATION",
                objectType="Transaction", department="supplier_management",
            ),
        ],
        properties=[
            _prop("SUPPLIER_ENTITY", "PARTY_CODE", "往来实体编码", "STRING", pk=True, notNull=True),
            _prop("SUPPLIER_ENTITY", "PARTY_NAME", "往来实体名称", "STRING"),
            _prop(
                "SUPPLIER_ENTITY", "STATUS", "状态", "STRING",
                allowed=["ACTIVE", "INACTIVE", "BLOCKED"],
            ),
            _prop("SUPPLIER", "SUPPLIER_ID", "供应商标识", "STRING", pk=True, notNull=True),
            _prop(
                "SUPPLIER", "SUPPLIER_CODE", "供应商编码", "STRING",
                notNull=True, aliases=["供应商编号"],
            ),
            _prop(
                "SUPPLIER", "TAX_ID", "统一社会信用代码", "STRING",
                pattern=r"^[0-9A-Z]{18}$",
            ),
            _prop(
                "SUPPLIER", "REGISTERED_CAPITAL", "注册资本", "DECIMAL",
                minValue="0",
            ),
            _prop(
                "SUPPLIER", "COUNTRY_CODE", "国家代码", "STRING",
                allowed=["CN", "US", "JP"],
            ),
            _prop("SUPPLIER_CONTACT", "CONTACT_ID", "联系人标识", "STRING", pk=True, notNull=True),
            _prop(
                "SUPPLIER_CONTACT", "SUPPLIER_CODE", "供应商编码", "STRING",
                fk=True, ref="SUPPLIER", notNull=True,
            ),
            _prop("SUPPLIER_CONTACT", "CONTACT_NAME", "联系人姓名", "STRING", notNull=True),
            _prop(
                "SUPPLIER_CONTACT", "EMAIL", "邮箱", "STRING",
                pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
            ),
            _prop("SUPPLIER_CONTACT", "PHONE", "联系电话", "STRING"),
            _prop("SUPPLIER_CONTACT", "IS_PRIMARY", "是否主联系人", "BOOLEAN"),
            _prop("SUPPLIER_QUALIFICATION", "QUAL_ID", "资质标识", "STRING", pk=True, notNull=True),
            _prop(
                "SUPPLIER_QUALIFICATION", "SUPPLIER_CODE", "供应商编码", "STRING",
                fk=True, ref="SUPPLIER", notNull=True,
            ),
            _prop(
                "SUPPLIER_QUALIFICATION", "CERT_TYPE", "证书类型", "STRING",
                allowed=["ISO9001", "ISO14001", "ISO45001", "OTHER"],
            ),
            _prop("SUPPLIER_QUALIFICATION", "CERT_NO", "证书编号", "STRING"),
            _prop("SUPPLIER_QUALIFICATION", "VALID_FROM", "生效日期", "DATETIME"),
            _prop("SUPPLIER_QUALIFICATION", "VALID_TO", "失效日期", "DATETIME"),
            _prop("SUPPLIER_QUALIFICATION", "STATUS", "资质状态", "STRING"),
        ],
        joins=[
            TemplateJoin(
                code="CONTACT_TO_SUPPLIER",
                source_class_code="SUPPLIER_CONTACT",
                source_columns=["SUPPLIER_CODE"],
                target_class_code="SUPPLIER",
                target_columns=["SUPPLIER_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="联系人 → 供应商（SUPPLIER_CODE）",
            ),
            TemplateJoin(
                code="QUALIFICATION_TO_SUPPLIER",
                source_class_code="SUPPLIER_QUALIFICATION",
                source_columns=["SUPPLIER_CODE"],
                target_class_code="SUPPLIER",
                target_columns=["SUPPLIER_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="资质 → 供应商（SUPPLIER_CODE）",
            ),
        ],
        relations=[
            TemplateRelation(
                code="SUPPLIER_CONTAINS_CONTACT",
                source_class_code="SUPPLIER",
                target_class_code="SUPPLIER_CONTACT",
                relation_type="CONTAINS",
                description="供应商包含联系人",
            ),
            TemplateRelation(
                code="SUPPLIER_CONTAINS_QUALIFICATION",
                source_class_code="SUPPLIER",
                target_class_code="SUPPLIER_QUALIFICATION",
                relation_type="CONTAINS",
                description="供应商包含资质",
            ),
        ],
    )


def _materialTemplate() -> OntologyTemplate:
    """物料模板：物料 / 分类 / 子分类 / 批次。"""
    return OntologyTemplate(
        schema_version=TEMPLATE_SCHEMA_VERSION,
        template_code="material",
        template_name="物料行业模板",
        template_version=TEMPLATE_VERSION,
        description="物料主数据、分类层级与批次结构及关联",
        classes=[
            _cls(
                "MATERIAL_CATEGORY", "物料分类",
                description="物料一级分类", sourceTable="MATERIAL_CATEGORY",
                objectType="Master", department="material_management",
            ),
            _cls(
                "MATERIAL_SUBCATEGORY", "物料子分类",
                description="物料二级分类", sourceTable="MATERIAL_SUBCATEGORY",
                objectType="Master", department="material_management",
                parentCode="MATERIAL_CATEGORY",
            ),
            _cls(
                "MATERIAL", "物料",
                description="物料主数据", sourceTable="MATERIAL",
                objectType="Master", department="material_management",
            ),
            _cls(
                "MATERIAL_BATCH", "物料批次",
                description="物料批次与效期", sourceTable="MATERIAL_BATCH",
                objectType="Transaction", department="warehouse",
            ),
        ],
        properties=[
            _prop("MATERIAL_CATEGORY", "CATEGORY_CODE", "分类编码", "STRING", pk=True, notNull=True),
            _prop("MATERIAL_CATEGORY", "CATEGORY_NAME", "分类名称", "STRING", notNull=True),
            _prop(
                "MATERIAL_CATEGORY", "CATEGORY_LEVEL", "分类层级", "INT",
                minValue="1", maxValue="5",
            ),
            _prop("MATERIAL_SUBCATEGORY", "SUB_CATEGORY_CODE", "子分类编码", "STRING", pk=True, notNull=True),
            _prop("MATERIAL_SUBCATEGORY", "SUB_CATEGORY_NAME", "子分类名称", "STRING", notNull=True),
            _prop(
                "MATERIAL_SUBCATEGORY", "CATEGORY_CODE", "分类编码", "STRING",
                fk=True, ref="MATERIAL_CATEGORY", notNull=True,
            ),
            _prop("MATERIAL", "MATERIAL_ID", "物料标识", "STRING", pk=True, notNull=True),
            _prop(
                "MATERIAL", "MATERIAL_CODE", "物料编码", "STRING",
                notNull=True, aliases=["物料编号", "料号"],
            ),
            _prop("MATERIAL", "MATERIAL_NAME", "物料名称", "STRING", notNull=True),
            _prop(
                "MATERIAL", "CATEGORY_CODE", "分类编码", "STRING",
                fk=True, ref="MATERIAL_CATEGORY", notNull=True,
            ),
            _prop("MATERIAL", "SPECIFICATION", "规格型号", "STRING"),
            _prop(
                "MATERIAL", "BASE_UNIT", "基本单位", "STRING",
                allowed=["件", "吨", "米", "千克"],
            ),
            _prop(
                "MATERIAL", "STANDARD_COST", "标准成本", "DECIMAL",
                minValue="0",
            ),
            _prop("MATERIAL", "IS_ACTIVE", "是否启用", "BOOLEAN"),
            _prop("MATERIAL_BATCH", "BATCH_ID", "批次标识", "STRING", pk=True, notNull=True),
            _prop(
                "MATERIAL_BATCH", "MATERIAL_CODE", "物料编码", "STRING",
                fk=True, ref="MATERIAL", notNull=True,
            ),
            _prop("MATERIAL_BATCH", "BATCH_NO", "批号", "STRING", notNull=True),
            _prop("MATERIAL_BATCH", "PRODUCTION_DATE", "生产日期", "DATETIME"),
            _prop("MATERIAL_BATCH", "EXPIRY_DATE", "失效日期", "DATETIME"),
            _prop(
                "MATERIAL_BATCH", "QUANTITY", "批次数量", "DECIMAL",
                minValue="0",
            ),
        ],
        joins=[
            TemplateJoin(
                code="MATERIAL_TO_CATEGORY",
                source_class_code="MATERIAL",
                source_columns=["CATEGORY_CODE"],
                target_class_code="MATERIAL_CATEGORY",
                target_columns=["CATEGORY_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="物料 → 物料分类（CATEGORY_CODE）",
            ),
            TemplateJoin(
                code="SUBCATEGORY_TO_CATEGORY",
                source_class_code="MATERIAL_SUBCATEGORY",
                source_columns=["CATEGORY_CODE"],
                target_class_code="MATERIAL_CATEGORY",
                target_columns=["CATEGORY_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="子分类 → 分类（CATEGORY_CODE）",
            ),
            TemplateJoin(
                code="BATCH_TO_MATERIAL",
                source_class_code="MATERIAL_BATCH",
                source_columns=["MATERIAL_CODE"],
                target_class_code="MATERIAL",
                target_columns=["MATERIAL_CODE"],
                join_type="INNER",
                relation_type="foreign_key",
                description="批次 → 物料（MATERIAL_CODE）",
            ),
        ],
        relations=[
            TemplateRelation(
                code="CATEGORY_CONTAINS_MATERIAL",
                source_class_code="MATERIAL_CATEGORY",
                target_class_code="MATERIAL",
                relation_type="CONTAINS",
                description="分类包含物料",
            ),
            TemplateRelation(
                code="CATEGORY_CONTAINS_SUBCATEGORY",
                source_class_code="MATERIAL_CATEGORY",
                target_class_code="MATERIAL_SUBCATEGORY",
                relation_type="CONTAINS",
                description="分类包含子分类",
            ),
            TemplateRelation(
                code="MATERIAL_CONTAINS_BATCH",
                source_class_code="MATERIAL",
                target_class_code="MATERIAL_BATCH",
                relation_type="CONTAINS",
                description="物料包含批次",
            ),
        ],
    )


_BUILDERS = {
    "procurement": _procurementTemplate,
    "supplier": _supplierTemplate,
    "material": _materialTemplate,
}


def templateCodes() -> tuple[str, ...]:
    """已内置模板编码（稳定顺序）。"""
    return tuple(_BUILDERS.keys())


def getBuiltinTemplate(templateCode: str) -> OntologyTemplate | None:
    """按编码取内置模板；未知编码返回 None（调用方转 404）。"""
    builder = _BUILDERS.get(templateCode)
    return builder() if builder is not None else None


def listBuiltinTemplateSummaries() -> list[OntologyTemplateSummary]:
    """模板目录概要列表（每次返回新对象，避免共享可变状态）。"""
    summaries: list[OntologyTemplateSummary] = []
    for code in templateCodes():
        tpl = _BUILDERS[code]()
        summaries.append(
            OntologyTemplateSummary(
                template_code=tpl.template_code,
                template_name=tpl.template_name or tpl.template_code,
                template_version=tpl.template_version,
                schema_version=tpl.schema_version,
                description=tpl.description,
                class_count=len(tpl.classes),
                property_count=len(tpl.properties),
                join_count=len(tpl.joins),
                relation_count=len(tpl.relations),
            )
        )
    return summaries
