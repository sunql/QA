"""CHAT-01 标准响应样本的单元测试（V1.5.1 A 线）。

钉住 CHAT-01 验收矩阵里**可由样本证明**的部分：

- **C02**（T03 结论卡）：A 共 2 行 60 件；追问甲 1 行 30 件；A+B 3 行 140 件；
  切换范围后**旧范围的明细不再出现**（不是把新范围叠在旧结果上）。
- **C03**（T04 按维度选图）：时间序列 ⇒ 趋势图；分类比较 ⇒ 条形图；
  单位混合 ⇒ 回退表格；**三者互斥**（不能混加）。
- **C04**（T05 分页排序）：**翻页不改变总量**；排序由服务端执行。
- **C09**（Δ 撤权后不自行重算）：卡片只呈现服务端给出的数字 ⇒
  样本服务里**没有任何前端可改写的入口**（返回的是新对象，调用方改不到内部状态）。

⚠️ 样本是**演练数据**（总控 §9.1），本测试钉的是「样本口径自洽」，
不代表业务口径已被核定。

纯单元（无 DB、无 HTTP）。
"""

from __future__ import annotations

from app.domain.exceptions import PermissionDeniedError, ValidationError
from app.services.answer_sample_service import (
    CARD_PROTOCOL_VERSION,
    SAMPLE_ANCHOR_DATE,
    SAMPLE_UNIT,
    sampleProcurementCard,
    sampleProductionCard,
)
from app.services.answer_scope import (
    ORG_OUT_OF_SCOPE_CODE,
    intersectRequestedOrganizations,
    normalizeListFilter,
)


def _metricValue(card: dict, key: str):
    for metric in card["metrics"]:
        if metric["key"] == key:
            return metric["value"]
    raise AssertionError(f"缺少指标 {key}")


def _rowKeys(rows: list[dict]) -> list[str]:
    """明细行键（组织/订单号-行号）。

    ⚠️ 订单号+行号**不唯一**：D1 = A/PO01/10 与 D5 = B/PO01/10 同号不同组织
    ⇒ 行键必须带组织，否则跨组织翻页会看起来「行重复」。
    默认排序 = 承诺日升序 ⇒ PO04(12-11) 在 PO01(12-13) 前。
    """
    return [f"{row['orgCode']}/{row['poNo']}-{row['poLine']}" for row in rows]


# ===== C02：结论卡（范围切换 + 旧范围清除）=====


def test_c02_org_a_scope_is_two_lines_sixty_units():
    card = sampleProcurementCard(orgs=("A",))
    assert card["state"] == "READY"
    assert _metricValue(card, "overdueLines") == 2
    assert _metricValue(card, "overdueQty") == 60
    assert card["unit"] == SAMPLE_UNIT
    assert card["total"] == 2
    assert card["asOfDate"] == SAMPLE_ANCHOR_DATE
    assert card["conclusion"] == "共 2 行逾期未交，合计 60 件"


def test_c02_followup_supplier_is_one_line_thirty_units():
    card = sampleProcurementCard(orgs=("A",), suppliers=("甲",))
    assert _metricValue(card, "overdueLines") == 1
    assert _metricValue(card, "overdueQty") == 30
    assert card["total"] == 1
    assert _rowKeys(card["rows"]) == ["A/PO01-10"]


def test_c02_expand_to_org_b_is_three_lines_one_hundred_forty_units():
    card = sampleProcurementCard(orgs=("A", "B"))
    assert _metricValue(card, "overdueLines") == 3
    assert _metricValue(card, "overdueQty") == 140
    assert card["total"] == 3


def test_c02_switching_scope_drops_previous_scope_rows():
    """切换范围后旧范围的明细必须消失（不能把 A+B 的 3 行留在 A 的卡片上）。"""
    wide = sampleProcurementCard(orgs=("A", "B"))
    narrow = sampleProcurementCard(orgs=("A",))
    wideKeys = _rowKeys(wide["rows"])
    narrowKeys = _rowKeys(narrow["rows"])
    assert wide["total"] == 3
    assert "B/PO01-10" in wideKeys  # D5 = B / PO01-10（与 D1 同订单号不同组织）
    # A 的范围内 D5 那行不可见；A 的行集合是 A+B 的**子集**（不是叠加）。
    assert narrow["total"] == 2
    assert set(narrowKeys) < set(wideKeys)
    assert narrowKeys == ["A/PO04-10", "A/PO01-10"]
    assert all(row["orgCode"] == "A" for row in narrow["rows"])


