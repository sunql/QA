"""V1.5 INT-02 · 草稿隔离 / 关系有效期区间 / 发布恢复 —— **纯逻辑**单测。

覆盖的验收编号
--------------
- **C02**：关联有效期区间（开始前 / 起点 / 结束时 / 重叠区间）按**签署时区**
  语义执行**左闭右开**；冲突区间可判定；空结束 = 长期有效；
- **C03**：候选摘要（审批绑定）与草稿载荷的纯计算；
- **草稿隔离**：候选快照变换**不改**入参（不可变）。

⚠️ 本文件**无 IO**（纯函数）⇒ 符合 ``Harness/rules/测试规范.md`` 的
「无 IO 纯逻辑」例外。数据库真实行为在
``app/tests/integration/test_v15_int02_draft.py``。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.knowledge.draft_change_service import digestOf
from app.services.knowledge.draft_manifest import (
    KIND_CLASS,
    KIND_DOCUMENT_RELATION,
    KIND_PROPERTY,
    KIND_SEMANTIC_RELATION,
    OPERATION_CREATE,
    OPERATION_UPDATE,
    DraftPayloadError,
    ResolvedDraftItem,
    applyDraftItemsToManifest,
    validatePayload,
)
from app.services.knowledge.relation_validity import (
    RELATION_VALIDITY_TIMEZONE,
    VALIDITY_EFFECTIVE,
    VALIDITY_END_IS_INCLUSIVE,
    VALIDITY_EXPIRED,
    VALIDITY_NOT_YET_EFFECTIVE,
    evaluateRelationValidity,
    intervalsOverlap,
    prepareRelationValidityWindow,
)

_T0 = datetime(2026, 12, 14, 0, 0, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# C02 · 有效期区间的边界口径
# ---------------------------------------------------------------------------


def test_validity_end_is_left_closed_right_open() -> None:
    """V1.5 INT-02 定稿：**左闭右开**（与文档级口径一致）。"""
    assert VALIDITY_END_IS_INCLUSIVE is False


def test_start_boundary_is_inclusive() -> None:
    """``valid_from == now`` 即**已生效**（左闭）。"""
    result = evaluateRelationValidity(
        validFrom=_T0, validTo=_T0 + timedelta(days=1), now=_T0
    )
    assert result.state == VALIDITY_EFFECTIVE


def test_end_boundary_is_exclusive() -> None:
    """``valid_to == now`` 即**已过期**（右开）。"""
    result = evaluateRelationValidity(validFrom=_T0 - timedelta(days=1), validTo=_T0, now=_T0)
    assert result.state == VALIDITY_EXPIRED


def test_before_start_is_not_yet_effective() -> None:
    """开始**前** ⇒ 尚未生效。"""
    result = evaluateRelationValidity(
        validFrom=_T0 + timedelta(days=1), validTo=None, now=_T0
    )
    assert result.state == VALIDITY_NOT_YET_EFFECTIVE


def test_unbounded_window_is_long_term_effective() -> None:
    """**空结束** = 长期有效（= 存量行语义 ⇒ 恒有效）。"""
    result = evaluateRelationValidity(validFrom=_T0, validTo=None, now=_T0)
    assert result.state == VALIDITY_EFFECTIVE
    assert result.isBounded is True


def test_signed_off_timezone_constant_exists() -> None:
    """签署的业务时区常量存在且**不参与**比较（比较用绝对时刻）。"""
    assert RELATION_VALIDITY_TIMEZONE == "Asia/Shanghai"


def test_naive_datetime_is_treated_as_utc() -> None:
    """naive 时刻按 UTC 归一（不因缺时区抛 ``TypeError``）。"""
    naive = datetime(2026, 12, 13, 11, 0, 0)  # 视作 UTC ⇒ 已过期
    result = evaluateRelationValidity(validFrom=None, validTo=naive, now=_T0)
    assert result.state == VALIDITY_EXPIRED


def test_window_self_consistency_rejects_end_before_start() -> None:
    """终点必须**晚于**起点（与 DB CHECK 同口径）。"""
    window = prepareRelationValidityWindow(
        validFrom=_T0 + timedelta(days=1), validTo=_T0
    )
    assert window.isValid is False
    assert window.reason


# ---------------------------------------------------------------------------
# C02 · 区间冲突判定
# ---------------------------------------------------------------------------


def test_adjacent_intervals_do_not_overlap() -> None:
    """**接续**的两段（``[t1,t2)`` 与 ``[t2,t3)``）不重叠 ⇒ 允许共存。"""
    assert not intervalsOverlap(
        leftFrom=_T0,
        leftTo=_T0 + timedelta(days=1),
        rightFrom=_T0 + timedelta(days=1),
        rightTo=_T0 + timedelta(days=2),
    )


def test_overlapping_intervals_are_detected() -> None:
    """重叠区间 ⇒ 冲突。"""
    assert intervalsOverlap(
        leftFrom=_T0,
        leftTo=_T0 + timedelta(days=2),
        rightFrom=_T0 + timedelta(days=1),
        rightTo=_T0 + timedelta(days=3),
    )


def test_unbounded_interval_overlaps_everything() -> None:
    """无期限区间（长期有效）与任何区间都重叠。"""
    assert intervalsOverlap(
        leftFrom=None, leftTo=None, rightFrom=_T0, rightTo=_T0 + timedelta(days=1)
    )
    assert intervalsOverlap(
        leftFrom=_T0, leftTo=_T0 + timedelta(days=1), rightFrom=None, rightTo=None
    )


def test_disjoint_intervals_do_not_overlap() -> None:
    """完全不相交的两段不冲突。"""
    assert not intervalsOverlap(
        leftFrom=_T0,
        leftTo=_T0 + timedelta(days=1),
        rightFrom=_T0 + timedelta(days=2),
        rightTo=_T0 + timedelta(days=3),
    )


def test_overlap_is_symmetric() -> None:
    """重叠判定**对称**（顺序无关）。"""
    left = dict(leftFrom=_T0, leftTo=_T0 + timedelta(days=2))
    right = dict(rightFrom=_T0 + timedelta(days=1), rightTo=_T0 + timedelta(days=3))
    assert intervalsOverlap(**left, **right) == intervalsOverlap(**right, **left)


# ---------------------------------------------------------------------------
# 草稿载荷校验 + 候选快照变换（纯）
# ---------------------------------------------------------------------------


def test_unknown_payload_key_is_rejected() -> None:
    """未知键**拒绝**（拼错的键若被静默忽略 ⇒ 评审看到的快照会与意图不符）。"""
    with pytest.raises(DraftPayloadError):
        validatePayload(KIND_PROPERTY, {"propertyAliaz": "x"})


def test_relation_payload_allows_identity_fields() -> None:
    """关联载荷允许身份四元组（新建场景没有行 id ⇒ 靠身份匹配）。"""
    validatePayload(
        KIND_DOCUMENT_RELATION,
        {
            "documentId": "D1",
            "entityType": "SUPPLIER",
            "entityKey": "S1",
            "relationType": "CONTRACT",
            "validFrom": "2026-01-01T00:00:00+00:00",
        },
    )


def _manifest() -> dict:
    return {
        "schemaVersion": "v1",
        "domains": [],
        "classes": [
            {
                "className": "PurOrderDetail",
                "classAlias": "采购订单明细",
                "description": None,
                "sourceTable": "T_PO",
                "objectType": "Master",
                "objectOwner": None,
                "parentClassName": None,
                "properties": [
                    {
                        "propertyName": "promisedDate",
                        "propertyAlias": "承诺交期",
                        "businessAliases": [],
                        "description": None,
                        "dataType": "STRING",
                        "isPrimaryKey": False,
                        "isForeignKey": False,
                        "refClassName": None,
                        "sourceColumn": "PROMISED_DATE",
                        "unit": None,
                        "allowedValues": [],
                        "isNotNull": None,
                        "minValue": None,
                        "maxValue": None,
                        "regexPattern": None,
                    }
                ],
            }
        ],
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [],
        "sourceBindings": [],
    }


def test_apply_property_item_changes_only_the_target() -> None:
    """属性候选只改**目标属性**，别的属性不动。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_PROPERTY,
            operation=OPERATION_UPDATE,
            payload={"propertyAlias": "约定交期", "unit": "天"},
            targetId=1,
            className="PurOrderDetail",
            propertyName="promisedDate",
        )
    ]
    result = applyDraftItemsToManifest(base, items)
    prop = result["classes"][0]["properties"][0]
    assert prop["propertyAlias"] == "约定交期"
    assert prop["unit"] == "天"
    assert prop["propertyName"] == "promisedDate"


