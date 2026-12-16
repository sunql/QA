"""B02 · P0-04 V1.3：parseProfile 五路径与模板配置继承（真实 PG + API）。

覆盖任务书 B02.02/B02.03 与验收 X01/C07：

1. 换版端点保存 ``parseProfile``（请求→intent.response_ref→Worker 读取）；
2. 重解析/重索引任务无新 intent ⇒ 按 catalog 复用既有配置（不再丢成 AUTO）；
3. 模板重分配选择落 parse_run 配置（显式优先），复核 bundle 不再重识别覆盖；
4. 重解析新 run 兼容继承；模板配置冲突 ⇒ 待确认（不自动应用）；
5. 旧自动任务晚到不得覆盖已重分配的模板配置。
"""

from __future__ import annotations

import io
import uuid
import zipfile
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    DocumentParseRun,
    DocumentUploadIntent,
    ProcessStep,
    WorkbookIssue,
    WorkbookTemplate,
)
from app.infrastructure import database as dbModule
from app.services.workbook_persistence import (
    readParseProfileForJob,
    runWorkbookAssociation,
)
from app.tests.integration._workbook_review_support import (
    ADMIN,
    _getBundle,
    _reassign,
    _scenario,
    _stampingGrid,
)

_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_PATH = "/api/v1/documents"


def _docxBytes(*, body: str = "<doc/>") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", body)
    return buf.getvalue()


class _FakeMinio:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(self, bucket, objectName, data, length=None, content_type=None) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture(autouse=True)
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeMinio]:
    fake = _FakeMinio()
    monkeypatch.setattr("app.infrastructure.object_storage._getClient", lambda: fake)
    yield fake


