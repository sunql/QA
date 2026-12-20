"""模型服务分档支持：real_model 标记 + 探活跳过 + 确定性替身。

背景（P0-06 T2，B-1）：本地 embedding（Ollama 11434 / oMLX 507）不在线时，
依赖真实模型服务的用例会以「Connection error → 召回降级 → 断言连锁」的形式
红掉，报错信息指向业务断言而非根因。分两档：

- ``@pytest.mark.real_model``：**真正需要**真实模型服务的用例。挂
  ``realModelEndpoint`` 夹具，服务不可达时 **skip 且 reason 里点名端点**。
- mock 档：用 ``installDeterministicEmbedding`` / ``installDeterministicLlm``
  装确定性替身，CI 零网络依赖、结果可复现。

探活走 TCP connect（不触发业务请求），超时按秒级，不会拖慢套件。
标记本身在 ``backend/pyproject.toml`` 的 ``markers`` 注册（``--strict-markers``
会拒绝未注册标记）。
"""

from __future__ import annotations

import hashlib
import os
import socket
from typing import Any
from urllib.parse import urlsplit

import pytest

#: 需要真实模型服务的用例标记（已在 pyproject.toml 注册）。
real_model = pytest.mark.real_model

#: 探活超时（秒）：只判断端口是否可达，不做业务调用。
PROBE_TIMEOUT_SECONDS = 2.0

_DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"


def configuredModelEndpoints() -> tuple[str, ...]:
    """返回待探活的模型服务端点（去重、保序）。

    覆盖本仓两种本地部署写法：embedding 的 OpenAI 兼容基址
    （``EMBEDDING_API_BASE``，形如 ``http://localhost:11434/v1``）与 Ollama
    原生基址（``OLLAMA_BASE_URL``）。两者都可显式覆盖。
    """
    candidates = (
        os.environ.get("EMBEDDING_API_BASE", ""),
        os.environ.get("OLLAMA_BASE_URL", "") or _DEFAULT_OLLAMA_BASE_URL,
    )
    endpoints: list[str] = []
    for raw in candidates:
        endpoint = _baseEndpoint(raw)
        if endpoint and endpoint not in endpoints:
            endpoints.append(endpoint)
    return tuple(endpoints)


def _baseEndpoint(url: str) -> str:
    """把 ``http://host:port/v1/...`` 收敛为 ``http://host:port``。

    探活只需要 scheme/host/port；路径与查询串不参与 TCP connect。
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw if "://" in raw else f"http://{raw}")
    if not parts.hostname:
        return ""
    scheme = parts.scheme or "http"
    port = parts.port or (443 if scheme == "https" else 80)
    return f"{scheme}://{parts.hostname}:{port}"


def _isReachable(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        with socket.create_connection(
            (parts.hostname or "", port), timeout=PROBE_TIMEOUT_SECONDS
        ):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def realModelEndpoint() -> str:
    """探活真实模型服务；不可达时 skip，reason 点名所有端点与超时。

    会话级缓存探活结果：一个测试会话只做一次，避免每个 real_model 用例都付
    2 秒超时。
    """
    endpoints = configuredModelEndpoints()
    for endpoint in endpoints:
        if _isReachable(endpoint):
            return endpoint
    raise pytest.skip.Exception(
        "真实模型服务不可达（TCP 探活超时 "
        f"{PROBE_TIMEOUT_SECONDS:.0f}s）：{', '.join(endpoints)}；"
        "本地请在拉起 Ollama / oMLX 后重跑，或把该用例改为 mock 档。"
    )


class DeterministicEmbeddingClient:
    """确定性 embedding 替身：同一文本恒得同一向量，不触网。"""

    def __init__(self, *, dimension: int = 1024) -> None:
        self.dimension = dimension

    async def generateEmbedding(self, text: str, **_kw)-> list[float]:
        return self.embeddingFor(text)

    def embeddingFor(self, text: str) -> list[float]:
        digest = hashlib.sha256((text or "").encode("utf-8")).digest()
        seed = int.from_bytes(digest[:8], "big")
        return [((seed + index * 31) % 1000) / 1000.0 for index in range(self.dimension)]


class DeterministicLlmClient:
    """确定性 LLM 替身：complete / completeStream 都返回固定文本。"""

    def __init__(self, *, content: str = "（确定性替身回答）") -> None:
        self.content = content
        self.calls: list[list[tuple[str, str]]] = []

    async def complete(self, messages: list[Any], **_kwargs: Any) -> Any:
        self.calls.append([(m.role, m.content) for m in messages])
        return _DeterministicResponse(self.content)

    async def completeStream(self, messages: list[Any], **_kwargs: Any):
        self.calls.append([(m.role, m.content) for m in messages])
        yield _streamChunk(self.content, isDone=False)
        yield _streamChunk("", isDone=True)


class _DeterministicResponse:
    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "deterministic-test-model"
        self.promptTokens = 0
        self.completionTokens = 0
        self.totalTokens = 0
        self.cachedTokens = None


def _streamChunk(content: str, *, isDone: bool) -> Any:
    from app.infrastructure.llm.base_client import StreamChunk

    return StreamChunk(
        content=content,
        isDone=isDone,
        promptTokens=0,
        completionTokens=0,
        modelName="deterministic-test-model",
    )


def installDeterministicEmbedding(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    dimension: int = 1024,
) -> DeterministicEmbeddingClient:
    """把 ``module.EmbeddingService`` 换成确定性替身工厂（mock 档）。"""
    client = DeterministicEmbeddingClient(dimension=dimension)
    monkeypatch.setattr(module, "EmbeddingService", lambda *a, **k: client)
    return client


def installDeterministicLlm(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    factoryName: str = "createLlmClient",
    content: str = "（确定性替身回答）",
) -> DeterministicLlmClient:
    """把 ``module.<factoryName>`` 换成确定性 LLM 工厂（mock 档）。"""
    client = DeterministicLlmClient(content=content)
    monkeypatch.setattr(module, factoryName, lambda *a, **k: client)
    return client
