"""A01 · V1.4：**业务入口是否真正消费检索返回值**的可执行审计。

## 为什么有这个文件

V1.3 A01（PR #224）把统一检索接到了三个入口（Chat / Agent / API），但
**入口只取了 ``evidence``** ⇒ 「查不动（超时 / 降级 / 预算封顶）」与
「查不到（零命中）」在三个入口的对外形态里**完全一样** ⇒

* Chat：注入块里的证据被模型读成「库里就这些」（**没有不完整标记**）；
* Agent：工具输出里没有状态字段 ⇒ 模型无法区分故障与「确实没有」；
* API：响应里没有任何状态信号。

任务书 A01.03 要求：「普通超时只允许在同一范围内输出有依据的结果并
**标不完整**」⇒ 「标不完整」这一环在 V1.3 **缺失**。

⇒ 本文件把「是否真正消费返回值」变成**可执行断言**（不是文档里的表格），
并把「**受限与无命中的对外话术必须相同**」（不泄露对象存在性）也钉住。

## 覆盖面

| 用例 | 断言 |
|---|---|
| `test_chatEntryMarksIncompleteResult` | Chat：结果不完整 ⇒ 注入块里**显式写明「可能不完整」** |
| `test_chatEntryLegacyPathIsUnchanged` | Chat：旧路径（旁路关）⇒ **逐字不变**（无不完整标记） |
| `test_agentEntryExposesRetrievalStatus` | Agent：工具输出带 `retrievalStatus` / `retrievalIncomplete` |
| `test_apiEntryExposesRetrievalStatusHeader` | API：响应头带 `X-Retrieval-Status` / `X-Retrieval-Incomplete` |
| `test_fourReturnsAreDistinguishableInternally` | 四种返回在**内部**可区分（OK / EMPTY / DENIED / PARTIAL） |
| `test_deniedAndEmptyShareTheSamePublicStatus` | **受限与无命中的对外词相同** ⇒ 不泄露存在性 |
| `test_entrySourcesConsumeRetrievalStatus` | **源码级**：三个入口模块**必须**消费状态（防回归回退到「只取 evidence」） |

⚠️ 本文件在 ``unit/`` 下但**打真实 PostgreSQL**（`seedEngine` 夹具）——
与 V1.3 A01 的既有文件同款（新建 integration 文件会移动分片归属）。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.knowledge import entry_adapter as adapter

#: 三个业务入口的**源码位置**（源码级审计用）。
#: 本文件在 ``app/tests/unit/`` ⇒ ``parents[3]`` = backend/。
_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_ENTRY_SOURCES = {
    "chat": _BACKEND_ROOT / "app/services/chat_document_context.py",
    "agent": _BACKEND_ROOT / "app/services/agent_tools_procurement.py",
    "api": _BACKEND_ROOT / "app/api/v1/procurement_knowledge_documents.py",
}

_USER = SimpleNamespace(
    userId="u1",
    username="alice",
    roles=("user",),
    departments=("ORG_A",),
)


def _evidence(ref: str = "DOC-1") -> Any:
    from app.domain.knowledge_schemas import KnowledgeEvidenceRead

    return KnowledgeEvidenceRead(
        channel="RAG",
        kind="DOCUMENT",
        ref=ref,
        title="采购订单管理制度",
        snippet="交付延迟按日 0.5% 计违约金",
    )


def _retrieval(
    *,
    outcome: str,
    evidence: tuple[Any, ...] = (),
    incomplete: bool = False,
    incompleteReason: str | None = None,
) -> Any:
    return adapter.EntryRetrieval(
        path=adapter.PATH_UNIFIED,
        outcome=outcome,
        evidence=evidence,
        incomplete=incomplete,
        incompleteReason=incompleteReason,
        message="未找到与该问题相关的可见知识",
    )


# ---------------------------------------------------------------------------
# Chat 入口
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chatEntryMarksIncompleteResult(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chat：结果不完整 ⇒ **注入块里必须显式写明「可能不完整」**。"""
    from app.services import chat_document_context as chatDoc

    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], "1")

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return _retrieval(
            outcome=adapter.OUTCOME_PARTIAL,
            evidence=(_evidence(),),
            incomplete=True,
            incompleteReason="部分知识来源超时（document）",
        )

    monkeypatch.setattr(chatDoc, "retrieveEntryEvidence", _fakeRetrieve)

    result = await chatDoc.buildDocumentContextResult(None, _USER, "交付违约金怎么算")

    assert result.context is not None
    assert "可能不完整" in result.context, (
        "「查不动」必须被标出来，否则模型会把故障读成「库里就这些」"
    )
    assert "不完整" in result.context