@pytest.fixture
def asyncEnabled(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.config import getSettings

    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


async def _seedCatalogAndVersion(dbSession: AsyncSession):
    from app.domain.document_pipeline_models import (
        VERSION_STATUS_PUBLISHED,
        DocumentVersion,
    )
    from app.domain.models import DocumentCatalog

    oldBody = _docxBytes(body="<old/>")
    import hashlib

    sha = hashlib.sha256(oldBody).hexdigest()
    storageUrl = f"s3://qa-knowledge-sources/seed/{uuid.uuid4().hex}.docx"
    catalog = DocumentCatalog(
        document_id=f"DOC-{uuid.uuid4().hex[:12].upper()}",
        document_name="profile.docx",
        document_type="OTHER",
        version="v1.0",
        status="ACTIVE",
        security_level="L1",
        storage_url=storageUrl,
        content_hash=sha,
        mime_type=_DOCX_MIME,
        file_size=4096,
    )
    dbSession.add(catalog)
    await dbSession.flush()
    version = DocumentVersion(
        catalog_id=catalog.id,
        version_no=1,
        version_label="v1.0",
        source_key=storageUrl,
        sha256=sha,
        mime_type=_DOCX_MIME,
        file_size=4096,
        status=VERSION_STATUS_PUBLISHED,
    )
    dbSession.add(version)
    await dbSession.flush()
    catalog.published_version_id = version.id
    await dbSession.commit()
    return catalog


# ---------------------------------------------------------------------------
# 1) 换版端点：parseProfile 进入请求回执与 intent（T02 换版路径）
# ---------------------------------------------------------------------------


async def test_version_change_persists_parse_profile_for_worker(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    catalog = await _seedCatalogAndVersion(dbSession)
    newBody = _docxBytes(body="<new/>")

    resp = await client.post(
        f"{_PATH}/{catalog.id}/versions",
        files={"file": ("profile.docx", newBody, _DOCX_MIME)},
        data={"versionLabel": "v2.0", "parseProfile": "WORK_INSTRUCTION"},
        headers={**ADMIN, "Idempotency-Key": "p004-v13-version-profile"},
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["parseProfile"] == "WORK_INSTRUCTION"

    intent = (
        await dbSession.execute(
            select(DocumentUploadIntent).where(
                DocumentUploadIntent.idempotency_key == "p004-v13-version-profile"
            )
        )
    ).scalars().one()
    assert intent.response_ref["parseProfile"] == "WORK_INSTRUCTION"

    factory = dbModule.getSessionFactory()
    profile = await readParseProfileForJob(factory, jobId=body["jobId"])
    assert profile == "WORK_INSTRUCTION"


async def test_version_change_rejects_invalid_parse_profile(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    catalog = await _seedCatalogAndVersion(dbSession)
    resp = await client.post(
        f"{_PATH}/{catalog.id}/versions",
        files={"file": ("profile.docx", _docxBytes(body="<x/>"), _DOCX_MIME)},
        data={"parseProfile": "BAD"},
        headers={**ADMIN, "Idempotency-Key": "p004-v13-version-bad"},
    )
    assert resp.status_code == 422, resp.text


# ---------------------------------------------------------------------------
# 2) 重索引/重解析：无新 intent ⇒ 按 catalog 复用配置（不降级 AUTO）
# ---------------------------------------------------------------------------


async def test_reindex_job_inherits_catalog_parse_profile(
    client: AsyncClient, dbSession: AsyncSession, asyncEnabled: None
) -> None:
    resp = await client.post(
        f"{_PATH}/upload-async",
        files={"file": ("profile.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "OTHER", "parseProfile": "WORK_INSTRUCTION"},
        headers={"Idempotency-Key": "p004-v13-upload-profile"},
    )
    assert resp.status_code == 202, resp.text
    receipt = resp.json()
    catalogId = receipt["id"]

    # 原 job 终态后登记 REINDEX（新 jobId，不会命中 intent 的 jobId 字段）。
    await dbSession.execute(
        text(
            "UPDATE document_processing_job SET state='SUCCEEDED' "
            "WHERE id = :jobId"
        ),
        {"jobId": receipt["jobId"]},
    )
    await dbSession.commit()

    jobResp = await client.post(
        f"{_PATH}/{catalogId}/jobs",
        json={"kind": "REINDEX_INDEX"},
        headers=ADMIN,
    )
    assert jobResp.status_code == 202, jobResp.text
    newJobId = jobResp.json()["jobId"]
    assert newJobId != receipt["jobId"]

    factory = dbModule.getSessionFactory()
    profile = await readParseProfileForJob(
        factory, jobId=newJobId, catalogId=catalogId
    )
    assert profile == "WORK_INSTRUCTION"


# ---------------------------------------------------------------------------
# 3) 模板配置持久化/继承/冲突/晚到任务（X01 / C07）
# ---------------------------------------------------------------------------


async def _seedIntentProfile(
    dbSession: AsyncSession, *, catalogId: int, jobId: int, profile: str
) -> None:
    dbSession.add(
        DocumentUploadIntent(
            actor_scope="test-profile",
            idempotency_key=f"intent-{uuid.uuid4().hex[:8]}",
            request_fingerprint=uuid.uuid4().hex,
            object_key=f"seed/{uuid.uuid4().hex}.xlsx",
            state="COMMITTED",
            response_ref={
                "catalogId": catalogId,
                "id": catalogId,
                "jobId": jobId,
                "parseProfile": profile,
            },
        )
    )
    await dbSession.commit()


async def _seedSecondRun(dbSession: AsyncSession, versionId: int, *, runNo: int) -> DocumentParseRun:
    run = DocumentParseRun(
        version_id=versionId,
        run_no=runNo,
        parser_name="xlsx-grid",
        parser_config_hash=uuid.uuid4().hex,
        schema_version=1,
        block_count=0,
        page_count=1,
        quality_status="READY",
    )
    dbSession.add(run)
    await dbSession.flush()
    await dbSession.commit()
    return run


async def test_reassign_persists_config_and_bundle_prefers_explicit_choice(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    catalog, version, run = await _scenario(dbSession)
    await _stampingGrid(dbSession, run)  # 自动识别本来会判 stamping

    resp = await _reassign(client, catalog.id, {"templateKey": "injection"})
    assert resp.status_code == 200, resp.text

    await dbSession.refresh(run)
    config = (run.coverage or {}).get("workbookConfig")
    assert config is not None, "重分配的模板选择必须持久化"
    assert config["templateKey"] == "injection"
    assert config["source"] == "REASSIGNED"
    assert config["configVersion"]

    bundle = (await _getBundle(client, catalog.id)).json()
    assert bundle["template"]["templateKey"] == "injection", (
        "复核 bundle 必须优先返回显式选择，不得被自动重识别覆盖"
    )
    assert bundle["templateStatus"] == "REASSIGNED"


async def test_late_auto_task_does_not_override_explicit_template(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """X01：旧自动任务晚到（同 run 重跑）不得覆盖已重分配的模板配置。"""
    catalog, version, run = await _scenario(dbSession)
    await _stampingGrid(dbSession, run)
    await _seedIntentProfile(dbSession, catalogId=catalog.id, jobId=9001, profile="WORK_INSTRUCTION")

    # 人工重分配为 injection
    resp = await _reassign(client, catalog.id, {"templateKey": "injection"})
    assert resp.status_code == 200, resp.text

    # 旧自动任务晚到：再次跑自动关联（本应把 grid 识别成 stamping）
    factory = dbModule.getSessionFactory()
    result = await runWorkbookAssociation(
        factory,
        versionId=version.id,
        parseRunId=run.id,
        jobId=9001,
        mimeType=_XLSX_MIME,
        filename="op.xlsx",
        catalogId=catalog.id,
    )
    assert result is not None
    assert result["templateKey"] == "injection"

    await dbSession.refresh(run)
    config = (run.coverage or {}).get("workbookConfig")
    assert config["templateKey"] == "injection"
    assert config["source"] == "REASSIGNED"


async def test_reparse_run_inherits_compatible_template_config(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """C07：重解析新 run 兼容继承显式配置（配置版本保持）。"""
    catalog, version, run1 = await _scenario(dbSession)
    await _stampingGrid(dbSession, run1)
    resp = await _reassign(client, catalog.id, {"templateKey": "injection"})
    assert resp.status_code == 200, resp.text

    # 新解析 run（同版本）带同形状网格
    run2 = await _seedSecondRun(dbSession, version.id, runNo=2)
    await _stampingGrid(dbSession, run2, blockNo=1)
    await _seedIntentProfile(dbSession, catalogId=catalog.id, jobId=9002, profile="WORK_INSTRUCTION")

    factory = dbModule.getSessionFactory()
    result = await runWorkbookAssociation(
        factory,
        versionId=version.id,
        parseRunId=run2.id,
        jobId=9002,
        mimeType=_XLSX_MIME,
        filename="op.xlsx",
        catalogId=catalog.id,
    )
    assert result is not None
    assert result["templateKey"] == "injection"
    await dbSession.refresh(run2)
    config = (run2.coverage or {}).get("workbookConfig")
    assert config["templateKey"] == "injection"
    assert config["source"] == "INHERITED"


async def test_incompatible_template_change_requires_confirmation(
    client: AsyncClient, dbSession: AsyncSession
) -> None:
    """T03：配置实体已变更 ⇒ 不自动继承，落 CONFIG_CONFLICT 待确认。"""
    catalog, version, run1 = await _scenario(dbSession)
    await _stampingGrid(dbSession, run1)
    resp = await _reassign(client, catalog.id, {"templateKey": "injection"})
    assert resp.status_code == 200, resp.text

    template = (
        await dbSession.execute(
            select(WorkbookTemplate).where(WorkbookTemplate.template_key == "injection")
        )
    ).scalars().one()
    template.locate_phrases = list(template.locate_phrases) + ["新增词组"]
    await dbSession.commit()

    run2 = await _seedSecondRun(dbSession, version.id, runNo=2)
    await _stampingGrid(dbSession, run2, blockNo=1)
    await _seedIntentProfile(dbSession, catalogId=catalog.id, jobId=9003, profile="WORK_INSTRUCTION")

    factory = dbModule.getSessionFactory()
    result = await runWorkbookAssociation(
        factory,
        versionId=version.id,
        parseRunId=run2.id,
        jobId=9003,
        mimeType=_XLSX_MIME,
        filename="op.xlsx",
        catalogId=catalog.id,
    )
    assert result is not None
    assert result["status"] == "CONFIG_CONFLICT"

    issues = list(
        (
            await dbSession.execute(
                select(WorkbookIssue).where(WorkbookIssue.parse_run_id == run2.id)
            )
        ).scalars()
    )
    assert any(
        issue.issue_code == "UNKNOWN_TEMPLATE"
        and (issue.detail or {}).get("status") == "CONFIG_CONFLICT"
        for issue in issues
    )
    steps = list(
        (
            await dbSession.execute(
                select(ProcessStep).where(ProcessStep.parse_run_id == run2.id)
            )
        ).scalars()
    )
    assert steps == [], "冲突时不得静默套用旧/新模板生成工步"
