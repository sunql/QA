"""Milvus 文档 chunk 集合（document_embeddings v1/v2）写入与检索。

批 3b Task 4：从 milvus_client.py 拆出（该文件已 1000+ 行挂账，本批新增
v2 检索函数前先拆 document 检索段再进——同一先例：milvus_dual_write /
milvus_query_helpers / milvus_search）。

Provides:
- v1（现役检索担当）: ensureDocumentCollection / insertDocumentChunks /
  searchDocumentChunks / deleteDocumentChunks / queryDocumentChunks
- v2（批 3a 版本化底座 + 批 3b 检索切换）: ensureDocumentCollectionV2 /
  insertDocumentChunksV2 / searchDocumentChunksV2 / queryDocumentChunksV2 /
  deleteDocumentChunksV2ByRun

⚠️ 导入顺序约束（与 milvus_dual_write 等拆分先例一致）：本模块顶部从
milvus_client 导入共享 helper，milvus_client 在文件尾部 re-export 本模块
的名字 ⇒ 必须**先 import milvus_client**（直接先 import 本模块会触发
partially-initialized 循环导入）。消费契约（含测试 monkeypatch 目标）一律
走 milvus_client 命名空间，本模块只承载实现。
"""

from __future__ import annotations

import logging
from typing import Any

from pymilvus import Collection, DataType, FieldSchema

from app.domain.schemas import DOCUMENT_ID_RE
from app.infrastructure.milvus_client import (
    _DIM,
    _MILVUS_QUERY_PAGE,
    _ensureCollection,
    hnswSearchParams,
)
from app.infrastructure.milvus_collections import (
    DOCUMENT_EMBEDDINGS_COLLECTION,
    DOCUMENT_EMBEDDINGS_V2_COLLECTION,
)
from app.infrastructure.milvus_timeouts import flushTimeoutSeconds

logger = logging.getLogger(__name__)

_DOCUMENT_COLLECTION_NAME = DOCUMENT_EMBEDDINGS_COLLECTION  # SSOT（scripts 也 import milvus_client 的别名）
_DOCUMENT_COLLECTION_V2_NAME = DOCUMENT_EMBEDDINGS_V2_COLLECTION  # 批 3a 版本化向量底座（SSOT）

#: document_id 白名单（终审 B1：Milvus expr 注入防线）。Milvus expr 是字符串
#: 拼接 ⇒ 必须先校验，否则文档 id 里的引号可闭合表达式并注入额外条件。
#: 长度上界 50 = 两个集合 ``document_id`` 列的 ``max_length``（超长 id 本就不存在）。
#: SSOT = ``domain.schemas.DOCUMENT_ID_PATTERN``（写入端同源拦截，禁止在此另起
#: 一份正则——两份安全正则会漂移）。
_DOCUMENT_ID_PATTERN = DOCUMENT_ID_RE


def validateDocumentId(documentId: str) -> None:
    """document_id 白名单守卫（终审 B1：Milvus expr 注入防线）。

    所有**按单个 document_id 拼 expr** 的入口（``deleteDocumentChunks`` /
    ``queryDocumentChunks`` 及服务的 ``_deleteV2ShadowChunks`` 反查）必须先过
    本守卫：不匹配白名单 ⇒ ``ValueError``（expr 不构造、Milvus 不触达）。
    白名单 SSOT 见 ``domain.schemas.DOCUMENT_ID_PATTERN`` 注释（含存量兼容
    依据）。
    """
    if not _DOCUMENT_ID_PATTERN.fullmatch(documentId):
        raise ValueError(f"非法 document_id（白名单拦截）: {documentId!r}")


# ---------------------------------------------------------------------------
# Phase 5.2: document_embeddings（文档向量，v1 现役）
# ---------------------------------------------------------------------------


