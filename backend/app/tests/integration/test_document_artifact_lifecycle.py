"""批 5b T5：解析产物生命周期（复核不重写 / 删除回收 / CLI 对账）。

真实 PostgreSQL + 真 MinIO（`qa-knowledge-sources` 桶）。
"""

from __future__ import annotations

import io
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.domain.document_pipeline_models import (
    PARSE_STATUS_FAILED,
    PARSE_STATUS_READY,
    DocumentBlock,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule
from app.infrastructure.object_storage import getSourceObject
from app.services.document_artifact_service import (
    ARTIFACT_MANIFEST_NAME,
    artifactObjectKey,
    artifactPrefix,
    persistParseArtifacts,
)

pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "artifact-admin", "X-User-Roles": "admin"}


async def _seedRun(
    factory: Any,
    *,
    catalogId: int,
    versionId: int,
    qualityStatus: str = PARSE_STATUS_READY,
    runNo: int = 1,
) -> int:
    async with factory() as session:
        run = DocumentParseRun(
            version_id=versionId,
            run_no=runNo,
            parser_name="text-blocks",
            parser_config_hash="c" * 64,
            schema_version=1,
            quality_status=qualityStatus,
            page_count=1,
        )
        session.add(run)
        await session.flush()
        runId = run.id
        session.add(
            DocumentBlock(
                parse_run_id=runId,
                block_no=1,
                block_id=f"b_1_{runId:04d}",
                block_type="text",
                text="正文",
                original_text="正文",
                locator={"page": 1, "paragraphNo": 1},
            )
        )
        await session.commit()
        return runId


def _randomCatalogId() -> int:
    """随机 catalog id（显式指定 ⇒ 产物对象键跨用例天然唯一）。

    ⚠️ 测试库每次 TRUNCATE 重置序列 ⇒ 自增 id 会重复 ⇒ 产物对象键
    （documents/{catalog}/…）跨用例相同 ⇒ MinIO 残留互相污染。显式 id 消除该问题。
    """
    return 900_000_000 + int(uuid.uuid4().hex[:9], 16)


async def _seedCatalogAndVersion(factory: Any) -> tuple[int, int]:
    async with factory() as session:
        catalog = DocumentCatalog(
        id=_randomCatalogId(),
            document_id=f"DOC-ART-{uuid.uuid4().hex[:8]}",
            document_name="a.txt",
            document_type="OTHER",
            version="v1.0",
            status="ACTIVE",
            security_level="L1",
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key="s3://qa-knowledge-sources/sources/a.txt",
            sha256="d" * 64,
            mime_type="text/plain",
            file_size=10,
            status="PUBLISHED",
        )
        session.add(version)
        await session.commit()
        # 测试库每次 TRUNCATE 重置序列 ⇒ 跨用例产物键相同 ⇒ 清该目录前缀，
        # 避免上个用例残留对象导致哈希校验假红。
        from app.infrastructure.object_storage import deleteObjectsByPrefix

        deleteObjectsByPrefix(f"documents/{catalog.id}/")
        return catalog.id, version.id


async def _persist(
    factory: Any, *, catalogId: int, versionId: int, parseRunId: int
) -> dict[str, Any]:
    result = await persistParseArtifacts(
        factory,
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=1,
        blocks=[
            {
                "blockId": "b_1_0001",
                "order": 1,
                "blockType": "text",
                "text": "正文",
                "originalText": "正文",
                "sectionPath": None,
                "locator": {"page": 1, "paragraphNo": 1},
                "tableData": None,
                "isBoilerplate": False,
            }
        ],
        perPage=[{"page": 1, "sourceMethod": "native_text", "chars": 2, "ms": 5}],
        totalPageCount=1,
        pageLimitTruncated=False,
        parserConfigHash="c" * 64,
        engine=None,
        sourceKey=None,
        sourceSha256=None,
        sourceVerified=None,
    )
    # `persistParseArtifacts` 只写对象；三列回填在 `persistParseRun` 的同一事务里
    # ⇒ 这里等价模拟落盘（列 ↔ 对象一致）。
    if result.get("artifactKey"):
        async with factory() as session:
            run = await session.get(DocumentParseRun, parseRunId)
            assert run is not None
            run.artifact_key = result["artifactKey"]
            run.artifact_hash = result["artifactHash"]
            run.coverage = result["coverage"]
            await session.commit()
    return result


@pytest.fixture
def factory(client: Any) -> Any:
    return dbModule.getSessionFactory()


