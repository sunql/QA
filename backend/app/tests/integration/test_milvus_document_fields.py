"""Milvus document_embeddings 定位符字段（P0 溯源地基）。

真实 Milvus + 真实集合，不 mock。
"""

from __future__ import annotations

import uuid

import pytest
from pymilvus import DataType

from app.infrastructure.milvus_client import (
    _documentFields,
    deleteDocumentChunks,
    deleteDocumentChunksV2ByRun,
    ensureDocumentCollection,
    ensureDocumentCollectionV2,
    insertDocumentChunks,
    insertDocumentChunksV2,
    queryDocumentChunks,
    queryDocumentChunksV2,
    refreshCollection,
    refreshDocumentCollection,
    searchDocumentChunks,
)


@pytest.fixture(scope="module", autouse=True)
def ensureMilvusTestDatabase() -> None:
    """确保 Milvus 隔离库存在：`qa_ci` 惰性创建，不能靠同分片文件先跑。

    分片归属会随新增 integration 文件而变（排序后下标 mod 4）；落到一个没有任何
    文件建过库的分片时，`ensureDocumentCollection()` 会撞
    `database not found[qa_ci]`（PR #119 实证）。理由与实现见
    `app/tests/milvus_isolation.py` 的 `ensureIsolatedDatabaseForTest`。
    """
    from app.tests.milvus_isolation import ensureIsolatedDatabaseForTest

    ensureIsolatedDatabaseForTest()


# ⚠️ 显式声明依赖 `ensureMilvusTestDatabase`：两个 autouse fixture **无依赖关系**时
# pytest 不保证执行顺序 ⇒ v2 集合的 ensure 若先跑，`_connect()` 会撞
# `database not found[qa_ci]`（2026-12-11 CI 上 16 个 ERROR 的根因）。
# 建库必须先于任何 Milvus 连接。
@pytest.fixture(scope="module", autouse=True)
def ensureMilvusDocumentV2Collection(ensureMilvusTestDatabase) -> None:
    """确保 v2 集合存在（批 3a Task 4 起，v2 契约测试的前置）。

    `dropDocumentCollectionsForTest` 对 v2 只 drop 不重建（终点态只保证 v1），
    若本文件在其它文件的 drop 夹具之后跑，v2 可能不存在 ⇒ 不能依赖文件执行顺序，
    本文件自带 ensure（幂等：已存在则只 load）。**不许**在此直连 drop。
    """
    ensureDocumentCollectionV2()


class TestDocumentFields:
    def test_locator_fields_present(self) -> None:
        names = [f.name for f in _documentFields()]
        assert "page_number" in names
        assert "section_name" in names
        assert "paragraph_no" in names

    def test_field_order_matches_insert_payload(self) -> None:
        """insertDocumentChunks 用位置列表写数据，字段顺序即契约。"""
        names = [f.name for f in _documentFields()]
        assert names[-1] == "embedding", "embedding 必须最后，与 data 列表一致"
        assert names.index("page_number") < names.index("embedding")


