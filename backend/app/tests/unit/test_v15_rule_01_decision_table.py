"""V1.5 B 线 · RULE-01 · 决策表引擎单测（纯函数，无数据库）。

覆盖任务书验收矩阵的**引擎侧**断言：

- C01：无权字段与脚本表达式 ⇒ 编辑与直接提交**都**拒绝；
- C02：今天到期 / 关闭 / 缺日期 ⇒ **不逾期 / 排除 / 异常**三类可区分；
- C03：重复行与**同级冲突**可定位到具体行；
- 区间重叠：同一 code 的已发布版本区间相交可判定；
- 空值语义、运算符矩阵、优先级裁决、版本差异。
"""

from __future__ import annotations

import copy
import json
from datetime import date
from decimal import Decimal

import pytest

from app.services.business_rule.procurement_rules import (
    CALIBER_CLOSED_EXCLUDED,
    CALIBER_MISSING_DATE,
    CALIBER_NORMAL_OPEN,
    CALIBER_OVERDUE,
    CALIBER_SETTLED,
    OUTCOME_CLOSED_EXCLUDED,
    OUTCOME_DUE_TODAY,
    OUTCOME_MISSING_DATE,
    OUTCOME_NORMAL_OPEN,
    OUTCOME_OVERDUE,
    OUTCOME_SETTLED,
    PROCUREMENT_RULE_TEMPLATE,
    buildProcurementFacts,
)
from app.services.business_rule.rule_evaluator import diffTables, evaluate
from app.services.business_rule.rule_model import (
    parseTable,
    validityOverlaps,
)
from app.services.business_rule.rule_review import (
    CODE_CODE_TOO_LONG,
    CODE_DEFINITION_INVALID,
    CODE_DEFINITION_MISSING,
    CODE_MISMATCH,
    REVIEW_PROTOCOL_VERSION,
    candidatePayloadDigest,
    decodeReviewLink,
    draftRefOf,
    encodeReviewLink,
    parseCandidateDefinition,
)

FIXED_TODAY = date(2026, 12, 14)


def _template() -> dict:
    return copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)


def _caliber() -> dict:
    """权威口径的输出（D1–D7 世界）。"""
    return {
        "rows": [
            {
                "rowKey": "A:PO01:10",
                "sample": "D1",
                "openQty": 30,
                "overdueDays": 1,
                "expectedDate": "2026-12-13",
            },
            {
                "rowKey": "A:PO04:10",
                "sample": "D6",
                "openQty": 30,
                "overdueDays": 3,
                "expectedDate": "2026-12-11",
            },
        ],
        "anomaliesNoDate": [{"rowKey": "A:PO03:10", "sample": "D4", "openQty": 20}],
        "excludedClosed": [{"rowKey": "A:PO05:10", "sample": "D7", "reason": "CLOSED"}],
        "settled": [{"rowKey": "A:PO02:10", "sample": "D3", "openQty": 0}],
    }


def _sourceRows() -> list[dict]:
    return [
        {
            "rowKey": "A:PO01:10",
            "orgCode": "A",
            "poNo": "PO01",
            "poLine": 10,
            "supplierCode": "甲",
            "unit": "件",
            "orderStatus": "OPEN",
            "expectedDate": "2026-12-13",
            "orderQty": 100,
            "receipts": [{"qty": 40}, {"qty": 30}],
        },
        {
            "rowKey": "A:PO01:20",
            "orgCode": "A",
            "poNo": "PO01",
            "poLine": 20,
            "supplierCode": "甲",
            "unit": "件",
            "orderStatus": "OPEN",
            "expectedDate": "2026-12-14",
            "orderQty": 50,
            "receipts": [{"qty": 10}],
        },
        {
            "rowKey": "A:PO02:10",
            "orgCode": "A",
            "poNo": "PO02",
            "poLine": 10,
            "supplierCode": "乙",
            "unit": "件",
            "orderStatus": "OPEN",
            "expectedDate": "2026-12-12",
            "orderQty": 60,
            "receipts": [{"qty": 60}],
        },
        {
            "rowKey": "A:PO03:10",
            "orgCode": "A",
            "poNo": "PO03",
            "poLine": 10,
            "supplierCode": "乙",
            "unit": "件",
            "orderStatus": "OPEN",
            "expectedDate": None,
            "orderQty": 20,
            "receipts": [],
        },
        {
            "rowKey": "A:PO05:10",
            "orgCode": "A",
            "poNo": "PO05",
            "poLine": 10,
            "supplierCode": "乙",
            "unit": "件",
            "orderStatus": "CLOSED",
            "expectedDate": "2026-12-10",
            "orderQty": 20,
            "receipts": [],
        },
    ]