def _documentFields() -> list[FieldSchema]:
    """document_embeddings 的字段定义。

    ⚠️ 顺序即契约：``insertDocumentChunks`` 用位置列表写数据，增删字段必须
    同时改这里与那里的 data 列表。``id`` 是 auto_id 主键，不出现在 data 中。
    ⚠️ Milvus 2.4 标量字段不支持 NULL，空值用哨兵：页码/段号 -1，章节 ""。
    """
    return [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="document_id", dtype=DataType.VARCHAR, max_length=50),
        FieldSchema(name="chunk_id", dtype=DataType.VARCHAR, max_length=64),
        FieldSchema(name="chunk_text", dtype=DataType.VARCHAR, max_length=4000),
        FieldSchema(name="chunk_sequence", dtype=DataType.INT64),
        FieldSchema(name="effective_date", dtype=DataType.VARCHAR, max_length=20),
        FieldSchema(name="security_level", dtype=DataType.VARCHAR, max_length=10),
        FieldSchema(name="page_number", dtype=DataType.INT64),
        FieldSchema(name="section_name", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="paragraph_no", dtype=DataType.INT64),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=_DIM),
    ]


def ensureDocumentCollection() -> Collection:
    """确保 document_embeddings 集合存在（不存在则创建）。"""
    return _ensureCollection(_DOCUMENT_COLLECTION_NAME, _documentFields())


def _locatorInt(value: Any) -> int:
    """Milvus 标量不可为 NULL，缺失定位符写哨兵 -1（非合法页码/段号）。"""
    return int(value) if value is not None else -1


def _securityExpr(
    securityLevel: str | None,
    clearanceLevels: list[str] | None,
) -> str | None:
    """密级过滤 → Milvus ``expr``（v1/v2 检索共用，语义逐字一致）。

    ``clearanceLevels`` 非空列表优先（IN 列表）；否则单一 ``securityLevel``
    等值；都不传 = 不过滤（``None``）。
    """
    if clearanceLevels is not None and len(clearanceLevels) > 0:
        quoted = ", ".join(f'"{level}"' for level in clearanceLevels)
        return f"security_level in [{quoted}]"
    if securityLevel is not None:
        return f'security_level == "{securityLevel}"'
    return None


def _documentIdsExpr(documentIds: list[str] | None) -> str | None:
    """文档集合过滤 → Milvus ``expr``（**评估侧语料口径专用**）。

    ⚠️ **只服务于 A5 语料口径**（批 3b Task 7 修复轮 1）：共享 dev 环境的
    ``document_embeddings`` 集合里混着历史冒烟/其它业务文档（实测本机 21 篇
    非语料文档、1297 行），它们会抢占 top-K 窗口 ⇒ 同一份语料在不同环境跑出
    不同指标（跨环境对差误判的根源）。

    本函数把检索**限定在给定 document_id 集合内**（Milvus 侧过滤，不是命中后
    过滤）——命中后过滤会让 top-K 窗口被非语料文档占满，语料文档被挤出窗口
    ⇒ 指标仍然不可比。

    与 ``_securityExpr`` 语义正交：两者都非空时用 ``and`` 合并。
    文档 id 走**白名单校验**（``_DOCUMENT_ID_PATTERN``）后才拼进 expr ——
    Milvus expr 是字符串拼接，不校验则 id 里的引号可闭合表达式并注入额外条件。
    """
    if not documentIds:
        return None
    safeIds = []
    for docId in documentIds:
        if not _DOCUMENT_ID_PATTERN.fullmatch(docId):
            raise ValueError(f"非法 document_id（语料口径过滤）: {docId!r}")
        safeIds.append(f'"{docId}"')
    return f"document_id in [{', '.join(safeIds)}]"


def _combineExprs(*exprs: str | None) -> str | None:
    """合并多个可选 Milvus 过滤表达式（全部为空 ⇒ 不过滤）。

    括号包裹每个子表达式 ⇒ 多条件时语义无歧义（``and`` 优先级高于 ``in``/``==``）。
    """
    active = [e for e in exprs if e]
    if not active:
        return None
    if len(active) == 1:
        return active[0]
    return " and ".join(f"({e})" for e in active)


def insertDocumentChunks(records: list[dict[str, Any]]) -> None:
    """批量插入文档 chunk 向量记录。

    Args:
        records: 每条记录含 document_id, chunk_id, chunk_text, chunk_sequence,
                 effective_date, security_level, page_number, section_name,
                 paragraph_no, embedding。

                定位符为 None 时写哨兵（页码/段号 -1，章节 ""）。
                顺序必须与 ``_documentFields()`` 一致（id 除外）。
    """
    collection = ensureDocumentCollection()
    data = [
        [r["document_id"] for r in records],
        [r["chunk_id"] for r in records],
        [r["chunk_text"][:4000] for r in records],  # truncate to max_length
        [r["chunk_sequence"] for r in records],
        [r.get("effective_date") or "" for r in records],
        [r.get("security_level") or "" for r in records],
        [_locatorInt(r.get("page_number")) for r in records],
        [(r.get("section_name") or "")[:200] for r in records],
        [_locatorInt(r.get("paragraph_no")) for r in records],
        [r["embedding"] for r in records],
    ]
    collection.insert(data)
    collection.flush(timeout=flushTimeoutSeconds())
    logger.info("Inserted %d document chunks into Milvus", len(records))


