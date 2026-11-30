"""upload-async 端点：202/201/幂等重放/409/503/魔数/zip 预算/降级开关。

真实 PostgreSQL + 完整 API 链路；MinIO 用进程内假客户端（只实现本端点
用到的 stat/put/remove/bucket）。每个测试前 conftest 会 TRUNCATE 全库。
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from collections.abc import Iterator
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
_PATH = "/api/v1/documents/upload-async"
_BUCKET = "qa-knowledge-sources"


def _docxBytes(*, body: str = "<doc/>") -> bytes:
    """最小合法 docx（PK 魔数 + zip 容器）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", body)
    return buf.getvalue()


class _FakeMinio:
    """最小 MinIO 替身：只实现本端点需要的桶/对象操作。"""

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
    """打开异步上传开关（默认 False ⇒ 端点会 409）。"""
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def _postDocx(
    client: AsyncClient,
    *,
    key: str,
    body: bytes | None = None,
    processingMode: str = "INDEX",
    filename: str = "t.docx",
    parseProfile: str | None = None,
) -> Any:
    data: dict[str, str] = {
        "documentType": "contract",
        "processingMode": processingMode,
    }
    if parseProfile is not None:
        data["parseProfile"] = parseProfile
    return await client.post(
        _PATH,
        files={"file": (filename, body or _docxBytes(), _DOCX_MIME)},
        data=data,
        headers={"Idempotency-Key": key},
    )


