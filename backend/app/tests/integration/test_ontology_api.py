"""本体 API 集成测试（真实 PostgreSQL + mock Neo4j/Milvus）。

覆盖：Class / Property / Metric CRUD、embedding 同步请求参数验证。

Neo4j 和 Milvus 通过 monkeypatch mock，测试不依赖外部服务；
数据层走真实 PostgreSQL，client/dbSession fixtures 由本目录 conftest.py 统一提供
（强制规则：Harness/rules/测试规范.md）。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import OntologyClass

# === mock Neo4j & Milvus（必须在 app 导入前 patch） ===

_neo4j_called: list[str] = []


class _MockNeo4jDriver:
    class _Session:
        def __init__(self, _) -> None:
            pass

        def __enter__(self) -> "_MockNeo4jDriver._Session":
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def run(self, cql: str, **params: object) -> list[object]:
            _neo4j_called.append(cql[:400])
            # 返回一个符合 neo4j.IRecord 签名的 mock
            class _Record:
                def __init__(self, data: dict) -> None:
                    self._data = data

                def __getitem__(self, key: str) -> object:
                    return self._data[key]

            class _Nodes:
                def __init__(self, props: dict) -> None:
                    self._props = props

                def __iter__(self):
                    return iter([])

            if "RETURN count(n)" in cql:
                return [_Record({"deleted": 1})]
            if "hasCycle" in cql:
                # 继承环检测：默认无环（具体成环场景由测试 monkeypatch 模拟）
                return [_Record({"hasCycle": False})]
            if "CREATE (c:Class" in cql:
                return [_Record({"c": _Nodes({"id": params.get("id"), "name": params.get("name")})})]
            if "CREATE (p:Property" in cql:
                return [_Record({"p": _Nodes({"id": params.get("id"), "name": params.get("name")})})]
            if "CREATE (m:Metric" in cql:
                return [_Record({"m": _Nodes({"id": params.get("id"), "name": params.get("name")})})]
            return [_Record({"c": _Nodes({}), "properties": []})]

    def session(self) -> _Session:
        return _MockNeo4jDriver._Session(None)

    def close(self) -> None:
        pass


@pytest.fixture(scope="module", autouse=True)
def ensureMilvusTestDatabase() -> None:
    """确保 Milvus **隔离库**存在：``qa_ci`` 是惰性创建的，不能靠同分片文件先跑。

    分片归属会随新增 integration 文件而变（排序后下标 mod 4）。Q4-A03 新增
    ``test_l4_failure_path_metering.py`` 后本文件从 **shard 3 挪到 shard 0**
    （下标 319 → 320）⇒ 该分片里没有文件建过 ``qa_ci`` ⇒
    ``syncMissingClassEmbeddings`` 走 ``_ensureCoreEmbeddingCollections →
    milvus.ensureClassCollection`` 直连 Milvus，撞
    ``database not found[qa_ci]``（与 PR #116 / PR #119 同型的假回归）。

    修法与 ``test_rag_clearance.py:20-32`` 一致；理由与实现见
    ``app/tests/milvus_isolation.py`` 的 ``ensureIsolatedDatabaseForTest``。
    """
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    ensureIsolatedDatabaseForTest()


@pytest.fixture(autouse=True)
def mockNeo4jAndMilvus(monkeypatch: pytest.MonkeyPatch) -> None:
    """全局 mock：替换 Neo4j driver 和 Milvus 客户端，使测试不依赖外部服务。"""
    import app.infrastructure.neo4j_client as neo4j_module
    import app.infrastructure.milvus_client as milvus_module
    import app.services.ontology_service as ontology_module

    # Mock Neo4j driver
    monkeypatch.setattr(neo4j_module, "_DRIVER", _MockNeo4jDriver())
    monkeypatch.setattr(neo4j_module, "getDriver", lambda: _MockNeo4jDriver())

    # Mock Milvus
    # 71 红 A1 流 RC-γ 修（fix/ontology-milvus-dim-mismatch）：M0-P0.4 3-collection
    # refactor 之后 ontology_service 统一走 ``*Dual`` / ``*Routed`` 入口
    # （insertEmbeddingsDual / deleteByOntologyIdDual /
    #  listEmbeddingsAcross3Collections / searchEmbeddingsByTypeRouted）；
    # 旧 ``insertEmbeddings`` / ``searchByEmbedding`` / ``listAllEmbeddings``
    # 仍存在但只是薄包装，prod 不再调用 ⇒ 原 fixture 只 mock 老名 ⇒ 同步/搜索
    # 测试假绿。修法：补齐 4 个新名。**老名也保留**——historical unit tests 仍依赖。
    monkeypatch.setattr(milvus_module, "insertEmbeddings", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "deleteByOntologyId", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "searchByEmbedding", lambda *a, **kw: [])
    monkeypatch.setattr(milvus_module, "ensureCollection", lambda: None)
    monkeypatch.setattr(milvus_module, "insertEmbeddingsDual", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "deleteByOntologyIdDual", lambda *a, **kw: None)
    monkeypatch.setattr(milvus_module, "searchEmbeddingsByTypeRouted", lambda *a, **kw: [])
    monkeypatch.setattr(
        milvus_module, "listEmbeddingsAcross3Collections", lambda *a, **kw: []
    )

    # Mock ontology_service milvus reference（同样补齐 4 个新名）
    monkeypatch.setattr(ontology_module.milvus, "insertEmbeddings", lambda *a, **kw: None)
    monkeypatch.setattr(ontology_module.milvus, "deleteByOntologyId", lambda *a, **kw: None)
    monkeypatch.setattr(ontology_module.milvus, "searchByEmbedding", lambda *a, **kw: [])
    monkeypatch.setattr(ontology_module.milvus, "insertEmbeddingsDual", lambda *a, **kw: None)
    monkeypatch.setattr(ontology_module.milvus, "deleteByOntologyIdDual", lambda *a, **kw: None)
    monkeypatch.setattr(
        ontology_module.milvus, "searchEmbeddingsByTypeRouted", lambda *a, **kw: []
    )
    monkeypatch.setattr(
        ontology_module.milvus, "listEmbeddingsAcross3Collections", lambda *a, **kw: []
    )

    _neo4j_called.clear()


# =============================================================================
# Class tests
# =============================================================================

pytestmark = pytest.mark.asyncio


async def _waitFor(check, timeout: float = 10.0) -> bool:
    """轮询等待后台向量同步任务落地（自动同步为 fire-and-forget 后台任务）。"""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if check():
            return True
        await asyncio.sleep(0.05)
    return check()


async def _drainVectorSyncTasks(timeout: float = 30.0) -> None:
    """等待本体向量**后台同步任务全部结束**（消除"写入与断言窗口交错"的竞态）。

    为什么需要显式等待（2026-11-16 修复后暴露）：
    类新增/更新触发的向量同步是 fire-and-forget 后台任务（embedding 网络调用 +
    Milvus flush 各 10-25s ⇒ 不能挡在请求里）。**旧实现**的任务体在第一次真正
    挂起之前就跑完了向量写入（读的是请求内存里的 ORM 实体、Milvus 写入是同步
    调用），于是"响应返回时写入已完成"这一**偶然**成立，测试直接断言瞬时条数。
    2026-11-16 修复（后台任务不再借用请求会话）后，任务体必须**自开会话回读
    实体**（这正是修复的核心：不能跨请求持有 ORM 实体）⇒ 任务体必然挂起 ⇒
    写入与响应返回**不再有先后保证**。

    ⇒ 正确做法是测试显式等待任务结束（而不是假设写入已完成）。等待语义：
    每条 mutation 触发**恰好一次**后台同步 ⇒ 排空后写入条数是确定的；
    且同一实体的写入按实体锁串行 ⇒ **最后一次写入携带最新状态**（旧实现下
    这个性质并未被测试覆盖，现在被覆盖了）。

    ⚠️ 只排空**本体向量**后台任务；不碰 Milvus/Neo4j（测试里已 monkeypatch）。
    """
    import app.services.ontology_service as ontology_module

    deadline = asyncio.get_event_loop().time() + timeout
    while True:
        pending = [t for t in ontology_module._PENDING_SYNC_TASKS if not t.done()]
        if not pending:
            return
        if asyncio.get_event_loop().time() >= deadline:
            raise AssertionError(f"本体向量后台同步任务未在 {timeout}s 内结束")
        await asyncio.wait(pending, timeout=1.0)


async def testListClassesReturnsSeedBaseline(client: AsyncClient) -> None:
    """列表以 conftest 的 header 类基线为准，而不是空表。

    B-2：conftest 每测试种入 5 个 header 本体类（Supplier / ItemMaster /
    PurchaseOrder / Receipt / IncomingInspection），它们是 business_object 的
    FK 目标，不可删。故断言「基线类都在、本用例未建的自有类不在」，而不是 `== []`。
    """
    response = await client.get("/api/v1/ontology/classes")
    assert response.status_code == 200
    names = {row["className"] for row in response.json()}
    assert {
        "Supplier",
        "ItemMaster",
        "PurchaseOrder",
        "Receipt",
        "IncomingInspection",
    } <= names
    # 本用例没有创建任何类 ⇒ 测试专用类不应出现
    assert "Customer" not in names


async def testCreateClass(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/ontology/classes",
        json={
            "className": "Customer",
            "classAlias": "客户",
            "description": "客户信息表",
            "sourceTable": "t_customer",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["className"] == "Customer"
    assert data["classAlias"] == "客户"
    assert data["id"] > 0


async def testCreateClassDuplicate(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Product", "sourceTable": "t_product"},
    )
    response = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Product", "sourceTable": "t_product2"},
    )
    assert response.status_code == 422
    assert "已存在" in response.json().get("error", "")


async def testCreateClassDuplicateAfterSoftDeleteNamesTheTombstone(
    client: AsyncClient,
) -> None:
    """软删除后再建同名类 → 422，且错误信息点名**是哪个已删除的类**占着名。

    fix-import-tombstone-name-guard：删除是软删除（valid_to 非空），行还在、
    仍占着 class_name（唯一约束 uq_ontology_class_name_version），而「本体管理」
    页默认过滤 valid_to ⇒ 用户看到「类名已存在」却在列表里查不到 ⇒ 死结。
    故错误信息必须自带墓碑 id + 处置指引，而不是干巴巴一句「已存在」。
    """
    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "TombstoneOccupied", "sourceTable": "t_tombstone_occupied"},
    )
    assert created.status_code == 201
    classId = created.json()["id"]

    deleted = await client.delete(f"/api/v1/ontology/classes/{classId}")
    assert deleted.status_code == 204

    response = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "TombstoneOccupied", "sourceTable": "t_tombstone_occupied_v2"},
    )
    assert response.status_code == 422
    error = response.json().get("error", "")
    # 指名道姓：既要说清是「已删除的类」占着名，也要给出墓碑 id 供定位
    assert "已删除" in error
    # 断言 id=… 而不是裸数字：裸 id 可能被文案里的日期数字巧合命中（假绿）
    assert f"id={classId}" in error


async def testUpdateClassUnchangedNameIgnoresSameNameTombstone(
    client: AsyncClient,
    dbSession: AsyncSession,
) -> None:
    """原样回传 className **不应**被「同名墓碑」拦下。

    fix-import-tombstone-name-guard（评审 MEDIUM-2）：本体编辑表单**每次都提交
    className**（原样回传）⇒ 若改名判重不区分「真改名」与「原样回传」，则
    「活类 X + 同名墓碑 X」这种形态下，用户**只想改个描述**也会被 422 拦下，
    并被告知「去恢复那个类并改名」—— 用户根本没在改名，且改不动的**活类**
    比看不见的墓碑更难办。原样回传不产生新的占名冲突 ⇒ 必须放行。

    真正的改名（className 变了）仍然要拦 —— 那条由
    `testUpdateClassRenameToTombstoneOccupiedName` 覆盖。
    """
    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "TwinName", "sourceTable": "t_twin_live"},
    )
    assert created.status_code == 201, created.text
    classId = created.json()["id"]

    # 造出「活类 X + 同名墓碑 X」：墓碑走 DB 直插（API 建不出第二行同名类 ——
    # createClass 会先被占名校验拒掉；唯一约束是 (class_name, version)）。
    now = datetime.now(timezone.utc)
    dbSession.add(
        OntologyClass(
            class_name="TwinName",
            source_table="t_twin_tombstone",
            version=2,
            valid_from=now,
            valid_to=now,
        )
    )
    await dbSession.commit()

    # 原样回传 className + 改描述 ⇒ 不该被「同名墓碑」拦
    response = await client.put(
        f"/api/v1/ontology/classes/{classId}",
        json={"className": "TwinName", "description": "只改描述"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["description"] == "只改描述"


async def testUpdateClassRenameToTombstoneOccupiedName(
    client: AsyncClient,
    dbSession: AsyncSession,
) -> None:
    """**真改名**撞上同名墓碑 ⇒ 仍须 422 并指名占用者（不放宽改名口径）。"""
    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "RenameSource", "sourceTable": "t_rename_src"},
    )
    assert created.status_code == 201, created.text
    classId = created.json()["id"]

    now = datetime.now(timezone.utc)
    dbSession.add(
        OntologyClass(
            class_name="TakenByTombstone",
            source_table="t_taken_tombstone",
            version=2,
            valid_from=now,
            valid_to=now,
        )
    )
    await dbSession.commit()

    response = await client.put(
        f"/api/v1/ontology/classes/{classId}",
        json={"className": "TakenByTombstone"},
    )
    assert response.status_code == 422, response.text
    error = response.json().get("error", "")
    assert "已删除" in error
    assert "id=" in error


async def testGetClass(client: AsyncClient) -> None:
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Order", "sourceTable": "t_order"},
    )
    classId = create.json()["id"]
    response = await client.get(f"/api/v1/ontology/classes/{classId}")
    assert response.status_code == 200
    assert response.json()["className"] == "Order"


async def testGetClassNotFound(client: AsyncClient) -> None:
    response = await client.get("/api/v1/ontology/classes/99999")
    assert response.status_code == 404


async def testUpdateClass(client: AsyncClient) -> None:
    # 不能用 "Supplier"：conftest 已 seed 同名 header 类 ⇒ 创建会 422（非本用例目的）
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SupplierProfile", "sourceTable": "t_supplier_profile"},
    )
    assert create.status_code == 201, create.text
    supplierId = create.json()["id"]
    response = await client.put(
        f"/api/v1/ontology/classes/{supplierId}",
        json={"classAlias": "供应商", "description": "供应商主数据"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["classAlias"] == "供应商"
    assert data["description"] == "供应商主数据"
    assert data["className"] == "SupplierProfile"  # 未修改字段保持不变


async def testDeleteClass(client: AsyncClient) -> None:
    """Phase 6：删除为软删除（valid_to=now()），按 id 仍可查得历史版本。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Warehouse", "sourceTable": "t_warehouse"},
    )
    warehouseId = create.json()["id"]
    response = await client.delete(f"/api/v1/ontology/classes/{warehouseId}", headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    assert response.status_code == 204
    # 软删除：按 id 仍可查得（valid_to 非空）
    getDeleted = await client.get(f"/api/v1/ontology/classes/{warehouseId}")
    assert getDeleted.status_code == 200
    assert getDeleted.json()["validTo"] is not None
    # 但默认列表不再显示
    listed = await client.get("/api/v1/ontology/classes")
    assert all(r["id"] != warehouseId for r in listed.json())


# =============================================================================
# Class 继承（parent_class_id）测试
# =============================================================================


async def testCreateClassWithParent(client: AsyncClient) -> None:
    parent = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Animal", "sourceTable": "t_animal"},
    )
    parentId = parent.json()["id"]
    response = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Dog", "sourceTable": "t_dog", "parentClassId": parentId},
    )
    assert response.status_code == 201
    assert response.json()["parentClassId"] == parentId
    # 创建时同步建立 SUBCLASS_OF 继承边
    cqls = "\n".join(_neo4j_called)
    assert "MERGE (c)-[:SUBCLASS_OF]->(p)" in cqls


