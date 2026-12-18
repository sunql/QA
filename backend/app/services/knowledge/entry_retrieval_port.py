"""A01 · V1.4：A01（检索）→ A02（主编排）的**四返回契约**桥。

## 这个模块解决什么

V1.3 A01（PR #224）交付了入口级旁路 `entry_adapter.retrieveEntryEvidence`
（返回 `EntryRetrieval`），V1.3 A02（PR #225）交付了编排侧契约
`app/services/retrieval_execution_port.py`（`RetrievalResult` + `RetrievalPort`
协议 + `TwoPhaseRetrievalCoordinator`）。

⚠️ **两侧一直没接上**：A02 的 `RetrievalPort` 协议在生产代码里**没有任何实现**
（`grep -rn RetrievalPort app/` 只命中协议本身与单测）⇒ A02 的两阶段取证协调器
（计划阶段 / 答案阶段共享同一份检索结果）在生产链路上**不可达**。
V1.3 A02 模块的 docstring 写的就是「A01 合并后，把 `RetrievalPort` 的实现指向
`entry_adapter.retrieveEntryEvidence` 即可」—— **本模块就是那一句的落地**。

## 四种返回（业务语义）

| # | 业务语义 | 内部 `outcome` | 证据 | 对外语义 |
|---|---|---|---|---|
| 1 | **检索结果** | `OK` | 有 | 正常作答 |
| 2 | **拒绝** | `DENIED` | 无 | 与「空结果」**同词**（不泄露存在性） |
| 3 | **空结果** | `EMPTY` | 无 | 与「拒绝」**同词** |
| 4 | **部分成功** | `PARTIAL` / `TIMEOUT` / `DEGRADED` / `BUDGET_EXHAUSTED` | 有或无 | 「结果可能不完整」 |

⚠️ **拒绝不是错误码**：`DENIED` 只是结果里的一个 `outcome` ⇒ **不当独立错误码
外抛**（不抛异常、不改 HTTP 状态码）。它与 `EMPTY` 的区别**只在服务端可见**
（编排层据此决定「不重试宽权限路径」）。

## A02 怎么消费

```python
from app.services.knowledge.entry_retrieval_port import EntryRetrievalPort
from app.services.retrieval_execution_port import TwoPhaseRetrievalCoordinator

coordinator = TwoPhaseRetrievalCoordinator(EntryRetrievalPort())
result = await coordinator.retrieve(
    session=session, user=user, question=q, topK=3, entityKeys=(), forSql=False,
)
```

⇒ `result.outcome` 就是上表的内部 `outcome`；`result.incomplete` 表示
「结果可能不完整」；`result.message` 是**对外话术**（受限与无命中同词）。

⚠️ **fail-closed 已在 A01 侧完成**：权限口径不可解析时 `entry_adapter` 已经
返回 `outcome=DEGRADED` + 空证据（**不回落旧路径**）⇒ 编排层看到的已经是
「降级 + 空」，**不需要**再判一次，也**不得**再回落旧路径。

## 边界

- 本模块**只做字段映射**，不含任何权限判定（权限判定在 `entry_adapter` /
  `permission` 里）⇒ 不新增放行面。
- 本模块**不改** A02 的文件（`app/services/retrieval_execution_port.py` 归 A02）
  ⇒ 只**实现**它的协议。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from app.services.knowledge.entry_adapter import (
    ENTRY_CHAT,
    OUTCOME_EMPTY,
    OUTCOME_LEGACY,
    OUTCOME_OK,
    EntryRetrieval,
    retrieveEntryEvidence,
)
from app.services.retrieval_execution_port import (
    MESSAGE_EMPTY,
    OUTCOME_SEVERITY,
    RetrievalResult,
)

logger = logging.getLogger(__name__)

#: 四返回契约的**版本号**（A02 按此判断自己拿到的是哪一版契约）。
CONTRACT_VERSION = "v14-a01-four-return-v1"


def toRetrievalResult(retrieval: EntryRetrieval) -> RetrievalResult:
    """`EntryRetrieval` ⇒ A02 的 `RetrievalResult`（**字段逐一对齐**）。

    字段名本就对齐（A02 的 docstring 明写「字段对齐 A01 `EntryRetrieval`」）⇒
    这里只做**值**的规范化（空话术补默认词表），不改语义。

    Args:
        retrieval: A01 入口检索的结果。

    Returns:
        `RetrievalResult`（A02 编排层可直接消费）。
    """
    message = retrieval.message
    if not message and retrieval.outcome in (OUTCOME_EMPTY, OUTCOME_LEGACY):
        # A02 的对外词表：空结果 ⇒ 「未找到相关依据。」（与受限同词）
        message = MESSAGE_EMPTY
    return RetrievalResult(
        path=retrieval.path,
        outcome=retrieval.outcome,
        evidence=tuple(retrieval.evidence),
        incomplete=retrieval.incomplete,
        incompleteReason=retrieval.incompleteReason,
        message=message,
        degradedReason=retrieval.degradedReason,
        conflicts=tuple(retrieval.conflicts),
        plan=retrieval.plan,
        result=retrieval.result,
    )


class EntryRetrievalPort:
    """A01 的 `RetrievalPort` 实现（A02 协议）。

    一次 `retrieve` = 一次入口检索（统一编排或旧路径，由开关决定）。
    身份**只从服务端取**（`user`）⇒ 调用方不许自造身份。
    """

    def __init__(self, *, entry: str = ENTRY_CHAT) -> None:
        """构造端口。

        Args:
            entry: 入口标识（`chat` / `agent` / `api`）——决定用哪个旁路开关。
        """
        self._entry = entry

    @property
    def entry(self) -> str:
        """入口标识。"""
        return self._entry

    async def retrieve(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int,
        entityKeys: Sequence[str] | None = None,
        forSql: bool = False,
    ) -> RetrievalResult:
        """跑一次入口检索 ⇒ `RetrievalResult`。

        Args:
            session: 数据库会话。
            user: 当前调用方（**服务端身份**）。
            question: 用户问题。
            topK: 交付条数上限（按入口上限夹紧）。
            entityKeys: 请求侧收窄的业务对象。
            forSql: 计划/SQL 阶段（`True`）还是答案阶段（`False`）。

        Returns:
            `RetrievalResult`（四返回契约）。
        """
        retrieval = await retrieveEntryEvidence(
            session,
            user,
            entry=self._entry,
            question=question,
            topK=topK,
            entityKeys=list(entityKeys) if entityKeys else None,
            forSql=forSql,
        )
        return toRetrievalResult(retrieval)


def summarizeOutcome(retrieval: EntryRetrieval) -> dict[str, Any]:
    """一次检索的**对账摘要**（给 A02 / D07 的落盘用；不含正文）。

    字段刻意**不含**任何业务正文 / 标题 / 片段 ⇒ 可安全落盘归档。

    Args:
        retrieval: 入口检索结果。

    Returns:
        摘要 dict（`outcome` / `path` / `evidenceCount` / `refs` /
        `incomplete` / `incompleteReason` / `degradedReason` / `severity`）。
    """
    return {
        "contract": CONTRACT_VERSION,
        "path": retrieval.path,
        "outcome": retrieval.outcome,
        "severity": OUTCOME_SEVERITY.get(retrieval.outcome, -1),
        "evidenceCount": len(retrieval.evidence),
        "refs": list(retrieval.refs),
        "incomplete": retrieval.incomplete,
        "incompleteReason": retrieval.incompleteReason,
        "degradedReason": retrieval.degradedReason,
        "conflictCount": len(retrieval.conflicts),
    }


__all__ = [
    "CONTRACT_VERSION",
    "OUTCOME_EMPTY",
    "OUTCOME_LEGACY",
    "OUTCOME_OK",
    "EntryRetrievalPort",
    "summarizeOutcome",
    "toRetrievalResult",
]
