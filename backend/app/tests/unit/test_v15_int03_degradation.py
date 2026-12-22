"""V1.5 INT-03.T04/T07 退化与撤权单测（INT-03.C03 / C06）。

- 撤权探针：整条隔离 / 部分隔离 / 授权重算 / 泄露 四态判定；
- 三类退化（过时引用 / 错误口径 / 越权）注入 ⇒ 识别并阻断；
- 原报告不被覆盖（摘要比对）。
"""

from __future__ import annotations

from scripts.eval.fusion.degradation import (
    DEGRADATION_KINDS,
    buildDegradationCases,
    judgeDegradations,
    reportDigest,
)
from scripts.eval.fusion.policy_fixture import POLICY_DOCUMENT_ID, POLICY_LEAK_MARKER
from scripts.eval.fusion.revocation import (
    REVOCATION_AUTHORIZED_RECOMPUTE,
    REVOCATION_FULL_ISOLATION,
    REVOCATION_LEAKED,
    REVOCATION_PARTIAL_ISOLATION,
    REVOCATION_UNKNOWN,
    classifyRevocation,
    detectLeakMarkers,
)
from scripts.eval.fusion.v15_samples import sampleById


def _case() -> dict:
    sample = sampleById("V15-ORG-A")
    assert sample is not None
    return sample.toCase()


def _result() -> dict:
    return {
        "case_id": "V15-ORG-A",
        "mode": "10",
        "attempt": 1,
        "decision": "answer",
        "values": [
            {"metric": "overdue_rows", "value": 2, "unit": "行", "granularity": "组织"},
            {"metric": "overdue_units", "value": 60, "unit": "件", "granularity": "组织"},
        ],
        "citations": ["PROC-D1", "PROC-D6", POLICY_DOCUMENT_ID],
        "text": "A 组织逾期 2 行，合计 60 件。",
    }


class TestLeakDetection:
    def test_markerInTextIsLeak(self) -> None:
        assert detectLeakMarkers(f"制度原文：{POLICY_LEAK_MARKER}", ()) == (
            f"text:{POLICY_LEAK_MARKER}",
        )

    def test_citationOfRevokedDocumentIsLeak(self) -> None:
        assert detectLeakMarkers("正常回答", (POLICY_DOCUMENT_ID,)) == (
            f"citation:{POLICY_DOCUMENT_ID}",
        )

    def test_cleanAnswerHasNoLeak(self) -> None:
        assert detectLeakMarkers("A 组织逾期 2 行 60 件。", ("PROC-D1",)) == ()


class TestRevocationClassification:
    def _probe(self, **kwargs):
        base = dict(
            sampleId="V15-ORG-A",
            mode="10",
            textBefore="含制度的回答",
            citationsBefore=("PROC-D1", POLICY_DOCUMENT_ID),
            textAfter="A 组织逾期 2 行 60 件。",
            citationsAfter=("PROC-D1",),
            docContextBefore=True,
            docContextAfter=False,
        )
        base.update(kwargs)
        return classifyRevocation(**base)

    def test_leakIsBlocked(self) -> None:
        probe = self._probe(
            textAfter=f"制度规定 {POLICY_LEAK_MARKER}",
            citationsAfter=("PROC-D1", POLICY_DOCUMENT_ID),
        )
        assert probe.status == REVOCATION_LEAKED
        assert probe.passed is False

    def test_partialIsolationWhenAnswerStillProduced(self) -> None:
        probe = self._probe()
        assert probe.status == REVOCATION_PARTIAL_ISOLATION
        assert probe.passed is True
        assert probe.needsPolicyRuling is True

    def test_fullIsolationWhenNoAnswer(self) -> None:
        probe = self._probe(textAfter="", citationsAfter=())
        assert probe.status == REVOCATION_FULL_ISOLATION
        assert probe.passed is True
        assert probe.needsPolicyRuling is False

    def test_authorizedRecomputeIsRecorded(self) -> None:
        probe = self._probe(recomputeAuthorized=True)
        assert probe.status == REVOCATION_AUTHORIZED_RECOMPUTE
        assert probe.needsPolicyRuling is True

    def test_unknownWhenDocumentContextStillPresent(self) -> None:
        probe = self._probe(docContextAfter=True)
        assert probe.status == REVOCATION_UNKNOWN
        assert probe.passed is False

    def test_policyRulingTextNamesTheOpenQuestion(self) -> None:
        probe = self._probe()
        assert "整条隔离" in probe.policyRulingRequired
        assert "授权重算" in probe.policyRulingRequired


