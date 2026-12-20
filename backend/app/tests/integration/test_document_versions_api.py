"""换版端点 POST /documents/{id}/versions + 版本历史 GET /versions（真实 PG）。

覆盖 9 个验收用例：

1. admin 换版全链路：202 回执（versionNo=2）⇒ DB 有 PENDING 行 v2；
2. 同字节 ⇒ 409（detail 含当前 versionLabel）；
3. 活动任务终态（FAILED）后残留 PENDING ⇒ 再上传：旧 PENDING 置 SUPERSEDED、
   新行 version_no 递增、202（非 dedup）；
4. 活动 job（QUEUED）⇒ 409 deduplicated（带既有 jobId）；
5. 非 admin ⇒ 403；无密级权限 ⇒ 403；目录不存在 ⇒ 404；
6. 开关关闭 ⇒ 409（含「暂未启用」）；
7. 超 50MB ⇒ 413；伪造后缀 ⇒ 400；
8. GET versions：version_no 降序、字段齐全、三种状态可呈现；
9. 指针 NULL 的存量目录换版 ⇒ version_no=1、跳过同字节守卫、202。

外加幂等（缺少 Idempotency-Key ⇒ 400、同键同内容重放 200、同键异内容 409）。

**索引不变量（fix round 1）**：0176 部分唯一索引谓词为
``status = 'PENDING'``（每 catalog 至多**一个待发布版本**）；PUBLISHED 不在
谓词内 ⇒ 换版登记时旧 PUBLISHED 与新的 PENDING **并存**（检索在 Worker
原子切换前继续命旧版本）。「换版进行中不能再换」由活动 **job** 检查承担。
用例 1/8 按此语义断言：旧 PUBLISHED 不动、三态可同 catalog 呈现。
"""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings

_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
_BUCKET = "qa-knowledge-sources"
_PATH = "/api/v1/documents"

#: stub 认证头（dev/test；生产由 JWT/反向代理剥离 X-User-*）
ADMIN = {"X-User-Id": "doc-ver-admin", "X-User-Roles": "admin"}
VIEWER = {"X-User-Id": "doc-ver-viewer", "X-User-Roles": "viewer"}


# ---------------------------------------------------------------------------
# 造数 / 请求辅助
# ---------------------------------------------------------------------------