def searchDocumentChunks(
    queryEmbedding: list[float],
    *,
    securityLevel: str | None = None,
    clearanceLevels: list[str] | None = None,
    topK: int = 5,
    consistencyLevel: str | None = None,
    documentIds: list[str] | None = None,
) -> list[dict[str, Any]]:
    """向量相似度检索文档 chunks。

    Args:
        queryEmbedding: 查询向量
        securityLevel: 可选，按单一安全等级过滤（L1/L2/L3）；与 clearanceLevels 互斥
        clearanceLevels: 可选，按密级列表过滤（Task 4.3）；优先级高于 securityLevel
        topK: 返回条数
        consistencyLevel: 可选覆盖（``"Strong"`` 等）；见 ``queryWikiPageChunks`` 注释。
            生产检索路径不传；测试在 delete 后立即验证时传 ``"Strong"``。
        documentIds: 可选，**语料口径**限定（仅 A5 评估侧使用；生产检索不传）。
            非空时检索被限定在这批 document_id 内（Milvus 侧过滤）⇒ 共享集合里的
            非语料文档不抢占 top-K 窗口 ⇒ 跨环境指标可比。详见 ``_documentIdsExpr``。

    Returns:
        匹配的 chunk 列表，含 document_id, chunk_id, chunk_text, chunk_sequence,
        security_level, page_number, section_name, paragraph_no, distance

        注意定位符是**哨兵值**：无页码/段号时为 -1，无章节时为 ""（Milvus 2.4
        标量字段不支持 NULL），消费方需自行判断，不要直接展示 -1。
    """
    collection = ensureDocumentCollection()
    expr = _combineExprs(
        _securityExpr(securityLevel, clearanceLevels),
        _documentIdsExpr(documentIds),
    )
    searchKwargs: dict[str, Any] = {
        "data": [queryEmbedding],
        "anns_field": "embedding",
        "param": hnswSearchParams(topK),
        "limit": topK,
        "output_fields": [
            "document_id",
            "chunk_id",
            "chunk_text",
            "chunk_sequence",
            "security_level",
            "page_number",
            "section_name",
            "paragraph_no",
        ],
        "expr": expr,
    }
    if consistencyLevel is not None:
        searchKwargs["consistency_level"] = consistencyLevel
    results = collection.search(**searchKwargs)

    hits: list[dict[str, Any]] = []
    for result in results:
        for hit in result:
            hits.append({
                "document_id": hit.entity.get("document_id"),
                "chunk_id": hit.entity.get("chunk_id"),
                "chunk_text": hit.entity.get("chunk_text"),
                "chunk_sequence": hit.entity.get("chunk_sequence"),
                "security_level": hit.entity.get("security_level"),
                "page_number": hit.entity.get("page_number"),
                "section_name": hit.entity.get("section_name"),
                "paragraph_no": hit.entity.get("paragraph_no"),
                "distance": float(hit.distance),
            })
    return hits


def deleteDocumentChunks(documentId: str) -> None:
    """删除指定 document_id 的全部 chunk。

    表达式**必须**带 document_id 过滤：集合是跨调用方共享的，一个没有
    过滤条件的 ``collection.delete("")`` 会把整个集合清空。
    终审 B1：id 先过白名单守卫（含引号的 id 可闭合 ``==`` 表达式注入额外
    条件 ⇒ 未授权批量销毁）；不匹配 ⇒ ``ValueError``，expr 不构造。
    """
    validateDocumentId(documentId)
    collection = ensureDocumentCollection()
    collection.delete(f'document_id == "{documentId}"')
    collection.flush(timeout=flushTimeoutSeconds())
    logger.info("Deleted Milvus document chunks for document_id=%s", documentId)


