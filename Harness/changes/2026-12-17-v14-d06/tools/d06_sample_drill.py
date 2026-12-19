"""D06（V1.4）隔离副本：四类归属样本种子 + 只读汇总 + 样本哈希登记。

子命令：
    seed       在**专用测试库** qa_metadata_test_v14d06 写入 8 个合成样本
               （仅限库名完全匹配；会 TRUNCATE，不可指向其它库）。
    inventory  只读：分类四类（正常 / 混合 / 无主 / 旧依赖未知）、输出 CSV/JSON。
    snapshot   只读：输出 session_ownership / 回填批次台账快照（用于对账）。

所有输出均为脱敏 id（sha256 前 12 位）或样本哈希（完整 sha256），不含正文 / 凭据。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.domain.models import (
    SessionMessage,
    SessionOwnership,
    SessionOwnershipBackfillBatch,
    SessionOwnershipBackfillItem,
    SessionTokenUsage,
)
from app.models.rbac import Organization, User, UserOrganization
from app.tests._pg_support import assertTestDatabase, resolveTestDatabaseUrl

EXACT_TEST_DB = "qa_metadata_test_v14d06"

SAMPLE_NORMAL_1 = "v14d06-normal-1"
SAMPLE_NORMAL_2 = "v14d06-normal-2"
SAMPLE_MIXED_CONFLICT = "v14d06-mixed-conflict"
SAMPLE_MIXED_ORG = "v14d06-mixed-org"
SAMPLE_UNOWNED_1 = "v14d06-unowned-1"
SAMPLE_UNOWNED_USAGE = "v14d06-unowned-usage"
SAMPLE_LEGACY_UNKNOWN_1 = "v14d06-legacy-unknown-1"
SAMPLE_LEGACY_UNKNOWN_2 = "v14d06-legacy-unknown-2"

ALL_SAMPLES = (
    SAMPLE_NORMAL_1,
    SAMPLE_NORMAL_2,
    SAMPLE_MIXED_CONFLICT,
    SAMPLE_MIXED_ORG,
    SAMPLE_UNOWNED_1,
    SAMPLE_UNOWNED_USAGE,
    SAMPLE_LEGACY_UNKNOWN_1,
    SAMPLE_LEGACY_UNKNOWN_2,
)

CLASS_NORMAL = "正常"
CLASS_MIXED = "混合"
CLASS_UNOWNED = "无主"
CLASS_LEGACY_UNKNOWN = "旧依赖未知"

_CSV_FIELDS = [
    "sample_hash",
    "session_id_masked",
    "classification_4",
    "ownership_classification_5",
    "has_legacy_unknown_dependency",
    "assigned_user_id",
    "organization_id",
    "previous_user_id",
    "change_version_before",
    "audit_reference",
]


def _assertExactTestDb(url: str) -> None:
    assertTestDatabase(url)
    from sqlalchemy.engine import make_url

    name = make_url(url).database or ""
    if name != EXACT_TEST_DB:
        raise RuntimeError(
            f"本工具只允许操作 {EXACT_TEST_DB!r}，拒绝目标库 {name!r}"
        )


def _hash(sessionId: str) -> str:
    return hashlib.sha256(sessionId.encode("utf-8")).hexdigest()


def _mask(sessionId: str) -> str:
    return _hash(sessionId)[:12]


async def _sessionMaker() -> tuple[object, async_sessionmaker[AsyncSession]]:
    url = resolveTestDatabaseUrl()
    _assertExactTestDb(url)
    engine = create_async_engine(url, echo=False)
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    return engine, factory


async def _truncateAll(engine) -> None:
    async with engine.begin() as conn:
        rows = await conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        )
        tables = [row[0] for row in rows]
        if tables:
            await conn.execute(
                text(f'TRUNCATE TABLE {", ".join(tables)} RESTART IDENTITY CASCADE')
            )


def _msg(
    sessionId: str,
    *,
    role: str,
    content: str,
    owner: str | None,
    sql: str | None = None,
    chartOption: dict | None = None,
    now: datetime,
) -> SessionMessage:
    return SessionMessage(
        session_id=sessionId,
        role=role,
        content=content,
        channel="chat",
        user_id=owner,
        sql_generated=sql,
        chart_type="BAR" if chartOption else None,
        chart_option=chartOption,
        policy_fingerprint=None,
        created_time=now,
        updated_time=now,
    )


async def _seed(factory, manifestPath: str | None) -> None:
    now = datetime.now(UTC)
    async with factory() as session:
        org = Organization(code="v14d06-org", name="V14 D06 Org")
        session.add(org)
        await session.flush()
        users: dict[str, User] = {}
        for name in ("d06-norm", "d06-alice", "d06-bob", "d06-carol", "d06-outside"):
            user = User(username=name, display_name=name)
            session.add(user)
            await session.flush()
            users[name] = user
        # alice + carol 同组织（mixed-org ⇒ organization）；bob 不入组织。
        session.add(UserOrganization(user_id=users["d06-alice"].id, organization_id=org.id))
        session.add(UserOrganization(user_id=users["d06-carol"].id, organization_id=org.id))

        session.add_all(
            [
                # 正常（唯一归属，无数据依赖）
                _msg(SAMPLE_NORMAL_1, role="user", content="正常问题 1", owner="d06-norm", now=now),
                _msg(SAMPLE_NORMAL_1, role="assistant", content="正常回答 1", owner="d06-norm", now=now),
                _msg(SAMPLE_NORMAL_2, role="user", content="正常问题 2", owner="d06-norm", now=now),
                _msg(SAMPLE_NORMAL_2, role="assistant", content="正常回答 2", owner="d06-norm", now=now),
                # 混合（多归属者：跨组织 conflict / 同组织 organization）
                _msg(SAMPLE_MIXED_CONFLICT, role="user", content="混合问题 A", owner="d06-alice", now=now),
                _msg(SAMPLE_MIXED_CONFLICT, role="assistant", content="混合回答 B", owner="d06-bob", now=now),
                _msg(SAMPLE_MIXED_ORG, role="user", content="混合问题 C", owner="d06-alice", now=now),
                _msg(SAMPLE_MIXED_ORG, role="assistant", content="混合回答 D", owner="d06-carol", now=now),
                # 无主（记录存在但归属为空）
                _msg(SAMPLE_UNOWNED_1, role="user", content="无主问题", owner=None, now=now),
                _msg(SAMPLE_UNOWNED_1, role="assistant", content="无主回答", owner=None, now=now),
                # 旧依赖未知（唯一归属；assistant 带数据依赖但无执行时指纹）
                _msg(SAMPLE_LEGACY_UNKNOWN_1, role="user", content="旧 SQL 问题", owner="d06-norm", now=now),
                _msg(
                    SAMPLE_LEGACY_UNKNOWN_1,
                    role="assistant",
                    content="旧 SQL 回答",
                    owner="d06-norm",
                    sql="SELECT ID FROM ZJTH.PRECEPT",
                    now=now,
                ),
                _msg(SAMPLE_LEGACY_UNKNOWN_2, role="user", content="旧图表问题", owner="d06-norm", now=now),
                _msg(
                    SAMPLE_LEGACY_UNKNOWN_2,
                    role="assistant",
                    content="旧图表回答",
                    owner="d06-norm",
                    chartOption={"type": "BAR", "rows": []},
                    now=now,
                ),
                # 仅用量台账、无归属 ⇒ 无主
                SessionTokenUsage(
                    session_id=SAMPLE_UNOWNED_USAGE,
                    model_name="test-model",
                    prompt_tokens=6,
                    completion_tokens=4,
                    total_tokens=10,
                    cost=0.01,
                    request_time=now,
                ),
            ]
        )
        await session.commit()

    manifest = {
        "generatedAt": now.isoformat(),
        "db": EXACT_TEST_DB,
        "samples": [
            {
                "sample_hash": _hash(sessionId),
                "session_id_masked": _mask(sessionId),
                "seed_hint": hint,
            }
            for sessionId, hint in (
                (SAMPLE_NORMAL_1, "normal/unique-owner/plain"),
                (SAMPLE_NORMAL_2, "normal/unique-owner/plain"),
                (SAMPLE_MIXED_CONFLICT, "mixed/conflict-cross-org"),
                (SAMPLE_MIXED_ORG, "mixed/organization-same-org"),
                (SAMPLE_UNOWNED_1, "unowned/messages-null-owner"),
                (SAMPLE_UNOWNED_USAGE, "unowned/usage-only"),
                (SAMPLE_LEGACY_UNKNOWN_1, "legacy-unknown/sql-no-fingerprint"),
                (SAMPLE_LEGACY_UNKNOWN_2, "legacy-unknown/chart-no-fingerprint"),
            )
        ],
    }
    if manifestPath:
        Path(manifestPath).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


async def _legacyUnknownSessionIds(session: AsyncSession) -> set[str]:
    """陈旧数据依赖未知的会话：assistant 带数据依赖但无执行时指纹。

    ⚠️ 不在 SQL 里对 JSON 列做 ``IS NOT NULL``：模型声明为
    ``JSON().with_variant(JSONB, "postgresql")``（``none_as_null`` 默认 False）
    ⇒ 写入 Python ``None`` 落成 JSON ``'null'``（SQL 上非 NULL）⇒ ORM 读回才是
    None。故在 Python 侧判空。
    """
    rows = (
        await session.execute(
            select(
                SessionMessage.session_id,
                SessionMessage.sql_generated,
                SessionMessage.chart_option,
                SessionMessage.table_option,
                SessionMessage.steps_snapshot,
            ).where(
                SessionMessage.role == "assistant",
                SessionMessage.policy_fingerprint.is_(None),
            )
        )
    ).all()
    result: set[str] = set()
    for row in rows:
        hasSql = bool(row.sql_generated and row.sql_generated.strip())
        hasPayload = (
            row.chart_option is not None
            or row.table_option is not None
            or row.steps_snapshot is not None
        )
        if hasSql or hasPayload:
            result.add(row.session_id)
    return result


def _classify4(classification5: str, legacyUnknown: bool) -> str:
    if classification5 in ("conflict", "organization"):
        return CLASS_MIXED
    if classification5 == "unknown":
        return CLASS_UNOWNED
    if legacyUnknown:
        return CLASS_LEGACY_UNKNOWN
    return CLASS_NORMAL


async def _inventory(factory, csvPath: str, summaryPath: str | None) -> None:
    from app.services import session_ownership_backfill_service as svc

    async with factory() as session:
        report = await svc.dryRun(session)
        legacyUnknownIds = await _legacyUnknownSessionIds(session)

    rows: list[dict[str, str]] = []
    counts = {name: 0 for name in (CLASS_NORMAL, CLASS_MIXED, CLASS_UNOWNED, CLASS_LEGACY_UNKNOWN)}
    for item in report.items:
        legacyUnknown = item.sessionId in legacyUnknownIds
        cls4 = _classify4(item.classification, legacyUnknown)
        counts[cls4] += 1
        rows.append(
            {
                "sample_hash": _hash(item.sessionId),
                "session_id_masked": _mask(item.sessionId),
                "classification_4": cls4,
                "ownership_classification_5": item.classification,
                "has_legacy_unknown_dependency": "true" if legacyUnknown else "false",
                "assigned_user_id": item.assignedUserId or "",
                "organization_id": str(item.organizationId or ""),
                "previous_user_id": item.previousUserId or "",
                "change_version_before": (
                    "" if item.changeVersionBefore is None else str(item.changeVersionBefore)
                ),
                "audit_reference": item.auditReference or "",
            }
        )
    rows.sort(key=lambda r: (r["classification_4"], r["session_id_masked"]))

    for label, value in (
        ("counts_total", report.total),
        *((f"counts_{name}", counts[name]) for name in counts),
    ):
        row = {field: "" for field in _CSV_FIELDS}
        row["sample_hash"] = label
        row["classification_4"] = value  # type: ignore[assignment]
        rows.append(row)

    Path(csvPath).parent.mkdir(parents=True, exist_ok=True)
    with Path(csvPath).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "db": EXACT_TEST_DB,
        "counts_4": counts,
        "counts_5": dict(report.counts),
        "total": report.total,
        "legacyUnknownSessions": sorted(_mask(sid) for sid in legacyUnknownIds),
    }
    if summaryPath:
        Path(summaryPath).write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


async def _snapshot(factory, outputPath: str | None) -> None:
    async with factory() as session:
        ownership = (
            await session.execute(
                select(
                    SessionOwnership.session_id,
                    SessionOwnership.user_id,
                    SessionOwnership.source,
                    SessionOwnership.change_version,
                ).order_by(SessionOwnership.session_id)
            )
        ).all()
        batches = (
            await session.execute(
                select(
                    SessionOwnershipBackfillBatch.batch_id,
                    SessionOwnershipBackfillBatch.mode,
                    SessionOwnershipBackfillBatch.operator,
                    SessionOwnershipBackfillBatch.counts,
                ).order_by(SessionOwnershipBackfillBatch.id)
            )
        ).all()
        items = (
            await session.execute(
                select(
                    SessionOwnershipBackfillItem.batch_id,
                    SessionOwnershipBackfillItem.session_id,
                    SessionOwnershipBackfillItem.classification,
                    SessionOwnershipBackfillItem.status,
                    SessionOwnershipBackfillItem.assigned_user_id,
                    SessionOwnershipBackfillItem.change_version_before,
                    SessionOwnershipBackfillItem.change_version_after,
                ).order_by(SessionOwnershipBackfillItem.id)
            )
        ).all()

    lines = ["# session_ownership"]
    for row in ownership:
        lines.append(
            f"{_mask(row.session_id)}|{row.user_id}|{row.source}|v{row.change_version}"
        )
    lines.append("# backfill_batches")
    for row in batches:
        lines.append(
            f"{row.batch_id}|{row.mode}|{row.operator or ''}|{json.dumps(row.counts, ensure_ascii=False)}"
        )
    lines.append("# backfill_items")
    for row in items:
        lines.append(
            "|".join(
                [
                    row.batch_id,
                    _mask(row.session_id),
                    row.classification,
                    row.status,
                    row.assigned_user_id or "",
                    "" if row.change_version_before is None else str(row.change_version_before),
                    "" if row.change_version_after is None else str(row.change_version_after),
                ]
            )
        )
    textOut = "\n".join(lines) + "\n"
    if outputPath:
        Path(outputPath).write_text(textOut, encoding="utf-8")
    print(textOut)


def _buildParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="D06 V1.4 隔离副本样本与只读盘点")
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed")
    seed.add_argument("--manifest", default=None)
    inv = sub.add_parser("inventory")
    inv.add_argument("--csv", required=True)
    inv.add_argument("--summary", default=None)
    snap = sub.add_parser("snapshot")
    snap.add_argument("--output", default=None)
    return parser


async def _run(args: argparse.Namespace) -> int:
    engine, factory = await _sessionMaker()
    try:
        if args.command == "seed":
            await _truncateAll(engine)
            await _seed(factory, args.manifest)
        elif args.command == "inventory":
            await _inventory(factory, args.csv, args.summary)
        else:
            await _snapshot(factory, args.output)
    finally:
        await engine.dispose()
    return 0


def main() -> int:
    args = _buildParser().parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
