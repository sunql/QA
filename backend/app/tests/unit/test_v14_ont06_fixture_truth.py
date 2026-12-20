"""ONT-06 · T01（E01/E03）固定真值：D1～D7 独立复算（纯函数 / 无 IO）。

判据来源：任务书 §4「采购联验夹具」原文。本文件只吃**原始订单行与原始收货
记录**复算真值，不调用任何被测查询或 SQL builder —— 避免「用实现验证实现」。
"""

from __future__ import annotations

from app.tests.integration._v14_ont06_support import (
    BINDING_GAPS,
    EXPECTED_OVERDUE,
    FIXED_TODAY,
    FIXED_TODAY_ISO,
    RAW_ORDERS,
    RAW_RECEIPTS,
    RESOLVED_GAPS,
    oracleToPostgres,
    reconcileFixture,
)


def _bySample(result: dict) -> dict[str, dict]:
    return {line["sample"]: line for line in result["lines"]}


def test_fixture_loads_seven_samples_on_fixed_local_day() -> None:
    result = reconcileFixture()

    assert result["today"] == FIXED_TODAY_ISO == "2026-12-14"
    assert FIXED_TODAY.isoformat() == "2026-12-14"
    assert "Asia/Shanghai" in result["timezone"]
    assert [line["sample"] for line in result["lines"]] == [
        "D1", "D2", "D3", "D4", "D5", "D6", "D7",
    ]
    assert len(RAW_ORDERS) == 7
    assert len(RAW_RECEIPTS) == 7


def test_reconcile_matches_task_book_expected_aggregates() -> None:
    result = reconcileFixture()

    for scope, expected in EXPECTED_OVERDUE.items():
        actual = result["aggregates"][scope]
        assert actual["lines"] == expected["lines"], (scope, actual)
        assert actual["qty"] == expected["qty"], (scope, actual)
        assert tuple(actual["samples"]) == expected["samples"], (scope, actual)


def test_per_line_truth_keeps_dates_units_and_reversal() -> None:
    lines = _bySample(reconcileFixture())

    # D1：A/PO01-10 承诺 12-13，100 - (40+30) = 30 ⇒ 逾期 1 天
    assert lines["D1"]["org"] == "A"
    assert lines["D1"]["netReceived"] == 70
    assert lines["D1"]["openQty"] == 30
    assert lines["D1"]["overdueDays"] == 1
    assert lines["D1"]["state"] == "OVERDUE"

    # D2：承诺日 = 当天（12-14）⇒ 未交 40 但今天不逾期（严格早于当天）
    assert lines["D2"]["openQty"] == 40
    assert lines["D2"]["overdueDays"] == 0
    assert lines["D2"]["state"] == "OPEN"
    assert lines["D2"]["isOverdue"] is False

    # D3：60 收齐 ⇒ 已交齐
    assert lines["D3"]["netReceived"] == 60
    assert lines["D3"]["openQty"] == 0
    assert lines["D3"]["state"] == "SETTLED"

    # D4：承诺日为空 ⇒ 单列异常，不计逾期
    assert lines["D4"]["expectedDate"] is None
    assert lines["D4"]["state"] == "ANOMALY_NO_DATE"
    assert lines["D4"]["isOverdue"] is False
    assert lines["D4"]["overdueDays"] is None

    # D5：组织 B 同 PO 号（PO01-10）但属不同组织 ⇒ 未交 80
    assert lines["D5"]["org"] == "B"
    assert lines["D5"]["poNo"] == lines["D1"]["poNo"] == "PO01"
    assert lines["D5"]["poLine"] == lines["D1"]["poLine"] == "10"
    assert lines["D5"]["openQty"] == 80
    assert lines["D5"]["state"] == "OVERDUE"

    # D6：60 + 冲销 -10 = 50 ⇒ 80 - 50 = 30
    assert lines["D6"]["netReceived"] == 50
    assert lines["D6"]["openQty"] == 30
    assert lines["D6"]["overdueDays"] == 3
    assert lines["D6"]["state"] == "OVERDUE"

    # D7：已关闭 ⇒ 排除（既不计欠交也不计逾期）
    assert lines["D7"]["orderStatus"] == "CLOSED"
    assert lines["D7"]["state"] == "EXCLUDED_CLOSED"
    assert lines["D7"]["isOverdue"] is False

    # 单位：夹具全部为「件」（不同单位不直接加总这一结构约束另见 bindingGaps）
    assert {line["unit"] for line in lines.values()} == {"件"}


def test_expected_non_overdue_rows_do_not_enter_overdue_aggregates() -> None:
    result = reconcileFixture()

    assert sorted(result["excludedClosed"]) == ["D7"]
    assert sorted(result["anomaliesNoDate"]) == ["D4"]
    assert sorted(result["settled"]) == ["D3"]
    # D2 未交 40 但未到期 ⇒ 不混入任何逾期汇总
    assert "D2" not in result["aggregates"]["A"]["samples"]
    # D5 是组织 B ⇒ 不出现在 A 的汇总里
    assert "D5" not in result["aggregates"]["A"]["samples"]
    # A+B 才包含 D5
    assert result["aggregates"]["A+B"]["samples"] == ["D1", "D5", "D6"]


def test_binding_gaps_are_registered_not_bent_to_expectations() -> None:
    """绑定缺口必须显式登记（不得改预期迁就实现）。

    修复线关闭的缺口保留在 ``RESOLVED_GAPS``；**两条修复线合流后全部关闭**
    （ONT-06 缺口修复线 1 关闭组织 / 关闭行 / 无日期 / 冲销四条，缺口修复线 2
    关闭单位分组一条）⇒ ``BINDING_GAPS`` 为空。
    """
    gapCodes = {gap["gap"] for gap in BINDING_GAPS}
    resolvedCodes = {gap["gap"] for gap in RESOLVED_GAPS}

    assert gapCodes == set()
    assert {
        "ORG_KEY",
        "CLOSED_EXCLUSION",
        "NO_DATE_ANOMALY",
        "REVERSAL_REPRESENTATION",
        "UNIT_GROUPING",
    } <= resolvedCodes


def test_oracle_to_postgres_translation_is_deterministic() -> None:
    sql = (
        "SELECT TRUNC(DATE '2026-12-14') - TRUNC(O.EXP_RCV_DATE) AS OVERDUE_DAYS, "
        "NVL(SUM(X), 0) AS OPEN_QTY FROM THBI.T O "
        "ORDER BY OPEN_QTY DESC FETCH FIRST 20 ROWS ONLY OFFSET 5"
    )

    translated = oracleToPostgres(sql)

    assert "TRUNC(" not in translated.upper()
    assert "NVL(" not in translated.upper()
    assert "CAST(DATE '2026-12-14' AS DATE)" in translated
    assert "CAST(O.EXP_RCV_DATE AS DATE)" in translated
    assert "COALESCE(SUM(X), 0)" in translated
    assert translated.rstrip().endswith("LIMIT 20 OFFSET 5")
