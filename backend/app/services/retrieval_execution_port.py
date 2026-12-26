"""A01 两阶段检索 → A02 执行上下文的接口契约（V1.3 · A02 · P1-01）。

⚠️ A01（PR #224「统一知识检索入口适配」）**尚未合并**：本模块只交**输入与错误
契约**（分次合入的 A02 侧），不复制 A01 分支代码、不改 A01 负责的文件。A01 合并
后，把 ``RetrievalPort`` 的实现指向 ``entry_adapter.retrieveEntryEvidence`` 即可
（字段名与 A01 ``EntryRetrieval`` 对齐）。

口径：
- **两阶段取证**：计划阶段（``forSql=True``）与答案阶段（``forSql=False``）在**同一
  执行上下文**里复用同一份检索结果（不重复检索、不重复计量）；结果缓存在
  ``ExecutionContext.shared`` 中，键 = (question, entityKeys, topK)。
- **失败分类**（与 A01 一致）：``OK`` / ``EMPTY`` / ``DENIED`` / ``TIMEOUT`` /
  ``DEGRADED`` / ``PARTIAL`` / ``BUDGET_EXHAUSTED`` / ``LEGACY``；严重度优先级
  ``DENIED > TIMEOUT > DEGRADED > PARTIAL > BUDGET_EXHAUSTED > EMPTY > OK``。
- **DENIED 不当独立错误码外抛**：它只是结果里的 ``outcome``；对外话术与
  ``EMPTY`` 相同（不泄露「存在但无权」）。
- **权限口径不可解析 ⇒ fail-closed**：抛 ``RetrievalScopeUnresolvable`` 时返回
  空证据 + 降级（``DEGRADED``），**绝不**回落旧路径（回落 = 跳过授权 = fail-open）。
- **编排层异常 ⇒ 有旧路径则回落旧路径**（记 ``degradedReason``），没有则空 + 降级。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.services.execution_context import (
    currentExecutionContext,
    raiseIfCancelled,
    recordEvidenceEntry,
    updateExecutionContext,
)

logger = logging.getLogger(__name__)

PATH_UNIFIED = "unified"
PATH_LEGACY = "legacy"

OUTCOME_OK = "OK"
OUTCOME_EMPTY = "EMPTY"
OUTCOME_DENIED = "DENIED"
OUTCOME_TIMEOUT = "TIMEOUT"
OUTCOME_DEGRADED = "DEGRADED"
OUTCOME_PARTIAL = "PARTIAL"
OUTCOME_BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
OUTCOME_LEGACY = "LEGACY"

OUTCOME_SEVERITY: dict[str, int] = {
    OUTCOME_OK: 0,
    OUTCOME_EMPTY: 1,
    OUTCOME_BUDGET_EXHAUSTED: 2,
    OUTCOME_PARTIAL: 3,
    OUTCOME_DEGRADED: 4,
    OUTCOME_TIMEOUT: 5,
    OUTCOME_DENIED: 6,
    OUTCOME_LEGACY: -1,
}

#: 对外话术（**受限与无命中相同** ⇒ 不泄露对象存在性）。
MESSAGE_EMPTY = "未找到相关依据。"
MESSAGE_INCOMPLETE = "检索结果可能不完整。"
MESSAGE_FAIL_CLOSED = "权限口径无法解析，已按无结果处理。"


class RetrievalScopeUnresolvable(Exception):
    """权限口径不可解析（A01 的 ``KnowledgeScopeError`` 在本契约侧的等价类型）。"""


@dataclass(frozen=True)
class RetrievalResult:
    """入口无关检索结果（字段对齐 A01 ``EntryRetrieval``）。"""

    path: str = PATH_UNIFIED
    outcome: str = OUTCOME_EMPTY
    evidence: tuple[Any, ...] = ()
    incomplete: bool = False
    incompleteReason: str | None = None
    message: str = ""
    degradedReason: str | None = None
    conflicts: tuple[Any, ...] = ()
    plan: Any | None = None
    result: Any | None = None

    @property
    def refs(self) -> tuple[str, ...]:
        return tuple(str(getattr(item, "ref", "") or "") for item in self.evidence)


class RetrievalPort(Protocol):
    """统一检索端口（A01 实现 / 测试替身）。"""

    async def retrieve(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int,
        entityKeys: Sequence[str] | None,
        forSql: bool,
    ) -> RetrievalResult: ...


LegacyRetrievalFn = Callable[..., Any]


class TwoPhaseRetrievalCoordinator:
    """两阶段取证协调器：计划/答案阶段共享同一份检索结果 + 错误契约收敛。"""

    def __init__(
        self,
        port: RetrievalPort | None = None,
        *,
        legacyRetriever: LegacyRetrievalFn | None = None,
    ) -> None:
        self._port = port
        self._legacy = legacyRetriever

    @staticmethod
    def _cacheKey(
        question: str,
        entityKeys: Sequence[str] | None,
        topK: int,
        cacheScope: str = "",
    ) -> str:
        """两阶段共享缓存键。

        ``cacheScope``（V1.5.2 INT-01）：把**版本 / 时点 / 授权范围 / 文档类型**
        的规范化摘要并入键 ⇒ 同一执行上下文内不同时点（或不同授权范围）的检索
        不互相命中。空串 ⇒ 与旧键逐字一致（旧行为不变）。
        """
        keys = ",".join(sorted(str(k) for k in (entityKeys or ())))
        base = f"retrieval:{topK}:{keys}:{question}"
        return f"{base}:{cacheScope}" if cacheScope else base

    async def retrieve(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int = 3,
        entityKeys: Sequence[str] | None = None,
        forSql: bool = False,
        cacheScope: str = "",
    ) -> RetrievalResult:
        raiseIfCancelled()
        phase = "sql" if forSql else "answer"
        key = self._cacheKey(question, entityKeys, topK, cacheScope)
        context = currentExecutionContext()
        if context is not None:
            cached = context.sharedGet(key)
            if isinstance(cached, RetrievalResult):
                recordEvidenceEntry(
                    "retrieval.phase",
                    {"phase": phase, "forSql": forSql, "cached": True},
                )
                return cached
        recordEvidenceEntry(
            "retrieval.phase", {"phase": phase, "forSql": forSql, "cached": False}
        )

        try:
            result = await self._retrieveUnified(
                session=session,
                user=user,
                question=question,
                topK=topK,
                entityKeys=entityKeys,
                forSql=forSql,
            )
        except RetrievalScopeUnresolvable as exc:
            logger.warning("检索权限口径不可解析 ⇒ fail-closed：%s", exc)
            result = RetrievalResult(
                path=PATH_UNIFIED,
                outcome=OUTCOME_DEGRADED,
                evidence=(),
                incomplete=True,
                incompleteReason="scope_unresolvable",
                message=MESSAGE_FAIL_CLOSED,
                degradedReason=str(exc) or "scope_unresolvable",
            )
        except TimeoutError as exc:
            result = RetrievalResult(
                path=PATH_UNIFIED,
                outcome=OUTCOME_TIMEOUT,
                evidence=(),
                incomplete=True,
                incompleteReason="timeout",
                message=MESSAGE_INCOMPLETE,
                degradedReason=str(exc) or "timeout",
            )
        except Exception as exc:  # noqa: BLE001 - 增强项不许把问答打挂
            logger.warning("统一检索异常 ⇒ 尝试回落旧路径：%s", exc, exc_info=True)
            result = await self._fallbackLegacy(
                session=session,
                user=user,
                question=question,
                topK=topK,
                entityKeys=entityKeys,
                reason=str(exc) or "unified_error",
            )

        # 两阶段共享（同一执行上下文内计划阶段的证据答案阶段直接复用）。
        context = currentExecutionContext()
        if context is not None:
            updated = context.withShared(key, result)
            updateExecutionContext(shared=updated.shared)
        recordEvidenceEntry(
            "retrieval.result",
            {
                "phase": phase,
                "path": result.path,
                "outcome": result.outcome,
                "evidenceCount": len(result.evidence),
                "incomplete": result.incomplete,
                "degradedReason": result.degradedReason,
            },
        )
        return result

    async def _retrieveUnified(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int,
        entityKeys: Sequence[str] | None,
        forSql: bool,
    ) -> RetrievalResult:
        if self._port is None:
            raise RuntimeError("retrieval_port_not_configured")
        return await self._port.retrieve(
            session=session,
            user=user,
            question=question,
            topK=topK,
            entityKeys=entityKeys,
            forSql=forSql,
        )

    async def _fallbackLegacy(
        self,
        *,
        session: Any,
        user: Any,
        question: str,
        topK: int,
        entityKeys: Sequence[str] | None,
        reason: str,
    ) -> RetrievalResult:
        if self._legacy is None:
            return RetrievalResult(
                path=PATH_UNIFIED,
                outcome=OUTCOME_DEGRADED,
                evidence=(),
                incomplete=True,
                incompleteReason="unified_error",
                message=MESSAGE_INCOMPLETE,
                degradedReason=reason,
            )
        try:
            evidence = await self._legacy(
                session,
                user,
                query=question,
                topK=topK,
                entityKeys=list(entityKeys) if entityKeys else None,
            )
        except Exception as exc:  # noqa: BLE001
            return RetrievalResult(
                path=PATH_LEGACY,
                outcome=OUTCOME_DEGRADED,
                evidence=(),
                incomplete=True,
                incompleteReason="legacy_error",
                message=MESSAGE_INCOMPLETE,
                degradedReason=f"{reason}; legacy: {exc}",
            )
        return RetrievalResult(
            path=PATH_LEGACY,
            outcome=OUTCOME_LEGACY,
            evidence=tuple(evidence or ()),
            incomplete=True,
            incompleteReason="unified_error_fallback",
            degradedReason=reason,
        )


def mergeOutcome(existing: str, incoming: str) -> str:
    """取最严重信号（与 A01 ``_outcomeOf`` 同优先级）。"""
    return (
        incoming
        if OUTCOME_SEVERITY.get(incoming, -1) > OUTCOME_SEVERITY.get(existing, -1)
        else existing
    )


__all__ = [
    "LegacyRetrievalFn",
    "MESSAGE_EMPTY",
    "OUTCOME_BUDGET_EXHAUSTED",
    "OUTCOME_DEGRADED",
    "OUTCOME_DENIED",
    "OUTCOME_EMPTY",
    "OUTCOME_LEGACY",
    "OUTCOME_OK",
    "OUTCOME_PARTIAL",
    "OUTCOME_SEVERITY",
    "OUTCOME_TIMEOUT",
    "PATH_LEGACY",
    "PATH_UNIFIED",
    "RetrievalPort",
    "RetrievalResult",
    "RetrievalScopeUnresolvable",
    "TwoPhaseRetrievalCoordinator",
    "mergeOutcome",
]
