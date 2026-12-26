"""V1.5.2 INT-02 · 语义关系草稿 / 批次撤销 / 统一预检（真实 PG + 完整 API 链路）。

覆盖（V1.5.2 增量）：
- T03 语义关系（``SEMANTIC_RELATION``）增删改；端点引用 / 规则 / 陈旧修订 / 权限；
- 批次撤销（REVOKED；保留行与审计；不影响其他草稿；已发布不可撤销）；
- 统一预检（三消费方同一问题码；零写入）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyRelation
from app.domain.semantic_release_models import SemanticRelease
from app.services.knowledge import release_projection_service as projectionModule
from app.tests.integration._v152_int02_support import (
    _ADMIN,
    _CLASS_A,
    _CLASS_B,
    _PLAIN,
    _activeReleases,
    _client,
    _seedActiveRelease,
    _seedClasses,
    _seedDocument,
    _seedProperty,
    _seedRelation,
    _semanticCreate,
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


async def test_语义关系创建草稿到发布全链路(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    base = await _seedActiveRelease(dbSession)

    async with _client() as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={"draftKey": "v152-sem-create", "items": [_semanticCreate()]},
        )
        assert created.status_code == 201, created.text
        assert created.json()["status"] == "DRAFT"
        assert created.json()["items"][0]["kind"] == "SEMANTIC_RELATION"
        # 草稿期间生效表**不变**
        assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0

        approved = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-create/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["items"][0]["candidateDigest"]

        published = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-create/publish",
            headers=_ADMIN,
            json={"version": "v2-sem-create"},
        )
        assert published.status_code == 200, published.text
        body = published.json()
        assert body["previousReleaseId"] == base.id
        states = {p["target"]: p["status"] for p in body["projections"]}
        assert states["SEMANTIC_RELATION"] == "OK"
        assert states["GRAPH"] == "PENDING"
        assert states["VECTOR"] == "PENDING"

        projections = await ac.get(
            f"/api/v1/knowledge-drafts/releases/{body['releaseId']}/projections",
            headers=_ADMIN,
        )
        assert projections.status_code == 200, projections.text
        semState = next(
            p for p in projections.json() if p["target"] == "SEMANTIC_RELATION"
        )
        assert semState["status"] == "OK"
        assert len(semState["sourceDigest"]) == 64
        assert semState["objectKeys"] == [
            f"semantic_relation:{_CLASS_A}->{_CLASS_B}:SUPPLIES"
        ]

        # 重放：幂等（不重复插入，同 (release, target) 只有一行）
        replayed = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{body['releaseId']}/projections/replay",
            headers=_ADMIN,
            json={"targets": ["SEMANTIC_RELATION"]},
        )
        assert replayed.status_code == 200, replayed.text
        assert replayed.json()[0]["status"] == "OK"
        assert replayed.json()[0]["attempts"] == 1

    relations = (await dbSession.execute(select(OntologyRelation))).scalars().all()
    assert len(relations) == 1
    assert relations[0].source_class_id == classes[_CLASS_A].id
    assert relations[0].target_class_id == classes[_CLASS_B].id
    assert relations[0].relation_type == "SUPPLIES"
    assert relations[0].description == "采购订单由供应商供应"
    draftRows = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == "v152-sem-create"
            )
        )
    ).scalars().all()
    assert {r.status for r in draftRows} == {"PUBLISHED"}
    assert {r.release_id for r in draftRows} == {body["releaseId"]}
    active = await _activeReleases(dbSession)
    assert len(active) == 1 and active[0].id == body["releaseId"]


async def test_语义关系旧写入口不能绕行草稿(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    await _seedActiveRelease(dbSession)

    async with _client() as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={"draftKey": "v152-sem-guard", "items": [_semanticCreate()]},
        )
        assert created.status_code == 201, created.text
        blocked = await ac.post(
            "/api/v1/ontology/relations",
            headers=_ADMIN,
            json={
                "sourceClassId": classes[_CLASS_A].id,
                "targetClassId": classes[_CLASS_B].id,
                "relationType": "SUPPLIES",
            },
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["details"]["code"] == "DRAFT_BLOCKS_DIRECT_WRITE"
    assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0

    # 删除方向：既有语义关系上有未发布 DELETE 草稿 ⇒ 直删 409
    existing = await _seedRelation(
        dbSession, classes[_CLASS_A], classes[_CLASS_B], relationType="CONTAINS"
    )
    async with _client() as ac:
        opened = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-delete-guard",
                "items": [
                    {
                        "kind": "SEMANTIC_RELATION",
                        "operation": "DELETE",
                        "targetId": existing.id,
                        "payload": {},
                    }
                ],
            },
        )
        assert opened.status_code == 201, opened.text
        denied = await ac.delete(
            f"/api/v1/ontology/relations/{existing.id}", headers=_ADMIN
        )
        assert denied.status_code == 409, denied.text
        assert denied.json()["details"]["code"] == "DRAFT_BLOCKS_DIRECT_WRITE"
    assert await dbSession.get(OntologyRelation, existing.id) is not None


async def test_语义关系修改删除与陈旧修订(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    await _seedActiveRelease(dbSession)
    relation = await _seedRelation(dbSession, classes[_CLASS_A], classes[_CLASS_B])

    async with _client() as ac:
        updated = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-update",
                "items": [
                    {
                        "kind": "SEMANTIC_RELATION",
                        "operation": "UPDATE",
                        "targetId": relation.id,
                        "payload": {"description": "新说明"},
                    }
                ],
            },
        )
        assert updated.status_code == 201, updated.text
        await dbSession.refresh(relation)
        assert relation.description == "初始说明"  # 草稿期间生效行不变
        await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-update/approve", headers=_ADMIN
        )
        pub = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-update/publish",
            headers=_ADMIN,
            json={"version": "v2-sem-update"},
        )
        assert pub.status_code == 200, pub.text
        await dbSession.refresh(relation)
        assert relation.description == "新说明"

        # 陈旧修订：打开草稿后生效行被改 ⇒ 发布 409 DRAFT_BASE_STALE
        staleDraft = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-stale",
                "items": [
                    {
                        "kind": "SEMANTIC_RELATION",
                        "operation": "UPDATE",
                        "targetId": relation.id,
                        "payload": {"description": "陈旧候选"},
                    }
                ],
            },
        )
        assert staleDraft.status_code == 201, staleDraft.text
        relation.description = "被别人改了"
        await dbSession.commit()
        await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-stale/approve", headers=_ADMIN
        )
        stalePub = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-stale/publish",
            headers=_ADMIN,
            json={"version": "v3-sem-stale"},
        )
        assert stalePub.status_code == 409, stalePub.text
        assert stalePub.json()["details"]["code"] == "DRAFT_BASE_STALE"

        # 删除草稿 ⇒ 发布后生效关系被删；重放幂等
        deleted = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-delete",
                "items": [
                    {
                        "kind": "SEMANTIC_RELATION",
                        "operation": "DELETE",
                        "targetId": relation.id,
                        "payload": {},
                    }
                ],
            },
        )
        assert deleted.status_code == 201, deleted.text
        await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-delete/approve", headers=_ADMIN
        )
        deletedPub = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-delete/publish",
            headers=_ADMIN,
            json={"version": "v3-sem-delete"},
        )
        assert deletedPub.status_code == 200, deletedPub.text
        remaining = (
            await dbSession.execute(
                select(OntologyRelation.id).where(OntologyRelation.id == relation.id)
            )
        ).first()
        assert remaining is None
        replay = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{deletedPub.json()['releaseId']}"
            "/projections/replay",
            headers=_ADMIN,
            json={"targets": ["SEMANTIC_RELATION"]},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()[0]["status"] == "OK"
    assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0


async def test_语义关系端点与权限拒绝样例(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    await _seedActiveRelease(dbSession)
    await _seedRelation(dbSession, classes[_CLASS_A], classes[_CLASS_B])

    cases = [
        (_semanticCreate(source="GHOST_CLASS"), 422, "UNKNOWN_CLASS"),
        (_semanticCreate(target=_CLASS_A), 422, "SELF_RELATION"),
        (_semanticCreate(relationType="NOT_A_TYPE"), 422, "INVALID_RELATION_TYPE"),
        (_semanticCreate(), 409, "DUPLICATE_CODE"),
        (
            {
                "kind": "SEMANTIC_RELATION",
                "operation": "CREATE",
                "payload": {
                    "sourceClassName": _CLASS_A,
                    "targetClassName": _CLASS_B,
                    "relationType": "CONTAINS",
                    "unknownField": 1,
                },
            },
            422,
            "INVALID_PAYLOAD",
        ),
    ]
    async with _client() as ac:
        for index, (item, expectedStatus, expectedCode) in enumerate(cases):
            response = await ac.post(
                "/api/v1/knowledge-drafts",
                headers=_ADMIN,
                json={"draftKey": f"v152-sem-bad-{index}", "items": [item]},
            )
            assert response.status_code == expectedStatus, (index, response.text)
            assert response.json()["details"]["code"] == expectedCode, response.text

        # 批内重复（同批两条相同三元组）⇒ 409 DUPLICATE_CODE
        batchDup = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-batch-dup",
                "items": [
                    _semanticCreate(
                        source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS"
                    ),
                    _semanticCreate(
                        source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS"
                    ),
                ],
            },
        )
        assert batchDup.status_code == 409, batchDup.text
        assert batchDup.json()["details"]["code"] == "DUPLICATE_CODE"

        # 权限不足：非管理员写草稿 / 撤销 ⇒ 403
        denied = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_PLAIN,
            json={
                "draftKey": "v152-sem-denied",
                "items": [
                    _semanticCreate(
                        source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS"
                    )
                ],
            },
        )
        assert denied.status_code == 403, denied.text

        valid = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-sem-revoke-denied",
                "items": [
                    _semanticCreate(
                        source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS"
                    )
                ],
            },
        )
        assert valid.status_code == 201, valid.text
        deniedRevoke = await ac.post(
            "/api/v1/knowledge-drafts/v152-sem-revoke-denied/revoke",
            headers=_PLAIN,
        )
        assert deniedRevoke.status_code == 403, deniedRevoke.text
    rows = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == "v152-sem-revoke-denied"
            )
        )
    ).scalars().all()
    assert {r.status for r in rows} == {"DRAFT"}


# ---------------------------------------------------------------------------
# 批次撤销
# ---------------------------------------------------------------------------


async def test_批次撤销保留其他草稿且不删历史(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    prop = await _seedProperty(dbSession, classes[_CLASS_A])
    await _seedActiveRelease(dbSession)

    async with _client() as ac:
        for key, item in (
            (
                "v152-revoke-a",
                {
                    "kind": "PROPERTY",
                    "operation": "UPDATE",
                    "targetId": prop.id,
                    "payload": {"propertyAlias": "约定交期"},
                },
            ),
            (
                "v152-revoke-b",
                {
                    "kind": "CLASS",
                    "operation": "UPDATE",
                    "targetId": classes[_CLASS_A].id,
                    "payload": {"description": "另一批草稿"},
                },
            ),
        ):
            created = await ac.post(
                "/api/v1/knowledge-drafts",
                headers=_ADMIN,
                json={"draftKey": key, "items": [item]},
            )
            assert created.status_code == 201, created.text

        revoked = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-a/revoke", headers=_ADMIN
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["status"] == "REVOKED"

        # 幂等：再次撤销仍成功
        again = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-a/revoke", headers=_ADMIN
        )
        assert again.status_code == 200, again.text
        assert again.json()["status"] == "REVOKED"

        # 已撤销 ⇒ 不可审批 / 发布 / 驳回
        approve = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-a/approve", headers=_ADMIN
        )
        assert approve.status_code == 409, approve.text
        publish = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-a/publish",
            headers=_ADMIN,
            json={"version": "v2-revoked"},
        )
        assert publish.status_code == 409, publish.text
        assert publish.json()["details"]["code"] == "DRAFT_REVOKED"

        # 其他批次的草稿不受影响
        other = await ac.get(
            "/api/v1/knowledge-drafts/v152-revoke-b", headers=_ADMIN
        )
        assert other.status_code == 200, other.text
        assert other.json()["status"] == "DRAFT"

        # 撤销后旧写入口不再被拦（REVOKED 不是「未发布占用」）
        from app.services.knowledge.draft_change_service import (
            findOpenDraft,
        )

        assert (
            await findOpenDraft(dbSession, kind="PROPERTY", targetId=prop.id)
            is None
        )

        # 已发布批次禁止撤销（历史版本不删）
        await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-b/approve", headers=_ADMIN
        )
        pubB = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-b/publish",
            headers=_ADMIN,
            json={"version": "v2-published-b"},
        )
        assert pubB.status_code == 200, pubB.text
        revokePublished = await ac.post(
            "/api/v1/knowledge-drafts/v152-revoke-b/revoke", headers=_ADMIN
        )
        assert revokePublished.status_code == 409, revokePublished.text
        assert (
            revokePublished.json()["details"]["code"] == "DRAFT_ALREADY_PUBLISHED"
        )

    rowsA = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == "v152-revoke-a"
            )
        )
    ).scalars().all()
    assert len(rowsA) == 1  # 行保留（不删历史）
    assert rowsA[0].status == "REVOKED"
    assert rowsA[0].reviewed_by == _ADMIN["X-User-Id"]
    rowsB = (
        await dbSession.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == "v152-revoke-b"
            )
        )
    ).scalars().all()
    assert {r.status for r in rowsB} == {"PUBLISHED"}
    assert await dbSession.scalar(select(func.count()).select_from(SemanticRelease)) == 2


# ---------------------------------------------------------------------------
# 统一预检（三消费方同一问题码；零写入）
# ---------------------------------------------------------------------------


async def test_统一预检问题码一致且零写入(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    classes = await _seedClasses(dbSession)
    await _seedActiveRelease(dbSession)
    await _seedRelation(dbSession, classes[_CLASS_A], classes[_CLASS_B])
    await _seedDocument(dbSession, "DOC-V152-1")
    # 既有文档关联（2026-01-01 ~ 2026-06-01）
    from app.domain.models import DocumentEntityRelation

    dbSession.add(
        DocumentEntityRelation(
            document_id="DOC-V152-1",
            entity_type="SUPPLIER",
            entity_key="S-1",
            relation_type="CONTRACT",
            valid_from=datetime(2026, 1, 1, tzinfo=UTC),
            valid_to=datetime(2026, 6, 1, tzinfo=UTC),
        )
    )
    await dbSession.commit()

    async with _client() as ac:
        response = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_PLAIN,
            json={
                "items": [
                    _semanticCreate(source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS"),
                    _semanticCreate(),
                    _semanticCreate(target=_CLASS_A),
                    _semanticCreate(relationType="BAD_TYPE"),
                    _semanticCreate(source="GHOST"),
                    {
                        "kind": "CLASS",
                        "operation": "UPDATE",
                        "targetId": classes[_CLASS_A].id,
                        "payload": {"description": "x"},
                        "baseDigest": "0" * 64,
                    },
                    {
                        "kind": "DOCUMENT_RELATION",
                        "operation": "CREATE",
                        "payload": {
                            "documentId": "DOC-V152-1",
                            "entityType": "SUPPLIER",
                            "entityKey": "S-1",
                            "relationType": "CONTRACT",
                            "validFrom": "2026-03-01T00:00:00+00:00",
                            "validTo": "2026-09-01T00:00:00+00:00",
                        },
                    },
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": 999999,
                        "payload": {"propertyAlias": "x"},
                    },
                    {"kind": "UNKNOWN_KIND", "operation": "CREATE", "payload": {}},
                ]
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["protocolVersion"] == "v152-int02/1.0"
        assert body["ok"] is False
        codes = {issue["code"] for issue in body["issues"]}
        assert {
            "DUPLICATE_CODE",
            "SELF_RELATION",
            "INVALID_RELATION_TYPE",
            "UNKNOWN_CLASS",
            "STALE_REVISION",
            "RELATION_VALIDITY_OVERLAP",
            "UNKNOWN_PROPERTY",
            "UNKNOWN_KIND",
        } <= codes, codes
        # 预检零写入
        assert (
            await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange))
            == 0
        )
        assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 1

        ok = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_PLAIN,
            json={
                "items": [
                    _semanticCreate(source=_CLASS_B, target=_CLASS_A, relationType="CONTAINS")
                ]
            },
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["ok"] is True
        assert ok.json()["issues"] == []




async def test_文档关联删除草稿投影与重放幂等(
    dbSession: AsyncSession, appFlags: Any
) -> None:
    """保留已上线类型：DOCUMENT_RELATION 删除草稿 ⇒ 发布后删生效行、重放幂等。"""
    from app.domain.models import DocumentEntityRelation

    await _seedDocument(dbSession, "DOC-V152-DEL")
    await _seedActiveRelease(dbSession)
    relation = DocumentEntityRelation(
        document_id="DOC-V152-DEL",
        entity_type="SUPPLIER",
        entity_key="S-9",
        relation_type="CONTRACT",
    )
    dbSession.add(relation)
    await dbSession.commit()
    await dbSession.refresh(relation)

    async with _client() as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            json={
                "draftKey": "v152-doc-delete",
                "items": [
                    {
                        "kind": "DOCUMENT_RELATION",
                        "operation": "DELETE",
                        "targetId": relation.id,
                        "payload": {},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        # 草稿期间生效行仍在
        stillThere = (
            await dbSession.execute(
                select(DocumentEntityRelation.id).where(
                    DocumentEntityRelation.id == relation.id
                )
            )
        ).first()
        assert stillThere is not None
        await ac.post(
            "/api/v1/knowledge-drafts/v152-doc-delete/approve", headers=_ADMIN
        )
        published = await ac.post(
            "/api/v1/knowledge-drafts/v152-doc-delete/publish",
            headers=_ADMIN,
            json={"version": "v2-doc-delete"},
        )
        assert published.status_code == 200, published.text
        gone = (
            await dbSession.execute(
                select(DocumentEntityRelation.id).where(
                    DocumentEntityRelation.id == relation.id
                )
            )
        ).first()
        assert gone is None
        replay = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{published.json()['releaseId']}"
            "/projections/replay",
            headers=_ADMIN,
            json={"targets": ["DOCUMENT_RELATION"]},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()[0]["status"] == "OK"
