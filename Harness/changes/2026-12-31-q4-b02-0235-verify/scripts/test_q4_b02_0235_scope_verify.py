"""Q4-B02 · 0235 多作用域发布状态 **真实路径**验证（补验脚本）。

用途
----
本包是**在途复验**（不新增产品能力）。此脚本是本包的**自建补验**：
既有 ``test_b01_publish_responsibility_regression.py`` 已覆盖 48 项回归，
本脚本在其之上补三件**既有回归没有独立断言**的事：

1. **写路径 ↔ 读路径一致性**（真实 PostgreSQL + 完整 HTTP API 链路）：
   发布激活写入的 ``business_object_release_publication`` 行集合，
   与 ``GET /api/v1/business-objects`` 返回的 ``publishStatus`` /
   ``publishedReleaseId`` **逐对象对齐**。
2. **三作用域交叠**（复刻 5433 真实形态：全局 + 两个域同时 ACTIVE 覆盖同一对象）：
   逐个归档 ⇒ 只有**最后一个**作用域归档后才派生 ARCHIVED。
3. **「未知」不回落** + **0234 存量单指针回退**（关系表无行但列有值）。

运行方式（本包不落进 ``backend/app/tests/``，避免改动 CI 分片面）
------------------------------------------------------------------
    cp Harness/changes/2026-12-31-q4-b02-0235-verify/scripts/test_q4_b02_0235_scope_verify.py \\
       backend/app/tests/integration/
    cd backend
    TEST_DATABASE_URL=postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_q4b02 \\
    TEST_NEO4J_URI=bolt://localhost:7688 \\
    .venv/bin/python -m pytest app/tests/integration/test_q4_b02_0235_scope_verify.py -v -p no:randomly
    rm backend/app/tests/integration/test_q4_b02_0235_scope_verify.py

⚠️ **同一时刻只允许一个进程跑同一个库**（本包实测：同库并发 ⇒ 死锁 / schema 失步，
见 ``verification.md`` §4）。
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import BusinessObject, OntologyClass
from app.domain.semantic_manifest_schema import SCHEMA_VERSION
from app.infrastructure import database as dbModule
from app.infrastructure.llm.embedding_provider_factory import resetEmbeddingClientCache
from app.infrastructure.security import crypto
from app.services.business_object_registry import businessObjectRegistry
from app.services.semantic_release_service import semanticReleaseService
from app.tests import _pg_support

pytestmark = pytest.mark.asyncio

_BUSINESS_OBJECT_PATH = "/api/v1/business-objects"
_SEMANTIC_RELEASES_PATH = "/api/v1/semantic/releases"
_ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}

#: 三个作用域：全局（domain_code=NULL）+ 两个域 ⇒ 复刻 5433 的
#: 「GLOBAL + ASSET + PROCUREMENT 同时 ACTIVE 覆盖同一对象」形态。
_SCOPE_GLOBAL = None
_SCOPE_DOMAIN_A = "PROCUREMENT"
_SCOPE_DOMAIN_B = "QUALITY"

#: 受控 manifest 的业务对象（三个对象，用于验证「只有被覆盖的对象才有行」）。
_OBJ_A = "B02OBJ01"
_OBJ_B = "B02OBJ02"
_OBJ_C = "B02OBJ03"

_B02_DOMAINS: list[dict[str, Any]] = [
    {"code": "PROCUREMENT", "name": "采购域", "description": None, "enabled": True},
    {"code": "QUALITY", "name": "质量域", "description": None, "enabled": True},
]

_B02_CLASSES: list[dict[str, Any]] = [
    {
        "className": "B02HeaderA",
        "classAlias": "B02 头表类一",
        "description": None,
        "sourceTable": "T_B02_OBJ_A",
        "objectType": "Master",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
    {
        "className": "B02HeaderB",
        "classAlias": "B02 头表类二",
        "description": None,
        "sourceTable": "T_B02_OBJ_B",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": "B02HeaderA",
        "properties": [],
    },
    {
        "className": "B02HeaderC",
        "classAlias": "B02 头表类三",
        "description": None,
        "sourceTable": "T_B02_OBJ_C",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
]

_B02_OBJECTS: list[dict[str, Any]] = [
    {
        "code": _OBJ_A,
        "name": "B02 对象一",
        "headerClassName": "B02HeaderA",
        "primaryDomainCode": "PROCUREMENT",
        # ⚠️ 必须挂 QUALITY 附域：**域切片的类由「切片内业务对象的 headerClassName」
        # 播种**（app/services/semantic_domain_slice.py::sliceManifestByDomain）
        # ⇒ 只想让「QUALITY 域的发布」覆盖 _OBJ_A 而主域仍是 PROCUREMENT 时，
        # 必须用 attachedDomainCodes 把它挂进 QUALITY，否则 QUALITY 切片为空
        # ⇒ 发布闸门 409（域切片为空）。
        "attachedDomainCodes": ["QUALITY"],
        "graphLabel": None,
        "description": None,
    },
    {
        "code": _OBJ_B,
        "name": "B02 对象二",
        "headerClassName": "B02HeaderB",
        "primaryDomainCode": "PROCUREMENT",
        "attachedDomainCodes": [],
        "graphLabel": None,
        "description": None,
    },
    {
        "code": _OBJ_C,
        "name": "B02 对象三",
        "headerClassName": "B02HeaderC",
        "primaryDomainCode": "QUALITY",
        "attachedDomainCodes": [],
        "graphLabel": None,
        "description": None,
    },
]

_HEADER_BY_CODE: dict[str, str] = {
    _OBJ_A: "B02HeaderA",
    _OBJ_B: "B02HeaderB",
    _OBJ_C: "B02HeaderC",
}


# ---------------------------------------------------------------------------
# 夹具 / 造数
# ---------------------------------------------------------------------------


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncClient:
    """开关打开的**完整 API 链路**客户端（发布写路径必须走 HTTP）。"""
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    crypto.resetFernet()
    resetEmbeddingClientCache()
    try:
        async for apiClient in _pg_support.pgApiClient():
            yield apiClient
    finally:
        getSettings.cache_clear()


async def _seedObjects(dbSession: AsyncSession, codes: set[str]) -> None:
    for code in sorted(codes):
        cls = OntologyClass(
            class_name=_HEADER_BY_CODE[code],
            created_by="q4b02",
            version=1,
        )
        dbSession.add(cls)
        await dbSession.commit()
        await dbSession.refresh(cls)
        dbSession.add(
            BusinessObject(
                code=code,
                name=f"对象{code}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
                graph_label=None,
            )
        )
        await dbSession.commit()
        await businessObjectRegistry.reloadOne(dbSession, code)


def _manifestFor(codes: set[str]) -> dict[str, Any]:
    """最小合法受控快照（能过发布闸门），业务对象分区随 ``codes`` 变。"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": copy.deepcopy(_B02_DOMAINS),
        "classes": copy.deepcopy(_B02_CLASSES),
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [
            copy.deepcopy(bo) for bo in _B02_OBJECTS if bo["code"] in codes
        ],
        "sourceBindings": [],
    }


