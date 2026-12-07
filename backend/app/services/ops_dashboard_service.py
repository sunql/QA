"""运行看板聚合（批 5c）：只读快照 + 纯函数 + 30s 缓存。

口径 SSOT：`docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`
（「指标口径」「响应 DTO」「守卫、缓存、限流」）。本模块只做聚合，不供写操作。

设计红线：
- 比例分母为 0 ⇒ `None`（不返回 0.0 冒充）；
- 一个请求内所有聚合同一 `REPEATABLE READ READ ONLY` 事务；
- 数据缺口以 `dataNotes` 显式返回，不以 0/NULL 静默。
"""

from __future__ import annotations

import asyncio
import copy
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.ops_dashboard_sql import (
    BLOCK_REVIEW_SQL,
    CLAUSE_REVIEW_SQL,
    EVIDENCE_CLAUSES_SQL,
    EVIDENCE_DOCUMENTS_SQL,
    FAILURE_BY_CODE_SQL,
    FAILURE_BY_STAGE_SQL,
    GRAPHIC_EVIDENCE_REVIEW_SQL,
    GRAPHIC_RELATION_REVIEW_SQL,
    INDEX_RUN_ERRORS_SQL,
    INDEX_TIMING_SQL,
    JOB_TIMING_SQL,
    NO_PUBLISHED_PARSE_RUN_SQL,
    PARSE_RUN_ERRORS_SQL,
    PARSE_TIMING_SQL,
    QUEUE_SQL,
    RECALL_BASE_SQL,
    WORKBOOK_ISSUE_REVIEW_SQL,
)

#: 看板缓存 TTL（秒）；端点轮询频率远高于此，只缓存成功响应。
OPS_DASHBOARD_CACHE_TTL_SECONDS = 30.0
#: 百分位最小样本数：样本不足只给 avg/max，避免 1-2 个样本制造「稳定」假象。
MIN_PERCENTILE_SAMPLES = 5
#: 召回快照陈旧阈值（设计稿 `RECALL_STALE_HOURS=168`，7 天）。
RECALL_STALE_HOURS = 168.0
#: 队列严重度阈值：600s = Worker 租约；1800s = 3 倍租约（持续积压）。
QUEUE_WARN_SECONDS = 600
QUEUE_ERROR_SECONDS = 1800
#: 失败率严重度阈值（试点期人工基线）。
FAILURE_WARN_RATE = 0.05
FAILURE_ERROR_RATE = 0.15
DATA_NOTE_CODES = frozenset(
    {
        "LEGACY_QUEUE_WAIT_MISSING",
        "NO_PUBLISHED_PARSE_RUN",
        "CONTRACT_DOCS_WITHOUT_CANDIDATES",
        "NO_RECALL_RUN",
        "RECALL_SNAPSHOT_STALE",
    }
)
#: dataNotes 输出顺序（词表是闭集；顺序固定便于前端快照测试）。
_DATA_NOTE_ORDER = (
    "LEGACY_QUEUE_WAIT_MISSING",
    "NO_PUBLISHED_PARSE_RUN",
    "CONTRACT_DOCS_WITHOUT_CANDIDATES",
    "NO_RECALL_RUN",
    "RECALL_SNAPSHOT_STALE",
)

#: 状态齐全输出（缺省 0），前端不猜键是否存在。
JOB_STATES = ("QUEUED", "LEASED", "RUNNING")
BLOCK_REVIEW_STATUSES = ("AUTO", "CONFIRMED", "CORRECTED")
CLAUSE_STATUSES = ("CANDIDATE", "NEEDS_EVIDENCE", "ACCEPTED", "REJECTED", "MERGED")

_cache: dict[tuple[int, str], tuple[float, dict[str, Any]]] = {}
_cacheLock: asyncio.Lock | None = None
_cacheLockLoop: asyncio.AbstractEventLoop | None = None


def _getCacheLock() -> asyncio.Lock:
    """返回当前事件循环的锁（模块级锁不能跨 loop 复用：asyncio 原语会绑定 loop）。"""
    global _cacheLock, _cacheLockLoop
    loop = asyncio.get_running_loop()
    if _cacheLock is None or _cacheLockLoop is not loop:
        _cacheLock = asyncio.Lock()
        _cacheLockLoop = loop
    return _cacheLock


