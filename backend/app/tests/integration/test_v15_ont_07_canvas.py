"""ONT-07 多视图画布：真实 PostgreSQL + 完整 API 链路验收。"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import (
    BusinessObject,
    DataDomain,
    OntologyClass,
    OntologyProperty,
    OntologyRelation,
)

pytestmark = pytest.mark.asyncio

_ADMIN = {"X-User-Id": "ont07-admin", "X-User-Roles": "admin"}
_READER = {
    "X-User-Id": "ont07-reader",
    "X-User-Roles": "user",
    "X-User-Departments": "dept-a",
}


async def _class(
    session: AsyncSession,
    code: str,
    *,
    alias: str = "同名对象",
    parent: OntologyClass | None = None,
) -> OntologyClass:
    row = OntologyClass(
        class_name=code,
        class_alias=alias,
        source_table=f"T_{code}",
        object_type="Transaction",
        responsible_department="dept-a",
        responsible_user="owner1",
        parent_class_id=parent.id if parent else None,
        version=1,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return row


def _edit(**overrides: object) -> dict[str, object]:
    return {
        "kind": "SET_PARENT",
        "sourceCode": "A",
        "targetCode": "B",
        **overrides,
    }


async def test_canvas_uses_stable_keys_and_filters_disconnected_edges(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    first = await _class(dbSession, "SAME_A")
    second = await _class(dbSession, "SAME_B")
    dbSession.add(
        OntologyRelation(
            source_class_id=first.id,
            target_class_id=second.id,
            relation_type="RELATED_TO",
        )
    )
    dbSession.add(
        OntologyProperty(
            class_id=first.id,
            property_name="id",
            data_type="STRING",
            is_primary_key=True,
        )
    )
    await dbSession.commit()

    response = await client.get("/api/v1/ontology/canvas", headers=_READER)
    assert response.status_code == 200, response.text
    graph = response.json()
    # ⚠️ **不能用集合相等**：本体类是**读开放**的共享知识资产
    # （`OntologyClassGroupingService.listVisibleClasses` 明写「读开放」，
    #  与既有列表端点 `GET /ontology/classes` 同口径）⇒ 画布里**必然**还有
    #  别的活类（含 conftest/种子带入的采购域类）⇒ 这里只断言**本用例种子在**。
    keys = {node["objectKey"] for node in graph["nodes"]}
    assert {"class:SAME_A", "class:SAME_B"} <= keys, keys
    assert all(node["canWrite"] is False for node in graph["nodes"])
    assert graph["edges"][0]["objectKey"] == "relation:SAME_A#RELATED_TO#SAME_B"

    filtered = await client.get(
        "/api/v1/ontology/canvas", params={"query": "SAME_A"}, headers=_READER
    )
    assert filtered.status_code == 200, filtered.text
    assert [node["objectKey"] for node in filtered.json()["nodes"]] == ["class:SAME_A"]
    assert filtered.json()["edges"] == [], "筛选后不得保留指向不可见节点的边"

    for dimension, key in (("type", "Transaction"), ("department", "dept-a"), ("user", "owner1")):
        grouped = await client.get(
            "/api/v1/ontology/canvas", params={"dimension": dimension}, headers=_READER
        )
        assert grouped.status_code == 200, grouped.text
        assert {group["key"] for group in grouped.json()["groups"]} == {key}

    detail = await client.get("/api/v1/ontology/canvas/classes/SAME_A", headers=_READER)
    assert detail.status_code == 200, detail.text
    assert detail.json()["objectKey"] == "class:SAME_A"
    assert detail.json()["properties"][0]["objectKey"] == "property:SAME_A.id"
    assert len(detail.json()["baseDigest"]) == 64


async def test_canvas_hides_restricted_business_objects_and_their_edges(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    cls = await _class(dbSession, "RESTRICTED_CLASS")
    # 幂等 seed：`data_domain.code` 是主键 ⇒ 同库已有（其它用例/种子种过）时
    # 直接复用，**不重复插入**（否则 UniqueViolationError）。
    domainExists = (
        await dbSession.execute(
            select(DataDomain.code).where(DataDomain.code == "PROCUREMENT")
        )
    ).first()
    if domainExists is None:
        dbSession.add(DataDomain(code="PROCUREMENT", name="采购"))
    dbSession.add(
        BusinessObject(
            code="RESTRICTED_OBJECT",
            name="受限对象",
            header_class_id=cls.id,
            primary_domain_id="PROCUREMENT",
        )
    )
    await dbSession.commit()

    admin_graph = await client.get("/api/v1/ontology/canvas")
    assert admin_graph.status_code == 200, admin_graph.text
    assert "object:RESTRICTED_OBJECT" in {
        node["objectKey"] for node in admin_graph.json()["nodes"]
    }
    assert any(edge["kind"] == "BINDING" for edge in admin_graph.json()["edges"])

    reader_graph = await client.get("/api/v1/ontology/canvas", headers=_READER)
    assert reader_graph.status_code == 200, reader_graph.text
    assert "object:RESTRICTED_OBJECT" not in {
        node["objectKey"] for node in reader_graph.json()["nodes"]
    }
    assert not any(edge["kind"] == "BINDING" for edge in reader_graph.json()["edges"])


async def test_canvas_rejects_cycle_missing_parent_duplicate_and_stale_revision(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    root = await _class(dbSession, "A")
    child = await _class(dbSession, "B", parent=root)
    await _class(dbSession, "C")
    dbSession.add(
        OntologyRelation(
            source_class_id=root.id,
            target_class_id=child.id,
            relation_type="SUPPLIES",
        )
    )
    await dbSession.commit()

    response = await client.post(
        "/api/v1/ontology/canvas/validate",
        headers=_READER,
        json={
            "edits": [
                _edit(sourceCode="B", targetCode="A"),
                _edit(sourceCode="A", targetCode="GHOST"),
                _edit(kind="CREATE_RELATION", sourceCode="A", targetCode="B", relationType="SUPPLIES"),
                _edit(sourceCode="A", targetCode="C", baseDigest="outdated"),
            ]
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert {
        "CYCLIC_INHERITANCE",
        "MISSING_REFERENCE",
        "DUPLICATE_CODE",
        "STALE_REVISION",
    } <= {issue["code"] for issue in body["issues"]}
    assert set(body["affectedClassCodes"]) == {"A", "B", "C", "GHOST"}

    legal_business_cycle = await client.post(
        "/api/v1/ontology/canvas/validate",
        headers=_READER,
        json={
            "edits": [
                _edit(kind="CREATE_RELATION", sourceCode="B", targetCode="A", relationType="SUPPLIES")
            ]
        },
    )
    assert legal_business_cycle.status_code == 200, legal_business_cycle.text
    assert legal_business_cycle.json()["ok"] is True, legal_business_cycle.text


async def test_canvas_draft_save_is_admin_only_and_does_not_change_effective_model(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    child = await _class(dbSession, "CHILD")
    parent = await _class(dbSession, "PARENT")
    detail = await client.get("/api/v1/ontology/canvas/classes/CHILD")
    digest = detail.json()["baseDigest"]
    payload = {
        "draftKey": "ont07-parent-draft",
        "edits": [_edit(sourceCode="CHILD", targetCode="PARENT", baseDigest=digest)],
    }

    forbidden = await client.post("/api/v1/ontology/canvas/drafts", headers=_READER, json=payload)
    assert forbidden.status_code == 403, forbidden.text
    assert await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange)) == 0

    created = await client.post("/api/v1/ontology/canvas/drafts", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["draftKey"] == "ont07-parent-draft"
    assert created.json()["items"][0]["kind"] == "CLASS"
    assert created.json()["items"][0]["payload"]["parentClassName"] == "PARENT"

    reopened = await client.get("/api/v1/knowledge-drafts/ont07-parent-draft")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["items"][0]["targetId"] == child.id
    await dbSession.refresh(child)
    assert child.parent_class_id is None, "保存草稿不得修改生效父类"
    assert parent.id != child.id


async def test_canvas_relation_save_reports_int02_contract_blocker_without_writes(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    await _class(dbSession, "SUPPLIER")
    await _class(dbSession, "PURCHASE_ORDER")
    response = await client.post(
        "/api/v1/ontology/canvas/drafts",
        json={
            "draftKey": "ont07-relation-blocked",
            "edits": [
                _edit(
                    kind="CREATE_RELATION",
                    sourceCode="SUPPLIER",
                    targetCode="PURCHASE_ORDER",
                    relationType="SUPPLIES",
                )
            ],
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "ONT07_EDIT_NOT_DRAFTABLE"
    assert await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange)) == 0
    assert await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0