def test_apply_property_item_does_not_mutate_input() -> None:
    """**不改**入参（不可变）：返回值是新对象。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_PROPERTY,
            operation=OPERATION_UPDATE,
            payload={"propertyAlias": "约定交期"},
            targetId=1,
            className="PurOrderDetail",
            propertyName="promisedDate",
        )
    ]
    applyDraftItemsToManifest(base, items)
    assert base["classes"][0]["properties"][0]["propertyAlias"] == "承诺交期"


def test_apply_class_item_updates_class_fields() -> None:
    """类候选改类级字段。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_CLASS,
            operation=OPERATION_UPDATE,
            payload={"classAlias": "订单明细"},
            targetId=1,
            className="PurOrderDetail",
        )
    ]
    result = applyDraftItemsToManifest(base, items)
    assert result["classes"][0]["classAlias"] == "订单明细"


def test_apply_item_for_unknown_class_raises() -> None:
    """目标类不在快照里 ⇒ 明确报错（不静默忽略）。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_PROPERTY,
            operation=OPERATION_UPDATE,
            payload={"propertyAlias": "x"},
            targetId=9,
            className="NotInSnapshot",
            propertyName="foo",
        )
    ]
    with pytest.raises(DraftPayloadError):
        applyDraftItemsToManifest(base, items)


def test_relation_items_do_not_touch_the_manifest() -> None:
    """关联变更**不进**语义快照（关联不在快照分区里 ⇒ 走投影）。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_DOCUMENT_RELATION,
            operation=OPERATION_UPDATE,
            payload={"validFrom": "2026-01-01T00:00:00+00:00"},
            targetId=5,
            relationId=5,
        )
    ]
    result = applyDraftItemsToManifest(base, items)
    assert result == base


