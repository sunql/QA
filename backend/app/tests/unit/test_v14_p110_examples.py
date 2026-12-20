"""P1-10 · T08 客户端示例的纯函数与配置校验（无网络）。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts" / "v14_p110_open_api_examples"


def _load(name: str):
    path = _SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"p110_{name}", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_restExample_redactsCredentialsAndClassifiesErrors() -> None:
    module = _load("rest_client_example")
    receipt = module.redactReceipt(
        {
            "Authorization": "Bearer secret-token",
            "nested": {"token": "sk-abc", "ok": True},
            "note": "Bearer abc123",
        }
    )
    assert receipt["Authorization"] == "***"
    assert receipt["nested"]["token"] == "***"
    assert receipt["note"] == "Bearer ***"
    assert module.classifyErrorStatus(401, "query") == module.EXIT_AUTH
    assert module.classifyErrorStatus(403, "evidence") == module.EXIT_AUTH
    assert module.classifyErrorStatus(422, "query") == module.EXIT_QUERY_REJECTED
    assert module.classifyErrorStatus(422, "evidence") == module.EXIT_EVIDENCE_REJECTED


def test_restExample_missingConfig_exits2(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load("rest_client_example")
    for key in (
        "OPEN_API_BASE_URL",
        "OPEN_API_BEARER_TOKEN",
        "OPEN_API_APP_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    assert module.main() == module.EXIT_CONFIG


def test_mcpExample_redactsContentAndRejectsWriteTool(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load("mcp_client_example")
    summary = module.redactSummary(
        {
            "isError": False,
            "content": [{"type": "text", "text": "raw sensitive answer"}],
            "answer": "secret answer",
            "Authorization": "Bearer x",
        }
    )
    assert summary["content"] == {"contentBlocks": 1}
    assert summary["answer"] == "***"
    assert summary["Authorization"] == "***"

    monkeypatch.setenv("MCP_BEARER_TOKEN", "token")
    monkeypatch.setenv("MCP_TOOL", "wiki_update_dimension")
    assert module.main() == module.EXIT_CONFIG

    monkeypatch.delenv("MCP_BEARER_TOKEN", raising=False)
    assert module.main() == module.EXIT_CONFIG