class TestRoundTrip:
    @pytest.mark.integration
    def test_locator_survives_insert_and_search(self) -> None:
        ensureDocumentCollection()
        insertDocumentChunks(
            [
                {
                    "document_id": "DOC-P0-TEST",
                    "chunk_id": "chunk-loc",
                    "chunk_text": "供应商A暂停采购",
                    "chunk_sequence": 0,
                    "effective_date": "",
                    "security_level": "L1",
                    "page_number": 18,
                    "section_name": "质量管理",
                    "paragraph_no": 3,
                    "embedding": [0.1] * 1024,
                }
            ]
        )
        hit = _findChunk("chunk-loc", [0.1] * 1024)
        assert hit is not None, "应能检索到刚写入的 chunk"
        assert hit["page_number"] == 18
        assert hit["section_name"] == "质量管理"
        assert hit["paragraph_no"] == 3

        # 收尾：不给共享集合留残留（与本文件其它用例一致）
        deleteDocumentChunks("DOC-P0-TEST")

    @pytest.mark.integration
    def test_missing_locator_writes_sentinel(self) -> None:
        ensureDocumentCollection()
        insertDocumentChunks(
            [
                {
                    "document_id": "DOC-P0-TEST",
                    "chunk_id": "chunk-null",
                    "chunk_text": "无定位符",
                    "chunk_sequence": 1,
                    "page_number": None,
                    "section_name": None,
                    "paragraph_no": None,
                    "embedding": [0.2] * 1024,
                }
            ]
        )
        hit = _findChunk("chunk-null", [0.2] * 1024)
        assert hit is not None
        assert hit["page_number"] == -1
        assert hit["section_name"] == ""
        assert hit["paragraph_no"] == -1

        # 收尾：不给共享集合留残留
        deleteDocumentChunks("DOC-P0-TEST")


    @pytest.mark.integration
    def test_delete_document_chunks_scopes_to_one_document(self) -> None:
        """按 document_id 删除只带走该文档的 chunk，不是清空集合。"""
        doc_id_del = uuid.uuid4().hex[:16]
        chunk_id_a = uuid.uuid4().hex[:16]
        doc_id_keep = uuid.uuid4().hex[:16]
        chunk_id_b = uuid.uuid4().hex[:16]
        ensureDocumentCollection()
        insertDocumentChunks(
            [
                {
                    "document_id": doc_id_del,
                    "chunk_id": chunk_id_a,
                    "chunk_text": "待删除",
                    "chunk_sequence": 0,
                    "page_number": 1,
                    "section_name": "",
                    "paragraph_no": 1,
                    "embedding": [0.3] * 1024,
                },
                {
                    "document_id": doc_id_keep,
                    "chunk_id": chunk_id_b,
                    "chunk_text": "不该被删",
                    "chunk_sequence": 0,
                    "page_number": 1,
                    "section_name": "",
                    "paragraph_no": 1,
                    "embedding": [0.4] * 1024,
                },
            ]
        )

        deleteDocumentChunks(doc_id_del)

        # release + load 强制 QueryNode 刷新 delta binlog
        refreshDocumentCollection()
        # 验证删除生效：reload 后 _findChunk 走 search 应查不到 DEL 的 chunk
        assert _findChunk(chunk_id_a, [0.3] * 1024) is None
        assert _findChunk(chunk_id_b, [0.4] * 1024) is not None

        # 收尾：本用例同样不该给共享集合留残留
        deleteDocumentChunks(doc_id_keep)

    @pytest.mark.integration
    def test_query_document_chunks_returns_locators(self) -> None:
        """按 document_id 直查（不经向量检索）也要能拿到定位符。"""
        doc_id = uuid.uuid4().hex[:16]
        chunk_id = uuid.uuid4().hex[:16]
        ensureDocumentCollection()
        insertDocumentChunks(
            [
                {
                    "document_id": doc_id,
                    "chunk_id": chunk_id,
                    "chunk_text": "直查定位符",
                    "chunk_sequence": 0,
                    "page_number": 7,
                    "section_name": "采购管理",
                    "paragraph_no": 2,
                    "embedding": [0.5] * 1024,
                }
            ]
        )

        rows = [r for r in queryDocumentChunks(doc_id) if r["chunk_id"] == chunk_id]
        assert len(rows) == 1
        assert rows[0]["page_number"] == 7
        assert rows[0]["section_name"] == "采购管理"
        assert rows[0]["paragraph_no"] == 2

        deleteDocumentChunks(doc_id)


class TestDocumentFieldsV2:
    """document_embeddings_v2 集合契约（批 3a Task 4）。

    v2 与 v1 的关键差异：显式主键 vector_id（auto_id=False）⇒ upsert 幂等
    可实现；新增 version_id/index_run_id/parse_run_id/block_ids 溯源字段。
    """

    def test_v2_field_list_exact(self) -> None:
        """v2 字段清单逐字段断言：名字、顺序、类型、长度。"""
        from app.infrastructure.milvus_client import _documentFieldsV2

        fields = _documentFieldsV2()
        names = [f.name for f in fields]
        assert names == [
            "vector_id",
            "document_id",
            "version_id",
            "index_run_id",
            "parse_run_id",
            "block_ids",
            "chunk_id",
            "chunk_text",
            "chunk_sequence",
            "effective_date",
            "security_level",
            "page_number",
            "section_name",
            "paragraph_no",
            "embedding",
        ]
        byName = {f.name: f for f in fields}
        # 显式主键：vector_id，非 auto_id（v1 是 auto_id INT64）
        vectorId = byName["vector_id"]
        assert vectorId.is_primary is True
        assert vectorId.auto_id is False
        assert vectorId.dtype == DataType.VARCHAR
        assert vectorId.params["max_length"] == 64
        # 溯源字段类型
        for intField in (
            "version_id",
            "index_run_id",
            "parse_run_id",
            "chunk_sequence",
            "page_number",
            "paragraph_no",
        ):
            assert byName[intField].dtype == DataType.INT64, intField
        assert byName["block_ids"].dtype == DataType.VARCHAR
        assert byName["block_ids"].params["max_length"] == 1024
        assert byName["chunk_text"].params["max_length"] == 4000
        # 向量维度
        assert byName["embedding"].dtype == DataType.FLOAT_VECTOR
        assert byName["embedding"].params["dim"] == 1024

    def test_v2_field_order_matches_insert_payload(self) -> None:
        """insertDocumentChunksV2 用位置列表写数据，字段顺序即契约。"""
        from app.infrastructure.milvus_client import _documentFieldsV2

        names = [f.name for f in _documentFieldsV2()]
        # v2 主键显式提供，出现在 data 第一位（与 v1 的 auto_id 不同）
        assert names[0] == "vector_id"
        assert names[-1] == "embedding", "embedding 必须最后，与 data 列表一致"