def _facts():
    return buildProcurementFacts(
        _sourceRows(), asOfDate=FIXED_TODAY, caliber=_caliber()
    )


# ---------------------------------------------------------------------------
# C01 · 无权字段与脚本表达式
# ---------------------------------------------------------------------------


def test_c01_unauthorized_field_is_rejected() -> None:
    template = _template()
    template["rows"][0]["whenAll"].append(
        {"field": "secretField", "operator": "eq", "value": "x"}
    )
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "FIELD_NOT_AUTHORIZED" in codes
    assert report.hasBlocking


def test_c01_script_expression_key_is_rejected() -> None:
    template = _template()
    template["rows"][0]["whenAll"][0]["expression"] = "lambda f: f(1)"
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "SCRIPT_EXPRESSION_REJECTED" in codes


def test_c01_script_expression_value_is_rejected() -> None:
    template = _template()
    template["rows"][0]["whenAll"][0]["value"] = "lambda x: __import__('os')"
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "SCRIPT_EXPRESSION_REJECTED" in codes


def test_c01_unknown_operator_is_rejected() -> None:
    template = _template()
    template["rows"][0]["whenAll"][0]["operator"] = "contains"
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "OPERATOR_NOT_ALLOWED" in codes


def test_c01_ordered_operator_on_string_field_is_rejected() -> None:
    template = _template()
    template["rows"][0]["whenAll"][0] = {
        "field": "lineStatus",
        "operator": "lt",
        "value": "OPEN",
    }
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "OPERATOR_TYPE_MISMATCH" in codes


# ---------------------------------------------------------------------------
# C02 · 四类规则边界（今天到期 / 关闭 / 缺日期 / 收齐）
# ---------------------------------------------------------------------------


def test_c02_four_categories_are_distinguishable() -> None:
    table, report = parseTable(_template())
    assert table is not None and not report.hasBlocking
    facts = {fact.factId: fact for fact in _facts()}
    conclusions = {
        factId: evaluate(table, fact.fields).conclusion
        for factId, fact in facts.items()
    }
    # D1 逾期（承诺日 12-13 早于当天，未交 30）
    assert conclusions["A:PO01:10"] == OUTCOME_OVERDUE
    # D2 今天到期（12-14 = 当天）⇒ 临界交期，**不判逾期**
    assert conclusions["A:PO01:20"] == OUTCOME_DUE_TODAY
    # D3 收齐
    assert conclusions["A:PO02:10"] == OUTCOME_SETTLED
    # D4 缺日期 ⇒ 异常
    assert conclusions["A:PO03:10"] == OUTCOME_MISSING_DATE
    # D7 关闭 ⇒ 排除
    assert conclusions["A:PO05:10"] == OUTCOME_CLOSED_EXCLUDED


def test_c02_today_due_row_is_never_overdue() -> None:
    """等于当天不判逾期（显式断言：DUE_TODAY 不等于 OVERDUE）。"""
    table, _ = parseTable(_template())
    assert table is not None
    facts = {fact.factId: fact for fact in _facts()}
    evaluation = evaluate(table, facts["A:PO01:20"].fields)
    assert evaluation.conclusion == OUTCOME_DUE_TODAY
    assert evaluation.conclusion != OUTCOME_OVERDUE
    assert evaluation.hit is not None
    assert evaluation.hit.rowId == "due-today"


def test_c02_closed_and_missing_date_are_not_overdue() -> None:
    table, _ = parseTable(_template())
    assert table is not None
    facts = {fact.factId: fact for fact in _facts()}
    for factId in ("A:PO03:10", "A:PO05:10"):
        assert evaluate(table, facts[factId].fields).conclusion != OUTCOME_OVERDUE


def test_c02_hit_explanation_contains_row_source_and_threshold() -> None:
    """命中解释必须给出命中行、输入来源与阈值。"""
    table, _ = parseTable(_template())
    assert table is not None
    facts = {fact.factId: fact for fact in _facts()}
    hit = evaluate(table, facts["A:PO01:10"].fields).hit
    assert hit is not None
    assert hit.rowId == "overdue"
    assert hit.priority == 30
    assert hit.explanation
    traces = {trace.field: trace for trace in hit.traces}
    assert traces["openQty"].expected == Decimal(0)
    assert traces["openQty"].actual == Decimal(30)
    assert traces["openQty"].source == "procurement.caliber.openQty"
    assert traces["authoritativeOutcome"].source.startswith("procurement.caliber")


