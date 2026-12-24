"""ONT-08 · 效果基线的**装配**（从库里取候选 ⇒ 与真值对照 ⇒ 出数字）。

与纯逻辑模块的分工
------------------
- ``modeling_evaluation``：**纯计算**（候选 + 真值 ⇒ 指标）⇒ 不触库、可单测。
- **本模块**：**触库那一层**（按范围取候选 ⇒ 交给上面算 ⇒ 取运行耗时）。

数字的口径（**全部可复算**）
---------------------------
- **推荐数 / 正确数 / 遗漏数 / 误判数**：见 ``modeling_evaluation`` 的口径定义。
- **采纳率**：``(接受 + 修改 + 合并) / 已决数``；**无人评审 ⇒ ``None``**
  （不是 0 —— 0 会被误读成「全被拒」）。
- **耗时**：该范围**最近一次成功运行**的 ``elapsed_ms``（毫秒）。

⚠️ **不虚设**：本模块**不写死任何数字**；候选为空 ⇒ 数字全是 0 / ``None``，
那是**真实结果**（说明该范围还没跑过），不是「凑出来的好看」。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ontology_modeling_models import ModelingCandidate, ModelingRun
from app.services.ontology_modeling.modeling_evaluation import (
    BaselineMetrics,
    OntologyTruthSet,
    evaluateCandidates,
)
from app.services.ontology_modeling.modeling_truth import PROCUREMENT_TRUTH


async def resolveScopeKey(
    session: AsyncSession, *, scopeKey: str | None
) -> str | None:
    """定范围键。

    - 显式给了 ``scopeKey`` ⇒ 用它。
    - 没给 ⇒ 取**最近一次运行**的范围键（``None`` ⇒ 一条运行都没有）。
    """
    if scopeKey:
        return scopeKey
    row = (
        await session.execute(
            select(ModelingRun.scope_key).order_by(ModelingRun.id.desc()).limit(1)
        )
    ).scalars().first()
    return row


async def buildBaseline(
    session: AsyncSession,
    *,
    scopeKey: str | None = None,
    truth: OntologyTruthSet = PROCUREMENT_TRUTH,
) -> BaselineMetrics:
    """算一次效果基线（**候选 vs 真值**）。

    Args:
        session: 数据库会话。
        scopeKey: 范围键（``None`` ⇒ 最近一次运行的范围）。
        truth: 真值集（默认采购三表真值）。

    Returns:
        基线指标（**全部数字可复算**；范围为空 ⇒ 推荐 0 / 采纳率 ``None``）。
    """
    resolvedKey = await resolveScopeKey(session, scopeKey=scopeKey)
    if resolvedKey is None:
        return evaluateCandidates([], truth)
    candidates = (
        (
            await session.execute(
                select(ModelingCandidate)
                .where(ModelingCandidate.scope_key == resolvedKey)
                .order_by(ModelingCandidate.id)
            )
        )
        .scalars()
        .all()
    )
    elapsed = await _elapsedOfLatestRun(session, scopeKey=resolvedKey)
    return evaluateCandidates(list(candidates), truth, elapsedMs=elapsed)


async def _elapsedOfLatestRun(
    session: AsyncSession, *, scopeKey: str
) -> int:
    """该范围**最近一次成功运行**的耗时（毫秒）。

    ⚠️ 只取 ``SUCCEEDED`` ⇒ 失败运行的耗时不代表「建模花了多久」。
    """
    row = (
        await session.execute(
            select(ModelingRun.elapsed_ms)
            .where(
                ModelingRun.scope_key == scopeKey,
                ModelingRun.status == "SUCCEEDED",
            )
            .order_by(ModelingRun.id.desc())
            .limit(1)
        )
    ).scalars().first()
    return int(row or 0)


__all__ = [
    "buildBaseline",
    "resolveScopeKey",
]