def queryDocumentChunks(
    documentId: str,
    consistency_level: str | None = None,
) -> list[dict[str, Any]]:
    """按 document_id 查出该文档的全部 chunk（不走向量检索）。

    门禁脚本要检查的是「写进去的定位符对不对」，不是「检索得准不准」。
    用 ``searchDocumentChunks`` 会因为集合跨调用方共享、topK 截断而漏掉
    目标行 —— 那会把门禁变成抛硬币。

    单个 document 的 chunk 数远低于 ``_MILVUS_QUERY_PAGE``，故仍用单次 query
    （超出该上限会被静默截断；真有单文档超限的一天，需与 listAllEmbeddings 一样
    改走 ``_queryAllRows``）。

    `consistency_level`：见 `queryWikiPageChunks` 注释；测试场景在 delete 后
    立即回读验证时传 ``"Strong"``。

    终审 B1：id 先过白名单守卫（``validateDocumentId``）再拼 expr。
    """
    validateDocumentId(documentId)
    collection = ensureDocumentCollection()
    collection.load()
    kwargs: dict[str, Any] = {"limit": _MILVUS_QUERY_PAGE}
    if consistency_level is not None:
        kwargs["consistency_level"] = consistency_level
    return collection.query(
        expr=f'document_id == "{documentId}"',
        output_fields=[
            "document_id",
            "chunk_id",
            "chunk_text",
            "chunk_sequence",
            "page_number",
            "section_name",
            "paragraph_no",
        ],
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 批 3a: document_embeddings_v2（版本化向量底座）
# ---------------------------------------------------------------------------
# 与 v1 的关系：v2 是**可重建的影子**（批 3a 不承担检索责任）；批 3b Task 4
# 起经 ``searchDocumentChunksV2`` 承担检索（DOCUMENT_VECTOR_COLLECTION=v2）。
# 差异要点：显式主键 vector_id（auto_id=False，确定性 id ⇒ 按 run 幂等重写）；
# 新增 version_id / index_run_id / parse_run_id / block_ids 溯源字段。
# HNSW 索引参数与 v1 完全一致（M=16 / efC=200 / L2，走 _ensureCollection 同款路径）。


def _documentFieldsV2() -> list[FieldSchema]:
    """document_embeddings_v2 的字段定义（schema 口径见设计文档 §v2）。

    ⚠️ 顺序即契约：``insertDocumentChunksV2`` 用位置列表写数据，增删字段必须
    同时改这里与那里的 data 列表。与 v1 不同，主键 ``vector_id`` 由调用方
    **显式提供**（``auto_id=False``）⇒ 也出现在 data 第一位，漏一位全错。
    ⚠️ Milvus 2.4 标量字段不支持 NULL，空值用哨兵：block_ids/日期/章节 ""，
    页码/段号 -1（与 v1 哨兵口径一致）。``block_ids=""`` = 无 DB 块证据
    （多空块聚合的纯逗号结果由编排层归一为 ""）；3b 判内联哨兵以
    ``parse_run_id == 0`` 优先，勿只依赖 ``block_ids``。
    """
    return [
        FieldSchema(name="vector_id", dtype=DataType.VARCHAR, max_length=64, is_primary=True, auto_id=False),
        FieldSchema(name="document_id", dtype=DataType.VARCHAR, max_length=50),
        FieldSchema(name="version_id", dtype=DataType.INT64),
        FieldSchema(name="index_run_id", dtype=DataType.INT64),
        FieldSchema(name="parse_run_id", dtype=DataType.INT64),
        FieldSchema(name="block_ids", dtype=DataType.VARCHAR, max_length=1024),
        FieldSchema(name="chunk_id", dtype=DataType.VARCHAR, max_length=64),
        FieldSchema(name="chunk_text", dtype=DataType.VARCHAR, max_length=4000),
        FieldSchema(name="chunk_sequence", dtype=DataType.INT64),
        FieldSchema(name="effective_date", dtype=DataType.VARCHAR, max_length=20),
        FieldSchema(name="security_level", dtype=DataType.VARCHAR, max_length=10),
        FieldSchema(name="page_number", dtype=DataType.INT64),
        FieldSchema(name="section_name", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="paragraph_no", dtype=DataType.INT64),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=_DIM),
    ]


