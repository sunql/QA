"""ONT-05 沙箱可控时钟（测试可替换；生产默认 UTC now）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

_now_provider: Callable[[], datetime] | None = None


def now() -> datetime:
    """当前时间（测试可通过 ``setNowProvider`` 注入可控时钟）。"""
    provider = _now_provider
    if provider is not None:
        return provider()
    return datetime.now(UTC)


def setNowProvider(provider: Callable[[], datetime] | None) -> None:
    global _now_provider
    _now_provider = provider


def resetNowProvider() -> None:
    setNowProvider(None)
