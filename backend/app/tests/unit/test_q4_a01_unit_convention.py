"""Q4-A01 量纲（单位口径）归一化单测 —— 合成单测，**不连 DB、不调模型**。

## 为什么要有这组用例

Q4-A01 的诊断运行（``artifacts/run-diagnostic8/``）在 32 个键上暴露了
**4 个键**的判定分歧，全部落在**量纲**上：

- ``FUSION-013#10/#11``：实测 ``0.3`` + 单位 ``%（每逾期一日…）``
  ⇒ 语义是 **0.3%**（与合同原件第六条 6.1 逐字一致）；
  期望行写 ``0.3`` + 单位 ``比例`` ⇒ 语义是 **30%** ⇒ **差 100 倍**。
- ``FUSION-014#10/#11``：实测 ``30`` + 单位 ``%`` ⇒ 语义是 **30%**；
  期望行写 ``0.3`` + 单位 ``比例`` ⇒ 语义也是 **30%** ⇒ **语义等价**，
  只是刻度不同。

⇒ 旧评分器对 ``unit`` 做**字面等值**、对 ``value`` 做**裸数值**比较 ⇒
把「刻度不同但语义相同」判成 ``VALUE_MISMATCH``（**量纲误判**）。

## 这组用例证明什么（对应 Q4-D01 交接件 §3）

1. 比例 → 百分数的**单向**换算：``0.003`` 显示 ``0.3%``、``0.3`` 显示 ``30%``；
2. **已带百分号的值不得再乘 100**（``30`` + ``%`` ⇒ ``30%``，不是 ``3000%``）；
3. **同值异义必须按题号区分存储单位**：同一个 ``0.3``，按「比例」读是 30%，
   按「百分数」读是 0.3% ⇒ 存储单位必须由**期望行**显式声明，不能由数值猜；
4. **拆分维度**：单位字段里带的散文尾巴（如 ``%（每逾期一日按合同总金额计付``）
   是**注释**，不是单位本体 ⇒ 不得因此判不符。

## 边界

- 本组用例**不涉及金标改动**（``FUSION-013`` 的期望值改写等裁定，见
  Q4-D01 交接件「A01 不能做的」）；
- 断言的是**量纲判定**口径，不是对模型质量的评价。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.eval.fusion.scoring import ModeResult, _valuesMatch
from scripts.eval.fusion.unit_convention import (
    PERCENT,
    RATIO,
    displayValue,
    normalizedPair,
    splitUnit,
    toPercent,
    toRatio,
)
from scripts.eval.fusion.v152_mode_results import modeResultRows
from scripts.eval.fusion.scoring import scoreRun


# ── 1. 拆分维度：单位词头与散文尾巴分离 ────────────────────────────────


def test_split_unit_extracts_percent_token_from_prose_tail() -> None:
    """``%（每逾期一日按合同总金额计付`` ⇒ 维度 percent，尾巴是注释。"""

    spec = splitUnit("%（每逾期一日按合同总金额计付")
    assert spec.dimension == PERCENT
    assert spec.token == "%"
    assert "每逾期一日" in spec.note


def test_split_unit_treats_ratio_token_as_ratio_dimension() -> None:
    spec = splitUnit("比例")
    assert spec.dimension == RATIO
    assert spec.token == "比例"
    assert spec.note == ""


def test_split_unit_keeps_count_units_as_opaque_dimension() -> None:
    """``行`` / ``件`` 不是率值维度 ⇒ 原样保留（不做任何换算）。"""

    assert splitUnit("行").dimension == "行"
    assert splitUnit("件").dimension == "件"


# ── 2. 比例 ⇄ 百分数换算（含「已带 % 不得再乘 100」） ───────────────────


def test_ratio_003_displays_as_0_3_percent() -> None:
    """比例 0.003 ⇒ 展示 0.3%。"""

    assert displayValue(0.003, "比例") == "0.3%"
    assert toPercent(0.003, "比例") == pytest.approx(0.3)


def test_ratio_03_displays_as_30_percent() -> None:
    """比例 0.3 ⇒ 展示 30%。"""

    assert displayValue(0.3, "比例") == "30%"
    assert toPercent(0.3, "比例") == pytest.approx(30.0)


def test_percent_value_is_not_multiplied_by_100_again() -> None:
    """已带百分号的值不得再乘 100。"""

    assert toPercent(30, "%") == pytest.approx(30.0)
    assert toRatio(30, "%") == pytest.approx(0.3)
    assert displayValue(30, "%") == "30%"


def test_to_ratio_of_ratio_unit_is_identity() -> None:
    assert toRatio(0.3, "比例") == pytest.approx(0.3)


# ── 3. 同值异义：存储单位必须由期望行显式声明 ─────────────────────────


def test_same_number_reads_differently_by_storage_unit() -> None:
    """同一个 0.3，按「比例」读是 30%，按「百分数」读是 0.3%。"""

    assert toRatio(0.3, "比例") == pytest.approx(0.3)
    assert toRatio(0.3, "%") == pytest.approx(0.003)


def test_storage_unit_scoped_by_case_makes_same_number_comparable() -> None:
    """期望行声明 ``storage_unit='%'`` ⇒ 期望值 0.3 按百分数读（0.003）。

    ⇒ 这就是 FUSION-013 的正确口径（合同原件写 0.3%）；而 FUSION-014 的
    期望行不声明 ⇒ 0.3 按比例读（30%）⇒ **同值异义按题号区分**。
    """

    asRatio = normalizedPair(0.3, "比例", 0.3, "%")
    assert asRatio.comparable is True
    assert asRatio.wantRatio == pytest.approx(0.3)
    assert asRatio.gotRatio == pytest.approx(0.003)

    asPercent = normalizedPair(0.3, "比例", 0.3, "%", wantStorageUnit="%")
    assert asPercent.comparable is True
    assert asPercent.wantRatio == pytest.approx(0.003)
    assert asPercent.gotRatio == pytest.approx(0.003)


# ── 4. 评分器：量纲归一化后的判定 ─────────────────────────────────────


def _case(**row) -> dict:
    base = {"metric": "prepayment_rate", "value": 0.3, "unit": "比例", "granularity": "合同条款"}
    base.update(row)
    return {"case_id": "FUSION-X", "expected_rows": [base]}


def _result(**value) -> ModeResult:
    base = {"metric": "prepayment_rate", "value": 30, "unit": "%", "granularity": "合同条款"}
    base.update(value)
    return ModeResult(
        caseId="FUSION-X",
        mode="10",
        attempt=1,
        decision="answer",
        values=(base,),
        citations=("DOC-EVAL-001#p1",),
    )


def test_scorer_accepts_percent_expression_equal_to_ratio_expectation() -> None:
    """30% ≡ 0.3 比例 ⇒ 判**一致**（旧实现判 VALUE_MISMATCH ⇒ 量纲误判）。"""

    matched, detail = _valuesMatch(_case(), _result())
    assert matched is True, detail


def test_scorer_flags_hundred_fold_dimension_mismatch() -> None:
    """0.3%（实测）≠ 0.3 比例（期望）⇒ 判不符，且详情点明**量纲**。"""

    matched, detail = _valuesMatch(_case(), _result(value=0.3, unit="%（每逾期一日"))
    assert matched is False
    assert "0.003" in detail, detail


def test_scorer_honours_storage_unit_declaration() -> None:
    """期望行声明 ``storage_unit='%'`` ⇒ 期望值按 0.3% 读 ⇒ 与实测一致。"""

    matched, detail = _valuesMatch(
        _case(storage_unit="%"), _result(value=0.3, unit="%")
    )
    assert matched is True, detail


def test_scorer_still_rejects_different_dimensions() -> None:
    """``行`` 与 ``件`` 不是同一维度 ⇒ 仍判不符（归一化不得放宽容差）。"""

    case = _case(metric="overdue_rows", value=2, unit="行")
    result = _result(metric="overdue_rows", value=2, unit="件")
    matched, _ = _valuesMatch(case, result)
    assert matched is False


def test_scorer_keeps_numeric_tolerance_semantics() -> None:
    """容差仍在**期望口径**下生效（归一化不放大容差）。"""

    case = _case(value=0.3, tolerance=0.0)
    matched, _ = _valuesMatch(case, _result(value=30.0001, unit="%"))
    assert matched is False

    tolerant = _case(value=0.3, tolerance=0.01)
    matched, detail = _valuesMatch(tolerant, _result(value=30.5, unit="%"))
    assert matched is True, detail


def test_scorer_still_enforces_breakdown() -> None:
    """拆分维度（breakdown）仍由评分器强制（回归护栏）。"""

    case = _case(breakdown={"per_day": 0.003})
    matched, detail = _valuesMatch(case, _result())
    assert matched is False
    assert "breakdown" in detail


# ── 5. 四模式结果行：判定失败不得写成 PASS（假绿护栏） ────────────────


def _run_record(case_id: str, mode: str, status: str) -> dict:
    return {
        "sample_id": case_id,
        "case_id": case_id,
        "mode": mode,
        "status": status,
        "values": [{"metric": "prepayment_rate", "value": 30, "unit": "%"}],
        "citations": ["DOC-EVAL-001#p1"],
    }


def test_mode_result_row_does_not_report_pass_when_judge_fails() -> None:
    """执行成功（PASS）但评分器判 fail ⇒ 行状态必须是 FAIL，**不得假绿**。"""

    case = {
        "case_id": "FUSION-014",
        "expected_rows": [
            {"metric": "prepayment_rate", "value": 0.3, "unit": "比例", "granularity": "合同条款"}
        ],
    }
    rows = modeResultRows(
        [_run_record("FUSION-014", "10", "PASS")],
        [case],
        scoreOutcomes={
            ("FUSION-014", "10"): {
                "verdict": "fail",
                "issues": [{"code": "VALUE_MISMATCH"}],
            }
        },
    )
    payload = rows[0].toDict()
    assert payload["status"] == "FAIL", payload
    assert payload["root_cause"] != "none", payload


def test_mode_result_root_cause_is_value_dimension_for_100x_mismatch() -> None:
    """100 倍量纲差 ⇒ 归因 ``value_dimension``（不得归为 model_quality）。"""

    case = {
        "case_id": "FUSION-013",
        "expected_rows": [
            {
                "metric": "late_delivery_deduction_rate",
                "value": 0.3,
                "unit": "比例",
                "granularity": "合同条款",
            }
        ],
    }
    rows = modeResultRows(
        [
            {
                "sample_id": "FUSION-013",
                "case_id": "FUSION-013",
                "mode": "10",
                "status": "PASS",
                "values": [
                    {"metric": "late_delivery_deduction_rate", "value": 0.3, "unit": "%（每逾期一日"}
                ],
                "citations": ["DOC-EVAL-001#p1"],
            }
        ],
        [case],
        scoreOutcomes={
            ("FUSION-013", "10"): {
                "verdict": "fail",
                "issues": [{"code": "VALUE_MISMATCH"}],
            }
        },
    )
    payload = rows[0].toDict()
    assert payload["status"] == "FAIL", payload
    assert payload["root_cause"] == "value_dimension", payload


# ── 6. 评审补充用例（Q4-A01 评审 HIGH-1/2/3、MEDIUM-1/2）───────────────


def test_rate_value_and_count_value_with_same_number_are_not_equal() -> None:
    """``30 %`` vs ``30 个`` ⇒ **不一致**（率值 vs 计数的同值异义）。"""

    case = _case(value=30, unit="%")
    matched, detail = _valuesMatch(case, _result(value=30, unit="个"))
    assert matched is False, detail
    assert "unit" in detail, detail


def test_unit_note_mismatch_is_not_equal() -> None:
    """``%（按合同总金额计付）`` vs ``%（按合同数量计付）`` ⇒ **不一致**。

    ⚠️ 口径尾巴（分母说明）**必须参与比较** ⇒ 丢弃它会把「同值异义」放行
    （Q4-A01 评审 HIGH-3）。
    """

    case = _case(value=30, unit="%（按合同总金额计付）")
    matched, detail = _valuesMatch(case, _result(value=30, unit="%（按合同数量计付）"))
    assert matched is False, detail
    assert "口径注释" in detail, detail


def test_unit_note_on_one_side_only_is_surfaced_not_dropped() -> None:
    """只有一侧带尾巴 ⇒ 不判失败，但**必须可见**（不得静默丢弃）。"""

    case = _case(value=30, unit="%")
    matched, detail = _valuesMatch(case, _result(value=30, unit="%（按合同总金额计付）"))
    assert matched is True, detail
    assert "口径注释仅一侧存在" in detail, detail


def test_value_match_flag_uses_same_comparison_as_scorer() -> None:
    """结果表 ``value_match`` 与评分器**同口径**（MEDIUM-1）。

    期望 ``2 行`` / 实得 ``2 件`` ⇒ 评分器判不符 ⇒ 结果表**不得**写 ``yes``。
    """

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [
            {"metric": "m", "value": 2, "unit": "行", "granularity": "组织"}
        ],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "status": "PASS",
        "values": [{"metric": "m", "value": 2, "unit": "件"}],
        "citations": ["PROC-D1"],
    }
    rows = modeResultRows([record], [case])
    assert rows[0].toDict()["value_match"] == "no", rows[0].toDict()


def test_value_match_flag_rejects_extra_metric() -> None:
    """多出指标 ⇒ 结果表**不得**写 ``yes``（MEDIUM-1）。"""

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [{"metric": "m", "value": 2, "unit": "行"}],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "status": "PASS",
        "values": [
            {"metric": "m", "value": 2, "unit": "行"},
            {"metric": "z", "value": 9, "unit": "行"},
        ],
        "citations": ["PROC-D1"],
    }
    rows = modeResultRows([record], [case])
    assert rows[0].toDict()["value_match"] == "no", rows[0].toDict()


def test_timeout_execution_is_not_promoted_to_pass() -> None:
    """执行 TIMEOUT + 评分器 pass ⇒ **不得**变 PASS（HIGH-1）。"""

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [{"metric": "m", "value": 2, "unit": "行"}],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "status": "TIMEOUT",
        "values": [{"metric": "m", "value": 2, "unit": "行"}],
        "citations": ["PROC-D1"],
    }
    rows = modeResultRows(
        [record],
        [case],
        scoreOutcomes={("FUSION-X", "10"): {"verdict": "pass", "issues": []}},
    )
    payload = rows[0].toDict()
    assert payload["status"] != "PASS", payload
    assert payload["status"] == "TIMEOUT", payload
    assert payload["root_cause"] == "dependency_unavailable", payload
    assert payload["exec_status"] == "TIMEOUT", payload
    assert payload["a04_status"] == "PASS", payload


def test_missing_verdict_is_not_pass() -> None:
    """评分器 missing ⇒ **不得** PASS（HIGH-2）。"""

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [{"metric": "m", "value": 2, "unit": "行"}],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "status": "PASS",
        "values": [{"metric": "m", "value": 2, "unit": "行"}],
        "citations": ["PROC-D1"],
    }
    rows = modeResultRows(
        [record],
        [case],
        scoreOutcomes={("FUSION-X", "10"): {"verdict": "missing", "issues": []}},
    )
    payload = rows[0].toDict()
    assert payload["status"] != "PASS", payload
    assert payload["status"] == "NOT_EVALUATED", payload
    assert payload["root_cause"] == "not_evaluated", payload
    assert payload["a04_status"] == "NOT_EVALUATED", payload


def test_no_score_report_is_distinguishable_from_missing_verdict() -> None:
    """「无评分报告」与「评分器说 missing」**可区分**。"""

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [{"metric": "m", "value": 2, "unit": "行"}],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "status": "PASS",
        "values": [{"metric": "m", "value": 2, "unit": "行"}],
        "citations": ["PROC-D1"],
    }
    withoutReport = modeResultRows([record], [case])[0].toDict()
    assert withoutReport["a04_status"] == "", withoutReport
    assert withoutReport["status"] == "PASS", withoutReport


def test_retry_evidence_row_is_not_used_as_main_record() -> None:
    """只有重试旁证（attempt >= 2）⇒ **不得**当主记录（HIGH-2）。"""

    case = {
        "case_id": "FUSION-X",
        "expected_rows": [{"metric": "m", "value": 2, "unit": "行"}],
    }
    record = {
        "sample_id": "FUSION-X",
        "case_id": "FUSION-X",
        "mode": "10",
        "attempt": 2,
        "status": "PASS",
        "values": [{"metric": "m", "value": 2, "unit": "行"}],
        "citations": ["PROC-D1"],
    }
    rows = modeResultRows([record], [case])
    payload = next(
        row.toDict() for row in rows if row.toDict()["mode"] == "10"
    )
    assert payload["status"] == "NOT_RUN", payload
    assert payload["root_cause"] == "not_evaluated", payload
    assert payload["retry_attempts"] == "2", payload


def test_factor_attribution_survives_float_rounding() -> None:
    """0.13 比例 vs 0.13 % ⇒ 归因仍是 ``value_dimension``（MEDIUM-2）。"""

    case = {
        "case_id": "FUSION-013",
        "expected_rows": [
            {
                "metric": "late_delivery_deduction_rate",
                "value": 0.13,
                "unit": "比例",
                "granularity": "合同条款",
            }
        ],
    }
    record = {
        "sample_id": "FUSION-013",
        "case_id": "FUSION-013",
        "mode": "10",
        "status": "PASS",
        "values": [
            {"metric": "late_delivery_deduction_rate", "value": 0.13, "unit": "%"}
        ],
        "citations": ["DOC-EVAL-001#p1"],
    }
    rows = modeResultRows(
        [record],
        [case],
        scoreOutcomes={
            ("FUSION-013", "10"): {
                "verdict": "fail",
                "issues": [{"code": "VALUE_MISMATCH"}],
            }
        },
    )
    payload = rows[0].toDict()
    assert payload["root_cause"] == "value_dimension", payload


# ── 7. 反例（类型 / 精度 / 单位写法）────────────────────────────────────


@pytest.mark.parametrize(
    ("want", "got"),
    [
        (None, 0),
        ("0.3", 0.3),
        (True, 1),
        (0.1 + 0.2, 0.3),
    ],
)
def test_type_and_precision_counter_examples_are_not_equal(want, got) -> None:
    """``None`` vs ``0``、``"0.3"`` vs ``0.3``、``True`` vs ``1``、
    ``0.1+0.2`` vs ``0.3``（容差 0）⇒ 一律**判不符**（不宽松转型）。"""

    case = _case(value=want, unit="行")
    matched, _ = _valuesMatch(case, _result(value=got, unit="行"))
    assert matched is False


def test_numeric_prefix_in_unit_does_not_silently_normalise() -> None:
    """单位写成 ``"30 %"``（数字前缀）⇒ 率值换算**不生效** ⇒ fail-closed。"""

    matched, detail = _valuesMatch(
        _case(value=0.3, unit="比例"), _result(value=30, unit="30 %")
    )
    assert matched is False, detail


# ── 8. 32 键读数**快照测试**（钉住「其余键不变」）──────────────────────

_ARTIFACTS = (
    Path(__file__).resolve().parents[4]
    / "Harness"
    / "changes"
    / "2026-12-31-q4-a01-fusion-measure"
    / "artifacts"
)


def _loadJsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.mark.skipif(
    not (_ARTIFACTS / "run-diagnostic8" / "results.jsonl").is_file(),
    reason="诊断运行 artifacts 不在仓内 ⇒ 跳过快照",
)
def test_diagnostic8_32_key_reading_is_stable() -> None:
    """32 键读数快照：30 pass / 2 fail，失败键固定为 ``FUSION-013#10/#11``。

    ⇒ 同时钉住「**其余 30 键结论不变**」（逐键断言，不只断言计数）。
    """

    cases = _loadJsonl(_ARTIFACTS / "diagnostic8-cases.jsonl")
    results = _loadJsonl(_ARTIFACTS / "run-diagnostic8" / "results.jsonl")
    report = scoreRun(cases, results, onlyApproved=False)
    assert report.passed == 30, report.passed
    assert report.failed == 2, report.failed
    assert report.accuracy == pytest.approx(0.9375), report.accuracy
    verdicts = {
        (str(item.caseId), str(item.mode)): str(item.outcome)
        for item in report.outcomes
    }
    failed = sorted(key for key, value in verdicts.items() if value == "fail")
    assert failed == [("FUSION-013", "10"), ("FUSION-013", "11")], failed
    # 修复前（已落盘证据）的 4 个失败键 ⇒ 其中 2 个是量纲误判、2 个是真值冲突。
    archived = json.loads(
        (_ARTIFACTS / "run-diagnostic8" / "score.json").read_text(encoding="utf-8")
    )
    archivedFailed = sorted(
        (str(item.get("case_id")), str(item.get("mode")))
        for item in archived.get("issues") or []
    )
    assert archivedFailed == [
        ("FUSION-013", "10"),
        ("FUSION-013", "11"),
        ("FUSION-014", "10"),
        ("FUSION-014", "11"),
    ], archivedFailed
