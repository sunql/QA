"""V1.5 INT-02 · 草稿隔离 / 关系有效期 / 发布恢复 —— **真实 PG + 完整 API 链路**。

覆盖的验收编号
--------------
===========  ==================================================================
C01         建草稿 ⇒ **生效属性行不变 / 生效快照不变**；旧写入口**不能绕行**（409）
C02         关联有效期：开始前 / 起点 / 结束时 / **重叠区间**（409）；接续区间允许共存
C03         **审批后改载荷 ⇒ 旧批准失效**（409）；影响面未知 ⇒ 不激活
C04         **两个并发发布只有一个成功**；投影失败 ⇒ 可重放且**不重复**
C07         非管理员写 ⇒ 403（不扩权）；未知投影目标 ⇒ 422（不当成功）
C08         发布后投影状态**可查**；回退（rollback）保留历史版本
===========  ==================================================================

⚠️ 全部走真实 PostgreSQL（``app/tests/integration/conftest.py`` 的 ``client`` /
``dbSession`` 夹具）⇒ 每个用例 TRUNCATE 全库，互不依赖顺序。

⚠️ **本文件属 ``integration/``** ⇒ 合并后**需重算 CI 基线**（分片按排序后
下标 mod 4 切）⇒ 归档里已登记，交 B 线 INT-08 统一核对。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.knowledge_draft_models import (
    KnowledgeDraftChange,
    ReleaseProjectionState,
)
from app.domain.models import (
    BusinessObject,
    DocumentCatalog,
    OntologyClass,
    OntologyProperty,
)
from app.domain.semantic_manifest_schema import SCHEMA_VERSION, manifestHash
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services.knowledge import release_projection_service as projectionModule
from app.services.knowledge.relation_access import resolveEffectiveRelations

pytestmark = pytest.mark.asyncio

_CLASS_NAME = "PurOrderDetail"
_OBJECT_CODE = "PUR_ORDER_DETAIL"
_DRAFT_PREFIX = "int02-draft"
_T0 = datetime(2026, 12, 14, 0, 0, 0, tzinfo=UTC)


@pytest.fixture()
async def session(dbSession: AsyncSession) -> AsyncIterator[AsyncSession]:
    """直接复用集成测试的真实 PG 会话（每测试 TRUNCATE）。"""
    yield dbSession


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


def _buildApp() -> Any:
    from app.tests._testapp import buildTestApp

    return buildTestApp(dbModule.getSessionFactory())


def _enableFlags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_KNOWLEDGE_DRAFT", "true")
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()


def _manifestWithClass(alias: str = "承诺交期") -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": [],
        "classes": [
            {
                "className": _CLASS_NAME,
                "classAlias": "采购订单明细",
                "description": None,
                "sourceTable": "T_PO_DETAIL",
                "objectType": "Master",
                "objectOwner": None,
                "parentClassName": None,
                "properties": [
                    {
                        "propertyName": "promisedDate",
                        "propertyAlias": alias,
                        "businessAliases": [],
                        "description": None,
                        "dataType": "STRING",
                        "isPrimaryKey": False,
                        "isForeignKey": False,
                        "refClassName": None,
                        "sourceColumn": "PROMISED_DATE",
                        "unit": None,
                        "allowedValues": [],
                        "isNotNull": None,
                        "minValue": None,
                        "maxValue": None,
                        "regexPattern": None,
                    }
                ],
            }
        ],
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [],
        "sourceBindings": [],
    }


async def _seedOntology(session: AsyncSession) -> tuple[OntologyClass, OntologyProperty]:
    """本体类 + 属性 + 业务对象（工作台字段写入的对象）。"""
    ontologyClass = OntologyClass(
        class_name=_CLASS_NAME,
        class_alias="采购订单明细",
        source_table="T_PO_DETAIL",
        object_type="Master",
        created_by="int02",
        version=1,
    )
    session.add(ontologyClass)
    await session.commit()
    await session.refresh(ontologyClass)
    prop = OntologyProperty(
        class_id=ontologyClass.id,
        property_name="promisedDate",
        property_alias="承诺交期",
        data_type="STRING",
        source_column="PROMISED_DATE",
    )
    session.add(prop)
    await session.commit()
    await session.refresh(prop)
    session.add(
        BusinessObject(
            code=_OBJECT_CODE,
            name="采购订单明细",
            header_class_id=ontologyClass.id,
            primary_domain_id="PROCUREMENT",
            created_by="int02",
        )
    )
    await session.commit()
    return ontologyClass, prop


async def _seedActiveRelease(
    session: AsyncSession, *, version: str = "v1-base"
) -> SemanticRelease:
    """一条 **ACTIVE** 的语义发布（= 生效快照 / 草稿的发布基线）。"""
    body = _manifestWithClass()
    row = SemanticRelease(
        version=version,
        status="ACTIVE",
        manifest_json=body,
        manifest_hash=manifestHash(body),
        schema_version=body["schemaVersion"],
        created_by="int02",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


async def _seedDocument(session: AsyncSession, documentId: str) -> DocumentCatalog:
    catalog = DocumentCatalog(
        document_id=documentId,
        document_name=f"文档 {documentId}",
        document_type="CONTRACT",
        version="v1.0",
        owner="int02",
        security_level="L1",
    )
    session.add(catalog)
    await session.commit()
    await session.refresh(catalog)
    return catalog


async def _propertyRevision(session: AsyncSession, propId: int) -> str:
    """工作台字段写入用的 revision（乐观并发令牌）。"""
    from app.services.object_workbench_service import _fieldRevision

    prop = await session.get(OntologyProperty, propId)
    assert prop is not None
    return _fieldRevision(prop)


# ---------------------------------------------------------------------------
# C01 · 草稿隔离：编辑草稿期间生效数据不变；旧写入口不能绕行
# ---------------------------------------------------------------------------


async def test_草稿不影响生效属性与生效快照(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C01：建草稿 ⇒ **生效属性行不变**、**生效快照不变**。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    release = await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-isolate",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["status"] == "DRAFT"
        assert body["baseReleaseId"] == release.id
        assert body["items"][0]["candidateDigest"] is None

    # 生效属性行**未变**。
    await session.refresh(prop)
    assert prop.property_alias == "承诺交期"
    # 生效快照**未变**。
    await session.refresh(release)
    assert release.manifest_json["classes"][0]["properties"][0]["propertyAlias"] == "承诺交期"


async def test_旧写入口不能绕行未发布草稿(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C01：目标上有未发布草稿 ⇒ 旧写入口 409（不能绕行）。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)
    revision = await _propertyRevision(session, prop.id)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-bypass",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text

        # 旧写入口：工作台字段写入 ⇒ 409（草稿占着这个目标）。
        blocked = await ac.put(
            f"/api/v1/object-workbench/{_OBJECT_CODE}/fields/{prop.id}",
            json={"expectedRevision": revision, "businessName": "直写改的名字"},
        )
        assert blocked.status_code == 409, blocked.text
        assert blocked.json()["details"]["code"] == "DRAFT_BLOCKS_DIRECT_WRITE"

    # 生效属性行**仍未变**。
    await session.refresh(prop)
    assert prop.property_alias == "承诺交期"


async def test_没有草稿时旧写入口行为不变(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """草稿层**不改**既有直写语义（没有草稿 ⇒ 直写照旧成功）。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)
    revision = await _propertyRevision(session, prop.id)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        ok = await ac.put(
            f"/api/v1/object-workbench/{_OBJECT_CODE}/fields/{prop.id}",
            json={"expectedRevision": revision, "businessName": "直写改的名字"},
        )
        assert ok.status_code == 200, ok.text

    await session.refresh(prop)
    assert prop.property_alias == "直写改的名字"