# ---------------------------------------------------------------------------
# 摘要（并发控制 / 审批绑定）
# ---------------------------------------------------------------------------


def test_digest_is_key_order_independent() -> None:
    """摘要与键序无关（同一内容 ⇒ 同一摘要 ⇒ 审批绑定可跨进程核对）。"""
    assert digestOf({"a": 1, "b": 2}) == digestOf({"b": 2, "a": 1})


def test_digest_changes_with_content() -> None:
    """内容变 ⇒ 摘要变（审批后改动 ⇒ 旧批准失效的判据）。"""
    assert digestOf({"a": 1}) != digestOf({"a": 2})


# ---------------------------------------------------------------------------
# V1.5.2 · 语义关系草稿载荷（与 DOCUMENT_RELATION 区分）
# ---------------------------------------------------------------------------


def test_semantic_relation_create_allows_identity_and_description() -> None:
    """语义关系 CREATE：端点身份三元组 + description 是合法载荷。"""
    validatePayload(
        KIND_SEMANTIC_RELATION,
        {
            "sourceClassName": "V152PurchaseOrder",
            "targetClassName": "V152Supplier",
            "relationType": "SUPPLIES",
            "description": "采购订单由供应商供应",
        },
        operation=OPERATION_CREATE,
    )


def test_semantic_relation_update_cannot_change_identity() -> None:
    """语义关系 UPDATE：不得顺手改端点 / 关系类型（那是删除 + 新建）。"""
    with pytest.raises(DraftPayloadError):
        validatePayload(
            KIND_SEMANTIC_RELATION,
            {"sourceClassName": "X", "targetClassName": "Y"},
            operation=OPERATION_UPDATE,
        )
    validatePayload(
        KIND_SEMANTIC_RELATION,
        {"description": "新说明"},
        operation=OPERATION_UPDATE,
    )


def test_semantic_relation_unknown_key_is_rejected() -> None:
    """语义关系载荷含未知键 ⇒ 拒绝（fail-fast）。"""
    with pytest.raises(DraftPayloadError):
        validatePayload(
            KIND_SEMANTIC_RELATION,
            {"sourceClassName": "X", "targetClassName": "Y", "relationType": "SUPPLIES", "foo": 1},
            operation=OPERATION_CREATE,
        )


def test_semantic_relation_items_do_not_touch_the_manifest() -> None:
    """语义关系不进语义快照（由发布后的投影落 ``ontology_relation``）。"""
    base = _manifest()
    items = [
        ResolvedDraftItem(
            kind=KIND_SEMANTIC_RELATION,
            operation=OPERATION_CREATE,
            payload={
                "sourceClassName": "PurOrderDetail",
                "targetClassName": "Supplier",
                "relationType": "SUPPLIES",
            },
            targetId=None,
            sourceClassName="PurOrderDetail",
            targetClassName="Supplier",
            relationType="SUPPLIES",
        )
    ]
    assert applyDraftItemsToManifest(base, items) == base
