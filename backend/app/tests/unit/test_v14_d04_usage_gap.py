"""V1.4 D04.05 / D04-C04：未计量与无费用分开 + 供应商汇总对账（纯函数）。

不触 DB/网络：只用带属性的替身对象验证分类与「unknown 不写 0」。
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from app.services.usage_reconciliation_service import (
    GAP_COST_UNKNOWN,
    GAP_MATCH,
    GAP_NO_COST_ZERO_PRICE,
    GAP_TOKEN_MISMATCH,
    GAP_UNMETERED,
    PROVIDER_MATCH,
    PROVIDER_MISMATCH,
    PROVIDER_UNKNOWN,
    classifyUsageGap,
    reconcileProviderSummary,
)


def _row(*, prompt=10, completion=5, cost="0.0001", source="measured", purpose="answer"):
    return SimpleNamespace(
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost=Decimal(cost),
        cost_source=source,
        purpose=purpose,
        model_name="ext-model",
        execution_id=None,
    )


class TestUsageGapClassification:
    def test_expected_calls_without_rows_is_unmetered_not_zero_cost(self) -> None:
        result = classifyUsageGap([], expectedCallCount=4)
        assert result.category == GAP_UNMETERED
        assert result.rowCount == 0
        assert "未落账" in result.reason
        assert result.owner
        assert result.recheckCommand

    def test_zero_cost_unknown_source_is_cost_unknown_not_free(self) -> None:
        result = classifyUsageGap(
            [_row(prompt=42, completion=0, cost="0", source="unknown", purpose="document_vectorize")],
            expectedCallCount=1,
        )
        assert result.category == GAP_COST_UNKNOWN
        assert "不是免费" in result.reason

    def test_zero_cost_measured_is_genuine_no_cost(self) -> None:
        result = classifyUsageGap(
            [_row(cost="0", source="measured")], expectedCallCount=1
        )
        assert result.category == GAP_NO_COST_ZERO_PRICE

    def test_matching_tokens_and_cost(self) -> None:
        result = classifyUsageGap([_row()], reportedTokens=15)
        assert result.category == GAP_MATCH
        assert result.totalTokens == 15
        assert result.totalCost == Decimal("0.0001")

    def test_token_mismatch_is_flagged(self) -> None:
        result = classifyUsageGap([_row()], reportedTokens=14)
        assert result.category == GAP_TOKEN_MISMATCH


class TestProviderReconciliation:
    def test_missing_provider_summary_is_unknown_not_zero(self) -> None:
        result = reconcileProviderSummary([_row()], providerSummary=None, provider="deepseek")
        assert result.status == PROVIDER_UNKNOWN
        assert result.providerTokens is None
        assert result.providerCost is None
        assert result.platformTokens == 15
        assert result.platformCost == Decimal("0.0001")
        assert "unknown" in result.reason.lower() or "未获得" in result.reason

    def test_missing_field_is_unknown_not_zero(self) -> None:
        result = reconcileProviderSummary(
            [_row()], providerSummary={"totalTokens": None, "totalCost": "0.0001"}
        )
        assert result.status == PROVIDER_UNKNOWN
        assert result.providerTokens is None
        assert result.providerCost == Decimal("0.0001")

    def test_match_and_mismatch(self) -> None:
        row = _row()
        matched = reconcileProviderSummary(
            [row], providerSummary={"totalTokens": 15, "totalCost": "0.0001"}
        )
        assert matched.status == PROVIDER_MATCH
        assert matched.tokenDelta == 0

        mismatch = reconcileProviderSummary(
            [row], providerSummary={"totalTokens": 14, "totalCost": "0.0001"}
        )
        assert mismatch.status == PROVIDER_MISMATCH
        assert mismatch.tokenDelta == 1
