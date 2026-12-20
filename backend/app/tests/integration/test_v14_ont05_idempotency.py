"""ONT-05 幂等 / 并发 / 故障恢复 / 运行追踪（C07–C11）。

真实 PostgreSQL + 完整 API 链路；两个独立 HTTP 客户端并发（DI 每请求独立会话）
并由 ``CLAIM_BARRIER`` 同步到抢占前（禁止串行冒充并发）。

⚠️ 本文件为**新增 integration 文件** ⇒ 合并后需重算 CI 基线。
"""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

import app.services.ont05_execution_service as execModule
from app.config import getSettings
from app.domain.ont05_models import (
    Ont05Capability,
    Ont05Intent,
    Ont05SimulationResult,
)
from app.infrastructure import database as dbModule
from app.services import ont05_clock
from app.services.ont05_execution_service import resetTestHooks
from app.services.ont05_simulation import simulationProcessor
from app.tests import _pg_support
from app.tests._ont05_probe import Ont05Probe
from app.tests._ont05_support import (
    ACTION_ID,
    USER_A_APPROVER,
    USER_A_OP,
    USER_B_OP,
    dryRunBody,
    executeBody,
    headers,
    seedOnt05,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/ontology-actions"


@pytest.fixture(autouse=True)
def _ont05Env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS", "true")
    getSettings.cache_clear()
    ont05_clock.resetNowProvider()
    resetTestHooks()
    simulationProcessor.reset()
    yield
    resetTestHooks()
    ont05_clock.resetNowProvider()
    simulationProcessor.reset()
    getSettings.cache_clear()


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch):
    """本模块的 client 覆盖：先开 ONT-05 开关再 buildTestApp。"""
    monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS", "true")
    getSettings.cache_clear()
    async for ac in _pg_support.pgApiClient():
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def probe(monkeypatch: pytest.MonkeyPatch) -> Ont05Probe:
    item = Ont05Probe()
    item.install(monkeypatch)
    return item


@pytest.fixture()
async def seeded(client: AsyncClient, dbSession: AsyncSession) -> dict[str, Any]:
    return await seedOnt05(dbSession)


async def _count(session: AsyncSession, sql: str) -> int:
    await session.commit()
    value = (await session.execute(text(sql))).scalar_one()
    await session.commit()
    return int(value)


async def _approvedGrant(
    client: AsyncClient, *, requestPrefix: str
) -> dict[str, Any]:
    dry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(requestId=f"{requestPrefix}-dry"),
    )
    assert dry.status_code == 200, dry.text
    dryBody = dry.json()
    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dryBody["previewId"], "requestId": f"{requestPrefix}-grant"},
    )
    assert grant.status_code == 200, grant.text
    grantId = grant.json()["grantId"]
    approve = await client.post(
        f"{BASE}/grants/{grantId}/approve",
        headers=headers(USER_A_APPROVER),
        json={"requestId": f"{requestPrefix}-approve"},
    )
    assert approve.status_code == 200, approve.text
    return {
        "dry": dryBody,
        "grantId": grantId,
        "intentId": dryBody["intentId"],
        "runId": dryBody["runId"],
        "previewId": dryBody["previewId"],
    }


# ---------------------------------------------------------------------------
# C07 跨入口同意图并发
# ---------------------------------------------------------------------------


async def test_c07_两会话同意图并发只产生一条结果且处理器仅调用一次(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c07")
    arrived = {"count": 0}
    release = asyncio.Event()

    async def barrier() -> None:
        arrived["count"] += 1
        if arrived["count"] >= 2:
            release.set()
        await asyncio.wait_for(release.wait(), timeout=5.0)

    monkeypatch.setattr(execModule, "CLAIM_BARRIER", barrier)
    transport = client._transport  # noqa: SLF001 - 共享同一 ASGI app，两个独立 HTTP 会话
    async with AsyncClient(transport=transport, base_url="http://test") as second:
        webCall = client.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=prepared["intentId"],
                grantId=prepared["grantId"],
                requestId="c07-web",
                entryPoint="WEB",
            ),
        )
        agentCall = second.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=prepared["intentId"],
                grantId=prepared["grantId"],
                requestId="c07-agent",
                entryPoint="AGENT",
            ),
        )
        webResp, agentResp = await asyncio.gather(webCall, agentCall)
    assert arrived["count"] == 2, "两请求未同步到抢占前（禁止串行冒充并发）"
    assert webResp.status_code == 200, webResp.text
    assert agentResp.status_code == 200, agentResp.text
    assert webResp.json()["simulationId"] == agentResp.json()["simulationId"]
    assert simulationProcessor.calls == 1
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 1
    intent = (
        await dbSession.execute(
            select(Ont05Intent).where(Ont05Intent.intent_id == prepared["intentId"])
        )
    ).scalar_one()
    assert intent.status == "COMMITTED"
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=1, expectedSandboxSimulations=1
    )