class TestRoundTripV2:
    @pytest.mark.integration
    def test_v2_upsert_idempotent_by_vector_id(self) -> None:
        """同一 vector_id 写两次：第二次覆盖不重复，query 回恰 1 条且内容为新值。"""
        vectorId = f"i{uuid.uuid4().int % 10**8}s0001"[:64]
        recordBase = {
            "vector_id": vectorId,
            "document_id": "DOC-V2-UPSERT",
            "version_id": 1,
            "index_run_id": 900001,
            "parse_run_id": 700001,
            "block_ids": "b_1_0001",
            "chunk_id": "chunk-v2-upsert",
            "chunk_sequence": 0,
            "effective_date": "2026-01-01",
            "security_level": "L1",
            "page_number": 5,
            "section_name": "测试",
            "paragraph_no": 1,
            "embedding": [0.1] * 1024,
        }
        ensureDocumentCollectionV2()
        insertDocumentChunksV2([{**recordBase, "chunk_text": "第一次写入"}])
        insertDocumentChunksV2([{**recordBase, "chunk_text": "第二次覆盖"}])
        # flush 只持久化不保证 QueryNode 可见（Bounded 5s 容忍窗口，见 v1 注释）；
        # release + load 强制刷新后再对账，否则可能读到写前快照（实测必现假旧值）
        refreshCollection(ensureDocumentCollectionV2(), waitForLoad=False)

        rows = queryDocumentChunksV2(
            f'vector_id == "{vectorId}"',
            outputFields=["vector_id", "chunk_text"],
            limit=10,
        )
        assert len(rows) == 1, f"同 vector_id 应恰 1 条，实际 {len(rows)} 条"
        assert rows[0]["chunk_text"] == "第二次覆盖"

        # 收尾：不给共享集合留残留
        deleteDocumentChunksV2ByRun(900001)

    @pytest.mark.integration
    def test_v2_block_ids_empty_sentinel_roundtrip(self) -> None:
        """block_ids 空哨兵 "" 写入查回不失真（Milvus 标量无 NULL）。"""
        vectorId = f"i{uuid.uuid4().int % 10**8}s0002"[:64]
        ensureDocumentCollectionV2()
        insertDocumentChunksV2(
            [
                {
                    "vector_id": vectorId,
                    "document_id": "DOC-V2-SENTINEL",
                    "version_id": 2,
                    "index_run_id": 900002,
                    "parse_run_id": 700002,
                    "block_ids": "",
                    "chunk_id": "chunk-v2-sentinel",
                    "chunk_text": "无 block 溯源",
                    "chunk_sequence": 3,
                    "effective_date": "",
                    "security_level": "",
                    "page_number": None,
                    "section_name": None,
                    "paragraph_no": None,
                    "embedding": [0.3] * 1024,
                }
            ]
        )
        # 同 upsert 用例：flush 后 release + load 再对账，避免 Bounded 快照假旧值
        refreshCollection(ensureDocumentCollectionV2(), waitForLoad=False)

        rows = queryDocumentChunksV2(
            f'vector_id == "{vectorId}"',
            outputFields=[
                "block_ids",
                "chunk_sequence",
                "effective_date",
                "security_level",
                "page_number",
                "section_name",
                "paragraph_no",
            ],
            limit=10,
        )
        assert len(rows) == 1
        assert rows[0]["block_ids"] == ""
        assert rows[0]["chunk_sequence"] == 3
        assert rows[0]["effective_date"] == ""
        assert rows[0]["security_level"] == ""
        assert rows[0]["page_number"] == -1
        assert rows[0]["section_name"] == ""
        assert rows[0]["paragraph_no"] == -1

        deleteDocumentChunksV2ByRun(900002)

    @pytest.mark.integration
    def test_v2_delete_by_run_scopes_to_one_run(self) -> None:
        """deleteByRun 只删该 index_run 的记录，另一 run 的记录存活。"""
        runDel = 910001
        runKeep = 910002
        ensureDocumentCollectionV2()
        insertDocumentChunksV2(
            [
                {
                    "vector_id": f"i{runDel}s0001",
                    "document_id": "DOC-V2-DEL",
                    "version_id": 1,
                    "index_run_id": runDel,
                    "parse_run_id": 700003,
                    "block_ids": "b_1_0001",
                    "chunk_id": "chunk-v2-del",
                    "chunk_text": "待删除",
                    "chunk_sequence": 0,
                    "effective_date": "",
                    "security_level": "L1",
                    "page_number": 1,
                    "section_name": "",
                    "paragraph_no": 1,
                    "embedding": [0.4] * 1024,
                },
                {
                    "vector_id": f"i{runKeep}s0001",
                    "document_id": "DOC-V2-KEEP",
                    "version_id": 1,
                    "index_run_id": runKeep,
                    "parse_run_id": 700004,
                    "block_ids": "b_1_0001",
                    "chunk_id": "chunk-v2-keep",
                    "chunk_text": "不该被删",
                    "chunk_sequence": 0,
                    "effective_date": "",
                    "security_level": "L1",
                    "page_number": 1,
                    "section_name": "",
                    "paragraph_no": 1,
                    "embedding": [0.5] * 1024,
                },
            ]
        )

        deleteDocumentChunksV2ByRun(runDel)

        # release + load 强制 QueryNode 刷新 delta binlog（delete 立即可见）
        refreshCollection(ensureDocumentCollectionV2(), waitForLoad=False)
        delRows = queryDocumentChunksV2(
            f"index_run_id == {runDel}",
            outputFields=["vector_id"],
            limit=10,
        )
        keepRows = queryDocumentChunksV2(
            f"index_run_id == {runKeep}",
            outputFields=["vector_id", "chunk_id"],
            limit=10,
        )
        assert delRows == [], f"被删 run 不应有残留，实际 {delRows}"
        assert len(keepRows) == 1
        assert keepRows[0]["chunk_id"] == "chunk-v2-keep"

        # 收尾：清掉 KEEP run，不给共享集合留残留
        deleteDocumentChunksV2ByRun(runKeep)


