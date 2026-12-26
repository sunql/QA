"""V1.5.2 INT-02 · 投影执行器接线 / 回退恢复 / 三入口同审批（真实 PG + API 链路）。

覆盖（V1.5.2 增量）：
- 投影执行器接线（GRAPH / VECTOR 复用既有同步执行器；断开不报成功；补偿后
  按对象键 + 源摘要对账；重放不重复）；
- 真实 Neo4j / Milvus 执行器证据（依赖不可达时按既有约定跳过并登记待验）；
- 回退保留历史且不恢复撤权事实；三入口同一草稿组经同一审批发布。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import ReleaseProjectionState
from app.domain.models import (
    AuditLog,
    OntologyRelation,
)
from app.domain.semantic_release_models import SemanticRelease
from app.services.knowledge import release_projection_service as projectionModule
from app.tests.integration._v152_int02_support import (
    _ADMIN,
    _CLASS_A,
    _CLASS_B,
    _activeReleases,
    _client,
    _publishOnePropertyDraft,
    _seedActiveRelease,
    _seedClasses,
    _seedDocument,
    _seedProperty,
    _seedRelation,
    _semanticCreate,
    _writeEvidence,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
def appFlags(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    yield
    projectionModule.resetProjectors()
    getSettings.cache_clear()


async def test_投影执行器接线断开恢复与对账(
    dbSession: AsyncSession, appFlags: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.ontology_service import OntologyService

    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    await _seedActiveRelease(dbSession)

    graphCalls: list[int] = []
    vectorCalls: list[int] = []
    graphResult: dict[str, Any] = {"failedCount": 0, "failures": []}
    vectorResult: dict[str, Any] = {
        "failedCount": 0,
        "failedPropertyCount": 0,
        "failedMetricCount": 0,
    }

    async def _fakeGraph(self: Any, session: AsyncSession) -> dict[str, Any]:
        graphCalls.append(1)
        return graphResult

    async def _fakeVector(self: Any, session: AsyncSession) -> dict[str, Any]:
        vectorCalls.append(1)
        return vectorResult

    monkeypatch.setattr(OntologyService, "syncMissingGraph", _fakeGraph)
    monkeypatch.setattr(
        OntologyService, "syncMissingClassEmbeddings", _fakeVector
    )

    async with _client() as ac:
        published = await _publishOnePropertyDraft(
            ac, "v152-proj", "v2-proj", prop
        )
        releaseId = published["releaseId"]
        assert {p["target"]: p["status"] for p in published["projections"]} == {
            "DOCUMENT_RELATION": "OK",
            "SEMANTIC_RELATION": "OK",
            "GRAPH": "PENDING",
            "VECTOR": "PENDING",
        }

        # 补偿重放：GRAPH / VECTOR 走既有同步执行器 ⇒ OK
        replayed = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH", "VECTOR"]},
        )
        assert replayed.status_code == 200, replayed.text
        assert {p["target"]: p["status"] for p in replayed.json()} == {
            "GRAPH": "OK",
            "VECTOR": "OK",
        }
        assert graphCalls == [1] and vectorCalls == [1]

        projections = await ac.get(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections",
            headers=_ADMIN,
        )
        states = {p["target"]: p for p in projections.json()}
        for target in ("GRAPH", "VECTOR"):
            assert states[target]["status"] == "OK"
            assert states[target]["sourceDigest"] == published["manifestHash"]
            assert f"class:{_CLASS_A}" in states[target]["objectKeys"]
            assert f"class:{_CLASS_B}" in states[target]["objectKeys"]

        # 断开 GRAPH：VECTOR 正常、GRAPH 不可用 ⇒ 不报成功（PENDING + 原因）
        projectionModule.unregisterProjector(projectionModule.PROJECTION_GRAPH)
        broken = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH"]},
        )
        assert broken.status_code == 200, broken.text
        assert broken.json()[0]["status"] == "PENDING"
        assert "不可用" in (broken.json()[0]["lastError"] or "")
        projectionModule.resetProjectors()

        # 执行器部分失败（图同步中断）⇒ FAILED；补偿后重放 ⇒ OK
        graphResult = {
            "failedCount": 1,
            "failures": [
                {"entityType": "relation", "entityId": 9, "error": "neo4j 断开"}
            ],
        }
        failed = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH"]},
        )
        assert failed.status_code == 200, failed.text
        assert failed.json()[0]["status"] == "FAILED"
        assert "GRAPH 投影部分失败" in failed.json()[0]["lastError"]

        graphResult = {"failedCount": 0, "failures": []}
        recovered = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH"]},
        )
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()[0]["status"] == "OK"

        # 重复重放：状态行仍每 (release, target) 唯一，不重复
        again = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH", "VECTOR"]},
        )
        assert again.status_code == 200, again.text

        projectionRows = (
            await dbSession.execute(
                select(ReleaseProjectionState)
                .where(ReleaseProjectionState.release_id == releaseId)
                .order_by(ReleaseProjectionState.target)
            )
        ).scalars().all()
        assert len(projectionRows) == 4
        assert len(
            {(r.release_id, r.target) for r in projectionRows}
        ) == 4
        assert all(r.status == "OK" for r in projectionRows)
        _writeEvidence(
            "projection.csv",
            [
                {
                    "release_id": r.release_id,
                    "target": r.target,
                    "source_digest": r.source_digest or "",
                    "object_keys": "|".join(r.object_keys or []),
                    "status": r.status,
                    "attempts": r.attempts,
                    "last_error": r.last_error or "",
                }
                for r in projectionRows
            ],
        )


async def test_真实图投影执行器可重放幂等(
    dbSession: AsyncSession, appFlags: Any, neo4jCleanDriver: Any
) -> None:
    from app.infrastructure import neo4j_client as neo4j
    from app.services.id_mapping_service import IdMappingService

    if not neo4j.isNeo4jAvailable():
        pytest.skip("Neo4j 测试实例不可达（待验）")
    classes = await _seedClasses(dbSession)
    await _seedRelation(dbSession, classes[_CLASS_A], classes[_CLASS_B])
    release = await _seedActiveRelease(dbSession)

    async with _client() as ac:
        for _ in range(2):
            replayed = await ac.post(
                f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
                headers=_ADMIN,
                json={"targets": ["GRAPH"]},
            )
            assert replayed.status_code == 200, replayed.text
            assert replayed.json()[0]["status"] == "OK", replayed.json()
    sourceUid = (
        await IdMappingService().resolveByExternal(
            dbSession, "CLASS", str(classes[_CLASS_A].id)
        )
    ).unified_id
    targetUid = (
        await IdMappingService().resolveByExternal(
            dbSession, "CLASS", str(classes[_CLASS_B].id)
        )
    ).unified_id
    triples = neo4j.getRelationTriples()
    matching = [t for t in triples if t == (sourceUid, targetUid, "SUPPLIES")]
    assert len(matching) == 1
    rows = (
        await dbSession.execute(
            select(ReleaseProjectionState).where(
                ReleaseProjectionState.release_id == release.id,
                ReleaseProjectionState.target == "GRAPH",
            )
        )
    ).scalars().all()
    assert len(rows) == 1 and rows[0].status == "OK"


async def test_真实向量投影执行器可重放幂等(
    dbSession: AsyncSession,
    appFlags: Any,
    milvusCleanClient: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.ontology_service import OntologyService
    from app.tests.integration._p002_v13_support import SyntheticEmbeddingService

    embedding = SyntheticEmbeddingService()
    monkeypatch.setattr(
        OntologyService, "_ensureEmbedding", lambda self: embedding
    )
    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    release = await _seedActiveRelease(dbSession)

    async with _client() as ac:
        for _ in range(2):
            replayed = await ac.post(
                f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
                headers=_ADMIN,
                json={"targets": ["VECTOR"]},
            )
            assert replayed.status_code == 200, replayed.text
            assert replayed.json()[0]["status"] == "OK", replayed.json()
    from app.infrastructure import milvus_client as milvus

    rows = milvus.listEmbeddingsAcross3Collections()
    ourClassRows = [
        r
        for r in rows
        if r.get("type") == "class" and r.get("ontology_id") == classes[_CLASS_A].id
    ]
    ourPropRows = [
        r
        for r in rows
        if r.get("type") == "property" and r.get("ontology_id") == prop.id
    ]
    assert len(ourClassRows) == 1
    assert len(ourPropRows) == 1
    projectionRows = (
        await dbSession.execute(
            select(ReleaseProjectionState).where(
                ReleaseProjectionState.release_id == release.id,
                ReleaseProjectionState.target == "VECTOR",
            )
        )
    ).scalars().all()
    assert len(projectionRows) == 1 and projectionRows[0].status == "OK"


# ---------------------------------------------------------------------------
# C08 · 回退保留历史版本 / 不恢复撤权事实 / 重放投影
# ---------------------------------------------------------------------------


async def test_回退保留历史与撤权事实并重放投影(
    dbSession: AsyncSession, appFlags: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.ontology_service import OntologyService

    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    base = await _seedActiveRelease(dbSession)
    document = await _seedDocument(dbSession, "DOC-V152-REVOKED")
    auditBefore = await dbSession.scalar(select(func.count()).select_from(AuditLog))

    async def _okGraph(self: Any, session: AsyncSession) -> dict[str, Any]:
        return {"failedCount": 0, "failures": []}

    async def _okVector(self: Any, session: AsyncSession) -> dict[str, Any]:
        return {
            "failedCount": 0,
            "failedPropertyCount": 0,
            "failedMetricCount": 0,
        }

    monkeypatch.setattr(OntologyService, "syncMissingGraph", _okGraph)
    monkeypatch.setattr(
        OntologyService, "syncMissingClassEmbeddings", _okVector
    )

    async with _client() as ac:
        v2 = await _publishOnePropertyDraft(ac, "v152-rb-2", "v2-rb", prop)
        prop.property_alias = "承诺交期2"
        await dbSession.commit()
        v3 = await _publishOnePropertyDraft(
            ac, "v152-rb-3", "v3-rb", prop, alias="约定交期3"
        )

        # 回退到 v2（副本式）→ 当前 ACTIVE 是副本；历史不删
        rolled = await ac.post(
            f"/api/v1/semantic/releases/{v2['releaseId']}/rollback",
            headers=_ADMIN,
            json={"version": "v4-rb", "note": "v152-int02 恢复演练"},
        )
        assert rolled.status_code == 200, rolled.text
        restoredId = rolled.json()["release"]["id"]
        assert rolled.json()["release"]["manifestHash"] == v2["manifestHash"]

        # 恢复后重放投影（图 / 向量）
        replayed = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{restoredId}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["GRAPH", "VECTOR"]},
        )
        assert replayed.status_code == 200, replayed.text
        assert {p["status"] for p in replayed.json()} == {"OK"}

        # 暂停发布（开关关闭 ⇒ 草稿路由不注册；现版本与回退入口仍可用）
        monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "false")
        getSettings.cache_clear()
        async with _client() as offAc:
            offline = await offAc.post(
                "/api/v1/knowledge-drafts",
                headers=_ADMIN,
                json={"draftKey": "v152-off", "items": [_semanticCreate()]},
            )
            assert offline.status_code == 404, offline.text
        monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
        getSettings.cache_clear()

    # 历史版本全部保留（不删）
    releases = (await dbSession.execute(select(SemanticRelease))).scalars().all()
    assert len(releases) == 4  # base + v2 + v3 + rollback copy
    assert {r.id for r in releases} >= {base.id, v2["releaseId"], v3["releaseId"], restoredId}
    active = await _activeReleases(dbSession)
    assert len(active) == 1 and active[0].id == restoredId
    # 审计保留并新增
    auditAfter = await dbSession.scalar(select(func.count()).select_from(AuditLog))
    assert auditAfter >= auditBefore
    # 最新撤权事实不回退（文档仍停用 AI 上下文）
    await dbSession.refresh(document)
    assert document.ai_context_enabled is False


# ---------------------------------------------------------------------------
# 三入口保存均经同一审批（C1 侧契约回归）
# ---------------------------------------------------------------------------


async def test_三入口同一草稿组经同一审批发布(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    base = await _seedActiveRelease(dbSession)
    await _seedDocument(dbSession, "DOC-V152-ENTRY")

    items = [
        # 画布入口：类改父类 / 语义关系新增
        {
            "kind": "CLASS",
            "operation": "UPDATE",
            "targetId": classes[_CLASS_B].id,
            "payload": {"description": "画布入口"},
        },
        _semanticCreate(source=_CLASS_A, target=_CLASS_B, relationType="SUPPLIES"),
        # 建模入口：属性更新 + 文档知识关联
        {
            "kind": "PROPERTY",
            "operation": "UPDATE",
            "targetId": prop.id,
            "payload": {"propertyAlias": "约定交期"},
        },
        {
            "kind": "DOCUMENT_RELATION",
            "operation": "CREATE",
            "payload": {
                "documentId": "DOC-V152-ENTRY",
                "entityType": "ONTOLOGY_CLASS",
                "entityKey": _CLASS_A,
                "relationType": "OTHER",
            },
        },
    ]
    async with _client() as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={"draftKey": "v152-three-entries", "items": items},
        )
        assert created.status_code == 201, created.text
        # 草稿/审批前：当前生效版本与快照**不变**（问答读 ACTIVE 快照）
        current = await _activeReleases(dbSession)
        assert len(current) == 1 and current[0].id == base.id
        assert (
            current[0].manifest_json["classes"][0]["properties"][0]["propertyAlias"]
            == "承诺交期"
        )
        # 未审批不能发布（同一审批门）
        blocked = await ac.post(
            "/api/v1/knowledge-drafts/v152-three-entries/publish",
            headers=_ADMIN,
            json={"version": "v2-three-entries"},
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["details"]["code"] == "DRAFT_NOT_APPROVED"

        approved = await ac.post(
            "/api/v1/knowledge-drafts/v152-three-entries/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text
        approvedBody = approved.json()
        assert len(approvedBody["items"]) == 4
        assert all(item["candidateDigest"] for item in approvedBody["items"])
        published = await ac.post(
            "/api/v1/knowledge-drafts/v152-three-entries/publish",
            headers=_ADMIN,
            json={"version": "v2-three-entries"},
        )
        assert published.status_code == 200, published.text
        body = published.json()
        states = {p["target"]: p["status"] for p in body["projections"]}
        assert states["DOCUMENT_RELATION"] == "OK"
        assert states["SEMANTIC_RELATION"] == "OK"

    # 生效快照更新，但治理工作副本（ontology_property）不被草稿直写
    active = await _activeReleases(dbSession)
    assert len(active) == 1 and active[0].id == body["releaseId"]
    assert (
        active[0].manifest_json["classes"][0]["properties"][0]["propertyAlias"]
        == "约定交期"
    )
    await dbSession.refresh(prop)
    assert prop.property_alias == "承诺交期"
    assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 1
