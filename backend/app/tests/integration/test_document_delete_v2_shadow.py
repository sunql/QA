"""deleteDocument 清 v2 影子（批 3b Task 6 台账收尾）。

背景（批 3a Task 8 冒烟实测挂账）：``deleteDocument`` 只清 v1 Milvus，v2
影子记录（``document_embeddings_v2``）按 index_run 悬挂——42 条/文档的实测
残留；且内联哨兵 run（version_id NULL）在 DB 侧无法追链。修复：删除链按
``document_id`` 反查 v2 全部 index_run（含哨兵 run），逐 run
``deleteDocumentChunksV2ByRun``；Milvus 失败 warning 不阻塞 DB 删除
（照 3a「媒体失败不毁解析」同款语义，``vectorsDeleteFailed`` 审计标记）。

**不变量**：

1. 带 v2 影子（真链 run + 哨兵 run）的文档删除 ⇒ v2 零残留
   （``queryDocumentChunksV2`` 断言）；
2. 两个 run 的 id 都被传给 ``deleteDocumentChunksV2ByRun``（含不在 DB 的
   哨兵 run——只存在于 v2 集合）；
3. DB 级联照旧（catalog/version/index_run 全清）。
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select, text

from app.domain.document_pipeline_models import (
    DocumentBlock,
    DocumentIndexRun,
    DocumentParseRun,
    DocumentVersion,
)
from app.domain.models import DocumentCatalog
from app.infrastructure import database as dbModule

_TEXT = "删除链 v2 影子清理验证块"


async def _seedCatalogWithShadow(factory: Any, *, documentId: str) -> tuple[int, str, int]:
    """API 建 catalog + 直插 version/parse_run/block/真链 index_run。

    返回 ``(catalogId, documentId, realRunId)``——真链 run 的 id 用于合成
    v2 影子记录；哨兵 run 不入 DB（3a 残留形态：DB 无行、v2 有记录）。
    """

    async with factory() as session:
        catalog = DocumentCatalog(
            document_id=documentId,
            document_name=f"{documentId}.txt",
            document_type="SOP",
            ai_context_enabled=True,
        )
        session.add(catalog)
        await session.flush()
        version = DocumentVersion(
            catalog_id=catalog.id,
            version_no=1,
            version_label="v1.0",
            source_key=f"s3://qa-knowledge-sources/{documentId}.txt",
            status="PUBLISHED",
        )
        session.add(version)
        await session.flush()
        parseRun = DocumentParseRun(
            version_id=version.id,
            run_no=1,
            parser_name="delete-shadow-stub",
            parser_config_hash="delete-shadow-stub-hash",
            quality_status="READY",
            block_count=1,
        )
        session.add(parseRun)
        await session.flush()
        session.add(
            DocumentBlock(
                parse_run_id=parseRun.id,
                block_no=1,
                block_id="b_1_0001",
                block_type="text",
                text=_TEXT,
                original_text=_TEXT,
                locator={"page": 1, "sectionName": "验证", "paragraphNo": 1},
            )
        )
        run = DocumentIndexRun(
            version_id=version.id,
            parse_run_id=parseRun.id,
            run_no=1,
            model_id="delete-shadow-stub",
            chunk_profile="delete-shadow-stub",
            expected_count=2,
            written_count=2,
            state="VERIFIED",
        )
        session.add(run)
        await session.commit()
        return catalog.id, documentId, run.id


@pytest.fixture
def factory(client: Any) -> Any:
    """真实 PG（client 夹具负责 TRUNCATE + 引擎替换）。"""

    return dbModule.getSessionFactory()


@pytest.mark.integration
async def test_delete_document_clears_v2_shadow_including_sentinel_run(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """带 v2 影子（真链 + 哨兵 run）的文档删除 ⇒ v2 零残留 + DB 级联照旧。"""

    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, realRunId = await _seedCatalogWithShadow(
        factory, documentId="DOC-DELETE-V2-SHADOW"
    )
    sentinelRunId = 987654321  # 哨兵 run：只存在于 v2 集合（DB 无行可追链）

    # v2 影子替身（外部世界）：queryDocumentChunksV2 按 document_id 反查，
    # deleteDocumentChunksV2ByRun 按 run 精确删除——记录两次 run 清理调用。
    shadowStore: list[dict] = [
        {"document_id": documentId, "index_run_id": realRunId},
        {"document_id": documentId, "index_run_id": realRunId},
        {"document_id": documentId, "index_run_id": sentinelRunId},
        {"document_id": documentId, "index_run_id": sentinelRunId},
    ]
    deletedByRun: list[int] = []

    def fakeQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        assert f'document_id == "{documentId}"' in expr  # 必须带文档过滤
        return [dict(r) for r in shadowStore if r["document_id"] == documentId]

    def fakeDeleteByRun(indexRunId: int) -> None:
        deletedByRun.append(int(indexRunId))
        shadowStore[:] = [r for r in shadowStore if r["index_run_id"] != int(indexRunId)]

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", fakeQueryV2)
    monkeypatch.setattr(milvusModule, "deleteDocumentChunksV2ByRun", fakeDeleteByRun)
    # v1 集合同步打桩（删除链先清 v1；query 非空触发 delete 分支）
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [{"x": 1}])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    # v2 零残留（真链 + 哨兵两个 run 都被逐 run 清掉）
    assert deletedByRun == sorted({realRunId, sentinelRunId})
    assert not [r for r in shadowStore if r["document_id"] == documentId]

    # DB 级联照旧：catalog / version / index_run 全清
    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert (await session.execute(select(DocumentVersion))).scalars().all() == []
        assert (await session.execute(select(DocumentIndexRun))).scalars().all() == []


@pytest.mark.integration
async def test_delete_document_v2_shadow_failure_does_not_block_db_delete(
    client: Any, factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v2 清理失败（Milvus 不可用）⇒ warning 不阻塞 DB 删除（204）。"""

    import app.infrastructure.milvus_client as milvusModule

    catalogId, documentId, _realRunId = await _seedCatalogWithShadow(factory, documentId="DOC-DELETE-V2-FAIL")

    def brokenQueryV2(expr: str, *, outputFields: list[str], limit: int = 10) -> list[dict]:
        raise RuntimeError("milvus down")

    monkeypatch.setattr(milvusModule, "queryDocumentChunksV2", brokenQueryV2)
    monkeypatch.setattr(milvusModule, "queryDocumentChunks", lambda _docId: [])
    monkeypatch.setattr(milvusModule, "deleteDocumentChunks", lambda _docId: None)
    monkeypatch.setattr(milvusModule, "insertDocumentChunks", lambda _records: None)

    resp = await client.delete(f"/api/v1/documents/{catalogId}")
    assert resp.status_code == 204, resp.text

    async with factory() as session:
        assert await session.get(DocumentCatalog, catalogId) is None
        assert (await session.execute(text("SELECT count(*) FROM document_index_run"))).scalar_one() == 0