# ---------------------------------------------------------------------------
# C02 · 关联有效期区间
# ---------------------------------------------------------------------------


async def test_关联区间重叠被拒绝(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C02：同一关系的**重叠区间** ⇒ 409。"""
    _enableFlags(monkeypatch)
    await _seedDocument(session, "DOC-VAL-1")

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        first = await ac.post(
            "/api/v1/documents/relations",
            json={
                "documentId": "DOC-VAL-1",
                "entityType": "SUPPLIER",
                "entityKey": "S-001",
                "relationType": "CONTRACT",
                "validFrom": "2026-01-01T00:00:00+00:00",
                "validTo": "2026-06-01T00:00:00+00:00",
            },
        )
        assert first.status_code == 201, first.text

        # 与既有区间**重叠** ⇒ 409。
        overlap = await ac.post(
            "/api/v1/documents/relations",
            json={
                "documentId": "DOC-VAL-1",
                "entityType": "SUPPLIER",
                "entityKey": "S-001",
                "relationType": "CONTRACT",
                "validFrom": "2026-03-01T00:00:00+00:00",
                "validTo": "2026-09-01T00:00:00+00:00",
            },
        )
        assert overlap.status_code == 409, overlap.text
        assert overlap.json()["details"]["code"] == "RELATION_VALIDITY_OVERLAP"

        # **接续**（左闭右开 ⇒ t2 属于后一段）⇒ 允许共存。
        adjacent = await ac.post(
            "/api/v1/documents/relations",
            json={
                "documentId": "DOC-VAL-1",
                "entityType": "SUPPLIER",
                "entityKey": "S-001",
                "relationType": "CONTRACT",
                "validFrom": "2026-06-01T00:00:00+00:00",
                "validTo": "2026-12-01T00:00:00+00:00",
            },
        )
        assert adjacent.status_code == 201, adjacent.text


async def test_关联有效期按查询时点判定(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C02：**开始前 / 起点 / 结束时**的判定正确（左闭右开）。"""
    _enableFlags(monkeypatch)
    await _seedDocument(session, "DOC-VAL-2")

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/documents/relations",
            json={
                "documentId": "DOC-VAL-2",
                "entityType": "SUPPLIER",
                "entityKey": "S-002",
                "relationType": "CONTRACT",
                "validFrom": "2026-06-01T00:00:00+00:00",
                "validTo": "2026-12-01T00:00:00+00:00",
            },
        )
        assert created.status_code == 201, created.text

    async def _at(moment: datetime) -> set[tuple[str, str]]:
        return set(
            (await resolveEffectiveRelations(
                session, documentIds=["DOC-VAL-2"], validityAt=moment
            )).get("DOC-VAL-2", ())
        )

    # 开始**前** ⇒ 不生效。
    assert await _at(datetime(2026, 5, 31, tzinfo=UTC)) == set()
    # **起点** ⇒ 生效（左闭）。
    assert await _at(datetime(2026, 6, 1, tzinfo=UTC)) == {("SUPPLIER", "S-002")}
    # 区间**内** ⇒ 生效。
    assert await _at(datetime(2026, 9, 1, tzinfo=UTC)) == {("SUPPLIER", "S-002")}
    # **终点** ⇒ 已过期（右开）。
    assert await _at(datetime(2026, 12, 1, tzinfo=UTC)) == set()
    # 终点**之后** ⇒ 已过期。
    assert await _at(datetime(2026, 12, 2, tzinfo=UTC)) == set()