async def testCreateClassRejectsMissingParent(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Orphan", "sourceTable": "t_orphan", "parentClassId": 99999},
    )
    assert response.status_code == 422
    assert "父类" in response.json().get("error", "")


async def testUpdateClassSetsParent(client: AsyncClient) -> None:
    parent = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Vehicle", "sourceTable": "t_vehicle"},
    )
    parentId = parent.json()["id"]
    child = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Car", "sourceTable": "t_car"},
    )
    childId = child.json()["id"]
    _neo4j_called.clear()
    response = await client.put(
        f"/api/v1/ontology/classes/{childId}",
        json={"parentClassId": parentId},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    assert response.json()["parentClassId"] == parentId
    cqls = "\n".join(_neo4j_called)
    # 更新继承边：先删旧边再 MERGE 新边（unified_id 格式）
    assert "MATCH (c:Class {unified_id: $uid})-[r:SUBCLASS_OF]->() DELETE r" in cqls
    assert "MERGE (c)-[:SUBCLASS_OF]->(p)" in cqls


async def testUpdateClassClearsParent(client: AsyncClient) -> None:
    parent = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Shape", "sourceTable": "t_shape"},
    )
    parentId = parent.json()["id"]
    child = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Circle", "sourceTable": "t_circle", "parentClassId": parentId},
    )
    childId = child.json()["id"]
    _neo4j_called.clear()
    response = await client.put(
        f"/api/v1/ontology/classes/{childId}",
        json={"parentClassId": None},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    assert response.json()["parentClassId"] is None
    cqls = "\n".join(_neo4j_called)
    # 清空继承：仅删除旧边，不 MERGE 新边
    assert "DELETE r" in cqls
    assert "MERGE (c)-[:SUBCLASS_OF]->(p)" not in cqls


async def testUpdateClassRejectsSelfInheritance(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Loop", "sourceTable": "t_loop"},
    )
    classId = cls.json()["id"]
    response = await client.put(
        f"/api/v1/ontology/classes/{classId}",
        json={"parentClassId": classId},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 422
    assert "自身" in response.json().get("error", "")


async def testUpdateClassRejectsInheritanceCycle(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.infrastructure.neo4j_client as neo4j_module

    parent = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Grand", "sourceTable": "t_grand"},
    )
    parentId = parent.json()["id"]
    child = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Parent", "sourceTable": "t_parent", "parentClassId": parentId},
    )
    childId = child.json()["id"]
    # 模拟环：将 parent 设为 child 时 detectInheritanceCycle 返回 True
    monkeypatch.setattr(neo4j_module, "detectInheritanceCycle", lambda *_a, **_kw: True)
    response = await client.put(
        f"/api/v1/ontology/classes/{parentId}",
        json={"parentClassId": childId},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 422
    assert "环" in response.json().get("error", "")


# =============================================================================
# Class 版本管理（Phase 6）
# =============================================================================


async def testCreateClassStartsAtVersionOne(client: AsyncClient) -> None:
    """新建类 version=1，validFrom 有值，validTo 为 None。"""
    response = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "VersionedClass", "sourceTable": "t_v1"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["version"] == 1
    assert data["validFrom"] is not None
    assert data["validTo"] is None


async def testUpdateClassInPlace(client: AsyncClient) -> None:
    """更新类原地修改：id 不变、version 不递增、validTo 保持 None（版本管理已移除）。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "VersionedUpdate", "description": "v1", "sourceTable": "t_vu"},
    )
    firstId = create.json()["id"]
    assert create.json()["version"] == 1

    response = await client.put(
        f"/api/v1/ontology/classes/{firstId}",
        json={"description": "v2"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["description"] == "v2"
    assert updated["version"] == 1  # 不再版本递增
    assert updated["id"] == firstId  # 主键稳定，非新行
    assert updated["validTo"] is None  # 未软删除

    # 按原 id 仍可查得更新后的类（无历史新行产生）
    getOld = await client.get(f"/api/v1/ontology/classes/{firstId}")
    assert getOld.status_code == 200
    assert getOld.json()["description"] == "v2"
    assert getOld.json()["validTo"] is None


async def testListClassesDefaultExcludesExpired(client: AsyncClient) -> None:
    """listClasses 返回未删除的类（原地更新后仍为同一行）。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Expiring", "description": "v1", "sourceTable": "t_exp"},
    )
    firstId = create.json()["id"]
    await client.put(f"/api/v1/ontology/classes/{firstId}", json={"description": "v2"}, headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})

    # 默认：仍 1 行（无新版本行），description 已更新
    response = await client.get("/api/v1/ontology/classes")
    assert response.status_code == 200
    rows = [r for r in response.json() if r["className"] == "Expiring"]
    assert len(rows) == 1
    assert rows[0]["id"] == firstId  # 不产生新行
    assert rows[0]["version"] == 1
    assert rows[0]["description"] == "v2"


