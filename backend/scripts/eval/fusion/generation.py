"""V1.5 INT-03 生成层：**真实模型**跑四模式并产出**逐结论引用**。

## 这一层补的是 A05 的缺口

A05 的四模式运行器只验**数据路径**（真实 PG + 只读守卫 + 冻结 SQL），
**没有生成、没有引用**。任务书明确：「数据层通过不能替代生成和引用验收」。

本模块把「生成 + 引用」接到**生产接缝**上：

| 环节 | 生产接缝 | 替换的部分（**如实登记**） |
|---|---|---|
| 模型解析 | ``llm_config`` + :func:`app.services.model_gateway.sensitivity.assertAuthorizedForControlledData` | 无 |
| 受控数据名单闸 | ``system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`` | 无 |
| 文档依据（制度原件） | :func:`app.services.chat_document_context.buildDocumentContextResult` | **向量召回**（B/C 线范围）替换为确定性检索替身，其余闸门全是生产码 |
| 答案 prompt 装配 | :func:`app.services.chat_document_context.answerPromptSection` | 评测输出格式段（本模块追加） |
| 模型调用 | :func:`app.infrastructure.llm.factory.createClient` + ``BaseLlmClient.complete`` | 无（真实模型） |
| Token 计量 | :class:`app.services.token_usage_service.TokenUsageService` | 无 |

## 输出契约

产出 **A04 评分器可直接消费**的结果行::

    {"case_id", "mode", "attempt", "decision", "values", "citations", "text"}

- ``values``：从答案的「数据结果」段解析（标签 → 指标），**解析不到即失败**
  （不按 0 处理）；
- ``citations``：从答案的「引用」段解析（必须落在该题允许锚点内，由评分器判定）。

## 纪律

- **不代签**：本模块只跑、只记录；业务批准口径由 A04 负责；
- **模型不可用 ⇒ 显式失败**：不静默降级为「通过」；
- **受控数据名单 fail-closed**：模型不在名单内 ⇒ 抛错，不调用。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import LlmConfig
from app.infrastructure.llm.base_client import BaseLlmClient, LlmMessage
from app.services.chat_document_context import answerPromptSection
from app.services.model_gateway.sensitivity import (
    isAuthorizedForControlledData,
    isInternalModel,
    resolveControlledModelAllowlist,
)
from app.services.prompts_zh import PROMPT_ANSWER_SYSTEM
from scripts.eval.fusion.v15_samples import METRIC_LABELS

__all__ = [
    "GenerationError",
    "ModelNotAllowedError",
    "ModelResolutionError",
    "ModelBinding",
    "AnswerRequest",
    "AnswerOutcome",
    "resolveModelBinding",
    "buildAnswerMessages",
    "generateAnswer",
    "parseCitations",
    "parseValues",
    "alignValues",
    "EVAL_OUTPUT_FORMAT",
]

#: 评测追加的**输出格式契约**（生产 system prompt 之上的一小段）。
EVAL_OUTPUT_FORMAT = (
    "\n\n【输出格式（必须严格遵守，缺项视为作答不完整）】\n"
    "1. 先用自然语言给出结论（不要输出 SQL）；\n"
    "2. 再输出一段以「【数据结果】」开头的段落，每行形如「标签=数值 单位」，"
    "标签只能取自下方给出的标签；\n"
    "3. 再输出一段以「【引用】」开头的段落，每行一个引用编号，"
    "只能取自下方给出的可用引用；\n"
    "4. 数值必须与查询结果一致，**不得**用文档改写数值。"
)


class GenerationError(RuntimeError):
    """生成层失败（模型不可用 / 调用失败 / 输出不可解析）。"""


class ModelResolutionError(GenerationError):
    """模型无法解析（不存在 / 停用 / 无密钥）。"""


class ModelNotAllowedError(GenerationError):
    """模型未被授权处理受控数据（名单闸 fail-closed）。"""


@dataclass(frozen=True)
class ModelBinding:
    """一次运行实际使用的模型（**记录实际值**，不记意图）。"""

    modelRef: str
    configId: int
    provider: str
    endpoint: str
    modelName: str
    isInternal: bool
    allowedForControlledData: bool

    def toDict(self) -> dict[str, Any]:
        return {
            "model_ref": self.modelRef,
            "config_id": self.configId,
            "provider": self.provider,
            "endpoint": self.endpoint,
            "model_name": self.modelName,
            "is_internal": self.isInternal,
            "allowed_for_controlled_data": self.allowedForControlledData,
        }


@dataclass(frozen=True)
class AnswerRequest:
    """一次生成请求（题面 + 数据结果 + 文档依据）。"""

    sampleId: str
    mode: str
    question: str
    dataSummary: str
    documentContext: str | None
    identityRef: str
    allowedCitations: tuple[str, ...]
    metricLabels: tuple[tuple[str, str], ...] = ()

    def toDict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sampleId,
            "mode": self.mode,
            "question": self.question,
            "identity_ref": self.identityRef,
            "allowed_citations": list(self.allowedCitations),
        }


@dataclass(frozen=True)
class AnswerOutcome:
    """一次生成的结果（不可变）。"""

    sampleId: str
    mode: str
    modelRef: str
    text: str
    citations: tuple[str, ...]
    values: tuple[dict[str, Any], ...]
    promptTokens: int
    completionTokens: int
    latencyMs: int
    attempts: int
    status: str
    error: str = ""
    documentContextInjected: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def toResultRow(self, *, attempt: int = 1) -> dict[str, Any]:
        """转成 A04 评分契约的结果行。"""
        return {
            "case_id": self.sampleId,
            "mode": self.mode,
            "attempt": attempt,
            "decision": "answer" if self.status == "OK" else "deny",
            "values": [dict(value) for value in self.values],
            "citations": list(self.citations),
            "text": self.text,
        }


async def resolveModelBinding(
    session: AsyncSession, modelRef: str
) -> ModelBinding:
    """按模型名解析**实际**模型配置，并过**受控数据名单闸**。

    Raises:
        ModelResolutionError: 模型不存在 / 停用。
        ModelNotAllowedError: 模型未被授权处理受控数据（fail-closed）。
    """
    ref = (modelRef or "").strip()
    if not ref:
        raise ModelResolutionError("未指定模型引用")
    config = (
        await session.execute(select(LlmConfig).where(LlmConfig.model_name == ref))
    ).scalar_one_or_none()
    if config is None:
        raise ModelResolutionError(f"模型未登记：{ref}")
    if not config.is_active:
        raise ModelResolutionError(f"模型已停用：{ref}")
    allowlist = await resolveControlledModelAllowlist(session)
    allowed = isAuthorizedForControlledData(config, allowlist=allowlist)
    binding = ModelBinding(
        modelRef=ref,
        configId=int(config.id),
        provider=str(config.provider),
        endpoint=str(config.api_endpoint or ""),
        modelName=str(config.model_name),
        isInternal=isInternalModel(config),
        allowedForControlledData=allowed,
    )
    if not allowed:
        raise ModelNotAllowedError(
            f"模型未获授权处理受控数据：{ref}（受控数据模型名单闸 fail-closed）"
        )
    return binding


def _dataBlock(request: AnswerRequest) -> str:
    """查询结果块（**数据优先**：文档不得改写这里的数值）。"""
    return (
        "【查询结果】\n"
        f"{request.dataSummary}\n"
        "【可用引用】\n"
        + ("\n".join(request.allowedCitations) if request.allowedCitations else "（无）")
        + "\n【可用标签】\n"
        + ("\n".join(label for _metric, label in request.metricLabels) or "（无）")
    )


def buildAnswerMessages(request: AnswerRequest) -> list[LlmMessage]:
    """装配答案消息（**文档依据块用生产函数**）。

    关闭态（``documentContext=None``）⇒ prompt 里**没有**任何文档依据段
    ⇒ 与 00 模式的 prompt 结构一致（模式位只控制这一段的有无）。
    """
    system = PROMPT_ANSWER_SYSTEM + EVAL_OUTPUT_FORMAT
    user = (
        f"问题：{request.question}\n\n"
        f"{_dataBlock(request)}"
        + answerPromptSection(request.documentContext)
    )
    return [
        LlmMessage(role="system", content=system),
        LlmMessage(role="user", content=user),
    ]


_CITATION_SECTION_RE = re.compile(r"【引用】(.*)", re.DOTALL)
_VALUE_SECTION_RE = re.compile(r"【数据结果】(.*?)(?=【引用】|$)", re.DOTALL)
_NUMBER_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


def parseCitations(text: str) -> tuple[str, ...]:
    """从答案里解析引用（``【引用】`` 段；去重、保序）。

    解析不到 ⇒ 返回空元组（**由评分器判 INCOMPLETE_CITATION**，不在此判失败）。
    """
    match = _CITATION_SECTION_RE.search(text or "")
    if match is None:
        return ()
    body = match.group(1)
    found: list[str] = []
    for rawLine in body.splitlines():
        line = rawLine.strip()
        if not line:
            continue
        for part in re.split(r"[,，、;；\s]+", line):
            ref = part.strip().strip("。．.；;")
            if ref and ref not in found:
                found.append(ref)
    return tuple(found)


def parseValues(
    text: str, metricLabels: tuple[tuple[str, str], ...]
) -> tuple[dict[str, Any], ...]:
    """从答案里解析数值（``【数据结果】`` 段的「标签=数值」）。

    ⚠️ 解析不到的指标**不写入**结果（⇒ 评分器按「缺指标」判 FAIL），
    **绝不按 0 填补**（unknown ≠ 0）。
    """
    match = _VALUE_SECTION_RE.search(text or "")
    if match is None:
        return ()
    body = match.group(1)
    values: list[dict[str, Any]] = []
    for metric, label in metricLabels:
        pattern = re.compile(
            re.escape(label)
            + r"\s*[=＝:：]\s*(-?\d+(?:\.\d+)?)\s*([^\s，,；;、]*)"
        )
        found = None
        for candidate in pattern.finditer(body):
            found = candidate  # 取**最后一次**出现（模型自我修正后的口径）
        if found is None:
            continue
        values.append(
            {
                "metric": metric,
                "value": float(found.group(1))
                if "." in found.group(1)
                else int(found.group(1)),
                "unit": found.group(2) or "",
                "granularity": "",
            }
        )
    return tuple(values)


def alignValues(
    values: tuple[dict[str, Any], ...], expectedRows: list[dict[str, Any]]
) -> tuple[dict[str, Any], ...]:
    """把解析出的数值与**期望行的单位/粒度**对齐。

    A04 评分器逐项比对 ``unit`` / ``granularity``；模型只负责给数值与单位，
    **粒度是问题属性**（由题面决定）⇒ 这里按期望行回填。

    ⚠️ 只回填**元数据**，**不改数值** ⇒ 数值不符仍会被评分器判 VALUE_MISMATCH。
    """
    byMetric = {str(row.get("metric")): row for row in expectedRows if isinstance(row, dict)}
    aligned: list[dict[str, Any]] = []
    for value in values:
        metric = str(value.get("metric"))
        expected = byMetric.get(metric, {})
        aligned.append(
            {
                **value,
                "unit": str(value.get("unit") or expected.get("unit") or ""),
                "granularity": str(expected.get("granularity") or ""),
            }
        )
    return tuple(aligned)


async def generateAnswer(
    client: BaseLlmClient,
    request: AnswerRequest,
    binding: ModelBinding,
    *,
    maxTokens: int = 1024,
    timeoutSeconds: float = 180.0,
) -> AnswerOutcome:
    """调用**真实模型**生成答案（一次调用；失败即失败，不静默降级）。

    ``timeoutSeconds`` 由调用方用 ``asyncio.wait_for`` 兜底；这里只负责
    记录耗时与用量。
    """
    messages = buildAnswerMessages(request)
    started = time.monotonic()
    try:
        response = await client.complete(
            messages, model=binding.modelName, maxTokens=maxTokens
        )
    except Exception as exc:  # noqa: BLE001 - 模型失败 ⇒ 显式失败
        latency = int((time.monotonic() - started) * 1000)
        return AnswerOutcome(
            sampleId=request.sampleId,
            mode=request.mode,
            modelRef=binding.modelRef,
            text="",
            citations=(),
            values=(),
            promptTokens=0,
            completionTokens=0,
            latencyMs=latency,
            attempts=1,
            status="ERROR",
            error=f"{type(exc).__name__}: {exc}",
            documentContextInjected=bool(request.documentContext),
        )
    latency = int((time.monotonic() - started) * 1000)
    text = response.content or ""
    values = parseValues(text, request.metricLabels)
    return AnswerOutcome(
        sampleId=request.sampleId,
        mode=request.mode,
        modelRef=binding.modelRef,
        text=text,
        citations=parseCitations(text),
        values=values,
        promptTokens=int(response.promptTokens),
        completionTokens=int(response.completionTokens),
        latencyMs=latency,
        attempts=1,
        status="OK",
        documentContextInjected=bool(request.documentContext),
    )


def metricLabelsFor(expectedRows: list[dict[str, Any]]) -> tuple[tuple[str, str], ...]:
    """期望行 ⇒ (指标, 中文标签) 列表（标签缺失 ⇒ 该指标不参与解析）。"""
    pairs: list[tuple[str, str]] = []
    for row in expectedRows:
        metric = str(row.get("metric") or "")
        if not metric:
            continue
        label = METRIC_LABELS.get(metric)
        if label:
            pairs.append((metric, label))
    return tuple(pairs)
