"""ONT-07 多视图画布：真实 PostgreSQL + 完整 API 链路验收。

覆盖的验收编号
--------------
===========  ==================================================================
C01         列表 / 卡片 / 层级树 / 画布**同一把对象键**（``objectKey``）
C02         只读画布对**所有登录用户**开放；业务对象按目录范围收窄
C03         画布编辑**落 INT-02 草稿**（生效版发布前不变），写入口 admin-only
C05         写前校验四类拦截：继承环 / 缺失引用 / 重复边 / 过期修订
===========  ==================================================================

⚠️ 全部走真实 PostgreSQL（``app/tests/integration/conftest.py`` 的 ``client`` /
``dbSession`` 夹具）⇒ 每个用例 TRUNCATE 全库，互不依赖顺序。

⚠️ **本文件属 ``integration/``** ⇒ 合并后**需重算 CI 基线**（分片按排序后
下标 mod 4 切）⇒ 归档里已登记，交 B 线 INT-08 统一核对。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.knowledge_draft_models import KnowledgeDraftChange
from app.domain.models import (
    BusinessObject,
    DataDomain,
    DocumentCatalog,
    DocumentEntityRelation,
    OntologyProperty,
    OntologyRelation,
)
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

    # ⚠️ **不能用集合相等**：分组键取自**全部可见类**（本体类读开放）⇒
    # 必然还有 conftest 种入的采购域类（其 ``object_type`` 为空 ⇒ 落在
    # 「待维护对象类型」组，组键为 ``None``）。⇒ 只断言**本用例种子所在组**。
    for dimension, key in (("type", "Transaction"), ("department", "dept-a"), ("user", "owner1")):
        grouped = await client.get(
            "/api/v1/ontology/canvas", params={"dimension": dimension}, headers=_READER
        )
        assert grouped.status_code == 200, grouped.text
        groupKeys = {group["key"] for group in grouped.json()["groups"]}
        assert key in groupKeys, (dimension, groupKeys)

    detail = await client.get("/api/v1/ontology/canvas/classes/SAME_A", headers=_READER)
    assert detail.status_code == 200, detail.text
    assert detail.json()["objectKey"] == "class:SAME_A"
    assert detail.json()["properties"][0]["objectKey"] == "property:SAME_A.id"
    assert len(detail.json()["baseDigest"]) == 64


async def test_canvas_node_detail_with_knowledge_rows_does_not_500(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """节点详情**带「关联知识」**时不得 500。

    ⚠️ 回归来源（2026-12-26 用户实测）：画布页签点开 ``DIM_IMATERIAL`` /
    ``DIM_SUPPLIER`` ⇒ ``GET /api/v1/ontology/canvas/classes/{code}`` **500**，
    根因 ``AttributeError: 'DocumentCatalog' object has no attribute 'title'``
    —— 该模型只有 ``document_name``，没有 ``title``。
    ⇒ 之前**没炸**是因为那些类没有文档关联（``_knowledgeRows`` 提前返回空集）
    ⇒ 只有「挂了文档」的类才走到那一行 ⇒ 典型「少数类红、多数类绿」。

    判据：200 + 关联知识行带文档标题（``title`` 契约保持不变）。
    """
    cls = await _class(dbSession, "KNOWLEDGE_CLASS")
    dbSession.add(
        DocumentCatalog(
            document_id="doc-canvas-1",
            document_name="供应商年度合同",
            document_type="CONTRACT",
            security_level="L1",
        )
    )
    dbSession.add(
        DocumentEntityRelation(
            document_id="doc-canvas-1",
            entity_type="ONTOLOGY_CLASS",
            entity_key=cls.class_name,
            relation_type="CONTRACT",
        )
    )
    await dbSession.commit()

    response = await client.get(
        "/api/v1/ontology/canvas/classes/KNOWLEDGE_CLASS", headers=_READER
    )
    assert response.status_code == 200, response.text
    knowledge = response.json()["knowledge"]
    assert len(knowledge) == 1, knowledge
    assert knowledge[0]["documentId"] == "doc-canvas-1"
    assert knowledge[0]["title"] == "供应商年度合同"
    assert knowledge[0]["documentType"] == "CONTRACT"
    assert knowledge[0]["relationType"] == "CONTRACT"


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
    await _class(dbSession, "D")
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
                # ① 继承环：把 A 的父类改成 B（B 的父类本就是 A）⇒ A→B→A。
                _edit(sourceCode="A", targetCode="B"),
                # ② 缺失引用：把 C 的父类改成不存在的 GHOST。
                _edit(sourceCode="C", targetCode="GHOST"),
                # ③ 重复边：A→B SUPPLIES 已存在。
                _edit(kind="CREATE_RELATION", sourceCode="A", targetCode="B", relationType="SUPPLIES"),
                # ④ 过期修订：D 的基线摘要与当前生效行不一致。
                _edit(sourceCode="D", targetCode="C", baseDigest="outdated"),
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
    assert set(body["affectedClassCodes"]) == {"A", "B", "C", "D", "GHOST"}
    # 影响预览：受影响边集合**用画布同一把键** ⇒ 前端可直接高亮。
    assert "relation:A#SUPPLIES#B" in body["affectedEdgeKeys"], body["affectedEdgeKeys"]
    assert "inheritance:B" in body["affectedEdgeKeys"], body["affectedEdgeKeys"]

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

    invalid_relations = await client.post(
        "/api/v1/ontology/canvas/validate",
        headers=_READER,
        json={
            "edits": [
                # 自环：源类与目标类相同 ⇒ SELF_RELATION
                _edit(
                    kind="CREATE_RELATION",
                    sourceCode="A",
                    targetCode="A",
                    relationType="SUPPLIES",
                ),
                # 非法关系类型 ⇒ INVALID_RELATION_TYPE
                _edit(
                    kind="CREATE_RELATION",
                    sourceCode="A",
                    targetCode="C",
                    relationType="BOGUS",
                ),
            ]
        },
    )
    assert invalid_relations.status_code == 200, invalid_relations.text
    invalidBody = invalid_relations.json()
    assert invalidBody["ok"] is False
    invalidCodes = {issue["code"] for issue in invalidBody["issues"]}
    assert {"SELF_RELATION", "INVALID_RELATION_TYPE"} <= invalidCodes, invalidCodes


async def test_canvas_draft_save_is_admin_only_and_does_not_change_effective_model(
    draftClient: AsyncClient, dbSession: AsyncSession
) -> None:
    child = await _class(dbSession, "CHILD")
    parent = await _class(dbSession, "PARENT")
    detail = await draftClient.get("/api/v1/ontology/canvas/classes/CHILD")
    digest = detail.json()["baseDigest"]
    payload = {
        "draftKey": "ont07-parent-draft",
        "edits": [_edit(sourceCode="CHILD", targetCode="PARENT", baseDigest=digest)],
    }

    forbidden = await draftClient.post(
        "/api/v1/ontology/canvas/drafts", headers=_READER, json=payload
    )
    assert forbidden.status_code == 403, forbidden.text
    assert await dbSession.scalar(select(func.count()).select_from(KnowledgeDraftChange)) == 0

    created = await draftClient.post("/api/v1/ontology/canvas/drafts", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["draftKey"] == "ont07-parent-draft"
    assert created.json()["items"][0]["kind"] == "CLASS"
    assert created.json()["items"][0]["payload"]["parentClassName"] == "PARENT"

    reopened = await draftClient.get("/api/v1/knowledge-drafts/ont07-parent-draft")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["items"][0]["targetId"] == child.id
    await dbSession.refresh(child)
    assert child.parent_class_id is None, "保存草稿不得修改生效父类"
    assert parent.id != child.id


async def test_canvas_two_business_paths_can_be_built_saved_and_reopened(
    draftClient: AsyncClient, dbSession: AsyncSession
) -> None:
    """C03：两条业务路径（供应商→订单→明细→收货 / 供应商→合同→条款）
    **可建立、可保存、可重新打开**，且**发布前不影响运行**。
    """
    # 路径一：供应商 → 订单 → 明细 → 收货
    # 路径二：供应商 → 合同 → 条款
    supplier = await _class(dbSession, "SUPPLIER")
    order = await _class(dbSession, "ORDER")
    detail = await _class(dbSession, "ORDER_DETAIL")
    receipt = await _class(dbSession, "RECEIPT")
    contract = await _class(dbSession, "CONTRACT")
    clause = await _class(dbSession, "CLAUSE")

    #: （被改父类关系的子类, 新的父类）
    edges = [
        ("ORDER", "SUPPLIER"),
        ("ORDER_DETAIL", "ORDER"),
        ("RECEIPT", "ORDER"),
        ("CLAUSE", "CONTRACT"),
    ]

    # 写前校验（零写入）：两条路径的层级**必须合法**（无环、无缺引用）。
    validated = await draftClient.post(
        "/api/v1/ontology/canvas/validate",
        json={
            "edits": [
                _edit(sourceCode=child, targetCode=parent)
                for child, parent in edges
            ]
        },
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["ok"] is True, validated.text

    # 落草稿（带基线摘要 ⇒ 若目标行已被改过会被「过期修订」拦下）。
    digests: dict[str, str] = {}
    for child, _parent in edges:
        response = await draftClient.get(f"/api/v1/ontology/canvas/classes/{child}")
        assert response.status_code == 200, response.text
        digests[child] = response.json()["baseDigest"]

    created = await draftClient.post(
        "/api/v1/ontology/canvas/drafts",
        json={
            "draftKey": "ont07-two-business-paths",
            "edits": [
                _edit(sourceCode=child, targetCode=parent, baseDigest=digests[child])
                for child, parent in edges
            ],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["draftKey"] == "ont07-two-business-paths"
    assert len(body["items"]) == len(edges), body["items"]

    # 重新打开 ⇒ **结构一致**（每条边的目标与新父类都在）。
    reopened = await draftClient.get("/api/v1/knowledge-drafts/ont07-two-business-paths")
    assert reopened.status_code == 200, reopened.text
    reopenedItems = reopened.json()["items"]
    assert len(reopenedItems) == len(edges)
    reopenedByTarget = {
        item["targetId"]: item["payload"]["parentClassName"] for item in reopenedItems
    }
    expectedById = {
        child.id: parent
        for child, parent in (
            (order, "SUPPLIER"),
            (detail, "ORDER"),
            (receipt, "ORDER"),
            (clause, "CONTRACT"),
        )
    }
    assert reopenedByTarget == expectedById, reopenedByTarget

    # 发布前**不影响运行** ⇒ 生效父类一个都没变。
    for row in (order, detail, receipt, clause):
        await dbSession.refresh(row)
        assert row.parent_class_id is None, row.class_name
    await dbSession.refresh(supplier)
    await dbSession.refresh(contract)
    assert supplier.parent_class_id is None
    assert contract.parent_class_id is None