async def test_upload_async_returns_202_with_job(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """INDEX 模式：202 + STORED/QUEUED + jobId；intent/catalog/job 三行落库。"""
    from app.domain.document_pipeline_models import (
        DocumentProcessingJob,
        DocumentUploadIntent,
    )

    resp = await _postDocx(client, key="k-1")

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["sourceStatus"] == "STORED"
    assert body["processingStatus"] == "QUEUED"
    assert body["searchStatus"] == "NOT_PUBLISHED"
    assert body["jobId"], "INDEX 模式必须登记处理任务"
    assert body["documentId"].startswith("DOC-")

    intent = (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().one()
    assert intent.state == "COMMITTED"
    assert intent.idempotency_key == "k-1"
    assert intent.response_ref == body

    job = (
        await dbSession.execute(select(DocumentProcessingJob))
    ).scalars().one()
    assert job.catalog_id == body["id"]
    assert job.state == "QUEUED"
    assert job.stage == "PARSE"


async def test_archive_only_returns_201_without_job(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """ARCHIVE_ONLY：201，只登记 catalog + intent，**无** job。"""
    from app.domain.document_pipeline_models import (
        DocumentProcessingJob,
        DocumentUploadIntent,
    )

    resp = await _postDocx(
        client, key="k-2", processingMode="ARCHIVE_ONLY", filename="t2.docx"
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["processingStatus"] == "ARCHIVED"
    assert body.get("jobId") is None

    intent = (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().one()
    assert intent.state == "COMMITTED"
    assert (await dbSession.execute(select(DocumentProcessingJob))).scalars().all() == []


async def test_same_key_same_content_replays_receipt(
    client: AsyncClient, asyncEnabled: None
) -> None:
    """同键同内容：第二次返回 200，回执与首次逐字节一致，不重复入队。

    ⚠️ zip 字节必须**只生成一次**再两次复用：每次现造 zip 的 DOS 时间戳
    （2 秒粒度）可能落在不同字节 ⇒ 指纹其实不同 ⇒ 服务端正确地 409，
    表现为 ~20% 偶发红。这是测试造数问题，不是端点行为问题。
    """
    body = _docxBytes()
    first = await _postDocx(client, key="k-3", body=body)
    assert first.status_code == 202, first.text

    second = await _postDocx(client, key="k-3", body=body)

    assert second.status_code == 200, second.text
    assert second.json() == first.json()


async def test_same_key_different_content_409(
    client: AsyncClient, fakeMinio: _FakeMinio, asyncEnabled: None
) -> None:
    """同键不同内容：409（幂等键复用了另一份内容），且新对象被补偿删除。"""
    first = await _postDocx(client, key="k-3")
    assert first.status_code == 202, first.text

    otherBody = _docxBytes(body="<other/>")
    second = await _postDocx(client, key="k-3", body=otherBody)

    assert second.status_code == 409, second.text
    contentHash = hashlib.sha256(otherBody).hexdigest()
    otherObject = f"sources/{contentHash[:2]}/{contentHash}/t.docx"
    assert (_BUCKET, otherObject) not in fakeMinio.objects, (
        "幂等冲突拒绝的请求不得留下孤儿对象"
    )


async def test_renamed_content_duplicate_409_removes_new_object(
    client: AsyncClient, fakeMinio: _FakeMinio, asyncEnabled: None
) -> None:
    """同内容改文件名再传 ⇒ 内容去重 409，且新文件名对象必须被补偿删除。"""
    body = _docxBytes()
    first = await _postDocx(
        client, key="k-dup-1", body=body, filename="a.docx"
    )
    assert first.status_code == 202, first.text

    second = await _postDocx(
        client, key="k-dup-2", body=body, filename="b.docx"
    )
    assert second.status_code == 409, second.text

    contentHash = hashlib.sha256(body).hexdigest()
    firstObject = f"sources/{contentHash[:2]}/{contentHash}/a.docx"
    secondObject = f"sources/{contentHash[:2]}/{contentHash}/b.docx"
    assert (_BUCKET, firstObject) in fakeMinio.objects, "已入库对象的源文件不应被误删"
    assert (_BUCKET, secondObject) not in fakeMinio.objects, (
        "被内容去重拒绝的改名上传不得留下孤儿对象"
    )


async def test_replay_with_renamed_filename_removes_new_object(
    client: AsyncClient, fakeMinio: _FakeMinio, asyncEnabled: None
) -> None:
    """同键同内容重放（200）但文件名不同 ⇒ 新对象必须被补偿删除。"""
    body = _docxBytes()
    first = await _postDocx(
        client, key="k-replay", body=body, filename="a.docx"
    )
    assert first.status_code == 202, first.text

    second = await _postDocx(
        client, key="k-replay", body=body, filename="b.docx"
    )
    assert second.status_code == 200, second.text
    assert second.json() == first.json()

    contentHash = hashlib.sha256(body).hexdigest()
    firstObject = f"sources/{contentHash[:2]}/{contentHash}/a.docx"
    secondObject = f"sources/{contentHash[:2]}/{contentHash}/b.docx"
    assert (_BUCKET, firstObject) in fakeMinio.objects, "回执所指的源文件不应被误删"
    assert (_BUCKET, secondObject) not in fakeMinio.objects, (
        "重放请求不得留下改名产生的孤儿对象"
    )


async def test_magic_bytes_mismatch_400(client: AsyncClient, asyncEnabled: None) -> None:
    """声明 pdf 但内容不是 %PDF- ⇒ 400（伪造后缀）。"""
    resp = await client.post(
        _PATH,
        files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
        data={"documentType": "contract"},
        headers={"Idempotency-Key": "k-4"},
    )

    assert resp.status_code == 400, resp.text


async def test_zip_budget_rejects_entry_explosion(
    client: AsyncClient, asyncEnabled: None
) -> None:
    """docx 条目数超过预算 ⇒ 400（zip 炸弹拦截）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(501):
            zf.writestr(f"word/part{i}.xml", "<x/>")
    resp = await client.post(
        _PATH,
        files={"file": ("bomb.docx", buf.getvalue(), _DOCX_MIME)},
        data={"documentType": "contract"},
        headers={"Idempotency-Key": "k-bomb"},
    )

    assert resp.status_code == 400, resp.text


async def test_degraded_switch_409(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """开关关闭 ⇒ 409，提示改用旧接口。"""
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "false")
    getSettings.cache_clear()

    resp = await _postDocx(client, key="k-5")

    assert resp.status_code == 409, resp.text


async def test_invalid_document_type_400(
    client: AsyncClient, asyncEnabled: None
) -> None:
    """非法 documentType ⇒ 400，绝不落库（否则共享列表端点 model_validate 500）。"""
    resp = await client.post(
        _PATH,
        files={"file": ("t.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "FOOBAR"},
        headers={"Idempotency-Key": "k-type"},
    )

    assert resp.status_code == 400, resp.text


async def test_invalid_security_level_400(
    client: AsyncClient, asyncEnabled: None
) -> None:
    """非法 securityLevel ⇒ 400（与 DocumentCreate 枚举校验同口径）。"""
    resp = await client.post(
        _PATH,
        files={"file": ("t.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "contract", "securityLevel": "L9"},
        headers={"Idempotency-Key": "k-sec"},
    )

    assert resp.status_code == 400, resp.text


async def test_upload_async_writes_create_audit(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """异步创建同样写 document_catalog 的 CREATE 审计（与同步链路口径一致）。"""
    from app.domain.models import AuditLog

    resp = await _postDocx(client, key="k-audit")
    assert resp.status_code == 202, resp.text
    catalogId = resp.json()["id"]

    rows = (
        await dbSession.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document_catalog",
                AuditLog.entity_id == catalogId,
                AuditLog.action == "CREATE",
            )
        )
    ).scalars().all()

    assert len(rows) == 1, "异步入库必须留下一条 CREATE 审计"
    assert rows[0].actor
    assert rows[0].after_json is not None
    assert rows[0].after_json["document_id"] == resp.json()["documentId"]


async def test_upload_async_index_creates_pending_version(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """INDEX 新目录登记 v1 版本行：PENDING，发布指针保持 NULL（等 Worker）。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PENDING,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    resp = await _postDocx(client, key="k-ver-index", filename="v.docx")
    assert resp.status_code == 202, resp.text
    catalogId = resp.json()["id"]

    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert version.version_no == 1
    assert version.version_label == "v1.0"
    assert version.status == VERSION_STATUS_PENDING
    assert version.source_key.startswith("s3://")
    assert version.sha256
    assert version.file_size > 0
    assert version.mime_type == _DOCX_MIME

    catalog = (
        await dbSession.execute(
            select(DocumentCatalog)
            .where(DocumentCatalog.id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert catalog.published_version_id is None, (
        "INDEX 文档在 Worker 发布前不得有发布指针"
    )


async def test_upload_async_archive_only_publishes_version_immediately(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """ARCHIVE_ONLY：v1 直接 PUBLISHED，且发布指针立即指向该行。"""
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    resp = await _postDocx(
        client,
        key="k-ver-archive",
        processingMode="ARCHIVE_ONLY",
        filename="va.docx",
    )
    assert resp.status_code == 201, resp.text
    catalogId = resp.json()["id"]

    version = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert version.status == VERSION_STATUS_PUBLISHED

    catalog = (
        await dbSession.execute(
            select(DocumentCatalog)
            .where(DocumentCatalog.id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().one()
    assert catalog.published_version_id == version.id, (
        "ARCHIVE_ONLY 业务版本即生效，指针必须立即指向 v1"
    )


async def test_upload_async_replay_does_not_duplicate_version_row(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """同键同内容重放（200）不得新增第二个版本行。"""
    from app.domain.document_pipeline_models import DocumentVersion

    body = _docxBytes()
    first = await _postDocx(client, key="k-ver-replay", body=body)
    assert first.status_code == 202, first.text
    catalogId = first.json()["id"]

    second = await _postDocx(client, key="k-ver-replay", body=body)
    assert second.status_code == 200, second.text

    rows = (
        await dbSession.execute(
            select(DocumentVersion)
            .where(DocumentVersion.catalog_id == catalogId)
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    assert len(rows) == 1, "重放请求不得重复登记版本行"



async def test_same_name_upload_returns_name_conflict_hint_not_409(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """**同名但不同内容** ⇒ 202 且回执带 nameConflict（提示用），**不阻断**。

    文档名不是唯一键（不同部门各交一份同名协议是合法的）⇒ 不能返回 409；
    但同名几乎总让用户分不清「更新」还是「新建」（用户 2026-11-29 反馈），
    故回执带上已存在的那份，前端据此提示「如需更新请用『换版』」。
    """
    first = await _postDocx(client, key="k-name-1", filename="采购与供应商控制程序.docx")
    assert first.status_code == 202, first.text
    assert first.json()["nameConflict"] is None, "首次上传不应有同名冲突"

    # 同名、内容不同（body 不同 ⇒ 不是内容去重）
    second = await _postDocx(
        client,
        key="k-name-2",
        body=_docxBytes(body="<doc2/>"),
        filename="采购与供应商控制程序.docx",
    )
    assert second.status_code == 202, second.text
    conflict = second.json()["nameConflict"]
    assert conflict is not None, "同名上传必须在回执里给出提示"
    assert conflict["documentId"] == first.json()["documentId"]
    assert conflict["documentName"] == "采购与供应商控制程序.docx"

    # 不同名 ⇒ 无提示
    third = await _postDocx(
        client, key="k-name-3", body=_docxBytes(body="<doc3/>"), filename="另一个文档.docx"
    )
    assert third.status_code == 202, third.text
    assert third.json()["nameConflict"] is None


async def test_same_name_different_content_still_creates_new_document(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """提示**不阻断**：同名不同内容确实落成两条文档（不做静默合并/覆盖）。"""
    from app.domain.models import DocumentCatalog

    await _postDocx(client, key="k-nc-a", filename="同名.docx")
    await _postDocx(
        client, key="k-nc-b", body=_docxBytes(body="<x/>"), filename="同名.docx"
    )

    rows = (
        await dbSession.execute(
            select(DocumentCatalog).where(DocumentCatalog.document_name == "同名.docx")
        )
    ).scalars().all()
    assert len(rows) == 2, "同名不同内容 = 两条独立文档（提示而非阻断）"


# ---------------------------------------------------------------------------
# 批 2b-ii Task 4：parseProfile 上传参数（零迁移 ⇒ 落 intent 的 response_ref）
# ---------------------------------------------------------------------------


async def test_upload_async_parses_profile_recorded(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """带 ``parseProfile=WORK_INSTRUCTION`` ⇒ 回执与 intent 的 JSONB 都能读到。

    本批只**记录**该值（Worker 忽略；2b-iii 的作业指导书模板管线消费）；
    零迁移约束下复用 ``document_upload_intent.response_ref`` 这个既有 JSONB。
    """
    from app.domain.document_pipeline_models import DocumentUploadIntent

    resp = await _postDocx(
        client, key="k-profile", parseProfile="WORK_INSTRUCTION"
    )

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["parseProfile"] == "WORK_INSTRUCTION"

    intent = (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().one()
    assert intent.response_ref == body
    assert intent.response_ref["parseProfile"] == "WORK_INSTRUCTION"


async def test_upload_async_parses_profile_defaults_auto(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """不传 ``parseProfile`` ⇒ 默认 AUTO（回执 + intent 一致）。"""
    from app.domain.document_pipeline_models import DocumentUploadIntent

    resp = await _postDocx(client, key="k-profile-default")

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["parseProfile"] == "AUTO"

    intent = (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().one()
    assert intent.response_ref["parseProfile"] == "AUTO"


async def test_upload_async_invalid_parse_profile_422(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    """非法 ``parseProfile`` ⇒ 422（DTO 边界 Literal 校验，绝不落库）。"""
    from app.domain.document_pipeline_models import DocumentUploadIntent

    resp = await _postDocx(
        client, key="k-profile-bad", parseProfile="WORK_INSTRUCTION_V2"
    )

    assert resp.status_code == 422, resp.text
    assert (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().all() == [], "校验失败不得落 intent"


async def test_same_key_same_content_different_profile_409(
    client: AsyncClient,
    fakeMinio: _FakeMinio,
    dbSession: AsyncSession,
    asyncEnabled: None,
) -> None:
    """同键**同内容**仅 ``parseProfile`` 不同 ⇒ 409（语义冲突，不得静默重放）。

    ``parseProfile`` 已纳入请求指纹；本用例是它唯一的行为锚点——若未来重构把
    该值从指纹元组里删掉，这里会变绿成 200 并回放**另一个档位**的回执。
    zip 字节只生成一次（见 ``test_same_key_same_content_replays_receipt`` 的
    时间戳说明）。第二次换文件名 ⇒ 产生新的内容寻址对象 ⇒ 必须补偿删除。
    """
    from app.domain.document_pipeline_models import DocumentUploadIntent

    body = _docxBytes()
    first = await _postDocx(
        client, key="k-profile-conflict", body=body, parseProfile="AUTO"
    )
    assert first.status_code == 202, first.text
    assert first.json()["parseProfile"] == "AUTO"

    second = await _postDocx(
        client,
        key="k-profile-conflict",
        body=body,
        filename="b.docx",
        parseProfile="WORK_INSTRUCTION",
    )

    assert second.status_code == 409, second.text
    assert "请求不同" in second.text, "内容相同、档位不同 ⇒ 文案不得声称「内容不同」"

    contentHash = hashlib.sha256(body).hexdigest()
    firstObject = f"sources/{contentHash[:2]}/{contentHash}/t.docx"
    secondObject = f"sources/{contentHash[:2]}/{contentHash}/b.docx"
    assert (_BUCKET, firstObject) in fakeMinio.objects, "已提交回执的源文件不得被误删"
    assert (_BUCKET, secondObject) not in fakeMinio.objects, (
        "幂等冲突拒绝的请求不得留下孤儿对象"
    )

    # 首次 intent 保持 COMMITTED + AUTO：冲突请求不得改写它。
    intent = (
        await dbSession.execute(select(DocumentUploadIntent))
    ).scalars().one()
    assert intent.state == "COMMITTED"
    assert intent.response_ref["parseProfile"] == "AUTO"