def ensureDocumentCollectionV2() -> Collection:
    """确保 document_embeddings_v2 集合存在（不存在则创建并建 HNSW 索引）。

    索引参数与 v1 同款（``_ensureEmbeddingIndex``：HNSW M=16 / efC=200 / L2）。
    """
    return _ensureCollection(_DOCUMENT_COLLECTION_V2_NAME, _documentFieldsV2())


def insertDocumentChunksV2(records: list[dict[str, Any]]) -> int:
    """批量写入 v2 chunk 记录，按 vector_id 幂等（upsert 语义）。

    幂等实现：先 ``delete``（``vector_id in [...]``）再 ``insert``——与 v1 的
    「删旧写新」同款语义，且同一次 flush 内 DML 按序生效；仓内无 Milvus
    upsert 先例，不引入新 API。vector_id 由切分器确定性生成
    （``f"i{index_run_id}s{seq:04d}"``）⇒ 同 index_run 重写安全。

    Args:
        records: 每条记录含 vector_id（必填、非空）、document_id, version_id,
                 index_run_id, parse_run_id, block_ids, chunk_id, chunk_text,
                 chunk_sequence, effective_date, security_level, page_number,
                 section_name, paragraph_no, embedding。
                 顺序必须与 ``_documentFieldsV2()`` 一致（含 vector_id 在首位）。
                 定位符为 None 时写哨兵（页码/段号 -1，block_ids/日期/章节 ""；
                 ``block_ids=""`` = 无 DB 块，判内联哨兵以 parse_run_id==0 优先）。

    Returns:
        写入条数（= len(records)；空列表直接返回 0，不碰 Milvus）。
    """
    if not records:
        return 0
    vectorIds = []
    for record in records:
        vectorId = record.get("vector_id")
        if not vectorId or not isinstance(vectorId, str):
            raise ValueError(f"v2 记录缺合法 vector_id（显式主键）：{vectorId!r}")
        vectorIds.append(vectorId)
    collection = ensureDocumentCollectionV2()
    # 幂等 delete 半边：按显式主键清掉旧版本行，随后 insert 新行
    collection.delete("vector_id in [" + ",".join(f'"{v}"' for v in vectorIds) + "]")
    data = [
        [r["vector_id"] for r in records],
        [r["document_id"] for r in records],
        [r["version_id"] for r in records],
        [r["index_run_id"] for r in records],
        [r["parse_run_id"] for r in records],
        [(r.get("block_ids") or "")[:1024] for r in records],
        [r["chunk_id"] for r in records],
        [r["chunk_text"][:4000] for r in records],  # truncate to max_length
        [r["chunk_sequence"] for r in records],
        [r.get("effective_date") or "" for r in records],
        [r.get("security_level") or "" for r in records],
        [_locatorInt(r.get("page_number")) for r in records],
        [(r.get("section_name") or "")[:200] for r in records],
        [_locatorInt(r.get("paragraph_no")) for r in records],
        [r["embedding"] for r in records],
    ]
    collection.insert(data)
    collection.flush(timeout=flushTimeoutSeconds())
    logger.info("Inserted %d document chunks into Milvus (v2)", len(records))
    return len(records)


def reflushDocumentCollectionV2(*, timeoutSeconds: float = 30.0) -> None:
    """再 seal 一次 v2 集合（flush 超时后的补救：超时是**可见性**问题）。

    ⚠️ **不重插数据**（P0-02 T04）：重插 = 再一次 delete + insert，在 flush 边界
    竞态下会产生同一 ``vector_id`` 的两行 ⇒ 新增的「多余片段」检测会让该批次
    永远对不上账。这里只补「等 seal 完成」。

    失败只 warning（调用方据此按未落库处理）。
    """
    collection = ensureDocumentCollectionV2()
    try:
        collection.flush(timeout=float(timeoutSeconds))
    except Exception as exc:  # noqa: BLE001 —— 补 flush 失败不抛给调用方
        logger.warning(
            "补 flush 失败（v2 集合）：timeout=%s err=%r", timeoutSeconds, exc
        )


def queryDocumentChunksV2(
    expr: str,
    *,
    outputFields: list[str],
    limit: int = 10,
) -> list[dict[str, Any]]:
    """按标量表达式直查 v2 记录（不走向量检索；对账/测试用）。

    用 ``query`` 而非 ``search``：对账要的是「写进去的字段对不对」。
    ``limit`` 超过 ``_MILVUS_QUERY_PAGE`` 会被服务端静默截断（见
    milvus_client 模块头注释）；对账场景的结果集应远小于该上限。

    Args:
        expr: Milvus 标量过滤表达式（如 ``index_run_id == 42``）。**必须**带
              过滤条件，不许传恒真式清空集合。
        outputFields: 要取回的字段名列表。
        limit: 返回条数上限。
    """
    collection = ensureDocumentCollectionV2()
    collection.load()
    return collection.query(expr=expr, output_fields=outputFields, limit=limit)