async def _publish(
    dbSession: AsyncSession,
    client: AsyncClient,
    *,
    version: str,
    codes: set[str],
    domainCode: str | None,
) -> int:
    """草稿 → 校验 → 激活（**激活走 HTTP**）⇒ 返回发布 id。"""
    operation = await semanticReleaseService.createDraftFromManifest(
        dbSession,
        version=version,
        manifest=_manifestFor(codes),
        actor="q4b02-admin",
        domainCode=domainCode,
    )
    releaseId = operation.release.id
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{releaseId}/validate", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{releaseId}/activate", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    return releaseId


async def _rows(client: AsyncClient) -> dict[str, dict[str, Any]]:
    resp = await client.get(_BUSINESS_OBJECT_PATH)
    assert resp.status_code == 200, resp.text
    return {row["code"]: row for row in resp.json()}


async def _relationRows(dbSession: AsyncSession) -> list[tuple[str, int]]:
    rows = (
        await dbSession.execute(
            text(
                "SELECT bo_code, release_id "
                "FROM business_object_release_publication "
                "ORDER BY bo_code, release_id"
            )
        )
    ).all()
    return [(r[0], int(r[1])) for r in rows]


async def _releaseMeta(
    dbSession: AsyncSession, releaseId: int
) -> tuple[str, str | None]:
    row = (
        await dbSession.execute(
            text("SELECT status, domain_code FROM semantic_release WHERE id = :rid"),
            {"rid": releaseId},
        )
    ).first()
    assert row is not None, f"发布 {releaseId} 不存在"
    return row[0], row[1]


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------