async def testListClassesIncludeExpiredReturnsSameRow(client: AsyncClient) -> None:
    """?includeExpired=true 与默认一致：版本管理移除后每类仅一行。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "HistoryA", "description": "v1", "sourceTable": "t_ha"},
    )
    firstId = create.json()["id"]
    await client.put(f"/api/v1/ontology/classes/{firstId}", json={"description": "v2"}, headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    await client.put(f"/api/v1/ontology/classes/{firstId}", json={"description": "v3"}, headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})

    listing = await client.get("/api/v1/ontology/classes?includeExpired=true")
    rows = [r for r in listing.json() if r["className"] == "HistoryA"]
    assert len(rows) == 1  # 不再累积历史版本
    assert rows[0]["id"] == firstId
    assert rows[0]["description"] == "v3"


async def testListClassVersionsEndpoint(client: AsyncClient) -> None:
    """GET /classes/{name}/versions 返回该类所有行（原地更新后仅 1 行）。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "MultiVer", "description": "v1", "sourceTable": "t_mv"},
    )
    firstId = create.json()["id"]
    await client.put(f"/api/v1/ontology/classes/{firstId}", json={"description": "v2"}, headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})

    response = await client.get("/api/v1/ontology/classes/MultiVer/versions")
    assert response.status_code == 200
    versions = response.json()
    assert len(versions) == 1
    assert versions[0]["id"] == firstId
    assert versions[0]["description"] == "v2"


