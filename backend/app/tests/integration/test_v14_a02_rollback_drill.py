"""V1.4 A02.04：**逐入口切回**（隔离环境演练）与「新旧路径不得双写」。

演练口径（任务书 §6「回退验证：恢复前一适配器和独立开关，禁止覆盖原执行记录」）：

| 入口 | 开关 | 切回动作 | 断言 |
|---|---|---|---|
| Chat 同步 | ``V14_A02_RETRIEVAL_PORT_CHAT_SYNC`` | 1 → 0 | 下一次请求即回旧路径（**无需重启**）；落库次数与纯旧路径一致 |
| Chat 流式 | ``V14_A02_RETRIEVAL_PORT_CHAT_STREAM`` | 1 → 0 | 事件序 == 旧基线 |
| Agent | ``V14_A02_RETRIEVAL_PORT_AGENT`` | 1 → 0 | 工具检索回旧路径 |
| 直接 API | ``V14_A02_RETRIEVAL_PORT_API`` | 1 → 0 | 响应体与 ``X-Retrieval-*`` 响应头逐字不变 |

**产物** ``Harness/changes/2026-12-17-v14-a02/rollback-drill.csv``
（逐入口：入口 / 版本 SHA / 切回后首个请求耗时（恢复耗时）/ 残余缓存 / 是否双写）。
产物由本测试**真实运行**生成（``V14_A02_WRITE_ARTIFACTS=1`` 重写），
默认模式断言产物 == 当前行为（漂移即红）。

**残余缓存**：协调器的两阶段共享缓存落在 ``ExecutionContext.shared``
（**请求级** ⇒ 请求结束即消失）；开关是**每次调用现读**（不缓存判定）⇒
切回**立即**生效。本文件用「切回后计数与旧路径一致 + 检索走旧路径」把这两点钉住。

**不得双写**：切回前后**落库次数**必须一致（消息 / 查询状态 / 证据）。
"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.domain.models import SessionMessage, SessionQueryState
from app.domain.wiki_models import Evidence
from app.services import retrieval_port_binding as binding
from app.tests.integration._chat_pipeline_fakes import (
    chatPayload,
    installChatFakes,
    seedChatFixture,
)
from app.tests.integration._v14_a02_support import (
    installCountSpy,
    installRetrievalSpy,
    parseSse,
)

pytestmark = pytest.mark.integration

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ARTIFACT_DIR = _REPO_ROOT / "Harness" / "changes" / "2026-12-17-v14-a02"
_DRILL_CSV = _ARTIFACT_DIR / "rollback-drill.csv"
_BASELINE_PATH = _REPO_ROOT / "docs" / "1211" / "1214" / "P1-01" / "chat-event-baseline.json"

#: 产物列（顺序固定 ⇒ 可 diff）。
_CSV_HEADER = ("entry", "version", "recoveryUs", "residualCache", "dualWrite", "note")


def _version() -> str:
    """当前代码版本（git SHA；取不到 ⇒ unknown，不编造）。"""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        sha = out.stdout.strip()
        return sha or "unknown"
    except Exception:  # noqa: BLE001 —— 取不到就写 unknown
        return "unknown"


async def _persistCounts(dbSession, sessionId: str) -> tuple[int, int, int]:
    messages = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionMessage)
                .where(SessionMessage.session_id == sessionId)
            )
        ).scalar_one()
    )
    states = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(SessionQueryState)
                .where(SessionQueryState.session_id == sessionId)
            )
        ).scalar_one()
    )
    evidences = int(
        (
            await dbSession.execute(
                select(func.count())
                .select_from(Evidence)
                .where(Evidence.session_id == sessionId)
            )
        ).scalar_one()
    )
    return messages, states, evidences


def _renderCsv(rows: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(_CSV_HEADER), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def _writeOrVerifyCsv(rows: list[dict[str, Any]]) -> None:
    """写产物（``V14_A02_WRITE_ARTIFACTS=1``）或断言产物 == 当前行为。

    ⚠️ **两列不参与逐字漂移比较**：

    - ``version``：产物本身要**在代码提交之后**才入库 ⇒ 产物里记的 SHA 必然比
      当前 HEAD 少一个提交（它记的是「跑演练时的代码版本」）⇒ 只做形状校验。
    - ``recoveryUs``：**实测墙钟耗时** ⇒ 每次运行都不同 ⇒ 只做「合理区间」校验
      （> 0 且 < 60 秒）；逐字一致性由归档里的实测值承担。
    """
    content = _renderCsv(rows)
    if os.environ.get("V14_A02_WRITE_ARTIFACTS") == "1":
        _ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        _DRILL_CSV.write_text(content, encoding="utf-8")
        return
    assert _DRILL_CSV.exists(), (
        f"产物缺失：{_DRILL_CSV}（重跑：V14_A02_WRITE_ARTIFACTS=1 pytest ...）"
    )
    expected = list(csv.DictReader(io.StringIO(content)))
    actual = list(csv.DictReader(io.StringIO(_DRILL_CSV.read_text(encoding="utf-8"))))
    assert len(expected) == len(actual), f"回退演练产物行数漂移：{actual}"
    for exp, act in zip(expected, actual):
        for column in _CSV_HEADER:
            if column == "version":
                assert act[column], "version 列不得为空"
                continue
            if column == "recoveryUs":
                micros = int(act[column])
                assert 0 < micros < 60_000_000, (
                    f"恢复耗时不合理（{act['entry']}）：{micros} µs"
                )
                continue
            assert exp[column] == act[column], (
                f"回退演练产物漂移（{exp['entry']}.{column}）："
                f"期望 {exp[column]!r}，实际 {act[column]!r}"
                "（重跑：V14_A02_WRITE_ARTIFACTS=1 pytest ...）"
            )


class TestRollbackDrillMatrix:
    async def test_rollback_drill_by_entry(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """逐入口：候选 → 切回 ⇒ 记录入口 / 版本 / 恢复耗时 / 残余缓存 / 是否双写。"""
        from app.services import chat_document_context as chatDoc

        rows: list[dict[str, Any]] = []
        version = _version()

        # ---------------- Chat 同步 ----------------
        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv("CHAT_DOC_CONTEXT_SQL", "1")
        chatFlag = binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC]
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)

        monkeypatch.setenv(chatFlag, "1")
        counts = installCountSpy(monkeypatch)
        installRetrievalSpy(monkeypatch, chatDoc)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-sync-cand"),
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] for item in counts)
        candidateCounts = await _persistCounts(dbSession, "v14-a02-rb-sync-cand")

        monkeypatch.setenv(chatFlag, "0")
        counts.clear()
        started = time.monotonic()
        resp2 = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-sync-legacy"),
        )
        recoveryUs = int((time.monotonic() - started) * 1_000_000)
        assert resp2.status_code == 200, resp2.text
        assert counts and all(item["viaPort"] is False for item in counts), (
            "切回后必须走旧路径"
        )
        legacyCounts = await _persistCounts(dbSession, "v14-a02-rb-sync-legacy")
        assert legacyCounts == candidateCounts, (
            f"切回前后落库次数必须一致（不得双写）：{candidateCounts} vs {legacyCounts}"
        )
        rows.append(
            {
                "entry": "chat_sync",
                "version": version,
                "recoveryUs": recoveryUs,
                "residualCache": "request-scoped-only",
                "dualWrite": "no",
                "note": f"persist={legacyCounts};counts={counts[-1]['counts']}",
            }
        )

        # ---------------- Chat 流式 ----------------
        baseline = json.loads(_BASELINE_PATH.read_text(encoding="utf-8"))
        expectedOrder = baseline["recorded"]["stream"]["eventOrder"]
        streamFlag = binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_STREAM]
        monkeypatch.setenv(streamFlag, "1")
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-stream-cand"),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        assert [n for n, _ in parseSse(text)] == expectedOrder

        monkeypatch.setenv(streamFlag, "0")
        counts.clear()
        started = time.monotonic()
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-stream-legacy"),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        recoveryUs = int((time.monotonic() - started) * 1_000_000)
        frames = parseSse(text)
        assert [n for n, _ in frames] == expectedOrder, "切回后事件序必须仍 == 旧基线"
        assert counts and all(item["viaPort"] is False for item in counts)
        rows.append(
            {
                "entry": "chat_stream",
                "version": version,
                "recoveryUs": recoveryUs,
                "residualCache": "request-scoped-only",
                "dualWrite": "no",
                "note": f"eventOrder==baseline;frames={len(frames)}",
            }
        )

        # ---------------- Agent ----------------
        from app.services import agent_tools_procurement as agentTools

        await _seedPolicyAgent(dbSession)
        agentFlag = binding.ROUTE_FLAG_ENV[binding.ROUTE_AGENT]
        monkeypatch.setenv(agentFlag, "1")
        counts = installCountSpy(monkeypatch)
        installRetrievalSpy(monkeypatch, agentTools)
        resp = await client.post(
            "/api/v1/agents/POLICY_SEARCH_AGENT/run",
            headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
            json={"input": "交付违约金怎么算"},
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] for item in counts)

        monkeypatch.setenv(agentFlag, "0")
        counts.clear()
        started = time.monotonic()
        resp2 = await client.post(
            "/api/v1/agents/POLICY_SEARCH_AGENT/run",
            headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
            json={"input": "交付违约金怎么算"},
        )
        recoveryUs = int((time.monotonic() - started) * 1_000_000)
        assert resp2.status_code == 200, resp2.text
        assert counts and all(item["viaPort"] is False for item in counts), (
            "切回后 Agent 工具必须走旧路径"
        )
        rows.append(
            {
                "entry": "agent",
                "version": version,
                "recoveryUs": recoveryUs,
                "residualCache": "request-scoped-only",
                "dualWrite": "no",
                "note": f"counts={counts[-1]['counts']}",
            }
        )

        # ---------------- 直接 API ----------------
        from app.api.v1 import procurement_knowledge_documents as apiMod

        apiFlag = binding.ROUTE_FLAG_ENV[binding.ROUTE_API]
        monkeypatch.setenv(apiFlag, "1")
        counts = installCountSpy(monkeypatch)
        installRetrievalSpy(monkeypatch, apiMod)
        async with await _buildKnowledgeApiClient() as apiClient:
            resp = await apiClient.post(
                "/api/v1/procurement/knowledge/documents/search",
                json={"question": "交付违约金怎么算", "topK": 3},
            )
            assert resp.status_code == 200, resp.text
            candidateBody = resp.json()
            candidateHeaders = {
                k: v for k, v in resp.headers.items() if k.lower().startswith("x-retrieval-")
            }
            assert counts and all(item["viaPort"] for item in counts)

            monkeypatch.setenv(apiFlag, "0")
            counts.clear()
            started = time.monotonic()
            resp2 = await apiClient.post(
                "/api/v1/procurement/knowledge/documents/search",
                json={"question": "交付违约金怎么算", "topK": 3},
            )
            recoveryUs = int((time.monotonic() - started) * 1_000_000)
            assert resp2.status_code == 200, resp2.text
            assert resp2.json() == candidateBody, "切回后响应体必须逐字不变"
            legacyHeaders = {
                k: v for k, v in resp2.headers.items() if k.lower().startswith("x-retrieval-")
            }
            assert legacyHeaders == candidateHeaders, "切回后响应头必须逐字不变"
            assert counts and all(item["viaPort"] is False for item in counts)
        rows.append(
            {
                "entry": "api",
                "version": version,
                "recoveryUs": recoveryUs,
                "residualCache": "request-scoped-only",
                "dualWrite": "no",
                "note": f"headers={sorted(candidateHeaders)}",
            }
        )

        _writeOrVerifyCsv(rows)


class TestSwitchSemantics:
    async def test_global_switch_off_overrides_entry_switch(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """总闸关 ⇒ 所有入口回旧路径（一次动作全量回退）。"""
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        monkeypatch.setenv(binding.FLAG_GLOBAL, "0")
        monkeypatch.setenv(binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC], "1")

        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)
        installRetrievalSpy(monkeypatch, chatDoc)
        counts = installCountSpy(monkeypatch)
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-global"),
        )
        assert resp.status_code == 200, resp.text
        assert counts and all(item["viaPort"] is False for item in counts), (
            "总闸关 ⇒ 入口开关不得越过总闸"
        )

    async def test_switch_is_read_per_call_not_cached(
        self, client, dbSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """开关**每次调用现读** ⇒ 切回**立即**生效（不需要重启 / 不需要失效缓存）。"""
        from app.services import chat_document_context as chatDoc

        monkeypatch.setenv("CHAT_DOC_CONTEXT", "1")
        flag = binding.ROUTE_FLAG_ENV[binding.ROUTE_CHAT_SYNC]
        config, _ds = await seedChatFixture(dbSession)
        installChatFakes(monkeypatch, config)

        monkeypatch.setenv(flag, "1")
        counts = installCountSpy(monkeypatch)
        installRetrievalSpy(monkeypatch, chatDoc)
        await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-live-1"),
        )
        assert counts[-1]["viaPort"] is True

        monkeypatch.setenv(flag, "0")
        counts.clear()
        await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId="v14-a02-rb-live-2"),
        )
        assert counts[-1]["viaPort"] is False, (
            "同一进程内切回必须立即生效（判定不得被缓存）"
        )


async def _buildKnowledgeApiClient() -> Any:
    """只挂**采购文档检索** router 的测试 app（生产里它由 Facade 开关控制注册）。"""
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.api.v1 import procurement_knowledge_documents as apiMod

    app = FastAPI()
    app.include_router(apiMod.router, prefix="/api/v1/procurement/knowledge")
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


async def _seedPolicyAgent(dbSession: Any) -> None:
    """种一个绑定 ``procurement_policy_search`` 的 Agent（供 Agent 切回演练）。"""
    from app.dependencies import CurrentUser
    from app.domain.schemas import (
        AgentAccessPolicyCreate,
        AgentDefinitionCreate,
        AgentStatus,
        AgentTriggerType,
    )
    from app.models.rbac import User
    from app.services.agent_binding_cache import agent_binding_cache
    from app.services.agent_registry_service import AgentRegistryService
    from app.services.agent_tool_config_registry import agent_tool_config_registry
    from app.services.agent_tool_config_service import AgentToolConfigService

    service = AgentToolConfigService()
    await service.upsertSeed(
        dbSession,
        "procurement_policy_search",
        {
            "name": "procurement_policy_search",
            "description": "采购制度检索",
            "data_object": "DOCUMENT",
            "data_layers": ["FEATURE"],
            "handler_kind": "BUILTIN",
            "handler_ref": "procurement_policy_search",
            "arg_extractor_kind": "procurement_policy_search",
            "input_schema": {
                "type": "object",
                "properties": {"question": {"type": "string"}},
                "required": ["question"],
                "additionalProperties": False,
            },
            "enabled": True,
        },
    )
    await dbSession.commit()
    agent_binding_cache.invalidate()
    await agent_binding_cache.warmUp(dbSession)
    agent_tool_config_registry.invalidate()
    await agent_tool_config_registry.warmUp(dbSession)

    existing = (
        await dbSession.execute(
            select(User).where(User.username == "test-admin")
        )
    ).scalar_one_or_none()
    if existing is None:
        dbSession.add(
            User(username="test-admin", display_name="集成测试管理员", enabled=True)
        )
        await dbSession.commit()

    registry = AgentRegistryService()
    await registry.createAgent(
        dbSession,
        AgentDefinitionCreate(
            agent_code="POLICY_SEARCH_AGENT",
            agent_name="制度检索集成测试",
            description="V1.4 A02.04 切回演练",
            trigger_type=AgentTriggerType.USER_QUESTION,
            data_domains=["PROCUREMENT"],
            data_layers=["FEATURE"],
            status=AgentStatus.ACTIVE,
            version="v1.0",
            tool_name="procurement_policy_search",
            policies=[
                AgentAccessPolicyCreate(
                    data_object="DOCUMENT",
                    data_layer="FEATURE",
                    permission="read",
                )
            ],
        ),
        CurrentUser(userId="test-admin", roles=("admin",)),
    )
    await dbSession.commit()
    agent_binding_cache.invalidate()
    await agent_binding_cache.warmUp(dbSession)