# ---------------------------------------------------------------------------
# C08 提交后丢响应 + 换 requestId 查回
# ---------------------------------------------------------------------------


async def test_c08_提交后丢响应换requestId查回原结果不重复执行(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c08")

    def loseResponse(_ctx: dict[str, Any]) -> None:
        raise RuntimeError("lost response after commit")

    monkeypatch.setattr(execModule, "TEST_AFTER_COMMIT_HOOK", loseResponse)
    try:
        first = await client.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=prepared["intentId"],
                grantId=prepared["grantId"],
                requestId="c08-first",
            ),
        )
        assert first.status_code >= 500
    except RuntimeError as exc:
        assert "lost response" in str(exc)
    simulationId = (
        await dbSession.execute(text("SELECT simulation_id FROM ont05_simulation_result"))
    ).scalar_one()
    second = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c08-new-request-id",
        ),
    )
    assert second.status_code == 200, second.text
    assert second.json()["simulationId"] == simulationId
    queried = await client.get(
        f"{BASE}/intents/{prepared['intentId']}/execution",
        headers=headers(USER_A_OP),
    )
    assert queried.status_code == 200
    assert queried.json()["simulationId"] == simulationId
    assert simulationProcessor.calls == 1
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 1
    assert (
        await _count(
            dbSession,
            "SELECT count(*) FROM ont05_sandbox_audit WHERE action = 'SIMULATION_COMMITTED'",
        )
        == 1
    )
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=1, expectedSandboxSimulations=1
    )


# ---------------------------------------------------------------------------
# C09 同一意图改目标 / 参数 / 授权不匹配
# ---------------------------------------------------------------------------


async def test_c09_同一意图改参数或目标被拒且无新增结果(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c09")
    changed = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            quantity=4,
            requestId="c09-param",
        ),
    )
    assert changed.status_code == 409
    assert changed.json()["details"]["code"] == "INTENT_CONFLICT"
    retargeted = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            itemCode="X-02",
            quantity=3,
            requestId="c09-target",
        ),
    )
    assert retargeted.status_code == 409
    assert retargeted.json()["details"]["code"] == "INTENT_CONFLICT"
    intent = (
        await dbSession.execute(
            select(Ont05Intent).where(Ont05Intent.intent_id == prepared["intentId"])
        )
    ).scalar_one()
    assert intent.status == "DRAFT"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c09_授权不匹配被拒且无新增结果(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c09b")
    unknownGrant = str(uuid4())
    resp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=unknownGrant,
            requestId="c09b-wrong-grant",
        ),
    )
    assert resp.status_code == 409
    assert resp.json()["details"]["code"] == "GRANT_MISMATCH"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C10 抢占后中断 + 禁用动作 + 恢复
# ---------------------------------------------------------------------------


