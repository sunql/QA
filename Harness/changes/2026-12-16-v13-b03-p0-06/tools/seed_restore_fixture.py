#!/usr/bin/env python3
"""B03 · P0-06 备份恢复演练的**夹具播种**（隔离测试库专用）。

为什么需要播种
--------------
「版本对得上」≠「数据对得上」（`scripts/verify_backup_restore.sh` 的前提）。
要验「恢复库与备份校验一致」「旧版迁移成功不能替代恢复」（P0-06.V13-02），
源库里必须有一批**覆盖关键面**的行：

  | 面 | 表 |
  |---|---|
  | 会话归属 | `session_ownership`（+ `user_sessions` / `users` / `organizations`） |
  | 证据 | `evidence` / `knowledge_claim` / `claim_evidence` / `wiki_page` |
  | 索引指针 | `document_catalog.published_index_run_id` → `document_index_run` → `document_version` |
  | 向量可检索性 | Milvus `document_embeddings` 里的 chunk（document_id 指针侧） |

⚠️ 播种**只写隔离测试库**（库名必须匹配 `qa_metadata_test*` ⇒ 脚本自己 fail-fast，
绝不允许指向 `qa_metadata` / 生产库）。⚠️ 只读业务源不受影响。

用法（隔离环境变量已导出时）：
    python3 seed_restore_fixture.py
    # 幂等：先按 B03 标记清掉上一轮播种的行，再重写。
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

#: 夹具的统一标记（用于幂等清理 + 人工识别）。
MARKER = "b03-restore-fixture"
DOCUMENT_ID = "B03-DOC-001"
SESSION_ID = "b03-restore-session-0001"
CLAIM_PAGE_ID = "b03-restore-page-0001"
USER_NAME = "qa_b03_restore_owner"
ORG_CODE = "ORG-B03"
EXECUTION_ID = uuid.UUID("b0300000-0000-4000-8000-000000000001")

#: 向量维度（与 `app/infrastructure/milvus_client.py::_DIM` 同源；改模型需同步）。
DIM = 1024


def _assertIsolatedDatabase(databaseUrl: str) -> str:
    """只允许隔离测试库（`qa_metadata_test*` 且回环主机）。"""
    match = re.search(r"@([^:/]+):(\d+)/([^?]+)", databaseUrl)
    if match is None:
        raise SystemExit(f"❌ 解析不出库名/主机：{databaseUrl!r}")
    host, _port, dbName = match.group(1), match.group(2), match.group(3)
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise SystemExit(f"❌ 只允许回环主机：{host!r}")
    if not dbName.startswith("qa_metadata_test"):
        raise SystemExit(f"❌ 只允许 qa_metadata_test* 隔离库，收到 {dbName!r}")
    return dbName


async def _seedPostgres(databaseUrl: str) -> dict[str, int]:
    engine = create_async_engine(databaseUrl)
    counts: dict[str, int] = {}
    try:
        async with engine.begin() as conn:
            # ---- 幂等清理（按夹具标记）----
            await conn.execute(
                text("delete from claim_evidence where claim_id in (select id from knowledge_claim where page_id = :p)"),
                {"p": CLAIM_PAGE_ID},
            )
            await conn.execute(
                text("delete from evidence where source_id like :d or session_id = :s"),
                {"d": f"%{MARKER}%", "s": SESSION_ID},
            )
            await conn.execute(
                text("delete from knowledge_claim where page_id = :p"), {"p": CLAIM_PAGE_ID}
            )
            await conn.execute(
                text(
                    "update document_catalog set published_version_id = null, published_index_run_id = null"
                    " where document_id = :d"
                ),
                {"d": DOCUMENT_ID},
            )
            await conn.execute(
                text(
                    "delete from document_index_run where version_id in ("
                    " select id from document_version where catalog_id in ("
                    " select id from document_catalog where document_id = :d))"
                ),
                {"d": DOCUMENT_ID},
            )
            await conn.execute(
                text(
                    "delete from document_version where catalog_id in ("
                    " select id from document_catalog where document_id = :d)"
                ),
                {"d": DOCUMENT_ID},
            )
            await conn.execute(
                text("delete from document_catalog where document_id = :d"), {"d": DOCUMENT_ID}
            )
            await conn.execute(
                text("delete from session_message where session_id = :s"), {"s": SESSION_ID}
            )
            await conn.execute(
                text("delete from session_ownership where session_id = :s"), {"s": SESSION_ID}
            )
            await conn.execute(
                text("delete from user_sessions where jti like :m"), {"m": f"%{MARKER}%"}
            )
            await conn.execute(
                text("delete from users where username = :u"), {"u": USER_NAME}
            )
            await conn.execute(
                text("delete from organizations where code = :c"), {"c": ORG_CODE}
            )
            await conn.execute(
                text("delete from wiki_page where page_id = :p"), {"p": CLAIM_PAGE_ID}
            )

            now = datetime.now(timezone.utc)

            # ---- 组织 / 用户 / 会话 ----
            orgId = (
                await conn.execute(
                    text(
                        "insert into organizations (code, name, description, created_time, updated_time)"
                        " values (:c, :n, :d, :t, :t) returning id"
                    ),
                    {"c": ORG_CODE, "n": "B03 恢复演练组织", "d": MARKER, "t": now},
                )
            ).scalar_one()
            userId = (
                await conn.execute(
                    text(
                        "insert into users (username, display_name, email, enabled, created_time, updated_time)"
                        " values (:u, :n, :e, true, :t, :t) returning id"
                    ),
                    {"u": USER_NAME, "n": "B03 恢复演练用户", "e": f"{USER_NAME}@example.invalid", "t": now},
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "insert into user_sessions (jti, user_id, issued_at, expires_at, created_time)"
                    " values (:j, :u, :t, :t2, :t)"
                ),
                {"j": f"{MARKER}-jti-0001", "u": userId, "t": now, "t2": now.replace(year=now.year + 5)},
            )
            # 会话归属（0205 起的归属登记表；source=claim）
            await conn.execute(
                text(
                    "insert into session_ownership (session_id, user_id, source, is_public, change_version, created_time, updated_time)"
                    " values (:s, :u, 'claim', false, 1, :t, :t)"
                ),
                {"s": SESSION_ID, "u": USER_NAME, "t": now},
            )
            await conn.execute(
                text(
                    "insert into session_message (session_id, role, content, question, created_time, updated_time,"
                    " channel, user_id, execution_id, policy_fingerprint, policy_version, policy_assets)"
                    " values (:s, 'assistant', :c, :q, :t, :t, 'chat', :u, :e, :f, 1, :a)"
                ),
                {
                    "s": SESSION_ID,
                    "c": f"{MARKER} 恢复演练答案",
                    "q": f"{MARKER} 恢复演练问题",
                    "t": now,
                    "u": USER_NAME,
                    "e": str(EXECUTION_ID),
                    "f": "b03fingerprint0001",
                    "a": '{"assets":[]}',
                },
            )

            # ---- 证据链：wiki_page → knowledge_claim → evidence → claim_evidence ----
            await conn.execute(
                text(
                    "insert into wiki_page (page_id, title, content, structure_stage, status, version, created_time, updated_time)"
                    " values (:p, :t, :c, 'MARKDOWN', 'PUBLISHED', 'v1.0', :ts, :ts)"
                ),
                {"p": CLAIM_PAGE_ID, "t": "B03 恢复演练页", "c": MARKER, "ts": now},
            )
            claimId = (
                await conn.execute(
                    text(
                        "insert into knowledge_claim (page_id, claim_text, claim_type, subject_id, predicate,"
                        " object_value, status, source_version, created_time)"
                        " values (:p, :c, 'FACT', :s, 'pred', :o, 'ACTIVE', 'v1.0', :t) returning id"
                    ),
                    {"p": CLAIM_PAGE_ID, "c": f"{MARKER} 结论", "s": "B03", "o": "值", "t": now},
                )
            ).scalar_one()
            evidenceId = (
                await conn.execute(
                    text(
                        "insert into evidence (claim_id, source_type, source_id, page_number, section_name,"
                        " paragraph_no, content, content_hash, confidence, session_id, execution_id, created_time)"
                        " values (:c, 'document', :d, 3, 'sec', 1, :txt, :h, 0.9, :s, :e, :t) returning id"
                    ),
                    {
                        "c": claimId,
                        "d": DOCUMENT_ID,
                        "txt": f"{MARKER} 证据正文",
                        "h": "b03evidencehash0001",
                        "s": SESSION_ID,
                        "e": str(EXECUTION_ID),
                        "t": now,
                    },
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "insert into claim_evidence (claim_id, evidence_id, role, created_time)"
                    " values (:c, :e, 'support', :t)"
                ),
                {"c": claimId, "e": evidenceId, "t": now},
            )

            # ---- 索引指针：catalog → version → index_run（published 指针）----
            catalogId = (
                await conn.execute(
                    text(
                        "insert into document_catalog (document_id, document_name, document_type, version, status,"
                        " owner, security_level, storage_url, content_hash, created_time, updated_time, ai_context_enabled)"
                        " values (:d, :n, 'CONTRACT', 'v1.0', 'ACTIVE', :o, 'L1', :u, :h, :t, :t, true) returning id"
                    ),
                    {
                        "d": DOCUMENT_ID,
                        "n": "B03 恢复演练文档",
                        "o": USER_NAME,
                        "u": f"s3://qa-b03/{MARKER}.pdf",
                        "h": "b03documenthash0001",
                        "t": now,
                    },
                )
            ).scalar_one()
            versionId = (
                await conn.execute(
                    text(
                        "insert into document_version (catalog_id, version_no, version_label, source_key, sha256,"
                        " mime_type, file_size, created_by, status, created_time, updated_time)"
                        " values (:c, 1, 'v1.0', :k, :h, 'application/pdf', 1024, :by, 'PUBLISHED', :t, :t) returning id"
                    ),
                    {
                        "c": catalogId,
                        "k": f"s3://qa-b03/{MARKER}.pdf",
                        "h": "b03documentsha0001",
                        "by": USER_NAME,
                        "t": now,
                    },
                )
            ).scalar_one()
            runId = (
                await conn.execute(
                    text(
                        "insert into document_index_run (version_id, run_no, model_id, chunk_profile, expected_count,"
                        " written_count, state, embedding_model, embedding_dimension, created_time, updated_time)"
                        " values (:v, 1, 'b03-model', 'b03-profile', 2, 2, 'VERIFIED', 'b03-embed', :d, :t, :t) returning id"
                    ),
                    {"v": versionId, "d": DIM, "t": now},
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "update document_catalog set published_version_id = :v, published_index_run_id = :r,"
                    " vectorized_at = :t where id = :c"
                ),
                {"v": versionId, "r": runId, "t": now, "c": catalogId},
            )

            counts = {
                "organizations": 1,
                "users": 1,
                "user_sessions": 1,
                "session_ownership": 1,
                "session_message": 1,
                "wiki_page": 1,
                "knowledge_claim": 1,
                "evidence": 1,
                "claim_evidence": 1,
                "document_catalog": 1,
                "document_version": 1,
                "document_index_run": 1,
            }
    finally:
        await engine.dispose()
    return counts


def _seedMilvus() -> int:
    """把 2 个 chunk 写进 Milvus `document_embeddings`（隔离库 qa_v13b03）。"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
    # ⚠️ 导入顺序：`milvus_client` 在文件尾 re-export `milvus_document_search` 的
    # 名字 ⇒ 先导 `milvus_client` 才不会撞两者的循环导入。
    import app.infrastructure.milvus_client  # noqa: PLC0415
    from app.infrastructure.milvus_document_search import (  # noqa: PLC0415
        ensureDocumentCollection,
        insertDocumentChunks,
    )

    collection = ensureDocumentCollection()
    collection.delete(f'document_id == "{DOCUMENT_ID}"')
    records = [
        {
            "document_id": DOCUMENT_ID,
            "chunk_id": f"{DOCUMENT_ID}-c0",
            "chunk_text": f"{MARKER} chunk 0",
            "chunk_sequence": 0,
            "effective_date": "2026-01-01",
            "security_level": "L1",
            "page_number": 1,
            "section_name": "sec",
            "paragraph_no": 1,
            "embedding": [0.01 * (i + 1) for i in range(DIM)],
        },
        {
            "document_id": DOCUMENT_ID,
            "chunk_id": f"{DOCUMENT_ID}-c1",
            "chunk_text": f"{MARKER} chunk 1",
            "chunk_sequence": 1,
            "effective_date": "2026-01-01",
            "security_level": "L1",
            "page_number": 2,
            "section_name": "sec",
            "paragraph_no": 2,
            "embedding": [0.02 * (i + 1) for i in range(DIM)],
        },
    ]
    insertDocumentChunks(records)
    return len(records)


async def main() -> int:
    databaseUrl = os.environ.get("DATABASE_URL") or os.environ.get("TEST_DATABASE_URL")
    if not databaseUrl:
        print("❌ 需要 DATABASE_URL / TEST_DATABASE_URL 环境变量", file=sys.stderr)
        return 2
    dbName = _assertIsolatedDatabase(databaseUrl)
    print(f"源库：{dbName}")
    counts = await _seedPostgres(databaseUrl)
    for table, count in counts.items():
        print(f"  播种 {table}: {count}")
    chunkCount = _seedMilvus()
    print(f"  播种 milvus document_embeddings: {chunkCount} chunks")
    print("✅ 夹具播种完成")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