def _docxBytes(*, body: str = "<doc/>") -> bytes:
    """最小合法 docx（PK 魔数 + zip 容器）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", body)
    return buf.getvalue()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _FakeMinio:
    """最小 MinIO 替身：只实现接收管线需要的桶/对象操作。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.putCalls: list[dict[str, Any]] = []

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content
        self.putCalls.append(
            {
                "bucket": bucket,
                "objectName": objectName,
                "content": content,
                "length": length,
                "contentType": content_type,
            }
        )

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """打开异步开关（默认 False ⇒ 换版端点会 409）。"""
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def _seedCatalog(
    db: AsyncSession,
    *,
    securityLevel: str = "L1",
    publishedSha: str | None = None,
    publishedLabel: str = "v1.0",
    withPointer: bool = True,
) -> tuple[int, int | None]:
    """造一张目录（可选带一行 PUBLISHED 初始版本 + 发布指针）。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    storageUrl = f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.docx" if publishedSha else None
    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="ver-sample.docx",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level=securityLevel,
        storage_url=storageUrl,
        content_hash=publishedSha,
        mime_type=_DOCX_MIME if publishedSha else None,
        file_size=4096 if publishedSha else None,
    )
    db.add(catalog)
    await db.flush()
    versionId: int | None = None
    if publishedSha:
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label=publishedLabel,
            source_key=storageUrl,
            sha256=publishedSha,
            mime_type=_DOCX_MIME,
            file_size=4096,
            status=VERSION_STATUS_PUBLISHED,
        )
        db.add(version)
        await db.flush()
        versionId = version.id
        if withPointer:
            catalog.published_version_id = version.id
    await db.commit()
    return catalog.id, versionId


async def _seedVersion(
    db: AsyncSession,
    catalogId: int,
    *,
    versionNo: int,
    label: str,
    sha: str | None,
    status: str,
    effectiveAt: date | None = None,
    createdBy: str | None = "seed-user",
) -> int:
    """直接种一行版本（用于 GET /versions 的多状态铺排）。"""
    from app.domain.document_pipeline_models import DocumentVersion

    version = DocumentVersion(
        catalog_id=catalogId,
        version_no=versionNo,
        version_label=label,
        source_key=f"s3://{_BUCKET}/seed/{uuid.uuid4().hex}.docx",
        sha256=sha,
        mime_type=_DOCX_MIME if sha else None,
        file_size=4096 if sha else None,
        effective_at=effectiveAt,
        created_by=createdBy,
        status=status,
    )
    db.add(version)
    await db.commit()
    await db.refresh(version)
    return version.id


async def _seedJob(
    db: AsyncSession, catalogId: int, *, state: str = "QUEUED"
) -> int:
    from app.domain.document_pipeline_models import DocumentProcessingJob

    job = DocumentProcessingJob(
        catalog_id=catalogId,
        stage="PARSE",
        state=state,
        attempt=0,
        priority=0,
        next_run_at=datetime.now(UTC),
        error_code="DOCUMENT_PIPELINE_FAILED" if state == "FAILED" else None,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job.id


async def _postVersion(
    client: AsyncClient,
    catalogId: int,
    *,
    key: str = "ver-key",
    body: bytes | None = None,
    versionLabel: str | None = None,
    effectiveDate: str | None = None,
    headers: dict[str, str] | None = None,
    filename: str = "ver.docx",
    mime: str = _DOCX_MIME,
    withKey: bool = True,
) -> Any:
    data: dict[str, str] = {}
    if versionLabel is not None:
        data["versionLabel"] = versionLabel
    if effectiveDate is not None:
        data["effectiveDate"] = effectiveDate
    hdrs = dict(headers if headers is not None else ADMIN)
    if withKey:
        hdrs["Idempotency-Key"] = key
    return await client.post(
        f"{_PATH}/{catalogId}/versions",
        files={"file": (filename, body or _docxBytes(), mime)},
        data=data,
        headers=hdrs,
    )


def _assertReceipt(
    body: dict, catalogId: int, *, versionNo: int, versionLabel: str
) -> None:
    """202 回执的冻结契约（camelCase 键，逐项断言）。"""
    assert set(body) == {
        "catalogId",
        "versionId",
        "versionNo",
        "versionLabel",
        "jobId",
        "sourceStatus",
        "processingStatus",
        "publishedStatus",
        "parseProfile",
    }
    assert body["catalogId"] == catalogId
    assert body["versionId"]
    assert body["versionNo"] == versionNo
    assert body["versionLabel"] == versionLabel
    assert body["jobId"]
    assert body["sourceStatus"] == "STORED"
    assert body["processingStatus"] == "QUEUED"
    assert body["publishedStatus"] == "PENDING"
    assert body["parseProfile"] == "AUTO"


# ---------------------------------------------------------------------------
# 1) 换版全链路
# ---------------------------------------------------------------------------


async def test_change_version_creates_pending_row_and_queued_job(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """202 回执 + DB：新 PENDING v2 与旧 PUBLISHED v1 **并存** + QUEUED job。

    登记**不**翻转 PUBLISHED（切换在 Worker 成功，Task 5）；发布指针不动。
    """
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        DocumentProcessingJob,
        DocumentUploadIntent,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    oldBody = _docxBytes(body="<old/>")
    newBody = _docxBytes(body="<new/>")
    catalogId, publishedVersionId = await _seedCatalog(
        dbSession, publishedSha=_sha(oldBody), publishedLabel="v1.0"
    )

    resp = await _postVersion(
        client, catalogId, key="ver-full", body=newBody, versionLabel="v2.0"
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    _assertReceipt(body, catalogId, versionNo=2, versionLabel="v2.0")

    rows = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.version_no.asc())
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert [r.version_no for r in rows] == [1, 2]
    assert rows[0].id == publishedVersionId
    assert rows[0].status == VERSION_STATUS_PUBLISHED, (
        "登记不翻转现行版本：旧 PUBLISHED 必须保持 PUBLISHED（切换在 Worker）"
    )
    assert rows[1].status == VERSION_STATUS_PENDING
    assert rows[0].sha256 != rows[1].sha256

    assert rows[1].version_label == "v2.0"
    assert rows[1].sha256 == _sha(newBody)
    assert rows[1].file_size > 0
    assert rows[1].mime_type == _DOCX_MIME
    assert rows[1].source_key.startswith("s3://")
    assert rows[1].created_by == ADMIN["X-User-Id"]

    catalog = (
        await dbSession.execute(
            select(DocumentCatalog)
            .where(DocumentCatalog.id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert catalog.published_version_id == publishedVersionId, (
        "本端点不切发布指针（切换发生在 Worker 成功）"
    )

    job = (
        await dbSession.execute(
            select(DocumentProcessingJob)
            .where(DocumentProcessingJob.catalog_id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert job.id == body["jobId"]
    assert job.state == "QUEUED"
    assert job.stage == "PARSE"

    intent = (
        await dbSession.execute(
            select(DocumentUploadIntent).where(
                DocumentUploadIntent.idempotency_key == "ver-full"
            )
        )
    ).scalars().one()
    assert intent.actor_scope == f"version:{ADMIN['X-User-Id']}"
    assert intent.state == "COMMITTED"
    assert intent.response_ref == body


# ---------------------------------------------------------------------------
# 2) 同字节守卫
# ---------------------------------------------------------------------------


async def test_same_bytes_409_mentions_current_version_label(
    client: AsyncClient, fakeMinio: _FakeMinio, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """与当前活动版本同 sha256 ⇒ 409，detail 含当前 versionLabel。"""
    from app.domain.document_pipeline_models import DocumentVersion

    sameBody = _docxBytes(body="<same/>")
    catalogId, _ = await _seedCatalog(
        dbSession, publishedSha=_sha(sameBody), publishedLabel="v2.3"
    )

    resp = await _postVersion(client, catalogId, key="ver-same", body=sameBody)

    assert resp.status_code == 409, resp.text
    assert "v2.3" in resp.text
    assert "内容相同" in resp.text
    # 被拒绝的请求不得留下孤儿对象（内容寻址键含文件名）。
    objectName = f"sources/{_sha(sameBody)[:2]}/{_sha(sameBody)}/ver.docx"
    assert (_BUCKET, objectName) not in fakeMinio.objects
    versions = (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.catalog_id == catalogId
            )
        )
    ).scalars().all()
    assert len(versions) == 1, "409 不得登记新版本行"


async def test_same_bytes_guard_follows_published_pointer_not_pending_row(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """同字节守卫只认 ``catalog.published_version_id``，不认残留 PENDING 行。

    旧 PUBLISHED + 残留 PENDING（FAILED 任务）可并存（谓词只约束 PENDING）；
    上传与 **PENDING** 行同字节 ≠ 与当前发布版本同字节 ⇒ 允许（202），
    并把残留 PENDING 置 SUPERSEDED。
    """
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        DocumentVersion,
    )

    oldBody = _docxBytes(body="<published-old/>")
    pendingBody = _docxBytes(body="<residual-pending/>")
    catalogId, publishedId = await _seedCatalog(
        dbSession, publishedSha=_sha(oldBody), publishedLabel="v1.0"
    )
    pendingId = await _seedVersion(
        dbSession, catalogId, versionNo=2, label="v2.0",
        sha=_sha(pendingBody), status=VERSION_STATUS_PENDING,
    )
    await _seedJob(dbSession, catalogId, state="FAILED")

    resp = await _postVersion(
        client, catalogId, key="ver-guard-pointer",
        body=pendingBody, versionLabel="v3.0",
    )

    assert resp.status_code == 202, resp.text
    _assertReceipt(resp.json(), catalogId, versionNo=3, versionLabel="v3.0")

    rows = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.version_no.asc())
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert [r.status for r in rows] == [
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        VERSION_STATUS_PENDING,
    ]
    assert rows[0].id == publishedId and rows[1].id == pendingId


# ---------------------------------------------------------------------------
# 3) 终态任务后残留 PENDING
# ---------------------------------------------------------------------------


async def test_residual_pending_superseded_and_version_no_increments(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """FAILED 后残留 PENDING：旧 PENDING 置 SUPERSEDED，新行 version_no 递增。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_SUPERSEDED,
        DocumentVersion,
    )

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    oldPendingId = await _seedVersion(
        dbSession,
        catalogId,
        versionNo=1,
        label="v1.0",
        sha=_sha(_docxBytes(body="<pending-old/>")),
        status=VERSION_STATUS_PENDING,
    )
    await _seedJob(dbSession, catalogId, state="FAILED")

    newBody = _docxBytes(body="<pending-new/>")
    resp = await _postVersion(
        client, catalogId, key="ver-residual", body=newBody, versionLabel="v2.0"
    )

    assert resp.status_code == 202, resp.text  # job 已终态 ⇒ 不是 dedup
    body = resp.json()
    _assertReceipt(body, catalogId, versionNo=2, versionLabel="v2.0")

    rows = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .order_by(DocumentVersion.version_no.asc())
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert rows[0].id == oldPendingId
    assert rows[0].status == VERSION_STATUS_SUPERSEDED
    assert rows[1].status == VERSION_STATUS_PENDING
    assert rows[1].version_no == 2