async def test_review_does_not_rewrite_artifact(factory: Any) -> None:
    """复核（CORRECT 改 text）不改写产物：artifact_hash 与 coverage 逐字不变。"""
    catalogId, versionId = await _seedCatalogAndVersion(factory)
    parseRunId = await _seedRun(factory, catalogId=catalogId, versionId=versionId)
    written = await _persist(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=parseRunId
    )
    assert written["artifactKey"]

    async with factory() as session:
        run = await session.get(DocumentParseRun, parseRunId)
        assert run is not None
        beforeHash = run.artifact_hash
        beforeCoverage = dict(run.coverage or {})
        # 复核 CORRECT：块 text 变、original_text 不变
        block = (
            await session.execute(
                select(DocumentBlock).where(DocumentBlock.parse_run_id == parseRunId)
            )
        ).scalars().one()
        block.text = "修正后的正文"
        await session.commit()

    async with factory() as session:
        run = await session.get(DocumentParseRun, parseRunId)
        assert run is not None
        assert run.artifact_hash == beforeHash, "复核不得重写产物哈希"
        assert dict(run.coverage or {}) == beforeCoverage, "复核不得重写 coverage"

    standardized = getSourceObject(
        artifactObjectKey(
            catalogId=catalogId,
            versionId=versionId,
            parseRunId=parseRunId,
            name="parse.json",
        )
    )
    assert "修正后的正文".encode("utf-8") not in standardized, "快照取不可变 original_text"
    assert "正文".encode("utf-8") in standardized


async def test_delete_document_reclaims_artifacts(client: Any, factory: Any) -> None:
    """删文档 ⇒ 该文档的产物对象被回收（真 MinIO 查询）。"""
    catalogId, versionId = await _seedCatalogAndVersion(factory)
    parseRunId = await _seedRun(factory, catalogId=catalogId, versionId=versionId)
    written = await _persist(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=parseRunId
    )
    key = artifactObjectKey(
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=parseRunId,
        name=ARTIFACT_MANIFEST_NAME,
    )
    assert getSourceObject(key)

    resp = await client.delete(f"/api/v1/documents/{catalogId}", headers=ADMIN)
    assert resp.status_code == 204, resp.text

    from app.infrastructure.object_storage import ObjectStorageError

    with pytest.raises(ObjectStorageError):
        getSourceObject(key)


async def test_delete_document_survives_artifact_cleanup_failure(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """产物回收失败 ⇒ 文档仍删除（204）+ 审计 `_artifactsDeleteFailed`。"""
    import app.services.document_artifact_cleanup as cleanupModule

    catalogId, versionId = await _seedCatalogAndVersion(factory)
    parseRunId = await _seedRun(factory, catalogId=catalogId, versionId=versionId)
    await _persist(factory, catalogId=catalogId, versionId=versionId, parseRunId=parseRunId)

    async def _boom(**_kwargs: Any) -> int:
        raise RuntimeError("对象存储不可用")

    monkeypatch.setattr(cleanupModule, "deleteParseArtifacts", _boom)

    resp = await client.delete(f"/api/v1/documents/{catalogId}", headers=ADMIN)
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        from app.domain.models import AuditLog

        rows = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == catalogId)
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        ).scalars().all()
        assert rows, "应有删除审计行"
        payload = rows[0].before_json or {}
        assert payload.get("_artifactsDeleteFailed") is True


async def test_cli_prune_only_removes_failed_runs(factory: Any) -> None:
    """CLI prune：只删 FAILED run 的产物；READY 保留。"""
    from scripts.parse_artifact_admin import _prune

    catalogId, versionId = await _seedCatalogAndVersion(factory)
    readyRunId = await _seedRun(
        factory, catalogId=catalogId, versionId=versionId, qualityStatus=PARSE_STATUS_READY
    )
    failedRunId = await _seedRun(
        factory,
        catalogId=catalogId,
        versionId=versionId,
        qualityStatus=PARSE_STATUS_FAILED,
        runNo=2,
    )
    await _persist(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=readyRunId
    )
    await _persist(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=failedRunId
    )
    readyKey = artifactObjectKey(
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=readyRunId,
        name=ARTIFACT_MANIFEST_NAME,
    )
    failedKey = artifactObjectKey(
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=failedRunId,
        name=ARTIFACT_MANIFEST_NAME,
    )

    failures = await _prune(factory, catalogId=catalogId, versionId=None)
    assert failures == 0
    assert getSourceObject(readyKey), "READY run 的产物必须保留"
    from app.infrastructure.object_storage import ObjectStorageError

    with pytest.raises(ObjectStorageError):
        getSourceObject(failedKey)


async def test_cli_verify_detects_tampered_artifact(factory: Any) -> None:
    """CLI verify：篡改对象字节 ⇒ 校验失败（退出码非 0 由 main 决定）。"""
    from scripts.parse_artifact_admin import _verify

    catalogId, versionId = await _seedCatalogAndVersion(factory)
    parseRunId = await _seedRun(factory, catalogId=catalogId, versionId=versionId)
    written = await _persist(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=parseRunId
    )
    assert await _verify(factory, catalogId=catalogId, versionId=None) == 0

    # 篡改：同键写入不同字节
    from app.infrastructure.object_storage import putSourceObject

    putSourceObject(written["artifactKey"], b'{"tampered":true}', "application/json")
    assert await _verify(factory, catalogId=catalogId, versionId=None) == 1
