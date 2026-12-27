"""V1.5.2 ONT-07 增量：画布关系草稿 / 局部展开 / 待维护分组 / 关闭编辑。

覆盖：
- 画布新增语义关系 ⇒ C1 ``SEMANTIC_RELATION / CREATE`` 草稿（可重开、未批准不生效、
  只读身份 403 + 零写入）；
- 撤销连线 ⇒ ``SEMANTIC_RELATION / DELETE`` 草稿（生效版不变、不误删其他关系、
  过期修订 / 不存在被拒）；
- 局部展开（``focus`` + ``depth``）；
- 缺属性 / 责任信息标待维护（含未知部门 / 责任人）与同名不同编码定位；
- 关闭画布编辑（草稿开关默认关）时读面 / 校验仍在、写面 409 零写入。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import OntologyClass, OntologyRelation
from app.tests.integration._v152_ont07_support import (
    _READER,
    _class,
    _edit,
    openDraftClient,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture()
async def draftClient(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    """草稿层**打开**的测试客户端（路由注入见 ``openDraftClient``）。"""
    async with openDraftClient(monkeypatch) as ac:
        yield ac


async def test_canvas_relation_draft_is_admin_only_reopens_and_stays_ineffective(
    draftClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """C03 / C06 / C09 / 退出条件：画布新增语义关系可重开草稿，未批准不生效，
    无权入口不可写（只读身份直调 ⇒ 403 + 零写入）。
    """
    await _class(dbSession, "SUPPLIER")
    await _class(dbSession, "PURCHASE_ORDER")
    await _class(dbSession, "CONTRACT")
    edits = [
        _edit(
            kind="CREATE_RELATION",
            sourceCode="SUPPLIER",
            targetCode="PURCHASE_ORDER",
            relationType="SUPPLIES",
        ),
        _edit(
            kind="CREATE_RELATION",
            sourceCode="SUPPLIER",
            targetCode="CONTRACT",
            relationType="CONTAINS",
        ),
    ]
    payload = {"draftKey": "ont07-relation-draft", "edits": edits}

    forbidden = await draftClient.post(
        "/api/v1/ontology/canvas/drafts", headers=_READER, json=payload
    )
    assert forbidden.status_code == 403, forbidden.text
    assert (
        await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange))
        == 0
    ), "只读身份直调保存不得留下任何草稿行"

    created = await draftClient.post("/api/v1/ontology/canvas/drafts", json=payload)
    assert created.status_code == 201, created.text
    items = created.json()["items"]
    assert len(items) == 2, items
    assert all(item["kind"] == "SEMANTIC_RELATION" for item in items)
    assert all(item["operation"] == "CREATE" for item in items)
    triples = {
        (
            item["payload"]["sourceClassName"],
            item["payload"]["targetClassName"],
            item["payload"]["relationType"],
        )
        for item in items
    }
    assert triples == {
        ("SUPPLIER", "PURCHASE_ORDER", "SUPPLIES"),
        ("SUPPLIER", "CONTRACT", "CONTAINS"),
    }, triples

    # 重开草稿：结构与提交时逐条一致。
    reopened = await draftClient.get("/api/v1/knowledge-drafts/ont07-relation-draft")
    assert reopened.status_code == 200, reopened.text
    # R15.C03：画布入口无来源凭证记录 ⇒ sourceType/sourceRef 明确为 null，
    # 不得按键前缀（ont07-）推断来源；列表反查同口径。
    assert reopened.json()["sourceType"] is None
    assert reopened.json()["sourceRef"] is None
    listed = await draftClient.get("/api/v1/knowledge-drafts", params={"limit": 50})
    assert listed.status_code == 200, listed.text
    listedRow = next(
        row
        for row in listed.json()
        if row["draftKey"] == "ont07-relation-draft"
    )
    assert listedRow["sourceType"] is None
    assert listedRow["sourceRef"] is None
    reopenedItems = reopened.json()["items"]
    assert len(reopenedItems) == 2
    assert {
        (
            item["payload"]["sourceClassName"],
            item["payload"]["targetClassName"],
            item["payload"]["relationType"],
        )
        for item in reopenedItems
    } == triples

    # 未批准不生效：生效表零改动；画布读模型看不到这两条草稿连线。
    assert (
        await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0
    )
    graph = await draftClient.get("/api/v1/ontology/canvas")
    assert graph.status_code == 200, graph.text
    assert not any(edge["kind"] == "RELATION" for edge in graph.json()["edges"])

    # 未批准直接发布 ⇒ 409 DRAFT_NOT_APPROVED，且仍零生效写入。
    publish = await draftClient.post(
        "/api/v1/knowledge-drafts/ont07-relation-draft/publish",
        json={"version": "v-next"},
    )
    assert publish.status_code == 409, publish.text
    assert publish.json()["details"]["code"] == "DRAFT_NOT_APPROVED", publish.text
    assert (
        await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0
    )


async def test_canvas_delete_relation_draft_only_touches_target_and_rejects_stale(
    draftClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """C04 / C09：撤销连线只落草稿（生效版不变、不误删其他对象）；
    过期修订与不存在的连线被拒绝。"""
    a = await _class(dbSession, "DEL_A")
    b = await _class(dbSession, "DEL_B")
    c = await _class(dbSession, "DEL_C")
    target = OntologyRelation(
        source_class_id=a.id,
        target_class_id=b.id,
        relation_type="SUPPLIES",
    )
    other = OntologyRelation(
        source_class_id=b.id,
        target_class_id=c.id,
        relation_type="CONTAINS",
    )
    dbSession.add_all([target, other])
    await dbSession.commit()
    await dbSession.refresh(target)
    await dbSession.refresh(other)

    stale = await draftClient.post(
        "/api/v1/ontology/canvas/validate",
        json={
            "edits": [
                _edit(
                    kind="DELETE_RELATION",
                    sourceCode="DEL_A",
                    targetCode="DEL_B",
                    relationType="SUPPLIES",
                    baseDigest="outdated",
                )
            ]
        },
    )
    assert stale.status_code == 200, stale.text
    assert stale.json()["ok"] is False
    assert "STALE_REVISION" in {issue["code"] for issue in stale.json()["issues"]}

    missing = await draftClient.post(
        "/api/v1/ontology/canvas/validate",
        json={
            "edits": [
                _edit(
                    kind="DELETE_RELATION",
                    sourceCode="DEL_A",
                    targetCode="DEL_C",
                    relationType="SUPPLIES",
                )
            ]
        },
    )
    assert missing.status_code == 200, missing.text
    assert "TARGET_NOT_FOUND" in {
        issue["code"] for issue in missing.json()["issues"]
    }

    duplicate_delete = await draftClient.post(
        "/api/v1/ontology/canvas/validate",
        json={
            "edits": [
                _edit(
                    kind="DELETE_RELATION",
                    sourceCode="DEL_A",
                    targetCode="DEL_B",
                    relationType="SUPPLIES",
                ),
                _edit(
                    kind="DELETE_RELATION",
                    sourceCode="DEL_A",
                    targetCode="DEL_B",
                    relationType="SUPPLIES",
                ),
            ]
        },
    )
    assert duplicate_delete.status_code == 200, duplicate_delete.text
    assert "DUPLICATE_CODE" in {
        issue["code"] for issue in duplicate_delete.json()["issues"]
    }

    created = await draftClient.post(
        "/api/v1/ontology/canvas/drafts",
        json={
            "draftKey": "ont07-delete-relation",
            "edits": [
                _edit(
                    kind="DELETE_RELATION",
                    sourceCode="DEL_A",
                    targetCode="DEL_B",
                    relationType="SUPPLIES",
                )
            ],
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()["items"][0]
    assert item["kind"] == "SEMANTIC_RELATION"
    assert item["operation"] == "DELETE"
    assert item["targetId"] == target.id, item

    reopened = await draftClient.get("/api/v1/knowledge-drafts/ont07-delete-relation")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["items"][0]["targetId"] == target.id

    # 生效版无变化：目标与其他关系都仍在。
    await dbSession.refresh(target)
    await dbSession.refresh(other)
    assert target.id == item["targetId"]
    assert (
        await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 2
    )


async def test_canvas_two_paths_semantic_relations_can_be_built_saved_and_reopened(
    draftClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """C03：供应商 → 订单 / 供应商 → 合同 两条**语义关系**路径可建、可存、
    可重开；结构一致且发布前不影响画布读模型与生效表。"""
    await _class(dbSession, "REL_SUPPLIER")
    await _class(dbSession, "REL_ORDER")
    await _class(dbSession, "REL_CONTRACT")
    triples = [
        ("REL_SUPPLIER", "REL_ORDER", "SUPPLIES"),
        ("REL_SUPPLIER", "REL_CONTRACT", "CONTAINS"),
    ]
    edits = [
        _edit(
            kind="CREATE_RELATION",
            sourceCode=source,
            targetCode=target,
            relationType=relationType,
        )
        for source, target, relationType in triples
    ]
    validated = await draftClient.post(
        "/api/v1/ontology/canvas/validate", json={"edits": edits}
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["ok"] is True, validated.text

    created = await draftClient.post(
        "/api/v1/ontology/canvas/drafts",
        json={"draftKey": "ont07-relation-two-paths", "edits": edits},
    )
    assert created.status_code == 201, created.text
    assert len(created.json()["items"]) == 2

    reopened = await draftClient.get(
        "/api/v1/knowledge-drafts/ont07-relation-two-paths"
    )
    assert reopened.status_code == 200, reopened.text
    reopenedTriples = {
        (
            item["payload"]["sourceClassName"],
            item["payload"]["targetClassName"],
            item["payload"]["relationType"],
        )
        for item in reopened.json()["items"]
    }
    assert reopenedTriples == set(triples)

    graph = await draftClient.get("/api/v1/ontology/canvas")
    assert graph.status_code == 200, graph.text
    edgeKeys = {edge["objectKey"] for edge in graph.json()["edges"]}
    assert "relation:REL_SUPPLIER#SUPPLIES#REL_ORDER" not in edgeKeys
    assert "relation:REL_SUPPLIER#CONTAINS#REL_CONTRACT" not in edgeKeys
    assert (
        await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 0
    )


async def test_canvas_partial_expansion_focus_and_depth(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C06：大图局部展开（focus + depth）——只返回邻域节点与其中边，
    总规模仍可核对；不可见 / 未知聚焦对象被拒绝。"""
    center = await _class(dbSession, "FOCUS_CENTER")
    near = await _class(dbSession, "FOCUS_NEAR")
    far = await _class(dbSession, "FOCUS_FAR")
    await _class(dbSession, "FOCUS_ISOLATED")
    dbSession.add_all(
        [
            OntologyRelation(
                source_class_id=center.id,
                target_class_id=near.id,
                relation_type="SUPPLIES",
            ),
            OntologyRelation(
                source_class_id=near.id,
                target_class_id=far.id,
                relation_type="CONTAINS",
            ),
        ]
    )
    await dbSession.commit()

    depth0 = await client.get(
        "/api/v1/ontology/canvas",
        params={"focus": "class:FOCUS_CENTER", "depth": 0},
        headers=_READER,
    )
    assert depth0.status_code == 200, depth0.text
    body0 = depth0.json()
    assert [node["objectKey"] for node in body0["nodes"]] == [
        "class:FOCUS_CENTER"
    ], body0["nodes"]
    assert body0["edges"] == []
    assert body0["totalNodeCount"] > body0["nodeCount"]

    depth1 = await client.get(
        "/api/v1/ontology/canvas",
        params={"focus": "FOCUS_CENTER", "depth": 1},
        headers=_READER,
    )
    assert depth1.status_code == 200, depth1.text
    body1 = depth1.json()
    keys1 = {node["objectKey"] for node in body1["nodes"]}
    assert keys1 == {"class:FOCUS_CENTER", "class:FOCUS_NEAR"}, keys1
    assert {edge["objectKey"] for edge in body1["edges"]} == {
        "relation:FOCUS_CENTER#SUPPLIES#FOCUS_NEAR"
    }, body1["edges"]

    depth2 = await client.get(
        "/api/v1/ontology/canvas",
        params={"focus": "FOCUS_CENTER", "depth": 2},
        headers=_READER,
    )
    assert depth2.status_code == 200, depth2.text
    body2 = depth2.json()
    keys2 = {node["objectKey"] for node in body2["nodes"]}
    assert keys2 == {
        "class:FOCUS_CENTER",
        "class:FOCUS_NEAR",
        "class:FOCUS_FAR",
    }, keys2
    assert {edge["objectKey"] for edge in body2["edges"]} == {
        "relation:FOCUS_CENTER#SUPPLIES#FOCUS_NEAR",
        "relation:FOCUS_NEAR#CONTAINS#FOCUS_FAR",
    }

    unknown = await client.get(
        "/api/v1/ontology/canvas",
        params={"focus": "GHOST_CLASS"},
        headers=_READER,
    )
    assert unknown.status_code == 409, unknown.text


