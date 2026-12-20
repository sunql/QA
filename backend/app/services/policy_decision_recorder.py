"""执行时权限判定快照的传递载体（P1-03 依赖契约的写入半边）。

## 为什么是 ContextVar

权限判定发生在**执行层守卫**（``data_access_guard.assertTablesAllowed``，asset
模式判定通过处）——那是唯一同时持有「本次 SQL 引用了哪些资产」与「有效行列/
脱敏策略」的地方（``PermissionDecision.policyVersion`` 就是任务书要的
``row_policy_fingerprint``）。而落库发生在**对话编排层**
（``chat_context._storeSessionMessages``）——两层之间没有现成的参数通道，
且中间隔着 NL2SQL / LLM / 图表等任意异步环节。

ContextVar 在同一请求 task 内天然传播：守卫在判定通过处 ``record``，落库点
``peek``（**非破坏性**——同一请求理论上可能落多轮消息，最后一条拿到的都是
最后一次执行的判定）。

## 单步 vs 逐步（P1-03 V1.2）

- ``peekPolicyDecision``：**最后一次**判定（旧三列兼容读取；单步消息用它）；
- **逐步记录**：多步执行用 ``stepDependencyScope(stepId)`` 圈出每一步；该作用域内
  ``recordPolicyDecision`` 除更新 last 外，还会按 ``stepId`` 记进步骤快照表
  （同一步重试/重放覆盖同一槽 ⇒ 只留一份有效依赖）。落库由
  ``chat_helpers.buildStepsSnapshot`` 把每步 dependency 写入 ``steps_snapshot``。

## 语义

- 只有 **asset 模式判定通过**才记录（legacy 模式没有结构化指纹可记；
  判定被拒的 SQL 根本不会产出回答）；
- **未知语义**：ContextVar 为空（存量 / system 域 / 闲聊等无数据执行的回答）
  ⇒ 落库三列全 NULL ⇒ 消费侧按「无法判定 J03」处理；
- ``clear`` 供测试与请求边界复位（``execution_recorder.recordExecution`` 在本轮
  建号时也会清掉旧步骤快照，避免跨轮/取消任务残留）。
"""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PolicyDecisionSnapshot:
    """一次**成功**的资产权限判定（asset 模式）的最小快照。

    Attributes:
        datasourceId: 执行数据源 id。
        fingerprint: ``PermissionDecision.policyVersion``（判定输入的
            SHA-256[:16]，覆盖 数据源+资产集合+行/列/脱敏策略）。
        assets: 本次 SQL 引用、且判定通过的规范资产键集合。
        sql: 本次判定通过的实际只读 SQL（历史重验时重算当前指纹用；
            仅进受保护的执行依赖快照，不对外回显）。
    """

    datasourceId: int
    fingerprint: str
    assets: frozenset[str] = field(default_factory=frozenset)
    sql: str | None = None


_currentSnapshot: contextvars.ContextVar[PolicyDecisionSnapshot | None] = (
    contextvars.ContextVar("policy_decision_snapshot", default=None)
)
_currentStepId: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "policy_decision_step_id", default=None
)
_stepSnapshots: contextvars.ContextVar[
    tuple[tuple[str, PolicyDecisionSnapshot], ...]
] = contextvars.ContextVar("policy_decision_step_snapshots", default=())


def recordPolicyDecision(snapshot: PolicyDecisionSnapshot) -> None:
    """守卫在 asset 模式判定**通过**处调用（覆盖同请求前一次的判定）。

    若当前处于 ``stepDependencyScope``：同步更新该步的快照槽（同 stepId 覆盖）。
    """
    _currentSnapshot.set(snapshot)
    stepId = _currentStepId.get()
    if stepId is None:
        return
    existing = _stepSnapshots.get()
    replaced = False
    updated: list[tuple[str, PolicyDecisionSnapshot]] = []
    for sid, snap in existing:
        if sid == stepId:
            updated.append((sid, snapshot))
            replaced = True
        else:
            updated.append((sid, snap))
    if not replaced:
        updated.append((stepId, snapshot))
    _stepSnapshots.set(tuple(updated))


def peekPolicyDecision() -> PolicyDecisionSnapshot | None:
    """落库点读取（**非破坏性**：多轮落库各自取到当时最新的判定）。"""
    return _currentSnapshot.get()


def clearPolicyDecision() -> None:
    """测试与请求边界复位（last + 当前步 + 全部步骤快照）。"""
    _currentSnapshot.set(None)
    _currentStepId.set(None)
    _stepSnapshots.set(())


@contextmanager
def stepDependencyScope(stepId: str) -> Iterator[None]:
    """将块内的权限判定归属到某一步（``stepId`` 必须非空且稳定）。

    进入时先清掉该 stepId 的旧槽（重试/重放只保留本次有效依赖）；退出时恢复
    外层当前步，但保留已记录的步骤快照供落库读取。
    """
    normalized = (stepId or "").strip()
    if not normalized:
        raise ValueError("stepDependencyScope 需要非空 stepId")
    existing = _stepSnapshots.get()
    _stepSnapshots.set(
        tuple((sid, snap) for sid, snap in existing if sid != normalized)
    )
    token = _currentStepId.set(normalized)
    try:
        yield
    finally:
        _currentStepId.reset(token)


def peekStepDecision(stepId: str) -> PolicyDecisionSnapshot | None:
    """读取某一步的快照（无 ⇒ None = 该步无数据依赖/未执行）。"""
    for sid, snap in _stepSnapshots.get():
        if sid == stepId:
            return snap
    return None


def peekStepDecisions() -> dict[str, PolicyDecisionSnapshot]:
    """读取本请求已记录的**全部**步骤快照（stepId → snapshot，不可变视图）。"""
    return dict(_stepSnapshots.get())


def currentStepId() -> str | None:
    """当前正在记录的 stepId（不在步骤作用域内 ⇒ None）。"""
    return _currentStepId.get()
