"""B01 回归：业务对象**发布指针**与**责任归属**（QA Harness 下一批收口 V1.0 · B01 · W0）。

基线：main ``d3d6731a``（#370 已合并：迁移 0234 + ``app/services/business_object_publish.py``
+ ``app/services/business_object_responsibility.py``）。
本文件**只做回归**：不新建状态字段 / API / 迁移。

真实 PostgreSQL（隔离库 ``qa_metadata_test_b01`` @ 5434）+ **完整 HTTP API 链路**：
- 读：``GET /api/v1/business-objects``（含发布指针与责任字段）；
- 写：``POST /api/v1/semantic/releases/{id}/{validate,activate,archive,rollback}``；
  草稿正文由 ``createDraftFromManifest`` 造（**发布 API 没有 manifest 入参**，
  它只编译活库治理表 ⇒ 受控 manifest 只能在 service 侧造，属**造数**不是断言）。

覆盖矩阵：
1. 迁移 0233→0234：列 / FK(RESTRICT) / 索引 / 可逆 / **无未授权写入**（存量不回填）；
2. 发布状态：无指针=未知、ACTIVE→PUBLISHED、ARCHIVED→ARCHIVED、VALIDATED→PENDING、
   DRAFT→DRAFT、**回滚副本**、**先后归档**、**域/全局交叠**；
3. **不得**从 manifest 成员关系或「域已启用」推断「已发布」（存量行指针恒 NULL）；
4. 责任字段：部门与人**各自独立**、名称映射、缺失标记、**只维护部门不误显示责任人**；
5. **批读**：列表读发布指针 ≤ 1 次专用批查询（与对象数无关）；
6. 权限负例：不可见对象不泄露发布 / 责任元数据。
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.models import BusinessObject, OntologyClass
from app.domain.semantic_manifest_schema import SCHEMA_VERSION
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.infrastructure.llm.embedding_provider_factory import resetEmbeddingClientCache
from app.infrastructure.security import crypto
from app.models.rbac import Organization, User
from app.services.business_object_registry import businessObjectRegistry
from app.services.semantic_release_service import semanticReleaseService
from app.tests import _pg_support
from app.tests.integration.test_document_index_run import _alembic

pytestmark = pytest.mark.asyncio

_BUSINESS_OBJECT_PATH = "/api/v1/business-objects"
_SEMANTIC_RELEASES_PATH = "/api/v1/semantic/releases"
_ADMIN_HEADERS = {"X-User-Id": "test-admin", "X-User-Roles": "admin"}
_PREV_REVISION = "0233"
_HEAD_REVISION = "0235"
_FK_NAME = "fk_business_object_published_release"
_INDEX_NAME = "ix_business_object_published_release"

#: 受控 manifest 的三个业务对象（与活库对象同名 ⇒ 指针能落到真实行上）。
_OBJ_A = "B01OBJ01"
_OBJ_B = "B01OBJ02"
_OBJ_C = "B01OBJ03"

#: 受控 manifest 的域 / 类 / 业务对象分区（**最小合法**快照：能过发布闸门）。
_B01_DOMAINS: list[dict[str, Any]] = [
    {"code": "PROCUREMENT", "name": "采购域", "description": None, "enabled": True},
    {"code": "QUALITY", "name": "质量域", "description": None, "enabled": True},
]

_B01_CLASSES: list[dict[str, Any]] = [
    {
        "className": "B01HeaderA",
        "classAlias": "B01 头表类一",
        "description": None,
        "sourceTable": "T_OBJ_A",
        "objectType": "Master",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
    {
        "className": "B01HeaderB",
        "classAlias": "B01 头表类二",
        "description": None,
        "sourceTable": "T_OBJ_B",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": "B01HeaderA",
        "properties": [],
    },
    {
        "className": "B01HeaderC",
        "classAlias": "B01 头表类三",
        "description": None,
        "sourceTable": "T_OBJ_C",
        "objectType": "Transaction",
        "objectOwner": None,
        "parentClassName": None,
        "properties": [],
    },
]

_B01_BUSINESS_OBJECTS: list[dict[str, Any]] = [
    {
        "code": _OBJ_A,
        "name": "B01 对象一",
        "headerClassName": "B01HeaderA",
        "primaryDomainCode": "PROCUREMENT",
        "attachedDomainCodes": [],
        "graphLabel": None,
        "description": None,
    },
    {
        "code": _OBJ_B,
        "name": "B01 对象二",
        "headerClassName": "B01HeaderB",
        "primaryDomainCode": "PROCUREMENT",
        "attachedDomainCodes": [],
        "graphLabel": None,
        "description": None,
    },
    {
        "code": _OBJ_C,
        "name": "B01 对象三",
        "headerClassName": "B01HeaderC",
        "primaryDomainCode": "QUALITY",
        "attachedDomainCodes": [],
        "graphLabel": None,
        "description": None,
    },
]

#: 责任字段用的组织 / 用户标识。
_DEPT_CODE = "B01_DEPT"
_DEPT_NAME = "B01 责任部门"
_OWNER_USERNAME = "b01_owner"
_OWNER_DISPLAY = "B01 责任人"
#: 「库里存的真值但查不到实体」⇒ 标识保留、显示名为空。
_MISSING_DEPT = "B01_DEPT_MISSING"
_MISSING_USER = "b01_user_missing"


# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------


@pytest.fixture()
async def client(monkeypatch: pytest.MonkeyPatch) -> AsyncClient:
    """**开关打开的**完整 API 链路客户端（发布写路径要在 HTTP 上跑）。

    ``ENABLE_SEMANTIC_RELEASE`` 默认关闭 ⇒ 语义发布路由**不注册**；
    这里按 ``test_semantic_release_api.py`` 的既有做法打开它，
    让「激活 / 归档 / 回滚」真的走 HTTP ⇒ 路由、中间件、鉴权、service 全在链路上。
    """
    monkeypatch.setenv("ENABLE_SEMANTIC_RELEASE", "true")
    getSettings.cache_clear()
    crypto.resetFernet()
    resetEmbeddingClientCache()
    try:
        async for apiClient in _pg_support.pgApiClient():
            yield apiClient
    finally:
        getSettings.cache_clear()


# ---------------------------------------------------------------------------
# 造数
# ---------------------------------------------------------------------------


async def _newHeaderClass(
    dbSession: AsyncSession,
    name: str,
    *,
    department: str | None = None,
    user: str | None = None,
    objectOwner: str | None = None,
) -> int:
    """造独立头表类（一个本体类只能挂一个业务对象：``uq_business_object_header_class``）。"""
    cls = OntologyClass(
        class_name=name,
        created_by="b01",
        version=1,
        responsible_department=department,
        responsible_user=user,
        object_owner=objectOwner,
    )
    dbSession.add(cls)
    await dbSession.commit()
    await dbSession.refresh(cls)
    return cls.id


async def _newObject(
    dbSession: AsyncSession, *, code: str, headerClassId: int | None
) -> None:
    dbSession.add(
        BusinessObject(
            code=code,
            name=f"对象{code}",
            header_class_id=headerClassId,
            primary_domain_id="PROCUREMENT",
            graph_label=None,
        )
    )
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, code)


#: 业务对象码 → 头表类名（**一个类只能挂一个对象**：``uq_business_object_header_class``）。
_HEADER_BY_CODE: dict[str, str] = {
    _OBJ_A: "B01HeaderA",
    _OBJ_B: "B01HeaderB",
    _OBJ_C: "B01HeaderC",
}


async def _seedObjects(dbSession: AsyncSession, codes: set[str]) -> None:
    """为给定业务对象码造**活库行 + 独立头表类**。

    ⚠️ 为什么码必须是 ``B01OBJxx`` 而不是 ``SUPPLIER``：集成夹具
    （``app/tests/integration/conftest.py``）每个用例都会补种
    ``SUPPLIER / PO / MATERIAL / GR / IQC`` 五个业务对象及其头表类
    ⇒ 沿用这些码会撞 ``business_object_pkey`` 与
    ``uq_business_object_header_class``。
    """
    for code in sorted(codes):
        headerId = await _newHeaderClass(dbSession, _HEADER_BY_CODE[code])
        await _newObject(dbSession, code=code, headerClassId=headerId)


async def _rows(client: AsyncClient) -> dict[str, dict[str, Any]]:
    resp = await client.get(_BUSINESS_OBJECT_PATH)
    assert resp.status_code == 200, resp.text
    return {row["code"]: row for row in resp.json()}


def _manifestFor(codes: set[str]) -> dict[str, Any]:
    """造一份**受控**的发布快照（只保留业务对象分区随 ``codes`` 变）。

    刻意**不**用 ``app/tests/_knowledge_manifest.py::sampleManifest``：
    那份样本含一条 ``PUBLISHED`` 的 RATIO 指标（``iqc_pass_rate``），其分子/分母度量
    没有落点类 ⇒ 发布闸门**硬阻断**（409）⇒ 本包要用的是「能过闸的最小合法快照」。

    类 / 域分区保持不变 ⇒ manifest 契约（引用闸）仍成立；
    业务对象分区是「这次发布覆盖了谁」的唯一来源。
    """
    return {
        "schemaVersion": SCHEMA_VERSION,
        "domains": copy.deepcopy(_B01_DOMAINS),
        "classes": copy.deepcopy(_B01_CLASSES),
        "joins": [],
        "metrics": [],
        "kpis": [],
        "businessObjects": [
            copy.deepcopy(bo) for bo in _B01_BUSINESS_OBJECTS if bo["code"] in codes
        ],
        "sourceBindings": [],
    }


async def _publish(
    dbSession: AsyncSession,
    client: AsyncClient,
    *,
    version: str,
    codes: set[str],
    domainCode: str | None = None,
) -> int:
    """草稿 → 校验 → 激活（**激活走 HTTP**）⇒ 返回发布 id。"""
    operation = await semanticReleaseService.createDraftFromManifest(
        dbSession,
        version=version,
        manifest=_manifestFor(codes),
        actor="b01-admin",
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


async def _pointer(dbSession: AsyncSession, code: str) -> int | None:
    row = (
        await dbSession.execute(
            select(BusinessObject.published_release_id).where(
                BusinessObject.code == code
            )
        )
    ).scalar_one()
    return row


async def _alembicSafe(dbSession: AsyncSession, url: str, *args: str) -> str:
    """跑 alembic 子命令，**先结束本 session 的事务**。

    ⚠️ 为什么必须先 rollback：SQLAlchemy 的 session 在第一次 ``execute`` 后**持有**
    一个未结束的事务 ⇒ PG 侧对被读过的表持 **ACCESS SHARE** 锁 ⇒
    alembic 子进程要拿 **ACCESS EXCLUSIVE**（ALTER TABLE DROP COLUMN）
    ⇒ **互相等待 ⇒ 死等**（本包首次跑测就撞了这个：迁移用例挂死）。

    ⇒ 每条 alembic 命令前先 ``rollback``，让锁释放、快照作废。
    """
    await dbSession.rollback()
    return _alembic(url, *args)


# ---------------------------------------------------------------------------
# 1. 迁移：0233 → 0234、可逆、无未授权写入
# ---------------------------------------------------------------------------


class TestB01Migration:
    """迁移 0234（发布指针）——真实 alembic 跑出来的库状态。"""

    async def test_head_is_0234_with_restrict_fk_and_index(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """候选 head = 0235（0235 在 0234 之上加多作用域覆盖表）；

        0234 的列仍须可空 / 无 server_default / FK RESTRICT + 索引（0235 不改 0234）。
        """
        head = (
            await dbSession.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar_one()
        assert head == _HEAD_REVISION, f"候选 head 应为 0235，实际 {head}"

        col = (
            await dbSession.execute(
                text(
                    "SELECT data_type, is_nullable, column_default "
                    "FROM information_schema.columns "
                    "WHERE table_name = 'business_object' "
                    "AND column_name = 'published_release_id'"
                )
            )
        ).first()
        assert col is not None, "0234 未建出 published_release_id 列"
        assert col[0] == "bigint"
        assert col[1] == "YES", "指针列必须可空（存量行 = 从未发布）"
        assert col[2] is None, "指针列不得有 server_default"

        fk = (
            await dbSession.execute(
                text(
                    "SELECT confdeltype FROM pg_constraint "
                    "WHERE conname = :name AND conrelid = 'business_object'::regclass"
                ),
                {"name": _FK_NAME},
            )
        ).first()
        assert fk is not None, f"FK {_FK_NAME} 不存在"
        confdeltype = fk[0].decode() if isinstance(fk[0], bytes) else str(fk[0])
        assert confdeltype == "r", f"FK 必须是 RESTRICT（实际 {confdeltype}）"

        idx = (
            await dbSession.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE tablename = 'business_object' AND indexname = :name"
                ),
                {"name": _INDEX_NAME},
            )
        ).first()
        assert idx is not None, f"索引 {_INDEX_NAME} 不存在"

    async def test_downgrade_to_0233_then_upgrade_is_lossless(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """0234 → 0233 → 0234：**行不丢**；指针值丢（派生数据，下次激活重写）。"""
        url = _pg_support.resolveTestDatabaseUrl()
        headerId = await _newHeaderClass(dbSession, "B01MigHeader")
        await _newObject(dbSession, code="B01MIG", headerClassId=headerId)

        try:
            await _alembicSafe(dbSession, url, "downgrade", _PREV_REVISION)

            col = (
                await dbSession.execute(
                    text(
                        "SELECT count(*) FROM information_schema.columns "
                        "WHERE table_name = 'business_object' "
                        "AND column_name = 'published_release_id'"
                    )
                )
            ).scalar_one()
            assert col == 0, "downgrade 到 0233 后指针列仍存在"

            rows = (
                await dbSession.execute(
                    text("SELECT count(*) FROM business_object WHERE code = 'B01MIG'")
                )
            ).scalar_one()
            assert rows == 1, "downgrade 丢了业务对象行"
        finally:
            await _alembicSafe(dbSession, url, "upgrade", "head")

        col = (
            await dbSession.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns "
                    "WHERE table_name = 'business_object' "
                    "AND column_name = 'published_release_id'"
                )
            )
        ).scalar_one()
        assert col == 1, "upgrade 回 head 后指针列缺失"
        pointer = await _pointer(dbSession, "B01MIG")
        assert pointer is None, "指针是派生数据：重新 upgrade 后应为 NULL"
        # 已有数据在迁移往返后仍可读（走 HTTP 读模型）。
        row = (await _rows(client))["B01MIG"]
        assert row["publishStatus"] is None
        assert row["publishedReleaseId"] is None

    async def test_migration_writes_no_rows(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**无未授权写入**：迁移前后行数不变，且存量行指针恒 NULL（不回填）。"""
        url = _pg_support.resolveTestDatabaseUrl()
        headerId = await _newHeaderClass(dbSession, "B01NoWriteHeader")
        await _newObject(dbSession, code="B01NOWRITE", headerClassId=headerId)

        before = (
            await dbSession.execute(
                text(
                    "SELECT count(*), count(published_release_id) "
                    "FROM business_object"
                )
            )
        ).first()
        assert before[1] == 0, "迁移前不应有指针"

        try:
            await _alembicSafe(dbSession, url, "downgrade", _PREV_REVISION)
            await _alembicSafe(dbSession, url, "upgrade", "head")
        finally:
            await _alembicSafe(dbSession, url, "upgrade", "head")

        after = (
            await dbSession.execute(
                text(
                    "SELECT count(*), count(published_release_id) "
                    "FROM business_object"
                )
            )
        ).first()
        assert after[0] == before[0], f"迁移改动了行数：{before[0]} → {after[0]}"
        assert after[1] == 0, "迁移**回填**了发布指针（禁止：存量 = 未知）"


