"""V1.5.2 C4 · ONT-08 停生成 / 批量作废 / 恢复与驳回后再采纳（真实 PG）。

覆盖的验收编号
--------------
===========  ==================================================================
C08         停生成保留人工决定；未发布候选按批作废；草稿可撤销；恢复后重跑
C09         先驳回后重复提取，再采纳另一条 ⇒ 仅改草稿、不触发发布
===========  ==================================================================

⚠️ 全部走真实 PostgreSQL（``conftest.py`` 的 ``client`` / ``dbSession``）。
⚠️ **新增 integration 测试文件** ⇒ 合并后需重算 CI 基线（交 B5 统一核对）。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyClass
from app.domain.semantic_release_models import SemanticRelease
from app.tests.integration._v152_ont08_support import (
    ADMIN,
    PREFIX,
    buildModelingApp,
    candidateJson,
    installFakeModel,
    runOnce,
    seedModelingData,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def modelingClient(
    monkeypatch: pytest.MonkeyPatch,
    client: AsyncClient,
) -> AsyncIterator[AsyncClient]:
    """建模 + 草稿开关**打开**的测试客户端（路由注册在建 app 时判定）。"""
    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "true")
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    getSettings.cache_clear()
    app = buildModelingApp()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()


def _multiCandidates(*items: dict[str, Any]) -> str:
    """多条候选合成一个模型回复。"""
    bodies = [
        json.loads(candidateJson(**item))["candidates"][0] for item in items
    ]
    return json.dumps({"candidates": bodies}, ensure_ascii=False)


async def _candidates(client: AsyncClient) -> list[dict[str, Any]]:
    response = await client.get(f"{PREFIX}/candidates", headers=ADMIN)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# C08 · 停生成保留人工决定；批量作废；草稿撤销；恢复后重跑
# ---------------------------------------------------------------------------


async def test_stop_generation_keeps_manual_decisions_and_restores(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """关开关 ⇒ 建模整组 404（生成任务停）；开回 ⇒ 人工决定仍在。"""
    ids = await seedModelingData(dbSession)
    classesBefore = (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one()
    installFakeModel(
        monkeypatch,
        [
            _multiCandidates(
                {"targetKey": "class:OrderA", "payload": {"className": "OrderA"}},
                {"targetKey": "class:OrderB", "payload": {"className": "OrderB"}},
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    rows = await _candidates(modelingClient)
    rejected = await modelingClient.post(
        f"{PREFIX}/candidates/{rows[0]['id']}/reject",
        json={"note": "人工驳回"},
        headers=ADMIN,
    )
    assert rejected.status_code == 200
    accepted = await modelingClient.post(
        f"{PREFIX}/candidates/{rows[1]['id']}/accept",
        json={"note": "人工接受"},
        headers=ADMIN,
    )
    assert accepted.status_code == 200

    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "false")
    getSettings.cache_clear()
    appOff = buildModelingApp()
    async with AsyncClient(
        transport=ASGITransport(app=appOff), base_url="http://test"
    ) as off:
        assert (await off.get(f"{PREFIX}/runs", headers=ADMIN)).status_code == 404
        assert (
            await off.post(
                f"{PREFIX}/runs",
                json={"source_id": ids["sourceId"]},
                headers=ADMIN,
            )
        ).status_code == 404

    monkeypatch.setenv("ENABLE_ONTOLOGY_MODELING", "true")
    getSettings.cache_clear()
    appOn = buildModelingApp()
    async with AsyncClient(
        transport=ASGITransport(app=appOn), base_url="http://test"
    ) as on:
        # 人工决定仍在（没有被停开关抹掉）。
        after = (await on.get(f"{PREFIX}/candidates", headers=ADMIN)).json()
        statuses = {row["id"]: row["status"] for row in after}
        assert statuses[rows[0]["id"]] == "REJECTED"
        assert statuses[rows[1]["id"]] == "ACCEPTED"

        # 恢复后重跑同一范围 ⇒ 不新增候选、不复活已拒 / 改已决。
        resumed = await runOnce(on, ids["sourceId"])
        assert resumed["status"] == "SUCCEEDED"
        again = (await on.get(f"{PREFIX}/candidates", headers=ADMIN)).json()
        assert len(again) == 2
        assert {row["status"] for row in again} == {"REJECTED", "ACCEPTED"}
        assert (
            await dbSession.execute(select(func.count(OntologyClass.id)))
        ).scalar_one() == classesBefore


async def test_batch_void_skips_decided_and_stays_void_on_reextract(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按批作废：只作废待处置；已决不覆盖；重跑不复活；草稿可撤销审计保留。"""
    ids = await seedModelingData(dbSession)
    classesBefore = (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one()
    installFakeModel(
        monkeypatch,
        [
            _multiCandidates(
                {"targetKey": "class:OrderA", "payload": {"className": "OrderA"}},
                {"targetKey": "class:OrderB", "payload": {"className": "OrderB"}},
                {"targetKey": "class:OrderC", "payload": {"className": "OrderC"}},
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    rows = {row["targetKey"]: row for row in await _candidates(modelingClient)}
    idA, idB, idC = (
        rows["class:OrderA"]["id"],
        rows["class:OrderB"]["id"],
        rows["class:OrderC"]["id"],
    )
    await modelingClient.post(
        f"{PREFIX}/candidates/{idA}/reject", json={"note": "驳回A"}, headers=ADMIN
    )
    acceptedB = await modelingClient.post(
        f"{PREFIX}/candidates/{idB}/accept", json={"note": "接受B"}, headers=ADMIN
    )
    assert acceptedB.status_code == 200
    draftKeyB = acceptedB.json()["draftRef"]

    voided = await modelingClient.post(
        f"{PREFIX}/candidates/void",
        json={
            "candidate_ids": [idC, idB, idA, 999999],
            "note": "停生成后作废未发布候选",
        },
        headers=ADMIN,
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["voidedIds"] == [idC]
    assert voided.json()["skippedIds"] == [idB, idA, 999999]

    after = {
        row["targetKey"]: row for row in await _candidates(modelingClient)
    }
    assert after["class:OrderC"]["status"] == "VOID"
    assert after["class:OrderA"]["status"] == "REJECTED"
    assert after["class:OrderB"]["status"] == "ACCEPTED"

    # 未发布草稿可批次撤销（C1：REVOKED），候选人工决定与审计保留。
    revoked = await modelingClient.post(
        f"/api/v1/knowledge-drafts/{draftKeyB}/revoke", headers=ADMIN
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["status"] == "REVOKED"
    draftRow = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == draftKeyB
            )
        )
    ).scalar_one()
    assert draftRow.status == "REVOKED"

    # 重跑：VOID / REJECTED / ACCEPTED 全部冻结，不复活、不新增。
    await runOnce(modelingClient, ids["sourceId"])
    finalRows = await _candidates(modelingClient)
    assert len(finalRows) == 3
    assert {
        row["targetKey"]: row["status"] for row in finalRows
    } == {
        "class:OrderA": "REJECTED",
        "class:OrderB": "ACCEPTED",
        "class:OrderC": "VOID",
    }
    eventsC = (
        await modelingClient.get(
            f"{PREFIX}/candidates/{idC}/events", headers=ADMIN
        )
    ).json()
    actionsC = [event["action"] for event in eventsC]
    assert "VOID" in actionsC
    assert "REEXTRACTED" in actionsC
    # 无新增业务副作用：无新增生效类 / 无发布版本。
    assert (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one() == classesBefore
    assert (
        await dbSession.execute(select(func.count(SemanticRelease.id)))
    ).scalar_one() == 0


# ---------------------------------------------------------------------------
# C09 · 先驳回后重复提取，再采纳另一条 ⇒ 仅改草稿、不触发发布
# ---------------------------------------------------------------------------


async def test_reject_then_reextract_then_accept_another_only_drafts(
    modelingClient: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """驳回 A → 重提取 → 采纳 B：A 历史可追踪；B 只入草稿；无发布。"""
    ids = await seedModelingData(dbSession)
    classesBefore = (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one()
    installFakeModel(
        monkeypatch,
        [
            _multiCandidates(
                {"targetKey": "class:OrderA", "payload": {"className": "OrderA"}},
                {"targetKey": "class:OrderB", "payload": {"className": "OrderB"}},
            )
        ],
    )
    await runOnce(modelingClient, ids["sourceId"])
    rows = {row["targetKey"]: row for row in await _candidates(modelingClient)}
    idA, idB = rows["class:OrderA"]["id"], rows["class:OrderB"]["id"]

    rejected = await modelingClient.post(
        f"{PREFIX}/candidates/{idA}/reject",
        json={"note": "先驳回"},
        headers=ADMIN,
    )
    assert rejected.status_code == 200
    await runOnce(modelingClient, ids["sourceId"])

    accepted = await modelingClient.post(
        f"{PREFIX}/candidates/{idB}/accept",
        json={"note": "采纳另一条"},
        headers=ADMIN,
    )
    assert accepted.status_code == 200, accepted.text
    draftRef = accepted.json()["draftRef"]
    assert draftRef == f"ont08-{idB}"

    after = {row["targetKey"]: row for row in await _candidates(modelingClient)}
    assert after["class:OrderA"]["status"] == "REJECTED"
    assert after["class:OrderB"]["status"] == "ACCEPTED"

    eventsA = (
        await modelingClient.get(
            f"{PREFIX}/candidates/{idA}/events", headers=ADMIN
        )
    ).json()
    actionsA = [event["action"] for event in eventsA]
    assert "REJECTED" in actionsA
    assert "REEXTRACTED" in actionsA

    # 仅生成一条草稿；不触发发布（无发布版本 / 无生效类）。
    draftRows = (
        await dbSession.execute(select(KnowledgeDraftChange))
    ).scalars().all()
    assert len(draftRows) == 1
    assert draftRows[0].draft_key == draftRef
    assert draftRows[0].target_kind == "CLASS"
    assert draftRows[0].operation == "CREATE"
    assert draftRows[0].status == "DRAFT"
    assert (
        await dbSession.execute(select(func.count(SemanticRelease.id)))
    ).scalar_one() == 0
    assert (
        await dbSession.execute(select(func.count(OntologyClass.id)))
    ).scalar_one() == classesBefore
