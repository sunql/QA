"""V1.5.2 第二批 R4 · 同批端点与关系恢复（真实 PostgreSQL + 完整 API 链路）。

覆盖：
- 同批新建两个类 + 一条引用它们的关系：草稿重开含「两类一边」；单次发布
  （不拆两次）后治理表与导出可见；失败整体回滚（含投影失败事务回滚 + 重放补齐）；
- 共享草稿服务批内稳定键：重复 / 缺失 / 跨域 / 歧义四类校验，失败零写入；
- 草稿撤销 vs 发布后恢复分开留证；回滚恢复权威关系/类、缓存失效、投影记账，
  重放两次不重复；禁止覆盖他批后续变更与外部直写冲突；
- 同摘要并发确认幂等（不重复建行）。
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyClass, OntologyRelation
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services.knowledge import release_projection_service as projectionModule
from app.services.knowledge.draft_change_service import (
    DraftChangeService,
    draftChangeService,
)
from app.services.knowledge.relation_access import resolveEffectiveRelations
from app.services.ontology_import_policy import ImportRejectionPolicy
from app.services.ontology_import_service import (
    OntologyImportService,
    ontologyImportService,
)
from app.services.semantic_registry_service import semanticRegistry
from app.tests.integration._v152_ont_09_support import (
    _ADMIN,
    _ADMIN2,
    _apply,
    _classOnlyTemplate,
    _draftRows,
    _importAudits,
    _preview,
    _seedActiveRelease,
    _template,
)
from app.tests.integration._v152_r4_support import (
    _CLASS_A,
    _CLASS_B,
    _SAMPLE,
    _batchItems,
    _liveClassNames,
    _projectionRows,
    _record,
    _relationRows,
    _seedDocumentRelation,
    flushRecoveryEvidence,
    sameBatchTemplate,
)
from app.tests.integration._v152_r4_support import (
    _createDraft as _createDraftHelper,
)
from app.tests.integration._v152_r4_support import (
    _publishDraft as _publishDraftHelper,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def draftClient(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> Any:
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    semanticRegistry.invalidate()
    from app.tests._testapp import buildTestApp

    app = buildTestApp(dbModule.getSessionFactory())
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    getSettings.cache_clear()
    semanticRegistry.invalidate()


async def _createDraft(
    ac: AsyncClient,
    draftKey: str,
    items: list[dict[str, Any]],
    headers: dict[str, str] | None = None,
) -> Any:
    return await _createDraftHelper(ac, draftKey, items, headers)


async def _publishDraft(ac: AsyncClient, key: str, version: str) -> Any:
    return await _publishDraftHelper(ac, key, version)


@pytest.fixture(scope="module", autouse=True)
def _flushRecoveryEvidence() -> Any:
    yield
    flushRecoveryEvidence()


class TestR4SameBatchPublish:
    async def test_同批两类一边成功发布与重开(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        base = await _seedActiveRelease(dbSession)
        created = await _createDraft(draftClient, "r4-batch-ok", _batchItems())
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["status"] == "DRAFT"
        assert len(body["items"]) == 3
        assert sorted(item["kind"] for item in body["items"]) == [
            "CLASS", "CLASS", "SEMANTIC_RELATION",
        ]
        # 草稿重开：两类一边（未发布前生效表不变）
        reopened = await draftClient.get(
            "/api/v1/knowledge-drafts/r4-batch-ok", headers=_ADMIN
        )
        assert reopened.status_code == 200, reopened.text
        assert len(reopened.json()["items"]) == 3
        assert await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B]) == []
        assert await _relationRows(dbSession) == []
        # 0233 后范围核验：草稿 3 项（2 CLASS + 1 关系）；manifest 无 relations 分区；
        # 发布前基线 manifest 不含这两类
        draftKinds = sorted(r.target_kind for r in await _draftRows(dbSession, "r4-batch-ok"))
        assert draftKinds == ["CLASS", "CLASS", "SEMANTIC_RELATION"]
        baseManifestClasses = {
            cls["className"] for cls in base.manifest_json["classes"]
        }
        assert not ({_CLASS_A, _CLASS_B} & baseManifestClasses)
        assert "relations" not in base.manifest_json

        published = await _publishDraft(draftClient, "r4-batch-ok", "v2-r4-ok")
        assert published["projections"]
        states = {p["target"]: p["status"] for p in published["projections"]}
        assert states["SEMANTIC_RELATION"] == "OK"

        # 单次发布：active 切换到新版本；manifest 含两类；治理表两类一边可见
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1 and active[0].id == published["releaseId"]
        manifestClassNames = {
            cls["className"] for cls in active[0].manifest_json["classes"]
        }
        assert {_CLASS_A, _CLASS_B} <= manifestClassNames
        assert "relations" not in active[0].manifest_json
        assert await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B]) == sorted(
            [_CLASS_A, _CLASS_B]
        )
        relations = await _relationRows(dbSession)
        assert relations == [
            {
                "sourceClassName": _CLASS_A,
                "targetClassName": _CLASS_B,
                "relationType": "SUPPLIES",
                "description": "R4 同批关系：采购订单由供应商供应",
            }
        ]
        # 导出（重开/回读）含两类与关系
        exported = await draftClient.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_ADMIN
        )
        assert exported.status_code == 200, exported.text
        exportedCodes = {c["code"] for c in exported.json()["classes"]}
        assert {_CLASS_A, _CLASS_B} <= exportedCodes
        assert any(
            r["sourceClassCode"] == _CLASS_A
            and r["targetClassCode"] == _CLASS_B
            and r["relationType"] == "SUPPLIES"
            for r in exported.json()["relations"]
        )
        # 发布后重开草稿：PUBLISHED，三类项保留
        after = await draftClient.get(
            "/api/v1/knowledge-drafts/r4-batch-ok", headers=_ADMIN
        )
        assert after.json()["status"] == "PUBLISHED"
        assert len(after.json()["items"]) == 3
        releases = (
            await dbSession.execute(select(func.count()).select_from(SemanticRelease))
        ).scalar_one()
        assert releases == 2  # base + 单次发布（未拆两次）

        _record(
            "sameBatchEndpointSample",
            {
                "for": "C4 ONT-08（同批新类端点关系采纳）",
                "draftKey": "r4-batch-ok",
                "sampleVersion": _SAMPLE,
                "items": [
                    {"kind": "CLASS", "operation": "CREATE", "className": _CLASS_A},
                    {"kind": "CLASS", "operation": "CREATE", "className": _CLASS_B},
                    {
                        "kind": "SEMANTIC_RELATION",
                        "operation": "CREATE",
                        "payload": {
                            "sourceClassName": _CLASS_A,
                            "targetClassName": _CLASS_B,
                            "relationType": "SUPPLIES",
                            "description": "R4 同批关系：采购订单由供应商供应",
                        },
                    },
                ],
                "draftReadBack": {"status": "PUBLISHED", "itemCount": 3},
                "scopeAfter0233": {
                    "draftKinds": draftKinds,
                    "manifestHasRelationsSection": "relations" in active[0].manifest_json,
                    "baseManifestHasNewClasses": bool(
                        {_CLASS_A, _CLASS_B} & baseManifestClasses
                    ),
                },
                "publishedSingleRelease": {
                    "releaseId": published["releaseId"],
                    "version": "v2-r4-ok",
                    "manifestClasses": sorted(manifestClassNames),
                },
                "authoritativeRelations": relations,
            },
        )

    async def test_导入模板同批两类一边可确认发布(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        impA, impB = "R4_IMP_ORDER", "R4_IMP_SUPPLIER"
        template = sameBatchTemplate(impA, impB)
        preview = await _preview(draftClient, template)
        assert preview["hasErrors"] is False, preview["issues"]
        assert preview["summary"]["classes"]["added"] == 2
        assert preview["summary"]["relations"]["added"] == 1
        applied = await _apply(draftClient, preview, template)
        assert applied.status_code == 201, applied.text
        body = applied.json()
        assert body["created"] is True
        assert body["itemsByKind"] == {"CLASS": 2, "SEMANTIC_RELATION": 1}
        published = await _publishDraft(draftClient, body["draftKey"], "v2-r4-import")
        assert published["projections"]
        assert await _liveClassNames(dbSession, [impA, impB]) == sorted([impA, impB])
        rels = await _relationRows(dbSession)
        assert any(
            r["sourceClassName"] == impA
            and r["targetClassName"] == impB
            and r["relationType"] == "SUPPLIES"
            for r in rels
        )
        _record(
            "importSameBatchSample",
            {
                "for": "C4 ONT-08 / 业务建模人员（模板同批端点）",
                "draftKey": body["draftKey"],
                "previewSummary": {
                    "classes": preview["summary"]["classes"],
                    "relations": preview["summary"]["relations"],
                },
                "itemsByKind": body["itemsByKind"],
                "releaseId": published["releaseId"],
                "relations": rels,
            },
        )

    async def test_批内校验_重复缺失跨域歧义零写入(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        # 重复（同批同类名）
        dup = await _createDraft(
            draftClient,
            "r4-dup",
            [
                {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_DUP"}},
                {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_DUP"}},
                _batchItems("R4_DUP", "R4_OTHER", withClasses=False)[0],
            ],
        )
        assert dup.status_code == 409, dup.text
        assert dup.json()["details"]["code"] == "DUPLICATE_CODE"
        assert await _draftRows(dbSession, "r4-dup") == []

        # 缺失（端点既不在活类也不在本批）
        missing = await _createDraft(
            draftClient,
            "r4-missing",
            [
                {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_ONLY"}},
                _batchItems("R4_ONLY", "R4_GHOST", withClasses=False)[0],
            ],
        )
        assert missing.status_code == 422, missing.text
        assert missing.json()["details"]["code"] == "UNKNOWN_CLASS"
        assert await _draftRows(dbSession, "r4-missing") == []

        # 跨域（引用只存在于另一未发布草稿的类）
        other = await _createDraft(
            draftClient,
            "r4-other-draft",
            [
                {
                    "kind": "CLASS",
                    "operation": "CREATE",
                    "payload": {"className": "R4_IN_OTHER"},
                }
            ],
        )
        assert other.status_code == 201, other.text
        live = await draftClient.post(
            "/api/v1/ontology/classes",
            json={"className": "R4_LIVE_TARGET", "sourceTable": "R4_LIVE_TARGET"},
            headers=_ADMIN,
        )
        assert live.status_code == 201, live.text
        cross = await _createDraft(
            draftClient,
            "r4-cross",
            _batchItems("R4_IN_OTHER", "R4_LIVE_TARGET", withClasses=False),
        )
        assert cross.status_code == 409, cross.text
        assert cross.json()["details"]["code"] == "CROSS_DOMAIN_REFERENCE"
        assert await _draftRows(dbSession, "r4-cross") == []

        # 跨域（把属性编码当类端点）
        propCross = await _createDraft(
            draftClient,
            "r4-prop-cross",
            [
                {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_HOST"}},
                {
                    "kind": "PROPERTY",
                    "operation": "CREATE",
                    "payload": {
                        "className": "R4_HOST",
                        "propertyName": "P_CODE",
                        "dataType": "STRING",
                    },
                },
                _batchItems("P_CODE", "R4_HOST", withClasses=False)[0],
            ],
        )
        assert propCross.status_code == 409, propCross.text
        assert propCross.json()["details"]["code"] == "CROSS_DOMAIN_REFERENCE"
        assert await _draftRows(dbSession, "r4-prop-cross") == []

        # 歧义（同名多条活类）
        for version in (1, 2):
            dbSession.add(
                OntologyClass(
                    class_name="R4_AMBIG",
                    class_alias=f"歧义-{version}",
                    created_by="r4",
                    version=version,
                )
            )
        await dbSession.commit()
        ambig = await _createDraft(
            draftClient,
            "r4-ambig",
            _batchItems("R4_AMBIG", "R4_LIVE_TARGET", withClasses=False),
        )
        assert ambig.status_code == 409, ambig.text
        assert ambig.json()["details"]["code"] == "AMBIGUOUS_KEY"
        assert await _draftRows(dbSession, "r4-ambig") == []
        # 预检同样报重复
        pf = await draftClient.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            json={
                "items": [
                    {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_PF_DUP"}},
                    {"kind": "CLASS", "operation": "CREATE", "payload": {"className": "R4_PF_DUP"}},
                ]
            },
        )
        assert pf.status_code == 200, pf.text
        assert pf.json()["ok"] is False
        assert any(i["code"] == "DUPLICATE_CODE" for i in pf.json()["issues"])

        # 失败批量均无任何类/关系残留
        assert await _liveClassNames(
            dbSession, ["R4_DUP", "R4_ONLY", "R4_IN_OTHER", "R4_HOST", "R4_PF_DUP"]
        ) == []
        assert await _relationRows(dbSession) == []

    async def test_发布失败整体回滚与投影失败重放补齐(
        self, draftClient: AsyncClient, dbSession: AsyncSession, monkeypatch: Any
    ) -> None:
        base = await _seedActiveRelease(dbSession)
        # 1) 审批后载荷被改（审批摘要失效）⇒ 发布失败，零类/关系/版本切换
        await _createDraft(draftClient, "r4-publish-fail", _batchItems())
        approved = await draftClient.post(
            "/api/v1/knowledge-drafts/r4-publish-fail/approve", headers=_ADMIN
        )
        assert approved.status_code == 200, approved.text
        row = (
            await dbSession.execute(
                select(KnowledgeDraftChange).where(
                    KnowledgeDraftChange.draft_key == "r4-publish-fail",
                    KnowledgeDraftChange.target_kind == "SEMANTIC_RELATION",
                )
            )
        ).scalar_one()
        row.payload = {**row.payload, "description": "审批后被改"}
        await dbSession.commit()
        failed = await draftClient.post(
            "/api/v1/knowledge-drafts/r4-publish-fail/publish",
            headers=_ADMIN,
            json={"version": "v2-r4-fail"},
        )
        assert failed.status_code == 409, failed.text
        assert failed.json()["details"]["code"] == "DRAFT_APPROVAL_STALE"
        assert await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B]) == []
        assert await _relationRows(dbSession) == []
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1 and active[0].id == base.id

        # 2) 投影失败（关系落库异常）⇒ 类+关系整体回滚；重放补齐且两次幂等
        projA, projB = "R4_PROJ_A", "R4_PROJ_B"
        await _createDraft(
            draftClient, "r4-proj-fail", _batchItems(projA, projB)
        )
        approved2 = await draftClient.post(
            "/api/v1/knowledge-drafts/r4-proj-fail/approve", headers=_ADMIN
        )
        assert approved2.status_code == 200, approved2.text
        original = projectionModule.applySemanticRelationItem

        async def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("模拟关系投影失败")

        monkeypatch.setattr(projectionModule, "applySemanticRelationItem", _boom)
        published = await draftClient.post(
            "/api/v1/knowledge-drafts/r4-proj-fail/publish",
            headers=_ADMIN,
            json={"version": "v2-r4-proj-fail"},
        )
        assert published.status_code == 200, published.text
        states = {p["target"]: p["status"] for p in published.json()["projections"]}
        assert states["SEMANTIC_RELATION"] == "FAILED"
        assert await _liveClassNames(dbSession, [projA, projB]) == []
        assert await _relationRows(dbSession) == []
        releaseId = published.json()["releaseId"]

        monkeypatch.setattr(projectionModule, "applySemanticRelationItem", original)
        for _ in range(2):
            replayed = await draftClient.post(
                f"/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
                headers=_ADMIN,
                json={"targets": ["SEMANTIC_RELATION"]},
            )
            assert replayed.status_code == 200, replayed.text
            assert replayed.json()[0]["status"] == "OK"
        assert await _liveClassNames(dbSession, [projA, projB]) == sorted(
            [projA, projB]
        )
        rels = await _relationRows(dbSession)
        assert len(rels) == 1 and rels[0]["sourceClassName"] == projA
        rows = await _projectionRows(draftClient, releaseId)
        assert len({r["target"] for r in rows}) == 4


class TestR4RollbackRecovery:
    async def test_草稿撤销与发布后恢复分开留证(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        base = await _seedActiveRelease(dbSession)
        docRelation = await _seedDocumentRelation(dbSession)
        beforeDoc = (
            docRelation.valid_from,
            docRelation.valid_to,
            docRelation.entity_key,
        )
        effectiveBefore = await resolveEffectiveRelations(
            dbSession,
            documentIds=["R4-DOC-1"],
            validityAt=datetime(2026, 3, 1, tzinfo=UTC),
        )

        # A) 草稿撤销：撤销未发布批次 ⇒ 不产生类/关系/版本；行与审计保留
        await _createDraft(draftClient, "r4-revoke-only", _batchItems())
        revoked = await draftClient.post(
            "/api/v1/knowledge-drafts/r4-revoke-only/revoke", headers=_ADMIN
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["status"] == "REVOKED"
        revokeRows = await _draftRows(dbSession, "r4-revoke-only")
        assert revokeRows and all(r.status == "REVOKED" for r in revokeRows)
        assert await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B]) == []
        assert await _relationRows(dbSession) == []
        activeAfterRevoke = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(activeAfterRevoke) == 1 and activeAfterRevoke[0].id == base.id
        _record(
            "draftRevoke",
            {
                "draftKey": "r4-revoke-only",
                "status": "REVOKED",
                "rowsKept": len(revokeRows),
                "liveClasses": [],
                "relations": [],
                "activeReleaseId": base.id,
            },
        )

        # B) 发布后恢复：另起批次发布 → 回滚到 base 版本
        await _createDraft(draftClient, "r4-publish-recover", _batchItems())
        published = await _publishDraft(draftClient, "r4-publish-recover", "v2-r4-recover")
        restoredLive = await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B])
        relationsBefore = await _relationRows(dbSession)
        projectionsBefore = await _projectionRows(draftClient, published["releaseId"])
        # 预热缓存（证明回滚后缓存失效）
        semanticRegistry.invalidate()
        cachedBefore = await semanticRegistry.getActive(dbSession)
        assert cachedBefore is not None and cachedBefore.id == published["releaseId"]

        rolled = await draftClient.post(
            f"/api/v1/semantic/releases/{base.id}/rollback",
            headers=_ADMIN,
            json={"version": "v3-r4-rb", "note": "R4 恢复前版"},
        )
        assert rolled.status_code == 200, rolled.text
        restoredId = rolled.json()["release"]["id"]
        assert rolled.json()["release"]["manifestHash"] == base.manifest_hash
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1 and active[0].id == restoredId
        # 权威关系恢复（关系移除、类软删）
        assert await _relationRows(dbSession) == []
        assert await _liveClassNames(dbSession, [_CLASS_A, _CLASS_B]) == []
        tomb = (
            await dbSession.execute(
                select(func.count())
                .select_from(OntologyClass)
                .where(
                    OntologyClass.class_name.in_([_CLASS_A, _CLASS_B]),
                    OntologyClass.valid_to.is_not(None),
                )
            )
        ).scalar_one()
        assert tomb == 2
        # 有效期未受影响
        await dbSession.refresh(docRelation)
        assert (
            docRelation.valid_from,
            docRelation.valid_to,
            docRelation.entity_key,
        ) == beforeDoc
        effectiveAfter = await resolveEffectiveRelations(
            dbSession,
            documentIds=["R4-DOC-1"],
            validityAt=datetime(2026, 3, 1, tzinfo=UTC),
        )
        assert effectiveAfter == effectiveBefore

        # 缓存失效：注册表读回被回滚副本（不是旧 ACTIVE）
        cachedAfter = await semanticRegistry.getActive(dbSession)
        assert cachedAfter is not None and cachedAfter.id == restoredId

        # 投影：4 目标记账；重放两次不重复
        projections = await _projectionRows(draftClient, restoredId)
        byTarget = {p["target"]: p for p in projections}
        assert set(byTarget) == {
            "DOCUMENT_RELATION", "SEMANTIC_RELATION", "GRAPH", "VECTOR",
        }
        assert byTarget["SEMANTIC_RELATION"]["status"] == "OK"
        assert byTarget["SEMANTIC_RELATION"]["objectKeys"] == [
            f"semantic_relation:{_CLASS_A}->{_CLASS_B}:SUPPLIES"
        ]
        assert len(byTarget["SEMANTIC_RELATION"]["sourceDigest"]) == 64
        for _ in range(2):
            replayed = await draftClient.post(
                f"/api/v1/knowledge-drafts/releases/{restoredId}/projections/replay",
                headers=_ADMIN,
                json={"targets": ["SEMANTIC_RELATION"]},
            )
            assert replayed.status_code == 200, replayed.text
            assert replayed.json()[0]["status"] == "OK"
        assert await _relationRows(dbSession) == []
        projectionsAfter = await _projectionRows(draftClient, restoredId)
        assert len(projectionsAfter) == 4
        semAfter = next(
            p for p in projectionsAfter if p["target"] == "SEMANTIC_RELATION"
        )
        assert semAfter["attempts"] == 2
        assert len({p["target"] for p in projectionsAfter}) == 4

        _record(
            "recovery",
            {
                "for": "C2 ONT-07（恢复前后差异）",
                "sampleVersion": _SAMPLE,
                "sourceReleaseId": base.id,
                "publishedReleaseId": published["releaseId"],
                "rollbackReleaseId": restoredId,
                "before": {
                    "activeReleaseId": published["releaseId"],
                    "liveClasses": restoredLive,
                    "relations": relationsBefore,
                    "projections": [
                        {"target": p["target"], "status": p["status"]}
                        for p in projectionsBefore
                    ],
                },
                "after": {
                    "activeReleaseId": restoredId,
                    "manifestHashMatchesSource": True,
                    "liveClasses": [],
                    "tombstoneClasses": [_CLASS_A, _CLASS_B],
                    "relations": [],
                    "documentRelations": [
                        {
                            "documentId": "R4-DOC-1",
                            "entityKey": "S-R4",
                            "validFrom": str(beforeDoc[0]),
                            "validTo": str(beforeDoc[1]),
                        }
                    ],
                    "validityEffective": "unchanged",
                    "cacheActiveReleaseId": restoredId,
                    "projections": [
                        {"target": p["target"], "status": p["status"]}
                        for p in projectionsAfter
                    ],
                },
                "replay": {
                    "times": 2,
                    "target": "SEMANTIC_RELATION",
                    "status": "OK",
                    "attempts": semAfter["attempts"],
                    "projectionRows": len(projectionsAfter),
                    "relationsAfterReplay": 0,
                },
            },
        )

    async def test_回滚拒绝覆盖他批后续变更(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        base = await _seedActiveRelease(dbSession)
        await _createDraft(draftClient, "r4-guard-a", _batchItems())
        first = await _publishDraft(draftClient, "r4-guard-a", "v2-r4-guard-a")
        other = await _createDraft(
            draftClient,
            "r4-guard-b",
            _batchItems(_CLASS_A, _CLASS_B, relationType="CONTAINS", withClasses=False),
            headers=_ADMIN2,
        )
        assert other.status_code == 201, other.text
        second = await _publishDraft(draftClient, "r4-guard-b", "v3-r4-guard-b")
        assert second["releaseId"] != first["releaseId"]
        blocked = await draftClient.post(
            f"/api/v1/semantic/releases/{base.id}/rollback",
            headers=_ADMIN,
            json={"version": "v4-r4-blocked"},
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["details"]["code"] == "ROLLBACK_BLOCKED_BY_NEWER_RELEASE"
        assert len(await _relationRows(dbSession)) == 2
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1 and active[0].id == second["releaseId"]
        _record(
            "guardNewerRelease",
            {
                "status": blocked.status_code,
                "code": "ROLLBACK_BLOCKED_BY_NEWER_RELEASE",
                "relationsKept": 2,
                "activeReleaseId": second["releaseId"],
            },
        )

    async def test_回滚拒绝外部直写冲突(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        base = await _seedActiveRelease(dbSession)
        await _createDraft(draftClient, "r4-external", _batchItems())
        published = await _publishDraft(draftClient, "r4-external", "v2-r4-external")
        relation = (
            await dbSession.execute(select(OntologyRelation))
        ).scalar_one()
        relation.description = "外部直写"
        await dbSession.commit()
        conflict = await draftClient.post(
            f"/api/v1/semantic/releases/{base.id}/rollback",
            headers=_ADMIN,
            json={"version": "v3-r4-conflict"},
        )
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["details"]["code"] == "RELATION_RECOVERY_CONFLICT"
        desc = (
            await dbSession.execute(
                select(OntologyRelation.description)
            )
        ).scalar_one()
        assert desc == "外部直写"
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1 and active[0].id == published["releaseId"]
        _record(
            "guardExternalWrite",
            {
                "status": conflict.status_code,
                "code": "RELATION_RECOVERY_CONFLICT",
                "relationDescriptionKept": desc,
                "activeReleaseId": published["releaseId"],
            },
        )


_SYNC_TIMEOUT_SECONDS = 30.0


def _patchPreflightRace(monkeypatch: pytest.MonkeyPatch) -> None:
    """同步点：两请求都到预检后，先到者建批提交，后到者在其提交后才执行预检。"""
    arrived = 0
    bothAtPreflight = asyncio.Event()
    firstCreated = asyncio.Event()
    originalPreflight = ontologyImportService._rejections.assertPreflightOk
    originalOpenDraft = draftChangeService.openDraft

    async def _wrappedOpenDraft(self: Any, *args: Any, **kwargs: Any) -> Any:
        result = await originalOpenDraft(*args, **kwargs)
        firstCreated.set()
        return result

    async def _wrappedPreflight(
        self: Any, session: Any, actor: Any, draftInputs: Any, **kwargs: Any
    ) -> Any:
        nonlocal arrived
        arrived += 1
        order = arrived
        if arrived == 2:
            bothAtPreflight.set()
        await asyncio.wait_for(bothAtPreflight.wait(), timeout=_SYNC_TIMEOUT_SECONDS)
        if order == 2:
            await asyncio.wait_for(firstCreated.wait(), timeout=_SYNC_TIMEOUT_SECONDS)
        return await originalPreflight(session, actor, draftInputs, **kwargs)

    monkeypatch.setattr(DraftChangeService, "openDraft", _wrappedOpenDraft)
    monkeypatch.setattr(
        ImportRejectionPolicy, "assertPreflightOk", _wrappedPreflight
    )


def _patchOpenDraftRace(monkeypatch: pytest.MonkeyPatch) -> None:
    """同步点：两请求都解析完目标键（无既有行）后，按序进入 openDraft。

    先到者完成建草稿（commit）后，后到者才进入 openDraft ⇒ 确定性复现
    「并发下 openDraft 看到既有草稿行」的交错。
    """
    resolved = 0
    bothResolved = asyncio.Event()
    openCalls = 0
    firstFinished = asyncio.Event()
    originalResolveKey = ontologyImportService._resolveTargetKey
    originalOpenDraft = draftChangeService.openDraft

    async def _wrappedResolveKey(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal resolved
        result = await originalResolveKey(*args, **kwargs)
        resolved += 1
        if resolved == 2:
            bothResolved.set()
        await asyncio.wait_for(bothResolved.wait(), timeout=_SYNC_TIMEOUT_SECONDS)
        return result

    async def _wrappedOpenDraft(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal openCalls
        openCalls += 1
        myCall = openCalls
        if myCall == 2:
            await asyncio.wait_for(
                firstFinished.wait(), timeout=_SYNC_TIMEOUT_SECONDS
            )
        try:
            return await originalOpenDraft(*args, **kwargs)
        finally:
            if myCall == 1:
                firstFinished.set()

    monkeypatch.setattr(
        OntologyImportService, "_resolveTargetKey", _wrappedResolveKey
    )
    monkeypatch.setattr(DraftChangeService, "openDraft", _wrappedOpenDraft)


async def _assertIdempotentConverged(
    dbSession: AsyncSession, first: Any, second: Any
) -> None:
    """同摘要并发收敛的共同断言：两条 200/201、单批、单版本、单 CREATE 审计。"""
    statuses = sorted([first.status_code, second.status_code])
    assert statuses == [200, 201], (first.text, second.text)
    bodies = [first.json(), second.json()]
    keys = {body["draftKey"] for body in bodies}
    assert len(keys) == 1
    assert sorted([body["created"] for body in bodies]) == [False, True]
    assert sorted([body["idempotent"] for body in bodies]) == [False, True]
    rows = await _draftRows(dbSession)
    assert len(rows) == 1
    assert rows[0].draft_key == next(iter(keys))
    releases = (
        await dbSession.execute(select(func.count()).select_from(SemanticRelease))
    ).scalar_one()
    assert releases == 1
    audits = await _importAudits(dbSession)
    assert [audit.action for audit in audits] == ["CREATE"], audits
    assert (audits[0].after_json or {})["draftKey"] == rows[0].draft_key


class TestR4Concurrency:
    async def test_同摘要并发确认幂等不重复(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_R4_CONCURRENT")
        preview = await _preview(draftClient, template)
        first, second = await asyncio.gather(
            _apply(draftClient, preview, template),
            _apply(draftClient, preview, template),
        )
        statuses = sorted([first.status_code, second.status_code])
        assert statuses in ([200, 201], [200, 200]), (first.text, second.text)
        bodies = [first.json(), second.json()]
        keys = {b["draftKey"] for b in bodies}
        assert len(keys) == 1
        assert sorted([b["created"] for b in bodies]) in ([False, True], [False, False])
        rows = await _draftRows(dbSession)
        assert len(rows) == 1
        releases = (
            await dbSession.execute(select(func.count()).select_from(SemanticRelease))
        ).scalar_one()
        assert releases == 1

    async def test_同摘要并发_预检竞态仍幂等(
        self,
        draftClient: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_R4_CONC_PREFLIGHT")
        preview = await _preview(draftClient, template)
        _patchPreflightRace(monkeypatch)
        first, second = await asyncio.gather(
            _apply(draftClient, preview, template),
            _apply(draftClient, preview, template),
        )
        await _assertIdempotentConverged(dbSession, first, second)

    async def test_同摘要并发_开草稿撞既有批次仍幂等(
        self,
        draftClient: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_R4_CONC_OPEN")
        preview = await _preview(draftClient, template)
        _patchOpenDraftRace(monkeypatch)
        first, second = await asyncio.gather(
            _apply(draftClient, preview, template),
            _apply(draftClient, preview, template),
        )
        await _assertIdempotentConverged(dbSession, first, second)

    async def test_不同摘要同键并发仍拒绝(
        self,
        draftClient: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await _seedActiveRelease(dbSession)
        baseClass = {
            "code": "R4_CONC_DIFF",
            "sourceTable": "R4_CONC_DIFF",
            "objectType": "Master",
        }
        templateA = _template(
            code="ont09-r4-diff",
            classes=[{**baseClass, "alias": "并发A", "description": "内容 A"}],
        )
        templateB = _template(
            code="ont09-r4-diff",
            classes=[{**baseClass, "alias": "并发B", "description": "内容 B"}],
        )
        previewA = await _preview(draftClient, templateA)
        previewB = await _preview(draftClient, templateB)
        _patchOpenDraftRace(monkeypatch)
        first, second = await asyncio.gather(
            _apply(draftClient, previewA, templateA, draftKey="r4-conc-diff"),
            _apply(draftClient, previewB, templateB, draftKey="r4-conc-diff"),
        )
        statuses = sorted([first.status_code, second.status_code])
        assert statuses == [201, 409], (first.text, second.text)
        rejected = next(r for r in (first, second) if r.status_code == 409)
        assert rejected.json()["details"]["code"] == "ONT09_DRAFT_KEY_CONFLICT"
        rows = await _draftRows(dbSession)
        assert len(rows) == 1
        assert rows[0].draft_key == "r4-conc-diff"
        releases = (
            await dbSession.execute(select(func.count()).select_from(SemanticRelease))
        ).scalar_one()
        assert releases == 1
        audits = await _importAudits(dbSession)
        assert sorted(audit.action for audit in audits) == ["CREATE", "REJECT"], audits
        rejectAudit = next(a for a in audits if a.action == "REJECT")
        assert (rejectAudit.after_json or {})["code"] == "ONT09_DRAFT_KEY_CONFLICT"
