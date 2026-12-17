"""D04 · P1-07 用量对账（V1.3）—— 纯函数层。

TDD RED。任务书 D04.04：「按 executionId 对照实际请求及 TokenUsageService，
Wiki 和向量既有账本防重复。」

本套用例钉住对账的**判据**（不碰数据库）：

- 账本 token 合计 vs 调用方报告值 ⇒ 差 0 才叫「不重复计费」；
- 失败 / 降级留痕行**不算**成功调用的重复（它们本来就是另一次尝试）；
- 「未归属执行」（execution_id 为 NULL）是**合法**状态，不算错；
- 读侧不给过滤条件时**不**全表扫（计量表很大）。

⚠️ 这些是**替身**（SimpleNamespace 形状），只验纯函数；真实链路的联验在
``app/tests/integration/test_v13_d04_usage_reconcile.py``。
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from types import SimpleNamespace

from app.services.usage_reconciliation_service import (
    COST_TOLERANCE,
    diffAgainstReported,
    loadUsageRows,
    reconcileUsageRows,
)


def _row(
    *,
    purpose: str = "answer",
    prompt: int = 10,
    completion: int = 5,
    cost: str = "0.001",
    model: str = "gpt-4o",
    executionId: uuid.UUID | None = None,
    rowId: int = 1,
):
    return SimpleNamespace(
        id=rowId,
        purpose=purpose,
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost=Decimal(cost),
        model_name=model,
        execution_id=executionId,
    )


class TestReconcileUsageRows:
    def test_totals_are_summed(self) -> None:
        rows = [_row(prompt=10, completion=5), _row(prompt=20, completion=5)]

        result = reconcileUsageRows(rows)

        assert result.rowCount == 2
        assert result.totalTokens == 40
        assert result.totalCost == Decimal("0.002")
        assert result.purposes == ("answer",)
        assert result.models == ("gpt-4o",)

    def test_audit_rows_are_separated_from_success_rows(self) -> None:
        """失败 / 降级留痕行是**另一次尝试**，不是成功调用的重复。"""
        rows = [
            _row(purpose="answer"),
            _row(purpose="failed_answer", rowId=2),
            _row(purpose="fallback_answer", rowId=3),
        ]

        result = reconcileUsageRows(rows)

        assert result.auditRowCount == 2
        assert result.successRowCount == 1

    def test_rows_without_execution_id_are_legitimate(self) -> None:
        """未归属执行（NULL）合法 ⇒ executionId 为 None，不报错。"""
        result = reconcileUsageRows([_row(executionId=None)])

        assert result.executionId is None
        assert result.rowCount == 1

    def test_single_execution_id_is_reported(self) -> None:
        executionId = uuid.uuid4()
        rows = [_row(executionId=executionId), _row(executionId=executionId, rowId=2)]

        result = reconcileUsageRows(rows)

        assert result.executionId == str(executionId)

    def test_mixed_execution_ids_are_not_collapsed(self) -> None:
        """两把号的行混在一起 ⇒ 不谎报成一把号。"""
        rows = [_row(executionId=uuid.uuid4()), _row(executionId=uuid.uuid4(), rowId=2)]

        result = reconcileUsageRows(rows)

        assert result.executionId is None


class TestDiffAgainstReported:
    def test_consistent_when_tokens_and_cost_match(self) -> None:
        rows = [_row(prompt=10, completion=5)]

        diff = diffAgainstReported(
            rows, reportedTokens=15, reportedCost=Decimal("0.001")
        )

        assert diff.tokenDelta == 0
        assert diff.isConsistent is True

    def test_double_counting_is_detected(self) -> None:
        """同一批 token 被记两次 ⇒ tokenDelta > 0（不得判为一致）。"""
        rows = [_row(prompt=10, completion=5), _row(prompt=10, completion=5, rowId=2)]

        diff = diffAgainstReported(
            rows, reportedTokens=15, reportedCost=Decimal("0.001")
        )

        assert diff.tokenDelta == 15
        assert diff.isConsistent is False

    def test_missing_row_is_detected(self) -> None:
        """漏记 ⇒ tokenDelta < 0（不得判为一致）。"""
        rows = [_row(prompt=10, completion=5)]

        diff = diffAgainstReported(
            rows, reportedTokens=30, reportedCost=Decimal("0.001")
        )

        assert diff.tokenDelta == -15
        assert diff.isConsistent is False

    def test_cost_rounding_within_tolerance_is_consistent(self) -> None:
        """``Numeric(10, 6)`` 的舍入误差在容差内 ⇒ 仍算一致。"""
        rows = [_row(prompt=10, completion=5, cost="0.001000004")]

        diff = diffAgainstReported(
            rows, reportedTokens=15, reportedCost=Decimal("0.001")
        )

        assert abs(diff.costDelta) <= COST_TOLERANCE
        assert diff.isConsistent is True


class TestLoadUsageRowsGuard:
    async def test_no_filter_returns_empty_instead_of_full_scan(self) -> None:
        """不给过滤条件 ⇒ 返回空（**不**全表扫计量表）。"""
        result = await loadUsageRows(None)  # type: ignore[arg-type]

        assert result == []
