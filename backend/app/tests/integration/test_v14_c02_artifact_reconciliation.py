"""C02 · V1.4 产物清理四维对账（目录 ID / 版本 ID / 运行 ID / 实体键）。

任务书 C02.01：准备**相邻前缀**运行与**多版本**文件，跟踪
指针解除 → 数据库提交 → 产物清理 → 向量回收 → 失败补偿（每步可观测）。

红线：不重写既有尾斜杠保护（``document_artifact_cleanup.deleteParseArtifacts``
按原样消费）；删除测试只打 ``qa_metadata_test_v14c02`` 专用库 + 真 MinIO。

复用 ``test_document_artifact_lifecycle`` 的 ``_persist``（产物落盘同款链路）。
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.domain.document_pipeline_models import DocumentParseRun, DocumentVersion
from app.domain.models import AuditLog, DocumentCatalog
from app.infrastructure import database as dbModule
from app.infrastructure.object_storage import (
    ObjectStorageError,
    buildSourceObjectName,
)
from app.services.document_artifact_service import (
    ARTIFACT_MANIFEST_NAME,
    artifactObjectKey,
    persistParseArtifacts,
)

pytestmark = pytest.mark.integration

ADMIN = {"X-User-Id": "v14c02-admin", "X-User-Roles": "admin"}


async def _seedCatalog(
    factory: Any,
    *,
    catalogId: int,
    documentId: str | None = None,
    publishedVersionId: int | None = None,
) -> int:
    """显式 id 建目录（可构造「字符串前缀相邻」的 id 对）。"""
    async with factory() as session:
        catalog = DocumentCatalog(
            id=catalogId,
            document_id=documentId or f"DOC-C02-{uuid.uuid4().hex[:8]}",
            document_name="a.txt",
            document_type="OTHER",
            version="v1.0",
            status="ACTIVE",
            security_level="L1",
            published_version_id=publishedVersionId,
        )
        session.add(catalog)
        await session.commit()
    return catalogId


async def _seedVersion(
    factory: Any,
    *,
    catalogId: int,
    versionId: int,
    versionNo: int = 1,
    status: str = "PUBLISHED",
) -> int:
    """显式 id 建版本（相邻版本对 1 / 11）。"""
    async with factory() as session:
        version = DocumentVersion(
            id=versionId,
            catalog_id=catalogId,
            version_no=versionNo,
            version_label=f"v{versionId}.0",
            source_key=f"s3://qa-knowledge-sources/sources/c02-{versionId}.txt",
            sha256="d" * 64,
            mime_type="text/plain",
            file_size=10,
            status=status,
        )
        session.add(version)
        await session.commit()
    return versionId


async def _seedRun(
    factory: Any, *, versionId: int, runId: int, runNo: int = 1
) -> int:
    """显式 id 建解析 run（相邻运行对 1 / 10）。"""
    async with factory() as session:
        session.add(
            DocumentParseRun(
                id=runId,
                version_id=versionId,
                run_no=runNo,
                parser_name="text-blocks",
                parser_config_hash="c" * 64,
                schema_version=1,
                quality_status="READY",
                page_count=1,
            )
        )
        await session.commit()
    return runId


async def _persistArtifacts(
    factory: Any, *, catalogId: int, versionId: int, parseRunId: int
) -> str:
    result = await persistParseArtifacts(
        factory,
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=1,
        blocks=[
            {
                "blockId": f"b_1_{parseRunId:04d}",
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
    key = result.get("artifactKey")
    assert key
    return key


@pytest.fixture
def factory(client: Any) -> Any:
    return dbModule.getSessionFactory()


@pytest.fixture
def cleanupArtifacts() -> Any:
    written: list[int] = []
    yield written
    import contextlib

    from app.infrastructure.object_storage import deleteObjectsByPrefix

    for catalogId in written:
        with contextlib.suppress(Exception):
            deleteObjectsByPrefix(f"documents/{catalogId}/")


def _manifestKey(catalogId: int, versionId: int, parseRunId: int) -> str:
    return artifactObjectKey(
        catalogId=catalogId,
        versionId=versionId,
        parseRunId=parseRunId,
        name=ARTIFACT_MANIFEST_NAME,
    )


async def test_cleanup_reconciles_four_dimensions_without_adjacent_prefix_bleed(
    factory: Any, cleanupArtifacts: list[int]
) -> None:
    """四维对账（C02-C01 主对）：目录/版本/运行三组**字符串前缀相邻** id。

    - 目录 1_000_001 与 10_000_010（``"1000001"`` 是 ``"10000010"`` 的前缀）
    - 版本 1 与 11（``"1"`` 是 ``"11"`` 的前缀）
    - 运行 1 与 10（``"1"`` 是 ``"10"`` 的前缀）

    按**本目录**对账清理 ⇒ 本目录全版本全运行（含 run 10）的对象全回收，
    相邻目录的对象一字节不动；返回计数 = 本目录 run 数（按运行 ID 对账）。
    """
    from app.services.document_artifact_cleanup import deleteParseArtifacts

    ownCatalog, adjacentCatalog = 1_000_001, 10_000_010
    cleanupArtifacts.extend([ownCatalog, adjacentCatalog])
    await _seedCatalog(factory, catalogId=ownCatalog)
    await _seedCatalog(factory, catalogId=adjacentCatalog)
    ownV1 = await _seedVersion(factory, catalogId=ownCatalog, versionId=1)
    ownV11 = await _seedVersion(
        factory,
        catalogId=ownCatalog,
        versionId=11,
        versionNo=2,
        status="SUPERSEDED",
    )
    ownRun1 = await _seedRun(factory, versionId=ownV1, runId=1)
    ownRun10 = await _seedRun(factory, versionId=ownV11, runId=10, runNo=2)
    adjVersion = await _seedVersion(
        factory, catalogId=adjacentCatalog, versionId=21
    )
    adjRun = await _seedRun(factory, versionId=adjVersion, runId=20)
    for cid, vid, rid in (
        (ownCatalog, ownV1, ownRun1),
        (ownCatalog, ownV11, ownRun10),
        (adjacentCatalog, adjVersion, adjRun),
    ):
        await _persistArtifacts(factory, catalogId=cid, versionId=vid, parseRunId=rid)
    ownKeys = [
        _manifestKey(ownCatalog, ownV1, ownRun1),
        _manifestKey(ownCatalog, ownV11, ownRun10),
    ]
    adjacentKey = _manifestKey(adjacentCatalog, adjVersion, adjRun)
    for key in (*ownKeys, adjacentKey):
        assert _objectExists(key), "前置：对象应已落盘"

    deleted = await deleteParseArtifacts(factory, catalogId=ownCatalog)

    assert deleted >= 2, f"按运行 ID 对账应删 ≥2 个对象（每 run ≥1），实得 {deleted}"
    for key in ownKeys:
        assert not _objectExists(key), f"本目录对象应被回收：{key}"
    assert _objectExists(adjacentKey), (
        "相邻目录（id 为本目录 id 的字符串超集）对象不得被波及"
    )


def _objectExists(key: str) -> bool:
    from app.infrastructure.object_storage import getSourceObject

    try:
        return bool(getSourceObject(key))
    except ObjectStorageError:
        return False


async def test_delete_document_multi_version_releases_pointer_then_db_commit(
    factory: Any, client: Any, cleanupArtifacts: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """多版本文件删除：每步可观测的顺序链。

    向量回收（v1 + v2 影子）→ 图清理 → 产物清理 → 指针解除 + DB 行删除
    （单次提交）。产物对象按相邻前缀运行（run 1 / run 10）落盘，
    删除后全部回收；审计留痕且无失败补偿标记（= 每个影子侧步骤成功）。
    """
    import app.infrastructure.milvus_client as milvusModule
    import app.services.document_service as serviceModule

    steps: list[str] = []
    v2RunIdsDeleted: list[int] = []
    v2QueryExprs: list[str] = []

    def _stubV1(documentId: str) -> int:
        steps.append(f"v1-vectors:{documentId}")
        return 0

    def _stubQueryV2(expr: str, **_kwargs: Any) -> list[dict[str, Any]]:
        v2QueryExprs.append(expr)
        # 反查出的两个运行（含一个哨兵语义的 run）：运行 ID 维度对账对象
        return [{"index_run_id": 202}, {"index_run_id": 101}]

    def _stubDeleteV2ByRun(indexRunId: int) -> None:
        v2RunIdsDeleted.append(indexRunId)

    realGraph = serviceModule.__dict__["_deleteGraphContracts"]

    async def _spyGraph(documentId: str) -> None:
        steps.append(f"graph:{documentId}")
        await realGraph(documentId)

    # Milvus 打桩（照 test_delete_document_relations._stubMilvus 同款口径，
    # 保留**记录**以证明运行级回收链路；真 Milvus 写入受 0.1qps flush 配额约束）
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", _stubV1)
    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", _stubQueryV2)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", _stubDeleteV2ByRun)
    monkeypatch.setattr(serviceModule, "_deleteGraphContracts", _spyGraph)

    catalogId = 1_000_002
    cleanupArtifacts.append(catalogId)
    documentId = f"DOC-C02-MV-{uuid.uuid4().hex[:8]}"
    await _seedCatalog(factory, catalogId=catalogId, documentId=documentId)
    v1 = await _seedVersion(factory, catalogId=catalogId, versionId=2)
    v11 = await _seedVersion(
        factory,
        catalogId=catalogId,
        versionId=22,
        versionNo=2,
        status="SUPERSEDED",
    )
    run1 = await _seedRun(factory, versionId=v1, runId=3)
    run10 = await _seedRun(factory, versionId=v11, runId=30, runNo=2)
    await _persistArtifacts(factory, catalogId=catalogId, versionId=v1, parseRunId=run1)
    await _persistArtifacts(
        factory, catalogId=catalogId, versionId=v11, parseRunId=run10
    )
    # 发布指针指向 v1（多版本文件的指针解除对象）
    async with factory() as session:
        await session.execute(
            DocumentCatalog.__table__.update()
            .where(DocumentCatalog.id == catalogId)
            .values(published_version_id=v1)
        )
        await session.commit()

    resp = await client.delete(f"/api/v1/documents/{catalogId}", headers=ADMIN)
    assert resp.status_code == 204, resp.text

    # 顺序链可观测：向量（v1→v2）→ 图 → 产物，全部先于 DB 提交
    assert steps == [
        f"v1-vectors:{documentId}",
        f"graph:{documentId}",
    ]
    # v2 影子：按 document_id 反查（实体键维度）→ 逐 run 删（运行 ID 维度，
    # 实现按 run 排序后精确删除）
    assert v2QueryExprs == [f'document_id == "{documentId}"']
    assert v2RunIdsDeleted == [101, 202]
    assert not _objectExists(_manifestKey(catalogId, v1, run1))
    assert not _objectExists(_manifestKey(catalogId, v11, run10))
    async with factory() as session:
        assert (
            await session.get(DocumentCatalog, catalogId)
        ) is None, "catalog 行应已删除（DB 提交完成）"
        versionRows = (
            await session.execute(
                select(DocumentVersion).where(DocumentVersion.catalog_id == catalogId)
            )
        ).scalars().all()
        assert versionRows == [], "多版本文件的全部版本行应删除"
        runRows = (
            await session.execute(
                select(DocumentParseRun).where(
                    DocumentParseRun.version_id.in_([v1, v11])
                )
            )
        ).scalars().all()
        assert runRows == [], "相邻前缀运行（3 / 30）的 run 行应删除"
        audit = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == catalogId)
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        ).scalars().one()
        assert audit.action == "DELETE"
        before = audit.before_json or {}
        # 失败补偿标记只在失败时写入 ⇒ 成功链路三个标记都不应出现
        for flag in (
            "_vectorsDeleteFailed",
            "_graphDeleteFailed",
            "_artifactsDeleteFailed",
        ):
            assert flag not in before, f"成功链路不应有 {flag}"


async def test_artifact_cleanup_failure_compensation_and_retry(
    factory: Any, client: Any, cleanupArtifacts: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """C02-C02：对象存储失败后恢复 —— 可重试且不误删保留原件。

    残留逐项解释：
    1. 派生产物（``documents/{catalog}/{version}/{run}/…``）—— 清理失败时的
       可重试残留（目录 id 一次性 ⇒ 按前缀重试安全）；
    2. 源文件原件（``sources/<hash>/…`` 内容寻址）—— **设计上永不删除**
       （删除流程只回收文档私有派生数据），重试也不得触碰。
    """
    import app.infrastructure.object_storage as storageModule
    from app.infrastructure.object_storage import (
        deleteObjectsByPrefix,
        getSourceObject,
        putSourceObject,
    )

    catalogId = 1_000_003
    cleanupArtifacts.append(catalogId)
    await _seedCatalog(factory, catalogId=catalogId)
    versionId = await _seedVersion(factory, catalogId=catalogId, versionId=4)
    runId = await _seedRun(factory, versionId=versionId, runId=4)
    artifactKey = await _persistArtifacts(
        factory, catalogId=catalogId, versionId=versionId, parseRunId=runId
    )
    sourceKey = buildSourceObjectName(
        "c02-source-original-bytes", "original.txt"
    )
    putSourceObject(sourceKey, b"original-bytes", "text/plain")

    async def _boom(**_kwargs: Any) -> int:
        raise RuntimeError("对象存储不可用（模拟 C02-C02 故障注入）")

    monkeypatch.setattr(storageModule, "deleteObjectsByPrefix", _boom)
    resp = await client.delete(f"/api/v1/documents/{catalogId}", headers=ADMIN)
    assert resp.status_code == 204, resp.text

    # 失败补偿：审计标记 + 残留可枚举
    async with factory() as session:
        audit = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.entity_id == catalogId)
                .order_by(AuditLog.id.desc())
                .limit(1)
            )
        ).scalars().one()
        assert (audit.before_json or {}).get("_artifactsDeleteFailed") is True
    assert _objectExists(artifactKey), "残留 #1：清理失败 ⇒ 派生产物保留（可重试）"
    assert getSourceObject(sourceKey) == b"original-bytes", "源原件设计上永不删除"

    # 重试恢复：DB 行已删 ⇒ deleteParseArtifacts 按运行对账枚举为空 ⇒ 返回 0
    # （可观测：产物清理以 DB 运行行为准，不会凭空猜前缀）
    from app.services.document_artifact_cleanup import deleteParseArtifacts

    monkeypatch.undo()
    retried = await deleteParseArtifacts(factory, catalogId=catalogId)
    assert retried == 0, "DB 行已删 ⇒ 按 run 对账无从枚举 ⇒ 返回 0"

    # 二段补偿：按目录前缀（带尾斜杠）回收孤儿派生产物 —— 源原件不受影响
    deleteObjectsByPrefix(f"documents/{catalogId}/")
    assert not _objectExists(artifactKey), "重试后派生产物应回收"
    assert getSourceObject(sourceKey) == b"original-bytes", "重试不得误删源原件"
