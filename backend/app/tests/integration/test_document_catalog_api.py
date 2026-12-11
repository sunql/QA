"""文档目录 API 集成测试（真实 PostgreSQL + 完整 API 链路，Phase 5.1）。

验证 HTTP 契约（camelCase JSON）：
- GET    /api/v1/documents                         列表（过滤：type / securityLevel / status）
- GET    /api/v1/documents/{id}                   详情
- POST   /api/v1/documents                        创建（201）
- PUT    /api/v1/documents/{id}                   更新
- DELETE /api/v1/documents/{id}                    删除（204）

- GET    /api/v1/documents/relations              关联列表（过滤：documentId / entityType / entityKey）
- GET    /api/v1/documents/relations/{id}          关联详情
- POST   /api/v1/documents/relations              创建关联（201）
- DELETE /api/v1/documents/relations/{id}           删除关联（204）

测试在真实 PG 5433 上运行（qa_metadata_test 数据库）。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

_BUCKET = "qa-knowledge-sources"


async def _adminClearanceHeaders(dbSession) -> dict[str, str]:
    """建 DB admin 用户并返回 stub 头，用于读取 L2/L3 文档。

    密级闸 ``buildClearanceFilter`` 对 **anonymous**（``dbUserId=None``，即无
    ``X-User-Id`` 的默认 stub 用户）只给 ``["L0","L1"]`` ⇒ 详情 403、列表按
    ``securityLevel=L3`` 过滤为空。这是接口的**合法**要求，不是缺陷。
    走 stub 头 ``X-User-Id=<username>`` 而非 JWT：``getCurrentUser`` 会按
    username 反查 users 表并加载 DB 角色；admin ⇒ ``CLEARANCE_ALL``。
    """
    from app.tests.integration.test_model_config_rbac import _createUserWithRole

    user = await _createUserWithRole(
        dbSession, "doc-catalog-clearance-admin", role_code="admin"
    )
    return {"X-User-Id": user.username}


class _FakeSourceStorage:
    """最小对象存储替身：只实现本用例断言源对象留存所需的桶/对象操作。

    删除文档**不得**触碰 MinIO 对象（内容寻址全局共享）。用真实对象集合
    而不是调用记录：若 deleteDocument 误删源对象，断言才会红。
    """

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

    def remove_object(self, bucket: str, objectName: str) -> None:
        self.objects.pop((bucket, objectName), None)


@pytest.fixture
def fakeSourceStorage(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[_FakeSourceStorage]:
    fake = _FakeSourceStorage()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    yield fake


class TestDocumentCatalogApi:
    """Document Catalog CRUD。"""

    async def test_list_empty(self, client) -> None:
        resp = await client.get("/api/v1/documents")
        assert resp.status_code == 200
        assert resp.json() == []

    async def test_create_get_roundtrip(self, client, dbSession) -> None:
        # L2 文档的详情读取需要全密级身份（anonymous 只有 L0/L1 ⇒ 403）。
        headers = await _adminClearanceHeaders(dbSession)
        # CREATE
        payload = {
            "documentId": "DOC-2026-001",
            "documentName": "供应商框架协议",
            "documentType": "CONTRACT",
            "version": "v1.0",
            "owner": "采购部",
            "securityLevel": "L2",
        }
        resp = await client.post("/api/v1/documents", json=payload, headers=headers)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["documentId"] == "DOC-2026-001"
        assert body["documentName"] == "供应商框架协议"
        assert body["documentType"] == "CONTRACT"
        assert body["status"] == "ACTIVE"
        assert body["id"] > 0

        doc_id = body["id"]

        # GET
        detail = await client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["id"] == doc_id
        assert detail.json()["documentName"] == "供应商框架协议"

    async def test_create_duplicate_returns_409(self, client) -> None:
        payload = {
            "documentId": "DOC-DUP",
            "documentName": "重复测试",
            "documentType": "CONTRACT",
        }
        resp1 = await client.post("/api/v1/documents", json=payload)
        assert resp1.status_code == 201
        resp2 = await client.post("/api/v1/documents", json=payload)
        assert resp2.status_code == 409

    async def test_create_rejects_injection_document_id(self, client) -> None:
        """终审 B1：含引号的 document_id（可闭合 Milvus expr）⇒ 422 拒建。"""
        payload = {
            "documentId": 'A" or security_level == "L1',
            "documentName": "注入尝试",
            "documentType": "CONTRACT",
        }
        resp = await client.post("/api/v1/documents", json=payload)
        assert resp.status_code == 422, resp.text

    async def test_list_filter_by_type(self, client) -> None:
        await client.post("/api/v1/documents", json={
            "documentId": "DOC-CONTRACT", "documentName": "合同", "documentType": "CONTRACT",
        })
        await client.post("/api/v1/documents", json={
            "documentId": "DOC-8D", "documentName": "8D报告", "documentType": "8D_REPORT",
        })
        resp = await client.get("/api/v1/documents?documentType=8D_REPORT")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["documentId"] == "DOC-8D"

    async def test_list_filter_by_security_level(self, client, dbSession) -> None:
        # L3 不在 anonymous 的可访问密级（L0/L1）内，列表会按密级闸剔除 ⇒
        # 用全密级 admin 身份，才能验证 securityLevel 过滤本身。
        headers = await _adminClearanceHeaders(dbSession)
        await client.post("/api/v1/documents", headers=headers, json={
            "documentId": "DOC-L1", "documentName": "L1文档", "documentType": "CONTRACT",
            "securityLevel": "L1",
        })
        await client.post("/api/v1/documents", headers=headers, json={
            "documentId": "DOC-L3", "documentName": "L3文档", "documentType": "CONTRACT",
            "securityLevel": "L3",
        })
        resp = await client.get("/api/v1/documents?securityLevel=L3", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["documentId"] == "DOC-L3"

    async def test_update_document(self, client) -> None:
        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-UPD", "documentName": "原始名称", "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]

        upd = await client.put(f"/api/v1/documents/{doc_id}", json={"documentName": "新名称", "version": "v2.0"})
        assert upd.status_code == 200, upd.text
        assert upd.json()["documentName"] == "新名称"
        assert upd.json()["version"] == "v2.0"
        # 未改字段不变
        assert upd.json()["documentId"] == "DOC-UPD"

    async def test_delete_document(self, client) -> None:
        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL", "documentName": "待删除", "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]
        resp = await client.delete(f"/api/v1/documents/{doc_id}")
        assert resp.status_code == 204
        # 已删除，查不到了
        get_resp = await client.get(f"/api/v1/documents/{doc_id}")
        assert get_resp.status_code == 404

    # F1：document_processing_job.catalog_id → document_catalog.id 是 FK RESTRICT
    # （无 ondelete）⇒ 删文档前必须先清 job 行，否则 DB DELETE 抛 FK 违规恒 500，
    # 而 Milvus 向量此时已被销毁（半删除态，重试永远失败）。
    async def test_delete_document_with_active_job_cleans_jobs(
        self, client, dbSession
    ) -> None:
        """有活动 QUEUED 任务的文档：204，catalog 与 job 行一并消失。"""
        from sqlalchemy import select

        from app.domain.document_pipeline_models import DocumentProcessingJob

        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL-ACTIVE", "documentName": "待删除-活动任务",
            "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]
        dbSession.add(DocumentProcessingJob(
            catalog_id=doc_id,
            stage="PARSE",
            state="QUEUED",
            next_run_at=datetime.now(UTC),
        ))
        await dbSession.commit()

        resp = await client.delete(f"/api/v1/documents/{doc_id}")
        assert resp.status_code == 204, resp.text

        assert (await client.get(f"/api/v1/documents/{doc_id}")).status_code == 404
        rows = (
            await dbSession.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == doc_id
                )
            )
        ).scalars().all()
        assert rows == []

    async def test_delete_document_with_terminal_jobs_cleans_jobs(
        self, client, dbSession
    ) -> None:
        """有终态 FAILED/SUCCEEDED 任务的文档：同样 204，job 行一并消失。"""
        from sqlalchemy import select

        from app.domain.document_pipeline_models import DocumentProcessingJob

        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL-TERMINAL", "documentName": "待删除-终态任务",
            "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]
        dbSession.add_all([
            DocumentProcessingJob(
                catalog_id=doc_id, stage="PARSE", state="FAILED",
                next_run_at=datetime.now(UTC),
            ),
            DocumentProcessingJob(
                catalog_id=doc_id, stage="INDEX", state="SUCCEEDED",
                next_run_at=datetime.now(UTC),
            ),
        ])
        await dbSession.commit()

        resp = await client.delete(f"/api/v1/documents/{doc_id}")
        assert resp.status_code == 204, resp.text

        assert (await client.get(f"/api/v1/documents/{doc_id}")).status_code == 404
        rows = (
            await dbSession.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == doc_id
                )
            )
        ).scalars().all()
        assert rows == []

    async def test_delete_document_cascades_version_rows_keeps_objects(
        self, client, dbSession, fakeSourceStorage
    ) -> None:
        """删文档连带删版本行（含历史），**源对象保留**（内容寻址全局共享）。"""
        from sqlalchemy import select

        from app.domain.document_pipeline_models import (
            DocumentProcessingJob,
            DocumentVersion,
        )
        from app.domain.models import DocumentCatalog
        from app.infrastructure.object_storage import sourceObjectExists
        from app.services.document_source_service import objectNameFromStorageUrl

        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL-VER", "documentName": "待删除-含版本",
            "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]
        objectName = "sources/ab/abc123/contract.docx"
        sourceKey = f"s3://{_BUCKET}/{objectName}"
        fakeSourceStorage.objects[(_BUCKET, objectName)] = b"source-bytes"

        v1 = DocumentVersion(
            catalog_id=doc_id, version_no=1, version_label="v1.0",
            source_key=sourceKey, status="PUBLISHED",
        )
        dbSession.add_all([
            v1,
            DocumentVersion(
                catalog_id=doc_id, version_no=2, version_label="v2.0",
                source_key=sourceKey, status="SUPERSEDED",
            ),
            DocumentProcessingJob(
                catalog_id=doc_id, stage="PARSE", state="SUCCEEDED",
                next_run_at=datetime.now(UTC),
            ),
        ])
        # 关键 Arrange：catalog 的发布指针指向 v1（真实路径几乎总有指针）。
        # FK `document_catalog.published_version_id` → `document_version.id`
        # 是 NO ACTION ⇒ 删版本行前必须先清指针，否则 DELETE 抛 FK 违规 500。
        await dbSession.flush()
        catalog = await dbSession.get(DocumentCatalog, doc_id)
        catalog.published_version_id = v1.id
        await dbSession.commit()

        resp = await client.delete(f"/api/v1/documents/{doc_id}")
        assert resp.status_code == 204, resp.text

        assert (await client.get(f"/api/v1/documents/{doc_id}")).status_code == 404
        versions = (
            await dbSession.execute(
                select(DocumentVersion).where(
                    DocumentVersion.catalog_id == doc_id
                )
            )
        ).scalars().all()
        assert versions == [], "版本行（含历史）必须连带删除，否则 FK RESTRICT 会 500"
        jobs = (
            await dbSession.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == doc_id
                )
            )
        ).scalars().all()
        assert jobs == []

        # ⚠️ MinIO 源对象**不得**动：内容寻址全局共享，可能被其他文档引用。
        # `sourceObjectExists` 走与生产相同的解析 + `_getClient` 路径（假客户端）。
        parsed = objectNameFromStorageUrl(sourceKey)
        assert parsed == objectName
        assert (_BUCKET, parsed) in fakeSourceStorage.objects, (
            "删除文档不得删除源对象（内容寻址共享红线）"
        )
        assert sourceObjectExists(objectName) is True, (
            "删除文档不得删除源对象（内容寻址共享红线）"
        )

    async def test_delete_document_cascades_parse_runs_and_blocks_keeps_objects(
        self, client, dbSession, fakeSourceStorage
    ) -> None:
        """删文档连带删解析产物（run/block 行），**源对象保留**。

        批 2a：`document_parse_run.version_id` → `document_version.id` 与
        `document_block.parse_run_id` → `document_parse_run.id` 均为 RESTRICT FK
        ⇒ 删版本行之前必须先删 block（依赖 run）再删 run（依赖 version），
        否则 DELETE 抛 FK 违规恒 500，留下半删除态。
        """
        from sqlalchemy import select

        from app.domain.document_pipeline_models import (
            DocumentBlock,
            DocumentParseRun,
            DocumentProcessingJob,
            DocumentVersion,
        )
        from app.infrastructure.object_storage import sourceObjectExists
        from app.services.document_source_service import objectNameFromStorageUrl

        # 先建一个一次性目录烧掉 catalog 序列 id=1，使目标目录拿到 id=2；
        # document_version 是独立序列（本测试 TRUNCATE RESTART IDENTITY 后从 1 起）
        # ⇒ version.id=1 ≠ catalog.id=2。**必须**打破「catalog.id == version.id」
        # 的巧合：否则把 `version_id == entity.id`（拿 catalog PK 比 version PK）
        # 这种错误谓词用空转的 DELETE 蒙混过关（曾假绿一轮）。
        throwaway = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL-RUN-THROW", "documentName": "占位目录",
            "documentType": "CONTRACT",
        })
        assert throwaway.status_code == 201, throwaway.text

        create = await client.post("/api/v1/documents", json={
            "documentId": "DOC-DEL-RUN", "documentName": "待删除-含解析产物",
            "documentType": "CONTRACT",
        })
        doc_id = create.json()["id"]
        objectName = "sources/cd/cde456/contract.docx"
        sourceKey = f"s3://{_BUCKET}/{objectName}"
        fakeSourceStorage.objects[(_BUCKET, objectName)] = b"source-bytes"

        version = DocumentVersion(
            catalog_id=doc_id, version_no=1, version_label="v1.0",
            source_key=sourceKey, status="PUBLISHED",
        )
        dbSession.add(version)
        await dbSession.flush()
        version_id = version.id
        assert version_id != doc_id, (
            "测试前提：catalog.id 与 version.id 必须来自不同序列，否则错误谓词会假绿"
        )
        run1 = DocumentParseRun(
            version_id=version_id, run_no=1, parser_name="docx-parser",
            parser_config_hash="sha256:abc", quality_status="READY",
        )
        dbSession.add(run1)
        await dbSession.flush()
        run1_id = run1.id
        # run2 FAILED 记下被它取代的 run1 ⇒ 审计链；一次 DELETE 须能清掉整条链
        run2 = DocumentParseRun(
            version_id=version_id, run_no=2, parser_name="docx-parser",
            parser_config_hash="sha256:def", quality_status="FAILED",
            supersedes_id=run1_id,
        )
        dbSession.add(run2)
        await dbSession.flush()
        run2_id = run2.id
        dbSession.add_all([
            DocumentBlock(
                parse_run_id=run1_id, block_no=1, block_id="BLK-1",
                block_type="text", text="第一段", original_text="第一段",
            ),
            DocumentBlock(
                parse_run_id=run1_id, block_no=2, block_id="BLK-2",
                block_type="text", text="第二段", original_text="第二段",
            ),
            DocumentBlock(
                parse_run_id=run2_id, block_no=1, block_id="BLK-R2-1",
                block_type="text", text="重解析段", original_text="重解析段",
            ),
            DocumentProcessingJob(
                catalog_id=doc_id, stage="PARSE", state="SUCCEEDED",
                next_run_at=datetime.now(UTC),
            ),
        ])
        await dbSession.commit()

        resp = await client.delete(f"/api/v1/documents/{doc_id}")
        assert resp.status_code == 204, resp.text

        assert (await client.get(f"/api/v1/documents/{doc_id}")).status_code == 404
        runs = (
            await dbSession.execute(
                select(DocumentParseRun).where(
                    DocumentParseRun.version_id == version_id
                )
            )
        ).scalars().all()
        assert runs == [], "解析 run 行（含 supersedes 链）必须连带删除，否则 FK RESTRICT 会 500"
        blocks = (
            await dbSession.execute(
                select(DocumentBlock).where(
                    DocumentBlock.parse_run_id.in_([run1_id, run2_id])
                )
            )
        ).scalars().all()
        assert blocks == [], "解析块行（所有 run 下）必须连带删除，否则 FK RESTRICT 会 500"
        versions = (
            await dbSession.execute(
                select(DocumentVersion).where(DocumentVersion.catalog_id == doc_id)
            )
        ).scalars().all()
        assert versions == []
        jobs = (
            await dbSession.execute(
                select(DocumentProcessingJob).where(
                    DocumentProcessingJob.catalog_id == doc_id
                )
            )
        ).scalars().all()
        assert jobs == []

        # ⚠️ MinIO 源对象**不得**动：内容寻址全局共享，可能被其他文档引用。
        parsed = objectNameFromStorageUrl(sourceKey)
        assert parsed == objectName
        assert (_BUCKET, parsed) in fakeSourceStorage.objects, (
            "删除文档不得删除源对象（内容寻址共享红线）"
        )
        assert sourceObjectExists(objectName) is True, (
            "删除文档不得删除源对象（内容寻址共享红线）"
        )


class TestDocumentEntityRelationApi:
    """Document-Entity Relation CRUD。"""

    async def _create_doc(self, client, doc_id: str = "DOC-REL-001") -> int:
        resp = await client.post("/api/v1/documents", json={
            "documentId": doc_id,
            "documentName": f"测试文档-{doc_id}",
            "documentType": "CONTRACT",
        })
        assert resp.status_code == 201
        return resp.json()["id"]

    async def test_create_get_relation(self, client) -> None:
        doc_id_str = "DOC-R-001"
        await self._create_doc(client, doc_id_str)
        payload = {
            "documentId": doc_id_str,
            "entityType": "SUPPLIER",
            "entityKey": "100001",
            "relationType": "CONTRACT",
        }
        resp = await client.post("/api/v1/documents/relations", json=payload)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["documentId"] == doc_id_str
        assert body["entityType"] == "SUPPLIER"
        assert body["entityKey"] == "100001"
        assert body["relationType"] == "CONTRACT"
        assert body["id"] > 0

        rel_id = body["id"]
        detail = await client.get(f"/api/v1/documents/relations/{rel_id}")
        assert detail.status_code == 200
        assert detail.json()["id"] == rel_id

    async def test_create_duplicate_relation_returns_409(self, client) -> None:
        doc_id_str = "DOC-R-DUP"
        await self._create_doc(client, doc_id_str)
        payload = {
            "documentId": doc_id_str,
            "entityType": "SUPPLIER",
            "entityKey": "100001",
            "relationType": "CONTRACT",
        }
        resp1 = await client.post("/api/v1/documents/relations", json=payload)
        assert resp1.status_code == 201
        resp2 = await client.post("/api/v1/documents/relations", json=payload)
        assert resp2.status_code == 409

    async def test_list_relations_by_document(self, client) -> None:
        doc_id_str = "DOC-R-LIST"
        await self._create_doc(client, doc_id_str)
        await client.post("/api/v1/documents/relations", json={
            "documentId": doc_id_str, "entityType": "SUPPLIER", "entityKey": "200001", "relationType": "CONTRACT",
        })
        await client.post("/api/v1/documents/relations", json={
            "documentId": doc_id_str, "entityType": "SUPPLIER", "entityKey": "200002", "relationType": "CONTRACT",
        })
        resp = await client.get(f"/api/v1/documents/relations?documentId={doc_id_str}")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2

    async def test_list_relations_by_entity_key(self, client) -> None:
        doc_id_str = "DOC-R-EKEY"
        await self._create_doc(client, doc_id_str)
        await client.post("/api/v1/documents/relations", json={
            "documentId": doc_id_str, "entityType": "SUPPLIER", "entityKey": "300001", "relationType": "CONTRACT",
        })
        await client.post("/api/v1/documents/relations", json={
            "documentId": doc_id_str, "entityType": "SUPPLIER", "entityKey": "300002", "relationType": "CONTRACT",
        })
        resp = await client.get("/api/v1/documents/relations?entityKey=300001")
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    async def test_delete_relation(self, client) -> None:
        doc_id_str = "DOC-R-DEL"
        await self._create_doc(client, doc_id_str)
        create = await client.post("/api/v1/documents/relations", json={
            "documentId": doc_id_str, "entityType": "SUPPLIER", "entityKey": "400001", "relationType": "CONTRACT",
        })
        rel_id = create.json()["id"]
        resp = await client.delete(f"/api/v1/documents/relations/{rel_id}")
        assert resp.status_code == 204
        # 已删除
        get_resp = await client.get(f"/api/v1/documents/relations/{rel_id}")
        assert get_resp.status_code == 404


# ---------------------------------------------------------------------------
# 类型契约回归（2026-12-02 字典统一后）：可写入类型 = 字典 12 项（SSOT）。
# 枚举 DocumentType 只是「已知类型白名单」，QUALITY 是枚举成员但**非字典成员**
# ⇒ 写入 400（见 test_enum_member_not_in_dictionary_rejected）。
# 真实 PG 上的端到端断言：POST 返回 201 + 回读 body[type] == 提交值。
# ---------------------------------------------------------------------------


# 与前端下拉全集（字典 12 项）一致；一致性由 test_all_document_types_match_dictionary_seed 钉住
ALL_DOCUMENT_TYPES: tuple[str, ...] = (
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT",
    "PURCHASE_SPEC", "MEETING_MINUTES", "SAFETY_SHEET",
    "OTHER",
)

ALL_RELATION_TYPES: tuple[str, ...] = (
    "CONTRACT", "8D_REPORT", "AUDIT_REPORT", "SPEC", "SOP",
    "QUALITY_AGREEMENT", "INSPECTION_SPEC", "REMEDIATION_REPORT", "OTHER",
)


@pytest.mark.parametrize("doc_type", ALL_DOCUMENT_TYPES)
async def test_all_document_types_accepted_by_api(client, doc_type: str) -> None:
    """每个前端下拉值都必须能 POST /api/v1/documents 成功（防后端 enum 漂移）。"""
    payload = {
        "documentId": f"DOC-T-{doc_type}",
        "documentName": f"测试-{doc_type}",
        "documentType": doc_type,
    }
    resp = await client.post("/api/v1/documents", json=payload)
    assert resp.status_code == 201, f"{doc_type} 应被接受，实际 {resp.status_code}: {resp.text}"
    assert resp.json()["documentType"] == doc_type


def test_all_document_types_match_dictionary_seed() -> None:
    """可写入类型清单 = 字典种子 12 项（SSOT 常量对齐，防两边漂移）。"""
    from app.domain.dictionary_seed import DOCUMENT_TYPE_ITEMS

    assert set(ALL_DOCUMENT_TYPES) == {code for code, _name, _sort in DOCUMENT_TYPE_ITEMS}, (
        "ALL_DOCUMENT_TYPES 与字典种子（app.domain.dictionary_seed）不一致，"
        "同步链路字典门会按种子放行——改哪边都须两边一起改"
    )


async def test_enum_member_not_in_dictionary_rejected(client) -> None:
    """枚举白名单成员 QUALITY 不在字典 ⇒ 400「文档类型未配置」（枚举 ≠ 可写入）。"""
    resp = await client.post("/api/v1/documents", json={
        "documentId": "DOC-T-QUALITY",
        "documentName": "测试-QUALITY",
        "documentType": "QUALITY",
    })
    assert resp.status_code == 400, resp.text
    assert "文档类型未配置：QUALITY" in resp.json()["detail"]


@pytest.mark.parametrize("rel_type", ALL_RELATION_TYPES)
async def test_all_relation_types_accepted_by_api(client, rel_type: str) -> None:
    """每个前端下拉值都必须能 POST /api/v1/documents/relations 成功。"""
    doc_id_str = f"DOC-RT-{rel_type}"
    # 复用 doc 工厂：建一个 CONTRACT 类型 doc（任何类型都行，只为承载 relation）
    doc_resp = await client.post("/api/v1/documents", json={
        "documentId": doc_id_str,
        "documentName": f"承载-{rel_type}",
        "documentType": "CONTRACT",
    })
    assert doc_resp.status_code == 201, doc_resp.text

    payload = {
        "documentId": doc_id_str,
        "entityType": "SUPPLIER",
        # 用 rel_type 后缀确保每个 parametrize 用不同 key（key 长度受 String(100) 限制）
        "entityKey": f"999-{rel_type[:80]}",
        "relationType": rel_type,
    }
    resp = await client.post("/api/v1/documents/relations", json=payload)
    assert resp.status_code == 201, f"{rel_type} 应被接受，实际 {resp.status_code}: {resp.text}"
    assert resp.json()["relationType"] == rel_type