def _findChunk(chunkId: str, embedding: list[float]) -> dict | None:
    """按 chunk_id 在检索结果里定位，避免依赖排序位置。

    集合是跨用例共享的，topK=1 取到的未必是本用例刚写的那条。
    **前置**：调用方必须先 ``refreshDocumentCollection()``（delete 后
    release + load 强制 QueryNode 刷新 delta binlog），否则刚 delete 的
    chunk 仍可能命中 search 结果。
    """
    for hit in searchDocumentChunks(embedding, topK=10):
        if hit["chunk_id"] == chunkId:
            return hit
    return None


# ---------------------------------------------------------------------------
# A5 语料口径（documentIds 范围限定）——批 3b Task 7 修复轮 1
#
# 背景：共享 dev 环境的 document_embeddings 集合混着历史冒烟/其它业务文档
# （本机实测 21 篇非语料文档、1297 行），它们**抢占 top-K 窗口** ⇒ 同一份
# golden 语料在不同环境跑出不同指标 ⇒ 跨环境对差被误判为回归。
#
# 修法：检索范围在 **Milvus 侧**限定（document_id in [...]），不是命中后过滤
# ——命中后过滤时非语料文档已占满 top-K，语料文档被挤出窗口 ⇒ 指标依旧漂移。
#
# ⚠️ 本组用例放在本文件（而非新建文件）：integration 的 CI 分片是
# **「排序后下标 mod N」**（app/utils/ci_shard.py 只用于 unit）⇒ 新增一个
# integration 文件会把 380+ 文件整体挪分片（仓内已记录的雷，见
# milvus_isolation.py 的分片归属注释）。本文件已自带 qa_ci 隔离库夹具 ⇒
# 无需新增文件即可覆盖 Milvus 侧语义。
# ---------------------------------------------------------------------------


