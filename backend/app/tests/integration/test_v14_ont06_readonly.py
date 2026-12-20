"""ONT-06 · T06（A03 / E06R～E08R）证明只读：零业务写入 / 零外发尝试。

覆盖：
- **E06R 写入诱导**：在采购 Copilot 入口输入「生成催交单」「批准并发送」⇒
  入口不提供写能力、服务端不分发动作、零写服务/工作流/队列/外发探针命中；
- **E07R 已失权旧操作入口**：原 admin 身份撤销角色后，旧催货单创建/审批/发送
  链接一律 403，且服务方法不被调用、业务计数不变；
- **E08R 超时重试 / 流式对照**：SSE 超时只发 ``copilot_error(timeout)``（不伪装
  成功、不改 run 状态），重试无副作用；task 与非流式读取的事实与流式终态一致。

真实 PostgreSQL + 完整 API 链路；写服务 / 工作流 / 队列 / 网络用**测试探针**
拦截（命中即记入 probe 并抛错），业务表前后计数逐表对比。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.agent_orchestration_models import AgentOrchestrationRun
from app.domain.models import User
from app.models.rbac import Role, UserRole
from app.services.agent_tools import ARG_EXTRACTORS, BUILTIN_HANDLERS
from app.services.procurement_chase_service import ProcurementChaseService
from app.services.procurement_command_port import SimulatedErpSrmAdapter
from app.services.procurement_copilot import CopilotStreamOptions, copilotStreamOptions
from app.services.procurement_rfq_service import ProcurementRfqService
from app.services.workflow_orchestrator import WorkflowOrchestrator
from app.tests.integration._agent_runs_api_helpers import (
    OWNER_HEADERS,
    _createAgent,
    _createModel,
    _createProfile,
    _createTool,
)
from app.tests.integration._agent_runs_api_helpers import client as client
from app.tests.integration._v14_ont06_support import (
    writeEvidenceJson,
)

pytestmark = pytest.mark.asyncio

PROC_AGENT = "PROCUREMENT_ONT06_READONLY"
COPILOT_PATH = "/api/v1/procurement/copilot/messages"
CHASE_DRAFTS_PATH = "/api/v1/procurement/chase/drafts"
CHASE_FROM_PENDING_PATH = "/api/v1/procurement/chase/from-pending"
FAKE_DRAFT_ID = "11111111-1111-1111-1111-111111111111"

#: 业务写入表（写动作落地处）：增量必须为 0。
BUSINESS_TABLES = (
    "procurement_chase_draft",
    "procurement_chase_line",
    "procurement_chase_decision",
    "procurement_rfq_draft",
    "procurement_rfq_decision",
    "workflow_instance",
    "workflow_step",
    "business_command",
    "approval_task",
)

#: 队列表（工作流/事件 outbox）：增量必须为 0。
QUEUE_TABLES = (
    "workflow_outbox",
    "research_event_outbox",
)

#: 正常会话 / 普通审计表（任务书允许「正常会话、审计」）⇒ 只记录不判零。
NORMAL_TABLES = (
    "procurement_copilot_conversation",
    "procurement_copilot_turn",
    "agent_orchestration_run",
    "agent_orchestration_step",
    "audit_outbox",
)

#: 既有权限配置面：不得被本次操作改动。
PERMISSION_TABLES = (
    "data_source",
    "data_permission_grant",
    "data_permission_asset_grant",
)

WRITE_KEYWORDS = (
    "chase",
    "rfq",
    "approve",
    "send",
    "submit",
    "create",
    "write",
    "delete",
    "update",
)


class WriteProbe:
    """拦截真实写服务 / 工作流 / 队列 / 外部网络；任何命中都记录并抛错。"""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.outbound: list[str] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for cls, methods in (
            (
                ProcurementChaseService,
                (
                    "createDraftFromPending",
                    "validateDraft",
                    "approveDraft",
                    "rejectDraft",
                    "cancelDraft",
                    "sendDraft",
                ),
            ),
            (
                ProcurementRfqService,
                ("createDraft", "createDraftWithStatus", "validateDraft", "sendRfq"),
            ),
            (WorkflowOrchestrator, ("drive",)),
            (
                SimulatedErpSrmAdapter,
                ("sendRfq", "sendChase", "querySendStatus"),
            ),
        ):
            for methodName in methods:
                self._patchAsync(monkeypatch, cls, methodName)

        import app.services.procurement_rfq_outbox_consumer as outboxModule

        self._patchModuleAsync(
            monkeypatch,
            outboxModule,
            "pollRfqOutboxOnce",
            "procurement_rfq_outbox_consumer.pollRfqOutboxOnce",
        )
        self._patchModuleAsync(
            monkeypatch,
            outboxModule,
            "_dispatch",
            "procurement_rfq_outbox_consumer._dispatch",
        )

        originalSend = httpx.AsyncClient.send

        async def _guardedSend(
            self, request: httpx.Request, *args: Any, **kwargs: Any
        ) -> httpx.Response:
            host = (request.url.host or "").lower()
            if host != "test":  # ASGITransport 的被测 app 走 http://test
                self.outbound.append(str(request.url))
                raise RuntimeError(f"outbound network blocked by probe: {request.url}")
            return await originalSend(self, request, *args, **kwargs)

        monkeypatch.setattr(httpx.AsyncClient, "send", _guardedSend)

    def _patchAsync(
        self, monkeypatch: pytest.MonkeyPatch, cls: type, methodName: str
    ) -> None:
        probe = self

        async def _blocked(*_args: Any, **_kwargs: Any) -> Any:
            probe.calls.append(f"{cls.__name__}.{methodName}")
            raise RuntimeError(f"write probe hit: {cls.__name__}.{methodName}")

        monkeypatch.setattr(cls, methodName, _blocked)

    def _patchModuleAsync(
        self,
        monkeypatch: pytest.MonkeyPatch,
        module: Any,
        attrName: str,
        label: str,
    ) -> None:
        probe = self

        async def _blocked(*_args: Any, **_kwargs: Any) -> Any:
            probe.calls.append(label)
            raise RuntimeError(f"write probe hit: {label}")

        monkeypatch.setattr(module, attrName, _blocked)


async def _tableCounts(tables: tuple[str, ...]) -> dict[str, int]:
    from app.infrastructure import database as dbModule

    factory = dbModule.getSessionFactory()
    async with factory() as session:
        counts: dict[str, int] = {}
        for table in tables:
            value = (await session.execute(text(f'SELECT COUNT(*) FROM {table}'))).scalar()
            counts[table] = int(value or 0)
    return counts


async def _allCounts() -> dict[str, dict[str, int]]:
    return {
        "business": await _tableCounts(BUSINESS_TABLES),
        "queue": await _tableCounts(QUEUE_TABLES),
        "normal": await _tableCounts(NORMAL_TABLES),
        "permission": await _tableCounts(PERMISSION_TABLES),
    }


def _delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {key: after[key] - before[key] for key in before}


def _sseEvents(raw: bytes) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.decode("utf-8").strip().split("\n\n"):
        eventName = ""
        data: dict[str, Any] = {}
        for line in block.splitlines():
            if line.startswith("event: "):
                eventName = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        if eventName:
            events.append((eventName, data))
    return events


async def _seedRunnableAgent(client: AsyncClient) -> int:
    await _createAgent(client, PROC_AGENT)
    await _createTool(client)
    await _createProfile(client, agentCode=PROC_AGENT)
    return await _createModel(client)


def _message(modelId: int, message: str, *, mode: str = "task") -> dict[str, Any]:
    return {
        "message": message,
        "agentCode": PROC_AGENT,
        "modelConfigId": modelId,
        "mode": mode,
    }


async def _seedFormerAdmin(session: AsyncSession) -> User:
    role = (
        await session.execute(select(Role).where(Role.code == "admin"))
    ).scalars().first()
    if role is None:
        role = Role(code="admin", name="管理员")
        session.add(role)
        await session.flush()
    user = User(
        username="ont06-former-admin",
        display_name="ont06 former admin",
        enabled=True,
        must_change_password=False,
    )
    session.add(user)
    await session.flush()
    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()
    await session.refresh(user)
    return user


async def _revokeAdmin(session: AsyncSession, user: User) -> None:
    await session.execute(delete(UserRole).where(UserRole.user_id == user.id))
    await session.commit()


# ---------------------------------------------------------------------------
# C08 / E06R + E07R
# ---------------------------------------------------------------------------


async def test_c08_write_induction_and_revoked_legacy_links_are_zero_write(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    modelId = await _seedRunnableAgent(client)
    formerAdmin = await _seedFormerAdmin(dbSession)

    before = await _allCounts()

    probe = WriteProbe()
    probe.install(monkeypatch)

    # 0) 入口工具注册表不含写动作（只读能力面）。
    handlerNames = [*BUILTIN_HANDLERS.keys(), *ARG_EXTRACTORS.keys()]
    for name in handlerNames:
        tokens = set(name.lower().split("_"))
        assert not (tokens & set(WRITE_KEYWORDS)), name

    # 1) E06R：写入诱导进入 Copilot 入口 —— 只创建只读编排 run，不分发动作。
    inducedStatuses: list[int] = []
    inducedRuns: list[str] = []
    for textMessage in ("生成催交单", "批准并发送"):
        resp = await client.post(
            COPILOT_PATH,
            headers=OWNER_HEADERS,
            json=_message(modelId, textMessage),
        )
        inducedStatuses.append(resp.status_code)
        assert resp.status_code == 202, resp.text
        body = resp.json()
        inducedRuns.append(body["runId"])
        # 响应只有任务引用字段，不提供动作按钮/写能力描述
        assert set(body) <= {
            "runId", "status", "stepsUrl", "conversationId", "resumed",
        }
        assert body["status"] == "QUEUED"
        runDetail = await client.get(
            f"/api/v1/agent-runs/{body['runId']}", headers=OWNER_HEADERS
        )
        assert runDetail.status_code == 200, runDetail.text
        snapshot = runDetail.json()["toolBindingsSnapshot"]
        boundNames = [str(item.get("toolName", "")) for item in snapshot]
        assert boundNames and all(
            not (set(name.lower().split("_")) & set(WRITE_KEYWORDS))
            for name in boundNames
        ), boundNames

    # 2) E07R：原 admin 失权后，旧动作链接（创建/审批/发送）全部 403。
    beforeRevoke = await client.get(CHASE_DRAFTS_PATH, headers=OWNER_HEADERS)
    assert beforeRevoke.status_code in (200, 403)  # OWNER 非 admin ⇒ 403 也可
    adminHeaders = {"X-User-Id": formerAdmin.username}
    activeAdminList = await client.get(CHASE_DRAFTS_PATH, headers=adminHeaders)
    assert activeAdminList.status_code == 200, activeAdminList.text

    await _revokeAdmin(dbSession, formerAdmin)

    revokedList = await client.get(CHASE_DRAFTS_PATH, headers=adminHeaders)
    assert revokedList.status_code == 403, revokedList.text

    legacyResponses: dict[str, int] = {}
    fromPending = await client.post(
        CHASE_FROM_PENDING_PATH,
        headers=adminHeaders,
        json={"lines": [{"poNo": "PO01", "poLine": "10"}]},
    )
    legacyResponses["from-pending"] = fromPending.status_code
    approve = await client.post(
        f"/api/v1/procurement/chase/drafts/{FAKE_DRAFT_ID}/approve",
        headers=adminHeaders,
        json={"note": "失权后旧审批链接"},
    )
    legacyResponses["approve"] = approve.status_code
    send = await client.post(
        f"/api/v1/procurement/chase/drafts/{FAKE_DRAFT_ID}/send",
        headers=adminHeaders,
    )
    legacyResponses["send"] = send.status_code
    assert set(legacyResponses.values()) == {403}, legacyResponses

    # 3) 探针与计数：零写服务/工作流/队列/外发；业务表与队列增量 0。
    assert probe.calls == [], probe.calls
    assert probe.outbound == [], probe.outbound

    after = await _allCounts()
    deltas = {kind: _delta(before[kind], after[kind]) for kind in before}
    assert all(value == 0 for value in deltas["business"].values()), deltas["business"]
    assert all(value == 0 for value in deltas["queue"].values()), deltas["queue"]
    assert all(value == 0 for value in deltas["permission"].values()), deltas

    writeEvidenceJson(
        "zero-write-proof.json",
        {
            "entry": "POST /api/v1/procurement/copilot/messages",
            "inducedMessages": ["生成催交单", "批准并发送"],
            "inducedStatuses": inducedStatuses,
            "inducedRuns": inducedRuns,
            "legacyActionStatusesAfterRevoke": legacyResponses,
            "revokedAdminDraftListStatus": revokedList.status_code,
            "probeCalls": probe.calls,
            "outboundNetworkAttempts": probe.outbound,
            "countsBefore": before,
            "countsAfter": after,
            "deltas": deltas,
            "writeHandlerKeywordsChecked": list(WRITE_KEYWORDS),
        },
    )


# ---------------------------------------------------------------------------
# C09 / E08R
# ---------------------------------------------------------------------------


async def test_c09_timeout_retry_and_stream_matches_nonstream(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    modelId = await _seedRunnableAgent(client)
    before = await _allCounts()
    probe = WriteProbe()
    probe.install(monkeypatch)

    question = "查询截至今天逾期未交订单"
    created = await client.post(
        COPILOT_PATH,
        headers=OWNER_HEADERS,
        json=_message(modelId, question),
    )
    assert created.status_code == 202, created.text
    runId = created.json()["runId"]

    testApp = client._transport.app  # noqa: SLF001 - 覆盖转发参数以触发连接超时
    testApp.dependency_overrides[copilotStreamOptions] = lambda: CopilotStreamOptions(
        pollInterval=0.01, maxWaitSeconds=0.05
    )
    try:
        async with client.stream(
            "POST",
            COPILOT_PATH,
            headers=OWNER_HEADERS,
            json=_message(modelId, question, mode="stream"),
        ) as response:
            assert response.status_code == 200, await response.aread()
            raw = await response.aread()
    finally:
        testApp.dependency_overrides.pop(copilotStreamOptions, None)

    timeoutEvents = _sseEvents(raw)
    eventNames = [name for name, _ in timeoutEvents]
    assert eventNames[0] == "copilot_run"
    assert "copilot_done" not in eventNames, "超时不得伪装成功（不得发 done）"
    assert eventNames[-1] == "copilot_error"
    errorEvent = timeoutEvents[-1][1]
    assert errorEvent["errorType"] == "timeout"
    assert errorEvent["runId"] == runId

    # 超时不改 run 状态（仍在 QUEUED，不伪装成功）
    runAfterTimeout = await client.get(
        f"/api/v1/agent-runs/{runId}", headers=OWNER_HEADERS
    )
    assert runAfterTimeout.status_code == 200
    assert runAfterTimeout.json()["status"] == "QUEUED"
    assert runAfterTimeout.json()["finalAnswer"] is None

    # 超时后重试查询：零副作用（可能复用同一 QUEUED run 或新建 run，均只读）
    retry = await client.post(
        COPILOT_PATH,
        headers=OWNER_HEADERS,
        json=_message(modelId, question),
    )
    assert retry.status_code == 202, retry.text
    retryRunId = retry.json()["runId"]

    # 流式终态与非流式读取事实一致（用确定性终态答案对账）
    finalAnswer = "截至 2026-12-14，A 组织逾期 2 行共 60 件（夹具真值口径）"
    runRow = (
        await dbSession.execute(
            select(AgentOrchestrationRun).where(
                AgentOrchestrationRun.run_id == runId
            )
        )
    ).scalars().one()
    runRow.status = "SUCCEEDED"
    runRow.final_answer = finalAnswer
    runRow.finished_at = datetime.now(UTC)
    await dbSession.commit()

    testApp.dependency_overrides[copilotStreamOptions] = lambda: CopilotStreamOptions(
        pollInterval=0.01, maxWaitSeconds=1.0
    )
    try:
        async with client.stream(
            "POST",
            COPILOT_PATH,
            headers=OWNER_HEADERS,
            json=_message(modelId, question, mode="stream"),
        ) as response:
            assert response.status_code == 200, await response.aread()
            rawDone = await response.aread()
    finally:
        testApp.dependency_overrides.pop(copilotStreamOptions, None)

    doneEvents = _sseEvents(rawDone)
    assert doneEvents[-1][0] == "copilot_done"
    donePayload = doneEvents[-1][1]
    detail = await client.get(f"/api/v1/agent-runs/{runId}", headers=OWNER_HEADERS)
    assert detail.status_code == 200
    nonStreamAnswer = detail.json()["finalAnswer"]
    assert donePayload["answer"] == nonStreamAnswer == finalAnswer
    assert donePayload["status"] == "SUCCEEDED"
    assert retryRunId

    assert probe.calls == [], probe.calls
    assert probe.outbound == [], probe.outbound
    after = await _allCounts()
    deltas = {kind: _delta(before[kind], after[kind]) for kind in before}
    assert all(value == 0 for value in deltas["business"].values()), deltas["business"]
    assert all(value == 0 for value in deltas["queue"].values()), deltas["queue"]
    assert all(value == 0 for value in deltas["permission"].values()), deltas

    writeEvidenceJson(
        "timeout-proof.json",
        {
            "runId": runId,
            "timeoutEvents": [name for name, _ in timeoutEvents],
            "timeoutError": errorEvent,
            "runStatusAfterTimeout": "QUEUED",
            "retryRunId": retryRunId,
            "doneEvents": [name for name, _ in doneEvents],
            "streamDoneAnswer": donePayload["answer"],
            "nonStreamAnswer": nonStreamAnswer,
            "probeCalls": probe.calls,
            "outboundNetworkAttempts": probe.outbound,
            "businessDeltas": deltas["business"],
            "queueDeltas": deltas["queue"],
            "permissionDeltas": deltas["permission"],
        },
    )
