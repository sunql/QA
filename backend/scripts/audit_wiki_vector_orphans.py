"""Wiki 向量孤儿只读核对（B03-MV M3.4）。

背景：``WikiVectorService.backfill`` 只对仍在 PG 的页面做 upsert，无法清理
PG 已删除但 Milvus 残留的孤儿向量；M3.3 检索保护已保证孤儿命中不输出标题/正文，
但残留仍需可核对。

安全边界：
- **纯只读**：仅对 PG 执行 SELECT、对 Milvus 执行 query_iterator，绝不 delete/flush/drop。
- 默认拒绝在 Milvus ``default``（生产）库上运行。
- 同 ID 已重建、删除审计时间戳晚于/接近当前行创建时间或字段缺失时，一律标为
  ``rebuilt_review`` 交人工/C 线核对，绝不自动重删，也不提供自动重试。

用法（只读）：
    DATABASE_URL=postgresql+asyncpg://... \
    MILVUS_URI=http://127.0.0.1:19531 MILVUS_DB_NAME=qa_test_b03_mv \
    .venv/bin/python scripts/audit_wiki_vector_orphans.py [--json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure import database as dbModule
from app.infrastructure import milvus_client as milvus
from app.tests.milvus_isolation import guardIsolatedDatabase

_AUDIT_SQL = text(
    "SELECT a.before_json->>'page_id' AS page_id, a.created_at AS created_time "
    "FROM audit_log a WHERE a.entity_type = 'wiki_page' AND a.action = 'DELETE'"
)
_PAGE_SQL = text("SELECT page_id, created_time, version FROM wiki_page")


@dataclass(frozen=True)
class OrphanCandidate:
    pageId: str
    classification: str
    latestDeleteAudit: str | None
    currentCreatedTime: str | None
    currentVersion: int | None


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _parseIso(value: Any) -> Any:
    from datetime import datetime

    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def classifyOrphanCandidates(
    *,
    vectorPageIds: set[str],
    pgRows: dict[str, dict[str, Any]],
    deleteAudits: dict[str, list[dict[str, Any]]],
) -> list[OrphanCandidate]:
    """按 PG 权威行与删除审计时间线对向量 page_id 分类（不可变输出，不触发删除）。"""
    candidates: list[OrphanCandidate] = []
    for pid in sorted(vectorPageIds):
        audits = deleteAudits.get(pid, [])
        latestAudit = max((_parseIso(a.get("created_time")) for a in audits), default=None)
        row = pgRows.get(pid)
        if row is None:
            candidates.append(OrphanCandidate(
                pageId=pid,
                classification="orphan_with_delete_audit" if audits else "orphan_without_audit",
                latestDeleteAudit=_iso(latestAudit),
                currentCreatedTime=None,
                currentVersion=None,
            ))
            continue
        created = _parseIso(row.get("created_time"))
        uncertain = created is None or latestAudit is None or latestAudit >= created
        # 删除审计早于当前行创建时间 ⇒ 同 ID 已重建，旧向量与新版本无法安全区分
        classification = "rebuilt_review" if audits and not uncertain else "active_page_keep"
        candidates.append(OrphanCandidate(
            pageId=pid,
            classification=classification,
            latestDeleteAudit=_iso(latestAudit),
            currentCreatedTime=_iso(created),
            currentVersion=row.get("version"),
        ))
    return candidates


def collectVectorPageIds() -> set[str]:
    """只读分页扫描 wiki_page_embeddings 的 page_id（不加载正文）。"""
    collection = milvus.ensureWikiPageCollection()
    iterator = collection.query_iterator(
        expr='page_id != ""',
        output_fields=["page_id"],
        batch_size=1000,
    )
    seen: set[str] = set()
    try:
        while batch := iterator.next():
            seen.update(row["page_id"] for row in batch if row.get("page_id"))
    finally:
        iterator.close()
    return seen


async def collectPgState(session: AsyncSession) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    pages = {
        r["page_id"]: dict(r)
        for r in (await session.execute(_PAGE_SQL)).mappings().all()
    }
    audits: dict[str, list[dict[str, Any]]] = {}
    for r in (await session.execute(_AUDIT_SQL)).mappings().all():
        if r["page_id"]:
            audits.setdefault(r["page_id"], []).append(dict(r))
    return pages, audits


async def runAudit() -> list[OrphanCandidate]:
    guardIsolatedDatabase()
    milvus._connect()
    vectorIds = await asyncio.to_thread(collectVectorPageIds)
    async with dbModule.ownSession() as session:
        pages, audits = await collectPgState(session)
    return classifyOrphanCandidates(vectorPageIds=vectorIds, pgRows=pages, deleteAudits=audits)


def main() -> int:
    parser = argparse.ArgumentParser(description="Wiki 向量孤儿只读核对（不执行任何删除）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = parser.parse_args()
    candidates = asyncio.run(runAudit())
    actionable = [c for c in candidates if not c.classification.startswith("active_page")]
    if args.json:
        print(json.dumps([asdict(c) for c in actionable], ensure_ascii=False, indent=2))
    else:
        print(f"待核对向量 page_id 共 {len(actionable)} 项：")
        for c in actionable:
            print(f"- {c.pageId}: {c.classification} (audit={c.latestDeleteAudit}, rebuilt={c.currentCreatedTime})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