async def test_canvas_groups_pending_maintenance_and_same_name_distinct_codes(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C01 / C09：缺属性或责任信息标「待维护」（未知部门 / 责任人按缺失）；
    同名不同编码在不同视图里定位到各自的统一对象键。"""
    pending = OntologyClass(
        class_name="PENDING_CLASS",
        class_alias="待维护类",
        source_table="T_PENDING",
        object_type=None,
        responsible_department=None,
        responsible_user=None,
        version=1,
    )
    sameA = await _class(dbSession, "SAME_NAME_A", alias="同名对象")
    sameB = await _class(dbSession, "SAME_NAME_B", alias="同名对象")
    dbSession.add(pending)
    dbSession.add(
        OntologyClass(
            class_name="UNKNOWN_OWNER_CLASS",
            class_alias="未知部门责任人",
            source_table="T_UNKNOWN",
            object_type="Master",
            responsible_department="NO_SUCH_DEPT",
            responsible_user="no-such-user",
            version=1,
        )
    )
    await dbSession.commit()
    await dbSession.refresh(pending)

    graph = await client.get("/api/v1/ontology/canvas", headers=_READER)
    assert graph.status_code == 200, graph.text
    nodesByKey = {node["objectKey"]: node for node in graph.json()["nodes"]}
    pendingNode = nodesByKey["class:PENDING_CLASS"]
    assert pendingNode["pendingMaintenance"] is True
    assert set(pendingNode["missingFields"]) == {
        "objectType",
        "department",
        "user",
    }, pendingNode["missingFields"]
    unknownOwner = nodesByKey["class:UNKNOWN_OWNER_CLASS"]
    assert unknownOwner["pendingMaintenance"] is True
    assert {"department", "user"} <= set(unknownOwner["missingFields"])

    # 同名不同码：两个不同统一对象键都在（不是按显示名合并）。
    assert "class:SAME_NAME_A" in nodesByKey
    assert "class:SAME_NAME_B" in nodesByKey
    assert pendingNode["objectKey"] != unknownOwner["objectKey"]

    for dimension in ("type", "department", "user"):
        grouped = await client.get(
            "/api/v1/ontology/canvas",
            params={"dimension": dimension},
            headers=_READER,
        )
        assert grouped.status_code == 200, grouped.text
        groups = grouped.json()["groups"]
        assert any(
            "class:PENDING_CLASS" in group["nodeKeys"] for group in groups
        ), (dimension, groups)

    cards = await client.get("/api/v1/ontology/canvas/cards", headers=_READER)
    assert cards.status_code == 200, cards.text
    cardKeys = {
        key
        for group in cards.json()["groups"]
        for key in group["nodeKeys"]
    }
    assert {"class:SAME_NAME_A", "class:SAME_NAME_B"} <= cardKeys
    assert cards.json()["pendingCount"] >= 2

    tree = await client.get("/api/v1/ontology/canvas/tree", headers=_READER)
    assert tree.status_code == 200, tree.text

    # 跨视图同一把键：详情按编码各自返回，同名不串。
    detailA = await client.get(
        "/api/v1/ontology/canvas/classes/SAME_NAME_A", headers=_READER
    )
    detailB = await client.get(
        "/api/v1/ontology/canvas/classes/SAME_NAME_B", headers=_READER
    )
    assert detailA.status_code == 200 and detailB.status_code == 200
    assert detailA.json()["objectKey"] == "class:SAME_NAME_A"
    assert detailB.json()["objectKey"] == "class:SAME_NAME_B"
    assert sameA.id != sameB.id


async def test_canvas_reads_and_validate_remain_when_draft_flag_closed(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C07 / C08：关闭画布编辑（ENABLE_KNOWLEDGE_DRAFT 默认关）⇒ 写面 409，
    但列表 / 卡片 / 树 / 画布 / 详情 / 校验（零写入）仍可读；零草稿行。"""
    a = await _class(dbSession, "CLOSED_A")
    b = await _class(dbSession, "CLOSED_B", parent=a)
    relation = OntologyRelation(
        source_class_id=a.id,
        target_class_id=b.id,
        relation_type="SUPPLIES",
    )
    dbSession.add(relation)
    await dbSession.commit()

    for path in (
        "/api/v1/ontology/canvas",
        "/api/v1/ontology/canvas/list",
        "/api/v1/ontology/canvas/cards",
        "/api/v1/ontology/canvas/tree",
        "/api/v1/ontology/canvas/classes/CLOSED_A",
    ):
        response = await client.get(path, headers=_READER)
        assert response.status_code == 200, (path, response.text)

    validated = await client.post(
        "/api/v1/ontology/canvas/validate",
        headers=_READER,
        json={
            "edits": [
                _edit(kind="CREATE_RELATION", sourceCode="CLOSED_A", targetCode="CLOSED_B", relationType="CONTAINS")
            ]
        },
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["ok"] is True

    disabled = await client.post(
        "/api/v1/ontology/canvas/drafts",
        json={
            "draftKey": "ont07-flag-off",
            "edits": [
                _edit(kind="CREATE_RELATION", sourceCode="CLOSED_A", targetCode="CLOSED_B", relationType="CONTAINS")
            ],
        },
    )
    assert disabled.status_code == 409, disabled.text
    assert disabled.json()["details"]["code"] == "ONT07_DRAFT_DISABLED", disabled.text
    assert (
        await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange))
        == 0
    )
    assert (
        await dbSession.scalar(select(func.count()).select_from(OntologyRelation)) == 1
    )

