"""V1.5 INT-03.T06 去重 / 重试 / 超时单测（INT-03.C05）。

覆盖：无重复计分、无假成功、缺结果不能签 G2。
"""

from __future__ import annotations

import pytest

from scripts.eval.fusion.dedupe import (
    MAIN_ATTEMPT,
    STATUS_BLOCKED,
    STATUS_FAIL,
    STATUS_PASS,
    STATUS_TIMEOUT,
    AttemptLedger,
    AttemptRecord,
    dedupeKey,
    isSuccessStatus,
)


def _record(
    *,
    attempt: int = MAIN_ATTEMPT,
    status: str = STATUS_PASS,
    sampleId: str = "V15-ORG-A",
    mode: str = "10",
    candidateVersion: str = "main-00fd8735",
) -> AttemptRecord:
    return AttemptRecord(
        sampleId=sampleId,
        mode=mode,
        candidateVersion=candidateVersion,
        attempt=attempt,
        status=status,
    )


class TestDedupeKey:
    def test_keyIncludesSampleModeAndCandidateVersion(self) -> None:
        key = dedupeKey("V15-ORG-A", "10", "main-00fd8735")
        assert key == "V15-ORG-A#10@main-00fd8735"

    def test_differentCandidateVersionYieldsDifferentKey(self) -> None:
        assert dedupeKey("A", "10", "v1") != dedupeKey("A", "10", "v2")


class TestAttemptLedger:
    def test_singleMainRecordIsAccepted(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record())
        assert len(ledger.mainRecords()) == 1
        assert ledger.hasMain("V15-ORG-A", "10", "main-00fd8735")

    def test_duplicateAttemptIsRejected(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record())
        with pytest.raises(ValueError):
            ledger.register(_record())

    def test_retryIsStoredSeparately(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record(attempt=1, status=STATUS_FAIL))
        ledger.register(_record(attempt=2, status=STATUS_PASS))
        assert len(ledger.mainRecords()) == 1
        assert len(ledger.retries()) == 1
        # 重试不覆盖失败：主记录仍是失败
        assert ledger.mainRecords()[0].status == STATUS_FAIL
        # 重试**不**计成功
        assert ledger.successCount() == 0

    def test_differentCandidateVersionIsADifferentKey(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record(candidateVersion="v1"))
        ledger.register(_record(candidateVersion="v2"))
        assert len(ledger.mainRecords()) == 2
        assert ledger.duplicateMainKeys() == []

    def test_timeoutIsNotSuccess(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record(status=STATUS_TIMEOUT))
        assert ledger.successCount() == 0
        assert ledger.counts() == {STATUS_TIMEOUT: 1}

    def test_blockedIsNotSuccess(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record(status=STATUS_BLOCKED))
        assert ledger.successCount() == 0

    def test_missingCountReflectsAbsentResults(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record(sampleId="V15-ORG-A", mode="10"))
        expected = [
            dedupeKey("V15-ORG-A", "10", "main-00fd8735"),
            dedupeKey("V15-ORG-A", "11", "main-00fd8735"),
            dedupeKey("V15-CROSS-ORG", "10", "main-00fd8735"),
        ]
        assert ledger.missingCount(expected) == 2

    def test_duplicateMainKeysAreReported(self) -> None:
        ledger = AttemptLedger()
        ledger.register(_record())
        ledger._records.append(_record())  # 绕过 register 制造结构冲突
        assert ledger.duplicateMainKeys() == ["V15-ORG-A#10@main-00fd8735"]


class TestSuccessStatus:
    def test_onlyPassCountsAsSuccess(self) -> None:
        assert isSuccessStatus(STATUS_PASS) is True
        for status in (STATUS_FAIL, STATUS_BLOCKED, STATUS_TIMEOUT, "NA"):
            assert isSuccessStatus(status) is False
