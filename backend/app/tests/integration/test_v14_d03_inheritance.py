"""D03 · V1.4 —— 继承链四场景（真实 PG + 真实 Neo4j + 完整 API 链路）。

覆盖 D03.03：**正常新建 / 父类更新 / 并发改父 / 图服务不可用**，
每条都**核对提交后 PG 与图关系**。

⚠️ 任务书边界（不可越）
------------------------
「新建要求父类存在，**更新已有图检测**，**不将正常新增误判为环**」⇒

- **新建**不做环检测（新建的类是叶子 ⇒ 设父类**不可能**成环）—— 用例
  ``test_new_class_with_alive_parent_is_not_treated_as_cycle`` 明确钉住这一点
  （新建成功 ⇒ 200/201，不是 422）；
- **更新**（改父类）才跑图上的环检测 ⇒ 成环 ⇒ 422 且**无部分写入**。

⚠️ 假绿防线
------------
1. PG 侧断言 **parent_class_id 的真实值**（不是「请求成功」）；
2. 图侧断言 **SUBCLASS_OF 边的目标 unified_id**（不是「有边」）；
3. 失败路径断言 **PG 行未被改动**（before/after 快照对比）；
4. 并发场景断言 **PG 终值 ∈ 两个提交值之一**且**无字段被误改**。
"""

from __future__ import annotations

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.infrastructure import neo4j_client as neo4j
from app.services.id_mapping_service import IdMappingService
from app.tests._neo4j_support import assertAppNeo4jIsIsolated

_neo4jAvailable = neo4j.isNeo4jAvailable()

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _neo4jAvailable, reason="Neo4j 不可达，跳过继承链图集成测试"),
]

ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}


def _wipeOntologyNodes() -> None:
    """清空本体图节点（Class/Property/Metric）；清理前强制复查隔离。"""
    assertAppNeo4jIsIsolated()
    with neo4j.getDriver().session() as session:
        for label in ("Class", "Property", "Metric"):
            session.run(f"MATCH (n:{label}) DETACH DELETE n")


@pytest.fixture(autouse=True)
async def cleanOntologyGraph() -> None:
    _wipeOntologyNodes()
    yield
    _wipeOntologyNodes()


