"""LLM 客户端层的**有界瞬态重试**（P1-07 · D04.03）。

## 为什么需要这一层

OpenAI SDK 自带一层**内部重试**（``max_retries`` 默认 2 ⇒ 每次
``create()`` 最多发 3 次真实 HTTP 请求）。它与仓内应用层的重试
（``app/services/llm_retry_policy.py``）**叠乘**：

    SDK 3 次 × 应用 2 次 = 一次逻辑调用最多 6 次真实 HTTP 请求

⇒ 真实调用次数不可控、成本不可预测、429 风暴下会成倍放大。

**收口办法**（本包 D04.03）：

1. SDK 内部重试层**关闭**（``max_retries=0``）⇒ 少一层、不会叠乘；
2. 客户端层承担**唯一**的「同一模型瞬态重试」，预算 =
   :data:`app.services.llm_retry_policy.TOTAL_ATTEMPT_BUDGET`（2 次）；
3. 应用层重试（chat 降级 / nl2sql 瞬态重试）**只负责换模型**，不再重试
   同一模型 ⇒ 用 :func:`suppressClientRetry` 在应用层重试窗口内**抑制**
   客户端层重试，两者合计仍是 2 次。

## 分层不变量

- 本模块在 ``app/infrastructure/`` ⇒ **不得** import ``app.services.*``
  （否则基础设施依赖业务层）。总预算常量因此放在
  ``app/services/llm_retry_policy.py``，本模块只接收**数字**参数。
- 抑制开关用 ``ContextVar``：只在当前任务内可见，天然不跨请求串味
  （与 ``execution_recorder`` 同款）。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

logger = logging.getLogger(__name__)

#: 「客户端层重试已被上层接管」的开关（默认 False = 客户端层自行重试）。
_clientRetrySuppressed: ContextVar[bool] = ContextVar(
    "qa_client_retry_suppressed", default=False
)

#: 瞬态错误的状态码（与 ``llm_retry_policy.isRetryableLlmError`` 同口径：
#: 429 属临时故障；其余 4xx 是永久错误，不重试）。
TRANSIENT_STATUS_CODES: frozenset[int] = frozenset({408, 409, 429})

#: 一次逻辑 LLM 调用（**同一模型**）的**总**尝试次数上限。
#:
#: ⚠️ 这是**端到端**上限：SDK 内部重试层（``max_retries``）与应用层重试
#: **合计**不得超过它。关闭 SDK 内部层（``max_retries=0``）后，应用层
#: （chat 降级 / nl2sql 瞬态重试）与客户端层各自持有本预算的一半责任：
#: 谁在重试，另一层就让位（见 :func:`suppressClientRetry`）。
#:
#: 修复前：SDK 默认 ``max_retries=2``（3 次真实请求）× 应用层 2 次 = **6 次**
#: ⇒ 真实调用次数与成本都不可预测。
TOTAL_ATTEMPT_BUDGET = 2

#: SDK **内部**重试层必须关闭（否则与应用层叠乘）。
SDK_INTERNAL_MAX_RETRIES = 0


@contextmanager
def suppressClientRetry():
    """在**上层已接管重试**的窗口内抑制客户端层重试。

    上层（chat 降级重试 / nl2sql 瞬态重试）自己会再试一次 ⇒ 客户端层
    此刻必须让位，否则总次数会变成 2×2=4。
    """
    token = _clientRetrySuppressed.set(True)
    try:
        yield
    finally:
        _clientRetrySuppressed.reset(token)


def isClientRetrySuppressed() -> bool:
    """当前是否处于「上层接管重试」的窗口。"""
    return _clientRetrySuppressed.get()


def isTransientStatus(status: int | None) -> bool:
    """该 HTTP 状态码是否属瞬态故障（值得重试）。"""
    if status is None:
        return False
    if status in TRANSIENT_STATUS_CODES:
        return True
    return 500 <= status < 600


def statusOf(exc: BaseException) -> int | None:
    """从异常上取 HTTP 状态码（取不到 ⇒ None）。"""
    for candidate in (exc, getattr(exc, "__cause__", None)):
        if candidate is None:
            continue
        raw = getattr(candidate, "status_code", None) or getattr(candidate, "status", None)
        if raw is None:
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return None


def isTransientError(exc: BaseException) -> bool:
    """该异常是否属**瞬态**故障（连接类错误 / 超时 / 429 / 5xx）。

    - 连接类（``ConnectionError`` / ``TimeoutError`` / ``OSError``）⇒ 瞬态；
    - 有状态码 ⇒ 走 :func:`isTransientStatus`（4xx 永久错误不重试）；
    - 无状态码的其它异常（编程错误等）⇒ **不重试**（保守：宁可少试一次）。
    """
    if isinstance(exc, (asyncio.TimeoutError, ConnectionError, OSError)):
        return True
    status = statusOf(exc)
    if status is None:
        return False
    return isTransientStatus(status)


async def callWithBoundedRetry(
    caller: Callable[[], Awaitable[Any]],
    *,
    maxAttempts: int,
    backoffSeconds: float = 1.0,
    maxBackoffSeconds: float = 4.0,
    label: str = "llm",
) -> Any:
    """调用 ``caller``；瞬态故障时**有界**重试至多 ``maxAttempts`` 次。

    - 永久错误（4xx 之外的判定失败、编程错误）⇒ 首次即抛，**不**白等退避；
    - 退避为指数（1s → 4s 封顶），与 ``llm_retry_policy`` 同款；
    - 上层已接管重试（:func:`suppressClientRetry`）⇒ **不重试**，直接抛。

    ⚠️ 只适用于「**没有副作用**」的调用：重试会真的再发一次请求
    （provider 可能已计费）。调用方须自行确认重试窗口内没有已交付内容
    （流式路径只重试「尚未产出首块」的建流请求）。
    """
    attempts = max(int(maxAttempts), 1)
    if isClientRetrySuppressed() or attempts == 1:
        return await caller()

    delay = backoffSeconds
    for attempt in range(1, attempts + 1):
        try:
            return await caller()
        except Exception as exc:  # noqa: BLE001 - 判定在 isTransientError 内
            if attempt >= attempts or not isTransientError(exc):
                raise
            logger.warning(
                "%s 调用瞬态失败，第 %d/%d 次重试: %s",
                label, attempt, attempts - 1, exc,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, maxBackoffSeconds)
    raise RuntimeError("unreachable")  # pragma: no cover - 循环必然 raise 或 return