def deleteDocumentChunksV2ByRun(indexRunId: int) -> None:
    """删除指定 index_run 批次的全部 v2 记录（按 run 重建的前置）。

    表达式**必须**带 index_run_id 过滤（int 强转防注入）：集合是跨 run 共享的，
    无过滤的 delete 会清空整个 v2 集合。
    """
    collection = ensureDocumentCollectionV2()
    collection.delete(f"index_run_id == {int(indexRunId)}")
    collection.flush(timeout=flushTimeoutSeconds())
    logger.info("Deleted Milvus v2 document chunks for index_run_id=%s", indexRunId)


def searchDocumentChunksV2(
    queryEmbedding: list[float],
    *,
    securityLevel: str | None = None,
    clearanceLevels: list[str] | None = None,
    topK: int = 5,
    consistencyLevel: str | None = None,
    documentIds: list[str] | None = None,
) -> list[dict[str, Any]]:
    """v2 底座向量相似度检索文档 chunks（批 3b Task 4，本批唯一新增检索函数）。

    检索参数/哨兵语义与 v1 ``searchDocumentChunks`` 平移（HNSW
    ``ef=max(64, limit)`` 同源 ``hnswSearchParams``；密级 expr 共用
    ``_securityExpr``）；差异：

    - **批次过滤不做在 Milvus 层**：查询侧无法携带「每个 document 的
      catalog 当前指针」维度 ⇒ 此处全集合检索（expr 仅密级，与 v1 同语义），
      应用层（``rag_service.searchDocuments`` v2 分支）命中后按
      ``catalog.published_index_run_id`` 过滤（指针 NULL = fail-closed 丢弃）。
    - output_fields 全 14 字段直出（终审 M-3 笔误订正）：A5 依赖的 document_id/page_number +
      vector_id/version_id/index_run_id/parse_run_id/block_ids/chunk_id
      新溯源口径（``index_run_id`` 是应用层批次过滤的判据）。

    哨兵与 v1 一致：无页码/段号 -1，block_ids/日期/章节 ""（Milvus 2.4 标量
    不支持 NULL），消费方自行解释，不直接展示 -1。

    ``documentIds``：可选，**语料口径**限定（仅 A5 评估侧使用；生产检索不传），
    语义与 v1 ``searchDocumentChunks`` 同款 —— 详见 ``_documentIdsExpr``。
    """
    collection = ensureDocumentCollectionV2()
    expr = _combineExprs(
        _securityExpr(securityLevel, clearanceLevels),
        _documentIdsExpr(documentIds),
    )
    searchKwargs: dict[str, Any] = {
        "data": [queryEmbedding],
        "anns_field": "embedding",
        "param": hnswSearchParams(topK),
        "limit": topK,
        "output_fields": [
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
        ],
        "expr": expr,
    }
    if consistencyLevel is not None:
        searchKwargs["consistency_level"] = consistencyLevel
    results = collection.search(**searchKwargs)

    hits: list[dict[str, Any]] = []
    for result in results:
        for hit in result:
            hits.append({
                "vector_id": hit.entity.get("vector_id"),
                "document_id": hit.entity.get("document_id"),
                "version_id": hit.entity.get("version_id"),
                "index_run_id": hit.entity.get("index_run_id"),
                "parse_run_id": hit.entity.get("parse_run_id"),
                "block_ids": hit.entity.get("block_ids"),
                "chunk_id": hit.entity.get("chunk_id"),
                "chunk_text": hit.entity.get("chunk_text"),
                "chunk_sequence": hit.entity.get("chunk_sequence"),
                "effective_date": hit.entity.get("effective_date"),
                "security_level": hit.entity.get("security_level"),
                "page_number": hit.entity.get("page_number"),
                "section_name": hit.entity.get("section_name"),
                "paragraph_no": hit.entity.get("paragraph_no"),
                "distance": float(hit.distance),
            })
    return hits