# ---------------------------------------------------------------------------
# 纯函数（无 DB import）
# ---------------------------------------------------------------------------
def ratio(numerator: int, denominator: int) -> float | None:
    """比例；分母为 0 ⇒ None（不返回 0.0，避免假绿）。"""
    if denominator <= 0:
        return None
    return numerator / denominator


def percentiles(samples: list[int]) -> dict[str, Any]:
    """统计分布；样本 < MIN_PERCENTILE_SAMPLES ⇒ p50/p95 为 None。"""
    ordered = sorted(int(value) for value in samples)
    count = len(ordered)
    if count == 0:
        return {
            "sampleCount": 0,
            "avgMs": None,
            "p50Ms": None,
            "p95Ms": None,
            "maxMs": None,
        }
    avg = sum(ordered) / count

    def _pct(p: float) -> int:
        index = max(0, min(count - 1, int(round(p * (count - 1)))))
        return ordered[index]

    enough = count >= MIN_PERCENTILE_SAMPLES
    return {
        "sampleCount": count,
        "avgMs": round(avg, 1),
        "p50Ms": _pct(0.5) if enough else None,
        "p95Ms": _pct(0.95) if enough else None,
        "maxMs": ordered[-1],
    }


def _severityForQueue(queueOldestSeconds: int | None) -> str:
    if queueOldestSeconds is None:
        return "ok"
    if queueOldestSeconds > QUEUE_ERROR_SECONDS:
        return "error"
    if queueOldestSeconds > QUEUE_WARN_SECONDS:
        return "warn"
    return "ok"


def _severityForFailure(failureRate: float | None) -> str:
    if failureRate is None:
        return "ok"
    if failureRate > FAILURE_ERROR_RATE:
        return "error"
    if failureRate > FAILURE_WARN_RATE:
        return "warn"
    return "ok"


def _severityForRecall(recallStale: bool | None, recallPassed: bool | None) -> str:
    """按设计稿：无 run ⇒ unknown；passed=false ⇒ error；stale ⇒ warn。"""
    if recallStale is None:
        return "unknown"
    if recallPassed is False:
        return "error"
    if recallStale:
        return "warn"
    return "ok"


def severityFor(
    *,
    queueOldestSeconds: int | None,
    failureRate: float | None,
    recallStale: bool | None,
    recallPassed: bool | None = None,
) -> dict[str, str]:
    """服务端 severity SSOT：`ok|warn|error|unknown`（前端不复制阈值）。"""
    return {
        "queue": _severityForQueue(queueOldestSeconds),
        "failure": _severityForFailure(failureRate),
        "recall": _severityForRecall(recallStale, recallPassed),
    }


def clearOpsDashboardCache() -> None:
    """清空缓存（测试与配置变更后使用）。"""
    _cache.clear()


# ---------------------------------------------------------------------------
# 查询层
# ---------------------------------------------------------------------------
async def _fetchRows(session: AsyncSession, sql: str, params: dict[str, Any]) -> list[Any]:
    result = await session.execute(text(sql), params)
    return list(result.mappings().all())


async def _fetchMsSamples(session: AsyncSession, sql: str, params: dict[str, Any]) -> list[int]:
    rows = await _fetchRows(session, sql, params)
    return [int(row["ms"]) for row in rows if row["ms"] is not None]


def _secondsSince(now: datetime, earliest: datetime | None) -> int | None:
    if earliest is None:
        return None
    return max(0, int((now - earliest).total_seconds()))


def _stageOrder(stage: str) -> int:
    return 0 if stage == "PARSE" else 1