# ---------------------------------------------------------------------------
# C03 · 审批绑定与陈旧拒绝
# ---------------------------------------------------------------------------


async def test_审批后改载荷则旧批准失效(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C03：审批绑定**候选摘要** ⇒ 审批后改载荷 ⇒ 发布 409。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-stale",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        approved = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stale/approve"
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["items"][0]["candidateDigest"]

        # 审批之后**改载荷**（绕过 API 直接改库，模拟并发编辑）。
        row = (
            await session.execute(
                select(KnowledgeDraftChange).where(
                    KnowledgeDraftChange.draft_key == f"{_DRAFT_PREFIX}-stale"
                )
            )
        ).scalar_one()
        row.payload = {"propertyAlias": "偷偷改的名字"}
        await session.commit()

        published = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stale/publish",
            json={"version": "v2-stale"},
        )
        assert published.status_code == 409, published.text
        assert published.json()["details"]["code"] == "DRAFT_APPROVAL_STALE"

    # 没有产生任何生效版本。
    actives = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert len(actives) == 1


async def test_未审批的草稿不能发布(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C03：草稿必须**先审批**才能发布。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-unapproved",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        published = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-unapproved/publish",
            json={"version": "v2-unapproved"},
        )
        assert published.status_code == 409, published.text
        assert published.json()["details"]["code"] == "DRAFT_NOT_APPROVED"