@pytest.fixture(autouse=True)
def _skipVectorSync(monkeypatch: pytest.MonkeyPatch) -> None:
    """关掉类向量的**后台同步**与 Milvus 删除（本组用例与向量无关）。

    ⚠️ 不关的后果：每次建类/改类都会 spawn 一个后台任务做 embedding 网络调用 +
    Milvus flush（单次 10-25s，flush 配额 0.1 qps）⇒ 用例慢到不可用，且事件循环
    关闭时被 pending 任务拖住（实测整套跑 > 15 分钟不结束）。
    ⇒ 向量同步是**独立**关注点，由既有的向量用例覆盖。
    """
    from app.infrastructure import milvus_client as milvus_module
    from app.services import ontology_service as ontology_module

    async def _noop(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(
        ontology_module.OntologyService, "_syncClassEmbeddingBestEffort", _noop
    )
    monkeypatch.setattr(milvus_module, "deleteByOntologyIdDual", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "deleteByOntologyId", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "insertEmbeddingsDual", lambda *a, **kw: None)


async def _cleanPg(dbSession: AsyncSession) -> None:
    await dbSession.execute(delete(BusinessObject).where(BusinessObject.code.is_not(None)))
    await dbSession.execute(delete(OntologyClass).where(OntologyClass.id.is_not(None)))
    await dbSession.commit()


async def _uid(dbSession: AsyncSession, pgId: int) -> str:
    """PG id → unified_id（图侧标识）。"""
    row = await IdMappingService().resolveByExternal(dbSession, "CLASS", str(pgId))
    assert row is not None, f"CLASS:{pgId} 未注册 unified_id"
    return row.unified_id


async def _createClass(
    client: AsyncClient,
    *,
    name: str,
    parentClassId: int | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict]:
    resp = await client.post(
        "/api/v1/ontology/classes",
        headers=headers or ADMIN_HEADERS,
        json={"className": name, "parentClassId": parentClassId},
    )
    return resp.status_code, resp.json()


def _parentEdges(unifiedId: str) -> list[str]:
    """该类节点的 SUBCLASS_OF 出边目标 unified_id 列表。"""
    with neo4j.getDriver().session() as session:
        rows = session.run(
            "MATCH (c:Class {unified_id: $uid})-[:SUBCLASS_OF]->(p:Class) "
            "RETURN p.unified_id AS uid",
            uid=unifiedId,
        )
        return [r["uid"] for r in rows]


async def _pgRow(dbSession: AsyncSession, classId: int) -> OntologyClass | None:
    return await dbSession.get(OntologyClass, classId)


# ---------------------------------------------------------------------------
# 场景一：正常新建
# ---------------------------------------------------------------------------


async def test_new_class_with_alive_parent_is_not_treated_as_cycle(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """正常新建（父类有效）⇒ 成功，且**不**被误判为环。

    ⚠️ 这条同时钉住任务书边界：「不将正常新增误判为环」
    —— 新建不做环检测（新建的类是叶子 ⇒ 不可能成环）。
    """
    await _cleanPg(dbSession)
    status, parentBody = await _createClass(client, name="父类A")
    assert status == 201, parentBody
    parentId = parentBody["id"]

    status, body = await _createClass(client, name="子类B", parentClassId=parentId)
    assert status == 201, body
    childId = body["id"]

    # PG：父子关系落库
    child = await _pgRow(dbSession, childId)
    assert child is not None
    assert child.parent_class_id == parentId

    # 图：SUBCLASS_OF 边指向父类
    childUid = await _uid(dbSession, childId)
    parentUid = await _uid(dbSession, parentId)
    assert _parentEdges(childUid) == [parentUid]


async def test_new_class_with_missing_parent_is_rejected(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """父类不存在 ⇒ 422，且**无部分写入**（没有类行落库）。"""
    await _cleanPg(dbSession)
    before = len((await dbSession.execute(select(OntologyClass.id))).all())

    status, _ = await _createClass(client, name="孤儿类", parentClassId=999999)
    assert status == 422

    after = len((await dbSession.execute(select(OntologyClass.id))).all())
    assert after == before


async def test_new_class_with_expired_parent_is_rejected(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """父类**已失效（墓碑）**⇒ 422，且**无部分写入**。

    ⚠️ D03 · V1.4 修复点：此前只校验父类「存在」，墓碑父类（软删除）也能被选为
    父类 ⇒ 子类指着一个已失效的父类（继承链悬空）。
    """
    await _cleanPg(dbSession)
    status, parentBody = await _createClass(client, name="父类A")
    assert status == 201, parentBody
    parentId = parentBody["id"]

    # 软删除父类 ⇒ 墓碑（valid_to 非空）
    delResp = await client.delete(
        f"/api/v1/ontology/classes/{parentId}", headers=ADMIN_HEADERS
    )
    assert delResp.status_code == 204, delResp.text
    parentRow = await _pgRow(dbSession, parentId)
    assert parentRow is not None and parentRow.valid_to is not None

    before = len((await dbSession.execute(select(OntologyClass.id))).all())
    status, body = await _createClass(client, name="子类B", parentClassId=parentId)
    assert status == 422, body
    # 文案要能指出「父类已失效」（用户默认看不到墓碑 ⇒ 只说「不存在」是死结）
    assert "失效" in str(body), body

    after = len((await dbSession.execute(select(OntologyClass.id))).all())
    assert after == before


# ---------------------------------------------------------------------------
# 场景二：父类更新
# ---------------------------------------------------------------------------


async def test_update_parent_moves_pg_and_graph(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """父类更新 ⇒ PG 的 parent_class_id 与图上的 SUBCLASS_OF 边**同时**迁移。"""
    await _cleanPg(dbSession)
    _, p1 = await _createClass(client, name="父类A")
    _, p2 = await _createClass(client, name="父类B")
    _, child = await _createClass(client, name="子类C")
    parentId1, parentId2, childId = p1["id"], p2["id"], child["id"]

    resp = await client.put(
        f"/api/v1/ontology/classes/{childId}",
        headers=ADMIN_HEADERS,
        json={"className": "子类C", "parentClassId": parentId2},
    )
    assert resp.status_code == 200, resp.text

    # PG
    row = await _pgRow(dbSession, childId)
    assert row is not None and row.parent_class_id == parentId2
    # 图：旧边已删、新边已建（reconcile：先删后建 ⇒ 只有一条）
    childUid = await _uid(dbSession, childId)
    assert _parentEdges(childUid) == [await _uid(dbSession, parentId2)]


async def test_update_parent_to_descendant_is_rejected_without_partial_write(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """成环（父设为自己的后代）⇒ 422，且 PG / 图**都没有**部分写入。"""
    await _cleanPg(dbSession)
    _, parent = await _createClass(client, name="父类A")
    _, child = await _createClass(
        client, name="子类B", parentClassId=parent["id"]
    )
    parentId, childId = parent["id"], child["id"]

    before = await _pgRow(dbSession, parentId)
    assert before is not None and before.parent_class_id is None
    parentUid = await _uid(dbSession, parentId)

    # 把父类的父设成它的子类 ⇒ 成环
    resp = await client.put(
        f"/api/v1/ontology/classes/{parentId}",
        headers=ADMIN_HEADERS,
        json={"className": "父类A", "parentClassId": childId},
    )
    assert resp.status_code == 422, resp.text

    # PG 未改
    after = await _pgRow(dbSession, parentId)
    assert after is not None and after.parent_class_id is None
    # 图未改（父类仍无出边）
    assert _parentEdges(parentUid) == []


async def test_update_parent_to_expired_parent_is_rejected(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """改父 ⇒ 目标父类已失效（墓碑）⇒ 422，PG 未改。"""
    await _cleanPg(dbSession)
    _, dead = await _createClass(client, name="父类A")
    _, child = await _createClass(client, name="子类B")
    deadId, childId = dead["id"], child["id"]
    delResp = await client.delete(
        f"/api/v1/ontology/classes/{deadId}", headers=ADMIN_HEADERS
    )
    assert delResp.status_code == 204, delResp.text

    resp = await client.put(
        f"/api/v1/ontology/classes/{childId}",
        headers=ADMIN_HEADERS,
        json={"className": "子类B", "parentClassId": deadId},
    )
    assert resp.status_code == 422, resp.text
    row = await _pgRow(dbSession, childId)
    assert row is not None and row.parent_class_id is None


# ---------------------------------------------------------------------------
# 场景三：并发改父
# ---------------------------------------------------------------------------


async def test_concurrent_parent_change_is_serialized(
    dbSession: AsyncSession, client: AsyncClient
) -> None:
    """并发改父 ⇒ **不丢更新**：PG 终值是某个提交值，且行未被写坏。

    ⚠️ D03 · V1.4 修复点：``updateClass`` 现在先取 ``SELECT ... FOR UPDATE`` 行锁
    ⇒ 同一行的「读-判-写」不交错（否则两个并发请求都可能基于同一份旧图通过
    环检测，最后写者静默覆盖前者的 parent_class_id）。

    图侧断言：SUBCLASS_OF 边**恰好一条**且指向两个候选父类之一
    （「图落后于 PG」的窗口只存在于两次图同步之间的极短瞬间 ⇒ 不断言
    「图与 PG 逐字段相等」，那是**已知残留**（见归档））。
    """
    await _cleanPg(dbSession)
    _, p1 = await _createClass(client, name="父类A")
    _, p2 = await _createClass(client, name="父类B")
    _, child = await _createClass(client, name="子类C")
    parentId1, parentId2, childId = p1["id"], p2["id"], child["id"]

    async def _put(parentId: int):
        return await client.put(
            f"/api/v1/ontology/classes/{childId}",
            headers=ADMIN_HEADERS,
            json={"className": "子类C", "parentClassId": parentId},
        )

    respA, respB = await asyncio.gather(_put(parentId1), _put(parentId2))
    assert respA.status_code == 200, respA.text
    assert respB.status_code == 200, respB.text

    # PG：终值 ∈ 两个提交值之一；行没有被写坏（类名 / 版本不变）
    row = await _pgRow(dbSession, childId)
    assert row is not None
    assert row.parent_class_id in (parentId1, parentId2)
    assert row.class_name == "子类C"
    assert row.version == 1

    # 图：恰好一条出边，指向两个候选父类之一
    childUid = await _uid(dbSession, childId)
    edges = _parentEdges(childUid)
    assert len(edges) == 1, edges
    assert edges[0] in (
        await _uid(dbSession, parentId1),
        await _uid(dbSession, parentId2),
    )


# ---------------------------------------------------------------------------
# 场景四：图服务不可用
# ---------------------------------------------------------------------------


async def test_graph_unavailable_fails_closed_on_parent_change(
    dbSession: AsyncSession, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """图服务不可用 + 改父 ⇒ **fail-closed**（422），PG 未改（无部分写入）。"""
    await _cleanPg(dbSession)
    _, p1 = await _createClass(client, name="父类A")
    _, child = await _createClass(client, name="子类B")
    parentId, childId = p1["id"], child["id"]

    def _boom(*_a, **_kw):
        raise RuntimeError("Neo4j 不可达（模拟图服务不可用）")

    monkeypatch.setattr(neo4j, "detectInheritanceCycle", _boom)

    resp = await client.put(
        f"/api/v1/ontology/classes/{childId}",
        headers=ADMIN_HEADERS,
        json={"className": "子类B", "parentClassId": parentId},
    )
    assert resp.status_code == 422, resp.text
    assert "继承环检测不可用" in str(resp.json())

    # PG 未改（**无部分写入**）
    row = await _pgRow(dbSession, childId)
    assert row is not None and row.parent_class_id is None


async def test_graph_unavailable_still_persists_class_but_leaves_graph_gap(
    dbSession: AsyncSession, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """图服务不可用 + 新建 ⇒ PG 落库（图同步是 best-effort），图上**没有**节点。

    ⚠️ 这是**既有语义**（建类路径的图写入是 best-effort：图挂了不能挡住
    本体落库）⇒ 本用例把它**钉成显式事实**，而不是把它当缺陷悄悄放过。
    修复路径：admin 的「补图信息」（``syncMissingGraph``）。
    """
    await _cleanPg(dbSession)
    monkeypatch.setattr(
        neo4j, "upsertClassNode", lambda *_a, **_kw: (_ for _ in ()).throw(
            RuntimeError("Neo4j 不可达（模拟图服务不可用）")
        )
    )

    status, body = await _createClass(client, name="图挂时的类")
    assert status == 201, body
    classId = body["id"]

    # PG 有行
    row = await _pgRow(dbSession, classId)
    assert row is not None and row.class_name == "图挂时的类"

    # 图上没有节点（缺口 ⇒ 需「补图信息」修复）
    with neo4j.getDriver().session() as session:
        count = session.run(
            "MATCH (c:Class {name: $name}) RETURN count(c) AS n", name="图挂时的类"
        ).single()["n"]
    assert count == 0
