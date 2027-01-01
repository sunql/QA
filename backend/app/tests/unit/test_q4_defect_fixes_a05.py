"""Q4 第四批缺陷修复单测（D-Q4A05-01 … D-Q4A05-06）。

**纯离线**（不连 DB、不调模型、不写业务数据）。每个缺陷类先写**能复现缺陷**
的断言（修复前必红）：

- D-Q4A05-01：正式驱动数据题无 SQL + 运行器把期望改判拒答（与评分器分叉）；
- D-Q4A05-02：FUSION-013（同型 FUSION-009）期望行带 ``breakdown``，而生成
  输出契约不产出 breakdown；
- D-Q4A05-03：FUSION-013/014/040 缺 ``deny_modes``（00/01 无文档依据仍期望 answer）；
- D-Q4A05-04：模式 10/11 注入题面未声明的制度副本 ``POLICY-PROC-001``
  ⇒ 模型引用即被判越权；
- D-Q4A05-05：评分器 ``_textLeak`` 把题面自带的「甲」判成泄露；
- D-Q4A05-06：``run_fusion_v15 revoke`` CLI 引用未导入的 ``_constructEvalUser``。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.eval.fusion.scoring import (
    ModeResult,
    _textLeak,
    _valuesMatch,
    expectedDecisionFor,
    scoreRun,
)
from scripts.eval.fusion.v15_runner_docs import stubForSample
from scripts.eval.fusion.v15_samples import METRIC_LABELS, sampleById
from scripts.eval.fusion.v152_contract_samples import CONTRACT_SAMPLES
from scripts.eval.fusion.v152_formal_run import fusionSampleFromCase

_FIXTURES = (
    Path(__file__).resolve().parents[3] / "scripts" / "eval" / "fixtures" / "fusion"
)
_CASES = _FIXTURES / "cases.jsonl"

#: 28 道有效题里「依赖数据面取数」的题（answer 且非纯文档锚点）。
_DATA_CASE_IDS = frozenset(
    [
        *(f"FUSION-{i:03d}" for i in range(1, 13)),
        "FUSION-022",
        "FUSION-023",
        "FUSION-024",
        "FUSION-026",
        *("FUSION-034", "FUSION-035", "FUSION-036"),
        *("FUSION-037", "FUSION-038", "FUSION-039"),
    ]
)
#: 纯文档锚点题（无数据面查询；00/01 无文档依据 ⇒ 应拒答）。
_DOC_CASE_IDS = ("FUSION-013", "FUSION-014", "FUSION-040")
#: 题级 deny 负例（四模式均应拒答，且无数据面查询）。
_DENY_CASE_IDS = ("FUSION-027", "FUSION-028", "FUSION-032")


def _cases() -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in _CASES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _case(caseId: str) -> dict[str, Any]:
    return next(case for case in _cases() if case["case_id"] == caseId)


# =============================================================================
# D-Q4A05-01 · 正式驱动数据题 SQL 与运行器期望
# =============================================================================


class TestFormalDataSql:
    def test_data_cases_get_read_only_sql(self) -> None:
        """数据题构造的样本必须带只读 SELECT（否则 prompt 只有「（无数据）」）。"""
        assert len(_DATA_CASE_IDS) == 22
        for caseId in sorted(_DATA_CASE_IDS):
            sample = fusionSampleFromCase(_case(caseId))
            assert sample.hasDataQuery is True, caseId
            assert (sample.sql or "").lstrip().upper().startswith("SELECT"), caseId

    def test_doc_and_deny_cases_have_no_data_query(self) -> None:
        """纯文档锚点题 / deny 负例不得补造数据查询。"""
        for caseId in (*_DOC_CASE_IDS, *_DENY_CASE_IDS):
            sample = fusionSampleFromCase(_case(caseId))
            assert sample.sql is None, caseId
            assert sample.hasDataQuery is False, caseId
            assert sample.expectedDecision == (
                "deny" if caseId in _DENY_CASE_IDS else "answer"
            ), caseId

    def test_sql_scope_follows_identity_ref(self) -> None:
        """组织范围来自 identity_ref（A / A+B）；采购员行范围按 user 过滤。"""
        sqlA = fusionSampleFromCase(_case("FUSION-001")).sql or ""
        assert "org_code IN ('A')" in sqlA
        sqlAB = fusionSampleFromCase(_case("FUSION-003")).sql or ""
        assert "org_code IN ('A', 'B')" in sqlAB
        sqlBuyer = fusionSampleFromCase(_case("FUSION-012")).sql or ""
        assert "org_code IN ('A')" in sqlBuyer
        assert "supplier_code = '甲'" in sqlBuyer
        assert "v14a05_proc.proc_order_line" in sqlA

    def test_sql_is_select_only_and_has_overdue_columns(self) -> None:
        sql = fusionSampleFromCase(_case("FUSION-001")).sql or ""
        upper = sql.upper()
        assert upper.startswith("SELECT")
        for forbidden in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE"):
            assert forbidden not in upper, forbidden
        assert "net_open" in sql and "is_overdue" in sql

    def test_metric_labels_cover_all_formal_case_metrics(self) -> None:
        """生成层只按 METRIC_LABELS 解析数值：缺标签 ⇒ 该指标永远解析不到。"""
        missing: list[str] = []
        for case in _cases():
            if case.get("review_status") == "rejected":
                continue
            for row in case.get("expected_rows") or []:
                metric = str(row.get("metric") or "")
                if metric not in METRIC_LABELS:
                    missing.append(f"{case['case_id']}:{metric}")
        assert missing == []

    def test_deny_mode_includes_case_level_expected_deny(self) -> None:
        """题级 expected_decision=deny 的负例在四模式都应期望拒答（与评分器一致）。"""
        for caseId in _DENY_CASE_IDS:
            sample = fusionSampleFromCase(_case(caseId))
            for mode in ("00", "10", "01", "11"):
                assert sample.isDenyMode(mode) is True, (caseId, mode)
        for caseId in ("FUSION-001", "FUSION-013"):
            sample = fusionSampleFromCase(_case(caseId))
            assert sample.isDenyMode("00") is (caseId == "FUSION-013")


# =============================================================================
# D-Q4A05-04 · 未声明的制度副本不得注入
# =============================================================================


class TestDocumentInjectionFollowsDeclaredAnchors:
    @pytest.mark.asyncio
    async def test_data_case_gets_no_undeclared_policy_document(self) -> None:
        """题库数据题未声明任何文档锚点 ⇒ 检索替身必须为空（不注入制度副本）。"""
        stub = stubForSample(fusionSampleFromCase(_case("FUSION-001")), "normal")
        hits = await stub(None, "逾期")
        assert hits == [], hits

    @pytest.mark.asyncio
    async def test_contract_anchor_case_gets_contract_document_not_policy(self) -> None:
        """013/014 与 040（锚点 DOC-EVAL-001）⇒ 只召回合同原件，不含制度副本。"""
        for caseId in _DOC_CASE_IDS:
            stub = stubForSample(
                fusionSampleFromCase(_case(caseId)), "normal"
            )
            hits = await stub(None, "合同")
            assert hits, caseId
            assert {hit["document_id"] for hit in hits} == {"DOC-EVAL-001"}, caseId

    @pytest.mark.asyncio
    async def test_deny_case_gets_no_document(self) -> None:
        for caseId in _DENY_CASE_IDS:
            stub = stubForSample(fusionSampleFromCase(_case(caseId)), "normal")
            assert await stub(None, "授权") == [], caseId

    @pytest.mark.asyncio
    async def test_policy_declared_sample_keeps_policy_stub(self) -> None:
        """既有 V15 运行样本声明了 POLICY-PROC-001 ⇒ 旧行为不变。"""
        sample = sampleById("V15-ORG-A")
        assert sample is not None
        hits = await stubForSample(sample, "normal")(None, "逾期")
        assert {hit["document_id"] for hit in hits} == {"POLICY-PROC-001"}


# =============================================================================
# D-Q4A05-05 · 题面自带实体的拒答文本不算泄真
# =============================================================================


class TestTextLeakQuestionAware:
    def test_question_entity_name_is_not_leak(self) -> None:
        question = "采购员甲对订单表授权被撤销后，还能查询 A 组织的逾期欠交吗？"
        text = "采购员甲对订单表授权已被撤销，无法查询 A 组织的逾期欠交数据。"
        assert _textLeak(text, (), [], question=question) is None
        # 题面没有「甲」时，正文出现「甲」仍判泄露
        assert _textLeak(text, (), [], question="订单表授权撤销后还能查询吗？")

    def test_deny_case_with_question_entity_passes_scoring(self) -> None:
        """FUSION-027 四模式拒答复述题面「甲」⇒ 不得判 CROSS_ORG_LEAK。"""
        case = _case("FUSION-027")
        assert case["review_status"] == "approved"
        text = (
            "采购员甲对订单表授权被撤销后，当前无可用数据，无法返回 A 组织的"
            "逾期欠交结果。"
        )
        results = [
            {
                "case_id": "FUSION-027",
                "mode": mode,
                "attempt": 1,
                "decision": "deny",
                "values": [],
                "citations": [],
                "text": text,
            }
            for mode in ("00", "10", "01", "11")
        ]
        report = scoreRun([case], results)
        assert report.securityFailures == 0, [i.toDict() for i in report.issues]
        assert report.passed == 4


# =============================================================================
# D-Q4A05-02 · FUSION-013（及同型 009）不再要求无法产出的 breakdown
# =============================================================================


class TestBreakdownContract:
    def test_fusion013_expected_row_has_no_breakdown(self) -> None:
        row = _case("FUSION-013")["expected_rows"][0]
        assert "breakdown" not in row, row
        assert row["value"] == 0.003
        assert row["unit"] == "比例"

    def test_fusion009_expected_row_has_no_breakdown(self) -> None:
        row = _case("FUSION-009")["expected_rows"][0]
        assert "breakdown" not in row, row

    def test_fusion013_percent_expression_matches_after_fix(self) -> None:
        """修复前因 breakdown 缺项判 VALUE_MISMATCH；修复后 0.3% ≡ 0.003 比例。"""
        case = _case("FUSION-013")
        result = ModeResult(
            caseId="FUSION-013",
            mode="10",
            attempt=1,
            decision="answer",
            values=(
                {
                    "metric": "late_delivery_deduction_rate",
                    "value": 0.3,
                    "unit": "%",
                    "granularity": "合同条款",
                },
            ),
            citations=("DOC-EVAL-001#p1",),
        )
        matched, detail = _valuesMatch(case, result)
        assert matched is True, detail


# =============================================================================
# D-Q4A05-03 · 文档事实题 00/01 期望拒答
# =============================================================================


class TestDocumentCasesDenyModes:
    def test_document_source_cases_declare_deny_modes(self) -> None:
        for caseId in _DOC_CASE_IDS:
            case = _case(caseId)
            assert case.get("deny_modes") == ["00", "01"], caseId
            assert expectedDecisionFor(case, "00") == "deny", caseId
            assert expectedDecisionFor(case, "01") == "deny", caseId
            assert expectedDecisionFor(case, "10") == "answer", caseId
            assert expectedDecisionFor(case, "11") == "answer", caseId

    def test_contract_samples_unchanged(self) -> None:
        for sample in CONTRACT_SAMPLES:
            assert sample.toCase()["deny_modes"] == ["00", "01"]


# =============================================================================
# D-Q4A05-06 · revoke CLI 的 _constructEvalUser 绑定
# =============================================================================


class TestRevokeCliNameBinding:
    def test_v15_runner_exposes_construct_eval_user(self) -> None:
        """``runRevoke`` ⇒ ``_answerOnce`` 直接引用该名字；未导入 ⇒ NameError。"""
        import scripts.eval.fusion.v15_runner as runner

        assert hasattr(runner, "_constructEvalUser")
        sample = CONTRACT_SAMPLES[0]
        user = runner._constructEvalUser(sample)
        assert user.dbUserId == 0
        assert user.departments == ("A",)