# ---------------------------------------------------------------------------
# C03 · 重复 / 同级冲突 / 区间重叠
# ---------------------------------------------------------------------------


def test_c03_duplicate_rows_are_detected() -> None:
    template = _template()
    template["rows"].append(copy.deepcopy(template["rows"][0]))
    template["rows"][-1]["rowId"] = "closed-excluded-copy"
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "ROW_DUPLICATED" in codes


def test_c03_same_priority_conflicting_rows_are_detected() -> None:
    template = _template()
    conflicting = {
        "rowId": "overdue-alt",
        "priority": 30,
        "whenAll": [
            {"field": "authoritativeOutcome", "operator": "eq", "value": CALIBER_OVERDUE},
            {"field": "openQty", "operator": "gt", "value": 0},
        ],
        "conclusion": OUTCOME_NORMAL_OPEN,
        "severity": "LOW",
        "explanation": "与 overdue 同优先级但结论相反",
    }
    template["rows"].append(conflicting)
    table, report = parseTable(template)
    assert table is not None
    conflictIssues = [
        issue for issue in report.blockingIssues if issue.code == "PRIORITY_CONFLICT"
    ]
    assert conflictIssues
    assert set(conflictIssues[0].rowIds) == {"overdue", "overdue-alt"}


def test_c03_mutually_exclusive_same_priority_rows_are_not_a_conflict() -> None:
    """互斥条件（同优先级、结论相反）**不算**冲突。"""
    template = _template()
    template["rows"].append(
        {
            "rowId": "settled-alt",
            "priority": 50,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_SETTLED,
                },
                {"field": "openQty", "operator": "gt", "value": 0},
            ],
            "conclusion": OUTCOME_OVERDUE,
            "severity": "LOW",
            "explanation": "与 settled 同优先级但互斥",
        }
    )
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "PRIORITY_CONFLICT" not in codes


def test_c03_different_priority_rows_are_not_a_conflict() -> None:
    template = _template()
    template["rows"].append(
        {
            "rowId": "overdue-low-priority",
            "priority": 99,
            "whenAll": [
                {
                    "field": "authoritativeOutcome",
                    "operator": "eq",
                    "value": CALIBER_OVERDUE,
                },
            ],
            "conclusion": OUTCOME_NORMAL_OPEN,
            "severity": "LOW",
            "explanation": "优先级不同 ⇒ 由优先级裁决",
        }
    )
    table, report = parseTable(template)
    assert table is not None
    codes = {issue.code for issue in report.blockingIssues}
    assert "PRIORITY_CONFLICT" not in codes


def test_validity_overlap_is_detected() -> None:
    assert validityOverlaps(
        date(2026, 12, 1), date(2026, 12, 20), date(2026, 12, 20), None
    ) is False
    assert validityOverlaps(
        date(2026, 12, 1), date(2026, 12, 20), date(2026, 12, 19), None
    ) is True
    assert validityOverlaps(None, None, date(2026, 12, 19), None) is True


# ---------------------------------------------------------------------------
# 空值语义 / 运算符矩阵 / 优先级裁决 / 版本差异
# ---------------------------------------------------------------------------


def test_null_semantics_skip_versus_match() -> None:
    template = {
        "code": "T",
        "name": "T",
        "domain": "generic",
        "fields": ["value"],
        "rows": [
            {
                "rowId": "r1",
                "priority": 10,
                "whenAll": [
                    {
                        "field": "value",
                        "operator": "gt",
                        "value": 0,
                        "nullPolicy": "skip",
                    }
                ],
                "conclusion": "HIT",
            }
        ],
    }
    table, report = parseTable(template)
    assert table is not None and not report.hasBlocking
    assert evaluate(table, {"value": None}).conclusion == "NO_MATCH"
    assert evaluate(table, {"value": 5}).conclusion == "HIT"
    template["rows"][0]["whenAll"][0]["nullPolicy"] = "match"
    table2, _ = parseTable(template)
    assert table2 is not None
    assert evaluate(table2, {"value": None}).conclusion == "HIT"


