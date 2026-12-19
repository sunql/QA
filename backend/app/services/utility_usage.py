"""非 Chat 工具型 LLM 调用的统一计量口径（V1.4 D04.02 · V7）。

覆盖历史漏计链路（导入增强 / 质量规则 / 特征规则 / 研究 SQL 等）：
所有调用方共用 ``TokenUsageService.recordUsage``（会话账本），只在这里
统一处理「从响应提取 token / 按 model_name 反查 llm_config 算成本 / 标
cost_source」。

口径（与 chat / research 同源）：
- token 取 provider 响应自报值（camelCase 优先，兼容 snake_case 替身）；
- 成本走 ``UsageMixin.calculateCost``（与 chat 同一公式 + cache 折扣）；
- 查不到 ``llm_config`` ⇒ 成本 0 且 ``cost_source=unknown``（**不是** measured / 免费）；
- 零 token（provider 未上报 usage）⇒ 不落行（与 rag_qa / research 同口径），
  在差异台账里归入「未计量」，与「已计量但无单价（cost=0, unknown）」分开。
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import LlmConfig, SessionTokenUsage
from app.services.chat_usage import UsageMixin
from app.services.token_usage_service import (
    COST_SOURCE_MEASURED,
    COST_SOURCE_UNKNOWN,
    TokenUsageService,
)

logger = logging.getLogger(__name__)

LLM_CACHE_HIT_MULTIPLIER_KEY = "LLM_CACHE_HIT_MULTIPLIER"


def extractResponseUsage(
    response: Any,
) -> tuple[int, int, int | None, str | None]:
    """从 LLM 响应提取 ``(promptTokens, completionTokens, cachedTokens, modelName)``。

    兼容真实 ``LlmResponse``（camelCase）与测试替身（snake_case）；缺失一律 0/None。
    """
    promptTokens = int(
        getattr(response, "promptTokens", None)
        or getattr(response, "prompt_tokens", 0)
        or 0
    )
    completionTokens = int(
        getattr(response, "completionTokens", None)
        or getattr(response, "completion_tokens", 0)
        or 0
    )
    cachedRaw = getattr(response, "cachedTokens", None)
    if cachedRaw is None:
        cachedRaw = getattr(response, "cached_tokens", None)
    cachedTokens = int(cachedRaw) if cachedRaw is not None else None
    modelName = getattr(response, "modelName", None) or getattr(
        response, "model_name", None
    )
    return promptTokens, completionTokens, cachedTokens, (str(modelName) if modelName else None)


async def _findConfigByModelName(
    session: AsyncSession, modelName: str | None
) -> LlmConfig | None:
    if not modelName:
        return None
    result = await session.execute(
        select(LlmConfig).where(LlmConfig.model_name == modelName).limit(1)
    )
    return result.scalars().first()


async def _cacheHitMultiplier(session: AsyncSession, cachedTokens: int | None) -> float:
    if not cachedTokens or cachedTokens <= 0:
        return 0.0
    from app.services.nl2sql_service import _readFloatConfig

    try:
        return await _readFloatConfig(session, LLM_CACHE_HIT_MULTIPLIER_KEY, 0.0)
    except Exception:  # noqa: BLE001 —— 读配置失败按「命中免费」，不阻断记账
        logger.warning("读取 %s 失败，缓存命中按 0 计", LLM_CACHE_HIT_MULTIPLIER_KEY, exc_info=True)
        return 0.0


async def recordUtilityUsage(
    session: AsyncSession,
    *,
    sessionId: str,
    purpose: str,
    response: Any | None = None,
    config: Any | None = None,
    promptTokens: int | None = None,
    completionTokens: int | None = None,
    cachedTokens: int | None = None,
    modelName: str | None = None,
) -> SessionTokenUsage | None:
    """记录一次工具型 LLM 调用（写 ``session_token_usage``）。

    返回写入的行；零 token 跳过时返回 None（不写空行）。
    """
    if response is not None:
        rpt, rct, rcached, rmodel = extractResponseUsage(response)
        if promptTokens is None:
            promptTokens = rpt
        if completionTokens is None:
            completionTokens = rct
        if cachedTokens is None:
            cachedTokens = rcached
        if modelName is None:
            modelName = rmodel

    pt = int(promptTokens or 0)
    ct = int(completionTokens or 0)
    if pt + ct <= 0:
        logger.info(
            "工具型 LLM 用量跳过（provider 未上报 token）: purpose=%s session=%s",
            purpose,
            sessionId,
        )
        return None

    resolvedConfig = config
    if resolvedConfig is None:
        resolvedConfig = await _findConfigByModelName(session, modelName)
    if not modelName and resolvedConfig is not None:
        modelName = getattr(resolvedConfig, "model_name", None)

    if resolvedConfig is not None:
        multiplier = await _cacheHitMultiplier(session, cachedTokens)
        cost = UsageMixin.calculateCost(
            resolvedConfig,
            pt,
            ct,
            cachedTokens=cachedTokens,
            cacheHitMultiplier=multiplier,
        )
        costSource = COST_SOURCE_MEASURED
    else:
        cost = Decimal("0")
        costSource = COST_SOURCE_UNKNOWN
        if modelName:
            logger.warning(
                "工具型 LLM 计量未匹配到 llm_config，成本按 0 记且标 unknown: purpose=%s model=%s",
                purpose,
                modelName,
            )

    return await TokenUsageService().recordUsage(
        session,
        sessionId=sessionId,
        modelConfigId=getattr(resolvedConfig, "id", None),
        modelName=modelName,
        promptTokens=pt,
        completionTokens=ct,
        cost=cost,
        purpose=purpose,
        cost_source=costSource,
    )


__all__ = ["extractResponseUsage", "recordUtilityUsage"]
