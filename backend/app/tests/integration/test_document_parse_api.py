"""批 2a：blocks / runs / review API（真实 PG + 完整 API 链路）。

覆盖 brief 的 9 个验收用例：

1. GET blocks 缺省 = 最新 READY run、block_no 升序、字段集 camelCase；
2. GET blocks 分页：limit=2 ⇒ nextCursor；cursor 续传无重叠；runId 指定非默认 run；
3. GET blocks 过滤：page=6、blockType=text；run 不存在 ⇒ 404；
4. GET runs：run_no 降序、supersedesId/createdAt 在；
5. POST review CONFIRM：review_status=CONFIRMED、revision 不变、text 不变、
   reviewed_by/at 落；
6. POST review CORRECT：text 更新、original_text 不变、revision+1、CORRECTED、
   审计行存在；
7. POST review CAS：expectedRevision 过期 ⇒ 409；
8. 非 admin review ⇒ 403；无密级权限 GET ⇒ 403；catalog/version 不存在 ⇒ 404；
9. review 请求体校验：action 非法 ⇒ 422；CORRECT 无 correctedText ⇒ 422；
   缺 expectedRevision ⇒ 422。

外加：无 READY 且未指定 runId ⇒ 404；version 属于别的 catalog ⇒ 404。
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
_BUCKET = "qa-knowledge-sources"
_PATH = "/api/v1/documents"

ADMIN = {"X-User-Id": "doc-parse-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "doc-parse-viewer", "X-User-Roles": "viewer"}


# ---------------------------------------------------------------------------
# 造数辅助（ORM 直插，照 test_document_versions_api.py 的 helper 模式）
# ---------------------------------------------------------------------------


async def _seedCatalog(
    db: AsyncSession, *, securityLevel: str = "L1"
) -> int:
    from app.domain.models import DocumentCatalog

    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="parse-sample.docx",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.docx",
        mime_type=_DOCX_MIME,
        file_size=4096,
    )
    db.add(catalog)
    await db.flush()
    await db.commit()
    return catalog.id


async def _seedVersion(
    db: AsyncSession,
    catalogId: int,
    *,
    versionNo: int = 1,
    status: str = "PUBLISHED",
) -> int:
    from app.domain.document_pipeline_models import DocumentVersion

    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=versionNo,
        version_label=f"v{versionNo}.0",
        source_key=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.docx",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
        mime_type=_DOCX_MIME,
        file_size=4096,
        created_by="seed-user",
        status=status,
    )
    db.add(version)
    await db.flush()
    await db.commit()
    return version.id


async def _seedRun(
    db: AsyncSession,
    versionId: int,
    *,
    runNo: int = 1,
    qualityStatus: str = "READY",
    supersedesId: int | None = None,
    blockCount: int | None = None,
    pageCount: int | None = None,
) -> int:
    from app.domain.document_pipeline_models import DocumentParseRun

    run = DocumentParseRun(
        version_id=versionId,
        run_no=runNo,
        parser_name="docx-text",
        parser_config_hash=uuid.uuid4().hex,
        schema_version=1,
        block_count=blockCount,
        page_count=pageCount,
        quality_status=qualityStatus,
        supersedes_id=supersedesId,
    )
    db.add(run)
    await db.flush()
    await db.commit()
    return run.id


async def _seedBlock(
    db: AsyncSession,
    runId: int,
    *,
    runNo: int = 1,
    blockNo: int,
    blockId: str | None = None,
    text: str | None = None,
    locator: dict | None = None,
    sectionPath: list | None = None,
    revision: int = 0,
    reviewStatus: str = "AUTO",
) -> int:
    from app.domain.document_pipeline_models import DocumentBlock

    block = DocumentBlock(
        parse_run_id=runId,
        block_no=blockNo,
        block_id=blockId or f"b_{runNo}_{blockNo:04d}",
        block_type="text",
        text=text or f"block-{blockNo}",
        original_text=text or f"block-{blockNo}",
        locator=locator,
        section_path=sectionPath,
        revision=revision,
        review_status=reviewStatus,
    )
    db.add(block)
    await db.flush()
    await db.commit()
    return block.id


async def _seedScenario(
    db: AsyncSession, *, securityLevel: str = "L1"
) -> tuple[int, int, int, list[int]]:
    """目录 + PUBLISHED 版本 + 一个 READY run + 3 块（block_no 1..3）。

    返回 (catalogId, versionId, runId, [blockIds])。
    """
    catalogId = await _seedCatalog(db, securityLevel=securityLevel)
    versionId = await _seedVersion(db, catalogId)
    runId = await _seedRun(db, versionId, runNo=1, blockCount=3, pageCount=6)
    blockIds = [
        await _seedBlock(
            db,
            runId,
            runNo=1,
            blockNo=no,
            locator={"page": 6 if no == 2 else 7, "paragraph": no},
            sectionPath=["第一章", f"{no}.1"],
        )
        for no in (1, 2, 3)
    ]
    return catalogId, versionId, runId, blockIds


async def _getBlocks(
    client: AsyncClient,
    catalogId: int,
    versionId: int,
    *,
    headers: dict[str, str] | None = None,
    **params: object,
):
    return await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/blocks",
        params=params,
        headers=headers if headers is not None else ADMIN,
    )


async def _getRuns(
    client: AsyncClient,
    catalogId: int,
    versionId: int,
    *,
    headers: dict[str, str] | None = None,
):
    return await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/runs",
        headers=headers if headers is not None else ADMIN,
    )


async def _review(
    client: AsyncClient,
    catalogId: int,
    versionId: int,
    blockId: str,
    body: dict,
    *,
    headers: dict[str, str] | None = None,
):
    return await client.post(
        f"{_PATH}/{catalogId}/versions/{versionId}/blocks/{blockId}/review",
        json=body,
        headers=headers if headers is not None else ADMIN,
    )


def _fetchBlock(db: AsyncSession, blockDbId: int):
    from app.domain.document_pipeline_models import DocumentBlock

    return db.execute(
        select(DocumentBlock)
        .where(DocumentBlock.id == blockDbId)
        .execution_options(populate_existing=True)
    )


# 冻结的响应字段集（brief 逐项列出）
_BLOCK_KEYS = {
    "blockId",
    "blockNo",
    "blockType",
    "text",
    "originalText",
    "locator",
    "sectionPath",
    "revision",
    "reviewStatus",
}

_RUN_KEYS = {
    "id",
    "runNo",
    "parserName",
    "schemaVersion",
    "blockCount",
    "pageCount",
    "qualityStatus",
    "supersedesId",
    "createdAt",
    # 批 5b T4：产物三列 + 派生状态 + coverage（设计 §D6）
    "artifactKey",
    "artifactHash",
    "artifactStatus",
    "coverage",
}


# ---------------------------------------------------------------------------
# 1) 缺省 run / 排序 / 字段集
# ---------------------------------------------------------------------------


async def test_get_blocks_default_latest_ready_run_and_camel_fields(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """缺省取 run_no 最大的 READY run；block_no 升序；字段集 camelCase。"""
    catalogId, versionId, run1, _ = await _seedScenario(dbSession)
    run2 = await _seedRun(
        dbSession, versionId, runNo=2, qualityStatus="READY",
        supersedesId=run1, blockCount=1,
    )
    await _seedBlock(
        dbSession, run2, runNo=2, blockNo=10, text="newest",
        locator={"page": 6, "paragraph": 2},
        sectionPath=["第二章", "2.1"],
    )

    resp = await _getBlocks(client, catalogId, versionId)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"run", "blocks", "nextCursor"}
    assert set(body["run"]) == _RUN_KEYS
    assert set(body["blocks"][0]) == _BLOCK_KEYS
    # 默认最新 READY（run_no=2），不是 run1
    assert body["run"]["id"] == run2
    assert body["run"]["runNo"] == 2
    assert [b["blockNo"] for b in body["blocks"]] == [10]
    assert body["nextCursor"] is None
    block = body["blocks"][0]
    assert block["blockId"] == "b_2_0010"
    assert block["originalText"] == "newest"
    assert block["locator"] == {"page": 6, "paragraph": 2}
    assert block["sectionPath"] == ["第二章", "2.1"]
    assert block["revision"] == 0
    assert block["reviewStatus"] == "AUTO"


async def test_get_blocks_non_ready_run_skipped_by_default(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """更高 run_no 的 PENDING/FAILED run 不是缺省目标；只认 READY。"""
    catalogId, versionId, run1, _ = await _seedScenario(dbSession)
    await _seedRun(dbSession, versionId, runNo=2, qualityStatus="FAILED",
                   supersedesId=run1, blockCount=0)

    resp = await _getBlocks(client, catalogId, versionId)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["run"]["id"] == run1
    assert [b["blockNo"] for b in body["blocks"]] == [1, 2, 3]


# ---------------------------------------------------------------------------
# 2) 分页游标 + 指定 run
# ---------------------------------------------------------------------------


async def test_get_blocks_pagination_cursor_and_explicit_run(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """limit=2 ⇒ nextCursor；cursor 续传无重叠；runId 可指定非缺省 run。"""
    catalogId, versionId, run1, _ = await _seedScenario(dbSession)
    # 缺省目标是 run2（READY，run_no 更高）
    run2 = await _seedRun(dbSession, versionId, runNo=2, qualityStatus="READY",
                          supersedesId=run1, blockCount=1)
    await _seedBlock(dbSession, run2, runNo=2, blockNo=10)

    page1 = await _getBlocks(
        client, catalogId, versionId, runId=run1, limit=2
    )
    assert page1.status_code == 200, page1.text
    body1 = page1.json()
    assert body1["run"]["id"] == run1
    assert [b["blockNo"] for b in body1["blocks"]] == [1, 2]
    assert body1["nextCursor"] == 2

    page2 = await _getBlocks(
        client, catalogId, versionId, runId=run1, limit=2,
        cursor=body1["nextCursor"],
    )
    assert page2.status_code == 200, page2.text
    body2 = page2.json()
    assert [b["blockNo"] for b in body2["blocks"]] == [3]
    assert body2["nextCursor"] is None
    # 续传无重叠
    assert {b["blockNo"] for b in body1["blocks"]}.isdisjoint(
        {b["blockNo"] for b in body2["blocks"]}
    )


# ---------------------------------------------------------------------------
# 3) 过滤 + run 不存在
# ---------------------------------------------------------------------------


async def test_get_blocks_filters_and_missing_run_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """page=6、blockType=text 过滤生效；runId 不存在 ⇒ 404。"""
    catalogId, versionId, run1, _ = await _seedScenario(dbSession)

    pageFilter = await _getBlocks(
        client, catalogId, versionId, page=6
    )
    assert pageFilter.status_code == 200, pageFilter.text
    body = pageFilter.json()
    assert [b["blockNo"] for b in body["blocks"]] == [2]

    typeFilter = await _getBlocks(
        client, catalogId, versionId, blockType="text"
    )
    assert typeFilter.status_code == 200, typeFilter.text
    assert [b["blockNo"] for b in typeFilter.json()["blocks"]] == [1, 2, 3]

    both = await _getBlocks(
        client, catalogId, versionId, page="6", blockType="text"
    )
    assert both.status_code == 200, both.text
    assert [b["blockNo"] for b in both.json()["blocks"]] == [2]

    missing = await _getBlocks(
        client, catalogId, versionId, runId=999999999
    )
    assert missing.status_code == 404, missing.text

    # runId 属于**同一 catalog 的另一个版本** ⇒ 404（版本归属校验）
    otherVersionId = await _seedVersion(
        dbSession, catalogId, versionNo=2, status="SUPERSEDED"
    )
    otherRunId = await _seedRun(dbSession, otherVersionId, runNo=1)
    crossVersion = await _getBlocks(
        client, catalogId, versionId, runId=otherRunId
    )
    assert crossVersion.status_code == 404, crossVersion.text


async def test_get_blocks_without_ready_run_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """版本没有 READY run 且未指定 runId ⇒ 404（不是空列表）。"""
    catalogId = await _seedCatalog(dbSession)
    versionId = await _seedVersion(dbSession, catalogId)
    await _seedRun(dbSession, versionId, runNo=1, qualityStatus="FAILED")

    resp = await _getBlocks(client, catalogId, versionId)

    assert resp.status_code == 404, resp.text


# ---------------------------------------------------------------------------
# 4) GET runs
# ---------------------------------------------------------------------------


async def test_get_runs_desc_with_supersedes_and_created_at(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """run_no 降序；supersedesId / createdAt 在；字段集冻结。"""
    catalogId = await _seedCatalog(dbSession)
    versionId = await _seedVersion(dbSession, catalogId)
    run1 = await _seedRun(dbSession, versionId, runNo=1, qualityStatus="FAILED")
    run2 = await _seedRun(dbSession, versionId, runNo=2, qualityStatus="READY",
                          supersedesId=run1)

    resp = await _getRuns(client, catalogId, versionId)

    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert [row["runNo"] for row in rows] == [2, 1]
    for row in rows:
        assert set(row) == _RUN_KEYS
        assert row["createdAt"]
        assert row["parserName"] == "docx-text"
        # 批 5b T4：存量 run 三列皆 NULL ⇒ 状态 MISSING（UI 不再靠猜）
        assert row["artifactKey"] is None
        assert row["artifactHash"] is None
        assert row["artifactStatus"] == "MISSING"
        assert row["coverage"] is None
    assert rows[0]["id"] == run2
    assert rows[0]["supersedesId"] == run1
    assert rows[1]["supersedesId"] is None


# ---------------------------------------------------------------------------
# 5) CONFIRM
# ---------------------------------------------------------------------------


async def test_review_confirm_keeps_revision_and_text(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """CONFIRM：CONFIRMED、revision 不变、text 不变、reviewed_by/at 落；也写审计行。"""
    from app.domain.models import AuditLog

    catalogId, versionId, runId, blockIds = await _seedScenario(dbSession)
    blockId = "b_1_0002"
    blockDbId = blockIds[1]

    resp = await _review(
        client, catalogId, versionId, blockId,
        {"action": "CONFIRM", "expectedRevision": 0},
    )

    assert resp.status_code == 200, resp.text
    row = (await _fetchBlock(dbSession, blockDbId)).scalars().one()
    assert row.review_status == "CONFIRMED"
    assert row.revision == 0
    assert row.text == "block-2"
    assert row.original_text == "block-2"
    assert row.reviewed_by == ADMIN["X-User-Id"]
    assert row.reviewed_at is not None

    audit = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document_block",
                AuditLog.entity_id == blockDbId,
                AuditLog.action == "UPDATE",
            )
        )
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].before_json["text"] == "block-2"
    assert audit[0].after_json["text"] == "block-2"
    assert audit[0].after_json["revision"] == 0
    assert audit[0].after_json["reviewStatus"] == "CONFIRMED"


# ---------------------------------------------------------------------------
# 6) CORRECT + 审计
# ---------------------------------------------------------------------------


async def test_review_correct_updates_text_revision_and_audit(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """CORRECT：text 更新（strip）、original_text 不变、revision+1、审计行存在。"""
    from app.domain.models import AuditLog

    catalogId, versionId, runId, blockIds = await _seedScenario(dbSession)
    blockId = "b_1_0002"
    blockDbId = blockIds[1]

    resp = await _review(
        client, catalogId, versionId, blockId,
        {"action": "CORRECT", "correctedText": "  修正后文本  ",
         "expectedRevision": 0},
    )

    assert resp.status_code == 200, resp.text
    row = (await _fetchBlock(dbSession, blockDbId)).scalars().one()
    assert row.review_status == "CORRECTED"
    assert row.text == "修正后文本"
    assert row.original_text == "block-2"
    assert row.revision == 1
    assert row.reviewed_by == ADMIN["X-User-Id"]
    assert row.reviewed_at is not None

    audit = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document_block",
                AuditLog.entity_id == blockDbId,
                AuditLog.action == "UPDATE",
            )
        )
    ).scalars().all()
    assert len(audit) == 1
    assert audit[0].actor == ADMIN["X-User-Id"]
    assert audit[0].before_json["text"] == "block-2"
    assert audit[0].after_json["text"] == "修正后文本"
    assert audit[0].after_json["revision"] == 1


# ---------------------------------------------------------------------------
# 7) CAS 冲突
# ---------------------------------------------------------------------------


async def test_review_stale_revision_409(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """expectedRevision 与当前 revision 不符 ⇒ 409 + 指定文案。"""
    catalogId, versionId, runId, blockIds = await _seedScenario(dbSession)
    # 先把块修正到 revision=1
    first = await _review(
        client, catalogId, versionId, "b_1_0002",
        {"action": "CORRECT", "correctedText": "rev1", "expectedRevision": 0},
    )
    assert first.status_code == 200, first.text

    stale = await _review(
        client, catalogId, versionId, "b_1_0002",
        {"action": "CORRECT", "correctedText": "stale", "expectedRevision": 0},
    )

    assert stale.status_code == 409, stale.text
    assert stale.json()["detail"] == "块已被他人修订，请刷新后重试"
    row = (await _fetchBlock(dbSession, blockIds[1])).scalars().one()
    assert row.text == "rev1"
    assert row.revision == 1


async def test_review_concurrent_correct_serialized_by_row_lock(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """并发 CORRECT（两个独立请求会话，都持有 revision=0）⇒ 恰一个 200 + 一个 409。

    判别式（真实 PG 语义，非 mock）：``holder`` 会话对块行取 ``FOR UPDATE``
    行锁但**不提交**。行锁只阻塞**锁定读**，不阻塞普通 SELECT（Read Committed）
    ——
      - 端点用普通 SELECT（无行锁）时，两个请求都能读到 ``revision=0``，
        双双通过 Python 侧 CAS 检查并写 ``revision=1`` ⇒ **两个 200**（丢更新）；
      - 端点用 ``SELECT … FOR UPDATE`` 时，两个请求都阻塞在 holder 的行锁上；
        holder 释放后行锁串行化：先者提交 ``revision=1``，后者重新读到的已是
        ``revision=1`` ⇒ CAS 失配 ⇒ **409**。

    断言恰好一个 200 + 一个 409、终值 ``revision=1``、单一胜者文本、单一审计行。
    """
    import asyncio

    from sqlalchemy import text

    from app.domain.document_pipeline_models import DocumentBlock
    from app.domain.models import AuditLog
    from app.infrastructure import database as dbModule

    catalogId, versionId, runId, blockIds = await _seedScenario(dbSession)
    blockDbId = blockIds[1]
    blockId = "b_1_0002"
    factory = dbModule.getSessionFactory()

    async def _fireReview():
        return await _review(
            client, catalogId, versionId, blockId,
            {"action": "CORRECT", "correctedText": "race-winner",
             "expectedRevision": 0},
        )

    async def _waitForLockedReaders(expected: int) -> bool:
        """等两个请求都阻塞在行锁上（仅 FOR UPDATE 路径会发生）。"""
        async with factory() as probe:
            for _ in range(150):
                await asyncio.sleep(0.02)
                blocked = (
                    await probe.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database() "
                            "AND wait_event_type = 'Lock' "
                            "AND query ILIKE '%document_block%'"
                        )
                    )
                ).scalar_one()
                if blocked >= expected:
                    return True
        return False

    async with factory() as holder:
        # 1) holder 持块行锁（未提交）
        await holder.get(DocumentBlock, blockDbId, with_for_update=True)

        # 2) 两个独立请求会话并发发出 CORRECT，均携带 expectedRevision=0
        tasks = [
            asyncio.create_task(_fireReview()),
            asyncio.create_task(_fireReview()),
        ]
        await _waitForLockedReaders(2)

        # 3) 释放 holder：两个请求从行锁上串行通过
        await holder.commit()
        responses = await asyncio.gather(*tasks)

    assert sorted(r.status_code for r in responses) == [200, 409], [
        r.text for r in responses
    ]
    row = (await _fetchBlock(dbSession, blockDbId)).scalars().one()
    assert row.revision == 1
    assert row.text == "race-winner"
    audits = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document_block",
                AuditLog.entity_id == blockDbId,
                AuditLog.action == "UPDATE",
            )
        )
    ).scalars().all()
    assert len(audits) == 1


# ---------------------------------------------------------------------------
# 8) ACL / 404
# ---------------------------------------------------------------------------


async def test_review_non_admin_403_and_acl_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """非 admin review ⇒ 403；无密级 GET ⇒ 403；catalog/version 不存在 ⇒ 404。"""
    catalogId, versionId, runId, _ = await _seedScenario(dbSession)

    nonAdmin = await _review(
        client, catalogId, versionId, "b_1_0001",
        {"action": "CONFIRM", "expectedRevision": 0},
        headers=VIEWER,
    )
    assert nonAdmin.status_code == 403, nonAdmin.text

    l3CatalogId, l3VersionId, _, _ = await _seedScenario(
        dbSession, securityLevel="L3"
    )
    noClearance = await _getBlocks(
        client, l3CatalogId, l3VersionId, headers=VIEWER
    )
    assert noClearance.status_code == 403, noClearance.text
    assert (await _getRuns(
        client, l3CatalogId, l3VersionId, headers=VIEWER
    )).status_code == 403

    missingCatalog = await _getBlocks(client, 999999999, versionId)
    assert missingCatalog.status_code == 404, missingCatalog.text

    missingVersion = await _getBlocks(client, catalogId, 999999999)
    assert missingVersion.status_code == 404, missingVersion.text

    # version 属于别的 catalog ⇒ 404（不泄露跨目录版本）
    otherCatalogId = await _seedCatalog(dbSession)
    otherVersionId = await _seedVersion(dbSession, otherCatalogId)
    wrongCatalog = await _getBlocks(client, catalogId, otherVersionId)
    assert wrongCatalog.status_code == 404, wrongCatalog.text


# ---------------------------------------------------------------------------
# 9) 请求体校验
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        # action 非法（pydantic Literal）
        {"action": "DELETE", "expectedRevision": 0},
        # CORRECT 无 correctedText
        {"action": "CORRECT", "expectedRevision": 0},
        # CORRECT correctedText 全空白
        {"action": "CORRECT", "correctedText": "   ", "expectedRevision": 0},
        # expectedRevision 必填（防 CAS 盲写）
        {"action": "CONFIRM"},
    ],
    ids=["invalid-action", "correct-no-text", "correct-blank-text",
         "missing-expected-revision"],
)
async def test_review_body_validation_422(
    client: AsyncClient, dbSession: AsyncSession, body: dict
) -> None:
    """请求体校验失败 ⇒ 422，不落任何写。"""
    catalogId, versionId, runId, blockIds = await _seedScenario(dbSession)

    resp = await _review(client, catalogId, versionId, "b_1_0001", body)

    assert resp.status_code == 422, resp.text
    row = (await _fetchBlock(dbSession, blockIds[0])).scalars().one()
    assert row.revision == 0
    assert row.review_status == "AUTO"


async def test_review_missing_block_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """块不存在 ⇒ 404。"""
    catalogId, versionId, runId, _ = await _seedScenario(dbSession)

    resp = await _review(
        client, catalogId, versionId, "b_1_9999",
        {"action": "CONFIRM", "expectedRevision": 0},
    )

    assert resp.status_code == 404, resp.text
