"""OpenAI 兼容客户端。

同时覆盖 OpenAI、Azure OpenAI、国内 OpenAI 兼容代理（DeepSeek/通义/Qwen 等）。
三者均通过 openai SDK 调用，仅初始化参数不同：
- OpenAI / 代理：AsyncOpenAI(api_key, base_url?)
- Azure：AsyncAzureOpenAI(api_key, azure_endpoint, api_version)
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from app.config import getSettings
from app.domain.enums import ProviderType
from app.domain.error_messages import (
    MSG_AZURE_OPENAI_MISSING_ENDPOINT,
    MSG_AZURE_OPENAI_MISSING_ENDPOINT_DETAIL,
    MSG_LLM_CALL_FAILED,
    MSG_LLM_STREAM_FAILED,
)
from app.domain.exceptions import LlmClientError
from app.infrastructure.llm.base_client import (
    BaseLlmClient,
    LlmMessage,
    LlmResponse,
    LlmResponseWithTools,
    StreamChunk,
    ToolCall,
)
from app.infrastructure.llm.concurrency import acquire_llm_concurrency
from app.infrastructure.llm.transient_retry import (
    SDK_INTERNAL_MAX_RETRIES,
    TOTAL_ATTEMPT_BUDGET,
    callWithBoundedRetry,
)
from app.infrastructure.security.redaction import redactSecrets

logger = logging.getLogger(__name__)


def _readCachedTokens(usage: Any) -> int | None:
    """从 OpenAI 协议 usage 读 DeepSeek prompt cache 命中 token 数。

    OpenAI 2024 标准：usage.prompt_tokens_details.cached_tokens。
    DeepSeek 兼容此格式（实测 prompt_tokens_details.cached_tokens 非零 = 命中）。

    字段缺失或为 None → 返回 None（视作未命中，全额计费）。值是 0 → 返回 0
    （与 None 区分：0 = 字段存在但确实没命中；None = 字段缺失/不支持）。
    """
    if usage is None:
        return None
    details = getattr(usage, "prompt_tokens_details", None)
    if details is None:
        return None
    cached = getattr(details, "cached_tokens", None)
    if cached is None:
        return None
    return cached or 0


class OpenAiClient(BaseLlmClient):
    """OpenAI / Azure / 兼容代理统一客户端。"""

    def __init__(
        self,
        config: Any,
        *,
        apiKey: str,
        provider: ProviderType = ProviderType.OPENAI,
        client: Any | None = None,
    ) -> None:
        self._config = config
        self._provider = provider
        # 快照标量属性：客户端被 createClient 按 config_id 跨请求缓存复用，而 config 是
        # ORM 实例。若前一请求会话以回滚结束（getDb 的 except: rollback），该 config 会
        # 过期且脱离，调用期再懒加载会抛 DetachedInstanceError（被包装为通用"服务内部
        # 错误"）。故在构造时固化 model_name/api_endpoint，调用期不再触碰 ORM。
        self._modelName = getattr(config, "model_name", None)
        self._apiEndpoint = getattr(config, "api_endpoint", None)
        # 关闭推理模型思维链（llm_config.disable_thinking）。固化在构造期，与
        # model_name/api_endpoint 同理（客户端按 config_id 跨请求缓存）。
        # getattr 兜底：旧配置对象（测试替身/历史缓存）无该属性时按「不关闭」处理。
        self._disableThinking = bool(getattr(config, "disable_thinking", False))
        # P1-07.T07：留存明文 key **仅用于错误路径脱敏**（不写日志、不序列化）。
        # 上游异常原文可能带请求 URL（凭据写进 endpoint userinfo / query 时），
        # 而 detail 会回传前端 ⇒ 出错前先抹一遍。
        self._apiKey = apiKey or ""
        # client 可注入以利测试；否则按 provider 构造真实 SDK 客户端
        self._client = client if client is not None else self._buildRealClient(apiKey)

    def _redact(self, text: str) -> str:
        """错误路径脱敏：抹掉明文密钥与 URL 里的凭据。"""
        return redactSecrets(text, self._apiKey)

    def _applyThinkingPolicy(self, payload: dict[str, Any]) -> None:
        """按 disable_thinking 注入关闭思考的 extra_body。

        推理模型（MiniMax-M3）把 91.3% 的 token 花在 <think> 思维链上
        （实测 think 5829 / JSON 558 tokens），挤爆 NL2SQL 计划阶段 2048 的
        预算 ⇒ 回复被截断在 JSON 之前 ⇒ chat 报 400。关闭后实测同 prompt
        只需 509~907 tokens（省 86-92%）。

        两个易错点：
        - **必须用 extra_body**：openai SDK 不认顶层 `thinking` kwarg
          （直传报 unexpected keyword argument），extra_body 是官方透传方式。
        - **不得覆盖调用方的 extra_body**：调用方可能自带 reasoning_split
          （官方文档：M2.7 不传它可能返回空响应）。故做 merge 而非赋值，
          且调用方显式给了 thinking 时以调用方为准。
        """
        if not self._disableThinking:
            return
        extra = payload.get("extra_body")
        if not isinstance(extra, dict):
            extra = {}
        if "thinking" not in extra:
            extra["thinking"] = {"type": "disabled"}
        payload["extra_body"] = extra

    def _buildRealClient(self, apiKey: str) -> Any:
        from openai import AsyncAzureOpenAI, AsyncOpenAI

        from app.infrastructure.llm.http_client import buildHttpClient

        # 注入 trust_env=False 的 httpx client：绕过 macOS 系统代理（127.0.0.1:12450）
        # 劫持，否则 OpenAI/DeepSeek/Ollama 等调用会间歇性 502（见 http_client.py）。
        #
        # ⚠️ P1-07 · D04.03：``max_retries=0`` —— SDK 内部重试层必须关闭，
        # 否则与客户端层/应用层重试**叠乘**（此前 3 × 2 = 6 次真实 HTTP 调用）。
        # 超时显式给出（此前用 SDK 默认 read=600s ⇒ 挂死的 provider 能占住连接
        # 10 分钟）。总预算 SSOT 见 ``transient_retry.TOTAL_ATTEMPT_BUDGET``。
        settings = getSettings()
        common: dict[str, Any] = {
            "http_client": buildHttpClient(),
            "max_retries": SDK_INTERNAL_MAX_RETRIES,
            "timeout": getattr(settings, "llmRequestTimeoutSeconds", 120.0),
        }
        if self._provider == ProviderType.AZURE_OPENAI:
            endpoint = self._apiEndpoint or settings.azureOpenaiEndpoint
            if not endpoint:
                raise LlmClientError(
                    MSG_AZURE_OPENAI_MISSING_ENDPOINT,
                    provider=self._provider.value,
                    detail=MSG_AZURE_OPENAI_MISSING_ENDPOINT_DETAIL,
                )
            return AsyncAzureOpenAI(
                api_key=apiKey,
                azure_endpoint=endpoint,
                api_version=settings.azureOpenaiApiVersion,
                **common,
            )
        kwargs: dict[str, Any] = {"api_key": apiKey, **common}
        if self._apiEndpoint:
            kwargs["base_url"] = self._apiEndpoint
        return AsyncOpenAI(**kwargs)

    async def complete(
        self,
        messages: list[LlmMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        maxTokens: int | None = None,
        **kwargs: Any,
    ) -> LlmResponse:
        payload: dict[str, Any] = {
            "model": model or self._modelName,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if temperature is not None:
            # Moonshot K3 要求 temperature=1，不接受其他值；强置避免 400
            if self._provider == ProviderType.MOONSHOT and temperature != 1.0:
                temperature = 1.0
            payload["temperature"] = temperature
        if maxTokens is not None:
            payload["max_tokens"] = maxTokens
        payload.update(kwargs)
        # 在 update(kwargs) 之后：调用方自带的 extra_body 必须参与 merge
        self._applyThinkingPolicy(payload)

        try:
            async with acquire_llm_concurrency():
                # P1-07 · D04.03：客户端层承担**唯一**的同一模型瞬态重试
                # （SDK 内部层已关闭 ⇒ max_retries=0）。总预算 = TOTAL_ATTEMPT_BUDGET。
                response = await callWithBoundedRetry(
                    lambda: self._client.chat.completions.create(**payload),
                    maxAttempts=TOTAL_ATTEMPT_BUDGET,
                    label=f"LLM({self._provider.value})",
                )
        except Exception as exc:
            raise LlmClientError(
                self._redact(MSG_LLM_CALL_FAILED.format(provider=self._provider.value, exc=exc)),
                provider=self._provider.value,
                detail=self._redact(str(exc)),
            ) from exc

        usage = getattr(response, "usage", None)
        promptTokens = getattr(usage, "prompt_tokens", 0) or 0
        completionTokens = getattr(usage, "completion_tokens", 0) or 0
        # 4-1（feat-token-cache）：DeepSeek 通过 OpenAI 标准 PromptTokensDetails
        # 报告 cache 命中：usage.prompt_tokens_details.cached_tokens。
        # 实测（sk-...）：两次同 prefix 调用，第二次 prompt_tokens_details.cached_tokens
        # 非零（首次为 0 因缓存首次写入未命中）。None = 字段缺失（MOONSHOT/AZURE 不支持）。
        cachedTokens = _readCachedTokens(usage)
        content = ""
        choices = getattr(response, "choices", None)
        if choices:
            content = getattr(choices[0].message, "content", "") or ""
        return LlmResponse(
            content=content,
            # 用快照而非 self._config.model_name：避免 getattr 的 default 参数在调用期
            # 触达可能已过期脱离的 ORM 实例（DetachedInstanceError）
            modelName=getattr(response, "model", self._modelName),
            promptTokens=promptTokens,
            completionTokens=completionTokens,
            totalTokens=promptTokens + completionTokens,
            cachedTokens=cachedTokens,
        )

    async def completeStream(
        self,
        messages: list[LlmMessage],
        *,
        model: str | None = None,
        temperature: float | None = None,
        maxTokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[StreamChunk]:
        """流式补全。用 stream_options.include_usage 在末块获取真实 token 统计。

        部分兼容代理不支持 include_usage（不返回 usage 块）时，末块 token 记为 0，
        与 complete() 的近似计量语义一致。

        **失败路径用量携带**（§15 末尾第 3 项）：流式迭代中途出错（连接重置 / SDK 抛错
        / 用量终块之后又触发的异常）时，已累计的 `promptTokens` / `completionTokens`
        会挂在抛出的 `LlmClientError.tokens` 上 —— 调用方 `consumedTokens()` 读得到，
        降级审计行能如实计量已消耗的 token。若流本身没建起来（`create(...)` 抛错），
        tokens 为 None（不伪造 0，避免被解读为"零消耗"）。
        """
        payload: dict[str, Any] = {
            "model": model or self._modelName,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if temperature is not None:
            # Moonshot K3 要求 temperature=1，不接受其他值；强置避免 400
            if self._provider == ProviderType.MOONSHOT and temperature != 1.0:
                temperature = 1.0
            payload["temperature"] = temperature
        if maxTokens is not None:
            payload["max_tokens"] = maxTokens
        payload.update(kwargs)
        self._applyThinkingPolicy(payload)

        promptTokens = 0
        completionTokens = 0
        cachedTokens = None
        modelName = self._modelName
        try:
            async with acquire_llm_concurrency():
                # ⚠️ 只重试**建流**这一次调用：此时尚未产出任何 chunk ⇒ 重发安全
                # （已产出内容后重发会造成重复输出）。
                stream = await callWithBoundedRetry(
                    lambda: self._client.chat.completions.create(**payload),
                    maxAttempts=TOTAL_ATTEMPT_BUDGET,
                    label=f"LLM-stream({self._provider.value})",
                )
                async for chunk in stream:
                    usage = getattr(chunk, "usage", None)
                    if usage is not None:
                        promptTokens = getattr(usage, "prompt_tokens", 0) or 0
                        completionTokens = getattr(usage, "completion_tokens", 0) or 0
                        # 4-1（feat-token-cache）：流式末块 usage 也读
                        # prompt_tokens_details.cached_tokens（同 non-stream 路径）。
                        cachedTokens = _readCachedTokens(usage)
                        # P1-2 修复：不 continue；继续走 choices 检查（OpenAI 末块通常
                        # usage + choices=[] 同块，需防同块 usage+content 双收场景丢 content）
                    choices = getattr(chunk, "choices", None)
                    if not choices:
                        continue
                    delta = getattr(choices[0].delta, "content", None)
                    if delta:
                        modelName = getattr(chunk, "model", modelName) or modelName
                        yield StreamChunk(
                            content=delta, isDone=False, promptTokens=0, completionTokens=0, modelName=modelName
                        )
                yield StreamChunk(
                    content="",
                    isDone=True,
                    promptTokens=promptTokens,
                    completionTokens=completionTokens,
                    modelName=modelName,
                    cachedTokens=cachedTokens,
                )
        except Exception as exc:
            # 失败路径用量：已累计的 promptTokens/completionTokens 若非 0/0 则挂上。
            # 流没建立起来时 promptTokens/completionTokens 仍为初始值 0/0 ⇒ 不挂
            # （不伪造"零消耗"，与 create() 失败时 tokens=None 语义一致）。
            accumulated = (promptTokens, completionTokens) if (promptTokens or completionTokens) else None
            raise LlmClientError(
                self._redact(MSG_LLM_STREAM_FAILED.format(provider=self._provider.value, exc=exc)),
                provider=self._provider.value,
                detail=self._redact(str(exc)),
                tokens=accumulated,
            ) from exc

    async def complete_with_tools(
        self,
        messages: list[LlmMessage],
        tools: list[dict] | None = None,
        tool_choice: str | dict = "auto",
    ) -> LlmResponseWithTools:
        """支持 tool calling 的 completion，透传 OpenAI tools API。"""
        # 序列化消息：tool result 必须带 tool_call_id，assistant 触发了 tool calling
        # 时必须回传 tool_calls（否则 provider 无法关联 tool_call_id ↔ 调用）。
        # 历史 bug：仅传 {role, content} 导致深求/多轮 tool 调用 400 'missing field tool_call_id'。
        # 另：tool_calls 必须是 OpenAI 形状 {id, type:'function', function:{name, arguments(JSON 字符串)}}；
        # 上游 agent_runtime 可能给 langchain 形状 {id, name, args}，需归一化。
        def _normalize_tool_calls(raw_calls):
            out = []
            for tc in raw_calls:
                # 已是 OpenAI 形状（带 function 键）
                if isinstance(tc, dict) and "function" in tc:
                    out.append({
                        "id": tc["id"],
                        "type": tc.get("type", "function"),
                        "function": {
                            "name": tc["function"].get("name") if isinstance(tc["function"], dict) else tc.get("name"),
                            "arguments": (
                                tc["function"]["arguments"]
                                if isinstance(tc["function"], dict) and "arguments" in tc["function"]
                                else json.dumps(tc.get("args", {}), ensure_ascii=False)
                            ),
                        },
                    })
                else:
                    # langchain 形状 {id, name, args}
                    args = tc.get("args", {}) if isinstance(tc, dict) else {}
                    name = tc.get("name") if isinstance(tc, dict) else None
                    tc_id = tc.get("id") if isinstance(tc, dict) else None
                    out.append({
                        "id": tc_id,
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    })
            return out

        serialized: list[dict[str, Any]] = []
        for m in messages:
            item: dict[str, Any] = {"role": m.role, "content": m.content}
            if m.role == "tool" and m.tool_call_id:
                item["tool_call_id"] = m.tool_call_id
                if m.name:
                    item["name"] = m.name
            elif m.role == "assistant" and m.tool_calls:
                item["tool_calls"] = _normalize_tool_calls(m.tool_calls)
            serialized.append(item)
        payload: dict[str, Any] = {
            "model": self._modelName,
            "messages": serialized,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice
        self._applyThinkingPolicy(payload)

        try:
            async with acquire_llm_concurrency():
                # P1-07 · D04.03：同 complete —— 客户端层是唯一的同模型重试层。
                response = await callWithBoundedRetry(
                    lambda: self._client.chat.completions.create(**payload),
                    maxAttempts=TOTAL_ATTEMPT_BUDGET,
                    label=f"LLM-tools({self._provider.value})",
                )
        except Exception as exc:
            # create() 失败：响应没收到，无 usage 可记 ⇒ tokens=None（不伪造）
            raise LlmClientError(
                self._redact(MSG_LLM_CALL_FAILED.format(provider=self._provider.value, exc=exc)),
                provider=self._provider.value,
                detail=self._redact(str(exc)),
            ) from exc

        # 失败路径用量携带（§15 末尾第 3 项）：tool_calls 解析失败（function.arguments
        # 非合法 JSON / choices 为空等）时，**已读取**的响应 usage 必须挂在异常上。
        # 故先把 usage 取出，再做易出错的解析；解析阶段失败 ⇒ 用 `LlmClientError.tokens`
        # 把这段 usage 携带上抛，调用方 `consumedTokens()` 读得到。
        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        response_tokens = (prompt_tokens, completion_tokens)

        try:
            tool_calls: list[ToolCall] = []
            raw_message = response.choices[0].message
            if raw_message.tool_calls:
                for raw_tc in raw_message.tool_calls:
                    tool_calls.append(
                        ToolCall(
                            id=raw_tc.id,
                            name=raw_tc.function.name,
                            args=json.loads(raw_tc.function.arguments),
                        )
                    )
        except Exception as exc:
            # post-response 解析失败：响应已收到，usage 已读出，挂在异常上
            raise LlmClientError(
                self._redact(MSG_LLM_CALL_FAILED.format(provider=self._provider.value, exc=exc)),
                provider=self._provider.value,
                detail=self._redact(f"post-response 解析失败：{exc}"),
                tokens=response_tokens,
            ) from exc

        return LlmResponseWithTools(
            content=getattr(raw_message, "content", None),
            tool_calls=tool_calls,
            usage={
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
            model=getattr(response, "model", self._modelName) or self._modelName,
            # usage dict 刻意不加 cached_tokens 键：agent_orchestration_cost.usageFromMapping
            # 会读 usage.get("cached_tokens")，加键会改变编排链路成本口径。缓存命中
            # 走独立字段，与 LlmResponse.cachedTokens 同口径。
            cachedTokens=_readCachedTokens(response.usage),
        )

    async def close(self) -> None:
        close = getattr(self._client, "close", None)
        if close is not None:
            await close()
