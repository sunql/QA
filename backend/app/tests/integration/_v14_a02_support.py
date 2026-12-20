"""V1.4 A02：四入口 RetrievalPort 接线 / 回退演练的**共用观测装置**。

抽出来是为了让 A02.01（接线）、A02.03（基线对照）、A02.04（逐入口切回）
共用同一套观测口径 ⇒ 行为漂移时只改一处。

三个观测点：

1. **检索替身**：替换**唯一检索实现** ``retrieveEntryEvidence``（不连 Milvus），
   记录每次调用的入口 / 阶段（``forSql``）/ 执行号 / 上下文入口。
2. **阶段计数**：包住 ``binding._recordPhase`` ⇒ 记录「入口:阶段」计数与当时执行号。
3. **SSE 解析**：把 SSE 文本解析成 ``[(event, data)]``。

⚠️ 这些替身**只替换检索实现**（LLM / 业务库另有各文件自己的替身）⇒
链路仍是「HTTP → 路由 → 依赖 → service → 真实 PG」。
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.services import retrieval_port_binding as binding
from app.services.execution_context import (
    currentExecutionContext,
    currentExecutionIdString,
)
from app.services.knowledge.entry_adapter import (
    OUTCOME_EMPTY,
    PATH_LEGACY,
    EntryRetrieval,
)

#: 入口检索开关（逐入口）。
ROUTE_FLAG_ENV = binding.ROUTE_FLAG_ENV
#: 总闸。
FLAG_GLOBAL = binding.FLAG_GLOBAL


def installRetrievalSpy(monkeypatch: Any, module: Any) -> list[dict]:
    """替换**唯一检索实现**（不连 Milvus）并记录每次调用的入口/阶段/执行号。"""
    calls: list[dict] = []

    async def _fake(session: Any, user: Any, **kwargs: Any) -> EntryRetrieval:
        context = currentExecutionContext()
        calls.append(
            {
                "entry": kwargs.get("entry"),
                "forSql": bool(kwargs.get("forSql")),
                "question": kwargs.get("question"),
                "documentTypes": kwargs.get("documentTypes"),
                "effectiveAt": kwargs.get("effectiveAt"),
                "executionId": currentExecutionIdString(),
                "contextEntry": context.entry if context is not None else None,
            }
        )
        return EntryRetrieval(
            path=PATH_LEGACY,
            outcome=OUTCOME_EMPTY,
            evidence=(),
            incomplete=False,
        )

    monkeypatch.setattr(module, "retrieveEntryEvidence", _fake)
    return calls


def installCountSpy(monkeypatch: Any) -> list[dict]:
    """记录每次阶段计数（计数落库后的快照 + 当时执行号）。"""
    observed: list[dict] = []
    original = binding._recordPhase

    def _spy(**kwargs: Any) -> None:
        original(**kwargs)
        observed.append(
            {
                "routeEntry": kwargs["routeEntry"],
                "phase": kwargs["phase"],
                "viaPort": kwargs["viaPort"],
                "counts": dict(binding.currentRetrievalCounts()),
                "executionId": currentExecutionIdString(),
            }
        )

    monkeypatch.setattr(binding, "_recordPhase", _spy)
    return observed


def parseSse(text: str) -> list[tuple[str, dict[str, Any]]]:
    """SSE 文本 ⇒ ``[(event, data)]``（按帧序）。"""
    frames: list[tuple[str, dict[str, Any]]] = []
    for chunk in text.split("\n\n"):
        if not chunk.strip():
            continue
        event = ""
        data = ""
        for line in chunk.splitlines():
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data += line[len("data:"):].strip()
        if not event:
            continue
        try:
            payload = json.loads(data) if data else {}
        except json.JSONDecodeError:
            payload = {"_raw": data[:120]}
        frames.append((event, payload))
    return frames


@pytest.fixture()
async def knowledgeApiClient(client: Any) -> Any:
    """只挂**采购文档检索** router 的测试 app（生产里它由 Facade 开关控制注册）。

    ⚠️ 生产注册在 ``main.py`` 的 ``ENABLE_KNOWLEDGE_FACADE`` 分支里 ⇒ 测试 app
    默认**没有**这条路由 ⇒ 本夹具显式挂载（``getDb`` 仍走真实 PG 会话工厂）。
    """
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.api.v1 import procurement_knowledge_documents as apiMod

    app = FastAPI()
    app.include_router(apiMod.router, prefix="/api/v1/procurement/knowledge")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


__all__ = [
    "FLAG_GLOBAL",
    "ROUTE_FLAG_ENV",
    "installCountSpy",
    "installRetrievalSpy",
    "knowledgeApiClient",
    "parseSse",
]