# ---------------------------------------------------------------------------
# C04 · 成组发布：并发唯一成功 + 投影可重放
# ---------------------------------------------------------------------------


async def test_成组发布后生效快照更新且投影可查(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C04/C08：成组发布 ⇒ 生效快照更新 + 投影状态**可查**。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    base = await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-publish",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        await ac.post(f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-publish/approve")
        published = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-publish/publish",
            json={"version": "v2-publish"},
        )
        assert published.status_code == 200, published.text
        body = published.json()
        assert body["previousReleaseId"] == base.id
        assert body["releaseId"] != base.id
        assert {p["target"] for p in body["projections"]} == {
            "DOCUMENT_RELATION",
            "SEMANTIC_RELATION",
            "GRAPH",
            "VECTOR",
        }

        projections = await ac.get(
            f"/api/v1/knowledge-drafts/releases/{body['releaseId']}/projections"
        )
        assert projections.status_code == 200, projections.text
        states = {p["target"]: p["status"] for p in projections.json()}
        assert states["DOCUMENT_RELATION"] == "OK"
        assert states["GRAPH"] == "PENDING"

    # 生效快照已切到新版本；旧版本**归档**（历史不删）。
    newActive = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert len(newActive) == 1
    assert newActive[0].id == body["releaseId"]
    assert (
        newActive[0].manifest_json["classes"][0]["properties"][0]["propertyAlias"]
        == "约定交期"
    )
    await session.refresh(base)
    assert base.status == "ARCHIVED"


async def test_两个并发发布只有一个成功(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C04：两个并发发布 ⇒ **只有一个**成功（另一个 409）。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-concurrent",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        await ac.post(f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-concurrent/approve")

        async def _publish(version: str) -> int:
            response = await ac.post(
                f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-concurrent/publish",
                json={"version": version},
            )
            return response.status_code

        results = await asyncio.gather(
            _publish("v2-concurrent-a"), _publish("v2-concurrent-b")
        )
        assert sorted(results) == [200, 409], results

    actives = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert len(actives) == 1


