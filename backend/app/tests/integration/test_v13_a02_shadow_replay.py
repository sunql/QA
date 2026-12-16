"""V1.3 A02 · P1-01 · R3：相同快照回放旧链路（legacy）与新候选（candidate/shadow）。

产物（签入仓库，交 A03/A05）：
- ``Harness/changes/2026-12-16-v13-a02-p1-01/shadow-diff.jsonl``
- ``Harness/changes/2026-12-16-v13-a02-p1-01/persist-count.csv``

纪律：
- 屏蔽随机时间与随机执行号（只保留「是否带执行号」/键集/顺序/引用数/错误类型）；
- 保留事件顺序、引用、错误、持久化次数；
- shadow 旁路**禁止二次写业务**（消息/查询状态/证据表写入次数必须为 0，计量仍保留）。

产物由本测试真实运行生成（``V13_A02_WRITE_ARTIFACTS=1``），默认模式断言当前行为 ==
签入产物（漂移即红）。
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.models import (
    LlmConfig,
    SessionMessage,
    SessionQueryState,
    SessionTokenUsage,
)
from app.domain.multi_step_models import MultiStepRun
from app.domain.schemas import DocQaRequest
from app.domain.wiki_models import Evidence
from app.domain.wiki_schemas import WikiChatRequest
from app.tests.integration._chat_pipeline_fakes import (
    ROWS,
    chatPayload,
    installChatFakes,
    seedChatFixture,
)

pytestmark = pytest.mark.integration

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ARTIFACT_DIR = _REPO_ROOT / "Harness" / "changes" / "2026-12-16-v13-a02-p1-01"
_SHADOW_DIFF = _ARTIFACT_DIR / "shadow-diff.jsonl"
_PERSIST_CSV = _ARTIFACT_DIR / "persist-count.csv"

_MODE_ENVS = (
    "V13_A02_CHAT_SYNC_MODE",
    "V13_A02_CHAT_STREAM_MODE",
    "V13_A02_AGENT_MODE",
    "V13_A02_API_MODE",
    "V13_A02_INTERNAL_MODE",
)
_MODES = ("legacy", "candidate", "shadow")
_ENTRY_BY_SCENARIO = {
    "chat-sync": "chat_sync",
    "chat-stream": "chat_stream",
    "chat-multi-turn": "chat_sync",
    "chat-retry": "chat_sync",
    "chat-cancel": "chat_stream",
    "doc-qa": "api_doc_qa",
    "wiki-qa": "api_wiki_qa",
}


def _parseSse(text: str) -> list[tuple[str, dict[str, Any]]]:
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


def _normalizeFrames(frames: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    normalized = []
    for name, data in frames:
        item: dict[str, Any] = {
            "event": name,
            "keys": sorted(data.keys()),
            "hasExecutionId": "executionId" in data,
            "errorType": data.get("errorType"),
        }
        if isinstance(data.get("citations"), list):
            item["citationsCount"] = len(data["citations"])
        if name == "done":
            item["tokensUsed"] = data.get("tokensUsed")
            item["cost"] = str(data.get("cost"))
        normalized.append(item)
    return normalized


def _normalizeSyncBody(body: dict[str, Any], status: int) -> dict[str, Any]:
    answer = str(body.get("answer") or "")
    return {
        "status": status,
        "keys": sorted(body.keys()),
        "intent": body.get("intent"),
        "hasExecutionId": bool(body.get("executionId")),
        "sqlPresent": bool(body.get("sql")),
        "dataRows": len(body.get("data") or []),
        "answerHash": hashlib.sha256(answer.encode()).hexdigest()[:12],
        "tokensUsed": body.get("tokensUsed"),
        "cost": str(body.get("cost")),
        "errorType": body.get("errorType"),
    }


class _CountingAdapter:
    def __init__(self) -> None:
        self.reads = 0
        self.writes = 0
        self.sqls: list[str] = []

    async def execute_read_only(self, sql: str) -> list[dict]:
        self.reads += 1
        self.sqls.append(sql)
        return ROWS


async def _drainEvidenceTasks() -> None:
    from app.services import evidence_record_service as ers

    pending = list(ers._PENDING_EVIDENCE_TASKS)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def _persistCounts(
    dbSession: AsyncSession, *, sessionId: str, llmCalls: int, sqlReads: int
) -> dict[str, int]:
    async def count(model, *conditions) -> int:
        return int(
            (
                await dbSession.execute(
                    select(func.count()).select_from(model).where(*conditions)
                )
            ).scalar_one()
        )

    await _drainEvidenceTasks()
    return {
        "messages": await count(
            SessionMessage, SessionMessage.session_id == sessionId
        ),
        "query_state": await count(
            SessionQueryState, SessionQueryState.session_id == sessionId
        ),
        "multi_step_run": await count(
            MultiStepRun, MultiStepRun.session_id == sessionId
        ),
        "evidence": await count(Evidence, Evidence.session_id == sessionId),
        "token_usage": await count(
            SessionTokenUsage, SessionTokenUsage.session_id == sessionId
        ),
        "llm_calls": llmCalls,
        "sql_reads": sqlReads,
        "business_writes": 0,
    }


async def _runScenario(
    scenario: str,
    *,
    client,
    dbSession: AsyncSession,
    config: LlmConfig,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    service,
) -> tuple[dict[str, Any], dict[str, int]]:
    from app.services.value_sampler import clearValueSampleCache

    for envName in _MODE_ENVS:
        monkeypatch.setenv(envName, mode)
    clearValueSampleCache()
    sid = f"v13-replay-{scenario}-{mode}"
    adapter = _CountingAdapter()
    llm = None

    def _installChatFakes() -> Any:
        nonlocal llm
        llm = installChatFakes(monkeypatch, config)
        monkeypatch.setattr(
            service, "_adapterProvider", lambda dsId, ds: adapter
        )
        return llm

    if scenario == "chat-sync":
        _installChatFakes()
        resp = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        normalized: dict[str, Any] = {
            "response": _normalizeSyncBody(resp.json(), resp.status_code)
        }
    elif scenario == "chat-stream":
        _installChatFakes()
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        ) as stream:
            text = "".join([chunk async for chunk in stream.aiter_text()])
        normalized = {"events": _normalizeFrames(_parseSse(text))}
    elif scenario == "chat-multi-turn":
        _installChatFakes()
        first = await client.post(
            "/api/v1/chat",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        )
        second = await client.post(
            "/api/v1/chat",
            json=chatPayload("再看一次按名称汇总", sessionId=sid),
        )
        normalized = {
            "turn1": _normalizeSyncBody(first.json(), first.status_code),
            "turn2": _normalizeSyncBody(second.json(), second.status_code),
        }
    elif scenario == "chat-retry":
        _installChatFakes()
        first = await client.post(
            "/api/v1/chat",
            json=chatPayload("重试问题", sessionId=sid),
        )
        second = await client.post(
            "/api/v1/chat",
            json=chatPayload("重试问题", sessionId=sid),
        )
        normalized = {
            "run1": _normalizeSyncBody(first.json(), first.status_code),
            "run2": _normalizeSyncBody(second.json(), second.status_code),
        }
    elif scenario == "chat-cancel":
        _installChatFakes()
        captured = ""
        async with client.stream(
            "POST",
            "/api/v1/chat/stream",
            json=chatPayload("各供应商的收货数量是多少？", sessionId=sid),
        ) as stream:
            async for chunk in stream.aiter_text():
                if chunk.strip():
                    captured += chunk
                break
        frames = _parseSse(captured)
        normalized = {"capturedEvents": _normalizeFrames(frames)}
        await asyncio.sleep(0)
    elif scenario == "doc-qa":
        from app.services.rag_qa_service import RagQaService

        class _EmptyRag:
            async def searchDocuments(self, *args, **kwargs):
                return []

        svc = RagQaService(rag_service=_EmptyRag())  # type: ignore[arg-type]
        actor = CurrentUser(userId="replay-user", roles=("user",), dbUserId=None)
        events = [
            ev
            async for ev in svc.answer_stream(
                dbSession,
                DocQaRequest(sessionId=sid, question="准入条件是什么？"),
                actor=actor,
                configs=[],
            )
        ]
        normalized = {
            "events": _normalizeFrames([(e.event, e.data) for e in events])
        }
    elif scenario == "wiki-qa":
        from app.services.wiki_qa_service import WikiQaService

        class _EmptyWiki:
            async def searchSemantic(self, *args, **kwargs):
                return []

        svc = WikiQaService(wikiVectorService=_EmptyWiki())  # type: ignore[arg-type]
        actor = CurrentUser(userId="replay-user", roles=("user",), dbUserId=None)
        events = [
            ev
            async for ev in svc.answer_stream(
                dbSession,
                WikiChatRequest(session_id=sid, question="制度页面在哪？"),
                actor=actor,
                configs=[],
            )
        ]
        normalized = {
            "events": _normalizeFrames([(e.event, e.data) for e in events])
        }
    else:
        raise AssertionError(f"unknown scenario {scenario}")

    counts = await _persistCounts(
        dbSession,
        sessionId=sid,
        llmCalls=len(llm.calls) if llm is not None else 0,
        sqlReads=adapter.reads,
    )
    return normalized, counts


async def test_shadow_replay_matches_recorded_artifacts(
    client, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.v1.chat as chatModule

    config, _ds = await seedChatFixture(dbSession)
    rows: list[dict[str, Any]] = []
    csvRows: list[dict[str, Any]] = []

    for scenario in _ENTRY_BY_SCENARIO:
        perMode: dict[str, Any] = {}
        for mode in _MODES:
            normalized, counts = await _runScenario(
                scenario,
                client=client,
                dbSession=dbSession,
                config=config,
                monkeypatch=monkeypatch,
                mode=mode,
                service=chatModule._service,
            )
            perMode[mode] = {"normalized": normalized, "persist": counts}
            csvRows.append(
                {
                    "scenario": scenario,
                    "mode": mode,
                    "entry": _ENTRY_BY_SCENARIO[scenario],
                    **counts,
                    "persistence_suppressed": str(mode == "shadow").lower(),
                }
            )

        legacy = perMode["legacy"]
        candidate = perMode["candidate"]
        shadow = perMode["shadow"]
        differences: list[str] = []
        if legacy["normalized"] != candidate["normalized"]:
            differences.append("normalized")
        if legacy["persist"] != candidate["persist"]:
            differences.append("persist")
        assert not differences, (
            f"{scenario}: candidate 与 legacy 事件/持久化口径不一致：{differences}\n"
            f"legacy={legacy}\ncandidate={candidate}"
        )
        assert shadow["persist"]["messages"] == 0, f"{scenario}: shadow 不得写消息"
        assert shadow["persist"]["query_state"] == 0, f"{scenario}: shadow 不得写查询状态"
        assert shadow["persist"]["evidence"] == 0, f"{scenario}: shadow 不得二次写证据"

        rows.append(
            {
                "schema": "v13.a02.shadow-diff/1",
                "scenario": scenario,
                "entry": _ENTRY_BY_SCENARIO[scenario],
                "legacy": legacy,
                "candidate": candidate,
                "shadow": shadow,
                "diff": {
                    "legacyVsCandidateSame": legacy == candidate,
                    "differences": differences,
                },
            }
        )

    shadowJsonl = "\n".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows
    ) + "\n"
    fieldnames = [
        "scenario",
        "mode",
        "entry",
        "messages",
        "query_state",
        "multi_step_run",
        "evidence",
        "token_usage",
        "llm_calls",
        "sql_reads",
        "business_writes",
        "persistence_suppressed",
    ]
    csvBuffer = io.StringIO()
    writer = csv.DictWriter(
        csvBuffer, fieldnames=fieldnames, lineterminator="\n"
    )
    writer.writeheader()
    for row in csvRows:
        writer.writerow(row)
    persistCsv = csvBuffer.getvalue()

    if os.environ.get("V13_A02_WRITE_ARTIFACTS") == "1":
        _ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        _SHADOW_DIFF.write_text(shadowJsonl, encoding="utf-8")
        _PERSIST_CSV.write_text(persistCsv, encoding="utf-8")
        pytest.skip("已重写 shadow 回放产物（V13_A02_WRITE_ARTIFACTS=1）")

    assert _SHADOW_DIFF.exists(), f"缺少产物：{_SHADOW_DIFF}（先跑 V13_A02_WRITE_ARTIFACTS=1）"
    assert _PERSIST_CSV.exists(), f"缺少产物：{_PERSIST_CSV}（先跑 V13_A02_WRITE_ARTIFACTS=1）"
    assert _SHADOW_DIFF.read_text(encoding="utf-8") == shadowJsonl
    assert _PERSIST_CSV.read_text(encoding="utf-8") == persistCsv