def test_c02_scope_metrics_do_not_leak_other_org():
    card = sampleProcurementCard(orgs=("A",))
    # D5（B / PO01-10，甲，逾期 80）不得进入 A 的任何指标。
    assert 80 not in [_metricValue(card, "overdueQty")]
    assert all(row["orgCode"] == "A" for row in card["rows"])


# ===== C03：按维度选图（三组互斥）=====


def test_c03_time_series_selects_trend_line():
    card = sampleProcurementCard(orgs=("A", "B"), groupBy="promiseDate")
    assert card["chartType"] == "line"
    assert card["visualRationale"]["code"] == "CHAT01_TIME_SERIES_TREND"
    assert card["chartOption"] is not None


def test_c03_category_selects_bar():
    card = sampleProcurementCard(orgs=("A", "B"), groupBy="supplier")
    assert card["chartType"] == "bar"
    assert card["visualRationale"]["code"] == "CHAT01_CATEGORY_BAR"


def test_c03_mixed_units_falls_back_to_table():
    card = sampleProcurementCard(orgs=("A", "B"), groupBy="supplier", includeOtherUnits=True)
    assert card["mixedUnits"] is True
    assert card["chartType"] == "table"
    assert card["visualRationale"]["code"] == "CHAT01_MIXED_UNITS_TABLE"
    # 图型不能混加：混合单位时不得同时给出 bar。
    assert card["chartType"] != "bar"


def test_c03_grouped_chart_totals_match_metric_total():
    """图表分组后的合计必须等于指标合计（图 / 表 / 指标三者一致）。"""
    card = sampleProcurementCard(orgs=("A", "B"), groupBy="supplier")
    groupedTotal = 0
    for series in card["chartOption"]["series"]:
        groupedTotal += sum(series["data"])
    assert groupedTotal == _metricValue(card, "overdueQty") == 140


def test_c03_ungrouped_defaults_to_table():
    card = sampleProcurementCard(orgs=("A",))
    assert card["chartType"] == "table"
    assert card["visualRationale"]["code"] == "CHAT01_DETAIL_TABLE"


# ===== C04：分页与排序（总量不随页变）=====


def test_c04_paging_does_not_change_total():
    first = sampleProcurementCard(orgs=("A", "B"), limit=2, offset=0)
    second = sampleProcurementCard(orgs=("A", "B"), limit=2, offset=2)
    assert first["total"] == second["total"] == 3
    assert len(first["rows"]) == 2
    assert len(second["rows"]) == 1
    assert set(_rowKeys(first["rows"])).isdisjoint(_rowKeys(second["rows"]))


def test_c04_paging_keeps_metric_total_unchanged():
    first = sampleProcurementCard(orgs=("A", "B"), limit=1, offset=0)
    last = sampleProcurementCard(orgs=("A", "B"), limit=1, offset=2)
    assert _metricValue(first, "overdueQty") == _metricValue(last, "overdueQty") == 140


def test_c04_sorting_is_applied_server_side():
    asc = sampleProcurementCard(orgs=("A", "B"), sortBy="openQty", sortOrder="asc")
    desc = sampleProcurementCard(orgs=("A", "B"), sortBy="openQty", sortOrder="desc")
    ascQty = [row["openQty"] for row in asc["rows"]]
    descQty = [row["openQty"] for row in desc["rows"]]
    assert ascQty == sorted(ascQty)
    assert descQty == sorted(descQty, reverse=True)
    assert ascQty != descQty


def test_c04_equal_total_but_different_rows_is_detectable():
    """等量调整但行级结果改变 ⇒ 只凭总量判定缓存有效会假绿。"""
    base = sampleProcurementCard(orgs=("A",))
    adjusted = sampleProcurementCard(orgs=("A",), scenario="adjusted")
    assert _metricValue(base, "overdueQty") == _metricValue(adjusted, "overdueQty") == 60
    assert _rowKeys(base["rows"]) != _rowKeys(adjusted["rows"])
    assert _rowKeys(base["rows"]) == ["A/PO04-10", "A/PO01-10"]
    assert _rowKeys(adjusted["rows"]) == ["A/PO04-10", "A/PO02-10", "A/PO01-10"]