async def test_投影失败可重放且不重复(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C04：**图同步中断** ⇒ 记 FAILED ⇒ 重放成功且**不重复**。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    release = await _seedActiveRelease(session)

    calls: list[int] = []

    async def _failing(session: AsyncSession, releaseId: int, manifestHash: str) -> None:
        calls.append(releaseId)
        raise RuntimeError("图投影中断（模拟 Neo4j 不可用）")

    projectionModule.registerProjector(projectionModule.PROJECTION_GRAPH, _failing)
    try:
        app = _buildApp()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            replayed = await ac.post(
                f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
                json={"targets": ["GRAPH"]},
            )
            assert replayed.status_code == 200, replayed.text
            state = replayed.json()[0]
            assert state["status"] == "FAILED"
            assert "图投影中断" in (state["lastError"] or "")
            assert state["attempts"] == 1

            # 再放一次 ⇒ 仍失败，但**计数**增加（可重放，不重复计数）。
            again = await ac.post(
                f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
                json={"targets": ["GRAPH"]},
            )
            assert again.status_code == 200, again.text
            assert again.json()[0]["status"] == "FAILED"
            assert again.json()[0]["attempts"] == 2
    finally:
        projectionModule.resetProjectors()

    # 换成能成功的执行器 ⇒ 重放 ⇒ OK（**不新增行**：同 (release, target) 唯一）。
    projectionModule.registerProjector(
        projectionModule.PROJECTION_GRAPH, _okProjector
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            ok = await ac.post(
                f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
                json={"targets": ["GRAPH"]},
            )
            assert ok.status_code == 200, ok.text
            assert ok.json()[0]["status"] == "OK"
    finally:
        projectionModule.resetProjectors()

    rows = (
        await session.execute(
            select(ReleaseProjectionState).where(
                ReleaseProjectionState.release_id == release.id,
                ReleaseProjectionState.target == "GRAPH",
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].status == "OK"
    assert len(calls) == 2


async def _okProjector(session: AsyncSession, releaseId: int, manifestHash: str) -> None:
    """成功的投影执行器（幂等：什么也不做）。"""
    return None


# ---------------------------------------------------------------------------
# R15.C04/C05 · 批准停留 / 驳回不可发布 / 过期基线无部分写入并退回已批准
# ---------------------------------------------------------------------------


async def test_批准停留待发布_驳回不可发布_过期基线无部分写入(
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R15.C04/C05：批准≠生效；驳回后不可发布；基线漂移 409 且退回 APPROVED。"""
    from app.services.semantic_registry_service import semanticRegistry

    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    base = await _seedActiveRelease(session)
    item = {
        "kind": "PROPERTY",
        "operation": "UPDATE",
        "targetId": prop.id,
        "payload": {"propertyAlias": "约定交期"},
    }

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1) 批准后停在 APPROVED，生效快照不切换（旧查询仍读 base）。
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={"draftKey": f"{_DRAFT_PREFIX}-stay", "items": [item]},
        )
        assert created.status_code == 201, created.text
        approved = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stay/approve"
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "APPROVED"
        await session.refresh(base)
        assert base.status == "ACTIVE"
        assert (
            base.manifest_json["classes"][0]["properties"][0]["propertyAlias"]
            == "承诺交期"
        )
        assert (
            await session.execute(
                select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
            )
        ).scalars().all()[0].id == base.id

        # 2) 驳回后不可继续发布（REJECTED ⇒ 409 DRAFT_NOT_APPROVED）。
        rejectedDraft = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-rejected",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "驳回版"},
                    }
                ],
            },
        )
        assert rejectedDraft.status_code == 201, rejectedDraft.text
        rejected = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-rejected/reject"
        )
        assert rejected.status_code == 200, rejected.text
        assert rejected.json()["status"] == "REJECTED"
        deniedPublish = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-rejected/publish",
            json={"version": "v2-rejected"},
        )
        assert deniedPublish.status_code == 409, deniedPublish.text
        assert deniedPublish.json()["details"]["code"] == "DRAFT_NOT_APPROVED"

        # 3) 基线在批准后漂移（他人先发布了新基线）⇒ 发布 409 且无部分写入，
        #    草稿项退回 APPROVED（可重试 / 不永久锁定）。
        base.status = "ARCHIVED"
        driftBody = _manifestWithClass("新基线")
        driftActive = SemanticRelease(
            version="v2-drift",
            status="ACTIVE",
            manifest_json=driftBody,
            manifest_hash=manifestHash(driftBody),
            schema_version=driftBody["schemaVersion"],
            created_by="int02-other",
        )
        session.add(driftActive)
        await session.commit()
        await session.refresh(driftActive)
        semanticRegistry.invalidate()

        drifted = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stay/publish",
            json={"version": "v2-stay"},
        )
        assert drifted.status_code == 409, drifted.text
        assert drifted.json()["details"]["code"] == "DRAFT_BASELINE_DRIFTED"
        detail = await ac.get(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stay"
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["status"] == "APPROVED"
        assert {row["status"] for row in detail.json()["items"]} == {"APPROVED"}

        # 4) 失败后释放占位、可按原机制恢复：把基线切回原版本后同批重试可成功
        #    （无永久锁定；不新增第二条发布）。
        driftActive.status = "ARCHIVED"
        await session.commit()
        base.status = "ACTIVE"
        await session.commit()
        semanticRegistry.invalidate()
        retried = await ac.post(
            f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-stay/publish",
            json={"version": "v2-stay-retry"},
        )
        assert retried.status_code == 200, retried.text
        assert retried.json()["previousReleaseId"] == base.id
        retriedReleaseId = retried.json()["releaseId"]

    # 失败路径无部分写入：最终只有 base + 漂移副本 + 重试发布；ACTIVE 是重试发布。
    releases = (await session.execute(select(SemanticRelease))).scalars().all()
    assert {row.version for row in releases} == {
        "v1-base",
        "v2-drift",
        "v2-stay-retry",
    }
    actives = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert [row.id for row in actives] == [retriedReleaseId]
    stayRows = (
        await session.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == f"{_DRAFT_PREFIX}-stay"
            )
        )
    ).scalars().all()
    assert {row.status for row in stayRows} == {"PUBLISHED"}
    assert {row.release_id for row in stayRows} == {retriedReleaseId}


async def test_预检后他人改版报陈旧修订(
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R15.C04：预检携带的 baseDigest 因他人改版失效 ⇒ 预检报 STALE_REVISION（零写入）。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)
    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={
                "draftKey": f"{_DRAFT_PREFIX}-preflight-stale",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        baseDigest = created.json()["items"][0]["baseDigest"]
        assert baseDigest

        # 他人改版（生效行变化）。
        prop.property_alias = "他人改的别名"
        await session.commit()

        response = await ac.post(
            "/api/v1/knowledge-drafts/preflight",
            params={"draftKey": f"{_DRAFT_PREFIX}-preflight-stale"},
            json={
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "约定交期"},
                        "baseDigest": baseDigest,
                    }
                ]
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["ok"] is False
        codes = {issue["code"] for issue in body["issues"]}
        assert "STALE_REVISION" in codes, body
        # 预检零写入：生效行与草稿都未变。
        await session.refresh(prop)
        assert prop.property_alias == "他人改的别名"
        rows = (
            await session.execute(
                select(KnowledgeDraftChange).where(
                    KnowledgeDraftChange.draft_key
                    == f"{_DRAFT_PREFIX}-preflight-stale"
                )
            )
        ).scalars().all()
        assert len(rows) == 1 and rows[0].status == "DRAFT"


# ---------------------------------------------------------------------------
# C07 · 权限与未知目标
# ---------------------------------------------------------------------------


async def test_非管理员不能建草稿(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C07：非管理员 ⇒ 403（**不扩权**）。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        denied = await ac.post(
            "/api/v1/knowledge-drafts",
            headers={"X-User-Id": "int02-plain", "X-User-Roles": "user"},
            json={
                "draftKey": f"{_DRAFT_PREFIX}-denied",
                "items": [
                    {
                        "kind": "PROPERTY",
                        "operation": "UPDATE",
                        "targetId": prop.id,
                        "payload": {"propertyAlias": "越权改"},
                    }
                ],
            },
        )
        assert denied.status_code == 403, denied.text

    rows = (
        await session.execute(select(KnowledgeDraftChange))
    ).scalars().all()
    assert rows == []


async def test_草稿写路由普通用户与未授权角色均403(
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R15.C03：七条草稿写路由对非管理员角色一律 403 且零副作用。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    base = await _seedActiveRelease(session)

    app = _buildApp()
    victimItem = {
        "kind": "PROPERTY",
        "operation": "UPDATE",
        "targetId": prop.id,
        "payload": {"propertyAlias": "越权改"},
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post(
            "/api/v1/knowledge-drafts",
            json={"draftKey": f"{_DRAFT_PREFIX}-authz", "items": [victimItem]},
        )
        assert created.status_code == 201, created.text

    writeCalls: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", "/api/v1/knowledge-drafts", {"draftKey": f"{_DRAFT_PREFIX}-denied-new", "items": [victimItem]}),
        ("POST", f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-authz/approve", None),
        ("POST", f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-authz/reject", None),
        ("POST", f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-authz/revoke", None),
        ("POST", f"/api/v1/knowledge-drafts/{_DRAFT_PREFIX}-authz/publish", {"version": "v2-denied"}),
        (
            "POST",
            "/api/v1/knowledge-drafts/releases/1/projections/replay",
            {"targets": ["GRAPH"]},
        ),
    ]
    roleHeaders = [
        {"X-User-Id": "int02-plain", "X-User-Roles": "user"},
        {"X-User-Id": "int02-guest", "X-User-Roles": "guest"},
    ]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        for headers in roleHeaders:
            for method, path, body in writeCalls:
                response = await ac.request(
                    method, path, headers=headers, json=body
                )
                assert response.status_code == 403, (
                    headers,
                    path,
                    response.status_code,
                    response.text,
                )
            # 零写入预检按 INT-02 / ONT-10 契约「读/预检登录即可」保持普通用户可用，
            # 且不产生任何草稿行（上面已断言）。
            preflight = await ac.post(
                "/api/v1/knowledge-drafts/preflight",
                headers=headers,
                json={"items": [victimItem]},
            )
            assert preflight.status_code == 200, preflight.text
            # T08：语义发布回滚（恢复流程）同样仅 admin；普通/未授权角色 403。
            deniedRollback = await ac.post(
                f"/api/v1/semantic/releases/{base.id}/rollback",
                headers=headers,
                json={"version": "v2-denied-rollback"},
            )
            assert deniedRollback.status_code == 403, deniedRollback.text

    # 全部被拒后：原草稿仍是 DRAFT、无新草稿、无新生效版本。
    rows = (
        await session.execute(
            select(KnowledgeDraftChange).where(
                KnowledgeDraftChange.draft_key == f"{_DRAFT_PREFIX}-authz"
            )
        )
    ).scalars().all()
    assert {row.status for row in rows} == {"DRAFT"}
    totalRows = (
        await session.execute(select(KnowledgeDraftChange))
    ).scalars().all()
    assert len(totalRows) == len(rows)
    active = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert [row.id for row in active] == [base.id]


async def test_未知投影目标被拒绝(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C07：未知投影目标 ⇒ 422（**不把未知当成功**）。"""
    _enableFlags(monkeypatch)
    release = await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        rejected = await ac.post(
            f"/api/v1/knowledge-drafts/releases/{release.id}/projections/replay",
            json={"targets": ["NOT_A_TARGET"]},
        )
        assert rejected.status_code == 422, rejected.text


# ---------------------------------------------------------------------------
# C08 · 恢复：回退保留历史版本
# ---------------------------------------------------------------------------


async def test_回退后当前版本回退但历史保留(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C08：回退（rollback，副本式）⇒ 当前版本回退，**历史行不删**。"""
    _enableFlags(monkeypatch)
    ontologyClass, prop = await _seedOntology(session)
    base = await _seedActiveRelease(session)

    app = _buildApp()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        rolled = await ac.post(
            f"/api/v1/semantic/releases/{base.id}/rollback",
            json={"version": "v1-restore", "note": "int02 恢复演练"},
        )
        assert rolled.status_code == 200, rolled.text
        newId = rolled.json()["release"]["id"]

    actives = (
        await session.execute(
            select(SemanticRelease).where(SemanticRelease.status == "ACTIVE")
        )
    ).scalars().all()
    assert len(actives) == 1
    assert actives[0].id == newId
    # 历史行**保留**（旧版本仍是 ARCHIVED，不删）。
    await session.refresh(base)
    assert base.status == "ARCHIVED"
    total = (await session.execute(select(SemanticRelease))).scalars().all()
    assert len(total) == 2
