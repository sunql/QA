"""执行上下文的**取号口径**（P1-01 · V1.3 切片三）。

V1.3 的原话：「**新增调用从同一执行上下文取号，避免重复创建**」——
同一轮里的追加调用（工具执行、旁路对照、证据落库、Agent 直调）必须**复用**同一把号，
否则一把请求会散出多个执行号 ⇒ 证据链对不上。

三条口径（本组用例逐条锁住）：

1. ``currentOrNewExecution()``：**上下文没有号** ⇒ 新建一把；
2. ``currentOrNewExecution()``：**上下文已有号** ⇒ **复用**（不新建）；
3. ``beginExecution()``：**每轮都要新号**（新一轮 = 新的执行；重试在轮内复用同一个号
   是调用方的责任，不由它管）。
"""

from __future__ import annotations

import uuid

from app.services.execution_recorder import (
    beginExecution,
    clearExecution,
    currentOrNewExecution,
    peekExecution,
)


class TestExecutionContextReuse:
    def setup_method(self) -> None:
        clearExecution()

    def teardown_method(self) -> None:
        clearExecution()

    def test_current_or_new_creates_when_context_empty(self) -> None:
        snapshot = currentOrNewExecution()
        assert uuid.UUID(str(snapshot.executionId))
        assert peekExecution() is not None
        assert str(peekExecution().executionId) == str(snapshot.executionId)

    def test_current_or_new_reuses_existing_id(self) -> None:
        """上下文已有号 ⇒ **复用**，不新建（避免重复创建）。"""
        first = currentOrNewExecution()
        second = currentOrNewExecution()
        third = currentOrNewExecution()
        assert str(second.executionId) == str(first.executionId)
        assert str(third.executionId) == str(first.executionId)

    def test_begin_execution_always_creates_new_id(self) -> None:
        """新一轮 = 新执行 ⇒ ``beginExecution`` 总是新号（与上面「复用」互补）。"""
        first = beginExecution()
        second = beginExecution()
        assert str(second.executionId) != str(first.executionId)

    def test_current_or_new_reuses_the_id_set_by_begin(self) -> None:
        """``beginExecution`` 建的号 ⇒ 后续追加调用复用它（同一轮内不换号）。"""
        begun = beginExecution(datasourceId=7)
        reused = currentOrNewExecution()
        assert str(reused.executionId) == str(begun.executionId)
        assert reused.datasourceId == 7
