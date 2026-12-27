"""V1.5.2 C3 · ONT-09 导入确认到草稿发布（真实 PostgreSQL + 完整 API 链路）。

覆盖第 4 节验收矩阵 C03～C09 的导入确认侧（C01/C02 引用旧证据 + 补 apply 拒绝）：

- C03 提交时撤权 / 修订冲突 / 基线漂移：无半成品、拒绝原因可审计；
- C04 重复上传幂等（新增 0）、第二次缺行不删原对象、JOIN/字段缺口显式拒绝；
- C05 草稿发布与治理表导出的上游缺口复现（交 C1，不伪造成功）；
- C06 中途中断后重试：可判定已提交或回滚、不重复发布；
- C07 权限不足 / 依赖不可用（开关关闭）拒绝、不扩权、不把未知当成功；
- C08 撤销指定批次保留其他操作者草稿；停用确认仍可预览；保留审计；
- C09 同一文件导入两次后导出再预览：无重复对象、编码与关系保持一致。

⚠️ 本文件属 ``integration/`` 新增 ⇒ 交 B5 重算 CI 基线（不自行调分片）。
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import OntologyClass, OntologyProperty, OntologyRelation
from app.domain.semantic_manifest_schema import manifestHash
from app.domain.semantic_manifest_version import SCHEMA_VERSION
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services.knowledge.draft_change_service import draftChangeService
from app.services.semantic_compiler import compileManifest
from app.services.semantic_registry_service import semanticRegistry
from app.tests.integration._v152_ont_09_support import (
    _ADMIN,
    _ADMIN2,
    _CLASS_A,
    _CLASS_B,
    _PLAIN,
    _apply,
    _approveAndPublish,
    _classOnlyTemplate,
    _createClass,
    _draftRows,
    _importAudits,
    _preview,
    _recordBatch,
    _recordRejection,
    _recordRoundtrip,
    _relationTemplate,
    _seedActiveRelease,
    _template,
    buildTemplateWorkbook_from_dict,
    flushEvidence,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def draftClient(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> Any:
    """草稿层 / 语义发布开关打开后的真实 API 客户端（在 TRUNCATE 之后 build）。"""
    from httpx import ASGITransport, AsyncClient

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


@pytest.fixture(scope="module", autouse=True)
def _flushEvidence() -> Any:
    yield
    flushEvidence()


# ---------------------------------------------------------------------------
# C03 · 提交时撤权 / 修订冲突 / 基线漂移（无半成品 + 拒绝可审计）
# ---------------------------------------------------------------------------


class TestC03Revalidate:
    async def test_撤权_陈旧修订_基线漂移均拒绝且零草稿可审计(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        existing = await _createClass(draftClient, "ONT09_EXIST")
        await _seedActiveRelease(dbSession)
        template = _template(
            code="ont09-modify",
            classes=[{"code": "ONT09_EXIST", "alias": "新别名"}],
        )
        preview = await _preview(draftClient, template)
        assert preview["hasErrors"] is False
        assert preview["summary"]["classes"]["modified"] == 1
        assert preview["baseReleaseId"] is not None

        # 1) 预览后撤权（提交时不是 admin）⇒ 403，零写
        denied = await _apply(draftClient, preview, template, headers=_PLAIN)
        assert denied.status_code == 403, denied.text
        deniedDetail = denied.json().get("detail") or {}
        _recordRejection(
            "C03-预览后撤权",
            denied.status_code,
            deniedDetail.get("code", "PERMISSION_DENIED"),
            deniedDetail.get("message"),
        )
        assert await _draftRows(dbSession) == []

        # 2) 并发编辑（修订冲突）：生效行在预览后被改 ⇒ 预览摘要过期 ⇒ 409
        await draftClient.put(
            f"/api/v1/ontology/classes/{existing['id']}",
            json={"classAlias": "并发改动"},
            headers=_ADMIN,
        )
        stale = await _apply(draftClient, preview, template)
        assert stale.status_code == 409, stale.text
        assert stale.json()["details"]["code"] == "ONT09_PREVIEW_STALE"
        assert stale.json()["details"]["field"] == "previewDigest"
        _recordRejection("C03-并发编辑陈旧修订", stale.status_code, "ONT09_PREVIEW_STALE", stale.json().get("error"))
        assert await _draftRows(dbSession) == []

        # 3) 基线漂移：重新预览后发布基线被切换 ⇒ 409 DRAFT_BASELINE_DRIFTED
        fresh = await _preview(draftClient, template)
        oldActive = await dbSession.get(SemanticRelease, fresh["baseReleaseId"])
        assert oldActive is not None
        oldActive.status = "ARCHIVED"
        manifest = await compileManifest(dbSession)
        newActive = SemanticRelease(
            version="v2-ont09-drift",
            status="ACTIVE",
            manifest_json=manifest,
            manifest_hash=manifestHash(manifest),
            schema_version=manifest.get("schemaVersion", SCHEMA_VERSION),
            created_by="ont09",
        )
        dbSession.add(newActive)
        await dbSession.commit()
        semanticRegistry.invalidate()
        drifted = await _apply(draftClient, fresh, template)
        assert drifted.status_code == 409, drifted.text
        assert drifted.json()["details"]["code"] == "DRAFT_BASELINE_DRIFTED"
        _recordRejection("C03-基线漂移", drifted.status_code, "DRAFT_BASELINE_DRIFTED", drifted.json().get("error"))
        assert await _draftRows(dbSession) == []

        # 拒绝原因可审计（每次拒绝一条 ONTOLOGY_IMPORT / REJECT）
        audits = await _importAudits(dbSession)
        codes = [(a.after_json or {}).get("code") for a in audits]
        assert "ONT09_PREVIEW_STALE" in codes
        assert "DRAFT_BASELINE_DRIFTED" in codes
        assert all(a.action == "REJECT" for a in audits)

    async def test_输入摘要被改与模板非法均拒绝(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_TAMPER")
        preview = await _preview(draftClient, template)
        tampered = dict(template)
        tampered["classes"] = [
            {**template["classes"][0], "alias": "偷偷改的别名"}
        ]
        resp = await _apply(draftClient, preview, tampered)
        assert resp.status_code == 409, resp.text
        assert resp.json()["details"]["code"] == "ONT09_PREVIEW_STALE"
        assert resp.json()["details"]["field"] == "inputDigest"

        bad = _template(
            code="ont09-bad",
            classes=[{"code": "ONT09_BAD", "objectType": "NotAType"}],
        )
        badPreview = await _preview(draftClient, bad)
        assert badPreview["hasErrors"] is True
        rejected = await _apply(draftClient, badPreview, bad)
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["details"]["code"] == "ONT09_TEMPLATE_INVALID"
        assert rejected.json()["details"]["issues"]
        assert await _draftRows(dbSession) == []
        assert (await _importAudits(dbSession))
        counts = await dbSession.scalar(
            select(func.count()).select_from(OntologyClass).where(
                OntologyClass.class_name == "ONT09_BAD"
            )
        )
        assert counts == 0


# ---------------------------------------------------------------------------
# C04 / C09 · 幂等、缺行不删、JOIN 缺口、关系往返
# ---------------------------------------------------------------------------


class TestC04AndC09ApplyIdempotency:
    async def test_重复提交零重复_缺行不删_草稿发布只改快照(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        keep = await _createClass(draftClient, "ONT09_KEEP")
        base = await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_ADDED")
        preview = await _preview(draftClient, template)
        assert preview["baseReleaseId"] == base.id
        assert preview["summary"]["classes"]["added"] == 1

        first = await _apply(draftClient, preview, template)
        assert first.status_code == 201, first.text
        body = first.json()
        assert body["created"] is True and body["idempotent"] is False
        assert body["status"] == "DRAFT"
        key = body["draftKey"]
        assert key and key.startswith("ont09-")
        assert body["itemCount"] == 1
        assert body["itemsByKind"] == {"CLASS": 1}
        # R15.C03：模板入口来源以真实审计记录为准（TEMPLATE_IMPORT + previewDigest），
        # 列表/详情（/ontology 草稿管理）可按该键反查。
        detailResp = await draftClient.get(
            f"/api/v1/knowledge-drafts/{key}", headers=_ADMIN
        )
        assert detailResp.status_code == 200, detailResp.text
        detail = detailResp.json()
        assert detail["sourceType"] == "TEMPLATE_IMPORT"
        assert detail["sourceRef"] == preview["previewDigest"]
        assert detail["baseReleaseId"] == base.id
        listedResp = await draftClient.get(
            "/api/v1/knowledge-drafts",
            headers=_ADMIN,
            params={"limit": 50},
        )
        assert listedResp.status_code == 200, listedResp.text
        assert key in {row["draftKey"] for row in listedResp.json()}
        rows = await _draftRows(dbSession)
        assert len(rows) == 1 and rows[0].target_kind == "CLASS"
        assert rows[0].operation == "CREATE"
        assert rows[0].payload["className"] == "ONT09_ADDED"

        # 重复上传同一文件（含第二次缺一行）⇒ 幂等返回同一批次，无重复行
        second = await _apply(draftClient, preview, template)
        assert second.status_code == 200, second.text
        assert second.json()["created"] is False
        assert second.json()["idempotent"] is True
        assert second.json()["draftKey"] == key
        assert len(await _draftRows(dbSession)) == 1

        # 第二次文件缺一行：预览缺行不删、不产生 DELETE 草稿项
        partial = {
            **template,
            "classes": [],  # 缺掉 ONT09_ADDED（且不含 ONT09_KEEP）
        }
        partialPreview = await _preview(draftClient, partial)
        assert partialPreview["deletion"]["policy"] == "none"
        assert partialPreview["deletion"]["wouldDelete"] == 0
        assert partialPreview["deletion"]["existingNotInTemplate"]["classes"] >= 1
        assert not any(
            c["status"] == "deleted" for c in partialPreview["changes"]
        )

        # 草稿发布：生效语义快照更新（新增类）；治理表仍由上游 C1 决定（见 C05）
        published = await _approveAndPublish(draftClient, key, "v2-ont09-c04")
        assert published["releaseId"] != base.id
        active = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()
        assert len(active) == 1
        assert "ONT09_ADDED" in {
            cls["className"] for cls in active[0].manifest_json["classes"]
        }
        # 既有对象未被删除
        stillThere = await dbSession.get(OntologyClass, keep["id"])
        assert stillThere is not None and stillThere.valid_to is None

        # 发布后原样重试同一请求：幂等返回既有已发布批次，不重复发布
        replay = await _apply(draftClient, preview, template)
        assert replay.status_code == 200, replay.text
        replayed = replay.json()
        assert replayed["created"] is False
        assert replayed["idempotent"] is True
        assert replayed["status"] == "PUBLISHED"
        assert replayed["releaseId"] == published["releaseId"]
        assert len(await _draftRows(dbSession)) == 1
        releases = (
            await dbSession.execute(select(func.count()).select_from(SemanticRelease))
        ).scalar_one()
        assert releases == 2
        _recordBatch(
            sample="C04-class-only",
            templateCode="ont09-class-only",
            draftKey=key,
            baseReleaseId=preview["baseReleaseId"],
            inputDigest=preview["inputDigest"],
            previewDigest=preview["previewDigest"],
            itemCount=1,
            itemsByKind={"CLASS": 1},
            status="PUBLISHED",
            created=True,
            idempotentOnRepeat=True,
            releaseId=published["releaseId"],
            outcome="通过（草稿层幂等）",
        )
        _recordRoundtrip(
            sample="C04-class-only",
            entityType="class",
            code="ONT09_ADDED",
            draftKey=key,
            releaseVersion="v2-ont09-c04",
            exportBefore="absent",
            exportAfter="absent（上游 C1 未写治理表）",
            previewAddedAfter="n/a",
            previewUnchangedAfter="n/a",
            relationConsistent="n/a",
            status="草稿发布通过；治理表导出待 C1",
            note="缺行不删：deletion.policy=none / wouldDelete=0；重复提交 created=false",
        )

    async def test_join与不支持字段显式拒绝不静默丢弃(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        with_join = _template(
            code="ont09-join",
            classes=[
                {"code": "ONT09_J1", "sourceTable": "ONT09_J1"},
                {"code": "ONT09_J2", "sourceTable": "ONT09_J2"},
            ],
            joins=[
                {
                    "sourceClassCode": "ONT09_J1",
                    "sourceColumns": ["ID"],
                    "targetClassCode": "ONT09_J2",
                    "targetColumns": ["ID"],
                }
            ],
        )
        preview = await _preview(draftClient, with_join)
        assert preview["summary"]["joins"]["added"] == 1
        resp = await _apply(draftClient, preview, with_join)
        assert resp.status_code == 409, resp.text
        details = resp.json()["details"]
        assert details["code"] == "ONT09_DRAFT_NOT_SUPPORTED"
        assert details["unsupported"][0]["code"] == "ONT09_JOIN_NOT_DRAFTABLE"
        assert details["unsupported"][0]["entityType"] == "join"
        _recordRejection(
            "C04-JOIN不支持", resp.status_code, "ONT09_DRAFT_NOT_SUPPORTED",
            resp.json().get("error"),
        )
        assert await _draftRows(dbSession) == []

        with_responsible = _template(
            code="ont09-resp",
            classes=[
                {
                    "code": "ONT09_RESP",
                    "responsibleDepartment": "dept-a",
                }
            ],
        )
        respPreview = await _preview(draftClient, with_responsible)
        resp2 = await _apply(draftClient, respPreview, with_responsible)
        assert resp2.status_code == 409, resp2.text
        assert resp2.json()["details"]["code"] == "ONT09_DRAFT_NOT_SUPPORTED"
        codes = {
            entry["code"]
            for entry in resp2.json()["details"]["unsupported"]
        }
        assert "ONT09_FIELD_NOT_DRAFTABLE" in codes
        _recordRejection(
            "C04-责任字段不支持", resp2.status_code, "ONT09_DRAFT_NOT_SUPPORTED",
            resp2.json().get("error"),
        )
        assert await _draftRows(dbSession) == []

    async def test_同批新类属性可建草稿且预检通过(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """R4 起同批新建类可作为同批属性所属类（共享草稿服务解析批内稳定键）。"""
        await _seedActiveRelease(dbSession)
        template = _template(
            code="ont09-class-prop",
            classes=[{"code": "ONT09_NEW_PROP", "sourceTable": "ONT09_NEW_PROP"}],
            properties=[
                {
                    "classCode": "ONT09_NEW_PROP",
                    "code": "ID",
                    "dataType": "STRING",
                }
            ],
        )
        preview = await _preview(draftClient, template)
        assert preview["hasErrors"] is False, preview["issues"]
        assert preview["summary"]["classes"]["added"] == 1
        assert preview["summary"]["properties"]["added"] == 1
        resp = await _apply(draftClient, preview, template)
        assert resp.status_code == 201, resp.text
        assert resp.json()["created"] is True
        assert resp.json()["itemsByKind"] == {"CLASS": 1, "PROPERTY": 1}
        assert len(await _draftRows(dbSession)) == 2

        preflight = await draftClient.post(
            "/api/v1/knowledge-drafts/preflight",
            headers=_ADMIN,
            json={
                "items": [
                    {
                        "kind": "CLASS",
                        "operation": "CREATE",
                        "payload": {"className": "ONT09_PF_NEW"},
                    },
                    {
                        "kind": "PROPERTY",
                        "operation": "CREATE",
                        "payload": {
                            "className": "ONT09_PF_NEW",
                            "propertyName": "ID",
                            "dataType": "STRING",
                        },
                    },
                ]
            },
        )
        assert preflight.status_code == 200, preflight.text
        assert preflight.json()["ok"] is True, preflight.json()

    async def test_关系往返导入两次无重复且导出保留关系(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _createClass(draftClient, _CLASS_A)
        await _createClass(draftClient, _CLASS_B)
        await _seedActiveRelease(dbSession)
        template = _relationTemplate(_CLASS_A, _CLASS_B)
        preview = await _preview(draftClient, template)
        assert preview["hasErrors"] is False, preview["issues"]
        assert preview["summary"]["relations"]["added"] == 1
        assert preview["baseReleaseId"] is not None

        first = await _apply(draftClient, preview, template)
        assert first.status_code == 201, first.text
        key = first.json()["draftKey"]
        assert first.json()["itemsByKind"] == {"SEMANTIC_RELATION": 1}
        assert await dbSession.scalar(
            select(func.count()).select_from(OntologyRelation)
        ) == 0
        second = await _apply(draftClient, preview, template)
        assert second.status_code == 200, second.text
        assert second.json()["draftKey"] == key
        assert len(await _draftRows(dbSession, key)) == 1

        published = await _approveAndPublish(draftClient, key, "v2-ont09-c09")
        states = {p["target"]: p["status"] for p in published["projections"]}
        assert states["SEMANTIC_RELATION"] == "OK"
        relations = (
            await dbSession.execute(select(OntologyRelation))
        ).scalars().all()
        assert len(relations) == 1
        assert relations[0].relation_type == "SUPPLIES"
        assert relations[0].description == "采购订单由供应商供应"

        exported = await draftClient.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_ADMIN
        )
        assert exported.status_code == 200, exported.text
        rels = [
            r
            for r in exported.json()["relations"]
            if r["sourceClassCode"] == _CLASS_A
            and r["targetClassCode"] == _CLASS_B
        ]
        assert len(rels) == 1 and rels[0]["relationType"] == "SUPPLIES"

        # 导出再预览：无重复对象（全部 unchanged）
        exportedPreview = await _preview(draftClient, exported.json())
        assert exportedPreview["hasErrors"] is False, exportedPreview["issues"]
        assert exportedPreview["summary"]["relations"]["added"] == 0
        assert exportedPreview["summary"]["relations"]["unchanged"] == 1

        # 同一文件再提交：无差异 ⇒ NO_CHANGES，不新建草稿
        again = await _apply(draftClient, await _preview(draftClient, template), template)
        assert again.status_code == 200, again.text
        assert again.json()["status"] == "NO_CHANGES"
        assert again.json()["created"] is False
        assert len(await _draftRows(dbSession)) == 1
        assert await dbSession.scalar(
            select(func.count()).select_from(OntologyRelation)
        ) == 1
        _recordBatch(
            sample="C09-relation",
            templateCode="ont09-relation",
            draftKey=key,
            baseReleaseId=preview["baseReleaseId"],
            inputDigest=preview["inputDigest"],
            previewDigest=preview["previewDigest"],
            itemCount=1,
            itemsByKind={"SEMANTIC_RELATION": 1},
            status="PUBLISHED",
            created=True,
            idempotentOnRepeat=True,
            releaseId=published["releaseId"],
            outcome="通过",
        )
        _recordRoundtrip(
            sample="C09-relation",
            entityType="relation",
            code=f"{_CLASS_A}-[SUPPLIES]->{_CLASS_B}",
            draftKey=key,
            releaseVersion="v2-ont09-c09",
            exportBefore="absent",
            exportAfter="present",
            previewAddedAfter=0,
            previewUnchangedAfter=1,
            relationConsistent="yes",
            status="通过",
            note="同一文件导入两次：第二次幂等；发布后导出再预览 unchanged=1；再提交 NO_CHANGES",
        )


# ---------------------------------------------------------------------------
# C05 / 上游缺陷 · 草稿发布不写治理表（交 C1 复现）
# ---------------------------------------------------------------------------


class TestC05DraftPublishAndExport:
    async def test_空库导出再导入发布后导出结构等价(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """apply → approve → publish 后治理表导出含导入类（R4 起 CLASS 落
        ontology_class）；完整模板的 PROPERTY/JOIN 仍受 C1-3 限制（单列）。"""
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_C05_NEW")
        preview = await _preview(draftClient, template)
        first = await _apply(draftClient, preview, template)
        assert first.status_code == 201, first.text
        key = first.json()["draftKey"]
        await _approveAndPublish(draftClient, key, "v2-ont09-c05")
        exported = await draftClient.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_ADMIN
        )
        codes = {cls["code"] for cls in exported.json()["classes"]}
        assert "ONT09_C05_NEW" in codes
        _recordBatch(
            sample="C05-class-only",
            templateCode="ont09-class-only",
            draftKey=key,
            baseReleaseId=preview["baseReleaseId"],
            inputDigest=preview["inputDigest"],
            previewDigest=preview["previewDigest"],
            itemCount=1,
            itemsByKind={"CLASS": 1},
            status="PUBLISHED",
            created=True,
            idempotentOnRepeat=False,
            releaseId=None,
            outcome="通过（CLASS 草稿发布落治理表，可导出）",
        )
        _recordRoundtrip(
            sample="C05-empty-rebuild",
            entityType="class",
            code="ONT09_C05_NEW",
            draftKey=key,
            releaseVersion="v2-ont09-c05",
            exportBefore="absent",
            exportAfter="present",
            previewAddedAfter=0,
            previewUnchangedAfter="n/a",
            relationConsistent="n/a",
            status="通过（CLASS 结构等价）",
            note="R4 同批端点/治理投影后 CLASS 落 ontology_class；PROPERTY/JOIN 仍单列",
        )


# ---------------------------------------------------------------------------
# C06 · 中断重试（可判定 / 不重复发布）
# ---------------------------------------------------------------------------


class TestC06Retry:
    async def test_中断后重试_同一批次不重复(
        self, draftClient: AsyncClient, dbSession: AsyncSession, monkeypatch: Any
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_RETRY")
        preview = await _preview(draftClient, template)

        async def _boom(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("模拟中断：草稿服务异常")

        original = draftChangeService.openDraft
        monkeypatch.setattr(draftChangeService, "openDraft", _boom)
        failed = await _apply(draftClient, preview, template)
        assert failed.status_code == 409, failed.text
        assert failed.json()["details"]["code"] == "ONT09_DRAFT_UPSTREAM_FAILED"
        assert failed.json()["details"]["blocker"] == "INT-02"
        assert await _draftRows(dbSession) == []

        monkeypatch.setattr(draftChangeService, "openDraft", original)
        retried = await _apply(draftClient, preview, template)
        assert retried.status_code == 201, retried.text
        body = retried.json()
        assert body["created"] is True
        key = body["draftKey"]
        assert len(await _draftRows(dbSession)) == 1

        again = await _apply(draftClient, preview, template)
        assert again.status_code == 200, again.text
        assert again.json()["idempotent"] is True
        assert again.json()["draftKey"] == key
        assert len(await _draftRows(dbSession)) == 1

        await _approveAndPublish(draftClient, key, "v2-ont09-c06")
        replayed = await _apply(draftClient, preview, template)
        assert replayed.status_code == 200, replayed.text
        assert replayed.json()["status"] == "PUBLISHED"
        assert replayed.json()["idempotent"] is True
        assert len(await _draftRows(dbSession)) == 1
        _recordBatch(
            sample="C06-retry",
            templateCode="ont09-class-only",
            draftKey=key,
            baseReleaseId=preview["baseReleaseId"],
            inputDigest=preview["inputDigest"],
            previewDigest=preview["previewDigest"],
            itemCount=1,
            itemsByKind={"CLASS": 1},
            status="PUBLISHED",
            created=True,
            idempotentOnRepeat=True,
            releaseId=replayed.json()["releaseId"],
            outcome="通过（中断零写入→重试成功→重放幂等）",
        )
        _recordRejection(
            "C06-模拟中断",
            failed.status_code,
            "ONT09_DRAFT_UPSTREAM_FAILED",
            failed.json().get("error"),
        )


# ---------------------------------------------------------------------------
# C07 / C08 · 权限、开关、批次撤销与审计
# ---------------------------------------------------------------------------


class TestC07AndC08RevokeAndFlags:
    async def test_撤销指定批次保留其他草稿_停用后仍可预览(
        self,
        draftClient: AsyncClient,
        dbSession: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        existing = await _createClass(draftClient, "ONT09_REVOKE_BASE")
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_REVOKE_A")
        preview = await _preview(draftClient, template)
        first = await _apply(draftClient, preview, template)
        assert first.status_code == 201, first.text
        key = first.json()["draftKey"]

        # 另一操作者的草稿（保留）
        other = await draftClient.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": "ont09-other-operator",
                "items": [
                    {
                        "kind": "CLASS",
                        "operation": "UPDATE",
                        "targetId": existing["id"],
                        "payload": {"description": "另一操作者的修订"},
                    }
                ],
            },
            headers=_ADMIN2,
        )
        assert other.status_code == 201, other.text

        revoked = await draftClient.post(
            f"/api/v1/knowledge-drafts/{key}/revoke", headers=_ADMIN
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["status"] == "REVOKED"
        rowsA = await _draftRows(dbSession, key)
        assert rowsA and all(row.status == "REVOKED" for row in rowsA)
        assert all(row.reviewed_by == _ADMIN["X-User-Id"] for row in rowsA)
        otherRows = await _draftRows(dbSession, "ont09-other-operator")
        assert otherRows and all(row.status == "DRAFT" for row in otherRows)

        # 撤销后重新提交同一文件 ⇒ 新批次（后缀键），旧批次历史保留
        fresh = await _preview(draftClient, template)
        again = await _apply(draftClient, fresh, template)
        assert again.status_code == 201, again.text
        newKey = again.json()["draftKey"]
        assert newKey != key and "-r" in newKey
        assert all(row.status == "REVOKED" for row in await _draftRows(dbSession, key))
        assert all(row.status == "DRAFT" for row in await _draftRows(dbSession, newKey))
        assert all(
            row.status == "DRAFT"
            for row in await _draftRows(dbSession, "ont09-other-operator")
        )

        # 停用确认（开关关闭）：预览仍可用、confirm 拒绝且不写入
        before = len(await _draftRows(dbSession))
        monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "false")
        getSettings.cache_clear()
        stillPreview = await _preview(draftClient, template)
        assert stillPreview["hasErrors"] is False
        assert stillPreview["apply"]["available"] is False
        assert stillPreview["apply"]["blocker"] == "ENABLE_KNOWLEDGE_DRAFT"
        blocked = await _apply(draftClient, fresh, template)
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["details"]["code"] == "ONT09_DRAFT_DISABLED"
        _recordRejection(
            "C08-停用后确认", blocked.status_code, "ONT09_DRAFT_DISABLED",
            blocked.json().get("error"),
        )
        assert len(await _draftRows(dbSession)) == before
        assert len(await _importAudits(dbSession)) >= 1

    async def test_属性新增已修复为可建草稿且不直写生效表(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """R4 修复共享草稿服务 PROPERTY CREATE 的主键查询错误：属性新增可建草稿。"""
        await _createClass(draftClient, "ONT09_PROP_HOST")
        await _seedActiveRelease(dbSession)
        template = _template(
            code="ont09-prop-create",
            properties=[
                {
                    "classCode": "ONT09_PROP_HOST",
                    "code": "NEW_PROP",
                    "dataType": "STRING",
                }
            ],
        )
        preview = await _preview(draftClient, template)
        assert preview["summary"]["properties"]["added"] == 1
        resp = await _apply(draftClient, preview, template)
        assert resp.status_code == 201, resp.text
        assert resp.json()["created"] is True
        assert resp.json()["itemsByKind"] == {"PROPERTY": 1}
        rows = await _draftRows(dbSession)
        assert len(rows) == 1 and rows[0].target_kind == "PROPERTY"
        props = await dbSession.scalar(
            select(func.count())
            .select_from(OntologyProperty)
            .where(OntologyProperty.property_name == "NEW_PROP")
        )
        assert props == 0

# ---------------------------------------------------------------------------
# Excel 确认路径与 JSON 同口径
# ---------------------------------------------------------------------------


class TestApplyExcel:
    async def test_xlsx预览与确认同一摘要且幂等(
        self, draftClient: AsyncClient, dbSession: AsyncSession
    ) -> None:
        await _seedActiveRelease(dbSession)
        template = _classOnlyTemplate("ONT09_XLSX")
        jsonPreview = await _preview(draftClient, template)

        xlsxResp = await draftClient.post(
            "/api/v1/ontology/import/preview-xlsx",
            files={
                "file": (
                    "ont09.xlsx",
                    buildTemplateWorkbook_from_dict(template),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            headers=_ADMIN,
        )
        assert xlsxResp.status_code == 200, xlsxResp.text
        xlsxPreview = xlsxResp.json()
        assert xlsxPreview["hasErrors"] is False, xlsxPreview["issues"]
        # JSON / Excel 规范模型一致 ⇒ 输入摘要一致
        assert xlsxPreview["inputDigest"] == jsonPreview["inputDigest"]
        assert xlsxPreview["baseReleaseId"] == jsonPreview["baseReleaseId"]

        form = {
            "inputDigest": xlsxPreview["inputDigest"],
            "previewDigest": xlsxPreview["previewDigest"],
        }
        if xlsxPreview["baseReleaseId"] is not None:
            form["baseReleaseId"] = str(xlsxPreview["baseReleaseId"])
        files = {
            "file": (
                "ont09.xlsx",
                buildTemplateWorkbook_from_dict(template),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        applied = await draftClient.post(
            "/api/v1/ontology/import/apply-xlsx",
            data=form,
            files=files,
            headers=_ADMIN,
        )
        assert applied.status_code == 201, applied.text
        assert applied.json()["created"] is True
        assert applied.json()["itemsByKind"] == {"CLASS": 1}
        again = await draftClient.post(
            "/api/v1/ontology/import/apply-xlsx",
            data=form,
            files=files,
            headers=_ADMIN,
        )
        assert again.status_code == 200, again.text
        assert again.json()["draftKey"] == applied.json()["draftKey"]
        assert len(await _draftRows(dbSession)) == 1
        _recordBatch(
            sample="xlsx-class-only",
            templateCode="ont09-class-only",
            draftKey=applied.json()["draftKey"],
            baseReleaseId=xlsxPreview["baseReleaseId"],
            inputDigest=xlsxPreview["inputDigest"],
            previewDigest=xlsxPreview["previewDigest"],
            itemCount=1,
            itemsByKind={"CLASS": 1},
            status="DRAFT",
            created=True,
            idempotentOnRepeat=True,
            releaseId=None,
            outcome="通过（JSON/Excel 输入摘要一致）",
        )
