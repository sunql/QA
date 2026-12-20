"""文档类型以字典为 SSOT：写入校验 + 知识问答过滤（真实 PG + 完整链路）。

判据要点：
1. **写入硬门覆盖全部四条写路径**（POST / PUT / 同步 upload / upload-async，
   共用 `documents.py::_ensureDocumentTypeInDictionary`）：字典
   （system_dictionary_item / DOCUMENT_TYPE）没有（或未启用）的类型 ⇒
   400「文档类型未配置」；字典有但枚举没有 ⇒ 允许
   （枚举只是「已知类型白名单」，仅 warning 日志）；
   PUT 仅在 document_type 被显式设置时校验。
2. **知识问答走 rag_service.searchDocuments**（Milvus 命中 → listDocuments 回填），
   与知识检索服务的 ``filterDocumentHits`` 是**两条链**；本文件的过滤断言只针对
   ``rag_service.searchDocuments`` 新增的 ``document_type`` 关键字参数。
3. 打桩口径：只替 ``app.services.rag_service`` 模块内的 ``searchDocumentChunks``
   （Milvus 边）与 embedding（LLM 边），catalog 行走**真实 PG 查询**——
   过滤逻辑本身不被替身遮蔽。
"""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import getSettings
from app.domain.enums import DocumentSecurityLevel
from app.domain.models import DocumentCatalog
from app.models.dictionary_models import SystemDictionaryItem
from app.services.rag_service import RagService
from app.services.rag_service import (
    searchDocumentChunks as _ragSearchDocumentChunks,  # noqa: F401  打桩对齐用
)

pytestmark = pytest.mark.integration

_UPLOAD_PATH = "/api/v1/documents/upload-async"
_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)


@pytest.fixture
def asyncUploadEnabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """打开异步上传开关（默认 False ⇒ 端点会 409，够不到类型校验）。"""
    monkeypatch.setenv("DOCUMENT_ASYNC_ENABLED", "true")
    getSettings.cache_clear()
    yield
    getSettings.cache_clear()


