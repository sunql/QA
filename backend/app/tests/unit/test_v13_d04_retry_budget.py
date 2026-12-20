"""D04 · P1-07 重试总预算（V1.3）。

TDD RED。任务书 D04.03：「统一 SDK 与应用重试总预算，避免叠乘。」

修复前的形态（取证结论）：

    OpenAI SDK 内部重试层 max_retries=2  →  每次 create() 最多 3 次真实 HTTP
    × 应用层 tenacity RETRY_MAX_ATTEMPTS=2 →  一次逻辑调用最多 6 次真实请求

⇒ 真实调用次数与成本都不可预测（429 风暴下成倍放大）。

本套用例把「**总尝试次数有单一上限**」钉死：

- SDK 内部层**必须关闭**（``max_retries == 0``）；
- 客户端层承担唯一的同模型瞬态重试，预算 = ``TOTAL_ATTEMPT_BUDGET``；
- 应用层重试窗口内**抑制**客户端层重试 ⇒ 两层合计仍是同一个上限（不叠乘）；
- 永久错误（4xx）一次都不重试。
"""

from __future__ import annotations

import pytest

from app.infrastructure.llm.transient_retry import (
    SDK_INTERNAL_MAX_RETRIES,
    TOTAL_ATTEMPT_BUDGET,
    callWithBoundedRetry,
    isTransientError,
    suppressClientRetry,
)


def _timeoutSeconds(timeout: object) -> float:
    """httpx.Timeout 或裸 float ⇒ 秒数（取 read 优先）。"""
    read = getattr(timeout, "read", None)
    if read is not None:
        return float(read)
    return float(timeout)  # type: ignore[arg-type]


class _StatusError(Exception):
    """带 HTTP 状态码的异常（模拟 openai.APIStatusError）。"""

    def __init__(self, status: int) -> None:
        super().__init__(f"http {status}")
        self.status_code = status


# ---------------------------------------------------------------------------
# 总预算 SSOT
# ---------------------------------------------------------------------------


class TestTotalAttemptBudget:
    def test_total_budget_is_two(self) -> None:
        """总尝试上限 = 2（一次逻辑调用，同一模型）。"""
        assert TOTAL_ATTEMPT_BUDGET == 2

    def test_sdk_internal_retry_layer_is_disabled(self) -> None:
        """SDK 内部重试层必须关闭（否则与应用层叠乘）。"""
        assert SDK_INTERNAL_MAX_RETRIES == 0


# ---------------------------------------------------------------------------
# 客户端层：有界瞬态重试
# ---------------------------------------------------------------------------


class TestClientLevelBoundedRetry:
    async def test_transient_error_is_retried_once(self) -> None:
        """瞬态错误（503）⇒ 重试一次，共 2 次调用。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            raise _StatusError(503)

        with pytest.raises(_StatusError):
            await callWithBoundedRetry(
                _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        assert len(calls) == 2

    async def test_rate_limit_is_transient(self) -> None:
        """429 属临时故障 ⇒ 可重试。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            raise _StatusError(429)

        with pytest.raises(_StatusError):
            await callWithBoundedRetry(
                _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        assert len(calls) == 2

    async def test_timeout_is_transient_and_retried_bounded(self) -> None:
        """超时（TimeoutError / asyncio.TimeoutError）⇒ 瞬态，恰重试 1 次（总 2 次）。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            raise TimeoutError("read timeout")

        with pytest.raises(TimeoutError):
            await callWithBoundedRetry(
                _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        assert len(calls) == 2
        assert isTransientError(TimeoutError("x")) is True

    async def test_permanent_error_is_not_retried(self) -> None:
        """永久错误（401）⇒ 一次都不重试（不白等退避窗口）。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            raise _StatusError(401)

        with pytest.raises(_StatusError):
            await callWithBoundedRetry(
                _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        assert len(calls) == 1

    async def test_success_is_returned_without_retry(self) -> None:
        """成功 ⇒ 一次调用。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            return "ok"

        result = await callWithBoundedRetry(
            _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
        )

        assert result == "ok"
        assert len(calls) == 1

    async def test_connection_error_is_transient(self) -> None:
        """连接类错误 ⇒ 瞬态。"""
        assert isTransientError(ConnectionError("reset")) is True

    async def test_unknown_error_is_not_transient(self) -> None:
        """无状态码的未知异常 ⇒ 不重试（保守）。"""
        assert isTransientError(ValueError("bug")) is False


# ---------------------------------------------------------------------------
# 不叠乘：应用层重试窗口内抑制客户端层重试
# ---------------------------------------------------------------------------


class TestNoRetryMultiplication:
    async def test_suppression_disables_client_retry(self) -> None:
        """上层接管重试 ⇒ 客户端层让位（只发 1 次）。"""
        calls: list[int] = []

        async def _caller():
            calls.append(1)
            raise _StatusError(503)

        with pytest.raises(_StatusError), suppressClientRetry():
            await callWithBoundedRetry(
                _caller, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        assert len(calls) == 1

    async def test_app_and_client_layers_do_not_multiply(self) -> None:
        """应用层重试 × 客户端层重试 ⇒ 合计仍等于总预算（2 次），不是 4 次。"""
        from app.domain.exceptions import LlmClientError
        from app.services.llm_retry_policy import callWithRetryBackoff

        calls: list[int] = []

        async def _inner():
            calls.append(1)
            # 真实形态：SDK 异常被包装成 LlmClientError，且 __cause__ 带状态码
            try:
                raise _StatusError(503)
            except _StatusError as cause:
                raise LlmClientError("provider 503", provider="test") from cause

        async def _caller(_model):
            # 客户端层重试被应用层重试窗口抑制 ⇒ 每次应用层尝试只发 1 次
            return await callWithBoundedRetry(
                _inner, maxAttempts=TOTAL_ATTEMPT_BUDGET, backoffSeconds=0
            )

        with pytest.raises(LlmClientError):
            await callWithRetryBackoff(_caller, "model-x")

        assert len(calls) == 2, f"总尝试次数应等于总预算，实际 {len(calls)}"


# ---------------------------------------------------------------------------
# SDK 客户端构造：内部重试层关闭 + 显式超时
# ---------------------------------------------------------------------------


class TestSdkClientConstruction:
    def _config(self):
        class _Cfg:
            model_name = "gpt-4o"
            api_endpoint = "https://api.openai.com/v1"
            disable_thinking = False

        return _Cfg()

    def test_openai_client_disables_sdk_retries_and_sets_timeout(self) -> None:
        """OpenAI 客户端：``max_retries == 0`` 且超时**显式**有界。"""
        from app.infrastructure.llm.openai_client import OpenAiClient

        client = OpenAiClient(self._config(), apiKey="sk-test")
        sdk = client._client  # noqa: SLF001 - 自证构造参数

        assert sdk.max_retries == 0
        timeout = sdk.timeout
        assert timeout is not None
        # 显式有界（此前 SDK 默认 read=600s ⇒ 挂死的 provider 占住连接 10 分钟）
        assert 0 < _timeoutSeconds(timeout) <= 600

    def test_embedding_client_disables_sdk_retries_and_sets_timeout(self) -> None:
        """Embedding 客户端：同上。"""
        from app.infrastructure.llm.embedding_client import EmbeddingClient

        client = EmbeddingClient(apiBase="https://api.openai.com/v1", apiKey="sk-test")
        sdk = client._ensureClient()  # noqa: SLF001 - 自证构造参数

        assert sdk.max_retries == 0
        assert sdk.timeout is not None
        assert 0 < _timeoutSeconds(sdk.timeout) <= 600
