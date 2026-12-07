"""运行看板响应 DTO（批 5c）。

字段形状 SSOT：`docs/superpowers/specs/2026-12-05-batch5c-ops-dashboard-design.md`
「响应 DTO」JSON 示例，逐字段照抄；内部字段名 snake_case，经 `CamelModel`
的 `to_camel` 输出 camelCase。

比例字段（`rate` / `acceptanceRate` / `failureRate`）与统计分位（`avgMs` /
`p50Ms` / `p95Ms`）在无样本或分母为 0 时为 `None`——不返回 0.0 冒充。
"""

from __future__ import annotations

from datetime import datetime

from app.domain.schemas import CamelModel


class OpsDashboardWindow(CamelModel):
    """统计窗口（UTC 时间点）。"""

    hours: int
    since: datetime
    until: datetime


class OpsDashboardSeverity(CamelModel):
    """服务端严重度 SSOT：`ok|warn|error|unknown`。"""

    queue: str
    failure: str
    recall: str


class OpsStats(CamelModel):
    """耗时统计（`timing.*` 与 `queue.waitByStageKind[]` 共用）。

    无样本时 `sampleCount=0`、其余字段 `None`；样本 < 最小值时 p50/p95 为 `None`。
    """

    sample_count: int
    avg_ms: float | None
    p50_ms: int | None
    p95_ms: int | None
    max_ms: int | None


class OpsQueueStage(CamelModel):
    """按 stage/kind 的队列活动计数。"""

    stage: str
    kind: str
    queued: int
    leased: int
    running: int
    active: int
    oldest_queued_seconds: int | None


class OpsQueueWaitStageKind(OpsStats):
    """按 stage/kind 的队列等待分布。"""

    stage: str
    kind: str


class OpsQueue(CamelModel):
    """队列活动与等待。"""

    active: int
    by_state: dict[str, int]
    oldest_queued_seconds: int | None
    by_stage: list[OpsQueueStage]
    wait_by_stage_kind: list[OpsQueueWaitStageKind]


class OpsTiming(CamelModel):
    """五段耗时统计。"""

    queue_wait: OpsStats
    parse: OpsStats
    index: OpsStats
    job_total: OpsStats
    end_to_end: OpsStats


class OpsFailureStage(CamelModel):
    """按 stage/kind 的成功/失败与失败率。"""

    stage: str
    kind: str
    succeeded: int
    failed: int
    total: int
    failure_rate: float | None


class OpsFailureCode(CamelModel):
    """按 stage/errorCode 的失败计数。"""

    stage: str
    error_code: str
    count: int


class OpsRunLevelItem(CamelModel):
    """run 级失败诊断计数（errorCode + count）。"""

    error_code: str
    count: int


class OpsFailureRunLevel(CamelModel):
    """run 级失败诊断（parse / index 两类）。"""

    parse: list[OpsRunLevelItem]
    index: list[OpsRunLevelItem]


class OpsFailures(CamelModel):
    """失败率与错误码明细。"""

    by_stage: list[OpsFailureStage]
    by_error_code: list[OpsFailureCode]
    run_level: OpsFailureRunLevel


class OpsReviewRatio(CamelModel):
    """复核比例三元组（reviewed / total / rate）。"""

    reviewed: int
    total: int
    rate: float | None


class OpsBlockReview(OpsReviewRatio):
    """解析块复核（附状态分布）。"""

    by_status: dict[str, int]


class OpsClauseReview(OpsReviewRatio):
    """条款候选复核（附接受率与状态分布）。"""

    accepted: int
    acceptance_rate: float | None
    by_status: dict[str, int]


class OpsWorkInstructionReview(CamelModel):
    """作业指导书三组复核。"""

    graphic_relations: OpsReviewRatio
    graphic_evidence: OpsReviewRatio
    workbook_issues: OpsReviewRatio


class OpsReview(CamelModel):
    """复核概览。"""

    blocks: OpsBlockReview
    clause_candidates: OpsClauseReview
    work_instruction: OpsWorkInstructionReview


class OpsEvidenceDocuments(CamelModel):
    """文档级可用证据。"""

    applicable: int
    with_accepted: int
    ai_ready: int
    rate: float | None


class OpsEvidenceClauses(CamelModel):
    """条款级可用证据。"""

    accepted: int
    reviewed: int
    rate: float | None


class OpsEvidence(CamelModel):
    """可用证据（文档级 / 条款级）。"""

    documents: OpsEvidenceDocuments
    clauses: OpsEvidenceClauses


class OpsRecallMetrics(CamelModel):
    """检索评测指标；单指标可为 `None`（如无负例）。"""

    hit_at3: float | None
    hit_at5: float | None
    mrr: float | None
    page_hit_rate: float | None
    negative_reject_rate: float | None


class OpsRecall(CamelModel):
    """最近一次检索评测快照；无快照时整体为 `None`。"""

    source: str
    run_id: int
    run_at: datetime
    age_hours: float
    stale: bool
    engine: str | None
    golden_version: int
    git_sha: str | None
    case_count: int
    corpus_doc_count: int
    sample_count: int | None
    metrics: OpsRecallMetrics
    passed: bool


class OpsDataNote(CamelModel):
    """数据缺口说明；`code` 为闭词表键（前端映射 i18n）。"""

    code: str
    count: int


class OpsDashboardSummaryRead(CamelModel):
    """运行看板汇总响应（裸 DTO，无信封）。"""

    generated_at: datetime
    window: OpsDashboardWindow
    severity: OpsDashboardSeverity
    queue: OpsQueue
    timing: OpsTiming
    failures: OpsFailures
    review: OpsReview
    evidence: OpsEvidence
    recall: OpsRecall | None
    data_notes: list[OpsDataNote]
