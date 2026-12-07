"""批 5b T4：解析产物读取面（真实 PG + 真 MinIO）。

守住的语义（设计稿 §D2 / §D6）：

1. **run 列表带三列**：`GET /versions/{versionId}/runs` 每行含
   ``artifactKey`` / ``artifactHash`` / ``artifactStatus`` / ``coverage``；
   有产物 ⇒ ``artifactStatus='PRESENT'``；旧 run（三列 NULL）⇒ ``MISSING``。
2. **清单可读**：`GET .../artifacts/manifest.json` ⇒ 200，
   ``artifactFormat='qa-parse-artifact/v1'``。
3. **清单内条目可读**：`GET .../artifacts/parse.json` ⇒ 200，含 ``blocks``。
4. **允许列表**：未登记的条目名 / ``..`` ⇒ 400（或 404），**不得泄露对象**。
5. **篡改可发现**：同 key 换成不同字节 ⇒ 409（``artifactStatus=HASH_MISMATCH``），
   **不返回可疑字节**。
6. **归属与 ACL**：跨 catalog 的 versionId ⇒ 404；无密级权限 ⇒ 403。

**对象存储**：真 MinIO（``backend/.env`` 的 ``MINIO_ENDPOINT``）；每个用例写自己的
目录前缀（``documents/{catalogId}/...``），用例结束删掉自己写的对象。
"""

from __future__ import annotations

import contextlib
import hashlib
import uuid
from collections.abc import AsyncIterator

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import DocumentParseRun
from app.domain.models import DocumentCatalog

pytestmark = pytest.mark.integration

_PATH = "/api/v1/documents"
_BUCKET = "qa-knowledge-sources"

#: stub 认证头（dev/test）
ADMIN = {"X-User-Id": "art-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "art-viewer", "X-User-Roles": "viewer"}


@pytest.fixture(autouse=True)
def cleanupArtifacts() -> AsyncIterator[list[int]]:
    """收集本用例写过的产物**目录 id**，结束按前缀删（真 MinIO ⇒ 不留垃圾）。

    ⚠️ 按**前缀**删而非按对象键：测试库每次 TRUNCATE 重置序列 ⇒ 不同用例的
    catalog/version/run id 相同 ⇒ 产物对象键跨用例重复 ⇒ 只删自己那两个键会
    留下别的用例的同键对象（哈希与 DB 不符的假红）。
    """
    written: list[int] = []
    yield written
    from app.infrastructure.object_storage import deleteObjectsByPrefix

    for catalogId in written:
        with contextlib.suppress(Exception):  # 清理尽力而为
            deleteObjectsByPrefix(f"documents/{catalogId}/")


def _randomCatalogId() -> int:
    """随机 catalog id（显式指定 ⇒ 产物对象键跨用例天然唯一）。

    ⚠️ 测试库每次 TRUNCATE 重置序列 ⇒ 自增 id 会重复 ⇒ 产物对象键
    （documents/{catalog}/…）跨用例相同 ⇒ MinIO 残留互相污染。显式 id 消除该问题。
    """
    return 900_000_000 + int(uuid.uuid4().hex[:9], 16)


async def _seedCatalogAndVersion(
    db: AsyncSession,
    *,
    securityLevel: str = "L1",
) -> tuple[int, int]:
    """造「目录 + 一行 PUBLISHED 版本」，返回 ``(catalogId, versionId)``。"""
    from app.domain.document_pipeline_models import DocumentVersion

    contentHash = hashlib.sha256(uuid.uuid4().hex.encode()).hexdigest()
    catalog = DocumentCatalog(
        id=_randomCatalogId(),
        document_id=f"DOC-ART-{uuid.uuid4().hex[:10].upper()}",
        document_name="artifact-sample.txt",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=f"s3://{_BUCKET}/sources/{contentHash[:2]}/{contentHash}/doc.txt",
        content_hash=contentHash,
        mime_type="text/plain",
        file_size=11,
    )
    db.add(catalog)
    await db.flush()
    # ⚠️ 测试库每次 TRUNCATE 重置序列 ⇒ 不同用例的 catalog id 相同 ⇒ 产物对象
    # 键（documents/{catalog}/…）跨用例重复 ⇒ 上个用例残留的对象会让本次的
    # 哈希校验失败（假红）。每个用例造完 catalog 即清该目录前缀。
    from app.infrastructure.object_storage import deleteObjectsByPrefix

    deleteObjectsByPrefix(f"documents/{catalog.id}/")
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=catalog.storage_url,
        sha256=contentHash,
        mime_type="text/plain",
        file_size=11,
        status="PUBLISHED",
    )
    db.add(version)
    await db.commit()
    return catalog.id, version.id


