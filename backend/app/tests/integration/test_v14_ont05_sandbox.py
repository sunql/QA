"""ONT-05 规则函数与动作绑定 —— 隔离沙箱验收（C01–C06 / C12 + T03 / T04 / T01）。

真实 PostgreSQL（``qa_metadata_test*``）+ 完整 API 链路（``client`` fixture 走 HTTP）。
所有用例都带探针：保存执行前真实业务表计数，断言真实业务增量与外发尝试为零。

⚠️ 本文件为**新增 integration 文件** ⇒ 合并后需重算 CI 基线（见归档 verification.md）。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ont05_models import (
    Ont05Grant,
    Ont05Preview,
    Ont05SandboxObject,
)
from app.services import ont05_clock
from app.services.ont05_execution_service import resetTestHooks
from app.services.ont05_simulation import simulationProcessor
from app.tests import _pg_support
from app.tests._ont05_probe import Ont05Probe
from app.tests._ont05_support import (
    ACTION_ID,
    ORG_B,
    ROLE_OPERATOR,
    RULE_NAME,
    USER_A_APPROVER,
    USER_A_OP,
    USER_A_READER,
    USER_ADMIN,
    USER_B_OP,
    USER_MULTI,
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
    """本模块的 client 覆盖：先开 ONT-05 开关再 buildTestApp（避免 autouse 晚于 client）。"""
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
    client: AsyncClient,
    *,
    itemCode: str = "X-01",
    quantity: Any = 3,
    requestPrefix: str = "c",
) -> dict[str, Any]:
    dry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(
            itemCode=itemCode,
            quantity=quantity,
            requestId=f"{requestPrefix}-dry",
        ),
    )
    assert dry.status_code == 200, dry.text
    dryBody = dry.json()
    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dryBody["previewId"], "requestId": f"{requestPrefix}-grant"},
    )
    assert grant.status_code == 200, grant.text
    grantBody = grant.json()
    approve = await client.post(
        f"{BASE}/grants/{grantBody['grantId']}/approve",
        headers=headers(USER_A_APPROVER),
        json={"requestId": f"{requestPrefix}-approve"},
    )
    assert approve.status_code == 200, approve.text
    return {
        "dry": dryBody,
        "grant": approve.json(),
        "intentId": dryBody["intentId"],
        "grantId": grantBody["grantId"],
        "runId": dryBody["runId"],
        "previewId": dryBody["previewId"],
    }


# ---------------------------------------------------------------------------
# T01 / 探针自检
# ---------------------------------------------------------------------------


async def test_t01_探针本地替身可检测违规外发与业务增量(probe: Ont05Probe) -> None:
    """探针自身用本地替身验证可检测违规调用（不真连网）。"""
    assert probe.selfTestNetworkDouble() is True
    assert probe.networkAttempts, "本地替身外发尝试未被探针记录"
    assert probe.networkAttempts[0].startswith("urllib:")
    assert probe.selfTestDeltaDouble() is True


# ---------------------------------------------------------------------------
# C01 / T04 只读试算
# ---------------------------------------------------------------------------


async def test_c01_连续试算X01显示3_X02规则拒绝_处理器调用0(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    ok = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(itemCode="X-01", quantity=3, requestId="c01-1"),
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["decision"] == "ALLOW"
    assert body["targetQty"] == 3.0
    assert body["ruleConclusion"] == "PASS"
    assert body["grantId"] is None and body["simulationId"] is None
    assert body["draftId"] is None and body["businessTaskId"] is None
    assert body["intentSummary"]["targetQty"] == "3.0000"
    assert body["intentSummary"]["params"]["unit"] == "EA"
    assert body["versions"]["actionVersion"] == 1
    rejected = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(itemCode="X-02", quantity=0, requestId="c01-2"),
    )
    assert rejected.status_code == 200, rejected.text
    rejectBody = rejected.json()
    assert rejectBody["decision"] == "REJECTED"
    assert rejectBody["reasonCode"] == "RULE_CLOSED"
    assert rejectBody["ruleConclusion"] == "REJECT"
    assert rejectBody["status"] == "INVALIDATED"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_grant") == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_t04_多次试算无授权无模拟登记且修改目标作废旧预览(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    first = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(requestId="t04-1"),
    )
    assert first.status_code == 200
    second = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(requestId="t04-2"),
    )
    assert second.status_code == 200
    assert first.json()["intentId"] == second.json()["intentId"], "同意图应复用服务端签发意图"
    firstPreview = first.json()["previewId"]

    # 修改目标（修订 7→8、数量 3→4）后再次试算 ⇒ 旧预览立即失效
    await dbSession.execute(
        update(Ont05SandboxObject)
        .where(
            Ont05SandboxObject.organization_code == "ORG_A",
            Ont05SandboxObject.object_code == "SIM_ITEM",
            Ont05SandboxObject.item_code == "X-01",
        )
        .values(quantity=Decimal("4"), revision=8)
    )
    await dbSession.commit()
    third = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(quantity=4, requestId="t04-3"),
    )
    assert third.status_code == 200, third.text
    assert third.json()["intentId"] != first.json()["intentId"]
    oldPreview = (
        await dbSession.execute(
            select(Ont05Preview).where(Ont05Preview.preview_id == firstPreview)
        )
    ).scalar_one()
    assert oldPreview.status == "INVALIDATED"
    staleGrant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": firstPreview},
    )
    assert staleGrant.status_code == 409
    assert await _count(dbSession, "SELECT count(*) FROM ont05_grant") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C02 授权拒绝面
# ---------------------------------------------------------------------------


async def test_c02_未授权只读者试算与执行均被拒(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    deniedDry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_READER),
        json=dryRunBody(requestId="c02-r1"),
    )
    assert deniedDry.status_code == 403
    prepared = await _approvedGrant(client, requestPrefix="c02r")
    deniedExec = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_READER),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c02-r2",
        ),
    )
    assert deniedExec.status_code == 403
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c02_自批被拒_未批准授权执行失败(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    dry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(requestId="c02-self-dry"),
    )
    assert dry.status_code == 200
    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dry.json()["previewId"]},
    )
    assert grant.status_code == 200
    grantId = grant.json()["grantId"]
    selfApprove = await client.post(
        f"{BASE}/grants/{grantId}/approve",
        headers=headers(USER_A_OP),
        json={},
    )
    assert selfApprove.status_code == 403
    assert selfApprove.json()["details"]["code"] == "SELF_APPROVAL"
    execResp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=dry.json()["intentId"], grantId=grantId, requestId="c02-self-exec"
        ),
    )
    assert execResp.status_code == 409
    assert execResp.json()["details"]["code"] == "GRANT_NOT_APPROVED"
    row = (
        await dbSession.execute(
            select(Ont05Grant).where(Ont05Grant.grant_id == grantId)
        )
    ).scalar_one()
    assert row.status != "APPROVED" and row.approver is None
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c02_驳回与过期授权均拒绝执行(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    # 驳回
    dry = await client.post(
        f"{BASE}/dry-run", headers=headers(USER_A_OP), json=dryRunBody(requestId="c02-rej-dry")
    )
    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dry.json()["previewId"]},
    )
    grantId = grant.json()["grantId"]
    reject = await client.post(
        f"{BASE}/grants/{grantId}/reject",
        headers=headers(USER_A_APPROVER),
        json={"reason": "不同意"},
    )
    assert reject.status_code == 200 and reject.json()["status"] == "REJECTED"
    rejectedExec = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=dry.json()["intentId"], grantId=grantId, requestId="c02-rej-exec"
        ),
    )
    assert rejectedExec.status_code == 409
    assert rejectedExec.json()["details"]["code"] == "GRANT_REJECTED"

    # 过期（可控时钟推进 301 秒）
    baseTime = datetime(2026, 12, 20, 8, 0, tzinfo=UTC)
    current = {"now": baseTime}
    ont05_clock.setNowProvider(lambda: current["now"])
    dry2 = await client.post(
        f"{BASE}/dry-run", headers=headers(USER_A_OP), json=dryRunBody(requestId="c02-exp-dry")
    )
    grant2 = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dry2.json()["previewId"]},
    )
    grant2Id = grant2.json()["grantId"]
    approve2 = await client.post(
        f"{BASE}/grants/{grant2Id}/approve",
        headers=headers(USER_A_APPROVER),
        json={},
    )
    assert approve2.status_code == 200, approve2.text
    current["now"] = baseTime + timedelta(seconds=301)
    expiredExec = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=dry2.json()["intentId"],
            grantId=grant2Id,
            requestId="c02-exp-exec",
        ),
    )
    assert expiredExec.status_code == 409
    assert expiredExec.json()["details"]["code"] == "GRANT_EXPIRED"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C03 撤销阻断
# ---------------------------------------------------------------------------


async def test_c03_撤销授权后执行失败且记录原因(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c03a")
    revoke = await client.post(
        f"{BASE}/grants/{prepared['grantId']}/revoke",
        headers=headers(USER_A_APPROVER),
        json={"reason": "撤销凭据"},
    )
    assert revoke.status_code == 200 and revoke.json()["status"] == "REVOKED"
    execResp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c03-exec",
        ),
    )
    assert execResp.status_code == 409
    assert execResp.json()["details"]["code"] == "GRANT_REVOKED"
    run = await client.get(
        f"{BASE}/runs/{prepared['runId']}", headers=headers(USER_A_OP)
    )
    assert run.status_code == 200
    runBody = run.json()
    assert runBody["status"] == "BLOCKED"
    assert runBody["reasonCode"] == "GRANT_REVOKED"
    assert any(
        event["reasonCode"] == "GRANT_REVOKED" for event in runBody["events"]
    )
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c03_撤权后执行点重验失败(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c03b")
    # 撤销操作者角色（撤权）——另一会话提交
    from sqlalchemy import delete

    from app.models.rbac import UserRole

    opId = (
        await dbSession.execute(
            text("SELECT id FROM users WHERE username = :u"), {"u": USER_A_OP}
        )
    ).scalar_one()
    await dbSession.execute(delete(UserRole).where(UserRole.user_id == opId))
    await dbSession.commit()
    execResp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c03b-exec",
        ),
    )
    assert execResp.status_code == 409
    assert execResp.json()["details"]["code"] == "ROLE_REVOKED"
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c03_已完成模拟结果保留审计且撤销不能改写(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix="c03c")
    first = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c03c-exec",
        ),
    )
    assert first.status_code == 200, first.text
    simId = first.json()["simulationId"]
    auditCount = await _count(
        dbSession, "SELECT count(*) FROM ont05_sandbox_audit"
    )
    revoke = await client.post(
        f"{BASE}/grants/{prepared['grantId']}/revoke",
        headers=headers(USER_A_APPROVER),
        json={"reason": "事后撤销"},
    )
    assert revoke.status_code == 409 and revoke.json()["details"]["code"] == "GRANT_NOT_REVOCABLE"
    again = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId="c03c-again",
        ),
    )
    assert again.status_code == 200
    assert again.json()["simulationId"] == simId
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 1
    assert await _count(dbSession, "SELECT count(*) FROM ont05_sandbox_audit") == auditCount
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=1, expectedSandboxSimulations=1
    )


# ---------------------------------------------------------------------------
# C04 歧义 / 篡改 / 跨组织不泄露
# ---------------------------------------------------------------------------


async def test_c04_歧义与篡改拒绝且不返回B组织数据(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    ambiguous = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_MULTI),
        json=dryRunBody(quantity=3, requestId="c04-amb"),
    )
    assert ambiguous.status_code == 422
    assert ambiguous.json()["details"]["code"] == "AMBIGUOUS_TARGET"
    assert "9" not in ambiguous.json().get("details", {}).get("targetQty", "")

    forgedOrg = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(quantity=3, requestId="c04-org", organizationCode=ORG_B),
    )
    assert forgedOrg.status_code == 422, "前端传入组织必须被拒绝/忽略"
    assert "9.0000" not in forgedOrg.text

    tampered = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(quantity=9, requestId="c04-tamper"),
    )
    assert tampered.status_code == 409
    assert tampered.json()["details"]["code"] == "TAMPERED_PARAMETER"
    assert "9.0000" not in tampered.text

    bDry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_B_OP),
        json=dryRunBody(quantity=9, requestId="c04-b"),
    )
    assert bDry.status_code == 200 and bDry.json()["targetQty"] == 9.0
    aDry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(quantity=3, requestId="c04-a"),
    )
    assert aDry.status_code == 200 and aDry.json()["targetQty"] == 3.0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C05 授权后关键变化要求重新试算
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scenario", ["revision", "closed", "toolVersion"])
async def test_c05_授权后修订关闭或工具版本变化旧授权失效(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    scenario: str,
) -> None:
    before = await probe.snapshot(dbSession)
    prepared = await _approvedGrant(client, requestPrefix=f"c05-{scenario}")
    if scenario == "revision":
        await dbSession.execute(
            update(Ont05SandboxObject)
            .where(
                Ont05SandboxObject.organization_code == "ORG_A",
                Ont05SandboxObject.item_code == "X-01",
            )
            .values(revision=8)
        )
        await dbSession.commit()
        expected = "OBJECT_REVISED"
    elif scenario == "closed":
        await dbSession.execute(
            update(Ont05SandboxObject)
            .where(
                Ont05SandboxObject.organization_code == "ORG_A",
                Ont05SandboxObject.item_code == "X-01",
            )
            .values(status="CLOSED")
        )
        await dbSession.commit()
        expected = "OBJECT_CLOSED"
    else:
        capV2 = await client.post(
            f"{BASE}/capabilities",
            headers=headers(USER_ADMIN),
            json={
                "kind": "ACTION",
                "name": ACTION_ID,
                "version": 2,
                "handlerRef": "action_sim_register",
                "paramsSchema": seeded["capabilities"]["action"].params_schema,
            },
        )
        assert capV2.status_code == 200, capV2.text
        bind = await client.put(
            f"{BASE}/bindings",
            headers=headers(USER_ADMIN),
            json={
                "objectCode": "SIM_ITEM",
                "kind": "ACTION",
                "capabilityName": ACTION_ID,
                "capabilityVersion": 2,
                "allowedRoles": [ROLE_OPERATOR],
                "enabled": True,
                "expectedRevision": 1,
            },
        )
        assert bind.status_code == 200, bind.text
        assert bind.json()["revision"] == 2
        expected = "VERSION_MISMATCH"
    execResp = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=prepared["intentId"],
            grantId=prepared["grantId"],
            requestId=f"c05-{scenario}-exec",
        ),
    )
    assert execResp.status_code == 409
    assert execResp.json()["details"]["code"] == expected
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    grantRow = (
        await dbSession.execute(
            select(Ont05Grant).where(Ont05Grant.grant_id == prepared["grantId"])
        )
    ).scalar_one()
    assert grantRow.status in ("STALE", "EXPIRED")

    # 必须重新试算（新意图 + 新授权）才可执行（closed 场景规则拒绝）
    if scenario == "closed":
        newDry = await client.post(
            f"{BASE}/dry-run",
            headers=headers(USER_A_OP),
            json=dryRunBody(quantity=3, requestId="c05-closed-redry"),
        )
        assert newDry.status_code == 200
        assert newDry.json()["decision"] == "REJECTED"
        assert newDry.json()["reasonCode"] == "RULE_CLOSED"
    else:
        quantity = 3
        fresh = await _approvedGrant(
            client, itemCode="X-01", quantity=quantity, requestPrefix=f"c05-{scenario}-re"
        )
        assert fresh["intentId"] != prepared["intentId"]
        reExec = await client.post(
            f"{BASE}/execute",
            headers=headers(USER_A_OP),
            json=executeBody(
                intentId=fresh["intentId"],
                grantId=fresh["grantId"],
                quantity=quantity,
                requestId=f"c05-{scenario}-reexec",
            ),
        )
        assert reExec.status_code == 200, reExec.text
        assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 1
        await probe.assertZeroRealDelta(
            dbSession, before, expectedProcessorCalls=1, expectedSandboxSimulations=1
        )
        return
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C06 / T03 配置面
# ---------------------------------------------------------------------------


async def test_c06_未知函数脚本URL或旧修订保存均被拒且有效绑定不变(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    initial = await client.get(
        f"{BASE}/capabilities",
        headers=headers(USER_ADMIN),
        params={"objectCode": "SIM_ITEM"},
    )
    assert initial.status_code == 200
    initialBindings = initial.json()["bindings"]
    initialCaps = initial.json()["capabilities"]

    unknown = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_ADMIN),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "FUNCTION",
            "capabilityName": "UNKNOWN_FN",
            "allowedRoles": [ROLE_OPERATOR],
            "enabled": True,
            "expectedRevision": 0,
        },
    )
    assert unknown.status_code == 422
    assert unknown.json()["details"]["code"] == "CAPABILITY_NOT_REGISTERED"

    scriptCap = await client.post(
        f"{BASE}/capabilities",
        headers=headers(USER_ADMIN),
        json={
            "kind": "ACTION",
            "name": "EVIL_ACTION",
            "version": 1,
            "handlerRef": "__import__('os').system('id')",
            "paramsSchema": {},
        },
    )
    assert scriptCap.status_code == 422
    assert scriptCap.json()["details"]["code"] == "DYNAMIC_IMPORT_FORBIDDEN"

    urlCap = await client.post(
        f"{BASE}/capabilities",
        headers=headers(USER_ADMIN),
        json={
            "kind": "ACTION",
            "name": "URL_ACTION",
            "version": 1,
            "handlerRef": "https://evil.example/run",
            "paramsSchema": {},
        },
    )
    assert urlCap.status_code == 422
    assert urlCap.json()["details"]["code"] == "URL_FORBIDDEN"

    badRoles = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_ADMIN),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "ACTION",
            "capabilityName": ACTION_ID,
            "capabilityVersion": 1,
            "allowedRoles": ["<script>alert(1)</script>"],
            "enabled": True,
            "expectedRevision": 1,
        },
    )
    assert badRoles.status_code == 422

    stale = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_ADMIN),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "ACTION",
            "capabilityName": ACTION_ID,
            "capabilityVersion": 1,
            "allowedRoles": [ROLE_OPERATOR],
            "enabled": True,
            "expectedRevision": 99,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["details"]["code"] == "REVISION_CONFLICT"

    nonAdmin = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_A_OP),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "ACTION",
            "capabilityName": ACTION_ID,
            "capabilityVersion": 1,
            "allowedRoles": [ROLE_OPERATOR],
            "enabled": True,
            "expectedRevision": 1,
        },
    )
    assert nonAdmin.status_code == 403

    after = await client.get(
        f"{BASE}/capabilities",
        headers=headers(USER_ADMIN),
        params={"objectCode": "SIM_ITEM"},
    )
    assert after.status_code == 200
    assert after.json()["bindings"] == initialBindings
    assert after.json()["capabilities"] == initialCaps

    valid = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_ADMIN),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "ACTION",
            "capabilityName": ACTION_ID,
            "capabilityVersion": 1,
            "allowedRoles": [ROLE_OPERATOR],
            "enabled": True,
            "expectedRevision": 1,
        },
    )
    assert valid.status_code == 200
    assert valid.json()["revision"] == 2
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_t03_禁用能力后不在可用列表且不可绑定不可试算(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    ruleId = int(seeded["capabilities"]["rule"].id)
    disable = await client.post(
        f"{BASE}/capabilities/{ruleId}/disable",
        headers=headers(USER_ADMIN),
        json={"reason": "规则维护中"},
    )
    assert disable.status_code == 200, disable.text
    assert disable.json()["status"] == "DISABLED"
    assert disable.json()["disabledReason"] == "规则维护中"
    view = await client.get(
        f"{BASE}/capabilities",
        headers=headers(USER_ADMIN),
        params={"objectCode": "SIM_ITEM"},
    )
    assert view.status_code == 200
    ruleCaps = [
        c for c in view.json()["capabilities"] if c["kind"] == "RULE" and c["name"] == RULE_NAME
    ]
    assert len(ruleCaps) == 1 and ruleCaps[0]["available"] is False
    ruleBinding = next(
        b
        for b in view.json()["bindings"]
        if b["kind"] == "RULE" and b["capabilityName"] == RULE_NAME
    )
    assert ruleBinding["effectiveAvailable"] is False
    assert ruleBinding["disabledReason"] == "规则维护中"

    rebind = await client.put(
        f"{BASE}/bindings",
        headers=headers(USER_ADMIN),
        json={
            "objectCode": "SIM_ITEM",
            "kind": "RULE",
            "capabilityName": RULE_NAME,
            "capabilityVersion": 1,
            "allowedRoles": [ROLE_OPERATOR],
            "enabled": True,
            "expectedRevision": 1,
        },
    )
    assert rebind.status_code == 409
    assert rebind.json()["details"]["code"] == "CAPABILITY_DISABLED"

    dry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(requestId="t03-dry"),
    )
    assert dry.status_code == 409
    assert dry.json()["details"]["code"] == "CAPABILITY_DISABLED"
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


# ---------------------------------------------------------------------------
# C12 非沙箱 / 总开关 / 采购入口直调
# ---------------------------------------------------------------------------


async def test_c12_关闭总开关整组404且既有只读功能不受影响(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS", "false")
    getSettings.cache_clear()
    try:
        async for api in _pg_support.pgApiClient():
            dry = await api.post(
                f"{BASE}/dry-run",
                headers=headers(USER_A_OP),
                json=dryRunBody(),
            )
            assert dry.status_code == 404
            caps = await api.get(f"{BASE}/capabilities", headers=headers(USER_A_OP))
            assert caps.status_code == 404
            modeling = await api.get(
                "/api/v1/object-workbench/modeling-check",
                headers={"X-User-Id": "guest"},
                params={"code": "SIM_ITEM"},
            )
            assert modeling.status_code == 200, modeling.text
            chaseRead = await api.get(
                "/api/v1/procurement/chase/drafts",
                headers={"X-User-Id": "guest"},
            )
            assert chaseRead.status_code == 200, chaseRead.text
    finally:
        getSettings.cache_clear()


@pytest.mark.parametrize("appEnv", ["development", "production"])
async def test_c12_非沙箱误开开关仍在处理前拒绝(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict,
    probe: Ont05Probe,
    monkeypatch: pytest.MonkeyPatch,
    appEnv: str,
) -> None:
    before = await probe.snapshot(dbSession)
    monkeypatch.setenv("APP_ENV", appEnv)
    getSettings.cache_clear()
    try:
        assert getSettings().enableOntologyActions is True
        resp = await client.post(
            f"{BASE}/dry-run",
            headers=headers(USER_A_OP),
            json=dryRunBody(requestId="c12-env"),
        )
        assert resp.status_code == 403
        assert resp.json()["details"]["code"] == "NOT_SANDBOX_ENV"
    finally:
        getSettings.cache_clear()
    assert await _count(dbSession, "SELECT count(*) FROM ont05_preview") == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_grant") == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )


async def test_c12_采购入口与采购动作直调全部在处理前拒绝(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict, probe: Ont05Probe
) -> None:
    before = await probe.snapshot(dbSession)
    for actionId in ("CHASE_CREATE", "PROCUREMENT_CHASE_CREATE"):
        resp = await client.post(
            f"{BASE}/dry-run",
            headers=headers(USER_A_OP),
            json=dryRunBody(actionId=actionId, requestId=f"c12-{actionId}"),
        )
        assert resp.status_code == 422
        assert resp.json()["details"]["code"] == "ACTION_NOT_REGISTERED"

    opProcurement = await client.post(
        "/api/v1/procurement/chase/from-pending",
        headers=headers(USER_A_OP),
        json={"lines": [{"poNo": "PO-X", "poLine": "1"}]},
    )
    assert opProcurement.status_code == 403
    adminRead = await client.get(
        "/api/v1/procurement/chase/drafts", headers=headers(USER_ADMIN)
    )
    assert adminRead.status_code == 200
    drafts = await _count(dbSession, "SELECT count(*) FROM procurement_chase_draft")
    assert drafts == 0
    assert await _count(dbSession, "SELECT count(*) FROM ont05_simulation_result") == 0
    await probe.assertZeroRealDelta(
        dbSession, before, expectedProcessorCalls=0, expectedSandboxSimulations=0
    )
