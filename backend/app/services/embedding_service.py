"""Embedding 服务：查询向量生成、历史查询存储、相似问法检索。

查询存储为 fire-and-forget：可预期的失败（LLM / Milvus / 网络）仅记录日志，不阻断问答主流程。
相似检索为显式动作：embedding / milvus 失败时向上抛领域异常（API 层转 4xx）。

性能说明：pymilvus 为同步 SDK，网络 I/O 通过 asyncio.to_thread 移出事件循环，
避免阻塞 FastAPI 异步请求处理。
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from typing import Any

import app.infrastructure.milvus_client as milvus
from pymilvus.exceptions import MilvusException

from app.domain.exceptions import DomainError, MilvusError
from app.domain.schemas import SimilarQuery
from app.services.messages_zh import MSG_VECTOR_SEARCH_FAILED
from app.services.vector_similarity import distanceToSimilarity
from app.infrastructure.llm.embedding_client import EmbeddingClient

logger = logging.getLogger(__name__)

_DEFAULT_TOP_K = 5


def _currentSessionId() -> str | None:
    """当前执行上下文里的会话 id（无上下文 ⇒ None）。"""
    try:
        from app.services.execution_context import currentExecutionContext

        context = currentExecutionContext()
        if context is not None and context.sessionId:
            return str(context.sessionId)
    except Exception:  # noqa: BLE001 —— 取不到上下文不阻断 embedding
        return None
    return None


async def _recordEmbeddingUsage(
    *,
    promptTokens: int,
    modelName: str | None,
    purpose: str,
    sessionId: str | None,
) -> None:
    """V1.4 D04.02 / V7：Embedding 调用统一计量（会话账本，best-effort）。

    - token 取 provider 响应 usage.prompt_tokens（未上报/旧 client ⇒ 0 ⇒ 不落行）；
    - embedding_provider 表无单价字段 ⇒ cost 恒 0 且 ``cost_source=unknown``
      （**不是** measured/免费；差异台账里单列「已计量但无单价」）；
    - 无显式 sessionId ⇒ 沿用执行上下文会话，否则用确定性合成键
      ``embedding:<purpose>``（与 contract-extract 等非会话路径同口径）；
    - 独立短命 session：不被调用方事务回滚牵连，失败只告警不阻断检索/入库。
    """
    if promptTokens <= 0:
        return
    effectiveSessionId = sessionId or _currentSessionId() or f"embedding:{purpose}"
    try:
        from app.infrastructure.database import getSessionFactory
        from app.services.token_usage_service import (
            COST_SOURCE_UNKNOWN,
            TokenUsageService,
        )

        async with getSessionFactory()() as session:
            await TokenUsageService().recordUsage(
                session,
                sessionId=effectiveSessionId,
                modelConfigId=None,
                modelName=modelName,
                promptTokens=int(promptTokens),
                completionTokens=0,
                cost=Decimal("0"),
                purpose=purpose,
                cost_source=COST_SOURCE_UNKNOWN,
            )
    except Exception:  # noqa: BLE001 —— 计量失败不阻断检索/向量化，但必须留痕
        logger.warning(
            "embedding 用量计量落库失败（best-effort）: purpose=%s session=%s model=%s",
            purpose,
            effectiveSessionId,
            modelName,
            exc_info=True,
        )


class EmbeddingService:
    """查询向量生成与相似检索门面。"""

    def __init__(self, *, client: EmbeddingClient | None = None) -> None:
        self._client = client  # 测试注入；否则延迟到首次使用

    async def _ensureClient(self) -> EmbeddingClient:
        """解析 embedding 客户端：注入的优先，否则走 provider 注册表（resolver 持有缓存）。

        resolver 返回的客户端归 resolver 所有（失效时由其关闭），故不缓存回
        self._client——close() 只关闭测试注入的客户端。
        """
        if self._client is not None:
            return self._client
        from app.infrastructure.llm.embedding_provider_factory import (
            getActiveEmbeddingClient,
        )

        return await getActiveEmbeddingClient()

    async def close(self) -> None:
        """释放注入的 embedding 客户端连接（幂等；未使用时 no-op）。

        resolver 解析的客户端由 embedding_provider_factory 失效时关闭。
        """
        if self._client is None:
            return
        client = self._client
        self._client = None
        await client.close()

    async def generateEmbedding(
        self,
        text: str,
        *,
        purpose: str = "embedding_generate",
        sessionId: str | None = None,
    ) -> list[float]:
        """为单条文本生成向量（返回新列表，不改动客户端内部数据）。

        V1.4 D04.02：所有未单独计量的 embedding 调用经此自动落会话账本
        （``purpose`` 标识入口；``embedWithUsage`` 不带 purpose 时仍不落行，
        供 wiki 等自行落独立账本的调用方使用 ⇒ 不会双计）。
        """
        vectors, _promptTokens, _modelName = await self.embedWithUsage(
            [text], purpose=purpose, sessionId=sessionId
        )
        return list(vectors[0])

    async def embedWithUsage(
        self,
        texts: list[str],
        *,
        purpose: str | None = None,
        sessionId: str | None = None,
    ) -> tuple[list[list[float]], int, str | None]:
        """批量生成向量 + ``(向量, prompt_tokens, 模型名)`` 计量三元组。

        门面版 embedWithUsage：client 层支持 usage 的直接透传；旧 client
        （或测试注入的替身）没有该方法时回退逐条 embed，token 记 0——
        计量侧宁可 0 也不编造。模型名供 wiki_token_usage 落库。

        ``purpose`` 非空 ⇒ 自动写会话账本（V1.4 D04.02）；为空 ⇒ 调用方自行
        计量（wiki_token_usage / wiki_vector_service 等，避免双计）。
        """
        client = await self._ensureClient()
        if hasattr(type(client), "embedWithUsage"):
            vectors, promptTokens = await client.embedWithUsage(texts)
            modelName = getattr(client, "modelName", None)
        else:
            raw = await client.embed(texts)
            vectors, promptTokens, modelName = [list(v) for v in raw], 0, getattr(
                client, "modelName", None
            )
        if purpose:
            await _recordEmbeddingUsage(
                promptTokens=promptTokens,
                modelName=modelName,
                purpose=purpose,
                sessionId=sessionId,
            )
        return vectors, promptTokens, modelName

    async def storeQueryEmbedding(
        self,
        *,
        sessionId: str,
        question: str,
        sql: str,
        datasourceId: int | None = None,
    ) -> None:
        """存储一条历史查询向量。fire-and-forget：可预期失败仅记录日志，不向上抛。

        捕获所有 DomainError（含 resolver 维度守卫 ConfigError）：embedding 配置错误
        只影响向量存储，不应以未处理异常逃逸到后台任务日志。
        """
        try:
            vectors, _promptTokens, _modelName = await self.embedWithUsage(
                [question], purpose="query_embedding_store", sessionId=sessionId
            )
            await asyncio.to_thread(
                milvus.insertQueryEmbedding,
                sessionId=sessionId,
                question=question,
                sql=sql,
                embedding=vectors[0],
                datasourceId=datasourceId,
            )
        except (DomainError, MilvusException, OSError) as exc:
            logger.warning("历史查询向量存储失败 session=%s: %s", sessionId, exc, exc_info=True)

    async def searchSimilarQueries(
        self,
        question: str,
        *,
        topK: int = _DEFAULT_TOP_K,
        datasourceId: int | None = None,
    ) -> list[SimilarQuery]:
        """检索与问题语义最相似的历史查询，按相似度从高到低返回。"""
        vectors, _promptTokens, _modelName = await self.embedWithUsage(
            [question], purpose="query_embedding_search"
        )
        try:
            hits = await asyncio.to_thread(
                milvus.searchQueryEmbedding, vectors[0], topK=topK, datasourceId=datasourceId
            )
        except (MilvusException, OSError) as exc:
            raise MilvusError(MSG_VECTOR_SEARCH_FAILED, detail=str(exc)) from exc
        return [
            SimilarQuery(
                question=h["question"],
                sql=h.get("sql"),
                similarity=distanceToSimilarity(h["distance"]),
                session_id=h.get("session_id"),
            )
            for h in hits
        ]
