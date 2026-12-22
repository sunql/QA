"""INT-04 · 应用问答生成（版本化证据检索 + 模型网关 + Token 计量）。

边界（与清单契约对齐）：
- 只能引用当前运行版本清单 ``knowledgeSnapshots`` 声明的快照条目
  （``loadSnapshotCitations`` 之后按问题相关度排序，不跨快照/不绕过版本）；
- 模型固定取清单 ``modelConfigs`` 的 ``modelConfigId`` —— 复用统一网关
  ``createClient``，不直接构造 provider 客户端；请求失败/无可用 key ⇒
  结构化 ``answerStatus``（``LLM_UNAVAILABLE`` / ``LLM_CALL_FAILED``），
  不编造答案、不写虚假 Token 行；
- 每次真实调用（含失败携带的部分用量）经 ``TokenUsageService.recordUsage``
  落 ``session_token_usage``（purpose=``ai_application_query``）；
- 写工具不参与问答：答案只基于只读查询结果与版本化条款证据。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ai_application_models import AiKnowledgeSnapshot
from app.domain.models import LlmConfig
from app.infrastructure.llm.base_client import LlmMessage
from app.infrastructure.llm.factory import createClient
from app.services.ai_application_resolution import ResolvedApplication
from app.services.chat_constants import USAGE_PURPOSE_AI_APPLICATION
from app.services.llm_retry_policy import consumedTokens
from app.services.token_usage_service import (
    COST_SOURCE_ESTIMATED,
    COST_SOURCE_MEASURED,
    TokenUsageService,
)

ANSWER_STATUS_OK = "OK"
ANSWER_STATUS_UNAVAILABLE = "LLM_UNAVAILABLE"
ANSWER_STATUS_CALL_FAILED = "LLM_CALL_FAILED"
ANSWER_STATUS_SKIPPED = "SKIPPED"
ANSWER_STATUS_MODEL_MISSING = "MODEL_NOT_FOUND"

MAX_ANSWER_TOKENS = 1024
MAX_CITATION_CHARS = 500
MAX_RESULT_CHARS = 6000
MAX_EVIDENCE_ITEMS = 5
_QUESTION_TOKEN_PATTERN = re.compile(r"[0-9A-Za-z_]+|[一-鿿]+")


def _questionTerms(question: str) -> set[str]:
    """问题关键词（英文词 + 中文二元组/单字），用于证据相关度排序。"""
    terms: set[str] = set()
    for token in _QUESTION_TOKEN_PATTERN.findall(question or ""):
        if token[0].isascii():
            terms.add(token.lower())
            continue
        if len(token) == 1:
            terms.add(token)
            continue
        for index in range(len(token) - 1):
            terms.add(token[index : index + 2])
    return terms


def rankEvidence(
    rows: list[AiKnowledgeSnapshot], question: str | None
) -> list[dict[str, Any]]:
    """按问题相关度排序快照条目（稳定排序：同分按 item_key）。"""
    terms = _questionTerms(question or "")
    ranked: list[dict[str, Any]] = []
    for row in rows:
        haystack = f"{row.item_key} {row.locator} {row.text}"
        lowered = haystack.lower()
        score = sum(1 for term in terms if term in lowered)
        ranked.append(
            {
                "citationId": row.item_key,
                "snapshotId": row.snapshot_id,
                "documentId": row.document_id,
                "versionId": row.version_id,
                "locator": row.locator,
                "text": row.text,
                "score": score,
            }
        )
    ranked.sort(key=lambda item: (-item["score"], item["citationId"]))
    return ranked


def _promptTemplate(resolved: ResolvedApplication) -> tuple[str | None, int | None, str]:
    items = resolved.manifest.get("promptTemplates", {}).get("items") or []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("content"), str):
            return (
                item.get("templateId"),
                item.get("version"),
                str(item["content"]),
            )
    return None, None, "你是只读应用问答助手：只依据提供的数据结果与条款证据作答，不执行任何写动作。"


def _resultSummary(result: dict[str, Any]) -> str:
    summaryKeys = (
        "kind",
        "status",
        "asOfDate",
        "period",
        "siteCode",
        "unit",
        "metricCode",
        "metricVersion",
        "overdueLines",
        "overdueQty",
        "overdueByUnit",
        "numerator",
        "denominator",
        "value",
        "displayText",
        "formula",
        "evidenceRows",
        "dataset",
        "datasetProvenance",
        "appKey",
        "versionNo",
    )
    summary: dict[str, Any] = {}
    for key in summaryKeys:
        if key in result:
            summary[key] = result[key]
    if isinstance(result.get("rows"), list):
        summary["rows"] = result["rows"]
    encoded = json.dumps(summary, ensure_ascii=False, default=str)
    if len(encoded) > MAX_RESULT_CHARS:
        encoded = encoded[:MAX_RESULT_CHARS] + "…（已截断）"
    return encoded


def buildAnswerMessages(
    resolved: ResolvedApplication,
    question: str,
    result: dict[str, Any],
    rankedEvidence: list[dict[str, Any]],
) -> tuple[list[LlmMessage], str | None, int | None]:
    templateId, templateVersion, templateContent = _promptTemplate(resolved)
    system = (
        f"{templateContent}\n"
        "请只依据下方查询结果与条款证据作答；不得编造数字、不得调用任何写工具或承诺执行写动作。"
    )
    evidenceLines = []
    for item in rankedEvidence[:MAX_EVIDENCE_ITEMS]:
        text = str(item.get("text") or "")[:MAX_CITATION_CHARS]
        evidenceLines.append(
            f"- [{item.get('citationId')}] {item.get('locator')}: {text}"
        )
    user = (
        f"问题：{question}\n"
        f"只读查询结果（JSON）：{_resultSummary(result)}\n"
        "条款证据：\n" + ("\n".join(evidenceLines) if evidenceLines else "（无）")
    )
    return [
        LlmMessage(role="system", content=system),
        LlmMessage(role="user", content=user),
    ], templateId, templateVersion


def _costOf(config: LlmConfig, promptTokens: int, completionTokens: int) -> Decimal:
    inputRate = Decimal(str(config.cost_per_1k_input or 0))
    outputRate = Decimal(str(config.cost_per_1k_output or 0))
    cost = (
        Decimal(promptTokens) * inputRate + Decimal(completionTokens) * outputRate
    ) / Decimal(1000)
    return cost.quantize(Decimal("0.000001"))


async def generateApplicationAnswer(
    session: AsyncSession,
    *,
    sessionId: str,
    resolved: ResolvedApplication,
    question: str | None,
    result: dict[str, Any],
    citationRows: list[AiKnowledgeSnapshot],
    llmFactory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """生成只读问答答案；模型不可用/调用失败时返回结构化状态（绝不抛异常）。"""
    ranked = rankEvidence(citationRows, question)
    retrieval = {
        "method": "knowledge_snapshot_keyword",
        "snapshotIds": list(resolved.citationSnapshotIds),
        "candidateCount": len(citationRows),
        "retrieved": [
            {
                "citationId": item["citationId"],
                "snapshotId": item["snapshotId"],
                "documentId": item["documentId"],
                "versionId": item["versionId"],
                "locator": item["locator"],
                "score": item["score"],
            }
            for item in ranked
        ],
    }
    base: dict[str, Any] = {
        "retrieval": retrieval,
        "templateId": None,
        "templateVersion": None,
        "modelConfigId": None,
        "modelName": None,
    }
    if not question or not question.strip():
        return {"answerStatus": ANSWER_STATUS_SKIPPED, "answer": None, **base}

    modelItems = resolved.manifest.get("modelConfigs", {}).get("items") or []
    modelConfigId = None
    for item in modelItems:
        if isinstance(item, dict) and isinstance(item.get("modelConfigId"), int):
            modelConfigId = item["modelConfigId"]
            break
    base["modelConfigId"] = modelConfigId
    config = (
        await session.get(LlmConfig, modelConfigId)
        if isinstance(modelConfigId, int)
        else None
    )
    if config is None or not config.is_active:
        return {
            "answerStatus": ANSWER_STATUS_MODEL_MISSING,
            "answer": None,
            "errorCode": "MODEL_NOT_FOUND",
            **base,
        }
    base["modelName"] = config.model_name
    messages, templateId, templateVersion = buildAnswerMessages(
        resolved, question, result, ranked
    )
    base["templateId"] = templateId
    base["templateVersion"] = templateVersion

    factory = llmFactory or createClient
    try:
        client = factory(config)
    except Exception:  # noqa: BLE001 - 网关构造失败 ⇒ 结构化不可用
        client = None
    if client is None:
        return {
            "answerStatus": ANSWER_STATUS_UNAVAILABLE,
            "answer": None,
            "errorCode": "LLM_UNAVAILABLE",
            **base,
        }

    try:
        response = await client.complete(
            messages,
            model=config.model_name,
            temperature=config.temperature,
            maxTokens=MAX_ANSWER_TOKENS,
        )
    except Exception as exc:  # noqa: BLE001 - LLM 调用失败必须结构化返回
        promptTokens, completionTokens = consumedTokens(exc)
        usageRecorded = False
        if promptTokens > 0 or completionTokens > 0:
            await TokenUsageService().recordUsage(
                session,
                sessionId=sessionId,
                modelConfigId=config.id,
                modelName=config.model_name,
                promptTokens=promptTokens,
                completionTokens=completionTokens,
                cost=_costOf(config, promptTokens, completionTokens),
                purpose=USAGE_PURPOSE_AI_APPLICATION,
                cost_source=COST_SOURCE_ESTIMATED,
            )
            usageRecorded = True
        return {
            "answerStatus": ANSWER_STATUS_CALL_FAILED,
            "answer": None,
            "errorCode": type(exc).__name__,
            "usageRecorded": usageRecorded,
            **base,
        }

    promptTokens = int(getattr(response, "promptTokens", 0) or 0)
    completionTokens = int(getattr(response, "completionTokens", 0) or 0)
    modelName = getattr(response, "modelName", None) or config.model_name
    cost = _costOf(config, promptTokens, completionTokens)
    await TokenUsageService().recordUsage(
        session,
        sessionId=sessionId,
        modelConfigId=config.id,
        modelName=modelName,
        promptTokens=promptTokens,
        completionTokens=completionTokens,
        cost=cost,
        purpose=USAGE_PURPOSE_AI_APPLICATION,
        cost_source=COST_SOURCE_MEASURED,
    )
    return {
        "answerStatus": ANSWER_STATUS_OK,
        "answer": str(getattr(response, "content", "") or ""),
        "usage": {
            "promptTokens": promptTokens,
            "completionTokens": completionTokens,
            "totalTokens": promptTokens + completionTokens,
            "cost": float(cost),
            "costSource": COST_SOURCE_MEASURED,
        },
        "usageRecorded": True,
        **base,
    }