async def _persistRun(
    *, catalogId: int, versionId: int, cleanup: list[int]
) -> DocumentParseRun:
    """走 T3 的落盘路径造一次解析运行（写块行 + 产物 + 三列）。"""
    from app.infrastructure import database as dbModule
    from app.services.document_parse_persistence import persistParseRun
    from app.services.document_parser import TextBlock

    run = await persistParseRun(
        dbModule.getSessionFactory(),
        versionId=versionId,
        blocks=[
            TextBlock("第一条 正文", 1, "第一章", 1),
            TextBlock("第二条 正文", 2, None, 2),
        ],
        pageCount=2,
        parserConfigHash="p" * 64,
        catalogId=catalogId,
        sourceKey=f"s3://{_BUCKET}/sources/{'a' * 64}/doc.txt",
        sourceSha256="a" * 64,
        totalPageCount=2,
    )
    assert run is not None
    cleanup.append(catalogId)
    return run


async def _legacyRun(db: AsyncSession, *, versionId: int) -> int:
    """造一个「本批之前」的 run（三列皆 NULL）。"""
    run = DocumentParseRun(
        version_id=versionId,
        run_no=1,
        parser_name="text-blocks",
        parser_config_hash="p" * 64,
        schema_version=1,
        quality_status="READY",
        block_count=0,
        page_count=0,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run.id


# ---------------------------------------------------------------------------
# 1) run 列表带三列
# ---------------------------------------------------------------------------


async def test_runs_list_exposes_artifact_columns(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """``GET /runs`` 每行含 artifactKey/artifactHash/artifactStatus/coverage。"""
    from app.infrastructure.object_storage import getSourceObject

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/runs", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["artifactKey"] == (
        f"documents/{catalogId}/{versionId}/{run.id}/manifest.json"
    )
    manifestBytes = getSourceObject(row["artifactKey"])
    assert row["artifactHash"] == hashlib.sha256(manifestBytes).hexdigest()
    assert row["artifactStatus"] == "PRESENT"
    assert isinstance(row["coverage"], dict)
    assert row["coverage"]["blockCount"] == 2
    assert row["coverage"]["source"] == "blocks"


async def test_runs_list_marks_legacy_run_as_missing(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """旧 run（三列 NULL）⇒ ``artifactStatus='MISSING'``。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _legacyRun(dbSession, versionId=versionId)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/runs", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    row = resp.json()[0]
    assert row["artifactKey"] is None
    assert row["artifactHash"] is None
    assert row["artifactStatus"] == "MISSING"
    assert row["coverage"] is None


# ---------------------------------------------------------------------------
# 2) 清单读取
# ---------------------------------------------------------------------------


async def test_read_manifest_artifact(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """``GET .../artifacts/manifest.json`` ⇒ 200 + 清单本体。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["artifactFormat"] == "qa-parse-artifact/v1"
    assert body["catalogId"] == catalogId
    assert body["documentVersionId"] == versionId
    assert [entry["path"] for entry in body["artifacts"]] == ["parse.json"]


async def test_manifest_response_bytes_match_artifact_hash(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """**哈希即承诺**：下载到的字节按 ``artifact_hash`` 复算必须相等。

    端点必须回**被校验过的那份原始字节**（重序列化会破坏这条承诺：审计方
    按 ``artifact_hash`` 复算下载内容会不成立）。
    """
    from app.infrastructure.object_storage import getSourceObject

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 200, resp.text
    assert hashlib.sha256(resp.content).hexdigest() == run.artifact_hash, (
        "下载到的字节必须就是被校验过的那份（哈希即承诺）"
    )
    assert resp.content == getSourceObject(run.artifact_key), (
        "响应字节必须与对象存储里的对象逐字节相等（不是重新序列化的结果）"
    )


async def test_read_standardized_artifact(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """``GET .../artifacts/parse.json`` ⇒ 200 + ``blocks``（标准化输出）。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/parse.json",
        headers=ADMIN,
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["artifactFormat"] == "qa-parse-standardized/v1"
    assert len(body["blocks"]) == 2
    assert body["blocks"][0]["originalText"] == "第一条 正文"


async def test_read_artifact_without_name_returns_manifest(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """``GET .../artifacts``（不带 name）⇒ 清单本体（默认 manifest.json）。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts", headers=ADMIN
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["artifactFormat"] == "qa-parse-artifact/v1"


async def test_read_artifact_of_historical_run_by_run_id(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """``?runId=`` 显式指定历史 run ⇒ 读那次 run 的产物（不是最新一次）。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    first = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )
    second = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )
    assert second.id != first.id

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        params={"runId": first.id},
        headers=ADMIN,
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["parseRunId"] == first.id
    assert body["runNo"] == first.run_no


# ---------------------------------------------------------------------------
# 3) 允许列表（不得泄露对象）
# ---------------------------------------------------------------------------


async def test_unregistered_and_traversal_names_are_rejected(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """未登记名 / ``..`` ⇒ 400 或 404，且**不得**返回任何产物字节。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    candidates = [
        # 未登记的条目名
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/secret",
        # ``..``（percent-encoded，避免客户端把路径规范化掉）
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/%2e%2e",
        # ``../secret``
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/%2e%2e%2fsecret",
    ]
    for url in candidates:
        resp = await client.get(url, headers=ADMIN)
        assert resp.status_code in (400, 404), (url, resp.status_code, resp.text)
        assert "artifactFormat" not in resp.text
        assert "第一条 正文" not in resp.text


# ---------------------------------------------------------------------------
# 4) 篡改 ⇒ 409
# ---------------------------------------------------------------------------


async def test_oversized_artifact_is_refused_without_reading(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """超大对象 ⇒ 409（且**不整份读入内存**：先按 content-length 拒读）。"""
    from app.infrastructure.object_storage import putSourceObject
    from app.services.document_artifact_service import MAX_ARTIFACT_BYTES

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )

    # 把清单换成超大对象（用同一键 ⇒ 覆盖原对象）
    putSourceObject(
        run.artifact_key, b"x" * (MAX_ARTIFACT_BYTES + 1024), "application/json"
    )

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )
    assert resp.status_code == 409, resp.text


async def test_tampered_manifest_bytes_return_409(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """同 key 换成不同字节 ⇒ 409（不返回可疑字节）。"""
    from app.infrastructure.object_storage import putSourceObject

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )

    tampered = b'{"artifactFormat":"tampered-by-attacker"}'
    putSourceObject(run.artifact_key, tampered, "application/json")

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["artifactStatus"] == "HASH_MISMATCH"
    assert "tampered-by-attacker" not in resp.text


async def test_tampered_standardized_bytes_return_409(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """条目字节被篡改 ⇒ 409（清单本身仍可读）。"""
    from app.infrastructure.object_storage import putSourceObject

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )

    standardizedKey = run.artifact_key.replace("manifest.json", "parse.json")
    putSourceObject(standardizedKey, b'{"blocks":[]}', "application/json")

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/parse.json",
        headers=ADMIN,
    )

    assert resp.status_code == 409, resp.text
    assert resp.json()["artifactStatus"] == "HASH_MISMATCH"


async def test_missing_manifest_object_returns_404_missing(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """对象被删（运行行仍登记指针）⇒ 404 + ``artifactStatus='MISSING'``。"""
    from app.infrastructure.object_storage import deleteSourceObject

    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    run = await _persistRun(
        catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts
    )
    deleteSourceObject(run.artifact_key)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 404, resp.text
    assert resp.json()["artifactStatus"] == "MISSING"


# ---------------------------------------------------------------------------
# 5) 归属 / 缺失 / ACL
# ---------------------------------------------------------------------------


async def test_cross_catalog_version_returns_404(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """跨 catalog 的 versionId ⇒ 404（不泄露产物）。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    otherCatalogId, _ = await _seedCatalogAndVersion(dbSession)
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    resp = await client.get(
        f"{_PATH}/{otherCatalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 404, resp.text


async def test_legacy_run_artifact_returns_404_missing(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """旧 run（三列 NULL）⇒ 404 + ``artifactStatus='MISSING'``。"""
    catalogId, versionId = await _seedCatalogAndVersion(dbSession)
    await _legacyRun(dbSession, versionId=versionId)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=ADMIN,
    )

    assert resp.status_code == 404, resp.text
    assert resp.json()["artifactStatus"] == "MISSING"


async def test_missing_catalog_returns_404(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """目录不存在 ⇒ 404（ACL 先行，产物不泄露）。"""
    resp = await client.get(
        f"{_PATH}/987654321/versions/1/artifacts/manifest.json", headers=ADMIN
    )

    assert resp.status_code == 404, resp.text


async def test_low_clearance_user_gets_403(
    client: AsyncClient, dbSession: AsyncSession, cleanupArtifacts: list[int]
) -> None:
    """非 admin 且无密级权限 ⇒ 403（产物与块行同敏感级）。"""
    catalogId, versionId = await _seedCatalogAndVersion(
        dbSession, securityLevel="L3"
    )
    await _persistRun(catalogId=catalogId, versionId=versionId, cleanup=cleanupArtifacts)

    resp = await client.get(
        f"{_PATH}/{catalogId}/versions/{versionId}/artifacts/manifest.json",
        headers=VIEWER,
    )

    assert resp.status_code == 403, resp.text