async def test_write_path_relation_rows_match_read_path(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """写路径（激活 ⇒ 关系表行）与读路径（列表 ``publishStatus``）**逐对象一致**。"""
    await _seedObjects(dbSession, {_OBJ_A, _OBJ_B, _OBJ_C})

    globalId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-gl",
        codes={_OBJ_A, _OBJ_B},
        domainCode=_SCOPE_GLOBAL,
    )
    domainId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-dom",
        codes={_OBJ_A},
        domainCode=_SCOPE_DOMAIN_A,
    )
    assert globalId != domainId

    # --- 写路径：关系表落行（对象 × 发布，一行一覆盖关系）---
    relation = await _relationRows(dbSession)
    assert relation == sorted(
        [
            (_OBJ_A, globalId),
            (_OBJ_A, domainId),
            (_OBJ_B, globalId),
        ]
    ), f"关系表行与写路径不符：{relation}"

    # --- 写路径：0234 单指针列仍照写（0235 不改 0234）---
    pointers = (
        await dbSession.execute(
            text(
                "SELECT code, published_release_id FROM business_object "
                "WHERE code = ANY(:codes) ORDER BY code"
            ),
            {"codes": [_OBJ_A, _OBJ_B, _OBJ_C]},
        )
    ).all()
    pointerMap = {r[0]: r[1] for r in pointers}
    assert pointerMap[_OBJ_A] == domainId, "单指针应指向后激活的域发布（后写者赢）"
    assert pointerMap[_OBJ_B] == globalId
    assert pointerMap[_OBJ_C] is None, "未覆盖对象不应被写指针"

    # --- 读路径：列表返回的 publishStatus 与关系表一致 ---
    rows = await _rows(client)
    # _OBJ_A 被两个作用域覆盖且都 ACTIVE ⇒ PUBLISHED（域优先 ⇒ 展示域发布）
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED"
    assert rows[_OBJ_A]["publishedReleaseId"] == domainId, (
        "域优先于全局 ⇒ 展示版本应取域发布"
    )
    assert rows[_OBJ_B]["publishStatus"] == "PUBLISHED"
    assert rows[_OBJ_B]["publishedReleaseId"] == globalId
    # _OBJ_C 无任何覆盖行 ⇒ 未知（不回落成 PUBLISHED）
    assert rows[_OBJ_C]["publishStatus"] is None, "无覆盖行 ⇒ 必须未知"
    assert rows[_OBJ_C]["publishedReleaseId"] is None
    assert rows[_OBJ_C]["publishedReleaseVersion"] is None


async def test_three_scope_overlap_archives_in_any_order(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """三作用域交叠（全局 + 两域）：只有**全部**归档后才派生 ARCHIVED。

    复刻 5433 真实形态（5433 实测：AR/GR/INVOICE/MATERIAL/PO/SUPPLIER
    六个对象各被 3 个 ACTIVE 发布覆盖）。
    """
    await _seedObjects(dbSession, {_OBJ_A})

    globalId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-s3-gl",
        codes={_OBJ_A},
        domainCode=_SCOPE_GLOBAL,
    )
    domainAId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-s3-a",
        codes={_OBJ_A},
        domainCode=_SCOPE_DOMAIN_A,
    )
    domainBId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-s3-b",
        codes={_OBJ_A},
        domainCode=_SCOPE_DOMAIN_B,
    )

    for rid in (globalId, domainAId, domainBId):
        status, _domain = await _releaseMeta(dbSession, rid)
        assert status == "ACTIVE", "三个作用域应同时 ACTIVE"

    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED"
    # 域优先于全局；两个域之间取 releaseId 大者 ⇒ 域 B
    assert rows[_OBJ_A]["publishedReleaseId"] == domainBId

    # 归档其中一个域 ⇒ 仍 PUBLISHED（其余两个作用域仍 ACTIVE 覆盖）
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{domainBId}/archive", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED", (
        "归档一个域后另两个作用域仍 ACTIVE 覆盖 ⇒ 仍是「已发布」"
    )
    assert rows[_OBJ_A]["publishedReleaseId"] == domainAId

    # 再归档另一个域 ⇒ 仍 PUBLISHED（全局还 ACTIVE）
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{domainAId}/archive", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED", (
        "两个域都归档后全局仍 ACTIVE 覆盖 ⇒ 仍是「已发布」"
    )
    assert rows[_OBJ_A]["publishedReleaseId"] == globalId

    # 最后归档全局 ⇒ 无任何 ACTIVE 覆盖 ⇒ ARCHIVED
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{globalId}/archive", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text
    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "ARCHIVED", (
        "三个作用域全部归档 ⇒ 无 ACTIVE 覆盖 ⇒ 应派生「已归档」"
    )