def test_is_null_and_is_not_null_operators() -> None:
    template = {
        "code": "T",
        "name": "T",
        "domain": "generic",
        "fields": ["value"],
        "rows": [
            {
                "rowId": "r1",
                "priority": 10,
                "whenAll": [
                    {"field": "value", "operator": "is_null", "value": None}
                ],
                "conclusion": "NULL",
            }
        ],
    }
    table, _ = parseTable(template)
    assert table is not None
    assert evaluate(table, {"value": None}).conclusion == "NULL"
    assert evaluate(table, {"value": 1}).conclusion == "NO_MATCH"


def test_priority_order_decides_the_winner() -> None:
    template = {
        "code": "T",
        "name": "T",
        "domain": "generic",
        "fields": ["value"],
        "rows": [
            {
                "rowId": "low",
                "priority": 90,
                "whenAll": [
                    {"field": "value", "operator": "gt", "value": 0}
                ],
                "conclusion": "LOW",
            },
            {
                "rowId": "high",
                "priority": 10,
                "whenAll": [
                    {"field": "value", "operator": "gt", "value": 0}
                ],
                "conclusion": "HIGH",
            },
        ],
    }
    table, report = parseTable(template)
    assert table is not None and not report.hasBlocking
    evaluation = evaluate(table, {"value": 3})
    assert evaluation.conclusion == "HIGH"
    assert evaluation.hit is not None and evaluation.hit.rowId == "high"


def test_version_diff_reports_changed_rows() -> None:
    left, _ = parseTable(_template())
    assert left is not None
    template = _template()
    template["rows"][0]["explanation"] = "改了说法"
    right, _ = parseTable(template)
    assert right is not None
    diff = diffTables(left, right)
    assert diff.changedRows == ("closed-excluded",)
    assert diff.addedRows == ()
    assert diff.removedRows == ()


def test_template_itself_has_no_conflict_or_duplicate() -> None:
    """交付的规则模板必须自身通过校验（否则发布闸门会挡住它）。"""
    table, report = parseTable(_template())
    assert table is not None
    assert not report.hasBlocking, [issue.toDict() for issue in report.blockingIssues]


def test_caliber_outcomes_are_not_recomputed_by_the_adapter() -> None:
    """装配器只搬运权威口径的分类，不自己判逾期。"""
    facts = {fact.factId: fact for fact in _facts()}
    assert facts["A:PO01:10"].fields["authoritativeOutcome"] == CALIBER_OVERDUE
    assert facts["A:PO03:10"].fields["authoritativeOutcome"] == CALIBER_MISSING_DATE
    assert facts["A:PO05:10"].fields["authoritativeOutcome"] == CALIBER_CLOSED_EXCLUDED
    assert facts["A:PO02:10"].fields["authoritativeOutcome"] == CALIBER_SETTLED
    assert facts["A:PO01:20"].fields["authoritativeOutcome"] == CALIBER_NORMAL_OPEN


@pytest.mark.parametrize(
    "operator",
    ["eq", "ne", "lt", "le", "gt", "ge", "in", "not_in", "between"],
)
def test_operators_accept_scalars(operator: str) -> None:
    template = {
        "code": "T",
        "name": "T",
        "domain": "generic",
        "fields": ["value"],
        "rows": [
            {
                "rowId": "r1",
                "priority": 10,
                "whenAll": [
                    {"field": "value", "operator": operator, "value": 1, "valueTo": 5}
                ],
                "conclusion": "HIT",
            }
        ],
    }
    table, report = parseTable(template)
    assert table is not None, operator
    if operator in ("in", "not_in"):
        # in / not_in 需要列表取值 ⇒ 单值形态应被拒绝
        assert report.hasBlocking
    else:
        assert not report.hasBlocking, operator


# ---------------------------------------------------------------------------
# V1.5.2 Δ · 候选 → 规则审阅协议（纯函数）
# ---------------------------------------------------------------------------


def _rulePayload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "ruleCode": "PROCUREMENT_LINE_JUDGEMENT",
        "ruleName": "候选规则",
        "domain": "procurement",
        "definition": _template(),
        "description": "候选说明",
    }
    payload.update(overrides)
    return payload


def test_review_protocol_version_and_draft_ref_format() -> None:
    assert REVIEW_PROTOCOL_VERSION == "v152-rule01/1.0"
    assert draftRefOf("PUR_RULE", 3) == "rule:PUR_RULE@3"
    assert len(draftRefOf("A" * 48, 9999)) <= 64


