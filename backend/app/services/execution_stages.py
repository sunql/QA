"""执行阶段共享壳（V1.3 · A02 · P1-01）。

同步与流式两条适配器各自保留自己的渲染/SSE 循环，但**阶段边界**（计划 / 执行 /
回答 / 图表）共用同一套语义：

1. 进入阶段前检查取消信号（取消后不再发起新的模型 / 工具调用）；
2. 把当前阶段写进统一执行上下文（``stage``）；
3. 向证据收集器追加 ``stage.start`` / ``stage.end`` / ``stage.error`` 痕迹。

不改变任何业务输出、事件序或持久化行为（旧链路基线逐字不变）。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from app.services.execution_context import (
    ExecutionCancelledError,
    isExecutionCancelled,
    raiseIfCancelled,
    recordEvidenceEntry,
    updateExecutionContext,
)

STAGE_PLAN = "plan"
STAGE_EXECUTE = "execute"
STAGE_ANSWER = "answer"
STAGE_CHART = "chart"
STAGE_RETRIEVE = "retrieve"


@contextmanager
def executionStage(stage: str) -> Iterator[None]:
    """阶段作用域：取消检查 + 上下文阶段标记 + 证据收集。

    取消（``ExecutionCancelledError``，BaseException）原样上抛，不会被阶段壳吞掉。
    """
    if isExecutionCancelled():
        recordEvidenceEntry(
            "stage.cancelled", {"stage": stage, "elapsedMs": 0, "beforeStart": True}
        )
        raise ExecutionCancelledError("execution cancelled before stage start")
    raiseIfCancelled()
    updateExecutionContext(stage=stage)
    recordEvidenceEntry("stage.start", {"stage": stage})
    started = time.monotonic()

    def _elapsedMs() -> int:
        return max(0, int((time.monotonic() - started) * 1000))

    try:
        yield
    except ExecutionCancelledError:
        recordEvidenceEntry("stage.cancelled", {"stage": stage, "elapsedMs": _elapsedMs()})
        raise
    except BaseException as exc:
        recordEvidenceEntry(
            "stage.error",
            {"stage": stage, "error": type(exc).__name__, "elapsedMs": _elapsedMs()},
        )
        raise
    else:
        recordEvidenceEntry("stage.end", {"stage": stage, "elapsedMs": _elapsedMs()})


__all__ = [
    "STAGE_ANSWER",
    "STAGE_CHART",
    "STAGE_EXECUTE",
    "STAGE_PLAN",
    "STAGE_RETRIEVE",
    "executionStage",
]