# ---------------------------------------------------------------------------
# 4) 活动任务 ⇒ 409 dedup
# ---------------------------------------------------------------------------


async def test_active_job_409_deduplicated(
    client: AsyncClient, fakeMinio: _FakeMinio, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """已有 QUEUED 活动任务 ⇒ 409 + deduplicated=true + 既有 jobId。"""
    from app.domain.document_pipeline_models import DocumentVersion

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    jobId = await _seedJob(dbSession, catalogId, state="QUEUED")

    resp = await _postVersion(client, catalogId, key="ver-dedup")

    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body["deduplicated"] is True
    assert body["jobId"] == jobId
    assert "已有处理中的任务" in body["detail"]
    assert (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.catalog_id == catalogId
            )
        )
    ).scalars().all() == [], "dedup 不得登记版本行"


# ---------------------------------------------------------------------------
# 5) ACL
# ---------------------------------------------------------------------------


async def test_acl_non_admin_403_missing_catalog_404_and_no_clearance_403(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """非 admin ⇒ 403；目录不存在 ⇒ 404；GET 无密级 ⇒ 403。"""
    catalogId, _ = await _seedCatalog(dbSession)

    # 非 admin：requireAdmin 在密级检查之前直接 403。
    resp = await _postVersion(
        client, catalogId, key="ver-viewer", headers=VIEWER
    )
    assert resp.status_code == 403, resp.text

    # 目录不存在 ⇒ 404（admin 有全密级，404 来自 getDocument）。
    resp = await _postVersion(client, 987654321, key="ver-missing")
    assert resp.status_code == 404, resp.text

    resp = await client.get(f"{_PATH}/987654321/versions", headers=ADMIN)
    assert resp.status_code == 404, resp.text

    # GET 的密级闸：viewer 只到 L1 ⇒ L3 目录 403。
    l3CatalogId, _ = await _seedCatalog(dbSession, securityLevel="L3")
    resp = await client.get(f"{_PATH}/{l3CatalogId}/versions", headers=VIEWER)
    assert resp.status_code == 403, resp.text


# ---------------------------------------------------------------------------
# 6) 降级开关
# ---------------------------------------------------------------------------


async def test_async_switch_off_409(
    client: AsyncClient, dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DOCUMENT_ASYNC_ENABLED=false ⇒ 409，文案含「暂未启用」。"""
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "false")
    getSettings.cache_clear()
    catalogId, _ = await _seedCatalog(dbSession)

    resp = await _postVersion(client, catalogId, key="ver-off")

    assert resp.status_code == 409, resp.text
    assert "暂未启用" in resp.text
    getSettings.cache_clear()


# ---------------------------------------------------------------------------
# 7) 接收管线边界
# ---------------------------------------------------------------------------


async def test_oversize_413_and_forged_suffix_400(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超边界 ⇒ 413；声明 pdf 但内容非 PDF ⇒ 400（大小上限临时压到 16 字节）。"""
    monkeypatch.setattr(
        "app.services.document_receive.MAX_UPLOAD_BYTES", 16
    )
    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)

    resp = await _postVersion(
        client,
        catalogId,
        key="ver-big",
        body=b"x" * 17,
        filename="big.txt",
        mime="text/plain",
    )
    assert resp.status_code == 413, resp.text
    assert "MB" in resp.text

    resp = await _postVersion(
        client,
        catalogId,
        key="ver-forge",
        body=b"not-a-pdf",
        filename="fake.pdf",
        mime="application/pdf",
    )
    assert resp.status_code == 400, resp.text


# ---------------------------------------------------------------------------
# 8) GET versions
# ---------------------------------------------------------------------------


async def test_get_versions_desc_order_fields_and_all_statuses(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """version_no 降序 + 字段齐全（nulls 保留）+ 三种状态同 catalog 呈现。

    ``status = 'PENDING'`` 只约束 PENDING ⇒ PENDING 与 PUBLISHED 可并存，
    一个 catalog 即可覆盖换版进行中的真实形态。
    """
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
    )

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    await _seedVersion(
        dbSession, catalogId, versionNo=1, label="v1.0",
        sha="a" * 64, status=VERSION_STATUS_SUPERSEDED,
        effectiveAt=date(2026, 1, 2), createdBy="user-a",
    )
    await _seedVersion(
        dbSession, catalogId, versionNo=2, label="v2.0",
        sha=None, status=VERSION_STATUS_PUBLISHED,
        createdBy=None,
    )
    await _seedVersion(
        dbSession, catalogId, versionNo=3, label="v3.0",
        sha="b" * 64, status=VERSION_STATUS_PENDING,
    )

    resp = await client.get(f"{_PATH}/{catalogId}/versions", headers=VIEWER)
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert [r["versionNo"] for r in rows] == [3, 2, 1]
    assert set(rows[0]) == {
        "id", "versionNo", "versionLabel", "status", "sha256", "mimeType",
        "fileSize", "effectiveAt", "createdBy", "createdAt",
    }
    assert [r["status"] for r in rows] == [
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
    ], "换版进行中：PENDING 与 PUBLISHED 必须可同 catalog 呈现"
    assert rows[0]["effectiveAt"] is None
    assert rows[1]["sha256"] is None, "nulls 必须保留"
    assert rows[1]["createdBy"] is None
    assert datetime.fromisoformat(rows[1]["createdAt"]).tzinfo is not None
    assert rows[2]["effectiveAt"] == "2026-01-02"
    assert rows[2]["createdBy"] == "user-a"


# ---------------------------------------------------------------------------
# 9) 指针 NULL 的存量目录
# ---------------------------------------------------------------------------


async def test_pointer_null_catalog_gets_version_one(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """无版本行、指针 NULL 的存量目录 ⇒ 跳过同字节守卫、version_no=1。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    newBody = _docxBytes(body="<first-version/>")

    resp = await _postVersion(
        client, catalogId, key="ver-null-pointer", body=newBody
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    _assertReceipt(body, catalogId, versionNo=1, versionLabel="v1.0")

    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert version.version_no == 1
    assert version.status == VERSION_STATUS_PENDING

    catalog = (
        await dbSession.execute(
            select(DocumentCatalog)
            .where(DocumentCatalog.id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert catalog.published_version_id is None, "登记不切指针"


# ---------------------------------------------------------------------------
# 幂等
# ---------------------------------------------------------------------------


async def test_missing_idempotency_key_400(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """缺少 Idempotency-Key ⇒ 400（与 upload-async 同口径）。"""
    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)

    resp = await _postVersion(
        client, catalogId, body=_docxBytes(body="<nokey/>"), withKey=False
    )

    assert resp.status_code == 400, resp.text
    assert "Idempotency-Key" in resp.text


async def test_same_key_same_content_replays_receipt(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """同键同内容：第二次 200，回执逐字节一致，不重复登记。"""
    from app.domain.document_pipeline_models import DocumentVersion

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    body = _docxBytes(body="<replay/>")

    first = await _postVersion(
        client, catalogId, key="ver-replay", body=body, versionLabel="v2.0"
    )
    assert first.status_code == 202, first.text

    second = await _postVersion(
        client, catalogId, key="ver-replay", body=body, versionLabel="v2.0"
    )

    assert second.status_code == 200, second.text
    assert second.json() == first.json()
    rows = (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.catalog_id == catalogId
            )
        )
    ).scalars().all()
    assert len(rows) == 1, "重放不得重复登记版本行"


async def test_same_key_different_content_409(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """同键不同内容 ⇒ 409（幂等冲突），且不新增版本行。"""
    from app.domain.document_pipeline_models import DocumentVersion

    catalogId, _ = await _seedCatalog(dbSession, withPointer=False)
    first = await _postVersion(
        client, catalogId, key="ver-conflict", body=_docxBytes(body="<a/>")
    )
    assert first.status_code == 202, first.text

    second = await _postVersion(
        client, catalogId, key="ver-conflict", body=_docxBytes(body="<b/>")
    )

    assert second.status_code == 409, second.text
    assert "幂等冲突" in second.text
    rows = (
        await dbSession.execute(
            select(DocumentVersion).where(
                DocumentVersion.catalog_id == catalogId
            )
        )
    ).scalars().all()
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# 批 1（Task 5）：换版全链路 —— Worker 成功后原子发布切换
# ---------------------------------------------------------------------------


async def test_change_version_worker_publishes_atomically(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST versions 202 → Worker 消费 → SUCCEEDED ⇒ 原子切换全部落地。

    验收口径（同一事务语义）：
    - 切换前：catalog 投影仍是旧版本（pointer / version / storage_url / hash 全旧）；
    - 切换后：旧行 SUPERSEDED、新行 PUBLISHED、pointer 指向新行，
      version/storage_url/content_hash/effective_date/mime_type/file_size/
      vectorized_at 全部刷新为新版本值；
    - Worker 读的是**新 PENDING 版本的原件**（source_key），不是旧 storage_url。

    解析 / embedding / Milvus 打桩，只保留真实 DB 状态与 Worker 编排。
    """
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog
    from app.infrastructure import database as dbModule
    from app.services.document_parser import TextBlock
    from app.workers import document_worker

    factory = dbModule.getSessionFactory()
    oldBody = _docxBytes(body="<old/>")
    newBody = _docxBytes(body="<new/>")
    catalogId, oldVersionId = await _seedCatalog(
        dbSession, publishedSha=_sha(oldBody), publishedLabel="v1.0"
    )

    resp = await _postVersion(
        client,
        catalogId,
        key="ver-worker",
        body=newBody,
        versionLabel="v2.0",
        effectiveDate="2026-01-02",
    )
    assert resp.status_code == 202, resp.text
    receipt = resp.json()
    newVersionId = receipt["versionId"]
    assert receipt["versionNo"] == 2

    # --- 切换前：登记不动投影（旧版本继续服务） ---
    async with factory() as session:
        before = (
            await session.execute(
                select(DocumentCatalog)
                .where(DocumentCatalog.id == catalogId)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
    assert before.published_version_id == oldVersionId, "Worker 发布前指针不动"
    assert before.version == "v1.0"
    assert before.content_hash == _sha(oldBody)

    # --- Worker 执行（解析/embedding/Milvus 打桩，读源入参可观测） ---
    async def spyReadSource(url: str | None) -> bytes:
        readCalls.append(url or "")
        # 字节必须与**被处理版本**（v2 = newBody）的 sha256 自洽
        # （批 5b：Worker 校验原件字节哈希）
        return newBody

    async def fakeParse(
        content: bytes, mime: str, filename: str
    ) -> list[TextBlock]:
        return [
            TextBlock(
                text="stub", page_number=1, section_name=None, paragraph_no=1
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", spyReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunks", lambda documentId: None
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)

    readCalls: list[str] = []
    result = await document_worker.runOnce(
        dbModule.getSessionFactory(), workerId="ver-worker"
    )
    assert result == "succeeded"

    async with factory() as session:
        versions = (
            await session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalogId)
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
    byId = {row.id: row for row in versions}
    assert byId[oldVersionId].status == VERSION_STATUS_SUPERSEDED, (
        "旧 PUBLISHED 必须在同一事务里让位"
    )
    assert byId[newVersionId].status == VERSION_STATUS_PUBLISHED
    assert readCalls == [byId[newVersionId].source_key], (
        "Worker 必须读新 PENDING 版本的原件（source_key）"
    )

    async with factory() as session:
        after = (
            await session.execute(
                select(DocumentCatalog)
                .where(DocumentCatalog.id == catalogId)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
    assert after.published_version_id == newVersionId, "pointer 必须切到新版本"
    assert after.version == "v2.0"
    assert after.storage_url == byId[newVersionId].source_key
    assert after.content_hash == _sha(newBody)
    assert after.mime_type == _DOCX_MIME
    assert after.file_size == byId[newVersionId].file_size
    assert after.file_size > 0
    assert after.effective_date == date(2026, 1, 2)
    assert after.vectorized_at is not None


# ---------------------------------------------------------------------------
# 批 1（终审 Important #2）：FAILED 换版的 RETRY 重读残留 PENDING 版本
# ---------------------------------------------------------------------------


async def test_retry_after_failed_change_version_completes_residual_pending(
    client: AsyncClient,
    dbSession: AsyncSession,
    asyncEnabled: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FAILED 换版后 RETRY ⇒ 重读**残留 PENDING 版本**原件并完成该次换版。

    场景：换版 job 失败 ⇒ 残留 PENDING v2、旧 v1 仍 PUBLISHED、指针仍指 v1。
    RETRY（attempt 归零）后 Worker 快照必须优先 PENDING ⇒ 读 **v2 的
    source_key**（不是 v1 / ``storage_url``）；成功后 v2 PUBLISHED、
    v1 SUPERSEDED、指针切 v2 —— 即完成管理员被打断的那次换版。
    批 1 没有「取消版本」API（批 3 范围），RETRY 就是继续该 job。
    """

    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        VERSION_STATUS_PUBLISHED,
        VERSION_STATUS_SUPERSEDED,
        DocumentProcessingJob,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog
    from app.infrastructure import database as dbModule
    from app.services.document_parser import TextBlock
    from app.workers import document_worker

    publishedBody = _docxBytes(body="<published-v1/>")
    catalogId, publishedVersionId = await _seedCatalog(
        dbSession, publishedSha=_sha(publishedBody), publishedLabel="v1.0"
    )
    pendingSource = f"s3://{_BUCKET}/seed/pending-{uuid.uuid4().hex}.docx"
    pendingVersionId = await _seedVersion(
        dbSession,
        catalogId,
        versionNo=2,
        label="v2.0",
        # sha 必须与 Worker 读到的源字节自洽（批 5b 字节哈希回验）
        sha=_sha(b"stub-bytes"),
        status=VERSION_STATUS_PENDING,
    )
    # _seedVersion 生成随机 source_key ⇒ 改写成可断言的 fileB 键（≠ v1 的键）。
    pendingRow = (
        await dbSession.execute(
            select(DocumentVersion).where(DocumentVersion.id == pendingVersionId)
        )
    ).scalars().one()
    pendingRow.source_key = pendingSource
    await dbSession.commit()

    failedJobId = await _seedJob(dbSession, catalogId, state="FAILED")
    # 真实 FAILED 终态计数 attempt>=3（RETRY 必须归零）。
    failedRow = (
        await dbSession.execute(
            select(DocumentProcessingJob).where(
                DocumentProcessingJob.id == failedJobId
            )
        )
    ).scalars().one()
    failedRow.attempt = 3
    await dbSession.commit()

    # --- RETRY 走 API：attempt 归零 + 回 QUEUED ---
    resp = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "RETRY", "idempotencyKey": "ver-retry-pending"},
    )
    assert resp.status_code == 202, resp.text
    assert resp.json() == {
        "jobId": failedJobId,
        "deduplicated": False,
        "state": "QUEUED",
    }
    async with dbModule.getSessionFactory()() as session:
        retried = await session.get(DocumentProcessingJob, failedJobId)
        assert retried is not None
        assert retried.state == "QUEUED"
        assert retried.attempt == 0, "RETRY 必须归零 attempt（退避阶梯复活）"

    # --- Worker 执行：只钉读源身份 + 完整切换（解析/embedding/Milvus 打桩） ---
    readCalls: list[str] = []

    async def spyReadSource(url: str | None) -> bytes:
        readCalls.append(url or "")
        return b"stub-bytes"

    async def fakeParse(
        content: bytes, mime: str, filename: str
    ) -> list[TextBlock]:
        return [
            TextBlock(
                text="stub", page_number=1, section_name=None, paragraph_no=1
            )
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", spyReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunks", lambda documentId: None
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)

    result = await document_worker.runOnce(
        dbModule.getSessionFactory(), workerId="ver-retry-worker"
    )
    assert result == "succeeded"
    assert readCalls == [pendingSource], (
        "RETRY 必须重读残留 PENDING 版本的原件（不是发布版 v1 的源）"
    )

    async with dbModule.getSessionFactory()() as session:
        versions = (
            await session.execute(
                select(DocumentVersion)
                .where(DocumentVersion.catalog_id == catalogId)
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
        catalog = (
            await session.execute(
                select(DocumentCatalog)
                .where(DocumentCatalog.id == catalogId)
                .execution_options(populate_existing=True)
            )
        ).scalars().one()
    byId = {row.id: row for row in versions}
    assert byId[publishedVersionId].status == VERSION_STATUS_SUPERSEDED
    assert byId[pendingVersionId].status == VERSION_STATUS_PUBLISHED
    assert catalog.published_version_id == pendingVersionId
    assert catalog.storage_url == pendingSource
    assert catalog.version == "v2.0"


# ---------------------------------------------------------------------------
# 批 2a：REINDEX ⇒ 新 parse_run + supersedes 审计链（旧块行保留）
# ---------------------------------------------------------------------------


async def test_reindex_creates_new_parse_run_with_supersedes_chain(
    client: AsyncClient,
    dbSession: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REINDEX 重跑 Worker ⇒ run_no=2、supersedes_id=run1.id、旧块行一行不少。

    审计链语义：新 run 指向该版本**当前最新 run**（含 FAILED）；旧 run 与其
    块行是不可变历史，REINDEX 只追加、不覆盖。
    """

    from app.domain.document_pipeline_models import (
        PARSE_STATUS_READY,
        DocumentBlock,
        DocumentParseRun,
    )
    from app.infrastructure import database as dbModule
    from app.services.document_parser import TextBlock
    from app.workers import document_worker

    catalogId, versionId = await _seedCatalog(
        dbSession, publishedSha=_sha(b"stub-bytes"), publishedLabel="v1.0"
    )
    assert versionId is not None, "落盘前提：活动版本非空"

    async def fakeReadSource(url: str | None) -> bytes:
        return b"stub-bytes"

    async def fakeParse(
        content: bytes, mime: str, filename: str
    ) -> list[TextBlock]:
        return [
            TextBlock("第一段落", 1, "第一章", 1),
            TextBlock("第二段落", 1, None, 2),
        ]

    class _FixedEmbedding:
        async def generateEmbedding(self, text: str, **_kw)-> list[float]:
            return [0.1, 0.2]

    import app.infrastructure.milvus_client as milvusModule
    import app.services.rag_service as ragModule

    monkeypatch.setattr(
        "app.services.document_source_service.readSourceBytes", fakeReadSource
    )
    monkeypatch.setattr("app.services.document_parser.parse_document", fakeParse)
    monkeypatch.setattr(ragModule, "_getEmbeddingService", lambda: _FixedEmbedding())
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda documentId: [])
    monkeypatch.setattr(
        milvusModule, "deleteDocumentChunks", lambda documentId: None
    )
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda records: None)

    factory = dbModule.getSessionFactory()

    # --- 第一次索引：REINDEX 登记 job → Worker 产生 run1 ---
    resp1 = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "reindex-run-1"},
    )
    assert resp1.status_code == 202, resp1.text
    assert resp1.json()["deduplicated"] is False
    assert await document_worker.runOnce(factory, workerId="reindex-w1") == "succeeded"

    # --- 第二次索引：REINDEX 追加 run2 ---
    resp2 = await client.post(
        f"/api/v1/documents/{catalogId}/jobs",
        headers=ADMIN,
        json={"kind": "REINDEX", "idempotencyKey": "reindex-run-2"},
    )
    assert resp2.status_code == 202, resp2.text
    assert resp2.json()["deduplicated"] is False, "run1 已 SUCCEEDED ⇒ 不活动、不去重"
    assert await document_worker.runOnce(factory, workerId="reindex-w2") == "succeeded"

    async with factory() as session:
        runs = list(
            (
                await session.execute(
                    select(DocumentParseRun)
                    .where(DocumentParseRun.version_id == versionId)
                    .order_by(DocumentParseRun.run_no.asc())
                    .execution_options(populate_existing=True)
                )
            ).scalars().all()
        )
        blocks = list(
            (
                await session.execute(
                    select(DocumentBlock)
                    .where(DocumentBlock.parse_run_id.in_([r.id for r in runs]))
                    .order_by(
                        DocumentBlock.parse_run_id.asc(), DocumentBlock.block_no.asc()
                    )
                    .execution_options(populate_existing=True)
                )
            ).scalars().all()
        )

    assert [r.run_no for r in runs] == [1, 2]
    run1, run2 = runs
    assert run1.quality_status == PARSE_STATUS_READY
    assert run1.supersedes_id is None
    assert run2.quality_status == PARSE_STATUS_READY
    assert run2.supersedes_id == run1.id, "新 run 指向上一 run（审计链不断）"
    assert run2.block_count == run1.block_count == 2

    run1Blocks = [b for b in blocks if b.parse_run_id == run1.id]
    run2Blocks = [b for b in blocks if b.parse_run_id == run2.id]
    assert len(run1Blocks) == 2, "REINDEX 不得删除/覆盖旧 run 的块行"
    assert len(run2Blocks) == 2
    assert [b.block_id for b in run1Blocks] == ["b_1_0001", "b_1_0002"]
    assert [b.block_id for b in run2Blocks] == ["b_2_0001", "b_2_0002"]
