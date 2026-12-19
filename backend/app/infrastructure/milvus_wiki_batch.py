"""Wiki 批量删除：精确表达式编码、UTF-8 分块与请求内单次合并 flush（B03-MV）。

设计约束（见 docs/1211/1214/QA_B03_Performance_Harness_V1.4/02_B03-MV_Wiki批量删除与flush.md）：
- 仅针对调用方给出的命中 ``page_id`` 做精确 ``in [...]`` 过滤，禁止裸拼、模糊匹配或空条件。
- 单请求最多 200 个 ID/块，并兼顾 UTF-8 表达式字节上限；非法 ID 单独隔离，不污染合法块。
- 首要优化是**减少 flush**：整个请求默认只在末尾合并一次有界 ``collection.flush()``。
- delete / flush 超时属于「状态未知」，禁止盲目重删或自动切换逐 ID 路径；通过有界
  Strong 查询核验区分已清 / 未清 / 未知。日志不记录正文、密钥或原始表达式。
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from app.infrastructure.milvus_timeouts import flushTimeoutSeconds, isFlushTimeoutError

logger = logging.getLogger(__name__)

WIKI_PAGE_ID_MAX_BYTES = 64
WIKI_DELETE_CHUNK_MAX_IDS = 200
WIKI_DELETE_EXPR_MAX_BYTES = 16_384
WIKI_DELETE_RPC_TIMEOUT_SECONDS = 30.0
WIKI_VERIFY_MAX_ATTEMPTS = 3
WIKI_VERIFY_POLL_SECONDS = 0.5


class WikiPageIdError(ValueError):
    """page_id 为空、超长（按 UTF-8 字节）或含控制字符，禁止进入 Milvus 表达式。"""


def encodeWikiPageIdLiteral(pageId: object) -> str:
    """校验并把单个 page_id 编码为 Milvus 双引号字符串字面量内部形式（不含外层引号）。"""
    if not isinstance(pageId, str) or not pageId.strip():
        raise WikiPageIdError("page_id 必须是非空字符串")
    if len(pageId.encode("utf-8")) > WIKI_PAGE_ID_MAX_BYTES:
        raise WikiPageIdError("page_id 超过 VARCHAR 64 字节上限")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in pageId):
        raise WikiPageIdError("page_id 含控制字符")
    return pageId.replace("\\", "\\\\").replace('"', '\\"')


def buildWikiPageIdsDeleteExpr(pageIds: Sequence[str]) -> str:
    """构造 ``page_id in [...]`` 精确过滤表达式；空作用域显式抛错，禁止空 IN。"""
    encoded = list(dict.fromkeys(encodeWikiPageIdLiteral(pid) for pid in pageIds))
    if not encoded:
        raise WikiPageIdError("空 page_id 作用域禁止构造 delete 表达式")
    literals = ",".join(f'"{item}"' for item in encoded)
    return f"page_id in [{literals}]"


@dataclass(frozen=True)
class WikiDeletePlan:
    """不可变批量删除计划：保序去重后的合法 ID、隔离的非法 ID 与分块结果。"""

    validIds: tuple[str, ...]
    invalidIds: tuple[str, ...]
    chunks: tuple[tuple[str, ...], ...]


def _fitsChunk(current: list[str], candidate: str, maxIds: int, maxExprBytes: int) -> bool:
    if not current:
        return True
    if len(current) >= maxIds:
        return False
    exprBytes = len(buildWikiPageIdsDeleteExpr([*current, candidate]).encode("utf-8"))
    return exprBytes <= maxExprBytes


def planWikiPagesDelete(
    pageIds: Sequence[str],
    *,
    maxIds: int = WIKI_DELETE_CHUNK_MAX_IDS,
    maxExprBytes: int = WIKI_DELETE_EXPR_MAX_BYTES,
) -> WikiDeletePlan:
    """保序去重 + 隔离非法项 + 按 ID 数与 UTF-8 表达式字节双上限贪心分块。"""
    valid: list[str] = []
    invalid: list[str] = []
    seen: set[str] = set()
    for raw in pageIds:
        key = raw if isinstance(raw, str) else repr(type(raw))
        if key in seen:
            continue
        seen.add(key)
        try:
            encodeWikiPageIdLiteral(raw)
        except WikiPageIdError:
            invalid.append(raw)  # type: ignore[arg-type]
            continue
        valid.append(raw)

    chunks: list[tuple[str, ...]] = []
    current: list[str] = []
    for pid in valid:
        if not _fitsChunk(current, pid, maxIds, maxExprBytes):
            chunks.append(tuple(current))
            current = []
        current.append(pid)
    if current:
        chunks.append(tuple(current))
    return WikiDeletePlan(tuple(valid), tuple(invalid), tuple(chunks))


@dataclass(frozen=True)
class WikiBatchDeleteReport:
    """单次批量删除的可追溯结果（仅计数与状态，不含正文或原始表达式）。"""

    requestId: str
    requestedCount: int
    validCount: int
    invalidCount: int
    chunkCount: int
    deleteCalls: int
    flushCalls: int
    succeededChunks: int
    failedChunks: int
    unknownChunks: int
    notAttemptedChunks: int
    verification: str
    firstErrorType: str | None = None

    @property
    def isClean(self) -> bool:
        recovered = self.verification in {"not_needed", "cleared"} and not (
            self.failedChunks or self.invalidCount or self.notAttemptedChunks
        )
        return recovered and (self.unknownChunks == 0 or self.verification == "cleared")


def _isRpcTimeout(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError) or "timeout" in str(exc).lower()


def _deleteChunk(collection: Any, expr: str, rpcTimeout: float) -> tuple[str, str | None]:
    try:
        collection.delete(expr, timeout=rpcTimeout)
    except Exception as exc:
        outcome = "unknown" if _isRpcTimeout(exc) else "failed"
        return outcome, type(exc).__name__
    return "succeeded", None


def _verifyPendingChunks(
    collection: Any,
    pendingIds: Sequence[str],
    rpcTimeout: float,
    sleep: Callable[[float], None],
) -> str:
    """flush 超时后按 200 ID / 16KB 分块做有界 Strong 轮询核对。

    每轮只重查仍有残余的块；不 release/reload 共享集合，不盲目重删。
    """
    if not pendingIds:
        return "not_needed"
    remaining = list(planWikiPagesDelete(pendingIds).chunks)
    for attempt in range(WIKI_VERIFY_MAX_ATTEMPTS):
        if attempt:
            sleep(WIKI_VERIFY_POLL_SECONDS)
        stillPending: list[tuple[str, ...]] = []
        for chunk in remaining:
            expr = buildWikiPageIdsDeleteExpr(chunk)
            try:
                rows = collection.query(
                    expr=expr,
                    output_fields=["page_id"],
                    consistency_level="Strong",
                    timeout=rpcTimeout,
                )
            except Exception:
                return "unknown"
            if rows:
                stillPending.append(chunk)
        if not stillPending:
            return "cleared"
        remaining = stillPending
    return "not_cleared"


def _flushOnce(
    collection: Any,
    flushTimeout: float,
    pendingIds: Sequence[str],
    rpcTimeout: float,
    sleep: Callable[[float], None],
) -> tuple[str, str | None]:
    try:
        collection.flush(timeout=flushTimeout)
    except Exception as exc:
        if isFlushTimeoutError(exc) or _isRpcTimeout(exc):
            return _verifyPendingChunks(collection, pendingIds, rpcTimeout, sleep), type(exc).__name__
        return "not_needed", type(exc).__name__
    return "not_needed", None


def executeWikiPagesDelete(
    collectionOrFactory: Any | Callable[[], Any],
    pageIds: Sequence[str],
    *,
    requestId: str | None = None,
    flushTimeout: float | None = None,
    rpcTimeout: float = WIKI_DELETE_RPC_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
) -> WikiBatchDeleteReport:
    """执行一次请求的批量删除：逐块精确 delete，末尾最多一次有界 flush。"""
    reqId = requestId or uuid.uuid4().hex[:12]
    plan = planWikiPagesDelete(pageIds)
    if not plan.validIds:
        report = WikiBatchDeleteReport(
            requestId=reqId,
            requestedCount=len(pageIds),
            validCount=0,
            invalidCount=len(plan.invalidIds),
            chunkCount=0,
            deleteCalls=0,
            flushCalls=0,
            succeededChunks=0,
            failedChunks=0,
            unknownChunks=0,
            notAttemptedChunks=0,
            verification="not_needed",
            firstErrorType="WikiPageIdError" if plan.invalidIds else None,
        )
        _logReport(report)
        return report

    collection = collectionOrFactory() if callable(collectionOrFactory) else collectionOrFactory
    counts = {"succeeded": 0, "failed": 0, "unknown": 0}
    pendingIds: list[str] = []
    firstErrorType: str | None = None
    for idx, chunk in enumerate(plan.chunks):
        try:
            outcome, chunkErrorType = _deleteChunk(
                collection, buildWikiPageIdsDeleteExpr(chunk), rpcTimeout
            )
        except Exception as exc:  # 表达式编码层兜底，单块失败不影响其他块
            outcome, chunkErrorType = "failed", type(exc).__name__
        counts[outcome] += 1
        if outcome != "failed":
            pendingIds.extend(chunk)
        firstErrorType = firstErrorType or chunkErrorType
        logger.debug("wiki batch delete chunk req=%s idx=%d outcome=%s", reqId, idx, outcome)

    flushCalls = 0
    verification = "not_needed"
    if counts["succeeded"] or counts["unknown"]:
        verification, flushErrorType = _flushOnce(
            collection, flushTimeout or flushTimeoutSeconds(), pendingIds, rpcTimeout, sleep
        )
        flushCalls = 1
        firstErrorType = firstErrorType or flushErrorType

    report = WikiBatchDeleteReport(
        requestId=reqId,
        requestedCount=len(pageIds),
        validCount=len(plan.validIds),
        invalidCount=len(plan.invalidIds),
        chunkCount=len(plan.chunks),
        deleteCalls=sum(counts.values()),
        flushCalls=flushCalls,
        succeededChunks=counts["succeeded"],
        failedChunks=counts["failed"],
        unknownChunks=counts["unknown"],
        notAttemptedChunks=0,
        verification=verification,
        firstErrorType=firstErrorType,
    )
    _logReport(report)
    return report


def _logReport(report: WikiBatchDeleteReport) -> None:
    log = logger.info if report.isClean else logger.warning
    log(
        "wiki batch vector delete req=%s requested=%d valid=%d invalid=%d "
        "chunks=%d delete_calls=%d flush_calls=%d succeeded=%d failed=%d "
        "unknown=%d verification=%s error_type=%s",
        report.requestId,
        report.requestedCount,
        report.validCount,
        report.invalidCount,
        report.chunkCount,
        report.deleteCalls,
        report.flushCalls,
        report.succeededChunks,
        report.failedChunks,
        report.unknownChunks,
        report.verification,
        report.firstErrorType,
    )


def deleteWikiPagesChunks(pageIds: list[str]) -> WikiBatchDeleteReport:
    """供 ``milvus_client`` re-export 的入口：空列表不创建集合。"""
    from app.infrastructure import milvus_client as milvus

    return executeWikiPagesDelete(milvus.ensureWikiPageCollection, pageIds)
