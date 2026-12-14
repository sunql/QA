"""v2 写路径的「flush 超时」恢复（P0-02 T04 / C04）。

## 为什么 flush 超时 ≠ 写失败

``insertDocumentChunksV2`` 的顺序是 **delete(幂等半边) → insert → flush**：

- ``insert`` 已经返回 ⇒ 数据**大概率已落库**；
- ``flush`` 只是「seal 段并等可见」⇒ 超时说明的是**可见性未知**，不是数据缺失。

⇒ 超时后正确动作是「**等 / 查**」，不是「重插」：

- 重插 = 再一次 delete + insert（同一 ``vector_id``）⇒ 在 flush 边界竞态下
  delete 可能落在 insert 之后 ⇒ **同一 vector_id 两行** ⇒ 新增的「多余片段」检测
  会让该批次永远对不上账、指针永不前进；
- 重插还要再吃一次 flush 超时（最坏 ~120s），把 Worker 的写路径拖成分钟级。

## 判定口径

``probeWriteLanded`` 查该 run 在 Milvus 里**实际存在的片段**（不是「写调用返回了
什么」）：

- 齐了 ⇒ 写入**已被证实** ⇒ 按已写入记账（**不重复插入**）；
- 不齐 ⇒ 补一次 flush（seal）再查；仍不齐 ⇒ 状态仍未知 ⇒ 记
  ``INDEX_V2_FLUSH_UNKNOWN``（可重入：新 run 重投）。

⚠️ 查询 limit 受 Milvus ``_MILVUS_QUERY_PAGE``（16384）上限约束 ⇒ 期望片段数
超过上限时本判定**无法证明**「已落库」⇒ 按未落库处理（fail-closed）。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)

#: 复查次数与间隔（覆盖 Milvus Bounded 快照窗口：flush 超时后数据可能稍后才可见）。
PROBE_ATTEMPTS = 5
PROBE_INTERVAL_SECONDS = 3.0

#: 补 flush 的超时（秒）——比首发 flush 短：这一步只是「再等等 seal 完成」。
REFLUSH_TIMEOUT_SECONDS = 30.0

#: Milvus ``query`` 的单次返回上限（``milvus_client._MILVUS_QUERY_PAGE``）。
_MILVUS_QUERY_PAGE = 16384


class WriteVisibility(Enum):
    """flush 超时后的写入可见性判定结果。"""

    LANDED = "landed"
    NOT_LANDED = "not_landed"


@dataclass(frozen=True)
class FlushRecoveryOutcome:
    """恢复结论 + 可观测信息（供日志与错误码使用）。"""

    visibility: WriteVisibility
    probeCount: int
    reflushed: bool
    note: str = ""


async def probeWriteLanded(
    *,
    indexRunId: int,
    expectedVectorIds: set[str],
    attempts: int = PROBE_ATTEMPTS,
    intervalSeconds: float = PROBE_INTERVAL_SECONDS,
) -> tuple[bool, int]:
    """复查该 run 的片段是否**真的**落在 Milvus 里。

    Returns:
        ``(是否已落库, 实际复查次数)``。
    """
    from app.infrastructure.milvus_client import queryDocumentChunksV2

    if len(expectedVectorIds) > _MILVUS_QUERY_PAGE:
        # 期望片段数超过单次查询上限 ⇒ 无法证明 ⇒ 按未落库处理（fail-closed）。
        logger.warning(
            "v2 写后复查跳过（期望片段数超过 Milvus 查询上限）：indexRunId=%s count=%s",
            indexRunId,
            len(expectedVectorIds),
        )
        return False, 0

    for attempt in range(1, max(attempts, 1) + 1):
        try:
            rows = queryDocumentChunksV2(
                f"index_run_id == {int(indexRunId)}",
                outputFields=["vector_id"],
                limit=len(expectedVectorIds) + 1,
            )
        except Exception:  # noqa: BLE001 —— 复查本身失败 ⇒ 视为未落库
            logger.warning(
                "v2 写后复查失败（视为未落库）：indexRunId=%s", indexRunId,
                exc_info=True,
            )
            return False, attempt
        landedIds = {str(row.get("vector_id") or "") for row in rows}
        if expectedVectorIds <= landedIds:
            return True, attempt
        if attempt < max(attempts, 1):
            await asyncio.sleep(intervalSeconds)
    return False, max(attempts, 1)


async def recoverAfterFlushTimeout(
    *,
    indexRunId: int,
    expectedVectorIds: set[str],
) -> FlushRecoveryOutcome:
    """flush 超时后的恢复：查 → 不齐则补 flush → 再查。"""
    landed, probes = await probeWriteLanded(
        indexRunId=indexRunId, expectedVectorIds=expectedVectorIds
    )
    if landed:
        return FlushRecoveryOutcome(
            visibility=WriteVisibility.LANDED,
            probeCount=probes,
            reflushed=False,
            note="flush 超时但复查确认数据已落库",
        )

    logger.warning(
        "v2 写：flush 超时且复查未落库 ⇒ 补一次 flush（seal）再查：indexRunId=%s",
        indexRunId,
    )
    try:
        from app.infrastructure.milvus_document_search import (
            reflushDocumentCollectionV2,
        )

        reflushDocumentCollectionV2(timeoutSeconds=REFLUSH_TIMEOUT_SECONDS)
    except Exception:  # noqa: BLE001 —— 补 flush 失败 ⇒ 仍按未落库处理
        logger.warning(
            "v2 写：补 flush 失败：indexRunId=%s", indexRunId, exc_info=True,
        )

    landed, probes = await probeWriteLanded(
        indexRunId=indexRunId, expectedVectorIds=expectedVectorIds
    )
    if landed:
        return FlushRecoveryOutcome(
            visibility=WriteVisibility.LANDED,
            probeCount=probes,
            reflushed=True,
            note="flush 超时 ⇒ 补 flush 后复查确认已落库",
        )
    return FlushRecoveryOutcome(
        visibility=WriteVisibility.NOT_LANDED,
        probeCount=probes,
        reflushed=True,
        note="flush 超时且补 flush 后仍未落库（状态未知）",
    )
