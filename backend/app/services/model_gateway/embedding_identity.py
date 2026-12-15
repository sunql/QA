"""Embedding 模型身份与索引批次绑定（P1-07.T06）。

## 问题

「Embedding 换版不混用向量」此前**不可判定**：

- ``document_index_run.model_id`` 记的是 **env 里的默认模型名**
  （``getSettings().embeddingModel``），**不是**真正建向量时用的模型
  ⇒ 索引行**无法判定自己属于哪个模型**；
- 全仓没有任何 embedding **版本**概念，也没有任何读取侧的比对；
- Milvus v2 行上只有 ``index_run_id``，向量本身不带模型/维度字段。

⇒ 换一个**同维度**的 embedding 模型（如 bge-m3 → nomic），旧索引与新查询会
被静默混用，检索结果质量崩坏且**无任何报错**。

## 口径

「Embedding 模型身份」= ``(provider_type, model_name, dimension)``：

- **当前身份**：``embedding_provider`` 表里 ``is_active`` 的那一行
  （单活互斥，见 ``uq_embedding_provider_active``）；没有激活行 ⇒ 回退 env
  默认（``EMBEDDING_MODEL`` / ``EMBEDDING_DIMENSION``），与
  ``embedding_provider_factory`` 的回退链一致。
- **批次身份**：``document_index_run.embedding_model`` /
  ``embedding_dimension``（迁移 0214，写入侧记**实际** provider 的模型名）。

**判定依据落在数据上**（DB 行），不靠运行时猜测。

## 兼容口径（存量 run）

存量 run 的新列为 NULL ⇒ 身份**未知**。按既定口径：**放行但记账**
（``UNKNOWN``）——直接拒绝会让全部存量索引在换版前就消失（生产上是检索
全灭），比"混用"更糟。重建债登记在 ``Harness/changes/2026-12-15-p1-07-batch2/``
的交接清单里：重建后身份落库 ⇒ 换版即自动隔离。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_index_models import DocumentIndexRun
from app.domain.models import EmbeddingProvider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingIdentity:
    """Embedding 模型身份（不可变）。"""

    providerType: str
    modelName: str
    dimension: int | None = None

    def describe(self) -> str:
        """人类可读摘要（日志用）。"""
        dim = "?" if self.dimension is None else str(self.dimension)
        return f"{self.providerType}/{self.modelName}@{dim}"


@dataclass(frozen=True)
class EmbeddingCompatibility:
    """批次与当前身份的兼容性判定结果。"""

    isCompatible: bool
    reason: str
    runModel: str | None = None
    currentModel: str | None = None


async def resolveCurrentEmbeddingIdentity(
    session: AsyncSession,
) -> EmbeddingIdentity:
    """解析**当前**生效的 embedding 模型身份。

    来源优先级：``embedding_provider`` 的激活行 → env 默认（无激活行 / 读库失败）。
    与 ``embedding_provider_factory`` 的回退链同款语义。
    """
    try:
        stmt = (
            select(EmbeddingProvider)
            .where(EmbeddingProvider.is_active.is_(True))
            .limit(1)
        )
        # SAVEPOINT：读失败只回滚**本段**。
        # ⚠️ PG 里事务内一次语句报错会让**整个事务**进入 aborted 状态 ⇒
        # 若直接 try/except 后继续用同一个 session，后续语句会连环报
        # "current transaction is aborted"。嵌套事务把影响限制在读这一段。
        async with session.begin_nested():
            provider = (await session.execute(stmt)).scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001 - 读不到激活行 ⇒ 回退 env
        logger.warning("解析激活 embedding provider 失败，回退环境变量默认: %s", exc)
        provider = None
    if provider is not None:
        return EmbeddingIdentity(
            providerType=provider.provider_type,
            modelName=provider.model_name,
            dimension=provider.dimension,
        )
    from app.config import getSettings

    settings = getSettings()
    return EmbeddingIdentity(
        providerType="env",
        modelName=settings.embeddingModel,
        dimension=settings.embeddingDimension,
    )


def embeddingIdentityOfRun(run: Any) -> EmbeddingIdentity | None:
    """批次行记录的身份；**未记录**（NULL）⇒ 返回 None（身份未知）。"""
    model = getattr(run, "embedding_model", None)
    if not model:
        return None
    return EmbeddingIdentity(
        providerType="index_run",
        modelName=str(model),
        dimension=getattr(run, "embedding_dimension", None),
    )


def checkRunEmbeddingCompatibility(
    run: Any,
    current: EmbeddingIdentity,
) -> EmbeddingCompatibility:
    """判定某个索引批次能否与当前 embedding 模型混用检索。

    - 批次未记录身份（NULL）⇒ **兼容**（口径：未知身份放行并记账，见模块说明）。
    - 模型名不同 ⇒ **不兼容**（换版 ⇒ 旧索引不得混用）。
    - 模型名相同但维度已知且不同 ⇒ **不兼容**（向量空间不同）。
    """
    recorded = embeddingIdentityOfRun(run)
    if recorded is None:
        return EmbeddingCompatibility(
            isCompatible=True,
            reason="legacy-unknown-identity",
            runModel=None,
            currentModel=current.modelName,
        )
    if recorded.modelName != current.modelName:
        return EmbeddingCompatibility(
            isCompatible=False,
            reason="model-mismatch",
            runModel=recorded.modelName,
            currentModel=current.modelName,
        )
    if (
        recorded.dimension is not None
        and current.dimension is not None
        and recorded.dimension != current.dimension
    ):
        return EmbeddingCompatibility(
            isCompatible=False,
            reason="dimension-mismatch",
            runModel=recorded.modelName,
            currentModel=current.modelName,
        )
    return EmbeddingCompatibility(
        isCompatible=True,
        reason="match",
        runModel=recorded.modelName,
        currentModel=current.modelName,
    )


async def resolveCompatibleIndexRuns(
    session: AsyncSession,
    runIds: Iterable[int],
) -> dict[int, EmbeddingCompatibility]:
    """批量判定若干索引批次与当前 embedding 身份的兼容性。

    读不到批次行 ⇒ 判为**不兼容**（fail-closed：身份不可知 ≠ 身份一致）。
    """
    wanted = {int(r) for r in runIds}
    if not wanted:
        return {}
    current = await resolveCurrentEmbeddingIdentity(session)
    stmt = select(DocumentIndexRun).where(DocumentIndexRun.id.in_(wanted))
    runs = list((await session.execute(stmt)).scalars().all())
    result: dict[int, EmbeddingCompatibility] = {}
    for run in runs:
        result[int(run.id)] = checkRunEmbeddingCompatibility(run, current)
    for missing in wanted - set(result):
        result[missing] = EmbeddingCompatibility(
            isCompatible=False,
            reason="index-run-missing",
            runModel=None,
            currentModel=current.modelName,
        )
    return result
