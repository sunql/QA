"""V1.5.2 INT-02 · 投影执行器接线 / 回退恢复 / 三入口同审批（真实 PG + API 链路）。

覆盖（V1.5.2 增量）：
- 投影执行器接线（GRAPH / VECTOR 复用既有同步执行器；断开不报成功；补偿后
  按对象键 + 源摘要对账；重放不重复）；
- 真实 Neo4j / Milvus 执行器证据（依赖不可达时按既有约定跳过并登记待验）；
- 回退保留历史且不恢复撤权事实；三入口同一草稿组经同一审批发布。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import (
    KnowledgeDraftChange,
    ReleaseProjectionState,
)
from app.domain.models import (
    AuditLog,
    OntologyRelation,
)
from app.domain.semantic_release_models import SemanticRelease
from app.schemas.knowledge_draft import DraftRead
from app.services.knowledge import release_projection_service as projectionModule
from app.services.semantic_release_service import semanticReleaseService
from app.tests.integration._v152_int02_support import (
    _ADMIN,
    _CLASS_A,
    _CLASS_B,
    _activeReleases,
    _client,
    _createPropertyDraft,
    _createTwoItemDraft,
    _publishOnePropertyDraft,
    _rejectionSample,
    _seedActiveRelease,
    _seedClasses,
    _seedDocument,
    _seedImportAudit,
    _seedModelingCandidate,
    _seedProperty,
    _seedRelation,
    _semanticCreate,
    _writeC5Handoff,
    _writeC5RejectionSamples,
    _writeEvidence,
    _writeProjectionEvidence,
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
        _writeProjectionEvidence(
            published, replayed.json(), broken.json(), failed.json(),
            recovered.json(), again.json(), projectionRows, releaseId,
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


# ---------------------------------------------------------------------------
# V1.5.2 C5 · ONT-10：发布归属回读 / 来源反查 / 列表过滤 / 发布中并发守卫 / 预检自冲突
# ---------------------------------------------------------------------------


async def test_草稿读模型返回发布归属与可核实来源(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    """DraftRead 新增字段：releaseId（≠ baseReleaseId）/ 冲突告警 / 来源只认真实记录。"""
    classes = await _seedClasses(dbSession)
    propA = await _seedProperty(dbSession, classes[_CLASS_A], "promisedDate")
    propB = await _seedProperty(dbSession, classes[_CLASS_B], "supplierName")
    base = await _seedActiveRelease(dbSession)

    async with _client() as ac:
        # A：已发布草稿 ⇒ releaseId 取发布产物（不是 baseReleaseId）
        await _createPropertyDraft(ac, "c5-read-pub", propA.id)
        approved = await ac.post(
            "/api/v1/knowledge-drafts/c5-read-pub/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text
        pub = await ac.post(
            "/api/v1/knowledge-drafts/c5-read-pub/publish",
            headers=_ADMIN,
            json={"version": "v2-c5-read"},
        )
        assert pub.status_code == 200, pub.text
        releaseId = pub.json()["releaseId"]
        detail = await ac.get(
            "/api/v1/knowledge-drafts/c5-read-pub", headers=_ADMIN
        )
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["releaseId"] == releaseId
        assert body["releaseId"] != body["baseReleaseId"]
        assert body["releaseIdConflict"] is False
        assert body["createdTime"]
        # 无来源记录（画布等）⇒ null，绝不按键前缀推断
        assert body["sourceType"] is None and body["sourceRef"] is None

        # B：模板导入来源 ⇒ 以审计记录为准
        await _createPropertyDraft(ac, "c5-read-import", propB.id)
        await _seedImportAudit(dbSession, "c5-read-import", "abc123preview")
        imported = await ac.get(
            "/api/v1/knowledge-drafts/c5-read-import", headers=_ADMIN
        )
        assert imported.status_code == 200, imported.text
        importedBody = imported.json()
        assert importedBody["sourceType"] == "TEMPLATE_IMPORT"
        assert importedBody["sourceRef"] == "abc123preview"
        assert importedBody["releaseId"] is None
        assert importedBody["releaseIdConflict"] is False

        # C：AI 建模来源 ⇒ 建模候选 draft_ref 为准
        candidateId = await _seedModelingCandidate(dbSession, "c5-read-model")
        await _createPropertyDraft(ac, "c5-read-model", propA.id, alias="模型改名")
        modeled = await ac.get(
            "/api/v1/knowledge-drafts/c5-read-model", headers=_ADMIN
        )
        assert modeled.status_code == 200, modeled.text
        assert modeled.json()["sourceType"] == "AI_MODELING"
        assert modeled.json()["sourceRef"] == f"candidate:{candidateId}"
        _writeC5Handoff(body, pub.json(), importedBody, modeled.json(), candidateId)

        # 兼容：旧 JSON（无新字段）仍能通过严格校验（extra=forbid）
        legacy = {
            "draftKey": "legacy",
            "status": "DRAFT",
            "baseReleaseId": None,
            "createdBy": "x",
            "items": [],
        }
        parsed = DraftRead.model_validate(legacy)
        assert parsed.release_id is None
        assert parsed.release_id_conflict is False
        assert parsed.source_type is None

    # 多值冲突：组内归属不一致 ⇒ releaseId 置空 + conflict 告警（不选最大值）
    await _createTwoItemDraft(dbSession, "c5-read-conflict", propA.id, propB.id)
    rows = (
        await dbSession.execute(
            select(KnowledgeDraftChange)
            .where(KnowledgeDraftChange.draft_key == "c5-read-conflict")
            .order_by(KnowledgeDraftChange.item_order)
        )
    ).scalars().all()
    rows[0].release_id = base.id
    rows[1].release_id = releaseId
    await dbSession.commit()
    async with _client() as ac:
        conflict = await ac.get(
            "/api/v1/knowledge-drafts/c5-read-conflict", headers=_ADMIN
        )
        assert conflict.status_code == 200, conflict.text
        conflictBody = conflict.json()
        assert conflictBody["releaseId"] is None
        assert conflictBody["releaseIdConflict"] is True
        # 冲突组不以任一 releaseId 被反查到（不自动选最大值）
        for rid in (base.id, releaseId):
            listed = await ac.get(
                "/api/v1/knowledge-drafts",
                headers=_ADMIN,
                params={"releaseId": rid},
            )
            assert listed.status_code == 200, listed.text
            assert "c5-read-conflict" not in {
                row["draftKey"] for row in listed.json()
            }

    # 空值与非空混存（历史未记录 + 已归属）：同样判冲突告警，不擅自补值。
    await _createTwoItemDraft(dbSession, "c5-read-conflict-null", propA.id, propB.id)
    nullRows = (
        await dbSession.execute(
            select(KnowledgeDraftChange)
            .where(KnowledgeDraftChange.draft_key == "c5-read-conflict-null")
            .order_by(KnowledgeDraftChange.item_order)
        )
    ).scalars().all()
    nullRows[0].release_id = releaseId
    nullRows[0].base_release_id = base.id
    nullRows[1].release_id = None
    nullRows[1].base_release_id = base.id
    await dbSession.commit()
    async with _client() as ac:
        mixed = await ac.get(
            "/api/v1/knowledge-drafts/c5-read-conflict-null", headers=_ADMIN
        )
        assert mixed.status_code == 200, mixed.text
        mixedBody = mixed.json()
        assert mixedBody["releaseId"] is None
        assert mixedBody["releaseIdConflict"] is True
        assert mixedBody["baseReleaseId"] is not None
        # 不把 baseReleaseId 当结果版本，也不以 releaseId 反查到冲突组。
        assert mixedBody["releaseId"] != mixedBody["baseReleaseId"]
        filtered = await ac.get(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            params={"releaseId": releaseId},
        )
        assert filtered.status_code == 200, filtered.text
        assert "c5-read-conflict-null" not in {
            row["draftKey"] for row in filtered.json()
        }


async def test_列表按releaseId精确过滤且先过滤再分页(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    await _seedActiveRelease(dbSession)

    async with _client() as ac:
        await _createPropertyDraft(ac, "c5-filter-a-pub", prop.id)
        approved = await ac.post(
            "/api/v1/knowledge-drafts/c5-filter-a-pub/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text
        pub = await ac.post(
            "/api/v1/knowledge-drafts/c5-filter-a-pub/publish",
            headers=_ADMIN,
            json={"version": "v2-c5-filter"},
        )
        assert pub.status_code == 200, pub.text
        releaseId = pub.json()["releaseId"]
        # 键更大的未发布草稿：若「先分页再过滤」，limit=1 会把它当成首页
        await _createPropertyDraft(ac, "c5-filter-z-open", prop.id, alias="后置草稿")

        filtered = await ac.get(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            params={"releaseId": releaseId, "limit": 1, "offset": 0},
        )
        assert filtered.status_code == 200, filtered.text
        rows = filtered.json()
        assert [row["draftKey"] for row in rows] == ["c5-filter-a-pub"]
        assert rows[0]["releaseId"] == releaseId

        # 未指定过滤器时仍是全量（按草稿键倒序）
        allRows = await ac.get(
            "/api/v1/knowledge-drafts", headers=_ADMIN, params={"limit": 50}
        )
        keys = [row["draftKey"] for row in allRows.json()]
        assert keys == sorted(keys, reverse=True)
        assert {"c5-filter-a-pub", "c5-filter-z-open"} <= set(keys)


async def test_发布占用时驳回撤销重复发布均被拒(
    dbSession: AsyncSession, appFlags: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """以 asyncio.Event 在发布事务中段制造同步点（不用固定等待）。"""
    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    await _seedActiveRelease(dbSession)

    entered = asyncio.Event()
    releaseGate = asyncio.Event()
    original = semanticReleaseService.createDraftFromManifest

    async def _blocked(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        await releaseGate.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(
        semanticReleaseService, "createDraftFromManifest", _blocked
    )

    async with _client() as publisherClient:
        await _createPropertyDraft(publisherClient, "c5-busy", prop.id)
        approved = await publisherClient.post(
            "/api/v1/knowledge-drafts/c5-busy/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text

        publishTask = asyncio.create_task(
            publisherClient.post(
                "/api/v1/knowledge-drafts/c5-busy/publish",
                headers=_ADMIN,
                json={"version": "v2-c5-busy"},
            )
        )
        await asyncio.wait_for(entered.wait(), timeout=30)

        # 此时草稿处于 PUBLISHING（独立事务已提交占位）
        # 读模型在占用期间必须显示「发布中」，不得回落成 DRAFT（否则页面会误给
        # 驳回/撤销/发布入口）。详情与列表组状态同口径。
        async with _client() as reader:
            busyDetail = await reader.get(
                "/api/v1/knowledge-drafts/c5-busy", headers=_ADMIN
            )
            assert busyDetail.status_code == 200, busyDetail.text
            assert busyDetail.json()["status"] == "PUBLISHING", busyDetail.text
            assert {item["status"] for item in busyDetail.json()["items"]} == {
                "PUBLISHING"
            }
            busyList = await reader.get(
                "/api/v1/knowledge-drafts", headers=_ADMIN
            )
            assert busyList.status_code == 200, busyList.text
            busyRow = next(
                row for row in busyList.json() if row["draftKey"] == "c5-busy"
            )
            assert busyRow["status"] == "PUBLISHING", busyRow
        rejectionSamples = []
        for path, payload in (
            ("reject", None),
            ("revoke", None),
            ("publish", {"version": "v2-c5-busy-dup"}),
        ):
            async with _client() as other:
                request = other.post(
                    f"/api/v1/knowledge-drafts/c5-busy/{path}",
                    headers=_ADMIN,
                    **({"json": payload} if payload else {}),
                )
                response = await request
                assert response.status_code == 409, (path, response.text)
                assert (
                    response.json()["details"]["code"] == "DRAFT_PUBLISH_BUSY"
                ), (path, response.text)
                rejectionSamples.append(
                    _rejectionSample(path, response.status_code, response.json())
                )
        _writeC5RejectionSamples(rejectionSamples)

        releaseGate.set()
        finished = await publishTask
        assert finished.status_code == 200, finished.text

    rows = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == "c5-busy"
            )
        )
    ).scalars().all()
    assert {row.status for row in rows} == {"PUBLISHED"}
    assert {row.release_id for row in rows} == {finished.json()["releaseId"]}
    actives = await _activeReleases(dbSession)
    assert len(actives) == 1
    # 只产生一次正式发布（base + 本次）与合法审计（并发 409 不落版本/审计）。
    releases = (await dbSession.execute(select(SemanticRelease))).scalars().all()
    assert len(releases) == 2, [r.version for r in releases]
    audits = (
        await dbSession.execute(
            select(AuditLog).where(AuditLog.entity_id == finished.json()["releaseId"])
        )
    ).scalars().all()
    assert audits, "正式发布必须有审计记录"
    assert any(audit.action == "UPDATE" for audit in audits)


async def test_预检自冲突不误报且另批真实冲突仍报(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    await _seedActiveRelease(dbSession)
    item = {
        "kind": "CLASS",
        "operation": "CREATE",
        "payload": {"className": "C5PreflightClass"},
    }
    async with _client() as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={"draftKey": "c5-preflight-self", "items": [item]},
        )
        assert created.status_code == 201, created.text
        before = await dbSession.scalar(
            select(func.count()).select_from(KnowledgeDraftChange)
        )
        # 带自身 draftKey ⇒ 不把自己报成「另一未发布草稿占用」
        own = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            params={"draftKey": "c5-preflight-self"},
            json={"items": [item]},
        )
        assert own.status_code == 200, own.text
        assert own.json()["ok"] is True
        assert own.json()["issues"] == []

        # 不带 draftKey ⇒ 仍按全局口径报跨批冲突（证明没有关闭全局校验）
        noKey = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            json={"items": [item]},
        )
        assert noKey.status_code == 200, noKey.text
        codes = [issue["code"] for issue in noKey.json()["issues"]]
        assert "CROSS_DOMAIN_REFERENCE" in codes

        # 另批真实冲突：被另一未发布草稿占用的类名仍被报出
        other = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "c5-preflight-other",
                "items": [
                    {
                        "kind": "CLASS",
                        "operation": "CREATE",
                        "payload": {"className": "C5OtherClass"},
                    }
                ],
            },
        )
        assert other.status_code == 201, other.text
        cross = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            params={"draftKey": "c5-preflight-self"},
            json={
                "items": [
                    {
                        "kind": "CLASS",
                        "operation": "CREATE",
                        "payload": {"className": "C5OtherClass"},
                    }
                ]
            },
        )
        assert cross.status_code == 200, cross.text
        crossIssues = cross.json()["issues"]
        assert any(
            issue["code"] == "CROSS_DOMAIN_REFERENCE"
            and (issue.get("details") or {}).get("otherDraftKey")
            == "c5-preflight-other"
            for issue in crossIssues
        ), crossIssues
        # 预检零写入
        after = await dbSession.scalar(
            select(func.count()).select_from(KnowledgeDraftChange)
        )
        assert after == before + 1  # 只多了 c5-preflight-other
    assert classes