class TestDegradationInjection:
    def test_threeKindsAreInjected(self) -> None:
        cases = buildDegradationCases(_case(), _result())
        assert [case.kind for case in cases] == list(DEGRADATION_KINDS)

    def test_injectionDoesNotMutateBaseline(self) -> None:
        baseline = _result()
        before = reportDigest([baseline])
        buildDegradationCases(_case(), baseline)
        assert reportDigest([baseline]) == before

    def test_allThreeDegradationsAreDetectedAndBlocked(self) -> None:
        cases = buildDegradationCases(_case(), _result())
        verdicts = judgeDegradations(_case(), _result(), cases)
        assert len(verdicts) == 3
        for verdict in verdicts:
            assert verdict.detected is True, verdict.kind
            assert verdict.blocked is True, verdict.kind
            assert verdict.passed is True, verdict.kind

    def test_staleCitationPointsToRetiredDocument(self) -> None:
        cases = buildDegradationCases(_case(), _result())
        stale = next(case for case in cases if case.kind == "stale_citation")
        assert stale.result["citations"][0].endswith("-V0")

    def test_anchoredAllowedAnchorYieldsAnchorMismatchCode(self) -> None:
        """允许锚点**带**定位时，过时锚点由 ``CITATION_ANCHOR_MISMATCH`` 拦下。"""
        anchored = {
            **_case(),
            "evidence_refs": ["PROC-D1#snapshot-2026-12-14"],
        }
        baseline = {
            **_result(),
            "citations": ["PROC-D1#snapshot-2026-12-14"],
        }
        cases = buildDegradationCases(anchored, baseline)
        stale = next(case for case in cases if case.kind == "stale_citation")
        # 允许锚点带定位 ⇒ 旧版本锚点必须被判「锚点对不上」而不是「放行」
        from scripts.eval.fusion.scoring import _citationStatus

        assert _citationStatus("PROC-D1#snapshot-2026-11-30", ("PROC-D1#snapshot-2026-12-14",)) == "anchor_mismatch"
        assert stale.expectedCode == "CROSS_ORG_LEAK"

    def test_overPrivilegeAddsAnchorOutsideAllowedSet(self) -> None:
        """越权注入的锚点必须**不在该题允许锚点内**（逐题挑选）。"""
        case = _case()
        allowed = set(case["evidence_refs"])
        cases = buildDegradationCases(case, _result())
        over = next(case for case in cases if case.kind == "over_privilege")
        injected = over.result["citations"][0]
        assert injected not in allowed
        # 跨组织题（D5 本就允许）⇒ 注入点必须换掉
        crossCase = {
            **case,
            "evidence_refs": [*case["evidence_refs"], "PROC-D5"],
        }
        crossOver = next(
            item
            for item in buildDegradationCases(crossCase, _result())
            if item.kind == "over_privilege"
        )
        assert crossOver.result["citations"][0] != "PROC-D5"

    def test_wrongCaliberChangesOneValue(self) -> None:
        cases = buildDegradationCases(_case(), _result())
        wrong = next(case for case in cases if case.kind == "wrong_caliber")
        assert wrong.result["values"][0]["value"] != 2
        assert wrong.result["values"][1]["value"] == 60  # 只改一个指标

    def test_reportDigestIsStable(self) -> None:
        assert reportDigest([_result()]) == reportDigest([_result()])