async def test_c10_抢占后中断再禁用动作恢复时不执行且可核查(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c10")
    # 预热一次能力列表（若有旧缓存也不得在最终执行点绕过）
    warm = await client.get(
        f"{BASE}/capabilities",
        headers=headers(USER_A_OP),
        params={"objectCode": "SIM_ITEM"},
    )
    assert warm.status_code == 200

    def crashAfterClaim(_ctx: dict[str, Any]) -> None:
        raise RuntimeError("interrupted after claim")

    monkeypatch.setattr(execModule, "TEST_AFTER_CLAIM_HOOK", crashAfterClaim)
    try:
        resp = await client.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=prepared["intentId"],
                grantId=prepared["grantId"],
                requestId="c10-claim",
            ),
        )
        assert resp.status_code >= 500
    except RuntimeError as exc:
        assert "interrupted" in str(exc)
    await dbSession.commit()
    intent = (
        await dbSession.execute(
            select(Ont05Intent).where(Ont05Intent.intent_id == prepared["intentId"])
        )
    ).scalar_one()
    assert intent.status == "CLAIMED"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    assert simulationProcessor.calls == 0

    # 另一会话直接停用动作能力（不经过 API 失效路径 ⇒ 模拟旧缓存/旧链接）
    factory = dbModule.getSessionFactory()
    async with factory() as other:
        await other.execute(
            update(Ont05Capability)
            .where(
                Ont05Capability.kind == "ACTION",
                Ont05Capability.name == ACTION_ID,
                Ont05Capability.version == 1,
            )
            .values(status="DISABLED", disabled_reason="c10-recover")
        )
        await other.commit()

    recovered = await client.post(
        f"{BASE}/runs/{prepared['runId']}/recover",
        headers=headers(USER_A_OP),
        json={},
    )
    assert recovered.status_code == 200, recovered.text
    detail = recovered.json()
    assert detail["status"] == "BLOCKED"
    assert detail["reasonCode"] == "ACTION_DISABLED"
    assert detail["simulationId"] is None
    assert any(
        event["stage"] == "RECOVER" and event["reasonCode"] == "ACTION_DISABLED"
        for event in detail["events"]
    )
    assert simulationProcessor.calls == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0

    # 旧链接 / 旧授权再次执行也不能绕过
    retry = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c10-retry",
        ),
    )
    assert retry.status_code == 409
    assert simulationProcessor.calls == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c10_抢占后状态不可证明时冻结待核查不盲重试(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c10f")

    def crashAfterClaim(_ctx: dict[str, Any]) -> None:
        raise RuntimeError("interrupted after claim")

    monkeypatch.setattr(execModule, "TEST_AFTER_CLAIM_HOOK", crashAfterClaim)
    with pytest.raises(RuntimeError):
        await client.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=prepared["intentId"],
                grantId=prepared["grantId"],
                requestId="c10f-claim",
            ),
        )
    recovered = await client.post(
        f"{BASE}/runs/{prepared['runId']}/recover",
        headers=headers(USER_A_OP),
        json={},
    )
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["status"] == "FROZEN"
    assert recovered.json()["reasonCode"] == "STATE_UNVERIFIABLE"
    again = await client.post(
        f"{BASE}/runs/{prepared['runId']}/recover",
        headers=headers(USER_A_OP),
        json={},
    )
    assert again.status_code == 200
    assert again.json()["status"] == "FROZEN"
    assert simulationProcessor.calls == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C11 合法执行 + A 可见脱敏时间线 / B 不可见 + 零真实副作用
# ---------------------------------------------------------------------------


async def test_c11_合法沙箱执行_A可见脱敏时间线_B不可见且零外发(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c11")
    resp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c11-exec",
        ),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["decision"] == "SIMULATED"
    assert body["draftId"] is None and body["businessTaskId"] is None
    identifiers = [
        body["executionId"],
        body["runId"],
        body["intentId"],
        body["previewId"],
        body["grantId"],
        body["simulationId"],
    ]
    assert all(identifiers), "C6 标识应各自独立且非空"
    assert len(set(identifiers)) == len(identifiers)
    simulationId = body["simulationId"]
    runId = body["runId"]

    detail = await client.get(f"{BASE}/runs/{runId}", headers=headers(USER_A_OP))
    assert detail.status_code == 200, detail.text
    detailBody = detail.json()
    assert detailBody["status"] == "SIMULATED"
    assert detailBody["simulationId"] == simulationId
    stages = {event["stage"] for event in detailBody["events"]}
    assert {"DRY_RUN", "AUTHORIZE", "EXECUTE"}.issubset(stages)
    for event in detailBody["events"]:
        assert event["versions"], "时间线必须带版本"
        assert event["redactedRefs"], "时间线必须带脱敏标识"
        assert "itemRef" in event["redactedRefs"]
    assert "X-01" not in detail.text
    assert "SIM_ITEM" not in detail.text

    denied = await client.get(f"{BASE}/runs/{runId}", headers=headers(USER_B_OP))
    assert denied.status_code == 404
    assert simulationId not in denied.text
    crossExec = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_B_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c11-b-exec",
        ),
    )
    assert crossExec.status_code == 404

    sandboxRows = await _count(
        dbSession, "SELECT count(*) FROM ont05_sandbox_audit"
    )
    assert sandboxRows >= 1
    ledger = (
        await dbSession.execute(select(Ont05SimulationResult))
    ).scalars().all()
    assert len(ledger) == 1 and ledger[0].status == "SIMULATED"
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=1, expectedSandboxSimulations=1
    )
