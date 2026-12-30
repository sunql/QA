#!/usr/bin/env python3
"""V1.0 B02 · 真实检索证据（O-13）+ PG/MinIO 真实版本关联 + 权限负例。

## 做什么

1. **真实源数据（只读）**：从共享元数据库（5433 ``qa_metadata``，只读连接）
   取 3 份真实已发布文档（L1/L2/L3 各一份：``DOC-EVAL-001/002/003``）的
   catalog / version / parse_run / blocks 行，复制到隔离库（D01 5434
   ``qa_metadata_test_d01``，生成新的隔离 id）。
2. **真实版本关联**：核验 ``document_version.source_key`` 指向的 MinIO 对象
   存在、大小与 SHA-256 与 DB 一致（**只读读取**，证据不含正文）。
3. **真实向量召回**：用**真实 embedding provider**（共享库激活的
   oMLX ``bge-m3-mlx-8bit``，只读读取配置并进程内解密，不落盘）为新版本
   分片生成 1024 维向量，写入**隔离 Milvus 库 ``qa_d01``** 的
   ``document_embeddings_v2`` 集合（生产 insert 函数）。
   - 同时写入一个**旧版本**批次（SUPERSEDED + 旧 index_run），验证
     检索按 ``catalog.published_index_run_id`` 指针过滤、旧版本零泄漏。
4. **权限 / 负例**（真实身份 ``resolveEvalUser`` → 真实 D01 用户）：
   - 采购/法务/普通（默认密级 L0/L1）只召回 L1 文档；L2/L3 零命中；
   - 管理员（L3）可见 L1/L2/L3；
   - 撤销文档（``ai_context_enabled=false``）→ 零命中；
   - 缺发布指针（``published_index_run_id=NULL``）→ fail-closed 零命中；
   - 锚点校验：命中的 ``version_id/parse_run_id/block_ids/page_number``
     与隔离库真实 block 行一致。
5. **Milvus 库存**：记录 default 库与 qa_d01 库集合/行数（含
   “共享 default 无 document_embeddings* 集合” 的缺索引事实）。

证据不含文档正文/片段文本；只保留标识、距离/得分、版本与 page/chunk anchors。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

DOC_IDS: tuple[str, ...] = ("DOC-EVAL-001", "DOC-EVAL-002", "DOC-EVAL-003")
QUERY = "预付款比例与逾期交货扣款比例"
JSONB_COLUMNS = {
    "document_parse_run": {"per_page_summary", "coverage"},
    "document_block": {"locator", "section_path", "table_data"},
}


def _sha256OfObject(client: Any, bucket: str, key: str) -> tuple[int, str]:
    resp = client.get_object(bucket, key)
    digest = hashlib.sha256()
    size = 0
    try:
        for chunk in resp.stream(65536):
            digest.update(chunk)
            size += len(chunk)
    finally:
        resp.close()
        resp.release_conn()
    return size, digest.hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        return json.loads(value)
    return value


async def _insert_row(
    conn: Any,
    table: str,
    values: dict[str, Any],
    *,
    jsonbCols: set[str] | None = None,
) -> int:
    cols = list(values.keys())
    placeholders = []
    params: dict[str, Any] = {}
    for col in cols:
        if jsonbCols and col in jsonbCols and values[col] is not None:
            placeholders.append(f"CAST(:{col} AS jsonb)")
            params[col] = json.dumps(values[col], ensure_ascii=False)
        else:
            placeholders.append(f":{col}")
            params[col] = values[col]
    sql = (
        f"INSERT INTO {table} ({', '.join(cols)}) "
        f"VALUES ({', '.join(placeholders)}) RETURNING id"
    )
    from sqlalchemy import text

    rowId = (await conn.execute(text(sql), params)).scalar_one()
    return int(rowId)


async def _copy_doc(
    shared: Any,
    isolated: Any,
    docId: str,
    *,
    embedClient: Any,
    minioClient: Any,
    bucket: str,
    runTag: str,
) -> dict[str, Any]:
    from sqlalchemy import text

    catalog = (
        await shared.execute(
            text("SELECT * FROM document_catalog WHERE document_id = :d"),
            {"d": docId},
        )
    ).mappings().one()
    versionIdShared = catalog.get("published_version_id")
    if versionIdShared is None:
        versionRow = (
            await shared.execute(
                text(
                    "SELECT * FROM document_version WHERE catalog_id = :c "
                    "AND status = 'PUBLISHED' ORDER BY id DESC LIMIT 1"
                ),
                {"c": catalog["id"]},
            )
        ).mappings().one()
    else:
        versionRow = (
            await shared.execute(
                text("SELECT * FROM document_version WHERE id = :v"),
                {"v": versionIdShared},
            )
        ).mappings().one()
    parseRow = (
        await shared.execute(
            text(
                "SELECT * FROM document_parse_run WHERE version_id = :v "
                "AND quality_status = 'READY' ORDER BY id DESC LIMIT 1"
            ),
            {"v": versionRow["id"]},
        )
    ).mappings().one()
    blockRows = (
        await shared.execute(
            text(
                "SELECT * FROM document_block WHERE parse_run_id = :p "
                "ORDER BY block_no"
            ),
            {"p": parseRow["id"]},
        )
    ).mappings().all()

    # --- MinIO 真实版本关联（只读）---
    sourceKey = str(versionRow["source_key"])
    parsed = urlparse(sourceKey)
    objBucket = parsed.netloc or bucket
    objKey = parsed.path.lstrip("/")
    try:
        minioExists = bool(minioClient.stat_object(objBucket, objKey)) if objKey else False
    except Exception:  # noqa: BLE001 - 对象不存在 ⇒ 关联失败（记录不抛）
        minioExists = False
    objSize, objSha = (
        _sha256OfObject(minioClient, objBucket, objKey)
        if minioExists
        else (0, "")
    )
    versionAssociation = {
        "document_id": docId,
        "source_key": sourceKey,
        "object_exists": minioExists,
        "object_size": objSize,
        "object_sha256": objSha,
        "db_sha256": versionRow["sha256"],
        "db_file_size": versionRow["file_size"],
        "size_matches": objSize == versionRow["file_size"],
        "sha256_matches": objSha == versionRow["sha256"],
    }

    # --- 复制 catalog / version / parse_run / block 到隔离库 ---
    catValues = {
        k: v for k, v in dict(catalog).items() if k != "id"
    }
    catValues["published_version_id"] = None
    catValues["published_index_run_id"] = None
    newCatalogId = await _insert_row(isolated, "document_catalog", catValues)

    verValues = {k: v for k, v in dict(versionRow).items() if k != "id"}
    verValues["catalog_id"] = newCatalogId
    newVersionId = await _insert_row(isolated, "document_version", verValues)

    parseValues = {k: v for k, v in dict(parseRow).items() if k != "id"}
    parseValues["version_id"] = newVersionId
    parseValues["supersedes_id"] = None
    newParseRunId = await _insert_row(
        isolated,
        "document_parse_run",
        parseValues,
        jsonbCols=JSONB_COLUMNS["document_parse_run"],
    )

    for block in blockRows:
        blockValues = {k: v for k, v in dict(block).items() if k != "id"}
        blockValues["parse_run_id"] = newParseRunId
        await _insert_row(
            isolated,
            "document_block",
            blockValues,
            jsonbCols=JSONB_COLUMNS["document_block"],
        )

    # --- 旧版本（SUPERSEDED）与旧 index_run（验证旧版本零泄漏）---
    oldVerValues = {k: v for k, v in dict(versionRow).items() if k != "id"}
    oldVerValues["catalog_id"] = newCatalogId
    oldVerValues["version_no"] = 99
    oldVerValues["version_label"] = "v0.9-old"
    oldVerValues["status"] = "SUPERSEDED"
    newOldVersionId = await _insert_row(
        isolated, "document_version", oldVerValues
    )

    # --- 分片（生产 chunk_splitter，真实 blocks → VersionedChunk）---
    from app.services.chunk_splitter import SplitSource, splitIntoVersionedChunks

    sources: list[SplitSource] = []
    insertedBlocks = (
        await isolated.execute(
            text(
                "SELECT block_id, text, locator FROM document_block "
                "WHERE parse_run_id = :p ORDER BY block_no"
            ),
            {"p": newParseRunId},
        )
    ).mappings().all()
    for row in insertedBlocks:
        locator = _jsonable(row["locator"]) or {}
        if not isinstance(locator, dict):
            locator = {}
        sources.append(
            SplitSource(
                block_id=str(row["block_id"] or ""),
                text=str(row["text"] or ""),
                page_number=locator.get("page"),
                section_name=locator.get("sectionName"),
                paragraph_no=locator.get("paragraphNo"),
            )
        )
    chunks = splitIntoVersionedChunks(
        sources, versionId=newVersionId, runNo=1
    )
    oldChunks = splitIntoVersionedChunks(
        sources, versionId=newOldVersionId, runNo=1
    )

    # --- 真实 embedding（oMLX via shared active provider）---
    texts = [chunk.text for chunk in chunks]
    vectors, promptTokens = await embedClient.embedWithUsage(texts)
    if len(vectors) != len(chunks):
        raise RuntimeError("embedding 数量与分片不一致")

    # --- 隔离库 index_run 行（旧 + 新）---
    from app.services.chunk_splitter import parseConfigHash

    profile = parseConfigHash()
    embedModel = getattr(embedClient, "modelName", "") or ""
    oldRunValues = {
        "version_id": newOldVersionId,
        "parse_run_id": newParseRunId,
        "run_no": 1,
        "model_id": embedModel,
        "chunk_profile": profile,
        "expected_count": len(oldChunks),
        "written_count": len(oldChunks),
        "state": "RETIRED",
        "embedding_model": embedModel,
        "embedding_dimension": len(vectors[0]),
    }
    oldRunId = await _insert_row(
        isolated, "document_index_run", oldRunValues
    )
    newRunValues = {
        "version_id": newVersionId,
        "parse_run_id": newParseRunId,
        "run_no": 1,
        "model_id": embedModel,
        "chunk_profile": profile,
        "expected_count": len(chunks),
        "written_count": len(chunks),
        "state": "VERIFIED",
        "embedding_model": embedModel,
        "embedding_dimension": len(vectors[0]),
    }
    newRunId = await _insert_row(
        isolated, "document_index_run", newRunValues
    )
    await isolated.execute(
        text(
            "UPDATE document_catalog SET published_version_id = :v, "
            "published_index_run_id = :r WHERE id = :c"
        ),
        {"v": newVersionId, "r": newRunId, "c": newCatalogId},
    )

    # --- 写入隔离 Milvus 集合（qa_d01 / document_embeddings_v2）---
    import app.infrastructure.milvus_client  # noqa: F401 - 循环导入顺序契约
    from app.infrastructure.milvus_document_search import insertDocumentChunksV2

    def _mkRecords(
        chunksIn: list[Any],
        vectorsIn: list[list[float]],
        *,
        versionId: int,
        runId: int,
        tag: str,
    ) -> list[dict[str, Any]]:
        effDate = (
            str(catalog.get("effective_date"))
            if catalog.get("effective_date")
            else ""
        )
        return [
            {
                "vector_id": f"{tag}i{runId}s{chunk.sequence:04d}",
                "document_id": docId,
                "version_id": versionId,
                "index_run_id": runId,
                "parse_run_id": newParseRunId,
                "block_ids": ",".join(
                    [bid for bid in chunk.block_ids if bid]
                ),
                "chunk_id": chunk.chunk_id,
                "chunk_text": chunk.text,
                "chunk_sequence": chunk.sequence,
                "effective_date": effDate,
                "security_level": str(catalog["security_level"]),
                "page_number": chunk.page_number,
                "section_name": chunk.section_name,
                "paragraph_no": chunk.paragraph_no,
                "embedding": vectorsIn[index],
            }
            for index, chunk in enumerate(chunksIn)
        ]

    # 旧批次复用同一批真实向量（同内容旧版本）
    oldRecords = _mkRecords(
        oldChunks, vectors, versionId=newOldVersionId, runId=oldRunId, tag="old"
    )
    insertDocumentChunksV2(oldRecords)
    newRecords = _mkRecords(
        chunks, vectors, versionId=newVersionId, runId=newRunId, tag=""
    )
    insertDocumentChunksV2(newRecords)

    return {
        "document_id": docId,
        "document_name": str(catalog["document_name"]),
        "document_type": str(catalog["document_type"]),
        "security_level": str(catalog["security_level"]),
        "status": str(catalog["status"]),
        "ai_context_enabled": bool(catalog["ai_context_enabled"]),
        "isolated_ids": {
            "catalog_id": newCatalogId,
            "version_id": newVersionId,
            "parse_run_id": newParseRunId,
            "index_run_id": newRunId,
            "old_version_id": newOldVersionId,
            "old_index_run_id": oldRunId,
            "block_count": len(insertedBlocks),
            "chunk_count": len(chunks),
        },
        "minio_version_association": versionAssociation,
        "milvus": {
            "collection": "document_embeddings_v2",
            "database": "qa_d01",
            "written_records": len(oldRecords) + len(newRecords),
            "embedding_provider": {
                "model": embedModel,
                "dimension": len(vectors[0]),
                "prompt_tokens": promptTokens,
            },
        },
        "shared_source": {
            "catalog_id": int(catalog["id"]),
            "version_id": int(versionRow["id"]),
            "parse_run_id": int(parseRow["id"]),
            "block_count": len(blockRows),
        },
    }


def _hitView(hit: dict[str, Any]) -> dict[str, Any]:
    """脱敏命中视图：**不含 chunk_text**。"""
    return {
        "document_id": hit.get("document_id"),
        "version_id": hit.get("version_id"),
        "parse_run_id": hit.get("parse_run_id"),
        "index_run_id": hit.get("index_run_id"),
        "chunk_id": hit.get("chunk_id"),
        "chunk_sequence": hit.get("chunk_sequence"),
        "page_number": hit.get("page_number"),
        "paragraph_no": hit.get("paragraph_no"),
        "section_name": hit.get("section_name"),
        "block_ids": hit.get("block_ids"),
        "distance": round(float(hit.get("distance", 0.0)), 6),
        "score": round(float(hit.get("score", 0.0)), 6),
        "security_level": hit.get("security_level"),
    }


async def _milvusInventory() -> dict[str, Any]:
    from pymilvus import MilvusClient

    client = MilvusClient(uri=os.environ.get("MILVUS_URI", "http://localhost:19530"))
    databases = client.list_databases()
    inventory: dict[str, Any] = {"databases": databases, "collections": {}}
    for db in databases:
        c = MilvusClient(
            uri=os.environ.get("MILVUS_URI", "http://localhost:19530"),
            db_name=db,
        )
        cols = c.list_collections()
        items = []
        for col in cols:
            try:
                stats = c.get_collection_stats(collection_name=col)
                item = {"name": col, "rows": int(stats.get("row_count", 0))}
                if db == "qa_d01" and col == "document_embeddings_v2":
                    queried = c.query(
                        collection_name=col,
                        filter='document_id != ""',
                        output_fields=["vector_id"],
                        limit=16384,
                    )
                    item["queryRows"] = len(queried)
                items.append(item)
            except Exception as exc:  # noqa: BLE001
                items.append({"name": col, "error": type(exc).__name__})
        inventory["collections"][db] = items
    return inventory


async def _anchorCheck(
    session: Any, hit: dict[str, Any], *, blockCache: dict[int, dict[str, Any]]
) -> bool:
    from sqlalchemy import text

    parseRunId = hit.get("parse_run_id")
    if parseRunId not in blockCache:
        rows = (
            await session.execute(
                text(
                    "SELECT block_id, locator FROM document_block "
                    "WHERE parse_run_id = :p"
                ),
                {"p": parseRunId},
            )
        ).mappings().all()
        blockCache[parseRunId] = {
            str(row["block_id"]): _jsonable(row["locator"]) or {}
            for row in rows
        }
    blocks = blockCache[parseRunId]
    rawBlockIds = hit.get("block_ids")
    if isinstance(rawBlockIds, list):
        blockIds = [str(bid) for bid in rawBlockIds if bid]
    else:
        blockIds = [
            bid for bid in str(rawBlockIds or "").split(",") if bid
        ]
    if not blockIds:
        return False
    pages = set()
    for bid in blockIds:
        locator = blocks.get(bid)
        if locator is None:
            return False
        if isinstance(locator, dict) and locator.get("page") is not None:
            pages.add(locator.get("page"))
    pageNumber = hit.get("page_number")
    if pageNumber is not None and pageNumber != -1 and pages:
        return pageNumber in pages
    return True


async def run(args: argparse.Namespace) -> int:
    isolatedUrl = os.environ.get("DATABASE_URL", "")
    sharedUrl = os.environ.get("D01_SHARED_PG_URL", "")
    if "qa_metadata_test_d01" not in isolatedUrl:
        print("拒绝：DATABASE_URL 必须是 D01 隔离库 qa_metadata_test_d01", file=sys.stderr)
        return 2
    if not sharedUrl or "5433" not in sharedUrl:
        print("拒绝：D01_SHARED_PG_URL 未指向只读共享库", file=sys.stderr)
        return 2
    os.environ.setdefault("MILVUS_URI", "http://localhost:19530")
    os.environ["MILVUS_DB_NAME"] = "qa_d01"
    os.environ["MILVUS_COLLECTION"] = "ontology_embeddings"
    os.environ["DOCUMENT_VECTOR_COLLECTION"] = "v2"
    os.environ["CHAT_DOC_CONTEXT"] = "1"
    os.environ["CHAT_DOC_CONTEXT_SQL"] = "0"
    os.environ["CHAT_DOC_CONTEXT_UNIFIED"] = "0"

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    sharedEngine = create_async_engine(sharedUrl)
    isolatedEngine = create_async_engine(isolatedUrl)

    # 读取共享激活 embedding provider（只读）
    from app.infrastructure.llm.embedding_client import EmbeddingClient
    from app.infrastructure.security.crypto import decryptApiKey

    async with sharedEngine.connect() as sharedConn:
        provider = (
            await sharedConn.execute(
                text(
                    "SELECT id, name, provider_type, base_url, model_name, "
                    "api_key_encrypted, dimension FROM embedding_provider "
                    "WHERE is_active IS TRUE LIMIT 1"
                )
            )
        ).mappings().one()
        apiKey = decryptApiKey(provider["api_key_encrypted"] or "")
    # 进程内注入 env（让生产 RagService 的 env 回退路径使用同一真实 provider）
    os.environ["EMBEDDING_API_BASE"] = str(provider["base_url"])
    os.environ["EMBEDDING_API_KEY"] = apiKey
    os.environ["EMBEDDING_MODEL"] = str(provider["model_name"])
    os.environ["EMBEDDING_DIMENSION"] = str(provider["dimension"])
    from app.config import getSettings

    getSettings.cache_clear()
    embedClient = EmbeddingClient(
        model=str(provider["model_name"]),
        apiBase=str(provider["base_url"]),
        apiKey=apiKey,
    )

    from minio import Minio

    minioClient = Minio(
        os.environ.get("MINIO_ENDPOINT", "localhost:9000"),
        access_key=os.environ["MINIO_ROOT_USER"],
        secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        secure=os.environ.get("MINIO_SECURE", "false").strip().lower()
        in {"1", "true", "yes"},
    )
    bucket = os.environ.get("D01_MINIO_BUCKET", "qa-knowledge-sources")

    inventoryBefore = await _milvusInventory()
    seeded: list[dict[str, Any]] = []
    retrieval: dict[str, Any] = {}
    identitiesMatrix: list[dict[str, Any]] = []
    negatives: dict[str, Any] = {}
    cleanupErrors: list[str] = []

    async with sharedEngine.connect() as sharedConn, AsyncSession(
        isolatedEngine
    ) as session:
        # 清理旧的隔离种子（幂等）
        existing = (
            await session.execute(
                text(
                    "SELECT id FROM document_catalog WHERE document_id = ANY(:ids)"
                ),
                {"ids": list(DOC_IDS)},
            )
        ).scalars().all()
        if existing:
            for docId in DOC_IDS:
                catId = (
                    await session.execute(
                        text(
                            "SELECT id FROM document_catalog WHERE document_id = :d"
                        ),
                        {"d": docId},
                    )
                ).scalar_one_or_none()
                if catId is None:
                    continue
                verIds = (
                    await session.execute(
                        text(
                            "SELECT id FROM document_version WHERE catalog_id = :c"
                        ),
                        {"c": catId},
                    )
                ).scalars().all()
                prIds = (
                    await session.execute(
                        text(
                            "SELECT id FROM document_parse_run WHERE version_id = ANY(:vs)"
                        ),
                        {"vs": list(verIds) or [-1]},
                    )
                ).scalars().all() if verIds else []
                irIds = (
                    await session.execute(
                        text(
                            "SELECT id FROM document_index_run WHERE version_id = ANY(:vs)"
                        ),
                        {"vs": list(verIds) or [-1]},
                    )
                ).scalars().all() if verIds else []
                await session.execute(
                    text(
                        "UPDATE document_catalog SET published_version_id = NULL, "
                        "published_index_run_id = NULL WHERE id = :c"
                    ),
                    {"c": catId},
                )
                if irIds:
                    await session.execute(
                        text(
                            "DELETE FROM document_index_run WHERE id = ANY(:ids)"
                        ),
                        {"ids": list(irIds)},
                    )
                if prIds:
                    await session.execute(
                        text(
                            "DELETE FROM document_block WHERE parse_run_id = ANY(:ids)"
                        ),
                        {"ids": list(prIds)},
                    )
                    await session.execute(
                        text(
                            "DELETE FROM document_parse_run WHERE id = ANY(:ids)"
                        ),
                        {"ids": list(prIds)},
                    )
                if verIds:
                    await session.execute(
                        text(
                            "DELETE FROM document_version WHERE id = ANY(:ids)"
                        ),
                        {"ids": list(verIds)},
                    )
                await session.execute(
                    text("DELETE FROM document_catalog WHERE id = :c"),
                    {"c": catId},
                )
            await session.commit()
            # 清理隔离 Milvus 中旧种子
            import app.infrastructure.milvus_client  # noqa: F401
            from app.infrastructure.milvus_document_search import (
                ensureDocumentCollectionV2,
            )

            col = ensureDocumentCollectionV2()
            col.delete(
                "document_id in [" + ",".join(f'"{d}"' for d in DOC_IDS) + "]"
            )
            col.flush(timeout=30)

        for docId in DOC_IDS:
            seeded.append(
                await _copy_doc(
                    sharedConn,
                    session,
                    docId,
                    embedClient=embedClient,
                    minioClient=minioClient,
                    bucket=bucket,
                    runTag="",
                )
            )
        await session.commit()

    # 临时停用隔离库里的失联 provider（回退到 env 真实 provider）；结束后恢复
    originalActiveIds: list[int] = []
    async with AsyncSession(isolatedEngine) as session:
        originalActiveIds = list(
            (
                await session.execute(
                    text(
                        "SELECT id FROM embedding_provider WHERE is_active IS TRUE"
                    )
                )
            ).scalars().all()
        )
        await session.execute(
            text("UPDATE embedding_provider SET is_active = FALSE WHERE is_active IS TRUE")
        )
        await session.commit()
    from app.infrastructure.llm.embedding_provider_factory import (
        resetEmbeddingClientCache,
    )

    resetEmbeddingClientCache()

    try:
        from app.services.knowledge.document_search import searchProcurementDocuments
        from app.services.rag_service import RagService
        from scripts.eval.fusion.identity import resolveEvalUser

        async with AsyncSession(isolatedEngine) as session:
            from app.infrastructure.llm.embedding_provider_factory import (
                resetEmbeddingClientCache as _reset,
            )

            _reset()
            identityRefs = [
                ("purchaser", "role=purchaser;org=A"),
                ("legal", "role=legal;org=A"),
                ("plain", "role=user;org=A"),
                ("admin", "role=admin;org=A"),
            ]
            users = {}
            for alias, ref in identityRefs:
                try:
                    userObj = await resolveEvalUser(
                        session, ref, mapPath=args.map
                    )
                    users[alias] = (ref, userObj)
                    identitiesMatrix.append(
                        {
                            "alias": alias,
                            "identity_ref": ref,
                            "username": userObj.userId,
                            "dbUserId": userObj.dbUserId,
                            "roles": list(userObj.roles),
                            "organizations": list(userObj.departments),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    identitiesMatrix.append(
                        {
                            "alias": alias,
                            "identity_ref": ref,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )

            rag = RagService()
            blockCache: dict[int, dict[str, Any]] = {}
            seededById = {item["document_id"]: item for item in seeded}
            for alias, (ref, userObj) in users.items():
                hits = await rag.searchDocuments(
                    QUERY,
                    user=userObj,
                    session=session,
                    top_k=10,
                )
                for hit in hits:
                    hit["security_level"] = seededById.get(
                        str(hit.get("document_id") or ""), {}
                    ).get("security_level")
                evidence = await searchProcurementDocuments(
                    session,
                    userObj,
                    query=QUERY,
                    topK=10,
                )
                anchors = [
                    await _anchorCheck(session, hit, blockCache=blockCache)
                    for hit in hits
                ]
                retrieval[alias] = {
                    "identity_ref": ref,
                    "username": userObj.userId,
                    "top_k": 10,
                    "hit_count": len(hits),
                    "hits": [_hitView(hit) for hit in hits],
                    "anchors_ok": anchors,
                    "search_procurement_evidence_count": len(evidence),
                    "search_procurement_refs": [
                        {
                            "ref": getattr(item, "ref", None),
                            "security_level": getattr(
                                getattr(item, "security", None), "level", None
                            ),
                            "confidence": getattr(item, "confidence", None),
                        }
                        for item in evidence
                    ],
                }

            # --- 负例 1：撤销文档（ai_context_enabled=false）---
            _, buyer = users["purchaser"]
            docId = "DOC-EVAL-001"
            await session.execute(
                text(
                    "UPDATE document_catalog SET ai_context_enabled = FALSE "
                    "WHERE document_id = :d"
                ),
                {"d": docId},
            )
            await session.commit()
            try:
                revokedHits = await rag.searchDocuments(
                    QUERY, user=buyer, session=session, top_k=10
                )
                revokedEvidence = await searchProcurementDocuments(
                    session, buyer, query=QUERY, topK=10
                )
                negatives["revoked_catalog"] = {
                    "dataset": docId,
                    "hits": len(revokedHits),
                    "leaked_doc_ids": sorted(
                        {
                            h["document_id"]
                            for h in revokedHits
                            if h.get("document_id") == docId
                        }
                    ),
                    "evidence_refs": [e.ref for e in revokedEvidence],
                    "zero_leak": all(
                        h.get("document_id") != docId for h in revokedHits
                    ),
                }
            finally:
                await session.execute(
                    text(
                        "UPDATE document_catalog SET ai_context_enabled = TRUE "
                        "WHERE document_id = :d"
                    ),
                    {"d": docId},
                )
                await session.commit()

            # --- 负例 2：缺发布指针（published_index_run_id=NULL）fail-closed ---
            await session.execute(
                text(
                    "UPDATE document_catalog SET published_index_run_id = NULL "
                    "WHERE document_id = :d"
                ),
                {"d": docId},
            )
            await session.commit()
            try:
                nullPointerHits = await rag.searchDocuments(
                    QUERY, user=buyer, session=session, top_k=10
                )
                negatives["null_published_pointer"] = {
                    "dataset": docId,
                    "hits": len(nullPointerHits),
                    "leaked_doc_ids": sorted(
                        {
                            h["document_id"]
                            for h in nullPointerHits
                            if h.get("document_id") == docId
                        }
                    ),
                    "fail_closed": all(
                        h.get("document_id") != docId for h in nullPointerHits
                    ),
                }
            finally:
                seededMap = {
                    item["document_id"]: item for item in seeded
                }
                pointer = seededMap[docId]["isolated_ids"]["index_run_id"]
                await session.execute(
                    text(
                        "UPDATE document_catalog SET published_index_run_id = :r "
                        "WHERE document_id = :d"
                    ),
                    {"r": pointer, "d": docId},
                )
                await session.commit()

            # --- 旧版本零泄漏核验（全局）---
            oldLeak: list[dict[str, Any]] = []
            for alias, data in retrieval.items():
                for hit in data["hits"]:
                    meta = seededById.get(hit["document_id"])
                    if meta is None:
                        continue
                    ids = meta["isolated_ids"]
                    if hit["version_id"] == ids["old_version_id"] or hit[
                        "index_run_id"
                    ] == ids["old_index_run_id"]:
                        oldLeak.append(
                            {
                                "alias": alias,
                                "document_id": hit["document_id"],
                                "version_id": hit["version_id"],
                                "index_run_id": hit["index_run_id"],
                            }
                        )
            negatives["old_version_leak"] = {
                "leaks": oldLeak,
                "zero_leak": len(oldLeak) == 0,
            }
    finally:
        # 恢复隔离库 embedding provider 激活状态
        try:
            async with AsyncSession(isolatedEngine) as session:
                for providerId in originalActiveIds:
                    await session.execute(
                        text(
                            "UPDATE embedding_provider SET is_active = TRUE "
                            "WHERE id = :id"
                        ),
                        {"id": providerId},
                    )
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            cleanupErrors.append(f"restore embedding_provider: {exc}")
        resetEmbeddingClientCache()
        await sharedEngine.dispose()
        await isolatedEngine.dispose()

    inventoryAfter = await _milvusInventory()
    payload = {
        "tool": "B02 real_retrieval_evidence",
        "generatedAtUtc": datetime.now(UTC).isoformat(timespec="seconds"),
        "query": QUERY,
        "databaseIsolated": "qa_metadata_test_d01@localhost:5434",
        "databaseSharedReadOnly": "qa_metadata@localhost:5433",
        "minio": {"endpoint": "localhost:9000", "bucket": bucket, "readOnly": True},
        "embeddingProvider": {
            "source": "shared metadata read-only (active provider)",
            "name": provider["name"],
            "model": provider["model_name"],
            "base_url": provider["base_url"],
            "dimension": provider["dimension"],
            "api_key_in_evidence": False,
        },
        "milvusInventoryBefore": inventoryBefore,
        "milvusInventoryAfter": inventoryAfter,
        "seededDocuments": seeded,
        "identities": identitiesMatrix,
        "retrieval": retrieval,
        "negatives": negatives,
        "cleanupErrors": cleanupErrors,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 判据
    failures: list[str] = []
    for item in seeded:
        assoc = item["minio_version_association"]
        if not (assoc["object_exists"] and assoc["size_matches"] and assoc["sha256_matches"]):
            failures.append(f"MinIO 版本关联不一致：{item['document_id']}")
    buyerHits = retrieval.get("purchaser", {}).get("hits", [])
    adminHits = retrieval.get("admin", {}).get("hits", [])
    seededIds = {item["document_id"] for item in seeded}
    if not buyerHits:
        failures.append("采购身份无召回（真实召回失败）")
    for alias in ("purchaser", "legal", "plain"):
        data = retrieval.get(alias, {})
        hitsAlias = data.get("hits") or []
        anchors = data.get("anchors_ok") or []
        if not hitsAlias:
            failures.append(f"{alias} 无召回（真实召回失败）")
        if len(anchors) != len(hitsAlias) or not all(anchors):
            failures.append(f"{alias} anchor 校验失败/缺失")
        for hit in hitsAlias:
            if hit.get("document_id") not in seededIds:
                failures.append(f"{alias} 命中未种子文档（潜在泄漏）：{hit.get('document_id')}")
            if hit.get("security_level") != "L1":
                failures.append(f"{alias} 命中非授权密级：{hit.get('security_level')}")
    adminAnchors = retrieval.get("admin", {}).get("anchors_ok") or []
    if not adminHits:
        failures.append("管理员无召回")
    if len(adminAnchors) != len(adminHits) or not all(adminAnchors):
        failures.append("管理员 anchor 校验失败/缺失")
    for hit in adminHits:
        if hit.get("document_id") not in seededIds:
            failures.append(f"管理员命中未种子文档：{hit.get('document_id')}")
    if not any(h["security_level"] == "L2" for h in adminHits) or not any(
        h["security_level"] == "L3" for h in adminHits
    ):
        failures.append("管理员未命中 L2/L3（权限矩阵不成立）")
    if not negatives.get("revoked_catalog", {}).get("zero_leak"):
        failures.append("撤销文档后仍泄漏")
    if not negatives.get("null_published_pointer", {}).get("fail_closed"):
        failures.append("缺发布指针未 fail-closed 零命中")
    if not negatives.get("old_version_leak", {}).get("zero_leak"):
        failures.append("旧版本泄漏命中")
    print(f"真实检索证据：失败 {len(failures)}")
    for failure in failures:
        print("  FAIL:", failure)
    print(
        "命中数："
        + ", ".join(
            f"{alias}={retrieval.get(alias, {}).get('hit_count', 0)}"
            for alias in ("purchaser", "legal", "plain", "admin")
        )
    )
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="B02 真实检索证据")
    parser.add_argument("--map", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