# ---------------------------------------------------------------------------
# 2. 发布状态矩阵
# ---------------------------------------------------------------------------


class TestB01PublishStatusMatrix:
    """发布指针 → 对外状态（映射表见 ``app/services/business_object_publish.py``）。"""

    async def test_no_pointer_is_unknown(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """无指针 ⇒ **未知**（null）：不是「已发布」，也不是「未发布」。"""
        await _seedObjects(dbSession, {_OBJ_A})

        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] is None
        assert row["publishedReleaseId"] is None
        assert row["publishedReleaseVersion"] is None

    async def test_active_release_derives_published(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """ACTIVE ⇒ PUBLISHED（写指针与状态迁移同一事务）。"""
        await _seedObjects(dbSession, {_OBJ_A})
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-active",
            codes={_OBJ_A},
        )

        assert await _pointer(dbSession, _OBJ_A) == releaseId
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "PUBLISHED"
        assert row["publishedReleaseId"] == releaseId
        assert row["publishedReleaseVersion"] == "2026.12.29-b01-active"

    async def test_archived_release_derives_archived(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """发布被归档 ⇒ ARCHIVED（**不会**继续显示「已发布」）。"""
        await _seedObjects(dbSession, {_OBJ_A})
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-arch",
            codes={_OBJ_A},
        )

        resp = await client.post(
            f"{_SEMANTIC_RELEASES_PATH}/{releaseId}/archive", headers=_ADMIN_HEADERS
        )
        assert resp.status_code == 200, resp.text

        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "ARCHIVED"
        assert row["publishedReleaseId"] == releaseId, "归档不丢指针"

    async def test_validated_pointer_derives_pending(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指针指向 VALIDATED 发布 ⇒ PENDING（映射表**不新造**生命周期）。"""
        await _seedObjects(dbSession, {_OBJ_A})
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-val",
            codes={_OBJ_A},
        )
        await dbSession.execute(
            text("UPDATE semantic_release SET status = 'VALIDATED' WHERE id = :rid"),
            {"rid": releaseId},
        )
        await dbSession.commit()

        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "PENDING"
        assert row["publishedReleaseId"] == releaseId

    async def test_draft_pointer_derives_draft(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指针指向 DRAFT 发布 ⇒ DRAFT。"""
        await _seedObjects(dbSession, {_OBJ_A})
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-draft",
            codes={_OBJ_A},
        )
        await dbSession.execute(
            text("UPDATE semantic_release SET status = 'DRAFT' WHERE id = :rid"),
            {"rid": releaseId},
        )
        await dbSession.commit()

        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "DRAFT"

    async def test_rollback_copy_repoints_to_the_copy(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**回滚是副本式**：指针指向**新副本**，历史行不复活。"""
        await _seedObjects(dbSession, {_OBJ_A})
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-rb1",
            codes={_OBJ_A},
        )

        resp = await client.post(
            f"{_SEMANTIC_RELEASES_PATH}/{releaseId}/archive", headers=_ADMIN_HEADERS
        )
        assert resp.status_code == 200, resp.text
        assert (await _rows(client))[_OBJ_A]["publishStatus"] == "ARCHIVED"

        resp = await client.post(
            f"{_SEMANTIC_RELEASES_PATH}/{releaseId}/rollback",
            headers=_ADMIN_HEADERS,
            json={"version": "2026.12.29-b01-rb2"},
        )
        assert resp.status_code == 200, resp.text
        copyId = resp.json()["release"]["id"]
        assert copyId != releaseId, "回滚必须是**新副本**，不得复活历史行"
        oldStatus = (
            await dbSession.execute(
                text("SELECT status FROM semantic_release WHERE id = :rid"),
                {"rid": releaseId},
            )
        ).scalar_one()
        assert oldStatus == "ARCHIVED", "历史行必须保持 ARCHIVED（不得复活）"

        assert await _pointer(dbSession, _OBJ_A) == copyId, "指针应指向回滚副本"
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "PUBLISHED"
        assert row["publishedReleaseId"] == copyId
        assert row["publishedReleaseVersion"] == "2026.12.29-b01-rb2"

    async def test_object_dropped_from_next_release_keeps_old_pointer(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**先后归档**：新版不再覆盖的对象保留旧指针 ⇒ 派生「已归档」。"""
        await _seedObjects(dbSession, {_OBJ_A, _OBJ_B})
        firstId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-su1",
            codes={_OBJ_A, _OBJ_B},
        )

        secondId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-su2",
            codes={_OBJ_A},
        )
        assert secondId != firstId

        rows = await _rows(client)
        assert rows[_OBJ_A]["publishStatus"] == "PUBLISHED"
        assert rows[_OBJ_A]["publishedReleaseId"] == secondId
        assert rows[_OBJ_B]["publishStatus"] == "ARCHIVED", (
            "旧版对象保留旧指针；旧版已归档 ⇒ 应派生「已归档」"
        )
        assert rows[_OBJ_B]["publishedReleaseId"] == firstId

    async def test_domain_and_global_overlap_keeps_last_writer(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**域 / 全局交叠**（0235 修复后）：归档域发布**不得**误报全局失效。

        ⚠️ 修复前（单指针 0234）：域发布归档后对象显示 ARCHIVED，
        **尽管全局发布仍 ACTIVE 且覆盖它** ⇒ 错误投影（D-B01-01）。
        0235 起按 (对象, 发布) 记覆盖关系 ⇒ 读侧「任一 ACTIVE ⇒ PUBLISHED」。
        """
        await _seedObjects(dbSession, {_OBJ_A})

        globalId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-gl",
            codes={_OBJ_A},
        )
        domainId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-dom",
            codes={_OBJ_A},
            domainCode="PROCUREMENT",
        )
        assert domainId != globalId

        # 两个作用域各自 ACTIVE（互不归档）。
        statuses = (
            await dbSession.execute(
                text("SELECT id, status, domain_code FROM semantic_release")
            )
        ).all()
        byId = {row[0]: (row[1], row[2]) for row in statuses}
        assert byId[globalId][0] == "ACTIVE", "全局发布应仍 ACTIVE"
        assert byId[domainId][0] == "ACTIVE", "域发布应仍 ACTIVE"

        # 单指针 ⇒ 后写者赢（域发布后激活）。
        assert await _pointer(dbSession, _OBJ_A) == domainId
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "PUBLISHED"

        # 归档后写者（域发布）⇒ **全局发布仍 ACTIVE 且覆盖该对象**
        # ⇒ 0235 起必须仍是 PUBLISHED（修复前误报 ARCHIVED）。
        resp = await client.post(
            f"{_SEMANTIC_RELEASES_PATH}/{domainId}/archive", headers=_ADMIN_HEADERS
        )
        assert resp.status_code == 200, resp.text
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "PUBLISHED", (
            "域发布归档后全局发布仍 ACTIVE 覆盖该对象 ⇒ 必须是「已发布」"
            "（修复前单指针误报 ARCHIVED）"
        )
        assert byId[globalId][0] == "ACTIVE"

        # 再归档全局发布 ⇒ 两个作用域都无 ACTIVE ⇒ 才派生「已归档」。
        resp = await client.post(
            f"{_SEMANTIC_RELEASES_PATH}/{globalId}/archive", headers=_ADMIN_HEADERS
        )
        assert resp.status_code == 200, resp.text
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] == "ARCHIVED", (
            "全局与域都已归档 ⇒ 无任何 ACTIVE 覆盖 ⇒ 应派生「已归档」"
        )

    async def test_legacy_row_is_not_inferred_from_manifest(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**存量行（B03-6 历史缺失）**：指针恒 NULL ⇒ 不得从 manifest 成员关系推断。

        忠实复现：迁移前就已发布的对象（迁移**不回填**）⇒ 指针 NULL，
        但它**确实**在某条 ACTIVE 发布的 manifest 里 ⇒ 读模型必须仍报「未知」。
        """
        url = _pg_support.resolveTestDatabaseUrl()
        manifest = _manifestFor({_OBJ_A})
        legacyId = None
        try:
            await _alembicSafe(dbSession, url, "downgrade", _PREV_REVISION)
            # 0233 没有指针列 ⇒ 只能按「迁移前」的库状态造数。
            await dbSession.execute(
                text(
                    "INSERT INTO business_object "
                    "(code, name, primary_domain_id, created_time, updated_time) "
                    "VALUES (:code, '存量对象', 'PROCUREMENT', now(), now())"
                ),
                {"code": _OBJ_A},
            )
            legacyId = (
                await dbSession.execute(
                    text(
                        "INSERT INTO semantic_release "
                        "(version, status, domain_code, schema_version, manifest_json, "
                        " manifest_hash, created_time, updated_time) "
                        "VALUES ('2026.12.29-b01-legacy', 'ACTIVE', NULL, :sv, "
                        " :manifest, :hash, now(), now()) RETURNING id"
                    ),
                    {
                        "sv": manifest["schemaVersion"],
                        "manifest": json.dumps(manifest, ensure_ascii=False),
                        "hash": "b" * 64,
                    },
                )
            ).scalar_one()
            await dbSession.commit()
        finally:
            await _alembicSafe(dbSession, url, "upgrade", "head")

        # raw INSERT 绕过了注册表 ⇒ 升级后补登记（否则响应模型按注册表校验会 422）。
        await businessObjectRegistry.reloadOne(dbSession, _OBJ_A)

        # 迁移**没有**回填存量行 ⇒ 指针仍 NULL。
        assert await _pointer(dbSession, _OBJ_A) is None

        # 前置：该对象的**主域是启用的** ⇒ 「enabled」**不得**被推断成「已发布」。
        domainEnabled = (
            await dbSession.execute(
                text("SELECT enabled FROM data_domain WHERE code = 'PROCUREMENT'")
            )
        ).scalar_one()
        assert domainEnabled is True, "前置：主域应处于启用状态"

        # 发布确实是 ACTIVE 且对象**确实**在其 manifest 里。
        release = (
            await dbSession.execute(
                select(SemanticRelease).where(SemanticRelease.id == legacyId)
            )
        ).scalar_one()
        assert release.status == "ACTIVE"
        assert any(
            bo["code"] == _OBJ_A
            for bo in release.manifest_json.get("businessObjects", [])
        ), "前置：本用例要求对象**在**该发布的 manifest 里"

        # 读模型：**未知**，不得推断成「已发布」。
        row = (await _rows(client))[_OBJ_A]
        assert row["publishStatus"] is None, (
            "读侧从 manifest 成员关系推断了「已发布」⇒ 违反「绝不从 manifest 推导」"
        )
        assert row["publishedReleaseId"] is None
        assert row["publishedReleaseVersion"] is None


# ---------------------------------------------------------------------------
# 3. 责任字段矩阵
# ---------------------------------------------------------------------------


class TestB01ResponsibilityMatrix:
    """责任归属：部门与人**各自独立**；缺失各自明确；禁止伪造人名。"""

    async def test_department_only_does_not_fake_a_responsible_user(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**只维护部门** ⇒ 责任人两项必须为空（不得拿部门冒充责任人）。"""
        dbSession.add(Organization(code=_DEPT_CODE, name=_DEPT_NAME))
        await dbSession.commit()
        headerId = await _newHeaderClass(
            dbSession, "B01DeptOnly", department=_DEPT_CODE
        )
        await _newObject(dbSession, code="B01DEPTONLY", headerClassId=headerId)

        row = (await _rows(client))["B01DEPTONLY"]
        assert row["responsibleDepartment"] == _DEPT_CODE
        assert row["responsibleDepartmentName"] == _DEPT_NAME
        assert row["responsibleUser"] is None, "只维护部门时不得编造责任人"
        assert row["responsibleUserName"] is None, "只维护部门时不得编造责任人显示名"

    async def test_user_only_leaves_department_null(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**只维护责任人** ⇒ 部门两项为空（两个维度各自独立）。"""
        dbSession.add(
            User(
                username=_OWNER_USERNAME,
                display_name=_OWNER_DISPLAY,
                enabled=True,
                must_change_password=False,
            )
        )
        await dbSession.commit()
        headerId = await _newHeaderClass(
            dbSession, "B01UserOnly", user=_OWNER_USERNAME
        )
        await _newObject(dbSession, code="B01USERONLY", headerClassId=headerId)

        row = (await _rows(client))["B01USERONLY"]
        assert row["responsibleUser"] == _OWNER_USERNAME
        assert row["responsibleUserName"] == _OWNER_DISPLAY
        assert row["responsibleDepartment"] is None
        assert row["responsibleDepartmentName"] is None

    async def test_unresolvable_department_keeps_code_and_null_name(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """部门标识解析不到组织 ⇒ 标识保留、显示名为空（未建立关联 = 未填）。"""
        headerId = await _newHeaderClass(
            dbSession, "B01MissingDept", department=_MISSING_DEPT
        )
        await _newObject(dbSession, code="B01MISSDEPT", headerClassId=headerId)

        row = (await _rows(client))["B01MISSDEPT"]
        assert row["responsibleDepartment"] == _MISSING_DEPT
        assert row["responsibleDepartmentName"] is None
        assert row["responsibleUser"] is None
        assert row["responsibleUserName"] is None

    async def test_unresolvable_user_keeps_username_and_null_name(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """责任人标识解析不到用户 ⇒ 标识保留、显示名为空（**禁止伪造人名**）。"""
        headerId = await _newHeaderClass(
            dbSession, "B01MissingUser", user=_MISSING_USER
        )
        await _newObject(dbSession, code="B01MISSUSER", headerClassId=headerId)

        row = (await _rows(client))["B01MISSUSER"]
        assert row["responsibleUser"] == _MISSING_USER
        assert row["responsibleUserName"] is None, "查不到用户时不得编造显示名"
        assert row["responsibleDepartment"] is None
        assert row["responsibleDepartmentName"] is None

    async def test_acl_owner_is_not_exposed_as_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """``object_owner`` 是 **ACL 归属**，不得当作责任人下发。"""
        headerId = await _newHeaderClass(
            dbSession,
            "B01AclOwner",
            department=_DEPT_CODE,
            objectOwner="B01_ACL_OWNER_SECRET",
        )
        await _newObject(dbSession, code="B01OBJ04", headerClassId=headerId)

        resp = await client.get(_BUSINESS_OBJECT_PATH)
        assert resp.status_code == 200, resp.text
        assert "B01_ACL_OWNER_SECRET" not in resp.text, "ACL 归属列泄露了"
        row = (await _rows(client))["B01OBJ04"]
        assert row["responsibleDepartment"] == _DEPT_CODE
        assert row["responsibleUser"] is None

    async def test_missing_header_class_is_all_null(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """头表类缺失 ⇒ 四项皆空（空值可辨识）。"""
        await _newObject(dbSession, code="B01NOHEADER", headerClassId=None)

        row = (await _rows(client))["B01NOHEADER"]
        assert row["responsibleDepartment"] is None
        assert row["responsibleDepartmentName"] is None
        assert row["responsibleUser"] is None
        assert row["responsibleUserName"] is None


# ---------------------------------------------------------------------------
# 4. 批读：发布指针 ≤ 1 次专用批查询
# ---------------------------------------------------------------------------


class TestB01BatchReads:
    """禁止逐条取数：读发布指针的 SQL 数与对象数无关。"""

    async def test_publish_pointer_batch_read_is_at_most_one_query(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """列表读发布指针 ⇒ **恰好 1 次**专用批查询（读 ``semantic_release``），与对象数无关。

        ⚠️ 必须**先给对象写上真实指针**再度量：全 NULL 时 ``resolvePublishInfos`` 提前返回、
        一条 SQL 都不发 ⇒ 只量到 0 次，证明不了「有指针时也不逐条取数」。
        """
        releaseId = await _ensureActiveRelease(dbSession, "2026.12.29-b01-batch")
        publishQueryCounts: list[int] = []
        for total in (6, 24):
            await _ensureObjectCount(dbSession, total)
            await _assignPointerToAllObjects(dbSession, releaseId)
            engine = dbModule.getEngine()
            seen: list[str] = []

            def _record(
                conn, cursor, statement, params, context, executemany, _seen=seen
            ):
                _seen.append(" ".join(statement.split()))

            event.listen(engine.sync_engine, "before_cursor_execute", _record)
            try:
                resp = await client.get(_BUSINESS_OBJECT_PATH)
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", _record)
            assert resp.status_code == 200, resp.text
            rows = resp.json()
            assert len(rows) >= total
            assert all(row["publishStatus"] == "PUBLISHED" for row in rows), (
                "前置：所有对象有指针且指向 ACTIVE 发布 ⇒ 应派生 PUBLISHED"
            )
            pointerQueries = [
                statement
                for statement in seen
                if "semantic_release" in statement and statement.upper().startswith("SELECT")
            ]
            publishQueryCounts.append(len(pointerQueries))

        print(
            f"\n[B01 发布指针批读] 读 semantic_release 的 SELECT 次数："
            f"6 对象={publishQueryCounts[0]} / 24 对象={publishQueryCounts[1]}"
        )
        assert publishQueryCounts[0] == 1, (
            f"列表读发布指针应恰好 1 次批查询，实际 {publishQueryCounts[0]}"
        )
        assert publishQueryCounts[0] == publishQueryCounts[1], (
            f"发布指针装配疑似逐条取数：{publishQueryCounts}"
        )


async def _ensureObjectCount(dbSession: AsyncSession, total: int) -> None:
    """把业务对象补到 total 个（每个对象一个独立头表类）。"""
    existing = (
        await dbSession.execute(select(BusinessObject.code))
    ).scalars().all()
    missing = total - len(existing)
    if missing <= 0:
        return
    offset = len(existing)
    for i in range(offset, offset + missing):
        cls = OntologyClass(
            class_name=f"B01Bulk{i}",
            created_by="b01",
            version=1,
        )
        dbSession.add(cls)
        await dbSession.flush()
        dbSession.add(
            BusinessObject(
                code=f"B01BULK{i:03d}",
                name=f"批量对象{i}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
            )
        )
        await dbSession.flush()
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)


async def _ensureActiveRelease(dbSession: AsyncSession, version: str) -> int:
    """造一条 ACTIVE 发布（只作指针目标，不参与断言）。"""
    existing = (
        await dbSession.execute(
            select(SemanticRelease.id).where(SemanticRelease.version == version)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return int(existing)
    release = SemanticRelease(
        version=version,
        status="ACTIVE",
        domain_code=None,
        schema_version=SCHEMA_VERSION,
        manifest_json={"businessObjects": []},
        manifest_hash="c" * 64,
    )
    dbSession.add(release)
    await dbSession.commit()
    await dbSession.refresh(release)
    return int(release.id)


async def _assignPointerToAllObjects(dbSession: AsyncSession, releaseId: int) -> None:
    """把全部业务对象的发布指针指向给定发布（批读前置造数）。"""
    await dbSession.execute(
        text("UPDATE business_object SET published_release_id = :rid"),
        {"rid": releaseId},
    )
    await dbSession.commit()


# ---------------------------------------------------------------------------
# 5. 权限负例
# ---------------------------------------------------------------------------


class TestB01PermissionNegatives:
    """不可见对象不得经新字段泄露受限元数据。"""

    async def test_invisible_object_leaks_nothing(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        from app.domain.enums import DataSourceType
        from app.domain.models import DataSource

        headerId = await _newHeaderClass(
            dbSession,
            "B01Restricted",
            department=_DEPT_CODE,
            user=_OWNER_USERNAME,
        )
        await _newObject(dbSession, code="B01RESTRICTED", headerClassId=headerId)
        releaseId = await _publish(
            dbSession,
            client,
            version="2026.12.29-b01-restricted",
            codes={_OBJ_A},
        )
        # 让受限对象本身带上发布指针（详情 403 时连发布元数据也不得泄露）。
        await dbSession.execute(
            text(
                "UPDATE business_object SET published_release_id = :rid "
                "WHERE code = 'B01RESTRICTED'"
            ),
            {"rid": releaseId},
        )
        await dbSession.commit()

        dbSession.add(
            User(
                username="b01_nobody",
                display_name="B01 无权账号",
                enabled=True,
                must_change_password=False,
            )
        )
        dbSession.add(
            DataSource(
                name="B01_DS",
                type=DataSourceType.ORACLE,
                host="unused.invalid",
                port=1521,
                database_name="B01DB",
                username="APPUSER",
                password_encrypted="placeholder-not-used",
                is_active=True,
            )
        )
        await dbSession.commit()

        headers = {"X-User-Id": "b01_nobody"}
        resp = await client.get(_BUSINESS_OBJECT_PATH, headers=headers)
        assert resp.status_code == 200, resp.text
        codes = [row["code"] for row in resp.json()]
        assert "B01RESTRICTED" not in codes

        resp2 = await client.get(
            f"{_BUSINESS_OBJECT_PATH}/B01RESTRICTED", headers=headers
        )
        assert resp2.status_code == 403, resp2.text
        for leaked in (
            "B01RESTRICTED",
            _DEPT_CODE,
            _OWNER_USERNAME,
            "2026.12.29-b01-restricted",
            str(releaseId),
        ):
            assert leaked not in resp2.text, f"403 响应泄漏了受限元数据: {leaked}"