def _docxBytes(*, body: str = "<doc/>") -> bytes:
    """最小合法 docx（PK 魔数 + zip 容器），参照 test_document_upload_async_api。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", body)
    return buf.getvalue()


# ── 1. 写入校验：字典是硬门 ───────────────────────────────────────────────


async def test_upload_rejects_type_not_in_dictionary(
    client, asyncUploadEnabled: None
) -> None:
    """字典里没有的类型 ⇒ 400「文档类型未配置」。"""
    resp = await client.post(
        _UPLOAD_PATH,
        files={"file": ("a.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "NOT_IN_DICT", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-dict-miss"},
    )
    assert resp.status_code == 400, resp.text
    assert "文档类型未配置" in resp.json()["detail"]


async def test_upload_accepts_dictionary_type(
    client, asyncUploadEnabled: None
) -> None:
    """字典内的类型（大小写不敏感）照常 202——硬门不误伤合法类型。"""
    resp = await client.post(
        _UPLOAD_PATH,
        files={"file": ("a.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "contract", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-dict-hit"},
    )
    assert resp.status_code == 202, resp.text


async def test_upload_accepts_dictionary_type_not_in_enum(
    client, dbSession: AsyncSession, asyncUploadEnabled: None
) -> None:
    """字典新增（枚举没有）的类型 ⇒ 允许写入（枚举只是已知白名单，仅告警）。"""
    dbSession.add(
        SystemDictionaryItem(
            dict_type="DOCUMENT_TYPE",
            item_code="ZZZ_NEW_TYPE",
            item_name="运行时新增类型",
            sort_order=999,
            enabled=True,
        )
    )
    await dbSession.commit()

    resp = await client.post(
        _UPLOAD_PATH,
        files={"file": ("a.docx", _docxBytes(), _DOCX_MIME)},
        data={"documentType": "zzz_new_type", "processingMode": "INDEX"},
        headers={"Idempotency-Key": "k-dict-new"},
    )
    assert resp.status_code == 202, resp.text


# ── 1b. 同步写路径的字典门（POST / PUT / 同步 upload）─────────────────────


async def test_create_document_rejects_type_not_in_dictionary(client) -> None:
    """POST /documents：字典外类型 ⇒ 400「文档类型未配置」。"""
    resp = await client.post("/api/v1/documents", json={
        "documentId": "DOC-SYNC-BAD",
        "documentName": "同步创建-字典外",
        "documentType": "NOT_IN_DICT",
    })
    assert resp.status_code == 400, resp.text
    assert "文档类型未配置：NOT_IN_DICT" in resp.json()["detail"]


async def test_update_document_type_gate(client) -> None:
    """PUT /documents/{id}：显式改 documentType 才查门；缺省不动不校验。"""
    create = await client.post("/api/v1/documents", json={
        "documentId": "DOC-SYNC-UPD",
        "documentName": "同步更新",
        "documentType": "CONTRACT",
    })
    doc_id = create.json()["id"]

    # 显式改成字典外类型 ⇒ 400
    bad = await client.put(
        f"/api/v1/documents/{doc_id}", json={"documentType": "NOT_IN_DICT"}
    )
    assert bad.status_code == 400, bad.text
    assert "文档类型未配置：NOT_IN_DICT" in bad.json()["detail"]

    # 不带 documentType 的更新 ⇒ 正常（且 documentType 不被改动）
    ok = await client.put(
        f"/api/v1/documents/{doc_id}",
        json={"documentName": "新名称"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["documentName"] == "新名称"
    assert ok.json()["documentType"] == "CONTRACT"


async def test_sync_upload_rejects_type_not_in_dictionary(client) -> None:
    """POST /documents/upload：字典外类型 ⇒ 400（在流式接收/入库之前挡掉）。"""
    resp = await client.post(
        "/api/v1/documents/upload",
        params={"documentType": "NOT_IN_DICT"},
        files={"file": ("a.txt", b"plain text", "text/plain")},
    )
    assert resp.status_code == 400, resp.text
    assert "文档类型未配置：NOT_IN_DICT" in resp.json()["detail"]


_AUTH_ADMIN = {
    "X-User-Id": "admin",
    "X-User-Roles": "admin",
    "X-User-Departments": "IT",
}


async def test_write_with_disabled_dictionary_type_rejected(client) -> None:
    """设计 §3「禁用 400」：类型在字典内但 enabled=false ⇒ 门 400
    （禁用语义，不是「字典外」）；重新启用后恢复可写。"""
    listed = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    sop = next(i for i in listed.json()["items"] if i["itemCode"] == "SOP")
    disabled = await client.put(
        f"/api/v1/dictionaries/items/{sop['id']}",
        json={"enabled": False},
        headers=_AUTH_ADMIN,
    )
    assert disabled.status_code == 200, disabled.text

    resp = await client.post("/api/v1/documents", json={
        "documentId": "DOC-DISABLED-TYPE",
        "documentName": "禁用类型写入",
        "documentType": "SOP",
    })
    assert resp.status_code == 400, resp.text
    assert "文档类型未配置：SOP" in resp.json()["detail"]

    # 终审 I3 同分支反证：类型没变（SOP→SOP）的 PUT 不该被禁用类型卡住——
    # 但这里文档还没建成，走显式改类型仍 400（上面已断言）。恢复启用后可写。
    reenabled = await client.put(
        f"/api/v1/dictionaries/items/{sop['id']}",
        json={"enabled": True},
        headers=_AUTH_ADMIN,
    )
    assert reenabled.status_code == 200, reenabled.text

    ok = await client.post("/api/v1/documents", json={
        "documentId": "DOC-DISABLED-TYPE",
        "documentName": "禁用类型写入",
        "documentType": "SOP",
    })
    assert ok.status_code == 201, ok.text


async def test_put_same_disabled_type_is_allowed_name_only_change(client) -> None:
    """终审 I3：禁用 SOP 后，对既有 SOP 文档**只改名称** ⇒ PUT 200
    （门先比库中现有类型，相等则跳过）；显式改成字典外类型仍 400；
    显式改成启用中类型 200。"""
    create = await client.post("/api/v1/documents", json={
        "documentId": "DOC-PUT-SAME-TYPE",
        "documentName": "PUT 同类型",
        "documentType": "SOP",
    })
    doc_id = create.json()["id"]

    listed = await client.get("/api/v1/dictionaries/DOCUMENT_TYPE/items")
    sop = next(i for i in listed.json()["items"] if i["itemCode"] == "SOP")
    await client.put(
        f"/api/v1/dictionaries/items/{sop['id']}",
        json={"enabled": False},
        headers=_AUTH_ADMIN,
    )

    # 只改名称（不带 documentType）：PUT 200——缺省不动不校验
    nameOnly = await client.put(
        f"/api/v1/documents/{doc_id}", json={"documentName": "只改名"}
    )
    assert nameOnly.status_code == 200, nameOnly.text
    assert nameOnly.json()["documentType"] == "SOP"

    # 显式带未变的禁用类型（SOP→SOP）：门先比较现有类型，相等跳过 ⇒ 200
    sameType = await client.put(
        f"/api/v1/documents/{doc_id}",
        json={"documentName": "同名同类型", "documentType": "SOP"},
    )
    assert sameType.status_code == 200, sameType.text
    assert sameType.json()["documentType"] == "SOP"

    # 显式改成字典外类型 ⇒ 400
    bad = await client.put(
        f"/api/v1/documents/{doc_id}", json={"documentType": "NOT_IN_DICT"}
    )
    assert bad.status_code == 400, bad.text
    assert "文档类型未配置：NOT_IN_DICT" in bad.json()["detail"]

    # 显式改成启用中类型 ⇒ 200
    good = await client.put(
        f"/api/v1/documents/{doc_id}", json={"documentType": "CONTRACT"}
    )
    assert good.status_code == 200, good.text
    assert good.json()["documentType"] == "CONTRACT"


# ── 2. 知识问答链的 document_type 过滤 ───────────────────────────────────


def _hit(docId: str, distance: float = 0.2, chunk: int = 0) -> dict:
    """Milvus 命中行（searchDocumentChunks 返回形状的最小子集）。"""
    return {
        "document_id": docId,
        "chunk_id": f"{docId}-chunk-{chunk}",
        "chunk_text": f"条款内容 {docId}",
        "chunk_sequence": chunk,
        "distance": distance,
    }


async def _seedCatalog(dbSession: AsyncSession) -> None:
    """两条真实 catalog 行（不同 document_type），让回填/过滤走真查询。"""
    dbSession.add(
        DocumentCatalog(
            document_id="DOC-CT",
            document_name="合同文档",
            document_type="CONTRACT",
            version="v1.0",
            security_level=DocumentSecurityLevel.L1,
        )
    )
    dbSession.add(
        DocumentCatalog(
            document_id="DOC-SP",
            document_name="规格文档",
            document_type="SOP",
            version="v1.0",
            security_level=DocumentSecurityLevel.L1,
        )
    )
    await dbSession.commit()


async def test_search_documents_filters_by_document_type(
    dbSession: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """searchDocuments 传 document_type 时按 catalog 类型过滤（大小写不敏感）。"""
    await _seedCatalog(dbSession)

    async def fakeEmbed(text: str, **_kw)-> list[float]:
        return [0.1] * 8

    monkeypatch.setattr(
        "app.services.rag_service._getEmbeddingService",
        lambda: SimpleNamespace(generateEmbedding=fakeEmbed),
    )

    def fakeSearchDocumentChunks(emb, **kwargs):
        return [_hit("DOC-CT"), _hit("DOC-SP")][: kwargs.get("topK", 5)]

    monkeypatch.setattr(
        "app.services.rag_service.searchDocumentChunks",
        fakeSearchDocumentChunks,
    )

    svc = RagService()

    kept = await svc.searchDocuments(
        "q", session=dbSession, document_type="contract"
    )
    assert [h["document_id"] for h in kept] == ["DOC-CT"], (
        "document_type=contract（小写）应规范化为 CONTRACT 后过滤，只留 DOC-CT"
    )
    assert kept[0]["document_name"] == "合同文档", "过滤后仍要回填 document_name"

    unfiltered = await svc.searchDocuments("q", session=dbSession)
    assert {h["document_id"] for h in unfiltered} == {"DOC-CT", "DOC-SP"}, (
        "不传 document_type ⇒ 不过滤（默认 None = 全量）"
    )
