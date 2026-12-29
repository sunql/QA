"""业务对象**发布指针**接口契约与写路径测试（UI-B03 · V1.3 · 迁移 0234）。

真实 PostgreSQL + 完整 API 链路（仓库硬规则：禁止 sqlite 内存库、禁止直调 service 绕过 API）。

覆盖：
- **写路径**：语义发布激活（``activate``）把该发布覆盖的业务对象的发布指针写上
  ⇒ 读模型派生「已发布」；指针为空 ⇒ 「未知」（不回落成「已发布」）；
- 归档后的指针 ⇒ 派生「已归档」（不会被误标成「已发布」）；
- 未知状态字面量 ⇒ 未知保持未知；
- **不可见对象不得经新字段泄露受限元数据**；
- **禁止逐条取数**：列表 SQL 数与对象数无关。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import BusinessObject, OntologyClass
from app.domain.semantic_release_models import SemanticRelease
from app.infrastructure import database as dbModule
from app.services.business_object_registry import businessObjectRegistry
from app.services.semantic_release_service import semanticReleaseService

pytestmark = pytest.mark.asyncio


async def _newHeaderClass(dbSession: AsyncSession, name: str) -> int:
    cls = OntologyClass(class_name=name, created_by="test-b03-pub", version=1)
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
        )
    )
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, code)


async def _rows(client: AsyncClient) -> dict:
    resp = await client.get("/api/v1/business-objects")
    assert resp.status_code == 200, resp.text
    return {row["code"]: row for row in resp.json()}


class TestPublishPointerWritePath:
    """写路径：发布激活 ⇒ 发布指针落库。"""

    async def test_activation_writes_the_publish_pointer(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        headerId = await _newHeaderClass(dbSession, "B03PubClass")
        await _newObject(dbSession, code="B03PUB", headerClassId=headerId)

        draft = (
            await semanticReleaseService.createDraft(
                dbSession, version="2026.12.29-b03-pub-1", actor="tester"
            )
        ).release
        await semanticReleaseService.markValidated(
            dbSession, draft.id, actor="tester"
        )
        await semanticReleaseService.activate(
            dbSession, draft.id, actor="tester"
        )

        row = (
            await dbSession.execute(
                select(BusinessObject).where(BusinessObject.code == "B03PUB")
            )
        ).scalar_one()
        assert row.published_release_id == draft.id

        apiRow = (await _rows(client))["B03PUB"]
        assert apiRow["publishStatus"] == "PUBLISHED"
        assert apiRow["publishedReleaseId"] == draft.id
        assert apiRow["publishedReleaseVersion"] == "2026.12.29-b03-pub-1"

    async def test_detail_endpoint_carries_the_same_publish_info(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        headerId = await _newHeaderClass(dbSession, "B03PubDetail")
        await _newObject(dbSession, code="B03PUBDETAIL", headerClassId=headerId)

        draft = (
            await semanticReleaseService.createDraft(
                dbSession, version="2026.12.29-b03-pub-2", actor="tester"
            )
        ).release
        await semanticReleaseService.markValidated(
            dbSession, draft.id, actor="tester"
        )
        await semanticReleaseService.activate(
            dbSession, draft.id, actor="tester"
        )

        resp = await client.get("/api/v1/business-objects/B03PUBDETAIL")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["publishStatus"] == "PUBLISHED"
        assert body["publishedReleaseId"] == draft.id
        assert body["publishedReleaseVersion"] == "2026.12.29-b03-pub-2"

    async def test_archived_release_derives_archived_not_published(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """发布被归档 ⇒ 派生「已归档」（**不会**继续显示「已发布」）。"""
        headerId = await _newHeaderClass(dbSession, "B03PubArchived")
        await _newObject(dbSession, code="B03PUBARCH", headerClassId=headerId)

        draft = (
            await semanticReleaseService.createDraft(
                dbSession, version="2026.12.29-b03-pub-3", actor="tester"
            )
        ).release
        await semanticReleaseService.markValidated(
            dbSession, draft.id, actor="tester"
        )
        await semanticReleaseService.activate(
            dbSession, draft.id, actor="tester"
        )
        assert (await _rows(client))["B03PUBARCH"]["publishStatus"] == "PUBLISHED"

        await semanticReleaseService.archive(
            dbSession, draft.id, actor="tester"
        )
        row = (await _rows(client))["B03PUBARCH"]
        assert row["publishStatus"] == "ARCHIVED"
        # 指针仍在（指向那条已归档的发布）⇒ 归档不丢证据
        assert row["publishedReleaseId"] == draft.id


class TestPublishStatusDerivation:
    """读模型：指针 → 状态。"""

    async def test_pointer_absent_is_unknown(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指针为空 ⇒ 未知（NULL = 从未发布；**不是**「未发布」也不是「已发布」）。"""
        headerId = await _newHeaderClass(dbSession, "B03PubNone")
        await _newObject(dbSession, code="B03PUBNONE", headerClassId=headerId)

        row = (await _rows(client))["B03PUBNONE"]
        assert row["publishStatus"] is None
        assert row["publishedReleaseId"] is None
        assert row["publishedReleaseVersion"] is None

    async def test_draft_release_pointer_derives_draft(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """指针指向草稿态发布 ⇒ 派生「草稿」（映射表**不新造**生命周期）。"""
        headerId = await _newHeaderClass(dbSession, "B03PubWeird")
        await _newObject(dbSession, code="B03PUBWEIRD", headerClassId=headerId)
        release = SemanticRelease(
            version="2026.12.29-b03-weird",
            status="DRAFT",
            schema_version="2",
            manifest_json={},
            manifest_hash="0" * 64,
        )
        dbSession.add(release)
        await dbSession.commit()
        await dbSession.refresh(release)
        await dbSession.execute(
            text("UPDATE business_object SET published_release_id = :rid "
                 "WHERE code = 'B03PUBWEIRD'"),
            {"rid": release.id},
        )
        await dbSession.commit()

        row = (await _rows(client))["B03PUBWEIRD"]
        assert row["publishStatus"] == "DRAFT"
        assert row["publishedReleaseId"] == release.id

    async def test_database_rejects_unknown_release_status(
        self, dbSession: AsyncSession
    ) -> None:
        """库侧 CHECK 挡住未知发布状态 ⇒ 「未知」状态**存不进库**。

        ⇒ 读模型遇到未知状态只可能是历史脏数据或绕过 ORM 的直写 ⇒
        读侧一律按「未知」处理（见单测 ``derivePublishStatus``）。
        """
        from sqlalchemy.exc import IntegrityError

        release = SemanticRelease(
            version="2026.12.29-b03-badstatus",
            status="SOMETHING_NEW",
            schema_version="2",
            manifest_json={},
            manifest_hash="0" * 64,
        )
        dbSession.add(release)
        with pytest.raises(IntegrityError):
            await dbSession.commit()
        await dbSession.rollback()

    async def test_publish_info_does_not_affect_responsibility(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        """**空责任不得覆盖已发布**：已发布但无责任 ⇒ 状态仍是「已发布」。"""
        headerId = await _newHeaderClass(dbSession, "B03PubNoOwner")
        await _newObject(dbSession, code="B03PUBNOOWNER", headerClassId=headerId)
        draft = (
            await semanticReleaseService.createDraft(
                dbSession, version="2026.12.29-b03-pub-4", actor="tester"
            )
        ).release
        await semanticReleaseService.markValidated(
            dbSession, draft.id, actor="tester"
        )
        await semanticReleaseService.activate(
            dbSession, draft.id, actor="tester"
        )

        row = (await _rows(client))["B03PUBNOOWNER"]
        assert row["publishStatus"] == "PUBLISHED"
        assert row["responsibleDepartment"] is None
        assert row["responsibleUser"] is None
        assert row["responsibleUserName"] is None


class TestPublishScope:
    """权限口径：不可见对象不得经新字段泄露受限元数据。"""

    async def test_invisible_object_does_not_leak_publish_info(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        from app.domain.enums import DataSourceType
        from app.domain.models import DataSource
        from app.models.rbac import User

        headerId = await _newHeaderClass(dbSession, "B03PubRestricted")
        await _newObject(dbSession, code="B03PUBRESTRICTED", headerClassId=headerId)
        draft = (
            await semanticReleaseService.createDraft(
                dbSession, version="2026.12.29-b03-pub-5", actor="tester"
            )
        ).release
        await semanticReleaseService.markValidated(
            dbSession, draft.id, actor="tester"
        )
        await semanticReleaseService.activate(
            dbSession, draft.id, actor="tester"
        )

        dbSession.add(
            User(
                username="b03_pub_nobody",
                display_name="B03 发布无权账号",
                enabled=True,
                must_change_password=False,
            )
        )
        dbSession.add(
            DataSource(
                name="B03_PUB_DS",
                type=DataSourceType.ORACLE,
                host="unused.invalid",
                port=1521,
                database_name="B03PUBDB",
                username="APPUSER",
                password_encrypted="placeholder-not-used",
                is_active=True,
            )
        )
        await dbSession.commit()

        headers = {"X-User-Id": "b03_pub_nobody"}
        resp = await client.get("/api/v1/business-objects", headers=headers)
        assert resp.status_code == 200, resp.text
        codes = [row["code"] for row in resp.json()]
        assert "B03PUBRESTRICTED" not in codes
        assert "2026.12.29-b03-pub-5" not in resp.text

        resp2 = await client.get(
            "/api/v1/business-objects/B03PUBRESTRICTED", headers=headers
        )
        assert resp2.status_code == 403, resp2.text
        for leaked in ("B03PUBRESTRICTED", "2026.12.29-b03-pub-5", str(draft.id)):
            assert leaked not in resp2.text, f"403 响应泄漏了受限元数据: {leaked}"


class TestPublishBatch:
    """禁止逐条取数：列表 SQL 数与对象数无关。"""

    async def test_query_count_is_constant_across_object_counts(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        counts: list[int] = []
        for total in (10, 30):
            await _ensureObjectCount(dbSession, total)
            engine = dbModule.getEngine()
            seen: list[str] = []

            def _record(conn, cursor, statement, params, context, executemany):
                seen.append(" ".join(statement.split()))

            event.listen(engine.sync_engine, "before_cursor_execute", _record)
            try:
                resp = await client.get("/api/v1/business-objects")
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", _record)
            assert resp.status_code == 200, resp.text
            counts.append(len(seen))
        print(f"\n[UI-B03 发布指针] 列表 SQL 数：10 对象={counts[0]} / 30 对象={counts[1]}")
        assert counts[0] == counts[1], (
            f"发布指针装配疑似逐条取数：{counts[0]} != {counts[1]}"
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
            class_name=f"B03PUBBULK{i}",
            created_by="b03",
            version=1,
        )
        dbSession.add(cls)
        await dbSession.flush()
        dbSession.add(
            BusinessObject(
                code=f"B03PUBBULK{i:03d}",
                name=f"批量对象{i}",
                header_class_id=cls.id,
                primary_domain_id="PROCUREMENT",
            )
        )
        await dbSession.flush()
    await dbSession.commit()
    businessObjectRegistry.invalidate()
    await businessObjectRegistry.warmUp(dbSession)
