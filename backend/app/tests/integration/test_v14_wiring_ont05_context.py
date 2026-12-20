"""V1.4 接线消费线 · ONT-05 ← 语义发布版本（P1-04/ONT-03）+ 执行上下文（P1-06/A02）。

覆盖接线点：

- **W2（语义版本）**：ONT-05 此前把 ``semanticVersion`` 硬编码成占位串
  ``ONT05-SANDBOX-V1``；接线后改为引用 **ONT-03 的已激活发布版本**
  （``semantic_release``，经 P1-04 ``resolveSemanticVersionRef`` 解析），
  沙箱内确实没有任何发布时**保留占位但显式标注来源与原因**（不伪装成发布版本）。
- **W3（执行上下文）**：ONT-05 此前用 ``newId()`` 自造执行号；接线后
  ``executionId`` / ``stepId`` / ``attempt`` 取自 A02 执行上下文，
  ``organization`` 由服务端身份解析（**不接受客户端入参**）。
- **V8（边界不放宽）**：沙箱硬门禁与「零真实业务写入 / 零外发」断言保持不变。

⚠️ 新增 integration 测试文件 ⇒ 合并后**需重算 CI 基线**。
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.ont05_models import Ont05Grant, Ont05Intent
from app.domain.semantic_release_models import SemanticRelease
from app.services import ont05_clock
from app.services.execution_context import (
    ENTRY_AGENT_ORCHESTRATION,
    executionScope,
    newExecutionContext,
)
from app.services.ont05_execution_service import resetTestHooks
from app.services.ont05_simulation import simulationProcessor
from app.tests import _pg_support
from app.tests._ont05_probe import Ont05Probe
from app.tests._ont05_support import (
    ORG_A,
    USER_A_APPROVER,
    USER_A_OP,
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
    monkeypatch.setenv("ENABLE_ONTOLOGY_ACTIONS", "true")
    getSettings.cache_clear()
    async for ac in _pg_support.pgApiClient():
        yield ac
    getSettings.cache_clear()


@pytest.fixture()
async def seeded(client: AsyncClient, dbSession: AsyncSession) -> dict[str, Any]:
    return await seedOnt05(dbSession)


async def _publishRelease(
    dbSession: AsyncSession, *, version: str
) -> SemanticRelease:
    """发布一份含 ``SIM_ITEM`` 对象的语义发布（走 ONT-03 真实发布流程）。"""
    from app.services.semantic_release_service import semanticReleaseService
    from app.tests.integration._v14_wiring_support import buildOnt05Manifest

    operation = await semanticReleaseService.createDraftFromManifest(
        dbSession,
        version=version,
        manifest=buildOnt05Manifest(),
        actor="v14wiring-admin",
    )
    release = operation.release
    await semanticReleaseService.markValidated(
        dbSession, release.id, actor="v14wiring-admin"
    )
    activated = await semanticReleaseService.activate(
        dbSession, release.id, actor="v14wiring-admin"
    )
    await dbSession.refresh(activated.release)
    return activated.release


async def test_v5_without_release_keeps_explicit_placeholder(
    client: AsyncClient, seeded: dict[str, Any]
) -> None:
    """无 ACTIVE 发布 ⇒ 保留占位串，但**显式标注**来源与原因（不伪装成发布版本）。"""
    response = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    versions = body["versions"]
    assert versions["semanticVersion"] == "ONT05-SANDBOX-V1"
    assert versions["semanticVersionSource"] == "SANDBOX_PLACEHOLDER"
    assert versions["semanticVersionReason"] == "c4_release_unavailable"
    assert versions["semanticReleaseId"] is None
    assert versions["semanticManifestHash"] is None
    # 摘要里的语义版本与版本快照一致（不漂移）
    assert body["intentSummary"]["semanticVersion"] == versions["semanticVersion"]


async def test_v6_with_release_uses_published_semantic_version(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict[str, Any]
) -> None:
    """有 ACTIVE 发布 ⇒ 语义版本取自发布行（复用 ONT-03，不建第二套版本体系）。"""
    release = await _publishRelease(dbSession, version="2026.12.20-ont05")
    assert release.status == "ACTIVE"

    response = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    versions = body["versions"]
    assert versions["semanticVersion"] == "2026.12.20-ont05"
    assert versions["semanticVersionSource"] == "SEMANTIC_RELEASE"
    assert versions["semanticVersionReason"] is None
    assert versions["semanticReleaseId"] == release.id
    assert versions["semanticManifestHash"] == release.manifest_hash
    assert body["versions"]["semanticVersion"] == "2026.12.20-ont05"
    assert body["intentSummary"]["semanticVersion"] == "2026.12.20-ont05"

    # 落库的意图与授权凭据引用同一发布版本
    intent = (
        await dbSession.execute(
            select(Ont05Intent).where(
                Ont05Intent.intent_id == body["intentId"]
            )
        )
    ).scalar_one()
    assert intent.versions["semanticVersion"] == "2026.12.20-ont05"
    assert intent.versions["semanticReleaseId"] == release.id

    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": body["previewId"], "requestId": "v6-grant"},
    )
    assert grant.status_code == 200, grant.text
    grantRow = (
        await dbSession.execute(
            select(Ont05Grant).where(
                Ont05Grant.grant_id == grant.json()["grantId"]
            )
        )
    ).scalar_one()
    assert grantRow.semantic_version == "2026.12.20-ont05"


async def test_v7_execution_context_is_sourced_from_a02(
    client: AsyncClient, dbSession: AsyncSession, seeded: dict[str, Any]
) -> None:
    """执行标识取自 A02 执行上下文（服务端派生；组织由身份解析）。"""
    executionId = uuid.uuid4()
    context = replace(
        newExecutionContext(
            entry=ENTRY_AGENT_ORCHESTRATION,
            executionId=executionId,
            stepId="42",
            subject=USER_A_OP,
        ),
        attempt=3,
    )
    with executionScope(context):
        response = await client.post(
            f"{BASE}/dry-run",
            headers=headers(USER_A_OP),
            json=dryRunBody(),
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["executionId"] == str(executionId)
    assert body["stepId"] == "42"
    assert body["attempt"] == 3
    assert body["organization"] == ORG_A
    # 落库的意图账本带同一执行上下文投影（可与编排运行对齐）
    intent = (
        await dbSession.execute(
            select(Ont05Intent).where(Ont05Intent.intent_id == body["intentId"])
        )
    ).scalar_one()
    assert intent.execution_id == str(executionId)
    assert intent.step_id == "42"
    assert intent.attempt == 3
    assert intent.organization_code == ORG_A


async def test_v7b_without_execution_context_keeps_server_side_identity(
    client: AsyncClient, seeded: dict[str, Any]
) -> None:
    """无执行上下文 ⇒ 执行号由服务端新生成，步骤号为空、尝试号为 0。"""
    response = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["executionId"]
    assert body["stepId"] is None
    assert body["attempt"] == 0
    assert body["organization"] == ORG_A


async def test_v8_sandbox_gate_and_zero_side_effects(
    client: AsyncClient,
    dbSession: AsyncSession,
    seeded: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """接线后沙箱硬门禁与「零真实业务写入 / 零外发」断言不变。"""
    probe = Ont05Probe()
    probe.install(monkeypatch)
    before = await probe.snapshot(dbSession)

    dry = await client.post(
        f"{BASE}/dry-run",
        headers=headers(USER_A_OP),
        json=dryRunBody(),
    )
    assert dry.status_code == 200, dry.text
    dryBody = dry.json()
    grant = await client.post(
        f"{BASE}/grants",
        headers=headers(USER_A_OP),
        json={"previewId": dryBody["previewId"], "requestId": "v8-grant"},
    )
    assert grant.status_code == 200, grant.text
    grantBody = grant.json()
    approve = await client.post(
        f"{BASE}/grants/{grantBody['grantId']}/approve",
        headers=headers(USER_A_APPROVER),
        json={"reason": "v14 wiring"},
    )
    assert approve.status_code == 200, approve.text
    execute = await client.post(
        f"{BASE}/execute",
        headers=headers(USER_A_OP),
        json=executeBody(
            intentId=dryBody["intentId"], grantId=grantBody["grantId"]
        ),
    )
    assert execute.status_code == 200, execute.text

    # 沙箱模拟处理器调用 1 次（隔离账本），真实业务增量与外发仍为 0
    await probe.assertZeroRealDelta(dbSession, before, expectedProcessorCalls=1)
    assert not probe.networkAttempts
    assert not probe.outboundAttempts
    # 通用动作仍只在隔离沙箱内：响应里的业务任务标识恒为空
    executeBodyJson = execute.json()
    assert executeBodyJson["draftId"] is None
    assert executeBodyJson["businessTaskId"] is None
    assert executeBodyJson["organization"] == ORG_A