def _collectQueue(rows: list[Any], now: datetime) -> dict[str, Any]:
    byState = {state: 0 for state in JOB_STATES}
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        state = row["state"]
        byState[state] = byState.get(state, 0) + int(row["count"])
        key = (row["stage"], row["kind"])
        group = groups.setdefault(
            key,
            {
                "queued": 0,
                "leased": 0,
                "running": 0,
                "oldestQueued": None,
            },
        )
        group[state.lower()] += int(row["count"])
        oldest = row["oldest_queued"]
        if oldest is not None and (group["oldestQueued"] is None or oldest < group["oldestQueued"]):
            group["oldestQueued"] = oldest
    active = sum(byState.values())
    oldestOverall = min(
        (g["oldestQueued"] for g in groups.values() if g["oldestQueued"] is not None),
        default=None,
    )
    byStage = [
        {
            "stage": stage,
            "kind": kind,
            "queued": group["queued"],
            "leased": group["leased"],
            "running": group["running"],
            "active": group["queued"] + group["leased"] + group["running"],
            "oldestQueuedSeconds": _secondsSince(now, group["oldestQueued"]),
        }
        for (stage, kind), group in sorted(
            groups.items(),
            key=lambda item: (_stageOrder(item[0][0]), item[0][1]),
        )
        if group["queued"] + group["leased"] + group["running"] > 0
    ]
    return {
        "active": active,
        "byState": byState,
        "oldestQueuedSeconds": _secondsSince(now, oldestOverall),
        "byStage": byStage,
        "waitByStageKind": [],
    }