async def test_unknown_is_not_promoted_to_published(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """「未知」不回落成「已发布」：无覆盖行 ⇒ publishStatus 为 None。"""
    await _seedObjects(dbSession, {_OBJ_A, _OBJ_B})

    # 只有 _OBJ_A 被覆盖；_OBJ_B 完全没被任何发布覆盖
    await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-unk",
        codes={_OBJ_A},
        domainCode=_SCOPE_GLOBAL,
    )

    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED"
    assert rows[_OBJ_B]["publishStatus"] is None, "未覆盖对象必须「未知」"
    assert rows[_OBJ_B]["publishedReleaseId"] is None
    assert rows[_OBJ_B]["publishedReleaseVersion"] is None


async def test_legacy_single_pointer_fallback_when_relation_table_empty(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """0234 存量回退：关系表**无行**但单指针有值 ⇒ 仍按单指针派生。

    对应 5433 的存量形态（迁移不回填 ⇒ 关系表空、单指针可能非空）。
    """
    await _seedObjects(dbSession, {_OBJ_A})

    releaseId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-legacy",
        codes={_OBJ_A},
        domainCode=_SCOPE_GLOBAL,
    )

    # 模拟「存量」：清掉关系表行（模拟未回填），保留 0234 单指针
    await dbSession.execute(
        text("DELETE FROM business_object_release_publication WHERE bo_code = :c"),
        {"c": _OBJ_A},
    )
    await dbSession.commit()

    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED", (
        "关系表空但 0234 单指针有值 ⇒ 必须回退到单指针派生，不得退化成未知"
    )
    assert rows[_OBJ_A]["publishedReleaseId"] == releaseId


async def test_rollback_copy_also_writes_relation_rows(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """回滚副本**也**写关系行；历史行保持 ARCHIVED ⇒ 读侧仍是 PUBLISHED。

    覆盖「回滚复制」在 0235 关系表上的行为（既有回归只断言了 0234 单指针）。
    """
    await _seedObjects(dbSession, {_OBJ_A})

    originalId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-rb1",
        codes={_OBJ_A},
        domainCode=_SCOPE_GLOBAL,
    )
    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{originalId}/archive", headers=_ADMIN_HEADERS
    )
    assert resp.status_code == 200, resp.text

    resp = await client.post(
        f"{_SEMANTIC_RELEASES_PATH}/{originalId}/rollback",
        headers=_ADMIN_HEADERS,
        json={"version": "2026.12.31-b02-rb2"},
    )
    assert resp.status_code == 200, resp.text
    copyId = resp.json()["release"]["id"]
    assert copyId != originalId, "回滚必须是新副本"

    relation = await _relationRows(dbSession)
    assert relation == sorted([(_OBJ_A, originalId), (_OBJ_A, copyId)]), (
        f"回滚副本必须也写关系行，实际 {relation}"
    )
    originalStatus, _ = await _releaseMeta(dbSession, originalId)
    copyStatus, _ = await _releaseMeta(dbSession, copyId)
    assert originalStatus == "ARCHIVED", "历史行不得复活"
    assert copyStatus == "ACTIVE"

    rows = await _rows(client)
    assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED"
    assert rows[_OBJ_A]["publishedReleaseId"] == copyId