def test_review_link_round_trip_and_rejects_foreign_note() -> None:
    link = {
        "protocolVersion": REVIEW_PROTOCOL_VERSION,
        "candidateId": 7,
        "sourceRefs": [{"kind": "table", "tableName": "T_PO"}],
        "inputVersion": {"runId": 2},
    }
    assert decodeReviewLink(encodeReviewLink(link)) == link
    assert decodeReviewLink(None) is None
    assert decodeReviewLink("not-json") is None
    assert decodeReviewLink('{"protocolVersion":"other"}') is None
    assert decodeReviewLink("[1,2]") is None


def test_candidate_payload_digest_is_stable_and_key_order_free() -> None:
    left = {"a": 1, "b": {"x": 2, "y": 3}}
    right = {"b": {"y": 3, "x": 2}, "a": 1}
    assert candidatePayloadDigest(left) == candidatePayloadDigest(right)
    assert candidatePayloadDigest(left) != candidatePayloadDigest({"a": 2})


def test_parse_candidate_definition_accepts_object_and_json_string() -> None:
    payload = _rulePayload()
    definition, code, message = parseCandidateDefinition(
        payload, "rule:PROCUREMENT_LINE_JUDGEMENT"
    )
    assert code is None and message is None
    assert definition is not None and definition["code"] == "PROCUREMENT_LINE_JUDGEMENT"

    asString = _rulePayload(definition=json.dumps(_template(), ensure_ascii=False))
    fromString, strCode, _ = parseCandidateDefinition(
        asString, "rule:PROCUREMENT_LINE_JUDGEMENT"
    )
    assert strCode is None
    assert fromString == definition


def test_parse_candidate_definition_fills_identity_from_payload_and_target_key() -> None:
    bare = {
        "code": None,
        "fields": ["value"],
        "rows": [{"rowId": "r", "priority": 1, "conclusion": "HIT"}],
    }
    # code 缺失 ⇒ 从 targetKey 的 rule:<code> 派生；name/domain/description 由 payload 补齐
    payload = {
        "ruleCode": "",
        "ruleName": "补齐名称",
        "domain": "generic",
        "description": "补齐说明",
        "definition": dict(bare),
    }
    definition, code, message = parseCandidateDefinition(payload, "rule:DERIVED")
    assert code is None and message is None
    assert definition is not None
    assert definition["code"] == "DERIVED"
    assert definition["name"] == "补齐名称"
    assert definition["domain"] == "generic"
    assert definition["description"] == "补齐说明"


def test_parse_candidate_definition_reports_missing_invalid_mismatch_and_long_code() -> None:
    missing, missingCode, _ = parseCandidateDefinition({}, "rule:X")
    assert missing is None and missingCode == CODE_DEFINITION_MISSING

    badJson, badJsonCode, _ = parseCandidateDefinition(
        {"definition": "{not-json"}, "rule:X"
    )
    assert badJson is None and badJsonCode == CODE_DEFINITION_INVALID

    notObject, notObjectCode, _ = parseCandidateDefinition(
        {"definition": ["rows"]}, "rule:X"
    )
    assert notObject is None and notObjectCode == CODE_DEFINITION_INVALID

    mismatch, mismatchCode, _ = parseCandidateDefinition(
        _rulePayload(ruleCode="OTHER"), "rule:OTHER"
    )
    assert mismatch is None and mismatchCode == CODE_MISMATCH

    tooLong, longCode, _ = parseCandidateDefinition(
        _rulePayload(
            ruleCode="L" * 49,
            definition={
                "code": "L" * 49,
                "name": "过长编码",
                "domain": "procurement",
                "fields": [],
                "rows": [],
            },
        ),
        "rule:" + "L" * 49,
    )
    assert tooLong is None and longCode == CODE_CODE_TOO_LONG


def test_candidate_definition_with_script_is_rejected_by_parse_table() -> None:
    payload = _rulePayload()
    definition, errorCode, _ = parseCandidateDefinition(
        payload, "rule:PROCUREMENT_LINE_JUDGEMENT"
    )
    assert errorCode is None and definition is not None
    definition["rows"][0]["expression"] = "lambda f: f(1)"
    table, report = parseTable(definition)
    assert table is not None
    assert report.hasHardError
    assert any(issue.code == "SCRIPT_EXPRESSION_REJECTED" for issue in report.issues)
