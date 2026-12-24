"""OPS-01 · V1.5.1 D 线 —— 反馈闭环服务包。

对外入口：

- ``service``：导入（幂等）/ 归因 / 裁定 / 审批 / 重放登记 / 关闭 / 正式分母；
- ``comparison``：同一题目的版本对比（重放前后）。
"""

from __future__ import annotations

from app.services.ops_feedback.comparison import compareExecutions
from app.services.ops_feedback.service import (
    ALLOWED_TRANSITIONS,
    CASE_PAGE_MAX,
    INGEST_BATCH_MAX,
    IngestResult,
    approveCase,
    arbitrateCase,
    attributeCase,
    closeCase,
    ingestFeedback,
    listCases,
    listEvents,
    officialSampleStats,
    registerReplay,
    rejectCase,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "CASE_PAGE_MAX",
    "INGEST_BATCH_MAX",
    "IngestResult",
    "approveCase",
    "arbitrateCase",
    "attributeCase",
    "closeCase",
    "compareExecutions",
    "ingestFeedback",
    "listCases",
    "listEvents",
    "officialSampleStats",
    "registerReplay",
    "rejectCase",
]
