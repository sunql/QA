"""执行时权限判定快照的传递载体（P1-03.T01 依赖契约的写入半边）。

## 为什么是 ContextVar

权限判定发生在**执行层守卫**（``data_access_guard.assertTablesAllowed``，asset
模式判定通过处）——那是唯一同时持有「本次 SQL 引用了哪些资产」与「有效行列/
脱敏策略」的地方（``PermissionDecision.policyVersion`` 就是任务书要的
``row_policy_fingerprint``）。而落库发生在**对话编排层**
（``chat_context._storeSessionMessages``）——两层之间没有现成的参数通道，
且中间隔着 NL2SQL / LLM / 图表等任意异步环节。

ContextVar 在同一请求 task 内天然传播：守卫在判定通过处 ``record``，落库点
``peek``（**非破坏性**——同一请求理论上可能落多轮消息，最后一条拿到的都是
最后一次执行的判定；多步场景多决策的取舍见模块尾注）。

## 语义

- 只有 **asset 模式判定通过**才记录（legacy 模式没有结构化指纹可记；
  判定被拒的 SQL 根本不会产出回答）；
- **未知语义**：ContextVar 为空（存量 / system 域 / 闲聊等无数据执行的回答）
  ⇒ 落库三列全 NULL ⇒ 消费侧按「无法判定 J03」处理；
- ``clear`` 供测试与请求边界复位。
"""

from __future__ import annotations

import contextvars
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PolicyDecisionSnapshot:
    """一次**成功**的资产权限判定（asset 模式）的最小快照。

    Attributes:
        datasourceId: 执行数据源 id。
        fingerprint: ``PermissionDecision.policyVersion``（判定输入的
            SHA-256[:16]，覆盖 数据源+资产集合+行/列/脱敏策略）。
        assets: 本次 SQL 引用、且判定通过的规范资产键集合。
    """

    datasourceId: int
    fingerprint: str
    assets: frozenset[str] = field(default=frozenset())


_currentSnapshot: contextvars.ContextVar[PolicyDecisionSnapshot | None] = (
    contextvars.ContextVar("policy_decision_snapshot", default=None)
)


def recordPolicyDecision(snapshot: PolicyDecisionSnapshot) -> None:
    """守卫在 asset 模式判定**通过**处调用（覆盖同请求前一次的判定）。"""
    _currentSnapshot.set(snapshot)


def peekPolicyDecision() -> PolicyDecisionSnapshot | None:
    """落库点读取（**非破坏性**：多轮落库各自取到当时最新的判定）。"""
    return _currentSnapshot.get()


def clearPolicyDecision() -> None:
    """测试与请求边界复位。"""
    _currentSnapshot.set(None)