# ===== 生产样本（总控 §9.1 第二套真值）=====


def test_production_sample_ratio_is_aggregate_not_average_of_rows():
    card = sampleProductionCard()
    assert _metricValue(card, "plannedQty") == 150
    assert _metricValue(card, "completedQty") == 110
    assert _metricValue(card, "completionRate") == 73.33
    assert card["conclusion"] == "合计完成 110 / 合计计划 150 = 73.33%"


def test_production_zero_plan_is_empty_not_zero_ratio():
    card = sampleProductionCard(scenario="zero")
    assert card["state"] == "EMPTY"
    assert card["reason"] == "ZERO_TOTAL_PLAN"
    assert _metricValue(card, "completionRate") is None
    assert card["chartType"] == "table"


def test_production_excludes_cross_period_rows():
    card = sampleProductionCard()
    assert card["total"] == 2
    assert all(row["lineKey"] != "PLAN-L0" for row in card["rows"])


# ===== C09：卡片不自算（返回新对象，调用方改不动内部状态）=====


def test_c09_returned_card_is_a_fresh_object_each_call():
    first = sampleProcurementCard(orgs=("A",))
    second = sampleProcurementCard(orgs=("A",))
    assert first is not second
    assert first["rows"] is not second["rows"]
    # 改一份不影响另一份（不可变数据原则）。
    first["rows"].append({"poNo": "HACK"})
    assert len(second["rows"]) == 2


# ===== 授权范围派生与筛选求交（V1.5.2 CHAT-01）=====


def test_empty_owned_scope_returns_empty_card_without_falling_back_to_org_a():
    """无授权组织 ⇒ 空卡（不回落 A、不给任何指标/行/图）。"""
    card = sampleProcurementCard(orgs=())
    assert card["state"] == "EMPTY"
    assert card["reason"] == "NO_AUTHORIZED_SCOPE"
    assert card["rows"] == []
    assert card["metrics"] == []
    assert card["total"] == 0
    assert card["filters"]["organizationCodes"] == []
    assert card["chartType"] is None


def test_scope_intersection_uses_all_authorized_when_not_requested():
    assert intersectRequestedOrganizations(["B", "A"], None) == ("A", "B")
    assert intersectRequestedOrganizations(["A", "B"], []) == ("A", "B")


def test_scope_intersection_narrows_to_requested_subset():
    assert intersectRequestedOrganizations(["A", "B"], ["A"]) == ("A",)
    assert intersectRequestedOrganizations(["A", "B"], ["B", "A", "A"]) == ("A", "B")


def test_scope_intersection_rejects_out_of_scope_org_with_stable_code():
    try:
        intersectRequestedOrganizations(["A"], ["A", "B"])
    except PermissionDeniedError as exc:
        assert exc.details["code"] == ORG_OUT_OF_SCOPE_CODE
    else:  # pragma: no cover - 防御：必须拒绝
        raise AssertionError("越权组织请求未被拒绝")


def test_scope_intersection_without_authorized_scope_is_empty():
    assert intersectRequestedOrganizations([], None) == ()


def test_supplier_filter_is_cleaned_and_bounded():
    assert normalizeListFilter([" 甲 ", "", "乙", "甲"]) == ("甲", "乙")
    try:
        normalizeListFilter(["x" * 65])
    except ValidationError as exc:
        assert exc.details["code"] == "FILTER_VALUE_TOO_LONG"
    else:  # pragma: no cover
        raise AssertionError("超长筛选值未被拒绝")
    try:
        normalizeListFilter([f"v{i}" for i in range(21)])
    except ValidationError as exc:
        assert exc.details["code"] == "TOO_MANY_FILTER_VALUES"
    else:  # pragma: no cover
        raise AssertionError("超量筛选值未被拒绝")


def test_sample_cards_declare_protocol_version_and_not_degraded():
    procurement = sampleProcurementCard(orgs=("A",))
    production = sampleProductionCard()
    assert procurement["protocolVersion"] == CARD_PROTOCOL_VERSION
    assert procurement["degraded"] is False
    assert production["protocolVersion"] == CARD_PROTOCOL_VERSION
    assert production["degraded"] is False
