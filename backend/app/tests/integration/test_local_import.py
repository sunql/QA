"""LocalImport API 集成测试（真实 PostgreSQL + 完整 API 链路）。

覆盖：
- 预览：200 返回 proposedClasses / proposedJoins；
- 执行：真实 PG 落库 class / property / join；
- 缺失数据源：404。

按项目规则，本模块走真实 PostgreSQL（integration/conftest.py 已强制覆盖根
client/dbSession fixtures），并从 HTTP 入口走完整 API 链路。
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import func, select

from app.domain.models import OntologyClass, OntologyJoin, OntologyProperty
from app.domain.schemas import (
    ColumnSchemaRead,
    ForeignKeySchemaRead,
    SchemaIntrospectResponse,
    TableSchemaRead,
)
from app.services.local_import_service import LocalImportService


class _FakeSchemaService:
    """不连接业务库的 schema 源，返回固定两表（含外键）供导入。"""

    def __init__(self) -> None:
        self.introspectedOwners: list[str | None] = []

    async def introspectAndCache(self, session, ds, owner: str | None = None):
        self.introspectedOwners.append(owner)
        return None

    def buildResponse(self, cache):
        return SchemaIntrospectResponse(
            tables=[
                TableSchemaRead(
                    table_name="orders",
                    columns=[
                        ColumnSchemaRead(column_name="id", data_type="INT", nullable=False),
                        ColumnSchemaRead(
                            column_name="customer_id", data_type="INT", nullable=False
                        ),
                    ],
                    primary_keys=["id"],
                    foreign_keys=[
                        ForeignKeySchemaRead(
                            column_name="customer_id",
                            ref_table="customers",
                            ref_column="id",
                        )
                    ],
                ),
                TableSchemaRead(
                    table_name="customers",
                    columns=[
                        ColumnSchemaRead(column_name="id", data_type="INT", nullable=False)
                    ],
                    primary_keys=["id"],
                    foreign_keys=[],
                ),
            ],
            cached_at=datetime(2026, 8, 29, 0, 0, 0),
        )


def _useFakeSchema(client) -> LocalImportService:
    """把 schema 源替换为 fake，避免连接不可达的业务数据源；返回 service 供断言。"""
    service = LocalImportService(schema_service=_FakeSchemaService())
    client._transport.app.state.localImportService = service
    return service


def _create_payload() -> dict:
    return {
        "name": "test-import",
        "type": "postgresql",
        "host": "db.example.com",
        "port": 5432,
        "databaseName": "test",
        "username": "test",
        "password": "test",
    }


async def _create_datasource(client) -> int:
    resp = await client.post("/api/v1/datasources", json=_create_payload())
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def test_import_preview_returns_proposed_classes(client) -> None:
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["datasourceId"] == ds_id
    assert len(body["proposedClasses"]) == 2
    assert {c["sourceTable"] for c in body["proposedClasses"]} == {"orders", "customers"}
    assert len(body["proposedJoins"]) == 1


async def _tableCounts(dbSession) -> tuple[int, int, int]:
    """本体三张表的当前行数（= 基线；conftest 的 header 类种子让绝对值不可断言）。"""
    return (
        await dbSession.scalar(select(func.count()).select_from(OntologyClass)),
        await dbSession.scalar(select(func.count()).select_from(OntologyProperty)),
        await dbSession.scalar(select(func.count()).select_from(OntologyJoin)),
    )


async def test_import_execute_creates_class_property_join(client, dbSession) -> None:
    _useFakeSchema(client)
    # conftest 每用例补种 5 个 header 本体类（FK 目标，不可删）⇒ 计数相对基线
    baselineClasses, baselineProps, baselineJoins = await _tableCounts(dbSession)
    ds_id = await _create_datasource(client)

    preview = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import",
        json={
            "confirmedClasses": body["proposedClasses"],
            "confirmedJoins": body["proposedJoins"],
            "conflictResolutions": [],
            "syncEmbeddings": False,
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["createdClasses"] == 2
    assert result["createdProperties"] == 3
    assert result["createdJoins"] == 1

    # ⚠️ 2026-12-11（P0-06 integration 普查）：conftest 每用例补种 5 个 header
    # 本体类（FK 目标，不可删）⇒ **表级计数必须相对基线**，不能写绝对值。
    classCount = await dbSession.scalar(select(func.count()).select_from(OntologyClass))
    propCount = await dbSession.scalar(select(func.count()).select_from(OntologyProperty))
    joinCount = await dbSession.scalar(select(func.count()).select_from(OntologyJoin))
    assert classCount == baselineClasses + 2
    assert propCount == baselineProps + 3
    assert joinCount == baselineJoins + 1


async def test_import_preview_missing_datasource_returns_404(client) -> None:
    _useFakeSchema(client)
    resp = await client.post(
        "/api/v1/datasources/99999/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 404
    assert "不存在" in resp.json()["error"]


async def test_import_execute_missing_datasource_returns_404(client) -> None:
    _useFakeSchema(client)
    resp = await client.post(
        "/api/v1/datasources/99999/import",
        json={
            "confirmedClasses": [],
            "confirmedJoins": [],
            "conflictResolutions": [],
            "syncEmbeddings": False,
        },
    )
    assert resp.status_code == 404
    assert "不存在" in resp.json()["error"]


async def test_import_preview_applies_table_filter(client) -> None:
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {"tableFilter": {"nameBlacklistPatterns": ["^cust"]}}},
    )
    assert resp.status_code == 200, resp.text
    tables = [c["sourceTable"] for c in resp.json()["proposedClasses"]]
    assert tables == ["orders"]  # customers 被 ^cust 过滤


async def test_import_preview_rejects_invalid_blacklist_regex(client) -> None:
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    # 未闭合字符类 "[" 触发 re.error；应在 DTO 边界被拦截为 400，而非 500
    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {"tableFilter": {"nameBlacklistPatterns": ["["]}}},
    )
    assert resp.status_code == 400, resp.text
    assert "正则非法" in resp.json()["error"]


async def test_import_preview_applies_type_mapping(client) -> None:
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {"typeMapping": {"mappings": {"INT": "DATETIME"}}}},
    )
    assert resp.status_code == 200, resp.text
    props = resp.json()["proposedClasses"][0]["properties"]
    assert all(p["dataType"] == "DATETIME" for p in props)


async def test_import_preview_detects_conflict_with_existing_class(client) -> None:
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    # 先通过本体 API 创建一个 sourceTable=orders 的既有类
    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "OrdersExisting", "sourceTable": "orders"},
    )
    assert created.status_code == 201, created.text

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    conflicts = resp.json()["conflicts"]
    assert any(c["type"] == "class" and c["sourceTable"] == "orders" for c in conflicts)


async def test_import_preview_reports_tombstone_name_collision(client) -> None:
    """墓碑占用**类名**（源表不同）⇒ 预览期报 class_tombstoned 且 nameCollision=True。

    修复前：预览只按 source_table 匹配 ⇒ 这类冲突（墓碑源表不同、类名相同）
    完全不报 ⇒ 用户勾了行、执行期才炸「类名 orders 已存在」，而那个墓碑在
    「本体管理」页默认查不到 ⇒ 死结。
    """
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "orders", "sourceTable": "legacy_orders"},
    )
    assert created.status_code == 201, created.text
    class_id = created.json()["id"]

    deleted = await client.delete(f"/api/v1/ontology/classes/{class_id}")
    assert deleted.status_code == 204, deleted.text

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    conflicts = resp.json()["conflicts"]
    tombstones = [c for c in conflicts if c["type"] == "class_tombstoned"]
    assert len(tombstones) == 1, conflicts
    tomb = tombstones[0]
    # 冲突落在**提议的那张表**（前端按它定位要禁勾的行）
    assert tomb["sourceTable"] == "orders"
    # 占用者就是那个墓碑（类名 orders）
    assert tomb["existingName"] == "orders"
    assert tomb["existingValidTo"] is not None
    # 占类名 ⇒ createClass 必然拒 ⇒ 前端必须禁勾
    assert tomb["nameCollision"] is True


async def test_import_preview_marks_table_only_tombstone_as_non_blocking(client) -> None:
    """仅源表相同（类名未被占）⇒ nameCollision=False（导入其实能成功）。

    提议类名恒等于表名（local_import_service: class_name=table_name）⇒ 占用者
    类名不同 ⇒ 类名没被占 ⇒ createClass 会成功 ⇒ 前端**不得**禁勾这一行。
    """
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "CustomersMaster", "sourceTable": "customers"},
    )
    assert created.status_code == 201, created.text
    class_id = created.json()["id"]

    deleted = await client.delete(f"/api/v1/ontology/classes/{class_id}")
    assert deleted.status_code == 204, deleted.text

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    conflicts = resp.json()["conflicts"]
    tombstones = [c for c in conflicts if c["type"] == "class_tombstoned"]
    assert len(tombstones) == 1, conflicts
    tomb = tombstones[0]
    assert tomb["sourceTable"] == "customers"
    assert tomb["existingName"] == "CustomersMaster"
    # 仅撞表、没占名 ⇒ 导入可成功 ⇒ 不阻断
    assert tomb["nameCollision"] is False


async def test_preview_occupant_id_matches_create_class_error_id(client) -> None:
    """预览报出的占用者 id **必须等于**执行期 createClass 报错文案里的 id。

    前端提示用户「去恢复 id=N」⇒ 若两侧指向不同行（哪怕是同名多行时排序口径
    分叉），用户恢复完还是撞「类名已存在」⇒ 提示就成了假线索。
    """
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "orders", "sourceTable": "legacy_orders"},
    )
    assert created.status_code == 201, created.text
    class_id = created.json()["id"]

    deleted = await client.delete(f"/api/v1/ontology/classes/{class_id}")
    assert deleted.status_code == 204, deleted.text

    # 预览：报出的占用者 id
    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    conflicts = resp.json()["conflicts"]
    hits = [c for c in conflicts if c["type"] == "class_tombstoned"]
    assert len(hits) == 1, conflicts
    preview_id = hits[0]["existingId"]

    # 执行期：createClass 报错文案里的 id
    failed = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "orders", "sourceTable": "another_table"},
    )
    assert failed.status_code == 422, failed.text
    error = failed.json()["error"]
    matched = re.search(r"id=(\d+)", error)
    assert matched is not None, error
    assert int(matched.group(1)) == preview_id == class_id


async def test_import_preview_marks_live_class_name_collision_as_blocking(client) -> None:
    """**活类**占用类名（源表不同）⇒ 预览期报 class 且 nameCollision=True。

    前端据此**禁勾**：createClass 只按 class_name 判重（含活类）⇒ 这一行在
    执行期必然失败（类名已存在），执行期才报错等于让用户白等一轮。
    """
    _useFakeSchema(client)
    ds_id = await _create_datasource(client)

    created = await client.post(
        "/api/v1/ontology/classes",
        json={"className": "orders", "sourceTable": "legacy_orders"},
    )
    assert created.status_code == 201, created.text

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert resp.status_code == 200, resp.text
    conflicts = resp.json()["conflicts"]
    hits = [c for c in conflicts if c["type"] == "class" and c["sourceTable"] == "orders"]
    assert len(hits) == 1, conflicts
    assert hits[0]["existingName"] == "orders"
    assert hits[0]["existingValidTo"] is None
    # 占类名 ⇒ createClass 必然拒 ⇒ 前端必须禁勾
    assert hits[0]["nameCollision"] is True


async def test_import_execute_respects_is_selected(client, dbSession) -> None:
    _useFakeSchema(client)
    baselineClasses, _, _ = await _tableCounts(dbSession)
    ds_id = await _create_datasource(client)

    preview = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    classes = [
        {**c, "isSelected": False} if c["sourceTable"] == "customers" else c
        for c in body["proposedClasses"]
    ]

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import",
        json={
            "confirmedClasses": classes,
            "confirmedJoins": [],
            "conflictResolutions": [],
            "syncEmbeddings": False,
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["createdClasses"] == 1  # 仅 orders
    assert result["createdProperties"] == 2

    classCount = await dbSession.scalar(select(func.count()).select_from(OntologyClass))
    assert classCount == baselineClasses + 1


async def test_import_preview_passes_schema_owner_to_introspection(client) -> None:
    """ImportPreviewRequest.schema（alias）透传到 introspectAndCache 的 owner。"""
    fake = _FakeSchemaService()
    client._transport.app.state.localImportService = LocalImportService(schema_service=fake)
    ds_id = await _create_datasource(client)

    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}, "schema": "THBI"},
    )
    assert resp.status_code == 200, resp.text
    assert fake.introspectedOwners == ["THBI"]


# =============================================================================
# 批量导入完成后自动补齐类向量（整批对账，单次 flush）
#
# 背景：导入 N 个类若走逐类后台同步（createClass 默认路径），N 个任务并发
# flush（单次 8-25s）会拖垮 Milvus；改为导入完成后一次性 syncMissing。
# =============================================================================


def _waitFor(check, timeout: float = 10.0):
    """后台任务轮询等待（与 test_ontology_api 同款）。"""
    import asyncio
    import time

    async def _run() -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if check():
                return True
            await asyncio.sleep(0.1)
        return check()

    return _run()


async def test_import_execute_batches_embedding_sync(
    client, dbSession, monkeypatch
) -> None:
    import app.api.v1.ontology as ontology_api
    import app.services.ontology_service as ontology_module
    from app.services.ontology_service import OntologyService

    texts: list[str] = []

    async def fakeGenerateEmbedding(text: str, **_kw)-> list[float]:
        texts.append(text)
        return [0.1] * 1024

    monkey_target = ontology_api._embeddingService
    monkeypatch.setattr(monkey_target, "generateEmbedding", fakeGenerateEmbedding)

    insertCalls: list[list[dict]] = []
    # ⚠️ 服务端走「三集合重构」后的新接口（`insertEmbeddingsDual` /
    # `listEmbeddingsAcross3Collections`）。mock 旧的 `insertEmbeddings` /
    # `listAllEmbeddings`（DEPRECATED 别名）⇒ mock 点永不命中 ⇒ insertCalls
    # 恒为空、断言报「实际 0」（2026-12-11 integration 普查实证）。
    monkeypatch.setattr(
        ontology_module.milvus,
        "insertEmbeddingsDual",
        lambda rows: insertCalls.append(rows),
    )
    # 6edf8468：对账入口先 ensure 三核心集合；单测替身下不连真实 Milvus。
    for ensureName in (
        "ensureClassCollection",
        "ensurePropertyCollection",
        "ensureMetricCollection",
    ):
        monkeypatch.setattr(ontology_module.milvus, ensureName, lambda: None)
    # ⚠️ 基线（conftest 补种的 5 个 header 类）在真实 Milvus 里可能已有向量；
    # 这里把它们 mock 成「已有」⇒ 待补齐的只剩本用例自建的 2 类 + 3 属性，
    # 否则断言「恰好 5 条」会被 seed 撑大（2026-12-11 integration 普查）。
    baselineClassIds = (
        await dbSession.execute(select(OntologyClass.id))
    ).scalars().all()
    monkeypatch.setattr(
        ontology_module.milvus,
        "listEmbeddingsAcross3Collections",
        lambda: [{"ontology_id": int(i), "type": "class"} for i in baselineClassIds],
    )

    # 注入共享 embedding service 的 OntologyService，避免测试连真实 LLM
    service = LocalImportService(
        schema_service=_FakeSchemaService(),
        ontology_service=OntologyService(embeddingService=monkey_target),
    )
    client._transport.app.state.localImportService = service
    ds_id = await _create_datasource(client)

    preview = await client.post(
        f"/api/v1/datasources/{ds_id}/import-preview",
        json={"rules": {}},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()

    # 不传 syncEmbeddings → 默认 True（自动补齐）
    resp = await client.post(
        f"/api/v1/datasources/{ds_id}/import",
        json={
            "confirmedClasses": body["proposedClasses"],
            "confirmedJoins": body["proposedJoins"],
            "conflictResolutions": [],
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()
    assert result["success"] is True
    assert result["createdClasses"] == 2

    # 整批补齐在后台落地：2 个类 + 全部属性向量、恰好一次整批 insert（单次 flush）。
    # 2026-09-18 起对账扩展为类+属性双覆盖（此前只补类，属性缺口只能靠 backfill 脚本）。
    def rows() -> list[dict]:
        return [r for call in insertCalls for r in call]

    assert await _waitFor(lambda: len(rows()) == 5), (
        f"导入后应整批补齐 2 类 + 3 属性共 5 条向量，实际 {len(rows())}"
    )
    assert len(insertCalls) == 1, "5 条向量应合并为一次整批 insert"
    assert {r["type"] for r in rows()} == {"class", "property"}
    assert sum(1 for r in rows() if r["type"] == "class") == 2
    assert sum(1 for r in rows() if r["type"] == "property") == 3
    assert len(texts) == 5