@pytest.mark.asyncio
async def test_chatEntryLegacyPathIsUnchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chat：旧路径（旁路关）⇒ 注入块**逐字不变**（不得多出不完整标记）。"""
    from app.services import chat_document_context as chatDoc

    monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
    monkeypatch.delenv(adapter.ENTRY_FLAGS[adapter.ENTRY_CHAT], raising=False)

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return adapter.EntryRetrieval(
            path=adapter.PATH_LEGACY,
            outcome=adapter.OUTCOME_LEGACY,
            evidence=(_evidence(),),
        )

    monkeypatch.setattr(chatDoc, "retrieveEntryEvidence", _fakeRetrieve)

    result = await chatDoc.buildDocumentContextResult(None, _USER, "交付违约金怎么算")

    assert result.context is not None
    assert "可能不完整" not in result.context, "旧路径不得被改动（默认态逐字不变）"


# ---------------------------------------------------------------------------
# Agent 入口
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agentEntryExposesRetrievalStatus(monkeypatch: pytest.MonkeyPatch) -> None:
    """Agent：工具输出必须带检索状态（否则模型分不清故障与「确实没有」）。"""
    from app.services import agent_tools_procurement as mod

    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_AGENT], "1")

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return _retrieval(
            outcome=adapter.OUTCOME_PARTIAL,
            evidence=(_evidence(),),
            incomplete=True,
            incompleteReason="部分知识来源超时（document）",
        )

    monkeypatch.setattr(mod, "retrieveEntryEvidence", _fakeRetrieve)

    result = await mod.procurementPolicySearchHandler(
        None,
        {"question": "交付违约金怎么算"},
        SimpleNamespace(user=_USER, actor=_USER.username),
    )

    assert result.data["retrievalStatus"] == adapter.PUBLIC_STATUS_INCOMPLETE
    assert result.data["retrievalIncomplete"] is True
    assert "可能不完整" in result.answer


@pytest.mark.asyncio
async def test_agentEntryEmptyAndDeniedSharePublicStatus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Agent：「无权」与「无命中」的对外状态**必须同词** ⇒ 不泄露存在性。"""
    from app.services import agent_tools_procurement as mod

    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_AGENT], "1")

    async def _emptyRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return _retrieval(outcome=adapter.OUTCOME_EMPTY)

    monkeypatch.setattr(mod, "retrieveEntryEvidence", _emptyRetrieve)
    emptyResult = await mod.procurementPolicySearchHandler(
        None,
        {"question": "交付违约金怎么算"},
        SimpleNamespace(user=_USER, actor=_USER.username),
    )

    async def _deniedRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return _retrieval(outcome=adapter.OUTCOME_DENIED)

    monkeypatch.setattr(mod, "retrieveEntryEvidence", _deniedRetrieve)
    deniedResult = await mod.procurementPolicySearchHandler(
        None,
        {"question": "交付违约金怎么算"},
        SimpleNamespace(user=_USER, actor=_USER.username),
    )

    assert emptyResult.data["retrievalStatus"] == adapter.PUBLIC_STATUS_NOT_VISIBLE
    assert deniedResult.data["retrievalStatus"] == emptyResult.data["retrievalStatus"]
    assert emptyResult.answer == deniedResult.answer, (
        "受限与无命中的对外话术必须逐字相同（否则可探测对象存在性）"
    )


