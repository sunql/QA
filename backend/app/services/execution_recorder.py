"""执行号载体（P1-03.T04 记录事实；V1.3 A02 收口到统一执行上下文）。

「执行号」（execution id）标识**一次执行单元**：

- **单步**：一轮对话里那一次查询。★ 重试**复用同一个号** ⇒ 失败尝试与成功尝试
  同属一次执行 ⇒ 证据（只记成功那次）与消息指向同一个执行。
- **多步**：**整个 run**（= ``multi_step_run.id``，与 T01 契约夹具
  ``executionId`` 的「多步 run id 预留」一致）⇒ run 内所有步骤的证据与最终
  消息共享一个号。

它落在三处（都是**读**，不是各自生成 ⇒ 同一事实只存一处）：

| 落点 | 时机 | 用途 |
|---|---|---|
| ``evidence.execution_id`` | 执行时（查询成功后） | 数字 ↔ 执行 |
| ``session_message.execution_id`` | 轮次末（消息落库） | 回答 ↔ 执行 |
| ``session_query_state.last_execution_id`` | 会话状态落库 | 续问上下文 ↔ 上一轮执行 |

V1.3 A02 起载体统一为 ``execution_context.ExecutionContext``（ContextVar）：
本模块保留既有函数名/语义，作为「执行号」视角的薄适配层 —— 主体、权限版本、
会话、取消信号、证据收集器都在统一上下文里，执行号只是其中一个字段。

⚠️ **谁生成**：编排层，不是查询层。
- 单步：``chat_usage._runQueryWithRetry`` 的调用方在**没有**号时生成一个（重试复用）；
- 多步：``multi_step_persist_hooks._openRun`` 用 **run id** 落号（此后各步骤
  复用）；多步落库开关关闭时没有 run id ⇒ 退回「无号则生成」的单步口径。
- 逻辑幂等请求（带 ``Idempotency-Key``）：执行号由 session + key 确定性派生
  （``deterministicExecutionId``）⇒ 重复投递命中同一把号。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.services.execution_context import (
    clearExecutionContext,
    currentExecutionContext,
    deterministicExecutionId,
    updateExecutionContext,
)

__all__ = [
    "ExecutionSnapshot",
    "beginExecution",
    "clearExecution",
    "peekExecution",
    "recordExecution",
]


@dataclass(frozen=True)
class ExecutionSnapshot:
    """一次执行的标识（不可变）。"""

    #: 执行号（UUID）。单步自建；多步 = ``multi_step_run.id``。
    executionId: uuid.UUID
    #: 执行的数据源（诊断用；不参与判定）。
    datasourceId: int | None = None
    #: 执行时的权限指纹（若有）—— 与 ``policy_decision_recorder`` 的快照同源。
    policyFingerprint: str | None = None


def recordExecution(snapshot: ExecutionSnapshot) -> None:
    """登记本轮的执行号（**覆盖式**：后一次执行覆盖前一次）。

    覆盖式是刻意的：单步一轮一次查询（重试复用同一个号 ⇒ 失败那次也会被覆盖成
    同一个号，这正是我们要的）；多步由编排层先落 run id，各步骤不会覆盖它。

    ★ 建立新执行号时同时清掉上一步骤/上一轮的权限判定快照（P1-03 V1.2）：
    避免取消后复用 worker 再发新请求时残留前一执行的步骤依赖（X02）。

    V1.3 A02：执行号迁入统一执行上下文；若当前上下文已有一把**不同的**执行号
    且尚未记上级，则旧号记为 ``parentExecutionId``（L4 回退 L2 / 单步回退多步
    等派生关系可追溯）。执行号以外的字段（主体/会话/取消/证据收集器）保持不变。
    """
    from app.services.policy_decision_recorder import clearPolicyDecision

    clearPolicyDecision()
    context = currentExecutionContext()
    changes: dict = {
        "executionId": snapshot.executionId,
        "datasourceId": snapshot.datasourceId,
        "policyFingerprint": snapshot.policyFingerprint,
    }
    if (
        context is not None
        and context.executionId is not None
        and context.executionId != snapshot.executionId
        and context.parentExecutionId is None
    ):
        changes["parentExecutionId"] = context.executionId
    updateExecutionContext(**changes)


def beginExecution(*, datasourceId: int | None = None) -> ExecutionSnapshot:
    """开始一次新的执行（**单步**口径）：生成新号并登记（覆盖前一次）。

    ★ **谁调用它**：**本轮真正要跑查询的那一处**（同步单步 / 流式单步）。
    - 不能放在更外层（否则「一轮多问」会共用一个号 ⇒ 同一 (session, execution)
      出现两条 assistant 行 ⇒ 撞唯一键）；
    - 也不能放在 ``_runQueryWithRetry`` 里（那里是**重试**的内部 ⇒ 必须在
      同一轮内复用同一个号）。

    多步口径不走这里：多步由编排层落 **run id**（见 ``multi_step_persist_hooks``）。

    带逻辑幂等键时执行号确定性派生（同 session + 同 key ⇒ 同号）；否则新 uuid4。
    """
    context = currentExecutionContext()
    if context is not None and context.logicalRequestKey and context.sessionId:
        executionId = deterministicExecutionId(context.sessionId, context.logicalRequestKey)
    else:
        executionId = uuid.uuid4()
    snapshot = ExecutionSnapshot(executionId=executionId, datasourceId=datasourceId)
    recordExecution(snapshot)
    return snapshot


def peekExecution() -> ExecutionSnapshot | None:
    """读取当前执行号（无则 ``None`` = 本轮没有数据执行）。"""
    context = currentExecutionContext()
    if context is None or context.executionId is None:
        return None
    return ExecutionSnapshot(
        executionId=context.executionId,
        datasourceId=context.datasourceId,
        policyFingerprint=context.policyFingerprint,
    )


def currentOrNewExecution(*, datasourceId: int | None = None) -> ExecutionSnapshot:
    """**同一执行上下文取号**：已有 ⇒ 复用；没有 ⇒ 新建一个并登记。

    ★ V1.3（P1-01）：「**新增调用从同一执行上下文取号，避免重复创建**」——
    同一轮里的后续调用（工具执行、旁路对照、证据落库、Agent 直调）必须**复用**
    同一把号；否则一把请求会散出多个执行号 ⇒ 证据链对不上（「每条结论可定位」
    的前提是「一次运行一个号」）。

    与 ``beginExecution`` 的区别：
    - ``beginExecution``：**本轮真正要跑查询的那一处**用（每次都要**新号**，
      因为新一轮 = 新的执行）；
    - ``currentOrNewExecution``：**同一轮内的追加调用**用（复用，不新建）。

    ⚠️ 多步口径仍由编排层落 run id（``multi_step_persist_hooks``）⇒ 本函数
    在多步上下文里会**复用**那个 run id（不会另起）。
    """
    existing = peekExecution()
    if existing is not None:
        return existing
    return beginExecution(datasourceId=datasourceId)


def clearExecution() -> None:
    """清掉当前执行上下文（新一轮开始/测试隔离时调用，避免沿用上一轮）。"""
    clearExecutionContext()