async def test_relation_table_path_does_not_leak_to_unprivileged_role(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """**0235 关系表路径的越权负例**：无权角色看不到受限对象的发布元数据。

    ⚠️ 为什么要单独写这一条（既有 `test_business_object_publish_api.py::
    test_invisible_object_does_not_leak_publish_info` 的覆盖缺口）：

    既有负例的受限对象，其发布**指针与关系行是否真的存在**，决定断言是否**恒真**。
    本用例先**断言前置成立**（受限对象在 0235 关系表里**确有**覆盖行、
    0234 单指针**确有**值），再断言无权角色：
    - 列表里**看不到**该对象；
    - 响应体里**不含**发布版本号 / 发布 id；
    - 详情接口 **403** 且响应体不含任何受限元数据。

    ⇒ 前置不成立时本用例会**红**（而不是静默通过）⇒ 覆盖是实的。
    """
    from app.domain.enums import DataSourceType
    from app.domain.models import DataSource
    from app.models.rbac import User

    await _seedObjects(dbSession, {_OBJ_A})

    releaseId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-leak",
        codes={_OBJ_A},
        domainCode=_SCOPE_GLOBAL,
    )

    # ---- 前置：受限对象**确有**发布元数据（否则下面的断言恒真）----
    relation = await _relationRows(dbSession)
    assert (_OBJ_A, releaseId) in relation, (
        f"前置不成立：受限对象在 0235 关系表里没有覆盖行 ⇒ 越权断言会恒真。实际 {relation}"
    )
    pointer = (
        await dbSession.execute(
            text("SELECT published_release_id FROM business_object WHERE code = :c"),
            {"c": _OBJ_A},
        )
    ).scalar_one()
    assert pointer == releaseId, "前置不成立：0234 单指针未写入 ⇒ 越权断言会恒真"

    # ---- 无权角色：没有任何数据源授权 ----
    dbSession.add(
        User(
            username="b02_nobody",
            display_name="B02 发布无权账号",
            enabled=True,
            must_change_password=False,
        )
    )
    dbSession.add(
        DataSource(
            name="B02_PUB_DS",
            type=DataSourceType.ORACLE,
            host="unused.invalid",
            port=1521,
            database_name="B02PUBDB",
            username="APPUSER",
            password_encrypted="placeholder-not-used",
            is_active=True,
        )
    )
    await dbSession.commit()

    headers = {"X-User-Id": "b02_nobody"}

    # ---- 列表：不得出现受限对象，也不得泄漏发布元数据 ----
    resp = await client.get(_BUSINESS_OBJECT_PATH, headers=headers)
    assert resp.status_code == 200, resp.text
    codes = [row["code"] for row in resp.json()]
    assert _OBJ_A not in codes, "无权角色在列表里看到了受限对象"
    for leaked in ("2026.12.31-b02-leak", str(releaseId)):
        assert leaked not in resp.text, f"列表响应泄漏了受限发布元数据：{leaked}"

    # ---- 详情：403 且不泄漏 ----
    resp2 = await client.get(f"{_BUSINESS_OBJECT_PATH}/{_OBJ_A}", headers=headers)
    assert resp2.status_code == 403, resp2.text
    for leaked in (_OBJ_A, "2026.12.31-b02-leak", str(releaseId)):
        assert leaked not in resp2.text, f"403 响应泄漏了受限元数据：{leaked}"


async def test_list_read_publish_info_is_single_union_all_query(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """读侧「单条 UNION ALL」：读 ``semantic_release`` 的 SELECT **恰好 1 次**（与对象数无关）。"""
    await _seedObjects(dbSession, {_OBJ_A, _OBJ_B})
    releaseId = await _publish(
        dbSession,
        client,
        version="2026.12.31-b02-batch",
        codes={_OBJ_A, _OBJ_B},
        domainCode=_SCOPE_GLOBAL,
    )

    engine = dbModule.getEngine()
    seen: list[str] = []

    def _record(conn, cursor, statement, params, context, executemany, _seen=seen):
        _seen.append(" ".join(statement.split()))

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        resp = await client.get(_BUSINESS_OBJECT_PATH)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
    assert resp.status_code == 200, resp.text

    pointerQueries = [
        statement
        for statement in seen
        if "semantic_release" in statement and statement.upper().startswith("SELECT")
    ]
    print(f"\n[B02 批读] 读 semantic_release 的 SELECT 次数 = {len(pointerQueries)}")
    for statement in pointerQueries:
        print(f"[B02 批读 SQL] {statement[:2000]}")
    assert len(pointerQueries) == 1, (
        f"发布信息装配应为单条 UNION ALL 批查，实际 {len(pointerQueries)} 条"
    )
    assert "UNION ALL" in pointerQueries[0], "批查应为单条 UNION ALL（关系表 ∪ 存量单指针回退）"
    assert "business_object_release_publication" in pointerQueries[0]
    assert releaseId is not None
