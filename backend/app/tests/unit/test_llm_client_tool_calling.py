"""complete_with_tools 的行为测试：cachedTokens 字段口径 + tool calling 解析。

口径：与 LlmResponse.cachedTokens 一致——
- usage.prompt_tokens_details.cached_tokens 存在 → 透传（0 保留 0）；
- 缺失 → None（不伪造 0）；
- usage dict 本身**不加** cached_tokens 键（agent_orchestration_cost.usageFromMapping
  会读 usage.get("cached_tokens")，加键会在编排链路悄悄改变成本口径）。

tool calling 侧覆盖：BaseLlmClient 的抽象方法契约、OpenAI 响应里 tool_calls 的解析、
无 tool_calls 时回退到 content、tools/tool_choice 的透传、usage/model 的回填。
（后五项来自 2026-09 遗留的孤儿测试树 `backend/tests/unit/`，并入本文件统一守护。）
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.infrastructure.llm.base_client import BaseLlmClient, LlmMessage
from app.infrastructure.llm.openai_client import OpenAiClient

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "execute_sql",
            "description": "执行 SQL 查询",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    }
]


def _make_response(
    *,
    prompt_tokens: int = 10,
    completion_tokens: int = 20,
    cached_tokens: int | None = None,
    has_details: bool = True,
    content: str | None = "ok",
    tool_calls: list[dict] | None = None,
    model: str = "deepseek-chat",
) -> MagicMock:
    raw_message = MagicMock()
    raw_message.content = content
    raw_message.role = "assistant"
    raw_message.tool_calls = []
    for tc in tool_calls or []:
        raw_tc = MagicMock()
        raw_tc.id = tc["id"]
        raw_tc.function = MagicMock()
        raw_tc.function.name = tc["function"]["name"]
        raw_tc.function.arguments = json.dumps(tc["function"]["arguments"])
        raw_message.tool_calls.append(raw_tc)

    raw_usage = MagicMock()
    raw_usage.prompt_tokens = prompt_tokens
    raw_usage.completion_tokens = completion_tokens
    if has_details:
        details = MagicMock()
        details.cached_tokens = cached_tokens
        raw_usage.prompt_tokens_details = details
    else:
        raw_usage.prompt_tokens_details = None

    response = MagicMock()
    response.choices = [MagicMock()]
    response.choices[0].message = raw_message
    response.model = model
    response.usage = raw_usage
    return response


def _make_client(mock_response) -> OpenAiClient:
    config = MagicMock()
    config.model_name = "deepseek-chat"
    config.api_endpoint = None
    client = OpenAiClient(config=config, apiKey="test-key", client=MagicMock())
    client._client = MagicMock()
    client._client.chat.completions.create = AsyncMock(return_value=mock_response)
    return client


async def _complete(client: OpenAiClient):
    return await client.complete_with_tools(
        messages=[LlmMessage(role="user", content="test")],
        tools=TOOLS,
        tool_choice="auto",
    )


async def test_cached_tokens_exposed_when_present():
    result = await _complete(_make_client(_make_response(cached_tokens=1234)))

    assert result.cachedTokens == 1234


async def test_cached_tokens_zero_preserved():
    result = await _complete(_make_client(_make_response(cached_tokens=0)))

    assert result.cachedTokens == 0


async def test_cached_tokens_none_when_details_missing():
    result = await _complete(_make_client(_make_response(has_details=False)))

    assert result.cachedTokens is None


async def test_usage_dict_has_no_cached_tokens_key():
    """usage dict 必须保持三键不变，钉死编排链路零副作用。"""
    result = await _complete(_make_client(_make_response(cached_tokens=1234)))

    assert set(result.usage.keys()) == {"prompt_tokens", "completion_tokens", "total_tokens"}
    assert "cached_tokens" not in result.usage


async def test_tool_calls_still_parsed_with_cached_tokens():
    mock_response = _make_response(cached_tokens=100)
    raw_tc = MagicMock()
    raw_tc.id = "call_1"
    raw_tc.function = MagicMock()
    raw_tc.function.name = "execute_sql"
    raw_tc.function.arguments = json.dumps({"sql": "SELECT 1"})
    mock_response.choices[0].message.tool_calls = [raw_tc]

    result = await _complete(_make_client(mock_response))

    assert result.cachedTokens == 100
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "execute_sql"


# ---------------------------------------------------------------------------
# tool calling 行为（并入自 2026-09 孤儿测试树 backend/tests/unit/）
# ---------------------------------------------------------------------------


def test_base_llm_client_has_complete_with_tools_abstract():
    """BaseLlmClient must declare complete_with_tools as abstract."""

    class MinimalClient(BaseLlmClient):
        async def complete(self, messages: list[LlmMessage], **kwargs: Any):
            raise NotImplementedError

        def completeStream(self, messages: list[LlmMessage], **kwargs: Any):
            raise NotImplementedError

        async def close(self) -> None:
            raise NotImplementedError

        async def complete_with_tools(
            self,
            messages: list[LlmMessage],
            tools: list[dict] | None = None,
            tool_choice: str | dict = "auto",
        ):
            raise NotImplementedError

    # Should not raise TypeError about abstract methods
    client: BaseLlmClient = MinimalClient()
    assert hasattr(client, "complete_with_tools")


@pytest.mark.asyncio
async def test_complete_with_tools_returns_tool_calls():
    """complete_with_tools parses OpenAI tool_calls into ToolCall list."""
    mock_response = _make_response(
        content=None,
        tool_calls=[
            {
                "id": "call_abc123",
                "function": {"name": "execute_sql", "arguments": {"sql": "SELECT 1"}},
            }
        ],
    )

    client = _make_client(mock_response)
    result = await client.complete_with_tools(
        messages=[LlmMessage(role="user", content="查 PO 完成率")],
        tools=TOOLS,
    )
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].id == "call_abc123"
    assert result.tool_calls[0].name == "execute_sql"
    assert result.tool_calls[0].args == {"sql": "SELECT 1"}


@pytest.mark.asyncio
async def test_complete_with_tools_falls_back_to_content():
    """When OpenAI returns no tool_calls, content is returned and tool_calls is empty."""
    mock_response = _make_response(content="以下是查询结果：42", tool_calls=None)

    client = _make_client(mock_response)
    result = await client.complete_with_tools(
        messages=[LlmMessage(role="user", content="查 PO 完成率")],
        tools=[],
    )
    assert result.content == "以下是查询结果：42"
    assert result.tool_calls == []


@pytest.mark.asyncio
async def test_complete_with_tools_passes_tools_and_tool_choice():
    """tools list and tool_choice are forwarded to the OpenAI API."""
    client = _make_client(_make_response(content="ok", tool_calls=None))
    mock_create = client._client.chat.completions.create

    await client.complete_with_tools(
        messages=[LlmMessage(role="user", content="test")],
        tools=TOOLS,
        tool_choice="auto",
    )

    mock_create.assert_awaited_once()
    _, kwargs = mock_create.call_args
    assert kwargs["tools"] == TOOLS
    assert kwargs["tool_choice"] == "auto"


@pytest.mark.asyncio
async def test_complete_with_tools_returns_usage_and_model():
    """Response includes usage dict and model string."""
    mock_response = _make_response(
        content="result",
        tool_calls=None,
        model="gpt-4o",
        prompt_tokens=5,
        completion_tokens=15,
    )

    client = _make_client(mock_response)
    result = await client.complete_with_tools(
        messages=[LlmMessage(role="user", content="test")],
        tools=[],
    )
    assert result.model == "gpt-4o"
    assert result.usage is not None
    assert result.usage["prompt_tokens"] == 5
    assert result.usage["completion_tokens"] == 15
