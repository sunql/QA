"""ONT-05 · 执行上下文接线（接线点 W3：P1-06 / A02 执行号）。

**为什么**：ONT-05 此前用 ``newId()`` **自造** ``executionId``，且完全不知道
当前请求处在哪个执行步骤 / 第几次尝试 ⇒ 无法与 Agent 编排、Chat 多步的运行
记录对齐（P1-06 契约 §2.1 / §4.1）。

**边界**：

- 全部字段**服务端派生**：执行号 / 步骤号 / 尝试号取自 A02 的
  ``ExecutionContext``（ContextVar），**绝不接受客户端入参**；
- 无执行上下文时（如独立 REST 调用）执行号留空，由调用方按需新生成；
- 重试复用同一执行号（A02 口径：``attempt`` 递增，执行号不变）。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.execution_context import (
    currentExecutionContext,
    currentExecutionIdString,
)


@dataclass(frozen=True)
class Ont05ExecutionIdentity:
    """P1-06 执行上下文投影（不可变；全部服务端派生）。"""

    executionId: str | None = None
    stepId: str | None = None
    attempt: int = 0
    entry: str | None = None

    @property
    def hasExecution(self) -> bool:
        return bool(self.executionId)


def currentOnt05ExecutionIdentity() -> Ont05ExecutionIdentity:
    """读取当前执行上下文（无上下文 ⇒ 空标识，不编造执行号）。"""
    context = currentExecutionContext()
    if context is None:
        return Ont05ExecutionIdentity()
    return Ont05ExecutionIdentity(
        executionId=currentExecutionIdString(),
        stepId=context.stepId,
        attempt=int(context.attempt or 0),
        entry=context.entry,
    )


__all__ = [
    "Ont05ExecutionIdentity",
    "currentOnt05ExecutionIdentity",
]
