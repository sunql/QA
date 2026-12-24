"""ONT-08 · 效果基线的**固定真值**（首轮基线口径）。

为什么要有这一份「写死的真值」
------------------------------
「首轮用于**建立基线**，**不虚设准确率**」（任务书 V1.5.1 §2 验收交付）——
「不虚设」的反面是「**不写死一个漂亮数字**」⇒ 真值必须是**一份可被人复核的
清单**：每条都写明**类型**与**目标键**，并注明**为什么它是期望结果**。

⚠️ **真值 ≠ 模型输出**：真值由**人**按「采购制度 + 采购库常用表」标注，
模型候选只能**被真值对照**，不能反过来改真值 ⇒ 否则「准确率 100%」是自证的。

口径边界（必须随数字一起读）
--------------------------
- **适用范围**：仅覆盖本文件列出的**采购三表**（``T_PO`` / ``T_PO_ITEM`` /
  ``T_SUPPLIER``）及其派生对象 / 属性 / 术语。
- **未列出 = 不在真值内**：候选里出现真值未列的对象 ⇒ 计**误判**（不是漏算）。
- **真值会演进**：真值集**按版本**（``PROCUREMENT_TRUTH_VERSION``）⇒ 换版
  ⇒ 数字不可跨版比较。

⚠️ 本模块**只放数据**（无 IO、无 DB）⇒ 可单测、可被人直接复核。
"""

from __future__ import annotations

from app.services.ontology_modeling.modeling_evaluation import (
    OntologyTruthSet,
    TruthEntry,
)

#: 真值集版本（**改真值必须改版本** ⇒ 数字可追溯）。
PROCUREMENT_TRUTH_VERSION = "proc-truth-v1"

#: 真值的适用范围说明（随每个基线数字一起返回 ⇒ 数字自带边界）。
PROCUREMENT_TRUTH_SCOPE = (
    "采购三表真值：T_PO（采购订单）/ T_PO_ITEM（采购订单明细）/ T_SUPPLIER（供应商）；"
    "含对象、属性与术语三类候选"
)

#: **采购三表真值**（首轮基线口径）。
#:
#: ⚠️ 每条都带 ``note``（为什么它是期望结果）⇒ 真值可被人逐条复核；
#: **模型不得改写本清单**。
#:
#: ⚠️ **类名 / 属性名的口径**：键前缀取自 ``ontology_object_key``（ONT-07 统一
#: 对象标识：``class:`` / ``property:``）；类名取「采购订单」等的**英文惯用
#: 写法**（``PurchaseOrder`` / ``PurchaseOrderItem`` / ``Supplier``），
#: 属性名取列名的**驼峰写法**（``orderNo`` / ``itemCode`` / ``quantity`` …）。
#: ⇒ **本真值对命名敏感**：模型若用别的写法（如 ``PURCHASE_ORDER`` /
#: ``order_no``）会计成**遗漏 + 误判**，不是「等价命中」。
#: 这是**已知口径缺口**（仓内类名本就多套写法：``PURCHASE_ORDER`` /
#: ``PurchaseOrder`` / ``DIM_SUPPLIER`` 并存 ⇒ 尚无归一层）⇒ 已登记交主控。
PROCUREMENT_TRUTH: OntologyTruthSet = OntologyTruthSet(
    version=PROCUREMENT_TRUTH_VERSION,
    scope_note=PROCUREMENT_TRUTH_SCOPE,
    entries=(
        # ---------------------------------------------------------- 对象
        TruthEntry("OBJECT", "class:PurchaseOrder", "采购订单主表 T_PO"),
        TruthEntry("OBJECT", "class:PurchaseOrderItem", "采购订单明细 T_PO_ITEM"),
        TruthEntry("OBJECT", "class:Supplier", "供应商 T_SUPPLIER"),
        # ---------------------------------------------------------- 属性
        TruthEntry("PROPERTY", "property:PurchaseOrder.orderNo", "采购订单号 PO_NO"),
        TruthEntry(
            "PROPERTY", "property:PurchaseOrder.supplierCode", "供应商编码 SUPPLIER_CODE"
        ),
        TruthEntry("PROPERTY", "property:PurchaseOrder.orderDate", "订单日期 ORDER_DATE"),
        TruthEntry(
            "PROPERTY", "property:PurchaseOrderItem.itemCode", "明细物料编码 ITEM_CODE"
        ),
        TruthEntry(
            "PROPERTY", "property:PurchaseOrderItem.quantity", "订购数量 QUANTITY"
        ),
        TruthEntry("PROPERTY", "property:Supplier.supplierCode", "供应商编码 SUPPLIER_CODE"),
        # ---------------------------------------------------------- 术语
        TruthEntry("TERM", "term:订购数量", "订购数量 = 采购订单明细行的订购量"),
        TruthEntry("TERM", "term:交期", "交期 = 供应商承诺的交货日期"),
    ),
)


__all__ = [
    "PROCUREMENT_TRUTH",
    "PROCUREMENT_TRUTH_SCOPE",
    "PROCUREMENT_TRUTH_VERSION",
]
