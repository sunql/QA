"""SQL 生成阶段是否真的拿到文档依据（断言实参，非断言 LLM 输出）。

批 4 Task 4.1：`documentContext` 从计划阶段透传进 SQL 阶段 prompt。
两条断言：
1. `generateSql` 必须把 `documentContext` 传给 `_buildSystemPrompt`（monkeypatch 捕获入参）。
2. `_buildSystemPrompt(documentContext=...)` 的输出含文档依据块；为空时逐字不追加。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.domain.models import OntologyClass, OntologyProperty
from app.services import nl2sql_prompts
from app.services import nl2sql_service as nl2sql_module
from app.services.nl2sql_dialects import resolveDialect
from app.services.nl2sql_service import Nl2SqlService


class _Resp:
    """最小 LLM 回复桩：只带 generateSql 读取的字段。"""

    def __init__(self, content: str) -> None:
        self.content = content
        self.modelName = "test-model"
        self.promptTokens = 1
        self.completionTokens = 1


class _FakeLlm:
    def __init__(self, content: str) -> None:
        self._content = content

    async def complete(self, messages: list, **kwargs) -> _Resp:
        return _Resp(self._content)


def _llmConfig() -> SimpleNamespace:
    return SimpleNamespace(model_name="test-model", temperature=0.0)


def _buildClass() -> OntologyClass:
    return OntologyClass(
        class_name="PRECEIPT",
        class_alias="收货单",
        source_table="PRECEIPT",
        properties=[
            OntologyProperty(
                property_name="PTHNUM", source_column="PTHNUM", data_type="STRING",
            )
        ],
    )


@pytest.mark.asyncio
async def test_generate_sql_forwards_document_context(monkeypatch) -> None:
    """generateSql 必须把 documentContext 传给 _buildSystemPrompt。"""
    captured: dict = {}

    def fakeBuild(schemaText, dialect, schemaPrefix, **kwargs):
        captured.update(kwargs)
        return "PROMPT"

    # generateSql 在 nl2sql_service 模块命名空间里查找该符号，须 patch 这里。
    monkeypatch.setattr(nl2sql_module, "_buildSystemPrompt", fakeBuild)

    await Nl2SqlService().generateSql(
        "收货数量", [_buildClass()], _FakeLlm("```sql\nSELECT PTHNUM FROM PRECEIPT\n```"),
        _llmConfig(), maxRetries=0, documentContext="供应商评分规则：A 级优先",
    )

    assert captured.get("documentContext") == "供应商评分规则：A 级优先"


@pytest.mark.asyncio
async def test_generate_sql_defaults_document_context_to_none(monkeypatch) -> None:
    """未传 documentContext 时实参必须为 None（不破坏既有调用）。"""
    captured: dict = {}

    def fakeBuild(schemaText, dialect, schemaPrefix, **kwargs):
        captured.update(kwargs)
        return "PROMPT"

    monkeypatch.setattr(nl2sql_module, "_buildSystemPrompt", fakeBuild)

    await Nl2SqlService().generateSql(
        "收货数量", [_buildClass()], _FakeLlm("```sql\nSELECT PTHNUM FROM PRECEIPT\n```"),
        _llmConfig(), maxRetries=0,
    )

    # 必须确认调用真的发生（空 dict 时 `.get(...) is None` 会假通过）。
    assert "documentContext" in captured and captured["documentContext"] is None


def test_sql_system_prompt_includes_document_block() -> None:
    """SQL 阶段 prompt 在 documentContext 非空时追加文档依据块。"""
    prompt = nl2sql_prompts._buildSystemPrompt(
        "SCHEMA", resolveDialect(None), None,
        documentContext="供应商评分规则：A 级优先",
    )

    assert "### 文档依据" in prompt
    assert "<document_context>供应商评分规则：A 级优先</document_context>" in prompt


def test_sql_system_prompt_unchanged_without_document_context() -> None:
    """开关关闭（documentContext 为空）时 SQL prompt 不出现文档依据块。"""
    prompt = nl2sql_prompts._buildSystemPrompt("SCHEMA", resolveDialect(None), None)
    empty = nl2sql_prompts._buildSystemPrompt(
        "SCHEMA", resolveDialect(None), None, documentContext="",
    )

    assert "### 文档依据" not in prompt
    assert "<document_context>" not in prompt
    # 空串与缺省必须逐字一致（红线：两开关都关时 prompt 不变）。
    assert prompt == empty