# ---------------------------------------------------------------------------
# API 入口
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_apiEntryExposesRetrievalStatusHeader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API：响应头带检索状态（响应**体**契约不变 ⇒ 零破坏）。"""
    from fastapi import Response

    from app.api.v1 import procurement_knowledge_documents as apiMod

    monkeypatch.setenv(adapter.ENTRY_FLAGS[adapter.ENTRY_API], "1")

    async def _fakeRetrieve(session: Any, user: Any, **kwargs: Any) -> Any:
        return _retrieval(
            outcome=adapter.OUTCOME_PARTIAL,
            evidence=(_evidence(),),
            incomplete=True,
            incompleteReason="部分知识来源超时（document）",
        )

    monkeypatch.setattr(apiMod, "retrieveEntryEvidence", _fakeRetrieve)

    body = apiMod.ProcurementDocumentSearchRequest(question="交付违约金怎么算", topK=3)
    response = Response()
    evidence = await apiMod.searchProcurementKnowledgeDocuments(response, body, _USER, None)

    assert len(evidence) == 1
    assert response.headers["X-Retrieval-Status"] == adapter.PUBLIC_STATUS_INCOMPLETE
    assert response.headers["X-Retrieval-Incomplete"] == "1"


# ---------------------------------------------------------------------------
# 四返回契约（内部可区分 / 对外不泄露）
# ---------------------------------------------------------------------------


def test_fourReturnsAreDistinguishableInternally() -> None:
    """四种返回在**内部**必须可区分（编排层要据此决定「不重试宽权限路径」）。"""
    cases = {
        "检索结果": adapter.OUTCOME_OK,
        "拒绝": adapter.OUTCOME_DENIED,
        "空结果": adapter.OUTCOME_EMPTY,
        "部分成功": adapter.OUTCOME_PARTIAL,
    }
    assert set(cases.values()) == {"OK", "DENIED", "EMPTY", "PARTIAL"}
    assert len(set(cases.values())) == 4, "四种返回的内部口径必须互不相同"


def test_deniedAndEmptyShareTheSamePublicStatus() -> None:
    """**受限（DENIED）与无命中（EMPTY）的对外词必须相同** ⇒ 不泄露存在性。"""
    denied = adapter.EntryRetrieval(
        path=adapter.PATH_UNIFIED, outcome=adapter.OUTCOME_DENIED, evidence=()
    )
    empty = adapter.EntryRetrieval(
        path=adapter.PATH_UNIFIED, outcome=adapter.OUTCOME_EMPTY, evidence=()
    )
    assert adapter.publicStatusOf(denied) == adapter.publicStatusOf(empty)
    assert adapter.publicStatusOf(denied) == adapter.PUBLIC_STATUS_NOT_VISIBLE


def test_incompleteWinsOverOkStatus() -> None:
    """预算封顶 / 扩召无进展 ⇒ 结果**可能不完整** ⇒ 对外必须是「不完整」。"""
    retrieval = adapter.EntryRetrieval(
        path=adapter.PATH_UNIFIED,
        outcome=adapter.OUTCOME_OK,
        evidence=(_evidence(),),
        incomplete=True,
        incompleteReason="扩召到预算上限（窗口=15）仍不足 ⇒ 结果可能不完整",
    )
    assert adapter.publicStatusOf(retrieval) == adapter.PUBLIC_STATUS_INCOMPLETE


# ---------------------------------------------------------------------------
# 源码级审计（防回归：入口不得回退到「只取 evidence」）
# ---------------------------------------------------------------------------


def _sourceText(entry: str) -> str:
    path = _ENTRY_SOURCES[entry]
    assert path.exists(), f"入口源码不在预期位置：{path}"
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("entry", ["chat", "agent", "api"])
def test_entrySourcesConsumeRetrievalStatus(entry: str) -> None:
    """**源码级**：每个入口必须消费检索状态（不许只取 ``evidence``）。

    判据（AST，不用正则——正则会命中 docstring 与注释 ⇒ 假红）：

    * **三个入口都要读 ``incomplete``** ⇒ 不完整结果必须被标出；
    * **Agent / API 还要调用 ``publicStatusOf``** ⇒ 对外状态词必须来自
      **统一词表**（不许各入口自造一套 ⇒ 就会出现「受限 ≠ 无命中」的泄露）；
    * **Chat 还要把 ``incomplete=`` 传给格式化函数** ⇒ 注入块里必须带标记。
    """
    tree = ast.parse(_sourceText(entry))
    calledNames = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    attributes = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
    }
    keywords = {
        kw.arg
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for kw in node.keywords
        if kw.arg is not None
    }
    assert "incomplete" in attributes, f"{entry} 入口没有读取 incomplete ⇒ 不完整结果未标出"
    if entry in ("agent", "api"):
        assert "publicStatusOf" in calledNames, (
            f"{entry} 入口没有消费统一对外状态词（publicStatusOf）"
            "⇒ 各入口可能自造状态 ⇒ 「受限」与「无命中」会泄露存在性"
        )
    if entry == "chat":
        assert "incomplete" in keywords, (
            "Chat 入口没有把 incomplete 传给注入块格式化函数"
            "⇒ 模型收不到「可能不完整」标记"
        )


def test_entrySourceSetIsNotEmpty() -> None:
    """空集假绿防护：三个入口源码必须都存在。"""
    assert set(_ENTRY_SOURCES) == {"chat", "agent", "api"}
    for entry, path in _ENTRY_SOURCES.items():
        assert path.exists(), f"{entry} 入口源码缺失：{path}"