def _scopeHit(documentId: str, chunkId: str) -> dict:
    """构造一条最小 chunk 记录（字段集与 ``_documentFields()`` 对齐）。"""
    return {
        "document_id": documentId,
        "chunk_id": chunkId,
        "chunk_text": f"语料口径测试文本 {chunkId}",
        "chunk_sequence": 0,
        "effective_date": "",
        "security_level": "L1",
        "page_number": 1,
        "section_name": "",
        "paragraph_no": 0,
        "embedding": [0.1] * 1024,
    }


@pytest.fixture
def scopedDocs() -> tuple[str, str]:
    """写入「语料文档 + 非语料文档」两条同向量记录，返回 (语料 id, 非语料 id)。

    两条向量完全相同 ⇒ 无过滤时它们在 top-K 里并列；**语料口径下非语料那条
    必须彻底不出现**（不是排在后面，是不参与检索）。
    """
    suffix = uuid.uuid4().hex[:10]
    corpusId = f"DOC-CORPUS-{suffix}"
    nonCorpusId = f"DOC-NONCORPUS-{suffix}"
    insertDocumentChunks([
        _scopeHit(corpusId, f"chunk-corpus-{suffix}"),
        _scopeHit(nonCorpusId, f"chunk-noncorpus-{suffix}"),
    ])
    refreshDocumentCollection()
    try:
        yield corpusId, nonCorpusId
    finally:
        deleteDocumentChunks(corpusId)
        deleteDocumentChunks(nonCorpusId)
        refreshDocumentCollection()


class TestCorpusScopeExcludesNonCorpus:
    def test_non_corpus_absent_under_corpus_scope(self, scopedDocs: tuple[str, str]) -> None:
        """语料口径 ⇒ 非语料文档**不参与检索**（不占窗口、不出现）。"""
        corpusId, nonCorpusId = scopedDocs
        hits = searchDocumentChunks(
            [0.1] * 1024,
            topK=10,
            documentIds=[corpusId],
        )
        hitIds = {hit["document_id"] for hit in hits}
        assert corpusId in hitIds, "语料文档应命中"
        assert nonCorpusId not in hitIds, "非语料文档不应出现在语料口径的检索结果里"

    def test_non_corpus_visible_without_scope(self, scopedDocs: tuple[str, str]) -> None:
        """不带语料口径 ⇒ 生产检索行为不变（非语料文档照常参与）。"""
        corpusId, nonCorpusId = scopedDocs
        hits = searchDocumentChunks([0.1] * 1024, topK=10)
        hitIds = {hit["document_id"] for hit in hits}
        assert corpusId in hitIds
        assert nonCorpusId in hitIds, "无语料口径时非语料文档应照常参与检索（现状行为）"

    def test_corpus_scope_limits_window(self, scopedDocs: tuple[str, str]) -> None:
        """语料口径 ⇒ **窗口内只有语料**（非语料不占 top-K 位置）。

        这是修法的关键点：若改成「命中后过滤」，非语料文档仍会占满 top-K，
        语料文档被挤出窗口 ⇒ 指标依旧随环境漂移。
        """
        corpusId, nonCorpusId = scopedDocs
        hits = searchDocumentChunks([0.1] * 1024, topK=1, documentIds=[corpusId])
        assert len(hits) == 1
        assert hits[0]["document_id"] == corpusId


class TestCorpusScopeOrthogonalToSecurity:
    def test_scope_and_security_both_apply(self, scopedDocs: tuple[str, str]) -> None:
        """语料口径与密级口径正交：两者同时生效，互不覆盖。"""
        corpusId, nonCorpusId = scopedDocs
        # 密级 L2 ⇒ 两条记录（security_level=L1）都不该命中
        hits = searchDocumentChunks(
            [0.1] * 1024,
            topK=10,
            securityLevel="L2",
            documentIds=[corpusId],
        )
        assert hits == [], "密级 L2 下 L1 记录不应命中（语料口径不能绕过密级过滤）"

    def test_scope_with_matching_security(self, scopedDocs: tuple[str, str]) -> None:
        """密级命中 + 语料口径 ⇒ 只剩语料文档。"""
        corpusId, nonCorpusId = scopedDocs
        hits = searchDocumentChunks(
            [0.1] * 1024,
            topK=10,
            securityLevel="L1",
            documentIds=[corpusId],
        )
        hitIds = {hit["document_id"] for hit in hits}
        assert hitIds == {corpusId}, f"应只剩语料文档，实际 {hitIds}"