def _collectTiming(
    jobRows: list[Any], parseMs: list[int], indexMs: list[int]
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    queueWait: list[int] = []
    jobTotal: list[int] = []
    endToEnd: list[int] = []
    waitGroups: dict[tuple[str, str], list[int]] = {}
    legacyMissing = 0
    for row in jobRows:
        waitMs = row["queue_wait_ms"]
        if waitMs is not None:
            queueWait.append(int(waitMs))
            waitGroups.setdefault((row["stage"], row["kind"]), []).append(int(waitMs))
        elif row["missing_first_start"]:
            legacyMissing += 1
        if row["job_total_ms"] is not None:
            jobTotal.append(int(row["job_total_ms"]))
        if row["end_to_end_ms"] is not None:
            endToEnd.append(int(row["end_to_end_ms"]))
    waitByStageKind = [
        {"stage": stage, "kind": kind, **percentiles(samples)}
        for (stage, kind), samples in sorted(
            waitGroups.items(),
            key=lambda item: (_stageOrder(item[0][0]), item[0][1]),
        )
    ]
    timing = {
        "queueWait": percentiles(queueWait),
        "parse": percentiles(parseMs),
        "index": percentiles(indexMs),
        "jobTotal": percentiles(jobTotal),
        "endToEnd": percentiles(endToEnd),
    }
    return timing, waitByStageKind, legacyMissing


def _runLevelItems(rows: list[Any]) -> list[dict[str, Any]]:
    """run 级失败只做诊断计数（errorCode + count），不并入任务级分母。"""
    items = [{"errorCode": row["error_code"], "count": int(row["count"])} for row in rows]
    items.sort(key=lambda item: (-item["count"], item["errorCode"]))
    return items


def _collectFailures(
    stageRows: list[Any],
    codeRows: list[Any],
    parseErrRows: list[Any],
    indexErrRows: list[Any],
) -> tuple[dict[str, Any], float | None]:
    byStage: list[dict[str, Any]] = []
    totalSucceeded = 0
    totalFailed = 0
    for row in stageRows:
        succeeded = int(row["succeeded"])
        failed = int(row["failed"])
        totalSucceeded += succeeded
        totalFailed += failed
        byStage.append(
            {
                "stage": row["stage"],
                "kind": row["kind"],
                "succeeded": succeeded,
                "failed": failed,
                "total": succeeded + failed,
                "failureRate": ratio(failed, succeeded + failed),
            }
        )
    byStage.sort(
        key=lambda item: (_stageOrder(item["stage"]), item["kind"]),
    )
    byErrorCode = [
        {
            "stage": row["stage"],
            "errorCode": row["error_code"],
            "count": int(row["count"]),
        }
        for row in codeRows
    ]
    byErrorCode.sort(
        key=lambda item: (
            _stageOrder(item["stage"]),
            -item["count"],
            item["errorCode"],
        )
    )
    return {
        "byStage": byStage,
        "byErrorCode": byErrorCode,
        "runLevel": {
            "parse": _runLevelItems(parseErrRows),
            "index": _runLevelItems(indexErrRows),
        },
    }, ratio(totalFailed, totalSucceeded + totalFailed)


def _statusCounts(rows: list[Any], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[key]] = counts.get(row[key], 0) + int(row["count"])
    return counts


def _reviewRatio(reviewed: int, total: int) -> dict[str, Any]:
    return {"reviewed": reviewed, "total": total, "rate": ratio(reviewed, total)}


def _collectBlockReview(rows: list[Any]) -> dict[str, Any]:
    counts = _statusCounts(rows, "review_status")
    total = sum(counts.values())
    reviewed = sum(counts.get(s, 0) for s in ("CONFIRMED", "CORRECTED"))
    return {
        **_reviewRatio(reviewed, total),
        "byStatus": {status: counts.get(status, 0) for status in BLOCK_REVIEW_STATUSES},
    }


def _collectClauseReview(rows: list[Any]) -> dict[str, Any]:
    counts = _statusCounts(rows, "status")
    total = sum(counts.values())
    reviewed = total - counts.get("CANDIDATE", 0)
    accepted = counts.get("ACCEPTED", 0)
    acceptanceDenominator = sum(counts.get(s, 0) for s in ("ACCEPTED", "REJECTED", "MERGED"))
    return {
        **_reviewRatio(reviewed, total),
        "accepted": accepted,
        "acceptanceRate": ratio(accepted, acceptanceDenominator),
        "byStatus": {status: counts.get(status, 0) for status in CLAUSE_STATUSES},
    }


def _collectReview(
    blockRows: list[Any],
    clauseRows: list[Any],
    relationRows: list[Any],
    evidenceRows: list[Any],
    issueRows: list[Any],
    noPublishedRun: int,
) -> tuple[dict[str, Any], int]:
    relationCounts = _statusCounts(relationRows, "review_status")
    evidenceCounts = _statusCounts(evidenceRows, "confirmation_status")
    issueCounts = _statusCounts(issueRows, "review_status")
    review = {
        "blocks": _collectBlockReview(blockRows),
        "clauseCandidates": _collectClauseReview(clauseRows),
        "workInstruction": {
            "graphicRelations": _reviewRatio(
                sum(relationCounts.get(s, 0) for s in ("CONFIRMED", "REJECTED")),
                sum(relationCounts.values()),
            ),
            "graphicEvidence": _reviewRatio(
                sum(evidenceCounts.get(s, 0) for s in ("CONFIRMED", "REJECTED")),
                sum(evidenceCounts.values()),
            ),
            "workbookIssues": _reviewRatio(
                issueCounts.get("RESOLVED", 0),
                sum(issueCounts.values()),
            ),
        },
    }
    return review, noPublishedRun


def _collectEvidence(documentRow: Any | None, clauseRow: Any | None) -> tuple[dict[str, Any], int]:
    applicable = int(documentRow["applicable"]) if documentRow else 0
    withAccepted = int(documentRow["with_accepted"]) if documentRow else 0
    aiReady = int(documentRow["ai_ready"]) if documentRow else 0
    withoutCandidates = int(documentRow["without_candidates"]) if documentRow else 0
    accepted = int(clauseRow["accepted"]) if clauseRow else 0
    reviewed = int(clauseRow["reviewed"]) if clauseRow else 0
    evidence = {
        "documents": {
            "applicable": applicable,
            "withAccepted": withAccepted,
            "aiReady": aiReady,
            "rate": ratio(withAccepted, applicable),
        },
        "clauses": {
            "accepted": accepted,
            "reviewed": reviewed,
            "rate": ratio(accepted, reviewed),
        },
    }
    return evidence, withoutCandidates


def _metricValue(metrics: dict[str, Any], key: str) -> float | None:
    value = metrics.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _collectRecall(row: Any | None, now: datetime) -> tuple[dict[str, Any] | None, bool | None, bool | None]:
    if row is None:
        return None, None, None
    runAt = row["run_at"]
    ageHours = max(0.0, (now - runAt).total_seconds() / 3600)
    stale = ageHours > RECALL_STALE_HOURS
    metrics = row["metrics"] or {}
    sampleRaw = metrics.get("sampleCount")
    sampleCount = (
        int(sampleRaw) if isinstance(sampleRaw, (int, float)) and not isinstance(sampleRaw, bool) else None
    )
    recall = {
        "source": "retrieval_eval_run",
        "runId": int(row["id"]),
        "runAt": runAt,
        "ageHours": round(ageHours, 1),
        "stale": stale,
        "engine": row["engine"],
        "goldenVersion": int(row["golden_version"]),
        "gitSha": row["git_sha"],
        "caseCount": int(row["case_count"]),
        "corpusDocCount": int(row["corpus_doc_count"]),
        "sampleCount": sampleCount,
        "metrics": {
            "hitAt3": _metricValue(metrics, "hitAt3"),
            "hitAt5": _metricValue(metrics, "hitAt5"),
            "mrr": _metricValue(metrics, "mrr"),
            "pageHitRate": _metricValue(metrics, "pageHitRate"),
            "negativeRejectRate": _metricValue(metrics, "negativeRejectRate"),
        },
        "passed": bool(row["passed"]),
    }
    return recall, stale, bool(row["passed"])


def _buildDataNotes(notes: dict[str, int]) -> list[dict[str, Any]]:
    """按闭词表固定顺序输出；count 为 0 的缺口不出条目。"""
    return [{"code": code, "count": int(notes[code])} for code in _DATA_NOTE_ORDER if notes.get(code, 0) > 0]


async def _queryQueue(session: AsyncSession, now: datetime) -> dict[str, Any]:
    rows = await _fetchRows(session, QUEUE_SQL, {})
    return _collectQueue(rows, now)


async def _queryTiming(
    session: AsyncSession, since: datetime, until: datetime
) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    params = {"since": since, "until": until}
    jobRows = await _fetchRows(session, JOB_TIMING_SQL, params)
    parseMs = await _fetchMsSamples(session, PARSE_TIMING_SQL, params)
    indexMs = await _fetchMsSamples(session, INDEX_TIMING_SQL, params)
    return _collectTiming(jobRows, parseMs, indexMs)


async def _queryFailures(
    session: AsyncSession, since: datetime, until: datetime
) -> tuple[dict[str, Any], float | None]:
    params = {"since": since, "until": until}
    stageRows = await _fetchRows(session, FAILURE_BY_STAGE_SQL, params)
    codeRows = await _fetchRows(session, FAILURE_BY_CODE_SQL, params)
    parseErrRows = await _fetchRows(session, PARSE_RUN_ERRORS_SQL, params)
    indexErrRows = await _fetchRows(session, INDEX_RUN_ERRORS_SQL, params)
    return _collectFailures(stageRows, codeRows, parseErrRows, indexErrRows)


async def _queryReview(session: AsyncSession) -> tuple[dict[str, Any], int]:
    blockRows = await _fetchRows(session, BLOCK_REVIEW_SQL, {})
    clauseRows = await _fetchRows(session, CLAUSE_REVIEW_SQL, {})
    relationRows = await _fetchRows(session, GRAPHIC_RELATION_REVIEW_SQL, {})
    evidenceRows = await _fetchRows(session, GRAPHIC_EVIDENCE_REVIEW_SQL, {})
    issueRows = await _fetchRows(session, WORKBOOK_ISSUE_REVIEW_SQL, {})
    noPublishedRows = await _fetchRows(session, NO_PUBLISHED_PARSE_RUN_SQL, {})
    noPublished = int(noPublishedRows[0]["count"]) if noPublishedRows else 0
    return _collectReview(
        blockRows,
        clauseRows,
        relationRows,
        evidenceRows,
        issueRows,
        noPublished,
    )


async def _queryEvidence(session: AsyncSession) -> tuple[dict[str, Any], int]:
    documentRows = await _fetchRows(session, EVIDENCE_DOCUMENTS_SQL, {})
    clauseRows = await _fetchRows(session, EVIDENCE_CLAUSES_SQL, {})
    documentRow = documentRows[0] if documentRows else None
    clauseRow = clauseRows[0] if clauseRows else None
    return _collectEvidence(documentRow, clauseRow)


async def _queryRecall(
    session: AsyncSession, recallEngine: str, now: datetime
) -> tuple[dict[str, Any] | None, bool | None, bool | None]:
    if recallEngine == "baseline":
        sql = RECALL_BASE_SQL.format(enginePredicate="engine IS NULL")
    else:
        sql = RECALL_BASE_SQL.format(enginePredicate="engine = :engine")
    params: dict[str, Any] = {} if recallEngine == "baseline" else {"engine": recallEngine}
    rows = await _fetchRows(session, sql, params)
    return _collectRecall(rows[0] if rows else None, now)


async def collectDashboard(
    session: AsyncSession,
    *,
    windowHours: int,
    recallEngine: str,
    now: datetime,
) -> dict[str, Any]:
    """单请求同快照（REPEATABLE READ READ ONLY）聚合六块指标。

    调用方负责传入会话；本函数结束后 **rollback**，绝不写任何表。
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    since = now - timedelta(hours=windowHours)
    try:
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        queue = await _queryQueue(session, now)
        timing, waitByStageKind, legacyMissing = await _queryTiming(
            session,
            since,
            now,
        )
        failures, failureRate = await _queryFailures(session, since, now)
        review, noPublished = await _queryReview(session)
        evidence, withoutCandidates = await _queryEvidence(session)
        recall, recallStale, recallPassed = await _queryRecall(
            session,
            recallEngine,
            now,
        )
    finally:
        await session.rollback()
    return _assembleSummary(
        windowHours=windowHours,
        since=since,
        now=now,
        queue=queue,
        waitByStageKind=waitByStageKind,
        legacyMissing=legacyMissing,
        timing=timing,
        failures=failures,
        failureRate=failureRate,
        review=review,
        noPublished=noPublished,
        evidence=evidence,
        withoutCandidates=withoutCandidates,
        recall=recall,
        recallStale=recallStale,
        recallPassed=recallPassed,
    )


def _assembleSummary(
    *,
    windowHours: int,
    since: datetime,
    now: datetime,
    queue: dict[str, Any],
    waitByStageKind: list[dict[str, Any]],
    legacyMissing: int,
    timing: dict[str, Any],
    failures: dict[str, Any],
    failureRate: float | None,
    review: dict[str, Any],
    noPublished: int,
    evidence: dict[str, Any],
    withoutCandidates: int,
    recall: dict[str, Any] | None,
    recallStale: bool | None,
    recallPassed: bool | None,
) -> dict[str, Any]:
    """拼装设计稿「响应 DTO」形状（dict；T5 由 Pydantic DTO 再校验）。"""
    queue["waitByStageKind"] = waitByStageKind
    notes = {
        "LEGACY_QUEUE_WAIT_MISSING": legacyMissing,
        "NO_PUBLISHED_PARSE_RUN": noPublished,
        "CONTRACT_DOCS_WITHOUT_CANDIDATES": withoutCandidates,
        "NO_RECALL_RUN": 1 if recall is None else 0,
        "RECALL_SNAPSHOT_STALE": 1 if recallStale else 0,
    }
    return {
        "generatedAt": now,
        "window": {"hours": windowHours, "since": since, "until": now},
        "severity": severityFor(
            queueOldestSeconds=queue["oldestQueuedSeconds"],
            failureRate=failureRate,
            recallStale=recallStale,
            recallPassed=recallPassed,
        ),
        "queue": queue,
        "timing": timing,
        "failures": failures,
        "review": review,
        "evidence": evidence,
        "recall": recall,
        "dataNotes": _buildDataNotes(notes),
    }


async def getDashboardSummary(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    windowHours: int,
    recallEngine: str,
) -> dict[str, Any]:
    """带 30s TTL 缓存与击穿保护（asyncio.Lock）的看板汇总。

    只缓存成功响应：`collectDashboard` 抛错时不落缓存。
    """
    key = (int(windowHours), str(recallEngine))
    cached = _cache.get(key)
    if cached is not None and cached[0] > time.monotonic():
        return copy.deepcopy(cached[1])
    async with _getCacheLock():
        cached = _cache.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return copy.deepcopy(cached[1])
        async with session_factory() as session:
            summary = await collectDashboard(
                session,
                windowHours=windowHours,
                recallEngine=recallEngine,
                now=datetime.now(UTC),
            )
        _cache[key] = (
            time.monotonic() + OPS_DASHBOARD_CACHE_TTL_SECONDS,
            copy.deepcopy(summary),
        )
        return summary