async def testDeleteClassIsSoftDelete(client: AsyncClient) -> None:
    """删除仅软删除当前版本：validTo=now()，不级联删历史版本。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SoftDel", "description": "v1", "sourceTable": "t_sd"},
    )
    firstId = create.json()["id"]
    await client.put(f"/api/v1/ontology/classes/{firstId}", json={"description": "v2"}, headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    currentId = (
        await client.get("/api/v1/ontology/classes?includeExpired=true")
    ).json()
    currentRow = next(
        r for r in currentId if r["className"] == "SoftDel" and r["validTo"] is None
    )
    currentId = currentRow["id"]

    response = await client.delete(f"/api/v1/ontology/classes/{currentId}", headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    assert response.status_code == 204

    # 默认列表不显示
    listed = await client.get("/api/v1/ontology/classes")
    assert all(r["className"] != "SoftDel" for r in listed.json())
    # includeExpired=true 仍可见历史
    listedAll = await client.get("/api/v1/ontology/classes?includeExpired=true")
    assert any(r["className"] == "SoftDel" for r in listedAll.json())


async def testCreateClassWithDuplicateNameRejected(client: AsyncClient) -> None:
    """版本管理移除后：存在未删除的同名类时，新建同名类被拒绝（不再产生版本分支）。"""
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "DupName", "description": "v1", "sourceTable": "t_dn"},
    )
    assert create.status_code == 201
    # 同名单类未被删除 → 新建同名类冲突
    duplicate = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "DupName", "description": "v1", "sourceTable": "t_dn"},
    )
    assert duplicate.status_code == 422


# =============================================================================
# Property tests
# =============================================================================

async def testCreateProperty(client: AsyncClient) -> None:
    # 先建 Class
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Inventory", "sourceTable": "t_inventory"},
    )
    classId = cls.json()["id"]

    response = await client.post(
        "/api/v1/ontology/properties",
        json={
            "classId": classId,
            "propertyName": "stock_quantity",
            "propertyAlias": "库存数量",
            "dataType": "INT",
            "sourceColumn": "stock_qty",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["propertyName"] == "stock_quantity"
    assert data["dataType"] == "INT"
    assert data["classId"] == classId


async def testCreatePropertyClassNotFound(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/ontology/properties",
        json={
            "classId": 99999,
            "propertyName": "qty",
            "dataType": "INT",
        },
    )
    assert response.status_code == 404


async def testListPropertiesByClass(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Region", "sourceTable": "t_region"},
    )
    classId = cls.json()["id"]
    await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "region_name", "dataType": "STRING"},
    )
    await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "region_code", "dataType": "STRING"},
    )

    response = await client.get(f"/api/v1/ontology/classes/{classId}/properties")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    names = {d["propertyName"] for d in data}
    assert "region_name" in names
    assert "region_code" in names


async def testUpdateProperty(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Category", "sourceTable": "t_category"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "cat_name", "dataType": "STRING"},
    )
    propId = prop.json()["id"]

    response = await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"propertyAlias": "分类名称", "isPrimaryKey": True},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["propertyAlias"] == "分类名称"
    assert data["isPrimaryKey"] is True


async def testDeleteProperty(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Brand", "sourceTable": "t_brand"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "brand_name", "dataType": "STRING"},
    )
    propId = prop.json()["id"]

    response = await client.delete(f"/api/v1/ontology/properties/{propId}", headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    assert response.status_code == 204


# =============================================================================
# Metric tests
# =============================================================================

async def testCreateMetric(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SaleOrder", "sourceTable": "t_sale_order"},
    )
    classId = cls.json()["id"]

    response = await client.post(
        "/api/v1/ontology/metrics",
        json={
            "metricName": "sales_amount",
            "metricAlias": "销售总额",
            "formula": "SUM(order_amount)",
            "aggFunction": "SUM",
            "targetClassId": classId,
            "dimensionDefaults": {"region": "default_region", "product_category": "default_cat"},
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["metricName"] == "sales_amount"
    assert data["formula"] == "SUM(order_amount)"
    assert data["dimensionDefaults"] == {"region": "default_region", "product_category": "default_cat"}


async def testListMetrics(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Purchase", "sourceTable": "t_purchase"},
    )
    await client.post(
        "/api/v1/ontology/metrics",
        json={"metricName": "purchase_cnt", "formula": "COUNT(id)", "aggFunction": "COUNT"},
    )
    response = await client.get("/api/v1/ontology/metrics")
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["metricName"] == "purchase_cnt"


async def testUpdateMetric(client: AsyncClient) -> None:
    metric = await client.post(
        "/api/v1/ontology/metrics",
        json={"metricName": "order_cnt", "formula": "COUNT(id)", "aggFunction": "COUNT"},
    )
    metricId = metric.json()["id"]
    response = await client.put(
        f"/api/v1/ontology/metrics/{metricId}",
        json={"metricAlias": "订单总量", "aggFunction": "SUM"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["metricAlias"] == "订单总量"
    assert data["aggFunction"] == "SUM"


async def testDeleteMetric(client: AsyncClient) -> None:
    metric = await client.post(
        "/api/v1/ontology/metrics",
        json={"metricName": "stock_val", "formula": "SUM(qty*price)", "aggFunction": "SUM"},
    )
    metricId = metric.json()["id"]
    response = await client.delete(f"/api/v1/ontology/metrics/{metricId}", headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"})
    assert response.status_code == 204


# =============================================================================
# Embedding sync tests
# =============================================================================

async def testSyncEmbeddingValidation(client: AsyncClient) -> None:
    # 无效 type 值
    response = await client.post(
        "/api/v1/ontology/embeddings/sync",
        json={
            "ontologyId": 1,
            "type": "invalid",
            "name": "test",
            "embedding": [0.1] * 1024,
        },
    )
    assert response.status_code == 422

    # embedding 不是列表
    response = await client.post(
        "/api/v1/ontology/embeddings/sync",
        json={
            "ontologyId": 1,
            "type": "class",
            "name": "test",
            "embedding": "not-a-list",
        },
    )
    assert response.status_code == 422


async def testSyncEmbeddingSuccess(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/ontology/embeddings/sync",
        json={
            "ontologyId": 42,
            "type": "class",
            "name": "TestClass",
            "alias": "测试类",
            "description": "一个测试类",
            "embedding": [0.05] * 1024,
        },
    )
    # Milvus 被 mock，不抛异常则成功
    assert response.status_code == 204


# =============================================================================
# Neo4j 同步测试（#65：update 时同步节点属性与关系）
# =============================================================================


async def testUpdateClassSyncsNeo4j(client: AsyncClient) -> None:
    # 不能用 "Supplier"：conftest 已 seed 同名 header 类 ⇒ 创建会 422
    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SupplierGraphSync", "sourceTable": "t_supplier_graph_sync"},
    )
    assert create.status_code == 201, create.text
    supplierId = create.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/classes/{supplierId}",
        json={"classAlias": "供应商", "description": "供应商主数据"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # 更新触发 MERGE 节点属性同步（unified_id 格式）
    assert "MERGE (c:Class {unified_id: $unified_id})" in cqls
    assert "c.name = $name" in cqls
    assert "c.sourceTable = $sourceTable" in cqls


async def testUpdateClassToleratesNeo4jFailure(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.infrastructure.neo4j_client as neo4j_module

    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Warehouse", "sourceTable": "t_warehouse"},
    )
    warehouseId = create.json()["id"]
    monkeypatch.setattr(
        neo4j_module,
        "upsertClassNode",
        lambda **kw: (_ for _ in ()).throw(RuntimeError("neo4j down")),
    )
    # Neo4j 失败不阻断 PG 更新（best-effort）
    response = await client.put(
        f"/api/v1/ontology/classes/{warehouseId}",
        json={"classAlias": "仓库"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert response.status_code == 200
    assert response.json()["classAlias"] == "仓库"


async def testUpdatePropertySyncsNeo4j(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Category", "sourceTable": "t_category"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "cat_name", "dataType": "STRING"},
    )
    propId = prop.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"propertyAlias": "分类名称", "isPrimaryKey": True},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # unified_id 格式
    assert "MERGE (p:Property {unified_id: $unified_id})" in cqls
    assert "p.isPrimaryKey = $isPrimaryKey" in cqls


async def testUpdatePropertyRelinksReferences(client: AsyncClient) -> None:
    classA = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Order", "sourceTable": "t_order"},
    )
    classB = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "OrderDetail", "sourceTable": "t_order_detail"},
    )
    classAId = classA.json()["id"]
    classBId = classB.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={
            "classId": classAId,
            "propertyName": "order_no",
            "dataType": "STRING",
            "isForeignKey": True,
            "refClassId": classAId,
        },
    )
    propId = prop.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"refClassId": classBId},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # 引用类变化时：先删除旧 REFERENCES 关系，再建立新关系
    assert "DELETE r" in cqls
    assert "MERGE (p)-[:REFERENCES]->(c)" in cqls


async def testUpdatePropertyClearsReferencesWhenForeignKeyDisabled(
    client: AsyncClient,
) -> None:
    classA = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "OrderLine", "sourceTable": "t_order_line"},
    )
    classAId = classA.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={
            "classId": classAId,
            "propertyName": "order_no",
            "dataType": "STRING",
            "isForeignKey": True,
            "refClassId": classAId,
        },
    )
    propId = prop.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"isForeignKey": False},  # ref_class_id 未变但外键已取消
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # 只删除旧边，不因残留的 ref_class_id 重建 REFERENCES
    assert "DELETE r" in cqls
    assert "MERGE (p)-[:REFERENCES]->(c)" not in cqls


async def testUpdatePropertyEnsuresHasPropertyEdge(client: AsyncClient) -> None:
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Division", "sourceTable": "t_division"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "div_name", "dataType": "STRING"},
    )
    propId = prop.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"propertyAlias": "部门名称"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # 每次 update 都幂等 MERGE HAS_PROPERTY，自愈 create 中断导致的缺失边
    assert "MERGE (c)-[:HAS_PROPERTY]->(p)" in cqls


async def testUpdateMetricSyncsNeo4j(client: AsyncClient) -> None:
    metric = await client.post(
        "/api/v1/ontology/metrics",
        json={"metricName": "order_cnt", "formula": "COUNT(id)", "aggFunction": "COUNT"},
    )
    metricId = metric.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/metrics/{metricId}",
        json={"metricAlias": "订单总量", "aggFunction": "SUM"},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # unified_id 格式
    assert "MERGE (m:Metric {unified_id: $unified_id})" in cqls
    assert "m.aggFunction = $aggFunction" in cqls


async def testUpdateMetricRelinksDerivedFrom(client: AsyncClient) -> None:
    classA = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "Invoice", "sourceTable": "t_invoice"},
    )
    classB = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "InvoiceDetail", "sourceTable": "t_invoice_detail"},
    )
    classAId = classA.json()["id"]
    classBId = classB.json()["id"]
    metric = await client.post(
        "/api/v1/ontology/metrics",
        json={
            "metricName": "amount",
            "formula": "SUM(amount)",
            "aggFunction": "SUM",
            "targetClassId": classAId,
        },
    )
    metricId = metric.json()["id"]
    _neo4j_called.clear()
    await client.put(
        f"/api/v1/ontology/metrics/{metricId}",
        json={"targetClassId": classBId},
    headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    cqls = "\n".join(_neo4j_called)
    # 目标类变化时重建 DERIVED_FROM 关系
    assert "DELETE r" in cqls
    assert "MERGE (m)-[:DERIVED_FROM]->(c)" in cqls


# =============================================================================
# Semantic search tests
# =============================================================================


async def _stubEmbedding(monkeypatch: pytest.MonkeyPatch) -> None:
    """注入假 embedding 生成，避免测试调用真实 LLM。"""
    from app.api.v1 import ontology as ontology_api

    async def fakeGenerateEmbedding(text: str, **_kw)-> list[float]:
        return [0.1] * 1024

    monkeypatch.setattr(
        ontology_api._embeddingService, "generateEmbedding", fakeGenerateEmbedding
    )


async def testSearchRejectsEmptyQuery(client: AsyncClient) -> None:
    # q 为空 -> min_length=1 校验失败
    response = await client.get("/api/v1/ontology/search", params={"q": ""})
    assert response.status_code == 422


async def testSearchReturnsHits(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _stubEmbedding(monkeypatch)
    import app.services.ontology_service as ontology_module

    # 71 红 A1 流 RC-γ 修：prod 走 ``searchEmbeddingsByTypeRouted``
    # （ontology_service.py:1490）；原 fixture mock 老名 ⇒ prod 走真 milvus
    # 拿回真实行（已有 MissingSyncA/B 等），3 ≠ 2 失败。
    monkeypatch.setattr(
        ontology_module.milvus,
        "searchEmbeddingsByTypeRouted",
        lambda *a, **kw: [
            {
                "ontology_id": 1,
                "type": "class",
                "name": "客户",
                "alias": "Customer",
                "description": "客户信息",
                "distance": 0.5,
            },
            {
                "ontology_id": 7,
                "type": "metric",
                "name": "销售额",
                "alias": None,
                "description": None,
                "distance": 1.0,
            },
        ],
    )

    response = await client.get(
        "/api/v1/ontology/search", params={"q": "客户销售", "topK": 5}
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0] == {
        "id": 1,
        "type": "class",
        "name": "客户",
        "alias": "Customer",
        "description": "客户信息",
        "score": round(1.0 / (1.0 + 0.5), 4),  # 0.6667
    }
    assert data[1]["id"] == 7
    assert data[1]["alias"] is None
    assert data[1]["score"] == 0.5  # 1/(1+1.0)


async def testSearchTypeFilterForwarded(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _stubEmbedding(monkeypatch)
    import app.services.ontology_service as ontology_module

    captured: dict = {}

    def fakeSearch(embedding, topK=5, typeFilter=None):
        captured["topK"] = topK
        captured["typeFilter"] = typeFilter
        return []

    # 71 红 A1 流 RC-γ 修：prod 走 ``searchEmbeddingsByTypeRouted``
    # （ontology_service.py:1490），原 fixture mock 老名漏掉。
    monkeypatch.setattr(
        ontology_module.milvus, "searchEmbeddingsByTypeRouted", fakeSearch
    )

    response = await client.get(
        "/api/v1/ontology/search", params={"q": "客户", "type": "metric"}
    )
    assert response.status_code == 200
    assert response.json() == []
    assert captured["typeFilter"] == "metric"


async def testSearchMilvusFailureReturns400(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _stubEmbedding(monkeypatch)
    from pymilvus.exceptions import MilvusException

    import app.services.ontology_service as ontology_module

    def raisingSearch(*a, **kw):
        raise MilvusException("connection lost")

    # 71 红 A1 流 RC-γ 修：prod 走 ``searchEmbeddingsByTypeRouted``，
    # 原 fixture mock 老名漏掉，错误不被捕获 ⇒ 500 假绿失败。
    monkeypatch.setattr(
        ontology_module.milvus, "searchEmbeddingsByTypeRouted", raisingSearch
    )

    response = await client.get("/api/v1/ontology/search", params={"q": "客户"})
    # MilvusError -> DomainError -> 全局处理器转 400
    assert response.status_code == 400
    assert "向量检索失败" in response.json().get("error", "")


# =============================================================================
# Phase 4.5 ACL：owner 部门可改 ontology_class，跨部门 403，admin 通过
# =============================================================================


async def test_ontology_class_owner_dept_can_modify_cross_dept_blocked(
    client: AsyncClient,
) -> None:
    """Phase 4.5 ACL 在 ontology_class 上的完整链路（非 admin 路径）。

    创建时通过 X-User-Departments 头让 service 派生 object_owner=procurement；
    owner 部门 PUT → 200，跨部门 PUT → 403，admin DELETE → 204。
    """
    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "测试ACL类"},
        headers={"X-User-Departments": "procurement"},
    )
    assert created.status_code == 201, created.text
    clsId = created.json()["id"]
    # 服务端从 actor.departments[0] 派生 object_owner
    assert created.json()["objectOwner"] == "procurement"

    # owner 部门 PUT → 200
    okPut = await client.put(
        f"/api/v1/ontology/classes/{clsId}",
        json={"classAlias": "改后"},
        headers={"X-User-Departments": "procurement"},
    )
    assert okPut.status_code == 200, okPut.text

    # 跨部门 PUT → 403
    denied = await client.put(
        f"/api/v1/ontology/classes/{clsId}",
        json={"classAlias": "finance想改"},
        headers={
            "X-User-Id": "fin-user",
            "X-User-Roles": "user",
            "X-User-Departments": "finance",
        },
    )
    assert denied.status_code == 403

    # admin DELETE → 204（覆盖 owner=procurement 的限制）
    adminDel = await client.delete(
        f"/api/v1/ontology/classes/{clsId}",
        headers={"X-User-Roles": "admin"},
    )
    assert adminDel.status_code == 204


async def testPropertyReadExposesAllowedValues(client: AsyncClient) -> None:
    """GET /ontology/properties/{id} 必须返回 allowed_values 字段。

    回归：OntologyPropertyRead 当前不含 allowed_values → 前端管理页看不到
    LLM 采纳的值，用户反馈「我哪里去看」。
    """
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "OrderStatus", "sourceTable": "t_order_status"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "status", "dataType": "STRING"},
    )
    propId = prop.json()["id"]

    # 直接通过 PUT 设置 allowed_values（后续 testPropertyUpdateAcceptsAllowedValues 验证）
    await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"allowedValues": ["NEW", "CONFIRMED", "CLOSED"]},
        headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )

    get1 = await client.get(f"/api/v1/ontology/properties/{propId}")
    assert get1.status_code == 200
    body = get1.json()
    assert "allowedValues" in body, (
        f"OntologyPropertyRead 必须暴露 allowedValues，实际 keys: {list(body.keys())}"
    )
    assert body["allowedValues"] == ["NEW", "CONFIRMED", "CLOSED"]

    # listPropertiesByClass 同样要暴露
    listed = await client.get(f"/api/v1/ontology/classes/{classId}/properties")
    assert listed.status_code == 200
    listedBody = listed.json()
    assert any(p["id"] == propId and p.get("allowedValues") == ["NEW", "CONFIRMED", "CLOSED"] for p in listedBody), (
        f"listPropertiesByClass 返回也必须含 allowedValues，实际: {listedBody}"
    )


async def testPropertyUpdateAcceptsAllowedValues(client: AsyncClient) -> None:
    """PUT /ontology/properties/{id} 必须接受 allowedValues 字段。

    让本体属性管理页能手动修正 LLM 采纳的值（含单引号的值必须 422）。
    """
    cls = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "ShippingMode", "sourceTable": "t_shipping_mode"},
    )
    classId = cls.json()["id"]
    prop = await client.post(
        "/api/v1/ontology/properties",
        json={"classId": classId, "propertyName": "mode", "dataType": "STRING"},
    )
    propId = prop.json()["id"]

    # 合法值 → 200
    ok = await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"allowedValues": ["AIR", "SEA", "LAND"]},
        headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert ok.status_code == 200, f"合法 allowedValues 应 200，实际: {ok.status_code} {ok.text}"
    assert ok.json()["allowedValues"] == ["AIR", "SEA", "LAND"]

    # 单引号 → 422（与 apply-suggestion 一致的 SQL 注入防护）
    bad = await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"allowedValues": ["AIR", "CON'TAINED"]},
        headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert bad.status_code == 422, (
        f"含单引号的 allowedValues 应 422，实际: {bad.status_code} {bad.text}"
    )

    # 空数组 → 200（视作清空值域；与 None 不修改不同）
    empty = await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"allowedValues": []},
        headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert empty.status_code == 200
    assert empty.json()["allowedValues"] == []

    # null → 清空（model_dump exclude_unset 时不传，PUT 其他字段不受影响；显式 null 应允许）
    clear = await client.put(
        f"/api/v1/ontology/properties/{propId}",
        json={"allowedValues": None},
        headers={"X-User-Id": "test-admin", "X-User-Roles": "admin"},
    )
    assert clear.status_code == 200, f"清空 allowedValues 应 200，实际: {clear.status_code} {clear.text}"
    assert clear.json()["allowedValues"] is None

# =============================================================================
# Embedding 自动同步（createClass/updateClass）+ 手动同步 API（向量对账）
#
# 背景：Milvus 类向量与 PG 本体长期漂移（96 类仅 27 条向量，PurchaseOrder 缺失），
# chat 链路 _selectRelevantClasses 按向量召回裁剪 schema，向量缺失 = 类对问答不可见。
# =============================================================================


def _patchEmbeddingGen(
    monkeypatch: pytest.MonkeyPatch, texts: list[str]
) -> None:
    """stub 掉 API 模块共享 EmbeddingService 的向量生成（记录输入文本）。"""
    import app.api.v1.ontology as ontology_api

    async def fakeGenerateEmbedding(text: str, **_kw)-> list[float]:
        texts.append(text)
        return [0.1] * 1024

    monkeypatch.setattr(
        ontology_api._embeddingService, "generateEmbedding", fakeGenerateEmbedding
    )


def _recordMilvus(
    monkeypatch: pytest.MonkeyPatch,
    inserted: list[dict],
) -> None:
    import app.services.ontology_service as ontology_module

    # 71 红 A1 流 RC-γ 修（fix/ontology-milvus-dim-mismatch）：prod
    # ontology_service.py:1529/1682 调 ``insertEmbeddingsDual``（M0-P0.4 后）；
    # 旧 ``insertEmbeddings`` 不再被 embedding 同步路径调用 ⇒ 原 helper
    # 记不到任何行 ⇒ 测试 ``assert len(inserted) == 1`` 假绿失败。
    # 修法：monkeypatch 改 ``insertEmbeddingsDual``。
    monkeypatch.setattr(
        ontology_module.milvus,
        "insertEmbeddingsDual",
        lambda rows: inserted.extend(rows),
    )


async def testCreateClassAutoSyncsEmbedding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts: list[str] = []
    inserted: list[dict] = []
    _patchEmbeddingGen(monkeypatch, texts)
    _recordMilvus(monkeypatch, inserted)

    resp = await client.post(
        "/api/v1/ontology/classes",
        json={
            "className": "AutoSyncCls",
            "classAlias": "自动同步类",
            "description": "创建时自动同步向量",
            "sourceTable": "t_auto_sync",
        },
    )
    assert resp.status_code == 201
    classId = resp.json()["id"]

    # 自动同步是后台任务：轮询等待落地
    assert await _waitFor(lambda: len(inserted) == 1), (
        f"创建后应同步 1 条类向量，实际 {len(inserted)}"
    )
    row = inserted[0]
    assert row["ontology_id"] == classId
    assert row["type"] == "class"
    assert row["name"] == "AutoSyncCls"
    assert len(texts) == 1
    # 向量文本含类名/别名/描述（与 backfill 脚本同口径）
    assert "AutoSyncCls" in texts[0]
    assert "自动同步类" in texts[0]


async def testUpdateClassAutoSyncsEmbedding(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts: list[str] = []
    inserted: list[dict] = []
    _patchEmbeddingGen(monkeypatch, texts)
    _recordMilvus(monkeypatch, inserted)

    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "UpdSyncCls", "sourceTable": "t_upd_sync"},
    )
    assert create.status_code == 201
    classId = create.json()["id"]

    # 创建触发的后台同步先排空（它写的是**更新前**的文本）⇒ 清空记录缓冲区
    # 之后，剩下的写入只可能来自本次更新。
    await _drainVectorSyncTasks()

    inserted.clear()
    texts.clear()
    resp = await client.put(
        f"/api/v1/ontology/classes/{classId}",
        json={"classAlias": "更新后别名", "description": "更新后描述"},
    )
    assert resp.status_code == 200
    # 更新触发的后台同步同样排空后再断言（写入与响应返回无先后保证）。
    await _drainVectorSyncTasks()
    assert len(inserted) == 1, f"更新后应重新同步 1 条类向量，实际 {len(inserted)}"
    assert inserted[0]["ontology_id"] == classId
    # 同实体写入按实体锁串行 ⇒ 最后一次写入携带最新状态（更新后的别名）。
    assert "更新后别名" in texts[0]


async def testCreateClassEmbeddingFailureIsBestEffort(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api.v1.ontology as ontology_api

    async def boom(text: str) -> list[float]:
        raise RuntimeError("embedding service down")

    monkeypatch.setattr(ontology_api._embeddingService, "generateEmbedding", boom)

    resp = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SyncFailCls", "sourceTable": "t_sync_fail"},
    )
    # 向量同步失败不阻塞本体创建（与 Neo4j best-effort 同策略）
    assert resp.status_code == 201


async def testSyncClassEmbeddingManually(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts: list[str] = []
    inserted: list[dict] = []
    _patchEmbeddingGen(monkeypatch, texts)
    _recordMilvus(monkeypatch, inserted)

    create = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "ManualSyncCls", "sourceTable": "t_manual_sync"},
    )
    classId = create.json()["id"]

    # 创建触发的后台同步先排空 ⇒ 清空后只统计**手动**同步的写入。
    await _drainVectorSyncTasks()

    inserted.clear()
    resp = await client.post(f"/api/v1/ontology/classes/{classId}/embedding")
    assert resp.status_code == 204
    assert len(inserted) == 1
    assert inserted[0]["ontology_id"] == classId


async def testSyncClassEmbeddingNotFound(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/ontology/classes/999999/embedding")
    assert resp.status_code == 404


async def testSyncMissingEmbeddings(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """场景一：**只有类**缺向量时的对账口径（B03 · P0-06）。

    口径来自 `ontology_service.syncMissingClassEmbeddings`：
      - `missingCount` = **类**缺口数（ontology_service.py:2286）
      - `syncedCount`  = 类 + 属性 + 指标 **三者之和**（:2287）
      - `failedCount`  = **类**失败数（:2288）
    ⇒ `missingCount` 与 `syncedCount` **口径不同**（一个只算类、一个跨类型），
    断言时不能拿同一个基线去比这两个字段。

    ⚠️ 建类会触发 fire-and-forget 的后台向量同步（见 `_drainVectorSyncTasks`
    的 docstring）⇒ 必须**先排空再清空记录缓冲**，否则建类那一轮的写入会落在
    `clear()` 之后 ⇒ 断言集里混进「A 已有向量却被重写」的假行（2026-12-17 实测：
    `assert 7 == 6`）。
    """
    texts: list[str] = []
    inserted: list[dict] = []
    _patchEmbeddingGen(monkeypatch, texts)
    _recordMilvus(monkeypatch, inserted)

    classA = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "MissingSyncA", "sourceTable": "t_ms_a"},
    )
    classB = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "MissingSyncB", "sourceTable": "t_ms_b"},
    )
    idA, idB = classA.json()["id"], classB.json()["id"]

    # 模拟 Milvus 现状：A 有向量、B 缺失
    import app.services.ontology_service as ontology_module

    # 71 红 A1 流 RC-γ 修：prod 走 ``listEmbeddingsAcross3Collections``
    # （ontology_service.py:1575），原 fixture mock 老名 ⇒ prod 拿全量行
    # 包含 idB ⇒ 判 missingCount=0 ⇒ 假绿失败。
    monkeypatch.setattr(
        ontology_module.milvus,
        "listEmbeddingsAcross3Collections",
        lambda: [{"ontology_id": idA, "type": "class", "id": 1}],
    )

    # B-2/B-3：conftest seed 了 5 个 header 类，它们同样没有向量 ⇒ 缺口数
    # 必须以「当前存活类总数 - 1（仅 idA 有向量）」为基线，而不是恒等于自建类数。
    listing = await client.get("/api/v1/ontology/classes")
    assert listing.status_code == 200
    expectedMissing = len(listing.json()) - 1
    assert expectedMissing >= 2  # 至少 A 之外的 b + 基线类

    # 建类的后台向量同步必须先排空（否则其写入落在 clear 之后 ⇒ 污染断言集）。
    await _drainVectorSyncTasks()
    inserted.clear()
    resp = await client.post("/api/v1/ontology/embeddings/sync-missing")
    assert resp.status_code == 200
    data = resp.json()
    assert data["missingCount"] == expectedMissing
    # `syncedCount` 跨三类 ⇒ 与「类缺口数」不是同一个口径；本场景无属性/指标缺口
    # ⇒ 两者恰好相等，但断言写成**按类型求和**的形式（口径变了也不会假绿）。
    assert data["syncedPropertyCount"] == 0
    assert data["syncedMetricCount"] == 0
    # 类同步数 = `syncedCount` 扣掉属性/指标两类的同步数。
    assert data["syncedCount"] - data["syncedPropertyCount"] - data[
        "syncedMetricCount"
    ] == expectedMissing
    assert data["failedCount"] == 0
    assert data["failedPropertyCount"] == 0
    assert data["failedMetricCount"] == 0
    # 身份必须是 **(type, ontology_id)** 复合键：ontology_id 跨类型不唯一
    # （`ontology_class.id` 与 `ontology_property.id` 是两张表各自的序列）。
    insertedKeys = {(row["type"], row["ontology_id"]) for row in inserted}
    classRows = [row for row in inserted if row["type"] == "class"]
    assert len(classRows) == expectedMissing
    assert len(insertedKeys) == len(inserted)
    # B 缺向量 ⇒ 必须补；A 已有向量 ⇒ 不得重写
    assert ("class", idB) in insertedKeys
    assert ("class", idA) not in insertedKeys


async def testSyncMissingEmbeddingsWithClassAndPropertySameId(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """场景二：**类与属性同号**时的对账口径（B03 · P0-06）。

    为什么要有这个场景：`ontology_class.id` 与 `ontology_property.id` 是**两张表
    各自的 autoincrement 序列** ⇒ 数值上**可以重叠**（类 id=6 与属性 id=6 同时
    存在）。Milvus 侧靠行内 `type` 字段区分（`ontology_service.py:2087/2137`，
    锁内重判用 `(type, ontology_id)` 复合键 :2225-2227）⇒
    **「类 6 已有向量」不等于「属性 6 已有向量」**。

    ⇒ 用裸 `ontology_id` 做断言会把两类实体混为一谈（本场景里属性 6 必须被补写，
    而「类 6 不得重写」同时成立 ⇒ 裸 id 断言必然误判）。

    本用例**显式**造出同号：属性行 id 强制等于类 A 的 id。
    """
    from app.domain.models import OntologyProperty

    texts: list[str] = []
    inserted: list[dict] = []
    _patchEmbeddingGen(monkeypatch, texts)
    _recordMilvus(monkeypatch, inserted)

    classA = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SameIdClassA", "sourceTable": "t_same_a"},
    )
    classB = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "SameIdClassB", "sourceTable": "t_same_b"},
    )
    idA, idB = classA.json()["id"], classB.json()["id"]

    # 造同号：属性 id 强制等于类 A 的 id（挂在存活的类 B 下）。
    dbSession.add(
        OntologyProperty(
            id=idA,
            class_id=idB,
            property_name="同号属性",
            data_type="STRING",
        )
    )
    await dbSession.commit()

    import app.services.ontology_service as ontology_module

    # Milvus 现状：只有 **类 idA** 有向量；同号的**属性 idA** 没有向量。
    monkeypatch.setattr(
        ontology_module.milvus,
        "listEmbeddingsAcross3Collections",
        lambda: [{"ontology_id": idA, "type": "class", "id": 1}],
    )

    listing = await client.get("/api/v1/ontology/classes")
    assert listing.status_code == 200
    expectedMissingClasses = len(listing.json()) - 1

    await _drainVectorSyncTasks()
    inserted.clear()
    resp = await client.post("/api/v1/ontology/embeddings/sync-missing")
    assert resp.status_code == 200
    data = resp.json()

    # 类缺口口径不变（只算类）。
    assert data["missingCount"] == expectedMissingClasses
    # 属性缺口 = 1（同号属性没有向量）⇒ 与类缺口**分别统计**。
    assert data["totalProperties"] == 1
    assert data["missingPropertyCount"] == 1
    assert data["syncedPropertyCount"] == 1
    assert data["failedPropertyCount"] == 0
    # `syncedCount` 跨三类 ⇒ = 类同步数 + 属性同步数（这里属性贡献 1）。
    assert data["syncedCount"] - data["syncedPropertyCount"] - data[
        "syncedMetricCount"
    ] == expectedMissingClasses
    assert data["syncedCount"] == expectedMissingClasses + 1

    # 身份按 **(type, ontology_id)** 复合键断言。
    insertedKeys = {(row["type"], row["ontology_id"]) for row in inserted}
    # 同号属性必须被补写（它确实没有向量）。
    assert ("property", idA) in insertedKeys
    # 同号**类**有向量 ⇒ 不得重写（这是裸 id 断言会误判的那一条）。
    assert ("class", idA) not in insertedKeys
    assert ("class", idB) in insertedKeys
    classRows = [row for row in inserted if row["type"] == "class"]
    propRows = [row for row in inserted if row["type"] == "property"]
    assert len(classRows) == expectedMissingClasses
    assert len(propRows) == 1
    assert propRows[0]["ontology_id"] == idA

